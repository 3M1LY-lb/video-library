"""Read one listed file under a root folder, and return the facts of the
read. A fault of the drive or of the path becomes a fact, and the read
writes nothing under the root.

`DriveScan` gives the listing lines of a root folder, by a walk that
reads names and `lstat` facts only.

The facts of one read are JSON values. A key is absent when it has no
value. The first fault of a read wins: a later failed call does not
replace a refusal or an error.

========  ===========================================================
Key       Value
========  ===========================================================
at        the start of the read, as `YYYY-MM-DDTHH:MM:SSZ` (UTC)
refused   why the read does not open the file, as one fixed text:
          `bad path`: a check of the path fails
          `missing`: a part does not exist
          `link`: a part is a symbolic link
          `not a regular file`: the file is not a regular file
          `other device`: a part is on another device than the root
before    `size`, `mtime_ns`, `ctime_ns`, `dev`, `ino` of the open file,
          before the first read
bytes     the count of bytes that the read took
crc32     8 lowercase hex digits; present only when the whole read and
          each call after it pass
after     the 5 values of `before`, after the last read
entry     `dev` and `ino` of the name, by a stat after the read; `null`
          when the name is gone
error     `call`, `errno`, `text` and `offset` of a failed call: `call`
          is `open`, `stat`, `fstat`, `read` or `close`, and `offset` is
          `null` for a call before the first read
========  ===========================================================
"""

import os
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import (
    UTC,
    datetime,
)
from errno import ELOOP
from functools import cached_property
from os.path import abspath, samestat
from pathlib import Path
from stat import (
    S_ISDIR,
    S_ISLNK,
    S_ISREG,
)
from typing import Any, NamedTuple, Self
from zlib import crc32

from .controls import escaped
from .files import lies_in, read_limited
from .listing import path_problem
from .nfo import NFO_LIMIT

_CHUNK = 8 * 1024 * 1024
"""The count of bytes that one read call asks for: 8 MiB."""

_ROOT_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC
_FOLDER_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_FILE_FLAGS = (
    os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOCTTY
)
_TIME = '%Y-%m-%dT%H:%M:%SZ'


class RootFolder:
    """The root folder of one run, open for the length of a `with` block.

    Parameters
    ----------
    path
        The root folder. Only the caller names it.
    chunk
        The count of bytes that one read call asks for.
    """

    def __init__(self, path: str, chunk: int = _CHUNK) -> None:
        self._raw_path = path
        self._chunk = chunk

    def __enter__(self) -> Self:
        """Open the root folder for the reads.

        Keep the status of the root folder for `holds_folder`, and its
        device for the check of each part.

        A root folder that is a symbolic link opens: the caller chose it.

        Raises
        ------
        OSError
            A call of the system on the root folder fails. The root
            folder is the caller's, and its fault is not a fact of a
            file.
        """
        self._descriptor = os.open(self._raw_path, _ROOT_FLAGS)
        try:
            self._status = os.fstat(self._descriptor)
            self._device = self._status.st_dev
        except OSError:
            with suppress(OSError):
                self.__exit__()
            raise
        return self

    def __exit__(self, *_: object) -> None:
        """Close the root folder. A later read raises, unless it refuses
        a bad path."""
        os.close(self._descriptor)
        del self._descriptor
        # A failed `fstat` in `__enter__` leaves no status.
        with suppress(AttributeError):
            del self._status

    def holds(self, path: Path) -> bool:
        """Return whether a folder above `path` is the root folder, by its
        device and inode number. A folder that does not exist is not.

        Parameters
        ----------
        path
            An absolute path without a symbolic link.

        Raises
        ------
        OSError
            A call of the system fails.
        """
        return any(self._is_root(folder) for folder in path.parents)

    def holds_folder(self, folder: int) -> bool:
        """Return whether an open folder is the root folder or lies below
        it. The test takes the status of the root folder at its open, so it
        does not need an answer of the drive.

        Parameters
        ----------
        folder
            The descriptor of the open folder. It stays open.

        Raises
        ------
        OSError
            A call of the system fails.
        """
        return lies_in(folder, self._status)

    def _is_root(self, folder: Path) -> bool:
        """Return whether the folder at `folder` is the root folder."""
        try:
            status = os.stat(folder)
        except FileNotFoundError:
            return False
        return samestat(status, os.fstat(self._descriptor))

    def read(self, path: str) -> dict[str, Any]:
        """Return the facts of the read of the listed file at `path`.

        A fault of the drive or of the path becomes a fact, and only a
        fault of the program raises.

        Parameters
        ----------
        path
            A listed path, relative to the root folder.

        Returns
        -------
        dict[str, Any]
            The facts as JSON values: `at`, and `refused` or each key of
            the read that has a value.
        """
        facts: dict[str, Any] = {'at': _now().strftime(_TIME)}
        descriptors: list[int] = []
        try:
            folder, name, file, status = self._open_file(path, descriptors)
            facts['before'] = _state_of(status)
            facts |= self._read_content(file, status.st_size)
            facts['after'] = _state_of(_fstat(file))
            facts['entry'] = _entry_of(name, folder)
        except _Refusal as refusal:
            facts['refused'] = str(refusal)
        except _Fault as fault:
            facts = _with_fault(facts, fault)
        finally:
            for descriptor in reversed(descriptors):
                try:
                    _close(descriptor)
                except _Fault as fault:
                    facts = _with_fault(facts, fault)
        return facts

    def _open_file(
        self, path: str, descriptors: list[int]
    ) -> tuple[int, str, int, os.stat_result]:
        """Return a descriptor of the folder of the regular file at
        `path`, the name of the file in it, a descriptor of the file open
        for a read, and its status. Append each descriptor to
        `descriptors`. The caller closes them."""
        if not path or path_problem(path):
            raise _Refusal('bad path')
        try:
            os.fsencode(path)
        except UnicodeEncodeError as error:
            raise _Refusal('bad path') from error
        *parts, name = path.split('/')
        folder = self._descriptor
        for part in parts:
            _mode_of(part, folder)
            folder, _ = self._open_part(
                part, folder, _FOLDER_FLAGS, descriptors
            )
        if not S_ISREG(_mode_of(name, folder)):
            raise _Refusal('not a regular file')
        file, status = self._open_part(name, folder, _FILE_FLAGS, descriptors)
        if not S_ISREG(status.st_mode):
            raise _Refusal('not a regular file')
        return folder, name, file, status

    def _read_content(self, file: int, size: int) -> dict[str, Any]:
        """Return `bytes`, and `crc32` or `error`, of a read of `file` in
        chunks. The read stops when it passes `size` and one chunk."""
        limit = size + self._chunk
        crc = 0
        count = 0
        while count <= limit:
            try:
                data = os.read(file, self._chunk)
            except OSError as error:
                return {
                    'bytes': count,
                    'error': _error_of('read', error, count),
                }
            if not data:
                return {'bytes': count, 'crc32': f'{crc:08x}'}
            crc = crc32(data, crc)
            count += len(data)
        return {'bytes': count}

    def _open_part(
        self, name: str, folder: int, flags: int, descriptors: list[int]
    ) -> tuple[int, os.stat_result]:
        """Return a descriptor of `name` in the folder `folder`, open with
        `flags`, and its status. Refuse a link. Append the descriptor to
        `descriptors`. The caller closes it."""
        try:
            descriptor = os.open(name, flags, dir_fd=folder)
        except OSError as error:
            if error.errno == ELOOP:
                raise _Refusal('link') from error
            raise _Fault('open', error) from error
        descriptors.append(descriptor)
        status = _fstat(descriptor)
        if status.st_dev != self._device:
            raise _Refusal('other device')
        return descriptor, status

    @contextmanager
    def opened(self, path: str) -> Iterator[int]:
        """Give a descriptor of the regular file at `path`, open for a read
        for the length of a `with` block.

        Parameters
        ----------
        path
            A listed path, relative to the root folder.

        Raises
        ------
        OSError
            A call of the system fails.
        ReadRefusal
            The read refuses the file, such as a link.
        """
        descriptors: list[int] = []
        try:
            _, _, file, _ = self._open_file(path, descriptors)
            yield file
        except _Refusal as refusal:
            raise ReadRefusal(str(refusal), path) from refusal
        except _Fault as fault:
            raise fault.error from fault
        finally:
            for descriptor in reversed(descriptors):
                with suppress(OSError):
                    os.close(descriptor)

    def text(
        self,
        path: str,
        limit: int | None = None,
        size: int | None = None,
        *,
        cut: bool = False,
        encoding: str = 'utf-8',
        errors: str = 'replace',
    ) -> str:
        """Return the text of the listed file at `path`, read and decoded
        as a text copy.

        Parameters
        ----------
        path
            A listed path, relative to the root folder.
        limit
            The most bytes that the read takes, or None for `NFO_LIMIT`.
        size
            The listed size of the file, or None for any size.
        cut
            Whether a longer file gives the text of its first `limit`
            bytes in place of a stop. The read then ignores `size`.
        encoding
            The codec of the file, which a byte order mark overrules.
        errors
            The error handler of the decode, such as `strict`.

        Returns
        -------
        str
            The text of the file.

        Raises
        ------
        OSError
            A call of the system fails.
        ValueError
            The read refuses the file, such as a link, or `cut` is false
            and the file holds more than `limit` bytes or its size is not
            `size`.
        """
        most_bytes = NFO_LIMIT if limit is None else limit
        with (
            self.opened(path) as file,
            os.fdopen(file, 'rb', closefd=False) as stream,
        ):
            return read_limited(
                stream,
                path,
                most_bytes,
                size,
                cut=cut,
                encoding=encoding,
                errors=errors,
            )


def _now() -> datetime:
    """Return the time of the clock, in UTC."""
    return datetime.now(UTC)


def _state_of(status: os.stat_result) -> dict[str, int]:
    """Return the size, the times of the last modification and of the
    last change, the device and the inode of `status`."""
    return {
        'size': status.st_size,
        'mtime_ns': status.st_mtime_ns,
        'ctime_ns': status.st_ctime_ns,
        'dev': status.st_dev,
        'ino': status.st_ino,
    }


def _fstat(descriptor: int) -> os.stat_result:
    """Return the status of the open `descriptor`."""
    try:
        return os.fstat(descriptor)
    except OSError as error:
        raise _Fault('fstat', error) from error


def _entry_of(name: str, folder: int) -> dict[str, int] | None:
    """Return the device and the inode of `name` in the folder `folder`,
    with no link followed, or None when the name is gone."""
    try:
        status = os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise _Fault('stat', error) from error
    return {'dev': status.st_dev, 'ino': status.st_ino}


class ReadRefusal(ValueError):
    """A file that `RootFolder` does not open: `cause` is a fixed text of
    the key `refused`."""

    def __init__(self, cause: str, path: str) -> None:
        super().__init__(f'drive read refused: {cause}: {escaped(path)}')
        self.cause = cause


class _Refusal(Exception):
    """The read does not open the file. The message is the fixed text."""


class _Fault(Exception):
    """A call of the system fails: `call` names the `os` function, and
    `error` is its `OSError`."""

    def __init__(self, call: str, error: OSError) -> None:
        super().__init__(call, error)
        self.call = call
        self.error = error


def _with_fault(facts: dict[str, Any], fault: _Fault) -> dict[str, Any]:
    """Return a copy of `facts` with no `crc32`. Add the error of `fault`
    only when `facts` holds no refusal and no error: the first fault of a
    read wins."""
    kept = dict(facts)
    kept.pop('crc32', None)
    if 'refused' not in kept and 'error' not in kept:
        kept['error'] = _error_of(fault.call, fault.error, kept.get('bytes'))
    return kept


def _error_of(call: str, error: OSError, offset: int | None) -> dict[str, Any]:
    """Return `call`, the errno and its text of `error`, and `offset`."""
    return {
        'call': call,
        'errno': error.errno,
        'text': error.strerror,
        'offset': offset,
    }


def _close(descriptor: int) -> None:
    """Close `descriptor`."""
    try:
        os.close(descriptor)
    except OSError as error:
        raise _Fault('close', error) from error


def _mode_of(name: str, folder: int) -> int:
    """Return the mode of `name` in the folder `folder`, with no link
    followed. Refuse a missing part and a link."""
    try:
        mode = os.stat(name, dir_fd=folder, follow_symlinks=False).st_mode
    except FileNotFoundError as error:
        raise _Refusal('missing') from error
    except OSError as error:
        raise _Fault('stat', error) from error
    if S_ISLNK(mode):
        raise _Refusal('link')
    return mode


class DriveScan:
    """The listing of the files and folders below a root folder, by one
    walk that reads names and `lstat` facts only.

    The walk opens each folder by its name in the folder above it, with no
    link followed, and does not leave the device of the root folder. It
    opens no file and writes nothing.

    Parameters
    ----------
    root
        The root folder. Only the caller names it. A root folder that is a
        symbolic link opens: the caller chose it.
    start
        The path below the root folder of the folder where the walk starts,
        or an empty text for the root folder. The walk opens each part of
        it with no link followed, and lists the start folder and each entry
        below it by its path below the root folder.
    """

    def __init__(self, root: str, start: str = '') -> None:
        self._raw_root = root
        self._start = start

    @property
    def lines(self) -> list[str]:
        """The listing line of each file, and of each folder that opens,
        below the root folder: the kind, the size in bytes and the path,
        separated by tabs.

        Raises
        ------
        OSError
            A call of the system fails on the root folder, or on a path
            below it for a reason other than a skip.
        ValueError
            A name is not UTF-8, or the walk refuses the start folder.
        """
        return [
            f'{kind}\t{size}\t{path}' for kind, size, path in self._walk.rows
        ]

    @property
    def state(self) -> dict[str, str]:
        """The root folder as the caller names it, and the change time of
        the root folder in UTC.

        Raises
        ------
        OSError
            A call of the system fails, as for `lines`.
        ValueError
            A name is not UTF-8, or the walk refuses the start folder.
        """
        return {'path': self._raw_root, 'modified': self._walk.modified}

    @property
    def root(self) -> str:
        """The absolute path of the root folder (`_absolute_root`).

        Raises
        ------
        ValueError
            The path holds a character that does not print: `escaped`
            changes the path.
        """
        if escaped(self._absolute_root) != self._absolute_root:
            raise ValueError(
                'root folder holds a character that does not print: '
                f'{escaped(self._absolute_root)}; give the folder by a path '
                'without it, such as a symbolic link to the folder'
            )
        return self._absolute_root

    @property
    def skipped(self) -> list[str]:
        """The line of each entry that the listing leaves out, in the order
        of the walk: why the walk skips it, and its path.

        Raises
        ------
        OSError
            A call of the system fails, as for `lines`.
        ValueError
            A name is not UTF-8, or the walk refuses the start folder.
        """
        return [
            f'skip: {why}: {escaped(path)}' for why, path in self._walk.skips
        ]

    @cached_property
    def _walk(self) -> '_Walk':
        """The rows and the skips of one walk, and the change time of the
        root folder. The public members read this one walk, so that they
        agree when the drive changes.

        Raises
        ------
        OSError
            A call of the system fails on the root folder, or on a path
            below it for a reason other than a skip.
        ValueError
            A name is not UTF-8, or the walk refuses the start folder.
        """
        folders: list[_Folder] = []
        try:
            root = os.open(self._raw_root, _ROOT_FLAGS)
            # The folder joins the list before its names, so that a
            # failed list of its names still closes the folder.
            folders.append(_Folder(root, '', []))
            status = os.fstat(root)
            modified = datetime.fromtimestamp(status.st_mtime, UTC)
            walk = _Walk(modified.strftime(_TIME), [], [])
            if self._start:
                _descend(folders, self._start, status.st_dev, walk)
            else:
                folders[0].names.extend(_names(root))
            while folders:
                _step(folders, status.st_dev, walk)
        finally:
            for folder in reversed(folders):
                with suppress(OSError):
                    os.close(folder.descriptor)
        return walk

    @property
    def _absolute_root(self) -> str:
        """The absolute path of the root folder: a relative path joins
        the current folder, and a `..` part drops the name before it."""
        return abspath(self._raw_root)


class _Walk(NamedTuple):
    """The change time of the root folder, the kind, size and path of each
    listed entry, and the reason and path of each skipped entry."""

    modified: str
    rows: list[tuple[str, int, str]]
    skips: list[tuple[str, str]]


class _Folder(NamedTuple):
    """A folder that the walk holds open: its descriptor, the start of the
    paths below it, and the names that the walk has yet to take."""

    descriptor: int
    prefix: str
    names: list[str]


def _names(folder: int) -> list[str]:
    """Return the names in the folder `folder`, the first name last, so
    that `pop` takes the names in order."""
    return sorted(os.listdir(folder), reverse=True)


def _descend(
    folders: list[_Folder], start: str, device: int, walk: _Walk
) -> None:
    """Open each folder of the path `start` from the root folder, the one
    folder of `folders`, and append each to `folders`. List the start
    folder in `walk`, with its names to take, so that the walk goes below
    it next. A part that is missing leaves the walk empty.

    Raises
    ------
    ValueError
        `start` has a path problem, or a part of it is a link, is not a
        folder, or lies on another device.
    """
    problem = path_problem(start)
    if problem:
        raise ValueError(f'scan start {problem}')
    try:
        for part in start.split('/'):
            folder = folders[-1]
            path = f'{folder.prefix}{part}'
            _, size, inode = _entry_in(folder.descriptor, part, device)
            below = _opened(part, folder.descriptor, (device, inode))
            folders.append(_Folder(below, f'{path}/', []))
        walk.rows.append(('d', size, start))
        folders[-1].names.extend(_names(folders[-1].descriptor))
    except _Refusal as refusal:
        if str(refusal) == 'missing':
            return
        raise ValueError(f'scan start {refusal}: {escaped(path)}') from refusal
    except OSError as error:
        raise OSError(error.errno, error.strerror, path) from error


def _step(folders: list[_Folder], device: int, walk: _Walk) -> None:
    """Take the next name of the last folder of `folders` into `walk`.

    Append a listed folder to `folders`, so that the walk goes below it
    next. Close and drop the last folder when it holds no name left.

    Raises
    ------
    OSError
        A call of the system fails for a reason other than a skip. The
        error names the path below the root folder.
    ValueError
        The name is not UTF-8.
    """
    folder = folders[-1]
    if not folder.names:
        os.close(folders.pop().descriptor)
        return
    name = folder.names.pop()
    path = f'{folder.prefix}{name}'
    try:
        # The bytes of the name decide, whatever the file system encoding.
        os.fsencode(path).decode('utf-8')
    except UnicodeDecodeError as error:
        raise ValueError(f'scan path is not UTF-8: {escaped(path)}') from error
    try:
        kind, size, inode = _entry_in(folder.descriptor, name, device)
        if kind == 'd':
            below = _opened(name, folder.descriptor, (device, inode))
            # The folder joins the list before its names, so that a
            # failed list of its names still closes the folder.
            folders.append(_Folder(below, f'{path}/', []))
            folders[-1].names.extend(_names(below))
        # A folder that does not open gives no row.
        walk.rows.append((kind, size, path))
    except _Refusal as refusal:
        walk.skips.append((str(refusal), path))
    except OSError as error:
        raise OSError(error.errno, error.strerror, path) from error


def _entry_in(folder: int, name: str, device: int) -> tuple[str, int, int]:
    """Return the kind of `name` in the folder `folder`, `f` or `d`, its
    size in bytes and its inode number, by a stat that follows no link.
    Refuse an entry that the listing leaves out."""
    try:
        status = os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError as error:
        raise _Refusal('missing') from error
    except PermissionError as error:
        raise _Refusal('not readable') from error
    if S_ISLNK(status.st_mode):
        raise _Refusal('link')
    if status.st_dev != device:
        raise _Refusal('other device')
    if S_ISREG(status.st_mode):
        return 'f', status.st_size, status.st_ino
    if S_ISDIR(status.st_mode):
        return 'd', status.st_size, status.st_ino
    raise _Refusal('not a regular file')


def _opened(name: str, folder: int, identity: tuple[int, int]) -> int:
    """Return a descriptor of the folder `name` in the folder `folder`,
    open for the walk, with no link followed. Refuse a folder that is gone,
    that is no folder now, that the process cannot read, or whose device
    and inode differ from `identity`, the device and inode of its stat."""
    try:
        below = os.open(name, _FOLDER_FLAGS, dir_fd=folder)
    except FileNotFoundError as error:
        raise _Refusal('missing') from error
    except NotADirectoryError as error:
        raise _Refusal('changed') from error
    except PermissionError as error:
        raise _Refusal('not readable') from error
    except OSError as error:
        # Linux refuses a link here with ENOTDIR; another kernel can give
        # ELOOP.
        if error.errno == ELOOP:
            raise _Refusal('link') from error
        raise
    try:
        status = os.fstat(below)
        if (status.st_dev, status.st_ino) != identity:
            raise _Refusal('changed')
    except BaseException:
        os.close(below)
        raise
    return below

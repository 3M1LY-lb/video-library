"""The files that the tool reads and writes on disk."""

import os
import shutil
from codecs import BOM_UTF8
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from errno import ELOOP, ENOTEMPTY, ENXIO
from os.path import samestat
from pathlib import Path, PurePosixPath
from stat import S_ISLNK, S_ISREG
from typing import BinaryIO

from .controls import escaped
from .nfo import NFO_LIMIT
from .wholefile import FlushError, write_whole

# Each folder that a plan makes is group-writable, so each member of the
# group can add files.
FOLDER_MODE = 0o775
UTF16_MARKS = (b'\xff\xfe', b'\xfe\xff')
BYTE_ORDER_MARKS = (*UTF16_MARKS, BOM_UTF8)
_FOLDER_FLAGS = os.O_RDONLY | os.O_DIRECTORY
# The walk up needs no read permission of a folder.
_ABOVE_FLAGS = os.O_PATH | os.O_DIRECTORY | os.O_CLOEXEC
_PREVIEW = PurePosixPath('preview')
TABLE_LIMIT = 33_554_432
"""The most bytes that the read of a table, of the catalog or of a preview
file takes: 32 MiB."""
_NOT_REGULAR = 'not a regular file; a regular file'
_LINK = 'a symbolic link; put the file itself in place of the link'


def table_lines(
    path: Path,
    limit: int = TABLE_LIMIT,
    check: Callable[[os.stat_result], None] | None = None,
    folder: int | None = None,
) -> list[str]:
    """Return the lines of a table file that a command reads.

    Parameters
    ----------
    path
        A UTF-8 table, such as the listing or `plan.tsv`.
    limit
        The most bytes that the read takes.
    check
        The function that takes the status of the open file before the
        read, and raises for a file that the caller refuses.
    folder
        The descriptor of the open folder that holds the file. The read then
        opens the last name of `path` in it. By default it opens `path`.

    Returns
    -------
    list
        The lines of the file, each ended by a line feed or by the end of
        the file, without the line feed.

    Raises
    ------
    OSError
        The file cannot be read.
    ValueError
        The file is a link, is not a regular file, holds more than
        `limit` bytes, or is not UTF-8.
    """
    text = _input(path, limit, 'table', check, folder)
    # Path.read_text turns each CR and each CR LF into a LF.
    *lines, last = text.split('\n')
    return [*lines, last] if last else lines


def _input(
    path: Path,
    most: int,
    noun: str,
    check: Callable[[os.stat_result], None] | None = None,
    folder: int | None = None,
) -> str:
    """Return the UTF-8 text of the input file at `path`: a regular file
    and not a link. With `folder`, the read opens the last name of `path` in
    this open folder. The stop of a refusal names the file."""
    name = path if folder is None else Path(path.name)
    try:
        data = read_whole(name, most, noun, os.O_NOFOLLOW, check, folder)
        return _decoded(data)
    except BadFile as error:
        raise BadFile(f'bad {noun} {escaped(str(path))}: {error}') from error


def _decoded(data: bytes) -> str:
    """Return the UTF-8 text of `data`. The stop of a refusal names the
    first line that is not UTF-8."""
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError as error:
        line = data.count(b'\n', 0, error.start) + 1
        raise BadFile(
            f'line {line} is not UTF-8; save the file as UTF-8'
        ) from error


def read_whole(
    path: Path,
    most: int,
    noun: str,
    flags: int = 0,
    check: Callable[[os.stat_result], None] | None = None,
    folder: int | None = None,
) -> bytes:
    """Return the bytes of the regular file at `path`, read without a
    block. A stat refuses a file that is not regular before the open,
    and a check after the open refuses a file that changes in between.

    Parameters
    ----------
    path
        The file to read. A relative path starts at `folder`.
    most
        The largest size of the file in bytes.
    noun
        The name of the file in a stop line, such as `save file`.
    flags
        More flags of the open of the file, such as `O_NOFOLLOW`.
    check
        The function that takes the status of the open file before the
        read, and raises for a file that the caller refuses.
    folder
        The descriptor of an open folder, or None for the current folder.

    Raises
    ------
    OSError
        The stat, the open or the read of the file fails.
    BadFile
        `path` is not a regular file, is a link and `flags` hold
        `O_NOFOLLOW`, or the file holds more than `most` bytes.
    """
    with regular_file(path, flags, folder) as file:
        if check is not None:
            check(os.fstat(file.fileno()))
        data = file.read(most + 1)
    if len(data) > most:
        raise BadFile(
            f'more than {most} bytes; a {noun} of at most {most} bytes'
        )
    return data


@contextmanager
def regular_file(
    path: str | Path, flags: int = 0, folder: int | None = None
) -> Iterator[BinaryIO]:
    """Open the regular file at `path` for a binary read without a block,
    for the length of a `with` block. A stat refuses a file that is not
    regular before the open, and a check after the open refuses a file
    that changes in between.

    Parameters
    ----------
    path
        The file to open. A relative path starts at `folder`.
    flags
        More flags of the open of the file, such as `O_NOFOLLOW`.
    folder
        The descriptor of an open folder, or None for the current folder.

    Raises
    ------
    OSError
        The stat or the open of the file fails.
    NotRegular
        `path` is not a regular file.
    BadFile
        `path` is a link and `flags` hold `O_NOFOLLOW`.
    """
    mode = os.stat(
        path, dir_fd=folder, follow_symlinks=not flags & os.O_NOFOLLOW
    ).st_mode
    if S_ISLNK(mode):
        raise BadFile(_LINK)
    if not S_ISREG(mode):
        raise NotRegular(_NOT_REGULAR)
    try:
        descriptor = os.open(
            path,
            os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK | flags,
            dir_fd=folder,
        )
    except OSError as error:
        # After the stat, a link fails an open with O_NOFOLLOW with ELOOP,
        # and a socket in its place fails the open with ENXIO.
        if error.errno == ELOOP:
            raise BadFile(_LINK) from error
        if error.errno != ENXIO:
            raise
        raise NotRegular(_NOT_REGULAR) from error
    try:
        if not S_ISREG(os.fstat(descriptor).st_mode):
            raise NotRegular(_NOT_REGULAR)
        with os.fdopen(descriptor, 'rb', closefd=False) as file:
            yield file
    finally:
        os.close(descriptor)


class BadFile(ValueError):
    """A file that a read refuses before it uses the content."""


class NotRegular(BadFile):
    """A path that holds another entry than a regular file."""


def catalog_text(path: Path) -> str:
    """Return the text of the catalog file at `path`, with each CR LF
    and each CR as a line feed, as `Path.read_text` gives it.

    Raises
    ------
    OSError
        The file cannot be read.
    ValueError
        The file is a link, is not a regular file, holds more than
        `TABLE_LIMIT` bytes, or is not UTF-8.
    """
    text = _input(path, TABLE_LIMIT, 'catalog')
    return text.replace('\r\n', '\n').replace('\r', '\n')


class TextCopies:
    """Copies of the small text files of a drive, at their old paths."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def read(
        self,
        path: str,
        limit: int = NFO_LIMIT,
        size: int | None = None,
        *,
        cut: bool = False,
        encoding: str = 'utf-8',
        errors: str = 'replace',
    ) -> str:
        """Return the text of the copy of the file at the old `path`.

        Parameters
        ----------
        path
            The old path of the file.
        limit
            The most bytes that the read takes.
        size
            The listed size of the file, or None for any size.
        cut
            Whether a longer file gives the text of its first `limit`
            bytes in place of a stop. The read then ignores `size`.
        encoding
            The codec of the file, which a byte order mark overrules.
        errors
            The error handler of the decode, such as `strict`.

        Raises
        ------
        OSError
            The copy cannot be read.
        ValueError
            The path leaves the folder of the copies, a folder of the path
            is a link, lies on another device than the folder of the
            copies, or gives no permission, the copy is a link or is not a
            regular file, or `cut` is false and the copy holds more than
            `limit` bytes or its size is not `size`.
        """
        _check_inside(path, 'copies')
        copy = PurePosixPath(path)
        try:
            with (
                named(self._root / path),
                open_folder(self._root) as root,
                folder_below(root, copy.parent) as folder,
            ):
                check_search(folder, copy.parent)
                with regular_file(copy.name, os.O_NOFOLLOW, folder) as file:
                    return read_limited(
                        file,
                        path,
                        limit,
                        size,
                        cut=cut,
                        encoding=encoding,
                        errors=errors,
                    )
        except BadFile as error:
            raise BadFile(f'bad text copy {escaped(path)}: {error}') from error


@contextmanager
def named(path: Path) -> Iterator[None]:
    """Name `path` in each OSError of a `with` block. The error of a call
    by descriptor names at most 1 part of a path.

    Parameters
    ----------
    path
        The full path of the file or the folder of the block.
    """
    try:
        yield
    except OSError as error:
        raise OSError(error.errno, error.strerror, str(path)) from error


@contextmanager
def open_folder(path: Path, flags: int = 0) -> Iterator[int]:
    """Open the folder at `path`, and yield its descriptor for the length of
    a `with` block.

    Parameters
    ----------
    path
        The folder. It can be a link unless `flags` hold `O_NOFOLLOW`.
    flags
        More flags of the open.

    Raises
    ------
    OSError
        The folder does not open.
    """
    descriptor = os.open(path, _FOLDER_FLAGS | flags)
    try:
        yield descriptor
    finally:
        os.close(descriptor)


def is_folder_at(path: Path, folder: int) -> bool:
    """Return whether the folder at `path` is an open folder. A path that
    gives no folder is not.

    Parameters
    ----------
    path
        The path. It can be a link.
    folder
        The descriptor of the open folder. It stays open.

    Raises
    ------
    OSError
        Another call of the system fails.
    """
    try:
        return samestat(os.stat(path), os.fstat(folder))
    except (FileNotFoundError, NotADirectoryError):
        return False


def lies_in(folder: int, root: os.stat_result) -> bool:
    """Return whether the open folder `folder` is the upper folder `root` or
    lies below it. The test walks up from `folder` and reads no path.

    Parameters
    ----------
    folder
        The descriptor of the folder to test. It stays open.
    root
        The status of the upper folder.

    Raises
    ------
    OSError
        A call of the system fails.
    """
    descriptor = os.dup(folder)
    try:
        while not samestat(os.fstat(descriptor), root):
            below = descriptor
            descriptor = os.open('..', _ABOVE_FLAGS, dir_fd=below)
            ended = samestat(os.fstat(below), os.fstat(descriptor))
            os.close(below)
            if ended:
                return False
        return True
    finally:
        os.close(descriptor)


@contextmanager
def folder_below(root: int, path: PurePosixPath) -> Iterator[int]:
    """Open the folder at `path` below an open folder, and yield its
    descriptor for the length of a `with` block. Each folder opens by the
    descriptor of its parent, so that a swap for a link cannot lead out of
    `root`.

    Parameters
    ----------
    root
        The descriptor of the open folder. It stays open.
    path
        The relative path of the folder. An empty path gives `root`
        itself, by a descriptor of its own.

    Raises
    ------
    OSError
        A folder does not open.
    BadFile
        `path` is absolute, or holds a part `..`.
        A folder below `root` is a link, or lies on another device than
        `root`.
        A folder below `root` gives no read permission.
        `root` or a folder above the last one gives no search permission.
    """
    check_below(path)
    device = os.fstat(root).st_dev
    descriptor = os.dup(root)
    try:
        for count, part in enumerate(path.parts, start=1):
            folder = escaped('/'.join(path.parts[:count]))
            check_search(descriptor, PurePosixPath(*path.parts[: count - 1]))
            status = os.stat(part, dir_fd=descriptor, follow_symlinks=False)
            if S_ISLNK(status.st_mode):
                raise BadFile(
                    f'folder {folder} is a symbolic link; put the folder '
                    'itself in place of the link'
                )
            above = descriptor
            try:
                descriptor = os.open(
                    part, _FOLDER_FLAGS | os.O_NOFOLLOW, dir_fd=above
                )
            except PermissionError as error:
                raise BadFile(
                    f'folder {folder} does not open: {error.strerror}; give '
                    'the folder read permission'
                ) from error
            os.close(above)
            if os.fstat(descriptor).st_dev != device:
                raise other_device(folder)
        yield descriptor
    finally:
        os.close(descriptor)


def check_search(descriptor: int, folder: PurePosixPath) -> None:
    """Refuse an open folder that gives no search permission, because no
    call of the system then reaches an entry of it.

    Parameters
    ----------
    descriptor
        The descriptor of the open folder.
    folder
        The path of the folder below its root.

    Raises
    ------
    BadFile
        The folder gives no search permission.
    OSError
        A call of the system fails.
    """
    try:
        os.stat('.', dir_fd=descriptor)
    except PermissionError as error:
        raise BadFile(
            f'folder {escaped(str(folder))} is not searchable; give the '
            'folder search permission'
        ) from error


def check_below(path: PurePosixPath) -> None:
    """Refuse a relative path that leaves its root by its text alone.

    Parameters
    ----------
    path
        The path to test. The test does not read the disk.

    Raises
    ------
    BadFile
        `path` is absolute, or holds a part `..`.
    """
    if path.is_absolute() or '..' in path.parts:
        raise BadFile(
            f'path leaves the root: {escaped(str(path))}; a path below the '
            'root'
        )


def other_device(folder: str) -> BadFile:
    """Return the refusal of a folder on another device than its root.

    Parameters
    ----------
    folder
        The path of the folder below the root, in its escape form.
    """
    return BadFile(
        f'other device: {folder}; put the folder on the device of the '
        'folder above it'
    )


def missing_copy(path: str) -> ValueError:
    """Return the error of a listed file without a text copy.

    Parameters
    ----------
    path
        The old path of the file.
    """
    return ValueError(
        f'no file {escaped(path)}, or no text copy of it: copy the file from '
        'the drive to that path below the folder of --texts, or scan the '
        'drive again when it does not hold the file'
    )


def read_limited(
    stream: BinaryIO,
    path: str,
    limit: int,
    size: int | None = None,
    *,
    cut: bool = False,
    encoding: str = 'utf-8',
    errors: str = 'replace',
) -> str:
    """Return the text of a small text file from its open `stream`.

    Parameters
    ----------
    stream
        The file, open for a binary read.
    path
        The path of the file, for the stop.
    limit
        The most bytes that the read takes.
    size
        The listed size of the file, or None for any size.
    cut
        Whether a longer file gives the text of its first `limit` bytes
        in place of a stop. The read then ignores `size`.
    encoding
        The codec of a file without a byte order mark.
    errors
        The error handler of the decode, such as `strict`.

    Returns
    -------
    str
        The text: UTF-16 after a UTF-16 mark, UTF-8 after a UTF-8 mark,
        else in `encoding`. By default, each byte that does not decode
        gives U+FFFD.

    Raises
    ------
    LimitError
        The file holds more than `limit` bytes, and `cut` is false.
    ValueError
        The size of the file is not `size`, and `cut` is false.
    """
    data = stream.read(limit if cut else limit + 1)
    if len(data) > limit:
        raise LimitError(
            f'text copy over {limit} bytes: {escaped(path)}; give it a rule '
            "with action = 'keep' (it stays at its path) or 'remove' "
            '(it moves under _removed/) above each rule that fits it'
        )
    if not cut and size is not None and len(data) != size:
        raise ValueError(
            f'text copy of {len(data)} bytes, where the listing holds {size}: '
            f'{escaped(path)}; copy the file from the drive again, or scan '
            'the drive again when the file changed'
        )
    return decoded(data, encoding, errors)


def decoded(data: bytes, encoding: str, errors: str = 'replace') -> str:
    """Return the text of `data`.

    Parameters
    ----------
    data
        The bytes of a text file.
    encoding
        The codec of data without a byte order mark.
    errors
        The error handler of the decode. By default, each byte that does
        not decode gives U+FFFD.

    Returns
    -------
    str
        The text: UTF-16 after a UTF-16 mark, UTF-8 after a UTF-8 mark,
        else in `encoding`.
    """
    if data.startswith(UTF16_MARKS):
        encoding = 'utf-16'
    elif data.startswith(BOM_UTF8):
        encoding = 'utf-8'
    return data.decode(encoding, errors=errors)


class LimitError(ValueError):
    """A text file holds more bytes than the limit of its read."""


class PlanFolder:
    """The output folder of a plan, with its preview tree."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._added: list[tuple[Callable[..., None], PurePosixPath]] = []
        """A pair for each folder and file that the write adds, in order:
        the call that removes it, and its path."""

    def write(
        self,
        files: dict[str, str],
        preview: dict[str, str],
        new: bool = False,
    ) -> None:
        """Write the plan files and replace the preview tree.

        Parameters
        ----------
        files
            The text of each plan file by its path below the plan folder.
        preview
            The text of each preview file by its path below `preview`.
        new
            Whether the plan folder must not exist yet. A failed write then
            removes what it added, and the folder when it is empty. A note
            of the error names a folder that another file keeps in place.
            By default the write also takes a folder that exists.

        Raises
        ------
        FileExistsError
            `new` is true, and the plan folder exists.
        ValueError
            A path leaves the plan folder, or a folder of the preview tree
            is a link or lies on another device than the plan folder. The
            plan folder itself can be a link when it exists before the
            write. Another folder that holds an entry takes the place of
            the plan folder that the write made, or the plan folder holds
            `preview` without `plan.tsv`. Another account owns the plan
            folder that exists before the write, or its `preview` folder.
        """
        for path in [*files, *preview]:
            _check_inside(path, 'plan')
        made = self._make(new)
        try:
            self._fill(files, preview, made, new)
        except BaseException as stop:
            if new:
                self._remove_folder(stop)
            raise

    def _make(self, new: bool) -> bool:
        """Make the plan folder, and return whether this run made it. A
        folder that exists stops the run when `new` is true."""
        try:
            self._path.mkdir()
        except FileExistsError:
            if new or not self._path.is_dir():
                raise
            return False
        return True

    def _fill(
        self,
        files: dict[str, str],
        preview: dict[str, str],
        made: bool,
        new: bool,
    ) -> None:
        """Write the plan files and the preview tree into the plan folder.
        A folder that this run made opens only when no link stands in its
        place, and takes the shared folder mode before the first file. A
        failed write removes what it added when `new` is true. The stop of
        a refusal names the folder."""
        try:
            with open_folder(self._path, os.O_NOFOLLOW if made else 0) as root:
                try:
                    if made:
                        self._share(root)
                    else:
                        self._check_owner(root)
                    self._check_folders(root, preview)
                    self._check_preview(root)
                    self._write(root, files, preview)
                except BaseException:
                    if new:
                        self._remove(root)
                    raise
        except BadFile as error:
            raise BadFile(
                f'bad plan folder {escaped(str(self._path))}: {error}'
            ) from error

    def _remove_folder(self, stop: BaseException) -> None:
        """Remove the plan folder. The call keeps a folder that holds a
        file, and gives `stop` a note that says so."""
        try:
            self._path.rmdir()
        except OSError as error:
            if error.errno == ENOTEMPTY:
                stop.add_note(
                    f'note: the folder {escaped(str(self._path))} stays, '
                    'because it holds another file; give the next run a new '
                    'folder'
                )

    def _share(self, root: int) -> None:
        """Give the open plan folder `root`, which this run made, the shared
        folder mode. Raise BadFile when it holds an entry, because then it is
        not the folder that this run made."""
        if os.listdir(root):
            raise BadFile('another folder took its place; give a new folder')
        with named(self._path):
            os.fchmod(root, os.fstat(root).st_mode | FOLDER_MODE)

    def _check_owner(self, root: int) -> None:
        """Raise BadFile when another account than the one that runs the
        command owns the open plan folder `root` or its preview folder."""
        for path, noun in (
            (PurePosixPath(), 'folder'),
            (_PREVIEW, 'preview folder'),
        ):
            # The write makes a preview folder that is missing.
            with (
                suppress(FileNotFoundError, NotADirectoryError),
                named(self._path / path),
                folder_below(root, path) as folder,
            ):
                if os.fstat(folder).st_uid != os.geteuid():
                    raise BadFile(
                        f'another account owns the {noun}; give a new folder'
                    )

    def _check_folders(self, root: int, preview: dict[str, str]) -> None:
        """Raise BadFile when the preview folder, or a folder of a path of
        `preview`, is a link or lies on another device than `root`."""
        folders = [_PREVIEW, *((_PREVIEW / name).parent for name in preview)]
        for folder in dict.fromkeys(folders):
            # The write makes a folder that is missing.
            with (
                suppress(FileNotFoundError, NotADirectoryError),
                named(self._path / folder),
                folder_below(root, folder),
            ):
                pass

    def _check_preview(self, root: int) -> None:
        """Raise BadFile when the open plan folder `root` holds a preview
        folder and no `plan.tsv`, because no earlier plan then wrote that
        preview folder."""
        names = os.listdir(root)
        if 'preview' in names and 'plan.tsv' not in names:
            raise BadFile(
                'a preview folder without plan.tsv; give a new folder, or '
                'remove the preview folder'
            )

    def _write(
        self, root: int, files: dict[str, str], preview: dict[str, str]
    ) -> None:
        """Write the plan files and the preview tree below the open plan
        folder `root`. Each step walks from `root` again, so that a link
        that replaces a folder stops it.

        The old preview tree goes first, so that a write that stops between
        2 plan files leaves no preview of the earlier plan beside them.
        The removal of the old preview tree does not test the device, as
        only root or the owner of a folder can mount a disk there.
        """
        shutil.rmtree(_PREVIEW, ignore_errors=True, dir_fd=root)
        for name, text in files.items():
            self._file(root, PurePosixPath(name), text, 'plan file')
        self._folder(root, _PREVIEW)
        for name, text in preview.items():
            target = _PREVIEW / name
            for folder in reversed(target.parents[:-1]):
                self._folder(root, folder)
            self._file(root, target, text, 'preview file')

    def _folder(self, root: int, path: PurePosixPath) -> None:
        """Make the folder at `path` below `root` with the shared folder
        mode.

        The mode adds bits and does not clear any, so a new folder keeps
        the group bit of its parent folder. A folder that exists keeps its
        mode.
        """
        with named(self._path / path):
            made = True
            with folder_below(root, path.parent) as above:
                try:
                    os.mkdir(path.name, dir_fd=above)
                    self._added.append((os.rmdir, path))
                except FileExistsError:
                    made = False
            with folder_below(root, path) as folder:
                if made:
                    mode = os.fstat(folder).st_mode | FOLDER_MODE
                    os.fchmod(folder, mode)

    def _file(
        self, root: int, path: PurePosixPath, text: str, noun: str
    ) -> None:
        """Write the file at `path` below `root`. The stop at a folder in
        its place names the file, not the temporary file of the write."""
        target = self._path / path
        # A write by descriptor also makes a file whose path is too long for
        # an open by path. The lstat stops at such a path.
        with suppress(FileNotFoundError):
            os.lstat(target)
        try:
            with folder_below(root, path.parent) as folder:
                write_whole(target, text.encode(), noun, folder=folder)
                # A write that stops before its rename gets no record,
                # because the file at its name can belong to another program.
                self._added.append((os.unlink, path))
        except IsADirectoryError as error:
            raise IsADirectoryError(
                error.errno, error.strerror, str(target)
            ) from error
        except FlushError:
            self._added.append((os.unlink, path))
            raise

    def _remove(self, root: int) -> None:
        """Remove each file and folder that the write added below the open
        plan folder `root`, the last one first. A folder that holds a file
        of another program stays."""
        for remove, path in reversed(self._added):
            with (
                suppress(OSError, BadFile),
                folder_below(root, path.parent) as folder,
            ):
                remove(path.name, dir_fd=folder)


def _check_inside(path: str, place: str) -> None:
    """Raise ValueError when a relative path leaves its folder."""
    if PurePosixPath(path).is_absolute() or '..' in path.split('/'):
        raise ValueError(f'path leaves the {place}: {escaped(path)}')

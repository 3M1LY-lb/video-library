"""The writes of a file of the tool, the read of a file that takes an
append, and the checks of a JSON load."""

import os
import re
from collections.abc import Iterator
from contextlib import suppress
from errno import EISDIR, ELOOP, ENXIO
from json import dumps
from math import isfinite
from pathlib import Path
from secrets import token_hex
from stat import S_ISREG
from typing import Any, NamedTuple

from .controls import escaped
from .noreplace import rename

# A shared file is group-writable, so each member of the group of the plan
# folder can edit it.
_FILE_MODE = 0o664
_SHOWN = 40
SHOWN_PATH = 200
"""The most characters of a path or of a field in a printed line."""
_PARENT_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC
_NEW_FLAGS = (
    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
)
_REGULAR_FLAGS = os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY | os.O_CLOEXEC
_APPEND_FLAGS = os.O_WRONLY | os.O_APPEND | _REGULAR_FLAGS
_CREATE_FLAGS = _APPEND_FLAGS | os.O_CREAT | os.O_EXCL
_SURROGATE = re.compile('[\ud800-\udfff]')


def write_whole(
    path: Path,
    data: bytes,
    noun: str,
    new: bool = False,
    mode: int | None = None,
    flags: int = 0,
    folder: int | None = None,
    time_ns: int | None = None,
) -> None:
    """Write `data` to the file at `path` by a temporary file in its folder
    and a rename, so that a stop leaves the old or the new file whole.
    The new file takes the mode `mode`. Each step after the open of
    the folder works by its descriptor, so that a link that replaces a
    part of the path after that open cannot redirect a step.

    Parameters
    ----------
    path
        The file to write.
    data
        The bytes of the new file.
    noun
        The name of the file in a stop line, such as `save file`.
    new
        Whether no file may exist at `path`: the rename then refuses a
        file at `path` in the same step. By default the rename replaces
        the file.
    mode
        The mode of the new file, whatever the umask: by default the
        shared file mode.
    flags
        More flags of the open of the folder, such as `O_NOFOLLOW`.
    folder
        The descriptor of the open folder that takes the file. It stays
        open, and `path` then gives only the name of the file and the
        path in a stop line. By default the write opens the folder of
        `path`.
    time_ns
        The time of the last change that the new file gets, in
        nanoseconds. By default this is the time of the write.

    Raises
    ------
    FileExistsError
        `new` is true, and a file exists at `path`.
    FileNotFoundError
        The folder of `path` does not exist.
    OSError
        The open of the folder, a write, the rename or a flush fails. A
        failure before the rename removes the temporary file and keeps
        the old file. A failure to flush the folder comes after the
        rename as a `FlushError`, and the new file stands.
    """
    temporary = f'.{path.name}.{token_hex(8)}'
    try:
        folder = (
            os.open(path.parent, _PARENT_FLAGS | flags)
            if folder is None
            else os.dup(folder)
        )
    except FileNotFoundError as error:
        raise FileNotFoundError(
            f'no folder {escaped(str(path.parent))} for {noun} '
            f'{escaped(str(path))}'
        ) from error
    try:
        descriptor = os.open(
            temporary, _NEW_FLAGS, mode or _FILE_MODE, dir_fd=folder
        )
        try:
            with os.fdopen(descriptor, 'wb') as file:
                os.fchmod(descriptor, mode or _FILE_MODE)
                file.write(data)
                file.flush()
                if time_ns is not None:
                    os.utime(descriptor, ns=(time_ns, time_ns))
                os.fsync(descriptor)
            if new:
                rename(temporary, path.name, folder, folder)
            else:
                os.replace(
                    temporary, path.name, src_dir_fd=folder, dst_dir_fd=folder
                )
        except BaseException:
            with suppress(FileNotFoundError):
                os.unlink(temporary, dir_fd=folder)
            raise
        try:
            os.fsync(folder)
        except OSError as error:
            raise FlushError(
                f'{noun} written: {escaped(str(path))}; the flush of its '
                f'folder failed: {error}'
            ) from error
    except OSError as error:
        # A call by the folder descriptor names the file without its folder.
        if error.filename is not None:
            error.filename = str(path.parent / error.filename)
        if error.filename2 is not None:
            error.filename2 = str(path.parent / error.filename2)
        raise
    finally:
        os.close(folder)


def write_new(
    name: str, data: bytes, mode: int, folder: int, flush: bool = False
) -> None:
    """Write `data` to a new file in an open folder. The file takes no
    temporary name, so each name that the folder can hold passes, and a
    kill leaves a part of the file.

    Parameters
    ----------
    name
        The name of the file in `folder`.
    data
        The bytes of the file.
    mode
        The mode of the file, less the bits of the umask.
    folder
        The descriptor of the open folder. It stays open.
    flush
        Whether the bytes of the file are on the disk at the return.

    Raises
    ------
    FileExistsError
        An entry stands at `name`, also a link to nothing.
    OSError
        The open, a write, or the flush fails. A failed write or flush
        removes the file.
    """
    descriptor = os.open(name, _NEW_FLAGS, mode, dir_fd=folder)
    try:
        with os.fdopen(descriptor, 'wb') as file:
            file.write(data)
            if flush:
                file.flush()
                os.fsync(descriptor)
    except BaseException:
        with suppress(FileNotFoundError):
            os.unlink(name, dir_fd=folder)
        raise


class FlushError(OSError):
    """A failed flush of a folder after the rename of its new file, which
    stands."""


class FileState(NamedTuple):
    """The facts of a file that differ after another program writes it or
    puts another file in its place."""

    device: int
    inode: int
    size: int
    changed: int


def file_state(path: Path) -> FileState | None:
    """Return the state of the file at `path`, or None when the system
    gives none, as for a missing file. A link at `path` gives its own
    state."""
    try:
        return _state(os.stat(path, follow_symlinks=False))
    except OSError:
        return None


def _state(status: os.stat_result) -> FileState:
    """Return the file state in the facts that the system gives."""
    return FileState(
        status.st_dev, status.st_ino, status.st_size, status.st_ctime_ns
    )


def check_state(path: Path, noun: str, state: FileState | None) -> None:
    """Refuse the file at `path` when it does not have the state `state`.

    Parameters
    ----------
    path
        The file to test.
    noun
        The name of the file in a stop line, such as `journal`.
    state
        The state that the file must have, or None for no file.

    Raises
    ------
    ChangedTarget
        The file is missing or has another state.
    """
    found = file_state(path)
    if found != state:
        raise _changed(path, noun) if found else _missing(path, noun)


def append_flushed(
    path: Path, data: bytes, noun: str, state: FileState | None
) -> FileState:
    """Append `data` to the regular file at `path`, and flush it to disk.
    A new file takes the shared file mode, whatever the umask. The open
    follows no link at `path` and does not block.

    Parameters
    ----------
    path
        The file to append to.
    data
        The bytes to append.
    noun
        The name of the file in a stop line, such as `journal`.
    state
        The state that the file must have, or None to make a new file.

    Returns
    -------
    FileState
        The state of the file with `data` as its only new bytes.

    Raises
    ------
    BadTarget
        `path` is a link, or is not a regular file.
    ChangedTarget
        The file is missing or has another state, or `state` is None and
        `path` exists.
    OSError
        The open, the write or the flush of the file fails.
    """
    try:
        if state is None:
            descriptor = os.open(path, _CREATE_FLAGS, _FILE_MODE)
        else:
            descriptor = _open_regular(path, noun, _APPEND_FLAGS)
    except FileExistsError as error:
        raise _changed(path, noun) from error
    except FileNotFoundError as error:
        if state is None:
            raise
        raise _missing(path, noun) from error
    with os.fdopen(descriptor, 'ab') as file:
        if state is None:
            os.fchmod(descriptor, _FILE_MODE)
        elif _state(os.fstat(descriptor)) != state:
            raise _changed(path, noun)
        file.write(data)
        file.flush()
        # The next append then sees a write during the flush to disk.
        written = _state(os.fstat(descriptor))
        os.fsync(descriptor)
    # The size does not come from the file, so that the next append sees a
    # write of another program beside this one.
    size = state.size if state else 0
    return written._replace(size=size + len(data))


def _changed(path: Path, noun: str) -> 'ChangedTarget':
    """Return the stop at a file that another program changed."""
    return ChangedTarget(f'{noun} {escaped(str(path))} changed during the run')


def _missing(path: Path, noun: str) -> 'MissingTarget':
    """Return the stop at a file that is gone since the run read it."""
    return MissingTarget(f'{noun} {escaped(str(path))} is missing')


def _open_regular(path: Path, noun: str, flags: int) -> int:
    """Return a descriptor of the regular file at `path`, open by `flags`.

    Raises
    ------
    BadTarget
        `path` is a link, lies below a link loop or too many links, or is
        not a regular file.
    OSError
        The open fails for another reason.
    """
    name = f'{noun} {escaped(str(path))}'
    refusal = f'{name} is not a regular file; give a regular file'
    try:
        descriptor = os.open(path, flags)
    except OSError as error:
        if error.errno == ELOOP:
            if loop := _looped_folder(path):
                raise BadTarget(
                    f'folder {escaped(str(loop))} of {name} is a link loop '
                    f'or crosses too many links; give a {noun} path without '
                    'it'
                ) from error
            raise BadTarget(
                f'{name} is a symbolic link; put the {noun} itself in place '
                'of the link'
            ) from error
        # At an append, a folder gives EISDIR, and a FIFO without a reader
        # gives ENXIO. A socket always gives ENXIO.
        if error.errno in (EISDIR, ENXIO):
            raise BadTarget(refusal) from error
        raise
    if not S_ISREG(os.fstat(descriptor).st_mode):
        os.close(descriptor)
        raise BadTarget(refusal)
    return descriptor


def _looped_folder(path: Path) -> Path | None:
    """Return the first folder of `path` that does not open because of a
    link loop or too many links, or None."""
    for folder in reversed(path.parents):
        try:
            os.stat(folder)
        except OSError as error:
            if error.errno == ELOOP:
                return folder
    return None


def read_regular(path: Path, noun: str, most: int) -> bytes:
    """Return the bytes of the regular file at `path`. The open follows no
    link at `path` and does not block.

    Parameters
    ----------
    path
        The file to read.
    noun
        The name of the file in a stop line, such as `journal`.
    most
        The most bytes that the read takes.

    Raises
    ------
    BadTarget
        `path` is a link, lies below a link loop or too many links, or is
        not a regular file.
        The file holds more than `most` bytes.
    OSError
        The open or the read of the file fails.
    """
    descriptor = _open_regular(path, noun, os.O_RDONLY | _REGULAR_FLAGS)
    with os.fdopen(descriptor, 'rb') as file:
        data = file.read(most + 1)
    if len(data) > most:
        raise BadTarget(
            f'{noun} {escaped(str(path))} holds more than {most} bytes; '
            f'give a {noun} of at most {most} bytes'
        )
    return data


def shown(text: str, cut: int = _SHOWN) -> str:
    """Return `text` for a stop line: in the form that `escaped` gives,
    and cut to `cut` characters with `...` at the cut."""
    shown = escaped(text)
    if len(shown) <= cut:
        return shown
    return f'{shown[:cut]}...'


def members(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Return the JSON object of the members `pairs`.

    Raises
    ------
    BadMember
        A key comes 2 times, or a key or a text of its value does not
        encode as UTF-8.
    """
    members: dict[str, Any] = {}
    for key, value in pairs:
        if key in members:
            raise BadMember(
                f'member {shown(dumps(key))} 2 times; one value per member'
            )
        for text in (key, *_texts(value)):
            if _SURROGATE.search(text):
                raise BadMember(
                    f'member {shown(dumps(key))}: '
                    f'{shown(dumps(text))}; a text that encodes as UTF-8'
                )
        members[key] = value
    return members


def finite_number(text: str) -> float:
    """Return the number of the JSON number text `text`.

    Raises
    ------
    BadMember
        The number is not finite: NaN, Infinity, -Infinity, or a number
        that reads as an infinity, such as 1e999.
    """
    number = float(text)
    if not isfinite(number):
        raise BadMember(f'value {shown(text)}; a finite number')
    return number


class BadTarget(ValueError):
    """A file that an append or a read refuses, with its way out."""


class ChangedTarget(BadTarget):
    """A file that another program changed or removed during the run. The
    caller adds the way out."""


class MissingTarget(ChangedTarget):
    """A file that another program removed during the run."""


class BadMember(ValueError):
    """A member or a value of a JSON file that the load refuses."""


def _texts(value: Any) -> Iterator[str]:
    """Yield `value` when it is a text, and each text in a list `value`."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _texts(item)

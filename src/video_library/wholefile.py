"""The write of a whole file, and the checked load of a JSON file."""

import os
import re
from collections.abc import Iterator
from contextlib import suppress
from errno import ENXIO
from json import dumps
from math import isfinite
from pathlib import Path
from secrets import token_hex
from stat import S_ISREG
from typing import Any

from video_library.controls import escaped
from video_library.files import FILE_MODE
from video_library.noreplace import rename

_SHOWN = 40
_NOT_REGULAR = 'not a regular file; a regular file'
_PARENT_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC
_TEMPORARY_FLAGS = (
    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
)
_SURROGATE = re.compile('[\ud800-\udfff]')


def write_whole(
    path: Path,
    data: bytes,
    noun: str,
    new: bool = False,
    mode: int | None = None,
    flags: int = 0,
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
        rename, and the new file stands.
    """
    temporary = f'.{path.name}.{token_hex(8)}'
    try:
        folder = os.open(path.parent, _PARENT_FLAGS | flags)
    except FileNotFoundError as error:
        raise FileNotFoundError(
            f'no folder {escaped(str(path.parent))} for {noun} '
            f'{escaped(str(path))}'
        ) from error
    try:
        descriptor = os.open(
            temporary, _TEMPORARY_FLAGS, mode or FILE_MODE, dir_fd=folder
        )
        try:
            with os.fdopen(descriptor, 'wb') as file:
                os.fchmod(descriptor, mode or FILE_MODE)
                file.write(data)
                file.flush()
                os.fsync(descriptor)
            if new:
                rename(temporary, path.name, folder)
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
            raise OSError(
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


def shown(text: str, cut: int = _SHOWN) -> str:
    """Return `text` for a stop line: in the form that `escaped` gives,
    and cut to `cut` characters with `...` at the cut."""
    shown = escaped(text)
    if len(shown) <= cut:
        return shown
    return f'{shown[:cut]}...'


def read_whole(path: Path, most: int, noun: str, flags: int = 0) -> bytes:
    """Return the bytes of the regular file at `path`, read without a
    block. A stat refuses a file that is not regular before the open,
    and a check after the open refuses a file that changes in between.

    Parameters
    ----------
    path
        The file to read.
    most
        The largest size of the file in bytes.
    noun
        The name of the file in a stop line, such as `save file`.
    flags
        More flags of the open of the file, such as `O_NOFOLLOW`.

    Raises
    ------
    OSError
        The stat, the open or the read of the file fails.
    BadFile
        `path` is not a regular file, or the file holds more than
        `most` bytes.
    """
    if not S_ISREG(os.stat(path).st_mode):
        raise BadFile(_NOT_REGULAR)
    try:
        descriptor = os.open(
            path, os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK | flags
        )
    except OSError as error:
        # After the stat, a socket in its place fails the open with ENXIO.
        if error.errno != ENXIO:
            raise
        raise BadFile(_NOT_REGULAR) from error
    try:
        if not S_ISREG(os.fstat(descriptor).st_mode):
            raise BadFile(_NOT_REGULAR)
        with os.fdopen(descriptor, 'rb', closefd=False) as file:
            data = file.read(most + 1)
    finally:
        os.close(descriptor)
    if len(data) > most:
        raise BadFile(
            f'more than {most} bytes; a {noun} of at most {most} bytes'
        )
    return data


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


class BadMember(ValueError):
    """A member or a value of a JSON file that the load refuses."""


class BadFile(ValueError):
    """A JSON file that the load refuses as a file."""


def _texts(value: Any) -> Iterator[str]:
    """Yield `value` when it is a text, and each text in a list `value`."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _texts(item)

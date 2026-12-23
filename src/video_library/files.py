"""The files that the tool reads and writes on disk."""

import os
import shutil
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from errno import ELOOP, ENXIO
from pathlib import Path, PurePosixPath
from stat import S_ISLNK, S_ISREG
from typing import BinaryIO

from .controls import escaped
from .nfo import NFO_LIMIT
from .wholefile import write_whole

# The folders of a plan are group-writable, so each member of the group
# can add files.
FOLDER_MODE = 0o775
UTF16_MARKS = (b'\xff\xfe', b'\xfe\xff')
_FOLDER_FLAGS = os.O_RDONLY | os.O_DIRECTORY
TABLE_LIMIT = 33_554_432
"""The most bytes that the read of a table or of the catalog takes:
32 MiB."""
_NOT_REGULAR = 'not a regular file; a regular file'
_LINK = 'a symbolic link; put the file itself in place of the link'


def table_lines(path: Path, limit: int = TABLE_LIMIT) -> list[str]:
    """Return the lines of a table file that a command reads.

    Parameters
    ----------
    path
        A UTF-8 table, such as the listing or `plan.tsv`.
    limit
        The most bytes that the read takes.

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
    text = _input(path, limit, 'table')
    # Path.read_text turns each CR and each CR LF into a LF.
    *lines, last = text.split('\n')
    return [*lines, last] if last else lines


def _input(path: Path, most: int, noun: str) -> str:
    """Return the UTF-8 text of the input file at `path`: a regular file
    and not a link. The stop of a refusal names the file."""
    try:
        return _decoded(read_whole(path, most, noun, os.O_NOFOLLOW))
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
        `path` is not a regular file, is a link and `flags` hold
        `O_NOFOLLOW`, or the file holds more than `most` bytes.
    """
    with _regular_file(path, flags) as file:
        data = file.read(most + 1)
    if len(data) > most:
        raise BadFile(
            f'more than {most} bytes; a {noun} of at most {most} bytes'
        )
    return data


@contextmanager
def _regular_file(
    path: str | Path, flags: int = 0, folder: int | None = None
) -> Iterator[BinaryIO]:
    """Open the regular file at `path` for a binary read without a block,
    for the length of a `with` block. A stat refuses a file that is not
    regular before the open, and a check after the open refuses a file
    that changes in between. A relative `path` starts at the open folder
    `folder`, or at the current folder without one.

    Raises
    ------
    OSError
        The stat or the open of the file fails.
    BadFile
        `path` is not a regular file, or is a link and `flags` hold
        `O_NOFOLLOW`.
    """
    mode = os.stat(
        path, dir_fd=folder, follow_symlinks=not flags & os.O_NOFOLLOW
    ).st_mode
    if S_ISLNK(mode):
        raise BadFile(_LINK)
    if not S_ISREG(mode):
        raise BadFile(_NOT_REGULAR)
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
        raise BadFile(_NOT_REGULAR) from error
    try:
        if not S_ISREG(os.fstat(descriptor).st_mode):
            raise BadFile(_NOT_REGULAR)
        with os.fdopen(descriptor, 'rb', closefd=False) as file:
            yield file
    finally:
        os.close(descriptor)


class BadFile(ValueError):
    """A file that a read refuses before it uses the content."""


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

    def read(self, path: str, limit: int = NFO_LIMIT) -> str:
        """Return the text of the copy of the file at the old `path`.

        Parameters
        ----------
        path
            The old path of the file.
        limit
            The most bytes that the read takes.

        Raises
        ------
        OSError
            The copy cannot be read.
        ValueError
            The path leaves the folder of the copies, a folder of the path
            is a link or lies on another device than the folder of the
            copies, or the copy is a link, is not a regular file, or holds
            more than `limit` bytes.
        """
        _check_inside(path, 'copies')
        copy = PurePosixPath(path)
        try:
            with (
                _named(self._root / path),
                _open_folder(self._root) as root,
                folder_below(root, copy.parent) as folder,
                _regular_file(copy.name, os.O_NOFOLLOW, folder) as file,
            ):
                return read_limited(file, path, limit)
        except BadFile as error:
            raise BadFile(f'bad text copy {escaped(path)}: {error}') from error


@contextmanager
def _named(path: Path) -> Iterator[None]:
    """Name `path` in each OSError of a `with` block. The error of a call
    by descriptor names at most 1 part of a path."""
    try:
        yield
    except OSError as error:
        raise OSError(error.errno, error.strerror, str(path)) from error


@contextmanager
def _open_folder(path: Path) -> Iterator[int]:
    """Open the folder at `path`, which can be a link, and yield its
    descriptor for the length of a `with` block."""
    descriptor = os.open(path, _FOLDER_FLAGS)
    try:
        yield descriptor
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
    """
    if path.is_absolute() or '..' in path.parts:
        raise BadFile(
            f'path leaves the root: {escaped(str(path))}; a path below the '
            'root'
        )
    device = os.fstat(root).st_dev
    descriptor = os.dup(root)
    try:
        for count, part in enumerate(path.parts, start=1):
            folder = escaped('/'.join(path.parts[:count]))
            status = os.stat(part, dir_fd=descriptor, follow_symlinks=False)
            if S_ISLNK(status.st_mode):
                raise BadFile(
                    f'folder {folder} is a symbolic link; put the folder '
                    'itself in place of the link'
                )
            above = descriptor
            descriptor = os.open(
                part, _FOLDER_FLAGS | os.O_NOFOLLOW, dir_fd=above
            )
            os.close(above)
            if os.fstat(descriptor).st_dev != device:
                raise BadFile(
                    f'other device: {folder}; put the folder on the '
                    'device of the folder above it'
                )
        yield descriptor
    finally:
        os.close(descriptor)


def read_limited(stream: BinaryIO, path: str, limit: int) -> str:
    """Return the text of a small text file from its open `stream`.

    Parameters
    ----------
    stream
        The file, open for a binary read.
    path
        The path of the file, for the stop.
    limit
        The most bytes that the read takes.

    Returns
    -------
    str
        The text: UTF-16 after a UTF-16 mark, else UTF-8, with each byte
        that does not decode as U+FFFD.

    Raises
    ------
    LimitError
        The file holds more than `limit` bytes.
    """
    data = stream.read(limit + 1)
    if len(data) > limit:
        raise LimitError(
            f'text copy over {limit} bytes: {escaped(path)}; give it a rule '
            "with action = 'keep' (it stays at its path) or 'remove' "
            '(it moves under _removed/) above each rule that fits it'
        )
    encoding = 'utf-16' if data.startswith(UTF16_MARKS) else 'utf-8'
    return data.decode(encoding, errors='replace')


class LimitError(ValueError):
    """A text file holds more bytes than the limit of its read."""


class PlanFolder:
    """The output folder of a plan, with its preview tree."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def write(self, files: dict[str, str], preview: dict[str, str]) -> None:
        """Write the plan files and replace the preview tree.

        Raises
        ------
        ValueError
            A path leaves the plan folder, or a folder of the preview tree
            is a link or lies on another device than the plan folder. The
            plan folder itself can be a link.
        """
        for path in [*files, *preview]:
            _check_inside(path, 'plan')
        self._path.mkdir(exist_ok=True)
        try:
            with _open_folder(self._path) as root:
                self._check_folders(root, preview)
        except BadFile as error:
            raise BadFile(
                f'bad plan folder {escaped(str(self._path))}: {error}'
            ) from error
        self._folder(self._path)
        for name, text in files.items():
            self._file(self._path / name, text)
        shutil.rmtree(self._preview, ignore_errors=True)
        self._folder(self._preview)
        for name, text in preview.items():
            target = self._preview / name
            for folder in reversed(target.relative_to(self._path).parents):
                self._folder(self._path / folder)
            write_whole(
                target, text.encode(), 'preview file', flags=os.O_NOFOLLOW
            )

    def _check_folders(self, root: int, preview: dict[str, str]) -> None:
        """Raise BadFile when the preview folder, or a folder of a path of
        `preview`, is a link or lies on another device than `root`."""
        top = PurePosixPath('preview')
        folders = [top, *((top / name).parent for name in preview)]
        for folder in dict.fromkeys(folders):
            # The write makes a folder that is missing.
            with (
                suppress(FileNotFoundError, NotADirectoryError),
                folder_below(root, folder),
            ):
                pass

    @property
    def _preview(self) -> Path:
        """The folder of the new files that the apply step creates."""
        return self._path / 'preview'

    def _folder(self, path: Path) -> None:
        """Make one folder with the shared folder mode.

        The mode adds bits and does not clear any, so a folder keeps the
        group bit of its parent folder.
        """
        path.mkdir(exist_ok=True)
        path.chmod(path.stat().st_mode | FOLDER_MODE)

    def _file(self, path: Path, text: str) -> None:
        """Write one plan file. The stop at a folder in its place names
        the plan file, not the temporary file of the write."""
        try:
            write_whole(path, text.encode(), 'plan file')
        except IsADirectoryError as error:
            raise IsADirectoryError(
                error.errno, error.strerror, str(path)
            ) from error


def _check_inside(path: str, place: str) -> None:
    """Raise ValueError when a relative path leaves its folder."""
    if PurePosixPath(path).is_absolute() or '..' in path.split('/'):
        raise ValueError(f'path leaves the {place}: {escaped(path)}')

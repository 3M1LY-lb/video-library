"""The run of `inspect texts`: the listed text files that `plan` can read, and
the copy of each one in a new folder.
"""

import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from functools import cached_property
from pathlib import Path, PurePosixPath
from shutil import disk_usage
from stat import S_IRWXG, S_IRWXO

from .controls import quoted_if_needed
from .drive import Drive, DriveRefusal
from .files import check_below, folder_below, named
from .library import SUBTITLE_START
from .listing import CHANGED, DriveListing, ListedFile
from .nfo import NFO_LIMIT
from .paths import in_removed
from .placement import is_text_subtitle
from .wholefile import write_new

# The copies hold the titles of the library, so only the account of the run
# reads and writes them.
_FOLDER_MODE = 0o700
_FILE_MODE = 0o600
_OTHERS = S_IRWXG | S_IRWXO
# The new folder does not need read permission of its parent.
_PARENT_FLAGS = os.O_PATH | os.O_DIRECTORY


class TextCopy:
    """1 copy of the text files of a drive into a new folder, which `plan`
    reads by `--texts`.

    Parameters
    ----------
    listing
        The listed files.
    drive
        The open root folder of the listed paths.
    out
        The new folder, outside the root.
    say
        The function that prints 1 line.
    """

    def __init__(
        self,
        listing: DriveListing,
        drive: Drive,
        out: Path,
        say: Callable[[str], None],
    ) -> None:
        self._listing = listing
        self._drive = drive
        self._out = out
        self._say = say
        self._made: set[PurePosixPath] = set()
        """The folders below `out` that exist after an earlier copy."""

    def check_space(self) -> None:
        """Stop when the disk of the new folder does not have the space for
        the copies. A parent folder that is missing, is no folder, or refuses
        the permission passes, because a later step names its fault.

        Raises
        ------
        ValueError
            The copies can need more bytes than the disk has free, or the
            disk gives no count of its free bytes.
        """
        try:
            free = self._free
        except (FileNotFoundError, NotADirectoryError, PermissionError):
            return
        except OSError as error:
            raise ValueError(
                f'no count of the free space of {self._shown_parent}: '
                f'{error.strerror}; give another --out'
            ) from error
        if self._needed > free:
            raise ValueError(
                f'the copies need {self._needed} bytes, and '
                f'{self._shown_parent} has {free} free; free space, or '
                'give another --out'
            )

    @property
    def _needed(self) -> int:
        """The most bytes that the copies can hold."""
        return sum(min(file.size, _most(file.path)) for file in self._files)

    @cached_property
    def _files(self) -> list[ListedFile]:
        """The listed text files, each 1 time."""
        return [
            file
            for file in dict.fromkeys(self._listing.files)
                if _is_text(file.path) and not in_removed(file.path)
        ]  # fmt: skip

    @property
    def _free(self) -> int:
        """The free bytes of the disk of the new folder."""
        return disk_usage(self._out.parent).free

    @property
    def _shown_parent(self) -> str:
        """The path of the parent of the new folder for a printed line."""
        return quoted_if_needed(str(self._out.parent))

    def run(self) -> int:
        """Copy each text file, and print a line for each file that gets no
        copy, then the counts. Call `check_space` first, so that a fault of
        the listing stops before the folder exists.

        Returns
        -------
        int
            The count of the files without a copy.

        Raises
        ------
        OSError
            The new folder cannot be made.
        ValueError
            Another account owns the new folder or can use it, or the folder
            holds an entry or lies in the root. A write fails, or an
            interrupt from the keyboard comes during the copies.
        """
        with self._opened_parent() as parent:
            self._make_folder(parent)
            with folder_below(parent, PurePosixPath(self._out.name)) as out:
                self._check_opened(out)
                with self._unfinished():
                    refused = sum(
                        not self._copy(file, out) for file in self._files
                    )
                    root = quoted_if_needed(str(self._drive.root))
                    self._say(
                        f'text copies of {root} written to {self._shown}'
                    )
                    self._say(
                        f'copies: {len(self._files) - refused}; '
                        f'refused: {refused}'
                    )
        return refused

    @contextmanager
    def _opened_parent(self) -> Iterator[int]:
        """Open the parent of the new folder for the length of a `with`
        block. Raise ValueError when it is the root of the drive or lies
        below it."""
        with self._no_new_folder():
            parent = os.open(self._out.parent, _PARENT_FLAGS)
        try:
            with self._no_new_folder():
                self._check_outside(parent)
            yield parent
        finally:
            os.close(parent)

    @contextmanager
    def _no_new_folder(self) -> Iterator[None]:
        """Name a way out in each OSError of the `with` block."""
        try:
            yield
        except FileNotFoundError as error:
            raise FileNotFoundError(
                f'no folder {self._shown_parent} for --out; make the folder, '
                'or give another --out'
            ) from error
        except OSError as error:
            raise OSError(
                f'no new folder at {self._shown}: {error.strerror}; give '
                'another --out'
            ) from error

    def _check_outside(self, folder: int) -> None:
        """Raise ValueError when the open folder `folder` is the root of the
        drive or lies below it."""
        if self._drive.holds_folder(folder):
            raise ValueError(
                f'--out lies in the root or holds it: {self._shown}; give a '
                'folder outside the root'
            )

    @property
    def _shown(self) -> str:
        """The path of the new folder for a printed line."""
        return quoted_if_needed(str(self._out))

    def _make_folder(self, parent: int) -> None:
        """Make the new folder in its open parent."""
        with self._no_new_folder():
            os.mkdir(self._out.name, _FOLDER_MODE, dir_fd=parent)

    def _check_opened(self, out: int) -> None:
        """Raise ValueError unless only the account of the run owns and can
        use the open folder `out`, the folder is empty, and it lies outside
        the root of the drive."""
        status = os.fstat(out)
        if status.st_uid != os.geteuid() or status.st_mode & _OTHERS:
            raise ValueError(
                f'another account owns or can use the new folder {self._shown}'
                '; give a new folder for --out'
            )
        if os.listdir(out):
            raise ValueError(
                f'another folder took the place of --out: {self._shown}; '
                'give a new folder'
            )
        with named(self._out):
            self._check_outside(out)

    @contextmanager
    def _unfinished(self) -> Iterator[None]:
        """Give each stop of the `with` block as a ValueError that names the
        new folder, because the next run stops at it."""
        way = f'remove {self._shown}, then run the command again'
        try:
            yield
        except KeyboardInterrupt as stop:
            raise ValueError(
                f'an interrupt from the keyboard; {way}'
            ) from stop
        except (OSError, ValueError) as error:
            raise ValueError(f'{error}; {way}') from error

    def _copy(self, file: ListedFile, out: int) -> bool:
        """Copy 1 file into the open folder `out`, and return True. For a
        file that gives no copy, print the cause and return False."""
        try:
            data = self._data(file)
        except _NoCopy as cause:
            self._say(f'refused: {quoted_if_needed(file.path)}: {cause}')
            return False
        self._write(PurePosixPath(file.path), data, out)
        return True

    def _data(self, file: ListedFile) -> bytes:
        """Return the bytes of the copy of 1 file: the start of a subtitle,
        and each byte of another file. Raise _NoCopy when the drive or
        `_check` refuses the file, or when the read gives another count of
        bytes than the listing."""
        most = _most(file.path)
        try:
            self._check(file)
            data = self._drive.content(file.path, most)
        except DriveRefusal as refusal:
            raise _NoCopy(str(refusal)) from refusal
        except OSError as error:
            raise _NoCopy(error.strerror) from error
        if len(data) != min(file.size, most):
            raise _NoCopy(CHANGED)
        return data

    def _check(self, file: ListedFile) -> None:
        """Raise _NoCopy, before any read of a file, when the file is
        missing, does not have its listed size, lies on another device than
        the root, or passes the limit of `plan`."""
        entry = self._drive.entry(file.path)
        if entry is None or entry.size != file.size:
            raise _NoCopy(CHANGED)
        if entry.other_device:
            raise _NoCopy(
                'on another device than the root; put the file on the device '
                'of the root, then run the command again'
            )
        if entry.size > NFO_LIMIT and not is_text_subtitle(file.path):
            raise _NoCopy(f'more than {NFO_LIMIT} bytes, the most of a copy')

    def _write(self, path: PurePosixPath, data: bytes, out: int) -> None:
        """Write the copy at `path` below the open folder `out`. Each step
        walks from `out`, so that a link in place of a folder stops it."""
        check_below(path)
        with named(self._out / path):
            for folder in reversed(path.parents[:-1]):
                if folder in self._made:
                    continue
                with (
                    folder_below(out, folder.parent) as above,
                    suppress(FileExistsError),
                ):
                    os.mkdir(folder.name, _FOLDER_MODE, dir_fd=above)
                self._made.add(folder)
            with folder_below(out, path.parent) as folder:
                write_new(path.name, data, _FILE_MODE, folder)


class _NoCopy(Exception):
    """A listed file that gives no copy. The message is the cause."""


def _is_text(path: str) -> bool:
    """Return whether `plan` can read the text copy of a listed file without
    a rule for release notes: an INFO.yaml, an `.nfo` file, or a subtitle
    that can be an ASS script."""
    return (
        path.rpartition('/')[2] == 'INFO.yaml'
        or path.lower().endswith('.nfo')
        or is_text_subtitle(path)
    )


def _most(path: str) -> int:
    """Return the most bytes of the copy of a listed file."""
    return SUBTITLE_START if is_text_subtitle(path) else NFO_LIMIT

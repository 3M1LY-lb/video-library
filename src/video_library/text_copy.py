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
from .files import check_below, folder_below, named, open_folder
from .library import SUBTITLE_START
from .listing import DriveListing, ListedFile
from .nfo import NFO_LIMIT
from .paths import in_removed
from .placement import is_text_subtitle
from .wholefile import write_new

# The copies hold the titles of the library, so only the account of the run
# reads and writes them.
_FOLDER_MODE = 0o700
_FILE_MODE = 0o600
_OTHERS = S_IRWXG | S_IRWXO
_CHANGED = 'changed since the listing; make a new listing'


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
        the copies. A parent folder that gives no count passes, because a
        later step names its fault.

        Raises
        ------
        ValueError
            The copies can need more bytes than the disk has free.
        """
        raise NotImplementedError

    @property
    def _needed(self) -> int:
        """The most bytes that the copies can hold."""
        raise NotImplementedError

    @cached_property
    def _files(self) -> list[ListedFile]:
        """The listed text files, each 1 time."""
        raise NotImplementedError

    @property
    def _free(self) -> int:
        """The free bytes of the disk of the new folder."""
        raise NotImplementedError

    @property
    def _shown_parent(self) -> str:
        """The path of the parent of the new folder for a printed line."""
        raise NotImplementedError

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
            holds an entry. A write fails, or an interrupt from the keyboard
            comes during the copies.
        """
        raise NotImplementedError

    def _make_folder(self) -> None:
        """Make the new folder. The error of a failure names a way out."""
        raise NotImplementedError

    @property
    def _shown(self) -> str:
        """The path of the new folder for a printed line."""
        raise NotImplementedError

    def _check_opened(self, out: int) -> None:
        """Raise ValueError unless only the account of the run owns and can
        use the open folder `out`, and the folder is empty."""
        raise NotImplementedError

    @contextmanager
    def _unfinished(self) -> Iterator[None]:
        """Give each stop of the `with` block as a ValueError that names the
        new folder, because the next run stops at it."""
        raise NotImplementedError

    def _copy(self, file: ListedFile, out: int) -> bool:
        """Copy 1 file into the open folder `out`, and return True. For a
        file that gives no copy, print the cause and return False."""
        raise NotImplementedError

    def _data(self, file: ListedFile) -> bytes:
        """Return the bytes of the copy of 1 file: the start of a subtitle,
        and each byte of another file. Raise _NoCopy when the drive or
        `_check` refuses the file, or when the read gives another count of
        bytes than the listing."""
        raise NotImplementedError

    def _check(self, file: ListedFile) -> None:
        """Raise _NoCopy, before any read of a file, when the file is
        missing, does not have its listed size, lies on another device than
        the root, or passes the limit of `plan`."""
        raise NotImplementedError

    def _write(self, path: PurePosixPath, data: bytes, out: int) -> None:
        """Write the copy at `path` below the open folder `out`. Each step
        walks from `out`, so that a link in place of a folder stops it."""
        raise NotImplementedError


class _NoCopy(Exception):
    """A listed file that gives no copy. The message is the cause."""


def _is_text(path: str) -> bool:
    """Return whether `plan` can read the text copy of a listed file without
    a rule for release notes: an INFO.yaml, an `.nfo` file, or a subtitle
    that can be an ASS script."""
    raise NotImplementedError


def _most(path: str) -> int:
    """Return the most bytes of the copy of a listed file."""
    raise NotImplementedError

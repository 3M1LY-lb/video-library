"""The library root of a drive run, and the rules of each read below it: a
path stays below the root, follows no symbolic link, and stays on the
device of the root.
"""

from pathlib import Path
from typing import NamedTuple, Self


class Drive:
    """The library root of one run, open for the length of a `with` block.

    Each read walks from the open root to its path, one folder at a time,
    and changes nothing.

    Parameters
    ----------
    root
        The root folder. Only the caller names it, so it can be a link.
    """

    def __init__(self, root: Path) -> None:
        self.root = root

    def __enter__(self) -> Self:
        """Open the root folder for the reads.

        Raises
        ------
        DriveRefusal
            The root does not open.
        """
        raise NotImplementedError

    def __exit__(self, *_: object) -> None:
        """Close the root folder. A later read raises AttributeError."""
        raise NotImplementedError

    @property
    def writable(self) -> bool:
        """Whether this process can write to the root folder."""
        raise NotImplementedError

    def refusal(self, path: str) -> str:
        """Return why a run must not use a path, or ''.

        Parameters
        ----------
        path
            A path relative to the root. It does not have to exist.

        Raises
        ------
        OSError
            A call of the system fails.
        """
        raise NotImplementedError

    def entry(self, path: str) -> 'DriveEntry | None':
        """Return the facts of the file or folder at a path, or None when
        the path or a folder of it is missing.

        Parameters
        ----------
        path
            A path relative to the root.

        Raises
        ------
        DriveRefusal
            The path leaves the root, it or a folder of it is a symbolic
            link, or a folder lies on another device than the root.
            A folder of the path gives no read permission.
        OSError
            A call of the system fails.
        """
        raise NotImplementedError

    @property
    def _device(self) -> int:
        """The device of the open root folder."""
        raise NotImplementedError

    def names(self, folder: str) -> list[str]:
        """Return the name of each entry of a folder.

        Parameters
        ----------
        folder
            The path of the folder, relative to the root.

        Raises
        ------
        DriveRefusal
            As for `entry`.
        OSError
            The folder does not open.
        """
        raise NotImplementedError

    def content(self, path: str, most: int) -> bytes:
        """Return the first bytes of a regular file.

        Parameters
        ----------
        path
            The path of the file, relative to the root.
        most
            The most bytes that the read takes.

        Raises
        ------
        DriveRefusal
            As for `entry`, or the path holds no regular file.
        OSError
            The file does not open, or the read fails.
        """
        raise NotImplementedError

    def holds(self, path: Path) -> bool:
        """Return whether a path of the tool lies in the root, after each
        link of both resolves.

        Parameters
        ----------
        path
            A path of the disk, such as the path of the journal.
        """
        raise NotImplementedError


class DriveRefusal(Exception):
    """The drive refuses its root or a path. The message names the path and
    a way out."""


class DriveEntry(NamedTuple):
    """The facts of one file or folder of the drive."""

    is_file: bool
    is_folder: bool
    size: int
    other_device: bool

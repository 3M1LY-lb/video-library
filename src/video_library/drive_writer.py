"""The changes of a drive in a real run."""

from collections.abc import Iterator
from contextlib import contextmanager

from .drive import Drive
from .journal import Journal


class DriveWriter:
    """The object that changes the drive of one real run.

    Parameters
    ----------
    drive
        The open drive of the run.
    journal
        The journal of the run.
    """

    def __init__(self, drive: Drive, journal: Journal) -> None:
        self._drive = drive
        self._journal = journal

    def prove(self) -> None:
        """Prove that a rename under the root refuses to replace a file.

        The proof renames only two scratch files of its own.

        Raises
        ------
        RunStopped
            The rename replaces the file or fails.
        DriveRefusal
            The root is no longer the folder that the run opened.
        JournalError
            The journal is missing or changed since the run read it.
        OSError
            The root takes no scratch file.
        """
        raise NotImplementedError

    @contextmanager
    def _scratch_file(self, root: int) -> Iterator[str]:
        """Make an empty scratch file in the open root, give its name, and
        remove it after the `with` block."""
        raise NotImplementedError


def _probe_failure(first: str, second: str, root: int) -> str:
    """Return why a rename of `first` onto `second`, both in the open root,
    did not refuse.

    The text is empty when the rename refuses.
    """
    raise NotImplementedError

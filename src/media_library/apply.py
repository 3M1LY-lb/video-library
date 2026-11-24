"""Apply an approved plan to a drive, and undo or verify the result.

A real run moves each file with a rename on one filesystem that never
replaces a target. It removes only the files and folders that a run made,
and the delete rows only in `delete`. It changes no mode and no owner. A
journal outside the drive records each step before and after it runs.
"""

from collections.abc import Iterator
from pathlib import Path

from media_library.journal import Journal
from media_library.library import Row


class RunStopped(Exception):
    """A real run stopped before a step that it must not take."""


class DriveRun:
    """One run of the rows of an approved plan against a drive root."""

    def __init__(
        self,
        root: Path,
        rows: list[Row],
        sizes: dict[str, int],
        preview: Path,
        journal: Path,
        scope: str = '',
    ) -> None:
        self._root = root
        self._rows = rows
        self._sizes = sizes
        self._preview = preview
        self._journal = Journal(journal)
        self._scope = scope

    @property
    def step_count(self) -> int:
        """The number of steps of this run."""
        raise NotImplementedError

    @property
    def failures(self) -> list[str]:
        """Each preflight failure of the steps of this run."""
        raise NotImplementedError

    def apply(self, real: bool) -> Iterator[str]:
        """Take the steps of this run, or only list them in a dry run.

        Yields
        ------
        str
            The line of each step, after the step.

        Raises
        ------
        RunStopped
            The journal cannot serve the run, or a step meets an open
            ruling, a path outside the root, or an existing new path.
        """
        raise NotImplementedError

    @property
    def deletions(self) -> list[str]:
        """One line per delete row: its size on the drive, or its failure.

        Raises
        ------
        RunStopped
            The journal cannot serve the run.
        """
        raise NotImplementedError

    @property
    def delete_failures(self) -> list[str]:
        """Each failure of a delete row."""
        raise NotImplementedError

    def delete(self) -> Iterator[str]:
        """Delete the files of the delete rows, after a check of each row.

        Yields
        ------
        str
            The line of each deleted file, after the delete.

        Raises
        ------
        RunStopped
            The journal cannot serve the run, or a delete row fails the
            check.
        """
        raise NotImplementedError

    def undo(self, real: bool) -> Iterator[str]:
        """Reverse the done steps of the journal in reverse order.

        Yields
        ------
        str
            The line of each done step, after its reversal.

        Raises
        ------
        RunStopped
            The journal cannot serve the run, or an old path exists.
        """
        raise NotImplementedError

    @property
    def done_count(self) -> int:
        """The number of done rows that verify checks."""
        raise NotImplementedError

    @property
    def verify_problems(self) -> list[str]:
        """Each done step whose result is not on the drive.

        Raises
        ------
        RunStopped
            The journal cannot serve the run.
        """
        raise NotImplementedError

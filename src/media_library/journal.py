"""The journal of the runs against a drive.

Each line holds a state, an action, an old path and a new path, separated
by tabs. A run appends a line before a step and a line after it, and
flushes each line to disk.
"""

from pathlib import Path
from typing import NamedTuple

from media_library.library import Row


class JournalError(Exception):
    """A line of the journal is not a complete entry."""


class Entry(NamedTuple):
    number: int
    state: str
    row: Row


class Journal:
    """The journal file of the runs against one drive."""

    def __init__(self, path: Path) -> None:
        self.path = path

    @property
    def entries(self) -> list[Entry]:
        """Each entry of the journal, in file order.

        Raises
        ------
        JournalError
            A line is torn or malformed.
        """
        raise NotImplementedError

    def record(self, state: str, row: Row) -> None:
        """Append one entry and flush it to disk.

        Raises
        ------
        JournalError
            A line of the journal is torn or malformed: the entry is not
            appended.
        """
        raise NotImplementedError

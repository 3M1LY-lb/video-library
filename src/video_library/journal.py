"""The journal of the runs against a drive.

Each line holds a state, an action, an old path and a new path, separated
by tabs. A run appends a line before a step and a line after it, and
flushes each line to disk.
"""

from pathlib import Path
from typing import NamedTuple

from .library import Row
from .wholefile import BadTarget, append_flushed

STATES = frozenset(('start', 'done', 'undo', 'undone'))
ACTIONS = frozenset(('move', 'remove', 'create', 'rmdir', 'delete', 'mkdir'))


class JournalError(Exception):
    """A line of the journal is not a complete entry, or the journal is
    not a file that takes an append."""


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
        *lines, tail = self._data.split(b'\n')
        if tail:
            raise JournalError(
                f'journal line {len(lines) + 1} has no line end: '
                f'{_text(tail)!r}; journal {self.path}'
            )
        return [
            _entry(number, line, self.path)
            for number, line in enumerate(lines, start=1)
        ]

    def record(self, state: str, row: Row) -> None:
        """Append one entry and flush it to disk.

        Raises
        ------
        JournalError
            A line of the journal is torn or malformed, or the journal is
            a link or not a regular file: the entry is not appended.
        """
        entry = Entry(len(self.entries) + 1, state, row)
        try:
            append_flushed(self.path, _line(entry), 'journal')
        except BadTarget as error:
            raise JournalError(str(error)) from error

    @property
    def _data(self) -> bytes:
        """The bytes of the journal file: none before the first entry."""
        if not self.path.exists():
            return b''
        return self.path.read_bytes()


def _entry(number: int, line: bytes, journal: Path) -> Entry:
    """Return the entry of one journal line.

    Raises
    ------
    JournalError
        The line does not hold a known state, a known action and two paths.
    """
    try:
        state, action, old, new = line.decode('utf-8').split('\t')
    except ValueError as error:
        raise JournalError(
            f'journal line {number} is malformed: {_text(line)!r}; '
            f'journal {journal}'
        ) from error
    if state not in STATES or action not in ACTIONS:
        raise JournalError(
            f'journal line {number} is malformed: {_text(line)!r}; '
            f'journal {journal}'
        )
    return Entry(number, state, Row(action, old, new, ''))


def _line(entry: Entry) -> bytes:
    """Return the journal line of one entry."""
    fields = (entry.state, entry.row.action, entry.row.old, entry.row.new)
    return ('\t'.join(fields) + '\n').encode()


def _text(data: bytes) -> str:
    """Return journal bytes as text, with a mark for each bad byte."""
    return data.decode('utf-8', errors='replace')

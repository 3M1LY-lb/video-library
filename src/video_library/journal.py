"""The journal of the runs against a drive.

Each line holds a state, an action, an old path and a new path, separated
by tabs. A run appends a line before a step and a line after it, and
flushes each line to disk.
"""

from functools import cached_property
from pathlib import Path
from typing import NamedTuple

from .library import Row
from .wholefile import (
    SHOWN_PATH,
    BadTarget,
    ChangedTarget,
    FileState,
    MissingTarget,
    append_flushed,
    check_state,
    file_state,
    read_regular,
    shown,
)

STATES = frozenset(('start', 'done', 'undo', 'undone'))
ACTIONS = frozenset(('move', 'remove', 'create', 'rmdir', 'delete', 'mkdir'))
_LIMIT = 268_435_456
"""The most bytes that the read of the journal takes: 256 MiB. That is 8
times the limit of a plan table, and 1 row gives at most 4 lines of its
own."""


class JournalError(Exception):
    """A line of the journal is not a complete entry, or the journal is a
    link, lies below a link loop or too many links, is not a regular file,
    or is too large."""


class Entry(NamedTuple):
    number: int
    state: str
    row: Row


class Journal:
    """The journal file of the runs against one drive.

    The first use of `entries` reads the file. `record` then extends both,
    so that a run reads the file 1 time. `record` refuses a file that
    another program changed after that read.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self._state: FileState | None = None

    @cached_property
    def entries(self) -> list[Entry]:
        """Each entry of the journal, in file order.

        Raises
        ------
        JournalError
            A line is torn or malformed, or the journal is a link, lies
            below a link loop or too many links, is not a regular file, or
            holds more than `_LIMIT` bytes.
        """
        # A change during the read then stops the next append.
        self._state = file_state(self.path)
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
            a link, is not a regular file, or is missing or changed since
            the run read it: the entry is not appended.
        """
        # The first use of the entries reads the file before the append.
        entry = Entry(len(self.entries) + 1, state, row)
        try:
            self._state = append_flushed(
                self.path, _line(entry), 'journal', self._state
            )
        except ChangedTarget as error:
            raise JournalError(f'{error}; {self._way_out(error)}') from error
        except BadTarget as error:
            raise JournalError(str(error)) from error
        self.entries.append(entry)

    def check(self) -> None:
        """Test that the file is still the one that the run read and
        extended.

        Raises
        ------
        JournalError
            The journal is missing or changed since the run read it.
        """
        try:
            check_state(self.path, 'journal', self._state)
        except ChangedTarget as error:
            raise JournalError(f'{error}; {self._way_out(error)}') from error

    @property
    def _data(self) -> bytes:
        """The bytes of the journal file: none before the first entry."""
        try:
            return read_regular(self.path, 'journal', _LIMIT)
        except (FileNotFoundError, NotADirectoryError):
            return b''
        except BadTarget as error:
            raise JournalError(str(error)) from error

    def _way_out(self, error: ChangedTarget) -> str:
        """Return the way out at a changed or missing file, with the facts
        that test a restored file: the count of the lines and the last line.
        The new lines of another run are the record of its steps."""
        stop = 'stop each other program that writes it'
        if not self.entries:
            return (
                f'the run holds no line of it; {stop}, then run the command '
                'again'
            )
        last = _text(_line(self.entries[-1])).removesuffix('\n')
        first_case = (
            'leave the file as it is when another run of this tool wrote the '
            'new lines, else '
        )
        if isinstance(error, MissingTarget):
            first_case = ''
        return (
            f'{stop}, {first_case}put back the lines that the run read and '
            f'wrote, and no other line (count: {len(self.entries)}, last line: '
            f'{shown(last, SHOWN_PATH)}), then run the command again'
        )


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

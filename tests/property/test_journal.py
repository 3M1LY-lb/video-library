"""Property of the journal state of a run, on drawn journals of a small
plan."""

from pathlib import Path
from unittest import TestCase

from hypothesis import given
from hypothesis import strategies as st

from tests.integration.test_apply import entry_line
from tests.property.tool import work_folder
from video_library.apply import DriveRun, Row
from video_library.drive import Drive
from video_library.journal import Entry, Journal, JournalError, _entry, _text

ROWS = [
    Row('move', 'in/film.x.mkv', 'movies/film.x.mkv', ''),
    Row('create', '', 'movies/INFO.yaml', ''),
    Row('delete', 'bad/film.x', '', ''),
    Row('rmdir', 'in', '', ''),
]
STEPS = [Row('mkdir', '', 'movies', ''), *ROWS]
# A stop before the second line of a step gives its first line 2 times.
NEXT_STATES = {
    '': ('start',),
    'start': ('start', 'done'),
    'done': ('undo',),
    'undo': ('undo', 'undone'),
    'undone': ('start',),
}


@st.composite
def journal_lines(draw: st.DrawFn) -> list[tuple[str, Row]]:
    """Draw the lines of a journal, each state after one that allows it."""
    states = dict.fromkeys(STEPS, '')
    lines = []
    for row in draw(st.lists(st.sampled_from(STEPS), max_size=16)):
        states[row] = draw(st.sampled_from(NEXT_STATES[states[row]]))
        lines.append((states[row], row))
    return lines


def library(root: Path) -> Drive:
    """Make an empty library folder, and return its drive."""
    root.mkdir()
    return Drive(root)


class ReadEachTime(Journal):
    """A journal that reads its file again for each question."""

    @property
    def entries(self) -> list[Entry]:
        """Each entry of the file, in file order."""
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


def answers(run: DriveRun) -> list[object]:
    """Return the answer to each question that `apply`, `undo`, `delete`
    and `verify` ask the journal."""
    return [
        run._journal.entries,
        run._journal_failures,
        run._states,
        run._leftovers,
        run._undo_rows,
        [run._deleted(row) for row in run._delete_rows],
        run.done_count,
        run.verify_problems,
    ]


class JournalTests(TestCase):
    """Property tests for video_library.journal.Journal."""

    @given(journal_lines(), st.data())
    def test_entries(
        t, lines: list[tuple[str, Row]], data: st.DataObject
    ) -> None:
        """A run that appends lines answers each question as a run that
        reads the file again."""
        held = data.draw(st.integers(0, len(lines)), 'lines before the run')
        with work_folder() as work, library(work / 'library') as drive:
            path = work / 'journal'
            path.write_text(
                ''.join(entry_line(*line) for line in lines[:held])
            )
            run = DriveRun(drive, ROWS, {}, work / 'preview', path)
            other = DriveRun(drive, ROWS, {}, work / 'preview', path)
            other._journal = ReadEachTime(path)

            t.assertEqual(answers(run), answers(other))
            for state, row in lines[held:]:
                run._journal.record(state, row)
                t.assertEqual(answers(run), answers(other))

    @given(journal_lines(), st.sampled_from(STEPS), st.data())
    def test_entries_torn(
        t, lines: list[tuple[str, Row]], row: Row, data: st.DataObject
    ) -> None:
        """A torn last line gives the stop of a run that reads the file
        again."""
        last = entry_line('start', row)
        size = data.draw(st.integers(1, len(last) - 1), 'size of the tail')
        with work_folder() as work:
            path = work / 'journal'
            whole = ''.join(entry_line(*line) for line in lines)
            path.write_text(whole + last[:size])

            with t.assertRaises(JournalError) as expected:
                _ = ReadEachTime(path).entries
            with t.assertRaises(JournalError) as caught:
                _ = Journal(path).entries

            t.assertEqual(str(caught.exception), str(expected.exception))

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
from video_library.journal import Journal, JournalError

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


def library(root: Path, has_folder: bool) -> Drive:
    """Make a library folder without files, and return its drive.

    `has_folder` adds the folder of the deleted file."""
    root.mkdir()
    if has_folder:
        (root / ROWS[2].old).parent.mkdir()
    return Drive(root)


def model(lines: list[tuple[str, Row]], has_folder: bool) -> list[object]:
    """Return the answers that journal `lines` give on a drive without files.

    There a started removal shows its result, and so does the started
    reversal of a new folder or a new file. A started delete shows it only
    when the drive has the folder of the file."""
    removals = ('rmdir', 'delete') if has_folder else ('rmdir',)
    deleted = ('start', 'done') if has_folder else ('done',)
    numbers = {row: number for number, (_, row) in enumerate(lines)}
    last = [lines[number] for number in sorted(numbers.values())]
    states = {row: state for state, row in last}
    done = [row for state, row in last if state == 'done']
    created = states.get(ROWS[1]) == 'start'
    return [
        [(number, *line) for number, line in enumerate(lines, start=1)],
        [],
        states,
        ['movies/.INFO.yaml.video-library-partial'] if created else [],
        [
            row
            for state, row in reversed(last)
                if state == 'done'
                or (state == 'start' and row.action in removals)
                or (state == 'undo' and row.action not in ('mkdir', 'create'))
        ],
        [states.get(ROWS[2]) in deleted],
        sum(row.action != 'mkdir' for row in done),
        [
            f'new path missing: {row.new}'
            for row in done
                if row.action in ('move', 'create')
        ],
    ]  # fmt: skip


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
        """A run answers each question from the lines that it read and the
        lines that it appended."""
        held = data.draw(st.integers(0, len(lines)), 'lines before the run')
        has_folder = data.draw(st.booleans(), 'folder of the deleted file')
        with (
            work_folder() as work,
            library(work / 'library', has_folder) as drive,
        ):
            path = work / 'journal'
            path.write_text(
                ''.join(entry_line(*line) for line in lines[:held])
            )
            run = DriveRun(drive, ROWS, {}, work / 'preview', path)

            ret = answers(run)

            t.assertEqual(ret, model(lines[:held], has_folder))
            # Each line needs the entries of the lines before it.
            for count, line in enumerate(lines[held:], start=held + 1):
                run._journal.record(*line)
                ret = answers(run)
                t.assertEqual(ret, model(lines[:count], has_folder))

    @given(journal_lines(), st.sampled_from(STEPS), st.data())
    def test_entries_torn(
        t, lines: list[tuple[str, Row]], row: Row, data: st.DataObject
    ) -> None:
        """A journal with a torn last line stops the run, and the stop names
        the line."""
        last = entry_line('start', row)
        size = data.draw(st.integers(1, len(last) - 1), 'size of the tail')
        with work_folder() as work:
            path = work / 'journal'
            whole = ''.join(entry_line(*line) for line in lines)
            path.write_text(whole + last[:size])

            with t.assertRaises(JournalError) as caught:
                _ = Journal(path).entries

            t.assertEqual(
                str(caught.exception),
                f'journal line {len(lines) + 1} has no line end: '
                f'{last[:size]!r}; journal {path}',
            )

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from video_library.journal import Journal, JournalError
from video_library.library import Row
from video_library.wholefile import read_regular

ROW = Row('move', 'in/film.x', 'movies/film.x', '')


def journal_changed(journal: Path, held: str) -> str:
    """Return the stop at a `journal` that another program changed, in a run
    that holds the lines `held`."""
    first_case = (
        'leave the file as it is when another run of this tool wrote the new '
        'lines, else '
    )
    return (
        f'journal {journal} changed during the run; '
        f'{way_out(held, first_case)}'
    )


def journal_missing(journal: Path, held: str) -> str:
    """Return the stop at a `journal` that is gone, in a run that holds the
    lines `held`."""
    return f'journal {journal} is missing; {way_out(held)}'


def way_out(held: str, first_case: str = '') -> str:
    """Return the way out of a run that holds the lines `held`, with the
    text `first_case` before the step that puts them back."""
    if not held:
        return (
            'the run holds no line of it; stop each other program that '
            'writes it, then run the command again'
        )
    lines = held.splitlines()
    last = lines[-1].replace('\t', '\\t')
    return (
        f'stop each other program that writes it, {first_case}put back the '
        'lines that the run read and wrote, and no other line '
        f'(count: {len(lines)}, last line: {last}), then run the command again'
    )


class JournalTests(TestCase):
    """Integration tests for video_library.journal.Journal."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.folder = Path(folder.name)
        t.journal = Journal(t.folder / 'journal.tsv')

    def test_entries(t) -> None:
        with t.subTest('no entry before the first record'):
            ret = t.journal.entries
            t.assertEqual(ret, [])

        with t.subTest('refuses a link'):
            (t.folder / 'other.tsv').write_text('done\tmove\ta\tb\n')
            t.journal.path.symlink_to(t.folder / 'other.tsv')

            with t.assertRaises(JournalError) as caught:
                _ = Journal(t.journal.path).entries

            t.assertEqual(
                str(caught.exception),
                f'journal {t.journal.path} is a symbolic link; put the '
                'journal itself in place of the link',
            )

        for path in (t.folder, Path('/dev/null')):
            with t.subTest('refuses a file that is not regular', path=path):
                with t.assertRaises(JournalError) as caught:
                    _ = Journal(path).entries

                t.assertEqual(
                    str(caught.exception),
                    f'journal {path} is not a regular file; give a regular '
                    'file',
                )

    def test_record(t) -> None:
        path = t.journal.path
        line = 'start\tmove\tin/film.x\tmovies/film.x\n'
        with t.subTest('extends the entries and the file'):
            t.journal.record('start', ROW)
            t.journal.record('start', ROW)

            t.assertEqual(path.read_text(), line * 2)
            t.assertEqual(
                t.journal.entries, [(1, 'start', ROW), (2, 'start', ROW)]
            )

    def test_record_changed_file(t) -> None:
        path = t.journal.path
        line = 'start\tmove\tin/film.x\tmovies/film.x\n'
        other = line.replace('film.x', 'film.y')

        def replace() -> None:
            copy = path.with_name('copy')
            copy.write_text(line)
            copy.rename(path)

        def edit() -> None:
            held = path.stat().st_ctime_ns
            # The clock of the disk can give 2 writes the same time.
            while path.stat().st_ctime_ns == held:
                path.write_text(other)

        for name, before, change, after in (
            ('a line of another program', line,
             lambda: path.write_text(line + other), line + other),
            ('an edit of the same size', line, edit, other),
            ('another file of the same content', line, replace, line),
            ('a new file', None, lambda: path.write_text(other), other),
        ):  # fmt: skip
            with t.subTest(name):
                path.unlink(missing_ok=True)
                if before is not None:
                    path.write_text(before)
                journal = Journal(path)
                _ = journal.entries
                change()

                with t.assertRaises(JournalError) as caught:
                    journal.record('done', ROW)

                t.assertEqual(
                    str(caught.exception), journal_changed(path, before or '')
                )
                t.assertEqual(path.read_text(), after)

        with t.subTest('a line of another program during the read'):
            path.write_text(line)
            journal = Journal(path)

            def read_then_add(*arguments: object) -> bytes:
                data = read_regular(*arguments)
                path.write_text(line + other)
                return data

            with patch(
                'video_library.journal.read_regular',
                autospec=True,
                side_effect=read_then_add,
            ):
                _ = journal.entries

            with t.assertRaises(JournalError) as caught:
                journal.record('done', ROW)

            t.assertEqual(str(caught.exception), journal_changed(path, line))
            t.assertEqual(path.read_text(), line + other)

        with t.subTest('a file that is gone'):
            journal = Journal(path)
            _ = journal.entries
            path.unlink()

            with t.assertRaises(JournalError) as caught:
                journal.record('done', ROW)

            t.assertEqual(
                str(caught.exception), journal_missing(path, line + other)
            )
            t.assertFalse(path.exists())

        with t.subTest('a long last line with a control character'):
            path.write_text(f'start\tmove\tin/\x1b{"x" * 181}\tb\n')
            journal = Journal(path)
            _ = journal.entries
            path.unlink()

            with t.assertRaises(JournalError) as caught:
                journal.record('done', ROW)

            t.assertEqual(
                str(caught.exception),
                f'journal {path} is missing; stop each other program that '
                'writes it, put back the lines that the run read and wrote, '
                'and no other line (count: 1, last line: '
                f'start\\tmove\\tin/\\x1b{"x" * 180}...), then run the '
                'command again',
            )

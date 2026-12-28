"""Tests of the run of `inspect crc32` on real files."""

import os
from errno import EIO
from pathlib import Path
from signal import SIGINT, default_int_handler, raise_signal, signal
from tempfile import TemporaryDirectory
from time import time_ns
from unittest import TestCase
from unittest.mock import Mock, PropertyMock, patch

from tests.cli.test_cli import listing_of
from video_library.crc32_scan import Crc32Scan
from video_library.files import table_lines
from video_library.health import Crc32Table
from video_library.listing import Listing
from video_library.video_scope import VideoScope

# CBF43926 is the CRC32 value of these 9 digits, and E8B7BE43 of the letter a.
DIGITS = b'123456789'
HEADER = 'path\tsize\texpected\tactual\tresult'
A = 'movies/film.one.2001/film.one.[CBF43926].mkv'
B = 'shows/show.x/s01/show.x.s01e01.(e8b7be43).mkv'
C = 'shows/show.x/s01/show.x.s01e02.[ABCD1234].mkv'
FILES = {
    A: DIGITS,
    B: b'a',
    C: DIGITS,
    'shows/show.x/s01/show.x.s01e03.mkv': DIGITS,
    'shows/show.x/s01/show.x.s01e01.[ABCD1234].srt': DIGITS,
    '_removed/film.one.[ABCD1234].mkv': DIGITS,
}
ROWS = {
    A: f'{A}\t9\tCBF43926\tCBF43926\tok',
    B: f'{B}\t1\tE8B7BE43\tE8B7BE43\tok',
    C: f'{C}\t9\tABCD1234\tCBF43926\tmismatch',
}
CHANGED = 'changed since the listing; make a new listing'


class Crc32ScanTests(TestCase):
    """Integration tests for video_library.crc32_scan.Crc32Scan."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.folder = Path(folder.name).resolve()
        t.root = t.folder / 'drive'
        t.out = t.folder / 'crc32.tsv'
        t.listing = t.folder / 'listing.tsv'
        t.lines: list[str] = []
        for path, data in FILES.items():
            t.write(path, data)
        t.list_drive()

    def write(t, path: str, data: bytes) -> None:
        """Write a file of the drive."""
        file = t.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)

    def list_drive(t) -> None:
        """Write a new listing of the drive."""
        t.listing.write_text(listing_of(t.root))

    def scan(t, *folders: str) -> int | str:
        """Test the videos of `folders`, and return its count of the videos
        without a row, or the text of its stop."""
        t.lines.clear()
        try:
            scope = VideoScope(
                Listing(table_lines(t.listing)), 'listing', list(folders)
            )
            return Crc32Scan(scope, t.root, t.out, t.lines.append).run()
        except ValueError as stop:
            return str(stop)

    def rows(t) -> list[str]:
        """Return the lines of the table below its header."""
        header, *rows = t.out.read_text().splitlines()
        t.assertEqual(header, HEADER)
        return rows

    def test_writes_a_row_for_each_named_value(t) -> None:
        t.addCleanup(os.umask, os.umask(0))

        ret = t.scan()

        t.assertEqual(ret, 0)
        t.assertEqual(
            t.lines,
            [
                f'root: {t.root}',
                'videos: 3; tested before: 0; to read: 3',
                f"mismatch: '{C}'",
                f'crc32 file written to {t.out}',
                'rows: 3',
                'tested: 3; ok: 2; differ: 1; not read: 0',
            ],
        )
        t.assertEqual(t.rows(), list(ROWS.values()))
        t.assertEqual(t.out.stat().st_mode & 0o7777, 0o600)
        t.assertEqual(
            Crc32Table(table_lines(t.out), t.out).results,
            {A: 'ok', B: 'ok', C: 'mismatch'},
        )

    @patch.object(Crc32Scan, '_clock', new_callable=PropertyMock)
    def test_saves_the_table_after_60_seconds(t, clock: PropertyMock) -> None:
        # The start, the 3 reads with a save after the second, and the end.
        clock.side_effect = [0, 59, 60, 60, 119, 120]

        t.scan()

        t.assertEqual(t.lines[2:4], ['saved: 2 of 3', f"mismatch: '{C}'"])

    def test_goes_on_after_a_video_without_a_row(t) -> None:
        file = t.root / A
        outside = t.folder / 'outside.mkv'
        outside.write_bytes(DIGITS)

        def link() -> None:
            file.unlink()
            file.symlink_to(outside)

        def pipe() -> None:
            file.unlink()
            os.mkfifo(file)

        def link_the_folder() -> None:
            file.parent.rename(t.folder / 'moved')
            file.parent.symlink_to(t.folder / 'moved')

        for step, cause in (
            (lambda: file.write_bytes(b'x' * 10), CHANGED),
            (file.unlink, 'missing'),
            (link, 'link'),
            (pipe, 'not a regular file'),
            (link_the_folder, 'link'),
        ):
            with t.subTest(cause):
                file.unlink(missing_ok=True)
                file.write_bytes(DIGITS)
                t.out.unlink(missing_ok=True)
                step()

                ret = t.scan()

                t.assertEqual(ret, 1)
                t.assertEqual(t.lines[2], f"not read: '{A}': {cause}")
                t.assertEqual(
                    t.lines[-1], 'tested: 2; ok: 1; differ: 1; not read: 1'
                )
                t.assertEqual(t.rows(), [ROWS[B], ROWS[C]])

    @patch('video_library.reading.os.read', autospec=True)
    def test_gives_no_row_to_a_bad_read(t, read: Mock) -> None:
        def change(*_: object) -> bytes:
            """Write the video during its read."""
            if (t.root / A).stat().st_size == 9:
                t.write(A, DIGITS + b'x')
                return DIGITS
            return b''

        for answer, cause in (
            (OSError(EIO, 'Input/output error'), 'Input/output error'),
            (change, 'changed during the read; run the same command again'),
        ):
            with t.subTest(cause):
                read.side_effect = answer

                ret = t.scan('movies')

                t.assertEqual(ret, 1)
                t.assertEqual(t.lines[2], f"not read: '{A}': {cause}")
                t.assertEqual(t.rows(), [])

    def change(t, path: str, data: bytes) -> None:
        """Write a file of the drive in a later clock tick than the table,
        with an old time of the last write."""
        saved = t.out.stat().st_mtime_ns
        while (t.root / path).stat().st_ctime_ns <= saved:
            t.write(path, data)
            os.utime(t.root / path, ns=(1, 1))
        t.list_drive()

    def test_reads_only_a_changed_video(t) -> None:
        t.scan()
        with t.subTest('no change'):
            ret = t.scan()

            t.assertEqual(ret, 0)
            t.assertEqual(
                t.lines[1:3],
                [
                    'videos: 3; tested before: 3; to read: 0',
                    f'crc32 file written to {t.out}',
                ],
            )
            t.assertEqual(t.rows(), list(ROWS.values()))
        for label, path, data in (
            ('another content of the size', A, b'987654321'),
            ('another size', B, b'ab'),
        ):
            with t.subTest(label):
                t.change(path, data)

                ret = t.scan()

                t.assertEqual(ret, 0)
                t.assertEqual(
                    t.lines[1:3],
                    [
                        'videos: 3; tested before: 2; to read: 1',
                        f"mismatch: '{path}'",
                    ],
                )

    def test_tests_a_change_after_a_run_on_another_folder(t) -> None:
        t.scan()
        t.change(A, b'987654321')
        t.scan('shows/show.x')

        ret = t.scan()

        t.assertEqual(ret, 0)
        t.assertEqual(
            t.lines[1:3],
            [
                'videos: 3; tested before: 2; to read: 1',
                f"mismatch: '{A}'",
            ],
        )

    def test_tests_a_change_during_a_run_after_the_read(t) -> None:
        root_read = os.read

        def read(file: int, count: int) -> bytes:
            """Read the file, and write the first video during the read of
            the second one."""
            data = root_read(file, count)
            if data == b'a':
                now = time_ns()
                while (t.root / A).stat().st_ctime_ns <= now:
                    t.write(A, b'987654321')
            return data

        with patch('video_library.reading.os.read', read):
            t.scan()
        t.assertEqual(t.rows(), list(ROWS.values()))

        ret = t.scan()

        t.assertEqual(ret, 0)
        t.assertEqual(
            t.lines[1:3],
            [
                'videos: 3; tested before: 2; to read: 1',
                f"mismatch: '{A}'",
            ],
        )

    def test_drops_the_rows_of_a_table_time_after_the_start(t) -> None:
        t.scan()
        later = time_ns() + 3600 * 10**9
        os.utime(t.out, ns=(later, later))

        ret = t.scan()

        t.assertEqual(ret, 0)
        t.assertEqual(
            t.lines[1:3],
            [
                (
                    'note: rows dropped: 3; the file at --out has a later '
                    'time than this run'
                ),
                'videos: 3; tested before: 0; to read: 3',
            ],
        )
        t.assertLess(t.out.stat().st_mtime_ns, later)

    def test_drops_the_row_of_an_unlisted_video(t) -> None:
        t.scan()
        (t.root / A).unlink()
        t.list_drive()

        ret = t.scan()

        t.assertEqual(ret, 0)
        t.assertEqual(t.rows(), [ROWS[B], ROWS[C]])

    def test_keeps_the_rows_of_another_folder(t) -> None:
        t.scan('movies')

        ret = t.scan('shows/show.x/')

        t.assertEqual(ret, 0)
        t.assertEqual(
            t.lines[-3:],
            [
                'rows: 3',
                'tested: 2; ok: 1; differ: 1; not read: 0',
                (
                    'note: rows of an earlier run: 1; --verified-on gives '
                    'them the date of this run; a new --out tests each video'
                ),
            ],
        )
        t.assertEqual(t.rows(), list(ROWS.values()))

    def test_names_the_rows_without_a_check(t) -> None:
        t.scan()
        (t.root / A).unlink()

        ret = t.scan('shows')

        t.assertEqual(ret, 0)
        t.assertEqual(
            t.lines[-2:],
            [
                (
                    'note: rows of an earlier run: 3; --verified-on gives '
                    'them the date of this run; a new --out tests each video'
                ),
                (
                    'note: rows without a check: 1; the drive does not open '
                    'these videos; a run without --path tests them'
                ),
            ],
        )
        t.assertEqual(t.rows(), list(ROWS.values()))

    def test_stops_at_a_table_that_it_does_not_write(t) -> None:
        for label, text, stop in (
            (
                'no table',
                'x\n',
                (
                    'the file at --out is not a table of inspect crc32: '
                    f'{t.out}; give another --out, or remove the file'
                ),
            ),
            (
                'a row of another form',
                f'{HEADER}\n{ROWS[A]}\na.mkv\t9\tCBF43926\tCBF43926\tok\n',
                (
                    'line 3 of the file at --out is not a row of inspect '
                    f'crc32: {t.out}; give another --out'
                ),
            ),
        ):
            with t.subTest(label):
                t.out.write_text(text)
                t.out.chmod(0o600)

                ret = t.scan()

                t.assertEqual(ret, stop)
                t.assertEqual(t.out.read_text(), text)
        with t.subTest('a table that another account can write'):
            t.out.chmod(0o620)
            ret = t.scan()
            t.assertRegex(ret, '^another account can write the crc32 file, ')

    def test_stops_at_an_out_in_the_root(t) -> None:
        t.out = t.root / 'crc32.tsv'

        ret = t.scan()

        t.assertEqual(
            ret,
            f'--out lies in the root: {t.out}; give a file outside the root',
        )
        with t.subTest('by another name'):
            second = t.folder / 'second'
            second.symlink_to(t.root)
            t.out = second / 'crc32.tsv'

            # As for a second mount, no path test finds the root.
            with patch('video_library.scan_table.realpath', str):
                ret = t.scan()

            t.assertRegex(ret, '^--out lies in the root by another name: ')
            t.assertFalse(t.out.exists())

    def test_writes_no_table_outside_the_tested_folder(t) -> None:
        tables = t.folder / 'tables'
        tables.mkdir()
        t.out = tables / 'crc32.tsv'
        other = t.root / 'other'
        other.mkdir()
        read_file = os.read

        def read(file: int, count: int) -> bytes:
            if not tables.is_symlink():
                tables.rename(t.folder / 'moved')
                tables.symlink_to(other)
            return read_file(file, count)

        with patch('video_library.reading.os.read', read):
            ret = t.scan()

        t.assertEqual(
            ret,
            f'--out is no longer in the folder that the run opened: {t.out}; '
            'run the same command again; a table that a save wrote stays in '
            'that folder',
        )
        t.assertEqual(list(other.iterdir()), [])

    def test_names_an_unlisted_folder(t) -> None:
        ret = t.scan('shows/y')
        t.assertEqual(
            ret,
            'no listed folder shows/y; give --path as the listing lists it, '
            'such as shows/show.x',
        )

    def test_keeps_rows_without_the_drive(t) -> None:
        for number in range(10):
            t.write(f'shows/show.x/{number}.[CBF43926].mkv', DIGITS)
        t.list_drive()
        t.scan()
        last = 'shows/show.x/9.[CBF43926].mkv'
        t.change(last, b'987654321')
        t.root.rename(t.folder / 'away')
        t.root.mkdir()

        ret = t.scan()

        t.assertRegex(ret, '^3 failed reads in a row; if the drive is not ')
        t.assertEqual(t.lines[-1], 'saved: 10 of 13')
        t.assertEqual(len(t.rows()), 10)
        with t.subTest('a later run tests an earlier change'):
            t.root.rmdir()
            (t.folder / 'away').rename(t.root)

            ret = t.scan()

            t.assertEqual(ret, 0)
            t.assertEqual(
                t.lines[1], 'videos: 13; tested before: 9; to read: 4'
            )
            t.assertIn(f"mismatch: '{last}'", t.lines)

    def interrupt(t) -> None:
        """Interrupt a run during the read of a video that holds the letter
        a."""
        # A test run in the background of a shell ignores SIGINT.
        t.addCleanup(signal, SIGINT, signal(SIGINT, default_int_handler))
        root_read = os.read

        def read(file: int, count: int) -> bytes:
            """Read the file, and send the interrupt after the letter."""
            data = root_read(file, count)
            if data == b'a':
                raise_signal(SIGINT)
            return data

        with (
            patch('video_library.reading.os.read', read),
            t.assertRaises(KeyboardInterrupt),
        ):
            t.scan()

    def test_goes_on_after_an_interrupt(t) -> None:
        t.interrupt()

        t.assertEqual(t.lines[-1], 'saved: 1 of 3')
        t.assertEqual(t.rows(), [ROWS[A]])

        ret = t.scan()

        t.assertEqual(ret, 0)
        t.assertEqual(t.lines[1], 'videos: 3; tested before: 1; to read: 2')
        t.assertEqual(t.rows(), list(ROWS.values()))

    def test_keeps_its_progress_beside_a_missing_video(t) -> None:
        t.scan('shows')
        t.write('movies/film.two.2001/film.two.[E8B7BE43].mkv', b'a')
        t.change(A, DIGITS)
        (t.root / C).unlink()
        t.interrupt()

        t.scan()

        t.assertEqual(t.lines[1], 'videos: 4; tested before: 2; to read: 2')

"""Tests of the run of `inspect streams` on real files, with a reader that
answers without a program."""

import os
from collections.abc import Callable
from errno import EACCES, EIO
from pathlib import Path
from signal import SIGINT, default_int_handler, raise_signal, signal
from stat import S_ISDIR
from tempfile import TemporaryDirectory
from typing import Self
from unittest import TestCase
from unittest.mock import Mock, patch

from video_library.lib import import_listing, scan_root, scan_streams
from video_library.noreplace import rename
from video_library.stream_reader import (
    Cause,
    ReaderStop,
    Reading,
    StreamCells,
    _Stop,
)
from video_library.streams import StreamTable

CELLS = StreamCells('Matroska', 'HEVC', '1920', '1080', '8', '', 'en:AAC:2:')


class Drive:
    """A drive with its save file and its table, and a reader of its videos
    that answers by their content. `answers` holds each answer other than
    `CELLS`, `reads` the content of each video that the last run read, and
    `lines` its printed lines after the root."""

    version = '24.01'

    def __init__(self, case: TestCase) -> None:
        folder = TemporaryDirectory()
        case.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.root = self.folder / 'drive'
        self.out = self.folder / 'streams.tsv'
        self.answers: dict[bytes, Callable[[], Reading]] = {}
        self.reads: list[bytes] = []
        self.lines: list[str] = []
        self.tests = 0
        self.broken: ReaderStop | None = None
        patcher = patch(
            'video_library.stream_scan.StreamReader', return_value=self
        )
        self.stream_reader = patcher.start()
        case.addCleanup(patcher.stop)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def read(self, video: int, extension: str, size: int) -> Reading:
        """Return the answer for the content of the open `video`."""
        content = os.read(video, size)
        self.reads.append(content)
        answer = self.answers.get(content, lambda: Reading(cells=CELLS))
        return answer()

    def test(self) -> None:
        """Count the tests of the reader, and raise the stop `broken` after
        the first read."""
        self.tests += 1
        if self.broken and self.reads:
            raise self.broken

    def write(self, *paths: str) -> None:
        """Write a video at each of `paths`, which holds its own path, and
        a new save file."""
        for path in paths:
            video = self.root / path
            video.parent.mkdir(parents=True, exist_ok=True)
            video.write_text(path)
        self.list_drive()

    def list_drive(self) -> None:
        """Write a new save file of the drive."""
        (self.folder / 'batch.json').unlink(missing_ok=True)
        self.save_file, _ = scan_root(self.root, self.folder / 'batch.json')

    def scan(
        self, *folders: str, out: Path | None = None, root: Path | None = None
    ) -> str:
        """Run the command on `folders`, and return the text of its stop,
        or no text."""
        self.lines = []
        self.reads = []
        try:
            scan_streams(
                self.save_file, root, out or self.out, list(folders),
                '/bin/reader', self.lines.append,
            )  # fmt: skip
        except ValueError as stop:
            return str(stop)
        finally:
            self.lines = self.lines[2:]
        return ''

    def rows(self) -> dict[str, str]:
        """Return the container of each row of the table by path."""
        table = StreamTable(self.out.read_text().splitlines())
        return {path: table.row(path).container for path in table.paths}


class StreamScanTests(TestCase):
    """Integration tests for video_library.stream_scan.StreamScan."""

    def setUp(t) -> None:
        t.drive = Drive(t)

    def test_writes_a_row_for_each_video(t) -> None:
        t.drive.write(
            'movies/a.mkv', 'movies/b.avi', 'movies/c.nfo', '_removed/d.ts'
        )
        t.drive.answers[b'movies/b.avi'] = lambda: Reading(
            cells=CELLS._replace(container='')
        )

        ret = t.drive.scan()

        t.assertEqual(ret, '')
        t.assertEqual(
            t.drive.lines,
            [
                'videos: 2; read before: 0; to read: 2',
                'unreadable: movies/b.avi',
                f'streams file written to {t.drive.out}',
                'rows: 2',
                'unreadable: 1 of 2',
            ],
        )
        t.assertEqual(
            t.drive.rows(), {'movies/a.mkv': 'Matroska', 'movies/b.avi': ''}
        )
        t.assertEqual(t.drive.out.stat().st_mode & 0o777, 0o600)
        status = (t.drive.root / 'movies/a.mkv').stat()
        t.assertEqual(
            t.drive.out.read_text().splitlines()[1].split('\t')[-2:],
            [str(status.st_size), str(status.st_mtime_ns)],
        )

    def test_gives_no_row_to_a_failed_video(t) -> None:
        t.drive.write(
            'movies/a.mkv', 'movies/b.mkv', 'movies/c.mkv', 'movies/d.mkv'
        )
        (t.drive.root / 'movies/a.mkv').write_text('of another size')
        (t.drive.root / 'movies/b.mkv').unlink()
        changed = t.drive.root / 'movies/d.mkv'

        def change() -> Reading:
            """Change the time of the video during its read."""
            os.utime(changed, ns=(1, 1))
            return Reading(cells=CELLS)

        t.drive.answers[b'movies/d.mkv'] = change

        ret = t.drive.scan()

        t.assertEqual(
            ret,
            '3 videos without a row; run inspect scan to a new save file, '
            'then this command with that file.',
        )
        t.assertEqual(
            t.drive.lines[1:4],
            [
                'failed: changed since the scan: movies/a.mkv',
                'failed: missing: movies/b.mkv',
                'failed: changed during the read: movies/d.mkv',
            ],
        )
        t.assertEqual(t.drive.rows(), {'movies/c.mkv': 'Matroska'})

    def test_reads_the_videos_below_a_folder(t) -> None:
        t.drive.write('shows/x/a.mkv', 'shows/xy/b.mkv')
        with t.subTest('a listed folder'):
            ret = t.drive.scan('shows/x/')

            t.assertEqual(ret, '')
            t.assertEqual(t.drive.rows(), {'shows/x/a.mkv': 'Matroska'})
        with t.subTest('a folder that is not listed'):
            ret = t.drive.scan('shows/y', out=t.drive.folder / 'other.tsv')

            t.assertRegex(ret, '^no listed folder shows/y; ')
            t.assertFalse((t.drive.folder / 'other.tsv').exists())
        with t.subTest('a folder that is not listed, and no listed video'):
            for path in ('shows/x/a.mkv', 'shows/xy/b.mkv'):
                (t.drive.root / path).unlink()
            t.drive.list_drive()

            ret = t.drive.scan('shows/y', out=t.drive.folder / 'other.tsv')

            t.assertRegex(ret, '^no listed folder shows/y; ')

    def test_stops_before_the_reader(t) -> None:
        with t.subTest('an --out in the root, by a link'):
            t.drive.write('movies/a.mkv')
            (t.drive.folder / 'link').symlink_to(t.drive.root)

            ret = t.drive.scan(out=t.drive.folder / 'link/streams.tsv')

            t.assertRegex(ret, '^--out lies in the root: ')
        with t.subTest('a root with a control character'):
            root = t.drive.root.rename(t.drive.folder / 'dri\x1bve')
            listing = t.drive.folder / 'listing.tsv'
            listing.write_text('f\t12\tmovies/a.mkv\n')
            t.drive.save_file = import_listing(
                listing, t.drive.folder / 'listed.json'
            )

            ret = t.drive.scan(root=root)

            t.assertRegex(ret, r"^the root holds a control .*/dri\\x1bve'; ")
        t.drive.stream_reader.assert_not_called()

    def test_stops_at_a_second_name_of_the_root(t) -> None:
        t.drive.write('movies/a.mkv')
        second = t.drive.folder / 'second'
        second.symlink_to(t.drive.root)
        for name in ('streams.tsv', 'movies/streams.tsv', 'none/streams.tsv'):
            with (
                t.subTest(out=name),
                # As for a second mount, no path test finds the root.
                patch('video_library.scan_table.realpath', str),
            ):
                ret = t.drive.scan(out=second / name)

                t.assertRegex(ret, '^--out lies in the root by another name: ')
                t.assertEqual(t.drive.reads, [])
                t.assertFalse((second / name).exists())


class RerunTests(TestCase):
    """Integration tests for the rows that a rerun of
    video_library.stream_scan.StreamScan keeps."""

    def setUp(t) -> None:
        t.drive = Drive(t)
        t.drive.write('movies/a.mkv', 'shows/x/b.mkv')
        t.drive.scan()

    def test_reads_only_a_changed_video(t) -> None:
        video = t.drive.root / 'movies/a.mkv'
        with t.subTest('no change'):
            ret = t.drive.scan()

            t.assertEqual(ret, '')
            t.assertEqual(
                t.drive.lines[0], 'videos: 2; read before: 2; to read: 0'
            )
            t.assertEqual(t.drive.lines[-1], 'unreadable: 0 of 0')
            t.assertEqual(t.drive.reads, [])
        with t.subTest('another time'):
            os.utime(video, ns=(1, 1))

            ret = t.drive.scan()

            t.assertEqual(ret, '')
            t.assertEqual(t.drive.reads, [b'movies/a.mkv'])
        with t.subTest('another size'):
            video.write_text('of another size')
            t.drive.list_drive()

            ret = t.drive.scan()

            t.assertEqual(ret, '')
            t.assertEqual(t.drive.reads, [b'of another size'])
        with t.subTest('a cell out of form'):
            table = t.drive.out.read_text()
            t.drive.out.write_text(table.replace('HEVC', 'HE\x1bVC', 1))

            ret = t.drive.scan()

            t.assertEqual(ret, '')
            t.assertEqual(t.drive.reads, [b'of another size'])
            t.assertEqual(t.drive.out.read_text(), table)
        with t.subTest('a path that is not listed'):
            video.unlink()
            t.drive.list_drive()

            ret = t.drive.scan()

            t.assertEqual(ret, '')
            t.assertEqual(t.drive.rows(), {'shows/x/b.mkv': 'Matroska'})

    def test_reads_a_video_without_a_container_again(t) -> None:
        t.drive.write('movies/c.mkv')
        t.drive.answers[b'movies/c.mkv'] = lambda: Reading(
            cells=CELLS._replace(container='')
        )
        for _ in range(2):
            ret = t.drive.scan()

            t.assertEqual(ret, '')
            t.assertEqual(t.drive.reads, [b'movies/c.mkv'])
            t.assertIn('unreadable: movies/c.mkv', t.drive.lines)

    def test_reads_a_changed_video_after_a_new_scan(t) -> None:
        video = t.drive.root / 'movies/a.mkv'
        for label, change, rows in (
            (
                'another size',
                lambda: video.write_text('of another size'),
                ['movies/a.mkv', 'shows/x/b.mkv'],
            ),
            ('no file', video.unlink, ['shows/x/b.mkv']),
        ):
            with t.subTest(label):
                change()

                ret = t.drive.scan()

                t.assertEqual(
                    ret,
                    '1 video without a row; run inspect scan to a new save '
                    'file, then this command with that file.',
                )
                t.drive.list_drive()

                ret = t.drive.scan()

                t.assertEqual(ret, '')
                t.assertEqual(list(t.drive.rows()), rows)

    def test_keeps_the_rows_of_another_folder(t) -> None:
        t.drive.write('movies/c.mkv')

        ret = t.drive.scan('movies')

        t.assertEqual(ret, '')
        t.assertEqual(
            t.drive.lines,
            [
                'videos: 2; read before: 1; to read: 1',
                f'streams file written to {t.drive.out}',
                'rows: 3',
                'unreadable: 0 of 1',
            ],
        )

    def test_drops_a_row_without_a_container_of_another_folder(t) -> None:
        t.drive.write('movies/c.mkv')
        t.drive.answers[b'movies/c.mkv'] = lambda: Reading(
            cells=StreamCells(*[''] * 7)
        )
        t.drive.scan()

        ret = t.drive.scan('shows')

        t.assertEqual(ret, '')
        t.assertEqual(t.drive.reads, [])
        t.assertEqual(t.drive.lines[-1], 'unreadable: 0 of 0')
        t.assertEqual(
            t.drive.rows(),
            {'movies/a.mkv': 'Matroska', 'shows/x/b.mkv': 'Matroska'},
        )

    def test_never_replaces_another_file(t) -> None:
        with t.subTest('a table made by hand'):
            other = t.drive.folder / 'other.tsv'
            other.write_text('path\tcontainer\n')
            other.chmod(0o600)

            ret = t.drive.scan(out=other)

            t.assertRegex(ret, '^the file at --out is not a table of ')
            t.assertEqual(other.read_text(), 'path\tcontainer\n')
        with t.subTest('a file that changes during the run'):

            def change() -> Reading:
                """Write the table during the read of a video."""
                t.drive.out.write_text('changed')
                return Reading(cells=CELLS)

            t.drive.write('movies/c.mkv')
            t.drive.answers[b'movies/c.mkv'] = change

            ret = t.drive.scan()

            t.assertRegex(ret, '^another program changed the streams file: ')
            t.assertEqual(t.drive.out.read_text(), 'changed')

    def test_stops_at_a_table_that_another_account_can_write(t) -> None:
        table = t.drive.out.read_text()
        for mode in (0o620, 0o602):
            with t.subTest(mode=oct(mode)):
                t.drive.out.chmod(mode)

                ret = t.drive.scan()

                t.assertRegex(
                    ret,
                    '^another account can write the streams file, so .* chmod '
                    f'go-w: {t.drive.out}$',
                )
                t.assertEqual(t.drive.out.read_text(), table)
        with t.subTest('a table of another account'):
            t.drive.out.chmod(0o600)
            with patch(
                'video_library.stream_scan.os.geteuid',
                autospec=True,
                return_value=os.geteuid() + 1,
            ):
                ret = t.drive.scan()

            t.assertRegex(ret, '^another account can write the streams file, ')
        with t.subTest('takes its own table under any umask'):
            t.drive.out.unlink()
            t.addCleanup(os.umask, os.umask(0))
            t.drive.scan()

            ret = t.drive.scan()

            t.assertEqual(ret, '')
            t.assertEqual(t.drive.reads, [])

    def test_stops_without_the_folder_of_the_table(t) -> None:
        ret = t.drive.scan(out=t.drive.folder / 'none/streams.tsv')

        t.assertRegex(ret, '^no folder for the streams file .*; ')
        t.assertEqual(t.drive.reads, [])


class StopTests(TestCase):
    """Integration tests for the saves and the stops of a run of
    video_library.stream_scan.StreamScan."""

    def setUp(t) -> None:
        t.drive = Drive(t)

    def test_saves_after_50_reads(t) -> None:
        paths = [f'movies/{number:02}.mkv' for number in range(51)]
        saved = {}

        def look() -> Reading:
            """Keep the table that the run saved before this read."""
            saved.update(t.drive.rows())
            return Reading(cells=CELLS)

        t.drive.write(*paths)
        t.drive.answers[paths[-1].encode()] = look

        ret = t.drive.scan()

        t.assertEqual(ret, '')
        t.assertEqual(list(saved), paths[:-1])
        t.assertEqual(
            t.drive.lines[1:],
            [
                'saved: 50 of 51',
                f'streams file written to {t.drive.out}',
                'rows: 51',
                'unreadable: 0 of 51',
            ],
        )

    def test_stops_at_a_change_between_2_saves(t) -> None:
        paths = [f'movies/{number:02}.mkv' for number in range(51)]

        def change() -> Reading:
            """Replace the table that the run saved."""
            t.drive.out.write_text('changed')
            return Reading(cells=CELLS)

        t.drive.write(*paths)
        t.drive.answers[paths[-1].encode()] = change

        ret = t.drive.scan()

        t.assertRegex(ret, '^another program changed the streams file: ')
        t.assertEqual(t.drive.out.read_text(), 'changed')

    def test_writes_into_the_folder_that_it_tested(t) -> None:
        paths = [f'movies/{number:02}.mkv' for number in range(51)]
        tables = t.drive.folder / 'tables'
        tables.mkdir()

        def move() -> Reading:
            tables.rename(t.drive.folder / 'moved')
            tables.symlink_to(t.drive.root / 'movies')
            return Reading(cells=CELLS)

        t.drive.write(*paths)
        t.drive.answers[paths[-1].encode()] = move

        ret = t.drive.scan(out=tables / 'streams.tsv')

        t.assertRegex(ret, '^--out is no longer in the folder that the run ')
        t.assertFalse((t.drive.root / 'movies/streams.tsv').exists())
        table = t.drive.folder / 'moved/streams.tsv'
        t.assertEqual(len(table.read_text().splitlines()), 51)

    def test_stops_after_3_failures_in_a_row(t) -> None:
        paths = [f'movies/{name}.mkv' for name in 'abcdef']
        t.drive.write(*paths)
        for path in paths[1:4]:
            t.drive.answers[path.encode()] = lambda: Reading(
                cause=Cause.NO_ANSWER
            )
        # The short read of the next video does not end in time.
        with patch('video_library.stream_scan._read_start', autospec=True):
            ret = t.drive.scan()

        t.assertRegex(ret, '^3 failed reads in a row; ')
        t.assertRegex(ret, f'; no answer to a short read of {paths[4]}$')
        t.assertEqual(
            t.drive.lines[1:],
            [
                *(
                    f'failed: no answer after 120 seconds: {path}'
                    for path in paths[1:4]
                ),
                'saved: 1 of 6',
            ],
        )
        t.assertEqual(list(t.drive.rows()), paths[:1])

    def test_goes_on_after_slow_videos_when_the_drive_answers(t) -> None:
        paths = [f'movies/{name}.mkv' for name in 'abcde']
        t.drive.write(*paths)
        for path in paths[:4]:
            t.drive.answers[path.encode()] = lambda: Reading(
                cause=Cause.NO_ANSWER
            )

        ret = t.drive.scan()

        t.assertEqual(
            ret,
            '4 videos without a row; run the same command again to read them; '
            'if a read fails again, play that video; plan runs without its '
            'row.',
        )
        t.assertEqual(
            t.drive.lines[1:5],
            [f'failed: no answer after 120 seconds: {p}' for p in paths[:4]],
        )
        t.assertEqual(t.drive.rows(), {paths[4]: 'Matroska'})

    def test_goes_on_after_slow_videos_before_a_missing_video(t) -> None:
        paths = [f'movies/{name}.mkv' for name in 'abcde']
        t.drive.write(*paths)
        for path in paths[:3]:
            t.drive.answers[path.encode()] = lambda: Reading(
                cause=Cause.NO_ANSWER
            )
        (t.drive.root / paths[3]).unlink()

        t.drive.scan()

        t.assertEqual(t.drive.lines[4], f'failed: missing: {paths[3]}')
        t.assertEqual(t.drive.rows(), {paths[4]: 'Matroska'})

    def test_names_the_way_on_after_a_time_limit(t) -> None:
        t.drive.write('movies/a.mkv')
        t.drive.answers[b'movies/a.mkv'] = lambda: Reading(
            cause=Cause.NO_ANSWER
        )

        ret = t.drive.scan()

        t.assertEqual(
            ret,
            '1 video without a row; run the same command again to read it; '
            'if a read fails again, play that video; plan runs without its '
            'row.',
        )

    def test_names_the_causes_after_a_changed_video(t) -> None:
        paths = [f'movies/{name}.mkv' for name in 'abcd']
        t.drive.write(*paths)
        (t.drive.root / paths[0]).write_text('of another size')

        def denied() -> Reading:
            """Fail as a system call without the right to read."""
            raise PermissionError(EACCES, 'Permission denied')

        for path in paths[1:]:
            t.drive.answers[path.encode()] = denied

        ret = t.drive.scan()

        t.assertRegex(ret, '^3 failed reads in a row; act on their causes, ')
        t.assertEqual(t.drive.reads, [path.encode() for path in paths[1:]])

    @patch(
        'video_library.stream_scan.os.pread',
        autospec=True,
        side_effect=OSError(EIO, 'Input/output error'),
    )
    def test_stops_at_a_drive_that_gives_read_errors(t, _: Mock) -> None:
        paths = [f'movies/{name}.mkv' for name in 'abcd']
        t.drive.write(*paths)
        for path in paths:
            t.drive.answers[path.encode()] = lambda: Reading(
                cells=CELLS._replace(container='')
            )

        ret = t.drive.scan()

        t.assertRegex(ret, '^3 failed reads in a row; act on their causes, ')
        t.assertEqual(
            t.drive.lines[1:],
            [
                *(f'failed: Input/output error: {path}' for path in paths[:3]),
                'saved: 0 of 4',
            ],
        )
        t.assertEqual(t.drive.rows(), {})

    @patch(
        'video_library.stream_scan.os.pread',
        autospec=True,
        side_effect=OSError(EIO, 'Input/output error'),
    )
    def test_names_the_way_on_after_a_read_error_of_1_video(
        t, _: Mock
    ) -> None:
        paths = [f'movies/{name}.mkv' for name in 'abcd']
        t.drive.write(*paths)
        t.drive.answers[paths[1].encode()] = lambda: Reading(
            cells=CELLS._replace(container='')
        )
        for label in ('the first run', 'the same command again'):
            with t.subTest(label):
                ret = t.drive.scan()

                t.assertEqual(
                    ret,
                    '1 video without a row; run the same command again to '
                    'read it; if a read fails again, play that video; plan '
                    'runs without its row.',
                )
                t.assertEqual(
                    t.drive.lines[1], f'failed: Input/output error: {paths[1]}'
                )
                t.assertEqual(
                    list(t.drive.rows()), [paths[0], paths[2], paths[3]]
                )

    def test_gives_a_row_to_an_empty_file(t) -> None:
        t.drive.write('movies/a.mkv', 'movies/b.mkv')
        (t.drive.root / 'movies/b.mkv').write_bytes(b'')
        t.drive.list_drive()
        t.drive.answers[b''] = lambda: Reading(
            cells=CELLS._replace(container='')
        )

        ret = t.drive.scan()

        t.assertEqual(ret, '')
        t.assertEqual(t.drive.lines[1], 'unreadable: movies/b.mkv')
        t.assertEqual(
            t.drive.rows(), {'movies/a.mkv': 'Matroska', 'movies/b.mkv': ''}
        )

    def test_tests_the_reader_after_3_other_failures(t) -> None:
        paths = [f'movies/{name}.mkv' for name in 'abcdef']
        t.drive.write(*paths)
        for path in paths[:3]:
            t.drive.answers[path.encode()] = lambda: Reading(cause=Cause.ENDED)
        with t.subTest('goes on when the reader passes'):
            ret = t.drive.scan()

            t.assertEqual(
                ret,
                '3 videos without a row; run the same command again to read '
                'them; if a read fails again, play that video; plan runs '
                'without its row.',
            )
            t.assertEqual(list(t.drive.rows()), paths[3:])
            t.assertEqual(t.drive.tests, 2)
        with t.subTest('stops when the reader fails'):
            t.drive.broken = ReaderStop(_Stop.NO_VERSION)
            t.drive.out.unlink()

            ret = t.drive.scan()

            t.assertRegex(ret, '^the reader program gives no version of ')
            t.assertEqual(t.drive.lines[-1], 'saved: 0 of 6')

    def test_saves_at_a_stop_of_the_reader(t) -> None:
        still_runs = (
            'a reader still runs 10 seconds after its kill; restart the mount '
            'of the drive or the machine, then run the command again'
        )
        for name, stop, text, line in (
            ('b', ReaderStop(_Stop.STILL_RUNS), still_runs, 'saved: 1 of 2'),
            ('c', KeyboardInterrupt(), 'an interrupt', 'saved: 2 of 3'),
        ):
            with t.subTest(type(stop).__name__):

                def answer(stop: BaseException = stop) -> Reading:
                    """Stop the run."""
                    raise stop

                t.drive.write('movies/a.mkv', f'movies/{name}.mkv')
                t.drive.answers[f'movies/{name}.mkv'.encode()] = answer
                t.drive.out.unlink(missing_ok=True)

                try:
                    ret = t.drive.scan()
                except KeyboardInterrupt:
                    ret = 'an interrupt'

                t.assertEqual(ret, text)
                t.assertEqual(t.drive.lines[-1], line)
                t.assertIn('movies/a.mkv', t.drive.rows())
                t.drive.answers.clear()

    def test_keeps_the_table_without_the_drive(t) -> None:
        paths = [f'movies/{name}.mkv' for name in 'abcdef']
        t.drive.write(*paths)
        t.drive.scan()
        (t.drive.root / 'movies').rename(t.drive.folder / 'away')

        ret = t.drive.scan()

        t.assertRegex(ret, '^3 failed reads in a row; if the drive is not ')
        t.assertEqual(list(t.drive.rows()), paths[3:])


class InterruptTests(TestCase):
    """Integration tests for an interrupt at 1 call of a save."""

    def setUp(t) -> None:
        t.drive = Drive(t)
        # A background job of a shell ignores the signal.
        t.addCleanup(signal, SIGINT, signal(SIGINT, default_int_handler))

    def test_finishes_the_last_save(t) -> None:
        paths = ['movies/a.mkv', 'movies/b.mkv']
        t.drive.write(*paths)

        def interrupted(old: str, new: str, *folders: int) -> None:
            """Interrupt the run right before the rename of the table."""
            raise_signal(SIGINT)
            rename(old, new, *folders)

        with (
            patch('video_library.wholefile.rename', interrupted),
            t.assertRaises(KeyboardInterrupt),
        ):
            t.drive.scan()

        t.assertEqual(list(t.drive.rows()), paths)
        t.assertEqual(t.drive.lines[-1], 'saved: 2 of 2')

    def test_finishes_a_save_after_its_rename(t) -> None:
        paths = [f'movies/{number:02}.mkv' for number in range(51)]
        t.drive.write(*paths)
        flush = os.fsync

        def interrupted(descriptor: int) -> None:
            """Interrupt the run at the flush of the folder."""
            flush(descriptor)
            if S_ISDIR(os.fstat(descriptor).st_mode) and t.drive.reads:
                raise_signal(SIGINT)

        with (
            patch('video_library.wholefile.os.fsync', interrupted),
            t.assertRaises(KeyboardInterrupt),
        ):
            t.drive.scan()

        t.assertEqual(list(t.drive.rows()), paths[:-1])

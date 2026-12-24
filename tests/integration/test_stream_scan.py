"""Tests of the run of `inspect streams` on real files, with a reader that
answers without a program."""

import os
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Self
from unittest import TestCase
from unittest.mock import patch

from video_library.lib import import_listing, scan_root, scan_streams
from video_library.stream_reader import Reading, StreamCells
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

            t.assertRegex(ret, r'^the root holds a control .*/dri\\x1bve; ')
        t.drive.stream_reader.assert_not_called()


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
            ],
        )

    def test_never_replaces_another_file(t) -> None:
        with t.subTest('a table made by hand'):
            other = t.drive.folder / 'other.tsv'
            other.write_text('path\tcontainer\n')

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

    def test_stops_without_the_folder_of_the_table(t) -> None:
        ret = t.drive.scan(out=t.drive.folder / 'none/streams.tsv')

        t.assertRegex(ret, '^no folder for the streams file .*; ')
        t.assertEqual(t.drive.reads, [])

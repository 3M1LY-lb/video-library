from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch, sentinel

from video_library import stream_scan
from video_library.stream_scan import StreamScan, _StreamsFile, _VideoRow

SRC = 'video_library.stream_scan'
CELLS = stream_scan.StreamCells(
    'Matroska', 'HEVC', '1920', '1080', '8', '', 'en:AAC:2:'
)
HEADER = (
    'path\tcontainer\tvideo_format\twidth\theight\tbit_depth\thdr_format\t'
    'audio\tsize\tmtime_ns'
)


def listed(path: str, size: int = 5) -> stream_scan.ListedFile:
    """Return a listed file."""
    return stream_scan.ListedFile(path, size)


def row(path: str, **cells: str) -> _VideoRow:
    """Return the row of the video at `path`, with `cells` in place of the
    cells of `CELLS`."""
    return _VideoRow(path, CELLS._replace(**cells), '5', '77')


class StreamScanTests(TestCase):
    """Unit tests for video_library.stream_scan.StreamScan."""

    StreamReader: MagicMock
    RootFolder: MagicMock
    _StreamsFile: MagicMock

    def setUp(t) -> None:
        for target in ('StreamReader', 'RootFolder', '_StreamsFile'):
            patcher = patch(f'{SRC}.{target}', autospec=True)
            setattr(t, target, patcher.start())
            t.addCleanup(patcher.stop)
        t.reader = t.StreamReader.return_value.__enter__.return_value
        t.reader.version = '24.01'
        t.table = t._StreamsFile.return_value
        t.lines = []
        t.stream_scan = StreamScan(
            Mock(spec=['files', 'folders']),
            Path('/drive'),
            Path('out.tsv'),
            [],
            '/bin/reader',
            t.lines.append,
        )

    @patch.object(StreamScan, '_check_root', autospec=True)
    @patch.object(StreamScan, '_read_video', autospec=True)
    def test_run(t, read_video: Mock, check_root: Mock) -> None:
        videos = [listed('a.mkv'), listed('b.mkv')]
        t.stream_scan._videos = videos
        with t.subTest('reads each video and saves the rows'):
            t.stream_scan._rows = {'a.mkv': row('a.mkv'), 'b.mkv': row('b')}

            t.stream_scan.run()

            t.assertEqual(
                t.lines,
                [
                    'reader: /bin/reader, MediaInfoLib 24.01',
                    'root: /drive',
                    'videos: 2; read before: 0; to read: 2',
                    'streams file written to out.tsv',
                    'rows: 2',
                ],
            )
            t.assertEqual(
                [found.args[1] for found in read_video.mock_calls], videos
            )
            [saved] = t.table.save.call_args.args
            t.assertEqual(list(saved), [row('a.mkv'), row('b')])
            check_root.assert_called_once_with(t.stream_scan)
        for label, rows, text in (
            (
                '1 video without a row',
                {'a.mkv': row('a.mkv')},
                (
                    '1 video without a row; run the same command again to '
                    'read it.'
                ),
            ),
            (
                '2 videos without a row',
                {},
                (
                    '2 videos without a row; run the same command again to '
                    'read them.'
                ),
            ),
        ):
            with t.subTest(label):
                t.lines.clear()
                t.stream_scan._rows = rows

                with t.assertRaises(ValueError) as caught:
                    t.stream_scan.run()

                t.assertEqual(str(caught.exception), text)
                t.assertEqual(t.lines[-1], f'rows: {len(rows)}')
        with t.subTest('cuts a long root'):
            t.lines.clear()
            t.stream_scan._root = f'/{"x" * 200}'
            t.stream_scan._rows = dict.fromkeys(('a.mkv', 'b.mkv'), row('x'))

            t.stream_scan.run()

            t.assertEqual(t.lines[1], f'root: /{"x" * 199}...')

    def test__missing_stop(t) -> None:
        t.stream_scan._videos = [listed('a.mkv')]
        t.stream_scan._rows = {}
        for outdated, way_out in (
            (False, 'run the same command again to read it.'),
            (
                True,
                (
                    'run inspect scan to a new save file, then this command '
                    'with that file.'
                ),
            ),
        ):
            with t.subTest(outdated=outdated):
                t.stream_scan._outdated = outdated
                ret = t.stream_scan._missing_stop
                t.assertEqual(ret, f'1 video without a row; {way_out}')

    @patch(f'{SRC}.realpath', autospec=True, side_effect=str)
    def test__check_root(t, realpath: Mock) -> None:
        with t.subTest('raises ValueError for a control character'):
            t.stream_scan._root = '/dri\x1bve'

            with t.assertRaises(ValueError) as caught:
                t.stream_scan._check_root()

            t.assertEqual(
                str(caught.exception),
                'the root holds a control character: /dri\\x1bve; rename the '
                'folder, then run inspect scan with a new save file',
            )
        with t.subTest('raises ValueError for an --out in the root'):
            t.stream_scan._root = '/drive'
            t.stream_scan._out = Path('/drive/out.tsv')

            with t.assertRaises(ValueError) as caught:
                t.stream_scan._check_root()

            t.assertEqual(
                str(caught.exception),
                '--out lies in the root: /drive/out.tsv; give a file outside '
                'the root',
            )
        with t.subTest('passes an --out beside the root'):
            t.stream_scan._out = Path('/drive.tsv')
            realpath.reset_mock()

            t.stream_scan._check_root()

            t.assertEqual(realpath.call_count, 2)

    def test__videos(t) -> None:
        t.stream_scan._listed = [
            listed('shows/x/a.mkv'),
            listed('movies/b.ts'),
        ]
        for label, folders, paths in (
            ('each listed video', [], ['shows/x/a.mkv', 'movies/b.ts']),
            ('the videos below a folder', ['shows/x'], ['shows/x/a.mkv']),
        ):
            with t.subTest(label):
                t.stream_scan.__dict__.pop('_videos', None)
                t.stream_scan._folders = folders
                t.stream_scan._starts = ('shows/x/',)

                ret = t.stream_scan._videos

                t.assertEqual([video.path for video in ret], paths)

    def test__listed(t) -> None:
        video = listed('movies/a.MKV')
        t.stream_scan._save_file.files = [
            listed('movies/a.nfo'), video, listed('_removed/b.mkv'),
        ]  # fmt: skip

        ret = t.stream_scan._listed

        t.assertEqual(ret, [video])

    def test__starts(t) -> None:
        t.stream_scan._save_file.folders = ['shows', 'shows/x']
        with t.subTest('gives the start of a path below each folder'):
            t.stream_scan._folders = ['shows/x/', 'shows']
            ret = t.stream_scan._starts
            t.assertEqual(ret, ('shows/x/', 'shows/'))
        for folder in ('shows/y', '/'):
            with t.subTest('raises ValueError', folder=folder):
                t.stream_scan.__dict__.pop('_starts', None)
                t.stream_scan._folders = [folder]
                shown = folder.rstrip('/')

                with t.assertRaises(ValueError) as caught:
                    _ = t.stream_scan._starts

                t.assertEqual(
                    str(caught.exception),
                    f'no listed folder {shown}; give --path as the save file '
                    'lists it, such as shows/show.x',
                )

    @patch(f'{SRC}._row_of', autospec=True)
    def test__read_video(t, row_of: Mock) -> None:
        video = listed('a\x1b.mkv')
        t.stream_scan._rows = {}
        with t.subTest('prints the cause of a failure and keeps no row'):
            row_of.side_effect = stream_scan._FailedRead(
                'missing', outdated=True
            )

            t.stream_scan._read_video(video, sentinel.reader, sentinel.root)

            t.assertEqual(t.lines, ['failed: missing: a\\x1b.mkv'])
            t.assertIs(t.stream_scan._outdated, True)
            t.assertEqual(t.stream_scan._rows, {})
            row_of.assert_called_once_with(
                video, sentinel.reader, sentinel.root
            )
        for label, found, lines in (
            ('keeps a row', row(video.path), []),
            (
                'prints a video without a container',
                row(video.path, container=''),
                ['unreadable: a\\x1b.mkv'],
            ),
        ):
            with t.subTest(label):
                t.lines.clear()
                row_of.side_effect = [found]

                t.stream_scan._read_video(
                    video, sentinel.reader, sentinel.root
                )

                t.assertEqual(t.lines, lines)
                t.assertEqual(t.stream_scan._rows, {video.path: found})
        with t.subTest('cuts a long path'):
            t.lines.clear()
            row_of.side_effect = stream_scan._FailedRead('missing')

            t.stream_scan._read_video(
                listed('x' * 201), sentinel.reader, sentinel.root
            )

            t.assertEqual(t.lines, [f'failed: missing: {"x" * 200}...'])

    def test__rows(t) -> None:
        ret = t.stream_scan._rows
        t.assertEqual(ret, {})

    def test__table(t) -> None:
        ret = t.stream_scan._table

        t.assertIs(ret, t.table)
        t._StreamsFile.assert_called_once_with(Path('out.tsv'))

    def test__missing(t) -> None:
        t.stream_scan._videos = [listed('a.mkv'), listed('b.mkv')]
        t.stream_scan._rows = {'b.mkv': row('b.mkv'), 'c.mkv': row('c.mkv')}

        ret = t.stream_scan._missing

        t.assertEqual(ret, 1)


class RowOfTests(TestCase):
    """Unit tests for video_library.stream_scan._row_of."""

    def setUp(t) -> None:
        patcher = patch(f'{SRC}._state_of', autospec=True)
        t.state_of = patcher.start()
        t.addCleanup(patcher.stop)
        t.state_of.side_effect = [('5', '77'), ('5', '77')]
        t.root = MagicMock(spec=['opened'])
        t.root.opened.return_value.__enter__.return_value = 7
        t.reader = Mock(spec=['read'])
        t.reader.read.return_value = Mock(spec=['cells'], cells=CELLS)

    def test_gives_the_row_of_the_open_file(t) -> None:
        ret = stream_scan._row_of(listed('x/a.mkv'), t.reader, t.root)

        t.assertEqual(ret, _VideoRow('x/a.mkv', CELLS, '5', '77'))
        t.root.opened.assert_called_once_with('x/a.mkv')
        t.reader.read.assert_called_once_with(7, 'mkv', 5)

    def test_raises_the_cause_of_a_failure(t) -> None:
        refusal = stream_scan.ReadRefusal('link', 'a.mkv')
        for label, opened, states, reading, cause in (
            ('a refusal', refusal, [], None, 'link'),
            ('a failed call', OSError(5, 'I/O error'), [], None, 'I/O error'),
            (
                'another size',
                None,
                [('6', '77')],
                None,
                'changed since the scan',
            ),
            (
                'a failed read',
                None,
                [('5', '77')],
                Mock(spec=['cells', 'cause'], cells=None, cause='no answer'),
                'no answer',
            ),
            (
                'another time after the read',
                None,
                [('5', '77'), ('5', '78')],
                Mock(spec=['cells'], cells=CELLS),
                'changed during the read',
            ),
        ):
            with t.subTest(label):
                t.root.opened.side_effect = opened
                t.state_of.side_effect = states
                t.reader.read.return_value = reading

                with t.assertRaises(stream_scan._FailedRead) as caught:
                    stream_scan._row_of(listed('a.mkv'), t.reader, t.root)

                t.assertEqual(str(caught.exception), cause)
                t.assertIs(
                    caught.exception.outdated,
                    cause in ('link', 'changed since the scan'),
                )


class StateOfTests(TestCase):
    """Unit tests for video_library.stream_scan._state_of."""

    @patch(f'{SRC}.os', autospec=True)
    def test_gives_the_size_and_the_time(t, os: Mock) -> None:
        os.fstat.return_value = Mock(
            spec=['st_size', 'st_mtime_ns'], st_size=5, st_mtime_ns=77
        )

        ret = stream_scan._state_of(7)

        t.assertEqual(ret, ('5', '77'))
        os.fstat.assert_called_once_with(7)


class VideoRowTests(TestCase):
    """Unit tests for video_library.stream_scan._VideoRow."""

    def test_line(t) -> None:
        ret = row('a.mkv').line
        t.assertEqual(
            ret, 'a.mkv\tMatroska\tHEVC\t1920\t1080\t8\t\ten:AAC:2:\t5\t77'
        )


class StreamsFileTests(TestCase):
    """Unit tests for video_library.stream_scan._StreamsFile."""

    def setUp(t) -> None:
        patcher = patch(f'{SRC}.write_whole', autospec=True)
        t.write_whole = patcher.start()
        t.addCleanup(patcher.stop)
        t.streams_file = _StreamsFile(Path('out.tsv'))

    def test_save(t) -> None:
        first, second = row('a.mkv'), row('b.mkv')
        data = f'{HEADER}\n{first.line}\n{second.line}\n'.encode()
        with (
            t.subTest('writes the rows in path order'),
            patch(f'{SRC}.TABLE_LIMIT', len(data)),
        ):
            t.streams_file.save([second, first])

            t.write_whole.assert_called_once_with(
                Path('out.tsv'), data, 'streams file', new=True, mode=0o600
            )
        with (
            t.subTest('raises ValueError above the limit of plan'),
            patch(f'{SRC}.TABLE_LIMIT', len(data) - 1),
        ):
            t.write_whole.reset_mock()

            with t.assertRaises(ValueError) as caught:
                t.streams_file.save([second, first])

            t.assertEqual(
                str(caught.exception),
                f'the streams table passes {len(data) - 1} bytes, the most '
                'that plan reads; give --path and another --out for each part '
                'of the library',
            )
            t.write_whole.assert_not_called()

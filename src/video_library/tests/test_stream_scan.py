from contextlib import suppress
from errno import ENOSPC
from pathlib import Path
from signal import SIG_BLOCK, SIG_SETMASK, SIGINT
from unittest import TestCase
from unittest.mock import (
    ANY,
    MagicMock,
    Mock,
    PropertyMock,
    call,
    patch,
    sentinel,
)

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


ACT = (
    '3 failed reads in a row; act on their causes, then run the same command '
    'again, or give --path for other folders'
)
MOUNT = (
    '3 failed reads in a row; if the drive is not mounted, mount it, then run '
    'the same command again; if it is mounted, run inspect scan to a new save '
    'file, then this command with that file'
)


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
        t.root = t.RootFolder.return_value.__enter__.return_value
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

    @patch.object(StreamScan, '_check_out', autospec=True)
    @patch.object(StreamScan, '_check_root', autospec=True)
    @patch.object(StreamScan, '_read_video', autospec=True)
    @patch.object(StreamScan, '_unread', autospec=True)
    def test_run_keeps_rows(
        t, unread: Mock, read_video: Mock, check_root: Mock, _: Mock
    ) -> None:
        video = listed('b.mkv')
        t.stream_scan._videos = [listed('a.mkv'), video]
        t.stream_scan._rows = {
            'a.mkv': row('a.mkv'),
            'b.mkv': row('b.mkv', container=''),
        }
        unread.return_value = [video]
        read_video.return_value = None

        t.stream_scan.run()

        check_root.assert_called_once_with(t.stream_scan)
        t.assertEqual(t.lines[2], 'videos: 2; read before: 1; to read: 1')
        t.assertEqual(t.lines[-1], 'unreadable: 1 of 1')
        unread.assert_called_once_with(t.stream_scan, t.root)
        read_video.assert_called_once_with(
            t.stream_scan, video, t.reader, t.root
        )

    @patch.object(StreamScan, '_check_root', autospec=True)
    @patch.object(StreamScan, '_check_out', autospec=True)
    def test_run_checks_the_out_before_the_reader(
        t, check_out: Mock, check_root: Mock
    ) -> None:
        check_out.side_effect = ValueError('refused')
        t.stream_scan._videos = []
        t.stream_scan._rows = {}

        with t.assertRaises(ValueError) as caught:
            t.stream_scan.run()

        t.assertIs(caught.exception, check_out.side_effect)
        check_root.assert_called_once_with(t.stream_scan)
        check_out.assert_called_once_with(t.stream_scan, t.root)
        t.reader.test.assert_not_called()

    @patch.object(StreamScan, '_check_out', autospec=True)
    @patch.object(StreamScan, '_check_root', autospec=True)
    @patch.object(StreamScan, '_read_video', autospec=True)
    @patch.object(StreamScan, '_unread', autospec=True)
    def test_run(
        t, unread: Mock, read_video: Mock, check_root: Mock, _: Mock
    ) -> None:
        videos = [listed('a.mkv'), listed('b.mkv')]
        t.stream_scan._videos = videos
        unread.return_value = videos
        read_video.return_value = None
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
                    'unreadable: 0 of 2',
                ],
            )
            t.assertEqual(
                [found.args[1] for found in read_video.mock_calls], videos
            )
            [saved] = t.table.save.call_args.args
            t.assertEqual(list(saved), [row('a.mkv'), row('b')])
            check_root.assert_called_once_with(t.stream_scan)
            t.reader.test.assert_called_once_with()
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
        with t.subTest('quotes the reader and the streams file'):
            t.lines.clear()
            t.stream_scan._program = '/bin/the reader'
            t.stream_scan._out = Path('the out.tsv')
            t.stream_scan._rows = dict.fromkeys(('a.mkv', 'b.mkv'), row('x'))

            t.stream_scan.run()

            t.assertEqual(
                (t.lines[0], t.lines[3]),
                (
                    "reader: '/bin/the reader', MediaInfoLib 24.01",
                    "streams file written to 'the out.tsv'",
                ),
            )
        with t.subTest('cuts a long root'):
            t.lines.clear()
            t.stream_scan._root = f'/{"x" * 200}'
            t.stream_scan._rows = dict.fromkeys(('a.mkv', 'b.mkv'), row('x'))

            t.stream_scan.run()

            t.assertEqual(t.lines[1], f"root: '/{'x' * 199}'...")
        with t.subTest('saves again after an interrupt of the last save'):
            t.table.save.reset_mock()
            t.table.save.side_effect = [KeyboardInterrupt, None]

            with t.assertRaises(KeyboardInterrupt):
                t.stream_scan.run()

            t.assertEqual(t.table.save.call_count, 2)

    @patch.object(StreamScan, '_check_out', autospec=True)
    @patch.object(StreamScan, '_check_root', autospec=True)
    @patch.object(StreamScan, '_save', autospec=True)
    @patch.object(StreamScan, '_read_videos', autospec=True)
    def test_run_saves_before_a_stop(
        t, read_videos: Mock, save: Mock, check_root: Mock, _: Mock
    ) -> None:
        t.stream_scan._videos = []
        t.stream_scan._rows = {}
        for stop in (
            stream_scan.ReaderStop(sentinel.stop),
            stream_scan._FailuresInARow('3 failed reads'),
            KeyboardInterrupt(),
        ):
            with t.subTest(type(stop).__name__):
                save.reset_mock()
                read_videos.side_effect = stop

                with t.assertRaises(type(stop)) as caught:
                    t.stream_scan.run()

                t.assertIs(caught.exception, stop)
                save.assert_called_once_with(t.stream_scan)
        check_root.assert_called_with(t.stream_scan)

    @patch(f'{SRC}._READS_PER_SAVE', 4)
    @patch(f'{SRC}._check_drive', autospec=True)
    @patch.object(StreamScan, '_save', autospec=True)
    @patch.object(StreamScan, '_read_video', autospec=True)
    def test__read_videos(
        t, read_video: Mock, save: Mock, check_drive: Mock
    ) -> None:
        videos = [listed(f'{number}.mkv') for number in range(9)]
        late = stream_scan._FailedRead('no answer', of_drive=True)
        broken = stream_scan._FailedRead('an error')
        changed = stream_scan._FailedRead('changed', outdated=True)
        for label, failed, count, saves, tests, text in (
            ('saves after each 4 reads', {}, 9, 2, 0, ''),
            (
                'goes on after 2 failures of the drive in a row',
                dict.fromkeys((0, 1, 3, 4, 7, 8), late),
                *(9, 2, 0, ''),
            ),
            (
                'raises after 3 failures of the drive in a row',
                dict.fromkeys((1, 3, 4, 5), late),
                *(6, 1, 0, ACT),
            ),
            (
                'tests the drive after another video that needs a new scan',
                {0: changed, 1: late, 2: late, 3: late},
                *(4, 0, 0, ACT),
            ),
            (
                'counts the drive beside another failure',
                {0: late, 1: broken, 2: late, 3: late},
                *(4, 0, 0, ACT),
            ),
            (
                'tests the reader after each 3 other failures',
                dict.fromkeys(range(7), broken),
                *(9, 2, 2, ''),
            ),
            (
                'starts the count again after a good test',
                {0: late, 1: late, 2: broken, 3: broken, 4: broken, 5: late},
                *(9, 2, 1, ''),
            ),
        ):
            with t.subTest(label):
                read_video.reset_mock()
                results = map(failed.get, range(9))
                read_video.side_effect = lambda *_, left=results: next(left)
                save.reset_mock()
                reader = Mock(spec=['test'])
                check_drive.reset_mock()
                check_drive.side_effect = stream_scan._FailuresInARow(text)
                stopped = ''

                try:
                    t.stream_scan._read_videos(videos, reader, sentinel.root)
                except stream_scan._FailuresInARow as stop:
                    stopped = str(stop)

                t.assertEqual(stopped, text)
                t.assertEqual(read_video.call_count, count)
                read_video.assert_called_with(
                    t.stream_scan, videos[count - 1], reader, sentinel.root
                )
                t.assertEqual(save.call_count, saves)
                t.assertEqual(reader.test.call_count, tests)
                if text:
                    check_drive.assert_called_once_with(
                        [late] * 3, videos[count:], sentinel.root
                    )
        with t.subTest('starts the count again when the drive answers'):
            results = iter([*[late] * 6, None, None, None])
            read_video.side_effect = lambda *_: next(results)
            check_drive.reset_mock()
            check_drive.side_effect = None

            t.stream_scan._read_videos(videos, reader, sentinel.root)

            t.assertEqual(
                check_drive.mock_calls,
                [
                    call([late] * 3, videos[3:], sentinel.root),
                    call([late] * 3, videos[6:], sentinel.root),
                ],
            )

    def test__save(t) -> None:
        t.stream_scan._videos = [listed('a.mkv'), listed('b.mkv')]
        t.stream_scan._rows = {'b.mkv': row('b.mkv'), 'c.mkv': row('c.mkv')}

        t.stream_scan._save()

        [saved] = t.table.save.call_args.args
        t.assertEqual(list(saved), [row('b.mkv'), row('c.mkv')])
        t.assertEqual(t.lines, ['saved: 1 of 2'])

    def test__missing_stop(t) -> None:
        t.stream_scan._videos = [listed('a.mkv')]
        t.stream_scan._rows = {}
        new_scan = (
            'run inspect scan to a new save file, then this command with that '
            'file.'
        )
        for outdated, of_video, way_out in (
            (False, False, 'run the same command again to read it.'),
            (True, False, new_scan),
            (True, True, new_scan),
            (
                False,
                True,
                (
                    'run the same command again to read it; if a read fails '
                    'again, play that video; plan runs without its row.'
                ),
            ),
        ):
            with t.subTest(outdated=outdated, of_video=of_video):
                t.stream_scan._outdated = outdated
                t.stream_scan._of_video = of_video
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
                "the root holds a control character: '/dri\\x1bve'; rename "
                'the '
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

    @patch(f'{SRC}.realpath', autospec=True, side_effect=str)
    def test__check_root_cuts_a_long_path(t, _: Mock) -> None:
        for label, root, out in (
            ('a root with a control character', f'/{"x" * 200}\x1b', '/out'),
            ('an --out in the root', '/', f'/{"x" * 200}'),
        ):
            with t.subTest(label):
                t.stream_scan._root = root
                t.stream_scan._out = Path(out)

                with t.assertRaises(ValueError) as caught:
                    t.stream_scan._check_root()

                t.assertRegex(str(caught.exception), " '/x{199}'[.]{3}; ")

    @patch(f'{SRC}.realpath', autospec=True, return_value='/second/out.tsv')
    def test__check_out(t, realpath: Mock) -> None:
        out = Path(f'o\x1b{"x" * 200}')
        t.stream_scan._out = out
        with t.subTest('raises ValueError below a second name of the root'):
            t.root.holds.return_value = True

            with t.assertRaises(ValueError) as caught:
                t.stream_scan._check_out(t.root)

            t.assertEqual(
                str(caught.exception),
                '--out lies in the root by another name: '
                f"'o\\x1b{'x' * 198}'...; give a file in a folder outside the "
                'library',
            )
            realpath.assert_called_once_with(out)
            t.root.holds.assert_called_once_with(Path('/second/out.tsv'))
        with t.subTest('passes an --out outside the root'):
            t.root.holds.return_value = False
            t.stream_scan._check_out(t.root)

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
                shown = folder.rstrip('/') or "''"

                with t.assertRaises(ValueError) as caught:
                    _ = t.stream_scan._starts

                t.assertEqual(
                    str(caught.exception),
                    f'no listed folder {shown}; give --path as the save file '
                    'lists it, such as shows/show.x',
                )

    @patch.object(StreamScan, '_keeps', autospec=True)
    def test__unread(t, keeps: Mock) -> None:
        video = listed('b.mkv')
        t.stream_scan._videos = [listed('a.mkv'), video]
        keeps.side_effect = [True, False]

        ret = t.stream_scan._unread(sentinel.root)

        t.assertEqual(ret, [video])
        keeps.assert_called_with(t.stream_scan, 'b.mkv', sentinel.root)

    @patch(f'{SRC}._state_of', autospec=True)
    def test__keeps(t, state_of: Mock) -> None:
        root = MagicMock(spec=['opened'])
        refusal = stream_scan.ReadRefusal('missing', 'a.mkv')
        held = {'a.mkv': row('a.mkv')}
        for label, rows, state, keeps, left in (
            ('no row', {}, ('5', '77'), False, {}),
            ('an equal state', held, ('5', '77'), True, held),
            ('another time', held, ('5', '78'), False, {}),
            ('another size', held, ('6', '77'), False, {}),
            ('a video that does not open', held, refusal, False, held),
            ('a failed call', held, OSError(5, 'I/O error'), False, held),
        ):
            with t.subTest(label):
                state_of.side_effect = [state]
                t.stream_scan._rows = dict(rows)

                ret = t.stream_scan._keeps('a.mkv', root)

                t.assertIs(ret, keeps)
                t.assertEqual(t.stream_scan._rows, left)

    @patch(f'{SRC}._row_of', autospec=True)
    def test__read_video(t, row_of: Mock) -> None:
        video = listed('a\x1b.mkv')
        t.stream_scan._rows = {video.path: row(video.path)}
        with t.subTest('prints the cause of a failure and keeps no row'):
            row_of.side_effect = stream_scan._FailedRead(
                'missing', outdated=True
            )

            ret = t.stream_scan._read_video(
                video, sentinel.reader, sentinel.root
            )

            t.assertIs(ret, row_of.side_effect)
            t.assertEqual(t.lines, ["failed: missing: 'a\\x1b.mkv'"])
            t.assertIs(t.stream_scan._outdated, True)
            t.assertIs(t.stream_scan._of_video, False)
            t.assertEqual(t.stream_scan._rows, {})
            row_of.assert_called_once_with(
                video, sentinel.reader, sentinel.root
            )
        for label, found, lines in (
            ('keeps a row', row(video.path), []),
            (
                'prints a video without a container',
                row(video.path, container=''),
                ["unreadable: 'a\\x1b.mkv'"],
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
        with t.subTest('holds that a damaged video can be the cause'):
            for damaged in (True, False):
                row_of.side_effect = stream_scan._FailedRead(
                    'an error', of_video=damaged
                )
                t.stream_scan._read_video(
                    video, sentinel.reader, sentinel.root
                )

            t.assertIs(t.stream_scan._of_video, True)
        with t.subTest('cuts a long path'):
            t.lines.clear()
            row_of.side_effect = stream_scan._FailedRead('missing')

            t.stream_scan._read_video(
                listed('x' * 201), sentinel.reader, sentinel.root
            )

            t.assertEqual(t.lines, [f"failed: missing: '{'x' * 200}'..."])

    def test__rows(t) -> None:
        kept = row('a.mkv')
        t.stream_scan._listed = [
            listed('a.mkv'), listed('b.mkv', 6), listed('d.mkv'),
        ]  # fmt: skip
        t.table.load.return_value = [
            kept, row('b.mkv'), row('c.mkv'), row('d.mkv', container=''),
        ]  # fmt: skip

        ret = t.stream_scan._rows

        t.assertEqual(ret, {'a.mkv': kept})

    def test__table(t) -> None:
        ret = t.stream_scan._table

        t.assertIs(ret, t.table)
        t._StreamsFile.assert_called_once_with(Path('out.tsv'))

    def test__missing(t) -> None:
        t.stream_scan._videos = [listed('a.mkv'), listed('b.mkv')]
        t.stream_scan._rows = {'b.mkv': row('b.mkv'), 'c.mkv': row('c.mkv')}

        ret = t.stream_scan._missing

        t.assertEqual(ret, 1)

    def test__unreadable(t) -> None:
        t.stream_scan._rows = {
            'a.mkv': row('a.mkv'),
            'b.mkv': row('b.mkv', container=''),
        }

        ret = t.stream_scan._unreadable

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
        late = stream_scan.Cause.NO_ANSWER
        for label, opened, states, reading, cause in (
            ('a refusal', refusal, [], None, 'link'),
            (
                'a missing video',
                stream_scan.ReadRefusal('missing', 'a.mkv'),
                [],
                None,
                'missing',
            ),
            (
                'no answer in time',
                None,
                [('5', '77')],
                Mock(spec=['cells', 'cause'], cells=None, cause=late),
                late,
            ),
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
                    cause in ('link', 'missing', 'changed since the scan'),
                )
                t.assertIs(
                    caught.exception.of_drive,
                    cause in ('missing', 'I/O error', late),
                )
                t.assertIs(
                    caught.exception.of_video,
                    label in ('no answer in time', 'a failed read'),
                )
                t.assertIs(caught.exception.late, cause == late)

    @patch(f'{SRC}._check_start', autospec=True)
    def test_checks_the_start_without_a_container(
        t, check_start: Mock
    ) -> None:
        with t.subTest('a row with a container needs no check'):
            ret = stream_scan._row_of(listed('a.mkv'), t.reader, t.root)

            t.assertEqual(ret, _VideoRow('a.mkv', CELLS, '5', '77'))
            check_start.assert_not_called()
        empty = CELLS._replace(container='')
        t.reader.read.return_value.cells = empty
        with t.subTest('gives the row after the check'):
            t.state_of.side_effect = [('5', '77'), ('5', '77')]

            ret = stream_scan._row_of(listed('a.mkv'), t.reader, t.root)

            t.assertEqual(ret, _VideoRow('a.mkv', empty, '5', '77'))
            check_start.assert_called_once_with(7)
        with t.subTest('raises the failure of the check'):
            t.state_of.side_effect = [('5', '77'), ('5', '77')]
            failure = stream_scan._FailedRead('cause')
            check_start.side_effect = failure

            with t.assertRaises(stream_scan._FailedRead) as caught:
                stream_scan._row_of(listed('a.mkv'), t.reader, t.root)

            t.assertIs(caught.exception, failure)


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


@patch(f'{SRC}.os', autospec=True)
class CheckStartTests(TestCase):
    """Unit tests for video_library.stream_scan._check_start."""

    def test_reads_the_first_bytes(t, os: Mock) -> None:
        stream_scan._check_start(7)
        os.pread.assert_called_once_with(7, 4096, 0)

    def test_raises_the_cause_of_a_failed_read(t, os: Mock) -> None:
        os.pread.side_effect = OSError(5, 'I/O error')

        with t.assertRaises(stream_scan._FailedRead) as caught:
            stream_scan._check_start(7)

        t.assertEqual(str(caught.exception), 'I/O error')
        t.assertTrue(caught.exception.of_drive)
        t.assertTrue(caught.exception.of_video)


@patch(f'{SRC}._drive_answers', autospec=True)
class CheckDriveTests(TestCase):
    """Unit tests for video_library.stream_scan._check_drive."""

    def setUp(t) -> None:
        t.late = stream_scan._FailedRead('no answer', of_drive=True, late=True)

    def test_raises_for_a_fault_of_the_drive(t, drive_answers: Mock) -> None:
        late = t.late
        failed = stream_scan._FailedRead('I/O error', of_drive=True)
        missing = stream_scan._FailedRead(
            'missing', outdated=True, of_drive=True
        )
        unanswered = f"{ACT}; no answer to a short read of '{'b' * 200}'..."
        for label, failures, answers, text in (
            ('no answer', [late, late, late], False, unanswered),
            ('a failed call', [late, failed, late], True, ACT),
            ('a missing video', [late, missing, late], True, MOUNT),
        ):
            with t.subTest(label):
                drive_answers.return_value = answers

                with t.assertRaises(stream_scan._FailuresInARow) as caught:
                    stream_scan._check_drive(
                        failures, [listed('b' * 201)], sentinel.root
                    )

                t.assertEqual(str(caught.exception), text)

    def test_passes_after_3_time_limits(t, drive_answers: Mock) -> None:
        with t.subTest('the drive gives the next video'):
            drive_answers.return_value = True

            stream_scan._check_drive(
                [t.late] * 3, [listed('b.mkv'), listed('c.mkv')], sentinel.root
            )

            drive_answers.assert_called_once_with('b.mkv', sentinel.root)
        with t.subTest('no video is left'):
            drive_answers.reset_mock()
            stream_scan._check_drive([t.late] * 3, [], sentinel.root)
            drive_answers.assert_not_called()


class DriveAnswersTests(TestCase):
    """Unit tests for video_library.stream_scan._drive_answers."""

    @patch(f'{SRC}.Thread', autospec=True)
    def test_waits_10_seconds_for_the_read(t, thread: Mock) -> None:
        def answer(_: float) -> None:
            """End the read in time."""
            *_, answered = thread.call_args.kwargs['args']
            answered.set()

        for label, wait, answers in (
            ('an answer in time', answer, True),
            ('no answer in time', None, False),
        ):
            with t.subTest(label):
                thread.reset_mock()
                thread.return_value.join.side_effect = wait

                ret = stream_scan._drive_answers('b.mkv', sentinel.root)

                t.assertIs(ret, answers)
                thread.assert_called_once_with(
                    target=stream_scan._read_start,
                    args=('b.mkv', sentinel.root, ANY),
                    daemon=True,
                )
                t.assertEqual(
                    thread.return_value.mock_calls,
                    [call.start(), call.join(10)],
                )


class ReadStartTests(TestCase):
    """Unit tests for video_library.stream_scan._read_start."""

    @patch(f'{SRC}.os', autospec=True)
    def test_sets_the_answer_after_the_read(t, os: Mock) -> None:
        refusal = stream_scan.ReadRefusal('missing', 'b.mkv')
        error = OSError(5, 'I/O error')
        late = TimeoutError(110, 'Connection timed out')
        opens, reads = call.opened('b.mkv'), call.read(7, 4096)
        answers = call.set()
        for label, opened, read, steps in (
            ('the first bytes', None, None, [opens, reads, answers]),
            ('a refusal', refusal, None, [opens, answers]),
            ('a failed open', error, None, [opens, answers]),
            ('a failed read', None, error, [opens, reads, answers]),
            ('no answer after a late open', late, None, [opens]),
            ('no answer after a late read', None, late, [opens, reads]),
        ):
            with t.subTest(label):
                # 1 mock for the root, the read and the answer keeps their
                # order.
                run = MagicMock(spec=['opened', 'read', 'set'])
                run.opened.return_value.__enter__.return_value = 7
                run.opened.side_effect = opened
                run.read.side_effect = read
                os.read = run.read

                stream_scan._read_start('b.mkv', run, run)

                t.assertEqual(run.method_calls, steps)


class VideoRowTests(TestCase):
    """Unit tests for video_library.stream_scan._VideoRow."""

    @patch(f'{SRC}.StreamCells.in_form', new_callable=PropertyMock)
    def test_of(t, in_form: Mock) -> None:
        in_form.return_value = True
        kept = row('a.mkv')
        with t.subTest('gives the row of its line'):
            ret = _VideoRow.of(kept.line)
            t.assertEqual(ret, kept)
        for label, line in (
            ('a line of 9 fields', kept.line.rpartition('\t')[0]),
            ('a line of 11 fields', f'{kept.line}\t'),
            ('an empty line', ''),
            ('a time that is no number', f'{kept.line}\r'),
        ):
            with t.subTest(label):
                ret = _VideoRow.of(line)
                t.assertIsNone(ret)
        with t.subTest('a cell out of form'):
            in_form.return_value = False
            ret = _VideoRow.of(kept.line)
            t.assertIsNone(ret)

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
        patcher = patch.object(
            _StreamsFile, '_state', new_callable=PropertyMock
        )
        t.state = patcher.start()
        t.addCleanup(patcher.stop)
        t.state.return_value = None

    @patch(f'{SRC}.trusted_lines', autospec=True)
    def test_load(t, trusted_lines: Mock) -> None:
        with t.subTest('gives no row without a file'):
            ret = t.streams_file.load()
            t.assertEqual(ret, [])
        with (
            t.subTest('raises ValueError without a folder'),
            patch.object(Path, 'is_dir', autospec=True, return_value=False),
        ):
            with t.assertRaises(ValueError) as caught:
                t.streams_file.load()

            t.assertEqual(
                str(caught.exception),
                'no folder for the streams file out.tsv; make the folder, or '
                'give another --out',
            )
        t.state.return_value = (1, 2, 3)
        with t.subTest('gives each row in form'):
            kept = row('a.mkv')
            trusted_lines.return_value = [HEADER, kept.line, 'a\tb']

            ret = t.streams_file.load()

            t.assertEqual(ret, [kept])
            trusted_lines.assert_called_once_with(
                Path('out.tsv'),
                stop='another account can write the streams file, so its rows '
                'can be false; give a new --out in a folder that only your '
                'account can write, on a drive that holds modes, or, when no '
                'other account wrote the file, take the write access of group '
                'and others away with chmod go-w',
            )
        for label, lines in (
            ('an empty file', []),
            ('another header', [HEADER.rpartition('\t')[0]]),
        ):
            with t.subTest('raises ValueError', file=label):
                trusted_lines.return_value = lines

                with t.assertRaises(ValueError) as caught:
                    t.streams_file.load()

                t.assertEqual(
                    str(caught.exception),
                    'the file at --out is not a table of inspect streams: '
                    'out.tsv; give another --out, or remove the file',
                )

    @patch.object(Path, 'is_dir', autospec=True, return_value=False)
    @patch(f'{SRC}.trusted_lines', autospec=True, return_value=[])
    def test_each_stop_cuts_a_long_path(t, *_: Mock) -> None:
        t.streams_file._path = Path(f'/{"x" * 200}')
        for label, state, stopped in (
            ('no folder', None, t.streams_file.load),
            ('not a table', (1, 2, 3), t.streams_file.load),
            ('another file', (4, 5, 6), lambda: t.streams_file.save([])),
        ):
            with t.subTest(label):
                t.state.return_value = state

                with t.assertRaises(ValueError) as caught:
                    stopped()

                t.assertRegex(str(caught.exception), " '/x{199}'[.]{3}; ")

    def test_save_after_a_load(t) -> None:
        with t.subTest('replaces the file of the load, then its own'):
            t.streams_file._last_state = (1, 2, 3)
            t.state.side_effect = [(1, 2, 3), (4, 5, 6), (4, 5, 6), None]

            t.streams_file.save([])
            t.streams_file.save([])

            t.assertEqual(
                [found.kwargs['new'] for found in t.write_whole.mock_calls],
                [False, False],
            )
        for label, last, state in (
            ('another file', (1, 2, 3), (4, 2, 3)),
            ('a new file', None, (1, 2, 3)),
            ('no file', (1, 2, 3), None),
        ):
            with t.subTest('raises ValueError', found=label):
                t.write_whole.reset_mock()
                t.streams_file._last_state = last
                t.state.side_effect = [state]

                with t.assertRaises(ValueError) as caught:
                    t.streams_file.save([])

                t.assertEqual(
                    str(caught.exception),
                    'another program changed the streams file: out.tsv; run '
                    'the same command again, or give another --out',
                )
                t.write_whole.assert_not_called()

    def test_save_keeps_the_state_after_a_failed_write(t) -> None:
        t.write_whole.side_effect = OSError(ENOSPC, 'No space left')
        t.state.side_effect = [None, (1, 2, 3)]

        with t.assertRaises(OSError):
            t.streams_file.save([])

        t.assertIsNone(t.streams_file._last_state)

    @patch(f'{SRC}._interrupt_held', autospec=True)
    def test_save_holds_an_interrupt_back(t, interrupt_held: Mock) -> None:
        held = interrupt_held.return_value
        t.write_whole.side_effect = lambda *_, **__: (
            held.__enter__.assert_called_once_with(),
            held.__exit__.assert_not_called(),
        )

        t.streams_file.save([])

        t.write_whole.assert_called_once()
        held.__exit__.assert_called_once_with(None, None, None)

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


class InterruptHeldTests(TestCase):
    """Unit tests for video_library.stream_scan._interrupt_held."""

    @patch(f'{SRC}.pthread_sigmask', autospec=True)
    def test_blocks_the_signal_for_the_block(t, sigmask: Mock) -> None:
        sigmask.return_value = sentinel.mask
        for error in (None, ValueError):
            with t.subTest(error=error):
                sigmask.reset_mock()

                with suppress(ValueError), stream_scan._interrupt_held():
                    sigmask.assert_called_with(SIG_BLOCK, [SIGINT])
                    if error:
                        raise error

                sigmask.assert_called_with(SIG_SETMASK, sentinel.mask)

    @patch(f'{SRC}.pthread_sigmask', autospec=True)
    def test_restores_the_mask_after_an_interrupt_of_its_start(
        t, sigmask: Mock
    ) -> None:
        def interrupted(how: int, signals: list[int]) -> object:
            """Raise the interrupt that comes right before the block of the
            signal. The call has then changed the mask."""
            if (how, signals) == (SIG_BLOCK, [SIGINT]):
                raise KeyboardInterrupt
            return sentinel.mask

        sigmask.side_effect = interrupted

        with t.assertRaises(KeyboardInterrupt), stream_scan._interrupt_held():
            pass

        sigmask.assert_called_with(SIG_SETMASK, sentinel.mask)


class StreamsFileStateTests(TestCase):
    """Unit tests for video_library.stream_scan._StreamsFile._state."""

    @patch(f'{SRC}.os', autospec=True)
    def test__state(t, os: Mock) -> None:
        streams_file = _StreamsFile(Path('out.tsv'))
        with t.subTest('gives the inode, the size and the time'):
            os.lstat.return_value = Mock(
                spec=['st_ino', 'st_size', 'st_mtime_ns'],
                st_ino=1, st_size=2, st_mtime_ns=3,
            )  # fmt: skip

            ret = streams_file._state

            t.assertEqual(ret, (1, 2, 3))
            os.lstat.assert_called_once_with(Path('out.tsv'))
        with t.subTest('returns None without a file'):
            os.lstat.side_effect = FileNotFoundError
            ret = streams_file._state
            t.assertIsNone(ret)

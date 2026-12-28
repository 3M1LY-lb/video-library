from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, Mock, PropertyMock, patch, sentinel

from video_library import crc32_scan
from video_library.crc32_scan import Crc32Scan, _Crc32Row, _NotRead

SRC = 'video_library.crc32_scan'
HEADER = 'path\tsize\texpected\tactual\tresult'
A = 'a.[ABCD1234].mkv'
B = 'b.[ABCD1234].mkv'
STOP = (
    '3 failed reads in a row; if the drive is not mounted, mount it; if it is '
    'mounted, act on the causes, or make a new listing; then run the same '
    'command again, or give --path for other folders'
)


def listed(path: str, size: int = 5) -> crc32_scan.ListedFile:
    """Return a listed file."""
    return crc32_scan.ListedFile(path, size)


def row(path: str, actual: str = 'ABCD1234', size: str = '5') -> _Crc32Row:
    """Return the row of the video at `path`."""
    return _Crc32Row(path, size, 'ABCD1234', actual)


class Crc32ScanTests(TestCase):
    """Unit tests for video_library.crc32_scan.Crc32Scan."""

    RootFolder: MagicMock
    ScanTable: MagicMock

    def setUp(t) -> None:
        for target in ('RootFolder', 'ScanTable'):
            patcher = patch(f'{SRC}.{target}', autospec=True)
            setattr(t, target, patcher.start())
            t.addCleanup(patcher.stop)
        patcher = patch(f'{SRC}.time_ns', autospec=True, return_value=88)
        patcher.start()
        t.addCleanup(patcher.stop)
        t.root = t.RootFolder.return_value.__enter__.return_value
        t.table = t.ScanTable.return_value
        t.table.opened.return_value.__exit__.return_value = None
        t.lines = []
        t.scope = Mock(spec=['videos', 'listed_cells'])
        t.crc32_scan = Crc32Scan(
            t.scope, Path('/the drive'), Path('the out.tsv'), t.lines.append
        )

    @patch.object(Crc32Scan, '_write', autospec=True)
    @patch.object(Crc32Scan, '_test_videos', autospec=True)
    @patch.object(Crc32Scan, '_untested', new=[listed(B), listed('c')])
    @patch.object(Crc32Scan, '_check_rows', autospec=True)
    def test_run(t, check_rows: Mock, test_videos: Mock, write: Mock) -> None:
        t.crc32_scan._videos = [listed(A), listed(B), listed('c')]
        t.crc32_scan._rows = {A: row(A), B: row(B, '00000000'), 'x': row('x')}
        t.crc32_scan._unchecked = {'x'}

        ret = t.crc32_scan.run()

        t.assertEqual(ret, 1)
        t.assertEqual(
            t.lines,
            [
                "root: '/the drive'",
                'videos: 3; tested before: 1; to read: 2',
                "crc32 file written to 'the out.tsv'",
                'rows: 3',
                'tested: 2; ok: 1; differ: 1; not read: 1',
                (
                    'note: rows of an earlier run: 2; --verified-on gives '
                    'them the date of this run; a new --out tests each video'
                ),
                (
                    'note: rows without a check: 1; the drive does not open '
                    'these videos; a run without --path tests them'
                ),
            ],
        )
        t.table.check_outside.assert_called_once_with('/the drive')
        t.RootFolder.assert_called_once_with('/the drive')
        t.table.opened.assert_called_once_with(t.root)
        check_rows.assert_called_once_with(t.crc32_scan, t.root)
        test_videos.assert_called_once_with(
            t.crc32_scan, [listed(B), listed('c')], t.root
        )
        write.assert_called_once_with(t.crc32_scan)

    @patch.object(Crc32Scan, '_check_rows', autospec=True)
    @patch.object(Crc32Scan, '_save', autospec=True)
    @patch.object(Crc32Scan, '_test_videos', autospec=True)
    def test_run_saves_before_a_stop(
        t, test_videos: Mock, save: Mock, _: Mock
    ) -> None:
        t.crc32_scan._videos = []
        t.crc32_scan._rows = {}
        for stop in (
            crc32_scan._FailuresInARow('3 failed reads'), KeyboardInterrupt()
        ):  # fmt: skip
            with t.subTest(type(stop).__name__):
                save.reset_mock()
                test_videos.side_effect = stop

                with t.assertRaises(type(stop)) as caught:
                    t.crc32_scan.run()

                t.assertIs(caught.exception, stop)
                save.assert_called_once_with(t.crc32_scan)

    def test__table(t) -> None:
        ret = t.crc32_scan._table

        t.assertIs(ret, t.table)
        t.ScanTable.assert_called_once_with(
            Path('the out.tsv'), 'crc32', HEADER
        )

    @patch(f'{SRC}._named_value', autospec=True, side_effect=['', 'ABCD1234'])
    def test__videos(t, named_value: Mock) -> None:
        t.scope.videos = [listed('a.mkv'), listed(B), listed(B)]

        ret = t.crc32_scan._videos

        t.assertEqual(ret, [listed(B)])
        named_value.assert_called_with(B)

    @patch(f'{SRC}.os.fstat', autospec=True)
    def test__check_rows(t, fstat: Mock) -> None:
        file = t.root.opened.return_value.__enter__.return_value
        t.root.opened.return_value.__exit__.return_value = None
        held = {A: row(A)}
        for label, time, size, modified, changed, left in (
            ('no change after the time of the table', 77, 5, 77, 77, held),
            ('a later write', 77, 5, 78, 1, {}),
            ('a later change', 77, 5, 1, 78, {}),
            ('another size', 77, 6, 1, 1, {}),
            ('a table time at the start of the run', 88, 5, 1, 1, held),
        ):
            with t.subTest(label):
                t.table.time_ns = time
                fstat.return_value = Mock(
                    spec=['st_size', 'st_mtime_ns', 'st_ctime_ns'],
                    st_size=size, st_mtime_ns=modified, st_ctime_ns=changed,
                )  # fmt: skip
                t.crc32_scan._rows = dict(held)

                t.crc32_scan._check_rows(t.root)

                t.assertEqual(t.crc32_scan._rows, left)
                t.assertEqual(t.crc32_scan._unchecked, set())
        fstat.assert_called_with(file)
        t.root.opened.assert_called_with(A)
        for stop in (crc32_scan.ReadRefusal('missing', A), OSError(5, 'I/O')):
            with t.subTest('keeps the row for the read', stop=stop):
                t.table.time_ns = 77
                t.root.opened.side_effect = stop
                t.crc32_scan._rows = dict(held)
                t.crc32_scan._unchecked = set()

                t.crc32_scan._check_rows(t.root)

                t.assertEqual(t.crc32_scan._rows, held)
                t.assertEqual(t.crc32_scan._unchecked, {A})
        note = (
            'note: rows dropped: 2; the file at --out has a later time than '
            'this run'
        )
        for label, rows, lines in (
            ('names the count', {A: row(A), B: row(B)}, [note]),
            ('no line without a row', {}, []),
        ):
            with t.subTest('a table time after the start', label=label):
                t.table.time_ns = 89
                t.lines.clear()
                t.crc32_scan._rows = rows

                t.crc32_scan._check_rows(t.root)

                t.assertEqual(t.crc32_scan._rows, {})
                t.assertEqual(t.lines, lines)

    def test__untested(t) -> None:
        t.crc32_scan._videos = [listed(A), listed('c'), listed(B)]
        t.crc32_scan._rows = {A: row(A), B: row(B)}
        t.crc32_scan._unchecked = {B}

        ret = t.crc32_scan._untested

        t.assertEqual(ret, [listed(B), listed('c')])

    def test__rows(t) -> None:
        t.scope.listed_cells = {(A, '5'), (B, '6')}
        with t.subTest('gives the row of each listed video of its size'):
            t.table.load.return_value = [
                row(A).line, row(B).line, row('c.[ABCD1234].mkv').line,
            ]  # fmt: skip

            ret = t.crc32_scan._rows

            t.assertEqual(ret, {A: row(A)})
        with t.subTest('raises ValueError for a row of another program'):
            del t.crc32_scan._rows
            t.table.load.return_value = [row(A).line, 'a\tb']

            with t.assertRaises(ValueError) as caught:
                _ = t.crc32_scan._rows

            t.assertEqual(
                str(caught.exception),
                'line 3 of the file at --out is not a row of inspect crc32: '
                "'the out.tsv'; give another --out",
            )

    @patch.object(Crc32Scan, '_save_is_due', new_callable=PropertyMock)
    @patch.object(Crc32Scan, '_save', autospec=True)
    @patch.object(Crc32Scan, '_test_video', autospec=True)
    def test__test_videos(
        t, test_video: Mock, save: Mock, save_is_due: PropertyMock
    ) -> None:
        videos = [listed(str(number)) for number in range(5)]
        with t.subTest('goes on after failures that are not in a row'):
            test_video.side_effect = [True, True, False, True, True]
            save_is_due.side_effect = [False, True, False, False, True]

            t.crc32_scan._test_videos(videos, t.root)

            t.assertEqual(
                [found.args[1] for found in test_video.mock_calls], videos
            )
            t.assertEqual(save.call_count, 2)
        with t.subTest('stops after 3 failures in a row'):
            test_video.reset_mock()
            test_video.side_effect = [False, True, True, True]
            save_is_due.side_effect = [False] * 3

            with t.assertRaises(crc32_scan._FailuresInARow) as caught:
                t.crc32_scan._test_videos(videos, t.root)

            t.assertEqual(str(caught.exception), STOP)
            t.assertEqual(test_video.call_count, 4)

    @patch(f'{SRC}._content_value', autospec=True)
    def test__test_video(t, content_value: Mock) -> None:
        path = '\x1b.[ABCD1234].mkv'
        shown = "'\\x1b.[ABCD1234].mkv'"
        for actual, lines in (
            ('ABCD1234', []),
            ('00000000', [f'mismatch: {shown}']),
        ):
            with t.subTest(actual):
                content_value.return_value = actual
                t.crc32_scan._rows = {}
                t.crc32_scan._unchecked = {path, 'x'}

                ret = t.crc32_scan._test_video(listed(path), t.root)

                t.assertIs(ret, False)
                t.assertEqual(t.crc32_scan._unchecked, {'x'})
                t.assertEqual(t.crc32_scan._rows, {path: row(path, actual)})
                t.assertEqual(t.lines, lines)
                content_value.assert_called_with(listed(path), t.root)
        for of_drive in (True, False):
            with t.subTest('keeps no row without a value', of_drive=of_drive):
                t.lines.clear()
                content_value.side_effect = _NotRead('the cause', of_drive)
                t.crc32_scan._rows = {path: row(path)}

                ret = t.crc32_scan._test_video(listed(path), t.root)

                t.assertIs(ret, of_drive)
                t.assertEqual(t.crc32_scan._rows, {})
                t.assertEqual(t.lines, [f'not read: {shown}: the cause'])

    @patch.object(Crc32Scan, '_clock', new_callable=PropertyMock)
    def test__save_is_due(t, clock: PropertyMock) -> None:
        t.crc32_scan._last_save = 100
        for seconds, expected in ((159, False), (160, True)):
            with t.subTest(seconds):
                clock.return_value = seconds
                ret = t.crc32_scan._save_is_due
                t.assertIs(ret, expected)

    @patch(f'{SRC}.monotonic', autospec=True)
    def test__clock(t, monotonic: Mock) -> None:
        ret = t.crc32_scan._clock
        t.assertIs(ret, monotonic.return_value)

    @patch.object(Crc32Scan, '_missing', new=1)
    @patch.object(Crc32Scan, '_write', autospec=True)
    def test__save(t, write: Mock) -> None:
        t.crc32_scan._videos = [listed(A), listed(B)]

        t.crc32_scan._save()

        write.assert_called_once_with(t.crc32_scan)
        t.assertEqual(t.lines, ['saved: 1 of 2'])

    @patch.object(Crc32Scan, '_clock', new=sentinel.clock)
    @patch.object(Crc32Scan, '_table_time', new=sentinel.time)
    def test__write(t) -> None:
        t.crc32_scan._rows = {B: row(B), A: row(A)}

        t.crc32_scan._write()

        [saved, time] = t.table.save.call_args.args
        t.assertEqual(list(saved), [row(A).line, row(B).line])
        t.assertIs(time, sentinel.time)
        t.assertIs(t.crc32_scan._last_save, sentinel.clock)

    def test__table_time(t) -> None:
        t.table.time_ns = 77
        for label, unchecked, expected in (
            ('the start of the run', set(), 88),
            ('the earlier time with an unchecked row', {A}, 77),
        ):
            with t.subTest(label):
                t.crc32_scan._unchecked = unchecked
                ret = t.crc32_scan._table_time
                t.assertEqual(ret, expected)

    @patch.object(Crc32Scan, '_results', new=['ok'])
    def test__missing(t) -> None:
        t.crc32_scan._videos = [listed(A), listed(B)]
        ret = t.crc32_scan._missing
        t.assertEqual(ret, 1)

    def test__results(t) -> None:
        t.crc32_scan._videos = [listed(A), listed(B), listed('c')]
        t.crc32_scan._rows = {A: row(A), B: row(B, '00000000'), 'x': row('x')}

        ret = t.crc32_scan._results

        t.assertEqual(ret, ['ok', 'mismatch'])

    @patch.object(Crc32Scan, '_missing', new_callable=PropertyMock)
    @patch.object(Crc32Scan, '_results', new=['ok', 'mismatch', 'ok'])
    def test__counts(t, missing: PropertyMock) -> None:
        missing.return_value = 4
        ret = t.crc32_scan._counts
        t.assertEqual(ret, 'tested: 3; ok: 2; differ: 1; not read: 4')


class NamedValueTests(TestCase):
    """Unit tests for video_library.crc32_scan._named_value."""

    @patch(f'{SRC}.ReleaseName', autospec=True)
    def test_reads_the_file_name(t, release_name: Mock) -> None:
        release_name.return_value.crc32 = sentinel.crc32
        for path in ('a.mkv', 'in/[ABCD1234]/a.mkv'):
            with t.subTest(path):
                ret = crc32_scan._named_value(path)
                t.assertIs(ret, sentinel.crc32)
                release_name.assert_called_with('a.mkv')


class ContentValueTests(TestCase):
    """Unit tests for video_library.crc32_scan._content_value."""

    def setUp(t) -> None:
        patcher = patch(f'{SRC}.os.fstat', autospec=True)
        t.fstat = patcher.start()
        t.addCleanup(patcher.stop)
        t.fstat.return_value = Mock(spec=['st_size'], st_size=5)
        t.root = MagicMock(spec=crc32_scan.RootFolder)
        t.root.opened.return_value.__exit__.return_value = None
        state = {'size': 5, 'dev': 1, 'ino': 2}
        t.root.read.return_value = {
            'before': state,
            'after': dict(state),
            'entry': {'dev': 1, 'ino': 2},
            'bytes': 5,
            'crc32': 'abcd1234',
        }

    def test_gives_the_value_in_upper_case(t) -> None:
        ret = crc32_scan._content_value(listed(A), t.root)

        t.assertEqual(ret, 'ABCD1234')
        t.root.opened.assert_called_once_with(A)
        t.root.read.assert_called_once_with(A)

    def test_reads_no_file_that_it_refuses(t) -> None:
        refusal = crc32_scan.ReadRefusal
        for stop, size, cause, of_drive in (
            (refusal('missing', A), 5, 'missing', True),
            (refusal('link', A), 5, 'link', False),
            (OSError(13, 'Permission denied'), 5, 'Permission denied', True),
            (
                None,
                6,
                'changed since the listing; make a new listing',
                False,
            ),
        ):
            with t.subTest(cause):
                t.root.opened.side_effect = stop
                t.fstat.return_value.st_size = size

                with t.assertRaises(_NotRead) as caught:
                    crc32_scan._content_value(listed(A), t.root)

                t.assertEqual(str(caught.exception), cause)
                t.assertIs(caught.exception.of_drive, of_drive)
        t.root.read.assert_not_called()

    def test_refuses_the_facts_of_a_bad_read(t) -> None:
        changed = 'changed during the read; run the same command again'
        facts = t.root.read.return_value
        for label, found, cause, of_drive in (
            (
                'a read error',
                {'before': {}, 'bytes': 2, 'error': {'text': 'I/O error'}},
                'I/O error',
                True,
            ),
            ('a refusal', {'refused': 'link'}, changed, False),
            ('another count of bytes', {**facts, 'bytes': 6}, changed, False),
            ('another state', {**facts, 'after': {}}, changed, False),
            ('no file of the name', {**facts, 'entry': None}, changed, False),
        ):
            with t.subTest(label):
                t.root.read.return_value = found

                with t.assertRaises(_NotRead) as caught:
                    crc32_scan._content_value(listed(A), t.root)

                t.assertEqual(str(caught.exception), cause)
                t.assertIs(caught.exception.of_drive, of_drive)


class Crc32RowTests(TestCase):
    """Unit tests for video_library.crc32_scan._Crc32Row."""

    @patch(f'{SRC}._named_value', autospec=True, return_value='ABCD1234')
    def test_of(t, named_value: Mock) -> None:
        for line, expected in (
            (f'{A}\t5\tABCD1234\tABCD1234\tok', row(A)),
            (f'{A}\t5\tABCD1234\t00000000\tmismatch', row(A, '00000000')),
            (f'{A}\t5\tABCD1234\tABCD1234\tmismatch', None),
            (f'{A}\t5\tABCD1234\t0000000z\tmismatch', None),
            (f'{A}\t5\t00000000\t00000000\tok', None),
            (f'{A}\t5\tABCD1234\tABCD1234', None),
            (f'{A}\t5\tABCD1234\tABCD1234\tok\tx', None),
            ('', None),
        ):
            with t.subTest(line):
                ret = _Crc32Row.of(line)
                t.assertEqual(ret, expected)
        named_value.assert_called_with(A)
        with t.subTest('a name without a value'):
            named_value.return_value = ''
            ret = _Crc32Row.of('a.mkv\t5\t\t00000000\tmismatch')
            t.assertIsNone(ret)

    def test_line(t) -> None:
        ret = row(A).line
        t.assertEqual(ret, f'{A}\t5\tABCD1234\tABCD1234\tok')

    def test_result(t) -> None:
        for actual, expected in (
            ('ABCD1234', 'ok'), ('00000000', 'mismatch')
        ):  # fmt: skip
            with t.subTest(actual):
                ret = row(A, actual).result
                t.assertEqual(ret, expected)

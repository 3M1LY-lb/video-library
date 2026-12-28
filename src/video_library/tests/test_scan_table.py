from contextlib import suppress
from errno import ENOENT, ENOSPC
from pathlib import Path
from signal import SIG_BLOCK, SIG_SETMASK, SIGINT
from unittest import TestCase
from unittest.mock import MagicMock, Mock, PropertyMock, patch, sentinel

from video_library import scan_table
from video_library.scan_table import ScanTable

SRC = 'video_library.scan_table'
HEADER = 'path\tsize'


class ScanTableTests(TestCase):
    """Unit tests for video_library.scan_table.ScanTable."""

    def setUp(t) -> None:
        patcher = patch(f'{SRC}.write_whole', autospec=True)
        t.write_whole = patcher.start()
        t.addCleanup(patcher.stop)
        t.scan_table = ScanTable(Path('out.tsv'), 'word', HEADER)
        patcher = patch.object(ScanTable, '_state', new_callable=PropertyMock)
        t.state = patcher.start()
        t.addCleanup(patcher.stop)
        t.state.return_value = None
        patcher = patch.object(ScanTable, '_check_folder', autospec=True)
        t.check_folder = patcher.start()
        t.addCleanup(patcher.stop)
        t.scan_table._folder = 3

    @patch(f'{SRC}.realpath', autospec=True, side_effect=str)
    def test_check_outside(t, realpath: Mock) -> None:
        for label, path, shown in (
            ('a table in the root', '/drive/out.tsv', '/drive/out.tsv'),
            ('a long path', f'/drive/{"x" * 200}', f"'/drive/{'x' * 193}'..."),
        ):
            with t.subTest('raises ValueError', path=label):
                t.scan_table._path = Path(path)

                with t.assertRaises(ValueError) as caught:
                    t.scan_table.check_outside('/drive')

                t.assertEqual(
                    str(caught.exception),
                    f'--out lies in the root: {shown}; give a file outside '
                    'the root',
                )
        with t.subTest('passes a table beside the root'):
            t.scan_table._path = Path('/drive.tsv')
            realpath.reset_mock()

            t.scan_table.check_outside('/drive')

            t.assertEqual(realpath.call_count, 2)

    @patch.object(Path, 'is_dir', autospec=True, return_value=True)
    @patch(f'{SRC}.open_folder', autospec=True)
    @patch(f'{SRC}.realpath', autospec=True, return_value='/second/out.tsv')
    def test_opened(
        t, realpath: Mock, open_folder: MagicMock, is_dir: Mock
    ) -> None:
        opened = open_folder.return_value
        opened.__enter__.return_value = 5
        opened.__exit__.return_value = None
        root = Mock(spec=scan_table.RootFolder)
        out = Path(f'above/o\x1b{"x" * 200}')
        shown = f"'above/o\\x1b{'x' * 192}'..."
        t.scan_table._path = out
        for label, path_held, folder_held in (
            ('the path', True, False),
            ('the open folder', False, True),
        ):
            with t.subTest('raises ValueError below the root', by=label):
                root.holds.return_value = path_held
                root.holds_folder.return_value = folder_held

                with (
                    t.assertRaises(ValueError) as caught,
                    t.scan_table.opened(root),
                ):
                    pass

                t.assertEqual(
                    str(caught.exception),
                    f'--out lies in the root by another name: {shown}; give '
                    'a file in a folder outside the library',
                )
        root.holds_folder.return_value = False
        with t.subTest('keeps the folder open for the block'):
            opened.__exit__.reset_mock()

            with t.scan_table.opened(root):
                opened.__exit__.assert_not_called()
                t.assertEqual(t.scan_table._folder, 5)
                held = {*vars(t.scan_table)}

            t.assertLessEqual({'_root', '_folder'}, held)
            t.assertFalse({'_root', '_folder'} & {*vars(t.scan_table)})
            opened.__exit__.assert_called_once_with(None, None, None)
            open_folder.assert_called_with(Path('above'))
            realpath.assert_called_with(out)
            root.holds.assert_called_with(Path('/second/out.tsv'))
            root.holds_folder.assert_called_with(5)
        with t.subTest('drops the folder after an error of the block'):
            with t.assertRaises(KeyError), t.scan_table.opened(root):
                raise KeyError

            t.assertFalse({'_root', '_folder'} & {*vars(t.scan_table)})
        with t.subTest('names the file in an error of the test'):
            root.holds_folder.side_effect = PermissionError(13, 'no', '..')

            with (
                t.assertRaises(PermissionError) as caught,
                t.scan_table.opened(root),
            ):
                pass

            t.assertEqual(caught.exception.filename, str(out))
        with t.subTest('raises ValueError without a folder'):
            is_dir.return_value = False

            with (
                t.assertRaises(ValueError) as caught,
                t.scan_table.opened(root),
            ):
                pass

            t.assertEqual(
                str(caught.exception),
                f'no folder for the word file {shown}; make the folder, or '
                'give another --out',
            )
            is_dir.assert_called_with(Path('above'))

    @patch(f'{SRC}.table_lines', autospec=True)
    def test_load(t, table_lines: Mock) -> None:
        t.scan_table._path = Path('above/out.tsv')
        with t.subTest('gives no row without a file'):
            t.scan_table._last_state = (1, 2, 3)
            table_lines.side_effect = FileNotFoundError(ENOENT, 'gone')

            ret = t.scan_table.load()

            t.assertEqual(ret, [])
            t.assertIsNone(t.scan_table._last_state)
        with t.subTest('names the file in an error of the read'):
            table_lines.reset_mock()
            table_lines.side_effect = PermissionError(13, 'no', 'out.tsv')

            with t.assertRaises(PermissionError) as caught:
                t.scan_table.load()

            t.assertEqual(caught.exception.filename, 'above/out.tsv')
        table_lines.side_effect = None
        with t.subTest('gives the lines below the header'):
            table_lines.reset_mock()
            table_lines.return_value = [HEADER, 'a.mkv\t5', 'a']

            ret = t.scan_table.load()

            t.assertEqual(ret, ['a.mkv\t5', 'a'])
            table_lines.assert_called_once_with(
                Path('above/out.tsv'),
                check=t.scan_table._check_file,
                folder=3,
            )
        for label, lines in (
            ('an empty file', []),
            ('another header', [HEADER.rpartition('\t')[0]]),
        ):
            with t.subTest('raises ValueError', file=label):
                table_lines.return_value = lines

                with t.assertRaises(ValueError) as caught:
                    t.scan_table.load()

                t.assertEqual(
                    str(caught.exception),
                    'the file at --out is not a table of inspect word: '
                    'above/out.tsv; give another --out, or remove the file',
                )

    @patch(f'{SRC}.table_lines', autospec=True, return_value=[])
    def test_each_stop_cuts_a_long_path(t, *_: Mock) -> None:
        t.scan_table._path = Path(f'/{"x" * 200}')
        for label, state, stopped in (
            ('not a table', None, t.scan_table.load),
            ('a new file', (4, 5, 6), lambda: t.scan_table.save([])),
        ):
            with t.subTest(label):
                t.state.return_value = state

                with t.assertRaises(ValueError) as caught:
                    stopped()

                t.assertRegex(str(caught.exception), " '/x{199}'[.]{3}; ")

    def test_save_after_a_load(t) -> None:
        with t.subTest('replaces the file of the load, then its own'):
            t.scan_table._last_state = (1, 2, 3)
            t.state.side_effect = [(1, 2, 3), (4, 5, 6), (4, 5, 6), None]

            t.scan_table.save([])
            t.scan_table.save([])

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
                t.scan_table._last_state = last
                t.state.side_effect = [state]

                with t.assertRaises(ValueError) as caught:
                    t.scan_table.save([])

                t.assertEqual(
                    str(caught.exception),
                    'another program changed the word file: out.tsv; run '
                    'the same command again, or give another --out',
                )
                t.write_whole.assert_not_called()

    def test_save_keeps_the_state_after_a_failed_write(t) -> None:
        t.write_whole.side_effect = OSError(ENOSPC, 'No space left')
        t.state.side_effect = [None, (1, 2, 3)]

        with t.assertRaises(OSError):
            t.scan_table.save([])

        t.assertIsNone(t.scan_table._last_state)

    @patch(f'{SRC}._interrupt_held', autospec=True)
    def test_save_holds_an_interrupt_back(t, interrupt_held: Mock) -> None:
        held = interrupt_held.return_value
        t.write_whole.side_effect = lambda *_, **__: (
            held.__enter__.assert_called_once_with(),
            held.__exit__.assert_not_called(),
        )

        t.scan_table.save([])

        t.write_whole.assert_called_once()
        held.__exit__.assert_called_once_with(None, None, None)

    def test_save(t) -> None:
        data = f'{HEADER}\na\nb\n'.encode()
        with (
            t.subTest('writes the header and each line'),
            patch(f'{SRC}.TABLE_LIMIT', len(data)),
        ):
            t.scan_table.save(['a', 'b'])

            t.write_whole.assert_called_once_with(
                Path('out.tsv'),
                data,
                'word file',
                new=True,
                mode=0o600,
                folder=3,
                time_ns=None,
            )
        with (
            t.subTest('raises ValueError above the limit of plan'),
            patch(f'{SRC}.TABLE_LIMIT', len(data) - 1),
        ):
            t.write_whole.reset_mock()

            with t.assertRaises(ValueError) as caught:
                t.scan_table.save(['a', 'b'])

            t.assertEqual(
                str(caught.exception),
                f'the word table passes {len(data) - 1} bytes, the most '
                'that plan reads; give --path and another --out for each part '
                'of the library',
            )
            t.write_whole.assert_not_called()
        with t.subTest('raises ValueError at another folder'):
            t.check_folder.side_effect = ValueError('the cause')

            with t.assertRaisesRegex(ValueError, '^the cause$'):
                t.scan_table.save([])

            t.check_folder.assert_called_with(t.scan_table)
            t.write_whole.assert_not_called()

    def test_save_gives_the_file_a_time(t) -> None:
        t.scan_table.save([], 7)

        t.assertEqual(t.write_whole.call_args.kwargs['time_ns'], 7)

    def test_time_ns(t) -> None:
        for label, state, expected in (
            ('no file', None, 0),
            ('the time of the state', (1, 2, 3), 3),
        ):
            with t.subTest(label):
                t.scan_table._last_state = state
                ret = t.scan_table.time_ns
                t.assertEqual(ret, expected)


class InterruptHeldTests(TestCase):
    """Unit tests for video_library.scan_table._interrupt_held."""

    @patch(f'{SRC}.pthread_sigmask', autospec=True)
    def test_blocks_the_signal_for_the_block(t, sigmask: Mock) -> None:
        sigmask.return_value = sentinel.mask
        for error in (None, ValueError):
            with t.subTest(error=error):
                sigmask.reset_mock()

                with suppress(ValueError), scan_table._interrupt_held():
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

        with t.assertRaises(KeyboardInterrupt), scan_table._interrupt_held():
            pass

        sigmask.assert_called_with(SIG_SETMASK, sentinel.mask)


class ScanTableCheckFileTests(TestCase):
    """Unit tests for video_library.scan_table.ScanTable._check_file."""

    @patch(f'{SRC}.check_writers', autospec=True)
    def test__check_file(t, check_writers: Mock) -> None:
        table = ScanTable(Path('out.tsv'), 'word', HEADER)
        status = Mock(
            spec=['st_ino', 'st_size', 'st_mtime_ns'],
            st_ino=1, st_size=2, st_mtime_ns=3,
        )  # fmt: skip
        with t.subTest('raises ValueError at a file of another writer'):
            check_writers.side_effect = ValueError('the cause')

            with t.assertRaisesRegex(ValueError, '^the cause$'):
                table._check_file(status)

            t.assertIsNone(table._last_state)
            check_writers.assert_called_once_with(
                Path('out.tsv'),
                'another account can write the word file, so its rows can be '
                'false; give a new --out in a folder that only your account '
                'can write, on a drive that holds modes, or, when no other '
                'account wrote the file, take the write access of group and '
                'others away with chmod go-w',
                status,
            )
        with t.subTest('keeps the state of the file'):
            check_writers.reset_mock()
            check_writers.side_effect = None
            table._check_file(status)
            t.assertEqual(table._last_state, (1, 2, 3))


class ScanTableCheckOpenFolderTests(TestCase):
    """Unit tests for video_library.scan_table.ScanTable._check_open_folder."""

    def test__check_open_folder(t) -> None:
        table = ScanTable(Path('above/out.tsv'), 'word', HEADER)
        table._root = Mock(spec=scan_table.RootFolder)
        table._folder = 3
        with t.subTest('passes a folder outside the root'):
            table._root.holds_folder.return_value = False
            table._check_open_folder()
            table._root.holds_folder.assert_called_once_with(3)
        with t.subTest('raises ValueError at a folder in the root'):
            table._root.holds_folder.return_value = True

            with t.assertRaises(ValueError) as caught:
                table._check_open_folder()

            t.assertEqual(
                str(caught.exception),
                '--out lies in the root by another name: above/out.tsv; give '
                'a file in a folder outside the library',
            )


class ScanTableStateTests(TestCase):
    """Unit tests for video_library.scan_table.ScanTable._state."""

    @patch(f'{SRC}.os', autospec=True)
    def test__state(t, os: Mock) -> None:
        table = ScanTable(Path('above/out.tsv'), 'word', HEADER)
        table._folder = 3
        with t.subTest('gives the inode, the size and the time'):
            os.lstat.return_value = Mock(
                spec=['st_ino', 'st_size', 'st_mtime_ns'],
                st_ino=1, st_size=2, st_mtime_ns=3,
            )  # fmt: skip

            ret = table._state

            t.assertEqual(ret, (1, 2, 3))
            os.lstat.assert_called_once_with('out.tsv', dir_fd=3)
        with t.subTest('reads a path without a last name'):
            table._path = Path('/')
            _ = table._state
            os.lstat.assert_called_with('.', dir_fd=3)
        with t.subTest('returns None without a file'):
            os.lstat.side_effect = FileNotFoundError(ENOENT, 'gone')
            ret = table._state
            t.assertIsNone(ret)


class ScanTableCheckFolderTests(TestCase):
    """Unit tests for video_library.scan_table.ScanTable._check_folder."""

    @patch.object(ScanTable, '_check_open_folder', autospec=True)
    @patch(f'{SRC}.is_folder_at', autospec=True)
    def test__check_folder(
        t, is_folder_at: Mock, check_open_folder: Mock
    ) -> None:
        table = ScanTable(Path('above') / ('x' * 200), 'word', HEADER)
        table._folder = 3
        with t.subTest('passes the open folder'):
            is_folder_at.return_value = True

            table._check_folder()

            is_folder_at.assert_called_once_with(Path('above'), 3)
            check_open_folder.assert_called_once_with(table)
        with t.subTest('raises ValueError at a folder in the root'):
            check_open_folder.reset_mock()
            check_open_folder.side_effect = ValueError('the cause')

            with t.assertRaisesRegex(ValueError, '^the cause$'):
                table._check_folder()
        with t.subTest('raises ValueError at another folder'):
            is_folder_at.return_value = False

            with t.assertRaises(ValueError) as caught:
                table._check_folder()

            t.assertEqual(
                str(caught.exception),
                '--out is no longer in the folder that the run opened: '
                f"'above/{'x' * 194}'...; run the same command again; a table "
                'that a save wrote stays in that folder',
            )

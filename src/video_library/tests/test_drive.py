from errno import EACCES, EIO, ELOOP, ENOENT, ENOTDIR
from os import (
    O_CLOEXEC,
    O_DIRECTORY,
    O_NOFOLLOW,
    O_PATH,
    O_RDONLY,
    W_OK,
)
from pathlib import Path, PurePosixPath
from stat import S_IFDIR, S_IFIFO, S_IFLNK, S_IFREG
from unittest import TestCase
from unittest.mock import (
    MagicMock,
    Mock,
    PropertyMock,
    call,
    create_autospec,
    patch,
)

from video_library import drive

SRC = 'video_library.drive'


def status(mode: int, size: int = 0, device: int = 1) -> Mock:
    """Return a double of the status of a file."""
    return Mock(
        spec=['st_mode', 'st_size', 'st_dev'],
        st_mode=mode, st_size=size, st_dev=device,
    )  # fmt: skip


def walk_to(descriptor: int) -> MagicMock:
    """Return a double of the walk to a folder."""
    walk = MagicMock(spec=['__enter__', '__exit__'])
    walk.__enter__.return_value = descriptor
    return walk


class DriveTests(TestCase):
    """Unit tests for video_library.drive.Drive."""

    def setUp(t) -> None:
        t.drive = drive.Drive(Path('root'))
        t.drive._descriptor = 3

    def test___init__(t) -> None:
        ret = drive.Drive(Path('other'))
        t.assertEqual(ret.root, Path('other'))

    @patch(f'{SRC}.escaped', autospec=True, side_effect='<{}>'.format)
    @patch(f'{SRC}.os', autospec=True)
    def test___enter__(t, os: Mock, escaped: MagicMock) -> None:
        os.O_RDONLY, os.O_DIRECTORY = O_RDONLY, O_DIRECTORY
        with t.subTest('opens the root folder'):
            os.open.return_value = 7

            ret = t.drive.__enter__()

            t.assertIs(ret, t.drive)
            t.assertEqual(t.drive._descriptor, 7)
            os.open.assert_called_once_with(
                Path('root'), O_RDONLY | O_DIRECTORY
            )

        with t.subTest('refuses a root that does not open'):
            os.open.side_effect = OSError(ENOENT, 'No such file or directory')

            with t.assertRaises(drive.DriveRefusal) as caught:
                t.drive.__enter__()

            t.assertEqual(
                str(caught.exception),
                'root does not open: <root>: No such file or directory; '
                'connect the drive, or fix --root',
            )

        with t.subTest('refuses a root without read permission'):
            os.open.side_effect = PermissionError(EACCES, 'Permission denied')

            with t.assertRaises(drive.DriveRefusal) as caught:
                t.drive.__enter__()

            t.assertEqual(
                str(caught.exception),
                'root does not open: <root>: Permission denied; give the '
                'folder read permission and each folder above it search '
                'permission, then run the command again',
            )

    @patch(f'{SRC}.os', autospec=True)
    def test___exit__(t, os: Mock) -> None:
        t.drive.__exit__(None, None, None)

        os.close.assert_called_once_with(3)
        # A read after the block does not reach the closed number.
        with t.assertRaises(AttributeError):
            _ = t.drive.writable
        os.access.assert_not_called()

    @patch(f'{SRC}.os', autospec=True)
    def test_writable(t, os: Mock) -> None:
        os.W_OK = W_OK
        os.access.return_value = False

        ret = t.drive.writable

        t.assertIs(ret, False)
        os.access.assert_called_once_with('.', W_OK, dir_fd=3)

    @patch(f'{SRC}.escaped', autospec=True, side_effect='<{}>'.format)
    @patch(f'{SRC}.samestat', autospec=True)
    @patch(f'{SRC}.os', autospec=True)
    def test_check_root(
        t, os: Mock, samestat: MagicMock, escaped: MagicMock
    ) -> None:
        with t.subTest('passes the folder that the run opened'):
            samestat.return_value = True

            ret = t.drive.check_root()

            t.assertIsNone(ret)
            os.stat.assert_called_once_with(Path('root'))
            os.fstat.assert_called_once_with(3)
            samestat.assert_called_once_with(
                os.stat.return_value, os.fstat.return_value
            )

        for name, same, error in (
            ('refuses another folder', False, None),
            ('refuses a missing root', True, FileNotFoundError()),
            ('refuses a root below a file', True, NotADirectoryError()),
        ):
            with t.subTest(name):
                samestat.return_value = same
                os.stat.side_effect = error

                with t.assertRaises(drive.DriveRefusal) as caught:
                    t.drive.check_root()

                t.assertEqual(
                    str(caught.exception),
                    'root is no longer the folder that the run opened: '
                    '<root>; run the command again',
                )

        with t.subTest('refuses a root that it cannot reach'):
            os.stat.side_effect = PermissionError(EACCES, 'Permission denied')

            with t.assertRaises(drive.DriveRefusal) as caught:
                t.drive.check_root()

            t.assertEqual(
                str(caught.exception),
                'root does not open: <root>: Permission denied; give each '
                'folder above it search permission, then run the command '
                'again',
            )

        with t.subTest('refuses a root whose links form a loop'):
            os.stat.side_effect = OSError(ELOOP, 'loop text')

            with t.assertRaises(drive.DriveRefusal) as caught:
                t.drive.check_root()

            t.assertEqual(
                str(caught.exception),
                'root does not open: <root>: loop text; connect the drive, '
                'or fix --root',
            )

    @patch.object(drive.Drive, 'entry', autospec=True)
    def test_refusal(t, entry: MagicMock) -> None:
        for name, answer, expected in (
            ('gives the text of a refusal', [drive.DriveRefusal('refused')],
             'refused'),
            ('passes a path that holds a file',
             [drive.DriveEntry(True, False, 4, False)], ''),
            ('passes a path that holds nothing', [None], ''),
        ):  # fmt: skip
            with t.subTest(name):
                entry.reset_mock()
                entry.side_effect = answer

                ret = t.drive.refusal('a/b.mkv')

                t.assertEqual(ret, expected)
                entry.assert_called_once_with(t.drive, 'a/b.mkv')

    @patch(f'{SRC}.check_search', autospec=True)
    @patch(f'{SRC}.other_device', autospec=True)
    @patch(f'{SRC}.escaped', autospec=True, side_effect='<{}>'.format)
    @patch(f'{SRC}.folder_below', autospec=True)
    @patch.object(drive.Drive, '_refusals', autospec=True)
    @patch(f'{SRC}.os', autospec=True)
    def test_entry(
        t,
        os: Mock,
        refusals: MagicMock,
        folder_below: MagicMock,
        escaped: MagicMock,
        other_device: MagicMock,
        check_search: MagicMock,
    ) -> None:
        folder_below.return_value.__enter__.return_value = 5
        os.fstat.return_value = status(S_IFDIR)
        with t.subTest('default parameters'):
            os.stat.return_value = status(S_IFREG, 4)

            ret = t.drive.entry('a/b/c.mkv')

            t.assertEqual(ret, drive.DriveEntry(True, False, 4, False))
            folder_below.assert_called_once_with(3, PurePosixPath('a/b'))

        for name, found, expected in (
            ('gives a file and its size', status(S_IFREG, 4),
             (True, False, 4, False)),
            ('gives a folder', status(S_IFDIR, 9), (False, True, 9, False)),
            ('gives a FIFO as neither', status(S_IFIFO),
             (False, False, 0, False)),
            ('marks a file on another device', status(S_IFREG, 4, 2),
             (True, False, 4, True)),
        ):  # fmt: skip
            with t.subTest(name):
                os.reset_mock()
                refusals.reset_mock()
                folder_below.reset_mock()
                check_search.reset_mock()
                os.stat.return_value = found

                ret = t.drive.entry('a/b/c.mkv')

                t.assertEqual(ret, drive.DriveEntry(*expected))
                refusals.assert_called_once_with(t.drive, 'a/b/c.mkv')
                folder_below.assert_called_once_with(3, PurePosixPath('a/b'))
                check_search.assert_called_once_with(5, PurePosixPath('a/b'))
                os.stat.assert_called_once_with(
                    'c.mkv', dir_fd=5, follow_symlinks=False
                )
                os.fstat.assert_called_once_with(3)

        with t.subTest('reads in the open folder of the caller'):
            os.stat.reset_mock()
            folder_below.reset_mock()
            check_search.reset_mock()
            os.stat.return_value = status(S_IFREG, 4)

            ret = t.drive.entry('a/b/c.mkv', 6)

            t.assertEqual(ret, drive.DriveEntry(True, False, 4, False))
            check_search.assert_called_once_with(6, PurePosixPath('a/b'))
            os.stat.assert_called_once_with(
                'c.mkv', dir_fd=6, follow_symlinks=False
            )
            folder_below.assert_not_called()

        with t.subTest('refuses a link at the path'):
            os.stat.return_value = status(S_IFLNK)

            with t.assertRaises(drive.BadFile) as caught:
                t.drive.entry('a/link')

            t.assertEqual(
                str(caught.exception),
                'path <a/link> is a symbolic link; put the file or the '
                'folder itself in place of the link',
            )

        with t.subTest('refuses a folder on another device'):
            os.stat.return_value = status(S_IFDIR, device=2)
            other_device.return_value = drive.BadFile('device refusal')

            with t.assertRaises(drive.BadFile) as caught:
                t.drive.entry('a/b')

            t.assertIs(caught.exception, other_device.return_value)
            other_device.assert_called_once_with('<a/b>')

        for name, number in (
            ('gives None for a missing path', ENOENT),
            ('gives None below a file', ENOTDIR),
        ):
            with t.subTest(name):
                os.stat.side_effect = OSError(number, 'error text')
                ret = t.drive.entry('a/b.mkv')
                t.assertIsNone(ret)

        with t.subTest('raises each other error'):
            os.stat.side_effect = OSError(EIO, 'error text')
            with t.assertRaises(OSError) as caught:
                t.drive.entry('a/b.mkv')
            t.assertIs(caught.exception, os.stat.side_effect)

    @patch(f'{SRC}.os', autospec=True)
    def test__device(t, os: Mock) -> None:
        os.fstat.return_value = status(S_IFDIR, device=7)

        ret = t.drive._device

        t.assertEqual(ret, 7)
        os.fstat.assert_called_once_with(3)

    @patch(f'{SRC}.folder_below', autospec=True)
    @patch.object(drive.Drive, '_refusals', autospec=True)
    @patch(f'{SRC}.os', autospec=True)
    def test_names(
        t, os: Mock, refusals: MagicMock, folder_below: MagicMock
    ) -> None:
        folder_below.return_value.__enter__.return_value = 5
        os.listdir.return_value = ['c.mkv', 'd']

        ret = t.drive.names('a/b')

        t.assertEqual(ret, ['c.mkv', 'd'])
        refusals.assert_called_once_with(t.drive, 'a/b')
        folder_below.assert_called_once_with(3, PurePosixPath('a/b'))
        os.listdir.assert_called_once_with(5)

    @patch(f'{SRC}.escaped', autospec=True, side_effect='<{}>'.format)
    @patch(f'{SRC}.regular_file', autospec=True)
    @patch(f'{SRC}.folder_below', autospec=True)
    @patch.object(drive.Drive, '_refusals', autospec=True)
    def test_content(
        t,
        refusals: MagicMock,
        folder_below: MagicMock,
        regular_file: MagicMock,
        escaped: MagicMock,
    ) -> None:
        folder_below.return_value.__enter__.return_value = 5
        file = regular_file.return_value.__enter__.return_value
        file.read.return_value = b'data'
        with t.subTest('reads the first bytes of the file'):
            ret = t.drive.content('a/b.yaml', 4)

            t.assertEqual(ret, b'data')
            refusals.assert_called_once_with(t.drive, 'a/b.yaml')
            folder_below.assert_called_once_with(3, PurePosixPath('a'))
            regular_file.assert_called_once_with('b.yaml', O_NOFOLLOW, 5)
            file.read.assert_called_once_with(4)

        with t.subTest('names the path of a file that the open refuses'):
            regular_file.side_effect = drive.BadFile('no regular file')

            with t.assertRaises(drive.BadFile) as caught:
                t.drive.content('a/b.yaml', 4)

            t.assertEqual(
                str(caught.exception),
                'bad drive file <a/b.yaml>: no regular file',
            )

    @patch(f'{SRC}.folder_below', autospec=True)
    @patch.object(drive.Drive, '_refusals', autospec=True)
    @patch(f'{SRC}.HeldFolders', autospec=True)
    def test_hold(
        t,
        held_folders: MagicMock,
        refusals: MagicMock,
        folder_below: MagicMock,
    ) -> None:
        with t.subTest('holds each folder 1 time, and closes it at the end'):
            walks = [walk_to(5), walk_to(6)]
            folder_below.side_effect = walks

            with t.drive.hold('a', '.', 'a') as ret:
                for walk in walks:
                    walk.__exit__.assert_not_called()

            t.assertIs(ret, held_folders.return_value)
            held_folders.assert_called_once_with(
                t.drive, {PurePosixPath('a'): 5, PurePosixPath('.'): 6}
            )
            t.assertEqual(
                folder_below.mock_calls,
                [call(3, PurePosixPath('a')), call(3, PurePosixPath('.'))],
            )
            t.assertEqual(
                refusals.call_args_list,
                [call(t.drive, 'a'), call(t.drive, '.')],
            )
            for walk in walks:
                walk.__exit__.assert_called_once()

        with t.subTest('closes the held folders at an error of a walk'):
            walks = [walk_to(5), walk_to(6)]
            folder_below.side_effect = walks
            walks[1].__enter__.side_effect = stop = OSError('error text')

            with (
                t.assertRaises(OSError) as caught,
                t.drive.hold('a', 'b'),
            ):
                t.fail('the block ran')

            t.assertIs(caught.exception, stop)
            walks[0].__exit__.assert_called_once()

    @patch.object(
        drive.Drive, '_name_limit', new_callable=PropertyMock, return_value=4
    )
    def test_is_long_name(t, name_limit: PropertyMock) -> None:
        for path, expected in (
            ('long-folder/abcd', False),
            ('a/abcde', True),
            ('a/\u00e9\u00e9', False),
            ('a/\u00e9\u00e9b', True),
        ):
            with t.subTest(path):
                ret = t.drive.is_long_name(path)
                t.assertIs(ret, expected)

    @patch.object(drive.Drive, 'is_long_name', autospec=True)
    @patch.object(drive.Drive, '_status', autospec=True)
    @patch.object(drive.Drive, '_refusals', autospec=True)
    def test_scratch_refusal(
        t, refusals: MagicMock, status: MagicMock, is_long_name: MagicMock
    ) -> None:
        is_long_name.return_value = False
        other = (
            'scratch path is not a regular file: new/scratch; remove that '
            'entry, then run the command again'
        )
        for name, mode, expected in (
            ('passes a regular file', S_IFREG, ''),
            ('refuses a link', S_IFLNK, other),
            ('refuses a folder', S_IFDIR, other),
            ('refuses a FIFO', S_IFIFO, other),
        ):
            with t.subTest(name):
                status.return_value = Mock(spec=['st_mode'], st_mode=mode)

                ret = t.drive.scratch_refusal('new/scratch')

                t.assertEqual(ret, expected)

        with t.subTest('passes a free path'):
            status.return_value = None

            ret = t.drive.scratch_refusal('new/scratch')

            t.assertEqual(ret, '')
            status.assert_called_with(t.drive, 'new/scratch')

        with t.subTest('takes the refusal of the path'):
            refusals.side_effect = drive.DriveRefusal('refusal')

            ret = t.drive.scratch_refusal('new/scratch')

            t.assertEqual(ret, 'refusal')

    @patch(f'{SRC}.escaped', autospec=True, side_effect='<{!r}>'.format)
    @patch(f'{SRC}.named', autospec=True)
    @patch.object(drive.Drive, '_check_length', autospec=True)
    @patch(f'{SRC}.check_below', autospec=True)
    def test__refusals(
        t,
        check_below: MagicMock,
        check_length: MagicMock,
        named: MagicMock,
        escaped: MagicMock,
    ) -> None:
        with t.subTest('names the full path of the block'):
            with t.drive._refusals('a/b') as ret:
                pass

            t.assertIsNone(ret)
            check_below.assert_called_once_with(PurePosixPath('a/b'))
            check_length.assert_called_once_with(t.drive, 'a/b')
            t.assertEqual(named.mock_calls[0], call(Path('root/a/b')))

        with t.subTest('gives a refusal of the block with a way out'):
            with (
                t.assertRaises(drive.DriveRefusal) as caught,
                t.drive._refusals('a/b'),
            ):
                raise drive.BadFile('refused; a way')

            t.assertEqual(
                str(caught.exception),
                'refused; a way, then run the command again',
            )

        with t.subTest('refuses a path that holds a NUL'):
            with (
                t.assertRaises(drive.DriveRefusal) as caught,
                t.drive._refusals('a\0b'),
            ):
                t.fail('the block ran')

            t.assertEqual(
                str(caught.exception),
                "path holds a NUL character: <'a\\x00b'>; give the plan and "
                'the journal of the run, then run the command again',
            )

        with t.subTest('refuses a path that leaves the root'):
            check_below.side_effect = drive.BadFile('outside; a way')

            with (
                t.assertRaises(drive.DriveRefusal) as caught,
                t.drive._refusals('../b'),
            ):
                t.fail('the block ran')

            t.assertEqual(
                str(caught.exception),
                'outside; a way, then run the command again',
            )

        with t.subTest('passes an error of the system'):
            check_below.side_effect = None
            error = OSError(EACCES, 'error text')
            with t.assertRaises(OSError) as caught, t.drive._refusals('a'):
                raise error
            t.assertIs(caught.exception, error)

    @patch(f'{SRC}.escaped', autospec=True, side_effect='<{}>'.format)
    @patch.object(drive.Drive, '_name_limit', new_callable=PropertyMock)
    @patch.object(drive.Drive, '_path_limit', new_callable=PropertyMock)
    def test__check_length(
        t,
        path_limit: PropertyMock,
        name_limit: PropertyMock,
        escaped: MagicMock,
    ) -> None:
        path_limit.return_value = 11
        for name, limit, path in (
            ('passes the longest path', 5, 'ab/cde'),
            ('counts the characters of a name', 3, 'ééé'),
        ):
            with t.subTest(name):
                name_limit.return_value = limit
                ret = t.drive._check_length(path)
                t.assertIsNone(ret)

        way = (
            'at most 11 bytes with --root: give --root as a shorter path of '
            'the same folder, or, while the journal holds no line, a plan '
            'with a shorter name'
        )
        for name, path, expected in (
            ('refuses a longer path', 'ab/cdef',
             f'path is too long: <ab/cdef>; {way}'),
            ('counts the bytes of a path', 'ab/cdé',
             f'path is too long: <ab/cdé>; {way}'),
            ('refuses a longer name', 'a/bcde',
             ('path holds a name that is too long: <a/bcde>; at most 3 '
              'bytes: when the journal holds a line, run undo --real with '
              'that journal first, with the version of the tool that wrote '
              'the line, then give a plan with a shorter name and a new '
              'journal')),
        ):  # fmt: skip
            with t.subTest(name):
                name_limit.return_value = 3
                with t.assertRaises(drive.BadFile) as caught:
                    t.drive._check_length(path)
                t.assertEqual(str(caught.exception), expected)

    @patch(f'{SRC}.os', autospec=True)
    def test__path_limit(t, os: Mock) -> None:
        for name, limit, expected in (
            ('gives the limit of the system', 12, 11),
            ('gives the limit of the tool without a limit', 0, 4095),
            ('gives the limit of the tool at an unknown limit', -1, 4095),
        ):
            with t.subTest(name):
                os.reset_mock()
                os.pathconf.return_value = limit

                ret = t.drive._path_limit

                t.assertEqual(ret, expected)
                os.pathconf.assert_called_once_with(3, 'PC_PATH_MAX')

    @patch(f'{SRC}.os', autospec=True)
    def test__name_limit(t, os: Mock) -> None:
        for name, limit, expected in (
            ('gives the limit of the filesystem', 143, 143),
            ('gives the limit of the tool without a limit', 0, 255),
            ('gives the limit of the tool at an unknown limit', -1, 255),
        ):
            with t.subTest(name):
                os.reset_mock()
                os.pathconf.return_value = limit

                ret = t.drive._name_limit

                t.assertEqual(ret, expected)
                os.pathconf.assert_called_once_with(3, 'PC_NAME_MAX')

    @patch(f'{SRC}.realpath', autospec=True)
    def test_holds(t, realpath: MagicMock) -> None:
        path = Path('journal.tsv')
        for name, real, expected in (
            ('a path below the root', '/drive/journal.tsv', True),
            ('a path outside the root', '/drive-2/journal.tsv', False),
        ):
            with t.subTest(name):
                realpath.side_effect = {Path('root'): '/drive', path: real}.get
                ret = t.drive.holds(path)
                t.assertIs(ret, expected)

    @patch(f'{SRC}.os.close', autospec=True)
    @patch(f'{SRC}.os.open', autospec=True)
    @patch(f'{SRC}.os.fstat', autospec=True)
    @patch(f'{SRC}.os.dup', autospec=True, return_value=10)
    def test_holds_folder(
        t, dup: Mock, fstat: Mock, open_above: Mock, close: Mock
    ) -> None:
        # The descriptor 10 is the folder, 11 the folder above it, and 12 the
        # folder above that. A folder is its own parent at the top.
        for label, inodes, ret_expected, opened in (
            ('the folder itself', {3: 1, 10: 1}, True, []),
            ('a folder below the root', {3: 1, 10: 3, 11: 1}, True, [11]),
            (
                'a folder outside the root',
                {3: 1, 10: 3, 11: 2, 12: 2},
                False,
                [11, 12],
            ),
        ):
            with t.subTest(label):
                close.reset_mock()
                fstat.side_effect = lambda descriptor, inodes=inodes: Mock(
                    spec=['st_dev', 'st_ino'],
                    st_dev=5,
                    st_ino=inodes[descriptor],
                )
                open_above.side_effect = opened

                ret = t.drive.holds_folder(7)

                t.assertIs(ret, ret_expected)
                t.assertEqual(
                    close.mock_calls,
                    [call(number) for number in (10, *opened)],
                )
        dup.assert_called_with(7)
        open_above.assert_called_with(
            '..', O_PATH | O_DIRECTORY | O_CLOEXEC, dir_fd=11
        )
        with t.subTest('closes the folder after a failed open'):
            close.reset_mock()
            open_above.side_effect = PermissionError

            with t.assertRaises(PermissionError):
                t.drive.holds_folder(7)

            close.assert_called_once_with(10)


class HeldFoldersTests(TestCase):
    """Unit tests for video_library.drive.HeldFolders."""

    def setUp(t) -> None:
        t.drive = create_autospec(drive.Drive, instance=True)
        t.held = drive.HeldFolders(
            t.drive, {PurePosixPath('a'): 5, PurePosixPath('.'): 6}
        )

    def test_descriptors(t) -> None:
        ret = t.held.descriptors
        t.assertEqual(ret, [5, 6])

    def test_place(t) -> None:
        for path, expected in (('a/b', (5, 'b')), ('a', (6, 'a'))):
            with t.subTest(path):
                ret = t.held.place(path)
                t.assertEqual(ret, expected)

        for path in ('.', '..', 'a/..'):
            with t.subTest('refuses a path without a last name', path=path):
                with t.assertRaises(drive.DriveRefusal) as caught:
                    t.held.place(path)
                t.assertEqual(
                    str(caught.exception),
                    f'path ends with no name of an entry: {path}; give the '
                    'path of a file or a folder, then run the command again',
                )

        with t.subTest('raises KeyError at another folder'):
            with t.assertRaises(KeyError) as caught:
                t.held.place('a/b/c')
            t.assertEqual(caught.exception.args, (PurePosixPath('a/b'),))

    def test_entry(t) -> None:
        for name, path, folder in (
            ('reads in a held folder', 'a/b', 5),
            ('walks to each other path', 'a/b/c', None),
        ):
            with t.subTest(name):
                t.drive.entry.reset_mock()

                ret = t.held.entry(path)

                t.assertIs(ret, t.drive.entry.return_value)
                t.drive.entry.assert_called_once_with(path, folder)

    def test_names(t) -> None:
        ret = t.held.names('a')

        t.assertIs(ret, t.drive.names.return_value)
        t.drive.names.assert_called_once_with('a')

    def test_content(t) -> None:
        ret = t.held.content('a/b', 4)

        t.assertIs(ret, t.drive.content.return_value)
        t.drive.content.assert_called_once_with('a/b', 4)

    def test_scratch_refusal(t) -> None:
        ret = t.held.scratch_refusal('a/b')

        t.assertIs(ret, t.drive.scratch_refusal.return_value)
        t.drive.scratch_refusal.assert_called_once_with('a/b')

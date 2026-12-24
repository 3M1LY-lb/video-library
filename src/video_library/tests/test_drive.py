from errno import EACCES, EIO, ENOENT, ENOTDIR
from os import O_DIRECTORY, O_NOFOLLOW, O_RDONLY, W_OK
from pathlib import Path, PurePosixPath
from stat import S_IFDIR, S_IFIFO, S_IFLNK, S_IFREG
from unittest import TestCase
from unittest.mock import MagicMock, Mock, call, patch

from video_library import drive

SRC = 'video_library.drive'


def status(mode: int, size: int = 0, device: int = 1) -> Mock:
    """Return a double of the status of a file."""
    return Mock(
        spec=['st_mode', 'st_size', 'st_dev'],
        st_mode=mode, st_size=size, st_dev=device,
    )  # fmt: skip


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

    @patch(f'{SRC}.named', autospec=True)
    @patch(f'{SRC}.check_below', autospec=True)
    def test__refusals(t, check_below: MagicMock, named: MagicMock) -> None:
        with t.subTest('names the full path of the block'):
            with t.drive._refusals('a/b') as ret:
                pass

            t.assertIsNone(ret)
            check_below.assert_called_once_with(PurePosixPath('a/b'))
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

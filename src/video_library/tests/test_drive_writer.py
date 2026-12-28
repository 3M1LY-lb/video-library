from errno import ENOENT
from os import O_CREAT, O_EXCL, O_NOFOLLOW, O_WRONLY
from pathlib import Path
from unittest import TestCase
from unittest.mock import (
    MagicMock,
    Mock,
    call,
    create_autospec,
    patch,
    sentinel,
)

from video_library import drive_writer

SRC = 'video_library.drive_writer'


def block_of(value: object) -> MagicMock:
    """Return a double of a context manager that gives `value`."""
    block = MagicMock(spec=['__enter__', '__exit__'])
    block.__enter__.return_value = value
    return block


class DriveWriterTests(TestCase):
    """Unit tests for video_library.drive_writer.DriveWriter."""

    def setUp(t) -> None:
        t.drive = create_autospec(
            drive_writer.Drive, instance=True, root=Path('/drive')
        )
        t.journal = create_autospec(drive_writer.Journal, instance=True)
        t.writer = drive_writer.DriveWriter(t.drive, t.journal)

    @patch(f'{SRC}._probe_failure', autospec=True)
    @patch.object(drive_writer.DriveWriter, '_scratch_file', autospec=True)
    def test_prove(
        t, new_scratch_file: MagicMock, probe_failure: MagicMock
    ) -> None:
        t.drive.hold.return_value = block_of(
            Mock(spec=['descriptors'], descriptors=[sentinel.root])
        )
        with t.subTest('passes a rename that refuses'):
            blocks = [block_of('first'), block_of('second')]
            new_scratch_file.side_effect = blocks
            probe_failure.return_value = ''

            ret = t.writer.prove()

            t.assertIsNone(ret)
            t.drive.check_root.assert_called_once_with()
            t.drive.hold.assert_called_once_with('.')
            t.assertEqual(
                new_scratch_file.call_args_list,
                [
                    call(t.writer, sentinel.root, missing_ok=True),
                    call(t.writer, sentinel.root),
                ],
            )
            probe_failure.assert_called_once_with(
                'first', 'second', sentinel.root
            )
            for block in blocks:
                block.__exit__.assert_called_once()

        with t.subTest('stops at a rename that does not refuse'):
            blocks = [block_of('first'), block_of('second')]
            new_scratch_file.side_effect = blocks
            probe_failure.return_value = 'cause'

            with t.assertRaises(drive_writer.RunStopped) as caught:
                t.writer.prove()

            t.assertEqual(
                str(caught.exception), 'probe failed, nothing changed: cause'
            )
            for block in blocks:
                block.__exit__.assert_called_once()

        with t.subTest('makes no scratch file at another root'):
            new_scratch_file.reset_mock()
            t.drive.check_root.side_effect = stop = Exception('another root')

            with t.assertRaises(Exception) as caught:
                t.writer.prove()

            t.assertIs(caught.exception, stop)
            new_scratch_file.assert_not_called()

    @patch(f'{SRC}.named', autospec=True)
    @patch(f'{SRC}.token_hex', autospec=True, return_value='feed')
    @patch(f'{SRC}.os', autospec=True)
    def test__scratch_file(
        t, os: Mock, token_hex: MagicMock, named: MagicMock
    ) -> None:
        os.O_WRONLY, os.O_CREAT = O_WRONLY, O_CREAT
        os.O_EXCL, os.O_NOFOLLOW = O_EXCL, O_NOFOLLOW
        name = '.video-library-probe-feed'
        with t.subTest('default parameters'):
            os.unlink.side_effect = OSError(ENOENT, 'gone')
            with (
                t.assertRaises(FileNotFoundError),
                t.writer._scratch_file(sentinel.root),
            ):
                pass

        with t.subTest('makes a new file, and removes it after the block'):
            os.reset_mock(side_effect=True)
            t.journal.check.reset_mock()
            os.open.return_value = sentinel.file

            with t.writer._scratch_file(sentinel.root) as ret:
                os.unlink.assert_not_called()

            t.assertEqual(ret, name)
            t.journal.check.assert_called_once_with()
            os.open.assert_called_once_with(
                name,
                O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW,
                0o600,
                dir_fd=sentinel.root,
            )
            os.close.assert_called_once_with(sentinel.file)
            os.unlink.assert_called_once_with(name, dir_fd=sentinel.root)

        with t.subTest('removes the file after an error of the block'):
            os.unlink.reset_mock()
            stop = Exception('stop')

            with (
                t.assertRaises(Exception) as caught,
                t.writer._scratch_file(sentinel.root),
            ):
                raise stop

            t.assertIs(caught.exception, stop)
            os.unlink.assert_called_once_with(name, dir_fd=sentinel.root)

        with t.subTest('passes a file that the block can take away'):
            os.unlink.side_effect = OSError(ENOENT, 'gone')
            with t.writer._scratch_file(sentinel.root, missing_ok=True) as ret:
                t.assertEqual(ret, name)
            os.unlink.side_effect = None

        for root, full in (
            (Path('/drive'), Path('/drive', name)),
            (Path('drive'), Path.cwd() / 'drive' / name),
        ):
            with t.subTest('names the full path in each error', root=root):
                named.reset_mock()
                t.drive.root = root

                with t.writer._scratch_file(sentinel.root) as ret:
                    t.assertEqual(named.call_args_list, [call(full)])

                t.assertEqual(ret, name)
                t.assertEqual(named.call_args_list, [call(full), call(full)])

        with t.subTest('makes no file after a change of the journal'):
            os.open.reset_mock()
            t.journal.check.side_effect = stop = Exception('changed')

            with (
                t.assertRaises(Exception) as caught,
                t.writer._scratch_file(sentinel.root),
            ):
                t.fail('the block ran')

            t.assertIs(caught.exception, stop)
            os.open.assert_not_called()


class ProbeFailureTests(TestCase):
    """Unit tests for video_library.drive_writer._probe_failure."""

    @patch(f'{SRC}.rename', autospec=True)
    def test__probe_failure(t, rename: MagicMock) -> None:
        for name, side_effect, expected in (
            ('passes a rename that refuses to replace', FileExistsError,
             ''),
            ('fails a rename that replaces the file', None,
             ('the rename replaces an existing file; a run needs a rename '
              'under the root that refuses to replace a file')),
            ('fails a rename that fails', OSError(1, 'error text'),
             ('the rename fails: error text; a run needs a rename under the '
              'root that refuses to replace a file')),
        ):  # fmt: skip
            with t.subTest(name):
                rename.reset_mock()
                rename.side_effect = side_effect

                ret = drive_writer._probe_failure(
                    'first', 'second', sentinel.root
                )

                t.assertEqual(ret, expected)
                rename.assert_called_once_with(
                    'first', 'second', sentinel.root, sentinel.root
                )

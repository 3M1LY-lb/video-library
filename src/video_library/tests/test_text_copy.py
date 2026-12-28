from contextlib import nullcontext, suppress
from os import O_DIRECTORY, O_PATH
from pathlib import Path, PurePosixPath
from unittest import TestCase
from unittest.mock import (
    MagicMock,
    Mock,
    PropertyMock,
    call,
    patch,
    sentinel,
)

from video_library import text_copy
from video_library.text_copy import TextCopy

SRC = 'video_library.text_copy'
NFO = text_copy.ListedFile('shows/x/tvshow.nfo', 5)
CHANGED = 'changed since the listing; make a new listing'


def entry(size: int, other_device: bool = False) -> Mock:
    """Return the facts of a regular file of the drive."""
    return Mock(
        spec=['size', 'other_device'], size=size, other_device=other_device
    )


def status(owner: int, mode: int) -> Mock:
    """Return the owner and the mode of an open folder."""
    return Mock(spec=['st_uid', 'st_mode'], st_uid=owner, st_mode=mode)


class TextCopyTests(TestCase):
    """Unit tests for video_library.text_copy.TextCopy."""

    def setUp(t) -> None:
        t.listing = Mock(spec=['files'])
        t.drive = Mock(spec=text_copy.Drive, root=Path('drive'))
        t.drive.holds_folder.return_value = False
        t.say = Mock(spec=print)
        t.text_copy = TextCopy(t.listing, t.drive, Path('texts'), t.say)

    @patch.object(TextCopy, '_free', new_callable=PropertyMock)
    @patch.object(TextCopy, '_needed', new=20)
    def test_check_space(t, free: PropertyMock) -> None:
        t.text_copy._out = Path('above/texts')
        with t.subTest('passes when the copies fit'):
            free.return_value = 20

            t.text_copy.check_space()

            free.assert_called_once_with()
        with t.subTest('stops at a sum over the free space'):
            free.return_value = 19
            free.reset_mock()

            with t.assertRaises(ValueError) as caught:
                t.text_copy.check_space()

            free.assert_called_once_with()
            t.assertEqual(
                str(caught.exception),
                'the copies need 20 bytes, and above has 19 free; free '
                'space, or give another --out',
            )
        for passed in (
            FileNotFoundError, NotADirectoryError, PermissionError
        ):  # fmt: skip
            with t.subTest('passes', fault=passed.__name__):
                free.reset_mock()
                free.side_effect = passed

                t.text_copy.check_space()

                free.assert_called_once_with()
        with t.subTest('stops at another fault of the count'):
            free.side_effect = OSError(5, 'Input/output error')

            with t.assertRaises(ValueError) as caught:
                t.text_copy.check_space()

            t.assertEqual(
                str(caught.exception),
                'no count of the free space of above: Input/output error; '
                'give another --out',
            )

    def test__needed(t) -> None:
        t.text_copy._files = [
            text_copy.ListedFile(path, size)
            for path, size in (
                ('a.nfo', 5),
                ('b.nfo', 2_000_000),
                ('c.srt', 7),
                ('d.srt', 5000),
            )
        ]

        ret = t.text_copy._needed

        t.assertEqual(ret, 5 + 1_048_576 + 7 + 4096)

    def test__files(t) -> None:
        video = text_copy.ListedFile('shows/x/x.mkv', 9)
        removed = text_copy.ListedFile('_removed/x/x.nfo', 5)
        t.listing.files = [video, NFO, removed, NFO]

        ret = t.text_copy._files

        t.assertEqual(ret, [NFO])

    @patch(f'{SRC}.disk_usage', autospec=True)
    def test__free(t, disk_usage: Mock) -> None:
        t.text_copy._out = Path('above/texts')
        disk_usage.return_value = Mock(spec=['free'], free=19)

        ret = t.text_copy._free

        t.assertEqual(ret, 19)
        disk_usage.assert_called_once_with(Path('above'))

    @patch(f'{SRC}.folder_below', autospec=True)
    @patch.object(TextCopy, '_opened_parent', autospec=True)
    @patch.object(TextCopy, '_check_opened', autospec=True)
    @patch.object(TextCopy, '_make_folder', autospec=True)
    @patch.object(TextCopy, '_copy', autospec=True)
    def test_run(
        t,
        copy: Mock,
        make_folder: Mock,
        check_opened: Mock,
        opened_parent: Mock,
        folder_below: MagicMock,
    ) -> None:
        opened_parent.return_value = nullcontext(4)
        folder_below.return_value.__exit__.return_value = None
        out = folder_below.return_value.__enter__.return_value
        t.text_copy._files = [sentinel.first, sentinel.second, sentinel.third]
        copy.side_effect = [True, False, True]

        ret = t.text_copy.run()

        t.assertEqual(ret, 1)
        opened_parent.assert_called_once_with(t.text_copy)
        make_folder.assert_called_once_with(t.text_copy, 4)
        folder_below.assert_called_once_with(4, PurePosixPath('texts'))
        check_opened.assert_called_once_with(t.text_copy, out)
        t.assertEqual(
            copy.mock_calls,
            [
                call(t.text_copy, sentinel.first, out),
                call(t.text_copy, sentinel.second, out),
                call(t.text_copy, sentinel.third, out),
            ],
        )
        t.assertEqual(
            t.say.mock_calls,
            [
                call('text copies of drive written to texts'),
                call('copies: 2; refused: 1'),
            ],
        )
        with t.subTest('names the folder in a stop during the copies'):
            copy.side_effect = OSError('no space')

            with t.assertRaisesRegex(ValueError, 'no space; remove texts, '):
                t.text_copy.run()
        with t.subTest('copies nothing into a folder that the check refuses'):
            copy.reset_mock()
            check_opened.side_effect = ValueError('the cause')

            with t.assertRaisesRegex(ValueError, '^the cause$'):
                t.text_copy.run()

            copy.assert_not_called()

    @patch(f'{SRC}.os.close', autospec=True)
    @patch(f'{SRC}.os.open', autospec=True, return_value=4)
    def test__opened_parent(t, open_parent: Mock, close: Mock) -> None:
        t.text_copy._out = Path('above/texts')
        with t.subTest('keeps the parent open for the block'):
            with t.text_copy._opened_parent() as ret:
                close.assert_not_called()

            t.assertEqual(ret, 4)
            open_parent.assert_called_once_with(
                Path('above'), O_PATH | O_DIRECTORY
            )
            t.drive.holds_folder.assert_called_once_with(4)
            close.assert_called_once_with(4)
        with t.subTest('raises ValueError at a parent in the root'):
            close.reset_mock()
            t.drive.holds_folder.return_value = True

            with (
                t.assertRaises(ValueError) as caught,
                t.text_copy._opened_parent(),
            ):
                pass

            t.assertEqual(
                str(caught.exception),
                '--out lies in the root or holds it: above/texts; give a '
                'folder outside the root',
            )
            close.assert_called_once_with(4)
        with t.subTest('names a way out in an error of the test'):
            close.reset_mock()
            t.drive.holds_folder.side_effect = PermissionError(13, 'no')

            with (
                t.assertRaisesRegex(OSError, '^no new folder at above/texts'),
                t.text_copy._opened_parent(),
            ):
                pass

            close.assert_called_once_with(4)
        with t.subTest('names a missing parent'):
            open_parent.side_effect = FileNotFoundError

            with (
                t.assertRaisesRegex(OSError, '^no folder above for --out; '),
                t.text_copy._opened_parent(),
            ):
                pass

    @patch(f'{SRC}.os.mkdir', autospec=True)
    def test__make_folder(t, mkdir: Mock) -> None:
        with t.subTest('makes the folder for the account alone'):
            t.text_copy._out = Path('above/texts')
            t.text_copy._make_folder(4)
            mkdir.assert_called_once_with('texts', 0o700, dir_fd=4)
        with t.subTest('names a way out'):
            mkdir.side_effect = PermissionError(13, 'Permission denied')
            with t.assertRaisesRegex(OSError, '; give another --out$'):
                t.text_copy._make_folder(4)

    def test__no_new_folder(t) -> None:
        for stop, line in (
            (
                FileNotFoundError(2, 'No such file or directory'),
                (
                    'no folder . for --out; make the folder, or give another '
                    '--out'
                ),
            ),
            (
                PermissionError(13, 'Permission denied'),
                (
                    'no new folder at texts: Permission denied; give another '
                    '--out'
                ),
            ),
        ):
            with t.subTest(line):
                with (
                    t.assertRaises(OSError) as caught,
                    t.text_copy._no_new_folder(),
                ):
                    raise stop

                t.assertEqual(str(caught.exception), line)

    @patch(f'{SRC}.os.listdir', autospec=True, return_value=[])
    @patch(f'{SRC}.os.geteuid', autospec=True, return_value=7)
    @patch(f'{SRC}.os.fstat', autospec=True)
    def test__check_opened(
        t, fstat: Mock, geteuid: Mock, listdir: Mock
    ) -> None:
        shared = (
            'another account owns or can use the new folder texts; give a '
            'new folder for --out'
        )
        for label, owner, mode in (
            ('takes a folder of the account alone', 7, 0o40700),
            ('takes a folder with the group of its parent', 7, 0o42700),
        ):
            with t.subTest(label):
                listdir.reset_mock()
                fstat.return_value = status(owner, mode)

                t.text_copy._check_opened(3)

                fstat.assert_called_with(3)
                listdir.assert_called_once_with(3)
        for label, owner, mode, names, line in (
            ('stops at another owner', 8, 0o40700, [], shared),
            ('stops at a permission of the group', 7, 0o40710, [], shared),
            ('stops at a permission of others', 7, 0o40704, [], shared),
            (
                'stops at an entry',
                7,
                0o40700,
                ['a.nfo'],
                (
                    'another folder took the place of --out: texts; give a '
                    'new folder'
                ),
            ),
        ):
            with t.subTest(label):
                fstat.return_value = status(owner, mode)
                listdir.return_value = names

                with t.assertRaises(ValueError) as caught:
                    t.text_copy._check_opened(3)

                t.assertEqual(str(caught.exception), line)
        with t.subTest('stops at a folder in the root'):
            fstat.return_value = status(7, 0o40700)
            listdir.return_value = []
            t.drive.holds_folder.return_value = True

            with t.assertRaises(ValueError) as caught:
                t.text_copy._check_opened(3)

            t.assertEqual(
                str(caught.exception),
                '--out lies in the root or holds it: texts; give a folder '
                'outside the root',
            )
            t.drive.holds_folder.assert_called_with(3)
        with t.subTest('names the folder in an error of the test'):
            fstat.return_value = status(7, 0o40700)
            listdir.return_value = []
            t.drive.holds_folder.side_effect = OSError(5, 'no answer')

            with t.assertRaises(OSError) as caught:
                t.text_copy._check_opened(3)

            t.assertEqual(
                str(caught.exception), "[Errno 5] no answer: 'texts'"
            )
        geteuid.assert_called_with()

    def test__unfinished(t) -> None:
        for stop, line in (
            (KeyboardInterrupt(), 'an interrupt from the keyboard'),
            (OSError(28, 'full', 'a.nfo'), "[Errno 28] full: 'a.nfo'"),
            (ValueError('a link'), 'a link'),
        ):
            with t.subTest(line):
                # A KeyboardInterrupt that leaves a test ends the test run.
                with (
                    suppress(KeyboardInterrupt),
                    t.assertRaises(ValueError) as caught,
                    t.text_copy._unfinished(),
                ):
                    raise stop

                t.assertEqual(
                    str(caught.exception),
                    f'{line}; remove texts, then run the command again',
                )

    @patch(f'{SRC}.quoted_if_needed', autospec=True, return_value='shown')
    @patch.object(TextCopy, '_write', autospec=True)
    @patch.object(TextCopy, '_data', autospec=True)
    def test__copy(t, data: Mock, write: Mock, quoted: Mock) -> None:
        with t.subTest('writes the copy'):
            ret = t.text_copy._copy(NFO, 3)

            t.assertIs(ret, True)
            data.assert_called_once_with(t.text_copy, NFO)
            write.assert_called_once_with(
                t.text_copy, PurePosixPath(NFO.path), data.return_value, 3
            )
            t.say.assert_not_called()
        with t.subTest('prints the cause of a file without a copy'):
            write.reset_mock()
            data.side_effect = text_copy._NoCopy('the cause')

            ret = t.text_copy._copy(NFO, 3)

            t.assertIs(ret, False)
            quoted.assert_called_once_with(NFO.path)
            t.say.assert_called_once_with('refused: shown: the cause')
            write.assert_not_called()

    @patch.object(TextCopy, '_check', autospec=True)
    def test__data(t, check: Mock) -> None:
        for label, path, size, most, count in (
            ('gives each byte of a .nfo file', 'x.nfo', 5, 1_048_576, 5),
            ('gives the start of a subtitle', 'x.srt', 5000, 4096, 4096),
        ):
            with t.subTest(label):
                check.reset_mock()
                t.drive.reset_mock()
                t.drive.content.return_value = b'x' * count
                file = text_copy.ListedFile(path, size)

                ret = t.text_copy._data(file)

                t.assertIs(ret, t.drive.content.return_value)
                check.assert_called_once_with(t.text_copy, file)
                t.drive.content.assert_called_once_with(path, most)
        with t.subTest('refuses a read of another count of bytes'):
            t.drive.content.return_value = b'x' * 4

            with t.assertRaises(text_copy._NoCopy) as caught:
                t.text_copy._data(NFO)

            t.assertEqual(str(caught.exception), CHANGED)
        for stop, cause in (
            (text_copy.DriveRefusal('a link'), 'a link'),
            (OSError(5, 'Input/output error'), 'Input/output error'),
        ):
            with t.subTest('refuses at a stop of the drive', cause=cause):
                t.drive.content.side_effect = stop

                with t.assertRaises(text_copy._NoCopy) as caught:
                    t.text_copy._data(NFO)

                t.assertEqual(str(caught.exception), cause)
        with t.subTest('reads no file that the check refuses'):
            t.drive.content.reset_mock()
            check.side_effect = text_copy._NoCopy('the cause')

            with t.assertRaisesRegex(text_copy._NoCopy, 'the cause'):
                t.text_copy._data(NFO)

            t.drive.content.assert_not_called()

    def test__check(t) -> None:
        limit = 1_048_576
        for label, path, size in (
            ('takes a .nfo file at the limit', 'x.nfo', limit),
            ('takes a longer subtitle', 'x.srt', limit + 1),
        ):
            with t.subTest(label):
                t.drive.reset_mock()
                t.drive.entry.return_value = entry(size)

                t.text_copy._check(text_copy.ListedFile(path, size))

                t.drive.entry.assert_called_once_with(path)
        for label, found, size, cause in (
            ('refuses a file that is gone', None, 5, CHANGED),
            ('refuses a file of another size', entry(6), 5, CHANGED),
            (
                'refuses a file on another device',
                entry(5, other_device=True),
                5,
                (
                    'on another device than the root; put the file on the '
                    'device of the root, then run the command again'
                ),
            ),
            (
                'refuses a file over the limit',
                entry(limit + 1),
                limit + 1,
                'more than 1048576 bytes, the most of a copy',
            ),
        ):
            with t.subTest(label):
                t.drive.entry.return_value = found

                with t.assertRaises(text_copy._NoCopy) as caught:
                    t.text_copy._check(text_copy.ListedFile('x.nfo', size))

                t.assertEqual(str(caught.exception), cause)

    @patch(f'{SRC}.check_below', autospec=True)
    @patch(f'{SRC}.write_new', autospec=True)
    @patch(f'{SRC}.folder_below', autospec=True)
    @patch(f'{SRC}.os.mkdir', autospec=True)
    def test__write(
        t,
        mkdir: Mock,
        folder_below: MagicMock,
        write_new: Mock,
        check_below: Mock,
    ) -> None:
        folder = folder_below.return_value.__enter__.return_value
        with t.subTest('makes each folder that is missing'):
            folder_below.return_value.__exit__.return_value = None
            mkdir.side_effect = [FileExistsError, None]

            t.text_copy._write(PurePosixPath('shows/x/a.nfo'), b'data', 3)

            t.assertEqual(
                mkdir.mock_calls,
                [
                    call('shows', 0o700, dir_fd=folder),
                    call('x', 0o700, dir_fd=folder),
                ],
            )
            t.assertEqual(
                [found.args for found in folder_below.call_args_list],
                [
                    (3, PurePosixPath()),
                    (3, PurePosixPath('shows')),
                    (3, PurePosixPath('shows/x')),
                ],
            )
            write_new.assert_called_once_with('a.nfo', b'data', 0o600, folder)
            t.assertEqual(
                t.text_copy._made,
                {PurePosixPath('shows'), PurePosixPath('shows/x')},
            )
        with t.subTest('makes each folder 1 time'):
            mkdir.reset_mock(side_effect=True)
            t.text_copy._made = {
                PurePosixPath('shows'),
                PurePosixPath('shows/x'),
            }

            t.text_copy._write(PurePosixPath('shows/x/s01/b.nfo'), b'data', 3)

            mkdir.assert_called_once_with('s01', 0o700, dir_fd=folder)
        with t.subTest('stops at a path outside the folder'):
            for mock in (mkdir, write_new, check_below):
                mock.reset_mock()
            path = PurePosixPath('../outside.nfo')
            check_below.side_effect = ValueError('outside')

            with t.assertRaisesRegex(ValueError, 'outside'):
                t.text_copy._write(path, b'data', 3)

            check_below.assert_called_once_with(path)
            mkdir.assert_not_called()
            write_new.assert_not_called()


class IsTextTests(TestCase):
    """Unit tests for video_library.text_copy._is_text."""

    def test_takes_each_kind_of_text(t) -> None:
        for path, expected in (
            ('shows/x/INFO.yaml', True),
            ('shows/x/tvshow.nfo', True),
            ('in/X.NFO', True),
            ('shows/x/s01/x.en.srt', True),
            ('shows/x/s01/x.SUB', True),
            ('shows/x/s01/x.smi', True),
            ('shows/x/s01/x.ass', False),
            ('shows/x/info.yaml', False),
            ('shows/x/x.INFO.yaml', False),
            ('shows/x/x.txt', False),
            ('shows/x.nfo/x.mkv', False),
        ):
            with t.subTest(path):
                ret = text_copy._is_text(path)
                t.assertIs(ret, expected)

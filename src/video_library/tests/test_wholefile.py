from os import (
    O_CLOEXEC,
    O_CREAT,
    O_DIRECTORY,
    O_EXCL,
    O_NOFOLLOW,
    O_RDONLY,
    O_WRONLY,
)
from pathlib import Path
from unittest import TestCase
from unittest.mock import (
    MagicMock,
    Mock,
    call,
    patch,
    sentinel,
)

from video_library.wholefile import (
    BadMember,
    finite_number,
    members,
    shown,
    write_whole,
)

SRC = 'video_library.wholefile'
UTF8 = 'a text that encodes as UTF-8'


class WriteWholeTests(TestCase):
    """Unit tests for video_library.wholefile.write_whole."""

    def setUp(t) -> None:
        t.path = MagicMock(spec=Path)
        t.path.name = 'batch.json'
        t.path.__str__.return_value = 'batch.json'
        t.path.parent.__str__.return_value = 'films'

    @patch(f'{SRC}._FILE_MODE', new=sentinel.mode)
    @patch(f'{SRC}.token_hex', autospec=True, return_value='feed')
    @patch(f'{SRC}.os', autospec=True)
    def test_writes_a_temporary_file_and_replaces_the_file(
        t, os: Mock, token_hex: Mock
    ) -> None:
        os.open.side_effect = [sentinel.folder, sentinel.descriptor]
        file = call.fdopen().__enter__()

        write_whole(t.path, b'data', 'save file')

        token_hex.assert_called_once_with(8)
        t.assertEqual(
            os.mock_calls,
            [
                call.open(t.path.parent, O_RDONLY | O_DIRECTORY | O_CLOEXEC),
                call.open(
                    '.batch.json.feed',
                    O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC,
                    sentinel.mode,
                    dir_fd=sentinel.folder,
                ),
                call.fdopen(sentinel.descriptor, 'wb'),
                call.fdopen().__enter__(),
                call.fchmod(sentinel.descriptor, sentinel.mode),
                file.write(b'data'),
                file.flush(),
                call.fsync(sentinel.descriptor),
                call.fdopen().__exit__(None, None, None),
                call.replace(
                    '.batch.json.feed',
                    'batch.json',
                    src_dir_fd=sentinel.folder,
                    dst_dir_fd=sentinel.folder,
                ),
                call.fsync(sentinel.folder),
                call.close(sentinel.folder),
            ],
        )

    @patch(f'{SRC}.token_hex', autospec=True, return_value='feed')
    @patch(f'{SRC}.os', autospec=True)
    def test_opens_by_the_mode_and_the_flags_of_the_caller(
        t, os: Mock, *_: Mock
    ) -> None:
        os.open.side_effect = [sentinel.folder, sentinel.descriptor]

        write_whole(t.path, b'data', 'save file', mode=0o600, flags=O_NOFOLLOW)

        t.assertEqual(
            os.open.mock_calls,
            [
                call(
                    t.path.parent,
                    O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW,
                ),
                call(
                    '.batch.json.feed',
                    O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC,
                    0o600,
                    dir_fd=sentinel.folder,
                ),
            ],
        )
        os.fchmod.assert_called_once_with(sentinel.descriptor, 0o600)

    @patch(f'{SRC}.rename', autospec=True)
    @patch(f'{SRC}.token_hex', autospec=True, return_value='feed')
    @patch(f'{SRC}.os', autospec=True)
    def test_renames_a_new_file_without_a_replace(
        t, os: Mock, token_hex: Mock, rename: Mock
    ) -> None:
        os.open.side_effect = [sentinel.folder, sentinel.descriptor]
        os.attach_mock(rename, 'noreplace_rename')

        write_whole(t.path, b'data', 'save file', new=True)

        os.replace.assert_not_called()
        t.assertEqual(
            os.mock_calls[-3:],
            [
                call.noreplace_rename(
                    '.batch.json.feed', 'batch.json', sentinel.folder
                ),
                call.fsync(sentinel.folder),
                call.close(sentinel.folder),
            ],
        )

    @patch(f'{SRC}.rename', autospec=True)
    @patch(f'{SRC}.token_hex', autospec=True, return_value='feed')
    @patch(f'{SRC}.os', autospec=True)
    def test_cleans_up_at_a_stop(
        t, os: Mock, token_hex: Mock, rename: Mock
    ) -> None:
        file = os.fdopen.return_value.__enter__.return_value
        removal = call('.batch.json.feed', dir_fd=sentinel.folder)
        flush = (
            'save file written: batch.json; the flush of its folder failed: '
            'flush'
        )
        for label, new, stop, effect, removals, text in (
            ('stops at the create of the temporary file', False, os.open,
             [sentinel.folder, OSError('stop')], [], 'stop'),
            ('stops at the mode of the temporary file', False, os.fchmod,
             OSError('stop'), [removal], 'stop'),
            ('stops at the write', False, file.write, OSError('stop'),
             [removal], 'stop'),
            ('stops at the flush of the temporary file', False, os.fsync,
             OSError('stop'), [removal], 'stop'),
            ('stops at the replace', False, os.replace, OSError('stop'),
             [removal], 'stop'),
            ('stops at the rename', True, rename, FileExistsError('stop'),
             [removal], 'stop'),
            ('stops at the flush of the folder', False, os.fsync,
             [None, OSError('flush')], [], flush),
        ):  # fmt: skip
            with t.subTest(label):
                os.reset_mock(side_effect=True)
                file.write.side_effect = rename.side_effect = None
                os.open.side_effect = [sentinel.folder, sentinel.descriptor]
                stop.side_effect = effect

                with t.assertRaises(OSError) as caught:
                    write_whole(t.path, b'data', 'save file', new=new)

                t.assertEqual(str(caught.exception), text)
                t.assertEqual(os.unlink.call_args_list, removals)
                os.close.assert_called_once_with(sentinel.folder)

    @patch(f'{SRC}.token_hex', autospec=True, return_value='feed')
    @patch(f'{SRC}.os', autospec=True)
    def test_keeps_the_stop_when_the_temporary_file_is_gone(
        t, os: Mock, token_hex: Mock
    ) -> None:
        os.open.side_effect = [sentinel.folder, sentinel.descriptor]
        os.replace.side_effect = OSError('stop')
        os.unlink.side_effect = FileNotFoundError('gone')

        with t.assertRaises(OSError) as caught:
            write_whole(t.path, b'data', 'save file')

        t.assertEqual(str(caught.exception), 'stop')
        os.unlink.assert_called_once_with(
            '.batch.json.feed', dir_fd=sentinel.folder
        )
        os.close.assert_called_once_with(sentinel.folder)

    @patch(f'{SRC}.rename', autospec=True)
    @patch(f'{SRC}.token_hex', autospec=True, return_value='feed')
    @patch(f'{SRC}.os', autospec=True)
    def test_names_the_temporary_file_in_its_folder_at_a_stop(
        t, os: Mock, token_hex: Mock, rename: Mock
    ) -> None:
        t.path.parent.__truediv__.side_effect = 'films/{}'.format
        name = '.batch.json.feed'
        denied = "[Errno 13] Permission denied: 'films/.batch.json.feed'"
        for label, new, stop, effect, text in (
            ('stops at the create of the temporary file', False, os.open,
             [sentinel.folder, PermissionError(13, 'Permission denied', name)],
             denied),
            ('stops at the replace', False, os.replace,
             PermissionError(13, 'Permission denied', name, None,
                             'batch.json'),
             f"{denied} -> 'films/batch.json'"),
            ('stops at the rename', True, rename,
             FileExistsError(17, 'File exists', name, None, 'batch.json'),
             ("[Errno 17] File exists: 'films/.batch.json.feed' -> "
              "'films/batch.json'")),
            ('stops at the removal of the temporary file', False, os.unlink,
             PermissionError(13, 'Permission denied', name), denied),
        ):  # fmt: skip
            with t.subTest(label):
                os.reset_mock(side_effect=True)
                rename.side_effect = None
                os.open.side_effect = [sentinel.folder, sentinel.descriptor]
                os.replace.side_effect = OSError('stop')
                stop.side_effect = effect

                with t.assertRaises(OSError) as caught:
                    write_whole(t.path, b'data', 'save file', new=new)

                t.assertEqual(str(caught.exception), text)

    @patch(f'{SRC}.os', autospec=True)
    def test_names_the_save_file_and_a_missing_folder(t, os: Mock) -> None:
        os.open.side_effect = FileNotFoundError('folder')

        with t.assertRaises(OSError) as caught:
            write_whole(t.path, b'data', 'save file')

        t.assertEqual(
            str(caught.exception), 'no folder films for save file batch.json'
        )
        t.assertIsInstance(caught.exception, FileNotFoundError)
        t.assertEqual(
            os.mock_calls,
            [call.open(t.path.parent, O_RDONLY | O_DIRECTORY | O_CLOEXEC)],
        )

    @patch(f'{SRC}.os', autospec=True)
    def test_keeps_a_stop_at_the_open_of_the_folder(t, os: Mock) -> None:
        stop = PermissionError(13, 'Permission denied', 'films')
        os.open.side_effect = stop

        with t.assertRaises(OSError) as caught:
            write_whole(t.path, b'data', 'save file')

        t.assertIs(caught.exception, stop)
        t.assertEqual(
            str(caught.exception), "[Errno 13] Permission denied: 'films'"
        )
        t.assertEqual(
            os.mock_calls,
            [call.open(t.path.parent, O_RDONLY | O_DIRECTORY | O_CLOEXEC)],
        )


class ShownTests(TestCase):
    """Unit tests for video_library.wholefile.shown."""

    def test_escapes_a_text(t) -> None:
        ret = shown('a\x1b')
        t.assertEqual(ret, 'a\\x1b')

    def test_cuts_a_long_text(t) -> None:
        with t.subTest('default parameters'):
            ret = shown('a' * 50)
            t.assertEqual(ret, f'{"a" * 40}...')

        with t.subTest('keeps a text of the cut length'):
            ret = shown('a' * 200, 200)
            t.assertEqual(ret, 'a' * 200)

        with t.subTest('cuts at the given length'):
            ret = shown('a' * 201, 200)
            t.assertEqual(ret, f'{"a" * 200}...')

        with t.subTest('cuts the escaped text'):
            ret = shown('\x1b' * 20)
            t.assertEqual(ret, '\\x1b' * 10 + '...')


class MembersTests(TestCase):
    """Unit tests for video_library.wholefile.members."""

    def test_returns_the_object_of_the_members(t) -> None:
        ret = members([('a', 1), ('b', ['c'])])
        t.assertEqual(ret, {'a': 1, 'b': ['c']})

    def test_refuses_a_member(t) -> None:
        for label, pairs, line in (
            (
                'refuses a member listed 2 times',
                [('a', 1), ('a', 2)],
                'member "a" 2 times; one value per member',
            ),
            (
                'refuses a key that does not encode as UTF-8',
                [('\udc80', 1)],
                f'member "\\udc80": "\\udc80"; {UTF8}',
            ),
            (
                'refuses a text that does not encode as UTF-8',
                [('a', 'b\udc80')],
                f'member "a": "b\\udc80"; {UTF8}',
            ),
            (
                'refuses a text in a list',
                [('a', ['b', ['\udc80']])],
                f'member "a": "\\udc80"; {UTF8}',
            ),
        ):
            with t.subTest(label):
                with t.assertRaises(BadMember) as caught:
                    members(pairs)

                t.assertEqual(str(caught.exception), line)


class FiniteNumberTests(TestCase):
    """Unit tests for video_library.wholefile.finite_number."""

    def test_returns_a_finite_number(t) -> None:
        ret = finite_number('-1.5e3')
        t.assertEqual(ret, -1500.0)

    def test_refuses_a_number_that_is_not_finite(t) -> None:
        for text, printed in (
            ('NaN', 'NaN'),
            ('Infinity', 'Infinity'),
            ('-Infinity', '-Infinity'),
            ('1e999', '1e999'),
            ('-1e999', '-1e999'),
            (f'{"1" * 50}e999', f'{"1" * 40}...'),
        ):
            with t.subTest(f'refuses {printed}'):
                with t.assertRaises(BadMember) as caught:
                    finite_number(text)

                t.assertEqual(
                    str(caught.exception), f'value {printed}; a finite number'
                )

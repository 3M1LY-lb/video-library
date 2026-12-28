from errno import EACCES, EISDIR, ELOOP, ENOENT, ENXIO
from os import (
    O_APPEND,
    O_CLOEXEC,
    O_CREAT,
    O_DIRECTORY,
    O_EXCL,
    O_NOCTTY,
    O_NOFOLLOW,
    O_NONBLOCK,
    O_RDONLY,
    O_WRONLY,
)
from pathlib import Path
from stat import S_IFIFO, S_IFREG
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
    BadTarget,
    ChangedTarget,
    FileState,
    FlushError,
    MissingTarget,
    append_flushed,
    check_state,
    file_state,
    finite_number,
    members,
    read_regular,
    shown,
    write_new,
    write_whole,
)

SRC = 'video_library.wholefile'
UTF8 = 'a text that encodes as UTF-8'
APPEND = O_WRONLY | O_APPEND | O_NOFOLLOW | O_NONBLOCK | O_NOCTTY | O_CLOEXEC
STATE = FileState(device=1, inode=2, size=3, changed=4)
CHANGED = (ChangedTarget, 'journal journal.tsv changed during the run')
MISSING = (MissingTarget, 'journal journal.tsv is missing')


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

    @patch(f'{SRC}.os', autospec=True)
    def test_gives_the_new_file_the_time_of_the_caller(t, os: Mock) -> None:
        os.open.side_effect = [sentinel.folder, sentinel.descriptor]
        file = call.fdopen().__enter__()

        write_whole(t.path, b'data', 'save file', time_ns=7)

        steps = os.mock_calls
        first = steps.index(file.flush())
        t.assertEqual(
            steps[first + 1 : first + 3],
            [
                call.utime(sentinel.descriptor, ns=(7, 7)),
                call.fsync(sentinel.descriptor),
            ],
        )

    @patch(f'{SRC}.token_hex', autospec=True, return_value='feed')
    @patch(f'{SRC}.os', autospec=True)
    def test_writes_into_the_open_folder_of_the_caller(
        t, os: Mock, *_: Mock
    ) -> None:
        os.dup.return_value = sentinel.folder
        os.open.return_value = sentinel.descriptor

        write_whole(t.path, b'data', 'plan file', folder=sentinel.held)

        os.dup.assert_called_once_with(sentinel.held)
        os.open.assert_called_once_with(
            '.batch.json.feed',
            O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC,
            0o664,
            dir_fd=sentinel.folder,
        )
        os.replace.assert_called_once_with(
            '.batch.json.feed',
            'batch.json',
            src_dir_fd=sentinel.folder,
            dst_dir_fd=sentinel.folder,
        )
        os.close.assert_called_once_with(sentinel.folder)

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
                    '.batch.json.feed',
                    'batch.json',
                    sentinel.folder,
                    sentinel.folder,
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

        with t.subTest('raises FlushError at the flush of the folder'):
            os.reset_mock(side_effect=True)
            os.open.side_effect = [sentinel.folder, sentinel.descriptor]
            os.fsync.side_effect = [None, OSError('flush')]

            with t.assertRaises(FlushError):
                write_whole(t.path, b'data', 'save file')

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


class WriteNewTests(TestCase):
    """Unit tests for video_library.wholefile.write_new."""

    @patch(f'{SRC}.os', autospec=True)
    def test_writes_by_an_exclusive_create(t, os: Mock) -> None:
        write_new('x.nfo', b'data', 0o600, 3)

        t.assertEqual(
            os.mock_calls,
            [
                call.open(
                    'x.nfo',
                    O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC,
                    0o600,
                    dir_fd=3,
                ),
                call.fdopen(os.open.return_value, 'wb'),
                call.fdopen().__enter__(),
                call.fdopen().__enter__().write(b'data'),
                call.fdopen().__exit__(None, None, None),
            ],
        )

    @patch(f'{SRC}.os', autospec=True)
    def test_flushes_the_file_on_request(t, os: Mock) -> None:
        write_new('x.nfo', b'data', 0o600, 3, flush=True)

        t.assertEqual(
            os.mock_calls[-4:],
            [
                call.fdopen().__enter__().write(b'data'),
                call.fdopen().__enter__().flush(),
                call.fsync(os.open.return_value),
                call.fdopen().__exit__(None, None, None),
            ],
        )

    @patch(f'{SRC}.os', autospec=True)
    def test_removes_the_file_of_a_failed_write(t, os: Mock) -> None:
        file = os.fdopen.return_value.__enter__.return_value
        file.write.side_effect = OSError('no space')

        with t.assertRaisesRegex(OSError, 'no space'):
            write_new('x.nfo', b'data', 0o600, 3)

        os.unlink.assert_called_once_with('x.nfo', dir_fd=3)


class AppendFlushedTests(TestCase):
    """Unit tests for video_library.wholefile.append_flushed."""

    def setUp(t) -> None:
        t.path = Path('journal.tsv')
        patcher = patch(f'{SRC}.os', autospec=True)
        t.os = patcher.start()
        t.addCleanup(patcher.stop)
        t.os.fstat.return_value = Mock(
            spec=['st_mode', 'st_dev', 'st_ino', 'st_size', 'st_ctime_ns'],
            st_mode=S_IFREG, st_dev=1, st_ino=2, st_size=3, st_ctime_ns=4,
        )  # fmt: skip

    @patch(f'{SRC}._FILE_MODE', new=sentinel.mode)
    def test_makes_a_new_file_with_the_shared_mode(t) -> None:
        t.os.open.return_value = sentinel.descriptor
        file = call.fdopen().__enter__()

        ret = append_flushed(t.path, b'line', 'journal', None)

        t.assertEqual(ret, (1, 2, 4, 4))
        t.assertEqual(
            t.os.mock_calls,
            [
                call.open(t.path, APPEND | O_CREAT | O_EXCL, sentinel.mode),
                call.fdopen(sentinel.descriptor, 'ab'),
                call.fdopen().__enter__(),
                call.fchmod(sentinel.descriptor, sentinel.mode),
                file.write(b'line'),
                file.flush(),
                call.fstat(sentinel.descriptor),
                call.fsync(sentinel.descriptor),
                call.fdopen().__exit__(None, None, None),
            ],
        )

    def test_appends_to_a_file_and_keeps_its_mode(t) -> None:
        t.os.open.return_value = sentinel.descriptor
        file = call.fdopen().__enter__()

        ret = append_flushed(t.path, b'line', 'journal', STATE)

        t.assertEqual(ret, (1, 2, 7, 4))
        t.assertEqual(
            t.os.mock_calls,
            [
                call.open(t.path, APPEND),
                call.fstat(sentinel.descriptor),
                call.fdopen(sentinel.descriptor, 'ab'),
                call.fdopen().__enter__(),
                call.fstat(sentinel.descriptor),
                file.write(b'line'),
                file.flush(),
                call.fstat(sentinel.descriptor),
                call.fsync(sentinel.descriptor),
                call.fdopen().__exit__(None, None, None),
            ],
        )

    def test_refuses_a_path_that_is_no_regular_file(t) -> None:
        link = (
            'journal journal.tsv is a symbolic link; put the journal itself '
            'in place of the link'
        )
        other = (
            'journal journal.tsv is not a regular file; give a regular file'
        )
        for label, second, closes, text in (
            ('a link', OSError(ELOOP, 'loop'), [], link),
            ('a folder', OSError(EISDIR, 'folder'), [], other),
            ('a FIFO or a socket', OSError(ENXIO, 'none'), [], other),
            ('an entry that opens', sentinel.descriptor,
             [call(sentinel.descriptor)], other),
        ):  # fmt: skip
            with t.subTest(label):
                t.os.reset_mock()
                t.os.open.side_effect = [second]
                t.os.fstat.return_value.st_mode = S_IFIFO

                with t.assertRaises(BadTarget) as caught:
                    append_flushed(t.path, b'line', 'journal', STATE)

                t.assertEqual(str(caught.exception), text)
                t.assertEqual(t.os.close.call_args_list, closes)

    def test_keeps_another_error_of_the_open(t) -> None:
        stop = PermissionError(EACCES, 'denied')
        t.os.open.side_effect = [stop]

        with t.assertRaises(PermissionError) as caught:
            append_flushed(t.path, b'line', 'journal', STATE)

        t.assertIs(caught.exception, stop)

    def test_refuses_a_file_of_another_state(t) -> None:
        for label, opened, state, refusal in (
            ('a file in place of no file', FileExistsError, None, CHANGED),
            ('a missing file', FileNotFoundError, STATE, MISSING),
            ('another device', [5], STATE._replace(device=9), CHANGED),
            ('another inode', [5], STATE._replace(inode=9), CHANGED),
            ('another size', [5], STATE._replace(size=9), CHANGED),
            ('another time', [5], STATE._replace(changed=9), CHANGED),
        ):
            with t.subTest(label):
                t.os.open.side_effect = opened

                with t.assertRaises(ChangedTarget) as caught:
                    append_flushed(t.path, b'line', 'journal', state)

                stop = caught.exception
                t.assertEqual((type(stop), str(stop)), refusal)
                file = t.os.fdopen.return_value.__enter__.return_value
                file.write.assert_not_called()

    def test_keeps_the_error_of_a_missing_folder(t) -> None:
        t.os.open.side_effect = stop = FileNotFoundError(ENOENT, 'none')

        with t.assertRaises(FileNotFoundError) as caught:
            append_flushed(t.path, b'line', 'journal', None)

        t.assertIs(caught.exception, stop)


class FileStateTests(TestCase):
    """Unit tests for video_library.wholefile.file_state."""

    @patch(f'{SRC}.os.stat', autospec=True)
    def test_file_state(t, stat: MagicMock) -> None:
        with t.subTest('gives the facts of the file'):
            stat.return_value = Mock(
                spec=['st_dev', 'st_ino', 'st_size', 'st_ctime_ns'],
                st_dev=1, st_ino=2, st_size=3, st_ctime_ns=4,
            )  # fmt: skip

            ret = file_state(Path('journal.tsv'))

            t.assertEqual(ret, STATE)
            stat.assert_called_once_with(
                Path('journal.tsv'), follow_symlinks=False
            )

        with t.subTest('gives None when the system gives no facts'):
            stat.side_effect = FileNotFoundError

            ret = file_state(Path('journal.tsv'))

            t.assertIsNone(ret)


class CheckStateTests(TestCase):
    """Unit tests for video_library.wholefile.check_state."""

    @patch(f'{SRC}.file_state', autospec=True)
    def test_check_state(t, file_state: MagicMock) -> None:
        path = Path('journal.tsv')
        for label, held in (('the same file', STATE), ('no file', None)):
            with t.subTest('passes', state=label):
                file_state.return_value = held

                ret = check_state(path, 'journal', held)

                t.assertIsNone(ret)
                file_state.assert_called_with(path)

        for label, found, held, refusal in (
            ('another device', STATE._replace(device=9), STATE, CHANGED),
            ('another inode', STATE._replace(inode=9), STATE, CHANGED),
            ('another size', STATE._replace(size=9), STATE, CHANGED),
            ('another time', STATE._replace(changed=9), STATE, CHANGED),
            ('a file in place of no file', STATE, None, CHANGED),
            ('a missing file', None, STATE, MISSING),
        ):
            with t.subTest('refuses', state=label):
                file_state.return_value = found

                with t.assertRaises(ChangedTarget) as caught:
                    check_state(path, 'journal', held)

                stop = caught.exception
                t.assertEqual((type(stop), str(stop)), refusal)


class ReadRegularTests(TestCase):
    """Unit tests for video_library.wholefile.read_regular."""

    def setUp(t) -> None:
        t.path = Path('journal.tsv')
        patcher = patch(f'{SRC}.os', autospec=True)
        t.os = patcher.start()
        t.addCleanup(patcher.stop)
        t.os.O_RDONLY = O_RDONLY

    def test_reads_the_regular_file_without_a_block(t) -> None:
        t.os.open.return_value = sentinel.descriptor
        t.os.fstat.return_value.st_mode = S_IFREG
        file = t.os.fdopen.return_value.__enter__.return_value
        file.read.return_value = b'line'

        ret = read_regular(t.path, 'journal', 4)

        t.assertEqual(ret, b'line')
        t.os.open.assert_called_once_with(
            t.path,
            O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_NOCTTY | O_CLOEXEC,
        )
        t.os.fdopen.assert_called_once_with(sentinel.descriptor, 'rb')

    def test_refuses_a_path_that_is_no_regular_file(t) -> None:
        for label, effect, closes, text in (
            ('a link', OSError(ELOOP, 'loop'), [],
             ('journal journal.tsv is a symbolic link; put the journal '
              'itself in place of the link')),
            ('an entry that opens', [sentinel.descriptor],
             [call(sentinel.descriptor)],
             ('journal journal.tsv is not a regular file; give a regular '
              'file')),
        ):  # fmt: skip
            with t.subTest(label):
                t.os.reset_mock()
                t.os.open.side_effect = effect
                t.os.fstat.return_value.st_mode = S_IFIFO

                with t.assertRaises(BadTarget) as caught:
                    read_regular(t.path, 'journal', 4)

                t.assertEqual(str(caught.exception), text)
                t.assertEqual(t.os.close.call_args_list, closes)

    def test_names_a_link_loop_above_the_path(t) -> None:
        path = Path('real/a\tb/c/journal.tsv')
        t.os.open.side_effect = OSError(ELOOP, 'loop')
        for label, code, text in (
            ('a link loop', ELOOP,
             ('folder real/a\\tb of journal real/a\\tb/c/journal.tsv is a '
              'link loop or crosses too many links; give a journal path '
              'without it')),
            ('another failure', EACCES,
             ('journal real/a\\tb/c/journal.tsv is a symbolic link; put '
              'the journal itself in place of the link')),
        ):  # fmt: skip
            with t.subTest(label):
                failure = OSError(code, 'stop')
                t.os.stat.side_effect = [None, None, failure, failure]

                with t.assertRaises(BadTarget) as caught:
                    read_regular(path, 'journal', 4)

                t.assertEqual(str(caught.exception), text)

    def test_refuses_a_file_over_the_limit(t) -> None:
        t.os.fstat.return_value.st_mode = S_IFREG
        file = t.os.fdopen.return_value.__enter__.return_value
        file.read.return_value = b'lines'

        with t.assertRaises(BadTarget) as caught:
            read_regular(t.path, 'journal', 4)

        t.assertEqual(
            str(caught.exception),
            'journal journal.tsv holds more than 4 bytes; give a journal of '
            'at most 4 bytes',
        )
        file.read.assert_called_once_with(5)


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

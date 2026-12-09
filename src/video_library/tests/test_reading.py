from datetime import UTC, datetime
from errno import EIO, ELOOP, ENOSPC
from os import (
    O_CLOEXEC,
    O_DIRECTORY,
    O_NOCTTY,
    O_NOFOLLOW,
    O_NONBLOCK,
    O_RDONLY,
)
from stat import (
    S_IFIFO,
    S_IFLNK,
    S_IFREG,
)
from typing import NoReturn
from unittest import TestCase
from unittest.mock import ANY, MagicMock, Mock, call, patch, sentinel

from video_library.reading import (
    RootFolder,
    _close,
    _entry_of,
    _error_of,
    _Fault,
    _fstat,
    _mode_of,
    _now,
    _Refusal,
    _state_of,
    _with_fault,
)

SRC = 'video_library.reading'
FOLDER_FLAGS = O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC
FILE_FLAGS = O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC | O_NOCTTY
AT = '2001-02-03T04:05:06Z'


class RootFolderTests(TestCase):
    """Unit tests for video_library.reading.RootFolder."""

    os: MagicMock

    def setUp(t) -> None:
        patcher = patch(f'{SRC}.os', autospec=True)
        t.os = patcher.start()
        t.addCleanup(patcher.stop)
        t.root_folder = RootFolder('<root>', chunk=4)
        t.root_folder._descriptor = sentinel.root
        t.root_folder._device = sentinel.device
        t.descriptors = Mock(spec=list)

    def test___init__(t) -> None:
        with t.subTest('default parameters'):
            ret = RootFolder('<root>')
            t.assertEqual(ret._chunk, 8388608)
        with t.subTest('stores the path and the chunk'):
            t.assertEqual(t.root_folder._raw_path, '<root>')
            t.assertEqual(t.root_folder._chunk, 4)

    def test___enter__(t) -> None:
        with t.subTest('opens the root folder'):
            t.os.open.return_value = sentinel.opened

            ret = t.root_folder.__enter__()

            t.assertIs(ret, t.root_folder)
            t.assertIs(t.root_folder._descriptor, sentinel.opened)
            t.os.open.assert_called_once_with(
                '<root>', O_RDONLY | O_DIRECTORY | O_CLOEXEC
            )
        with t.subTest('raises a failed open'):
            t.os.open.side_effect = OSError('<open>')

            with t.assertRaises(OSError) as caught:
                t.root_folder.__enter__()

            t.assertIs(caught.exception, t.os.open.side_effect)
        with t.subTest('keeps the device of the root folder'):
            t.os.open.side_effect = None
            t.os.open.return_value = sentinel.opened
            t.os.fstat.reset_mock()
            t.os.fstat.return_value = Mock(
                spec=['st_dev'], st_dev=sentinel.root_device
            )

            ret = t.root_folder.__enter__()

            t.assertIs(ret._device, sentinel.root_device)
            t.os.fstat.assert_called_once_with(sentinel.opened)
        with t.subTest('closes the root folder when its fstat fails'):
            t.os.open.side_effect = None
            t.os.open.return_value = sentinel.opened
            t.os.close.reset_mock()
            t.os.fstat.side_effect = OSError('<fstat>')

            with t.assertRaises(OSError) as caught:
                t.root_folder.__enter__()

            t.assertIs(caught.exception, t.os.fstat.side_effect)
            t.os.close.assert_called_once_with(sentinel.opened)
            t.assertNotIn('_descriptor', vars(t.root_folder))
        with t.subTest('raises the fstat error when the close fails too'):
            t.os.close.reset_mock()
            t.os.fstat.side_effect = OSError('<fstat>')
            t.os.close.side_effect = OSError('<close>')

            with t.assertRaises(OSError) as caught:
                t.root_folder.__enter__()

            t.assertIs(caught.exception, t.os.fstat.side_effect)
            t.os.close.assert_called_once_with(sentinel.opened)

    def test___exit__(t) -> None:
        t.root_folder.__exit__(None, None, None)

        t.os.close.assert_called_once_with(sentinel.root)
        t.assertNotIn('_descriptor', vars(t.root_folder))

    @patch(f'{SRC}._error_of', autospec=True, return_value=sentinel.error)
    @patch(f'{SRC}._entry_of', autospec=True, return_value=sentinel.entry)
    @patch(f'{SRC}._state_of', autospec=True)
    @patch(f'{SRC}._now', autospec=True)
    @patch.object(RootFolder, '_read_content', autospec=True)
    @patch.object(RootFolder, '_open_file', autospec=True)
    def test_read(
        t,
        open_file: MagicMock,
        read_content: MagicMock,
        now: MagicMock,
        state_of: MagicMock,
        entry_of: MagicMock,
        error_of: MagicMock,
    ) -> None:
        now.return_value = datetime(2001, 2, 3, 4, 5, 6, tzinfo=UTC)
        status = Mock(spec=['st_size'], st_size=sentinel.size)
        states = {
            status: sentinel.before,
            sentinel.status_after: sentinel.after,
        }
        state_of.side_effect = states.get

        def open_parts(
            _: RootFolder, __: str, descriptors: list[object]
        ) -> tuple[object, ...]:
            """Open a folder and a file, each kept in `descriptors`."""
            descriptors.extend((sentinel.folder, sentinel.file))
            return sentinel.folder, sentinel.name, sentinel.file, status

        def refused_parts(
            _: RootFolder, __: str, descriptors: list[object]
        ) -> NoReturn:
            """Open a folder and a file, each kept in `descriptors`,
            and refuse the file."""
            open_parts(_, __, descriptors)
            raise _Refusal('<refusal>')

        def start() -> None:
            """Set the state of a whole read, with no recorded call."""
            for double in (open_file, read_content, entry_of, error_of):
                double.reset_mock()
            t.os.reset_mock()
            open_file.side_effect = open_parts
            read_content.return_value = {
                'bytes': sentinel.bytes,
                'crc32': sentinel.crc32,
            }
            entry_of.side_effect = None
            t.os.fstat.side_effect = None
            t.os.fstat.return_value = sentinel.status_after
            t.os.close.side_effect = None

        with t.subTest('records the facts of a whole read'):
            start()

            ret = t.root_folder.read('<path>')

            t.assertEqual(
                ret,
                {
                    'at': AT,
                    'before': sentinel.before,
                    'bytes': sentinel.bytes,
                    'crc32': sentinel.crc32,
                    'after': sentinel.after,
                    'entry': sentinel.entry,
                },
            )
            open_file.assert_called_once_with(t.root_folder, '<path>', ANY)
            read_content.assert_called_once_with(
                t.root_folder, sentinel.file, sentinel.size
            )
            t.os.fstat.assert_called_once_with(sentinel.file)
            entry_of.assert_called_once_with(sentinel.name, sentinel.folder)
        with t.subTest('closes each descriptor when a call fails'):
            start()
            t.os.fstat.side_effect = OSError('<fstat>')

            ret = t.root_folder.read('<path>')

            t.assertIn('error', ret)
            t.assertEqual(
                t.os.close.mock_calls,
                [call(sentinel.file), call(sentinel.folder)],
            )
        with t.subTest('records a refusal'):
            start()
            open_file.side_effect = _Refusal('<refusal>')

            ret = t.root_folder.read('<path>')

            t.assertEqual(ret, {'at': AT, 'refused': '<refusal>'})
        with t.subTest('records a failed call before the read'):
            start()
            fault = _Fault('<call>', OSError('<before>'))
            open_file.side_effect = fault

            ret = t.root_folder.read('<path>')

            t.assertEqual(ret, {'at': AT, 'error': sentinel.error})
            error_of.assert_called_once_with('<call>', fault.error, None)
        with t.subTest('records a failed fstat after the read, with no crc32'):
            start()
            t.os.fstat.side_effect = OSError('<fstat>')

            ret = t.root_folder.read('<path>')

            t.assertEqual(
                ret,
                {
                    'at': AT,
                    'before': sentinel.before,
                    'bytes': sentinel.bytes,
                    'error': sentinel.error,
                },
            )
            error_of.assert_called_once_with(
                'fstat', t.os.fstat.side_effect, sentinel.bytes
            )
        with t.subTest('records a failed stat of the entry, with no crc32'):
            start()
            fault = _Fault('<call>', OSError('<entry>'))
            entry_of.side_effect = fault

            ret = t.root_folder.read('<path>')

            t.assertEqual(
                ret,
                {
                    'at': AT,
                    'before': sentinel.before,
                    'bytes': sentinel.bytes,
                    'after': sentinel.after,
                    'error': sentinel.error,
                },
            )
            error_of.assert_called_once_with(
                '<call>', fault.error, sentinel.bytes
            )
        with t.subTest('records the first failed close, with no crc32'):
            start()
            first = OSError(EIO, '<first>')
            t.os.close.side_effect = [first, OSError(ENOSPC, '<second>')]

            ret = t.root_folder.read('<path>')

            t.assertEqual(
                ret,
                {
                    'at': AT,
                    'before': sentinel.before,
                    'bytes': sentinel.bytes,
                    'after': sentinel.after,
                    'entry': sentinel.entry,
                    'error': sentinel.error,
                },
            )
            error_of.assert_called_once_with('close', first, sentinel.bytes)
            t.assertEqual(
                t.os.close.mock_calls,
                [call(sentinel.file), call(sentinel.folder)],
            )
        with t.subTest('keeps a refusal when a close fails'):
            start()
            open_file.side_effect = refused_parts
            t.os.close.side_effect = [
                OSError(EIO, '<first>'),
                OSError(ENOSPC, '<second>'),
            ]

            ret = t.root_folder.read('<path>')

            t.assertEqual(ret, {'at': AT, 'refused': '<refusal>'})
            t.assertEqual(
                t.os.close.mock_calls,
                [call(sentinel.file), call(sentinel.folder)],
            )
        with t.subTest('keeps the error of a failed read when a close fails'):
            start()
            read_content.return_value = {
                'bytes': sentinel.bytes,
                'error': sentinel.read_error,
            }
            t.os.close.side_effect = [
                OSError(EIO, '<first>'),
                OSError(ENOSPC, '<second>'),
            ]

            ret = t.root_folder.read('<path>')

            t.assertEqual(
                ret,
                {
                    'at': AT,
                    'before': sentinel.before,
                    'bytes': sentinel.bytes,
                    'error': sentinel.read_error,
                    'after': sentinel.after,
                    'entry': sentinel.entry,
                },
            )
        with t.subTest('closes each descriptor when a close fails'):
            start()
            error = OSError('<close>')
            t.os.close.side_effect = [error, None]

            ret = t.root_folder.read('<path>')

            t.assertEqual(ret['error'], sentinel.error)
            error_of.assert_called_once_with('close', error, sentinel.bytes)
            t.assertEqual(
                t.os.close.mock_calls,
                [call(sentinel.file), call(sentinel.folder)],
            )
        with t.subTest('records the state after a failed read'):
            start()
            read_content.return_value = {
                'bytes': sentinel.bytes,
                'error': sentinel.read_error,
            }

            ret = t.root_folder.read('<path>')

            t.assertEqual(
                ret,
                {
                    'at': AT,
                    'before': sentinel.before,
                    'bytes': sentinel.bytes,
                    'error': sentinel.read_error,
                    'after': sentinel.after,
                    'entry': sentinel.entry,
                },
            )
        with t.subTest('keeps the error of a failed read'):
            start()
            read_content.return_value = {
                'bytes': sentinel.bytes,
                'error': sentinel.read_error,
            }
            t.os.fstat.side_effect = OSError('<fstat>')

            ret = t.root_folder.read('<path>')

            t.assertEqual(
                ret,
                {
                    'at': AT,
                    'before': sentinel.before,
                    'bytes': sentinel.bytes,
                    'error': sentinel.read_error,
                },
            )
        with t.subTest('raises a fault of the program'):
            start()
            open_file.side_effect = ValueError('<fault>')

            with t.assertRaises(ValueError):
                t.root_folder.read('<path>')

    @patch(f'{SRC}._mode_of', autospec=True, return_value=S_IFREG)
    @patch(f'{SRC}.path_problem', autospec=True, return_value='')
    @patch.object(RootFolder, '_open_part', autospec=True)
    def test__open_file(
        t,
        open_part: MagicMock,
        path_problem: MagicMock,
        mode_of: MagicMock,
    ) -> None:
        regular = Mock(spec=['st_mode'], st_mode=S_IFREG)
        with t.subTest('opens each part from the one before'):
            open_part.side_effect = [
                (sentinel.a, sentinel.a_status),
                (sentinel.b, sentinel.b_status),
                (sentinel.file, regular),
            ]

            ret = t.root_folder._open_file('a/b/c', t.descriptors)

            t.assertEqual(ret, (sentinel.b, 'c', sentinel.file, regular))
            path_problem.assert_called_once_with('a/b/c')
            t.assertEqual(
                mode_of.mock_calls,
                [
                    call('a', sentinel.root),
                    call('b', sentinel.a),
                    call('c', sentinel.b),
                ],
            )
            t.assertEqual(
                open_part.mock_calls,
                [
                    call(
                        t.root_folder,
                        'a',
                        sentinel.root,
                        FOLDER_FLAGS,
                        t.descriptors,
                    ),
                    call(
                        t.root_folder,
                        'b',
                        sentinel.a,
                        FOLDER_FLAGS,
                        t.descriptors,
                    ),
                    call(
                        t.root_folder,
                        'c',
                        sentinel.b,
                        FILE_FLAGS,
                        t.descriptors,
                    ),
                ],
            )
        with t.subTest('refuses a file that is not regular at its open'):
            open_part.side_effect = None
            open_part.return_value = (
                sentinel.file,
                Mock(spec=['st_mode'], st_mode=S_IFIFO),
            )

            with t.assertRaises(_Refusal) as caught:
                t.root_folder._open_file('c', t.descriptors)

            t.assertEqual(str(caught.exception), 'not a regular file')
        with t.subTest('refuses an empty path, with no call of the system'):
            open_part.reset_mock()

            with t.assertRaises(_Refusal) as caught:
                t.root_folder._open_file('', t.descriptors)

            t.assertEqual(str(caught.exception), 'bad path')
            t.assertEqual(open_part.mock_calls, [])
        with t.subTest('refuses a path that path_problem refuses'):
            open_part.reset_mock()
            path_problem.reset_mock()
            path_problem.return_value = '<problem>'

            with t.assertRaises(_Refusal) as caught:
                t.root_folder._open_file('<path>', t.descriptors)

            t.assertEqual(str(caught.exception), 'bad path')
            path_problem.assert_called_once_with('<path>')
            t.assertEqual(open_part.mock_calls, [])
        with t.subTest('refuses a last part that is not regular, unopened'):
            open_part.reset_mock()
            open_part.side_effect = None
            open_part.return_value = (sentinel.file, regular)
            path_problem.return_value = ''
            mode_of.return_value = S_IFIFO

            with t.assertRaises(_Refusal) as caught:
                t.root_folder._open_file('c', t.descriptors)

            t.assertEqual(str(caught.exception), 'not a regular file')
            t.assertEqual(open_part.mock_calls, [])
        with t.subTest('refuses a path that the system cannot encode'):
            open_part.reset_mock()
            open_part.side_effect = None
            open_part.return_value = (sentinel.file, regular)
            path_problem.return_value = ''
            mode_of.reset_mock()
            mode_of.return_value = S_IFREG
            t.os.fsencode.reset_mock()
            t.os.fsencode.side_effect = UnicodeEncodeError(
                'utf-8', '<path>', 0, 1, '<reason>'
            )

            with t.assertRaises(_Refusal) as caught:
                t.root_folder._open_file('<path>', t.descriptors)

            t.assertEqual(str(caught.exception), 'bad path')
            t.os.fsencode.assert_called_once_with('<path>')
            t.assertEqual(mode_of.mock_calls, [])
            t.assertEqual(open_part.mock_calls, [])

    @patch(f'{SRC}._error_of', autospec=True, return_value=sentinel.error)
    def test__read_content(t, error_of: MagicMock) -> None:
        with t.subTest('reads each chunk to the end'):
            t.os.read.side_effect = [b'abcd', b'efgh', b'ij', b'']

            ret = t.root_folder._read_content(sentinel.file, 10)

            t.assertEqual(ret, {'bytes': 10, 'crc32': '3981703a'})
            t.assertEqual(t.os.read.mock_calls, [call(sentinel.file, 4)] * 4)
        with t.subTest('stops when the bytes pass the size and one chunk'):
            t.os.read.reset_mock()
            t.os.read.side_effect = [b'abcd', b'efgh', b'ijkl']

            ret = t.root_folder._read_content(sentinel.file, 4)

            t.assertEqual(ret, {'bytes': 12})
            t.assertEqual(t.os.read.mock_calls, [call(sentinel.file, 4)] * 3)
        with t.subTest('records a failed read, with no second try'):
            t.os.read.reset_mock()
            error = OSError(EIO, '<text>')
            t.os.read.side_effect = [b'abcd', error]

            ret = t.root_folder._read_content(sentinel.file, 10)

            t.assertEqual(ret, {'bytes': 4, 'error': sentinel.error})
            error_of.assert_called_once_with('read', error, 4)
            t.assertEqual(t.os.read.mock_calls, [call(sentinel.file, 4)] * 2)

    def test__open_part(t) -> None:
        status = Mock(spec=['st_dev'], st_dev=sentinel.device)
        with t.subTest('opens the part and keeps it for the close'):
            t.os.open.return_value = sentinel.descriptor
            t.os.fstat.return_value = status

            ret = t.root_folder._open_part(
                '<name>', sentinel.folder, sentinel.flags, t.descriptors
            )

            t.assertEqual(ret, (sentinel.descriptor, status))
            t.os.open.assert_called_once_with(
                '<name>', sentinel.flags, dir_fd=sentinel.folder
            )
            t.descriptors.append.assert_called_once_with(sentinel.descriptor)
            t.os.fstat.assert_called_once_with(sentinel.descriptor)
        with t.subTest('closes the part when its fstat fails'):
            t.descriptors.reset_mock()
            t.os.open.return_value = sentinel.descriptor
            t.os.fstat.side_effect = OSError('<fstat>')

            with t.assertRaises(_Fault) as caught:
                t.root_folder._open_part(
                    '<name>', sentinel.folder, sentinel.flags, t.descriptors
                )

            t.assertEqual(caught.exception.call, 'fstat')
            t.descriptors.append.assert_called_once_with(sentinel.descriptor)
        with t.subTest('raises a failed open as a fault of open'):
            t.descriptors.reset_mock()
            t.os.open.side_effect = OSError(EIO, '<open>')

            with t.assertRaises(_Fault) as caught:
                t.root_folder._open_part(
                    '<name>', sentinel.folder, sentinel.flags, t.descriptors
                )

            t.assertEqual(caught.exception.call, 'open')
            t.assertIs(caught.exception.error, t.os.open.side_effect)
            t.assertEqual(t.descriptors.append.mock_calls, [])
        with t.subTest('refuses a link at its open'):
            t.os.open.side_effect = OSError(ELOOP, '<loop>')

            with t.assertRaises(_Refusal) as caught:
                t.root_folder._open_part(
                    '<name>', sentinel.folder, sentinel.flags, t.descriptors
                )

            t.assertEqual(str(caught.exception), 'link')
        with t.subTest('refuses a part on another device'):
            t.descriptors.reset_mock()
            t.os.open.side_effect = None
            t.os.open.return_value = sentinel.descriptor
            t.os.fstat.side_effect = None
            t.os.fstat.return_value = Mock(
                spec=['st_dev'], st_dev=sentinel.other_device
            )

            with t.assertRaises(_Refusal) as caught:
                t.root_folder._open_part(
                    '<name>', sentinel.folder, sentinel.flags, t.descriptors
                )

            t.assertEqual(str(caught.exception), 'other device')
            t.descriptors.append.assert_called_once_with(sentinel.descriptor)


class NowTests(TestCase):
    """Unit tests for video_library.reading._now."""

    @patch(f'{SRC}.datetime', autospec=True)
    def test__now(t, datetime_class: MagicMock) -> None:
        ret = _now()

        t.assertIs(ret, datetime_class.now.return_value)
        datetime_class.now.assert_called_once_with(UTC)


class StateOfTests(TestCase):
    """Unit tests for video_library.reading._state_of."""

    def test__state_of(t) -> None:
        status = Mock(
            spec=['st_size', 'st_mtime_ns', 'st_ctime_ns', 'st_dev', 'st_ino'],
            st_size=sentinel.size,
            st_mtime_ns=sentinel.mtime_ns,
            st_ctime_ns=sentinel.ctime_ns,
            st_dev=sentinel.dev,
            st_ino=sentinel.ino,
        )

        ret = _state_of(status)

        t.assertEqual(
            ret,
            {
                'size': sentinel.size,
                'mtime_ns': sentinel.mtime_ns,
                'ctime_ns': sentinel.ctime_ns,
                'dev': sentinel.dev,
                'ino': sentinel.ino,
            },
        )


class FstatTests(TestCase):
    """Unit tests for video_library.reading._fstat."""

    @patch(f'{SRC}.os', autospec=True)
    def test__fstat(t, os_module: MagicMock) -> None:
        with t.subTest('returns the status of the descriptor'):
            ret = _fstat(sentinel.descriptor)

            t.assertIs(ret, os_module.fstat.return_value)
            os_module.fstat.assert_called_once_with(sentinel.descriptor)
        with t.subTest('raises a failed fstat as a fault of fstat'):
            os_module.fstat.side_effect = OSError(EIO, '<fstat>')

            with t.assertRaises(_Fault) as caught:
                _fstat(sentinel.descriptor)

            t.assertEqual(caught.exception.call, 'fstat')
            t.assertIs(caught.exception.error, os_module.fstat.side_effect)


class EntryOfTests(TestCase):
    """Unit tests for video_library.reading._entry_of."""

    @patch(f'{SRC}.os', autospec=True)
    def test__entry_of(t, os_module: MagicMock) -> None:
        with t.subTest('returns the device and the inode of the name'):
            os_module.stat.return_value = Mock(
                spec=['st_dev', 'st_ino'],
                st_dev=sentinel.dev,
                st_ino=sentinel.ino,
            )

            ret = _entry_of('<name>', sentinel.folder)

            t.assertEqual(ret, {'dev': sentinel.dev, 'ino': sentinel.ino})
            os_module.stat.assert_called_once_with(
                '<name>', dir_fd=sentinel.folder, follow_symlinks=False
            )
        with t.subTest('returns None when the name is gone'):
            os_module.stat.side_effect = FileNotFoundError('<gone>')

            ret = _entry_of('<name>', sentinel.folder)

            t.assertIsNone(ret)
        with t.subTest('raises another failed stat as a fault of stat'):
            os_module.stat.side_effect = OSError(EIO, '<stat>')

            with t.assertRaises(_Fault) as caught:
                _entry_of('<name>', sentinel.folder)

            t.assertEqual(caught.exception.call, 'stat')
            t.assertIs(caught.exception.error, os_module.stat.side_effect)


class FaultTests(TestCase):
    """Unit tests for video_library.reading._Fault."""

    def test___init__(t) -> None:
        error = OSError('<error>')

        ret = _Fault('<call>', error)

        t.assertEqual(ret.call, '<call>')
        t.assertIs(ret.error, error)


class WithFaultTests(TestCase):
    """Unit tests for video_library.reading._with_fault."""

    @patch(f'{SRC}._error_of', autospec=True, return_value=sentinel.error)
    def test__with_fault(t, error_of: MagicMock) -> None:
        fault = _Fault('<call>', OSError('<fault>'))
        with t.subTest('adds the error of the fault, with no crc32'):
            facts = {'bytes': sentinel.bytes, 'crc32': sentinel.crc32}

            ret = _with_fault(facts, fault)

            t.assertEqual(
                ret, {'bytes': sentinel.bytes, 'error': sentinel.error}
            )
            error_of.assert_called_once_with(
                '<call>', fault.error, sentinel.bytes
            )
        with t.subTest('gives no offset before the read'):
            error_of.reset_mock()

            ret = _with_fault({}, fault)

            t.assertEqual(ret, {'error': sentinel.error})
            error_of.assert_called_once_with('<call>', fault.error, None)
        with t.subTest('keeps a first error'):
            facts = {'bytes': sentinel.bytes, 'error': sentinel.first}

            ret = _with_fault(facts, fault)

            t.assertEqual(ret, facts)
        with t.subTest('keeps a refusal'):
            facts = {'refused': '<refusal>'}

            ret = _with_fault(facts, fault)

            t.assertEqual(ret, facts)


class ErrorOfTests(TestCase):
    """Unit tests for video_library.reading._error_of."""

    def test__error_of(t) -> None:
        ret = _error_of('<call>', OSError(EIO, '<text>'), sentinel.offset)

        t.assertEqual(
            ret,
            {
                'call': '<call>',
                'errno': EIO,
                'text': '<text>',
                'offset': sentinel.offset,
            },
        )


class ModeOfTests(TestCase):
    """Unit tests for video_library.reading._mode_of."""

    os: MagicMock

    def setUp(t) -> None:
        patcher = patch(f'{SRC}.os', autospec=True)
        t.os = patcher.start()
        t.addCleanup(patcher.stop)

    def test__mode_of(t) -> None:
        with t.subTest('returns the mode of the part, with no link followed'):
            t.os.stat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)

            ret = _mode_of('<name>', sentinel.folder)

            t.assertEqual(ret, S_IFREG)
            t.os.stat.assert_called_once_with(
                '<name>', dir_fd=sentinel.folder, follow_symlinks=False
            )
        with t.subTest('refuses a missing part'):
            t.os.stat.side_effect = FileNotFoundError('<missing>')

            with t.assertRaises(_Refusal) as caught:
                _mode_of('<name>', sentinel.folder)

            t.assertEqual(str(caught.exception), 'missing')
        with t.subTest('raises another failed stat as a fault of stat'):
            t.os.stat.side_effect = OSError(EIO, '<stat>')

            with t.assertRaises(_Fault) as caught:
                _mode_of('<name>', sentinel.folder)

            t.assertEqual(caught.exception.call, 'stat')
            t.assertIs(caught.exception.error, t.os.stat.side_effect)
        with t.subTest('refuses a link'):
            t.os.stat.side_effect = None
            t.os.stat.return_value = Mock(spec=['st_mode'], st_mode=S_IFLNK)

            with t.assertRaises(_Refusal) as caught:
                _mode_of('<name>', sentinel.folder)

            t.assertEqual(str(caught.exception), 'link')


class CloseTests(TestCase):
    """Unit tests for video_library.reading._close."""

    @patch(f'{SRC}.os', autospec=True)
    def test__close(t, os_module: MagicMock) -> None:
        with t.subTest('closes the descriptor'):
            ret = _close(sentinel.descriptor)

            t.assertIsNone(ret)
            os_module.close.assert_called_once_with(sentinel.descriptor)
        with t.subTest('raises a failed close as a fault of close'):
            os_module.close.side_effect = OSError(EIO, '<close>')

            with t.assertRaises(_Fault) as caught:
                _close(sentinel.descriptor)

            t.assertEqual(caught.exception.call, 'close')
            t.assertIs(caught.exception.error, os_module.close.side_effect)

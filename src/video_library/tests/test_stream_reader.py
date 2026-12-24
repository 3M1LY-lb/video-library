from errno import ENOENT
from os import O_CLOEXEC, O_NOCTTY, O_NONBLOCK, O_RDONLY
from stat import S_IFDIR, S_IFREG
from unittest import TestCase
from unittest.mock import Mock, patch, sentinel

from video_library.stream_reader import ReaderStop, StreamReader

SRC = 'video_library.stream_reader'


def status(mode: int = S_IFREG | 0o755, user: int = 0) -> Mock:
    """Return the state of a file with `mode` that `user` owns."""
    return Mock(spec=['st_mode', 'st_uid'], st_mode=mode, st_uid=user)


class StreamReaderTests(TestCase):
    """Unit tests for video_library.stream_reader.StreamReader."""

    def setUp(t) -> None:
        patcher = patch(f'{SRC}.os', autospec=True)
        t.os = patcher.start()
        t.addCleanup(patcher.stop)
        t.os.open.return_value = sentinel.program
        t.os.geteuid.return_value = 1000
        t.reader = StreamReader('/opt/mediainfo')

    def test___enter__(t) -> None:
        for user in (0, 1000):
            with t.subTest('opens the program 1 time', user=user):
                t.os.open.reset_mock()
                t.os.fstat.return_value = status(user=user)

                ret = t.reader.__enter__()

                t.assertIs(ret, t.reader)
                t.os.open.assert_called_once_with(
                    '/opt/mediainfo',
                    O_RDONLY | O_NONBLOCK | O_NOCTTY | O_CLOEXEC,
                )
                t.os.fstat.assert_called_with(sentinel.program)

        for label, state, stop in (
            (
                'a folder',
                status(S_IFDIR | 0o755),
                (
                    'the reader program is not a regular file; give --reader '
                    '</absolute/path/of/mediainfo>: /opt/mediainfo'
                ),
            ),
            (
                'a file of another user',
                status(user=1001),
                (
                    'the reader program belongs to another user; give '
                    '--reader with a program of root or of your account: '
                    '/opt/mediainfo'
                ),
            ),
            (
                'a file that the group can write',
                status(S_IFREG | 0o775),
                (
                    'users other than its owner can write the reader program; '
                    'remove that right with chmod go-w: /opt/mediainfo'
                ),
            ),
            (
                'a file that others can write',
                status(S_IFREG | 0o757),
                (
                    'users other than its owner can write the reader program; '
                    'remove that right with chmod go-w: /opt/mediainfo'
                ),
            ),
        ):
            with t.subTest('refuses and closes', label=label):
                t.os.close.reset_mock()
                t.os.fstat.return_value = state

                with t.assertRaises(ReaderStop) as caught:
                    t.reader.__enter__()

                t.assertEqual(str(caught.exception), stop)
                t.os.close.assert_called_once_with(sentinel.program)

        with t.subTest('names the error of the open'):
            t.os.open.side_effect = OSError(ENOENT, 'No such file')

            with t.assertRaises(ReaderStop) as caught:
                t.reader.__enter__()

            t.assertEqual(
                str(caught.exception),
                'cannot open the reader program; install the package '
                'mediainfo, or give --reader </absolute/path/of/mediainfo>: '
                'No such file: /opt/mediainfo',
            )

        with t.subTest('refuses a relative path, and escapes and cuts it'):
            reader = StreamReader('\x1b' + 'x' * 300)

            with t.assertRaises(ReaderStop) as caught:
                reader.__enter__()

            t.assertEqual(
                str(caught.exception),
                'the reader program is not an absolute path; give --reader '
                f'</absolute/path/of/mediainfo>: \\x1b{"x" * 196}...',
            )

    def test___exit__(t) -> None:
        t.reader._program = sentinel.program
        t.reader.__exit__(None, None, None)
        t.os.close.assert_called_once_with(sentinel.program)

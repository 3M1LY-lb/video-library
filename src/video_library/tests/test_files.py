from errno import ENXIO
from io import BytesIO
from os import O_NOCTTY, O_NOFOLLOW, O_NONBLOCK, O_RDONLY
from pathlib import Path
from stat import S_IFIFO, S_IFREG
from unittest import TestCase
from unittest.mock import MagicMock, Mock, call, patch

from video_library.files import (
    BadFile,
    LimitError,
    _check_inside,
    read_limited,
    read_whole,
    table_lines,
)

SRC = 'video_library.files'


class ReadLimitedTests(TestCase):
    """Unit tests for video_library.files.read_limited."""

    @patch(f'{SRC}.escaped', autospec=True, return_value='<a/b.nfo>')
    def test_read_limited(t, escaped: MagicMock) -> None:
        with t.subTest('reads the whole file without a limit'):
            ret = read_limited(BytesIO(b'notes'), 'a/b.nfo', None)

            t.assertEqual(ret, 'notes')
        with t.subTest('reads up to the limit'):
            ret = read_limited(BytesIO(b'notes'), 'a/b.nfo', 5)

            t.assertEqual(ret, 'notes')
        with t.subTest('decodes UTF-16 after its mark'):
            ret = read_limited(BytesIO(b'\xff\xfen\x00'), 'a/b.nfo', None)

            t.assertEqual(ret, 'n')
        with t.subTest('replaces each byte that does not decode'):
            ret = read_limited(BytesIO(b'n\xff'), 'a/b.nfo', None)

            t.assertEqual(ret, 'n\N{REPLACEMENT CHARACTER}')
        with t.subTest('stops past the limit with the escaped path'):
            with t.assertRaises(LimitError) as caught:
                read_limited(BytesIO(b'notes'), 'a/b.nfo', 4)

            t.assertEqual(
                str(caught.exception),
                'text copy over 4 bytes: <a/b.nfo>; give it a rule with '
                "action = 'keep' (it stays at its path) or 'remove' "
                '(it moves under _removed/) above each rule that fits it',
            )
            escaped.assert_called_once_with('a/b.nfo')


class TableLinesTests(TestCase):
    """Unit tests for video_library.files.table_lines."""

    @patch(f'{SRC}.escaped', autospec=True)
    def test_table_lines(t, escaped: MagicMock) -> None:
        path = MagicMock(spec=Path)
        with t.subTest('reads a file of the limit'):
            path.open.return_value.__enter__.return_value = BytesIO(
                b'a\tb\r\nc\n'
            )

            ret = table_lines(path, 7)

            t.assertEqual(ret, ['a\tb\r', 'c'])
            path.open.assert_called_once_with('rb')

        with t.subTest('refuses a file over the limit, in its escape form'):
            path.open.return_value.__enter__.return_value = BytesIO(
                b'a\tb\r\nc\n'
            )

            with t.assertRaises(ValueError) as caught:
                table_lines(path, 6)

            t.assertEqual(
                str(caught.exception),
                f'table over 6 bytes: {escaped.return_value}',
            )
            escaped.assert_called_once_with(str(path))


class ReadWholeTests(TestCase):
    """Unit tests for video_library.files.read_whole."""

    @patch(f'{SRC}.os', autospec=True)
    def test_reads_the_regular_file_without_a_block(t, os: Mock) -> None:
        os.O_RDONLY, os.O_NOCTTY = O_RDONLY, O_NOCTTY
        os.O_NONBLOCK = O_NONBLOCK
        os.stat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)
        os.fstat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)
        file = os.fdopen.return_value.__enter__.return_value
        file.read.return_value = b'data'

        ret = read_whole(Path('batch.json'), 256 * 1024 * 1024, 'save file')

        t.assertEqual(ret, b'data')
        os.stat.assert_called_once_with(Path('batch.json'))
        os.open.assert_called_once_with(
            Path('batch.json'), O_RDONLY | O_NOCTTY | O_NONBLOCK
        )
        os.fdopen.assert_called_once_with(
            os.open.return_value, 'rb', closefd=False
        )
        os.fstat.assert_called_once_with(os.open.return_value)
        file.read.assert_called_once_with(268435457)
        os.close.assert_called_once_with(os.open.return_value)

    @patch(f'{SRC}.os', autospec=True)
    def test_opens_by_the_flags_of_the_caller(t, os: Mock) -> None:
        os.O_RDONLY, os.O_NOCTTY = O_RDONLY, O_NOCTTY
        os.O_NONBLOCK = O_NONBLOCK
        os.stat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)
        os.fstat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)
        file = os.fdopen.return_value.__enter__.return_value
        file.read.return_value = b'data'

        ret = read_whole(Path('batch.json'), 9, 'save file', flags=O_NOFOLLOW)

        t.assertEqual(ret, b'data')
        os.open.assert_called_once_with(
            Path('batch.json'), O_RDONLY | O_NOCTTY | O_NONBLOCK | O_NOFOLLOW
        )

    @patch(f'{SRC}.os', autospec=True)
    def test_refuses_a_file_that_is_not_regular(t, os: Mock) -> None:
        os.fstat.return_value = Mock(spec=['st_mode'], st_mode=S_IFIFO)
        for label, mode, open_error, opens, closes in (
            ('refuses a FIFO by the stat, before the open', S_IFIFO, None,
             0, []),
            ('refuses a FIFO that replaces the file after the stat',
             S_IFREG, None, 1, [call(os.open.return_value)]),
            ('refuses a socket after the stat, by the ENXIO of its open',
             S_IFREG, OSError(ENXIO, 'No such device or address'), 1, []),
        ):  # fmt: skip
            with t.subTest(label):
                os.reset_mock()
                os.stat.return_value = Mock(spec=['st_mode'], st_mode=mode)
                os.open.side_effect = open_error

                with t.assertRaises(BadFile) as caught:
                    read_whole(
                        Path('batch.json'), 256 * 1024 * 1024, 'save file'
                    )

                t.assertEqual(
                    str(caught.exception), 'not a regular file; a regular file'
                )
                t.assertEqual(os.open.call_count, opens)
                os.fdopen.assert_not_called()
                t.assertEqual(os.close.call_args_list, closes)

    @patch(f'{SRC}.os', autospec=True)
    def test_keeps_another_error_of_the_open(t, os: Mock) -> None:
        os.stat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)
        os.open.side_effect = FileNotFoundError(
            2, 'No such file or directory', 'batch.json'
        )

        with t.assertRaises(FileNotFoundError) as caught:
            read_whole(Path('batch.json'), 256 * 1024 * 1024, 'save file')

        t.assertEqual(
            str(caught.exception),
            "[Errno 2] No such file or directory: 'batch.json'",
        )

    @patch(f'{SRC}.os', autospec=True)
    def test_refuses_a_file_above_256_mib(t, os: Mock) -> None:
        os.stat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)
        os.fstat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)
        data = MagicMock(spec=bytes)
        os.fdopen.return_value.__enter__.return_value.read.return_value = data
        with t.subTest('keeps a file of 256 MiB'):
            data.__len__.return_value = 268435456
            ret = read_whole(
                Path('batch.json'), 256 * 1024 * 1024, 'save file'
            )
            t.assertIs(ret, data)

        with t.subTest('refuses a file of 256 MiB and 1 byte'):
            data.__len__.return_value = 268435457

            with t.assertRaises(BadFile) as caught:
                read_whole(Path('batch.json'), 256 * 1024 * 1024, 'save file')

            t.assertEqual(
                str(caught.exception),
                'more than 268435456 bytes; a save file of at most '
                '268435456 bytes',
            )


class CheckInsideTests(TestCase):
    """Unit tests for video_library.files._check_inside."""

    @patch(f'{SRC}.escaped', autospec=True)
    def test__check_inside(t, escaped: MagicMock) -> None:
        escaped.return_value = '<escaped>'

        for name, path in (
            ('an absolute path', '/x'),
            ('a path with a .. part', 'x/../y'),
        ):  # fmt: skip
            with t.subTest(
                'raises ValueError on a path that leaves its folder', path=name
            ):
                escaped.reset_mock()

                with t.assertRaises(ValueError) as caught:
                    _check_inside(path, 'copies')

                t.assertEqual(
                    str(caught.exception), 'path leaves the copies: <escaped>'
                )
                escaped.assert_called_once_with(path)

        with t.subTest('returns None on a path inside its folder'):
            ret = _check_inside('x/y', 'copies')
            t.assertIsNone(ret)

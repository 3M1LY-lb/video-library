from io import BytesIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, patch

from video_library.files import LimitError, read_limited, table_lines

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

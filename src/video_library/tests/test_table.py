from unittest import TestCase
from unittest.mock import Mock, patch

from video_library.table import double_path_fault, header_fault, row_fields

SRC = 'video_library.table'


class RowFieldsTests(TestCase):
    """Unit tests for video_library.table.row_fields."""

    def test_splits_each_line_that_is_not_empty(t) -> None:
        ret = row_fields(['a\tb', '', '1\t2', '\t', ''])

        t.assertEqual(ret, {3: ['1', '2'], 4: ['', '']})

    def test_takes_line_1_of_a_table_without_a_header_line(t) -> None:
        ret = row_fields(['a\tb', '', '1'], header=False)

        t.assertEqual(ret, {1: ['a', 'b'], 3: ['1']})


class HeaderFaultTests(TestCase):
    """Unit tests for video_library.table.header_fault."""

    def test_names_a_line_1_without_a_column(t) -> None:
        fault = (
            'line 1 of the x file is empty; give it the columns: path, size'
        )
        for label, lines, expected in (
            ('names an empty table', [], fault),
            ('names an empty first line', ['', 'a\t1'], fault),
            ('names a first line of tabs alone', ['\t'], fault),
            ('is empty for a line with a column name', ['\tsize'], ''),
        ):
            with t.subTest(label):
                ret = header_fault('x', lines, ('path', 'size'))

                t.assertEqual(ret, expected)


class DoublePathFaultTests(TestCase):
    """Unit tests for video_library.table.double_path_fault."""

    @patch(f'{SRC}.quoted_if_needed', autospec=True, return_value='shown')
    def test_names_the_first_path_in_2_rows(t, quoted_if_needed: Mock) -> None:
        with t.subTest('names the first path with 2 rows'):
            ret = double_path_fault(
                'x', {2: 'a', 3: 'b', 4: 'c', 5: 'c', 6: 'b', 8: 'b'}
            )

            t.assertEqual(
                ret,
                'the x file names a path twice: shown; keep 1 of line 3 and '
                'line 6',
            )
            quoted_if_needed.assert_called_once_with('b', None)

        with t.subTest('is empty when each path has 1 row'):
            ret = double_path_fault('x', {2: 'a', 3: 'b'})

            t.assertEqual(ret, '')

    def test_cuts_a_long_path_in_the_text_alone(t) -> None:
        path = 'a' * 201
        with t.subTest('cuts the path in the stop text'):
            ret = double_path_fault('x', {2: path, 3: path}, 200)

            t.assertEqual(
                ret,
                f"the x file names a path twice: '{'a' * 200}'...; keep 1 of "
                'line 2 and line 3',
            )

        with t.subTest('compares the whole paths'):
            ret = double_path_fault('x', {2: path, 3: f'{path}b'}, 200)

            t.assertEqual(ret, '')

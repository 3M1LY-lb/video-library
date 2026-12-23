from io import StringIO
from unittest import TestCase
from unittest.mock import Mock, call, patch

from video_library import records

SRC = 'video_library.records'


class RecordTests(TestCase):
    """Unit tests for video_library.records.record."""

    @patch(f'{SRC}.record_fields', autospec=True)
    def test_joins_the_fields_by_tabs(t, record_fields: Mock) -> None:
        record_fields.return_value = ['title', 'id=7']

        ret = records.record('title', id=7)

        t.assertEqual(ret, 'title\tid=7')
        t.assertEqual(record_fields.mock_calls, [call('title', id=7)])


class RecordFieldsTests(TestCase):
    """Unit tests for video_library.records.record_fields."""

    def test_keeps_each_field_that_holds_a_value(t) -> None:
        ret = records.record_fields('title', id=7, year=None, title='x one')
        t.assertEqual(ret, ['title', 'id=7', 'title=x one'])


class PrintRecordTests(TestCase):
    """Unit tests for video_library.records.print_record."""

    @patch(f'{SRC}.print_fields', autospec=True)
    def test_prints_the_fields_of_the_line(t, print_fields: Mock) -> None:
        records.print_record('title\tid=7')
        t.assertEqual(print_fields.mock_calls, [call(['title', 'id=7'])])


class PrintFieldsTests(TestCase):
    """Unit tests for video_library.records.print_fields."""

    @patch('sys.stdout', new_callable=StringIO)
    @patch(f'{SRC}.printed', autospec=True, return_value='title\tid=7')
    def test_prints_the_line(t, printed: Mock, stdout: StringIO) -> None:
        records.print_fields(['title', 'id=7'])

        t.assertEqual(stdout.getvalue(), 'title\tid=7\n')
        printed.assert_called_once_with(['title', 'id=7'])


class PrintedTests(TestCase):
    """Unit tests for video_library.records.printed."""

    @patch(f'{SRC}.escaped', autospec=True, side_effect=lambda f: f'<{f}>')
    def test_joins_each_field_escaped(t, escaped: Mock) -> None:
        ret = records.printed(['title', 'id=7', 'title=a\\b'])

        t.assertEqual(ret, '<title>\t<id=7>\t<title=a\\\\b>')
        t.assertEqual(
            escaped.mock_calls,
            [call('title'), call('id=7'), call('title=a\\\\b')],
        )


class PageTests(TestCase):
    """Unit tests for video_library.records.page."""

    @patch(f'{SRC}._PAGE', 2)
    def test_returns_a_part_and_the_skip_of_the_next(t) -> None:
        rows = [['a'], ['b'], ['c'], ['d'], ['e']]
        for skip, expected in (
            (0, [['a'], ['b'], ['more', 'lines=3', 'skip=2']]),
            (2, [['c'], ['d'], ['more', 'lines=1', 'skip=4']]),
            (4, [['e']]),
            (6, []),
        ):
            with t.subTest(skip):
                ret = records.page(rows, skip)
                t.assertEqual(ret, expected)

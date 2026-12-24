from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from video_library.health import Crc32Table, DamageRecord

SRC = 'video_library.health'


class DamageRecordTests(TestCase):
    """Unit tests for video_library.health.DamageRecord."""

    def setUp(t) -> None:
        t.damage_record = DamageRecord([])

    def test_reasons(t) -> None:
        with t.subTest('raises ValueError on a record out of form'):
            t.damage_record._fault = 'the fault'

            with t.assertRaises(ValueError) as caught:
                t.damage_record.reasons

            t.assertEqual(str(caught.exception), 'the fault')

        with t.subTest('returns the short reason of each path'):
            t.damage_record.__dict__.pop('reasons', None)
            t.damage_record._fault = ''
            t.damage_record._fields = {
                1: ['cut.mkv', '10', 'path', 'x [compare.txt:7 TRUNCATED]'],
                2: ['short.mkv', '10', 'path', 'x [notes:1 short copy, 62 %]'],
                3: ['odd.mkv', '10', 'path', 'x [notes:2 full size, suspect]'],
                4: ['other.mkv', '10', 'path', 'x [notes:3]'],
            }

            ret = t.damage_record.reasons

            t.assertEqual(
                ret,
                {
                    'cut.mkv': 'truncated',
                    'short.mkv': 'short copy',
                    'odd.mkv': 'suspect',
                    'other.mkv': 'damaged',
                },
            )

    def test__fault(t) -> None:
        row = ['a', '1', 'path', 'x']
        with t.subTest('gives the fault of a double path'):
            t.damage_record._fields = {1: row, 2: row}
            t.damage_record._double_path_fault = 'double path'

            ret = t.damage_record._fault

            t.assertEqual(ret, 'double path')

        for label, fields, expected in (
            (
                'names the first row that lacks a field',
                {1: row, 2: row[:3], 3: ['b']},
                (
                    'line 2 of the damage file lacks a field; give the row a '
                    'field for each column: path, size, match kind, evidence'
                ),
            ),
            (
                'names the first row with an extra field',
                {1: row, 2: [*row, ''], 3: ['b']},
                (
                    'line 2 of the damage file holds more than 4 fields: '
                    'path, size, match kind, evidence; remove the extra tab '
                    'or field'
                ),
            ),
            (
                'names the first row with a byte order mark',
                {1: ['\ufeffa'], 2: ['b']},
                (
                    'line 1 of the damage file holds a path that starts with '
                    'a byte order mark; save the table again without the mark'
                ),
            ),
        ):
            with t.subTest(label):
                t.damage_record.__dict__.pop('_fault', None)
                t.damage_record._fields = fields

                ret = t.damage_record._fault

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.double_path_fault', autospec=True)
    def test__double_path_fault(t, double_path_fault: Mock) -> None:
        t.damage_record._paths_by_line = {1: 'a', 2: 'b'}

        ret = t.damage_record._double_path_fault

        t.assertEqual(ret, double_path_fault.return_value)
        double_path_fault.assert_called_once_with('damage', {1: 'a', 2: 'b'})

    def test__paths_by_line(t) -> None:
        t.damage_record._fields = {1: ['a', '1'], 2: ['b', '1']}

        ret = t.damage_record._paths_by_line

        t.assertEqual(ret, {1: 'a', 2: 'b'})

    @patch(f'{SRC}.row_fields', autospec=True)
    def test__fields(t, row_fields: Mock) -> None:
        t.damage_record._lines = ['a', 'b']

        ret = t.damage_record._fields

        t.assertEqual(ret, row_fields.return_value)
        row_fields.assert_called_once_with(['a', 'b'], header=False)


class Crc32TableTests(TestCase):
    """Unit tests for video_library.health.Crc32Table."""

    def setUp(t) -> None:
        t.crc32_table = Crc32Table(
            [
                'path\tsize\texpected\tactual\tresult',
                'good.mkv\t10\t0000ABCD\t0000ABCD\tok',
                'bad.mkv\t10\t0000ABCD\t1111ABCD\tmismatch',
            ],
            Path('crc32.tsv'),
        )

    def test_results(t) -> None:
        with t.subTest('raises ValueError on a table out of form'):
            t.crc32_table._fault = 'the fault'

            with t.assertRaises(ValueError) as caught:
                t.crc32_table.results

            t.assertEqual(str(caught.exception), 'the fault')

        t.crc32_table._fault = ''
        with t.subTest('returns the result of each path'):
            t.crc32_table.__dict__.pop('results', None)
            t.crc32_table._fields = {
                2: ['good.mkv', '10', '0000ABCD', '0000ABCD', 'ok'],
                3: ['bad.mkv', '10', '0000ABCD', '1111ABCD', 'mismatch'],
            }

            ret = t.crc32_table.results

            t.assertEqual(ret, {'good.mkv': 'ok', 'bad.mkv': 'mismatch'})

        suffix = '; path odd.mkv in crc32.tsv; a result is mismatch or ok'
        for result, expected in (
            ('ok\r', "bad CRC32 result: 'ok\\r'" + suffix),
            ('OK', "bad CRC32 result: 'OK'" + suffix),
            ('', "bad CRC32 result: ''" + suffix),
        ):
            with t.subTest('raises ValueError on a bad result', result=result):
                t.crc32_table._fields = {
                    2: ['good.mkv', '10', '0000ABCD', '0000ABCD', 'ok'],
                    3: ['odd.mkv', '10', '0000ABCD', '0000ABCD', result],
                }
                t.crc32_table.__dict__.pop('results', None)

                with t.assertRaises(ValueError) as caught:
                    t.crc32_table.results

                t.assertEqual(str(caught.exception), expected)

        with t.subTest('quotes a result, and a path that is not plain'):
            t.crc32_table._path = Path('old tables/crc32.tsv')
            t.crc32_table._fields = {
                2: ['Show X/a\\b.mkv', '10', '0', '0', "o'k\\\u2800"]
            }
            t.crc32_table.__dict__.pop('results', None)

            with t.assertRaises(ValueError) as caught:
                t.crc32_table.results

            t.assertEqual(
                str(caught.exception),
                "bad CRC32 result: 'o\\'k\\\\\\u2800'; path "
                "'Show X/a\\\\b.mkv' in 'old tables/crc32.tsv'; a result is "
                'mismatch or ok',
            )

    def test__fault(t) -> None:
        with t.subTest('gives the fault of the header line first'):
            t.crc32_table._header_fault = 'header fault'
            t.crc32_table._fields = {2: ['a']}

            ret = t.crc32_table._fault

            t.assertEqual(ret, 'header fault')

        t.crc32_table._header_fault = ''
        with t.subTest('gives the fault of the columns before a row'):
            t.crc32_table.__dict__.pop('_fault', None)
            t.crc32_table._columns_fault = 'columns fault'

            ret = t.crc32_table._fault

            t.assertEqual(ret, 'columns fault')

        t.crc32_table._columns_fault = ''
        t.crc32_table._double_path_fault = ''
        row = ['a', '1', '0', '0', 'ok']
        for label, fields, expected in (
            (
                'names the first row that lacks a field',
                {2: row, 4: row[:4], 5: ['b']},
                (
                    'line 4 of the crc32 file lacks a field; give the row a '
                    'field for each column: path, size, expected, actual, '
                    'result'
                ),
            ),
            (
                'names the first row with an extra field',
                {2: row, 4: [*row, ''], 5: ['b']},
                (
                    'line 4 of the crc32 file holds more than 5 fields; '
                    'remove the extra tab or field'
                ),
            ),
            (
                'names the first row without a path',
                {2: row, 4: ['', *row[1:]], 5: ['b']},
                (
                    'line 4 of the crc32 file holds no path; remove the '
                    'line, or give it a path'
                ),
            ),
            ('is empty for a table in form', {2: row}, ''),
            ('is empty for a table without a row', {}, ''),
        ):
            with t.subTest(label):
                t.crc32_table.__dict__.pop('_fault', None)
                t.crc32_table._fields = fields

                ret = t.crc32_table._fault

                t.assertEqual(ret, expected)

        with t.subTest('gives the fault of a double path last'):
            t.crc32_table.__dict__.pop('_fault', None)
            t.crc32_table._fields = {2: row, 3: row}
            t.crc32_table._double_path_fault = 'double path'

            ret = t.crc32_table._fault

            t.assertEqual(ret, 'double path')

    @patch(f'{SRC}.double_path_fault', autospec=True)
    def test__double_path_fault(t, double_path_fault: Mock) -> None:
        t.crc32_table._paths_by_line = {2: 'a', 4: 'b'}

        ret = t.crc32_table._double_path_fault

        t.assertEqual(ret, double_path_fault.return_value)
        double_path_fault.assert_called_once_with('crc32', {2: 'a', 4: 'b'})

    def test__paths_by_line(t) -> None:
        t.crc32_table._fields = {2: ['a', '1'], 4: ['b', '1']}

        ret = t.crc32_table._paths_by_line

        t.assertEqual(ret, {2: 'a', 4: 'b'})

    @patch(f'{SRC}.header_fault', autospec=True)
    def test__header_fault(t, header_fault: Mock) -> None:
        t.crc32_table._lines = ['a']

        ret = t.crc32_table._header_fault

        t.assertEqual(ret, header_fault.return_value)
        header_fault.assert_called_once_with(
            'crc32', ['a'], ('path', 'size', 'expected', 'actual', 'result')
        )

    def test__columns_fault(t) -> None:
        with t.subTest('is empty for the columns in their order'):
            t.crc32_table._lines = ['path\tsize\texpected\tactual\tresult']

            ret = t.crc32_table._columns_fault

            t.assertEqual(ret, '')

        for label, line, expected in (
            ('names a row', 'a.mkv\t1\t0\t1\tmismatch',
             "'a.mkv\\t1\\t0\\t1\\tmismatch'"),
            ('names another order', 'path\tsize\tactual\texpected\tresult',
             "'path\\tsize\\tactual\\texpected\\tresult'"),
            ('names a carriage return',
             'path\tsize\texpected\tactual\tresult\r',
             "'path\\tsize\\texpected\\tactual\\tresult\\r'"),
            ('quotes a quote sign and a backslash', "a'b\\t",
             "'a\\'b\\\\t'"),
            ('keeps a line of 40 characters', 'a' * 40, f"'{'a' * 40}'"),
            ('cuts a longer line before the escape', 'a' * 39 + '\tb',
             f"'{'a' * 39}\\t'..."),
        ):  # fmt: skip
            with t.subTest(label):
                t.crc32_table.__dict__.pop('_columns_fault', None)
                t.crc32_table._lines = [line, 'b.mkv\t1\t0\t0\tok']

                ret = t.crc32_table._columns_fault

                t.assertEqual(
                    ret,
                    'line 1 of the crc32 file is not the header line: '
                    f'{expected}; correct it, or add the header line above '
                    'it, with a tab between 2 columns: path, size, '
                    'expected, actual, result',
                )

    @patch(f'{SRC}.row_fields', autospec=True)
    def test__fields(t, row_fields: Mock) -> None:
        t.crc32_table._lines = ['a', 'b']

        ret = t.crc32_table._fields

        t.assertEqual(ret, row_fields.return_value)
        row_fields.assert_called_once_with(['a', 'b'])

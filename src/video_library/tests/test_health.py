from pathlib import Path
from unittest import TestCase

from video_library.health import Crc32Table, DamageRecord


class DamageRecordTests(TestCase):
    """Unit tests for video_library.health.DamageRecord."""

    def setUp(t) -> None:
        t.damage_record = DamageRecord(
            [
                'cut.mkv\t10\tpath\t/x/cut.mkv [compare.txt:7 TRUNCATED]',
                'short.mkv\t10\tpath\t/x/short.mkv [notes:1 short copy, 62 %]',
                'odd.mkv\t10\tpath\t/x/odd.mkv [notes:2 full size, suspect]',
                'other.mkv\t10\tpath\t/x/other.mkv [notes:3]',
            ]
        )

    def test_reasons(t) -> None:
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
        with t.subTest('returns the result of each path'):
            ret = t.crc32_table.results
            t.assertEqual(ret, {'good.mkv': 'ok', 'bad.mkv': 'mismatch'})

        suffix = '; path odd.mkv in crc32.tsv; a result is mismatch or ok'
        for result, expected in (
            ('ok\r', "bad CRC32 result: 'ok\\r'" + suffix),
            ('OK', "bad CRC32 result: 'OK'" + suffix),
            ('', "bad CRC32 result: ''" + suffix),
        ):
            with t.subTest('raises ValueError on a bad result', result=result):
                t.crc32_table._lines = [
                    'path\tsize\texpected\tactual\tresult',
                    'good.mkv\t10\t0000ABCD\t0000ABCD\tok',
                    f'odd.mkv\t10\t0000ABCD\t0000ABCD\t{result}',
                ]
                t.crc32_table.__dict__.pop('results', None)

                with t.assertRaises(ValueError) as caught:
                    t.crc32_table.results

                t.assertEqual(str(caught.exception), expected)

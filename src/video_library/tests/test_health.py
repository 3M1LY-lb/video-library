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
            ]
        )

    def test_results(t) -> None:
        ret = t.crc32_table.results
        t.assertEqual(ret, {'good.mkv': 'ok', 'bad.mkv': 'mismatch'})

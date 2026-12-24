from unittest import TestCase
from unittest.mock import Mock, patch

from video_library import held_title

SRC = 'video_library.held_title'


class HeldIdTests(TestCase):
    """Unit tests for video_library.held_title.held_id."""

    def setUp(t) -> None:
        t.cache = Mock(spec=held_title.Cache)
        t.entries = t.enterContext(
            patch(f'{SRC}.held_entries', autospec=True, return_value=[])
        )

    def test_found(t) -> None:
        t.cache.find.return_value = 1001

        ret = held_title.held_id(t.cache, 'tv', 's1', 2001)

        t.assertEqual(ret, 1001)
        t.cache.find.assert_called_once_with('tv', 's1', 2001)
        t.entries.assert_not_called()

    def test_entry(t) -> None:
        t.cache.find.side_effect = held_title.Miss('miss: tv s1')
        t.entries.return_value = [Mock(spec=held_title.Entry, id=1002)]

        ret = held_title.held_id(t.cache, 'tv', 's1', 2001)

        t.assertEqual(ret, 1002)
        t.entries.assert_called_once_with(t.cache, 'tv', 's1', 2001)

    def test_miss(t) -> None:
        entry = Mock(spec=held_title.Entry, id=1002)
        none = held_title.Miss('miss: tv s1')
        shows = held_title.Miss('candidate 1', 'candidate 2')
        old = held_title.Expired('miss: tv s1 expired')
        for label, stop, entries in (
            ('no entry', none, []),
            ('2 entries of the year', shows, [entry]),
            ('an expired entry', old, [entry]),
        ):
            with t.subTest(label):
                t.cache.find.side_effect = stop
                t.entries.return_value = entries

                with t.assertRaises(held_title.Miss) as caught:
                    held_title.held_id(t.cache, 'tv', 's1', 2001)

                t.assertIs(caught.exception, stop)

        with t.subTest('2 entries that fit'):
            t.cache.find.side_effect = none
            t.entries.return_value = [
                Mock(spec=held_title.Entry, candidate='candidate 3'),
                Mock(spec=held_title.Entry, candidate='candidate 4'),
            ]

            with t.assertRaises(held_title.Miss) as caught:
                held_title.held_id(t.cache, 'tv', 's1', 2001)

            t.assertEqual(
                caught.exception.lines, ['candidate 3', 'candidate 4']
            )


class HeldByYearTests(TestCase):
    """Unit tests for video_library.held_title.held_by_year."""

    @patch(f'{SRC}.held_entries', autospec=True)
    def test_entries(t, held_entries: Mock) -> None:
        cache = Mock(spec=held_title.Cache)
        entry = Mock(spec=held_title.Entry, id=1001)
        for label, ids, expected in (
            ('no entry fits', [], False),
            ('another entry fits', [1002], False),
            ('only the entry fits', [1001], True),
            ('2 entries fit', [1001, 1002], None),
        ):
            with t.subTest(label):
                held_entries.return_value = [
                    Mock(spec=held_title.Entry, id=ident) for ident in ids
                ]

                ret = held_title.held_by_year(cache, 'tv', 's1', 2001, entry)

                t.assertIs(ret, expected)

        held_entries.assert_called_with(cache, 'tv', 's1', 2001)


class HeldEntriesTests(TestCase):
    """Unit tests for video_library.held_title.held_entries."""

    def test_year(t) -> None:
        cache = Mock(spec=held_title.Cache)
        plain = Mock(spec=held_title.Entry, names={'s1'}, year=None)
        dated = Mock(spec=held_title.Entry, names={'s1'}, year=2001)
        other = Mock(spec=held_title.Entry, names={'s1'}, year=2011)
        for label, named, year, expected in (
            ('an entry of the year', [plain, dated, other], 2001, [dated]),
            ('an entry without a year', [plain, other], 2001, [plain]),
            ('a folder without a year', [plain, dated], None, [plain, dated]),
            ('only another year', [other], 2001, []),
        ):
            with t.subTest(label):
                cache.named.return_value = named

                ret = held_title.held_entries(cache, 'tv', 'S1', year)

                t.assertEqual(ret, expected)
                cache.named.assert_called_with('tv', 'S1')

    def test_joined(t) -> None:
        cache = Mock(spec=held_title.Cache)
        own = Mock(spec=held_title.Entry, names={'wordword'}, year=2011)
        joins = Mock(spec=held_title.Entry, names={'word.word'}, year=2001)
        plain = Mock(spec=held_title.Entry, names={'word.word'}, year=None)
        other = Mock(spec=held_title.Entry, names={'wor.dword'}, year=None)
        for label, named, year, expected in (
            ('the name of 1 title', [joins, plain, own], 2001, [joins]),
            ('the name and the words', [plain, own], 2011, [plain, own]),
            ('a year of 1 of 2 titles', [joins, other], 2001, [joins, other]),
        ):
            with t.subTest(label):
                cache.named.return_value = named

                ret = held_title.held_entries(cache, 'tv', 'Wordword', year)

                t.assertEqual(ret, expected)

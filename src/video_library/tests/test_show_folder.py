from unittest import TestCase
from unittest.mock import Mock, PropertyMock, call, patch

from video_library import show_folder

SRC = 'video_library.show_folder'


class ShowFolderTests(TestCase):
    """Unit tests for video_library.show_folder.ShowFolder."""

    def setUp(t) -> None:
        t.cache = Mock(spec=show_folder.Cache)
        t.show_folder = show_folder.ShowFolder('S1 (1999)', t.cache)

    @patch(f'{SRC}._only_id', autospec=True)
    def test_id(t, only_id: Mock) -> None:
        t.show_folder._ids = {'s1': 1001}

        ret = t.show_folder.id

        t.assertIs(ret, only_id.return_value)
        only_id.assert_called_once_with(t.cache, {'s1': 1001})

    @patch(f'{SRC}._show_ids', autospec=True)
    def test__ids(t, show_ids: Mock) -> None:
        ret = t.show_folder._ids

        t.assertIs(ret, show_ids.return_value)
        show_ids.assert_called_once_with(t.cache, [('s1', 1999)])

    def test_year(t) -> None:
        ret = t.show_folder.year
        t.assertEqual(ret, 1999)

    @patch(f'{SRC}.ShowFolder._same_year', autospec=True)
    @patch(f'{SRC}.ShowFolder.id', new_callable=PropertyMock)
    @patch(f'{SRC}.ShowFolder.year', new_callable=PropertyMock)
    def test_holds(
        t, folder_year: PropertyMock, ident: PropertyMock, same_year: Mock
    ) -> None:
        entry = Mock(spec=show_folder.Entry, id=1001, year=None)
        miss = show_folder.Miss('miss: tv s1')
        shows = show_folder.Miss('candidate 1', 'candidate 2')
        clash = ValueError('pin tv:s1 holds id 1002 of year 2011')
        for label, found, year, same, arrival_year, expected in (
            ('the id of another show', [1002], 2001, True, 2001, False),
            ('the id of the show', [1001], 2001, True, 2001, True),
            ('the id and another year', [1001], 2001, False, 2011, False),
            ('the id and a year word', [1001], 2001, None, 2011, None),
            ('the id after a pin', [1001], 2001, None, 2001, True),
            ('a show without a year', [1001], 2001, None, None, True),
            ('the id by the whole name', [1001], None, None, 2011, True),
            ('no id and the year of the show', miss, 0, True, 2001, True),
            ('no id and another year', miss, 0, False, 2011, False),
            ('no id and a year not clear', miss, 0, None, 2001, None),
            ('2 shows of the year of the show', shows, 0, True, 2001, None),
            ('2 shows of another year', shows, 0, False, 2011, False),
            ('a pin of another year', clash, 0, True, 2001, True),
        ):
            with t.subTest(label):
                same_year.reset_mock()
                folder_year.return_value = year
                ident.side_effect = found
                same_year.return_value = same

                ret = t.show_folder.holds(entry, arrival_year)

                t.assertIs(ret, expected)
                same_year.assert_called_once_with(
                    t.show_folder, entry, arrival_year
                )

        with t.subTest('the id of a show with a year in the cache'):
            entry.year = 2011
            folder_year.return_value = 2001
            ident.side_effect = [1001]
            same_year.return_value = False

            ret = t.show_folder.holds(entry, None)

            t.assertIs(ret, True)

    @patch(f'{SRC}.ShowFolder._folder_name', new_callable=PropertyMock)
    def test__same_year(t, folder_name: PropertyMock) -> None:
        entry = Mock(spec=show_folder.Entry, names={'title'})
        for label, words, year, show_year, expected in (
            ('the year of the show', 'title', 2001, 2001, True),
            ('another year', 'title', 2011, 2001, False),
            ('a folder without a year', 'title', None, 2001, None),
            ('a show without a year', 'title', 2001, None, None),
            ('a name that is no title', 'pin', 1999, 2001, None),
        ):
            with t.subTest(label):
                folder_name.return_value = Mock(
                    spec=['words', 'year'], words=words, year=year
                )

                ret = t.show_folder._same_year(entry, show_year)

                t.assertIs(ret, expected)

    @patch(f'{SRC}.ShowTitle', autospec=True)
    def test_library_name(t, show_title: Mock) -> None:
        entry = Mock(spec=show_folder.Entry, title='S 1', year=2001)

        ret = t.show_folder.library_name(entry, ['s2'])

        t.assertEqual(ret, show_title.return_value.name)
        show_title.assert_called_once_with('S 1', 2001, 1999, ['s2'])

    def test_question(t) -> None:
        with t.subTest('names the pin of each of 2 readings'):
            t.show_folder._ids = {'s1': 1001, 's1 1999': 1002}

            ret = t.show_folder.question

            t.assertEqual(
                ret,
                'question: the year word of a folder does not tell its show: '
                'lookup pin --kind tv --name s1 --id 1001, or lookup pin '
                '--kind tv --name s1.1999 --id 1002',
            )

        with t.subTest('asks nothing of 1 reading'):
            t.show_folder._ids = {'s1': 1001}

            ret = t.show_folder.question

            t.assertEqual(ret, '')

        with t.subTest('asks nothing where the cache stops'):
            del t.show_folder._ids
            t.cache.is_pinned.side_effect = ValueError('bad pin file')

            ret = t.show_folder.question

            t.assertEqual(ret, '')


class ShowIdTests(TestCase):
    """Unit tests for video_library.show_folder.show_id."""

    @patch(f'{SRC}._only_id', autospec=True)
    @patch(f'{SRC}._show_ids', autospec=True)
    def test_id(t, show_ids: Mock, only_id: Mock) -> None:
        cache = Mock(spec=show_folder.Cache)

        ret = show_folder.show_id(cache, [('s1', 1999)])

        t.assertIs(ret, only_id.return_value)
        show_ids.assert_called_once_with(cache, [('s1', 1999)])
        only_id.assert_called_once_with(cache, show_ids.return_value)


class OnlyIdTests(TestCase):
    """Unit tests for video_library.show_folder._only_id."""

    def setUp(t) -> None:
        t.cache = Mock(spec=show_folder.Cache)

    def test_one(t) -> None:
        ret = show_folder._only_id(t.cache, {'s1': 1001})
        t.assertEqual(ret, 1001)

    def test_two(t) -> None:
        t.cache.entry.side_effect = [
            Mock(spec=['candidate'], candidate='candidate 1'),
            Mock(spec=['candidate'], candidate='candidate 2'),
        ]

        with t.assertRaises(show_folder.Miss) as caught:
            show_folder._only_id(t.cache, {'s1': 1001, 's1 1999': 1002})

        t.assertEqual(caught.exception.lines, ['candidate 1', 'candidate 2'])
        t.assertEqual(
            t.cache.entry.mock_calls, [call('tv', 1001), call('tv', 1002)]
        )


class ShowIdsTests(TestCase):
    """Unit tests for video_library.show_folder._show_ids."""

    def setUp(t) -> None:
        t.cache = Mock(spec=show_folder.Cache)
        t.cache.is_pinned.return_value = False

    def test_ids(t) -> None:
        none = show_folder.Absent('miss: tv s1')
        doubt = show_folder.Miss('miss: tv s1 1999')
        for label, found, expected in (
            ('the first reading', [1001, none], {'s1': 1001}),
            ('the first beside a doubt', [1001, doubt], {'s1': 1001}),
            ('the second reading', [none, 1002], {'s1 1999': 1002}),
            ('1 show of both readings', [1001, 1001], {'s1': 1001}),
            ('2 shows', [1001, 1002], {'s1': 1001, 's1 1999': 1002}),
        ):
            with t.subTest(label):
                t.cache.find.reset_mock()
                t.cache.find.side_effect = found

                ret = show_folder._show_ids(t.cache, [('s1', 1999)])

                t.assertEqual(ret, expected)
                t.assertEqual(
                    t.cache.find.mock_calls,
                    [call('tv', 's1', 1999), call('tv', 's1 1999', None)],
                )

    def test_stop(t) -> None:
        none = show_folder.Absent('miss: tv s1')
        other = show_folder.Absent('miss: tv s1 1999')
        doubt = show_folder.Miss('miss: tv s1')
        shows = show_folder.Miss('candidate 1', 'candidate 2')
        old = show_folder.Expired('miss: tv s1 expired')
        clash = ValueError('pin tv:s1 holds id 1001')
        for label, found, stop in (
            ('the miss of the first reading', [none, other], none),
            ('a doubt of the first reading', [doubt], doubt),
            ('2 shows of the first reading', [shows], shows),
            ('2 shows of the second reading', [1001, shows], shows),
            ('an expired show of the first reading', [old], old),
            ('an expired show of the second reading', [1001, old], old),
            ('a pin of another year', [clash], clash),
        ):
            with t.subTest(label):
                t.cache.find.side_effect = found

                with t.assertRaises(ValueError) as caught:
                    show_folder._show_ids(t.cache, [('s1', 1999)])

                t.assertIs(caught.exception, stop)


class ReadingsTests(TestCase):
    """Unit tests for video_library.show_folder._readings."""

    def test_readings(t) -> None:
        cache = Mock(spec=show_folder.Cache)
        words = ('s1', 1999)
        whole = ('s1 1999', None)
        for label, pinned, names, expected in (
            ('both readings', [], [words], [words, whole]),
            ('a pin of the words', ['s1'], [words], [words]),
            ('a pin of the name', ['s1', 's1 1999'], [words], [whole]),
            ('no year', [], [('s1', None)], [('s1', None)]),
            (
                'each name in turn',
                ['s1'],
                [('s1 s2', None), words],
                [('s1 s2', None), words],
            ),
        ):
            with t.subTest(label):
                cache.is_pinned.side_effect = lambda _, name, held=pinned: (
                    name in held
                )

                ret = list(show_folder._readings(cache, names))

                t.assertEqual(ret, expected)

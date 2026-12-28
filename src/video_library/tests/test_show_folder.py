from unittest import TestCase
from unittest.mock import ANY, Mock, PropertyMock, call, patch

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

    @patch(f'{SRC}.held_id', autospec=True)
    @patch(f'{SRC}._show_ids', autospec=True)
    def test__ids(t, show_ids: Mock, held_id: Mock) -> None:
        ret = t.show_folder._ids

        t.assertIs(ret, show_ids.return_value)
        show_ids.assert_called_once_with(t.cache, [('s1', 1999)], ANY)

        find = show_ids.call_args.args[2]
        ret = find('tv', 's1', 1999)

        t.assertIs(ret, held_id.return_value)
        held_id.assert_called_once_with(t.cache, 'tv', 's1', 1999)

    def test_year(t) -> None:
        ret = t.show_folder.year
        t.assertEqual(ret, 1999)

    @patch(f'{SRC}.held_by_year', autospec=True)
    @patch(f'{SRC}.ShowFolder._ids', new_callable=PropertyMock)
    def test_holds(t, ids: PropertyMock, held_by_year: Mock) -> None:
        own = Mock(spec=show_folder.Entry, id=1001)
        miss = show_folder.Miss('miss: tv s1')
        shows = show_folder.Miss('candidate 1', 'candidate 2')
        clash = show_folder.OtherYear('pin tv:s1 holds id 1002 of year 2011')
        for label, found, title, year, expected in (
            ('the id of another show', [{'s1': 1002}], 's1', None, False),
            ('the id of the show', [{'s1': 1001}], 's1', 2011, True),
            ('no id and the year of the show', miss, 's1', 1999, True),
            ('no id and another year', miss, 's1', 2011, False),
            ('no id and no year', miss, 's1', None, None),
            ('no id and another title', miss, 's2', 1999, None),
            ('2 shows of the year of the show', shows, 's1', 1999, None),
            ('2 shows of another year', shows, 's1', 2011, False),
            ('a pin of another year and title', clash, 's2', None, None),
        ):
            with t.subTest(label):
                own.joined_names = {title}
                own.year = year
                ids.side_effect = found

                ret = t.show_folder.holds(own)

                t.assertIs(ret, expected)

        held_by_year.assert_not_called()

        with t.subTest('a pin of another year'):
            own.joined_names = {'s1'}

            ret = t.show_folder.holds(own)

            t.assertIs(ret, held_by_year.return_value)
            held_by_year.assert_called_once_with(
                t.cache, 'tv', 's1', 1999, own
            )

        with t.subTest('raises the stop of a bad pin file'):
            bad = ValueError('bad pin file')
            ids.side_effect = bad

            with t.assertRaises(ValueError) as caught:
                t.show_folder.holds(own)

            t.assertIs(caught.exception, bad)

    @patch(f'{SRC}.ShowFolder.id', new_callable=PropertyMock)
    def test_differs_by_article(t, found: PropertyMock) -> None:
        entry = Mock(spec=show_folder.Entry, names={'s1'}, year=1999)
        t.show_folder._folder_name = Mock(spec=show_folder.FolderName)
        differs = t.show_folder._folder_name.differs_by_article
        miss = show_folder.Miss('miss: tv s1')
        clash = show_folder.OtherYear('pin of another year')
        for label, near, ident, expected in (
            ('asks about a name of no entry', True, miss, True),
            ('asks at a pin of another year', True, clash, True),
            ('knows the show of the folder', True, [1002], False),
            ('tells another title', False, miss, False),
        ):
            with t.subTest(label):
                differs.return_value = near
                found.side_effect = ident

                ret = t.show_folder.differs_by_article(entry)

                t.assertIs(ret, expected)

        differs.assert_called_with({'s1'}, 1999)

    @patch(f'{SRC}.ShowFolder.id', new_callable=PropertyMock)
    def test_has_unknown_year(t, found: PropertyMock) -> None:
        entry = Mock(spec=show_folder.Entry, joined_names={'s1'})
        miss = show_folder.Miss('miss: tv s1')
        clash = show_folder.OtherYear('pin of another year')
        for label, year, ident, expected in (
            ('a year that no entry fits', 2011, miss, True),
            ('a year at a pin of another year', 2011, clash, True),
            ('a folder of a known show', 2011, [1002], False),
            ('the year of the show', 1999, miss, False),
            ('a show without a year', None, miss, False),
        ):
            with t.subTest(label):
                entry.year = year
                found.side_effect = ident

                ret = t.show_folder.has_unknown_year(entry)

                t.assertIs(ret, expected)

    @patch(f'{SRC}.ShowTitle', autospec=True)
    def test_library_name(t, show_title: Mock) -> None:
        entry = Mock(spec=show_folder.Entry, title='S 1', year=2001)

        ret = t.show_folder.library_name(entry, ['s2'])

        t.assertEqual(ret, show_title.return_value.name)
        show_title.assert_called_once_with('S 1', 2001, 1999, ['s2'])

    @patch(f'{SRC}.ShowTitle', autospec=True)
    def test__show_title(t, show_title: Mock) -> None:
        entry = Mock(spec=show_folder.Entry, title='S 1', year=2001)

        ret = t.show_folder._show_title(entry, ['s2'])

        t.assertIs(ret, show_title.return_value)
        show_title.assert_called_once_with('S 1', 2001, 1999, ['s2'])

    @patch(f'{SRC}.ShowFolder._hand_fault', autospec=True)
    @patch(f'{SRC}.ShowFolder._show_title', autospec=True)
    def test_hand_name(t, show_title: Mock, hand_fault: Mock) -> None:
        entry = Mock(spec=show_folder.Entry)
        title = Mock(spec=show_folder.ShowTitle)
        show_title.return_value = title
        t.show_folder._name = 'hand'
        for label, unfit, library, fault, expected in (
            ('keeps the name', True, 'library', '', 'hand'),
            ('a library name that fits', False, 'library', '', ''),
            ('the library name', True, 'hand', '', ''),
            ('a name with a fault', True, 'library', 'fault', ''),
        ):
            with t.subTest(label):
                title.is_unfit = unfit
                title.name = library
                hand_fault.return_value = fault

                ret = t.show_folder.hand_name(entry, ['s2'], ['v'])

                t.assertEqual(ret, expected)

        show_title.assert_called_with(t.show_folder, entry, ['s2'])
        hand_fault.assert_called_with(t.show_folder, entry, ['s2'], ['v'])

    @patch(f'{SRC}.ShowFolder._is_name_of_other', autospec=True)
    def test__hand_fault(t, is_name_of_other: Mock) -> None:
        entry = Mock(spec=show_folder.Entry, year=2001)
        own = 'shows/hand/s01/Hand S01E01.mkv'
        other = 'shows/hand/s01/other.s01e02.mkv'
        near = 'shows/hand/s01/handy.s01e02.mkv'
        far = 'shows/hand/s01/hand.far.s01e02.mkv'
        no_file = 'no episode file name starts with it and an episode code'
        for label, name, misread, is_other, videos, expected in (
            ('a name by hand', 'hand', '', False, [own], ''),
            (
                'a file of another name too',
                'hand',
                '',
                False,
                [other, own],
                '',
            ),
            (
                'a name with a sign',
                'Hand (2001)',
                '',
                False,
                [own],
                'it is not dotted words of a-z and 0-9',
            ),
            (
                'a name that Kodi cuts',
                'hand',
                'title',
                False,
                [own],
                'Kodi does not read it whole',
            ),
            (
                'the word sample',
                'hand.sample',
                '',
                False,
                [own],
                'check refuses the word sample in it',
            ),
            (
                'the name of another show',
                'hand',
                '',
                True,
                [own],
                'it is the library name of another show',
            ),
            (
                'no file of the name',
                'hand',
                '',
                False,
                [other, near, far],
                no_file,
            ),
            ('no file', 'hand', '', False, [], no_file),
        ):
            with t.subTest(label):
                t.show_folder._name = name
                t.show_folder._folder_name = Mock(
                    spec=['misread_title', 'year'],
                    misread_title=misread,
                    year=None,
                )
                is_name_of_other.return_value = is_other

                ret = t.show_folder._hand_fault(entry, ['s2'], videos)

                t.assertEqual(ret, expected)

        is_name_of_other.assert_called_with(t.show_folder, entry, ['s2'])

        for label, word, year, expected in (
            ('the year of the show', 2001, 2001, ''),
            (
                'another year',
                2049,
                2001,
                'its year word is not the year of the show',
            ),
            ('no year in the cache', 2049, None, ''),
        ):
            with t.subTest(label):
                is_name_of_other.return_value = False
                t.show_folder._name = 'hand'
                t.show_folder._folder_name = Mock(
                    spec=['misread_title', 'year'],
                    misread_title='',
                    year=word,
                )
                entry.year = year

                ret = t.show_folder._hand_fault(entry, ['s2'], [own])

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.ShowFolder._named_shows', new_callable=PropertyMock)
    @patch(f'{SRC}.ShowFolder.library_name', autospec=True)
    def test__is_name_of_other(
        t, library_name: Mock, _named_shows: PropertyMock
    ) -> None:
        entry = Mock(spec=show_folder.Entry, id=1001)
        other = Mock(spec=show_folder.Entry, id=1002)
        own = 's1.1999'
        for label, shows, name, name_beside, expected in (
            ('the name of another show', [entry, other], own, 's1', True),
            ('its name beside the folder', [other], 's1', own, True),
            ('another library name', [other], 's1', 's1.2011', False),
            ('only the show itself', [entry], own, own, False),
            ('no show', [], own, own, False),
        ):
            with t.subTest(label):
                library_name.reset_mock()
                library_name.side_effect = [name, name_beside]
                _named_shows.return_value = shows

                ret = t.show_folder._is_name_of_other(entry, ['s2'])

                t.assertIs(ret, expected)
                if other in shows:
                    t.assertEqual(
                        library_name.mock_calls,
                        [
                            call(t.show_folder, other, ['s2']),
                            call(t.show_folder, other, ['s2', 'S1 (1999)']),
                        ],
                    )

    def test__named_shows(t) -> None:
        t.cache.named.side_effect = [['words'], ['whole']]

        ret = t.show_folder._named_shows

        t.assertEqual(ret, ['words', 'whole'])
        t.assertEqual(
            t.cache.named.mock_calls,
            [call('tv', 's1'), call('tv', 'S1 (1999)')],
        )

    @patch(f'{SRC}.ShowFolder._held_words', autospec=True)
    @patch(f'{SRC}.ShowFolder.hand_name', autospec=True)
    @patch(f'{SRC}.ShowFolder._show_title', autospec=True)
    def test_name_question(
        t, show_title: Mock, hand_name: Mock, held_words: Mock
    ) -> None:
        entry = Mock(spec=show_folder.Entry, id=1001)
        title = Mock(spec=show_folder.ShowTitle)
        show_title.return_value = title
        for label, unfit, hand, expected in (
            ('a library name that fits', False, '', []),
            ('a name by hand', True, 'hand', []),
            ('no name by hand', True, '', title.question.return_value),
        ):
            with t.subTest(label):
                title.is_unfit = unfit
                hand_name.return_value = hand

                ret = t.show_folder.name_question(entry, ['s2'], ['v'])

                t.assertEqual(ret, expected)

        show_title.assert_called_with(t.show_folder, entry, ['s2'])
        hand_name.assert_called_with(t.show_folder, entry, ['s2'], ['v'])
        held_words.assert_called_once_with(t.show_folder, entry, ['s2'], ['v'])
        title.question.assert_called_once_with(
            1001, 'shows/S1 (1999)', held_words.return_value
        )

    @patch(
        f'{SRC}.ShowFolder._hand_fault', autospec=True, return_value='fault'
    )
    @patch(f'{SRC}.ShowFolder.library_name', autospec=True)
    def test__held_words(t, library_name: Mock, hand_fault: Mock) -> None:
        entry = Mock(spec=show_folder.Entry)
        words = '; tidy does not keep the folder name, because fault'
        for label, name, expected in (
            ('the library name', 's1.1999', ''),
            ('the library name with the year word', 's1', ''),
            ('another name', 's2', words),
        ):
            with t.subTest(label):
                library_name.return_value = name

                ret = t.show_folder._held_words(entry, ['s3'], ['v'])

                t.assertEqual(ret, expected)

        library_name.assert_called_with(t.show_folder, entry, ['s3'])
        hand_fault.assert_called_once_with(t.show_folder, entry, ['s3'], ['v'])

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


class HandNoteTests(TestCase):
    """Unit tests for video_library.show_folder.hand_note."""

    def test_note(t) -> None:
        ret = show_folder.hand_note('show.y', "Show's\t\\X")

        t.assertEqual(
            ret,
            'note: the show keeps the name show.y by hand, because the show '
            'cannot take the library name of the database title '
            "'Show\\'s\\t\\\\X'",
        )


class ShowIdTests(TestCase):
    """Unit tests for video_library.show_folder.show_id."""

    @patch(f'{SRC}._only_id', autospec=True)
    @patch(f'{SRC}._show_ids', autospec=True)
    def test_id(t, show_ids: Mock, only_id: Mock) -> None:
        cache = Mock(spec=show_folder.Cache)

        ret = show_folder.show_id(cache, [('s1', 1999)])

        t.assertIs(ret, only_id.return_value)
        show_ids.assert_called_once_with(cache, [('s1', 1999)], cache.find)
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

                ret = show_folder._show_ids(
                    t.cache, [('s1', 1999)], t.cache.find
                )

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
                    show_folder._show_ids(
                        t.cache, [('s1', 1999)], t.cache.find
                    )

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
            ('a year without words', [], [('', 1999)], [('', 1999)]),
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

from unittest import TestCase
from unittest.mock import Mock, PropertyMock, patch

from video_library import show_title

SRC = 'video_library.show_title'


class ShowTitleTests(TestCase):
    """Unit tests for video_library.show_title.ShowTitle."""

    def setUp(t) -> None:
        t.show_title = show_title.ShowTitle('Show X', 2001, 2003, ['other'])

    @patch(f'{SRC}.ShowTitle._has_namesake', new_callable=PropertyMock)
    @patch(f'{SRC}.ShowTitle._ends_in_year', new_callable=PropertyMock)
    @patch(f'{SRC}.ShowTitle._folder_year', new_callable=PropertyMock)
    @patch(f'{SRC}.ShowTitle._words', new_callable=PropertyMock)
    def test_name(
        t,
        _words: PropertyMock,
        _folder_year: PropertyMock,
        _ends_in_year: PropertyMock,
        _has_namesake: PropertyMock,
    ) -> None:
        for label, words, year, ends, namesake, name in (
            ('adds the year for a namesake', 'x', 2001, False, True, 'x.2001'),
            ('adds it after a year word', 'x', 2001, True, False, 'x.2001'),
            ('is the slug without a namesake', 'x', 2001, False, False, 'x'),
            ('is the slug without a year', 'x', None, True, True, 'x'),
            ('is empty for an empty slug', '', 2001, False, True, ''),
        ):  # fmt: skip
            with t.subTest(label):
                _words.return_value = words
                _folder_year.return_value = year
                _ends_in_year.return_value = ends
                _has_namesake.return_value = namesake

                ret = t.show_title.name

                t.assertEqual(ret, name)

    @patch(f'{SRC}.slug', autospec=True, return_value='show.x')
    def test__words(t, slug: Mock) -> None:
        ret = t.show_title._words

        t.assertEqual(ret, 'show.x')
        slug.assert_called_once_with('Show X')

    @patch(f'{SRC}.ShowTitle._ends_in_year', new_callable=PropertyMock)
    def test__folder_year(t, _ends_in_year: PropertyMock) -> None:
        for label, ends, year, name_year, expected in (
            ('takes the year of the cache entry', False, 2001, 2003, 2001),
            ('takes the year of the name', False, None, 2003, 2003),
            ('gives None without a year', False, None, None, None),
            ('takes it for a title with a year word', True, 2001, 2003, 2001),
            ('leaves such a title without it', True, None, 2003, None),
        ):
            with t.subTest(label):
                _ends_in_year.return_value = ends
                t.show_title._year = year
                t.show_title._name_year = name_year

                ret = t.show_title._folder_year

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.FolderName', autospec=True)
    @patch(
        f'{SRC}.ShowTitle._words', new_callable=PropertyMock, return_value='x'
    )
    def test__ends_in_year(t, _words: PropertyMock, folder_name: Mock) -> None:
        for label, year, expected in (
            ('a last word that reads as the year', 1999, True),
            ('no year word', None, False),
        ):
            with t.subTest(label):
                folder_name.reset_mock()
                folder_name.return_value.year = year

                ret = t.show_title._ends_in_year

                t.assertIs(ret, expected)
                folder_name.assert_called_once_with('x')

    @patch(
        f'{SRC}.FolderName',
        autospec=True,
        side_effect=lambda name: Mock(
            spec=['words'], words=name.partition('-')[0]
        ),
    )
    @patch(
        f'{SRC}.ShowTitle._words', new_callable=PropertyMock, return_value='x'
    )
    def test__has_namesake(t, _words: PropertyMock, folder_name: Mock) -> None:
        for label, others, expected in (
            ('finds the name without its year', ['y', 'x-dated'], True),
            ('finds no other name', ['y'], False),
            ('finds none in an empty library', [], False),
        ):
            with t.subTest(label):
                t.show_title._others = others

                ret = t.show_title._has_namesake

                t.assertIs(ret, expected)

    @patch(f'{SRC}.ShowTitle._cause', new_callable=PropertyMock)
    def test_is_unfit(t, _cause: PropertyMock) -> None:
        for cause, expected in (('cause', True), ('', False)):
            with t.subTest(cause):
                _cause.return_value = cause

                ret = t.show_title.is_unfit

                t.assertIs(ret, expected)

    @patch(f'{SRC}.ShowTitle._lacks_year', new_callable=PropertyMock)
    @patch(f'{SRC}.ShowTitle.name', new_callable=PropertyMock)
    @patch(f'{SRC}.FolderName', autospec=True)
    def test__cause(
        t, folder_name: Mock, name: PropertyMock, _lacks_year: PropertyMock
    ) -> None:
        misread = 'Kodi does not read the library name of the show whole'
        for label, folder, title, lacks_year, expected in (
            ('a name that Kodi cuts', 'x', 's1', False, misread),
            ('a cut name without a year', 'x', 's1', True, misread),
            (
                'the word sample',
                'x.sample',
                '',
                True,
                'check refuses the word sample in the library name of the show',
            ),
            (
                'no year of the show',
                'x',
                '',
                True,
                (
                    'the cache holds no year of the show, and Kodi takes the '
                    'last word of its library name for the year'
                ),
            ),
            ('a name that fits', 'x', '', False, ''),
        ):
            with t.subTest(label):
                name.return_value = folder
                folder_name.return_value.misread_title = title
                _lacks_year.return_value = lacks_year

                ret = t.show_title._cause

                t.assertEqual(ret, expected)
                folder_name.assert_called_with(folder)

    @patch(f'{SRC}.ShowTitle._ends_in_year', new_callable=PropertyMock)
    def test__lacks_year(t, _ends_in_year: PropertyMock) -> None:
        for label, ends, year, expected in (
            ('a year word at the end', True, None, True),
            ('a year in the cache', True, 2001, False),
            ('no year word', False, None, False),
        ):
            with t.subTest(label):
                _ends_in_year.return_value = ends
                t.show_title._year = year

                ret = t.show_title._lacks_year

                t.assertIs(ret, expected)

    @patch(f'{SRC}.ShowTitle._reading', new_callable=PropertyMock)
    @patch(f'{SRC}.ShowTitle._ways', autospec=True, return_value='ways')
    @patch(f'{SRC}.ShowTitle._cause', new_callable=PropertyMock)
    @patch(f'{SRC}.ShowTitle.name', new_callable=PropertyMock)
    def test_question(
        t,
        name: PropertyMock,
        _cause: PropertyMock,
        ways: Mock,
        _reading: PropertyMock,
    ) -> None:
        name.return_value = 'x'
        _cause.return_value = 'cause'
        _reading.return_value = {'reads': 's1', 'year': None}
        fields = ['title=Show X', 'name=x', 'reads=s1']
        with t.subTest('asks about an arrival'):
            ret = t.show_title.question(7)

            t.assertEqual(ret, ['question: cause: ways', *fields])
            ways.assert_called_once_with(t.show_title, 7)

        with t.subTest('asks about a folder'):
            ret = t.show_title.question(7, 'shows/x', '; held')

            t.assertEqual(
                ret, ['question: cause; held: ways', 'path=shows/x', *fields]
            )

        with t.subTest('asks nothing of a name that fits'):
            _cause.return_value = ''

            ret = t.show_title.question(7)

            t.assertEqual(ret, [])

    @patch(f'{SRC}.ShowTitle._cause', new_callable=PropertyMock)
    def test__ways(t, _cause: PropertyMock) -> None:
        hand = (
            'write the rule of the show by hand, with another show name that '
            'Kodi reads whole and without the word sample, so that the folder '
            'and its episode files take that name, then pin that name with '
            "'lookup pin --kind tv --name <show> --id 7'"
        )
        lookup = (
            'look up the show and hand over an answer that holds its year '
            "with 'lookup take', or "
        )
        for label, cause, expected in (
            ('a name that Kodi cuts', show_title._MISREAD, hand),
            ('a year first', show_title._NO_YEAR, f'{lookup}{hand}'),
        ):
            with t.subTest(label):
                _cause.return_value = cause

                ret = t.show_title._ways(7)

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.clean_title', autospec=True)
    @patch(f'{SRC}.ShowTitle.name', new_callable=PropertyMock)
    @patch(f'{SRC}.ShowTitle._cause', new_callable=PropertyMock)
    def test__reading(
        t, _cause: PropertyMock, name: PropertyMock, clean_title: Mock
    ) -> None:
        for label, cause, read, expected in (
            (
                'the title and the year',
                show_title._NO_YEAR,
                ('s', '2021'),
                {'reads': 's', 'year': '2021'},
            ),
            (
                'the title alone',
                show_title._MISREAD,
                ('s', ''),
                {'reads': 's', 'year': None},
            ),
            ('nothing for the word sample', show_title._SAMPLE, None, {}),
        ):
            with t.subTest(label):
                _cause.return_value = cause
                clean_title.return_value = read

                ret = t.show_title._reading

                t.assertEqual(ret, expected)

        clean_title.assert_called_with(name.return_value)


class ShowKeysTests(TestCase):
    """Unit tests for video_library.show_title.show_keys."""

    def test_show_keys(t) -> None:
        entry = Mock(spec=show_title.Entry, id=1001, regular_seasons=2)
        with t.subTest('returns the keys in their order'):
            ret = show_title.show_keys('show.x', entry)
            t.assertEqual(
                list(ret.items()),
                [('show', 'show.x'), ('regular_seasons', 2), ('tmdb', 1001)],
            )

        with t.subTest('keeps a count of 0'):
            entry.regular_seasons = 0
            ret = show_title.show_keys('show.x', entry)
            t.assertEqual(ret['regular_seasons'], 0)

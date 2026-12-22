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

    def test__folder_year(t) -> None:
        for label, year, name_year, expected in (
            ('takes the year of the cache entry', 2001, 2003, 2001),
            ('takes the year of the name', None, 2003, 2003),
            ('gives None without a year', None, None, None),
        ):
            with t.subTest(label):
                t.show_title._year = year
                t.show_title._name_year = name_year

                ret = t.show_title._folder_year

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.name_key', autospec=True)
    @patch(
        f'{SRC}.ShowTitle._words', new_callable=PropertyMock, return_value='x'
    )
    def test__ends_in_year(t, _words: PropertyMock, name_key: Mock) -> None:
        for label, key, expected in (
            ('a last word that reads as the year', ('show', 1999), True),
            ('no year word', ('show.x', None), False),
        ):
            with t.subTest(label):
                name_key.reset_mock()
                name_key.return_value = key

                ret = t.show_title._ends_in_year

                t.assertIs(ret, expected)
                name_key.assert_called_once_with('x')

    @patch(
        f'{SRC}.name_key',
        autospec=True,
        side_effect={'y': ('y', None), 'x-dated': ('x', 2011)}.get,
    )
    @patch(
        f'{SRC}.ShowTitle._words', new_callable=PropertyMock, return_value='x'
    )
    def test__has_namesake(t, _words: PropertyMock, name_key: Mock) -> None:
        for label, others, expected in (
            ('finds the name without its year', ['y', 'x-dated'], True),
            ('finds no other name', ['y'], False),
            ('finds none in an empty library', [], False),
        ):
            with t.subTest(label):
                t.show_title._others = others

                ret = t.show_title._has_namesake

                t.assertIs(ret, expected)

from unittest import TestCase
from unittest.mock import Mock, PropertyMock, patch

from video_library import film_title

SRC = 'video_library.film_title'


class FilmTitleTests(TestCase):
    """Unit tests for video_library.film_title.FilmTitle."""

    def setUp(t) -> None:
        t.film_title = film_title.FilmTitle('Film X', 2001, 2003)

    @patch(f'{SRC}.FilmTitle._folder_year', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTitle._words', new_callable=PropertyMock)
    def test_name(t, _words: PropertyMock, _folder_year: PropertyMock) -> None:
        for label, words, year, name in (
            ('adds the year after a dot', 'film.x', 2001, 'film.x.2001'),
            ('gives the slug alone without a year', 'film.x', None, 'film.x'),
            ('gives an empty name for an empty slug', '', 2001, ''),
        ):
            with t.subTest(label):
                _words.return_value = words
                _folder_year.return_value = year

                ret = t.film_title.name

                t.assertEqual(ret, name)

    @patch(f'{SRC}.slug', autospec=True, return_value='film.x')
    def test__words(t, slug: Mock) -> None:
        ret = t.film_title._words

        t.assertEqual(ret, 'film.x')
        slug.assert_called_once_with('Film X')

    def test__folder_year(t) -> None:
        with t.subTest('does not repeat the last word of the title'):
            titled = film_title.FilmTitle('Film 2003', None, 2003)

            ret = titled._folder_year

            t.assertIsNone(ret)

        for label, year, name_year, expected in (
            ('takes the year of the cache entry', 2001, 2003, 2001),
            ('takes the year of the name', None, 2003, 2003),
            ('gives None without a year', None, None, None),
        ):
            with t.subTest(label):
                t.film_title._year = year
                t.film_title._name_year = name_year

                ret = t.film_title._folder_year

                t.assertEqual(ret, expected)

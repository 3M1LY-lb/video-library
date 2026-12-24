from unittest import TestCase
from unittest.mock import Mock, PropertyMock, patch

from video_library import film_folder

SRC = 'video_library.film_folder'


class FilmFolderTests(TestCase):
    """Unit tests for video_library.film_folder.FilmFolder."""

    def setUp(t) -> None:
        t.cache = Mock(spec=film_folder.Cache)
        t.film_folder = film_folder.FilmFolder('F1 (2001)', t.cache)

    def test_title(t) -> None:
        t.film_folder._name_read = ('F1', '2001')
        ret = t.film_folder.title
        t.assertEqual(ret, 'F1')

    @patch(f'{SRC}.clean_title', autospec=True)
    def test__name_read(t, clean_title: Mock) -> None:
        ret = t.film_folder._name_read

        t.assertIs(ret, clean_title.return_value)
        clean_title.assert_called_once_with('F1 (2001)')

    def test_year(t) -> None:
        for label, text, year in (
            ('reads the year of the name', '2001', 2001),
            ('is None without a year', '', None),
        ):
            with t.subTest(label):
                t.film_folder._name_read = ('F1', text)

                ret = t.film_folder.year

                t.assertEqual(ret, year)

    def test_id(t) -> None:
        for label, text, found, lookups in (
            (
                'finds the film of the title and the year',
                '2001',
                [1001],
                [('movie', 'F1', 2001)],
            ),
            (
                'falls back to the title alone',
                '2001',
                [film_folder.Miss('miss: movie f1'), 1001],
                [('movie', 'F1', 2001), ('movie', 'F1', None)],
            ),
            (
                'finds the film of a name without a year',
                '',
                [1001],
                [('movie', 'F1', None)],
            ),
        ):
            with t.subTest(label):
                t.cache.reset_mock()
                t.cache.find.side_effect = found
                t.film_folder._name_read = ('F1', text)

                ret = t.film_folder.id

                t.assertEqual(ret, 1001)
                t.assertEqual(
                    [made.args for made in t.cache.find.call_args_list],
                    lookups,
                )

        with t.subTest('misses a name without a year'):
            t.cache.find.side_effect = film_folder.Miss('miss: movie f1')
            t.film_folder._name_read = ('F1', '')

            with t.assertRaises(film_folder.Miss):
                t.film_folder.id

    def test_holds(t) -> None:
        found = PropertyMock()
        t.enterContext(patch(f'{SRC}.FilmFolder.id', found))
        for label, ident, year, entry_year, holds in (
            ('finds the film of the year', 1001, 2001, 2001, True),
            (
                'finds the film of a name without a year',
                1001,
                None,
                2001,
                True,
            ),
            ('finds the film of an entry without a year', 1001, 1, None, True),
            ('tells a film of another year', 1001, 2002, 2001, False),
            ('tells another film', 1002, 2001, 2001, False),
        ):
            with t.subTest(label):
                entry = Mock(spec=film_folder.Entry, id=1001, year=entry_year)
                found.return_value = ident
                t.film_folder._name_read = ('F1', year)

                ret = t.film_folder.holds(entry)

                t.assertIs(ret, holds)

        found.side_effect = film_folder.Miss('miss')
        for label, names, year, holds in (
            ('does not know a title of the film', {'f1'}, 2001, None),
            ('tells a title of no entry', {'f2'}, 2001, False),
            ('tells such a title of another year', {'f1'}, 2002, False),
        ):
            with t.subTest(label):
                entry = Mock(spec=film_folder.Entry, names=names, year=2001)
                t.film_folder._name_read = ('F1', year)

                ret = t.film_folder.holds(entry)

                t.assertIs(ret, holds)

        t.film_folder._name_read = ('F1', 2001)
        found.side_effect = film_folder.OtherYear('pin')
        for label, names, entry_year, holds in (
            ('reads the year at a pin of another year', {'f1'}, 2001, True),
            ('does not know an entry without a year', {'f1'}, None, None),
            ('tells a pin of another title', {'f2'}, 2001, False),
        ):
            with t.subTest(label):
                entry = Mock(
                    spec=film_folder.Entry, names=names, year=entry_year
                )

                ret = t.film_folder.holds(entry)

                t.assertIs(ret, holds)

        with t.subTest('raises the stop of a bad pin file'):
            bad = ValueError('bad pin file')
            found.side_effect = bad

            with t.assertRaises(ValueError) as caught:
                t.film_folder.holds(entry)

            t.assertIs(caught.exception, bad)

    @patch(f'{SRC}.FilmTitle', autospec=True)
    def test_library_name(t, film_title: Mock) -> None:
        entry = Mock(spec=film_folder.Entry, title='F 1', year=2002)
        t.film_folder._name_read = ('F1', '2001')

        ret = t.film_folder.library_name(entry)

        t.assertEqual(ret, film_title.return_value.name)
        film_title.assert_called_once_with('F 1', 2002, 2001)


class FilmVideosTests(TestCase):
    """Unit tests for video_library.film_folder.film_videos."""

    def test_folder(t) -> None:
        paths = [
            'movies/x/b.mkv',
            'movies/x/cd1/a.mkv',
            'movies/x/a.srt',
            'movies/x/Sample/c.mkv',
            'movies/x/cd1/extras/d.mkv',
            'movies/x.y/e.mkv',
        ]

        ret = film_folder.film_videos('movies/x', paths)

        t.assertEqual(ret, ['movies/x/b.mkv', 'movies/x/cd1/a.mkv'])

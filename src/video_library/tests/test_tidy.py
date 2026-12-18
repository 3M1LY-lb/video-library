from os import O_NOFOLLOW
from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, Mock, PropertyMock, patch

from video_library import tidy

SRC = 'video_library.tidy'
QUESTION = (
    'question: the cache holds no single show for shows/x: look up the '
    "show 'x' and hand over the answer with 'lookup take', or pin 1 show "
    "with 'lookup pin'"
)


def listed(path: str, size: int) -> Mock:
    """Return a double of the listed file at `path`."""
    return Mock(spec=['path', 'size'], path=path, size=size)


def entry_of(title: str, year: int | None) -> Mock:
    """Return a double of the cache entry of the show `title` of `year`,
    with the id 1001 and 1 regular season."""
    return Mock(
        spec=['id', 'title', 'year', 'regular_seasons', 'episodes'],
        id=1001,
        title=title,
        year=year,
        regular_seasons=1,
        episodes={(1, 1): 'Pilot One'},
    )


class TidyTests(TestCase):
    """Unit tests for video_library.tidy.Tidy."""

    def setUp(t) -> None:
        t.batch = Mock(spec=['files', 'folders', 'root'])
        t.batch.folders = [
            '_removed/shows/x',
            'shows',
            'shows/x',
            'shows/x/s1',
            'shows/xy',
        ]
        t.batch.files = [
            listed('shows/x/s1/a.mkv', 3),
            listed('shows/xy/b.mkv', 4),
            listed('_removed/shows/x/c.srt', 5),
            listed('shows/x/d.srt', 6),
        ]
        t.cache = Mock(spec=['find', 'entry'])
        t.tidy = tidy.Tidy('shows/x', t.batch, t.cache)

    @patch(f'{SRC}.write_whole', autospec=True)
    @patch.object(tidy.Tidy, '_inside_root', autospec=True, return_value=False)
    @patch(
        f'{SRC}.Tidy._outputs',
        new_callable=PropertyMock,
        return_value={'listing.tsv': 'd\t0\tshows/x\n'},
    )
    def test_write(
        t, _outputs: PropertyMock, _inside_root: Mock, write_whole: Mock
    ) -> None:
        out = MagicMock(spec=Path)
        out.exists.return_value = False

        t.tidy.write(out)

        out.mkdir.assert_called_once_with(parents=True)
        out.__truediv__.assert_called_once_with('listing.tsv')
        write_whole.assert_called_once_with(
            out.__truediv__.return_value,
            b'd\t0\tshows/x\n',
            'listing.tsv',
            new=True,
            flags=O_NOFOLLOW,
        )

    def test__listing(t) -> None:
        with t.subTest('lists each entry of the folder and of its twin'):
            ret = t.tidy._listing

            t.assertEqual(
                ret,
                [
                    'd\t0\t_removed/shows/x',
                    'f\t5\t_removed/shows/x/c.srt',
                    'd\t0\tshows/x',
                    'f\t6\tshows/x/d.srt',
                    'd\t0\tshows/x/s1',
                    'f\t3\tshows/x/s1/a.mkv',
                ],
            )

        for label, folder, message in (
            (
                'stops below movies/',
                'movies/f1.2001',
                'tidy plans shows only: movies/f1.2001',
            ),
            (
                'stops on a folder outside shows/',
                'x/y',
                'tidy takes a folder shows/<name>: x/y',
            ),
            (
                'stops on a folder below a show folder',
                'shows/x/s1',
                'tidy takes a folder shows/<name>: shows/x/s1',
            ),
            (
                'stops on a folder without a saved file',
                'shows/y',
                'the save file holds no file below shows/y',
            ),
        ):
            with t.subTest(label):
                t.tidy = tidy.Tidy(folder, t.batch, t.cache)

                with t.assertRaises(ValueError) as caught:
                    t.tidy._listing

                t.assertEqual(str(caught.exception), message)

    @patch.object(
        tidy.Path, 'resolve', autospec=True, side_effect=lambda path: path
    )
    @patch(f'{SRC}.samefile', autospec=True)
    def test__inside_root(t, samefile: Mock, resolve: Mock) -> None:
        t.batch.root = '/r'
        with t.subTest('finds the root by the resolved path'):
            ret = t.tidy._inside_root(Path('/r/out'))

            t.assertTrue(ret)

        with t.subTest('finds the root at another path of it'):
            samefile.side_effect = lambda folder, root: folder == Path('/m/x')

            ret = t.tidy._inside_root(Path('/m/x/out'))

            t.assertTrue(ret)

        with t.subTest('is outside when no folder above is the root'):
            samefile.side_effect = lambda folder, root: False

            ret = t.tidy._inside_root(Path('/m/x/out'))

            t.assertFalse(ret)

        with t.subTest('is outside when a folder does not exist'):
            samefile.side_effect = FileNotFoundError

            ret = t.tidy._inside_root(Path('/m/x/out'))

            t.assertFalse(ret)

        with t.subTest('stops on a save file without a root'):
            t.batch.root = None

            with t.assertRaises(ValueError) as caught:
                t.tidy._inside_root(Path('/m/x/out'))

            t.assertEqual(
                str(caught.exception),
                'the save file names no library root: give the save file '
                'of a library',
            )

    @patch(f'{SRC}.Tidy._catalog', new_callable=PropertyMock, return_value='c')
    @patch(f'{SRC}.Tidy.question', new_callable=PropertyMock)
    @patch(
        f'{SRC}.Tidy._listing',
        new_callable=PropertyMock,
        return_value=['a', 'b'],
    )
    def test__outputs(
        t, _listing: PropertyMock, question: PropertyMock, _catalog: Mock
    ) -> None:
        with t.subTest('holds the listing and the catalog'):
            question.return_value = ''

            ret = t.tidy._outputs

            t.assertEqual(ret, {'listing.tsv': 'a\nb\n', 'catalog.toml': 'c'})

        with t.subTest('holds the listing alone with a question'):
            t.tidy.__dict__.pop('_outputs', None)
            question.return_value = 'question: q'

            ret = t.tidy._outputs

            t.assertEqual(ret, {'listing.tsv': 'a\nb\n'})

    @patch(
        f'{SRC}.Tidy._show', new_callable=PropertyMock, return_value='show.x'
    )
    @patch(f'{SRC}.Tidy._entry', new_callable=PropertyMock)
    def test_question(t, _entry: PropertyMock, _show: PropertyMock) -> None:
        with t.subTest('asks for a show that the cache lacks'):
            _entry.side_effect = tidy.Miss('miss: tv x')

            ret = t.tidy.question

            t.assertEqual(ret, QUESTION)

        with t.subTest('is empty when the cache holds the show'):
            _entry.side_effect = None
            _entry.return_value = entry_of('Show X', 2001)

            ret = t.tidy.question

            t.assertEqual(ret, '')

        with t.subTest('asks for a show name of another show folder'):
            t.batch.folders = ['shows/x', 'shows/Show.X']

            ret = t.tidy.question

            t.assertEqual(
                ret,
                'question: the show of shows/x takes the name show.x of the '
                'show folder shows/Show.X: pin the show of each folder with '
                "'lookup pin'",
            )

    def test__entry(t) -> None:
        t.cache.find.return_value = 1001

        ret = t.tidy._entry

        t.assertEqual(ret, t.cache.entry.return_value)
        t.cache.entry.assert_called_once_with('tv', 1001)

    def test__show_id(t) -> None:
        for label, folder, lookup in (
            ('finds the show of the folder name', 'shows/x', ('x', None)),
            (
                'finds the show of the name and the year',
                'shows/Show X (2001)',
                ('show.x', 2001),
            ),
        ):
            with t.subTest(label):
                t.cache.reset_mock()
                t.tidy._folder = folder
                t.cache.find.return_value = 1001

                ret = t.tidy._show_id

                t.assertEqual(ret, 1001)
                t.cache.find.assert_called_once_with('tv', *lookup)

    @patch(f'{SRC}.Tidy._entry', new_callable=PropertyMock)
    def test__show_table(t, _entry: PropertyMock) -> None:
        _entry.return_value = entry_of('x', 2001)

        ret = t.tidy._show_table

        t.assertEqual(
            ret,
            '[[rule]]\nmatch = "^shows/x/"\nshow = "x"\nregular_seasons = 1\n'
            'tmdb = 1001\n',
        )

    @patch(f'{SRC}.Tidy._entry', new_callable=PropertyMock)
    def test__show(t, _entry: PropertyMock) -> None:
        _entry.return_value = entry_of('Show X', 2001)

        with t.subTest('takes the name of the cache title'):
            ret = t.tidy._show

            t.assertEqual(ret, 'show.x')

        with t.subTest('adds the year when another show folder has the name'):
            t.tidy.__dict__.pop('_show', None)
            t.batch.folders = ['shows/x', 'shows/Show.X', 'shows/x/show.x']

            ret = t.tidy._show

            t.assertEqual(ret, 'show.x.2001')

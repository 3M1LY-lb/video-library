from os import O_NOFOLLOW
from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, Mock, PropertyMock, patch

from video_library import tidy

SRC = 'video_library.tidy'


def listed(path: str, size: int) -> Mock:
    """Return a double of the listed file at `path`."""
    return Mock(spec=['path', 'size'], path=path, size=size)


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

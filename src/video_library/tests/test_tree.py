from unittest import TestCase
from unittest.mock import Mock, call, patch, sentinel

from video_library import tree

SRC = 'video_library.tree'


def listed(path: str) -> Mock:
    """Return a listed file with only the path, which the tree reads."""
    return Mock(spec=['path'], path=path)


class LibraryTreeTests(TestCase):
    """Unit tests for video_library.tree.LibraryTree."""

    def setUp(t) -> None:
        t.listing = Mock(spec=['files', 'folders'])
        t.library_tree = tree.LibraryTree(t.listing)

    @patch(f'{SRC}.Folder', autospec=True)
    def test_folders(t, folder: Mock) -> None:
        t.library_tree._folder_paths = ['movies/c', 'shows/x']
        folder.side_effect = [sentinel.c, sentinel.x]

        ret = t.library_tree.folders

        t.assertEqual(ret, {'movies/c': sentinel.c, 'shows/x': sentinel.x})
        t.assertEqual(
            folder.mock_calls,
            [
                call(t.library_tree, 'movies/c'),
                call(t.library_tree, 'shows/x'),
            ],
        )

    @patch(f'{SRC}.read_path', autospec=True)
    def test__folder_paths(t, read_path: Mock) -> None:
        t.library_tree._homes = {
            'shows/x/s01/a.mkv': 'shows/x/s01',
            'shows/x/s01/b.mkv': 'shows/x/s01',
            'shows/y/a/b/c/v.mkv': 'shows/y/a/b/c',
            'movies/c': 'movies/c',
            'movies/f.mkv': 'movies',
        }
        read_path.side_effect = {
            'shows/x/s01': Mock(spec=['top'], top='x'),
            'shows/y/a/b/c': Mock(spec=['top'], top='y'),
            'movies/c': Mock(spec=['top'], top='c'),
            'movies': Mock(spec=['top'], top=''),
        }.get

        ret = t.library_tree._folder_paths

        t.assertEqual(
            ret,
            [
                'movies/c',
                'shows/x',
                'shows/x/s01',
                'shows/y',
                'shows/y/a',
                'shows/y/a/b',
                'shows/y/a/b/c',
            ],
        )

    def test__homes(t) -> None:
        t.listing.folders = ['shows/x', 'shows/x/s01']
        t.listing.files = [listed('shows/x/s01/a.mkv'), listed('b.mkv')]

        ret = t.library_tree._homes

        t.assertEqual(
            ret,
            {
                'shows/x': 'shows/x',
                'shows/x/s01': 'shows/x/s01',
                'shows/x/s01/a.mkv': 'shows/x/s01',
                'b.mkv': '',
            },
        )

    def test_node(t) -> None:
        with t.subTest('returns the node at the path'):
            t.library_tree.folders = {'shows/x': sentinel.x}
            ret = t.library_tree.node('shows/x')
            t.assertIs(ret, sentinel.x)

        with t.subTest('raises KeyError for a path without a node'):
            t.library_tree.folders = {'shows/x': sentinel.x}
            with t.assertRaises(KeyError):
                t.library_tree.node('shows/y')

    def test_tops(t) -> None:
        for side, expected in (('shows', [sentinel.x]), ('movies', [])):
            with t.subTest(side):
                t.library_tree.sub_folders = {
                    'shows': [sentinel.x],
                    'shows/x': [sentinel.s01],
                }

                ret = t.library_tree.tops(side)

                t.assertEqual(ret, expected)

    def test_sub_folders(t) -> None:
        t.library_tree.folders = {
            'shows/x': sentinel.x,
            'shows/x/s01': sentinel.s01,
            'shows/y': sentinel.y,
        }

        ret = t.library_tree.sub_folders

        t.assertEqual(
            ret,
            {'shows': [sentinel.x, sentinel.y], 'shows/x': [sentinel.s01]},
        )

    @patch(f'{SRC}.read_path', autospec=True)
    def test_outside(t, read_path: Mock) -> None:
        t.library_tree._homes = {
            'movies': 'movies',
            'movies/c': 'movies/c',
            'movies/.nomedia': 'movies',
            'movies/c/c.mkv': 'movies/c',
        }
        read_path.side_effect = {
            'movies': Mock(spec=['top'], top=''),
            'movies/c': Mock(spec=['top'], top='c'),
        }.get

        ret = t.library_tree.outside

        t.assertEqual(ret, ['movies', 'movies/.nomedia'])


class FolderTests(TestCase):
    """Unit tests for video_library.tree.Folder."""

    def setUp(t) -> None:
        t.library_tree = Mock(spec=tree.LibraryTree)
        t.folder = tree.Folder(t.library_tree, 'shows/x')

    def test_folders(t) -> None:
        for label, sub_folders, expected in (
            (
                'returns the nodes below',
                {'shows/x': [sentinel.s01]},
                [sentinel.s01],
            ),
            ('returns no node for a leaf', {'shows/y': [sentinel.s01]}, []),
        ):
            with t.subTest(label):
                vars(t.folder).pop('folders', None)
                t.library_tree.sub_folders = sub_folders

                ret = t.folder.folders

                t.assertEqual(ret, expected)

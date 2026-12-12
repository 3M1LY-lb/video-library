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

    @patch(f'{SRC}.read_path', autospec=True)
    @patch(f'{SRC}.collection_folders', autospec=True)
    def test_collections(t, collection_folders: Mock, read_path: Mock) -> None:
        t.library_tree.video_folders = {'movies/c/f1'}
        t.library_tree._nomedia = {'movies/d/extras'}
        collection_folders.return_value = {'movies/c'}
        read_path.side_effect = {
            'movies/c': Mock(spec=['top'], top='c'),
            'movies/d/extras': Mock(spec=['top'], top='d'),
        }.get

        ret = t.library_tree.collections

        t.assertEqual(ret, frozenset({'c', 'd'}))
        collection_folders.assert_called_once_with({'movies/c/f1'})

    @patch(f'{SRC}.read_path', autospec=True)
    def test_video_folders(t, read_path: Mock) -> None:
        t.library_tree._plain_videos = [
            'movies/c/f1/f1.mkv',
            'movies/c/f1/a.mkv',
        ]
        t.library_tree._film_collections = frozenset({'c'})
        read_path.side_effect = [
            Mock(spec=['folder'], folder='movies/c/f1'),
            Mock(spec=['folder'], folder='movies/c/f1'),
        ]

        ret = t.library_tree.video_folders

        t.assertEqual(ret, {'movies/c/f1'})
        t.assertEqual(
            read_path.mock_calls,
            [
                call('movies/c/f1/f1.mkv', frozenset({'c'})),
                call('movies/c/f1/a.mkv', frozenset({'c'})),
            ],
        )

    @patch(f'{SRC}.collections_of', autospec=True)
    def test__film_collections(t, collections_of: Mock) -> None:
        t.library_tree._plain_videos = ['movies/c/f1/f1.mkv']

        ret = t.library_tree._film_collections

        t.assertIs(ret, collections_of.return_value)
        collections_of.assert_called_once_with(['movies/c/f1/f1.mkv'])

    def test__plain_videos(t) -> None:
        t.library_tree._videos = [
            'movies/c/f1/f1.mkv',
            'movies/c/extras/c.a.mkv',
            'movies/f/extras/a/b.mkv',
        ]

        ret = t.library_tree._plain_videos

        t.assertEqual(ret, ['movies/c/f1/f1.mkv'])

    @patch(f'{SRC}._is_video', autospec=True)
    def test__videos(t, is_video: Mock) -> None:
        t.library_tree._file_paths = ['a.mkv', 'a.srt']
        is_video.side_effect = [True, False]

        ret = t.library_tree._videos

        t.assertEqual(ret, ['a.mkv'])
        t.assertEqual(is_video.mock_calls, [call('a.mkv'), call('a.srt')])

    def test__file_paths(t) -> None:
        t.listing.files = [listed('a.mkv'), listed('b/c.srt')]
        ret = t.library_tree._file_paths
        t.assertEqual(ret, ['a.mkv', 'b/c.srt'])

    @patch(f'{SRC}.nomedia_extras', autospec=True)
    def test__nomedia(t, nomedia_extras: Mock) -> None:
        t.library_tree._file_paths = ['movies/c/extras/.nomedia']
        t.library_tree._single_films = {'movies/f'}

        ret = t.library_tree._nomedia

        t.assertIs(ret, nomedia_extras.return_value)
        nomedia_extras.assert_called_once_with(
            ['movies/c/extras/.nomedia'], {'movies/f'}
        )

    @patch(f'{SRC}.single_film_folders', autospec=True)
    def test__single_films(t, single_film_folders: Mock) -> None:
        t.library_tree._videos = ['movies/f/f.mkv']

        ret = t.library_tree._single_films

        t.assertIs(ret, single_film_folders.return_value)
        single_film_folders.assert_called_once_with(['movies/f/f.mkv'])

    @patch(f'{SRC}.read_path', autospec=True)
    def test_decided(t, read_path: Mock) -> None:
        t.library_tree._plain_videos = [
            'movies/f/f.mkv',
            'shows/x/x.s01e01.mkv',
        ]
        t.library_tree._nomedia = {'movies/d/extras'}
        read_path.side_effect = {
            'movies/f/f.mkv': Mock(
                spec=['side', 'top'], side='movies', top='f'
            ),
            'shows/x/x.s01e01.mkv': Mock(
                spec=['side', 'top'], side='shows', top='x'
            ),
            'movies/d/extras': Mock(
                spec=['side', 'top'], side='movies', top='d'
            ),
        }.get

        ret = t.library_tree.decided

        t.assertEqual(ret, frozenset({'f', 'd'}))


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

    @patch(f'{SRC}.read_path', autospec=True)
    def test_place(t, read_path: Mock) -> None:
        t.library_tree.collections = frozenset({'c'})

        ret = t.folder.place

        t.assertIs(ret, read_path.return_value)
        read_path.assert_called_once_with('shows/x/', frozenset({'c'}))

    def test_kind(t) -> None:
        for label, inner, role, expected in (
            ('a library folder', '', 'film', 'film'),
            ('an extras folder', 'extras/', 'collection', 'collection-extras'),
            (
                'the extras of an unknown folder',
                'extras/',
                'unknown',
                'unknown',
            ),
            ('a season folder', 's01/', 'show', 'season'),
            ('a one-digit season folder', 's1/', 'show', 'unknown'),
            ('another folder of a show', 'a/', 'show', 'unknown'),
            ('a folder of a film', 'a/', 'film', 'film-sub'),
            (
                'a folder of a collection film',
                'a/',
                'collection-film',
                'film-sub',
            ),
            ('a folder in film extras', 'extras/a/', 'film', 'unknown'),
            ('a folder of an unknown folder', 'a/', 'unknown', 'unknown'),
        ):
            with t.subTest(label):
                vars(t.folder).pop('kind', None)
                t.folder.place = tree.LibraryPath(
                    'movies/x', inner, 'movies', 'x'
                )
                t.folder._role = role

                ret = t.folder.kind

                t.assertEqual(ret, expected)

    def test__role(t) -> None:
        for label, place, expected in (
            ('a show', ('shows/x', '', 'shows', 'x'), 'show'),
            (
                'a film of a collection',
                ('movies/c/f1', '', 'movies', 'c'),
                'collection-film',
            ),
            (
                'an empty folder of a collection',
                ('movies/c/e', '', 'movies', 'c'),
                'unknown',
            ),
            ('a collection', ('movies/c', '', 'movies', 'c'), 'collection'),
            ('a film', ('movies/f', '', 'movies', 'f'), 'film'),
            (
                'an undecided folder',
                ('movies/u', '', 'movies', 'u'),
                'unknown',
            ),
        ):
            with t.subTest(label):
                vars(t.folder).pop('_role', None)
                t.folder.place = tree.LibraryPath(*place)
                t.library_tree.collections = frozenset({'c'})
                t.library_tree.video_folders = {'movies/c/f1'}
                t.library_tree.decided = frozenset({'c', 'f'})

                ret = t.folder._role

                t.assertEqual(ret, expected)

    def test_key(t) -> None:
        for label, inner, words, expected in (
            ('a name and a year', '', ('f1', '2001'), ('f1', 2001)),
            ('a name alone', '', ('x', None), ('x', None)),
            ('a folder below a library folder', 's01/', ('s01', None), None),
        ):
            with t.subTest(label):
                vars(t.folder).pop('key', None)
                t.folder.place = tree.LibraryPath(
                    'shows/x', inner, 'shows', 'x'
                )
                t.folder._key_words = words

                ret = t.folder.key

                t.assertEqual(ret, expected)

    def test__key_words(t) -> None:
        for path, expected in (
            ('movies/c/010.0.g.2002', ('g', '2002')),
            ('movies/f1.2001', ('f1', '2001')),
            ('movies/f', ('f', None)),
            ('shows/x.y', ('x.y', None)),
        ):
            with t.subTest(path):
                vars(t.folder).pop('_key_words', None)
                t.folder.path = path

                ret = t.folder._key_words

                t.assertEqual(ret, expected)


class IsVideoTests(TestCase):
    """Unit tests for video_library.tree._is_video."""

    def test_reads_the_extension_in_lower_case(t) -> None:
        for path, expected in (
            ('x/a.mkv', True),
            ('x/a.MKV', True),
            ('x/a.srt', False),
        ):
            with t.subTest(path):
                ret = tree._is_video(path)
                t.assertEqual(ret, expected)

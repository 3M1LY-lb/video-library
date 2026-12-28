from unittest import TestCase
from unittest.mock import Mock, PropertyMock, call, patch, sentinel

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

    def test_texts(t) -> None:
        with t.subTest('default parameters'):
            ret = t.library_tree.texts
            t.assertIsNone(ret)

        with t.subTest('keeps the reader of the text copies'):
            library_tree = tree.LibraryTree(t.listing, sentinel.read)

            ret = library_tree.texts

            t.assertIs(ret, sentinel.read)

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

        with t.subTest('reads a path with a closing slash'):
            t.library_tree.folders = {'shows/x': sentinel.x}
            ret = t.library_tree.node('shows/x/')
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
    def test_place(t, read_path: Mock) -> None:
        t.library_tree.collections = frozenset({'c'})

        ret = t.library_tree.place('movies/c/g.2002/g.2002.mkv')

        t.assertIs(ret, read_path.return_value)
        read_path.assert_called_once_with(
            'movies/c/g.2002/g.2002.mkv', frozenset({'c'})
        )

    @patch(f'{SRC}.LibraryTree', autospec=True)
    def test_with_targets(t, library_tree: Mock) -> None:
        t.library_tree._sizes = {'in/f1.mkv': 100, 'in/f2.mkv': 200}
        t.library_tree.collections = frozenset({'c'})

        ret = t.library_tree.with_targets(
            {'in/f1.mkv': 'movies/f/f.mkv', 'in/f2.mkv': 'movies/f/f.mkv'}
        )

        t.assertIs(ret, library_tree.return_value)
        library_tree.assert_called_once_with(
            tree._PlannedListing(
                [
                    tree.PlannedFile('movies/f/f.mkv', 100, 'in/f1.mkv'),
                    tree.PlannedFile('movies/f/f.mkv', 200, 'in/f2.mkv'),
                ],
                [],
            ),
            collections=frozenset({'c'}),
        )

    def test__sizes(t) -> None:
        t.listing.files = [
            Mock(spec=['path', 'size'], path='in/f1.mkv', size=100),
            Mock(spec=['path', 'size'], path='in/f1.srt', size=7),
        ]

        ret = t.library_tree._sizes

        t.assertEqual(ret, {'in/f1.mkv': 100, 'in/f1.srt': 7})

    @patch(f'{SRC}.read_path', autospec=True)
    @patch(f'{SRC}.collection_folders', autospec=True)
    def test_collections(t, collection_folders: Mock, read_path: Mock) -> None:
        with t.subTest('default parameters'):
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

        for label, given in (
            ('returns the given names', frozenset({'c', 'x'})),
            ('keeps an empty given set', frozenset()),
        ):
            with t.subTest(label):
                collection_folders.reset_mock()
                library_tree = tree.LibraryTree(t.listing, collections=given)
                library_tree.video_folders = {'movies/c/f1'}
                library_tree._nomedia = {'movies/d/extras'}

                ret = library_tree.collections

                t.assertIs(ret, given)
                collection_folders.assert_not_called()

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

    @patch(f'{SRC}.is_video', autospec=True)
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
        t.library_tree.single_films = {'movies/f'}

        ret = t.library_tree._nomedia

        t.assertIs(ret, nomedia_extras.return_value)
        nomedia_extras.assert_called_once_with(
            ['movies/c/extras/.nomedia'], {'movies/f'}
        )

    @patch(f'{SRC}.single_film_folders', autospec=True)
    def test__single_films(t, single_film_folders: Mock) -> None:
        t.library_tree._videos = ['movies/f/f.mkv']

        ret = t.library_tree.single_films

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

    def test_titles(t) -> None:
        show = Mock(spec=['key', 'kind'], key=('x', None), kind='show')
        film = Mock(spec=['key', 'kind'], key=('f', 2001), kind='film')
        t.library_tree.folders = {
            'movies/c': Mock(
                spec=['key', 'kind'], key=('c', None), kind='collection'
            ),
            'movies/f.2001': film,
            'movies/e': Mock(
                spec=['key', 'kind'], key=('e', None), kind='unknown'
            ),
            'shows/x': show,
            'shows/x/s01': Mock(spec=['key', 'kind'], key=None, kind='season'),
        }

        ret = t.library_tree.titles

        t.assertEqual(ret, [film, show])

    def test_listed_files(t) -> None:
        files = [
            listed('shows/x/s01/a.mkv'),
            listed('shows/x/b.nfo'),
            listed('shows/x/s01/a.srt'),
        ]
        t.listing.files = [*files, files[0]]

        ret = t.library_tree.listed_files

        t.assertEqual(
            ret, {'shows/x/s01': [files[0], files[2]], 'shows/x': [files[1]]}
        )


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

    def test_place(t) -> None:
        ret = t.folder.place
        t.assertIs(ret, t.library_tree.place.return_value)
        t.library_tree.place.assert_called_once_with('shows/x/')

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

    @patch(f'{SRC}.slug', autospec=True)
    def test_name_forms(t, slug: Mock) -> None:
        for label, name, words, expected in (
            (
                'the whole name and the name without its year',
                'x.2005',
                'x',
                {'x.2005', 'x'},
            ),
            (
                'the name without the season words of a film of a show',
                's00.1.f',
                's00.1.f',
                {'s00.1.f', 'f'},
            ),
        ):
            with t.subTest(label):
                vars(t.folder).pop('name_forms', None)
                slug.reset_mock()
                slug.return_value = name
                t.folder._name = 'X'
                t.folder._title_name = Mock(spec=['words'], words=words)

                ret = t.folder.name_forms

                t.assertEqual(ret, expected)
                slug.assert_called_once_with('X')

        with t.subTest('no word for a title without one'):
            vars(t.folder).pop('name_forms', None)
            slug.return_value = '2001'
            t.folder._title_name = Mock(spec=['words'], words='')

            ret = t.folder.name_forms

            t.assertEqual(ret, {''})

    def test_year(t) -> None:
        t.folder._title_name = Mock(spec=['year'], year=2001)

        ret = t.folder.year

        t.assertEqual(ret, 2001)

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
        for name, year, expected in (
            ('f1.2001', 2001, ('f1', '2001')),
            ('F1 (2001)', 2001, ('F1 (2001)', None)),
            ('f1.None', None, ('f1.None', None)),
        ):
            with t.subTest(name):
                vars(t.folder).pop('_key_words', None)
                t.folder.untagged = name
                t.folder._title_name = Mock(spec=['year'], year=year)

                ret = t.folder._key_words

                t.assertEqual(ret, expected)

    def test_untagged(t) -> None:
        for name, tag, expected in (
            ('010.0.g.2002', '010.0.', 'g.2002'),
            ('010.0.f', '', '010.0.f'),
        ):
            with t.subTest(name):
                vars(t.folder).pop('untagged', None)
                t.folder._name = name
                t.folder._order_tag = tag

                ret = t.folder.untagged

                t.assertEqual(ret, expected)

    def test__name(t) -> None:
        t.folder.path = 'movies/c/010.0.g.2002'

        ret = t.folder._name

        t.assertEqual(ret, '010.0.g.2002')

    def test__order_tag(t) -> None:
        for label, folder, order, expected in (
            ('a film of a collection', 'movies/c/f1', '010.0', '010.0.'),
            ('a film without an order', 'movies/c/f1', None, ''),
            ('a folder of a side', 'movies/f1', '010.0', ''),
        ):
            with t.subTest(label):
                vars(t.folder).pop('_order_tag', None)
                t.folder.place = tree.LibraryPath(folder, '', 'movies', 'c')
                t.folder._order = order

                ret = t.folder._order_tag

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.FolderName', autospec=True)
    def test__order(t, folder_name: Mock) -> None:
        folder_name.return_value.order = '010.0'
        t.folder._name = '010.0.f1'

        ret = t.folder._order

        t.assertEqual(ret, '010.0')
        folder_name.assert_called_once_with('010.0.f1')

    @patch(f'{SRC}.FolderName', autospec=True)
    @patch(f'{SRC}.slug', autospec=True, return_value='010.0.f1.2001')
    def test__title_name(t, slug: Mock, folder_name: Mock) -> None:
        with t.subTest('reads the slug for a tag in another form'):
            t.folder._name = '010.0 F1 (2001)'
            t.folder._order_tag = '010.0.'

            ret = t.folder._title_name

            t.assertIs(ret, folder_name.return_value)
            slug.assert_called_once_with('010.0 F1 (2001)')
            folder_name.assert_called_once_with('f1.2001')

        for name, tag in (('010.0.!!.2001', '010.0.'), ('!!.2001', '')):
            with t.subTest('reads the name as written', name=name):
                vars(t.folder).pop('_title_name', None)
                folder_name.reset_mock()
                t.folder._name = name
                t.folder._order_tag = tag
                t.folder.untagged = '!!.2001'

                ret = t.folder._title_name

                t.assertIs(ret, folder_name.return_value)
                folder_name.assert_called_once_with('!!.2001')

    @patch(f'{SRC}.Info', autospec=True)
    def test__info(t, info: Mock) -> None:
        for label, path, expected, calls in (
            (
                'the file of a listed INFO.yaml',
                'shows/x/INFO.yaml',
                info.return_value,
                [call('shows/x/INFO.yaml', sentinel.texts)],
            ),
            ('none without a listed INFO.yaml', 'shows/x/a.mkv', None, []),
        ):
            with t.subTest(label):
                vars(t.folder).pop('_info', None)
                info.reset_mock()
                t.folder._listed = [tree.ListedFile(path, 1)]
                t.folder._info_path = 'shows/x/INFO.yaml'
                t.library_tree.texts = sentinel.texts

                ret = t.folder._info

                t.assertIs(ret, expected)
                t.assertEqual(info.mock_calls, calls)

    def test__info_path(t) -> None:
        ret = t.folder._info_path
        t.assertEqual(ret, 'shows/x/INFO.yaml')

    def test_records(t) -> None:
        t.folder._node_record = ['node']
        t.folder.subtree = [
            Mock(spec=['own_records'], own_records=[['folder'], ['file']]),
            Mock(spec=['own_records'], own_records=[['folder', 'path=s01']]),
        ]

        ret = t.folder.records

        t.assertEqual(
            ret, [['node'], ['folder'], ['file'], ['folder', 'path=s01']]
        )

    def test_subtree(t) -> None:
        t.folder.folders = [
            Mock(spec=['subtree'], subtree=[sentinel.s01, sentinel.below]),
            Mock(spec=['subtree'], subtree=[sentinel.s02]),
        ]

        ret = t.folder.subtree

        t.assertEqual(
            ret, [t.folder, sentinel.s01, sentinel.below, sentinel.s02]
        )

    @patch(f'{SRC}.record_fields', autospec=True)
    def test__node_record(t, record_fields: Mock) -> None:
        t.folder.kind = 'show'
        t.folder.key_fields = {'name': 'x', 'year': None}
        t.folder.subtree = [t.folder, sentinel.s01]
        t.folder.copy_count = 2

        ret = t.folder._node_record

        t.assertIs(ret, record_fields.return_value)
        t.assertEqual(
            record_fields.mock_calls,
            [
                call(
                    'node',
                    path='shows/x',
                    kind='show',
                    name='x',
                    year=None,
                    folders=1,
                    copies=2,
                )
            ],
        )

    def test_key_fields(t) -> None:
        for label, key, expected in (
            ('a library folder', ('f1', 2001), {'name': 'f1', 'year': 2001}),
            ('a folder below one', None, {'name': None, 'year': None}),
        ):
            with t.subTest(label):
                vars(t.folder).pop('key_fields', None)
                t.folder.key = key

                ret = t.folder.key_fields

                t.assertEqual(ret, expected)

    def test_copy_count(t) -> None:
        show = Mock(spec=['path', 'copies'], path='shows/x', copies=[1])
        s01 = Mock(spec=['path', 'copies'], path='shows/x/s01', copies=[1, 2])
        extras = Mock(
            spec=['path', 'copies'], path='shows/x/extras', copies=[1]
        )
        for label, path, subtree, expected in (
            ('apart from the extras below', 'shows/x', [show, s01, extras], 3),
            ('each copy of an extras node', 'shows/x/extras', [extras], 1),
        ):
            with t.subTest(label):
                vars(t.folder).pop('copy_count', None)
                t.folder.path = path
                t.folder.subtree = subtree

                ret = t.folder.copy_count

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.record_fields', autospec=True)
    def test_own_records(t, record_fields: Mock) -> None:
        copy = Mock(spec=tree.Copy)
        t.folder._folder_record = ['folder']
        t.folder._info_records = [['info']]
        t.folder.copies = [copy]
        t.folder._prefix = 'x.'
        t.folder.files = [tree.ListedFile('shows/x/a.nfo', 3)]

        ret = t.folder.own_records

        t.assertEqual(
            ret,
            [
                ['folder'],
                ['info'],
                copy.record.return_value,
                record_fields.return_value,
            ],
        )
        t.assertEqual(copy.record.mock_calls, [call('x.')])
        t.assertEqual(
            record_fields.mock_calls,
            [call('file', path='shows/x/a.nfo', size=3)],
        )

    @patch(f'{SRC}.record_fields', autospec=True)
    @patch(f'{SRC}._runs_text', autospec=True)
    @patch(f'{SRC}._runs', autospec=True)
    def test__folder_record(
        t, runs: Mock, runs_text: Mock, record_fields: Mock
    ) -> None:
        t.folder.kind = 'season'
        t.folder.copies = [sentinel.a]
        t.folder.codes = [(1, 1)]
        t.folder.gaps = [((1, 2), (1, 2))]
        runs_text.side_effect = ['s01e01', 's01e02']

        ret = t.folder._folder_record

        t.assertIs(ret, record_fields.return_value)
        t.assertEqual(runs.mock_calls, [call([(1, 1)])])
        t.assertEqual(
            runs_text.mock_calls,
            [call(runs.return_value), call([((1, 2), (1, 2))])],
        )
        t.assertEqual(
            record_fields.mock_calls,
            [
                call(
                    'folder',
                    path='shows/x',
                    kind='season',
                    copies=1,
                    codes='s01e01',
                    gaps='s01e02',
                )
            ],
        )

    def test__info_records(t) -> None:
        info = Mock(spec=tree.Info, records=[['info']])
        for label, file, expected in (
            ('the records of the file', info, [['info']]),
            ('none without a file', None, []),
        ):
            with t.subTest(label):
                vars(t.folder).pop('_info_records', None)
                t.folder._info = file

                ret = t.folder._info_records

                t.assertEqual(ret, expected)

    def test__prefix(t) -> None:
        for label, key, words, expected in (
            ('a name and a year', ('f1', 2001), ('f1', '2001'), 'f1.2001.'),
            ('a name alone', ('f', None), ('f', None), 'f.'),
            ('a folder below a library folder', None, ('s01', None), ''),
        ):
            with t.subTest(label):
                vars(t.folder).pop('_prefix', None)
                t.folder.key = key
                t.folder._key_words = words

                ret = t.folder._prefix

                t.assertEqual(ret, expected)

    def test_copies(t) -> None:
        t.folder._videos = [sentinel.a, sentinel.b]
        t.folder._followers = {sentinel.a: (sentinel.f,), sentinel.b: ()}

        ret = t.folder.copies

        t.assertEqual(
            ret,
            [tree.Copy(sentinel.a, (sentinel.f,)), tree.Copy(sentinel.b, ())],
        )

    def test__videos(t) -> None:
        video = tree.ListedFile('shows/x/a.mkv', 1)
        t.folder._listed = [video, tree.ListedFile('shows/x/a.srt', 2)]

        ret = t.folder._videos

        t.assertEqual(ret, [video])

    def test__listed(t) -> None:
        a = tree.ListedFile('shows/x/a.mkv', 1)
        b = tree.ListedFile('shows/x/b.mkv', 2)
        for label, listed_files, expected in (
            ('sorts the files of the folder', {'shows/x': [b, a]}, [a, b]),
            ('returns no file for a folder without one', {'shows/y': [a]}, []),
        ):
            with t.subTest(label):
                vars(t.folder).pop('_listed', None)
                t.library_tree.listed_files = listed_files

                ret = t.folder._listed

                t.assertEqual(ret, expected)

    def test__followers(t) -> None:
        video = tree.ListedFile('shows/x/a.mkv', 1)
        other = tree.ListedFile('shows/x/b.mkv', 2)
        srt = tree.ListedFile('shows/x/a.en.srt', 3)
        nfo = tree.ListedFile('shows/x/tvshow.nfo', 4)
        t.folder._videos = [video, other]
        t.folder._leaders = {srt: video, nfo: None}

        ret = t.folder._followers

        t.assertEqual(ret, {video: (srt,), other: ()})

    def test__leaders(t) -> None:
        video = tree.ListedFile('shows/x/a.mkv', 1)
        srt = tree.ListedFile('shows/x/a.en.srt', 2)
        nfo = tree.ListedFile('shows/x/tvshow.nfo', 3)
        t.folder._listed = [video, srt, nfo]
        t.folder._stems = {'shows/x/a.': video}

        ret = t.folder._leaders

        t.assertEqual(ret, {srt: video, nfo: None})

    def test__leader(t) -> None:
        short = tree.ListedFile('shows/x/a.mkv', 1)
        longer = tree.ListedFile('shows/x/a.b.mkv', 2)
        for label, path, expected in (
            ('the video of the longest stem', 'shows/x/a.b.en.srt', longer),
            ('the video of a shorter stem', 'shows/x/a.en.srt', short),
            ('no video without a dot after a stem', 'shows/x/ab.srt', None),
            ('the video of a thumb', 'shows/x/a.b-thumb.jpg', longer),
            ('the video of a poster', 'shows/x/a-poster.jpg', short),
            ('the video of a fanart1', 'shows/x/a-fanart1.jpg', short),
            ('no video of another word', 'shows/x/a-cover.jpg', None),
        ):
            with t.subTest(label):
                t.folder._stems = {'shows/x/a.': short, 'shows/x/a.b.': longer}
                ret = t.folder._leader(tree.ListedFile(path, 3))
                t.assertEqual(ret, expected)

    def test__stems(t) -> None:
        video = tree.ListedFile('shows/x/x.s01e01.a.mkv', 1)
        t.folder._videos = [video]

        ret = t.folder._stems

        t.assertEqual(ret, {'shows/x/x.s01e01.a.': video})

    def test_files(t) -> None:
        video = tree.ListedFile('shows/x/a.mkv', 1)
        srt = tree.ListedFile('shows/x/a.en.srt', 2)
        nfo = tree.ListedFile('shows/x/tvshow.nfo', 3)
        t.folder._leaders = {srt: video, nfo: None}

        ret = t.folder.files

        t.assertEqual(ret, [nfo])

    def test_codes(t) -> None:
        t.folder.copies = [
            Mock(spec=['codes'], codes=[(1, 2), (1, 1)]),
            Mock(spec=['codes'], codes=[(1, 2)]),
        ]

        ret = t.folder.codes

        t.assertEqual(ret, [(1, 1), (1, 2)])

    def test_gaps(t) -> None:
        for label, missing, expected in (
            ('no missing code', [], []),
            ('a missing code', [(1, 2)], [((1, 2), (1, 2))]),
            (
                'a run of missing codes',
                [(1, 2), (1, 3), (1, 5)],
                [((1, 2), (1, 3)), ((1, 5), (1, 5))],
            ),
            (
                'runs in 2 seasons',
                [(1, 9), (2, 1)],
                [((1, 9), (1, 9)), ((2, 1), (2, 1))],
            ),
            (
                'no run across 2 seasons',
                [(1, 3), (2, 4)],
                [((1, 3), (1, 3)), ((2, 4), (2, 4))],
            ),
        ):
            with t.subTest(label):
                vars(t.folder).pop('gaps', None)
                t.folder._missing = missing

                ret = t.folder.gaps

                t.assertEqual(ret, expected)

    def test__missing(t) -> None:
        for label, codes, last_episodes, expected in (
            ('an episode before the last', [(1, 1), (1, 3)], {1: 3}, [(1, 2)]),
            ('episodes from episode 1', [(1, 3)], {1: 3}, [(1, 1), (1, 2)]),
            ('no gap after the last episode', [(1, 1), (1, 2)], {1: 2}, []),
            ('no gap in season 0', [(0, 3)], {0: 3}, []),
        ):
            with t.subTest(label):
                vars(t.folder).pop('_missing', None)
                t.folder.codes = codes
                t.folder._last_episodes = last_episodes

                ret = t.folder._missing

                t.assertEqual(ret, expected)

    def test__last_episodes(t) -> None:
        t.folder.codes = [(0, 900), (1, 1), (1, 4), (2, 2)]

        ret = t.folder._last_episodes

        t.assertEqual(ret, {0: 900, 1: 4, 2: 2})


def title(side: str, year: int | None) -> Mock:
    """Return a title folder double of `side` and `year`. Its key holds no
    year, as for `F1 (2001)`."""
    folder = Mock(spec=['place', 'key', 'year'], key=('F1', None), year=year)
    folder.place = Mock(spec=['side'], side=side)
    return folder


def named(kind: str, key: tuple[str, int | None] | None, side: str) -> Mock:
    """Return a folder double of `kind`, `key` and `side` with the name
    form `e`."""
    folder = Mock(
        spec=['kind', 'key', 'place', 'name_forms'],
        kind=kind,
        key=key,
        name_forms={'e'},
    )
    folder.place = Mock(spec=['side'], side=side)
    return folder


class HoldingsTests(TestCase):
    """Unit tests for video_library.tree.Holdings."""

    def setUp(t) -> None:
        t.library_tree = Mock(spec=tree.LibraryTree)
        t.holdings = tree.Holdings(
            t.library_tree, 'movies', 'F1', 2001, 'listing.tsv'
        )

    def test_records(t) -> None:
        for label, found, expected in (
            ('the found records', [['m'], ['c']], [['m'], ['c']]),
            ('a none record without one', [], [['none']]),
        ):
            with t.subTest(label):
                vars(t.holdings).pop('records', None)
                t.holdings._slug = 'f1'
                t.holdings._found_records = found
                t.holdings._none_record = ['none']

                ret = t.holdings.records

                t.assertEqual(ret, expected)

        with t.subTest('raises ValueError for a name without a word'):
            vars(t.holdings).pop('records', None)
            t.holdings._slug = ''

            with t.assertRaises(ValueError) as caught:
                t.holdings.records

            t.assertEqual(
                str(caught.exception),
                'no word in the name: give a name with a letter or a digit',
            )

    def test_found(t) -> None:
        for matches, expected in (([1], True), ([1, 2], False), ([], False)):
            with t.subTest(len(matches)):
                vars(t.holdings).pop('found', None)
                t.holdings.matches = matches

                ret = t.holdings.found

                t.assertEqual(ret, expected)

    def test__found_records(t) -> None:
        t.holdings._match_records = [['m']]
        t.holdings._candidate_records = [['c']]

        ret = t.holdings._found_records

        t.assertEqual(ret, [['m'], ['c']])

    @patch(f'{SRC}.record_fields', autospec=True)
    def test__match_records(t, record_fields: Mock) -> None:
        folder = Mock(
            spec=['place', 'path', 'kind', 'key_fields', 'copy_count'],
            path='movies/f1.2001',
            kind='film',
            key_fields={'name': 'f1', 'year': 2001},
            copy_count=2,
        )
        folder.place = Mock(spec=['side'], side='movies')
        t.holdings.matches = [folder]

        ret = t.holdings._match_records

        t.assertEqual(ret, [record_fields.return_value])
        t.assertEqual(
            record_fields.mock_calls,
            [
                call(
                    'match',
                    side='movies',
                    path='movies/f1.2001',
                    kind='film',
                    name='f1',
                    year=2001,
                    copies=2,
                )
            ],
        )

    def test__matches(t) -> None:
        same = title('movies', 2001)
        yearless = title('movies', None)
        other = title('movies', 1999)
        for label, year, expected in (
            ('the same year or none', 2001, [same, yearless]),
            ('each year without one', None, [same, yearless, other]),
        ):
            with t.subTest(label):
                vars(t.holdings).pop('matches', None)
                t.holdings._year = year
                t.holdings._namesakes = [
                    same,
                    yearless,
                    other,
                    title('shows', 2001),
                ]

                ret = t.holdings.matches

                t.assertEqual(ret, expected)

    def test__namesakes(t) -> None:
        x = Mock(spec=['name_forms'], name_forms={'x.2005', 'x'})
        g = Mock(spec=['name_forms'], name_forms={'g'})
        t.library_tree.titles = [x, g]
        for label, slug in (
            ('the name without its year', 'x'),
            ('the whole folder name', 'x.2005'),
        ):
            with t.subTest(label):
                vars(t.holdings).pop('_namesakes', None)
                t.holdings._slug = slug

                ret = t.holdings._namesakes

                t.assertEqual(ret, [x])

    @patch(f'{SRC}.slug', autospec=True)
    def test__slug(t, slug: Mock) -> None:
        ret = t.holdings._slug

        t.assertIs(ret, slug.return_value)
        t.assertEqual(slug.mock_calls, [call('F1')])

    @patch(f'{SRC}.record_fields', autospec=True)
    def test__candidate_records(t, record_fields: Mock) -> None:
        folder = Mock(
            spec=['place', 'path', 'kind', 'key_fields'],
            path='shows/f1',
            kind='show',
            key_fields={'name': 'f1', 'year': None},
        )
        folder.place = Mock(spec=['side'], side='shows')
        t.holdings.candidates = [(folder, 'other-side')]

        ret = t.holdings._candidate_records

        t.assertEqual(ret, [record_fields.return_value])
        t.assertEqual(
            record_fields.mock_calls,
            [
                call(
                    'candidate',
                    side='shows',
                    path='shows/f1',
                    kind='show',
                    name='f1',
                    year=None,
                    why='other-side',
                )
            ],
        )

    def test__candidates(t) -> None:
        match = title('movies', 2001)
        other_year = title('movies', 1999)
        other_side = title('shows', None)
        t.holdings._namesakes = [match, other_year, other_side]
        t.holdings.matches = [match]
        t.holdings._lookalikes = [(sentinel.e, 'no-video')]

        ret = t.holdings.candidates

        t.assertEqual(
            ret,
            [
                (other_year, 'other-year'),
                (other_side, 'other-side'),
                (sentinel.e, 'no-video'),
            ],
        )

    def test__lookalikes(t) -> None:
        empty = named('unknown', ('e', 2001), 'movies')
        below_show = named('unknown', None, 'shows')
        other_name = named('unknown', ('g', None), 'movies')
        other_name.name_forms = {'g'}
        t.library_tree.folders = {
            'movies/e.2001': empty,
            'movies/e.2001/extras/e': named('unknown', None, 'movies'),
            'movies/f/e': named('film-sub', None, 'movies'),
            'movies/g': other_name,
            'shows/x/s00.e': below_show,
        }
        t.holdings._slug = 'e'

        ret = t.holdings._lookalikes

        t.assertEqual(ret, [(empty, 'no-video'), (below_show, 'below-show')])

    @patch(f'{SRC}.record_fields', autospec=True)
    def test__none_record(t, record_fields: Mock) -> None:
        t.holdings._top_count = 4

        ret = t.holdings._none_record

        t.assertIs(ret, record_fields.return_value)
        t.assertEqual(
            record_fields.mock_calls,
            [
                call(
                    'none',
                    name='F1',
                    year=2001,
                    scope='listing.tsv',
                    folders=4,
                )
            ],
        )

    def test__top_count(t) -> None:
        tops = {'shows': [sentinel.x], 'movies': [sentinel.c, sentinel.f]}
        t.library_tree.tops.side_effect = tops.get

        ret = t.holdings._top_count

        t.assertEqual(ret, 3)


class RunsTests(TestCase):
    """Unit tests for video_library.tree._runs."""

    def test_joins_consecutive_codes_of_a_season(t) -> None:
        ret = tree._runs([(1, 1), (1, 2), (1, 4), (2, 5)])
        t.assertEqual(
            ret,
            [((1, 1), (1, 2)), ((1, 4), (1, 4)), ((2, 5), (2, 5))],
        )


class RunsTextTests(TestCase):
    """Unit tests for video_library.tree._runs_text."""

    @patch(f'{SRC}._run_text', autospec=True)
    def test_joins_the_runs_by_commas(t, run_text: Mock) -> None:
        for label, runs, texts, expected in (
            ('2 runs', [sentinel.a, sentinel.b], ['a', 'b'], 'a,b'),
            ('no run', [], [], None),
        ):
            with t.subTest(label):
                run_text.reset_mock()
                run_text.side_effect = texts

                ret = tree._runs_text(runs)

                t.assertEqual(ret, expected)
                t.assertEqual(run_text.mock_calls, [call(run) for run in runs])


class RunTextTests(TestCase):
    """Unit tests for video_library.tree._run_text."""

    def test_writes_the_first_and_the_last_code(t) -> None:
        for run, expected in (
            (((1, 1), (1, 4)), 's01e01-s01e04'),
            (((0, 900), (0, 900)), 's00e900'),
        ):
            with t.subTest(expected):
                ret = tree._run_text(run)
                t.assertEqual(ret, expected)


class InfoTests(TestCase):
    """Unit tests for video_library.tree.Info."""

    def setUp(t) -> None:
        t.texts = Mock(spec=[])
        t.info = tree.Info('shows/x/INFO.yaml', t.texts)

    def test__state(t) -> None:
        missing = FileNotFoundError('shows/x/INFO.yaml')
        bad = ValueError('x')
        for label, texts, problem, long, expected in (
            ('absent without a reader', None, None, False, 'absent'),
            ('absent without a copy', t.texts, missing, False, 'absent'),
            ('unreadable on a fault', t.texts, bad, False, 'unreadable'),
            ('unreadable on a long value', t.texts, None, True, 'unreadable'),
            ('read without a fault', t.texts, None, False, 'read'),
        ):
            with t.subTest(label):
                vars(t.info).pop('_state', None)
                t.info._texts = texts
                t.info._problem = problem
                t.info._long = long

                ret = t.info._state

                t.assertEqual(ret, expected)

    @patch.object(tree.Info, '_text', new_callable=PropertyMock)
    def test__problem(t, text: PropertyMock) -> None:
        readable = Mock(spec=['entries'])
        unreadable = Mock(spec=['entries'])
        bad = ValueError('cannot read line 2')
        type(unreadable).entries = PropertyMock(side_effect=bad)
        missing = FileNotFoundError('shows/x/INFO.yaml')
        for label, value, error, expected in (
            ('none for a text that reads', readable, None, None),
            ('the fault of a text', unreadable, None, bad),
            ('the fault of a copy', None, missing, missing),
        ):
            with t.subTest(label):
                vars(t.info).pop('_problem', None)
                text.return_value = value
                text.side_effect = error

                ret = t.info._problem

                t.assertIs(ret, expected)

    @patch(f'{SRC}.InfoText', autospec=True)
    def test__text(t, info_text: Mock) -> None:
        t.texts.return_value = 'show: x\n'

        ret = t.info._text

        t.assertIs(ret, info_text.return_value)
        t.assertEqual(t.texts.mock_calls, [call('shows/x/INFO.yaml')])
        t.assertEqual(
            info_text.mock_calls, [call('show: x\n', 'shows/x/INFO.yaml')]
        )

    def test__long(t) -> None:
        for label, long, expected in (
            ('no value past 300 characters', None, False),
            ('a show past 300 characters', 'show', True),
            ('a collection past 300 characters', 'collection', True),
            ('an order past 300 characters', 'order', True),
            ('a key past 300 characters', 'key', True),
        ):
            with t.subTest(label):
                vars(t.info).pop('_long', None)
                values = {
                    name: 'v' * 301 if name == long else 'v' * 300
                    for name in ('show', 'collection', 'order', 'key')
                }
                t.info._text = Mock(
                    spec=['show', 'collection', 'order', 'entries'],
                    show=values['show'],
                    collection=values['collection'],
                    order=values['order'],
                    entries={values['key']: 'e'},
                )

                ret = t.info._long

                t.assertEqual(ret, expected)

    def test__line(t) -> None:
        for label, problem, expected in (
            ('the number of a bad line', tree.BadLine('x', 3), 3),
            ('none for another number', Mock(spec=['number'], number=3), None),
            ('none for another fault', ValueError('x'), None),
            ('none without a fault', None, None),
        ):
            with t.subTest(label):
                vars(t.info).pop('_line', None)
                t.info._problem = problem

                ret = t.info._line

                t.assertEqual(ret, expected)

    def test_records(t) -> None:
        t.info._record = ['info']
        t.info._entry_records = [['entry']]

        ret = t.info.records

        t.assertEqual(ret, [['info'], ['entry']])

    @patch(f'{SRC}.record_fields', autospec=True)
    def test__record(t, record_fields: Mock) -> None:
        t.info._state = 'read'
        t.info._facts = {'show': 'x', 'entries': 1}

        ret = t.info._record

        t.assertIs(ret, record_fields.return_value)
        t.assertEqual(
            record_fields.mock_calls,
            [
                call(
                    'info',
                    path='shows/x/INFO.yaml',
                    state='read',
                    show='x',
                    entries=1,
                )
            ],
        )

    def test__facts(t) -> None:
        text = Mock(
            spec=[
                'show', 'collection', 'order', 'entries', 'tmdb',
                'held_titles',
            ],
            show='x',
            collection='',
            order='',
            entries={'s01e01': '  s01e01:'},
            tmdb=7,
            held_titles=True,
        )  # fmt: skip
        for label, state, expected in (
            (
                'the facts of a text that reads',
                'read',
                {
                    'show': 'x',
                    'collection': None,
                    'order': None,
                    'entries': 1,
                    'tmdb': 7,
                    'held_titles': 'true',
                },
            ),
            ('the bad line of an unreadable text', 'unreadable', {'line': 3}),
            ('none without a copy', 'absent', {}),
        ):
            with t.subTest(label):
                vars(t.info).pop('_facts', None)
                t.info._state = state
                t.info._text = text
                t.info._line = 3

                ret = t.info._facts

                t.assertEqual(ret, expected)

        with t.subTest('no value for a text without the line held_titles'):
            vars(t.info).pop('_facts', None)
            t.info._state = 'read'
            t.info._text = text
            text.held_titles = False

            ret = t.info._facts

            t.assertIsNone(ret['held_titles'])

    @patch(f'{SRC}.record_fields', autospec=True)
    def test__entry_records(t, record_fields: Mock) -> None:
        text = Mock(spec=['entries'], entries={'a': '  a:', 'b': '  b:'})
        for label, state, expected, calls in (
            (
                'a record per key of a text that reads',
                'read',
                [record_fields.return_value] * 2,
                [
                    call('entry', info='shows/x/INFO.yaml', key='a'),
                    call('entry', info='shows/x/INFO.yaml', key='b'),
                ],
            ),
            ('none for an unreadable text', 'unreadable', [], []),
        ):
            with t.subTest(label):
                vars(t.info).pop('_entry_records', None)
                record_fields.reset_mock()
                t.info._state = state
                t.info._text = text

                ret = t.info._entry_records

                t.assertEqual(ret, expected)
                t.assertEqual(record_fields.mock_calls, calls)


class CopyTests(TestCase):
    """Unit tests for video_library.tree.Copy."""

    def test_codes(t) -> None:
        for label, path, expected in (
            ('an episode', 'shows/x/s01/x.s01e02.a.mkv', [(1, 2)]),
            (
                'a double episode',
                'shows/x/s01/x.s01e02e03.mkv',
                [(1, 2), (1, 3)],
            ),
            ('a film', 'movies/f.2001/f.2001.mkv', []),
            ('none from a folder name', 'shows/x.s01e02.a/x.mkv', []),
            (
                'none from a digit of another script',
                'shows/x/s01/x.s01e0\u0662.mkv',
                [],
            ),
        ):
            with t.subTest(label):
                copy = tree.Copy(tree.ListedFile(path, 1), ())
                ret = copy.codes
                t.assertEqual(ret, expected)

    @patch(f'{SRC}.EpisodeName', autospec=True)
    def test__episode_name(t, episode_name: Mock) -> None:
        copy = tree.Copy(tree.ListedFile('shows/x/s01/x.s01e02.mkv', 1), ())

        ret = copy._episode_name

        t.assertIs(ret, episode_name.return_value)
        t.assertEqual(episode_name.mock_calls, [call('x.s01e02.mkv')])

    @patch(f'{SRC}.record_fields', autospec=True)
    @patch.object(tree.Copy, '_words', autospec=True, return_value='a')
    @patch.object(
        tree.Copy, '_code', new_callable=PropertyMock, return_value='s01e01'
    )
    def test_record(t, _code: Mock, words: Mock, record_fields: Mock) -> None:
        video = tree.ListedFile('shows/x/s01/x.s01e01.a.mkv', 20)
        copy = tree.Copy(video, (sentinel.srt,))

        ret = copy.record('x.')

        t.assertIs(ret, record_fields.return_value)
        t.assertEqual(words.mock_calls, [call(copy, 'x.')])
        t.assertEqual(
            record_fields.mock_calls,
            [
                call(
                    'copy',
                    path='shows/x/s01/x.s01e01.a.mkv',
                    code='s01e01',
                    words='a',
                    size=20,
                    followers=1,
                )
            ],
        )

    def test__code(t) -> None:
        for label, path, expected in (
            ('a double episode', 'shows/x/s01/x.s01e02e03.a.mkv', 's01e02e03'),
            ('none for a film', 'movies/f.2001/f.2001.mkv', None),
            (
                'none from a digit of another script',
                'shows/x/s01/x.s01e0\u0662.mkv',
                None,
            ),
        ):
            with t.subTest(label):
                copy = tree.Copy(tree.ListedFile(path, 1), ())
                ret = copy._code
                t.assertEqual(ret, expected)

    def test__words(t) -> None:
        for label, path, prefix, expected in (
            ('after the code', 'shows/x/s01/x.s01e01.a.ja.mkv', '', 'a.ja'),
            ('none after a bare code', 'shows/x/s01/x.s01e01.mkv', '', None),
            (
                'after the prefix',
                'movies/f1.2001/f1.2001.a.mkv',
                'f1.2001.',
                'a',
            ),
            ('none after a bare prefix', 'movies/f/f.mkv', 'f.', None),
            ('none without the prefix', 'movies/f/g.a.mkv', 'f.', None),
            ('none without a prefix', 'movies/f/extras/a.mkv', '', None),
        ):
            with t.subTest(label):
                copy = tree.Copy(tree.ListedFile(path, 1), ())
                ret = copy._words(prefix)
                t.assertEqual(ret, expected)

    def test__name(t) -> None:
        copy = tree.Copy(tree.ListedFile('shows/x/s01/x.s01e01.mkv', 1), ())

        ret = copy._name

        t.assertEqual(ret, 'x.s01e01.mkv')

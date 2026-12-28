from unittest import TestCase

from video_library import paths
from video_library.paths import Layout, LibraryPath, SubtitlePath


class CollectionsOfTests(TestCase):
    """Unit tests for video_library.paths.collections_of."""

    def test_names_each_folder_above_a_film_folder(t) -> None:
        for given, expected in (
            (['movies/c/f1/f1.mkv'], {'c'}),
            (['movies/c/f1/extras/f1.a.mkv'], {'c'}),
            (['movies/c//f1.mkv'], {'c'}),
            (['movies/c/f1/f1.mkv', 'movies/d/f2/sub/f2.mkv'], {'c', 'd'}),
            (['movies/c/extras/c.a.mkv'], set()),
            (['movies/f1/f1.mkv'], set()),
            (['shows/x/s01/x.s01e01.mkv'], set()),
            (['other/x/y/a.mkv'], set()),
        ):
            with t.subTest(given[-1]):
                ret = paths.collections_of(given)
                t.assertEqual(ret, expected)


class CollectionFoldersTests(TestCase):
    """Unit tests for video_library.paths.collection_folders."""

    def test_names_each_folder_of_movies_above_a_given_folder(t) -> None:
        for label, given, expected in (
            ('a film folder of a collection', ['movies/c/f1'], {'movies/c'}),
            ('a collection with a video', ['movies/c/f1', 'movies/c'], set()),
            ('a film folder', ['movies/f1'], set()),
            ('a season folder', ['shows/x/s01'], set()),
        ):
            with t.subTest(label):
                ret = paths.collection_folders(given)
                t.assertEqual(ret, expected)


class SingleFilmFoldersTests(TestCase):
    """Unit tests for video_library.paths.single_film_folders."""

    def test_names_each_folder_of_movies_with_a_video_of_its_own(t) -> None:
        for label, given, expected in (
            ('a film folder', ['movies/f.2001/f.mkv'], {'movies/f.2001'}),
            ('a film folder of a collection', ['movies/c/f/f.mkv'], set()),
            ('a video directly in movies', ['movies/f.mkv'], set()),
            ('a show folder', ['shows/x/x.s01e01.mkv'], set()),
        ):
            with t.subTest(label):
                ret = paths.single_film_folders(given)
                t.assertEqual(ret, expected)


class NomediaExtrasTests(TestCase):
    """Unit tests for video_library.paths.nomedia_extras."""

    def test_names_each_extras_folder_with_a_nomedia_file(t) -> None:
        for label, given, single_films, expected in (
            (
                'a collection',
                ['movies/c/extras/.nomedia'],
                (),
                {'movies/c/extras'},
            ),
            (
                'a single film',
                ['movies/f/extras/.nomedia'],
                ('movies/f',),
                set(),
            ),
            ('an empty top part', ['movies//extras/.nomedia'], (), set()),
            ('a film folder', ['movies/c/f/extras/.nomedia'], (), set()),
            ('a show folder', ['shows/x/extras/.nomedia'], (), set()),
            ('another file', ['movies/c/extras/c.a.mkv'], (), set()),
        ):
            with t.subTest(label):
                ret = paths.nomedia_extras(given, single_films)
                t.assertEqual(ret, expected)


class ReadPathTests(TestCase):
    """Unit tests for video_library.paths.read_path."""

    def test_reads_no_collection_by_default(t) -> None:
        ret = paths.read_path('movies/c/f/f.mkv')
        t.assertEqual(ret, LibraryPath('movies/c', 'f/f.mkv', 'movies', 'c'))

    def test_reads_the_top_folder_as_the_library_folder(t) -> None:
        for path, expected in (
            (
                'shows/x/s01/x.s01e01.mkv',
                ('shows/x', 's01/x.s01e01.mkv', 'shows', 'x'),
            ),
            (
                'shows/c/s01/c.s01e01.mkv',
                ('shows/c', 's01/c.s01e01.mkv', 'shows', 'c'),
            ),
            (
                'movies/f/extras/f.t.mkv',
                ('movies/f', 'extras/f.t.mkv', 'movies', 'f'),
            ),
            ('movies/c/INFO.yaml', ('movies/c', 'INFO.yaml', 'movies', 'c')),
            ('movies/c/f', ('movies/c', 'f', 'movies', 'c')),
            ('movies/.nomedia', ('movies/.nomedia', '', 'movies', '.nomedia')),
            ('shows', ('shows', '', 'shows', '')),
        ):
            with t.subTest(path):
                ret = paths.read_path(path, ('c',))
                t.assertEqual(ret, LibraryPath(*expected))

    def test_reads_a_film_folder_of_a_named_collection(t) -> None:
        for path, expected in (
            ('movies/c/f/f.mkv', ('movies/c/f', 'f.mkv', 'movies', 'c')),
            (
                'movies/c/f/extras/f.t.mkv',
                ('movies/c/f', 'extras/f.t.mkv', 'movies', 'c'),
            ),
        ):
            with t.subTest(path):
                ret = paths.read_path(path, ('c',))
                t.assertEqual(ret, LibraryPath(*expected))

    def test_keeps_the_collection_folder_for_its_extras(t) -> None:
        ret = paths.read_path('movies/c/extras/c.t.mkv', ('c',))
        t.assertEqual(
            ret, LibraryPath('movies/c', 'extras/c.t.mkv', 'movies', 'c')
        )

    def test_reads_a_path_outside_the_roots(t) -> None:
        for path, expected in (
            ('in/f.mkv', ('', 'in/f.mkv', '', '')),
            ('f.mkv', ('', 'f.mkv', '', '')),
            ('_removed.txt', ('', '_removed.txt', '', '')),
        ):
            with t.subTest(path):
                ret = paths.read_path(path)
                t.assertEqual(ret, LibraryPath(*expected))


class LiesInExtrasTests(TestCase):
    """Unit tests for video_library.paths.lies_in_extras."""

    def test_names_the_extras_folders(t) -> None:
        for folder, expected in (
            ('shows/x/extras', True),
            ('shows/x/extras/more', True),
            ('movies/x.2001/extras', True),
            ('movies/c/extras', True),
            ('movies/c/f.2001/extras', True),
            ('shows/x', False),
            ('shows/extras', False),
            ('movies/x.2001', False),
            ('movies/extras', False),
            ('movies/x.2001/f.2001/extras', False),
            ('extras', False),
        ):
            with t.subTest(folder):
                ret = paths.lies_in_extras(folder, {'c'})
                t.assertIs(ret, expected)


class LibraryPathTests(TestCase):
    """Unit tests for video_library.paths.LibraryPath."""

    def test_sub(t) -> None:
        for inner, expected in (
            ('s01/x.s01e01.mkv', 's01'),
            ('extras/sub/x.a.mkv', 'extras/sub'),
            ('x.s01e01.mkv', ''),
        ):
            with t.subTest(inner):
                library_path = LibraryPath('shows/x', inner, 'shows', 'x')
                ret = library_path.sub
                t.assertEqual(ret, expected)

    def test_name(t) -> None:
        for inner, expected in (
            ('s01/x.s01e01.mkv', 'x.s01e01.mkv'),
            ('x.s01e01.mkv', 'x.s01e01.mkv'),
            ('', ''),
        ):
            with t.subTest(inner):
                library_path = LibraryPath('shows/x', inner, 'shows', 'x')
                ret = library_path.name
                t.assertEqual(ret, expected)

    def test_in_extras(t) -> None:
        for inner, expected in (
            ('extras/x.a.mkv', True),
            ('extras/sub/x.a.mkv', True),
            ('s01/extras/x.a.mkv', False),
            ('extras.d/x.a.mkv', False),
            ('x.a.mkv', False),
        ):
            with t.subTest(inner):
                library_path = LibraryPath('shows/x', inner, 'shows', 'x')
                ret = library_path.in_extras
                t.assertIs(ret, expected)

    def test_in_film(t) -> None:
        for folder, expected in (
            ('movies/c/f1', True),
            ('movies/c/', True),
            ('movies/c', False),
            ('shows/x', False),
            ('', False),
        ):
            with t.subTest(folder):
                library_path = LibraryPath(folder, 'a.mkv', 'movies', 'c')
                ret = library_path.in_film
                t.assertIs(ret, expected)


class LayoutTests(TestCase):
    """Unit tests for video_library.paths.Layout."""

    def test_of(t) -> None:
        for folder, expected in (
            ('shows/x', Layout('shows', 'x')),
            ('movies/f', Layout('movies', 'f')),
            ('movies/c/f1', Layout('movies', 'c', 'f1')),
            ('movies/c/f1/extras', Layout('movies', 'c', 'f1/extras')),
            ('shows/x/', Layout('shows', 'x', '')),
            ('movies/', Layout('movies', '')),
            ('movies//f1', Layout('movies', '', 'f1')),
            ('movies', Layout('movies')),
        ):
            with t.subTest(folder):
                ret = Layout.of(folder)
                t.assertEqual(ret, expected)
                t.assertEqual(ret.folder, folder)

    def test_folder(t) -> None:
        for layout, expected in (
            (Layout('shows', 'x'), 'shows/x'),
            (Layout('movies', 'c', 'f1'), 'movies/c/f1'),
            (Layout('shows', 'x', ''), 'shows/x/'),
            (Layout('movies', ''), 'movies/'),
            (Layout('movies', '', 'f1'), 'movies//f1'),
            (Layout('movies'), 'movies'),
        ):
            with t.subTest(expected):
                ret = layout.folder
                t.assertEqual(ret, expected)

    def test_extras(t) -> None:
        for layout, expected in (
            (Layout('movies', 'c'), 'movies/c/extras'),
            (Layout('movies', 'c', 'f1'), 'movies/c/f1/extras'),
        ):
            with t.subTest(expected):
                ret = layout.extras
                t.assertEqual(ret, expected)

    def test_info(t) -> None:
        for layout, expected in (
            (Layout('shows', 'x'), 'shows/x/INFO.yaml'),
            (Layout('movies', 'c', 'f1'), 'movies/c/f1/INFO.yaml'),
            (Layout('movies', ''), 'movies//INFO.yaml'),
        ):
            with t.subTest(expected):
                ret = layout.info
                t.assertEqual(ret, expected)

    def test_show_nfo(t) -> None:
        layout = Layout('shows', 'x')
        ret = layout.show_nfo
        t.assertEqual(ret, 'shows/x/tvshow.nfo')

    def test_season(t) -> None:
        for season, expected in (
            (0, 'shows/x/s00'),
            (1, 'shows/x/s01'),
            (100, 'shows/x/s100'),
        ):
            with t.subTest(season):
                layout = Layout('shows', 'x')
                ret = layout.season(season)
                t.assertEqual(ret, expected)


class SubtitlePathTests(TestCase):
    """Unit tests for video_library.paths.SubtitlePath."""

    def test_of(t) -> None:
        for label, path, expected in (
            ('beside its video', 'x/s1/a.srt', ('x/s1', '', False)),
            ('in a subtitle folder', 'x/Subs/a.srt', ('x', '', True)),
            ('in a key folder', 'x/SUBTITLES/k/a.srt', ('x', 'k', True)),
            ('below a key folder', 'x/subs/k/b/a.srt', ('x', 'k', True)),
            (
                'in the last of 2',
                'x/Subs/k/Subs/a.srt',
                ('x/Subs/k', '', True),
            ),
            ('with the name of a subtitle folder', 'x/subs', ('x', '', False)),
            ('without a folder', 'a.srt', ('', '', False)),
            ('in a top subtitle folder', 'Subs/k/a.srt', ('', 'k', True)),
        ):
            with t.subTest(label):
                ret = SubtitlePath.of(path)
                t.assertEqual(ret, SubtitlePath(*expected))


class IsVideoTests(TestCase):
    """Unit tests for video_library.paths.is_video."""

    def test_reads_the_extension_in_lower_case(t) -> None:
        for path, expected in (
            ('x/a.mkv', True),
            ('x/a.MKV', True),
            ('x/a.srt', False),
        ):
            with t.subTest(path):
                ret = paths.is_video(path)
                t.assertEqual(ret, expected)


class InRemovedTests(TestCase):
    """Unit tests for video_library.paths.in_removed."""

    def test_in_removed(t) -> None:
        for path, expected in (
            ('_removed', True),
            ('_removed/a/b.nfo', True),
            ('_removed.txt', False),
            ('a/_removed/b.nfo', False),
        ):
            with t.subTest(path):
                ret = paths.in_removed(path)
                t.assertEqual(ret, expected)

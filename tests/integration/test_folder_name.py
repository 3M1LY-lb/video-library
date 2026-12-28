"""Integration tests for video_library.folder_name: the folders that the
commands find for 1 title, with a save file and a TMDb cache on disk."""

import tomllib
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import mkdtemp
from typing import Any
from unittest import TestCase

from tests.integration.test_show_title import pin, scratch, show
from tests.integration.test_tidy import film_document, store, write_save_file
from video_library.cli import main
from video_library.folder_name import FolderName


def write_library(
    base: Path, folders: list[str], titles: list[dict[str, Any]]
) -> None:
    """Write below `base` the save file of a library with 1 video in each
    folder of `folders`, and the cache entries `titles`."""
    entries = [
        entry
        for folder in folders
        for entry in (('d', folder), ('f', f'{folder}/x.s01e01.mkv'))
    ]
    write_save_file(base / 'lib.json', base / 'drive', entries)
    for document in titles:
        store(base / 'cache', document)


def identified(base: Path, kind: str, name: str = 'Title.X.2001') -> str:
    """Return the text that identify prints for the arrival folder `name`
    with the type `kind`."""
    arrival = base / 'drive' / 'in' / name
    arrival.mkdir(parents=True)
    (arrival / 'x.s02e01.mkv').write_bytes(b'x')
    with redirect_stdout(StringIO()) as printed:
        main(
            ['identify', str(arrival), '--type', kind,
             '--batch', f'{base}/lib.json', '--cache', f'{base}/cache']
        )  # fmt: skip
    return printed.getvalue()


def matched(printed: str) -> list[str]:
    """Return the library folder of each `match` record of `printed`."""
    records = [line.split('\t') for line in printed.splitlines()]
    return [
        field.removeprefix('path=')
        for name, *fields in records
            if name == 'match'
        for field in fields
            if field.startswith('path=')
    ]  # fmt: skip


def tidied(base: Path, folder: str) -> int:
    """Return the TMDb id of the title that tidy finds for `folder`."""
    out = Path(mkdtemp(dir=base)) / 'tidy'
    with redirect_stdout(StringIO()):
        main(
            ['tidy', folder, '--batch', f'{base}/lib.json',
             '--cache', f'{base}/cache', '--out', str(out)]
        )  # fmt: skip
    # The last rule is the rule of the title of the folder.
    return tomllib.loads((out / 'catalog.toml').read_text())['rule'][-1][
        'tmdb'
    ]


class CutTitleTests(TestCase):
    """Integration tests for video_library.identity.Identity: an arrival
    name with a word that Kodi cuts."""

    def setUp(t) -> None:
        t.base = scratch(t)

    def assert_title(
        t, kind: str, name: str, titles: list[dict[str, Any]], expected: str
    ) -> None:
        """Assert that identify prints `expected` for the arrival `name`
        beside the cache entries `titles`, and asks about the cut words only
        when `expected` is that question."""
        base = t.base / str(len(list(t.base.iterdir())))
        base.mkdir()
        write_library(base, ['movies/other.2001'], titles)

        ret = identified(base, kind, name)

        t.assertIn(expected, ret)
        asks = 'question: Kodi cuts words of the arrival name'
        t.assertEqual(asks in ret, expected.startswith(asks), ret)

    def test_film(t) -> None:
        def film(ident: int, title: str, year: int = 2001) -> dict[str, Any]:
            return film_document({'title': title, 'year': year}, ident)

        def asks(words: str, title: str = 'Tale') -> str:
            return (
                'question: Kodi cuts words of the arrival name, and the cache '
                f"holds no '{words}' of 2001, but '{title}' of 2001: --id 1002 "
                'for that title (for another title, its id), or lookup take '
                f"--answer <file> for '{words}'\n"
            )

        tale, extended = film(1002, 'Tale'), film(1001, 'Tale Extended')
        extended_asks = asks('tale extended')
        taken, whole = 'new\tpath=movies/tale.2001/', 'film\tid=1001\t'
        dated = 'question: the name gives 2001 and the cache gives 2005: '
        later = film(1001, 'Tale Extended', 2005)
        bare = film(1001, 'Tale Extended')
        del bare['facts']['year']
        undated = 'question: the name gives 2001 and the cache gives none: '
        big, tab = film(1001, 'The Big'), film(1002, 'The Big Tab')
        tab_asks = asks('the big tab 3d', 'The Big Tab')
        missing = 'question: no cache entry: lookup take --answer <file> or '
        wordless = '\tstop=no word in the name: give a name with a letter or '
        for name, films, expected in (
            ('The.Big.Tab.3D.2001', [tab, big], tab_asks),
            ('The.Big.Tab.3D.2001', [big], missing),
            ('Tale.HSBS.3D.2001', [tale], missing),
            ('!!.Limited.2001', [film(1001, 'Limited')], wordless),
            (
                'Tale.Extended.2001',
                [film(1002, 'Tale\\')],
                asks('tale extended', 'Tale\\\\\\\\'),
            ),
            ('Tale.Extended.Tab.3D.2001', [extended], missing),
            ('Tale.Extended.2001.1080p-GRP', [tale], extended_asks),
            ('Tale.Extended.2001.1080p-GRP', [tale, extended], whole),
            ('Tale.Extended.2001.1080p-GRP', [tale, later], extended_asks),
            ('Tale.Extended.2001.1080p-GRP', [tale, bare], undated),
            ('Tale.Extended.2001', [film(1002, 'Tale', 2005)], dated),
            ('Tale.3D.2001', [tale], asks('tale 3d')),
            ('tale.opus.2001', [tale], asks('tale opus')),
            ('Tale.2001.Extended.1080p-GRP', [tale, extended], taken),
            ('Tale.3D.HSBS.2001', [tale], taken),
            ('Tale.Extended.1080p-GRP', [tale], taken),
            ('Tale.Extended', [tale, extended], whole),
        ):
            with t.subTest(name, films=[film['facts'] for film in films]):
                t.assert_title('film', name, films, expected)

    def test_series(t) -> None:
        show_x = show(7, 'Show X', 2001)
        extended = show(8, 'Show X Extended', 2001)
        asks = (
            'question: Kodi cuts words of the arrival name, and the cache '
            "holds no 'show x extended'{}, but 'Show X' of 2001: --id 7 for "
            'that title (for another title, its id), or lookup take '
            '--answer <file> for '
            "'show x extended'\n"
        )
        undated = asks.format('')
        taken, whole = 'new\tpath=shows/show.x\t', 'title\tid=8\t'
        for name, shows, expected in (
            ('Show.X.Extended.S01', [show_x], undated),
            ('Show.X.Extended.S01.1080p-GRP', [show_x], undated),
            ('Show.X.Extended.S01', [show_x, extended], whole),
            ('Show.X.Extended.S01', [extended], whole),
            ('Show.X.Extended.2001.S01', [show_x], asks.format(' of 2001')),
            ('Show.X.S01.Extended.1080p', [show_x, extended], taken),
            ('Show.X.3D.HSBS.S01', [show_x], taken),
            ('Show.X.Extended', [show_x], taken),
            ('Show.X.Extended', [show_x, extended], whole),
        ):
            with t.subTest(name, shows=len(shows)):
                t.assert_title('series', name, shows, expected)


class FolderNameTests(TestCase):
    """Integration tests for video_library.folder_name.FolderName: the
    commands read 1 title from the name of 1 library folder."""

    def setUp(t) -> None:
        t.base = scratch(t)

    def test_misread_title(t) -> None:
        for name, expected in (
            ('show.1080p', 'show'),
            ('show.3d', 'show'),
            ('show.3d.2001', 'show'),
            ('show.opus', 'show'),
            ('show', ''),
            ('the.show', ''),
            ('show.7', ''),
            ('7.shows', ''),
            ('show.part.two', ''),
            ('show.of.the.night', ''),
            ('show.x.2001', ''),
            ('tale.sample', ''),
        ):
            with t.subTest(name):
                ret = FolderName(name).misread_title
                t.assertEqual(ret, expected)

    def test_forms(t) -> None:
        films = [
            film_document({'title': 'Title X', 'year': 2001}, 1001),
            film_document({'title': 'Title X', 'year': 2011}, 1002),
        ]
        shows = [show(1001, 'Title X', 2001), show(1002, 'Title X', 2011)]
        for kind, side, titles in (
            ('film', 'movies', films),
            ('series', 'shows', shows),
        ):
            for form in ('title.x.{}', 'Title X ({})', 'Title_X_[{}]'):
                with t.subTest(kind=kind, form=form):
                    base = Path(mkdtemp(dir=t.base))
                    folders = [
                        f'{side}/{form.format(year)}' for year in (2001, 2011)
                    ]
                    write_library(base, folders, titles)

                    ret = (
                        matched(identified(base, kind)),
                        [tidied(base, folder) for folder in folders],
                    )

                    t.assertEqual(ret, (folders[:1], [1001, 1002]))

        for kind, folder, title, line in (
            (
                'film',
                'movies/!!.2001',
                film_document({'title': '2001'}, 1001),
                'new\tpath=movies/2001/2001.mkv\tfree=yes',
            ),
            (
                'series',
                'shows/!!.2001',
                show(1001, '2001', None),
                'new\tpath=shows/2001\tfree=yes',
            ),
        ):
            with t.subTest('a title without a letter or a digit', kind=kind):
                base = Path(mkdtemp(dir=t.base))
                write_library(base, [folder], [title])

                ret = identified(base, kind, '2001')

                t.assertIn(line, ret.splitlines())
                t.assertNotIn(folder, ret)

    def test_pin(t) -> None:
        films = [
            film_document({'title': 'Title X', 'year': 2001}, 1001),
            film_document({'title': '2001', 'year': 2001}, 1002),
        ]
        shows = [show(1001, 'Title X', 2001), show(1002, '2001', 2001)]
        for kind, word, folder, titles in (
            ('film', 'film', 'movies/!!.2001', films),
            ('tv', 'show', 'shows/!!.2001', shows),
        ):
            with t.subTest('finds the folder by its whole name', kind=kind):
                base = Path(mkdtemp(dir=t.base))
                write_library(base, [folder], titles)
                pin(base, '!!.2001', 1001, kind)

                ident = tidied(base, folder)
                ret = identified(base, 'film' if kind == 'film' else 'series')

                t.assertEqual(ident, 1001)
                t.assertIn(
                    f'question: the library holds the {word} at another '
                    f'name: run tidy on it first\tpath={folder}',
                    ret,
                )

        with t.subTest('tidy asks for the pin beside a show of the year word'):
            base = Path(mkdtemp(dir=t.base))
            write_library(base, ['shows/!!.2001'], shows)

            with redirect_stdout(StringIO()) as printed:
                main(
                    ['tidy', 'shows/!!.2001', '--batch', f'{base}/lib.json',
                     '--cache', f'{base}/cache', '--out', f'{base}/tidy']
                )  # fmt: skip

            t.assertIn(
                "'lookup pin --kind tv --name 2001 --id <id>'",
                printed.getvalue(),
            )

    def test_year(t) -> None:
        folder = 'movies/!!.2001'
        write_library(t.base, [folder], [])

        with redirect_stdout(StringIO()) as printed:
            main(
                ['inspect', 'node', '--batch', f'{t.base}/lib.json',
                 '--path', folder]
            )  # fmt: skip
        node = printed.getvalue().splitlines()[0]

        t.assertIn('\tname=!!\tyear=2001\t', node)

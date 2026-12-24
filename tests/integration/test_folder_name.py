"""Integration tests for video_library.folder_name: the folders that the
commands find for 1 title, with a save file and a TMDb cache on disk."""

import tomllib
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import mkdtemp
from typing import Any
from unittest import TestCase

from tests.integration.test_show_title import scratch, show
from tests.integration.test_tidy import film_document, store, write_save_file
from video_library.cli import main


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


def pin(base: Path, kind: str, name: str, ident: int) -> None:
    """Pin the name `name` of `kind` to the TMDb id `ident`."""
    with redirect_stdout(StringIO()):
        main(
            ['lookup', 'pin', '--kind', kind, '--name', name,
             '--id', str(ident), '--cache', f'{base}/cache']
        )  # fmt: skip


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


class FolderNameTests(TestCase):
    """Integration tests for video_library.folder_name.FolderName: the
    commands read 1 title from the name of 1 library folder."""

    def setUp(t) -> None:
        t.base = scratch(t)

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

        for kind, folder, title in (
            ('film', 'movies/!!.2001', film_document({'title': '2001'}, 1001)),
            ('series', 'shows/!!.2001', show(1001, '2001', None)),
        ):
            with t.subTest('a title without a letter or a digit', kind=kind):
                base = Path(mkdtemp(dir=t.base))
                write_library(base, [folder], [title])

                ret = identified(base, kind, '2001')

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
                pin(base, kind, '!!.2001', 1001)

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

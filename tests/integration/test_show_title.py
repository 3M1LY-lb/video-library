"""Integration tests for video_library.show_title: the name that the
commands give a show folder, with a save file and a TMDb cache on disk."""

import tomllib
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from typing import Any
from unittest import TestCase

from tests.integration.test_tidy import show_document, store, write_save_file
from video_library.cli import main


def show(ident: int, title: str, year: int | None) -> dict[str, Any]:
    """Return the cache entry of the show `ident`; without a year for
    None."""
    document = show_document()
    facts = {**document['facts'], 'title': title, 'year': year}
    if year is None:
        del facts['year']
    page = f'https://www.themoviedb.org/tv/{ident}'
    return {**document, 'id': ident, 'pages': [page], 'facts': facts}


def write_library(
    base: Path, folders: list[str], shows: list[dict[str, Any]]
) -> None:
    """Write below `base` the save file of a library with 1 episode in each
    show folder of `folders`, and the cache entries `shows`."""
    entries = [
        entry
        for folder in folders
        for entry in (
            ('d', f'shows/{folder}'),
            ('d', f'shows/{folder}/s01'),
            ('f', f'shows/{folder}/s01/x.s01e01.mkv'),
        )
    ]
    write_save_file(base / 'lib.json', base / 'drive', entries)
    for document in shows:
        store(base / 'cache', document)


def pin(base: Path, name: str, ident: int) -> None:
    """Pin the show name `name` to the id `ident` in the cache of `base`."""
    with redirect_stdout(StringIO()):
        main(
            ['lookup', 'pin', '--kind', 'tv', '--name', name,
             '--id', str(ident), '--cache', f'{base}/cache']
        )  # fmt: skip


def tidied(base: Path, folder: str) -> str:
    """Return the show name that tidy gives the show folder `folder` of the
    library of `base`, or its printed text without a catalog."""
    out = Path(mkdtemp(dir=base)) / 'tidy'
    with redirect_stdout(StringIO()) as printed:
        main(
            ['tidy', f'shows/{folder}', '--batch', f'{base}/lib.json',
             '--cache', f'{base}/cache', '--out', str(out)]
        )  # fmt: skip
    catalog = out / 'catalog.toml'
    if not catalog.exists():
        return printed.getvalue()
    # The last rule is the show rule of the folder.
    return tomllib.loads(catalog.read_text())['rule'][-1]['show']


def scratch(t: TestCase) -> Path:
    """Return a new folder that `t` removes at its end."""
    folder = TemporaryDirectory()
    t.addCleanup(folder.cleanup)
    return Path(folder.name)


class TidyShowTests(TestCase):
    """Integration tests for the show name of video_library.tidy.Tidy."""

    def setUp(t) -> None:
        t.base = scratch(t)

    def test__show(t) -> None:
        with t.subTest('takes the year of the folder name'):
            base = t.base / 'folder-year'
            base.mkdir()
            write_library(
                base,
                ['show.x.2001', 'show.x.2011'],
                [show(1001, 'Show X', None)],
            )
            pin(base, 'show.x', 1001)

            ret = tidied(base, 'show.x.2001')

            t.assertEqual(ret, 'show.x.2001')

        with t.subTest('reads back a title that ends in a year word'):
            base = t.base / 'title-year'
            base.mkdir()
            write_library(
                base, ['show.1999.2001'], [show(1003, 'Show 1999', 2001)]
            )

            ret = tidied(base, 'show.1999.2001')

            t.assertEqual(ret, 'show.1999.2001')

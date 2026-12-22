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


def identified(base: Path, kind: str) -> list[str]:
    """Return each library folder that identify matches to the arrival of
    `Title X` of 2001 with the type `kind`."""
    arrival = base / 'drive' / 'in' / 'Title.X.2001'
    arrival.mkdir(parents=True)
    (arrival / 'x.s02e01.mkv').write_bytes(b'x')
    with redirect_stdout(StringIO()) as printed:
        main(
            ['identify', str(arrival), '--type', kind,
             '--batch', f'{base}/lib.json', '--cache', f'{base}/cache']
        )  # fmt: skip
    records = [line.split('\t') for line in printed.getvalue().splitlines()]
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


class FolderNameTests(TestCase):
    """Integration tests for video_library.folder_name.FolderName: both
    commands find 1 title in 1 library."""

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
                        identified(base, kind),
                        [tidied(base, folder) for folder in folders],
                    )

                    t.assertEqual(ret, (folders[:1], [1001, 1002]))

"""Integration tests for video_library.film_folder: the question of identify
on a held film folder, and the name that tidy gives the folder."""

import tomllib
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import mkdtemp
from unittest import TestCase

from tests.integration.test_folder_name import write_library
from tests.integration.test_show_title import scratch
from tests.integration.test_tidy import film_document
from video_library.cli import main


def question(base: Path, *flags: str) -> str:
    """Return the question lines of identify on an arrival of `Film X` of
    2001 beside the library of `base`."""
    folder = base / 'drive' / 'in' / 'Film.X.2001'
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'x.mkv').write_bytes(b'x')
    with redirect_stdout(StringIO()) as printed:
        main(
            ['identify', str(folder), '--batch', f'{base}/lib.json',
             '--cache', f'{base}/cache', *flags]
        )  # fmt: skip
    return '\n'.join(
        line
        for line in printed.getvalue().splitlines()
            if line.startswith('question:')
    )  # fmt: skip


def tidied(base: Path, folder: str) -> str:
    """Return the film name that tidy gives the film folder `folder`."""
    out = Path(mkdtemp(dir=base)) / 'tidy'
    with redirect_stdout(StringIO()):
        main(
            ['tidy', folder, '--batch', f'{base}/lib.json',
             '--cache', f'{base}/cache', '--out', str(out)]
        )  # fmt: skip
    # The last rule is the rule of the film of the folder.
    rules = tomllib.loads((out / 'catalog.toml').read_text())['rule']
    return rules[-1]['movie']


class FilmFolderTests(TestCase):
    """Integration tests for video_library.film_folder.FilmFolder: both
    commands read a held film folder."""

    def setUp(t) -> None:
        t.base = scratch(t)

    def test_library_name(t) -> None:
        label = 'question: the library holds the title: --label <word>'
        tidy = (
            'question: the library holds the film at another name: run tidy '
            'on it first'
        )
        for folder, holds, expected in (
            ('film.x.2001', 'film.x 2001', label),
            ('Film X (2001)', 'Film X (2001)', tidy),
            ('film.x', 'film.x', tidy),
        ):
            with t.subTest(folder):
                write_library(t.base, [f'movies/{folder}'], [film_document()])

                ret = (question(t.base), tidied(t.base, f'movies/{folder}'))

                t.assertEqual(
                    ret,
                    (
                        f'{expected}\tpath=movies/{folder}\tholds={holds}',
                        'film.x.2001',
                    ),
                )

        with t.subTest('an entry without a year'):
            film = film_document({'title': 'Film X'})
            write_library(t.base, ['movies/Film X (2001)'], [film])

            ret = question(t.base, '--id', '1001', '--label', 'extended')

            t.assertEqual(
                ret,
                'question: the library holds the film at another name: rename '
                'its folder by hand to film.x.2001'
                '\tpath=movies/Film X (2001)\tholds=Film X (2001)',
            )

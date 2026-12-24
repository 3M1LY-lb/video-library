"""CLI test for the output of identify and tidy on a library whose folders
have their library names."""

import re
from pathlib import Path
from unittest import TestCase

from tests.cli.test_cli import run
from tests.integration.test_folder_name import write_library
from tests.integration.test_show_title import scratch, show
from tests.integration.test_tidy import film_document

GOLDEN = Path(__file__).with_name('present-names.txt')
FOLDERS = [
    'movies/c/010.0.film.z.2001',
    'movies/film.x.2001',
    'movies/word.word.2001',
    'movies/wordword.2001',
    'shows/show.x.2001',
    'shows/show.x.2011',
    'shows/word.word',
]
TITLES = [
    film_document({'title': 'Word Word', 'year': 2001}, 1001),
    film_document({'title': 'Wordword', 'year': 2001}, 1002),
    film_document(
        {'title': 'Film X', 'original_title': 'Film Y', 'year': 2001}, 1003
    ),
    film_document({'title': 'Film Z', 'year': 2001}, 1004),
    show(7, 'Show X', 2001),
    show(8, 'Show X', 2011),
    show(9, 'Word Word', 2001),
]
ARRIVALS = [
    ('Word.Word.2001', '--label', 'extended'),
    ('Wordword.2001', '--label', 'extended'),
    ('Film.X.2001',),
    ('Film.X.2001', '--label', 'extended'),
    ('Film.Z.2001', '--custom-collection', 'c', '--order', '010.0'),
    ('Show.X.2001.S02', '--type', 'series'),
    ('Show.X.2011.S02', '--type', 'series'),
    ('Word.Word.S02', '--type', 'series'),
]


class PresentNamesTests(TestCase):
    """CLI tests for video-library identify and tidy on present names."""

    def test_output(t) -> None:
        t.maxDiff = None
        base = scratch(t)
        ret = transcript(base)
        t.assertEqual(ret, GOLDEN.read_text(encoding='utf-8'))


def transcript(base: Path) -> str:
    """Return each command on the library below `base`, with its output, the
    path of `base` and the times aside."""
    write_library(base, FOLDERS, TITLES)
    lines = []
    for arrival, *flags in ARRIVALS:
        folder = base / 'drive' / 'in' / arrival
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'x.s02e01.mkv').write_bytes(b'x')
        lines += _printed(base, 'identify', str(folder), *flags)
    for index, name in enumerate(FOLDERS):
        if name.count('/') == 1:
            lines += _printed(
                base, 'tidy', name, '--out', f'{base}/tidy-{index}'
            )
    return '\n'.join(lines).replace(str(base), '<base>') + '\n'


def _printed(base: Path, *words: str) -> list[str]:
    """Return the command of `words` and the lines that it prints, without
    the dates of the run."""
    ret = run(
        *words, '--batch', f'{base}/lib.json', '--cache', f'{base}/cache'
    )
    return [
        f'$ {" ".join(words)}',
        *(
            '\t'.join(
                field
                for field in re.sub(
                    '(--verified-on=)[0-9-]+', r'\1<day>', line
                ).split('\t')
                    if not field.startswith('fetched=')
            )
            for line in (ret.stdout + ret.stderr).splitlines()
        ),
        f'exit {ret.returncode}',
    ]  # fmt: skip

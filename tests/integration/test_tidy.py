"""Integration tests for video_library.tidy, with a save file and a TMDb
cache on disk."""

import json
import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest import TestCase

from video_library.batch import SaveFile
from video_library.catalog import Catalog
from video_library.tidy import Tidy, _rule_table, _ruling_table
from video_library.tmdb import Cache

ENTRIES = [('d', 'shows/x'), ('f', 'shows/x/a.mkv')]


def write_save_file(
    path: Path, root: Path, entries: list[tuple[str, str]]
) -> None:
    """Write at `path` the save file of the library at `root` with
    `entries`, each a kind and a path, with the size 1."""
    files = [
        {'path': entry, 'kind': kind, 'size': 1, 'mtime_ns': None, 'facts': {}}
        for kind, entry in entries
    ]
    document = {
        'format': 'video-library-batch',
        'version': 1,
        'root': str(root),
        'state': {},
        'files': files,
    }
    path.write_text(json.dumps(document))


def show_document() -> dict[str, Any]:
    """Return the cache entry of the show `x`, id 1001, read 1 day ago:
    specials and 1 regular season."""
    fetched = datetime.now(UTC) - timedelta(days=1)
    return {
        'format': 'video-library-tmdb',
        'version': 1,
        'kind': 'tv',
        'id': 1001,
        'language': 'en-US',
        'fetched': fetched.strftime('%Y-%m-%dT%H:%M:%SZ'),
        'feeder': 'website',
        'pages': ['https://www.themoviedb.org/tv/1001'],
        'facts': {
            'title': 'x',
            'year': 2001,
            'seasons': [
                {
                    'number': 0,
                    'name': 'Specials',
                    'episodes': [{'number': 1, 'title': 'f1'}],
                },
                {
                    'number': 1,
                    'name': 'Season 1',
                    'episodes': [
                        {'number': 1, 'title': 'Pilot One'},
                        {'number': 2, 'title': 'Second'},
                    ],
                },
            ],
        },
    }


def store(cache: Path, document: dict[str, Any]) -> None:
    """Write `document` as the entry of its title in the cache `cache`."""
    path = cache / document['kind'] / f'{document["id"]}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document))


class TidyTests(TestCase):
    """Integration tests for video_library.tidy.Tidy."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)
        t.root = t.base / 'drive'
        write_save_file(t.base / 'lib.json', t.root, ENTRIES)
        t.cache = Cache(t.base / 'cache', datetime.now(UTC))
        t.tidy = Tidy('shows/x', SaveFile(t.base / 'lib.json'), t.cache)

    def test_write(t) -> None:
        with t.subTest('stops when --out exists'):
            out = t.base / 'old'
            out.mkdir()

            with t.assertRaises(ValueError) as caught:
                t.tidy.write(out)

            t.assertEqual(
                str(caught.exception),
                f'--out exists: {out}; give a new folder',
            )

        with t.subTest('stops when --out is a dangling link'):
            out = t.base / 'link'
            out.symlink_to(t.base / 'missing')

            with t.assertRaises(ValueError) as caught:
                t.tidy.write(out)

            t.assertEqual(
                str(caught.exception),
                f'--out exists: {out}; give a new folder',
            )

        with t.subTest('stops when --out lies inside the library root'):
            out = t.root / 'tidy'

            with t.assertRaises(ValueError) as caught:
                t.tidy.write(out)

            t.assertEqual(
                str(caught.exception),
                f'--out lies inside the library root {t.root}; give a folder '
                'outside it',
            )

        with t.subTest('writes the listing'):
            out = t.base / 'tidy'

            t.tidy.write(out)

            t.assertEqual(
                (out / 'listing.tsv').read_text(),
                'd\t0\tshows/x\nf\t1\tshows/x/a.mkv\n',
            )
            t.assertFalse((out / 'catalog.toml').exists())

        with t.subTest('writes the catalog of the show'):
            out = t.base / 'catalog'
            store(t.base / 'cache', show_document())
            tidy = Tidy('shows/x', SaveFile(t.base / 'lib.json'), t.cache)

            tidy.write(out)

            t.assertIn(
                '[[rule]]\nmatch = "^shows/x/"\nshow = "x"\n'
                'regular_seasons = 1\ntmdb = 1001\n',
                (out / 'catalog.toml').read_text(),
            )


class RuleTableTests(TestCase):
    """Integration tests for video_library.tidy._rule_table with the
    catalog reader."""

    def test__rule_table(t) -> None:
        for name in (
            "a'b.mkv",
            'a"b.mkv',
            'a\\b.mkv',
            'a\nb.mkv',
            '[a].mkv',
            'a.*+?(b)|^${1}.mkv',
        ):
            with t.subTest(repr(name)):
                path = f'shows/x/{name}'
                others = [
                    f'{path}x',
                    f'x{path}',
                    f'{path}\n',
                    path.replace('.', '_'),
                ]

                ret = _rule_table(path, 'action = "keep"\n', '')

                catalog = Catalog(ret)
                rule = catalog.rule(path)
                t.assertEqual(len(tomllib.loads(ret)['rule']), 1)
                t.assertEqual(rule.action if rule else None, 'keep')
                t.assertEqual(
                    [catalog.rule(other) for other in others],
                    [None] * len(others),
                )


class RulingTableTests(TestCase):
    """Integration tests for video_library.tidy._ruling_table with the
    catalog reader."""

    def test__ruling_table(t) -> None:
        ret = _ruling_table('no-code.1', 'shows/x/a"b.mkv', 'no-code')

        ruling = Catalog(ret).rulings['no-code.1']
        t.assertEqual(
            (ruling.case, tuple(ruling.options), ruling.recommendation),
            (
                'shows/x/a"b.mkv: a video without an episode code',
                ('remove', 'keep'),
                'remove',
            ),
        )

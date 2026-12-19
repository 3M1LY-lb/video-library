"""Integration tests for video_library.tidy, with a save file and a TMDb
cache on disk."""

import json
import tomllib
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest import TestCase

from video_library.batch import SaveFile
from video_library.catalog import Catalog
from video_library.cli import main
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


SHOW = 'shows/show.x'
PROOF_FILES = [
    f'{SHOW}/Show.X.S01E01.Pilot.720p-GRP.mkv',
    f'{SHOW}/Show.X.S01E01.Pilot.720p-GRP.srt',
    f'{SHOW}/Show.X.S01E01.Pilot.720p-GRP-thumb.jpg',
    f'{SHOW}/show.x.s01e02.second.mkv',
    f'{SHOW}/show.x.s01e02.second.srt',
    f'{SHOW}/Show.X.S01E03-GRP.mkv',
    f'{SHOW}/Show.X.Behind.The.Scenes.mkv',
    f'{SHOW}/Sample/show.x.s01e01.sample.mkv',
    f'{SHOW}/INFO.yaml',
    f'{SHOW}/tvshow.nfo',
    f'{SHOW}/poster.jpg',
    f'{SHOW}/notes.txt',
    f'_removed/{SHOW}/old.srt',
]
PROOF_FOLDERS = [
    '_removed',
    '_removed/shows',
    f'_removed/{SHOW}',
    'shows',
    SHOW,
    f'{SHOW}/Sample',
]
STREAM_HEADER = (
    'path\tsize\tcontainer\tduration_s\ttruncated\tvideo_format\t'
    'video_profile\twidth\theight\tbit_depth\thdr_format\ttransfer\t'
    'audio\tsubtitles\terror'
)
EPISODE_NFO = (
    '<episodedetails><title>Pilot One</title><season>1</season>'
    '<episode>1</episode></episodedetails>\n'
)


def proof_document() -> dict[str, Any]:
    """Return the cache entry of the invented show of the proof: the show
    1001 with the title `Show X`."""
    document = show_document()
    document['facts']['title'] = 'Show X'
    return document


def seasons_document() -> dict[str, Any]:
    """Return the cache entry of the proof with a season 2 of 1 episode,
    so that the show has season folders."""
    document = proof_document()
    document['facts']['seasons'].append(
        {
            'number': 2,
            'name': 'Season 2',
            'episodes': [{'number': 1, 'title': 'Last'}],
        }
    )
    return document


class TidyPlanTests(TestCase):
    """Integration tests for the files of video_library.tidy.Tidy with
    video_library.cli.main: plan and check read them."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def test_write(t) -> None:
        for label, show, pinned in (
            ('a show folder that keeps its name', SHOW, False),
            ('a show folder that takes the cache title', 'shows/x', True),
        ):
            with t.subTest(label):
                base = t.base / show.partition('/')[2]
                base.mkdir()
                listed = [
                    path.replace(SHOW, show)
                    for path in PROOF_FILES
                        if path.startswith(SHOW)
                ]  # fmt: skip

                codes, printed, rows, tables = proof_run(
                    base, show, pinned, PROOF_FILES, proof_document()
                )

                filled = {
                    row[2].rpartition('/')[0]
                    for row in rows
                        if row[0] in ('move', 'create')
                }  # fmt: skip
                t.assertEqual(set(codes), {0}, printed)
                t.assertIn(
                    f'file\tpath=_removed/{show}/old.srt\trule=removed',
                    printed.splitlines(),
                )
                t.assertEqual(
                    sorted(
                        row[1] for row in rows if row[1] and row[0] != 'rmdir'
                    ),
                    sorted(listed),
                )
                t.assertEqual(
                    sorted({row[3] for row in rows if row[3]}),
                    sorted(ruling['id'] for ruling in tables['ruling']),
                )
                t.assertEqual(
                    [
                        row[1]
                        for row in rows
                            if row[0] == 'keep'
                            and row[1].rpartition('/')[0] not in filled
                    ],
                    [],
                )  # fmt: skip

        with t.subTest('a season of 3-digit episode names'):
            base = t.base / 'width'
            base.mkdir()
            document = seasons_document()
            document['facts']['seasons'][1]['episodes'] = [
                {'number': number, 'title': f'Part {number}'}
                for number in range(1, 121)
            ]
            names = [
                f'{SHOW}/Show.X.S01E001-GRP.mkv',
                f'{SHOW}/Show.X.S01E002-GRP.mkv',
                f'{SHOW}/Show.X.S02E01-GRP.mkv',
            ]

            codes, printed, _, _ = proof_run(
                base, SHOW, False, names, document
            )

            t.assertEqual(set(codes), {0}, printed)

        for label, document, names, kept in (
            (
                'an episode video and its .nfo file at their new paths',
                proof_document(),
                [
                    f'{SHOW}/show.x.s01e01.pilot.one.mkv',
                    f'{SHOW}/show.x.s01e01.pilot.one.nfo',
                    f'{SHOW}/Show.X.S01E02-GRP.mkv',
                ],
                [
                    f'{SHOW}/show.x.s01e01.pilot.one.mkv',
                    f'{SHOW}/show.x.s01e01.pilot.one.nfo',
                ],
            ),
            (
                'files of an episode at their new paths in a season folder',
                seasons_document(),
                [
                    f'{SHOW}/s01/show.x.s01e01.pilot.one-thumb.jpg',
                    f'{SHOW}/s01/show.x.s01e01.pilot.one.mkv',
                    f'{SHOW}/s01/show.x.s01e01.pilot.one.srt',
                    f'{SHOW}/Show.X.S01E02-GRP.mkv',
                    f'{SHOW}/Show.X.S02E01-GRP.mkv',
                ],
                [
                    f'{SHOW}/s01/show.x.s01e01.pilot.one-thumb.jpg',
                    f'{SHOW}/s01/show.x.s01e01.pilot.one.mkv',
                    f'{SHOW}/s01/show.x.s01e01.pilot.one.srt',
                ],
            ),
            (
                'files of an episode with names that differ only in case',
                proof_document(),
                [
                    f'{SHOW}/Show.X.S01E01.Pilot.One-thumb.jpg',
                    f'{SHOW}/Show.X.S01E01.Pilot.One.mkv',
                    f'{SHOW}/Show.X.S01E01.Pilot.One.srt',
                    f'{SHOW}/Show.X.S01E02-GRP.mkv',
                ],
                [
                    f'{SHOW}/Show.X.S01E01.Pilot.One-thumb.jpg',
                    f'{SHOW}/Show.X.S01E01.Pilot.One.mkv',
                    f'{SHOW}/Show.X.S01E01.Pilot.One.srt',
                ],
            ),
        ):
            with t.subTest(label):
                base = t.base / label.replace(' ', '-')
                base.mkdir()

                codes, printed, rows, _ = proof_run(
                    base, SHOW, False, names, document
                )

                t.assertEqual(set(codes), {0}, printed)
                t.assertEqual(
                    sorted(row[1] for row in rows if row[0] == 'keep'), kept
                )

        for label, document, names, rulings in (
            (
                'a thumb without a video of its episode',
                proof_document(),
                [
                    f'{SHOW}/Show.X.S01E01.Pilot.720p-GRP.mkv',
                    f'{SHOW}/Show.X.S01E09-thumb.jpg',
                ],
                [(f'{SHOW}/Show.X.S01E09-thumb.jpg', 'orphan.1')],
            ),
            (
                'files of an episode at new paths before their video',
                seasons_document(),
                [
                    f'{SHOW}/Show.X.S01E01.Pilot.720p-GRP.mkv',
                    f'{SHOW}/Show.X.S02E01-GRP.mkv',
                    f'{SHOW}/s01/show.x.s01e01.pilot.one-thumb.jpg',
                    f'{SHOW}/s01/show.x.s01e01.pilot.one.srt',
                ],
                [
                    (
                        f'{SHOW}/s01/show.x.s01e01.pilot.one-thumb.jpg',
                        'orphan.1',
                    ),
                    (f'{SHOW}/s01/show.x.s01e01.pilot.one.srt', 'orphan.2'),
                ],
            ),
            (
                '.nfo files without a video of their stem',
                proof_document(),
                [
                    f'{SHOW}/Show.X.S01E02.Second-GRP.mkv',
                    f'{SHOW}/Show.X.S01E02.nfo',
                    f'{SHOW}/extra.nfo',
                ],
                [
                    (f'{SHOW}/Show.X.S01E02.nfo', 'orphan.1'),
                    (f'{SHOW}/extra.nfo', 'orphan.2'),
                ],
            ),
        ):
            with t.subTest(label):
                base = t.base / label.replace(' ', '-')
                base.mkdir()

                codes, printed, rows, tables = proof_run(
                    base, SHOW, False, names, document
                )

                t.assertEqual(set(codes), {0}, printed)
                t.assertEqual(
                    sorted((row[1], row[3]) for row in rows if row[3]), rulings
                )
                t.assertEqual(
                    [ruling['id'] for ruling in tables['ruling']],
                    [ruling for _, ruling in rulings],
                )

        with t.subTest('a plan of the catalog that stops'):
            base = t.base / 'stop'
            base.mkdir()
            names = [
                f'{SHOW}/Show.X.S01E01.Pilot.720p-GRP.mkv',
                f'{SHOW}/Subs/2_English.srt',
                f'{SHOW}/show.x.s01e02.second.mkv',
            ]
            stop = (
                f'subtitle without a video: {SHOW}/Subs/2_English.srt; no '
                'video matches it'
            )

            codes, printed, _, _ = proof_run(
                base, SHOW, False, names, proof_document()
            )

            t.assertEqual(codes[:2], [0, 1], printed)
            t.assertEqual(
                [
                    line
                    for line in printed.splitlines()
                        if line.startswith(('note:', 'plan stopped:'))
                ],
                [
                    (
                        'note: tidy keeps no file at its own path, because '
                        f'the plan of the catalog stops: {stop}'
                    ),
                    f'plan stopped: {stop}',
                ],
            )  # fmt: skip


def proof_run(
    base: Path,
    show: str,
    pinned: bool,
    paths: list[str],
    document: dict[str, Any],
) -> tuple[list[int], str, list[list[str]], dict[str, Any]]:
    """Write under `base` the save file of the files `paths`, the folders
    `PROOF_FOLDERS` and the folder of each file, each moved from `SHOW` to
    the folder `show`, the cache entry `document`, and `EPISODE_NFO` as
    the text of each episode `.nfo` file. Pin the folder name to the show
    1001 when `pinned`, then run tidy, plan and check. Return the exit
    codes, the printed text, the rows of plan.tsv (no row when plan
    stops) and the tables of the catalog."""
    files = [path.replace(SHOW, show) for path in paths]
    folders = sorted(
        {
            *(path.replace(SHOW, show) for path in PROOF_FOLDERS),
            *(path.rpartition('/')[0] for path in files),
        }
    )
    entries = [
        *(('d', path) for path in folders),
        *(('f', path) for path in files),
    ]
    write_save_file(base / 'lib.json', base / 'drive', entries)
    store(base / 'cache', document)
    texts = base / 'texts' / show
    texts.mkdir(parents=True)
    (texts / 'INFO.yaml').write_text(
        'files:\n  Show.X.S01E03-GRP.mkv:\n    source: x\n'
    )
    (texts / 'tvshow.nfo').write_text(
        '<tvshow><title>Show X</title></tvshow>\n'
    )
    for path in files:
        if path.endswith('.nfo') and not path.endswith('/tvshow.nfo'):
            (base / 'texts' / path).write_text(EPISODE_NFO)
    streams = [
        f'{path}\t1\tMatroska\t60\t\tAVC\t\t1280\t720\t8\t\t\ten:AAC:2:\t\t'
        for path in files
            if path.endswith('.mkv')
    ]  # fmt: skip
    (base / 'streams.tsv').write_text(
        '\n'.join([STREAM_HEADER, *streams]) + '\n'
    )
    (base / 'damage.tsv').write_text('')
    (base / 'crc32.tsv').write_text('path\tsize\texpected\tactual\tresult\n')
    tidy, plan = base / 'tidy', base / 'plan'
    pin = ['lookup', 'pin', '--kind', 'tv', '--name', show.partition('/')[2],
           '--id', '1001', '--cache', f'{base}/cache']  # fmt: skip
    with redirect_stdout(StringIO()) as printed:
        codes = [main(pin)] if pinned else []
        codes += [
            main(
                ['tidy', show, '--batch', f'{base}/lib.json',
                 '--cache', f'{base}/cache', '--out', str(tidy)]
            ),
            main(
                ['plan', '--listing', f'{tidy}/listing.tsv',
                 '--streams', f'{base}/streams.tsv',
                 '--damage', f'{base}/damage.tsv',
                 '--crc32', f'{base}/crc32.tsv',
                 '--texts', f'{base}/texts',
                 '--catalog', f'{tidy}/catalog.toml',
                 '--verified-on', '2001-02-03', '--out', str(plan)]
            ),
            main(
                ['check', '--listing', f'{tidy}/listing.tsv',
                 '--plan', f'{plan}/plan.tsv',
                 '--catalog', f'{tidy}/catalog.toml']
            ),
        ]  # fmt: skip
    table = plan / 'plan.tsv'
    lines = table.read_text().splitlines() if table.exists() else []
    rows = [line.split('\t') for line in lines]
    tables = tomllib.loads((tidy / 'catalog.toml').read_text())
    return codes, printed.getvalue(), rows, tables

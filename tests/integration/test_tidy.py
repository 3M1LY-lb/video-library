"""Integration tests for video_library.tidy, with a save file and a TMDb
cache on disk."""

import json
import re
import shlex
import tomllib
from collections.abc import Callable
from contextlib import redirect_stdout
from datetime import UTC, date, datetime, timedelta
from io import StringIO
from os import environ
from pathlib import Path
from shutil import rmtree
from tempfile import TemporaryDirectory
from typing import Any, NamedTuple
from unittest import TestCase
from unittest.mock import patch

from tests.integration.test_carry import entry, info_of
from tests.integration.text_copies import list_copies
from video_library.batch import SaveFile
from video_library.catalog import Catalog
from video_library.catalog_text import rule_table
from video_library.cli import main
from video_library.info import InfoText
from video_library.names import slug
from video_library.tidy import FilmTidy, Tidy, _ruling_table
from video_library.tmdb import Cache

ENTRIES = [('d', 'shows/x'), ('f', 'shows/x/a.mkv')]
# The input files of plan without a row that tidy writes.
NO_ROWS = ('no-streams.tsv', 'no-damage.tsv', 'no-crc32.tsv')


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

        with t.subTest('stops on a hidden character of --out'):
            out = t.base / 'a\x1bb'

            with t.assertRaises(ValueError) as caught:
                t.tidy.write(out)

            t.assertEqual(
                str(caught.exception),
                f'--out holds a hidden character: {t.base}/a\\x1bb; choose '
                'an --out path without a hidden character',
            )
            t.assertFalse(out.exists())

        with t.subTest('stops on a backslash in --out'):
            out = t.base / 'a\\b'

            with t.assertRaises(ValueError) as caught:
                t.tidy.write(out)

            t.assertEqual(
                str(caught.exception),
                f'--out holds a backslash: {t.base}/a\\b; choose an --out '
                'path without a backslash',
            )
            t.assertFalse(out.exists())

        with t.subTest('writes the listing'):
            out = t.base / 'tidy'

            t.tidy.write(out)

            t.assertEqual(
                (out / 'listing.tsv').read_text(),
                'd\t1\tshows/x\nf\t1\tshows/x/a.mkv\n',
            )
            t.assertEqual(
                [path.name for path in out.iterdir()], ['listing.tsv']
            )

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
            t.assertEqual(
                [(out / name).read_text() for name in NO_ROWS],
                ['path\n', '', 'path\tsize\texpected\tactual\tresult\n'],
            )
            t.assertEqual(
                [(out / name).stat().st_mode & 0o777 for name in NO_ROWS],
                [0o644, 0o664, 0o644],
            )


class MainTidyTests(TestCase):
    """Integration tests for video_library.cli.main with the tidy command:
    the default cache folder of lookup."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)
        home = patch.dict(environ, {'HOME': f'{t.base}/home'})
        home.start()
        t.addCleanup(home.stop)

    def test_main(t) -> None:
        write_save_file(t.base / 'lib.json', t.base / 'drive', ENTRIES)
        store(t.base / 'home/.cache/video-library/tmdb', show_document())

        with redirect_stdout(StringIO()) as printed:
            ret = main(
                ['tidy', 'shows/x', '--batch', f'{t.base}/lib.json',
                 '--out', f'{t.base}/tidy']
            )  # fmt: skip

        t.assertEqual(ret, 0, printed.getvalue())
        t.assertIn('tmdb = 1001\n', (t.base / 'tidy/catalog.toml').read_text())


class RuleTableTests(TestCase):
    """Integration tests for video_library.catalog_text.rule_table with the
    catalog reader."""

    def test_rule_table(t) -> None:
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

                ret = rule_table(path, 'action = "keep"\n', '')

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
        ret = _ruling_table('no-code.1', 'shows/x/a"b.mkv', 'no-code', 'keep')

        ruling = Catalog(ret).rulings['no-code.1']
        t.assertEqual(
            (ruling.case, tuple(ruling.options), ruling.recommendation),
            (
                (
                    'shows/x/a"b.mkv: a video without an episode code; when '
                    'the old INFO.yaml holds an entry of it, keep also needs '
                    'that key in kept_entries'
                ),
                ('remove', 'keep'),
                'keep',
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
# The parts of the split question of tidy: the start before the folders,
# the remedy, and the 2 tails without a remedy.
SPLIT = (
    'question: the plan puts a file into a folder whose name differs only '
    'in letter case from a folder of the scan: '
)
RENAME = (
    "; rename each folder to its target name, then run 'inspect scan' and "
    "'tidy' again"
)
CLASH = (
    '; 2 or more files take target paths that differ only in letter case, '
    'so this version cannot tidy the folder'
)
TWIN = (
    '; the scan holds a folder of the target name, so this version cannot '
    'tidy the folder'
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

        with t.subTest('(r) a show folder whose name differs only in case'):
            base = t.base / 'r'
            base.mkdir()
            show = 'shows/Show.X'
            paths = [f'{SHOW}/poster.jpg', f'{SHOW}/tvshow.nfo']
            listed = [path.replace(SHOW, show) for path in paths]

            codes, printed, rows, tables = proof_run(
                base, show, False, paths, proof_document()
            )

            records = [
                line
                for line in printed.splitlines()
                    if line.startswith('file\t')
            ]  # fmt: skip
            case = 'name=differs from the target only in case'
            t.assertEqual(codes, [0, 0, 0], printed)
            t.assertEqual(
                sorted(row[1] for row in rows if row[0] == 'keep'), listed
            )
            t.assertEqual(
                records,
                [f'file\tpath={path}\trule=keep\t{case}' for path in listed],
            )
            t.assertIn('case-only names: 2', printed.splitlines())
            t.assertIn('renamed: 0', printed.splitlines())
            t.assertEqual([row for row in rows if row[3]], [])
            t.assertNotIn('ruling', tables)

        split = [
            f'{SHOW}/Show.X.S01E01-GRP.mkv',
            f'{SHOW}/poster.jpg',
            f'{SHOW}/tvshow.nfo',
        ]
        with t.subTest('(r) the same folder with an episode that moves'):
            base = t.base / 'r-split'
            base.mkdir()

            codes, printed, _, tables = proof_run(
                base, 'shows/Show.X', False, split, proof_document()
            )

            t.assertEqual(codes, [0], printed)
            t.assertEqual(
                printed.splitlines(),
                [f'{SPLIT}shows/Show.X (target name show.x){RENAME}'],
            )
            t.assertEqual(tables, {})

        with t.subTest('(r) the same files after a rename of the folder'):
            base = t.base / 'r-renamed'
            base.mkdir()

            codes, printed, rows, _ = proof_run(
                base, SHOW, False, split, proof_document()
            )

            t.assertEqual(codes, [0, 0, 0], printed)
            t.assertEqual(
                [row[:3] for row in rows if row[0] in ('move', 'keep')],
                [
                    [
                        'move',
                        split[0],
                        f'{SHOW}/show.x.s01e01.pilot.one.mkv',
                    ],
                    ['keep', split[1], split[1]],
                    ['keep', split[2], split[2]],
                ],
            )
            t.assertEqual(
                [
                    line.split('\t')[1]
                    for line in printed.splitlines()
                        if line.endswith('\trenamed=yes')
                ],
                [f'path={split[0]}'],
            )  # fmt: skip
            t.assertIn('renamed: 1', printed.splitlines())

        season = [
            f'{SHOW}/S01/show.x.s01e01.pilot.one.mkv',
            f'{SHOW}/S01/Show.X.S01E02-GRP.mkv',
        ]
        with t.subTest('(r) a season folder whose name differs only in case'):
            base = t.base / 'r-season'
            base.mkdir()

            codes, printed, _, tables = proof_run(
                base, SHOW, False, season, seasons_document()
            )

            t.assertEqual(codes, [0], printed)
            t.assertEqual(
                printed.splitlines(),
                [f'{SPLIT}{SHOW}/S01 (target name s01){RENAME}'],
            )
            t.assertEqual(tables, {})

        with t.subTest('(r) the same season after a rename of the folder'):
            base = t.base / 'r-season-renamed'
            base.mkdir()
            renamed = [path.replace('/S01/', '/s01/') for path in season]

            codes, printed, rows, _ = proof_run(
                base, SHOW, False, renamed, seasons_document()
            )

            t.assertEqual(codes, [0, 0, 0], printed)
            t.assertEqual(
                sorted(row[:3] for row in rows if row[0] in ('move', 'keep')),
                [
                    ['keep', renamed[0], renamed[0]],
                    [
                        'move',
                        renamed[1],
                        f'{SHOW}/s01/show.x.s01e02.second.mkv',
                    ],
                ],
            )

        twin = [
            f'{SHOW}/S01/Show.X.S01E01-GRP.mkv',
            f'{SHOW}/s01/show.x.s01e02.second.mkv',
        ]
        with t.subTest('(r) a season folder beside its target folder'):
            base = t.base / 'r-twin'
            base.mkdir()

            codes, printed, rows, _ = proof_run(
                base, SHOW, False, twin, seasons_document()
            )

            t.assertEqual(codes, [0, 0, 0], printed)
            t.assertEqual(
                sorted(row[:3] for row in rows if '/s01' in row[1].casefold()),
                [
                    ['keep', twin[1], twin[1]],
                    [
                        'move',
                        twin[0],
                        f'{SHOW}/s01/show.x.s01e01.pilot.one.mkv',
                    ],
                    ['rmdir', f'{SHOW}/S01', ''],
                ],
            )

        with t.subTest('(r) the same season with a file that stays'):
            base = t.base / 'r-twin-split'
            base.mkdir()
            stays = [
                f'{SHOW}/S01/show.x.s01e01.pilot.one.mkv',
                f'{SHOW}/s01/Show.X.S01E02-GRP.mkv',
            ]

            codes, printed, _, tables = proof_run(
                base, SHOW, False, stays, seasons_document()
            )

            t.assertEqual(codes, [0], printed)
            t.assertEqual(
                printed.splitlines(),
                [f'{SPLIT}{SHOW}/S01 (target name s01){TWIN}'],
            )
            t.assertEqual(tables, {})

        with t.subTest('(r) a twin season below a folder of another case'):
            base = t.base / 'r-twin-parent'
            base.mkdir()
            nested = [
                f'{SHOW}/S01/Show.X.S01E01-GRP.mkv',
                f'{SHOW}/s01/Show.X.S01E02-GRP.mkv',
                f'{SHOW}/tvshow.nfo',
            ]

            codes, printed, _, tables = proof_run(
                base, 'shows/Show.X', False, nested, seasons_document()
            )

            t.assertEqual(codes, [0], printed)
            t.assertEqual(
                printed.splitlines(),
                [f'{SPLIT}shows/Show.X (target name show.x){RENAME}'],
            )
            t.assertEqual(tables, {})

        with t.subTest('(r) a top folder beside its twin of another case'):
            base = t.base / 'r-twin-top'
            base.mkdir()
            beside = [
                f'{SHOW}/Show.X.S01E01.Pilot.720p-GRP.mkv',
                f'{SHOW}/show.x.s01e02.second.mkv',
                'Shows/a.txt',
            ]

            codes, printed, _, tables = proof_run(
                base, SHOW, False, beside, proof_document()
            )

            t.assertEqual(codes, [0, 0, 0], printed)
            t.assertNotIn('question:', printed)
            t.assertNotEqual(tables, {})

        with t.subTest('(r) a folder of another case with an INFO.yaml'):
            base = t.base / 'r-info'
            base.mkdir()
            paths = [
                f'{SHOW}/show.x.s01e01.pilot.one.mkv',
                f'{SHOW}/tvshow.nfo',
                f'{SHOW}/INFO.yaml',
            ]

            codes, printed, rows, _ = proof_run(
                base, 'shows/Show.X', False, paths, proof_document()
            )

            kept = 'shows/Show.X/INFO.yaml'
            t.assertEqual(codes, [0, 0, 0], printed)
            t.assertEqual(info_rows(rows), [['keep', kept, kept]])
            t.assertIn(f'file\tpath={kept}\trule=keep', printed.splitlines())
            t.assertIn('case-only names: 2', printed.splitlines())

        info = [
            f'{SHOW}/Show.X.S01E01.Pilot.One.mkv',
            f'{SHOW}/tvshow.nfo',
            f'{SHOW}/INFO.yaml',
        ]
        with t.subTest('(r) a video name of another case with an INFO.yaml'):
            base = t.base / 'r-info-video'
            base.mkdir()

            codes, printed, rows, _ = proof_run(
                base, SHOW, False, info, proof_document()
            )

            t.assertEqual(codes, [0, 0, 0], printed)
            t.assertEqual(info_rows(rows), [['keep', info[2], info[2]]])
            t.assertIn(
                f'file\tpath={info[0]}\trule=keep\tname=differs from the '
                'target only in case',
                printed.splitlines(),
            )

        with t.subTest('(r) the same files after a rename of the video'):
            base = t.base / 'r-info-video-renamed'
            base.mkdir()
            renamed = [f'{SHOW}/show.x.s01e01.pilot.one.mkv', *info[1:]]

            codes, printed, rows, _ = proof_run(
                base, SHOW, False, renamed, proof_document()
            )

            t.assertEqual(codes, [0, 0, 0], printed)
            t.assertIn(
                ['create', '', f'{SHOW}/INFO.yaml'], [row[:3] for row in rows]
            )

        twin_info = [
            f'{SHOW}/S01/Show.X.S01E01.Pilot.One.mkv',
            f'{SHOW}/s01/Show.X.S01E02.Second.mkv',
            f'{SHOW}/tvshow.nfo',
            f'{SHOW}/INFO.yaml',
        ]
        with t.subTest('(r) a twin season folder with an INFO.yaml'):
            base = t.base / 'r-info-twin'
            base.mkdir()

            codes, printed, rows, _ = proof_run(
                base, SHOW, False, twin_info, seasons_document()
            )

            t.assertEqual(codes, [0, 0, 0], printed)
            t.assertEqual(
                info_rows(rows), [['keep', twin_info[3], twin_info[3]]]
            )

        with t.subTest('(r) the same season beside a placed video'):
            base = t.base / 'r-info-twin-placed'
            base.mkdir()
            placed = [
                twin_info[0],
                f'{SHOW}/s01/show.x.s01e02.second.mkv',
                *twin_info[2:],
            ]

            codes, printed, rows, _ = proof_run(
                base, SHOW, False, placed, seasons_document()
            )

            t.assertEqual(codes, [0, 0, 0], printed)
            t.assertIn(
                ['create', '', f'{SHOW}/INFO.yaml'], [row[:3] for row in rows]
            )

        with t.subTest('(r) the same folder with a plan that stops'):
            base = t.base / 'r-stop'
            base.mkdir()
            names = [
                f'{SHOW}/Show.X.S01E01.Pilot.720p-GRP.mkv',
                f'{SHOW}/Subs/2_English.srt',
                f'{SHOW}/show.x.s01e02.second.mkv',
            ]

            codes, printed, rows, _ = proof_run(
                base, 'shows/Show.X', False, names, proof_document()
            )

            t.assertEqual(codes[:2], [0, 1], printed)
            t.assertEqual(rows, [])
            t.assertIn(
                'plan stopped: subtitle without a video: '
                'shows/Show.X/Subs/2_English.srt; no video matches it',
                printed.splitlines(),
            )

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
            (
                'an .nfo file of a video that goes',
                proof_document(),
                [
                    f'{SHOW}/Show.X.S01E02.Second-GRP.mkv',
                    f'{SHOW}/clip.mkv',
                    f'{SHOW}/clip.nfo',
                ],
                [
                    (f'{SHOW}/clip.mkv', 'no-code.1'),
                    (f'{SHOW}/clip.nfo', 'orphan.1'),
                ],
            ),
            (
                'an .nfo file of a video stem of another case',
                proof_document(),
                [
                    f'{SHOW}/Show.X.S01E02.Second-GRP.mkv',
                    f'{SHOW}/show.x.s01e02.second-grp.nfo',
                ],
                [(f'{SHOW}/show.x.s01e02.second-grp.nfo', 'orphan.1')],
            ),
            (
                'an INFO.yaml file of another case',
                proof_document(),
                [f'{SHOW}/Show.X.S01E02.Second-GRP.mkv', f'{SHOW}/info.yaml'],
                [(f'{SHOW}/info.yaml', 'unknown.1')],
            ),
            (
                'an .nfo file of another case beside its kept video',
                proof_document(),
                [
                    f'{SHOW}/show.x.s01e01.pilot.one.mkv',
                    f'{SHOW}/Show.X.S01E01.Pilot.One.nfo',
                ],
                [(f'{SHOW}/Show.X.S01E01.Pilot.One.nfo', 'orphan.1')],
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

        with t.subTest('the text of the ruling of a file without its video'):
            base = t.base / 'text'
            base.mkdir()
            names = [
                f'{SHOW}/Show.X.S01E02.Second-GRP.mkv',
                f'{SHOW}/extra.nfo',
            ]

            _, printed, _, tables = proof_run(
                base, SHOW, False, names, proof_document()
            )

            t.assertEqual(len(tables['ruling']), 1, printed)
            t.assertIn(
                f'{SHOW}/extra.nfo: a file without its video in its folder',
                tables['ruling'][0].values(),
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
                        if line.startswith(
                            ('note:', 'plan stopped:', 'video-library')
                        )
                ],
                [
                    (
                        'note: tidy keeps no file at its own path, because '
                        f'the plan of the catalog stops: {stop}'
                    ),
                    (
                        'note: no-streams.tsv, no-damage.tsv and '
                        'no-crc32.tsv hold no row: a video without an '
                        'entry in the old INFO.yaml gets no stream keys, '
                        'no damage mark and no CRC32 value'
                    ),
                    f'plan stopped: {stop}',
                ],
            )  # fmt: skip

    def test_title_without_a_name(t) -> None:
        document = proof_document()
        document['facts'] |= {
            'title': 'Ψ \\ Ω',
            'original_title': 'Show X',
        }

        codes, printed, _, _ = proof_run(
            t.base, SHOW, False, [f'{SHOW}/Show.X.S01E01-GRP.mkv'], document
        )

        t.assertEqual(codes, [0], printed)
        t.assertEqual(
            printed.splitlines(),
            [
                (
                    "question: the title 'Ψ \\\\ Ω' of the show of "
                    f'{SHOW} gives no folder name, as it holds no Latin '
                    'letter and no digit: write the rule of the show by hand'
                )
            ],
        )

    def test_picture_in_place(t) -> None:
        names = [
            f'{SHOW}/show.x.s01e02.second.mkv',
            f'{SHOW}/show.x.s01e02.second.jpg',
            f'{SHOW}/fanart1.jpg',
            f'{SHOW}/.actors/Some_Actor.tbn',
        ]

        codes, printed, rows, _ = proof_run(
            t.base, SHOW, False, names, proof_document()
        )

        t.assertEqual(codes, [0, 0, 0], printed)
        for name in names[1:]:
            with t.subTest(name):
                t.assertIn(['keep', name, name, ''], rows)

    def test_nomedia(t) -> None:
        for label, show, pinned, kept in (
            ('in a folder that keeps its name', SHOW, False, [SHOW]),
            ('in a folder of an old name', 'shows/Show X 720p', True, []),
        ):
            with t.subTest(label):
                base = t.base / show.rpartition('/')[2]
                base.mkdir()
                names = [
                    f'{SHOW}/Show.X.S01E01-GRP.mkv',
                    f'{SHOW}/.nomedia',
                    f'{SHOW}/extras/.nomedia',
                    f'{SHOW}/extras/a/.nomedia',
                    f'{SHOW}/Sample/.nomedia',
                ]
                marks = [name.replace(SHOW, show) for name in names[1:]]

                codes, printed, rows, tables = proof_run(
                    base, show, pinned, names, proof_document()
                )

                t.assertEqual(set(codes), {0}, printed)
                t.assertNotIn('ruling', tables)
                for path in marks:
                    stays = path.rpartition('/')[0] in kept
                    word = 'keep' if stays else 'remove'
                    new = path if stays else f'_removed/{path}'
                    t.assertIn([word, path, new, ''], rows)
                    t.assertIn(
                        f'file\tpath={path}\trule={word}',
                        printed.splitlines(),
                    )
                    t.assertFalse(
                        any(
                            re.search(rule['match'], path)
                            for rule in tables['rule']
                        )
                    )

    def test_readme(t) -> None:
        for label, show, pinned, action, word in (
            ('in a folder that keeps its name', SHOW, False, 'keep', 'keep'),
            (
                'in a folder of an old name',
                'shows/Show X 720p',
                True,
                'move',
                'show',
            ),
        ):
            with t.subTest(label):
                base = t.base / show.rpartition('/')[2]
                base.mkdir()
                names = [
                    f'{SHOW}/Show.X.S01E01-GRP.mkv',
                    f'{SHOW}/README.md',
                    f'{SHOW}/s01/README.md',
                ]
                readme = f'{show}/README.md'
                below = f'{show}/s01/README.md'

                codes, printed, rows, tables = proof_run(
                    base, show, pinned, names, proof_document()
                )

                t.assertEqual(set(codes), {0}, printed)
                t.assertIn([action, readme, f'{SHOW}/README.md', ''], rows)
                t.assertIn(
                    f'file\tpath={readme}\trule={word}', printed.splitlines()
                )
                t.assertIn(
                    ['remove', below, f'_removed/{below}', 'unknown.1'], rows
                )
                t.assertEqual(len(tables['ruling']), 1)

    def test_label(t) -> None:
        held = f'{SHOW}/show.x.s00e01.f1.3d.hsbs.mkv'
        copies = [
            f'{SHOW}/Show.X.S01E01.3D.HTAB.{size}-GRP.mkv'
            for size in ('1080p', '720p')
        ]
        first = f'{SHOW}/show.x.s01e01'
        for label, title, names, targets in (
            ('a held 3D special keeps its name', 'A', [held], [held]),
            (
                'a 3D episode keeps its label',
                'Pilot One',
                copies[:1],
                [f'{first}.pilot.one.3d.htab.mkv'],
            ),
            (
                'a title with a 3D part gives no label',
                'The 3D Tab',
                [f'{SHOW}/Show.X.S01E01.The.3D.Tab.1080p-GRP.mkv'],
                [f'{first}.the.3d.tab.mkv'],
            ),
        ):
            with t.subTest(label):
                base = t.base / label
                base.mkdir()
                document = proof_document()
                season = document['facts']['seasons'][1]
                season['episodes'][0]['title'] = title

                codes, printed, rows, _ = proof_run(
                    base, SHOW, False, names, document
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(
                    [row[2] for row in rows if row[2].endswith('.mkv')],
                    targets,
                )

        with t.subTest('a show with a 3D part in its title gives no label'):
            base = t.base / 'show'
            base.mkdir()
            show = 'shows/3d.tab'
            document = proof_document()
            document['facts']['title'] = '3D Tab'
            names = [f'{SHOW}/3D.Tab.S01E01.1080p-GRP.mkv']

            codes, printed, rows, _ = proof_run(
                base, show, True, names, document
            )

            t.assertEqual(codes, [0, 0, 0, 0], printed)
            t.assertEqual(
                [row[2] for row in rows if row[2].endswith('.mkv')],
                [f'{show}/3d.tab.s01e01.pilot.one.mkv'],
            )

    def test_label_held(t) -> None:
        name = 'Show.X.S01E01.3D.HTAB'
        subtitle = f'{SHOW}/{name}.1080p-GRP.en.srt'
        copies = [
            f'{SHOW}/{name}.{size}-GRP.mkv' for size in ('1080p', '720p')
        ]
        for case, title, videos in (
            ('label-title', None, copies[:1]),
            ('label-title', 'Episode 1', copies[:1]),
            ('label-title', '\u7b2c', copies[:1]),
            ('label-title', '', [f'{SHOW}/{name}S.1080p-GRP.mkv']),
            ('label-part', 'The 3D Tab', copies[:1]),
            ('label-twice', 'Pilot One', copies),
        ):
            with t.subTest(case=case, title=title):
                base = t.base / f'{case} {title}'
                base.mkdir()
                document = proof_document()
                episode = document['facts']['seasons'][1]['episodes'][0]
                del episode['title']
                if title:
                    episode['title'] = title
                paths = [subtitle, *videos]

                codes, printed, rows, tables = proof_run(
                    base, SHOW, False, paths, document
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(
                    [row[:3] for row in rows if row[1] in paths],
                    [['keep', path, path] for path in paths],
                )
                t.assertEqual(
                    [ruling['id'] for ruling in tables['ruling']],
                    [f'{case}.{number + 1}' for number in range(len(videos))],
                )

        with t.subTest('a show with a 3D part in its title'):
            base = t.base / 'show'
            base.mkdir()
            show = 'shows/3d.tab'
            document = proof_document()
            document['facts']['title'] = '3D Tab'
            held = f'{show}/3D.Tab.S01E01.3D.HSBS-GRP.mkv'

            codes, printed, rows, tables = proof_run(
                base, show, True, [held.replace(show, SHOW)], document
            )

            t.assertEqual(codes, [0, 0, 0, 0], printed)
            t.assertIn(['keep', held, held], [row[:3] for row in rows])
            t.assertEqual(tables['ruling'][0]['id'], 'label-part.1')

        for title, name in (
            ('Pilot One', 'Show.X.S01E01.3D.1080p-GRP'),
            ('The Tab', 'Show.X.S01E01.The.Tab.3D.1080p-GRP'),
            ('Tale & Tab', 'Show.X.S01E01.Tale.and.Tab.3D.1080p-GRP'),
        ):
            with t.subTest('a name without a layout', title=title):
                base = t.base / title
                base.mkdir()
                document = proof_document()
                season = document['facts']['seasons'][1]
                season['episodes'][0]['title'] = title
                paths = [f'{SHOW}/{name}.en.srt', f'{SHOW}/{name}.mkv']

                codes, printed, rows, tables = proof_run(
                    base, SHOW, False, paths, document
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(
                    [row[:3] for row in rows if row[1] in paths],
                    [['keep', path, path] for path in paths],
                )
                t.assertEqual(
                    [ruling['id'] for ruling in tables['ruling']],
                    ['label-form.1'],
                )
                t.assertIn(
                    'the title of the cache and the label by hand',
                    tables['ruling'][0]['options'][0],
                )

        with t.subTest('a 2D video with half and a layout in its title'):
            base = t.base / 'half'
            base.mkdir()
            document = proof_document()
            season = document['facts']['seasons'][1]
            season['episodes'][0]['title'] = 'The Half Tab Tale'
            path = f'{SHOW}/Show.X.S01E01.Half.Tab.Tale.1080p-GRP.mkv'

            codes, printed, rows, _ = proof_run(
                base, SHOW, False, [path], document
            )

            t.assertEqual(codes, [0, 0, 0], printed)
            t.assertIn(
                f'{SHOW}/show.x.s01e01.the.half.tab.tale.mkv',
                [row[2] for row in rows],
            )

    def test_label_followers(t) -> None:
        document = proof_document()
        episodes = document['facts']['seasons'][1]['episodes']
        episodes[0].pop('title')
        episodes[1]['title'] = 'Second'
        videos = [
            f'{SHOW}/Show.X.S01E01.3D.HTAB.1080p-GRP.mkv',
            f'{SHOW}/Show.X.S01E02.1080p-GRP.mkv',
        ]
        for name in (
            'Show.X.S01E01.en.srt',
            'Show.X.S01E01-thumb.jpg',
            'Subs/Show.X.S01E01.en.srt',
            'Subs/Show.X.S01E01/2_English.srt',
        ):
            with t.subTest('a file of the episode keeps its name', name=name):
                base = t.base / name.replace('/', ' ')
                base.mkdir()
                path = f'{SHOW}/{name}'

                codes, printed, rows, _ = proof_run(
                    base, SHOW, False, [path, *videos], document
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertIn(['keep', path, path], [row[:3] for row in rows])

        with t.subTest('a file beside 1 video follows it'):
            base = t.base / 'alone'
            base.mkdir()
            path = f'{SHOW}/Subs/2_English.srt'

            codes, printed, rows, _ = proof_run(
                base, SHOW, False, [path, videos[0]], document
            )

            t.assertEqual(codes, [0, 0, 0], printed)
            t.assertIn(['keep', path, path], [row[:3] for row in rows])

        for name in ('en.srt', 'Subs/2_English.srt', 'other/en.srt'):
            with t.subTest('a file of no episode gets a question', name=name):
                base = t.base / name.replace('/', ' ')
                base.mkdir()
                path = f'{SHOW}/{name}'

                codes, printed, _, _ = proof_run(
                    base, SHOW, False, [path, *videos], document
                )

                t.assertEqual(codes, [0], printed)
                t.assertIn(
                    f'question: tidy cannot tell the video of {path}, ',
                    printed,
                )

    def test_label_cycle(t) -> None:
        release = 'Show.X.S01E01.3D.HSBS'
        first = 'show.x.s01e01'
        for case, title, names, keys, targets in (
            (
                'label-title',
                None,
                [release],
                ['title = "Hand"\nlabel = "3d.hsbs"\n'],
                [f'{first}.hand.3d.hsbs'],
            ),
            (
                'label-title',
                '\u7b2c',
                [release],
                ['title = "Hand"\nlabel = "3d.hsbs"\n'],
                [f'{first}.hand.3d.hsbs'],
            ),
            (
                'label-part',
                'The 3D Tab',
                [release],
                ['title = "Hand"\nlabel = "3d.hsbs"\n'],
                [f'{first}.hand.3d.hsbs'],
            ),
            *(
                (
                    case,
                    title,
                    [f'{release}.1080p-GRP', f'{release}.720p-GRP'],
                    [
                        f'title = "Hand"\nlabel = "copy{number}.3d.hsbs"\n'
                        for number in (1, 2)
                    ],
                    [f'{first}.hand.copy{n}.3d.hsbs' for n in (1, 2)],
                )
                for case, title in (
                    ('label-title', 'Episode 1'),
                    ('label-part', 'A 3D Tab'),
                )
            ),
            (
                'sub-episode',
                '3D',
                [release],
                ['title = "Hand"\nlabel = "3d.hsbs"\n'],
                [f'{first}.hand.3d.hsbs'],
            ),
            (
                'sub-episode',
                '3D-Tab',
                [f'{first}.3d-tab.3d.tab'],
                ['title = "Hand"\nlabel = "3d.tab"\n'],
                [f'{first}.hand.3d.tab'],
            ),
            (
                'sub-episode',
                '5 Tales',
                [f'{release}.1080p-GRP', f'{release}.720p-GRP'],
                [
                    f'title = "Hand"\nlabel = "copy{number}.3d.hsbs"\n'
                    for number in (1, 2)
                ],
                [f'{first}.hand.copy{n}.3d.hsbs' for n in (1, 2)],
            ),
            (
                'label-twice',
                'Pilot One',
                [f'{release}.1080p-GRP', f'{release}.720p-GRP'],
                [
                    f'title = "Pilot One"\nlabel = "copy{number}.3d.hsbs"\n'
                    for number in (1, 2)
                ],
                [f'{first}.pilot.one.copy{n}.3d.hsbs' for n in (1, 2)],
            ),
            (
                'label-form',
                'Pilot One',
                ['Show.X.S01E01.3D.1080p-GRP'],
                ['title = "Pilot One"\nlabel = "3d.hsbs"\n'],
                [f'{first}.pilot.one.3d.hsbs'],
            ),
            (
                'label-form',
                'Tale & Tab',
                ['Show.X.S01E01.Tale.and.Tab.3D.1080p-GRP'],
                ['title = "Tale & Tab"\nlabel = "3d.tab"\n'],
                [f'{first}.tale.tab.3d.tab'],
            ),
        ):
            with t.subTest(case=case, title=title):
                document = proof_document()
                episode = document['facts']['seasons'][1]['episodes'][0]
                del episode['title']
                if title:
                    episode['title'] = title
                files = [
                    f'{SHOW}/INFO.yaml',
                    *(f'{SHOW}/{name}.mkv' for name in names),
                ]
                base = t.base / f'{case} {title}'
                base.mkdir()
                run = info_run(
                    base / 'ruled',
                    files,
                    old_info(*files[1:]),
                    document,
                    ruled(case, keys),
                )
                t.assertEqual(run[0], [0, 0, 0], run[1])
                t.assertIn(f'ruling\tid={case}.1', run[1])
                new = [f'{SHOW}/{target}.mkv' for target in targets]
                t.assertEqual(
                    [row[2] for row in run[2] if row[1] in files[1:]], new
                )

                after = info_run(
                    base / 'after',
                    [files[0], *new],
                    run[3],
                    document,
                    flags=('--titles', 'database'),
                )

                t.assertEqual(after[0], [0, 0, 0], after[1])
                t.assertNotIn(f'id={case}', after[1])
                t.assertEqual(
                    [row[2] for row in after[2] if row[1] in new], new
                )

        with t.subTest('a library name with a label and no title'):
            base = t.base / 'untitled'
            base.mkdir()
            document = proof_document()
            season = document['facts']['seasons'][1]
            season['episodes'][0]['title'] = '\u7b2c'
            path = f'{SHOW}/{first}.hsbs.3d.mkv'

            codes, printed, rows, tables = proof_run(
                base, SHOW, False, [path], document
            )

            t.assertEqual(codes, [0, 0, 0], printed)
            t.assertIn(['keep', path, path], [row[:3] for row in rows])
            t.assertEqual(
                [ruling['id'] for ruling in tables['ruling']],
                ['label-title.1'],
            )

        for layout in ('hsbs', 'tab'):
            with t.subTest('a 3D part in the title of the show', of=layout):
                base = t.base / f'show {layout}'
                base.mkdir()
                show = 'shows/hand.show'
                document = proof_document()
                document['facts']['title'] = '3D Tab'
                stem = f'hand.show.s01e01.pilot.one.3d.{layout}'
                names = [f'{SHOW}/{stem}.en.srt', f'{SHOW}/{stem}.mkv']

                codes, printed, rows, tables = proof_run(
                    base, show, True, names, document
                )

                t.assertEqual(codes, [0, 0, 0, 0], printed)
                t.assertNotIn('ruling', tables)
                t.assertEqual(
                    [
                        row[:3]
                        for row in rows
                            if row[1].endswith(('srt', 'mkv'))
                    ],
                    [
                        ['keep', path, path]
                        for path in (
                            name.replace(SHOW, show) for name in names
                        )
                    ],
                )  # fmt: skip

        with t.subTest('a title of the words of the label'):
            base = t.base / 'title'
            base.mkdir()
            document = proof_document()
            season = document['facts']['seasons'][1]
            season['episodes'][0]['title'] = '3D Tab'
            path = f'{SHOW}/show.x.s01e01.hand.3d.tab.mkv'

            codes, printed, rows, tables = proof_run(
                base, SHOW, False, [path], document
            )

            t.assertEqual(codes, [0, 0, 0], printed)
            t.assertNotIn('ruling', tables)
            t.assertIn(['keep', path, path], [row[:3] for row in rows])

    def test_sub_episode(t) -> None:
        for title, name, target in (
            ('5 Tales', 'Show.X.S01E01.1080p-GRP', None),
            ('5 Tales', 'Show.X.S01E01.3D.HSBS.1080p-GRP', None),
            ('5th Tale', 'Show.X.S01E01.1080p-GRP', None),
            ('3D Tale', 'Show.X.S01E01.1080p-GRP', None),
            ('3Dimensional Tale', 'Show.X.S01E01.1080p-GRP', None),
            ('3Dimensional Tale', 'Show.X.S01E01.3D.HSBS.1080p-GRP', None),
            ('Pilot One', 'Show.X.S01E09.3D.TAB', None),
            ('Pilot One', 'Show.X.S01E09.5.Tales.1080p-GRP', None),
            ('5 Tales', 'Show.X.s01e01.1080p-GRP', None),
            ('5 Tales', 'show.x.s01e01.hand.3d', None),
            ('10 Tales', 'Show.X.S01E01.1080p-GRP', 's01e01.10.tales'),
        ):
            with t.subTest(title, name=name):
                base = t.base / f'{title} {name}'
                base.mkdir()
                document = proof_document()
                season = document['facts']['seasons'][1]
                season['episodes'][0]['title'] = title
                path = f'{SHOW}/{name}.mkv'
                new = f'{SHOW}/show.x.{target}.mkv' if target else path

                codes, printed, rows, tables = proof_run(
                    base, SHOW, False, [path], document
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertIn([path, new], [row[1:3] for row in rows])
                t.assertEqual(
                    [ruling['id'] for ruling in tables.get('ruling', [])],
                    [] if target else ['sub-episode.1'],
                )

    def test_sub_episode_cycle(t) -> None:
        for title, name, keys, target in (
            (
                '5 Tales',
                'Show.X.S01E01.1080p-GRP',
                'title = "Hand"\n',
                'show.x.s01e01.hand',
            ),
            (
                '5 Tales',
                'Show.X.S01E01.3D.HSBS.1080p-GRP',
                'title = "Hand"\nlabel = "3d.hsbs"\n',
                'show.x.s01e01.hand.3d.hsbs',
            ),
        ):
            with t.subTest(title, name=name):
                base = t.base / name
                base.mkdir()
                document = proof_document()
                season = document['facts']['seasons'][1]
                season['episodes'][0]['title'] = title
                files = [f'{SHOW}/INFO.yaml', f'{SHOW}/{name}.mkv']
                new = f'{SHOW}/{target}.mkv'
                run = info_run(
                    base / 'ruled',
                    files,
                    old_info(files[1]),
                    document,
                    ruled('sub-episode', [keys]),
                )
                t.assertEqual(run[0], [0, 0, 0], run[1])
                t.assertIn([files[1], new], [row[1:3] for row in run[2]])

                # The next run reads no text copy and gets no choice, and the
                # held title is no open question.
                after = info_run(
                    base / 'after', [files[0], new], run[3], document
                )

                t.assertEqual(after[0], [0, 0, 0], after[1])
                t.assertNotIn('sub-episode', after[1])
                t.assertIn(['keep', new, new], [row[:3] for row in after[2]])

    def test_held_folder_cycle(t) -> None:
        old = 'shows/Show X (2001)'
        for case, title, name, keys, target in (
            (
                'label-form',
                'Pilot One',
                'Show.X.S01E01.3D.1080p-GRP',
                'title = "Pilot One"\nlabel = "3d.hsbs"\n',
                'show.x.s01e01.pilot.one.3d.hsbs',
            ),
            (
                'sub-episode',
                '5 Tales',
                'Show.X.S01E01.1080p-GRP',
                'title = "Hand"\n',
                'show.x.s01e01.hand',
            ),
        ):
            with t.subTest(case):
                base = t.base / case
                base.mkdir()
                document = proof_document()
                season = document['facts']['seasons'][1]
                season['episodes'][0]['title'] = title
                videos = [
                    f'{old}/{name}.mkv',
                    f'{old}/Show.X.S01E02.1080p-GRP.mkv',
                ]
                new = [
                    f'{SHOW}/{target}.mkv',
                    f'{SHOW}/show.x.s01e02.second.mkv',
                ]
                files = [f'{old}/INFO.yaml', *videos]

                held = info_run(
                    base / 'held', files, old_info(videos[1]), document
                )
                t.assertEqual(held[0], [0, 0, 0], held[1])
                t.assertEqual(
                    [row[2] for row in held[2] if row[1] in videos],
                    [videos[0], new[1]],
                )

                # The rule by hand ends the split of the folder.
                run = info_run(
                    base / 'ruled',
                    files,
                    old_info(*videos),
                    document,
                    ruled(case, [keys]),
                )
                t.assertEqual(run[0], [0, 0, 0], run[1])
                t.assertEqual(
                    [row[2] for row in run[2] if row[1] in videos], new
                )

                # The next run keeps the names and opens no ruling.
                after = info_run(
                    base / 'after',
                    [f'{SHOW}/INFO.yaml', *new],
                    run[3],
                    document,
                    flags=('--titles', 'database'),
                )
                t.assertEqual(after[0], [0, 0, 0], after[1])
                t.assertNotIn('ruling\t', after[1])
                t.assertEqual(
                    [row[2] for row in after[2] if row[1] in new], new
                )

    def test_namesake(t) -> None:
        document = proof_document()
        document['facts'].pop('year', None)
        for folder, other in (('shows/Show X', SHOW), (SHOW, 'shows/Show X')):
            with t.subTest(folder):
                base = t.base / folder.rpartition('/')[2]
                base.mkdir()
                files = [
                    f'{folder}/INFO.yaml',
                    f'{folder}/Show.X.S01E01-GRP.mkv',
                    f'{other}/show.x.s01e02.second.mkv',
                ]
                asked = info_run(
                    base / 'asked', files, old_info(files[1]), document
                )
                t.assertEqual(asked[0], [0], asked[1])
                t.assertEqual(
                    asked[1].splitlines(),
                    [
                        (
                            'question: the show takes the name show.x of '
                            'another show folder: merge the 2 folders by hand'
                            f'\tpath={folder}\tother={other}'
                        )
                    ],
                )

                # The next run reads the folders after the merge by hand.
                merged = [f'{SHOW}/{Path(path).name}' for path in files]
                run = info_run(
                    base / 'merged',
                    merged,
                    old_info(*merged[1:]),
                    document,
                    flags=('--titles', 'database'),
                )

                t.assertEqual(run[0], [0, 0, 0], run[1])
                t.assertNotIn('question:', run[1])

    def test_label_hyphen_title(t) -> None:
        for show, pinned, title, episode, words in (
            ('shows/hand', True, '3D-Tab', 'Pilot One', 'pilot.one'),
            (SHOW, False, 'Show X', '3D-Tab', 'hand'),
        ):
            with t.subTest(title=title, episode=episode):
                base = t.base / title
                base.mkdir()
                document = proof_document()
                document['facts']['title'] = title
                season = document['facts']['seasons'][1]
                season['episodes'][0]['title'] = episode
                name = show.partition('/')[2]
                path = f'{show}/{name}.s01e01.{words}.3d.tab.mkv'

                codes, printed, rows, _ = proof_run(
                    base, show, pinned, [path], document
                )

                t.assertEqual(codes, [0] * (3 + pinned), printed)
                t.assertIn(['keep', path, path], [row[:3] for row in rows])

    def test_sub_episode_text(t) -> None:
        document = proof_document()
        season = document['facts']['seasons'][1]
        season['episodes'][0]['title'] = '3D'
        path = f'{SHOW}/Show.X.S01E01.3D.HSBS.mkv'

        codes, printed, _, tables = proof_run(
            t.base, SHOW, False, [path], document
        )

        t.assertEqual(codes, [0, 0, 0], printed)
        [ruling] = tables['ruling']
        t.assertIn(
            'a video whose new name has 1 digit from 1 to 9, and no second '
            'digit, directly after its episode code: Kodi reads a sub-episode '
            'there, and plan refuses the name. ',
            ruling['case'],
        )
        t.assertEqual(
            ruling['options'][0],
            'keep the name until its rule holds the keys of the show rule, a '
            'title by hand that does not start with such a digit, and for a '
            '3D copy the label by hand. Each of 2 or more 3D copies of an '
            'episode in 1 layout needs a label of its own, such as '
            'copy1.3d.hsbs',
        )

    def test_label_part_text(t) -> None:
        document = proof_document()
        document['facts']['title'] = '3D Tab'
        season = document['facts']['seasons'][1]
        season['episodes'][0]['title'] = '5 Tales'
        folder = 'shows/3d.tab'
        files = [
            f'{folder}/INFO.yaml',
            f'{folder}/3D.Tab.S01E01.3D.HSBS-GRP.mkv',
        ]

        codes, printed, rows, _ = info_run(
            t.base / 'ruled',
            files,
            old_info(files[1]),
            document,
            ruled('label-part', ['title = "Hand"\nlabel = "3d.hsbs"\n']),
        )

        t.assertEqual(codes, [0, 0, 0], printed)
        t.assertIn(
            [files[1], f'{SHOW}/show.x.s01e01.hand.3d.hsbs.mkv'],
            [row[1:3] for row in rows],
        )
        t.assertIn(
            'a show without a 3D part, a title without the word 3D that does '
            'not start with 1 digit from 1 to 9 (and no second digit), and '
            'the label by hand',
            printed,
        )

    def test_label_beside_no_code(t) -> None:
        copy = f'{SHOW}/show.x.s01e01.3d.hsbs.mkv'
        target = f'{SHOW}/show.x.s01e01.pilot.one.3d.hsbs.mkv'
        for name in ('show.x.special', 'a.special', 'show.x.special.3d.hsbs'):
            with t.subTest(name):
                base = t.base / name
                base.mkdir()
                path = f'{SHOW}/{name}.mkv'

                codes, printed, rows, tables = proof_run(
                    base, SHOW, False, [copy, path], proof_document()
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                moves = [row[:3] for row in rows]
                t.assertIn(['move', copy, target], moves)
                t.assertIn(['remove', path, f'_removed/{path}'], moves)
                t.assertEqual(
                    [ruling['id'] for ruling in tables['ruling']],
                    ['no-code.1'],
                )

    def test_label_beside_plain(t) -> None:
        stem = f'{SHOW}/show.x.s00e01.f1'
        targets = [f'{stem}.3d.hsbs.mkv', f'{stem}.mkv']
        for label, case, names in (
            ('a held pair keeps its names', '', targets),
            (
                'an old pair takes 1 label',
                'copies-show.x.s00e01',
                [
                    f'{SHOW}/Show.X.S00E01.3D.HSBS-GRP.mkv',
                    f'{SHOW}/Show.X.S00E01.1080p-GRP.mkv',
                ],
            ),
        ):
            with t.subTest(label):
                base = t.base / label
                base.mkdir()

                codes, printed, rows, _ = proof_run(
                    base, SHOW, False, names, proof_document()
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(
                    sorted(row[1:] for row in rows if row[1] in names),
                    sorted(
                        [name, target, case]
                        for name, target in zip(names, targets, strict=True)
                    ),
                )

    def test_label_limits(t) -> None:
        for label, show, names, stems in (
            (
                'a layout word of the show title',
                '3D Tab',
                ['hand.s01e01.3d.tab'],
                ['3d.tab.s01e01.pilot'],
            ),
            (
                'an edition label beside a plain copy',
                'Show X',
                [
                    'Show.X.S01E01.1080p-GRP',
                    'Show.X.S01E01.Extended.1080p-GRP',
                ],
                ['show.x.s01e01.pilot.copy1', 'show.x.s01e01.pilot.copy2'],
            ),
        ):
            with t.subTest(label):
                base = t.base / label
                base.mkdir()
                document = long_document('Pilot')
                document['facts']['title'] = show
                folder = f'shows/{show.lower().replace(" ", ".")}'

                codes, printed, rows, _ = proof_run(
                    base,
                    folder,
                    False,
                    [f'{SHOW}/{name}.mkv' for name in names],
                    document,
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(
                    [row[1:3] for row in rows if row[1].endswith('.mkv')],
                    [
                        [f'{folder}/{name}.mkv', f'{folder}/{stem}.mkv']
                        for name, stem in zip(names, stems, strict=True)
                    ],
                )
                t.assertNotIn('question:', printed)
                t.assertNotIn('a layout word that stands', printed)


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
    1001 when `pinned`, then run tidy, and plan and check when tidy writes
    a catalog. Return the exit codes, the printed text, the rows of
    plan.tsv (no row when plan stops) and the tables of the catalog (none
    without a catalog)."""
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
    (base / 'streams.tsv').chmod(0o600)
    list_copies(base / 'lib.json', base / 'texts')
    (base / 'damage.tsv').write_text('')
    (base / 'crc32.tsv').write_text('path\tsize\texpected\tactual\tresult\n')
    (base / 'crc32.tsv').chmod(0o600)
    tidy, plan = base / 'tidy', base / 'plan'
    pin = ['lookup', 'pin', '--kind', 'tv', '--name', show.partition('/')[2],
           '--id', '1001', '--cache', f'{base}/cache']  # fmt: skip
    with redirect_stdout(StringIO()) as printed:
        codes = [main(pin)] if pinned else []
        codes += [
            main(
                ['tidy', show, '--batch', f'{base}/lib.json',
                 '--cache', f'{base}/cache', '--out', str(tidy)]
            )
        ]  # fmt: skip
        if (tidy / 'catalog.toml').exists():
            codes += plan_check(base, plan)
    table = plan / 'plan.tsv'
    lines = table.read_text().splitlines() if table.exists() else []
    rows = [line.split('\t') for line in lines]
    catalog = tidy / 'catalog.toml'
    tables = tomllib.loads(catalog.read_text()) if catalog.exists() else {}
    return codes, printed.getvalue(), rows, tables


def plan_check(base: Path, plan: Path) -> list[int]:
    """Run plan into the new folder `plan`, then check, on the files that
    `proof_run` writes under `base`, and return the exit codes."""
    tidy = base / 'tidy'
    return [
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


OLD = 'movies/Film X (2001)'
NEW = 'movies/film.x.2001'
VIDEO = 'Film.X.2001.1080p-GRP'
RELEASE = 'Tale.2001.1080p-GRP'
KODI_NFO = '<movie><title>Film X</title></movie>\n'


def film_document(
    facts: dict[str, Any] | None = None, ident: int = 1001
) -> dict[str, Any]:
    """Return the cache entry of the film `ident` with `facts`, read 1 day
    ago: by default the invented film `Film X` of 2001 with the id 1001."""
    document = show_document()
    document['kind'] = 'movie'
    document['id'] = ident
    document['pages'] = [
        document['pages'][0].replace('/tv/1001', f'/movie/{ident}')
    ]
    document['facts'] = facts or {'title': 'Film X', 'year': 2001}
    return document


class SharedNameTests(TestCase):
    """Integration tests for the questions of video_library.tidy on a name
    that 2 titles or 2 folders take."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def hold(t, *folders: str) -> None:
        """Write a library of `folders`, each with 1 video of its name."""
        entries = []
        for folder in folders:
            code = '.s01e01' if folder.startswith('shows/') else ''
            video = f'{folder}/{Path(folder).name}{code}.mkv'
            entries += [('d', folder), ('f', video)]
        write_save_file(t.base / 'lib.json', t.base / 'drive', entries)

    def take(t, kind: str, ident: int, title: str, year: int | None) -> None:
        """Write the cache entry of the title `ident`."""
        document = show_document() if kind == 'tv' else film_document()
        document['id'] = ident
        document['pages'] = [f'https://www.themoviedb.org/{kind}/{ident}']
        document['facts'] |= {'title': title, 'year': year}
        if year is None:
            del document['facts']['year']
        store(t.base / 'cache', document)

    @property
    def cache(t) -> Cache:
        """The cache as a new command reads it."""
        return Cache(t.base / 'cache', datetime.now(UTC))

    def pin(t, kind: str, name: str, ident: int) -> None:
        """Pin `name` to `ident`, also in place of another id."""
        t.cache.pin(kind, name, ident, True)

    def ask(t, folder: str) -> str:
        """Return the question of tidy on `folder`."""
        tidy = FilmTidy if folder.startswith('movies/') else Tidy
        return tidy(folder, SaveFile(t.base / 'lib.json'), t.cache).question

    def freed(
        t, kind: str, name: str, ident: int, folder: str, old: int
    ) -> str:
        """Return the question of a pin that gives the new name `name` of
        `folder`, which holds the title `ident`, to the title `old`."""
        rule = 'show by hand, with another show name'
        options = f'--id {ident} --name <show>'
        if kind == 'film':
            rule = (
                'film by hand, with another movie name that holds the year '
                'and no 3D part, and that Kodi reads whole'
            )
            options = f'--id {ident} --name <movie>'
        return (
            'question: a pin gives the new name of this folder to another '
            f'title (id {old}): when the folder of that pin is gone or has '
            'another name, give the name to the title of this folder with '
            "'lookup pin "
            f"--kind {kind} --name {name} --replace --id {ident}', then run "
            f'tidy again; else write the rule of the {rule}, and pin that '
            f"name with 'lookup pin --kind {kind} {options}'; tidy asks again "
            'while the old pin stays'
            f'\tpath={folder}'
        )

    def test_cut_title(t) -> None:
        asks = 'question: Kodi cuts words of the name '
        whole = "question: the database title 'Tale Extended' gives the film "
        year = 'question: the cache holds no film of 2001 for '
        tale, extended = ('Tale', 2001), ('Tale Extended', 2001)
        release = 'Tale.Extended.2001.1080p-GRP'
        for name, films, question in (
            ('tale.extended.2001', [tale], f'{asks}tale.extended.2001,'),
            ('tale.extended.2001', [tale, extended], whole),
            ('tale.extended.2001', [extended], whole),
            ('Tale Extended (2001)', [tale, extended], whole),
            ('tale.extended.2001', [tale, ('Tale Extended', 2005)], asks),
            ('tale.extended.2001', [('Tale', 2005)], year),
            ('tale.extended.2001', [('Tale', None)], year),
            (
                'tale.extended.2001',
                [('Tale 2001', None)],
                'question: the cache holds no single film for the folder: ',
            ),
            ('tale.extended.2001', [tale, tale], 'question: the folder can '),
            ('Tale.2001.Extended.1080p-GRP', [tale, extended], ''),
            (release, [tale], f'{asks}{release.lower()},'),
            (release, [tale, extended], whole),
            ('tale.extended', [tale], ''),
            ('tale.extended', [tale, extended], whole),
            (
                'tale.extended.1895',
                [('Tale', 1895), ('Tale Extended', 1895)],
                whole,
            ),
            ('Tale.3D.HSBS.2001', [tale], ''),
            ('Tale.3D.Half-SBS.2001', [tale], ''),
            ('tale.opus.2001', [tale], asks),
            (
                'The.Big.Tab.3D.2001',
                [('The Big', 2001)],
                'question: the cache holds no single film for the folder: ',
            ),
            (
                'Tale.HSBS.3D.2001',
                [tale],
                'question: the cache holds no single film for the folder: ',
            ),
            (
                '!!.Limited.2001',
                [('Limited', 2001)],
                'question: the title of movies/!!.Limited.2001 holds no Latin ',
            ),
        ):
            with t.subTest(name, films=films):
                for entry in (t.base / 'cache').glob('movie/*'):
                    entry.unlink()
                for ident, film in enumerate(films, 1001):
                    t.take('movie', ident, *film)
                t.hold(f'movies/{name}')

                ret = t.ask(f'movies/{name}')

                t.assertTrue(ret.startswith(question), ret)
                t.assertEqual(bool(ret), bool(question), ret)

    def test_cut_title_of_a_pin(t) -> None:
        t.take('movie', 1002, 'Tale', 2001)
        t.hold('movies/tale.extended.2001')
        t.pin('movie', 'tale.extended', 1002)

        ret = t.ask('movies/tale.extended.2001')

        t.assertEqual(ret, '')

    def test_cut_title_beside_a_folder(t) -> None:
        t.take('movie', 1002, 'Tale', 2001)
        t.hold('movies/tale.extended.2001', 'movies/tale.2001')

        ret = t.ask('movies/tale.extended.2001')

        t.assertIn('the film takes the name tale.2001 of another film ', ret)
        t.assertIn('or, when they hold 2 films, pin the film of each ', ret)

    def test_shows_of_1_name(t) -> None:
        held = ('shows/Show X', 'shows/show.x.2001')
        head = 'question: the show takes the name show.x.2001 of another show '
        merge = f'{head}folder: merge the 2 folders by hand'
        fields = f'\tpath={held[0]}\tother={held[1]}'
        t.take('tv', 7, 'Show X', 2001)
        t.hold(*held)

        # Each cycle follows the way out of the question before it.
        asked = t.ask(held[0])
        t.pin('tv', 'show.x', 7)
        t.pin('tv', 'show.x.2001', 7)
        pinned = t.ask(held[0])
        t.hold(held[1])
        merged = t.ask(held[1])

        t.assertEqual(
            asked,
            f'{merge}, or, when they hold 2 shows, pin the show of each '
            "folder with 'lookup pin --kind tv --name show.x --id <id>' and "
            f"'lookup pin --kind tv --name show.x.2001 --id <id>'{fields}",
        )
        t.assertEqual(pinned, f'{merge}{fields}')
        t.assertEqual(merged, '')

    def test_2_shows_of_1_name(t) -> None:
        held = ('shows/Show X', 'shows/show.x.2001')
        t.take('tv', 7, 'Show X', 2001)
        t.take('tv', 8, 'Show X', 2011)
        t.pin('tv', 'show.x', 7)
        t.pin('tv', 'show.x.2001', 8)
        t.hold(*held)

        # The way out leads to the other folder, and then back.
        asked = t.ask(held[0])
        other = t.ask(held[1])
        t.hold(held[0], 'shows/show.x.2011')
        ret = t.ask(held[0])

        t.assertEqual(
            asked,
            'question: the show takes the name show.x.2001 of another show '
            'folder: that folder holds another show: run tidy on it, and '
            'answer its question or apply its plan, then run tidy again'
            f'\tpath={held[0]}\tother={held[1]}',
        )
        t.assertEqual(other, '')
        t.assertEqual(ret, t.freed('tv', 'show.x.2001', 7, held[0], 8))

        # The last cycles follow the first way out of that question.
        t.pin('tv', 'show.x.2001', 7)
        given = t.ask(held[0])
        t.hold('shows/show.x.2001', 'shows/show.x.2011')
        settled = t.ask('shows/show.x.2001')

        t.assertEqual((given, settled), ('', ''))

    def test_2_films_of_1_name(t) -> None:
        held = ('movies/Old Name (2001)', 'movies/tale.2001')
        t.take('movie', 1002, 'Tale', 2001)
        t.take('movie', 1003, 'Third', 2001)
        t.pin('movie', 'old.name.2001', 1002)
        t.pin('movie', 'tale.2001', 1003)
        t.hold(*held)

        # Each cycle follows the way out of the question before it.
        asked = t.ask(held[0])
        other = t.ask(held[1])
        t.hold(held[0], 'movies/third.2001')
        freed = t.ask(held[0])
        t.pin('movie', 'tale.2001', 1002)
        given = t.ask(held[0])
        t.hold('movies/tale.2001', 'movies/third.2001')
        settled = [t.ask(f'movies/{name}.2001') for name in ('tale', 'third')]

        t.assertIn('that folder holds another film: run tidy on it', asked)
        t.assertEqual(other, '')
        t.assertEqual(freed, t.freed('film', 'tale.2001', 1002, held[0], 1003))
        t.assertEqual((given, settled), ('', ['', '']))

    def test_films_of_1_name(t) -> None:
        held = ('movies/Old Name (2001)', 'movies/tale.2001')
        t.take('movie', 1002, 'Tale', 2001)
        t.pin('movie', 'old.name.2001', 1002)
        t.pin('movie', 'tale.2001', 1002)
        t.hold(*held)

        # The next cycle reads the folder after the merge by hand.
        asked = t.ask(held[0])
        t.hold(held[1])
        merged = t.ask(held[1])

        t.assertEqual(
            asked,
            'question: the film takes the name tale.2001 of another film '
            f'folder: merge the 2 folders by hand\tpath={held[0]}'
            f'\tother={held[1]}',
        )
        t.assertEqual(merged, '')

    def test_name_of_another_film(t) -> None:
        t.pin('movie', 'tale.2001', 1001)
        rename = (
            'question: a pin gives the name tale.2001 to the film '
            "'Tale Extended', and it is the name of the film 'Tale'{}: when "
            "the folder holds 'Tale', give the name to it with 'lookup pin "
            "--kind film --name tale.2001 --replace --id 1002'; else write "
            'the rule of the film by hand, with another movie name that holds '
            'the year and no 3D part, and that Kodi reads whole, pin that '
            "name with 'lookup pin --kind film --id 1001 --name <movie>', and "
            'then run the first command\tpath=movies/{}'
        )
        cut = 'Tale Extended'
        for held, title, year, expected in (
            ('tale.2001', 'Third', 2001, ''),
            ('tale.2001', 'Tale', 2005, ''),
            ('tale.2001', 'Tale', 2001, rename.format(' of 2001', 'tale.2001')),
            (
                'tale.2001', 'Tale', None,
                rename.format(' without a year', 'tale.2001'),
            ),
            ('Tale.2001', 'Tale', 2001, rename.format(' of 2001', 'Tale.2001')),
            (
                'Tale (2001)', 'Tale', 2001,
                rename.format(' of 2001', 'Tale (2001)'),
            ),
        ):  # fmt: skip
            with t.subTest(held, title=title, year=year):
                t.take('movie', 1001, cut, 2001)
                t.take('movie', 1002, title, year)
                t.hold(f'movies/{held}')

                ret = t.ask(f'movies/{held}')

                t.assertEqual(ret, expected)

        with t.subTest('renames a film that needs no name by hand'):
            t.take('movie', 1001, 'Old Name', 2001)
            t.take('movie', 1002, 'Tale', 2001)

            ret = t.ask('movies/Tale (2001)')

            t.assertEqual(ret, '')

    def test_name_of_a_whole_title(t) -> None:
        t.take('movie', 1001, 'Tale Extended', 2001)
        t.take('movie', 1002, 'Tale 2001', None)
        t.hold('movies/tale.2001')
        for pinned in ('tale', 'tale.2001'):
            with t.subTest(pinned):
                t.pin('movie', pinned, 1001)

                # The way out replaces the pin.
                asked = t.ask('movies/tale.2001')
                t.pin('movie', 'tale.2001', 1002)
                ret = t.ask('movies/tale.2001')

                t.assertIn(
                    "and it is the name of the film 'Tale 2001' without a "
                    "year: when the folder holds 'Tale 2001', give the name "
                    "to it with 'lookup pin --kind film --name tale.2001 "
                    "--replace --id 1002'; else ",
                    asked,
                )
                t.assertEqual(ret, '')


class TidyFilmPlanTests(TestCase):
    """Integration tests for the files of video_library.tidy.FilmTidy with
    video_library.cli.main: plan and check read them."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def test_write(t) -> None:
        with t.subTest('(a) a film folder with an old name'):
            names = [
                f'{OLD}/{VIDEO}.mkv',
                f'{OLD}/{VIDEO}.srt',
                f'{OLD}/movie.nfo',
                f'{OLD}/{VIDEO}.nfo',
                f'{OLD}/poster.jpg',
                f'{OLD}/fanart.jpg',
                f'{OLD}/notes.txt',
                f'{OLD}/INFO.yaml',
                f'{OLD}/Sample/film.x.2001.sample.mkv',
            ]
            texts = {
                f'{OLD}/movie.nfo': KODI_NFO,
                f'{OLD}/{VIDEO}.nfo': 'release notes\n',
                f'{OLD}/INFO.yaml': f'files:\n  {VIDEO}.mkv:\n    source: x\n',
            }

            run = film_run(t.base / 'a', OLD, names, texts)

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertIn(
                ['move', f'{OLD}/{VIDEO}.mkv', f'{NEW}/film.x.2001.mkv', ''],
                run.rows,
            )
            t.assertEqual(
                run.rulings,
                [
                    (f'{OLD}/Sample/film.x.2001.sample.mkv', 'sample.1'),
                    (f'{OLD}/fanart.jpg', 'picture.1'),
                    (f'{OLD}/notes.txt', 'film-file.1'),
                    (f'{OLD}/poster.jpg', 'picture.2'),
                ],
            )
            t.assertEqual(run.kept, [])

        with t.subTest('(b) a film folder that is tidy in full'):
            names = [
                f'{NEW}/film.x.2001-poster.jpg',
                f'{NEW}/film.x.2001.mkv',
                f'{NEW}/film.x.2001.nfo',
                f'{NEW}/film.x.2001.srt',
            ]
            texts = {f'{NEW}/film.x.2001.nfo': KODI_NFO}

            run = film_run(t.base / 'b', NEW, names, texts)

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertEqual(run.kept, names)
            t.assertEqual(
                [row for row in run.rows if row[0] in ('move', 'remove')], []
            )

        with t.subTest('(b1) a tidy film folder without a .nfo file'):
            names = [
                f'{NEW}/film.x.2001-poster.jpg',
                f'{NEW}/film.x.2001.mkv',
                f'{NEW}/film.x.2001.srt',
            ]

            run = film_run(t.base / 'b1', NEW, names, {})

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(
                run.tables,
                {
                    'rule': [
                        {
                            'match': (
                                r'^movies/film\.x\.2001/'
                                r'film\.x\.2001\-poster\.jpg\Z'
                            ),
                            'action': 'keep',
                        },
                        {
                            'match': r'^movies/film\.x\.2001/',
                            'movie': 'film.x.2001',
                            'tmdb': 1001,
                        },
                    ]
                },
            )

        with t.subTest('(c) a video with an old name in a tidy folder'):
            names = [
                f'{NEW}/{VIDEO}.mkv',
                f'{NEW}/fanart.jpg',
                f'{NEW}/poster.jpg',
            ]

            run = film_run(t.base / 'c', NEW, names, {})

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertEqual(run.kept, names[1:])
            t.assertIn(
                ['move', f'{NEW}/{VIDEO}.mkv', f'{NEW}/film.x.2001.mkv', ''],
                run.rows,
            )

        with t.subTest('(d) names that differ from their targets in case'):
            names = [
                f'{NEW}/Film.X.2001.mkv',
                f'{NEW}/Film.X.2001.nfo',
                f'{NEW}/Film.X.2001.srt',
            ]
            texts = {f'{NEW}/Film.X.2001.nfo': KODI_NFO}

            run = film_run(t.base / 'd', NEW, names, texts)

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertEqual(run.kept, names)
            t.assertIn('case-only names: 3', run.printed.splitlines())

        with t.subTest('(e) a film folder with an old name and extras'):
            names = [
                f'{OLD}/{VIDEO}.mkv',
                f'{OLD}/extras/a.mkv',
                f'{OLD}/extras/b.mkv',
                f'{OLD}/movie.nfo',
            ]
            texts = {f'{OLD}/movie.nfo': KODI_NFO}

            run = film_run(t.base / 'e', OLD, names, texts)

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertEqual(run.rulings, [])
            t.assertIn(
                [
                    'move',
                    f'{OLD}/extras/a.mkv',
                    f'{NEW}/extras/film.x.2001.a.mkv',
                    '',
                ],
                run.rows,
            )

        with t.subTest('(f) orphan artwork, subtitle and .nfo file'):
            names = [
                f'{OLD}/{VIDEO}.mkv',
                f'{OLD}/Other-poster.jpg',
                f'{OLD}/Other.srt',
                f'{OLD}/other.nfo',
            ]
            texts = {f'{OLD}/other.nfo': KODI_NFO}

            run = film_run(t.base / 'f', OLD, names, texts)

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertEqual(
                run.rulings,
                [
                    (f'{OLD}/Other-poster.jpg', 'film-orphan.1'),
                    (f'{OLD}/Other.srt', 'film-orphan.2'),
                    (f'{OLD}/other.nfo', 'film-orphan.3'),
                ],
            )

        with t.subTest('(k) the followers of the film'):
            names = [
                f'{OLD}/{VIDEO}.mkv',
                f'{OLD}/{VIDEO}_en.srt',
                f'{OLD}/German.srt',
                f'{OLD}/Subs/French.srt',
                f'{OLD}/{VIDEO}-poster.jpg',
            ]

            run = film_run(t.base / 'k', OLD, names, {})
            moved = sorted(row[1] for row in run.rows if row[0] == 'move')

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertEqual(run.rulings, [])
            t.assertEqual(moved, sorted(names))

        with t.subTest('(l) a film that takes the name of a folder'):
            names = [f'{OLD}/{VIDEO}.mkv']
            other = 'movies/Film.X.2001/Film.X.2001.mkv'

            run = film_run(t.base / 'l', OLD, names, {}, others=(other,))

            t.assertEqual(run.codes, [0], run.printed)
            t.assertEqual(
                run.printed.splitlines(),
                [
                    (
                        'question: the film takes the name film.x.2001 of '
                        'another film folder: merge the 2 folders by hand'
                        f'\tpath={OLD}\tother=movies/Film.X.2001'
                    )
                ],
            )
            t.assertEqual(run.tables, {})

        with t.subTest('(m) the same without a year'):
            folder = 'movies/Film.X.1080p-GRP'
            names = [f'{folder}/{VIDEO}.mkv']
            other = 'movies/Film X/Film.X.mkv'
            films = [film_document({'title': 'Film X'})]

            run = film_run(
                t.base / 'm', folder, names, {}, others=(other,), films=films
            )

            t.assertEqual(run.codes, [0], run.printed)
            t.assertEqual(
                run.printed.splitlines(),
                [
                    (
                        'question: the film takes the name film.x of '
                        'another film folder: merge the 2 folders by hand, '
                        'or, when they hold 2 films, pin the film of each '
                        "folder with 'lookup pin --kind film --name "
                        "film.x.1080p-grp --id <id>' and 'lookup pin --kind "
                        "film --name film.x --id <id>'"
                        f'\tpath={folder}\tother=movies/Film X'
                    )
                ],
            )
            t.assertEqual(run.tables, {})

        with t.subTest('(n) followers that take the name of the film'):
            names = [
                f'{NEW}/{VIDEO}.mkv',
                f'{NEW}/film.x.2001.en.srt',
                f'{NEW}/film.x.2001.nfo',
            ]
            texts = {f'{NEW}/film.x.2001.nfo': KODI_NFO}

            run = film_run(t.base / 'n', NEW, names, texts)

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertEqual(run.rulings, [])
            t.assertEqual(run.kept, names[1:])

        with t.subTest('(t) a longer video name of the film stem'):
            names = [
                f'{NEW}/film.x.2001.1080p.mkv',
                f'{NEW}/film.x.2001.1080p.en.srt',
            ]

            run = film_run(t.base / 't', NEW, names, {})

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertEqual(run.rulings, [])
            t.assertEqual(run.kept, [])

        with t.subTest('(o) a folder name that differs only in case'):
            folder = 'movies/Film.X.2001'
            names = [
                f'{folder}/Film.X.2001.mkv',
                f'{folder}/fanart.jpg',
                f'{folder}/poster.jpg',
            ]

            run = film_run(t.base / 'o', folder, names, {})

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertEqual(run.rulings, [])
            t.assertEqual(run.kept, names)
            t.assertIn('case-only names: 3', run.printed.splitlines())

        with t.subTest('(u) a film stem that differs only in case'):
            folder = 'movies/Film.X.2001'
            names = [
                f'{folder}/{VIDEO}.mkv',
                f'{folder}/Film.X.2001-poster.jpg',
                f'{folder}/Film.X.2001.en.srt',
                f'{folder}/Film.X.2001.nfo',
            ]
            texts = {f'{folder}/Film.X.2001.nfo': KODI_NFO}

            run = film_run(t.base / 'u', folder, names, texts)

            t.assertEqual(run.codes, [0], run.printed)
            t.assertEqual(
                run.printed.splitlines(),
                [f'{SPLIT}{folder} (target name film.x.2001){RENAME}'],
            )
            t.assertEqual(run.tables, {})

        with t.subTest('(u) the same files after a rename of the folder'):
            names = [name.replace(folder, NEW) for name in names]
            texts = {f'{NEW}/Film.X.2001.nfo': KODI_NFO}

            run = film_run(t.base / 'u-renamed', NEW, names, texts)

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertEqual(run.rulings, [])
            t.assertEqual(run.kept, names[1:])
            t.assertIn('case-only names: 3', run.printed.splitlines())

        with t.subTest(
            '(aa) a subtitle of the film stem in Subs and beside it'
        ):
            folder = 'movies/Film.X.2001'
            names = [
                f'{folder}/{VIDEO}.mkv',
                f'{folder}/Film.X.2001.en.srt',
                f'{folder}/Subs/Film.X.2001.en.srt',
            ]

            run = film_run(t.base / 'aa', folder, names, {})

            t.assertEqual(run.codes, [0], run.printed)
            t.assertEqual(
                run.printed.splitlines(),
                [f'{SPLIT}{folder} (target name film.x.2001){CLASH}'],
            )
            t.assertEqual(run.tables, {})

        with t.subTest('(aa) the same files after a rename of the folder'):
            names = [name.replace(folder, NEW) for name in names]

            run = film_run(t.base / 'aa-renamed', NEW, names, {})

            t.assertEqual(run.codes, [0, 0, 1], run.printed)
            t.assertIn(
                'new paths differ only in case: movies/film.x.2001/'
                'Film.X.2001.en.srt '
                'and movies/film.x.2001/film.x.2001.en.srt',
                run.printed.splitlines(),
            )

        with t.subTest('(ac) 2 kept subtitles that differ only in case'):
            folder = 'movies/Film.X.2001'
            names = [
                f'{folder}/film.x.2001.mkv',
                f'{folder}/Film.X.2001.en.srt',
                f'{folder}/film.x.2001.en.srt',
                f'{folder}/Subs/2_French.srt',
            ]

            run = film_run(t.base / 'ac', folder, names, {})

            t.assertEqual(run.codes, [0], run.printed)
            t.assertEqual(
                run.printed.splitlines(),
                [f'{SPLIT}{folder} (target name film.x.2001){RENAME}'],
            )
            t.assertEqual(run.tables, {})

        with t.subTest('(ac) the same files after a rename of the folder'):
            names = [name.replace(folder, NEW) for name in names]

            run = film_run(t.base / 'ac-renamed', NEW, names, {})

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])

        with t.subTest('(ad) a video name of another case with an INFO.yaml'):
            names = [f'{NEW}/Film.X.2001.mkv', f'{NEW}/INFO.yaml']
            texts = {names[1]: 'files:\n  Film.X.2001.mkv:\n    source: x\n'}

            run = film_run(t.base / 'ad', NEW, names, texts)

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(info_rows(run.rows), [['keep', names[1], names[1]]])
            t.assertEqual(run.faults, [])

        with t.subTest('(ad) the same files after a rename of the video'):
            names = [f'{NEW}/film.x.2001.mkv', f'{NEW}/INFO.yaml']

            run = film_run(t.base / 'ad-renamed', NEW, names, texts)

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertIn(['create', '', names[1]], [row[:3] for row in run.rows])

        with t.subTest('(ab) a subtitle in Subs of a folder of another case'):
            folder = 'movies/Film.X.2001'
            names = [f'{folder}/{VIDEO}.mkv', f'{folder}/Subs/2_English.srt']

            run = film_run(t.base / 'ab', folder, names, {})

            t.assertEqual(run.codes, [0], run.printed)
            t.assertEqual(
                run.printed.splitlines(),
                [f'{SPLIT}{folder} (target name film.x.2001){RENAME}'],
            )
            t.assertEqual(run.tables, {})

        with t.subTest('(ab) the same files after a rename of the folder'):
            names = [name.replace(folder, NEW) for name in names]

            run = film_run(t.base / 'ab-renamed', NEW, names, {})

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertIn(
                ['move', names[1], f'{NEW}/film.x.2001.en.srt', ''], run.rows
            )

        with t.subTest('(v) the same files in a folder of another name'):
            folder = 'movies/Other Name'
            names = [
                f'{folder}/{VIDEO}.mkv',
                f'{folder}/Film.X.2001-poster.jpg',
                f'{folder}/Film.X.2001.en.srt',
                f'{folder}/Film.X.2001.nfo',
            ]
            texts = {f'{folder}/Film.X.2001.nfo': KODI_NFO}

            run = film_run(
                t.base / 'v', folder, names, texts, pins=('Other Name',)
            )

            t.assertEqual(run.codes, [0, 0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertEqual(
                run.rulings,
                [
                    (names[1], 'film-orphan.1'),
                    (names[2], 'film-orphan.2'),
                    (names[3], 'film-orphan.3'),
                ],
            )
            t.assertEqual(
                [ruling['recommendation'] for ruling in run.tables['ruling']],
                ['place it by a hand row in the folder of the film'] * 3,
            )

        with t.subTest('(w) a subtitle below another folder in Subs'):
            names = [f'{NEW}/film.x.2001.mkv', f'{NEW}/Subs/Other/zz.srt']

            run = film_run(t.base / 'w', NEW, names, {})

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertEqual(run.rulings, [(names[1], 'film-orphan.1')])

        with t.subTest('(x) a language name and a numbered name in Subs'):
            names = [
                f'{NEW}/film.x.2001.mkv',
                f'{NEW}/Subs/2_French.srt',
                f'{NEW}/Subs/English.srt',
            ]

            run = film_run(t.base / 'x', NEW, names, {})
            moved = [row[:3] for row in run.rows if row[0] == 'move']

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertEqual(
                moved,
                [
                    ['move', names[1], f'{NEW}/film.x.2001.fr.srt'],
                    ['move', names[2], f'{NEW}/film.x.2001.en.srt'],
                ],
            )

        with t.subTest('(y) a dated folder of a film without a year'):
            folder = 'movies/Film Q (2003)'
            names = [f'{folder}/Film.Q.2003.mkv']
            films = [film_document({'title': 'Film Q'})]

            run = film_run(t.base / 'y', folder, names, {}, films=films)

            t.assertEqual(run.codes, [0], run.printed)
            t.assertEqual(
                run.printed.splitlines(),
                [
                    (
                        'question: the cache holds no film of 2003 for '
                        f"{folder}, but the film 'Film Q' without a year: "
                        'look up the film of 2003 and hand over the answer '
                        "with 'lookup take', or correct the year of the "
                        'folder name'
                    )
                ],
            )
            t.assertEqual(run.tables, {})

        low = VIDEO.lower()
        for label, folder, names, others, video, rulings, kept in (
            (
                '(z) followers of a video stem of another case',
                NEW,
                [
                    f'{NEW}/{VIDEO}.mkv',
                    f'{NEW}/{low}.en.srt',
                    f'{NEW}/{low}.nfo',
                ],
                (),
                f'{NEW}/film.x.2001.mkv',
                [],
                [f'{NEW}/{low}.en.srt', f'{NEW}/{low}.nfo'],
            ),
            (
                '(z) an .nfo file of a video stem of another case',
                OLD,
                [f'{OLD}/{VIDEO}.mkv', f'{OLD}/{low}.nfo'],
                (),
                f'{NEW}/film.x.2001.mkv',
                [(f'{OLD}/{low}.nfo', 'film-orphan.1')],
                [],
            ),
            (
                '(z) a subtitle of a video stem of another case',
                OLD,
                [f'{OLD}/{VIDEO}.mkv', f'{OLD}/{low}.en.srt'],
                (),
                f'{NEW}/film.x.2001.mkv',
                [(f'{OLD}/{low}.en.srt', 'film-orphan.1')],
                [],
            ),
            (
                '(z) artwork of a video stem of another case',
                OLD,
                [f'{OLD}/{VIDEO}.mkv', f'{OLD}/{low}-poster.jpg'],
                (),
                f'{NEW}/film.x.2001.mkv',
                [(f'{OLD}/{low}-poster.jpg', 'film-orphan.1')],
                [],
            ),
            (
                '(z) a folder in Subs of a video stem of another case',
                OLD,
                [f'{OLD}/{VIDEO}.mkv', f'{OLD}/Subs/{low}/English.srt'],
                (),
                f'{NEW}/film.x.2001.mkv',
                [(f'{OLD}/Subs/{low}/English.srt', 'film-orphan.1')],
                [],
            ),
            (
                '(z) an INFO.yaml file of another case',
                NEW,
                [f'{NEW}/film.x.2001.mkv', f'{NEW}/info.yaml'],
                (),
                f'{NEW}/film.x.2001.mkv',
                [(f'{NEW}/info.yaml', 'film-file.1')],
                [f'{NEW}/film.x.2001.mkv'],
            ),
            (
                '(z) a folder of the title name without the year',
                'movies/Film.X',
                ['movies/Film.X/Film.X.mkv'],
                ('movies/film.x/film.x.mkv',),
                'movies/film.x.2001/film.x.2001.mkv',
                [],
                [],
            ),
        ):
            with t.subTest(label):
                texts = {
                    name: KODI_NFO
                    for name in names
                        if name.endswith('.nfo')
                }  # fmt: skip

                run = film_run(
                    t.base / label, folder, names, texts, others=others
                )

                t.assertEqual(run.codes, [0, 0, 0], run.printed)
                t.assertEqual(run.faults, [])
                t.assertIn(video, [row[2] for row in run.rows])
                t.assertEqual(run.rulings, rulings)
                t.assertEqual(run.kept, kept)

        with t.subTest('(p) artwork in another folder'):
            names = [f'{OLD}/{VIDEO}.mkv', f'{OLD}/art/Other-poster.jpg']

            run = film_run(t.base / 'p', OLD, names, {})

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertEqual(run.rulings, [(names[1], 'film-orphan.1')])
            t.assertNotIn(
                f'{NEW}/film.x.2001-poster.jpg',
                [row[2] for row in run.rows if row[0] == 'move'],
            )

        with t.subTest('(ae) an actor image in a folder with an old name'):
            names = [f'{OLD}/{VIDEO}.mkv', f'{OLD}/.actors/Some_Actor.jpg']

            run = film_run(t.base / 'ae', OLD, names, {})

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertEqual(run.rulings, [])
            t.assertIn(
                ['move', names[1], f'{NEW}/.actors/Some_Actor.jpg', ''],
                run.rows,
            )

        for label, folder in (
            (
                '(af) an actor image in a folder of another case',
                'movies/Film.X.2001',
            ),
            ('(ag) an actor image in a tidy film folder', NEW),
        ):
            with t.subTest(label):
                names = [
                    f'{folder}/.actors/Some_Actor.jpg',
                    f'{folder}/film.x.2001.mkv',
                ]

                run = film_run(t.base / label, folder, names, {})

                t.assertEqual(run.codes, [0, 0, 0], run.printed)
                t.assertEqual(run.faults, [])
                t.assertEqual(run.rulings, [])
                t.assertEqual(run.kept, names)

        for label, films, question in (
            (
                '(q) 1 film of the title of another year',
                [film_document({'title': 'Film Q', 'year': 1990})],
                (
                    'question: the cache holds no film of 2003 for '
                    "movies/Film Q (2003), but the film 'Film Q' of 1990: "
                    'look up the film of 2003 and hand over the answer with '
                    "'lookup take', or when the folder holds the cached film, "
                    'rename the folder by hand to film.q.1990'
                ),
            ),
            (
                '(q) 2 films of the title of other years',
                [
                    film_document({'title': 'Film Q', 'year': 1990}),
                    film_document({'title': 'Film Q', 'year': 2005}, 1002),
                ],
                (
                    'question: the cache holds no film of 2003 for '
                    "movies/Film Q (2003), but 'Film Q' of 1990 and 'Film Q' "
                    'of 2005: look up the film of 2003 and hand over the '
                    "answer with 'lookup take', or correct the year of the "
                    'folder name'
                ),
            ),
        ):
            with t.subTest(label):
                base = t.base / f'q{len(films)}'
                folder = 'movies/Film Q (2003)'

                run = film_run(
                    base,
                    folder,
                    [f'{folder}/Film.Q.2003.mkv'],
                    {},
                    films=films,
                )

                t.assertEqual(run.codes, [0], run.printed)
                t.assertEqual(run.printed.splitlines(), [question])
                t.assertEqual(run.tables, {})

        others = [
            film_document({'title': 'Film Q', 'year': 1990}),
            film_document({'title': 'Film Q', 'year': 2005}, 1002),
        ]
        taken = film_document({'title': 'Film Q', 'year': 2003}, 1003)
        for label, films, year in (
            ('(q) the film of the year after lookup take', [taken], 2003),
            ('(q) the year of a cached film in the folder name', [], 1990),
        ):
            with t.subTest(label):
                folder = f'movies/Film Q ({year})'

                run = film_run(
                    t.base / f'q{year}',
                    folder,
                    [f'{folder}/a.mkv'],
                    {},
                    films=[*others, *films],
                )

                t.assertEqual(run.codes, [0, 0, 0], run.printed)
                t.assertIn(
                    f'movies/film.q.{year}/film.q.{year}.mkv',
                    [row[2] for row in run.rows],
                )

        with t.subTest('(s) a cache title that gives no folder name'):
            names = [f'{OLD}/{VIDEO}.mkv']
            films = [
                film_document(
                    {'title': 'Ψ Ω', 'original_title': 'Film X', 'year': 2001}
                )
            ]

            run = film_run(t.base / 's', OLD, names, {}, films=films)

            t.assertEqual(run.codes, [0], run.printed)
            t.assertEqual(
                run.printed.splitlines(),
                [
                    (
                        f"question: the title 'Ψ Ω' of the film of {OLD} "
                        'gives no folder name, as it holds no Latin letter '
                        'and no digit: write the rule of the film by hand'
                    )
                ],
            )
            t.assertEqual(run.tables, {})

        with t.subTest('(g) a cache miss'):
            names = [f'{OLD}/{VIDEO}.mkv']

            run = film_run(t.base / 'g', OLD, names, {}, cached=False)

            t.assertEqual(run.codes, [0], run.printed)
            t.assertEqual(
                run.printed.splitlines(),
                [
                    (
                        'question: the cache holds no single film for the '
                        "folder: look up the film 'film.x' of 2001 and hand "
                        "over the answer with 'lookup take', or pin 1 film with "
                        "'lookup pin --kind film --name film.x --id <id>'"
                        f'\tpath={OLD}'
                    )
                ],
            )
            t.assertEqual(run.listed, names)
            t.assertEqual(run.tables, {})

        with t.subTest('(h) a namesake in the library'):
            names = [f'{OLD}/{VIDEO}.mkv']
            other = 'movies/Film X (1990)/Film.X.1990.mkv'

            run = film_run(t.base / 'h', OLD, names, {}, others=(other,))

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertEqual(
                [rule.get('movie') for rule in run.tables['rule']],
                ['film.x.2001'],
            )
            t.assertNotIn(
                'namesake',
                [line.split('\t')[0] for line in run.printed.splitlines()],
            )
            t.assertIn(
                [
                    'move',
                    f'{OLD}/{VIDEO}.mkv',
                    'movies/film.x.2001/film.x.2001.mkv',
                    '',
                ],
                run.rows,
            )

        with t.subTest('(ah) a film folder of the year without a namesake'):
            names = [f'{NEW}/Film.X.2001.mkv', f'{NEW}/INFO.yaml']
            texts = {f'{NEW}/INFO.yaml': 'files:\n  Film.X.2001.mkv: {}\n'}

            run = film_run(t.base / 'ah', NEW, names, texts)

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertEqual(
                {
                    row[2].rpartition('/')[0]
                    for row in run.rows
                        if row[0] in ('move', 'keep', 'create')
                },
                {NEW},
            )  # fmt: skip
            t.assertNotIn(
                'namesake',
                [line.split('\t')[0] for line in run.printed.splitlines()],
            )

        with t.subTest('(ai) a film folder without a year'):
            folder = 'movies/Film X'
            names = [f'{folder}/Film.X.mkv']

            run = film_run(t.base / 'ai', folder, names, {})

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.faults, [])
            t.assertIn(
                [
                    'move',
                    f'{folder}/Film.X.mkv',
                    'movies/film.x.2001/film.x.2001.mkv',
                    '',
                ],
                run.rows,
            )

        with t.subTest('(i) 2 videos in the folder'):
            names = [f'{OLD}/a.mkv', f'{OLD}/b.mkv']

            run = film_run(t.base / 'i', OLD, names, {})

            t.assertEqual(run.codes, [1], run.printed)
            t.assertEqual(
                run.printed.splitlines(),
                [
                    (
                        f'tidy stopped: {OLD} holds 2 or more videos: '
                        f'{OLD}/a.mkv, {OLD}/b.mkv; a later version plans '
                        'such a folder'
                    )
                ],
            )
            t.assertFalse(run.tidy.exists())

        for label, target, stop in (
            (
                '(j) a collection folder',
                'movies/c',
                (
                    'movies/c holds no video of its own, as a collection '
                    'folder: a later version plans it'
                ),
            ),
            (
                '(j) a film folder in a collection folder',
                'movies/c/x',
                (
                    'movies/c/x lies in a collection folder: a later version '
                    'plans it'
                ),
            ),
            (
                '(j) movies itself',
                'movies',
                (
                    'tidy takes a film folder movies/<name>; a later version '
                    'plans movies'
                ),
            ),
        ):
            with t.subTest(label):
                base = t.base / target.replace('/', '-')

                run = film_run(base, target, ['movies/c/x/x.mkv'], {})

                t.assertEqual(run.codes, [1], run.printed)
                t.assertEqual(
                    run.printed.splitlines(), [f'tidy stopped: {stop}']
                )

    def test_ass_script(t) -> None:
        film, show = f'{NEW}/film.x.2001', f'{SHOW}/show.x.s01e01'
        script, text = '[Script Info]\n', '1\n'
        for label, video, old, start, new in (
            ('a settled film', f'{film}.mkv', f'{film}.en.srt', script,
             f'{film}.en.ass'),
            ('a new film', f'{OLD}/Film.mkv', f'{OLD}/Film.en.srt', script,
             f'{film}.en.ass'),
            ('a new title', f'{show}.mkv', f'{show}.en.srt', script,
             f'{show}.pilot.one.en.ass'),
            ('a settled show', f'{show}.pilot.one.mkv',
             f'{show}.pilot.one.en.smi', script, f'{show}.pilot.one.en.ass'),
            ('another text', f'{film}.mkv', f'{film}.en.srt', text,
             f'{film}.en.srt'),
            ('no language', f'{film}.mkv', f'{film}.srt', text,
             f'{film}.srt'),
            ('a number', f'{film}.mkv', f'{film}.en.2.srt', text,
             f'{film}.en.2.srt'),
        ):  # fmt: skip
            with t.subTest(label):
                run = film_run(
                    t.base / label.replace(' ', '-'),
                    old.rpartition('/')[0],
                    [video, old],
                    {old: start},
                    films=[film_document(), proof_document()],
                )

                action = 'keep' if old == new else 'move'
                t.assertEqual(run.codes, [0, 0, 0], run.printed)
                t.assertIn([action, old, new, ''], run.rows)
                t.assertEqual(run.rulings, [])

        with t.subTest('a kept file of the name with .ass'):
            names = [f'{film}{tail}' for tail in ('.en.ass', '.en.srt')]

            run = film_run(
                t.base / 'crowded', NEW, [f'{film}.mkv', *names],
                {names[1]: script},
            )  # fmt: skip

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(run.kept, [*names, f'{film}.mkv'])
            t.assertIn(
                'note: plan keeps the extension of 1 subtitle with an ASS '
                'script: with .ass, 2 files take one name\n',
                run.printed,
            )

        for label, video in (
            ('a stem that differs only in case', 'Film.X.2001.mkv'),
            ('an extension that differs only in case', 'film.x.2001.MKV'),
        ):
            with t.subTest(label):
                stem = f'{NEW}/{video[:-4]}'
                paths = [
                    f'{NEW}/{video}',
                    f'{stem}.en.srt',
                    f'{NEW}/INFO.yaml',
                ]

                run = film_run(
                    t.base / label.replace(' ', '-'), NEW, paths,
                    {paths[1]: script, paths[2]: old_info(paths[0])},
                )  # fmt: skip

                t.assertEqual(run.codes, [0, 0, 0], run.printed)
                t.assertEqual(run.kept, sorted(paths))
                t.assertEqual(len(run.rows), 3)

    def test_old_year(t) -> None:
        for year, folder in (
            (1895, 'movies/Film One'),
            (2150, 'movies/Film One'),
            (1895, 'movies/Film One (1895)'),
        ):
            with t.subTest(folder, year=year):
                films = [film_document({'title': 'Film One', 'year': year})]
                if folder.endswith(')'):
                    films.append(
                        film_document(
                            {'title': 'Film One', 'year': 1950}, 1002
                        )
                    )
                base = t.base / f'{year} {len(films)}'
                new = f'movies/film.one.{year}/film.one.{year}.mkv'
                first = film_run(
                    base, folder, [f'{folder}/a.mkv'], {}, films=films
                )
                t.assertEqual(first.codes, [0, 0, 0], first.printed)
                t.assertIn(new, [row[2] for row in first.rows])

                # The next run reads the folder name that the first run wrote.
                after = film_run(
                    t.base / f'{base.name} after',
                    new.rpartition('/')[0],
                    [new],
                    {},
                    films=films,
                )

                t.assertEqual(after.codes, [0, 0, 0], after.printed)
                t.assertEqual(after.kept, [new])

    def test_picture_in_place(t) -> None:
        for label, picture in (
            ('at its new path', 'film.x.2001.jpg'),
            ('at its new path in another case', 'film.x.2001.JPG'),
        ):
            with t.subTest(label):
                names = [f'{NEW}/film.x.2001.mp4', f'{NEW}/{picture}']

                run = film_run(t.base / picture, NEW, names, {})

                t.assertEqual(run.codes, [0, 0, 0], run.printed)
                t.assertIn(['keep', names[1], names[1], ''], run.rows)

    def test_misread_name(t) -> None:
        for title, held, stem, name, reading, label in (
            (
                'Tab-3D Tale',
                'tale.2001',
                RELEASE,
                'tab-3d.tale.2001',
                'tab',
                '',
            ),
            (
                'Tale Extended',
                'tale.2001',
                RELEASE,
                'tale.extended.2001',
                'tale',
                '',
            ),
            ('Tale Opus', 'tale.2001', RELEASE, 'tale.opus.2001', 'tale', ''),
            (
                'Tale 3D',
                'tale.3d.2001',
                'tale.3d.2001',
                'tale.3d.2001',
                'tale',
                '',
            ),
            ('Tale 3D', 'Tale.2001', 'Tale.2001', 'tale.3d.2001', 'tale', ''),
            (
                'Tale 3D',
                'tale.2001',
                'Tale.2001.3D.HSBS-GRP',
                'tale.3d.2001',
                'tale',
                'label = "3d.hsbs" and ',
            ),
        ):
            with t.subTest(title, held=held, stem=stem):
                run = film_run(
                    t.base / f'{title} {held} {stem}',
                    f'movies/{held}',
                    [f'movies/{held}/{stem}.mkv'],
                    {},
                    films=[film_document({'title': title, 'year': 2001})],
                    pins=(held,),
                )

                t.assertEqual(run.codes, [0, 0], run.printed)
                t.assertEqual(run.tables, {})
                t.assertEqual(
                    run.printed.splitlines()[-1],
                    f"question: the database title '{title}' gives the film "
                    f"the name {name}, and Kodi reads '{reading}' 2001 from "
                    f'it: write the rule of the film by hand, with {label}a '
                    'movie name that holds the year and no 3D part, and that '
                    'Kodi reads whole, then pin that name with '
                    "'lookup pin --kind film --id 1001 --name <movie>'"
                    f'\tpath=movies/{held}',
                )

        for held, stem in (
            ('Tale Sample (2001)', RELEASE),
            ('tale.sample.2001', 'tale.sample.2001'),
        ):
            with t.subTest('a title with the word sample', held=held):
                run = film_run(
                    t.base / held,
                    f'movies/{held}',
                    [f'movies/{held}/{stem}.mkv'],
                    {},
                    films=[
                        film_document({'title': 'Tale Sample', 'year': 2001})
                    ],
                )

                t.assertEqual(run.codes, [0], run.printed)
                t.assertEqual(
                    run.printed.splitlines()[-1],
                    "question: the database title 'Tale Sample' gives the "
                    'film the name tale.sample.2001, and Kodi reads nothing '
                    'from it, because of the word sample: write the rule of '
                    'the film by hand, with a movie name that holds the year '
                    'and no 3D part, and that Kodi reads whole, then pin that '
                    "name with 'lookup pin --kind film --id 1001 --name "
                    f"<movie>'\tpath=movies/{held}",
                )

    def test_misread_layout(t) -> None:
        for held, name in (
            ('tale.long.2001', 'tale.long.2001'),
            ('old', '<folder>'),
        ):
            with t.subTest(held):
                run = film_run(
                    t.base / held,
                    f'movies/{held}',
                    [f'movies/{held}/{held}.3d.mkv'],
                    {},
                    films=[
                        film_document({'title': 'Tale Extended', 'year': 2001})
                    ],
                    pins=(held,),
                )

                t.assertIn(
                    f"the layout, such as '{name}.3d.hsbs', or take the word",
                    run.printed,
                )

    def test_name_by_hand(t) -> None:
        for title, year, stem, movie, label in (
            ('Tab-3D Tale', 2001, RELEASE, 'tale.three-d.2001', ''),
            ('Tale 3D', 2001, RELEASE, 'tale.2001', ''),
            ('Tale 3D', 2001, RELEASE, '3d.tale.2001', ''),
            ('Tale Sample', 2001, RELEASE, 'tale.probe.2001', ''),
            (
                'Sample Tale',
                2001,
                'Tale.2001.3D.HSBS-GRP',
                'tale.probe.2001',
                '3d.hsbs',
            ),
            (
                'Tale 3D',
                2001,
                'Tale.2001.3D.HSBS-GRP',
                'tale.three-d.2001',
                '3d.hsbs',
            ),
            (
                'Tale Extended',
                1895,
                'Tale.1895.1080p-GRP',
                'tale.long.1895',
                '',
            ),
        ):
            with t.subTest(title, movie=movie, label=label):
                films = [film_document({'title': title, 'year': year})]
                video = f'movies/old/{stem}.mkv'
                name = '.'.join(filter(None, (movie, label)))
                target = f'movies/{movie}/{name}.mkv'
                keys = f'label = "{label}"\n' if label else ''

                # Two cycles, because the way out changes the library.
                asked = film_run(
                    t.base / f'{title} {name}',
                    'movies/old',
                    [video],
                    {},
                    films=films,
                    pins=('old',),
                )
                (asked.tidy / 'catalog.toml').write_text(
                    "[[rule]]\nmatch = '^movies/old/'\n"
                    f'movie = "{movie}"\ntmdb = 1001\n{keys}'
                )
                with redirect_stdout(StringIO()):
                    codes = plan_codes(t.base / f'{title} {name}')

                t.assertIn('question: the database title ', asked.printed)
                t.assertEqual(codes, [0, 0])
                t.assertIn(['move', video, target, ''], asked.rows)

                run = film_run(
                    t.base / f'{title} {name} again',
                    f'movies/{movie}',
                    [target],
                    {},
                    films=films,
                    pins=(movie,),
                )

                t.assertEqual(run.codes, [0, 0, 0, 0], run.printed)
                t.assertEqual(run.kept, [target])
                t.assertIn(
                    f'note: the film keeps the name {movie} by hand, because '
                    'Kodi does not read the name of the database title '
                    f"'{title}' whole\n",
                    run.printed,
                )

        with t.subTest('a title that Kodi reads whole'):
            run = film_run(
                t.base / 'whole',
                'movies/tale.three-d.2001',
                ['movies/tale.three-d.2001/tale.three-d.2001.mkv'],
                {},
                films=[film_document({'title': '3D Tale', 'year': 2001})],
                pins=('tale.three-d.2001',),
            )

            t.assertEqual(run.codes, [0, 0, 0, 0], run.printed)
            t.assertEqual(run.tables['rule'][-1]['movie'], '3d.tale.2001')
            t.assertNotIn('by hand', run.printed)

        with t.subTest('a title with a backslash'):
            run = film_run(
                t.base / 'backslash',
                'movies/tale.2001',
                ['movies/tale.2001/tale.2001.mkv'],
                {},
                films=[film_document({'title': 'Tale \\ 3D', 'year': 2001})],
                pins=('tale.2001',),
            )

            t.assertEqual(run.codes, [0, 0, 0, 0], run.printed)
            t.assertIn(
                'note: the film keeps the name tale.2001 by hand, because '
                'Kodi does not read the name of the database title '
                "'Tale \\\\ 3D' whole\n",
                run.printed,
            )

    def test_question_of_a_title_with_a_backslash(t) -> None:
        folder = 'movies/Film Q (2003)'
        for label, films, question in (
            (
                '1 film of another year',
                [film_document({'title': 'Film \\ Q', 'year': 1990})],
                (
                    f'question: the cache holds no film of 2003 for {folder}, '
                    "but the film 'Film \\\\ Q' of 1990: look up the film of "
                    "2003 and hand over the answer with 'lookup take', or "
                    'when the folder holds the cached film, rename the folder '
                    'by hand to film.q.1990'
                ),
            ),
            (
                '2 films of other years',
                [
                    film_document({'title': 'Film \\ Q', 'year': 1990}),
                    film_document({'title': 'Film Q', 'year': 2005}, 1002),
                ],
                (
                    f'question: the cache holds no film of 2003 for {folder}, '
                    "but 'Film \\\\ Q' of 1990 and 'Film Q' of 2005: look up "
                    'the film of 2003 and hand over the answer with '
                    "'lookup take', or correct the year of the folder name"
                ),
            ),
            (
                'a title that gives no folder name',
                [
                    film_document(
                        {
                            'title': 'Ψ \\ Ω',
                            'original_title': 'Film Q',
                            'year': 2003,
                        }
                    )
                ],
                (
                    "question: the title 'Ψ \\\\ Ω' of the film of "
                    f'{folder} gives no folder name, as it holds no Latin '
                    'letter and no digit: write the rule of the film by hand'
                ),
            ),
        ):
            with t.subTest(label):
                run = film_run(
                    t.base / label,
                    folder,
                    [f'{folder}/Film.Q.2003.mkv'],
                    {},
                    films=films,
                )

                t.assertEqual(run.codes, [0], run.printed)
                t.assertEqual(run.printed.splitlines(), [question])

    def test_nomedia(t) -> None:
        names = [
            f'{OLD}/{VIDEO}.mkv',
            f'{OLD}/.nomedia',
            f'{OLD}/extras/.nomedia',
        ]

        run = film_run(t.base / 'nomedia', OLD, names, {})

        t.assertEqual(run.codes, [0, 0, 0], run.printed)
        t.assertNotIn('ruling', run.tables)
        for path in names[1:]:
            t.assertIn(['remove', path, f'_removed/{path}', ''], run.rows)
        t.assertIn(['rmdir', OLD, '', ''], run.rows)

    def test_readme(t) -> None:
        for label, folder, action in (
            ('in a folder that keeps its name', NEW, 'keep'),
            ('in a folder of an old name', OLD, 'move'),
        ):
            with t.subTest(label):
                readme = f'{folder}/README.md'
                below = f'{folder}/notes/README.md'
                names = [f'{folder}/{VIDEO}.mkv', readme, below]

                run = film_run(t.base / action, folder, names, {})

                t.assertEqual(run.codes, [0, 0, 0], run.printed)
                t.assertIn([action, readme, f'{NEW}/README.md', ''], run.rows)
                t.assertIn(
                    ['remove', below, f'_removed/{below}', 'film-file.1'],
                    run.rows,
                )
                t.assertEqual(len(run.tables['ruling']), 1)

    def test_label(t) -> None:
        release = 'Film.X.2001.3D.HSBS.1080p-GRP'
        stem = f'{NEW}/film.x.2001.3d.hsbs'
        for label, folder, names, facts, targets in (
            (
                'a 3D film keeps its label',
                OLD,
                [
                    f'{release}-poster.jpg',
                    f'{release}.en.srt',
                    f'{release}.mkv',
                ],
                {'title': 'Film X', 'year': 2001},
                [f'{stem}-poster.jpg', f'{stem}.en.srt', f'{stem}.mkv'],
            ),
            (
                'a held 3D film keeps its name',
                NEW,
                ['film.x.2001.3d.hsbs.mkv'],
                {'title': 'Film X', 'year': 2001},
                [f'{stem}.mkv'],
            ),
            (
                'a 3D film of a year that Kodi reads as a word',
                'movies/Film One (1895)',
                ['Film.One.1895.3D.HSBS.mkv'],
                {'title': 'Film One', 'year': 1895},
                ['movies/film.one.1895/film.one.1895.3d.hsbs.mkv'],
            ),
            (
                'a film with a 3D part in its title takes no label',
                'movies/3D Tab Story (2001)',
                ['3D.Tab.Story.2001.1080p-GRP.mkv'],
                {'title': '3D Tab Story', 'year': 2001},
                ['movies/3d.tab.story.2001/3d.tab.story.2001.mkv'],
            ),
        ):
            with t.subTest(label):
                paths = [f'{folder}/{name}' for name in names]

                run = film_run(
                    t.base / label.replace(' ', '-'),
                    folder,
                    paths,
                    {},
                    films=[film_document(facts)],
                    pins=(folder.partition('/')[2],),
                )

                t.assertEqual(run.codes, [0, 0, 0, 0], run.printed)
                t.assertEqual(
                    [row[2] for row in run.rows if row[1] in paths], targets
                )

        with t.subTest('a 3D film without a layout'):
            path = f'{OLD}/Film.X.2001.3D.1080p-GRP.mkv'

            run = film_run(t.base / 'form', OLD, [path], {})

            t.assertEqual(run.codes, [0], run.printed)
            t.assertIn(
                f'question: {path} holds the word 3D, and tidy reads no '
                'layout from it: ',
                run.printed,
            )

        for label, name, facts, fault in (
            (
                'a 3D film without a year',
                'film.x',
                {'title': 'Film X'},
                'the cache holds no year of the film; look up the film with ',
            ),
            (
                'a 3D film with a 3D part in its title',
                '3d.tab.2001',
                {'title': '3D Tab', 'year': 2001},
                (
                    'check refuses its label 3d.hsbs: the name 3d.tab.2001 '
                    'holds a 3D part; '
                ),
            ),
        ):
            with t.subTest(label):
                path = f'movies/{name}/{name}.3d.hsbs.mkv'

                run = film_run(
                    t.base / label.replace(' ', '-'),
                    f'movies/{name}',
                    [path],
                    {},
                    films=[film_document(facts)],
                    pins=(name,),
                )

                t.assertEqual(run.codes, [0, 0], run.printed)
                t.assertIn(
                    f'question: {path} is a 3D copy, and {fault}', run.printed
                )


def film_run(
    base: Path,
    folder: str,
    paths: list[str],
    texts: dict[str, str],
    cached: bool = True,
    others: tuple[str, ...] = (),
    films: list[dict[str, Any]] | None = None,
    pins: tuple[str, ...] = (),
) -> 'FilmRun':
    """Write under `base` the save file of the files `paths` and `others`
    and of the folders above them, when `cached` the cache entries
    `films` or else the entry of `film_document`, the text of each file
    of `texts`, and a stream row per `.mkv` file of `paths`. Pin each
    folder name of `pins` to the film 1001, run tidy on `folder`, then
    plan and check when tidy writes a catalog, and return the run."""
    base.mkdir()
    files = [*paths, *others]
    folders = sorted(
        {
            str(above)
            for path in files
            for above in Path(path).parents
                if str(above) != '.'
        }
    )  # fmt: skip
    entries = [
        *(('d', path) for path in folders),
        *(('f', path) for path in files),
    ]
    write_save_file(base / 'lib.json', base / 'drive', entries)
    if cached:
        for document in films or [film_document()]:
            store(base / 'cache', document)
    (base / 'texts').mkdir()
    for path, text in texts.items():
        (base / 'texts' / path).parent.mkdir(parents=True, exist_ok=True)
        (base / 'texts' / path).write_text(text)
    streams = [
        f'{path}\t1\tMatroska\t60\t\tAVC\t\t1280\t720\t8\t\t\ten:AAC:2:\t\t'
        for path in paths
            if path.endswith('.mkv')
    ]  # fmt: skip
    (base / 'streams.tsv').write_text(
        '\n'.join([STREAM_HEADER, *streams]) + '\n'
    )
    (base / 'streams.tsv').chmod(0o600)
    list_copies(base / 'lib.json', base / 'texts')
    (base / 'damage.tsv').write_text('')
    (base / 'crc32.tsv').write_text('path\tsize\texpected\tactual\tresult\n')
    (base / 'crc32.tsv').chmod(0o600)
    tidy, plan = base / 'tidy', base / 'plan'
    pin = ['lookup', 'pin', '--kind', 'film', '--id', '1001',
           '--cache', f'{base}/cache', '--name']  # fmt: skip
    with redirect_stdout(StringIO()) as printed:
        codes = [main([*pin, name]) for name in pins]
        codes += [
            main(
                ['tidy', folder, '--batch', f'{base}/lib.json',
                 '--cache', f'{base}/cache', '--out', str(tidy)]
            )
        ]  # fmt: skip
        if (tidy / 'catalog.toml').exists():
            codes += plan_codes(base)
    return FilmRun(codes, printed.getvalue(), tidy, plan)


def plan_codes(base: Path) -> list[int]:
    """Run plan and check on the catalog of the `film_run` in `base`, and
    return the 2 exit codes."""
    tidy, plan = base / 'tidy', base / 'plan'
    return [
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


class FilmRun(NamedTuple):
    """The exit codes and the printed text of a run of tidy, plan and
    check, and the folders that tidy and plan write."""

    codes: list[int]
    printed: str
    tidy: Path
    plan: Path

    @property
    def rows(self) -> list[list[str]]:
        """The rows of plan.tsv, or none when plan writes no plan."""
        table = self.plan / 'plan.tsv'
        lines = table.read_text().splitlines() if table.exists() else []
        return [line.split('\t') for line in lines]

    @property
    def tables(self) -> dict[str, Any]:
        """The tables of the catalog, or none when tidy writes none."""
        catalog = self.tidy / 'catalog.toml'
        return tomllib.loads(catalog.read_text()) if catalog.exists() else {}

    @property
    def listed(self) -> list[str]:
        """The path of each file of the listing of tidy."""
        listing = self.tidy / 'listing.tsv'
        lines = listing.read_text().splitlines() if listing.exists() else []
        return [
            line.split('\t')[2]
            for line in lines
                if line.startswith('f\t')
        ]  # fmt: skip

    @property
    def rulings(self) -> list[tuple[str, str]]:
        """The old path and the ruling of each row with a ruling."""
        return sorted((row[1], row[3]) for row in self.rows if row[3])

    @property
    def kept(self) -> list[str]:
        """The path of each row that keeps a file."""
        return sorted(row[1] for row in self.rows if row[0] == 'keep')

    @property
    def faults(self) -> list[str]:
        """The faults of a run that writes a catalog: a listed file without
        a record or without a row, open rulings of the plan that differ
        from the ruling tables, a `keep` rule with a ruling, a `remove`
        rule without a ruling other than the rule of the old `INFO.yaml`,
        and a `keep` row in a folder that a move leaves and no row fills."""
        recorded = {
            line.split('\t')[1].removeprefix('path=')
            for line in self.printed.splitlines()
                if line.startswith('file\t')
        }  # fmt: skip
        rowed = {row[1] for row in self.rows if row[0] != 'rmdir'}
        opened = sorted({ruling for _, ruling in self.rulings})
        tables = self.tables.get('ruling', [])
        tabled = sorted(ruling['id'] for ruling in tables)
        filled = {
            row[2].rpartition('/')[0]
            for row in self.rows
                if row[0] in ('move', 'create')
        }  # fmt: skip
        left = {
            row[1].rpartition('/')[0]
            for row in self.rows
                if row[0] == 'move'
                and row[1].rpartition('/')[0] != row[2].rpartition('/')[0]
        }  # fmt: skip
        return [
            *(f'no record: {path}' for path in self.listed
                if path not in recorded),
            *(f'no row: {path}' for path in self.listed
                if path not in rowed),
            *([f'rulings: {opened} != {tabled}'] if opened != tabled else []),
            *(f'keep rule with a ruling: {rule["match"]}'
                for rule in self.tables['rule']
                    if rule.get('action') == 'keep' and 'ruling' in rule),
            *(f'remove rule without a ruling: {rule["match"]}'
                for rule in self.tables['rule']
                    if rule.get('action') == 'remove'
                    and 'ruling' not in rule
                    and not rule['match'].endswith('/INFO\\.yaml\\Z')),
            *(f'left behind: {row[1]}' for row in self.rows
                if row[0] == 'keep'
                and row[1].rpartition('/')[0] in left
                and row[1].rpartition('/')[0] not in filled),
        ]  # fmt: skip


class PlanCommandTests(TestCase):
    """Integration tests for the plan command that video_library.cli._tidy
    prints: plan and check run it with a texts folder in place of
    `<texts>`."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def test__plan_command(t) -> None:
        for label, folder, video, resolution, document in (
            (
                'a show folder',
                'shows/x',
                'Show.X.S01E01.720p-GRP.mkv',
                '720p',
                show_document(),
            ),
            ('a film folder', OLD, f'{VIDEO}.mkv', '1080p', film_document()),
        ):
            with t.subTest(label):
                info = info_of(
                    entry(video, resolution),
                    crc32=f"crc32:\n  {video}: 'AAAAAAA1'\n"
                    'crc32_verified: 2001-01-01\n',
                )
                # The tool reads its date between the 2 reads of this test.
                before = date.today().isoformat()

                codes, printed, _, text = info_run(
                    t.base / label,
                    [f'{folder}/INFO.yaml', f'{folder}/{video}'],
                    info,
                    document,
                )
                after = date.today().isoformat()

                new = InfoText(text, 'INFO.yaml')
                old = InfoText(info, f'{folder}/INFO.yaml')
                day = printed.partition(' --verified-on=')[2].partition(' ')[0]
                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertIn(day, (before, after))
                t.assertEqual(carried(new), carried(old))


def carried(info: InfoText) -> tuple[list[str], list[str], str]:
    """Return the lines of each entry of `info` without its key line, each
    CRC32 value, and the date of the CRC32 test."""
    return (
        [lines.partition('\n')[2] for lines in info.entries.values()],
        list(info.crc32.values()),
        info.verified_on,
    )


class TidyInfoTests(TestCase):
    """Integration tests for the old INFO.yaml of a folder that
    video_library.tidy plans, with video_library.cli.main: plan and check
    read the files of tidy."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def test_kept(t) -> None:
        for label, files, document in (
            (
                'a video with its subtitle and its nfo file',
                [
                    f'{SHOW}/INFO.yaml',
                    f'{SHOW}/s01/Show.X.S01E02.Second.mkv',
                    f'{SHOW}/s01/Show.X.S01E02.Second.en.srt',
                    f'{SHOW}/s01/Show.X.S01E02.Second.nfo',
                ],
                seasons_document(),
            ),
            (
                '2 season folders',
                [
                    f'{SHOW}/INFO.yaml',
                    f'{SHOW}/S01/show.x.s01e02.second.mkv',
                    f'{SHOW}/S02/show.x.s02e01.last.mkv',
                ],
                seasons_document(),
            ),
            (
                'a film folder',
                [
                    'movies/Film.X.2001/INFO.yaml',
                    'movies/Film.X.2001/film.x.2001.mkv',
                ],
                film_document(),
            ),
            (
                'a film video with its subtitle and its nfo file',
                [
                    f'{NEW}/INFO.yaml',
                    f'{NEW}/Film.X.2001.mkv',
                    f'{NEW}/Film.X.2001.en.srt',
                    f'{NEW}/Film.X.2001.nfo',
                ],
                film_document(),
            ),
        ):
            with t.subTest(label):
                base = t.base / label.replace(' ', '-')
                info = old_info(
                    *(path for path in files if path.endswith('.mkv'))
                )

                codes, printed, rows, new = info_run(
                    base, files, info, document
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(info_rows(rows), [['keep', files[0], files[0]]])
                t.assertEqual(new, '')

    def test_moved(t) -> None:
        for label, files, document, question in (
            (
                'a film subtitle that moves',
                [
                    f'{NEW}/INFO.yaml',
                    f'{NEW}/Film.X.2001.mkv',
                    f'{NEW}/Subs/2_English.srt',
                ],
                film_document(),
                (
                    f'question: the name of {NEW}/Film.X.2001.mkv differs '
                    'from the target name film.x.2001.mkv only in letter '
                    f'case, and the plan removes {NEW}/INFO.yaml without a '
                    'new one'
                ),
            ),
            (
                'a video that moves',
                [
                    f'{SHOW}/INFO.yaml',
                    f'{SHOW}/Show.X.S01E01-GRP.mkv',
                    f'{SHOW}/S01/show.x.s01e02.second.mkv',
                ],
                seasons_document(),
                f'{SPLIT}{SHOW}/S01 (target name s01){RENAME}',
            ),
        ):
            with t.subTest(label):
                base = t.base / label.replace(' ', '-')
                info = old_info(
                    *(path for path in files if path.endswith('.mkv'))
                )

                codes, printed, rows, _ = info_run(base, files, info, document)

                t.assertEqual(codes, [0], printed)
                t.assertEqual(
                    [line[: len(question)] for line in printed.splitlines()],
                    [question],
                )
                t.assertEqual(rows, [])

    def test_remedy(t) -> None:
        film = [
            f'{NEW}/INFO.yaml',
            f'{NEW}/Film.X.2001.mkv',
            f'{NEW}/Subs/2_English.srt',
        ]
        film_renamed = [film[0], f'{NEW}/film.x.2001.mkv', film[2]]
        show = [
            f'{SHOW}/INFO.yaml',
            f'{SHOW}/s01/Show.X.S01E01.Pilot.One.mkv',
            f'{SHOW}/x.txt',
        ]
        show_renamed = [
            show[0],
            f'{SHOW}/s01/show.x.s01e01.pilot.one.mkv',
            show[2],
        ]
        for label, files, renamed, infos, document, question in (
            (
                'an entry under the file name',
                film,
                film_renamed,
                (old_info(film[1]), old_info(film_renamed[1])),
                film_document(),
                (
                    f'question: the name of {NEW}/Film.X.2001.mkv differs '
                    'from the target name film.x.2001.mkv only in letter '
                    f'case, and the plan removes {NEW}/INFO.yaml without a '
                    'new one: rename it to film.x.2001.mkv and each other '
                    'file of the stem Film.X.2001 to the stem film.x.2001, '
                    'rename the key Film.X.2001.mkv to film.x.2001.mkv in '
                    f'{NEW}/INFO.yaml and in its text copy, under crc32 and '
                    'also under files when files holds that key, then run '
                    "'inspect scan' and 'tidy' again"
                ),
            ),
            (
                'an entry under a range key',
                show,
                show_renamed,
                (range_info(show[1]), range_info(show_renamed[1])),
                seasons_document(),
                (
                    f'question: the name of {show[1]} differs from the '
                    'target name show.x.s01e01.pilot.one.mkv only in letter '
                    f'case, and the plan removes {SHOW}/INFO.yaml without a '
                    'new one: rename it to show.x.s01e01.pilot.one.mkv and '
                    'each other file of the stem Show.X.S01E01.Pilot.One to '
                    'the stem show.x.s01e01.pilot.one, rename the key '
                    'Show.X.S01E01.Pilot.One.mkv to '
                    f'show.x.s01e01.pilot.one.mkv in {SHOW}/INFO.yaml and in '
                    'its text copy, under crc32 and also under files when '
                    "files holds that key, then run 'inspect scan' and "
                    "'tidy' again"
                ),
            ),
        ):
            with t.subTest(label):
                base = t.base / label.replace(' ', '-')
                base.mkdir()

                # Two cycles, because the remedy changes the folder: tidy
                # asks the question, and the plan after the remedy passes.
                codes, printed, _, _ = info_run(
                    base / 'asked', files, infos[0], document
                )

                t.assertEqual(codes, [0], printed)
                t.assertEqual(printed.splitlines(), [question])

                after = info_run(base / 'renamed', renamed, infos[1], document)

                t.assertEqual(after[0], [0, 0, 0], after[1])
                t.assertEqual(values(after[3]), values(infos[0]))

    def test_kept_entries(t) -> None:
        files = [
            f'{SHOW}/INFO.yaml',
            f'{SHOW}/Show.X.S01E01-GRP.mkv',
            f'{SHOW}/s01/show.x.s01e02.second.mkv',
            f'{SHOW}/s02/Show.X.S02E01.Last.mkv',
        ]
        note = (
            'note: if plan stops on kept videos without kept entries, '
            'remove the # before kept_entries = '
            '["Show.X.S02E01.Last.mkv"] in the rule of '
            f'{SHOW}/INFO.yaml in catalog.toml, then run plan again; '
            'where the old entry has an episode code or a range key over '
            'kept videos only, put that key in place of the file name; for a '
            'range key that also covers a placed video, the stop of plan '
            'names the step'
        )
        stop = (
            f'plan stopped: kept videos without kept entries: {files[3]}; '
            'kept_entries leaves out an entry of each; give '
            f'"{SHOW}/INFO.yaml" the rule below, above each rule that '
            'fits it\n[[rule]]\n'
            'match = "^shows/show\\\\.x/INFO\\\\.yaml\\\\Z"\n'
            'action = "remove"\nkept_entries = ["{}"]\n'
        )
        crc32 = ''.join(
            f"  {path.rpartition('/')[2]}: '0000000{count}'\n"
            for count, path in enumerate(files[1:], 1)
        )
        ranged = info_of(
            entry('Show.X.S01E01-GRP.mkv', '480p'),
            entry('show.x.s01e02.second.mkv', '576p'),
            entry('s02e01-s02e02', '720p'),
            crc32=f'crc32:\n{crc32}crc32_verified: 2001-01-01\n',
        )
        for label, info, key, edit in (
            (
                'an entry under the file name',
                old_info(*files[1:]),
                'Show.X.S02E01.Last.mkv',
                uncommented,
            ),
            (
                'an entry under a range key',
                ranged,
                's02e01-s02e02',
                kept_entry('s02e01-s02e02'),
            ),
        ):
            with t.subTest(label):
                base = t.base / label.replace(' ', '-')
                base.mkdir()

                # Two cycles, because the hand step changes the catalog:
                # plan stops without it and passes with it.
                codes, printed, _, _ = info_run(
                    base / 'asked', files, info, seasons_document()
                )

                t.assertEqual(codes, [0, 1, 1], printed)
                t.assertIn(note, printed.splitlines())
                t.assertIn(stop.format(key), printed)

                after = info_run(
                    base / 'kept',
                    files,
                    info,
                    seasons_document(),
                    edit,
                )

                t.assertEqual(after[0], [0, 0, 0], after[1])
                t.assertEqual(values(after[3]), values(info))

        with t.subTest('a range key that also covers a placed video'):
            covered = [
                f'{SHOW}/INFO.yaml',
                f'{SHOW}/Show.X.S01E01-GRP.mkv',
                f'{SHOW}/s01/Show.X.S01E02.Second.mkv',
            ]
            info = range_info(*covered[1:])
            named = note.replace(
                '["Show.X.S02E01.Last.mkv"]', '["Show.X.S01E02.Second.mkv"]'
            )
            cover = 'plan stopped: kept entries cover new files: '

            # Two cycles, because the hand step changes the catalog: plan
            # also stops with it, as the range key covers a placed video.
            codes, printed, _, _ = info_run(
                t.base / 'covered', covered, info, seasons_document()
            )

            t.assertEqual(codes, [0, 1, 1], printed)
            t.assertIn(named, printed.splitlines())
            t.assertIn(
                'plan stopped: kept videos without kept entries: '
                f'{covered[2]}; kept_entries leaves out an entry of each; '
                f'in the rule of "{SHOW}/INFO.yaml", leave out '
                '"s01e01-s01e02", which also covers a video that the plan '
                'places, and give each kept video of such a key a rule that '
                'places it at its own path or under another name',
                printed.splitlines(),
            )

            after = info_run(
                t.base / 'covered-kept',
                covered,
                info,
                seasons_document(),
                kept_entry('s01e01-s01e02'),
            )

            t.assertEqual(after[0], [0, 1, 1], after[1])
            t.assertIn(
                cover, [line[: len(cover)] for line in after[1].splitlines()]
            )

        with t.subTest('a held 3D copy in a folder that gets a new name'):
            old = 'shows/Show X'
            held = f'{old}/Show.X.S01E01.3D.HSBS-GRP.mkv'
            moved = [f'{old}/INFO.yaml', held, f'{old}/Show.X.S01E02-GRP.mkv']
            info = old_info(*moved[1:])
            document = proof_document()
            document['facts']['seasons'][1]['episodes'][0].pop('title')

            # Two cycles, because the hand step changes the catalog: plan
            # stops without it and passes with it.
            codes, printed, _, _ = info_run(
                t.base / 'renamed', moved, info, document
            )

            t.assertEqual(codes, [0, 1, 1], printed)
            t.assertNotIn('kept_entries = ', printed.partition('plan st')[0])
            t.assertIn('write action = "keep" in place of', printed)

            after = info_run(
                t.base / 'renamed-kept', moved, info, document, info_kept
            )

            t.assertEqual(after[0], [0, 0, 0], after[1])
            t.assertIn(['keep', held, held], [row[:3] for row in after[2]])

        with t.subTest('no entry of the kept video'):
            info = old_info(*files[1:3])

            codes, printed, _, new = info_run(
                t.base / 'no-entry', files, info, seasons_document()
            )

            t.assertEqual(codes, [0, 0, 0], printed)
            t.assertIn(note, printed.splitlines())
            t.assertEqual(values(new), values(info))


def old_info(*videos: str) -> str:
    """Return the text of an old INFO.yaml with 1 entry per video of
    `videos` under its file name, each with its own resolution, and the
    CRC32 value of each."""
    names = [video.rpartition('/')[2] for video in videos]
    sizes = ['480p', '576p', '720p', '1080p']
    values = ''.join(
        f"  {name}: '0000000{count}'\n" for count, name in enumerate(names, 1)
    )
    return info_of(
        *(entry(name, sizes[count % 4]) for count, name in enumerate(names)),
        crc32=f'crc32:\n{values}crc32_verified: 2001-01-01\n',
    )


def range_info(*videos: str) -> str:
    """Return the text of an old INFO.yaml with 1 entry under the range
    key s01e01-s01e02, and the CRC32 value of each video of `videos`
    under its file name."""
    crc32 = ''.join(
        f"  {video.rpartition('/')[2]}: '0000000{count}'\n"
        for count, video in enumerate(videos, 1)
    )
    return info_of(
        entry('s01e01-s01e02', '1080p'),
        crc32=f'crc32:\n{crc32}crc32_verified: 2001-01-01\n',
    )


def info_run(
    base: Path,
    files: list[str],
    info: str,
    document: dict[str, Any],
    edit: Callable[[str], str] | None = None,
    flags: tuple[str, ...] = (),
) -> tuple[list[int], str, list[list[str]], str]:
    """Write under `base` the save file of the files `files` and of the
    folders above them, the cache entry `document`, and in a texts folder
    the text `info` of the old INFO.yaml `files[0]` and a text of each
    `.nfo` file. Run tidy with `flags` on the folder of `files[0]`. When it
    writes a catalog, apply `edit` to the catalog, run the plan command that
    tidy prints with the texts folder in place of `<texts>`, then check.
    Return the exit codes, the printed text, the rows of plan.tsv, and the
    text of the new INFO.yaml of the plan or ''."""
    base.mkdir()
    folders = sorted(
        {
            str(above)
            for path in files
            for above in Path(path).parents
                if str(above) != '.'
        }
    )  # fmt: skip
    entries = [
        *(('d', path) for path in folders),
        *(('f', path) for path in files),
    ]
    write_save_file(base / 'lib.json', base / 'drive', entries)
    store(base / 'cache', document)
    folder = files[0].rpartition('/')[0]
    nfo = (
        '<movie></movie>\n'
        if folder.startswith('movies/')
        else '<episodedetails></episodedetails>\n'
    )
    shows = [path for path in files if path.endswith('/tvshow.nfo')]
    copies = {
        files[0]: info,
        **{path: nfo for path in files if path.endswith('.nfo')},
        **dict.fromkeys(shows, '<tvshow></tvshow>\n'),
    }
    for path, text in copies.items():
        (base / 'texts' / path).parent.mkdir(parents=True, exist_ok=True)
        (base / 'texts' / path).write_text(text)
    list_copies(base / 'lib.json', base / 'texts')
    tidy = base / 'tidy'
    with redirect_stdout(StringIO()) as printed:
        codes = [
            main(
                ['tidy', folder, '--batch', f'{base}/lib.json',
                 '--cache', f'{base}/cache', '--out', str(tidy), *flags]
            )
        ]  # fmt: skip
        catalog = tidy / 'catalog.toml'
        if catalog.exists():
            if edit:
                catalog.write_text(edit(catalog.read_text()))
            line = next(
                line
                for line in printed.getvalue().splitlines()
                    if line.startswith('video-library plan ')
            )  # fmt: skip
            words = [
                word.replace('<texts>', str(base / 'texts'))
                for word in shlex.split(line)
            ]
            codes += [
                main(words[1:]),
                main(
                    ['check', '--listing', f'{tidy}/listing.tsv',
                     '--plan', f'{tidy}/plan/plan.tsv',
                     '--catalog', str(catalog)]
                ),
            ]  # fmt: skip
    table = tidy / 'plan/plan.tsv'
    lines = table.read_text().splitlines() if table.exists() else []
    rows = [line.split('\t') for line in lines]
    new = next(
        (
            row[2]
            for row in rows
                if row[0] == 'create'
                and row[2].endswith('/INFO.yaml')
        ),
        '',
    )  # fmt: skip
    preview = tidy / 'plan/preview' / new
    return codes, printed.getvalue(), rows, preview.read_text() if new else ''


def kept_entry(key: str) -> Callable[[str], str]:
    """Return the edit of a catalog that the note of tidy names: the key
    `key` in `kept_entries` of the `remove` rule of the old INFO.yaml."""
    rule = 'INFO\\\\.yaml\\\\Z"\naction = "remove"\n'
    return lambda text: text.replace(rule, f'{rule}kept_entries = ["{key}"]\n')


# The rule of the old INFO.yaml in a catalog of tidy, up to its action.
INFO_ACTION = 'INFO\\\\.yaml\\\\Z"\naction = '


def ruled(case: str, keys: list[str]) -> Callable[[str], str]:
    """Return the edit of a catalog that rules each video of a ruling of
    `case`: the show keys and its text of `keys` in place of `keep`, and
    `remove` for the old INFO.yaml."""
    show = 'show = "show.x"\nregular_seasons = 1\ntmdb = 1001\n'

    def edit(text: str) -> str:
        for number, own in enumerate(keys, 1):
            ruling = f'ruling = "{case}.{number}"\n'
            text = text.replace(
                f'action = "keep"\n{ruling}', f'{show}{own}{ruling}'
            )
        return text.replace(f'{INFO_ACTION}"keep"', f'{INFO_ACTION}"remove"')

    return edit


def info_kept(text: str) -> str:
    """Return the catalog `text` after the hand step of the note of tidy
    for a folder that gets a new name: `keep` for the old INFO.yaml."""
    return text.replace(f'{INFO_ACTION}"remove"', f'{INFO_ACTION}"keep"')


def uncommented(text: str) -> str:
    """Return the catalog `text` after the hand step of the note of tidy:
    without the # before its kept_entries line."""
    return text.replace('\n# kept_entries = ', '\nkept_entries = ')


def values(text: str) -> tuple[list[str], list[str], str]:
    """Return the sorted lines of the entries of the INFO.yaml text
    `text` without their keys, its sorted CRC32 values, and its CRC32
    date."""
    lines, crc32, date = carried(InfoText(text, 'INFO.yaml'))
    return sorted(lines), sorted(crc32), date


def info_rows(rows: list[list[str]]) -> list[list[str]]:
    """Return the action, the old path and the new path of each row of
    `rows` whose old or new path is an INFO.yaml."""
    return [
        row[:3]
        for row in rows
            if row[1].endswith('/INFO.yaml')
            or row[2].endswith('/INFO.yaml')
    ]  # fmt: skip


class HeldTitlesPlanTests(TestCase):
    """Integration tests for the choice of the episode titles of a show in
    video_library.tidy.Tidy with video_library.cli.main: plan and check read
    the files of tidy."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def test_choice(t) -> None:
        files = [
            f'{SHOW}/INFO.yaml',
            f'{SHOW}/show.x.s01e01.a.tale.mkv',
            f'{SHOW}/show.x.s01e02.mkv',
        ]
        for choice, old, name, line in (
            ('held', '', 'show.x.s01e01.a.tale.mkv', True),
            ('database', HELD_LINE, 'show.x.s01e01.pilot.one.mkv', False),
        ):
            with t.subTest(choice):
                codes, printed, rows, new = info_run(
                    t.base / choice,
                    files,
                    f'{old}{old_info(*files[1:])}',
                    proof_document(),
                    flags=('--titles', choice),
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(
                    new_names(rows), [name, 'show.x.s01e02.second.mkv']
                )
                t.assertEqual(InfoText(new, 'INFO.yaml').held_titles, line)

    def test_held_title(t) -> None:
        document = proof_document()
        document['facts']['seasons'][1]['episodes'].append(
            {'number': 3, 'title': 'Episode 3'}
        )
        for label, name, title, cases in (
            ('words', 'show.x.s01e01.a.tale', 'a.tale', []),
            ('a placeholder', 'show.x.s01e03.episode.5', 'episode.5', []),
            ('2 episodes', 'show.x.s01e01e02.pair.1', 'pair.1', []),
            ('no words', 'show.x.s01e01', 'Pilot One', []),
            ('no words, no title', 'show.x.s01e03', '', []),
            ('out of form', 'Show X - S01E01 - A Tale (2)', 'Pilot One', []),
            ('no Latin letter', 'show.x.s01e01.あ', 'Pilot One', []),
            ('a part of an episode', 'show.x.s01e01.2', 'Pilot One', []),
            ('a part with words', 'show.x.s01e01.1.tale', 'Pilot One', []),
            ('a part in brackets', 'show.x.s01e01.(1)', 'Pilot One', []),
            ('a part after a sign', 'show.x.s01e01._2', 'Pilot One', []),
            ('a part after 2 dots', 'show.x.s01e01..9.lives', 'Pilot One', []),
            ('a fraction', 'show.x.s01e01.\u00bd', 'Pilot One', []),
            ('a second code', 'x.s01e01.tale.s01e02', 'Pilot One', []),
            (
                'a code that the cache lacks',
                'show.x.s01e09.far.tale', 'far.tale', ['missing-code.1'],
            ),
        ):  # fmt: skip
            with t.subTest(label):
                base = t.base / label.replace(' ', '-')
                files = [f'{SHOW}/{name}.mkv']

                codes, printed, _, _ = info_run(
                    base, files, '', document, flags=('--titles', 'held')
                )

                catalog = tomllib.loads(
                    (base / 'tidy/catalog.toml').read_text()
                )
                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(catalog['rule'][0]['title'], title)
                t.assertEqual(
                    [ruling['id'] for ruling in catalog.get('ruling', [])],
                    cases,
                )

    def test_title_notes(t) -> None:
        info = f'{SHOW}/INFO.yaml'
        moved = [info, f'{SHOW}/show.x.s01e01.a.tale.mkv']
        kept = [info, f'{SHOW}/Show.X.s01e01.a.tale.mkv']
        same = [info, f'{SHOW}/show.x.s01e01.pilot.one.mkv']
        start = 'note: 1 held title differs from the database, and '
        keeps = f'{start}{SHOW} keeps its held titles'
        gives = (
            f'{start}the plan gives the database title: to keep the held '
            'titles of the show, run tidy again with --titles held'
        )
        record = (
            f'note: the plan writes no new {info}, so it does not record '
            'the choice --titles held: write the line held_titles: true '
            'into that file and its text copy by hand, then run '
            "'inspect scan' again"
        )
        for label, files, choice, notes in (
            ('the held titles', moved, 'held', [keeps]),
            ('the database titles', moved, 'database', [gives]),
            ('a kept INFO.yaml', kept, 'held', [keeps, record]),
            ('equal titles', same, 'held', []),
        ):
            with t.subTest(label):
                codes, printed, rows, _ = info_run(
                    t.base / label.replace(' ', '-'),
                    files,
                    old_info(*files[1:]),
                    proof_document(),
                    flags=('--titles', choice),
                )

                found = [
                    line
                    for line in printed.splitlines()
                        if 'held title' in line or 'record' in line
                ]  # fmt: skip
                created = [row for row in rows if row[2] == info]
                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(found, notes)
                t.assertEqual(
                    created[0][0], 'keep' if files is kept else 'create'
                )

    def test_lacking_code(t) -> None:
        start = (
            'note: 1 held title differs from the database or has a code that '
            'the cache lacks, and '
        )
        gives = (
            f'{start}the plan gives the database title, or for such a code '
            'the words of the old name before its first release word or '
            'its label: to keep the held titles of the show, run tidy '
            'again with --titles held'
        )
        option = (
            'place it by its code, with the title of its old name; the new '
            'name can lose words of the old name, such as those from the '
            'first release word on'
        )
        keeps = f'{start}{SHOW} keeps its held titles'
        unread = (
            'note: 1 video holds words that tidy cannot keep, and the new '
            'name lacks them: to give another title, set the key title of the '
            'rule of the video in catalog.toml, then run plan'
        )
        tale = 'show.x.s01e09.a.web.tale.mkv'
        for label, line, note, old, name in (
            ('the line', HELD_LINE, keeps, tale, tale),
            ('no line', '', gives, tale, 'show.x.s01e09.a.mkv'),
            (
                'no release word',
                HELD_LINE,
                unread,
                'show.x.s01e09.(2).mkv',
                'show.x.s01e09.mkv',
            ),
        ):
            with t.subTest(label):
                base = t.base / label.replace(' ', '-')
                files = [f'{SHOW}/INFO.yaml', f'{SHOW}/{old}']

                codes, printed, rows, _ = info_run(
                    base,
                    files,
                    f'{line}files:\n',
                    proof_document(),
                    flags=('--texts', str(base / 'texts')),
                )

                catalog = (base / 'tidy/catalog.toml').read_text()
                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertIn(note, printed.splitlines())
                t.assertEqual(new_names(rows), [name])
                t.assertIn(option, catalog)

    def test_unread_note(t) -> None:
        way = (
            'words that tidy cannot keep, and the new name lacks them: to '
            'give another title, set the key title of the rule of the video '
            'in catalog.toml, then run plan'
        )
        one, two = f'note: 1 video holds {way}', f'note: 2 videos hold {way}'
        spaced = 'Show X - S01E01 - A Tale'
        for label, names, choice, notes in (
            ('upper case', ['Show.X.S01E01.A.Tale'], 'held', [one]),
            ('spaces', [spaced], 'held', [one]),
            ('no Latin letter', ['show.x.s01e01.\u3042'], 'held', [one]),
            ('the form 1x01', ['Show X 1x01 \u3042'], 'held', [one]),
            ('a lost letter', ['show.x.s01e01.a.\u3042'], 'held', [one]),
            ('a part', ['show.x.s01e01.2'], 'held', [one]),
            ('a part in brackets', ['show.x.s01e01.(1)'], 'held', [one]),
            ('a part after a sign', ['show.x.s01e01._2'], 'held', [one]),
            ('a fraction', ['show.x.s01e01.\u00bd'], 'held', [one]),
            ('a second code', ['x.s01e01.tale.s01e02'], 'held', [one]),
            ('a symbol', ['show.x.s01e01.\u2603'], 'held', [one]),
            ('a digit', ['show.x.s01e01.\u0663'], 'held', [one]),
            ('a word, a digit', ['show.x.s01e01.a.\u0663'], 'held', [one]),
            ('web inside', ['Show.X.S01E01.The.Web.Tale'], 'held', [one]),
            ('web first', ['Show.X.S01E01.Web.Tale'], 'held', [one]),
            ('internal', ['Show.X.S01E01.Internal.Tale'], 'held', [one]),
            ('proper', ['Show.X.S01E01.Proper.Tale'], 'held', [one]),
            ('a lacking code', ['Show.X.S01E09.The.Web.Tale'], 'held', [one]),
            ('a kept word', ['Show.X.S01E09.Tale.1080p-GRP'], 'held', []),
            ('2 videos', [spaced, 'Show.X.S01E02.B.Tale'], 'held', [two]),
            ('the database', [spaced], 'database', []),
            ('a held title', ['show.x.s01e01.a.tale'], 'held', []),
            ('no words', ['show.x.s01e02'], 'held', []),
            ('tag words', ['Show.X.S01E01.1080p.WEB-GRP'], 'held', []),
            ('a CRC32', ['Show.X.S01E01.1080p-GRP [0A1B2C3D]'], 'held', []),
            ('a group first', ['[GRP] X - S01E01 [1080p]'], 'held', []),
            ('a group next', ['X - S01E01 [GRP] [1080p]'], 'held', []),
            ('a group and DVD', ['X - S01E01 [GRP] [DVD]'], 'held', []),
            ('a bracket title', ['Show X - S01E01 [Tale]'], 'held', [one]),
            ('a bracket inside', ['X - S01E01 A [Far] Tale'], 'held', [one]),
            ('a remux', ['X.S01E01.1080p.REMUX-GRP'], 'held', []),
            ('a version mark', ['X.S01E01v2.1080p-GRP'], 'held', [one]),
            ('equal words', ['Show.X.S01E01.Pilot.One'], 'held', []),
            ('a title word', ['Show X - S01E01 - One'], 'held', []),
            ('a label', ['Show.X.S01E01.Pilot.One.3D.HSBS'], 'held', []),
            (
                'a copy label',
                ['show.x.s01e01.copy1', 'show.x.s01e01.copy2'],
                'held',
                [],
            ),
        ):
            with t.subTest(label):
                codes, printed, _, _ = info_run(
                    t.base / label.replace(' ', '-'),
                    [f'{SHOW}/{name}.mkv' for name in names],
                    '',
                    proof_document(),
                    flags=('--titles', choice),
                )

                found = [
                    line
                    for line in printed.splitlines()
                        if 'tidy cannot keep' in line
                ]  # fmt: skip
                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(found, notes)

        with t.subTest('the line of the INFO.yaml'):
            _, printed, _, _ = info_run(
                t.base / 'line',
                [f'{SHOW}/INFO.yaml', f'{SHOW}/Show.X.S01E01.Web.Tale.mkv'],
                f'{HELD_LINE}files:\n',
                proof_document(),
                flags=('--texts', str(t.base / 'line/texts')),
            )

            t.assertIn(one, printed.splitlines())

        with t.subTest('the way out keeps the words'):
            _, _, rows, _ = info_run(
                t.base / 'way',
                [f'{SHOW}/{spaced}.mkv'],
                '',
                proof_document(),
                lambda text: text.replace('"Pilot One"', '"a tale"'),
                flags=('--titles', 'held'),
            )
            [name] = new_names(rows)

            _, printed, _, _ = info_run(
                t.base / 'again',
                [f'{SHOW}/{name}'],
                '',
                proof_document(),
                flags=('--titles', 'held'),
            )

            t.assertEqual(name, 'show.x.s01e01.a.tale.mkv')
            t.assertNotIn('tidy cannot keep', printed)

    def test_unlisted_note(t) -> None:
        video = f'{SHOW}/show.x.s01e01.a.tale.mkv'
        info = f'{SHOW}/INFO.yaml'
        texts = ('--texts', str(t.base / 'x/texts'))
        note = (
            f'note: the save file lists no {info}, so tidy read no choice of '
            'the titles: when the show has that file as a regular file of '
            "that exact name, run 'inspect scan' and 'tidy' again"
        )
        for label, files, flags, count in (
            ('no listed file', [video], texts, 1),
            ('a choice', [video], (*texts, '--titles', 'held'), 0),
            ('no reader', [video], (), 0),
            ('the way out', [info, video], texts, 0),
        ):
            with t.subTest(label):
                base = t.base / 'x'
                rmtree(base, ignore_errors=True)

                codes, printed, _, _ = info_run(
                    base, files, HELD_LINE, proof_document(), flags=flags
                )

                t.assertEqual(codes[0], 0, printed)
                t.assertEqual(printed.splitlines().count(note), count)

    def test_long_name_notes(t) -> None:
        way = (
            'to a shorter text, then run plan again, or run tidy again with '
            '--titles held to keep the held titles of the show'
        )
        for label, name, tail in (
            ('a held title', 'show.x.s01e01.a.tale.mkv', way),
            ('no held title', 'show.x.s01e01.mkv', 'then run plan again'),
            (
                'a long held title',
                f'x.s01e01.{"a" * 240}.mkv',
                'then run plan again',
            ),
        ):
            with t.subTest(label):
                _, printed, _, _ = info_run(
                    t.base / label.replace(' ', '-'),
                    [f'{SHOW}/{name}'],
                    '',
                    long_document(long_title(240)),
                )

                [note] = [
                    line
                    for line in printed.splitlines()
                        if line.startswith('note: a new name')
                ]  # fmt: skip
                t.assertTrue(note.endswith(tail), note)

    def test_question(t) -> None:
        files = [
            f'{SHOW}/INFO.yaml',
            f'{SHOW}/show.x.s01e01.a.tale.mkv',
            f'{SHOW}/show.x.s01e02.mkv',
        ]
        question = (
            'question: the choice of the titles can change the name of 1 of '
            'the videos, and tidy did not read the INFO.yaml of the show: '
            'give --texts, or --titles held, or --titles database\n'
        )

        codes, printed, _, _ = info_run(
            t.base / 'x', files, old_info(*files[1:]), proof_document()
        )

        written = [path.name for path in (t.base / 'x/tidy').iterdir()]
        t.assertEqual((codes, printed), ([0], question))
        t.assertEqual(written, ['listing.tsv'])

        with t.subTest('asks for a code that the cache lacks'):
            lacking = [files[0], f'{SHOW}/show.x.s01e09.a.tale.mkv']

            codes, printed, _, _ = info_run(
                t.base / 'z', lacking, HELD_LINE, proof_document()
            )

            written = [path.name for path in (t.base / 'z/tidy').iterdir()]
            t.assertEqual((codes, printed), ([0], question))
            t.assertEqual(written, ['listing.tsv'])

        with t.subTest('asks nothing for a video that keeps its name'):
            kept = [files[0], f'{SHOW}/show.x.s01e01.a.tale.3d.mkv']

            _, printed, _, _ = info_run(
                t.base / 'k', kept, HELD_LINE, proof_document()
            )

            t.assertNotRegex(printed, 'question:|held title')

        with t.subTest('asks nothing for a show without an INFO.yaml'):
            codes, printed, _, _ = info_run(
                t.base / 'y', files[1:], '', proof_document()
            )

            t.assertEqual(codes[0], 0, printed)
            t.assertNotIn('question:', printed)

    def test_held_label(t) -> None:
        first = 'show.x.s01e01'
        for label, names, found in (
            ('a label', [f'{first}.tale.3d.hsbs'], [('tale', '3d.hsbs')]),
            (
                'an old order',
                [f'{first}.tale.hsbs.3d'], [('tale', '3d.hsbs')],
            ),
            (
                '2 titles of 1 layout',
                [f'{first}.story.3d.hsbs', f'{first}.tale.3d.hsbs'],
                [('story', '3d.hsbs'), ('tale', '3d.hsbs')],
            ),
            (
                'a longer label',
                [f'{first}.pilot.one.copy1.3d.hsbs'],
                [('pilot.one', 'copy1.3d.hsbs')],
            ),
            ('no words', [f'{first}.3d.hsbs'], [('Pilot One', '3d.hsbs')]),
            ('no layout', [f'{first}.tale.3d'], [('tale.3d', None)]),
        ):  # fmt: skip
            with t.subTest(label):
                base = t.base / label.replace(' ', '-')

                codes, printed, rows, _ = info_run(
                    base,
                    [f'{SHOW}/{name}.mkv' for name in names],
                    '',
                    proof_document(),
                    flags=('--titles', 'held'),
                )

                catalog = tomllib.loads(
                    (base / 'tidy/catalog.toml').read_text()
                )
                rules = catalog['rule'][: len(names)]
                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(
                    [(rule['title'], rule.get('label')) for rule in rules],
                    found,
                )
                t.assertEqual(
                    new_names(rows),
                    [
                        '.'.join(filter(None, [first, slug(title), part]))
                        + '.mkv'
                        for title, part in found
                    ],
                )
                t.assertNotIn('ruling', catalog)

    def test_copy_rounds(t) -> None:
        by_hand = proof_document()
        by_hand['facts']['seasons'][1]['episodes'][0]['title'] = '5 Tales'
        held = ('--titles', 'held')
        pair = ['show.x.s01e01.hand.copy1.mkv', 'show.x.s01e01.hand.copy2.mkv']
        lone = ['show.x.s01e01.tale.copy1.mkv']
        other = proof_document()
        other['facts']['seasons'][1]['episodes'][0]['title'] = 'Other'
        bare = proof_document()
        bare['facts']['seasons'][1]['episodes'][0]['title'] = 'あ'
        tale = proof_document()
        tale['facts']['seasons'][1]['episodes'][0]['title'] = 'Tale'
        cut = ['show.x.s01e01.tale.extended.mkv', 'show.x.s01e01.tale.mkv']
        stories = [
            'show.x.s01e01.story.copy1.mkv', 'show.x.s01e01.tale.copy2.mkv',
        ]  # fmt: skip
        twins, numbers = (
            [f'show.x.s01e01.{words}.mkv' for words in pair]
            for pair in (
                ('Tale.Extended', 'tale.extended'),
                ('Tale.Copy1', 'tale.copy1'),
            )
        )
        lacking = [
            [f'show.x.s01e09.{words}.mkv' for words in pair]
            for pair in (
                ('copy1', 'copy2'),
                ('tale.copy1', 'tale.copy2'),
                ('tale.extended', 'tale'),
                ('tale.3d.hsbs.copy1', 'tale.copy2'),
            )
        ]
        for label, names, document, flags, expected in (
            ('a title by hand', pair, by_hand, (), pair),
            ('held titles', pair, proof_document(), held, pair),
            (
                'a title that ends in the word', lone, proof_document(), held,
                ['show.x.s01e01.tale.mkv'],
            ),
            (
                'a database title', cut, other, (),
                [name.replace('tale', 'other') for name in cut],
            ),
            ('a held title', cut, other, held, cut),
            ('no words in the database title', cut, bare, held, cut),
            ('2 held titles', stories, other, held, stories),
            (
                '1 title for 2', stories, other, (),
                ['show.x.s01e01.other.copy1.mkv',
                 'show.x.s01e01.other.copy2.mkv'],
            ),
            (
                '1 label in 2 letter cases', twins, tale, (),
                ['show.x.s01e01.tale.copy1.mkv',
                 'show.x.s01e01.tale.copy2.mkv'],
            ),
            (
                '1 number in 2 letter cases', numbers, tale, (),
                ['show.x.s01e01.tale.copy2.mkv',
                 'show.x.s01e01.tale.copy3.mkv'],
            ),
            *(
                (f'a code that the cache lacks {number}', names, other, (),
                 names)
                for number, names in enumerate(lacking)
            ),
        ):  # fmt: skip
            with t.subTest(label):
                base = t.base / label.replace(' ', '-')
                base.mkdir()

                rounds = []
                for count in ('first', 'second', 'third'):
                    codes, printed, rows, _ = info_run(
                        base / count,
                        [f'{SHOW}/{name}' for name in names],
                        '',
                        document,
                        flags=flags,
                    )
                    names = new_names(rows)
                    rounds.append((codes, names))

                t.assertEqual(rounds, [([0, 0, 0], expected)] * 3, printed)

    def test_film(t) -> None:
        stop = (
            'tidy stopped: --titles is for a show, and a film has no episode '
            f'title: run tidy on {NEW} again without --titles\n'
        )

        codes, printed, _, _ = info_run(
            t.base / 'film',
            [f'{NEW}/film.x.2001.mkv'],
            '',
            film_document(),
            flags=('--titles', 'held'),
        )

        t.assertEqual((codes, printed), ([1], stop))

    def test_second_round(t) -> None:
        drive = t.base / 'drive'
        files = [
            f'{SHOW}/show.x.s01e01.a.tale.mkv', f'{SHOW}/show.x.s01e02.mkv',
        ]  # fmt: skip
        for path, text in (
            (f'{SHOW}/INFO.yaml', old_info(*files)),
            *((path, 'x') for path in files),
        ):
            (drive / path).parent.mkdir(parents=True, exist_ok=True)
            (drive / path).write_text(text)
        store(t.base / 'cache', proof_document())
        names = ['show.x.s01e01.a.tale.mkv', 'show.x.s01e02.second.mkv']

        # Two rounds, because the plan of the first records the choice.
        first = t.tidied('first', '--titles', 'held')
        [plan] = [
            line.replace("'--texts=<texts>'", f'--texts={drive}')
            for line in first.splitlines()
                if line.startswith('video-library plan ')
        ]  # fmt: skip
        with redirect_stdout(StringIO()) as printed:
            codes = [
                main(shlex.split(plan)[1:]),
                main(
                    ['apply', '--listing', f'{t.base}/first/listing.tsv',
                     '--plan', f'{t.base}/first/plan/plan.tsv',
                     '--catalog', f'{t.base}/first/catalog.toml',
                     '--root', str(drive), '--journal', f'{t.base}/journal',
                     '--real']
                ),
            ]  # fmt: skip

        t.assertIn('renamed: 1\n', first)
        t.assertEqual(codes, [0, 0], printed.getvalue())
        t.assertEqual(
            sorted(path.name for path in (drive / SHOW).glob('*.mkv')), names
        )

        second = t.tidied('second', '--texts', str(drive))

        catalog = (t.base / 'second/catalog.toml').read_text()
        t.assertIn('renamed: 0\n', second)
        t.assertIn('title = "a.tale"\n', catalog)
        t.assertIn('held_titles = true\n', catalog)

    def tidied(t, name: str, *flags: str) -> str:
        """Scan the drive of the test, run tidy with `flags` on its show
        into the new folder `name`, and return the printed text."""
        batch = f'{t.base}/{name}.json'
        with redirect_stdout(StringIO()) as printed:
            main(
                ['inspect', 'scan', '--root', f'{t.base}/drive',
                 '--batch', batch]
            )  # fmt: skip
            main(
                ['tidy', SHOW, '--batch', batch, '--cache', f'{t.base}/cache',
                 '--out', f'{t.base}/{name}', *flags]
            )  # fmt: skip
        return printed.getvalue()

    def test_texts(t) -> None:
        files = [f'{SHOW}/INFO.yaml', f'{SHOW}/show.x.s01e01.a.tale.mkv']
        info = old_info(*files[1:])
        link = t.base / 'link' / files[0]
        link.parent.mkdir(parents=True)
        link.symlink_to(t.base / 'other')
        for label, text, folder, code, line in (
            ('no line', info, None, 0, 'renamed: 1\n'),
            ('the line', f'{HELD_LINE}{info}', None, 0, 'renamed: 0\n'),
            (
                'another value', f'held_titles: \x1b\n{info}', None, 1,
                f'tidy stopped: cannot read line 1 of {SHOW}/INFO.yaml: ',
            ),
            (
                'a bad line at the end', f'{HELD_LINE}{info}x\n', None, 1,
                'tidy stopped: cannot read line ',
            ),
            (
                'a text over the limit', 'x' * 1_048_577, None, 1,
                f'tidy stopped: old INFO.yaml over 1048576 bytes: {files[0]}; '
                + 'shorten the old file and its copy under the limit, '
                + 'then scan the drive again\n',
            ),
            (
                'a link', info, t.base / 'link', 1,
                f'tidy stopped: bad text copy {SHOW}/INFO.yaml: ',
            ),
            (
                'no copy', info, t.base / 'none', 1,
                f'tidy stopped: no file {SHOW}/INFO.yaml, or no text copy ',
            ),
        ):  # fmt: skip
            with t.subTest(label):
                base = t.base / label.replace(' ', '-')
                texts = folder or base / 'texts'

                codes, printed, _, _ = info_run(
                    base,
                    files,
                    text,
                    proof_document(),
                    flags=('--texts', str(texts)),
                )

                t.assertEqual(codes, [code] if code else [0, 0, 0], printed)
                t.assertIn(line, printed)
                t.assertNotIn('\x1b', printed)
                t.assertEqual((base / 'tidy').exists(), not code)

        with t.subTest('records the read choice for plan'):
            catalog = (t.base / 'no-line/tidy/catalog.toml').read_text()

            t.assertIn('held_titles = false\n', catalog)


# The line of an old INFO.yaml of a show that keeps its held titles.
HELD_LINE = 'held_titles: true\n'


def new_names(rows: list[list[str]]) -> list[str]:
    """Return the file name of the new path of each video row of `rows`."""
    return [
        row[2].rpartition('/')[2]
        for row in rows
            if row[2].endswith('.mkv')
    ]  # fmt: skip


class LongNamePlanTests(TestCase):
    """Integration tests for a new name past 255 bytes in the plan of the
    files of video_library.tidy.Tidy with video_library.cli.main: check
    refuses it, and tidy prints a note on it."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def test_check(t) -> None:
        stem = f'{SHOW}/show.x.s01e01'
        both = ('.mkv', '.nfo')
        for label, size, tails, refused in (
            ('passes a name of 255 bytes', 255, both, []),
            (
                'refuses a name of 256 bytes',
                256, both, [('.mkv', 256), ('.nfo', 256)],
            ),
            (
                'refuses a long name of a follower alone',
                250, (*both, '-thumb.jpg'), [('-thumb.jpg', 256)],
            ),
        ):  # fmt: skip
            with t.subTest(label):
                base = t.base / str(size)
                base.mkdir()
                # The video name holds 18 characters beside the title:
                # `show.x.s01e01.` and `.mkv`.
                title = long_title(size - 18)
                new = f'{stem}.{title.replace(" ", ".")}'

                codes, printed, rows, _ = proof_run(
                    base,
                    SHOW,
                    False,
                    [f'{stem}{tail}' for tail in tails],
                    long_document(title),
                )

                problems = [
                    line
                    for line in printed.splitlines()
                        if line.startswith('new path holds')
                ]  # fmt: skip
                t.assertIn(f'{new}.mkv', [row[2] for row in rows])
                t.assertEqual(codes, [0, 0, 1 if refused else 0], printed)
                t.assertEqual(
                    sorted(problems),
                    sorted(
                        f'new path holds a name of {count} bytes: {new}{tail}; '
                        'a name of at most 255 bytes'
                        for tail, count in refused
                    ),
                )

    def test_long_name_notes(t) -> None:
        stem = f'{SHOW}/show.x.s01e01'
        both = ('.mkv', '.nfo')
        note = (
            f'note: a new name of {stem}.mkv or of a file that follows it '
            'passes 255 bytes, which check refuses: set the key title of '
            'the rule of the video, or the key show of each rule of the '
            'show, in catalog.toml to a shorter text, then run plan again'
        )
        for label, size, tails, notes in (
            ('notes no name of 255 bytes', 255, both, []),
            ('notes a video name of 256 bytes', 256, both, [note]),
            (
                'notes a long name of a follower alone',
                250, (*both, '-thumb.jpg'), [note],
            ),
        ):  # fmt: skip
            with t.subTest(label):
                base = t.base / str(size)
                base.mkdir()
                # The video name holds 18 characters beside the title:
                # `show.x.s01e01.` and `.mkv`.
                title = long_title(size - 18)

                codes, printed, _, tables = proof_run(
                    base,
                    SHOW,
                    False,
                    [f'{stem}{tail}' for tail in tails],
                    long_document(title),
                )

                found = [
                    line
                    for line in printed.splitlines()
                        if line.startswith('note: a new name')
                ]  # fmt: skip
                t.assertEqual(codes[0], 0, printed)
                t.assertIn('rule', tables)
                t.assertEqual(found, notes)

        with t.subTest('plan and check pass after the remedy of the note'):
            base = t.base / 'remedy'
            base.mkdir()
            title = long_title(256 - 18)
            # tidy prints the note, then plan and check run again on
            # the catalog that the remedy as printed edits.
            _, printed, _, _ = proof_run(
                base,
                SHOW,
                False,
                [f'{stem}{tail}' for tail in both],
                long_document(title),
            )
            catalog = base / 'tidy' / 'catalog.toml'
            catalog.write_text(
                catalog.read_text().replace(
                    f'title = "{title}"', 'title = "word"'
                )
            )

            with redirect_stdout(StringIO()) as output:
                codes = plan_check(base, base / 'replan')

            t.assertIn(note, printed.splitlines())
            t.assertEqual(codes, [0, 0], output.getvalue())

        with t.subTest('plan and check pass after the remedy of a show'):
            base = t.base / 'show'
            base.mkdir()
            show = long_title(252)
            dotted = show.replace(' ', '.')
            document = long_document('word')
            document['facts']['title'] = show
            # The show name of 252 bytes fits, and the video name that
            # holds it does not, so a shorter title does not help.
            _, printed, _, _ = proof_run(
                base,
                SHOW,
                True,
                [f'{stem}.mkv', f'{SHOW}/tvshow.nfo'],
                document,
            )
            catalog = base / 'tidy' / 'catalog.toml'
            catalog.write_text(
                catalog.read_text().replace(
                    f'show = "{dotted}"', 'show = "show.y"'
                )
            )

            with redirect_stdout(StringIO()) as output:
                codes = plan_check(base, base / 'replan')

            t.assertIn(note, printed.splitlines())
            t.assertEqual(codes, [0, 0], output.getvalue())

        with t.subTest('plan and check pass after the remedy of a film'):
            base = t.base / 'film'
            film = long_title(252)
            dotted = film.replace(' ', '.')
            film_note = (
                'note: a new name of movies/Film X (2001)/'
                'Film.X.2001.1080p-GRP.mkv or of a file that follows it '
                'passes 255 bytes, which check refuses: set the key movie of '
                'the rule of the film folder in catalog.toml to a shorter '
                'name, then run plan again'
            )
            run = film_run(
                base,
                OLD,
                [f'{OLD}/{VIDEO}.mkv', f'{OLD}/{VIDEO}.srt'],
                {},
                films=[film_document({'title': film, 'year': 2001})],
                pins=('Film X',),
            )
            catalog = run.tidy / 'catalog.toml'
            catalog.write_text(
                catalog.read_text().replace(
                    f'movie = "{dotted}.2001"', 'movie = "word"'
                )
            )

            with redirect_stdout(StringIO()) as output:
                codes = plan_check(base, base / 'replan')

            t.assertIn(film_note, run.printed.splitlines())
            t.assertEqual(codes, [0, 0], output.getvalue())

        with t.subTest('plan and check pass after the remedy of copy 10'):
            base = t.base / 'copies'
            base.mkdir()
            # The new name of copy 1 holds 255 bytes, and the new name of
            # copy 10 holds 256.
            title = long_title(249 - 18)
            copy_note = (
                f'note: a new name of {SHOW}/Show.X.S01E01.v9-GRP.mkv or of '
                'a file that follows it passes 255 bytes, which check '
                'refuses: set the key title of the rule of the video, or the '
                'key show of each rule of the show, in catalog.toml to a '
                'shorter text, then run plan again'
            )
            _, printed, _, _ = proof_run(
                base,
                SHOW,
                False,
                [f'{SHOW}/Show.X.S01E01.v{n}-GRP.mkv' for n in range(10)],
                long_document(title),
            )
            found = [
                line
                for line in printed.splitlines()
                    if line.startswith('note: a new name')
            ]  # fmt: skip
            catalog = base / 'tidy' / 'catalog.toml'
            # The rule of copy 10 matches the video v9, the first `v9` of
            # the catalog.
            head, video, rule = catalog.read_text().partition('v9')
            rule = rule.replace(f'title = "{title}"', 'title = "word"', 1)
            catalog.write_text(f'{head}{video}{rule}')

            with redirect_stdout(StringIO()) as output:
                codes = plan_check(base, base / 'replan')

            t.assertEqual(found, [copy_note])
            t.assertEqual(codes, [0, 0], output.getvalue())


class SymbolNotePlanTests(TestCase):
    """Integration tests for the notes of video_library.tidy on a title
    that loses a symbol, with video_library.cli.main."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def test_symbol_notes(t) -> None:
        show_key = 'show of each rule of the show in catalog.toml'
        title_key = 'title of each rule with this title in catalog.toml'
        plan_key = (
            r"title of the rule '^shows/show\.x/Show\.X\.S01E01\-GRP\.mkv\Z' "
            'in catalog.toml'
        )
        for label, show, title, name, notes in (
            ('no symbol', 'Show X', 'Word One', 'word.one', []),
            (
                'a symbol of the show title',
                'Show\u221eX',
                'Word One',
                'word.one',
                [('Show\u221eX', '\u221e', show_key)],
            ),
            (
                'symbols of 2 titles',
                'Show\u221eX',
                'Word\u20ac\u221eOne',
                'word.one',
                [
                    ('Show\u221eX', '\u221e', show_key),
                    (
                        'Word\u20ac\u221eOne',
                        '\u20ac, \u221e',
                        title_key,
                    ),
                ],
            ),
            (
                'an episode title of only symbols',
                'Show X',
                '\u00a5\u20ac$',
                '',
                [('\u00a5\u20ac$', '\u00a5, \u20ac, $', title_key)],
            ),
            (
                'a letter with an ASCII spelling',
                'Show X',
                'W\u00f8rd One',
                'word.one',
                [],
            ),
            (
                'signs in place of the letters of a word',
                'Show X',
                'The B*** Day',
                'the.b.day',
                [('The B*** Day', '*', title_key)],
            ),
            (
                'a letter with a capital ASCII form',
                'Show X',
                'Word \u2102 One',
                'word.c.one',
                [],
            ),
            (
                'a letter without an ASCII form',
                'Show X',
                'Word\u0436 One',
                'word.one',
                [('Word\u0436 One', '\u0436', title_key)],
            ),
            (
                'a symbol of a title with a backslash',
                'Show X',
                'Word \\ $ One',
                'word.one',
                [('Word \\\\ $ One', '$', title_key)],
            ),
            (
                'a digit without an ASCII form',
                'Show X',
                'Word\u0663 One',
                'word.one',
                [('Word\u0663 One', '\u0663', title_key)],
            ),
        ):
            with t.subTest(label):
                base = t.base / label.replace(' ', '-')
                base.mkdir()
                document = long_document(title)
                document['facts']['title'] = show
                video = f'{SHOW}/Show.X.S01E01-GRP.mkv'

                codes, printed, rows, _ = proof_run(
                    base, SHOW, False, [video], document
                )

                stem = '.'.join(filter(None, ['show.x.s01e01', name]))
                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertIn(f'{SHOW}/{stem}.mkv', [row[2] for row in rows])
                # The notes of tidy, then the notes of plan.
                planned = [
                    (text, signs, plan_key)
                    for text, signs, key in notes
                        if key == title_key
                ]  # fmt: skip
                t.assertEqual(noted(printed), notes_of([*notes, *planned]))

        with t.subTest('a symbol of a film title'):
            film = film_document({'title': 'Film\u221eX', 'year': 2001})

            run = film_run(
                t.base / 'film', OLD, [f'{OLD}/{VIDEO}.mkv'], {}, films=[film]
            )

            key = 'movie of the rule of the film folder in catalog.toml'
            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertEqual(
                noted(run.printed),
                notes_of([('Film\u221eX', '\u221e', key)]),
            )


class LayoutNotePlanTests(TestCase):
    """Integration tests for the note of video_library.tidy on a layout word
    that a new name lacks, with video_library.cli.main."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def test_layout_notes(t) -> None:
        head = 'a layout word that stands without 3D in the old name: '
        way = (
            '; to keep such a word as a 3D label, set the key label of the rule '
            'of the video in catalog.toml, such as label = "3d.{}", then run plan'
        )
        for label, title, names, stems, notes in (
            (
                '1 word',
                'Pilot',
                ['Show.X.S01E01.SBS.1080p-GRP'],
                ['show.x.s01e01.pilot'],
                [
                    (
                        f'note: 1 new name lacks {head}{SHOW}/'
                        'Show.X.S01E01.SBS.1080p-GRP.mkv (sbs)'
                        f'{way.format("sbs")}'
                    )
                ],
            ),
            (
                '2 words',
                'Pilot',
                ['Show.X.S01E01.TAB-GRP', 'Show.X.S01E02.OU-GRP'],
                ['show.x.s01e01.pilot', 'show.x.s01e02.second'],
                [
                    (
                        f'note: 2 new names lack {head}{SHOW}/'
                        f'Show.X.S01E01.TAB-GRP.mkv (tab), {SHOW}/'
                        f'Show.X.S01E02.OU-GRP.mkv (ou){way.format("tab")}'
                    )
                ],
            ),
            (
                'a word behind the word half',
                'Pilot',
                ['Show.X.S01E01.Half-OU.1080p-GRP'],
                ['show.x.s01e01.pilot'],
                [
                    (
                        f'note: 1 new name lacks {head}{SHOW}/'
                        'Show.X.S01E01.Half-OU.1080p-GRP.mkv (half.ou)'
                        f'{way.format("htab")}'
                    )
                ],
            ),
            (
                'a word of the title',
                'The Tab',
                ['Show.X.S01E01.The.Tab.1080p-GRP'],
                ['show.x.s01e01.the.tab'],
                [],
            ),
            (
                'a word of the title that the old library name holds',
                'Pilot',
                ['show.x.s01e01.the.tab'],
                ['show.x.s01e01.pilot'],
                [],
            ),
            (
                'a half word gives the label',
                'Pilot',
                ['Show.X.S01E01.HSBS.1080p-GRP'],
                ['show.x.s01e01.pilot.3d.hsbs'],
                [],
            ),
        ):
            with t.subTest(label):
                base = t.base / label
                base.mkdir()
                videos = [f'{SHOW}/{name}.mkv' for name in names]

                codes, printed, rows, _ = proof_run(
                    base, SHOW, False, videos, long_document(title)
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(
                    [row[2] for row in rows if row[1] in videos],
                    [f'{SHOW}/{stem}.mkv' for stem in stems],
                )
                t.assertEqual(
                    [
                        line
                        for line in printed.splitlines()
                            if 'layout word' in line
                    ],
                    notes,
                )  # fmt: skip

    def test_provisional_copy(t) -> None:
        names = ['Show.X.S01E01.1080p-GRP', 'Show.X.S01E01.3D.1080p-GRP']

        codes, printed, rows, tables = proof_run(
            t.base,
            SHOW,
            False,
            [f'{SHOW}/{name}.mkv' for name in names],
            long_document('Pilot'),
        )

        t.assertEqual(codes, [0, 0, 0], printed)
        t.assertIn(
            f'{SHOW}/show.x.s01e01.pilot.copy1.mkv', [row[2] for row in rows]
        )
        [ruling] = tables['ruling']
        t.assertIn(
            'a plain copy beside it, if any, takes the provisional label '
            'copy1 until this copy has its label',
            ruling['case'],
        )


class ActorNotePlanTests(TestCase):
    """Integration tests for the note on the actor images of 1 name of
    video_library.tidy, with video_library.cli.main."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def test_actor_notes(t) -> None:
        image, twin = '.actors/Some_Actor.jpg', '.actors/some_actor.jpg'
        for label, folder, other, codes in (
            ('2 folders', OLD, f'art/{image}', [0, 0, 0]),
            ('2 extensions', OLD, '.actors/Some_Actor.png', [0, 0, 0]),
            # `check` refuses 2 paths that differ only in letter case when 1
            # of them gets a new path.
            ('2 letter cases', OLD, twin, [0, 0, 1]),
            ('2 letter cases in a library folder', NEW, twin, [0, 0, 0]),
        ):
            with t.subTest(label):
                base = t.base / label
                first, last = f'{folder}/{image}', f'{folder}/{other}'
                names = [f'{folder}/{VIDEO}.mkv', first, last]
                rule = (
                    f"[[rule]]\nmatch = '^{re.escape(first)}\\Z'\n"
                    'action = "remove"\n\n'
                )

                # tidy prints the note, then plan and check run again on
                # the catalog with the rule that the note names.
                run = film_run(base, folder, names, {})
                catalog = run.tidy / 'catalog.toml'
                catalog.write_text(
                    catalog.read_text().replace(
                        '[[rule]]\n', f'{rule}[[rule]]\n', 1
                    )
                )
                with redirect_stdout(StringIO()) as output:
                    ruled_codes = plan_check(base, base / 'replan')

                t.assertEqual(run.codes, codes, run.printed)
                t.assertEqual(run.rulings, [])
                t.assertEqual(ruled_codes, [0, 0], output.getvalue())
                t.assertIn(
                    f"note: the actor images '{first}' and '{last}' have 1 "
                    'name, letter case and extension ignored: to keep 1 of '
                    'them (of paths that differ only in letter case, the '
                    'last), give each other one a rule with action = '
                    '"remove" above each rule that fits it in catalog.toml, '
                    'then run plan',
                    run.printed.splitlines(),
                )

        with t.subTest('2 names'):
            names = [
                f'{OLD}/{VIDEO}.mkv',
                f'{OLD}/{image}',
                f'{OLD}/.actors/Other_Actor.jpg',
            ]

            run = film_run(t.base / 'names', OLD, names, {})

            t.assertEqual(run.codes, [0, 0, 0], run.printed)
            t.assertNotIn('note: the actor images', run.printed)

        for folder in ('extras', 'Sample'):
            with t.subTest(folder):
                names = [
                    f'{OLD}/{VIDEO}.mkv',
                    f'{OLD}/{image}',
                    f'{OLD}/{folder}/{image}',
                ]

                run = film_run(t.base / folder, OLD, names, {})

                t.assertEqual(run.codes, [0, 0, 0], run.printed)
                t.assertNotIn('note: the actor images', run.printed)


class WholeTitlePlanTests(TestCase):
    """Integration tests for the title of a video of video_library.tidy,
    with video_library.cli.main."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def test_title(t) -> None:
        for label, titles, video, row in (
            (
                'the title that the episodes share',
                ('A (1)', 'A (2)'),
                'Show.X.S01E01E02-GRP.avi',
                ['move', 'show.x.s01e01.a.avi', ''],
            ),
            (
                'a video that holds its name',
                ('A (1)', 'A (2)'),
                'show.x.s01e01e02.a.avi',
                ['keep', 'show.x.s01e01e02.a.avi', ''],
            ),
            (
                'a ruling for 2 titles',
                ('A', 'B'),
                'Show.X.S01E01E02-GRP.avi',
                ['move', 'show.x.s01e01.a.avi', 'two-codes.1'],
            ),
            (
                'no title for a placeholder',
                ('A', 'Episode 2'),
                'Show.X.S01E02-GRP.avi',
                ['move', 'show.x.s01e02.avi', ''],
            ),
            (
                'a new name for a held placeholder',
                ('A', 'Episode 2'),
                'show.x.s01e02.episode.2.avi',
                ['move', 'show.x.s01e02.avi', ''],
            ),
            (
                'no title for 2 placeholders',
                ('Episode 1', 'Episode 2'),
                'Show.X.S01E01E02-GRP.avi',
                ['move', 'show.x.s01e01.avi', ''],
            ),
            (
                'a ruling for a title after a placeholder',
                ('Episode 1', 'B'),
                'Show.X.S01E01E02-GRP.avi',
                ['move', 'show.x.s01e01.avi', 'two-codes.1'],
            ),
        ):
            with t.subTest(label):
                base = t.base / label.replace(' ', '-')
                base.mkdir()
                document = proof_document()
                episodes = document['facts']['seasons'][1]['episodes']
                for episode, title in zip(episodes, titles, strict=True):
                    episode['title'] = title

                codes, printed, rows, tables = proof_run(
                    base, SHOW, False, [f'{SHOW}/{video}'], document
                )

                action, name, ruling = row
                rulings = [each['id'] for each in tables.get('ruling', [])]
                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertIn(
                    [action, f'{SHOW}/{video}', f'{SHOW}/{name}', ruling],
                    rows,
                )
                t.assertEqual(rulings, [ruling] if ruling else [])

    def test_whole_title_notes(t) -> None:
        old, new = 'Show.X.S01E01E02-GRP.mkv', 'show.x.s01e01e02.a.mkv'
        other = 'Show.X.S01E03E04-GRP.mkv'
        old_folder = 'shows/Show X 720p'
        done = [0, 0, 0]
        for label, show, names, expected, videos in (
            ('a new name', SHOW, [old], done, [(old, 'A')]),
            ('the exact new name', SHOW, [new], done, []),
            (
                'another letter case',
                SHOW,
                ['Show.X.S01E01E02.A.mkv'],
                done,
                [('Show.X.S01E01E02.A.mkv', 'A')],
            ),
            ('1 of 2 new names', SHOW, [new, other], done, [(other, 'B')]),
            (
                'a new folder name',
                old_folder,
                [new],
                [0, *done],
                [(new, 'A')],
            ),
            (
                'a plan that stops',
                SHOW,
                [new, other, 'Subs/2_English.srt'],
                [0, 1, 1],
                [(other, 'B'), (new, 'A')],
            ),
        ):
            with t.subTest(label):
                base = t.base / label.replace(' ', '-')
                base.mkdir()
                document = proof_document()
                document['facts']['seasons'][1]['episodes'] = [
                    {'number': number, 'title': title}
                    for number, title in enumerate(
                        ('A (1)', 'A (2)', 'B (1)', 'B (2)'), start=1
                    )
                ]

                codes, printed, _, _ = proof_run(
                    base,
                    show,
                    show != SHOW,
                    [f'{SHOW}/{name}' for name in names],
                    document,
                )

                t.assertEqual(codes, expected, printed)
                t.assertEqual(
                    [
                        line
                        for line in printed.splitlines()
                            if line.startswith('note: the video')
                    ],
                    [
                        f"note: the video '{show}/{name}' of 2 episodes "
                        f"takes the title '{title}', without its part markers"
                        for name, title in videos
                    ],
                )  # fmt: skip

        with t.subTest('a title with a backslash'):
            base = t.base / 'backslash'
            base.mkdir()
            document = proof_document()
            document['facts']['seasons'][1]['episodes'] = [
                {'number': 1, 'title': 'A \\ B (1)'},
                {'number': 2, 'title': 'A \\ B (2)'},
            ]

            codes, printed, _, _ = proof_run(
                base, SHOW, False, [f'{SHOW}/{old}'], document
            )

            t.assertEqual(codes, done, printed)
            t.assertIn(
                f"note: the video '{SHOW}/{old}' of 2 episodes takes the "
                "title 'A \\\\ B', without its part markers",
                printed.splitlines(),
            )


class SeasonNfoPlanTests(TestCase):
    """Integration tests for the `.nfo` file of a season with the text of an
    episode in video_library.tidy.Tidy with video_library.cli.main: plan and
    check read the files of tidy."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)
        t.files = [
            f'{SHOW}/INFO.yaml',
            f'{SHOW}/s01/show.x.s01e02.second.mkv',
        ]

    def test_without_texts(t) -> None:
        nfo = f'{SHOW}/season01.nfo'

        codes, printed, _, _ = info_run(
            t.base / 'run',
            [*t.files, nfo],
            old_info('show.x.s01e02.second.mkv'),
            seasons_document(),
        )

        t.assertEqual(codes, [0, 1, 1], printed)
        t.assertNotIn('ruling\t', printed)
        t.assertIn(f'plan stopped: .nfo file without a video: {nfo}', printed)

    def test_with_texts(t) -> None:
        for name in ('season01.nfo', 's01/season.nfo'):
            with t.subTest(name):
                base = t.base / name.replace('/', ' ')
                nfo = f'{SHOW}/{name}'

                codes, printed, rows, _ = info_run(
                    base,
                    [*t.files, nfo],
                    old_info('show.x.s01e02.second.mkv'),
                    seasons_document(),
                    flags=('--texts', f'{base}/texts'),
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertIn(
                    f'ruling\tid=orphan.1\tpath={nfo}\tcase=orphan\t'
                    'recommendation=remove it\n',
                    printed,
                )
                t.assertIn(
                    ['remove', nfo, f'_removed/{nfo}', 'orphan.1'], rows
                )


class ImageNotePlanTests(TestCase):
    """Integration tests for the note of video_library.tidy.Tidy on a new
    image beside a kept image, with video_library.cli.main: plan and check
    read the files of tidy."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def test_new_image_beside_a_kept_image(t) -> None:
        old, kept = f'{SHOW}/Season 1/poster.jpg', f'{SHOW}/poster.png'
        note = (
            'note: check refuses a new image beside a kept image of the same '
            f'stem: {old} takes the new path {SHOW}/poster.jpg beside {kept}; '
            "give 1 image of each pair a rule with action = 'remove' above "
            'the other rules in catalog.toml, then run plan\n'
        )
        for label, removed, checked in (
            ('without a rule', '', 1),
            ('a rule for the new image', old, 0),
            ('a rule for the kept image', kept, 0),
        ):
            with t.subTest(label):
                rule = (
                    f"[[rule]]\nmatch = '^{removed}$'\naction = 'remove'\n\n"
                    if removed
                    else ''
                )

                codes, printed, _, _ = info_run(
                    t.base / label,
                    [
                        f'{SHOW}/INFO.yaml',
                        f'{SHOW}/s01/show.x.s01e02.second.mkv',
                        old,
                        kept,
                    ],
                    old_info('show.x.s01e02.second.mkv'),
                    seasons_document(),
                    lambda text, rule=rule: f'{rule}{text}',
                )

                t.assertEqual(codes, [0, 0, checked], printed)
                t.assertEqual(printed.count(note), 1, printed)


def noted(printed: str) -> list[str]:
    """Return each line of `printed` that is a note of a title."""
    return [
        line
        for line in printed.splitlines()
            if line.startswith('note: the title')
    ]  # fmt: skip


def notes_of(notes: list[tuple[str, str, str]]) -> list[str]:
    """Return the note line of each title, its symbols and its key."""
    return [
        f"note: the title '{title}' loses {symbols} in its name: to set the "
        f'words by hand, change the key {key}'
        for title, symbols, key in notes
    ]


def long_title(size: int) -> str:
    """Return a title of invented words whose dotted name holds `size`
    characters: words of 4 letters, then 1 word of the rest."""
    words = (size - 1) // 5
    return ' '.join(['word'] * words + ['x' * (size - 5 * words)])


def long_document(title: str) -> dict[str, Any]:
    """Return the cache entry of the proof with the title `title` for
    episode 1 of season 1."""
    document = proof_document()
    document['facts']['seasons'][1]['episodes'][0]['title'] = title
    return document

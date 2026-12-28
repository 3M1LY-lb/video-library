"""Integration tests for the titles that identify gives the episodes of an
arrival, with a save file and a TMDb cache on disk, then plan and check on the
printed table."""

import tomllib
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from typing import Any, NamedTuple
from unittest import TestCase

from tests.integration.test_show_title import scratch, show
from tests.integration.test_tidy import store, write_save_file
from video_library.cli import main

ARRIVAL = 'in/Show.X.S01-GRP'
TITLES = {
    0: {1: 'Extra Tale'},
    1: {
        1: 'Alpha',
        2: 'Beta',
        3: 'Tale (1)',
        4: 'Tale (2)',
        5: 'Episode 5',
        6: '5 Tales',
        7: '3D Tab',
        8: ' '.join(['Alpha'] * 50),
        10: 'The Sample',
        # A name of 255 bytes with an episode number of 2 digits.
        11: 'a' * 237,
    },
}


class Arrived(NamedTuple):
    """The text of identify, the rules of its table, the new video names of
    the plan, and the exit code of check, or of a plan that stops."""

    printed: str
    rules: list[dict[str, Any]]
    names: list[str]
    code: int


def seasons() -> list[dict[str, Any]]:
    """Return the seasons of a cache entry with `TITLES`."""
    return [
        {
            'number': number,
            'name': f'Season {number}',
            'episodes': [
                {'number': episode, 'title': title}
                for episode, title in titles.items()
            ],
        }
        for number, titles in TITLES.items()
    ]


def run(*arguments: str | Path) -> tuple[int, str]:
    """Return the exit code and the printed text of a command."""
    with redirect_stdout(StringIO()) as printed:
        code = main([str(argument) for argument in arguments])
    return code, printed.getvalue()


def arrived(base: Path, videos: tuple[str, ...], *flags: str) -> Arrived:
    """Identify the arrival of `videos` below `base` with `flags`, then plan
    and check the printed table."""
    paths = [f'{ARRIVAL}/{video}' for video in videos]
    folders = {
        str(folder) for path in paths for folder in Path(path).parents[:-1]
    }
    for path in paths:
        (base / 'drive' / path).parent.mkdir(parents=True, exist_ok=True)
        (base / 'drive' / path).write_bytes(b'x')
    batch, plan = base / 'lib.json', base / 'plan'
    entries = [('d', folder) for folder in sorted(folders)]
    write_save_file(
        batch, base / 'drive', [*entries, *(('f', path) for path in paths)]
    )
    document = show(1001, 'Show X', 2001)
    facts = {**document['facts'], 'seasons': seasons()}
    store(base / 'cache', {**document, 'facts': facts})
    _, printed = run(
        'identify', base / 'drive' / ARRIVAL, '--type', 'series',
        '--batch', batch, '--cache', base / 'cache', *flags,
    )  # fmt: skip
    table = printed.partition('\n\n')[2]
    code = planned(base, table)
    rows = plan / 'plan.tsv'
    names = []
    if rows.exists():
        code, _ = run(
            'check', '--batch', batch, '--plan', rows,
            '--catalog', base / 'catalog.toml',
        )  # fmt: skip
        new = [line.split('\t')[2] for line in rows.read_text().splitlines()]
        names = [
            path.rpartition('/')[2] for path in new if path.endswith('.mkv')
        ]
    return Arrived(printed, tomllib.loads(table)['rule'], names, code)


def planned(base: Path, table: str) -> int:
    """Plan the save file of `base` with the catalog `table`, and return the
    exit code."""
    (base / 'texts').mkdir()
    for name, text in (
        ('catalog.toml', table),
        ('streams.tsv', 'path\n'),
        ('damage.tsv', ''),
        ('crc32.tsv', 'path\tsize\texpected\tactual\tresult\n'),
    ):
        (base / name).write_text(text)
        # plan stops at a table that a group can write.
        (base / name).chmod(0o644)
    code, _ = run(
        'plan', '--batch', base / 'lib.json', '--texts', base / 'texts',
        '--catalog', base / 'catalog.toml',
        '--streams', base / 'streams.tsv', '--damage', base / 'damage.tsv',
        '--crc32', base / 'crc32.tsv', '--verified-on', '2001-02-03',
        '--out', base / 'plan',
    )  # fmt: skip
    return code


class EpisodeTitleTests(TestCase):
    """Integration tests for video_library.identity.Identity.table of a
    show."""

    def test_titles(t) -> None:
        for label, videos, names in (
            (
                'the title of each episode',
                ('Show.X.S01E01-GRP.mkv', 'Show.X.S01E02.Old.Words.mkv'),
                ['s01e01.alpha', 's01e02.beta'],
            ),
            ('a special', ('Show.X.S00E01.mkv',), ['s00e01.extra.tale']),
            ('a placeholder', ('Show.X.S01E05.Old.Words.mkv',), ['s01e05']),
            ('a shared title', ('Show.X.S01E03E04.mkv',), ['s01e03.tale']),
            (
                'a 3D name',
                ('Show.X.S01E01.3D.HSBS.1080p-GRP.mkv',),
                ['s01e01.alpha.3d.hsbs'],
            ),
            (
                'a season folder',
                ('Season 1/Show.X.S01E01.mkv',),
                ['s01e01.alpha'],
            ),
        ):
            with t.subTest(label):
                ret = arrived(scratch(t), videos)

                t.assertEqual(
                    ret.names, [f'show.x.{name}.mkv' for name in names]
                )
                t.assertEqual(ret.code, 0)
                t.assertEqual(len(ret.rules), len(videos) + 1)

    def test_first_title(t) -> None:
        for code in ('S01E01E02', 'S01E01-E02'):
            with t.subTest(code):
                ret = arrived(scratch(t), (f'Show.X.{code}.mkv',))

                t.assertEqual(ret.names, ['show.x.s01e01.alpha.mkv'])
                t.assertIn(
                    '\ntitle = "Alpha"\n# episode_count = 2\n', ret.printed
                )

    def test_samples(t) -> None:
        for label, video, name, code in (
            ('a word', 'Show.X.S01E02.Sample.mkv', 's01e02.sample', 1),
            (
                'a word after a space',
                'Show X S01E02 sample.mkv',
                's01e02.sample',
                1,
            ),
            (
                'a word after a hyphen',
                'show.x.s01e02-sample.mkv',
                's01e02.sample',
                1,
            ),
            (
                'a word before a square bracket',
                'Show.X.S01E02.sample[1080p].mkv',
                's01e02.sample',
                1,
            ),
            (
                'a word before a round bracket',
                'Show X S01E02 Sample(1080p).mkv',
                's01e02.sample',
                1,
            ),
            (
                'a word directly after the code',
                'Show.X.S01E02sample.mkv',
                's01e02.sample',
                1,
            ),
            (
                'a word before another sign',
                'Show.X.S01E02.sample!1080p-GRP.mkv',
                's01e02.sample',
                1,
            ),
            ('a word in brackets', 'Show.X.S01E02[sample].mkv', 's01e02', 0),
        ):
            with t.subTest(label):
                ret = arrived(scratch(t), ('Show.X.S01E01.mkv', video))

                t.assertCountEqual(
                    ret.names,
                    ['show.x.s01e01.alpha.mkv', f'show.x.{name}.mkv'],
                )
                t.assertEqual(ret.code, code)
                t.assertEqual(len(ret.rules), 2)

    def test_title_note(t) -> None:
        for label, videos, names, count in (
            (
                'an episode that the cache lacks',
                ('Show.X.S01E09.Old.Words.mkv',),
                ['s01e09.old.words'],
                1,
            ),
            ('a sub-episode', ('Show.X.S01E06.mkv',), ['s01e06'], 1),
            ('the word sample', ('Show.X.S01E10.mkv',), ['s01e10'], 1),
            (
                'a sub-episode with old words',
                ('Show.X.S01E06.Five.Tales.mkv',),
                ['s01e06.five.tales'],
                1,
            ),
            ('a 3D part in a title', ('Show.X.S01E07.3D.HSBS.mkv',), [], 1),
            (
                'a 3D name without a title',
                ('Show.X.S01E05.3D.HSBS.mkv',),
                [],
                1,
            ),
            ('the codes S01E01-E03', ('Show.X.S01E01-E03.mkv',), [], 1),
            ('the codes S01E01E03', ('Show.X.S01E01E03.mkv',), [], 1),
            ('the codes S01E01.S01E03', ('Show.X.S01E01.S01E03.mkv',), [], 1),
            ('the codes S01E01.S02E05', ('Show.X.S01E01.S02E05.mkv',), [], 1),
            ('the codes S01E01E02E04', ('Show.X.S01E01E02E04.mkv',), [], 1),
            (
                '2 videos beside a title',
                (
                    'Show.X.S01E06.mkv',
                    'Show.X.S01E09.mkv',
                    'Show.X.S01E01.mkv',
                ),
                ['s01e01.alpha', 's01e06', 's01e09'],
                2,
            ),
        ):
            with t.subTest(label):
                ret = arrived(scratch(t), videos)

                t.assertEqual(
                    ret.names, [f'show.x.{name}.mkv' for name in names]
                )
                t.assertEqual(ret.code, 0 if names else 1)
                has_title = ['title' in rule for rule in ret.rules[:-1]]
                t.assertEqual(has_title.count(False), count)
                t.assertIn(
                    'and the key label for a 3D video\t'
                    f'videos={count}\tpath={ARRIVAL}/{videos[0]}\n',
                    ret.printed,
                )

    def test_label(t) -> None:
        for label, flag, videos, names in (
            (
                'the flag before the 3D label of the name',
                'extended',
                ('Show.X.S01E01-GRP.mkv', 'Show.X.S01E02.3D.HSBS.mkv'),
                ['s01e01.alpha.extended', 's01e02.beta.extended.3d.hsbs'],
            ),
            (
                'a library name that holds the flag',
                'extended',
                ('show.x.s01e01.alpha.extended.3d.hsbs.mkv',),
                ['s01e01.alpha.extended.3d.hsbs'],
            ),
            (
                'a 3D flag alone',
                '3d.hsbs',
                ('Show.X.S01E01.3D.mkv', 'Show.X.S01E02.3D.HTAB.mkv'),
                ['s01e01.alpha.3d.hsbs', 's01e02.beta.3d.hsbs'],
            ),
            (
                'a 3D flag beside a title that plan refuses',
                '3d.hsbs',
                ('Show.X.S01E05.Old.Words.mkv',),
                ['s01e05.old.words.3d.hsbs'],
            ),
        ):
            with t.subTest(label):
                ret = arrived(scratch(t), videos, '--label', flag)

                t.assertEqual(
                    ret.names, [f'show.x.{name}.mkv' for name in names]
                )
                t.assertEqual(ret.code, 0)

    def test_long_note(t) -> None:
        for label, episode, videos in (
            ('a long title', 8, ('Show.X.S01E08.mkv', 'Show.X.S01E01.mkv')),
            (
                'a title at the limit beside an episode 100',
                11,
                ('Show.X.S01E11.mkv', 'Show.X.S01E100.mkv'),
            ),
        ):
            with t.subTest(label):
                ret = arrived(scratch(t), videos)

                t.assertIn(
                    'write a shorter key title in its rule by hand\tvideos=1\t'
                    f'path={ARRIVAL}/{videos[0]}\n',
                    ret.printed,
                )
                t.assertEqual(ret.rules[1]['title'], TITLES[1][episode])
                t.assertEqual(ret.code, 1)

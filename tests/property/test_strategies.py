"""Tests of the strategies of the property suite: each drawn input has the
shape that `tests.property.strategies` states."""

import re
import tomllib
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest import TestCase

from hypothesis import Phase, find, given, settings
from hypothesis.errors import NoSuchExample
from hypothesis.strategies import SearchStrategy

from tests.cli.test_cli import STREAM_HEADER, tree_bytes
from tests.property.strategies import (
    Episode,
    Neighbour,
    Show,
    arrival_inputs,
    carry_inputs,
    crc32_block,
    crc32_tests,
    departures,
    fault_pairs,
    faults,
    held_show_inputs,
    kept_neighbours,
    missing_keys,
    names,
    neighbours,
    old_keys,
    overrides,
    parity_inputs,
    plan_options,
    shows,
    tmdb_ids,
)

NAME = re.compile(r'[jkqvz]{2,4}(?:[.][jkqvz]{2,4})?')
# 1 kept video, and 1 arrival with 3 digits.
SHOW = Show(
    name='jk.qv',
    group='ZZ',
    kept=(Episode(1, 'kk'),),
    arrivals=(Episode(102, 'vz.jj'),),
)
KEPT = 'shows/jk.qv/s01/jk.qv.s01e01.kk.mkv'
ARRIVAL = 'staging/Jk.Qv.S01E102.Vz.Jj.mkv'
INFO = 'files:\n  jk.qv.s01e01.kk.mkv:\n    group: ZZ\n'
STREAM_ROW = '\t10\tMatroska\t60\t\tAVC\t\t1920\t1080\t8\t\t\ten:AAC:2:\t\t'
CRC32_HEADER = b'path\tsize\texpected\tactual\tresult\n'
REMOVE_RULE = {
    'match': '^shows/jk\\.qv/INFO[.]yaml$',
    'action': 'remove',
    'kept_entries': ['jk.qv.s01e01.kk.mkv'],
}
KEEP_RULE = {'match': '^shows/', 'action': 'keep'}
ARRIVAL_RULE = {'match': '^staging/', 'show': 'jk.qv', 'regular_seasons': 2}
CATALOG = (
    '[[rule]]\n'
    "match = '^shows/jk\\.qv/INFO[.]yaml$'\n"
    "action = 'remove'\n"
    "kept_entries = ['jk.qv.s01e01.kk.mkv']\n"
    '\n'
    '[[rule]]\n'
    "match = '^shows/'\n"
    "action = 'keep'\n"
    '\n'
    '[[rule]]\n'
    "match = '^staging/'\n"
    "show = 'jk.qv'\n"
    'regular_seasons = 2\n'
)
STREAMS = f'{STREAM_HEADER}\n{KEPT}{STREAM_ROW}\n{ARRIVAL}{STREAM_ROW}\n'
# The videos of SHOW and 1 moved video with a group of its own, each with
# a CRC32 value.
CARRY = Show(
    name='jk.qv',
    group='ZZ',
    kept=(Episode(1, 'kk', True),),
    arrivals=(Episode(102, 'vz.jj', True, result='ok'),),
    moved=(Episode(2, 'kk', True, 'QQ'),),
    verified='2000-01-01',
)
MOVED = 'shows/jk.qv/jk.qv.s01e02.kk.mkv'
TAGGED = 'staging/Jk.Qv.S01E102.Vz.Jj.[00000066].mkv'
CARRY_INFO = (
    'files:\n'
    '  jk.qv.s01e01.kk.mkv:\n    group: ZZ\n'
    '  jk.qv.s01e02.kk.mkv:\n    group: QQ\n'
    'crc32:\n'
    "  jk.qv.s01e01.kk.mkv: '00000001'\n"
    "  jk.qv.s01e02.kk.mkv: '00000002'\n"
    'crc32_verified: 2000-01-01\n'
)
MOVED_RULE = {
    'match': '^shows/jk\\.qv/[^/]*[.]mkv$',
    'show': 'jk.qv',
    'regular_seasons': 2,
}
# The test dates of the old INFO.yaml.
DATES = ('', '2000-01-01', '2000-06-15', '2001-02-03')
# The budget of a reach sub-case: `find` returns the first draw of its
# shape, without a shrink of that draw.
REACH = settings(max_examples=2000, phases=[Phase.generate])
# The budget of a share: the same 500 draws in each run, without a shrink.
SHARE = settings(
    max_examples=500,
    phases=[Phase.generate],
    database=None,
    derandomize=True,
)
# A neighbour of SHOW with 1 video and its CRC32 value.
NEIGHBOUR = Neighbour('qq', (Episode(3, 'jj', True, 'HH'),), '2000-06-15')
NEIGHBOUR_VIDEO = 'shows/qq/s01/qq.s01e03.jj.mkv'
NEIGHBOUR_INFO = (
    'files:\n'
    '  qq.s01e03.jj.mkv:\n    group: HH\n'
    'crc32:\n'
    "  qq.s01e03.jj.mkv: '00000003'\n"
    'crc32_verified: 2000-06-15\n'
)
NEIGHBOUR_RULES = [
    {'match': '^shows/qq/INFO[.]yaml$', 'action': 'remove'},
    {'match': '^shows/qq/s01/', 'show': 'jk.qv', 'regular_seasons': 2},
]
# NEIGHBOUR with a stay and a TMDb id.
STAYING = NEIGHBOUR._replace(stays=(Episode(5, 'kk', group='HH'),), tmdb=1001)
STAY = 'shows/qq/s02/qq.s01e05.kk.mkv'
STAYING_INFO = (
    'tmdb: 1001\n'
    'files:\n'
    '  qq.s01e03.jj.mkv:\n    group: HH\n'
    '  qq.s01e05.kk.mkv:\n    group: HH\n'
    'crc32:\n'
    "  qq.s01e03.jj.mkv: '00000003'\n"
    'crc32_verified: 2000-06-15\n'
)
# 2 kept videos under 1 range key, the second with a group of its own.
RANGE = SHOW._replace(
    kept=(Episode(1, 'kk', True), Episode(4, 'jj', group='QQ')),
    old_keys='range',
)
RANGE_INFO = (
    'files:\n'
    '  s01e01-s01e04:\n    group: ZZ\n'
    'crc32:\n'
    "  jk.qv.s01e01.kk.mkv: '00000001'\n"
)
# A video of SHOW that a rule moves into the show xx.
DEPARTURE = 'shows/jk.qv/s01/jk.qv.s01e05.jj.mkv'
DEPARTURE_RULE = {
    'match': '^(shows/jk\\.qv/s01/jk\\.qv\\.s01e05\\.jj\\.mkv)$',
    'show': 'xx',
    'regular_seasons': 2,
}


class NamesTests(TestCase):
    """Property tests for tests.property.strategies.names."""

    @given(names())
    def test_names(t, name: str) -> None:
        ret = NAME.fullmatch(name)
        t.assertIsNotNone(ret, name)


class HeldShowInputsTests(TestCase):
    """Property tests for tests.property.strategies.held_show_inputs."""

    @given(held_show_inputs())
    def test_held_show_inputs(t, show: Show) -> None:
        kept = [episode.number for episode in show.kept]
        moved = [episode.number for episode in show.moved]
        arrivals = [episode.number for episode in show.arrivals]
        numbers = kept + moved + arrivals

        t.assertIn(len(kept), range(1, 4))
        t.assertIn(len(moved), range(3))
        t.assertIn(len(arrivals), range(3))
        t.assertCountEqual(set(numbers), numbers)
        t.assertLessEqual(set(kept + moved), set(range(1, 100)))
        t.assertLessEqual(set(arrivals), set(range(1, 121)))
        t.assertIn(show.verified, DATES)


class ArrivalInputsTests(TestCase):
    """Property tests for tests.property.strategies.arrival_inputs."""

    @given(arrival_inputs())
    def test_arrival_inputs(t, show: Show) -> None:
        numbers = [episode.number for episode in show.arrivals]

        t.assertEqual(show.kept, ())
        t.assertEqual(show.moved, ())
        t.assertIn(len(numbers), range(1, 4))
        t.assertCountEqual(set(numbers), numbers)


class CarryInputsTests(TestCase):
    """Property tests for tests.property.strategies.carry_inputs."""

    @given(carry_inputs())
    def test_carry_inputs(t, show: Show) -> None:
        t.assertIn(len(show.kept), range(1, 4))
        t.assertIn(len(show.moved), range(3))
        t.assertIn(len(show.arrivals), range(1, 3))


class ShowsTests(TestCase):
    """Tests for tests.property.strategies.shows, through
    held_show_inputs: each part of a show that it draws. A sub-case passes
    when `find` draws an example of its condition."""

    def test_shows(t) -> None:
        with t.subTest('default parameters'):
            drawn = shows(kept=(1, 3), arrivals=(0, 2))
            with t.assertRaises(NoSuchExample):
                find(drawn, lambda show: show.moved)
        conditions = {
            'a moved video': lambda show: show.moved,
            'a CRC32 value in the old INFO.yaml': old_crc32,
            'an arrival with a CRC32 tag': lambda show: any(
                episode.crc32 for episode in show.arrivals
            ),
            '2 moved videos with 2 groups': lambda show: (
                len(set(moved_groups(show))) == 2
            ),
            '2 moved videos that share a group': lambda show: (
                len(moved_groups(show)) == 2
                and len(set(moved_groups(show))) == 1
            ),
            'a kept video with a group of its own': lambda show: any(
                episode.group for episode in show.kept
            ),
        } | {
            f'the test date {date!r} beside a CRC32 value': (
                lambda show, date=date: (
                    show.verified == date and old_crc32(show)
                )
            )
            for date in DATES
        }
        for name, condition in conditions.items():
            with t.subTest(name):
                find(held_show_inputs(), condition)


def old_crc32(show: Show) -> bool:
    """Whether the old INFO.yaml of `show` holds a CRC32 value."""
    return any(episode.crc32 for episode in (*show.kept, *show.moved))


def moved_groups(show: Show) -> list[str]:
    """The group of the old entry of each moved video of `show`."""
    return [episode.group or show.group for episode in show.moved]


class EpisodeTests(TestCase):
    """Tests for tests.property.strategies.Episode."""

    def test_crc32_value(t) -> None:
        ret = Episode(102, 'kk').crc32_value
        t.assertEqual(ret, '00000066')

    def test_crc32_tag(t) -> None:
        with t.subTest('default parameters'):
            ret = Episode(102, 'kk').crc32_tag
            t.assertEqual(ret, '')
        with t.subTest('a CRC32 value'):
            ret = Episode(102, 'kk', True).crc32_tag
            t.assertEqual(ret, '.[00000066]')

    def test_actual(t) -> None:
        with t.subTest('a passed row'):
            ret = Episode(102, 'kk', result='ok').actual
            t.assertEqual(ret, '00000066')
        with t.subTest('a failed row'):
            ret = Episode(102, 'kk', result='mismatch').actual
            t.assertEqual(ret, 'FFFFFFFF')


class ShowTests(TestCase):
    """Unit tests for tests.property.strategies.Show."""

    def test_write(t) -> None:
        with TemporaryDirectory() as temp:
            work = Path(temp)

            SHOW.write(work)

            ret = tree_bytes(work)
            listing = (work / 'listing.tsv').read_text().splitlines()
        t.assertEqual(
            sorted(ret),
            [
                'catalog.toml', 'crc32.tsv', 'damage.tsv',
                'library/shows/jk.qv/INFO.yaml', f'library/{KEPT}',
                f'library/{ARRIVAL}', 'listing.tsv', 'streams.tsv',
                'texts/shows/jk.qv/INFO.yaml',
            ],
        )  # fmt: skip
        t.assertEqual(ret['texts/shows/jk.qv/INFO.yaml'], INFO.encode())
        t.assertEqual(ret['catalog.toml'], CATALOG.encode())
        t.assertEqual(ret['streams.tsv'], STREAMS.encode())
        t.assertEqual(ret['damage.tsv'], b'')
        t.assertEqual(ret['crc32.tsv'], CRC32_HEADER)
        t.assertEqual(
            [line.split('\t', 1)[0] + line.rsplit('\t', 1)[1]
             for line in listing],
            ['dshows', 'dshows/jk.qv', 'fshows/jk.qv/INFO.yaml',
             'dshows/jk.qv/s01', f'f{KEPT}', 'dstaging', f'f{ARRIVAL}'],
        )  # fmt: skip

    def test_drive(t) -> None:
        with t.subTest('kept videos and arrivals'):
            ret = SHOW.drive
            t.assertEqual(
                ret,
                {
                    KEPT: bytes([1]) * 10,
                    ARRIVAL: bytes([102]) * 10,
                    'shows/jk.qv/INFO.yaml': INFO.encode(),
                },
            )
        with t.subTest('moved videos and CRC32 tags'):
            ret = CARRY.drive
            t.assertEqual(
                ret,
                {
                    KEPT: bytes([1]) * 10,
                    MOVED: bytes([2]) * 10,
                    TAGGED: bytes([102]) * 10,
                    'shows/jk.qv/INFO.yaml': CARRY_INFO.encode(),
                },
            )
        with t.subTest('a neighbour'):
            ret = SHOW._replace(neighbour=NEIGHBOUR).drive
            t.assertEqual(
                ret,
                {
                    KEPT: bytes([1]) * 10,
                    NEIGHBOUR_VIDEO: bytes([3]) * 10,
                    ARRIVAL: bytes([102]) * 10,
                    'shows/jk.qv/INFO.yaml': INFO.encode(),
                    'shows/qq/INFO.yaml': NEIGHBOUR_INFO.encode(),
                },
            )
        with t.subTest('a neighbour with a stay'):
            ret = SHOW._replace(neighbour=STAYING).drive
            t.assertEqual(
                ret,
                {
                    KEPT: bytes([1]) * 10,
                    NEIGHBOUR_VIDEO: bytes([3]) * 10,
                    STAY: bytes([5]) * 10,
                    ARRIVAL: bytes([102]) * 10,
                    'shows/jk.qv/INFO.yaml': INFO.encode(),
                    'shows/qq/INFO.yaml': STAYING_INFO.encode(),
                },
            )
        with t.subTest('a departure'):
            ret = SHOW._replace(departures=(Episode(5, 'jj'),)).drive
            t.assertEqual(
                ret,
                {
                    KEPT: bytes([1]) * 10,
                    DEPARTURE: bytes([5]) * 10,
                    ARRIVAL: bytes([102]) * 10,
                    'shows/jk.qv/INFO.yaml': INFO.encode(),
                },
            )

    def test_info(t) -> None:
        cases = {
            'kept videos': (SHOW, INFO),
            'kept entries under episode codes': (
                CARRY._replace(old_keys='code'),
                CARRY_INFO.replace(
                    '  jk.qv.s01e01.kk.mkv:\n    group',
                    '  s01e01:\n    group',
                ),
            ),
            'kept entries under 1 range key': (RANGE, RANGE_INFO),
            'the fault late date': (
                CARRY._replace(faults=frozenset({'late date'})),
                CARRY_INFO.replace('2000-01-01', '2001-02-04'),
            ),
            'old streams and a suspect value': (
                CARRY._replace(
                    moved=(Episode(2, 'kk', True, 'QQ', suspect=True),),
                    old_streams=True,
                ),
                CARRY_INFO.replace(
                    'group: ZZ\n', 'group: ZZ\n    resolution: 720p\n'
                ).replace(
                    'group: QQ\n',
                    'group: QQ\n    resolution: 720p\n    damaged: suspect\n',
                ),
            ),
            'CRC32 values with a test date': (CARRY, CARRY_INFO),
            'CRC32 values without a test date': (
                CARRY._replace(verified=''),
                CARRY_INFO.replace('crc32_verified: 2000-01-01\n', ''),
            ),
            'a moved video without a CRC32 value': (
                CARRY._replace(moved=(Episode(2, 'kk', group='QQ'),)),
                CARRY_INFO.replace("  jk.qv.s01e02.kk.mkv: '00000002'\n", ''),
            ),
        }
        for name, (show, text) in cases.items():
            with t.subTest(name):
                ret = show.info
                t.assertEqual(ret, text)

    def test_streams(t) -> None:
        with t.subTest('kept videos and arrivals'):
            ret = SHOW.streams
            t.assertEqual(ret, STREAMS)
        with t.subTest('moved videos'):
            ret = CARRY.streams
            t.assertEqual(
                ret,
                f'{STREAM_HEADER}\n{KEPT}{STREAM_ROW}\n{MOVED}{STREAM_ROW}\n'
                f'{TAGGED}{STREAM_ROW}\n',
            )
        with t.subTest('a neighbour'):
            ret = SHOW._replace(neighbour=NEIGHBOUR).streams
            t.assertEqual(
                ret,
                f'{STREAM_HEADER}\n{KEPT}{STREAM_ROW}\n'
                f'{NEIGHBOUR_VIDEO}{STREAM_ROW}\n{ARRIVAL}{STREAM_ROW}\n',
            )

    def test_damage_table(t) -> None:
        cases = {
            'no damage': (SHOW, ''),
            'a damaged kept video': (
                SHOW._replace(kept=(Episode(1, 'kk', damage='bad'),)),
                f'{KEPT}\t10\tname\tbad\n',
            ),
        }
        for name, (show, rows) in cases.items():
            with t.subTest(name):
                ret = show.damage_table
                t.assertEqual(ret, rows)

    def test_crc32_table(t) -> None:
        cases = {
            'no CRC32 tag': (SHOW, ''),
            'a failed row of a kept video': (
                SHOW._replace(kept=(Episode(1, 'kk', result='mismatch'),)),
                f'{KEPT}\t10\t00000001\tFFFFFFFF\tmismatch\n',
            ),
            'an arrival with a CRC32 tag': (
                CARRY,
                f'{TAGGED}\t10\t00000066\t00000066\tok\n',
            ),
        }
        for name, (show, rows) in cases.items():
            with t.subTest(name):
                ret = show.crc32_table
                t.assertEqual(ret, CRC32_HEADER.decode() + rows)

    def test_catalog(t) -> None:
        cases = {
            'kept and arrivals': (
                SHOW,
                [REMOVE_RULE, KEEP_RULE, ARRIVAL_RULE],
            ),
            'kept only': (SHOW._replace(arrivals=()), [KEEP_RULE]),
            'kept entries under episode codes': (
                SHOW._replace(old_keys='code'),
                [
                    REMOVE_RULE | {'kept_entries': ['s01e01']},
                    KEEP_RULE,
                    ARRIVAL_RULE,
                ],
            ),
            'the fault left out': (
                SHOW._replace(faults=frozenset({'left out'})),
                [REMOVE_RULE | {'kept_entries': []}, KEEP_RULE, ARRIVAL_RULE],
            ),
            'the fault no entry': (
                SHOW._replace(faults=frozenset({'no entry'})),
                [
                    REMOVE_RULE
                    | {'kept_entries': ['jk.qv.s01e01.kk.mkv', 's01e00']},
                    KEEP_RULE,
                    ARRIVAL_RULE,
                ],
            ),
            'a removed kept video': (
                SHOW._replace(removed=True),
                [
                    REMOVE_RULE,
                    {
                        'match': r'^shows/jk\.qv/s01/jk\.qv\.s01e01\.kk\.mkv$',
                        'action': 'remove',
                    },
                    KEEP_RULE,
                    ARRIVAL_RULE,
                ],
            ),
            'a neighbour': (
                SHOW._replace(neighbour=NEIGHBOUR, arrivals=()),
                [REMOVE_RULE, *NEIGHBOUR_RULES, KEEP_RULE],
            ),
            'a neighbour that keeps its entries': (
                SHOW._replace(
                    neighbour=NEIGHBOUR._replace(kept=True), arrivals=()
                ),
                [
                    REMOVE_RULE,
                    NEIGHBOUR_RULES[0]
                    | {'kept_entries': ['qq.s01e03.jj.mkv']},
                    NEIGHBOUR_RULES[1],
                    KEEP_RULE,
                ],
            ),
            'a neighbour that keeps the entries of its stays': (
                SHOW._replace(
                    neighbour=STAYING._replace(videos=(), kept=True),
                    arrivals=(),
                ),
                [
                    REMOVE_RULE,
                    NEIGHBOUR_RULES[0]
                    | {'kept_entries': ['qq.s01e05.kk.mkv']},
                    NEIGHBOUR_RULES[1],
                    KEEP_RULE,
                ],
            ),
            'a rule group': (
                CARRY._replace(neighbour=NEIGHBOUR, rule_group='RR'),
                [
                    REMOVE_RULE,
                    NEIGHBOUR_RULES[0],
                    NEIGHBOUR_RULES[1] | {'group': 'RR'},
                    MOVED_RULE | {'group': 'RR'},
                    KEEP_RULE,
                    ARRIVAL_RULE,
                ],
            ),
            'arrivals only': (SHOW._replace(kept=()), [ARRIVAL_RULE]),
            'a departure': (
                SHOW._replace(arrivals=(), departures=(Episode(5, 'jj'),)),
                [REMOVE_RULE, DEPARTURE_RULE, KEEP_RULE],
            ),
            'moved videos': (
                CARRY,
                [REMOVE_RULE, MOVED_RULE, KEEP_RULE, ARRIVAL_RULE],
            ),
            'moved videos without arrivals': (
                CARRY._replace(arrivals=()),
                [REMOVE_RULE, MOVED_RULE, KEEP_RULE],
            ),
        }
        for name, (show, rules) in cases.items():
            with t.subTest(name):
                ret = tomllib.loads(show.catalog)
                t.assertEqual(ret, {'rule': rules})


class PlanOptionsTests(TestCase):
    """Unit tests for tests.property.strategies.plan_options."""

    def test_plan_options(t) -> None:
        with t.subTest('default parameters'):
            ret = plan_options(Path('w'))
            t.assertEqual(ret[-2:], ['--out', 'w/out'])
        with t.subTest('plan folder'):
            ret = plan_options(Path('w'), 'out1')
            t.assertEqual(
                ret,
                [
                    '--listing', 'w/listing.tsv', '--streams', 'w/streams.tsv',
                    '--damage', 'w/damage.tsv', '--crc32', 'w/crc32.tsv',
                    '--texts', 'w/texts', '--catalog', 'w/catalog.toml',
                    '--verified-on', '2001-02-03', '--out', 'w/out1',
                ],
            )  # fmt: skip


class Crc32BlockTests(TestCase):
    """Tests for tests.property.strategies.crc32_block."""

    def test_crc32_block(t) -> None:
        cases = {
            'no value': ('', '2000-01-01', ''),
            'a value without a test date': (
                "  vv.mkv: '00000001'\n",
                '',
                "crc32:\n  vv.mkv: '00000001'\n",
            ),
            'a value with a test date': (
                "  vv.mkv: '00000001'\n",
                '2000-01-01',
                "crc32:\n  vv.mkv: '00000001'\ncrc32_verified: 2000-01-01\n",
            ),
        }
        for name, (values, verified, text) in cases.items():
            with t.subTest(name):
                ret = crc32_block(values, verified)
                t.assertEqual(ret, text)


class Crc32TestsTests(TestCase):
    """Tests for tests.property.strategies.crc32_tests, through
    held_show_inputs. A sub-case of a shape passes when `find` draws an
    example of it."""

    def test_crc32_tests(t) -> None:
        drawn = held_show_inputs().flatmap(crc32_tests)
        with (
            t.subTest('each row holds the result of a CRC32 test'),
            t.assertRaises(NoSuchExample),
        ):
            find(
                drawn,
                lambda show: results(show) - {'', 'ok', 'mismatch'},
                settings=settings(),
            )

        # 1 test per strategy: first the bound of each draw, then the
        # reach of each shape.
        conditions = {
            'a passed row of a kept video': lambda show: any(
                episode.result == 'ok' for episode in show.kept
            ),
            'a failed row of a moved video with an old CRC32 value': (
                lambda show: any(
                    episode.result == 'mismatch' and episode.crc32
                    for episode in show.moved
                )
            ),
            'a failed row of an arrival with a CRC32 tag': lambda show: any(
                episode.result == 'mismatch' and episode.crc32
                for episode in show.arrivals
            ),
            'a suspect moved video with a passed row': lambda show: any(
                episode.suspect and episode.result == 'ok'
                for episode in show.moved
            ),
        } | {
            f'a row {result} of a video of {part}': (
                lambda show, part=part, result=result: any(
                    episode.result == result
                    for episode in getattr(show, part)
                )
            )
            for part in ('kept', 'moved', 'arrivals')
            for result in ('ok', 'mismatch')
        }  # fmt: skip
        for name, condition in conditions.items():
            with t.subTest(name):
                find(drawn, condition, settings=REACH)


def results(show: Show) -> set[str]:
    """The result of the CRC32 row of each video of `show`, or '' for no
    row."""
    return {
        episode.result for episode in (*show.kept, *show.moved, *show.arrivals)
    }


class OldKeysTests(TestCase):
    """Tests for tests.property.strategies.old_keys, through
    held_show_inputs."""

    def test_old_keys(t) -> None:
        drawn = held_show_inputs().flatmap(old_keys)
        with (
            t.subTest('a range key only with 2 kept videos or more'),
            t.assertRaises(NoSuchExample),
        ):
            find(
                drawn,
                lambda show: show.old_keys == 'range' and len(show.kept) < 2,
                settings=settings(),
            )

        # 1 test per strategy: first the bound of each draw, then the
        # reach of each shape.
        for key in ('name', 'code', 'range'):
            with t.subTest(f'the key {key!r}'):
                find(
                    drawn,
                    lambda show, key=key: show.old_keys == key,
                    settings=REACH,
                )


class NeighboursTests(TestCase):
    """Tests for tests.property.strategies.neighbours, through
    held_show_inputs."""

    def test_neighbours(t) -> None:
        drawn = held_show_inputs().flatmap(neighbours)
        with (
            t.subTest('a neighbour of its own name, numbers, and groups'),
            t.assertRaises(NoSuchExample),
        ):
            find(drawn, shares_with_show, settings=settings())

        # 1 test per strategy: first the bound of each draw, then the
        # reach of each shape.
        conditions = {
            'no neighbour': lambda show: show.neighbour is None,
            'a neighbour of 2 videos': lambda show: (
                show.neighbour is not None and len(show.neighbour.videos) == 2
            ),
            '2 old files with 2 test dates beside CRC32 values': two_dates,
        }
        for name, condition in conditions.items():
            with t.subTest(name):
                find(drawn, condition, settings=REACH)
        shapes = {
            'a neighbour with a stay': lambda show: (
                show.neighbour is not None and show.neighbour.stays
            ),
            'a CRC32 row of a video of the neighbour': lambda show: (
                show.neighbour is not None
                and any(episode.result for episode in show.neighbour.videos)
            ),
            'a passed row of an old neighbour CRC32 value': (
                lambda show: (
                    show.neighbour is not None
                    and any(
                        episode.crc32 and episode.result == 'ok'
                        for episode in show.neighbour.videos
                    )
                )
            ),
        }
        with t.subTest('the share of each shape over 500 draws'):
            ret = shares(drawn, shapes)

            t.assertGreaterEqual(ret['a neighbour with a stay'], 0.02)
            t.assertGreaterEqual(
                ret['a CRC32 row of a video of the neighbour'], 0.05
            )
            t.assertGreaterEqual(
                ret['a passed row of an old neighbour CRC32 value'], 0.02
            )


def shares_with_show(show: Show) -> bool:
    """Whether the neighbour of `show` takes the name of `show`, a number
    of another video of `show` or of the neighbour, or no group."""
    if show.neighbour is None:
        return False
    numbers = [
        episode.number
        for episode in (
            *show.kept,
            *show.moved,
            *show.arrivals,
            *show.neighbour.videos,
            *show.neighbour.stays,
        )
    ]
    return (
        show.neighbour.name == show.name
        or len(set(numbers)) < len(numbers)
        or not all(
            episode.group
            for episode in (*show.neighbour.videos, *show.neighbour.stays)
        )
    )


def two_dates(show: Show) -> bool:
    """Whether the old INFO.yaml of `show` and of its neighbour each hold a
    CRC32 value, under 2 different test dates."""
    return (
        show.neighbour is not None
        and old_crc32(show)
        and any(episode.crc32 for episode in show.neighbour.videos)
        and '' not in {show.verified, show.neighbour.verified}
        and show.verified != show.neighbour.verified
    )


class TmdbIdsTests(TestCase):
    """Tests for tests.property.strategies.tmdb_ids, through
    held_show_inputs and neighbours, over 500 draws."""

    def test_tmdb_ids(t) -> None:
        drawn = held_show_inputs().flatmap(neighbours).flatmap(tmdb_ids)
        conditions = {
            'each TMDb id 1002 of the show or 1001 of the neighbour': (
                lambda show: (
                    show.tmdb in {None, 1002}
                    and (
                        show.neighbour is None
                        or show.neighbour.tmdb in {None, 1001}
                    )
                )
            ),
            'a TMDb id of the show': lambda show: show.tmdb is not None,
            'a TMDb id of the neighbour': lambda show: (
                show.neighbour is not None and show.neighbour.tmdb is not None
            ),
        }

        ret = shares(drawn, conditions)

        t.assertEqual(
            ret['each TMDb id 1002 of the show or 1001 of the neighbour'], 1
        )
        t.assertGreaterEqual(ret['a TMDb id of the show'], 0.02)
        t.assertGreaterEqual(ret['a TMDb id of the neighbour'], 0.01)


class OverridesTests(TestCase):
    """Tests for tests.property.strategies.overrides, through
    held_show_inputs."""

    def test_overrides(t) -> None:
        drawn = held_show_inputs().flatmap(overrides)
        with (
            t.subTest('a rule group of RULE_GROUP or none'),
            t.assertRaises(NoSuchExample),
        ):
            find(
                drawn,
                lambda show: show.rule_group not in ('', 'RR'),
                settings=settings(),
            )

        # 1 test per strategy: first the bound of each draw, then the
        # reach of each shape.
        conditions = {
            'a rule group with a moved video': lambda show: (
                show.rule_group and show.moved
            ),
            'old streams with a moved video': lambda show: (
                show.old_streams and show.moved
            ),
        }
        for name, condition in conditions.items():
            with t.subTest(name):
                find(drawn, condition, settings=REACH)


class MissingKeysTests(TestCase):
    """Tests for tests.property.strategies.missing_keys, through
    held_show_inputs and faults, over 500 draws."""

    def test_missing_keys(t) -> None:
        drawn = held_show_inputs().flatmap(faults).flatmap(missing_keys)
        conditions = {
            'each fault of FAULTS or no entry, and no old key s01e00': (
                lambda show: (
                    show.faults <= {'late date', 'left out', 'no entry'}
                    and '  s01e00:' not in show.info
                )
            ),
            'the fault no entry beside a remove rule': lambda show: (
                'no entry' in show.faults and (show.arrivals or show.moved)
            ),
        }

        ret = shares(drawn, conditions)

        t.assertEqual(
            ret['each fault of FAULTS or no entry, and no old key s01e00'], 1
        )
        t.assertGreaterEqual(
            ret['the fault no entry beside a remove rule'], 0.02
        )


def shares(
    drawn: SearchStrategy[Show], conditions: dict[str, Callable[[Show], Any]]
) -> dict[str, float]:
    """The share of 500 draws of `drawn` that meet each condition of
    `conditions`, by the name of the condition."""
    counts = dict.fromkeys(['draws', *conditions], 0)

    @SHARE
    @given(drawn)
    def count(show: Show) -> None:
        counts['draws'] += 1
        for name, condition in conditions.items():
            counts[name] += bool(condition(show))

    count()
    return {name: counts[name] / counts['draws'] for name in conditions}


class DeparturesTests(TestCase):
    """Tests for tests.property.strategies.departures, through
    held_show_inputs, neighbours, faults, and missing_keys, over 500
    draws."""

    def test_departures(t) -> None:
        drawn = (
            held_show_inputs()
            .flatmap(neighbours)
            .flatmap(faults)
            .flatmap(missing_keys)
            .flatmap(departures)
        )
        conditions = {
            'no departure, or 1 alone of a free number, late date at most': (
                lambda show: (
                    not show.departures
                    or (
                        len(show.departures) == 1
                        and show.faults <= {'late date'}
                        and not (show.arrivals or show.moved or show.neighbour)
                        and show.departures[0].number
                        not in {episode.number for episode in show.kept}
                    )
                )
            ),
            'a departure from a folder with kept videos': lambda show: (
                show.departures and show.kept
            ),
        }

        ret = shares(drawn, conditions)

        t.assertEqual(
            ret[
                'no departure, or 1 alone of a free number, late date at most'
            ],
            1,
        )
        t.assertGreaterEqual(
            ret['a departure from a folder with kept videos'], 0.02
        )


class FaultPairsTests(TestCase):
    """Tests for tests.property.strategies.fault_pairs, through
    held_show_inputs, old_keys, and faults, over 500 draws."""

    def test_fault_pairs(t) -> None:
        drawn = (
            held_show_inputs()
            .flatmap(old_keys)
            .flatmap(faults)
            .flatmap(fault_pairs)
        )
        conditions = {
            'each fault of FAULTS': lambda show: (
                show.faults <= {'late date', 'left out'}
            ),
            'both faults beside a kept CRC32 value and a remove rule': (
                lambda show: (
                    show.faults == {'late date', 'left out'}
                    and len(show.kept) > 1
                    and show.old_keys != 'range'
                    and any(episode.crc32 for episode in show.kept)
                    and (show.arrivals or show.moved)
                )
            ),
        }

        ret = shares(drawn, conditions)

        t.assertEqual(ret['each fault of FAULTS'], 1)
        t.assertGreaterEqual(
            ret['both faults beside a kept CRC32 value and a remove rule'],
            0.05,
        )


class KeptNeighboursTests(TestCase):
    """Tests for tests.property.strategies.kept_neighbours, through
    held_show_inputs, neighbours, and faults, over 500 draws."""

    def test_kept_neighbours(t) -> None:
        drawn = (
            held_show_inputs()
            .flatmap(neighbours)
            .flatmap(faults)
            .flatmap(kept_neighbours)
        )
        conditions = {
            'each neighbour that keeps its entries beside 2 test dates': (
                lambda show: (
                    show.neighbour is None
                    or not show.neighbour.kept
                    or (
                        two_dates(show)
                        and show.verified < show.neighbour.verified
                        and not (show.arrivals or show.moved or show.faults)
                    )
                )
            ),
            'kept values of 2 old files under 2 test dates': lambda show: (
                show.neighbour is not None and show.neighbour.kept
            ),
        }

        ret = shares(drawn, conditions)

        t.assertEqual(
            ret['each neighbour that keeps its entries beside 2 test dates'], 1
        )
        t.assertGreaterEqual(
            ret['kept values of 2 old files under 2 test dates'], 0.05
        )


class NeighbourTests(TestCase):
    """Unit tests for tests.property.strategies.Neighbour."""

    def test_paths(t) -> None:
        ret = STAYING.paths
        t.assertEqual(ret, [NEIGHBOUR_VIDEO])

    def test_stay_paths(t) -> None:
        ret = STAYING.stay_paths
        t.assertEqual(ret, [STAY])

    def test_names(t) -> None:
        ret = STAYING.names
        t.assertEqual(ret, ['qq.s01e03.jj.mkv', 'qq.s01e05.kk.mkv'])

    def test_info_path(t) -> None:
        ret = NEIGHBOUR.info_path
        t.assertEqual(ret, 'shows/qq/INFO.yaml')

    def test_info(t) -> None:
        cases = {
            'CRC32 values with a test date': (NEIGHBOUR, NEIGHBOUR_INFO),
            'CRC32 values without a test date': (
                NEIGHBOUR._replace(verified=''),
                NEIGHBOUR_INFO.replace('crc32_verified: 2000-06-15\n', ''),
            ),
            'a stay and a TMDb id': (STAYING, STAYING_INFO),
            'no CRC32 value': (
                NEIGHBOUR._replace(videos=(Episode(3, 'jj', group='HH'),)),
                'files:\n  qq.s01e03.jj.mkv:\n    group: HH\n',
            ),
        }
        for name, (neighbour, text) in cases.items():
            with t.subTest(name):
                ret = neighbour.info
                t.assertEqual(ret, text)


class FaultsTests(TestCase):
    """Tests for tests.property.strategies.faults, through
    held_show_inputs."""

    def test_faults(t) -> None:
        drawn = held_show_inputs().flatmap(faults)
        with t.subTest('each fault of FAULTS'), t.assertRaises(NoSuchExample):
            find(
                drawn,
                lambda show: show.faults - {'late date', 'left out'},
                settings=settings(),
            )

        # 1 test per strategy: first the bound of each draw, then the
        # reach of each shape.
        conditions = {
            'no fault': lambda show: not show.faults,
            'the fault late date beside a CRC32 value': lambda show: (
                'late date' in show.faults and old_crc32(show)
            ),
            'the fault left out beside a remove rule': lambda show: (
                'left out' in show.faults and (show.arrivals or show.moved)
            ),
            '2 faults': lambda show: len(show.faults) == 2,
        }
        for name, condition in conditions.items():
            with t.subTest(name):
                find(drawn, condition, settings=REACH)


class ParityInputsTests(TestCase):
    """Tests for tests.property.strategies.parity_inputs: a sub-case passes
    when `find` draws a show that holds the parts that it names."""

    def test_parity_inputs(t) -> None:
        conditions = {
            'a failed row beside a fault': lambda show: (
                show.faults and 'mismatch' in results(show)
            ),
            'a neighbour beside kept entries under 1 range key': lambda show: (
                show.neighbour is not None and show.old_keys == 'range'
            ),
            'a rule group beside a neighbour': lambda show: (
                show.rule_group and show.neighbour is not None
            ),
            'an old CRC32 value tested on the date of the run, no fault': (
                lambda show: (
                    not show.faults
                    and show.verified == '2001-02-03'
                    and old_crc32(show)
                )
            ),
            'a rule group beside a moved video, no fault': lambda show: (
                not show.faults and show.rule_group and show.moved
            ),
            'a stay of a neighbour': lambda show: (
                show.neighbour is not None and show.neighbour.stays
            ),
            'the TMDb ids of the show and of its neighbour': lambda show: (
                show.tmdb is not None
                and show.neighbour is not None
                and show.neighbour.tmdb is not None
            ),
            'a passed row of an old neighbour CRC32 value': lambda show: (
                show.neighbour is not None
                and any(
                    episode.crc32 and episode.result == 'ok'
                    for episode in show.neighbour.videos
                )
            ),
        }
        for name, condition in conditions.items():
            with t.subTest(name):
                # The search takes a fixed seed, because a random search
                # can miss the rare show in which the show and its
                # neighbour each hold a TMDb id.
                find(
                    parity_inputs(),
                    condition,
                    settings=settings(REACH, derandomize=True),
                )

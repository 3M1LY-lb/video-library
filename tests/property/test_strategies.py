"""Tests of the strategies of the property suite: each drawn input has the
shape that `tests.property.strategies` states."""

import re
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from hypothesis import find, given
from hypothesis.errors import NoSuchExample

from tests.cli.test_cli import STREAM_HEADER, tree_bytes
from tests.property.strategies import (
    Episode,
    Show,
    arrival_inputs,
    carry_inputs,
    held_show_inputs,
    names,
    plan_options,
    shows,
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
    arrivals=(Episode(102, 'vz.jj', True),),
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

    def test_info(t) -> None:
        cases = {
            'kept videos': (SHOW, INFO),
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

    def test_crc32_table(t) -> None:
        cases = {
            'no CRC32 tag': (SHOW, ''),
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
            'arrivals only': (SHOW._replace(kept=()), [ARRIVAL_RULE]),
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

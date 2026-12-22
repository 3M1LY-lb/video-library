"""Tests of the strategies of the property suite: each drawn input has the
shape that `tests.property.strategies` states."""

import re
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from hypothesis import given

from tests.cli.test_cli import STREAM_HEADER, tree_bytes
from tests.property.strategies import (
    Episode,
    Show,
    arrival_inputs,
    held_show_inputs,
    names,
    plan_options,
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
        arrivals = [episode.number for episode in show.arrivals]
        numbers = kept + arrivals

        t.assertIn(len(kept), range(1, 4))
        t.assertIn(len(arrivals), range(3))
        t.assertCountEqual(set(numbers), numbers)
        t.assertLessEqual(set(kept), set(range(1, 100)))
        t.assertLessEqual(set(arrivals), set(range(1, 121)))


class ArrivalInputsTests(TestCase):
    """Property tests for tests.property.strategies.arrival_inputs."""

    @given(arrival_inputs())
    def test_arrival_inputs(t, show: Show) -> None:
        numbers = [episode.number for episode in show.arrivals]

        t.assertEqual(show.kept, ())
        t.assertIn(len(numbers), range(1, 4))
        t.assertCountEqual(set(numbers), numbers)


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
        ret = SHOW.drive
        t.assertEqual(
            ret,
            {
                KEPT: bytes([1]) * 10,
                ARRIVAL: bytes([102]) * 10,
                'shows/jk.qv/INFO.yaml': INFO.encode(),
            },
        )

    def test_info(t) -> None:
        ret = SHOW.info
        t.assertEqual(ret, INFO)

    def test_streams(t) -> None:
        ret = SHOW.streams
        t.assertEqual(ret, STREAMS)

    def test_catalog(t) -> None:
        cases = {
            'kept and arrivals': (
                SHOW,
                [REMOVE_RULE, KEEP_RULE, ARRIVAL_RULE],
            ),
            'kept only': (SHOW._replace(arrivals=()), [KEEP_RULE]),
            'arrivals only': (SHOW._replace(kept=()), [ARRIVAL_RULE]),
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

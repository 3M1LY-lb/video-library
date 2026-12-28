"""End-to-end test: the trial of tests/examples/README.md on a copy of the
example library, in a temporary folder."""

import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from shutil import copyfile, copytree
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tests.cli.test_cli import listing_of, run, tree_bytes

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / 'tests' / 'examples'
FILM_A_INFO = 'movies/film.a.2001/INFO.yaml'
# The rule that settles the ruling of the subtitle without a language.
SUBTITLE_RULE = """\
[[rule]]
match = '^in/Show[.]X[.]S01E01[.]Pilot[.]720p-GRP[.]srt$'
show = 'show.x'
regular_seasons = 2
language = 'en'

"""
PLAN_1 = (
    'plan', '--listing', 'listing1.tsv', '--streams', 'inputs/streams.tsv',
    '--damage', 'inputs/damage.tsv', '--crc32', 'inputs/crc32.tsv',
    '--texts', 'texts1', '--verified-on', '2001-02-03',
)  # fmt: skip
DRIVE_1 = (
    '--listing', 'listing1.tsv', '--plan', 'plan1b/plan.tsv',
    '--root', 'library', '--journal', 'j1',
)  # fmt: skip
DRIVE_2 = (
    '--listing', 'tidy-y/listing.tsv', '--plan', 'plan2/plan.tsv',
    '--root', 'library', '--journal', 'j2',
)  # fmt: skip
# Each step: the line that the command prints when it passes, then the
# command.
LEG_1 = (
    ('files: 21',
     'inspect', 'scan', '--root', 'library', '--batch', 'batch1.json'),
    ('taken: tv 1001, 1 season, 3 episodes',
     'lookup', 'take', '--answer', 'answer.json', '--cache', 'cache'),
    ('rulings: 1',
     *PLAN_1, '--catalog', 'inputs/catalog.toml', '--out', 'plan1'),
    ('rulings: 0', *PLAN_1, '--catalog', 'catalog1.toml', '--out', 'plan1b'),
    ('check passed: 30 rows',
     'check', '--listing', 'listing1.tsv', '--plan', 'plan1b/plan.tsv',
     '--catalog', 'catalog1.toml'),
    ('preflight passed: 23 steps',
     'preflight', *DRIVE_1, '--catalog', 'catalog1.toml'),
    ('dry run: 38 steps, nothing changed',
     'apply', *DRIVE_1, '--catalog', 'catalog1.toml'),
    ('run done: 38 steps',
     'apply', *DRIVE_1, '--catalog', 'catalog1.toml', '--real'),
    ('verify passed: 23 rows', 'verify', *DRIVE_1),
    ('files: 27',
     'inspect', 'scan', '--root', 'library', '--batch', 'batch2.json'),
    ('rulings: 1',
     'tidy', 'shows/show.y', '--batch', 'batch2.json', '--cache', 'cache',
     '--out', 'tidy-y'),
)  # fmt: skip
LEG_2 = (
    ('rulings: 0',
     'plan', '--listing', 'tidy-y/listing.tsv',
     '--streams', 'tidy-y/no-streams.tsv', '--damage', 'tidy-y/no-damage.tsv',
     '--crc32', 'tidy-y/no-crc32.tsv', '--texts', 'texts2',
     '--catalog', 'tidy-y/catalog.toml', '--verified-on', '2001-02-03',
     '--out', 'plan2'),
    ('check passed: 8 rows',
     'check', '--listing', 'tidy-y/listing.tsv', '--plan', 'plan2/plan.tsv',
     '--catalog', 'tidy-y/catalog.toml'),
    ('preflight passed: 5 steps',
     'preflight', *DRIVE_2, '--catalog', 'tidy-y/catalog.toml'),
    ('run done: 8 steps',
     'apply', *DRIVE_2, '--catalog', 'tidy-y/catalog.toml', '--real'),
    ('verify passed: 5 rows', 'verify', *DRIVE_2),
)  # fmt: skip
UNDO = (
    ('undo done: 8 steps', 'undo', *DRIVE_2, '--real'),
    ('undo done: 38 steps', 'undo', *DRIVE_1, '--real'),
)


class ExampleLibraryTests(TestCase):
    """End-to-end tests for the trial of tests/examples/README.md."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.home = Path(folder.name) / 'home'
        t.home.mkdir()
        home = patch.dict(os.environ, {'HOME': str(t.home)})
        home.start()
        t.addCleanup(home.stop)
        t.copy = Path(folder.name) / 'examples'
        copytree(EXAMPLES, t.copy)
        t.library = t.copy / 'library'
        t.start = tree(t.library)
        t.start_bytes = tree_bytes(t.library)
        prepare_leg_1(t.copy)

    def test_trial(t) -> None:
        # Each command reads what the commands before it wrote, so the
        # trial runs one execute-assert cycle per command, in the order of
        # the guide.
        for good, *arguments in LEG_1:
            ret = run(*arguments, cwd=t.copy)
            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertIn(good, ret.stdout.splitlines(), arguments)

        prepare_leg_2(t.copy)
        for good, *arguments in LEG_2:
            ret = run(*arguments, cwd=t.copy)
            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertIn(good, ret.stdout.splitlines(), arguments)

        end = tree(t.library)
        expected = (t.copy / 'expected-tree.txt').read_text().splitlines()
        t.assertEqual(end, expected)

        # The CRC32 value that kept_entries keeps for the held copy, and
        # the value of the arrival copy.
        info = (t.library / FILM_A_INFO).read_text().splitlines()
        t.assertIn("  film.a.2001.mkv: '00000000'", info)
        t.assertIn("  film.a.2001.extended.mkv: '00000000'", info)

        for good, *arguments in UNDO:
            ret = run(*arguments, cwd=t.copy)
            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertIn(good, ret.stdout.splitlines(), arguments)

        back = tree(t.library)
        back_bytes = tree_bytes(t.library)
        t.assertEqual(back, t.start)
        t.assertEqual(back_bytes, t.start_bytes)
        t.assertEqual(list(t.home.iterdir()), [])


def tree(library: Path) -> list[str]:
    """Return the path of each file and folder below `library`, sorted as
    `LC_ALL=C sort` sorts them."""
    return sorted(path.relative_to(library).as_posix()
                  for path in library.rglob('*'))  # fmt: skip


def prepare_leg_1(copy: Path) -> None:
    """Write the inputs of leg 1 into `copy`, as steps 2, 3, and 5 of the
    guide write them: the listing, the texts, the answer with a fresh
    `fetched`, and the catalog that settles the subtitle ruling."""
    library = copy / 'library'
    (copy / 'inputs' / 'streams.tsv').chmod(0o644)
    (copy / 'inputs' / 'crc32.tsv').chmod(0o644)
    (copy / 'listing1.tsv').write_text(listing_of(library))
    copy_texts(library, copy / 'texts1')
    fetched = datetime.now(UTC) - timedelta(days=1)
    answer = (copy / 'inputs' / 'answer-show-y.json').read_text()
    (copy / 'answer.json').write_text(
        answer.replace('FETCHED', fetched.strftime('%Y-%m-%dT%H:%M:%SZ'))
    )
    catalog = (copy / 'inputs' / 'catalog.toml').read_text()
    (copy / 'catalog1.toml').write_text(SUBTITLE_RULE + catalog)


def prepare_leg_2(copy: Path) -> None:
    """Write the inputs of leg 2 into `copy`, as step 9 of the guide writes
    them: the texts after leg 1, and an `outcome` under each
    `recommendation` of the tidy catalog."""
    copy_texts(copy / 'library', copy / 'texts2')
    catalog = copy / 'tidy-y' / 'catalog.toml'
    text = catalog.read_text()
    catalog.write_text(
        re.sub(r'^recommendation = (.*)$', r'\g<0>\noutcome = \1', text,
               flags=re.MULTILINE)
    )  # fmt: skip


def copy_texts(library: Path, texts: Path) -> None:
    """Copy each `.yaml` and `.nfo` file of `library` to the same path
    below `texts`."""
    for path in library.rglob('*'):
        if path.suffix in ('.yaml', '.nfo'):
            target = texts / path.relative_to(library)
            target.parent.mkdir(parents=True, exist_ok=True)
            copyfile(path, target)

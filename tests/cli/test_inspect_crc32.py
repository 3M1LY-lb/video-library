"""CLI tests for the video-library inspect crc32 command."""

import shlex
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.cli.test_cli import STREAM_HEADER, listing_of, run

FILM = 'in/film.one.[CBF43926].mkv'
SHOW = 'in/show.x.s01e01.[ABCD1234].mkv'
CATALOG = """
[[rule]]
match = '^in/film'
movie = 'film.one.2001'

[[rule]]
match = '^in/show'
show = 'show.x'
regular_seasons = 1
"""


class InspectCrc32CommandTests(TestCase):
    """CLI tests for the video-library inspect crc32 command."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.work = Path(folder.name).resolve() / 'the work'
        t.drive = t.work / 'drive'
        t.out = t.work / 'crc32.tsv'
        (t.drive / 'in').mkdir(parents=True)
        for path in (FILM, SHOW):
            # The CRC32 value of these 9 digits is CBF43926.
            (t.drive / path).write_text('123456789')
        t.listing = t.work / 'listing.tsv'
        t.listing.write_text(listing_of(t.drive))

    def test_writes_the_table_that_plan_reads(t) -> None:
        batch = t.work / 'batch.json'
        (t.work / 'streams.tsv').write_text(f'{STREAM_HEADER}\n')
        (t.work / 'streams.tsv').chmod(0o600)
        (t.work / 'damage.tsv').write_text('')
        (t.work / 'catalog.toml').write_text(CATALOG)
        (t.work / 'texts').mkdir()
        run('inspect', 'scan', '--root', str(t.drive), '--batch', str(batch))
        before = date.today().isoformat()

        ret = run(
            'inspect', 'crc32', '--batch', str(batch), '--out', str(t.out)
        )

        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
        *lines, last = ret.stdout.splitlines()
        t.assertEqual(
            lines,
            [
                f"root: '{t.drive}'",
                'videos: 2; tested before: 0; to read: 2',
                f"mismatch: '{SHOW}'",
                f"crc32 file written to '{t.out}'",
                'rows: 2',
                'tested: 2; ok: 1; differ: 1; not read: 0',
            ],
        )
        words = shlex.split(last.removeprefix('options of plan: '))
        t.assertEqual(words[0], f'--crc32={t.out}')
        t.assertIn(
            words[1],
            [
                f'--verified-on={day}'
                for day in (before, date.today().isoformat())
            ],
        )
        planned = run(
            'plan', '--batch', str(batch), *words,
            '--streams', str(t.work / 'streams.tsv'),
            '--damage', str(t.work / 'damage.tsv'),
            '--texts', str(t.work / 'texts'),
            '--catalog', str(t.work / 'catalog.toml'),
            '--out', str(t.work / 'plan'),
        )  # fmt: skip
        t.assertEqual(planned.returncode, 0, planned.stdout + planned.stderr)
        preview = t.work / 'plan/preview'
        film = (preview / 'movies/film.one.2001/INFO.yaml').read_text()
        t.assertIn("film.one.2001.mkv: 'CBF43926'\n", film)
        t.assertIn(f'crc32_{words[1][2:].replace("-on=", ": ")}', film)
        show = (preview / 'shows/show.x/INFO.yaml').read_text()
        t.assertNotIn('crc32_verified: ', show)

    def test_names_the_rows_of_an_earlier_run(t) -> None:
        words = [
            'inspect', 'crc32', '--listing', str(t.listing), '--root',
            str(t.drive), '--out', str(t.out),
        ]  # fmt: skip
        run(*words)

        ret = run(*words)

        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
        *_, note, last = ret.stdout.splitlines()
        t.assertEqual(
            note,
            'note: rows of an earlier run: 2; --verified-on gives them the '
            'date of this run; a new --out tests each video',
        )
        t.assertRegex(last, '^options of plan: ')

    def test_returns_1_after_a_video_without_a_row(t) -> None:
        (t.drive / FILM).unlink()

        ret = run(
            'inspect', 'crc32', '--listing', str(t.listing), '--root',
            str(t.drive), '--out', str(t.out),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertIn(f"not read: '{FILM}': missing\n", ret.stdout)
        t.assertIn('tested: 1; ok: 0; differ: 1; not read: 1\n', ret.stdout)
        t.assertIn('\noptions of plan: ', ret.stdout)

    def test_stops_without_a_traceback(t) -> None:
        for label, options, line in (
            (
                'no root',
                [],
                'no root in the save file; give --root <folder>',
            ),
            (
                'a root that is missing',
                ['--root', str(t.work / 'none')],
                f"[Errno 2] No such file or directory: '{t.work / 'none'}'",
            ),
        ):
            with t.subTest(label):
                ret = run(
                    'inspect', 'crc32', '--listing', str(t.listing),
                    '--out', str(t.out), *options,
                )  # fmt: skip

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(ret.stdout, f'inspect stopped: {line}\n')
                t.assertFalse(t.out.exists())

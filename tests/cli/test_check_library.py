"""CLI tests for the option `--library` of `check`."""

from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.cli.test_cli import run


class CheckLibraryTests(TestCase):
    """CLI tests for video-library check --library."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)
        t.listing = t.base / 'listing.tsv'
        t.listing.write_text('f\t9\tstaging/Show.X.S01E02.B.mkv\n')
        t.plan = t.base / 'plan.tsv'
        t.plan.write_text(
            'move\tstaging/Show.X.S01E02.B.mkv\t'
            'shows/show.x/show.x.s01e002.b.mkv\t\n'
        )
        t.library = t.base / 'library.json'

    def check(t, *options: str) -> CompletedProcess[str]:
        """Run check on the listing and the plan with `options`."""
        return run(
            'check', '--listing', str(t.listing), '--plan', str(t.plan),
            *options,
        )  # fmt: skip

    def test_counts_a_video_of_the_library(t) -> None:
        library = str(t.library)
        table = t.base / 'library.tsv'
        table.write_text(
            'f\t9\tshows/show.x/INFO.yaml\n'
            'f\t9\tshows/show.x/show.x.s01e01.a.mkv\n'
        )
        imported = run(
            'inspect', 'import', '--listing', str(table), '--batch', library
        )
        t.assertEqual(imported.returncode, 0, imported.stdout)

        with t.subTest('passes the plan without the option'):
            ret = t.check()

            t.assertEqual(ret.returncode, 0, ret.stdout)
            t.assertIn('check passed: 1 row\n', ret.stdout)

        with t.subTest('refuses the 2 widths with the option'):
            ret = t.check('--library', library)

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertIn(
                'episode numbers of 2 and 3 digits in shows/show.x: '
                'show.x.s01e01.a.mkv, show.x.s01e002.b.mkv',
                ret.stdout,
            )

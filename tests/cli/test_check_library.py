"""CLI tests for the option `--library`."""

from json import dumps
from os import mkfifo
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.cli.test_cli import run


def document(*paths: str, **more: object) -> str:
    """Return the text of a save file that lists `paths`, with the members
    `more`."""
    entries = [
        {'path': path, 'kind': 'f', 'size': 9, 'mtime_ns': None, 'facts': {}}
        for path in paths
    ]
    return dumps(
        {
            'format': 'video-library-batch',
            'version': 1,
            'root': None,
            'state': {},
            'files': entries,
            **more,
        }
    )


class CheckLibraryTests(TestCase):
    """CLI tests for --library of check and of the drive commands."""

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
        t.root = t.base / 'drive'
        t.journal = t.base / 'journal.tsv'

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
                '"show.x.s01e01.a.mkv", show.x.s01e002.b.mkv',
                ret.stdout,
            )

    def test_prints_the_count_of_the_library_videos(t) -> None:
        for name, paths, count in (
            ('a video of the folder', ['shows/show.x/show.x.s01e001.a.mkv'],
             '1 video read, 1 counted'),
            ('videos of other folders',
             ['shows/show.y/show.y.s01e01.mkv', 'movies/z.2001/z.2001.mkv'],
             '2 videos read, 0 counted'),
        ):  # fmt: skip
            with t.subTest(name):
                t.library.write_text(document(*paths))

                ret = t.check('--library', str(t.library))

                t.assertEqual(ret.returncode, 0, ret.stdout)
                t.assertIn(
                    f'note: --library: {count} beside the plan\n', ret.stdout
                )

    def test_refuses_a_save_file_without_a_library(t) -> None:
        for name, paths in (
            ('the new files alone', ['staging/Show.X.S01E02.B.mkv']),
            ('the files of shows/', ['show.x/show.x.s01e01.a.mkv']),
            ('the folder above', ['drive/shows/show.x/show.x.s01e01.a.mkv']),
            ('a file with the name shows', ['shows']),
            ('no file', []),
        ):
            with t.subTest(name):
                t.library.write_text(document(*paths))

                ret = t.check('--library', str(t.library))

                t.assert_refused(ret, 'no file below shows/ or movies/')

    def test_names_the_option_and_the_file_at_a_refusal(t) -> None:
        for name, text, reason in (
            ('text that is not JSON', '{', 'not JSON'),
            ('an unknown member', document(more=1), 'unknown member more'),
            ('2 entries of 1 path', document('a.mkv', 'a.mkv'),
             'path listed 2 times: a.mkv'),
            ('an absolute path', document('/a.mkv'), '/a.mkv'),
            ('a path with ..', document('shows/../a.mkv'), 'shows/../a.mkv'),
            ('a control character', document('a\x1b.mkv'), 'a\\x1b.mkv'),
        ):  # fmt: skip
            with t.subTest(name):
                t.library.write_text(text)

                ret = t.check('--library', str(t.library))

                t.assert_refused(ret, reason)

        with t.subTest('a missing file'):
            t.library.unlink()
            ret = t.check('--library', str(t.library))
            t.assert_refused(ret, 'No such file or directory')

        with t.subTest('a folder'):
            t.library.mkdir()
            ret = t.check('--library', str(t.library))
            t.assert_refused(ret, 'not a regular file')

        with t.subTest('a FIFO'):
            t.library = t.base / 'fifo.json'
            mkfifo(t.library)

            ret = t.check('--library', str(t.library))

            t.assert_refused(ret, 'not a regular file')

    def test_a_drive_command_refuses_2_widths(t) -> None:
        t.fill_drive('shows/show.x/show.x.s01e01.a.mkv')
        before = sorted(t.root.rglob('*'))

        for command in (
            ['preflight'], ['apply', '--real'], ['delete', '--real'],
        ):  # fmt: skip
            with t.subTest(' '.join(command)):
                ret = t.drive(*command)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertIn(
                    'episode numbers of 2 and 3 digits in shows/show.x: ',
                    ret.stdout,
                )
                t.assertIn('check failed: 1 problem\n', ret.stdout)
                t.assertEqual(sorted(t.root.rglob('*')), before)
                t.assertFalse(t.journal.exists())

    def fill_drive(t, video: str) -> None:
        """Put the new file and the library video `video` on the drive, and
        write a save file that lists the video."""
        for path in ('staging/Show.X.S01E02.B.mkv', video):
            file = t.root / path
            file.parent.mkdir(parents=True)
            file.write_bytes(b'x' * 9)
        t.library.write_text(document(video))

    def drive(t, *command: str) -> CompletedProcess[str]:
        """Run a drive command with the save file of the library."""
        return run(
            *command, '--listing', str(t.listing), '--plan', str(t.plan),
            '--root', str(t.root), '--journal', str(t.journal),
            '--library', str(t.library),
        )  # fmt: skip

    def test_preflight_passes_1_width(t) -> None:
        t.fill_drive('shows/show.x/show.x.s01e001.a.mkv')

        ret = t.drive('preflight')

        t.assertEqual(ret.returncode, 0, ret.stderr)
        t.assertIn('note: --library: 1 video read, 1 counted', ret.stdout)
        t.assertIn('preflight passed: 1 step\n', ret.stdout)

    def test_a_second_apply_passes_with_the_same_save_file(t) -> None:
        t.fill_drive('shows/show.x/show.x.s01e001.a.mkv')

        first = t.drive('apply', '--real')
        second = t.drive('apply', '--real')

        t.assertEqual(first.returncode, 0, first.stderr)
        t.assertEqual(second.returncode, 0, second.stdout)
        t.assertNotIn('done before', first.stdout)
        t.assertIn('done before', second.stdout)

    def test_a_second_library_stops(t) -> None:
        t.fill_drive('shows/show.x/show.x.s01e001.a.mkv')
        before = sorted(t.root.rglob('*'))
        option = ['--library', str(t.library)]

        for name, method, arguments in (
            ('check', t.check, option),
            ('preflight', t.drive, ['preflight']),
            ('apply', t.drive, ['apply', '--real']),
            ('delete', t.drive, ['delete', '--real']),
        ):
            with t.subTest(name):
                ret = method(*arguments, *option)

                t.assertEqual(ret.returncode, 2, ret.stdout)
                t.assertEqual(ret.stdout, '')
                t.assertEqual(
                    ret.stderr.splitlines()[-1],
                    f'video-library {name}: error: argument --library: '
                    'given more than once; give the option 1 time',
                )
                t.assertEqual(sorted(t.root.rglob('*')), before)
                t.assertFalse(t.journal.exists())

    def assert_refused(t, ret: CompletedProcess[str], reason: str) -> None:
        """Assert that check stops with 1 line that names the option, the
        save file and `reason`."""
        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertRegex(ret.stdout, r'\Acheck stopped: --library: .*\n\Z')
        t.assertIn(t.library.name, ret.stdout)
        t.assertIn(reason, ret.stdout)

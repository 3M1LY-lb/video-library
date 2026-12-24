"""CLI tests for the video-library inspect streams command."""

import subprocess
import sys
from pathlib import Path
from signal import SIGINT
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.cli.test_cli import run
from tests.integration.test_stream_reader import (
    PYTHON,
    WITH_PYTHON,
    needs_sandbox,
)

SRC = Path(__file__).resolve().parents[2] / 'src'
# The sandbox holds no Python. This driver adds the 1 bind that a fake
# reader in Python needs, then runs the command as it stands. A test run in
# the background of a shell ignores SIGINT, so the driver sets its handler.
DRIVER = f"""
import signal, sys
signal.signal(signal.SIGINT, signal.default_int_handler)
sys.path.insert(0, {str(SRC)!r})
from video_library import cli, stream_reader
stream_reader._COMMAND = {WITH_PYTHON!r}
sys.exit(cli.main())
"""
# This part of the driver fails the first read of a video by the tool.
READ_ERROR = """
import errno, os
def fail(*_):
    raise OSError(errno.EIO, os.strerror(errno.EIO))
os.pread = fail
"""
READER = f"""#!{PYTHON} -I
import json, sys, time
if sys.argv[1] == '--Version':
    sys.exit(print('MediaInfoLib - v24.01'))
data = open(sys.argv[2], 'rb').read()
if data in BROKEN:
    sys.exit(1)
if data == b'slow':
    time.sleep(60)
general = {{'@type': 'General', 'FileSize': str(len(data))}}
video = {{'@type': 'Video', 'Format': 'HEVC', 'Width': '1920',
         'Height': '1080', 'BitDepth': '10'}}
audio = {{'@type': 'Audio', 'Format': 'AAC', 'Channels': '2',
         'Language': 'en', 'Title': 'x\\ty | z'}}
tracks = [general]
if data != b'empty':
    tracks = [{{**general, 'Format': 'Matroska'}}, video, audio]
print(json.dumps({{'media': {{'@ref': sys.argv[2], 'track': tracks}}}}))
"""


@needs_sandbox
class InspectStreamsCommandTests(TestCase):
    """CLI tests for video-library inspect streams, with a fake reader in
    the real sandbox."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.folder = Path(folder.name)
        t.out = t.folder / 'streams.tsv'
        t.batch = t.folder / 'batch.json'
        t.reader = t.folder / 'mediainfo'
        t.answer()
        t.command = [
            sys.executable, '-I', '-c', DRIVER, 'inspect', 'streams',
            '--batch', str(t.batch), '--out', str(t.out),
            '--reader', str(t.reader),
        ]  # fmt: skip

    def answer(t, *broken: bytes) -> None:
        """Write a reader that fails for a video of the content `broken`."""
        t.reader.write_text(READER.replace('BROKEN', repr(broken)))
        t.reader.chmod(0o755)

    def write(t, **videos: str) -> None:
        """Write each video with its content, and the save file."""
        for name, content in videos.items():
            path = t.folder / f'drive/in/{name}.mkv'
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        scan = run(
            'inspect', 'scan', '--root', str(t.folder / 'drive'),
            '--batch', str(t.batch),
        )  # fmt: skip
        t.assertEqual(scan.returncode, 0, scan.stdout)

    def streams(t) -> subprocess.CompletedProcess[str]:
        """Run the command."""
        return subprocess.run(
            t.command, capture_output=True, text=True, check=False
        )

    def plan(t, *names: str) -> subprocess.CompletedProcess[str]:
        """Run `plan` with the table, for the videos `film`, `other`, and
        `names`."""
        (t.folder / 'texts').mkdir()
        (t.folder / 'damage.tsv').write_text('')
        (t.folder / 'crc32.tsv').write_text(
            'path\tsize\texpected\tactual\tresult\n'
        )
        (t.folder / 'catalog.toml').write_text(
            "[[rule]]\nmatch = '^in/film'\nmovie = 'film.one.2001'\n"
            "[[rule]]\nmatch = '^in/other'\nmovie = 'film.two.2001'\n"
            + ''.join(
                f"[[rule]]\nmatch = '^in/{name}'\nmovie = 'film.{name}.2001'\n"
                for name in names
            )
        )
        return run(
            'plan', '--batch', str(t.batch), '--streams', str(t.out),
            '--damage', str(t.folder / 'damage.tsv'),
            '--crc32', str(t.folder / 'crc32.tsv'),
            '--texts', str(t.folder / 'texts'),
            '--catalog', str(t.folder / 'catalog.toml'),
            '--verified-on', '2001-02-03', '--out', str(t.folder / 'plan'),
        )  # fmt: skip

    def test_writes_the_table_that_plan_reads(t) -> None:
        t.write(film='video', other='empty')

        ret = t.streams()

        t.assertEqual(
            (ret.returncode, ret.stdout, ret.stderr),
            (
                0,
                (
                    f'reader: {t.reader}, MediaInfoLib 24.01\n'
                    f'root: {t.folder}/drive\n'
                    'videos: 2; read before: 0; to read: 2\n'
                    'unreadable: in/other.mkv\n'
                    f'streams file written to {t.out}\n'
                    'rows: 2\n'
                ),
                '',
            ),
        )

        planned = t.plan()

        t.assertEqual(planned.returncode, 0, planned.stdout + planned.stderr)
        info = t.folder / 'plan/preview/movies/film.one.2001/INFO.yaml'
        t.assertIn('HEVC 10-bit', info.read_text())
        t.assertIn('AAC 2.0', info.read_text())
        rulings = (t.folder / 'plan/RULINGS.txt').read_text()
        t.assertIn('stream-unreadable', rulings)
        t.assertIn('in/other.mkv', rulings)

    def test_reads_a_failed_video_again(t) -> None:
        t.write(film='video', other='bad')
        t.answer(b'bad')
        with t.subTest('the first run names the failed video'):
            ret = t.streams()

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout.splitlines()[3:],
                [
                    (
                        'failed: the reader or its sandbox ended with an '
                        'error: in/other.mkv'
                    ),
                    f'streams file written to {t.out}',
                    'rows: 1',
                    (
                        'inspect stopped: 1 video without a row; run the '
                        'same command again to read it; if a read fails '
                        'again, play that video; plan runs without its row.'
                    ),
                ],
            )
        with t.subTest('the same command reads it'):
            t.answer()

            ret = t.streams()

            t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
            t.assertNotIn('failed:', ret.stdout)
            t.assertEqual(
                ret.stdout.splitlines()[2:],
                [
                    'videos: 2; read before: 1; to read: 1',
                    f'streams file written to {t.out}',
                    'rows: 2',
                ],
            )

    def test_plan_runs_without_the_row_of_a_damaged_video(t) -> None:
        t.write(film='video', other='bad')
        t.answer(b'bad')
        for label in ('the first run', 'the same command again'):
            with t.subTest(label):
                ret = t.streams()

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertRegex(ret.stdout, '; plan runs without its row.\n$')
        with t.subTest('plan with the table of the last run'):
            ret = t.plan()

            t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
            t.assertIn('INFO.yaml entry without a value for 1 ', ret.stdout)

    def test_plan_runs_without_the_row_of_a_read_error(t) -> None:
        t.write(film='video', other='empty', c='video', d='video')
        t.command[3] = DRIVER.replace('sys.exit(', f'{READ_ERROR}sys.exit(')
        for label in ('the first run', 'the same command again'):
            with t.subTest(label):
                ret = t.streams()

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertIn(
                    '\nfailed: Input/output error: in/other.mkv\n', ret.stdout
                )
                t.assertRegex(ret.stdout, '; plan runs without its row.\n$')
        with t.subTest('plan with the table of the last run'):
            ret = t.plan('c', 'd')

            t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
            t.assertIn('INFO.yaml entry without a value for 1 ', ret.stdout)

    def test_goes_on_after_3_videos_that_end_the_reader(t) -> None:
        t.write(a='bad', b='bad', c='bad', d='video', e='video')
        t.answer(b'bad')

        ret = t.streams()

        t.assertEqual((ret.returncode, ret.stderr), (1, ''))
        t.assertEqual(ret.stdout.count('failed: the reader or its '), 3)
        t.assertEqual(
            [
                line.partition('\t')[0]
                for line in t.out.read_text().splitlines()[1:]
            ],
            ['in/d.mkv', 'in/e.mkv'],
        )

    def test_saves_at_an_interrupt(t) -> None:
        t.write(a='empty', b='slow')
        with subprocess.Popen(
            t.command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True,
        ) as process:  # fmt: skip
            for line in process.stdout:
                if line.startswith('unreadable: '):
                    break
            process.send_signal(SIGINT)

            ret = process.communicate(timeout=30)

        t.assertEqual(
            ret,
            (
                (
                    'saved: 1 of 2\n'
                    'inspect stopped: an interrupt from the keyboard; run '
                    'the same command again to go on\n'
                ),
                '',
            ),
        )
        t.assertEqual(process.returncode, 1)
        t.assertEqual(len(t.out.read_text().splitlines()), 2)

    def test_stops_without_a_reader(t) -> None:
        t.write(film='video')
        for reader, stop in (
            (str(t.folder / 'none'), 'cannot open the reader program; '),
            ('mediainfo', 'the reader program is not an absolute path; '),
            ('/usr/bin/true', 'the reader program gives no version of '),
        ):
            with t.subTest(reader):
                ret = run(
                    'inspect', 'streams', '--batch', str(t.batch),
                    '--out', str(t.out), '--reader', reader,
                )  # fmt: skip

                t.assertEqual((ret.returncode, ret.stderr), (1, ''))
                t.assertTrue(
                    ret.stdout.startswith(f'inspect stopped: {stop}'),
                    ret.stdout,
                )
                t.assertFalse(t.out.exists())

import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

COMMAND = Path(__file__).resolve().parents[2] / 'bin' / 'media-library'
STREAM_HEADER = (
    'path\tsize\tcontainer\tduration_s\ttruncated\tvideo_format\t'
    'video_profile\twidth\theight\tbit_depth\thdr_format\ttransfer\t'
    'audio\tsubtitles\terror'
)
SHOW = 'Show.One.S01.1080p.WEB-DL.DDP5.1.x264-GRP[site]'
FILM = 'Film.Title.2001.1080p.BluRay.x264-MOV'
LISTING = [
    ('d', ''),
    ('d', SHOW),
    ('f', f'{SHOW}/Show.One.S01E01.First.Words.1080p.WEB-DL.x264-GRP.mkv'),
    ('f', f'{SHOW}/Show.One.S01E01.First.Words.1080p.WEB-DL.x264-GRP.en.srt'),
    ('f', f'{SHOW}/Show.One.S01E02.1080p.WEB-DL.x264-GRP.mkv'),
    ('f', f'{SHOW}/REKAKO.txt'),
    ('f', f'{SHOW}/release.nfo'),
    ('d', FILM),
    ('d', f'{FILM}/Subs'),
    ('f', f'{FILM}/{FILM}.mkv'),
    ('f', f'{FILM}/Subs/2_English.srt'),
    ('f', f'{FILM}/Subs/3_English.srt'),
    ('f', f'{FILM}/notes.txt'),
    ('d', 'Empty Folder'),
    ('f', '.0a1b2c.parts'),
]
STREAMS = [
    (f'{SHOW}/Show.One.S01E01.First.Words.1080p.WEB-DL.x264-GRP.mkv',
     'Matroska', 'AVC', '1920', '1080', '8', 'en:E-AC-3:6:'),
    (f'{SHOW}/Show.One.S01E02.1080p.WEB-DL.x264-GRP.mkv',
     'Matroska', 'AVC', '1920', '1080', '8', 'en:E-AC-3:6:'),
    (f'{FILM}/{FILM}.mkv', 'Matroska', 'HEVC', '1920', '800', '10',
     'en:AAC:2:'),
]  # fmt: skip
CATALOG = f"""
[[rule]]
match = '^Show\\.One\\.'
show = 'show.one'

[[rule]]
match = '^{FILM}/notes\\.txt$'
movie = 'film.title.2001'
readme = true
ruling = 'notes-case'

[[rule]]
match = '^Film\\.Title\\.'
movie = 'film.title.2001'

[[ruling]]
id = 'notes-case'
case = 'The notes file may hold release notes.'
options = ['a: make it the README.md.', 'b: remove it.']
recommendation = 'a'
"""


def write_drive(root: Path) -> dict[str, Path]:
    """Write the input files of an invented drive under `root`."""
    paths = {
        'listing': root / 'listing.tsv',
        'streams': root / 'streams.tsv',
        'damage': root / 'damage.tsv',
        'crc32': root / 'crc32.tsv',
        'catalog': root / 'catalog.toml',
        'texts': root / 'texts',
    }
    paths['listing'].write_text(
        ''.join(f'{kind}\t10\t{path}\n' for kind, path in LISTING)
    )
    stream_lines = [
        f'{path}\t10\t{container}\t60\t\t{video}\t\t{width}\t{height}\t'
        f'{depth}\t\t\t{audio}\t\t'
        for path, container, video, width, height, depth, audio in STREAMS
    ]
    paths['streams'].write_text('\n'.join([STREAM_HEADER, *stream_lines]))
    paths['damage'].write_text(
        f'{SHOW}/Show.One.S01E02.1080p.WEB-DL.x264-GRP.mkv\t10\tpath\t'
        '/x [compare.txt:1 TRUNCATED]\n'
    )
    paths['crc32'].write_text('path\tsize\texpected\tactual\tresult\n')
    paths['catalog'].write_text(CATALOG)
    notes = paths['texts'] / FILM / 'notes.txt'
    notes.parent.mkdir(parents=True)
    notes.write_text('Release notes\r\n')
    return paths


def run(*arguments: str) -> subprocess.CompletedProcess[str]:
    """Run the installed command with `arguments`."""
    return subprocess.run(
        [sys.executable, '-I', str(COMMAND), *arguments],
        capture_output=True,
        text=True,
        check=False,
    )


class PlanCommandTests(TestCase):
    """CLI tests for the media-library plan and check commands."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.root = Path(folder.name)
        t.inputs = write_drive(t.root)
        t.out = t.root / 'plan'
        t.plan_arguments = (
            'plan',
            '--listing', str(t.inputs['listing']),
            '--streams', str(t.inputs['streams']),
            '--damage', str(t.inputs['damage']),
            '--crc32', str(t.inputs['crc32']),
            '--texts', str(t.inputs['texts']),
            '--catalog', str(t.inputs['catalog']),
            '--verified-on', '2001-02-03',
            '--out', str(t.out),
        )  # fmt: skip

    def test_plan(t) -> None:
        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stderr)
        t.assertEqual(
            (t.out / 'plan.tsv').read_text().splitlines(),
            [
                'remove\t.0a1b2c.parts\t_removed/.0a1b2c.parts\t',
                f'move\t{FILM}/{FILM}.mkv\t'
                'movies/film.title.2001/film.title.2001.mkv\t',
                f'move\t{FILM}/Subs/2_English.srt\t'
                'movies/film.title.2001/film.title.2001.en.srt\t'
                'subtitles-film.title.2001',
                f'move\t{FILM}/Subs/3_English.srt\t'
                'movies/film.title.2001/film.title.2001.en.2.srt\t'
                'subtitles-film.title.2001',
                f'remove\t{FILM}/notes.txt\t_removed/{FILM}/notes.txt\t'
                'notes-case',
                f'remove\t{SHOW}/REKAKO.txt\t_removed/{SHOW}/REKAKO.txt\t',
                f'move\t{SHOW}/Show.One.S01E01.First.Words.1080p.WEB-DL'
                '.x264-GRP.en.srt\t'
                'shows/show.one/show.one.s01e01.first.words.en.srt\t',
                f'move\t{SHOW}/Show.One.S01E01.First.Words.1080p.WEB-DL'
                '.x264-GRP.mkv\t'
                'shows/show.one/show.one.s01e01.first.words.mkv\t',
                f'move\t{SHOW}/Show.One.S01E02.1080p.WEB-DL.x264-GRP.mkv\t'
                'shows/show.one/show.one.s01e02.mkv\t',
                f'remove\t{SHOW}/release.nfo\t_removed/{SHOW}/release.nfo\t',
                'create\t\tmovies/film.title.2001/INFO.yaml\t',
                'create\t\tmovies/film.title.2001/README.md\t',
                'create\t\tshows/show.one/INFO.yaml\t',
                f'rmdir\t{FILM}/Subs\t\t',
                'rmdir\tEmpty Folder\t\t',
                f'rmdir\t{FILM}\t\t',
                f'rmdir\t{SHOW}\t\t',
            ],
        )
        t.assertEqual(
            (t.out / 'preview/shows/show.one/INFO.yaml').read_text(),
            'files:\n'
            '  show.one.s01e01.first.words.mkv:\n'
            '    resolution: 1080p\n'
            '    source: WEB-DL\n'
            '    video: AVC\n'
            '    audio: E-AC-3 5.1\n'
            '    languages: en\n'
            '    group: GRP\n'
            '  show.one.s01e02.mkv:\n'
            '    resolution: 1080p\n'
            '    source: WEB-DL\n'
            '    video: AVC\n'
            '    audio: E-AC-3 5.1\n'
            '    languages: en\n'
            '    group: GRP\n'
            '    damaged: truncated\n',
        )
        t.assertEqual(
            (t.out / 'preview/movies/film.title.2001/README.md').read_text(),
            'Release notes\n',
        )
        t.assertIn('id: notes-case', (t.out / 'RULINGS.txt').read_text())
        t.assertIn(
            'fact: video\nold name says: AVC\nstream data says: HEVC 10-bit',
            (t.out / 'DISAGREEMENTS.txt').read_text(),
        )
        t.assertEqual((t.out / 'plan.tsv').stat().st_mode & 0o777, 0o664)

    def test_plan_again(t) -> None:
        run(*t.plan_arguments)
        first = {
            path.relative_to(t.out): path.read_bytes()
            for path in t.out.rglob('*')
                if path.is_file()
        }  # fmt: skip

        ret = run(*t.plan_arguments)

        second = {
            path.relative_to(t.out): path.read_bytes()
            for path in t.out.rglob('*')
                if path.is_file()
        }  # fmt: skip
        t.assertEqual(ret.returncode, 0, ret.stderr)
        t.assertEqual(second, first)

    def test_check(t) -> None:
        run(*t.plan_arguments)
        arguments = (
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(t.out / 'plan.tsv'),
        )  # fmt: skip

        with t.subTest('passes a plan that keeps every invariant'):
            ret = run(*arguments)
            t.assertEqual(ret.returncode, 0, ret.stdout)
            t.assertEqual(ret.stdout, 'check passed: 17 rows\n')

        with t.subTest('fails a plan that breaks an invariant'):
            with (t.out / 'plan.tsv').open('a') as table:
                table.write('move\tEmpty Folder/x.mkv\tshows/x/X.mkv\t\n')
            ret = run(*arguments)
            t.assertEqual(ret.returncode, 1)
            t.assertEqual(
                ret.stdout,
                'row for an unlisted file: Empty Folder/x.mkv\n'
                'name breaks the rules: shows/x/X.mkv\n'
                'not an episode name: shows/x/X.mkv\n'
                'folder Empty Folder is removed before a row inside it\n'
                'check failed: 4 problems\n',
            )

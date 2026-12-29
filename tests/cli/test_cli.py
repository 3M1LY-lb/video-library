import json
import os
import re
import shlex
import subprocess
import sys
import tomllib
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from shutil import rmtree
from tempfile import TemporaryDirectory
from typing import Any
from unittest import TestCase, skipIf
from unittest.mock import patch

from tests.integration.text_copies import list_copies

COMMAND = Path(__file__).resolve().parents[2] / 'bin' / 'video-library'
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
    ('f', f'{SHOW}/www.x.example.txt'),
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
regular_seasons = 1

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
# C0 without TAB and LF, DEL, C1, the bidi controls, and the line and
# paragraph separators. TAB separates the fields of plan.tsv.
RAW_CONTROL = re.compile(
    r'[\x00-\x08\x0b-\x1f\x7f-\x9f'
    r'\u061c\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069]'
)
# The line breaks of str.splitlines without LF and CR.
LINE_BREAKS = '\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029'


COLLECTION_LISTING = [
    ('d', ''),
    ('d', 'staging'),
    ('d', 'staging/film.one'),
    ('f', 'staging/film.one/film.one.mkv'),
    ('f', 'staging/film.one/film.one.nfo'),
    ('d', 'staging/film.two'),
    ('f', 'staging/film.two/film.two.mkv'),
]
COLLECTION_CATALOG = """
[[rule]]
match = '^staging/film[.]one/'
movie = 'film.one'
source = 'WEB-DL'
collection = 'x'
order = '010.0'

[[rule]]
match = '^staging/film[.]two/'
movie = 'film.two'
source = 'WEB-DL'
collection = 'x'
order = '020.0'
"""
UNORDERED_COLLECTION_CATALOG = """
[[rule]]
match = '^staging/film[.]one/'
movie = 'film.one'
source = 'WEB-DL'
collection = 'x'

[[rule]]
match = '^staging/film[.]two/'
movie = 'film.two'
source = 'WEB-DL'
collection = 'x'
"""
KODI_NFO = '<?xml version="1.0"?>\n<movie><title>Film One</title></movie>\n'
COPIES_LISTING = [
    ('d', ''),
    ('d', 'staging'),
    ('f', 'staging/a.mkv'),
    ('f', 'staging/b.mkv'),
    ('f', 'staging/hd.mkv'),
    ('f', 'staging/sd.mkv'),
]
# Two copies of each of two films of the collection x. Kodi stacks the
# labels a and b, and it does not stack the labels hd and sd.
COPIES_TABLE = (
    'move\tstaging/a.mkv\tmovies/x/010.0.film.one.2001/film.one.2001.a.mkv\t\n'
    'move\tstaging/b.mkv\tmovies/x/010.0.film.one.2001/film.one.2001.b.mkv\t\n'
    'create\t\tmovies/x/010.0.film.one.2001/INFO.yaml\t\n'
    'move\tstaging/hd.mkv\tmovies/x/020.0.film.two.2002/film.two.2002.hd.mkv\t\n'
    'move\tstaging/sd.mkv\tmovies/x/020.0.film.two.2002/film.two.2002.sd.mkv\t\n'
    'create\t\tmovies/x/020.0.film.two.2002/INFO.yaml\t\n'
    'rmdir\tstaging\t\t\n'
)
WIDTHS_LISTING = [
    'shows/show.one/s01/show.one.s01e01.first.mkv',
    'shows/show.two/s01/show.two.s01e01.first.mkv',
    'shows/show.two/s01/show.two.s01e002.second.mkv',
    'staging/b.mkv',
    'staging/c.mkv',
]
WIDTHS_TABLE = (
    'keep\tshows/show.one/s01/show.one.s01e01.first.mkv\t'
    'shows/show.one/s01/show.one.s01e01.first.mkv\t\n'
    'keep\tshows/show.two/s01/show.two.s01e01.first.mkv\t'
    'shows/show.two/s01/show.two.s01e01.first.mkv\t\n'
    'keep\tshows/show.two/s01/show.two.s01e002.second.mkv\t'
    'shows/show.two/s01/show.two.s01e002.second.mkv\t\n'
    'move\tstaging/b.mkv\t'
    'shows/show.one/s01/show.one.s01e002.second.mkv\t\n'
    'move\tstaging/c.mkv\t'
    'shows/show.one/s01/show.one.s01e100.last.mkv\t\n'
)

_COPIES_CATALOG = """
[[rule]]
match = '^staging/one/'
movie = 'film.one.2001'
label = '4k'

[[rule]]
match = '^staging/two/'
movie = 'film.one.2001'
label = 'cut'
"""
_LIBRARY_CATALOG = """
[[rule]]
match = '^movies/'
action = 'keep'

[[rule]]
match = '^arrivals/three/'
movie = 'film.three'
"""
_SHOW_CATALOG = """
[[rule]]
match = '^staging/'
show = 'some.show'
regular_seasons = 1
"""
_EPISODE = 'staging/Some.Show.S01E01.Pilot.720p.WEB-DL-GRP.mkv'
_UNMERGED_ACTORS = (
    _EPISODE,
    'staging/.actors/Some_Actor.jpg',
    'staging/Season 1/.actors/some_actor.jpg',
    'staging/.actors/Third_Actor.jpg',
    'staging/Season 1/.actors/Third_Actor.png',
)
_COVER_SHOW = """
[[rule]]
match = '^staging/'
show = 'cover.show'
regular_seasons = {seasons}
"""
_COVER_EXTRAS = """
[[rule]]
match = '^extra/'
show = 'cover.show'
regular_seasons = 1
extra = true
"""
_COVER_FILM = """
[[rule]]
match = '^staging/'
movie = 'cover.film.2001'
"""
_COVER_COPIES = """
[[rule]]
match = '^staging/a/'
show = 'cover.show'
regular_seasons = 1
label = 'en'

[[rule]]
match = '^staging/b/'
show = 'cover.show'
regular_seasons = 1
label = 'ja'

[[rule]]
match = '^staging/'
show = 'cover.show'
regular_seasons = 1

[[ruling]]
id = 'copies-cover.show.s01e01'
outcome = 'b: keep all copies'
"""
_COVER_CARRIED = """
[[rule]]
match = '^shows/a/INFO\\.yaml$'
action = 'remove'
kept_entries = ['a.s01e01.ep1.mkv']

[[rule]]
match = '^shows/a/'
show = 'b'
regular_seasons = 1
"""
_COVER_KEPT_RANGE = """
[[rule]]
match = '^shows/x/INFO\\.yaml$'
action = 'remove'
kept_entries = ['s01e01-s01e02']

[[rule]]
match = '^shows/x/x\\.s01e01\\.'
show = 'x'
regular_seasons = 1
label = 'en'

[[rule]]
match = '^shows/'
action = 'keep'

[[rule]]
match = '^staging/'
show = 'x'
regular_seasons = 1
label = 'ja'

[[ruling]]
id = 'copies-x.s01e01'
outcome = 'b: keep all files.'
"""
_COVER_KEPT_FILES = (
    'shows/x/INFO.yaml',
    'shows/x/x.s01e01.pilot.mkv',
    'shows/x/x.s01e02.second.mkv',
    'staging/Show.X.S01E01.Pilot.mkv',
)
_COVER_KEPT_INFO = 'files:\n  s01e01-s01e02:\n    group: OLD\n'
_COVER_KEPT_COPIES = """
[[rule]]
match = '^shows/x/INFO\\.yaml$'
action = 'remove'
kept_entries = ['s01e01-s01e02']

[[rule]]
match = '^shows/'
action = 'keep'

[[rule]]
match = '^staging/'
show = 'x'
regular_seasons = 1
"""
_COVER_KEPT_COPY_FILES = (
    'shows/x/INFO.yaml',
    'shows/x/x.s01e01.a.mkv',
    'shows/x/x.s01e01.b.mkv',
    'staging/Show.X.S01E02.Second.mkv',
)

# A library for `inspect texts`: the text files that `plan` reads, the other
# files, and the rules of a plan of both.
TEXT_FILES = {
    'shows/show.x/INFO.yaml': 'files:\n  show.x.s01e01:\n    group: GRP\n',
    'shows/show.x/tvshow.nfo': '<tvshow><title>Show X</title></tvshow>\n',
    'shows/show.x/s01/show.x.s01e01.en.srt': 'x\n',
    'shows/show.x/s01/show.x.s01e02.en.srt': '[Script Info]\n',
    'movies/film.one.2001/movie.nfo': '<movie><title>x</title></movie>\n',
}
TEXT_DRIVE = {
    'shows/show.x/s01/show.x.s01e01.mkv': 'x',
    'shows/show.x/s01/show.x.s01e02.mkv': 'x',
    'movies/film.one.2001/film.one.2001.mkv': 'x',
}
TEXT_CATALOG = """
[[rule]]
match = 'INFO[.]yaml$'
action = 'remove'

[[rule]]
match = '^shows/'
show = 'show.x'
regular_seasons = 1

[[rule]]
match = '^movies/film'
movie = 'film.one.2001'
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
    paths['streams'].chmod(0o600)
    paths['damage'].write_text(
        f'{SHOW}/Show.One.S01E02.1080p.WEB-DL.x264-GRP.mkv\t10\tpath\t'
        '/x [compare.txt:1 TRUNCATED]\n'
    )
    paths['crc32'].write_text('path\tsize\texpected\tactual\tresult\n')
    paths['crc32'].chmod(0o600)
    paths['catalog'].write_text(CATALOG)
    release = paths['texts'] / SHOW / 'release.nfo'
    release.parent.mkdir(parents=True)
    release.write_text('Notes of the release group.\n')
    notes = paths['texts'] / FILM / 'notes.txt'
    notes.parent.mkdir(parents=True)
    notes.write_text('Release notes\r\n')
    list_copies(paths['listing'], paths['texts'])
    return paths


def save_file_text(listing: list[tuple[str, str]]) -> str:
    """Return the JSON text of the save file of `listing`, with a size of 10
    for each entry."""
    return json.dumps(
        {
            'format': 'video-library-batch',
            'version': 1,
            'root': None,
            'state': {},
            'files': [
                {
                    'path': path,
                    'kind': kind,
                    'size': 10,
                    'mtime_ns': None,
                    'facts': {},
                }
                for kind, path in sorted(listing, key=lambda line: line[1])
                    if path
            ],
        }
    )  # fmt: skip


def tree_bytes(folder: Path) -> dict[str, bytes]:
    """Return the bytes of each file under `folder`, by its relative
    path."""
    return {
        str(path.relative_to(folder)): path.read_bytes()
        for path in sorted(folder.rglob('*'))
            if path.is_file()
    }  # fmt: skip


def listing_of(folder: Path) -> str:
    """Return a listing of `folder` from the `lstat` facts of each path
    under it: the kind, the size and the path per line."""
    return ''.join(
        f'{"d" if path.is_dir() else "f"}\t{path.lstat().st_size}\t'
        f'{path.relative_to(folder)}\n'
        for path in sorted(folder.rglob('*'))
    )


def drop_create_rows(table: Path, folder: str = '') -> None:
    """Take each create row of a path that starts with `folder` out of the
    plan table `table`."""
    table.write_text(
        ''.join(
            line
            for line in table.read_text().splitlines(keepends=True)
                if not line.startswith(f'create\t\t{folder}')
        )
    )  # fmt: skip


def run(
    *arguments: str, timeout: float | None = None, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    """Run the installed command with `arguments`, in the folder `cwd` when
    given. A run past `timeout` seconds raises `subprocess.TimeoutExpired`."""
    return subprocess.run(
        [sys.executable, '-I', str(COMMAND), *arguments],
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
        cwd=cwd,
    )


def _actor_listing(sizes: dict[str, int]) -> str:
    """Return the listing lines of the folders of the files `sizes`, then
    of each file with its size."""
    folders = {
        path.rsplit('/', depth)[0]
        for path in sizes
        for depth in range(1, path.count('/') + 1)
    }  # fmt: skip
    folder_lines = [f'd\t0\t{folder}\n' for folder in sorted(folders)]
    file_lines = [f'f\t{size}\t{path}\n' for path, size in sizes.items()]
    return ''.join([*folder_lines, *file_lines])


def _cover_episode(season: int, episode: int) -> str:
    """Return the staged path of one episode of the cover fixtures."""
    return (
        f'staging/Cover.Show.S{season:02}E{episode:02}.Ep{episode}'
        '.WEB-DL-GRP.mkv'
    )


_KEPT_SHOW_CATALOG = (
    "[[rule]]\nmatch = '^shows/x/'\nshow = 'x'\nregular_seasons = 1\n"
)
_KEPT_ENTRY_RULES = (
    "[[rule]]\nmatch = '^shows/x/INFO\\.yaml$'\naction = 'remove'\n"
    "kept_entries = ['x.s01e02.mkv']\n\n"
    "[[rule]]\nmatch = '^shows/x/x\\.s01e02\\.mkv$'\naction = 'keep'\n\n"
)


def _cover_check(
    inputs: dict[str, Path],
    plan_arguments: tuple[str, ...],
    out: Path,
    catalog: str,
    files: tuple[str, ...],
    hand: tuple[tuple[str, str], ...] = (),
) -> tuple[subprocess.CompletedProcess[str], subprocess.CompletedProcess[str]]:
    """Plan `files` under `catalog` into `out`, add a move row of each old
    and new path of `hand` to the listing and the plan table, and check the
    plan table."""
    inputs['damage'].write_text('')
    inputs['catalog'].write_text(catalog)
    inputs['listing'].write_text(''.join(f'f\t10\t{path}\n' for path in files))
    list_copies(inputs['listing'], inputs['texts'])
    planned = run(*plan_arguments[:-1], str(out))
    with (
        inputs['listing'].open('a') as listing,
        (out / 'plan.tsv').open('a') as table,
    ):
        for old, new in hand:
            listing.write(f'f\t10\t{old}\n')
            table.write(f'move\t{old}\t{new}\t\n')
    checked = run(
        'check',
        '--listing', str(inputs['listing']),
        '--plan', str(out / 'plan.tsv'),
    )  # fmt: skip
    return planned, checked


_FILM_STREAM_HEADER = (
    'path\tcontainer\tvideo_format\twidth\theight\tbit_depth\thdr_format\t'
    'audio\n'
)
_FILM_STREAM = '\tMatroska\tAVC\t1920\t1080\t8\t\tEnglish:AAC:2:\n'
_KEPT_COLLECTION = "[[rule]]\nmatch = '^movies/c/'\naction = 'keep'\n\n"
_FILM_RULE = (
    "[[rule]]\nmatch = '^in/f[.]2001[.]mkv$'\nmovie = 'f.2001'\n"
    "collection = 'c'\n"
)
_INFO_REWRITE = (
    "[[rule]]\nmatch = '^movies/c/INFO[.]yaml$'\naction = 'remove'\n"
    "kept_entries = ['c.x1.mkv', 'c.x2.mkv']\n\n"
)


def _write_films(inputs: dict[str, Path], listing: str, catalog: str) -> None:
    """Write `listing` and `catalog` into the drive of `inputs`, with one
    stream row per listed video and without a damage row."""
    inputs['listing'].write_text(listing)
    videos = [
        line.rpartition('\t')[2]
        for line in listing.splitlines()
            if line.endswith('.mkv')
    ]  # fmt: skip
    inputs['streams'].write_text(
        _FILM_STREAM_HEADER + ''.join(f'{v}{_FILM_STREAM}' for v in videos)
    )
    inputs['streams'].chmod(0o600)
    inputs['damage'].write_text('')
    inputs['catalog'].write_text(catalog)


def _write_kept_extras(
    inputs: dict[str, Path], video: str, rules: str
) -> None:
    """Write into the drive of `inputs` a collection `c` that keeps its
    `extras/` folder of 2 extras and rewrites its `INFO.yaml`, the video
    `in/<video>`, and `rules` above the rules of `c`."""
    _write_films(
        inputs,
        'd\t0\tin\nd\t0\tmovies\nd\t0\tmovies/c\nd\t0\tmovies/c/extras\n'
        'f\t100\tmovies/c/INFO.yaml\nf\t0\tmovies/c/extras/.nomedia\n'
        'f\t100\tmovies/c/extras/c.x1.mkv\n'
        f'f\t100\tmovies/c/extras/c.x2.mkv\nf\t100\tin/{video}\n',
        rules + _INFO_REWRITE + _KEPT_COLLECTION,
    )
    info = inputs['texts'] / 'movies/c/INFO.yaml'
    info.parent.mkdir(parents=True)
    info.write_text(
        'files:\n'
        '  c.x1.mkv:\n'
        '    resolution: 1080p\n'
        '    video: AVC\n'
        '    audio: AAC 2.0\n'
        '    languages: English\n'
        '    group: OLD\n'
        '  c.x2.mkv:\n'
        '    resolution: 1080p\n'
        '    video: AVC\n'
        '    audio: AAC 2.0\n'
        '    languages: English\n'
    )
    list_copies(inputs['listing'], inputs['texts'])


class PlanCommandTests(TestCase):
    """CLI tests for the video-library plan and check commands."""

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

    def test_verified_on(t) -> None:
        arguments = list(t.plan_arguments)
        arguments[arguments.index('2001-02-03')] = '20010203'

        ret = run(*arguments)

        t.assertEqual(ret.returncode, 2)
        t.assertIn(
            'argument --verified-on: no date of the calendar in the form '
            "2001-02-03: '20010203'; give the date of the CRC32 test in "
            'that form\n',
            ret.stderr,
        )
        t.assertFalse(t.out.exists())

    def test_plan_linked_preview(t) -> None:
        outside = t.root / 'outside'
        outside.mkdir()
        t.out.mkdir()
        (t.out / 'preview').symlink_to(outside)

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(
            ret.stdout,
            f'plan stopped: bad plan folder {t.out}: folder preview is a '
            'symbolic link; put the folder itself in place of the link\n',
        )
        t.assertEqual(ret.stderr, '')
        t.assertEqual(sorted(outside.iterdir()), [])

    def test_plan_stops_at_a_preview_without_a_plan(t) -> None:
        letter = t.out / 'preview' / 'letter.txt'
        letter.parent.mkdir(parents=True)
        letter.write_text('mine\n')

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(
            ret.stdout,
            f'plan stopped: bad plan folder {t.out}: a preview folder '
            'without plan.tsv; give a new folder, or remove the preview '
            'folder\n',
        )
        t.assertEqual(ret.stderr, '')
        t.assertEqual(sorted(t.out.rglob('*')), [letter.parent, letter])

    def test_plan_keeps_the_mode_of_a_folder_that_exists(t) -> None:
        t.out.mkdir()
        t.out.chmod(0o700)

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stderr)
        t.assertEqual(t.out.stat().st_mode & 0o777, 0o700)

    def test_plan(t) -> None:
        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stderr)
        t.assertEqual(
            (t.out / 'plan.tsv').read_text().splitlines(),
            [
                'remove\t.0a1b2c.parts\t_removed/.0a1b2c.parts\t',
                (
                    f'move\t{FILM}/{FILM}.mkv\t'
                    'movies/film.title.2001/film.title.2001.mkv\t'
                ),
                (
                    f'move\t{FILM}/Subs/2_English.srt\t'
                    'movies/film.title.2001/film.title.2001.en.srt\t'
                    'subtitles-film.title.2001'
                ),
                (
                    f'move\t{FILM}/Subs/3_English.srt\t'
                    'movies/film.title.2001/film.title.2001.en.2.srt\t'
                    'subtitles-film.title.2001'
                ),
                (
                    f'remove\t{FILM}/notes.txt\t_removed/{FILM}/notes.txt\t'
                    'notes-case'
                ),
                (
                    f'move\t{SHOW}/Show.One.S01E01.First.Words.1080p.WEB-DL'
                    '.x264-GRP.en.srt\t'
                    'shows/show.one/show.one.s01e01.first.words.en.srt\t'
                ),
                (
                    f'move\t{SHOW}/Show.One.S01E01.First.Words.1080p.WEB-DL'
                    '.x264-GRP.mkv\t'
                    'shows/show.one/show.one.s01e01.first.words.mkv\t'
                ),
                (
                    f'move\t{SHOW}/Show.One.S01E02.1080p.WEB-DL.x264-GRP.mkv\t'
                    'shows/show.one/show.one.s01e02.mkv\t'
                ),
                f'remove\t{SHOW}/release.nfo\t_removed/{SHOW}/release.nfo\t',
                (
                    f'remove\t{SHOW}/www.x.example.txt\t'
                    f'_removed/{SHOW}/www.x.example.txt\t'
                ),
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

    def test_plan_followers_in_place(t) -> None:
        stem = 'shows/show.x/show.x.s01e01.x'
        files = (
            f'{stem}.mkv',
            f'{stem}-thumb.jpg',
            f'{stem}.en.srt',
            f'{stem}.nfo',
        )
        nfo = t.inputs['texts'] / f'{stem}.nfo'
        nfo.parent.mkdir(parents=True, exist_ok=True)
        nfo.write_text('<episodedetails><title>x</title></episodedetails>\n')
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^shows/show[.]x/'\nshow = 'show.x'\n"
            'regular_seasons = 1\n'
        )
        t.inputs['listing'].write_text(
            ''.join(f'f\t10\t{path}\n' for path in files)
        )

        planned = run(*t.plan_arguments)
        checked = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(t.out / 'plan.tsv'),
            '--catalog', str(t.inputs['catalog']),
        )  # fmt: skip

        t.assertEqual(planned.returncode, 0, planned.stderr)
        t.assertEqual(
            (t.out / 'plan.tsv').read_text().splitlines(),
            [
                f'keep\t{stem}-thumb.jpg\t{stem}-thumb.jpg\t',
                f'keep\t{stem}.en.srt\t{stem}.en.srt\t',
                f'keep\t{stem}.mkv\t{stem}.mkv\t',
                f'keep\t{stem}.nfo\t{stem}.nfo\t',
                'create\t\tshows/show.x/INFO.yaml\t',
            ],
        )
        t.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)

    def test_plan_control_characters(t) -> None:
        notes = t.inputs['texts'] / FILM / 'notes.txt'
        notes.write_text(
            'Notes\x1b[2J\x7f\x9b\u202e\tend\r\nline\x00\u2028two\n'
        )
        list_copies(t.inputs['listing'], t.inputs['texts'])
        streams = t.inputs['streams']
        streams.write_text(
            streams.read_text()
            .replace('\tHEVC\t', '\tHEVC\x1b[2J\t')
            .replace('en:AAC:2:', 'en\u202e:AAC\x07:2:')
        )
        movie = t.out / 'preview/movies/film.title.2001'

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertEqual(
            (movie / 'README.md').read_text(),
            'Notes\\x1b[2J\\x7f\\x9b\\u202e\\tend\nline\\x00\\u2028two\n',
        )
        info = (movie / 'INFO.yaml').read_text()
        for line in (
            "    video: 'HEVC\\x1b[2J 10-bit'\n",
            "    audio: 'AAC\\x07 2.0'\n",
            "    languages: 'en\\u202e'\n",
        ):
            t.assertIn(line, info)
        t.assertIn(
            'stream data says: HEVC\\x1b[2J 10-bit\n',
            (t.out / 'DISAGREEMENTS.txt').read_text(),
        )
        for path in t.out.rglob('*'):
            if path.is_file():
                t.assertIsNone(RAW_CONTROL.search(path.read_text()), path)
        t.assertIsNone(RAW_CONTROL.search(ret.stdout + ret.stderr))

    def test_plan_hidden_character_in_a_name(t) -> None:
        listing = t.inputs['listing']
        listing.write_text(
            listing.read_text().replace('/notes.txt', '/notes\u200b.txt')
        )
        texts = t.inputs['texts'] / FILM
        (texts / 'notes.txt').rename(texts / 'notes\u200b.txt')
        catalog = t.inputs['catalog']
        # A dot of the rule matches the hidden character.
        catalog.write_text(
            catalog.read_text().replace('notes\\.txt', 'notes.\\.txt')
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stderr)
        t.assertIn(
            f'was: {FILM}/notes\\u200b.txt\n',
            (t.out / 'PLAN.txt').read_text(),
        )
        t.assertIn(
            f'  {FILM}/notes\\u200b.txt\n',
            (t.out / 'RULINGS.txt').read_text(),
        )
        t.assertIn(
            f'\t{FILM}/notes\u200b.txt\t',
            (t.out / 'plan.tsv').read_text(),
        )

    def test_plan_stream_separator(t) -> None:
        streams = t.inputs['streams']
        streams.write_text(
            streams.read_text().replace('\tHEVC\t', f'\tHE{LINE_BREAKS}VC\t')
        )
        movie = t.out / 'preview/movies/film.title.2001'

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stderr)
        t.assertIn(
            "    video: 'HE\\x0b\\x0c\\x1c\\x1d\\x1e\\x85\\u2028\\u2029VC"
            " 10-bit'\n",
            (movie / 'INFO.yaml').read_text(),
        )

    def test_plan_stops_at_a_streams_file_that_others_can_write(t) -> None:
        t.inputs['streams'].chmod(0o602)

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(
            ret.stdout,
            'plan stopped: the owner or the mode of the streams file lets '
            'another account write it, so its rows can be false; when your '
            'account owns the file and no other account wrote it, take the '
            'write access of group and others away with chmod go-w, else make '
            'a new table with inspect streams; the file is: '
            f'{t.inputs["streams"]}\n',
        )
        t.assertFalse(t.out.exists())

    def test_plan_bracket_run(t) -> None:
        name = f'{SHOW}/Show.One.S01E03.{"[" * 4096}.mkv'
        with t.inputs['listing'].open('a') as listing:
            listing.write(f'f\t10\t{name}\n')
        with t.inputs['streams'].open('a') as streams:
            streams.write(
                f'\n{name}\t10\tMatroska\t60\t\tAVC\t\t1920\t1080\t8\t\t\t'
                'en:AAC:2:\t\t'
            )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stderr)
        t.assertIn(
            f'move\t{name}\tshows/show.one/show.one.s01e03.mkv\t',
            (t.out / 'plan.tsv').read_text(),
        )

    def test_plan_unreadable_container(t) -> None:
        streams = t.inputs['streams'].read_text()
        for name, container in (
            ('a carriage return', '\r'),
            ('a NUL', '\x00'),
            ('a space', ' '),
        ):
            with t.subTest('holds a video without a container', value=name):
                t.inputs['streams'].write_text(
                    streams.replace(
                        f'{FILM}.mkv\t10\tMatroska\t',
                        f'{FILM}.mkv\t10\t{container}\t',
                    )
                )

                ret = run(*t.plan_arguments)

                t.assertEqual(ret.returncode, 0, ret.stdout)
                t.assertIn(
                    'film.title.2001.mkv\n'
                    f'was: {FILM}/{FILM}.mkv\n'
                    'ruling: stream-unreadable\n',
                    (t.out / 'PLAN.txt').read_text(),
                )

    def test_plan_film_without_a_kodi_nfo(t) -> None:
        t.inputs['listing'].write_text(
            ''.join(
                f'{kind}\t10\t{path}\n' for kind, path in COLLECTION_LISTING
            )
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(COLLECTION_CATALOG)
        nfo = t.inputs['texts'] / 'staging/film.one/film.one.nfo'
        nfo.parent.mkdir(parents=True)
        nfo.write_text(KODI_NFO)

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertEqual(
            ret.stdout.splitlines()[-2:],
            [
                'rulings: 0',
                (
                    'no Kodi .nfo file in movies/x/020.0.film.two: Kodi reads the '
                    'folder name, with the order tag'
                ),
            ],
        )

    def test_plan_film_without_an_order_or_a_kodi_nfo(t) -> None:
        t.inputs['listing'].write_text(
            ''.join(
                f'{kind}\t10\t{path}\n' for kind, path in COLLECTION_LISTING
            )
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(UNORDERED_COLLECTION_CATALOG)
        nfo = t.inputs['texts'] / 'staging/film.one/film.one.nfo'
        nfo.parent.mkdir(parents=True)
        nfo.write_text(KODI_NFO)

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertEqual(ret.stdout.splitlines()[-1:], ['rulings: 0'])

    def test_plan_collection_table(t) -> None:
        t.inputs['listing'].write_text(
            ''.join(
                f'{kind}\t10\t{path}\n' for kind, path in COLLECTION_LISTING
            )
        )
        t.inputs['damage'].write_text('')
        nfo = t.inputs['texts'] / 'staging/film.one/film.one.nfo'
        nfo.parent.mkdir(parents=True)
        nfo.write_text(KODI_NFO)

        with t.subTest('stops at a table with a set of another type'):
            t.inputs['catalog'].write_text(
                f"{COLLECTION_CATALOG}\n[[collection]]\nname = 'x'\nset = 3\n"
            )

            ret = run(*t.plan_arguments)

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(ret.stderr, '')
            t.assertEqual(
                ret.stdout,
                "plan stopped: bad set in the collection table 'x': 3\n",
            )
            t.assertFalse(t.out.exists())

        with t.subTest('plans a catalog with a valid table'):
            t.inputs['catalog'].write_text(
                f"{COLLECTION_CATALOG}\n[[collection]]\nname = 'x'\n"
                "set = 'set one'\nsort_prefix = 'pre'\n"
            )

            ret = run(*t.plan_arguments)

            t.assertEqual(ret.returncode, 0, ret.stdout)
            t.assertEqual(ret.stderr, '')

    def test_plan_kodi_nfo_values(t) -> None:
        t.inputs['listing'].write_text(
            ''.join(
                f'{kind}\t10\t{path}\n'
                for kind, path in [
                    *COLLECTION_LISTING,
                    ('f', 'staging/film.two/film.two.nfo'),
                ]
            )
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            f"{COLLECTION_CATALOG}\n[[collection]]\nname = 'x'\n"
            "set = 'set one'\nsort_prefix = 'pre'\n"
        )
        texts = {
            'film.one': (
                '<movie><sorttitle>other</sorttitle>'
                '<set><name>set two</name></sett>'
            ),
            'film.two': (
                '<movie><sorttitle>other</sorttitle><set>set two</set></movie>'
            ),
        }
        for film, text in texts.items():
            nfo = t.inputs['texts'] / f'staging/{film}/{film}.nfo'
            nfo.parent.mkdir(parents=True)
            nfo.write_text(text)

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertEqual(
            ret.stdout.splitlines()[-5:],
            [
                'rulings: 0',
                (
                    'XML fault in movies/x/010.0.film.one/film.one.nfo: the plan '
                    'reads the values before the fault'
                ),
                (
                    "sort title 'other' in movies/x/010.0.film.one/film.one.nfo: the "
                    "sort key is 'pre0100'"
                ),
                (
                    "set 'set two' in movies/x/020.0.film.two/film.two.nfo: the "
                    "catalog gives 'set one'"
                ),
                (
                    "sort title 'other' in movies/x/020.0.film.two/film.two.nfo: the "
                    "sort key is 'pre0200'"
                ),
            ],
        )

    def test_plan_kodi_nfo_episode_root_beside_a_film(t) -> None:
        texts = {
            'staging/film.one/film.one.nfo': '<episodedetails/>',
            'staging/film.two/film.two.nfo': '<movie/>',
            'staging/film.two/info.nfo': '<tvshow/>',
        }
        t.inputs['listing'].write_text(
            ''.join(
                f'{kind}\t10\t{path}\n'
                for kind, path in [
                    *COLLECTION_LISTING,
                    ('f', 'staging/film.two/film.two.nfo'),
                    ('f', 'staging/film.two/info.nfo'),
                ]
            )
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            f"{COLLECTION_CATALOG}\n[[collection]]\nname = 'x'\n"
        )
        for path, text in texts.items():
            nfo = t.inputs['texts'] / path
            nfo.parent.mkdir(parents=True, exist_ok=True)
            nfo.write_text(text)

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        nfos = [
            row
            for row in rows
                if '.nfo\t' in row
        ]  # fmt: skip
        t.assertCountEqual(
            nfos,
            [
                (
                    'move\tstaging/film.one/film.one.nfo\t'
                    'movies/x/010.0.film.one/film.one.nfo\t'
                ),
                (
                    'move\tstaging/film.two/film.two.nfo\t'
                    'movies/x/020.0.film.two/film.two.nfo\t'
                ),
                (
                    'remove\tstaging/film.two/info.nfo\t'
                    '_removed/staging/film.two/info.nfo\t'
                ),
            ],
        )
        t.assertEqual(
            ret.stdout.splitlines()[-2:],
            [
                'rulings: 0',
                (
                    "film .nfo with the root 'episodedetails': "
                    'movies/x/010.0.film.one/film.one.nfo'
                ),
            ],
        )

    def test_plan_nfo_files_without_a_root(t) -> None:
        texts = {
            'staging/film.one/film.one.nfo': KODI_NFO,
            'staging/film.one/info.nfo': ' GRP presents\n',
            'staging/film.two/film.two.nfo': KODI_NFO,
            'staging/film.two/info.nfo': '',
        }
        t.inputs['listing'].write_text(
            ''.join(
                f'{kind}\t10\t{path}\n'
                for kind, path in [
                    *COLLECTION_LISTING,
                    ('f', 'staging/film.one/info.nfo'),
                    ('f', 'staging/film.two/film.two.nfo'),
                    ('f', 'staging/film.two/info.nfo'),
                ]
            )
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(COLLECTION_CATALOG)
        for path, text in texts.items():
            nfo = t.inputs['texts'] / path
            nfo.parent.mkdir(parents=True, exist_ok=True)
            nfo.write_text(text)

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertEqual(
            ret.stdout.splitlines()[-2:],
            [
                'rulings: 0',
                (
                    'note: plan removes 2 .nfo files without an XML root '
                    'element (1 empty): a damaged file looks the same; see '
                    'the remove rows'
                ),
            ],
        )

    def test_plan_entries_without_a_value(t) -> None:
        t.inputs['listing'].write_text(
            'd\t0\t\nd\t0\tstaging\n'
            'f\t10\tstaging/Show.X.S01E01.mkv\n'
            'f\t10\tstaging/Show.X.S01E02.mkv\n'
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/'\nshow = 'show.x'\n"
            'regular_seasons = 1\n'
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertEqual(
            ret.stdout.splitlines()[-2:],
            [
                'rulings: 0',
                (
                    'note: plan writes an INFO.yaml entry without a value '
                    'for 2 videos'
                ),
            ],
        )

    def test_plan_kodi_nfo_episode_root_set(t) -> None:
        t.inputs['listing'].write_text(
            ''.join(
                f'{kind}\t10\t{path}\n'
                for kind, path in [
                    *COLLECTION_LISTING,
                    ('f', 'staging/film.two/film.two.nfo'),
                ]
            )
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            f"{COLLECTION_CATALOG}\n[[collection]]\nname = 'x'\n"
            "set = 'set one'\n"
        )
        texts = {
            'film.one': '<episodedetails><set>set two</set></episodedetails>',
            'film.two': '<movie><set>set one</set></movie>',
        }
        for film, text in texts.items():
            nfo = t.inputs['texts'] / f'staging/{film}/{film}.nfo'
            nfo.parent.mkdir(parents=True)
            nfo.write_text(text)

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertEqual(
            ret.stdout.splitlines()[-3:],
            [
                'rulings: 0',
                (
                    "set 'set two' in movies/x/010.0.film.one/film.one.nfo: the "
                    "catalog gives 'set one'"
                ),
                (
                    "film .nfo with the root 'episodedetails': "
                    'movies/x/010.0.film.one/film.one.nfo'
                ),
            ],
        )

    def test_plan_kodi_nfo_sort_title_of_a_copy(t) -> None:
        t.inputs['listing'].write_text(
            ''.join(
                f'{kind}\t10\t{path}\n'
                for kind, path in [
                    ('d', ''),
                    ('d', 'staging'),
                    ('d', 'staging/one'),
                    ('f', 'staging/one/film.one.2001.mkv'),
                    ('f', 'staging/one/film.one.2001.nfo'),
                    ('d', 'staging/two'),
                    ('f', 'staging/two/film.two.2002.mkv'),
                    ('f', 'staging/two/film.two.2002.nfo'),
                ]
            )
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/one/.*[.]mkv$'\n"
            "movie = 'film.one.2001'\ncollection = 'x'\norder = '010.0'\n"
            "label = 'hd'\nsource = 'WEB-DL'\n\n"
            "[[rule]]\nmatch = '^staging/one/'\n"
            "movie = 'film.one.2001'\ncollection = 'x'\norder = '010.0'\n\n"
            "[[rule]]\nmatch = '^staging/two/.*[.]mkv$'\n"
            "source = 'WEB-DL'\n"
            "movie = 'film.two.2002'\ncollection = 'x'\norder = '020.0'\n\n"
            "[[rule]]\nmatch = '^staging/two/'\n"
            "movie = 'film.two.2002'\ncollection = 'x'\norder = '020.0'\n"
            "label = 'hd'\n\n"
            "[[collection]]\nname = 'x'\nsort_prefix = 'pre'\n"
        )
        for film, sort_title in (
            ('one/film.one.2001', 'pre0100 hd'),
            ('two/film.two.2002', 'pre0200 hd'),
        ):
            nfo = t.inputs['texts'] / f'staging/{film}.nfo'
            nfo.parent.mkdir(parents=True)
            nfo.write_text(
                f'<movie><sorttitle>{sort_title}</sorttitle></movie>'
            )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertEqual(
            ret.stdout.splitlines()[-2:],
            [
                'rulings: 0',
                (
                    "sort title 'pre0200 hd' in "
                    'movies/x/020.0.film.two.2002/film.two.2002.nfo: the sort key is '
                    "'pre0200'"
                ),
            ],
        )

    def test_plan_kodi_nfo_sort_title_beside_a_kept_film(t) -> None:
        t.inputs['listing'].write_text(
            ''.join(
                f'{kind}\t10\t{path}\n'
                for kind, path in [
                    ('d', ''),
                    ('d', 'staging'),
                    ('f', 'staging/film.one.2001.nfo'),
                    ('d', 'x'),
                    ('d', 'movies/x/010.0.film.one.2001'),
                    ('f', 'movies/x/010.0.film.one.2001/film.one.2001.mkv'),
                    ('f', 'movies/x/010.0.film.one.2001/INFO.yaml'),
                ]
            )
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^movies/x/'\naction = 'keep'\n\n"
            "[[rule]]\nmatch = '^staging/'\nmovie = 'film.one.2001'\n"
            "collection = 'x'\norder = '010.0'\n\n"
            "[[collection]]\nname = 'x'\nsort_prefix = 'pre'\n"
        )
        nfo = t.inputs['texts'] / 'staging/film.one.2001.nfo'
        nfo.parent.mkdir(parents=True)
        nfo.write_text('<movie><sorttitle>other</sorttitle></movie>')

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertEqual(
            ret.stdout.splitlines()[-3:],
            [
                'rulings: 0',
                (
                    "sort title 'other' in "
                    'movies/x/010.0.film.one.2001/film.one.2001.nfo: the sort key is '
                    "'pre0100'"
                ),
                (
                    'note: 1 late file joins a kept video, such as '
                    'staging/film.one.2001.nfo with the video '
                    'movies/x/010.0.film.one.2001/film.one.2001.mkv; plan.tsv '
                    'holds the full list'
                ),
            ],
        )

    def test_plan_kodi_nfo_of_a_removed_copy(t) -> None:
        t.inputs['listing'].write_text(
            ''.join(
                f'{kind}\t10\t{path}\n'
                for kind, path in [
                    ('d', ''),
                    ('d', 'staging'),
                    ('d', 'staging/film.one'),
                    ('f', 'staging/film.one/film.one.a.mkv'),
                    ('f', 'staging/film.one/film.one.a.nfo'),
                    ('f', 'staging/film.one/film.one.b.mkv'),
                ]
            )
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/film[.]one/film[.]one[.]a[.]nfo$'\n"
            "movie = 'film.one.2001'\ncollection = 'x'\norder = '010.0'\n\n"
            "[[rule]]\nmatch = '^staging/film[.]one/film[.]one[.]a[.]'\n"
            "action = 'remove'\n\n"
            "[[rule]]\nmatch = '^staging/'\nmovie = 'film.one.2001'\n"
            "source = 'WEB-DL'\ncollection = 'x'\norder = '010.0'\n\n"
            "[[collection]]\nname = 'x'\nsort_prefix = 'pre'\n"
        )
        nfo = t.inputs['texts'] / 'staging/film.one/film.one.a.nfo'
        nfo.parent.mkdir(parents=True)
        nfo.write_text('<movie><sorttitle>other</sorttitle></movie>')

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertEqual(
            ret.stdout.splitlines()[-2:],
            [
                'rulings: 0',
                (
                    "sort title 'other' in "
                    'movies/x/010.0.film.one.2001/film.one.2001.nfo: the sort key is '
                    "'pre0100'"
                ),
            ],
        )

    def test_plan_kodi_nfo_outside_a_collection(t) -> None:
        t.inputs['listing'].write_text(
            ''.join(
                f'{kind}\t10\t{path}\n'
                for kind, path in [
                    ('d', ''),
                    ('d', 'staging'),
                    ('f', 'staging/film.one.2001.mkv'),
                    ('f', 'staging/film.one.2001.nfo'),
                ]
            )
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/.*[.]mkv$'\n"
            "movie = 'film.one.2001'\nsource = 'WEB-DL'\n\n"
            "[[rule]]\nmatch = '^staging/'\nmovie = 'film.one.2001'\n"
            "collection = 'x'\norder = '010.0'\n\n"
            "[[collection]]\nname = 'x'\nset = 'set one'\n"
            "sort_prefix = 'pre'\n"
        )
        nfo = t.inputs['texts'] / 'staging/film.one.2001.nfo'
        nfo.parent.mkdir(parents=True)
        nfo.write_text(
            '<movie><set>set two</set><sorttitle>other</sorttitle></sett>'
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertEqual(
            ret.stdout.splitlines()[-3:],
            [
                'rulings: 0',
                (
                    'XML fault in movies/film.one.2001/film.one.2001.nfo: '
                    'the plan reads the values before the fault'
                ),
                (
                    "set 'set two' and sort title 'other' in "
                    'staging/film.one.2001.nfo: the rule holds no collection'
                ),
            ],
        )

    def test_plan_kodi_nfo_values_without_a_collection(t) -> None:
        nfo = 'staging/film.one.2001.nfo'
        episode = 'staging/show/Some.Show.S01E01'
        t.inputs['listing'].write_text(
            ''.join(
                f'{kind}\t10\t{path}\n'
                for kind, path in [
                    ('d', ''),
                    ('d', 'staging'),
                    ('d', 'staging/show'),
                    ('f', 'staging/film.one.2001.mkv'),
                    ('f', nfo),
                    ('f', f'{episode}.mkv'),
                    ('f', f'{episode}.nfo'),
                ]
            )
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/show/'\nshow = 'some.show'\n"
            "source = 'WEB-DL'\n"
            'regular_seasons = 1\n\n'
            "[[rule]]\nmatch = '^staging/'\nmovie = 'film.one.2001'\n"
            "source = 'WEB-DL'\n"
        )
        (t.inputs['texts'] / 'staging/show').mkdir(parents=True)
        values = '<set>Set One</set><sorttitle>film one</sorttitle>'
        (t.inputs['texts'] / nfo).write_text(f'<movie>{values}</movie>')
        (t.inputs['texts'] / f'{episode}.nfo').write_text(
            f'<episodedetails>{values}</episodedetails>'
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertEqual(
            ret.stdout.splitlines()[-2:],
            [
                'rulings: 0',
                (
                    f"set 'Set One' and sort title 'film one' in {nfo}: "
                    'the rule holds no collection'
                ),
            ],
        )

    def test_plan_line_breaks(t) -> None:
        damage = t.inputs['damage'].read_text()
        crc32 = t.inputs['crc32'].read_text()
        episode = f'{SHOW}/Show.One.S01E02.1080p.WEB-DL.x264-GRP.mkv'
        for name, damage_text, crc32_text, written, expected in (
            ('damage record',
             damage.replace(' [', f'{LINE_BREAKS} ['), crc32,
             'preview/shows/show.one/INFO.yaml', '    damaged: truncated\n'),
            ('CRC32 table',
             damage.replace('TRUNCATED', 'suspect'),
             f'{crc32}{episode}\t10\t0{LINE_BREAKS}\t0\tok\n',
             'DISAGREEMENTS.txt',
             ('Their CRC32 test passed, so INFO.yaml marks no damage.\n\n'
              'file: shows/show.one/show.one.s01e02.mkv\n')),
        ):  # fmt: skip
            with t.subTest(name):
                t.inputs['damage'].write_text(damage_text)
                t.inputs['crc32'].write_text(crc32_text)

                ret = run(*t.plan_arguments)

                t.assertEqual(ret.returncode, 0, ret.stdout)
                t.assertIn(expected, (t.out / written).read_text())

    def test_plan_crc32_result(t) -> None:
        crc32 = t.inputs['crc32'].read_text()
        episode = f'{SHOW}/Show.One.S01E02.1080p.WEB-DL.x264-GRP.mkv'
        suffix = (
            f"; path '{episode}' in {t.inputs['crc32']}; a result is "
            'mismatch or ok'
        )
        for name, crc32_text, expected in (
            ('a CR LF line end below the header line',
             f'{crc32}{episode}\t10\t0\t0\tok\r\n',
             "bad CRC32 result: 'ok\\r'" + suffix),
            ('another word',
             f'{crc32}good.mkv\t10\t0\t0\tok\n{episode}\t10\t0\t0\tOK\n',
             "bad CRC32 result: 'OK'" + suffix),
        ):  # fmt: skip
            with t.subTest('stops at another result', table=name):
                t.inputs['crc32'].write_bytes(crc32_text.encode())

                ret = run(*t.plan_arguments)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(ret.stdout, f'plan stopped: {expected}\n')
                t.assertFalse(t.out.exists())

    def test_plan_crc32_out_of_form(t) -> None:
        header = t.inputs['crc32'].read_text()
        row = f'{SHOW}/Show.One.S01E02.1080p.WEB-DL.x264-GRP.mkv\t10\t0\t0'
        for label, faulty, mended, expected in (
            ('an empty file', '', header,
             ('line 1 of the crc32 file is empty; give it the columns: path, '
              'size, expected, actual, result')),
            ('no header line',
             f'{row}\tmismatch\n', f'{header}{row}\tmismatch\n',
             (f"line 1 of the crc32 file is not the header line: '{row[:40]}'"
              '...; correct it, or add the header line above it, with a tab '
              'between 2 columns: path, size, expected, actual, result')),
            ('a row with too few fields',
             f'{header}{row}\n', f'{header}{row}\tok\n',
             ('line 2 of the crc32 file lacks a field; give the row a field '
              'for each column: path, size, expected, actual, result')),
            ('a row with too many fields',
             f'{header}{row}\tok\t\n', f'{header}{row}\tok\n',
             ('line 2 of the crc32 file holds more than 5 fields; remove the '
              'extra tab or field')),
            ('a row without a path',
             f'{header}\t10\t0\t1\tmismatch\n',
             f'{header}{row}\tmismatch\n',
             ('line 2 of the crc32 file holds no path; remove the line, or '
              'give it a path')),
        ):  # fmt: skip
            with t.subTest(
                'stops, and the way out ends the stop', table=label
            ):
                # Two cycles, because the way out changes the table.
                t.inputs['crc32'].write_text(faulty)
                stopped = run(*t.plan_arguments)

                t.assertEqual(stopped.returncode, 1, stopped.stderr)
                t.assertEqual(stopped.stdout, f'plan stopped: {expected}\n')

                t.inputs['crc32'].write_text(mended)
                ret = run(*t.plan_arguments)

                t.assertEqual(ret.returncode, 0, ret.stdout)

    def test_plan_crc32_double_path(t) -> None:
        header = t.inputs['crc32'].read_text()
        episode = f'{SHOW}/Show.One.S01E02.1080p.WEB-DL.x264-GRP.mkv'
        mismatch = f'{episode}\t10\t0\t1\tmismatch\n'

        # Two cycles, because the way out changes the table.
        t.inputs['crc32'].write_text(
            f'{header}{mismatch}{episode}\t10\t0\t0\tok\n'
        )
        stopped = run(*t.plan_arguments)

        t.assertEqual(stopped.returncode, 1, stopped.stderr)
        t.assertEqual(
            stopped.stdout,
            f"plan stopped: the crc32 file names a path twice: '{episode}'; "
            'keep 1 of line 2 and line 3\n',
        )

        t.inputs['crc32'].write_text(f'{header}{mismatch}')
        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)

    def test_plan_damage_in_form(t) -> None:
        row = t.inputs['damage'].read_text().removesuffix('\n')
        names = 'path\tsize\tmatch kind\tevidence\n'
        mark = '    damaged: truncated\n'
        for label, text, count in (
            ('an empty record', '', 0),
            ('a line of 4 names alone', names, 0),
            ('a line of 4 names above a row', f'{names}{row}\n', 1),
            ('a last line without a line feed', row, 1),
            ('a CR LF line end', f'{row}\r\n', 1),
        ):
            with t.subTest('passes', record=label):
                t.inputs['damage'].write_bytes(text.encode())

                ret = run(*t.plan_arguments)

                t.assertEqual(ret.returncode, 0, ret.stdout)
                info = t.out / 'preview/shows/show.one/INFO.yaml'
                t.assertEqual(info.read_text().count(mark), count)

    def test_plan_damage_out_of_form(t) -> None:
        row = t.inputs['damage'].read_text()
        film = 'movies/film.one.2001/film.one.2001.mkv'
        short = (
            'line 2 of the damage file lacks a field; give the row a field '
            'for each column: path, size, match kind, evidence'
        )
        for label, faulty, mended, expected in (
            ('a row with too few fields',
             f'{film}\t10', f'{film}\t10\tpath\tsuspect', short),
            ('a line of spaces', '  ', '  \t\t\t', short),
            ('a comment line', '# note', '# note\t\t\t', short),
            ('a row with too many fields',
             f'{film}\t10\tpath\tsuspect\t', f'{film}\t10\tpath\tsuspect',
             ('line 2 of the damage file holds more than 4 fields: path, '
              'size, match kind, evidence; remove the extra tab or field')),
            ('a path that starts with a byte order mark',
             f'\ufeff{film}\t10\tpath\tsuspect',
             f'{film}\t10\tpath\tsuspect',
             ('line 2 of the damage file holds a path that starts with a byte '
              'order mark; save the table again without the mark')),
        ):  # fmt: skip
            with t.subTest(
                'stops, and the way out ends the stop', record=label
            ):
                # Two cycles, because the way out changes the record.
                t.inputs['damage'].write_text(f'{row}{faulty}\n')
                stopped = run(*t.plan_arguments)

                t.assertEqual(stopped.returncode, 1, stopped.stderr)
                t.assertEqual(stopped.stdout, f'plan stopped: {expected}\n')

                t.inputs['damage'].write_text(f'{row}{mended}\n')
                ret = run(*t.plan_arguments)

                t.assertEqual(ret.returncode, 0, ret.stdout)

    def test_plan_damage_double_path(t) -> None:
        film = 'movies/film.one.2001/film.one.2001.mkv'
        row = f'{film}\t10\tpath\t/x [compare.txt:1 TRUNCATED]\n'

        # Two cycles, because the way out changes the record.
        t.inputs['damage'].write_text(f'{row}{film}\t10\tpath\tsuspect\n')
        stopped = run(*t.plan_arguments)

        t.assertEqual(stopped.returncode, 1, stopped.stderr)
        t.assertEqual(
            stopped.stdout,
            f'plan stopped: the damage file names a path twice: {film}; '
            'keep 1 of line 1 and line 2\n',
        )
        t.assertFalse(t.out.exists())

        t.inputs['damage'].write_text(row)
        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)

    def test_plan_damage_empty_lines(t) -> None:
        row = t.inputs['damage'].read_text()
        film = 'movies/film.one.2001/film.one.2001.mkv'
        other = f'{film}\t10\tpath\tsuspect\n'
        for label, text in (
            ('an empty line between 2 rows', f'{row}\n{other}'),
            ('2 empty lines at the end', f'{row}\n\n'),
        ):
            with t.subTest('passes', record=label):
                t.inputs['damage'].write_text(text)

                ret = run(*t.plan_arguments)

                t.assertEqual(ret.returncode, 0, ret.stdout)

        with t.subTest('counts the empty lines in a stop'):
            t.inputs['damage'].write_text(f'{row}\n\n{other}{other}')

            ret = run(*t.plan_arguments)

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                f'plan stopped: the damage file names a path twice: {film}; '
                'keep 1 of line 4 and line 5\n',
            )

    def test_plan_episode_thumb(t) -> None:
        old = 'staging/Some.Show.S01E01.Pilot.720p.WEB-DL-GRP'
        advert = 'staging/Some.Show.S01E02.Two.720p.WEB-DL-www.x.example'
        new = 'shows/some.show/some.show'
        t.inputs['listing'].write_text(
            ''.join(
                f'f\t10\t{path}\n'
                for path in (
                    f'{old}.mkv',
                    f'{old}-thumb.jpg',
                    f'{advert}.mkv',
                    f'{advert}-thumb.png',
                )
            )
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/'\nshow = 'some.show'\n"
            'regular_seasons = 1\n'
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        thumbs = [
            row
            for row in rows
                if '-thumb.' in row
        ]  # fmt: skip
        t.assertEqual(
            thumbs,
            [
                f'move\t{old}-thumb.jpg\t{new}.s01e01.pilot-thumb.jpg\t',
                f'move\t{advert}-thumb.png\t{new}.s01e02.two-thumb.png\t',
            ],
        )

    def test_plan_episode_nfo(t) -> None:
        old = 'staging/Some.Show.S01E01.Pilot.720p.WEB-DL-GRP'
        advert = 'staging/Some.Show.S01E02.Two.720p.WEB-DL-www.x.example'
        new = 'shows/some.show/some.show'
        kodi = '<episodedetails><title>One</title></episodedetails>'
        texts = {
            f'{old}.nfo': kodi,
            f'{advert}.nfo': kodi,
            'staging/release.nfo': 'Notes of the release group.',
            'staging/other.nfo': '<movie><title>Film One</title></movie>',
        }
        t.inputs['listing'].write_text(
            ''.join(
                f'f\t10\t{path}\n'
                for path in (f'{old}.mkv', f'{advert}.mkv', *texts)
            )
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/'\nshow = 'some.show'\n"
            'regular_seasons = 1\n'
        )
        for path, text in texts.items():
            nfo = t.inputs['texts'] / path
            nfo.parent.mkdir(parents=True, exist_ok=True)
            nfo.write_text(text)

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        nfos = [
            row
            for row in rows
                if '.nfo\t' in row
        ]  # fmt: skip
        t.assertCountEqual(
            nfos,
            [
                f'move\t{old}.nfo\t{new}.s01e01.pilot.nfo\t',
                f'move\t{advert}.nfo\t{new}.s01e02.two.nfo\t',
                'remove\tstaging/release.nfo\t_removed/staging/release.nfo\t',
                'remove\tstaging/other.nfo\t_removed/staging/other.nfo\t',
            ],
        )

    def test_plan_episode_without_a_number(t) -> None:
        video = 'staging/Show.X.Pilot.mkv'
        t.inputs['listing'].write_text(f'f\t10\t{video}\n')
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/'\nshow = 'show.x'\n"
            'regular_seasons = 1\n'
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(
            ret.stdout,
            f'plan stopped: episode without a number: {video}; '
            "rule '^staging/'; give it a copy of that rule that matches it "
            'alone and sets season and episode, or a rule with action = '
            "'keep' or 'remove', above each rule that fits it\n",
        )

    def test_plan_episode_nfo_without_a_video(t) -> None:
        nfo = 'staging/Some.Show.S01E03.Three.720p.WEB-DL-GRP.nfo'
        t.inputs['listing'].write_text(
            'f\t10\tstaging/Some.Show.S01E01.Pilot.720p.WEB-DL-GRP.mkv\n'
            f'f\t10\t{nfo}\n'
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/'\nshow = 'some.show'\n"
            'regular_seasons = 1\n'
        )
        (t.inputs['texts'] / 'staging').mkdir(parents=True, exist_ok=True)
        (t.inputs['texts'] / nfo).write_text(
            '<episodedetails><title>Three</title></episodedetails>'
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(
            ret.stdout,
            f'plan stopped: .nfo file without a video: {nfo}'
            "; give it a rule with action = 'keep' "
            '(it stays at its path) or '
            "'remove' (it moves under _removed/) "
            'above each rule that fits it\n',
        )

    def test_plan_tvshow_nfo_and_film_nfo(t) -> None:
        film = 'staging/film/Film.One.2001.1080p'
        show = 'staging/show/Season 1/TVShow.NFO'
        kodi_show = '<tvshow><title>Some Show</title></tvshow>'
        texts = {
            show: kodi_show,
            'staging/show/notes.nfo': kodi_show,
            f'{film}.nfo': '<movie><title>Film One</title></movie>',
            'staging/film/release.nfo': 'Notes of the release group.',
        }
        t.inputs['listing'].write_text(
            ''.join(
                f'f\t10\t{path}\n'
                for path in (
                    'staging/show/Some.Show.S01E01.Pilot.720p.WEB-DL-GRP.mkv',
                    f'{film}.mkv',
                    *texts,
                )
            )
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/show/'\nshow = 'some.show'\n"
            'regular_seasons = 1\n\n'
            "[[rule]]\nmatch = '^staging/film/'\nmovie = 'film.one.2001'\n"
        )
        for path, text in texts.items():
            nfo = t.inputs['texts'] / path
            nfo.parent.mkdir(parents=True, exist_ok=True)
            nfo.write_text(text)

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        nfos = [
            row
            for row in rows
                if '.nfo\t' in row.lower()
        ]  # fmt: skip
        t.assertCountEqual(
            nfos,
            [
                f'move\t{show}\tshows/some.show/tvshow.nfo\t',
                (
                    'remove\tstaging/show/notes.nfo\t'
                    '_removed/staging/show/notes.nfo\t'
                ),
                f'move\t{film}.nfo\tmovies/film.one.2001/film.one.2001.nfo\t',
                (
                    'remove\tstaging/film/release.nfo\t'
                    '_removed/staging/film/release.nfo\t'
                ),
            ],
        )

    def test_plan_show_artwork(t) -> None:
        season = 'staging/Season 1/Season01-Poster.JPG'
        specials = 'staging/season-specials-banner.png'
        new = 'shows/some.show'
        t.inputs['listing'].write_text(
            ''.join(
                f'f\t10\t{path}\n'
                for path in (
                    'staging/Some.Show.S01E01.Pilot.720p.WEB-DL-GRP.mkv',
                    'staging/poster.jpg',
                    season,
                    specials,
                )
            )
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/'\nshow = 'some.show'\n"
            'regular_seasons = 1\n'
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        images = [
            row
            for row in rows
                if row.startswith('move\t')
                and '.mkv\t' not in row
        ]  # fmt: skip
        t.assertEqual(
            images,
            [
                f'move\t{season}\t{new}/season01-poster.jpg\t',
                f'move\tstaging/poster.jpg\t{new}/poster.jpg\t',
                f'move\t{specials}\t{new}/season-specials-banner.png\t',
            ],
        )

    def test_plan_show_image_of_two_files(t) -> None:
        episode = 'staging/Some.Show.S01E01.Pilot.720p.WEB-DL-GRP.mkv'
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^shows/'\naction = 'keep'\n\n"
            "[[rule]]\nmatch = '^staging/'\nshow = 'some.show'\n"
            'regular_seasons = 1\n'
        )
        for label, other, sources in (
            (
                'two-images',
                'staging/Season 1/poster.jpg',
                (
                    "staging/Season 1/poster.jpg by rule '^staging/' and "
                    "staging/poster.jpg by rule '^staging/'"
                ),
            ),
            (
                'an-image-and-a-kept-file',
                'shows/some.show/poster.jpg',
                (
                    "shows/some.show/poster.jpg kept by rule '^shows/' and "
                    "staging/poster.jpg by rule '^staging/'"
                ),
            ),
        ):
            with t.subTest(label):
                out = t.root / label
                t.inputs['listing'].write_text(
                    ''.join(
                        f'f\t10\t{path}\n'
                        for path in (episode, 'staging/poster.jpg', other)
                    )
                )

                ret = run(*t.plan_arguments[:-1], str(out))

                t.assertEqual(ret.returncode, 1, ret.stdout)
                t.assertEqual(
                    ret.stdout,
                    'plan stopped: new path used 2 times: '
                    f'shows/some.show/poster.jpg; {sources}; give each of '
                    "these files but 1 a rule with action = 'remove' above "
                    'each rule that fits it\n',
                )
                t.assertFalse(out.exists())

    def test_plan_actor_images(t) -> None:
        actor = 'staging/.actors/Some_Actor.jpg'
        season = 'staging/Season 1/.actors/Other_Actor.png'
        new = 'shows/some.show/.actors'
        t.inputs['listing'].write_text(
            ''.join(
                f'f\t10\t{path}\n'
                for path in (
                    'staging/Some.Show.S01E01.Pilot.720p.WEB-DL-GRP.mkv',
                    actor,
                    season,
                )
            )
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/'\nshow = 'some.show'\n"
            'regular_seasons = 1\n'
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        images = [
            row
            for row in rows
                if row.startswith('move\t')
                and '.mkv\t' not in row
        ]  # fmt: skip
        t.assertEqual(
            images,
            [
                f'move\t{actor}\t{new}/Some_Actor.jpg\t',
                f'move\t{season}\t{new}/Other_Actor.png\t',
            ],
        )

    def test_plan_subtitle_of_a_key_folder(t) -> None:
        subtitle = 'staging/Subs/Show.X.S01E02/2_English.srt'
        sizes = {
            'staging/Show.W.S01E02.x.mkv': 10,
            'staging/Show.X.S01E02.x.mkv': 10,
            subtitle: 1,
        }
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = 'Show\\.W\\.'\nshow = 'w'\n"
            'regular_seasons = 1\n\n'
            "[[rule]]\nmatch = 'Show\\.X\\.'\nshow = 'x'\n"
            'regular_seasons = 1\n'
        )
        t.inputs['listing'].write_text(_actor_listing(sizes))

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stderr)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        t.assertIn(f'move\t{subtitle}\tshows/x/x.s01e02.x.en.srt\t', rows)

    def test_check_actor_namesakes(t) -> None:
        first = 'staging/one/.actors/Some_Actor.jpg'
        second = 'staging/two/.actors/Some_Actor.jpg'
        new = 'movies/film.one.2001/.actors/Some_Actor.jpg'
        sizes = {
            'staging/one/Film.One.mkv': 10,
            first: 5,
            'staging/two/Film.Two.mkv': 10,
            second: 5,
        }
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(_COPIES_CATALOG)

        with t.subTest('one size'):
            out = t.root / 'one-size'
            t.inputs['listing'].write_text(_actor_listing(sizes))
            planned = run(*t.plan_arguments[:-1], str(out))

            ret = run(
                'check',
                '--listing', str(t.inputs['listing']),
                '--plan', str(out / 'plan.tsv'),
            )  # fmt: skip

            t.assertEqual(planned.returncode, 0, planned.stdout)
            rows = (out / 'plan.tsv').read_text().splitlines()
            t.assertIn(f'move\t{first}\t{new}\t', rows)
            t.assertIn(f'remove\t{second}\t_removed/{second}\t', rows)
            t.assertEqual(ret.returncode, 0, ret.stdout)
            t.assertIn('actor namesakes: 1\n', planned.stdout)

    def test_plan_actor_namesakes_beside_numbered_paths(t) -> None:
        namesake = 'staging/two/.actors/X.2.jpg'
        removed = 'staging/two/.actors/X.jpg'
        sizes = {
            'staging/one/Film.X.mkv': 10,
            'staging/one/.actors/X.2.jpg': 5,
            'staging/two/Film.X.mkv': 10,
            namesake: 5,
            removed: 7,
            f'_removed/{removed}': 7,
        }
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/two/\\.actors/X\\.jpg$'\n"
            "action = 'remove'\n" + _COPIES_CATALOG
        )
        t.inputs['listing'].write_text(_actor_listing(sizes))

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        t.assertIn(f'remove\t{namesake}\t_removed/{namesake}\t', rows)
        t.assertIn(
            f'remove\t{removed}\t_removed/staging/two/.actors/X.3.jpg\t', rows
        )

    def test_plan_actor_images_of_two_sizes(t) -> None:
        first = 'staging/one/.actors/Some_Actor.jpg'
        second = 'staging/two/.actors/Some_Actor.jpg'
        new = 'movies/film.one.2001/.actors/Some_Actor.jpg'
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(_COPIES_CATALOG)
        t.inputs['listing'].write_text(
            _actor_listing(
                {
                    'staging/one/Film.One.mkv': 10,
                    first: 5,
                    'staging/two/Film.Two.mkv': 10,
                    second: 9,
                }
            )
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(
            ret.stdout,
            f'plan stopped: new path used 2 times: {new}; '
            f"{first} by rule '^staging/one/' and "
            f"{second} by rule '^staging/two/'; give each "
            "of these files but 1 a rule with action = 'remove' above each "
            'rule that fits it\n',
        )
        t.assertFalse(t.out.exists())

    def test_plan_retired_series_key(t) -> None:
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/one/'\nmovie = 'film.one'\n"
            "series = 'saga'\n"
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(
            ret.stdout,
            "plan stopped: retired key series in the rule '^staging/one/': "
            "use collection = 'saga'\n",
        )

    def test_plan_rule_table_without_match(t) -> None:
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text("[[rule]]\nmovie = 'film.one'\n")

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(ret.stdout, 'plan stopped: rule table 1 without match\n')

    def test_plan_ruling_table_without_id(t) -> None:
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[ruling]]\nid = 'first-case'\n\n"
            "[[ruling]]\ncase = 'no id'\n\n"
            "[[rule]]\nmatch = 'x'\nruling = 'first-case'\n"
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(ret.stdout, 'plan stopped: ruling table 2 without id\n')

    def test_plan_single_ruling_table(t) -> None:
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[ruling]\nid = 'first-case'\n\n"
            "[[rule]]\nmatch = 'x'\nruling = 'first-case'\n"
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(
            ret.stdout,
            "plan stopped: bad ruling: {'id': 'first-case'}; "
            'use [[ruling]] tables\n',
        )

    def test_plan_rule_value_of_another_type(t) -> None:
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/'\nshow = 5\n"
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(
            ret.stdout,
            "plan stopped: bad show in the rule '^staging/': 5; a text\n",
        )

    def test_plan_actor_namesakes_of_season_folders(t) -> None:
        first = 'staging/Season 1/.actors/Some_Actor.jpg'
        second = 'staging/Season 2/.actors/Some_Actor.jpg'
        t.inputs['listing'].write_text(
            _actor_listing({_EPISODE: 10, first: 5, second: 5})
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(_SHOW_CATALOG)

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        t.assertIn(
            f'move\t{first}\tshows/some.show/.actors/Some_Actor.jpg\t', rows
        )
        t.assertIn(f'remove\t{second}\t_removed/{second}\t', rows)

    def test_plan_actor_images_without_namesakes(t) -> None:
        t.inputs['listing'].write_text(
            _actor_listing(dict.fromkeys(_UNMERGED_ACTORS, 5))
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(_SHOW_CATALOG)
        planned = run(*t.plan_arguments)

        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(t.out / 'plan.tsv'),
        )  # fmt: skip

        t.assertEqual(planned.returncode, 0, planned.stdout)
        t.assertEqual(
            (t.out / 'plan.tsv').read_text(),
            'move\tstaging/.actors/Some_Actor.jpg\t'
            'shows/some.show/.actors/Some_Actor.jpg\t\n'
            'move\tstaging/.actors/Third_Actor.jpg\t'
            'shows/some.show/.actors/Third_Actor.jpg\t\n'
            'move\tstaging/Season 1/.actors/Third_Actor.png\t'
            'shows/some.show/.actors/Third_Actor.png\t\n'
            'move\tstaging/Season 1/.actors/some_actor.jpg\t'
            'shows/some.show/.actors/some_actor.jpg\t\n'
            'move\tstaging/Some.Show.S01E01.Pilot.720p.WEB-DL-GRP.mkv\t'
            'shows/some.show/some.show.s01e01.pilot.mkv\t\n'
            'create\t\tshows/some.show/INFO.yaml\t\n'
            'rmdir\tstaging/Season 1/.actors\t\t\n'
            'rmdir\tstaging/.actors\t\t\n'
            'rmdir\tstaging/Season 1\t\t\n'
            'rmdir\tstaging\t\t\n',
        )
        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertIn(
            'new paths differ only in case: '
            'shows/some.show/.actors/Some_Actor.jpg and '
            'shows/some.show/.actors/some_actor.jpg\n',
            ret.stdout,
        )

    def test_check_actor_image_of_the_library(t) -> None:
        kept = 'movies/film.three/.actors/Some_Actor.jpg'
        new = 'arrivals/three/.actors/Some_Actor.jpg'
        t.inputs['listing'].write_text(
            _actor_listing(
                {kept: 5, 'arrivals/three/Film.Three.mkv': 10, new: 5}
            )
        )
        t.inputs['damage'].write_text('')

        with t.subTest('keeps the image of the library'):
            out = t.root / 'kept-wins'
            t.inputs['catalog'].write_text(_LIBRARY_CATALOG)
            planned = run(*t.plan_arguments[:-1], str(out))

            ret = run(
                'check',
                '--listing', str(t.inputs['listing']),
                '--plan', str(out / 'plan.tsv'),
            )  # fmt: skip

            t.assertEqual(planned.returncode, 0, planned.stdout)
            rows = (out / 'plan.tsv').read_text().splitlines()
            t.assertIn(f'remove\t{new}\t_removed/{new}\t', rows)
            t.assertEqual(ret.returncode, 0, ret.stdout)

        with t.subTest('a remove rule lets the new image in'):
            out = t.root / 'kept-loses'
            t.inputs['catalog'].write_text(
                "[[rule]]\nmatch = '^movies/film[.]three/[.]actors/'\n"
                "action = 'remove'\n" + _LIBRARY_CATALOG
            )
            planned = run(*t.plan_arguments[:-1], str(out))

            ret = run(
                'check',
                '--listing', str(t.inputs['listing']),
                '--plan', str(out / 'plan.tsv'),
            )  # fmt: skip

            t.assertEqual(planned.returncode, 0, planned.stdout)
            rows = (out / 'plan.tsv').read_text().splitlines()
            t.assertIn(f'remove\t{kept}\t_removed/{kept}\t', rows)
            t.assertIn(f'move\t{new}\t{kept}\t', rows)
            t.assertEqual(ret.returncode, 0, ret.stdout)

    def test_plan_video_types(t) -> None:
        listing = t.inputs['listing'].read_text()
        streams = t.inputs['streams'].read_text()
        for extension in ('wmv', 'flv', 'ts'):
            with t.subTest(extension):
                old = f'{SHOW}/Show.One.S01E03.1080p.WEB-DL-GRP.{extension}'
                new = f'shows/show.one/show.one.s01e03.{extension}'
                container = f'{extension}-container'
                video = f'{extension}-video'
                audio = f'{extension}-audio'
                t.inputs['listing'].write_text(f'{listing}f\t10\t{old}\n')
                t.inputs['streams'].write_text(
                    f'{streams}\n{old}\t10\t{container}\t60\t\t{video}\t\t'
                    f'1920\t1080\t8\t\t\ten:{audio}:2:\t\t'
                )

                ret = run(*t.plan_arguments)

                t.assertEqual(ret.returncode, 0, ret.stdout)
                t.assertIn(
                    f'move\t{old}\t{new}\t\n',
                    (t.out / 'plan.tsv').read_text(),
                )
                t.assertIn(
                    f'  show.one.s01e03.{extension}:\n'
                    '    resolution: 1080p\n'
                    '    source: WEB-DL\n'
                    f'    video: {video}\n'
                    f'    audio: {audio} 2.0\n'
                    '    languages: en\n'
                    '    group: GRP\n',
                    (t.out / 'preview/shows/show.one/INFO.yaml').read_text(),
                )

    def test_plan_sami_subtitle(t) -> None:
        listing = t.inputs['listing'].read_text()
        old = (
            f'{SHOW}/Show.One.S01E01.First.Words.1080p.WEB-DL.x264-GRP.en.smi'
        )
        new = 'shows/show.one/show.one.s01e01.first.words.en.smi'
        t.inputs['listing'].write_text(f'{listing}f\t10\t{old}\n')

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertIn(f'move\t{old}\t{new}\t\n', (t.out / 'plan.tsv').read_text())

    def test_refused_listing_path(t) -> None:
        listing = t.inputs['listing'].read_text()
        empty_plan = t.root / 'empty.tsv'
        empty_plan.write_text('')
        check_arguments = (
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(empty_plan),
        )  # fmt: skip
        for name, path, expected in (
            ('absolute', '/abs/a.mkv',
             'listing path is absolute: /abs/a.mkv'),
            ('a .. part', 'Empty Folder/../../a.mkv',
             'listing path has a . or .. part: \'Empty Folder/../../a.mkv\''),
            ('a . part', 'Empty Folder/./a.mkv',
             'listing path has a . or .. part: \'Empty Folder/./a.mkv\''),
            ('an empty part', 'Empty Folder//a.mkv',
             'listing path has an empty part: \'Empty Folder//a.mkv\''),
            ('a line separator', 'Empty Folder/a\u2028b.mkv',
             ('listing path holds a control character: '
              '\'Empty Folder/a\\u2028b.mkv\'')),
            ('the other line breaks', f'Empty Folder/a{LINE_BREAKS}b.mkv',
             ('listing path holds a control character: \'Empty Folder/a'
              '\\x0b\\x0c\\x1c\\x1d\\x1e\\x85\\u2028\\u2029b.mkv\'')),
            ('a carriage return', 'Empty Folder/a\rf\t7\tb.mkv',
             ('listing path holds a control character: '
              '\'Empty Folder/a\\rf\\t7\\tb.mkv\'')),
            ('a control character', 'Empty Folder/a\x1b[2J\u202e.mkv',
             ('listing path holds a control character: '
              '\'Empty Folder/a\\x1b[2J\\u202e.mkv\'')),
            ('a code point that a YAML reader refuses',
             'Empty Folder/a\ufffeb.mkv',
             ('listing path holds U+FFFE or U+FFFF; give the file or the '
              'folder another name: \'Empty Folder/a\\ufffeb.mkv\'')),
        ):  # fmt: skip
            with t.subTest(name):
                t.inputs['listing'].write_text(f'{listing}f\t1\t{path}\n')

                ret = run(*t.plan_arguments)
                checked = run(*check_arguments)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(ret.stdout, f'plan stopped: {expected}\n')
                t.assertFalse(t.out.exists())
                t.assertEqual(checked.returncode, 1, checked.stderr)
                t.assertEqual(checked.stdout, f'check stopped: {expected}\n')
                t.assertEqual(checked.stderr, '')

    def test_bad_listing_line(t) -> None:
        listing = t.inputs['listing'].read_text()
        empty_plan = t.root / 'empty.tsv'
        empty_plan.write_text('')
        check_arguments = (
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(empty_plan),
        )  # fmt: skip
        for name, line, expected in (
            ('a space in place of a tab', 'f\t1 a.mkv',
             ('bad --listing line 1: 2 of 3 fields; '
              'kind, size and path, separated by tabs')),
            ('no tab', 'f 1 a.mkv',
             ('bad --listing line 1: 1 of 3 fields; '
              'kind, size and path, separated by tabs')),
            ('a size that is not a number', 'f\t1k\ta.mkv',
             "bad --listing line 1: size '1k'; a whole number of bytes"),
        ):  # fmt: skip
            with t.subTest(name):
                t.inputs['listing'].write_text(f'{line}\n{listing}')

                ret = run(*t.plan_arguments)
                checked = run(*check_arguments)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(ret.stdout, f'plan stopped: {expected}\n')
                t.assertFalse(t.out.exists())
                t.assertEqual(checked.returncode, 1, checked.stderr)
                t.assertEqual(checked.stdout, f'check stopped: {expected}\n')
                t.assertEqual(checked.stderr, '')

    def test_plan_without_regular_seasons(t) -> None:
        t.inputs['catalog'].write_text(
            CATALOG.replace('regular_seasons = 1\n', '')
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(
            ret.stdout,
            'plan stopped: show rule without regular_seasons: show.one\n',
        )
        t.assertFalse(t.out.exists())

    def test_plan_episode_digits_stops(t) -> None:
        seasons = 'regular_seasons = 1\n'
        rule = r"'^Show\\.One\\.'"
        episode = (
            f'{SHOW}/Show.One.S01E01.First.Words.1080p.WEB-DL.x264-GRP.mkv'
        )
        second = (
            "[[rule]]\nmatch = 'S01E02'\nshow = 'show.one'\n"
            f'{seasons}episode_digits = 3\n'
        )
        for case, catalog, expected in (
            (
                'an episode number with more digits than the rule gives',
                CATALOG.replace(
                    seasons,
                    f'{seasons}episode_digits = 2\nepisode_offset = 99\n',
                ),
                (
                    'episode number 100 needs more than 2 digits for show.one '
                    f'in the rule {rule}: {episode}'
                ),
            ),
            (
                'show rules that give and do not give the key',
                second + CATALOG,
                (
                    'show rules with different episode_digits: show.one; '
                    "rules 'S01E02' and '^Show\\.One\\.'"
                ),
            ),
        ):
            with t.subTest(case):
                t.inputs['catalog'].write_text(catalog)

                ret = run(*t.plan_arguments)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(ret.stderr, '')
                t.assertEqual(ret.stdout, f'plan stopped: {expected}\n')
                t.assertFalse(t.out.exists())

    def test_plan_bad_kept_entries_stops(t) -> None:
        t.inputs['catalog'].write_text(
            f"{CATALOG}[[rule]]\nmatch = 'x'\nkept_entries = true\n"
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(
            ret.stdout,
            "plan stopped: bad kept_entries in the rule 'x': True; "
            'a list of entry keys\n',
        )
        t.assertFalse(t.out.exists())

    def test_plan_bad_tagless_stops(t) -> None:
        t.inputs['catalog'].write_text(
            f"{CATALOG}[[rule]]\nmatch = 'x'\ntagless = 'no'\n"
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(
            ret.stdout,
            "plan stopped: bad tagless in the rule 'x': 'no'; true or false\n",
        )
        t.assertFalse(t.out.exists())

    def test_plan_readme_without_a_folder_stops(t) -> None:
        t.inputs['catalog'].write_text(
            f"{CATALOG}[[rule]]\nmatch = 'x'\nreadme = true\n"
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(
            ret.stdout,
            'plan stopped: readme without show, movie or other in the rule '
            "'x'; give the rule the folder of the README.md\n",
        )
        t.assertFalse(t.out.exists())

    def test_plan_other_name_without_a_stem(t) -> None:
        listing = t.inputs['listing'].read_text()
        t.inputs['listing'].write_text(f'{listing}f\t10\tClip.mp4\n')
        t.inputs['catalog'].write_text(
            f"{CATALOG}\n[[rule]]\nmatch = '^Clip\\.mp4$'\nother = 'clips'\n"
        )
        rule = r"'^Clip\\.mp4$'"

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(
            ret.stdout,
            'plan stopped: new name without a stem in the rule '
            f'{rule}: Clip.mp4\n',
        )
        t.assertFalse(t.out.exists())

    def test_plan_other_match_inside_the_file_name(t) -> None:
        listing = t.inputs['listing'].read_text()
        t.inputs['listing'].write_text(f'{listing}f\t10\tClip.mp4\n')
        t.inputs['catalog'].write_text(
            f"{CATALOG}\n[[rule]]\nmatch = '^Clip\\.'\nother = 'clips'\n"
        )
        rule = r"'^Clip\\.'"

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(
            ret.stdout,
            'plan stopped: match ends inside the file name in the rule '
            f'{rule}: Clip.mp4; end the match at a /\n',
        )
        t.assertFalse(t.out.exists())

    def test_plan_other_match_inside_a_folder_name(t) -> None:
        # Two cycles, because the match that the stop asks for lets the
        # second run pass.
        listing = t.inputs['listing'].read_text()
        t.inputs['listing'].write_text(
            f'{listing}d\t0\tJunk\nd\t0\tJunk/x\nf\t10\tJunk/x/Clip.mp4\n'
        )
        catalog = f"{CATALOG}\n[[rule]]\nmatch = '^Ju'\nother = 'misc'\n"
        t.inputs['catalog'].write_text(catalog)

        stopped = run(*t.plan_arguments)

        t.assertEqual(stopped.returncode, 1, stopped.stderr)
        t.assertEqual(stopped.stderr, '')
        t.assertEqual(
            stopped.stdout,
            "plan stopped: match ends inside a folder name in the rule '^Ju': "
            'Junk/x/Clip.mp4; end the match at a /\n',
        )
        t.assertFalse(t.out.exists())

        t.inputs['catalog'].write_text(catalog.replace('^Ju', '^Junk/'))
        passed = run(*t.plan_arguments)

        t.assertEqual(passed.returncode, 0, passed.stdout)
        t.assertIn(
            'move\tJunk/x/Clip.mp4\tmisc/x/clip.mp4\t\n',
            (t.out / 'plan.tsv').read_text(),
        )

    def test_plan_other_folder_without_a_name(t) -> None:
        listing = t.inputs['listing'].read_text()
        t.inputs['listing'].write_text(
            f'{listing}d\t0\tJunk\nd\t0\tJunk/___\nf\t10\tJunk/___/Clip.mp4\n'
        )
        t.inputs['catalog'].write_text(
            f"{CATALOG}\n[[rule]]\nmatch = '^Junk/'\nother = 'misc'\n"
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(
            ret.stdout,
            'plan stopped: new folder without a name in the rule '
            "'^Junk/': Junk/___/Clip.mp4\n",
        )
        t.assertFalse(t.out.exists())

    def test_plan_show_that_is_no_library_name(t) -> None:
        t.inputs['catalog'].write_text(
            CATALOG.replace("'show.one'", "'Show One'")
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(
            ret.stdout,
            "plan stopped: bad show in the rule '^Show\\\\.One\\\\.': "
            "'Show One'; give the library name, such as show.x: a text of "
            'words of a-z and 0-9, with one dot or hyphen between words\n',
        )
        t.assertFalse(t.out.exists())

        # The way out of the line: the library name.
        t.inputs['catalog'].write_text(CATALOG)

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)

    def test_plan_episode_over_4_digits(t) -> None:
        rule = (
            "[[rule]]\nmatch = 'S01E02[.]'\nshow = 'show.one'\n"
            'regular_seasons = 1\nepisode = {}\n'
        )
        t.inputs['catalog'].write_text(rule.format(12345678901) + CATALOG)

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(
            ret.stdout,
            "plan stopped: bad episode in the rule 'S01E02[.]': 12345678901; "
            'a whole number from 0 to 9999\n',
        )
        t.assertFalse(t.out.exists())

        # The way out of the line: a number of the range, here its end.
        t.inputs['catalog'].write_text(rule.format(9999) + CATALOG)

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)

    def test_episode_sum_out_of_range(t) -> None:
        rule = (
            "[[rule]]\nmatch = 'S01E02[.]'\nshow = 'show.one'\n"
            'regular_seasons = 1\nepisode = 3\nepisode_offset = {}\n'
        )
        line = (
            "bad sum of episode and episode_offset in the rule 'S01E02[.]': "
            '3 and -4; change episode_offset, so that the sum is from 0 to '
            '9999'
        )
        plan = t.root / 'plan.tsv'
        plan.write_text('')
        check_arguments = (
            'check',
            '--listing', str(t.inputs['listing']),
            '--catalog', str(t.inputs['catalog']),
            '--plan',
        )  # fmt: skip
        t.inputs['catalog'].write_text(rule.format(-4) + CATALOG)

        ret = run(*t.plan_arguments)
        checked = run(*check_arguments, str(plan))

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(ret.stdout, f'plan stopped: {line}\n')
        t.assertFalse(t.out.exists())
        t.assertEqual(checked.returncode, 1, checked.stderr)
        t.assertEqual(checked.stdout, f'check stopped: {line}\n')

        # The way out of the line: an offset that keeps the sum in the range.
        t.inputs['catalog'].write_text(rule.format(-1) + CATALOG)

        ret = run(*t.plan_arguments)
        checked = run(*check_arguments, str(t.out / 'plan.tsv'))

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertEqual(checked.returncode, 0, checked.stdout)

    def test_plan_number_over_4300_digits(t) -> None:
        rule = (
            "[[rule]]\nmatch = 'S01E02[.]'\nshow = 'show.one'\n"
            'regular_seasons = 1\nepisode = {}\n'
        )
        for form, number in (
            ('decimal', '9' * 5000),
            ('hexadecimal', '0x' + 'f' * 5000),
        ):
            with t.subTest(form):
                t.inputs['catalog'].write_text(rule.format(number) + CATALOG)

                ret = run(*t.plan_arguments)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(ret.stderr, '')
                t.assertEqual(
                    ret.stdout,
                    'plan stopped: number of over 4300 digits in the key '
                    "'episode'; write a shorter number\n",
                )
                t.assertFalse(t.out.exists())

        # The way out of the line: a shorter number.
        t.inputs['catalog'].write_text(rule.format(9999) + CATALOG)

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)

    def test_catalog_nested_too_deep(t) -> None:
        plan = t.root / 'plan.tsv'
        plan.write_text('')
        check_arguments = (
            'check',
            '--listing', str(t.inputs['listing']),
            '--catalog', str(t.inputs['catalog']),
            '--plan',
        )  # fmt: skip
        line = (
            'arrays or tables nested too deep in the catalog; write fewer '
            'levels\n'
        )
        for form, note in (
            ('arrays', f'note = {"[" * 2000}{"]" * 2000}\n'),
            ('a key of 900 parts', f'{".".join("a" * 900)} = 1\n'),
            ('a key of 2000 parts', f'{".".join("a" * 2000)} = 1\n'),
        ):
            with t.subTest(form):
                t.inputs['catalog'].write_text(note + CATALOG)

                ret = run(*t.plan_arguments)
                checked = run(*check_arguments, str(plan))

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(ret.stderr, '')
                t.assertEqual(ret.stdout, f'plan stopped: {line}')
                t.assertFalse(t.out.exists())
                t.assertEqual(checked.returncode, 1, checked.stderr)
                t.assertEqual(checked.stderr, '')
                t.assertEqual(checked.stdout, f'check stopped: {line}')

        # The way out of the line: fewer levels.
        t.inputs['catalog'].write_text(f'note = [[1]]\n{CATALOG}')

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)

    def test_plan_sub_episode_name(t) -> None:
        rule = r"'^Show\\.One\\.'"
        seasons = 'regular_seasons = 1\n'
        film = "movie = 'film.title.2001'\n\n"
        untitled = 'shows/show.one/show.one.s01e02'
        stops = (
            ("label = '9'", 'show.one.s01e02.9.mkv'),
            ("title = '3rd.time'", 'show.one.s01e01.3rd.time.mkv'),
        )
        passes = (
            (seasons, "label = '1080p'", f'{untitled}.1080p.mkv'),
            (seasons, "label = '0a'", f'{untitled}.0a.mkv'),
            (seasons, "title = '24.hours'",
             'shows/show.one/show.one.s01e01.24.hours.mkv'),
            (film, "label = '3d.hsbs'",
             'movies/film.title.2001/film.title.2001.3d.hsbs.mkv'),
        )  # fmt: skip

        for key, name in stops:
            with t.subTest(f'stops at {key}'):
                ruled = f'{seasons}{key}\n'
                t.inputs['catalog'].write_text(CATALOG.replace(seasons, ruled))

                ret = run(*t.plan_arguments)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(ret.stderr, '')
                t.assertEqual(
                    ret.stdout,
                    'plan stopped: episode name that Kodi reads as a '
                    f'sub-episode in the rule {rule}: {name}\n',
                )

        for anchor, key, new in passes:
            with t.subTest(f'passes {new}'):
                ruled = anchor.replace('\n', f'\n{key}\n', 1)
                t.inputs['catalog'].write_text(CATALOG.replace(anchor, ruled))

                ret = run(*t.plan_arguments)

                t.assertEqual(ret.returncode, 0, ret.stdout)
                t.assertIn(f'\t{new}\t', (t.out / 'plan.tsv').read_text())

    def test_plan_3d_label_of_a_rule(t) -> None:
        t.inputs['listing'].write_text(
            ''.join(
                f'{kind}\t10\t{path}\n' for kind, path in COLLECTION_LISTING
            )
        )
        t.inputs['damage'].write_text('')
        nfo = t.inputs['texts'] / 'staging/film.one/film.one.nfo'
        nfo.parent.mkdir(parents=True)
        nfo.write_text('<movie/>')
        without = (
            '3D label without a layout word in the rule '
            "'^staging/film[.]one/': write 3d.hsbs, 3d.htab, 3d.sbs, or "
            '3d.tab'
        )
        after = (
            '3D label with a word after the layout word in the rule '
            "'^staging/film[.]one/': '3d.hsbs.tab'"
        )
        for label, line in (
            ('3d', without),
            ('3d.hsbs.tab', after),
            ('3d.3d', without),
            ('en.3d', without),
            ('ja.en.3d', without),
        ):
            with t.subTest(label):
                t.inputs['catalog'].write_text(
                    COLLECTION_CATALOG.replace(
                        "movie = 'film.one'\n",
                        f"movie = 'film.one'\nlabel = '{label}'\n",
                    )
                )

                ret = run(*t.plan_arguments)

                t.assertEqual(ret.returncode, 1, ret.stdout)
                t.assertEqual(ret.stdout, f'plan stopped: {line}\n')
                t.assertFalse(t.out.exists())

    def test_plan_3d_label_in_the_old_order(t) -> None:
        film = "movie = 'film.title.2001'\n\n"
        labelled = film.replace('\n', "\nlabel = 'hsbs.3d'\n", 1)
        t.inputs['catalog'].write_text(CATALOG.replace(film, labelled))

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(
            ret.stdout,
            'plan stopped: 3D label in the old order in the rule '
            "'^Film\\\\.Title\\\\.': 'hsbs.3d'; write '3d.hsbs'\n",
        )
        t.assertFalse(t.out.exists())

        # The way out of the line: the label in the right order.
        labelled = labelled.replace("'hsbs.3d'", "'3d.hsbs'")
        t.inputs['catalog'].write_text(CATALOG.replace(film, labelled))

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)

    def test_plan_3d_episode_without_a_title(t) -> None:
        seasons = 'regular_seasons = 1\n'
        right = f"{seasons}label = '3d.hsbs'\n"

        # Each catalog takes the way out of the line before it.
        for ruled, line in (
            (
                f"{seasons}label = 'hsbs.3d'\n",
                (
                    '3D label in the old order in the rule '
                    "'^Show\\\\.One\\\\.': 'hsbs.3d'; write '3d.hsbs'"
                ),
            ),
            (
                right,
                (
                    '3D copy of an episode without a title: '
                    'Show.One.S01.1080p.WEB-DL.DDP5.1.x264-GRP[site]/'
                    'Show.One.S01E02.1080p.WEB-DL.x264-GRP.mkv: '
                    'set the key title in the rule'
                ),
            ),
        ):
            with t.subTest(line):
                t.inputs['catalog'].write_text(CATALOG.replace(seasons, ruled))

                ret = run(*t.plan_arguments)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(ret.stderr, '')
                t.assertEqual(ret.stdout, f'plan stopped: {line}\n')
                t.assertFalse(t.out.exists())

        titled = f"{right}title = 'pilot'\n"
        t.inputs['catalog'].write_text(CATALOG.replace(seasons, titled))

        planned = run(*t.plan_arguments)
        checked = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--catalog', str(t.inputs['catalog']),
            '--plan', str(t.out / 'plan.tsv'),
        )  # fmt: skip

        t.assertEqual(planned.returncode, 0, planned.stdout)
        t.assertEqual(checked.returncode, 0, checked.stdout)

    def test_plan_3d_episode_with_a_3d_part_in_its_title(t) -> None:
        old = 'shows/x/x.s01e01.hsbs.3d.pilot.mkv'
        t.inputs['listing'].write_text(
            ''.join(
                f'{kind}\t10\t{path}\n'
                for kind, path in [
                    ('d', ''),
                    ('d', 'shows'),
                    ('d', 'shows/x'),
                    ('f', old),
                ]
            )
        )
        t.inputs['damage'].write_text('')
        for label in ('3d.hsbs', 'ja.3d.hsbs'):
            with t.subTest(label):
                t.inputs['catalog'].write_text(
                    "[[rule]]\nmatch = '^shows/x/'\nshow = 'x'\n"
                    f"regular_seasons = 1\nlabel = '{label}'\n"
                )

                ret = run(*t.plan_arguments)

                t.assertEqual(ret.returncode, 1, ret.stdout)
                t.assertEqual(
                    ret.stdout,
                    'plan stopped: 3D copy of an episode with a 3D part in '
                    f'its title: {old}: set the key title in the rule\n',
                )
                t.assertFalse(t.out.exists())

    def test_plan_3d_episode_with_a_title_word_3d(t) -> None:
        old = 'shows/x/x.s01e01.pilot.mkv'
        new = 'shows/x/x.s01e01.the.3d.pilot.3d.hsbs.mkv'
        t.inputs['listing'].write_text(
            ''.join(
                f'{kind}\t10\t{path}\n'
                for kind, path in [
                    ('d', ''),
                    ('d', 'shows'),
                    ('d', 'shows/x'),
                    ('f', old),
                ]
            )
        )
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^shows/x/'\nshow = 'x'\nregular_seasons = 1\n"
            "label = '3d.hsbs'\ntitle = 'the.3d.pilot'\n"
        )

        planned = run(*t.plan_arguments)

        t.assertEqual(planned.returncode, 0, planned.stdout)
        t.assertIn(f'move\t{old}\t{new}\t\n', (t.out / 'plan.tsv').read_text())

        # check reads the table that plan writes, so the test runs both.
        checked = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(t.out / 'plan.tsv'),
        )  # fmt: skip

        t.assertEqual(checked.returncode, 0, checked.stdout)

    def test_check_two_3d_parts_in_a_name(t) -> None:
        old = 'shows/x/x.s01e01.hsbs.3d.pilot.mkv'
        new = 'shows/x/x.s01e01.hsbs.3d.pilot.3d.hsbs.mkv'
        t.inputs['listing'].write_text(
            ''.join(
                f'{kind}\t10\t{path}\n'
                for kind, path in [
                    ('d', ''),
                    ('d', 'shows'),
                    ('d', 'shows/x'),
                    ('f', old),
                ]
            )
        )
        t.out.mkdir()
        (t.out / 'plan.tsv').write_text(f'move\t{old}\t{new}\t\n')

        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(t.out / 'plan.tsv'),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(
            ret.stdout,
            'note: no preview folder: INFO.yaml cover not tested\n'
            f'two 3D parts in the name: {new}\n'
            'check failed: 1 problem\n',
        )

    def test_plan_ruling_id(t) -> None:
        suffix = (
            f"; rule '^{FILM}/notes\\\\.txt$'; a text of a-z, 0-9, dot and "
            'hyphen, with a-z or 0-9 first'
        )
        for ruling_id, expected in (
            ('"\\r"', "bad ruling: '\\r'"),
            ('"\\nrmdir\\tunlisted-empty\\t\\t"',
             "bad ruling: '\\nrmdir\\tunlisted-empty\\t\\t'"),
            ('"\\ncreate\\t\\tzz/note.md\\t"',
             "bad ruling: '\\ncreate\\t\\tzz/note.md\\t'"),
        ):  # fmt: skip
            with t.subTest('stops at a ruling of another form', id=ruling_id):
                t.inputs['catalog'].write_text(
                    CATALOG.replace("'notes-case'", ruling_id)
                )

                ret = run(*t.plan_arguments)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(
                    ret.stdout, f'plan stopped: {expected}{suffix}\n'
                )
                t.assertFalse(t.out.exists())

        with t.subTest('stops at an id of another form that no rule names'):
            t.inputs['catalog'].write_text(
                CATALOG.replace("id = 'notes-case'", 'id = "\\r"')
            )

            ret = run(*t.plan_arguments)

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                "plan stopped: bad ruling id: '\\r'; a text of a-z, 0-9, dot "
                'and hyphen, with a-z or 0-9 first\n',
            )
            t.assertFalse(t.out.exists())

    def test_plan_table_control_characters(t) -> None:
        t.inputs['catalog'].write_text(
            CATALOG.replace(
                "Title\\.'\nmovie = 'film.title.2001'\n\n[[ruling]]",
                "Title\\.[^/]+/'\n"
                'other = "clips/a\\t\\ncreate\\t\\tzz"\n\n[[ruling]]',
            )
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(
            ret.stdout,
            'plan stopped: plan row 2 new field holds a control character: '
            'clips/a\\t\\ncreate\\t\\tzz/'
            'film.title.2001.1080p.bluray.x264-mov.mkv\n',
        )
        t.assertFalse(t.out.exists())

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
                'note: no planned INFO.yaml: shows/x\n'
                'row for an unlisted file: Empty Folder/x.mkv; '
                'not a file in --listing: run plan\n'
                'name breaks the rules: shows/x/X.mkv; X.mkv: use words of '
                'a-z and 0-9, with a dot or a dash between two words\n'
                'not an episode name: shows/x/X.mkv\n'
                'folder Empty Folder is removed before a row inside it\n'
                'check failed: 4 problems\n',
            )

    def test_check_shared_new_path(t) -> None:
        plan = t.root / 'hand' / 'plan.tsv'
        plan.parent.mkdir()
        t.inputs['listing'].write_text(
            'f\t10\ta/poster.jpg\nf\t10\tb/poster.jpg\n'
        )
        plan.write_text(
            'move\ta/poster.jpg\tshows/x/poster.jpg\t\n'
            'move\tb/poster.jpg\tshows/x/poster.jpg\t\n'
        )

        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(plan),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertIn(
            'new path used 2 times: shows/x/poster.jpg; '
            'rows of a/poster.jpg and b/poster.jpg\n',
            ret.stdout,
        )

    def test_check_stops(t) -> None:
        run(*t.plan_arguments)
        listing = str(t.inputs['listing'])

        with t.subTest('stops at a plan folder'):
            ret = run('check', '--listing', listing, '--plan', str(t.out))

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                'check stopped: plan table is a folder: '
                f'use {t.out}/plan.tsv\n',
            )
            t.assertEqual(ret.stderr, '')

        with t.subTest('stops at a plan table that is not UTF-8'):
            plan = t.out / 'plan.tsv'
            plan.write_bytes(b'keep\t\xff\n')

            ret = run('check', '--listing', listing, '--plan', str(plan))

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                f'check stopped: bad table {plan}: line 1 is not UTF-8; '
                'save the file as UTF-8\n',
            )
            t.assertEqual(ret.stderr, '')

    def test_check_control_characters(t) -> None:
        run(*t.plan_arguments)
        with (t.out / 'plan.tsv').open('a') as table:
            table.write('delete\tEmpty Folder/a\x1b[2J\x9b\u202e.mkv\t\t\n')

        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(t.out / 'plan.tsv'),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1)
        t.assertIn(
            'row for an unlisted file: '
            'Empty Folder/a\\x1b[2J\\x9b\\u202e.mkv; '
            'not a file in --listing: run plan\n',
            ret.stdout,
        )
        t.assertIsNone(RAW_CONTROL.search(ret.stdout + ret.stderr))

    def test_check_line_breaks(t) -> None:
        run(*t.plan_arguments)
        with (t.out / 'plan.tsv').open('a') as table:
            table.write(f'delete\tEmpty Folder/a{LINE_BREAKS}b.mkv\t\t\n')

        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(t.out / 'plan.tsv'),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertIn(
            "path holds a control character: 'Empty Folder/a"
            "\\x0b\\x0c\\x1c\\x1d\\x1e\\x85\\u2028\\u2029b.mkv'\n",
            ret.stdout,
        )

    def test_check_carriage_return(t) -> None:
        run(*t.plan_arguments)
        table = t.out / 'plan.tsv'
        rows = table.read_bytes()
        for name, data, expected in (
            ('in a ruling field',
             rows.replace(b'\tnotes-case\n', b'\tnotes-case\r\n'),
             f"row has a bad ruling 'notes-case\\r': {FILM}/notes.txt\n"),
            ('in a path',
             rows + b'delete\tEmpty Folder/a\rb.mkv\t\t\n',
             'path holds a control character: \'Empty Folder/a\\rb.mkv\'\n'),
        ):  # fmt: skip
            with t.subTest(name):
                table.write_bytes(data)

                ret = run(
                    'check',
                    '--listing', str(t.inputs['listing']),
                    '--plan', str(table),
                )  # fmt: skip

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertIn(expected, ret.stdout)

    def test_check_ruling_field(t) -> None:
        run(*t.plan_arguments)
        table = t.out / 'plan.tsv'
        table.write_text(
            table.read_text().replace('\tnotes-case\n', '\tNotes\x1bcase\n')
        )

        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(table),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(
            ret.stdout,
            f"row has a bad ruling 'Notes\\x1bcase': {FILM}/notes.txt\n"
            'check failed: 1 problem\n',
        )

    def test_check_unlisted_folder(t) -> None:
        run(*t.plan_arguments)
        with (t.out / 'plan.tsv').open('a') as table:
            table.write('rmdir\tunlisted-empty\t\t\n')

        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(t.out / 'plan.tsv'),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(
            ret.stdout,
            'rmdir row for an unlisted folder: unlisted-empty; not a folder '
            'in --listing: run plan\n'
            'check failed: 1 problem\n',
        )

    def test_check_refused_path(t) -> None:
        run(*t.plan_arguments)
        with (t.out / 'plan.tsv').open('a') as table:
            table.write(
                'delete\t/abs/a.mkv\t\t\n'
                'move\tEmpty Folder/x.mkv\tshows/../../b.mkv\t\n'
                'rmdir\tEmpty Folder/.\t\t\n'
                'delete\tEmpty Folder//x.mkv\t\t\n'
                'delete\tEmpty Folder/a\x1b[2J\u202e.mkv\t\t\n'
            )

        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(t.out / 'plan.tsv'),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1)
        for line in (
            'path is absolute: /abs/a.mkv\n',
            'path has a . or .. part: shows/../../b.mkv\n',
            "path has a . or .. part: 'Empty Folder/.'\n",
            "path has an empty part: 'Empty Folder//x.mkv'\n",
            (
                'path holds a control character: '
                "'Empty Folder/a\\x1b[2J\\u202e.mkv'\n"
            ),
        ):
            t.assertIn(line, ret.stdout)

    def test_check_image_beside_kept_image(t) -> None:
        kept = 'shows/show.x/poster.png'
        ret = check_table(
            t,
            f'f\t10\t{kept}\nf\t10\tnew/poster.jpg\n',
            f'keep\t{kept}\t{kept}\t\n'
            'move\tnew/poster.jpg\tshows/show.x/poster.jpg\t\n',
        )

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertIn(
            'new image beside a kept image of the same stem: '
            'shows/show.x/poster.jpg and shows/show.x/poster.png; give 1 of '
            "the 2 a rule with action = 'remove'\ncheck failed: 1 problem\n",
            ret.stdout,
        )

    def test_check_nfo_beside_kept_movie_nfo(t) -> None:
        kept = 'movies/film.c.2001/movie.nfo'
        ret = check_table(
            t,
            f'f\t10\t{kept}\nf\t10\tnew/film.nfo\n',
            f'keep\t{kept}\t{kept}\t\n'
            'move\tnew/film.nfo\tmovies/film.c.2001/film.c.2001.nfo\t\n',
        )

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertIn(
            'new .nfo file beside a kept movie.nfo: '
            'movies/film.c.2001/film.c.2001.nfo and '
            'movies/film.c.2001/movie.nfo; give 1 of the 2 a rule with '
            "action = 'remove'\ncheck failed: 1 problem\n",
            ret.stdout,
        )

    def test_check_episode_in_film_folder(t) -> None:
        folder = 'shows/show.x/s01.film.c.2001'
        kept = f'{folder}/.nomedia'
        ret = check_table(
            t,
            f'f\t0\t{kept}\nf\t10\tnew/a.mkv\n',
            f'keep\t{kept}\t{kept}\t\n'
            f'move\tnew/a.mkv\t{folder}/show.x.s01e02.two.mkv\t\n',
        )

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertIn(
            f'film folder {folder} holds a regular episode and a .nomedia '
            'file: show.x.s01e02.two.mkv and .nomedia; place the episode in '
            'its season folder, or give .nomedia a rule with action = '
            "'remove'\ncheck failed: 1 problem\n",
            ret.stdout,
        )

    def test_check_collection_stack(t) -> None:
        t.inputs['listing'].write_text(
            ''.join(f'{kind}\t10\t{path}\n' for kind, path in COPIES_LISTING)
        )
        table = t.root / 'plan.tsv'
        table.write_text(COPIES_TABLE)

        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(table),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(
            ret.stdout,
            'note: no preview folder: INFO.yaml cover not tested\n'
            'create row without its file in the preview folder of the plan: '
            'movies/x/010.0.film.one.2001/INFO.yaml; put the file there, or '
            'run plan again with the listing and the catalog of this plan\n'
            'create row without its file in the preview folder of the plan: '
            'movies/x/020.0.film.two.2002/INFO.yaml; put the file there, or '
            'run plan again with the listing and the catalog of this plan\n'
            'Kodi stacks film.one.2001.a.mkv and film.one.2001.b.mkv in '
            'movies/x/010.0.film.one.2001\n'
            'check failed: 3 problems\n',
        )

    def test_film_in_parts(t) -> None:
        parts = {f'staging/{part}.avi': part for part in (1, 2)}
        t.inputs['listing'].write_text(
            'd\t0\tstaging\n' + ''.join(f'f\t10\t{old}\n' for old in parts)
        )
        t.inputs['catalog'].write_text(
            ''.join(
                f"[[rule]]\nmatch = '{old}'\nmovie = 'film.x'\npart = {part}\n"
                for old, part in parts.items()
            )
        )

        planned = run(*t.plan_arguments)
        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(t.out / 'plan.tsv'),
        )  # fmt: skip

        t.assertEqual(planned.returncode, 0, planned.stdout + planned.stderr)
        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertEqual(
            (t.out / 'plan.tsv').read_text().splitlines()[:2],
            [
                f'move\t{old}\tmovies/film.x/film.x.cd{part}.avi\t'
                for old, part in parts.items()
            ],
        )

    def test_check_film_folders_with_a_year(t) -> None:
        t.inputs['listing'].write_text(
            'd\t0\tstaging\nf\t10\tstaging/a.mkv\nf\t10\tstaging/b.mkv\n'
        )
        table = t.root / 'plan.tsv'
        table.write_text(
            'move\tstaging/a.mkv\t'
            'movies/film.four.2004/film.four.hsbs.3d.mkv\t\n'
            'move\tstaging/b.mkv\t'
            'movies/film.five.2005/film.five.extended.2005.mkv\t\n'
            'rmdir\tstaging\t\t\n'
        )

        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(table),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(
            ret.stdout,
            'note: no preview folder: INFO.yaml cover not tested\n'
            "Kodi reads 'film four hsbs' from "
            'movies/film.four.2004/film.four.hsbs.3d.mkv\n'
            'check failed: 1 problem\n',
        )

    def test_check_movie_folders(t) -> None:
        staged = 'staging/Two.Films.Pack'
        moves = {
            'Film.One.2001.mkv': 'movies/two.films/film.one.2001.mkv',
            'Film.One.2001.nfo': 'movies/two.films/film.one.2001.nfo',
            'Film.One.2001-poster.jpg': (
                'movies/two.films/film.one.2001-poster.jpg'
            ),
            'Film.Two.2003.mkv': 'movies/two.films/film.two.2003.mkv',
            '.actors/Some_Actor.jpg': (
                'movies/two.films/.actors/Some_Actor.jpg'
            ),
            'Film.Three.mkv': 'movies/film.three/film.three.mkv',
        }
        folders = ['staging', staged, f'{staged}/.actors']
        t.inputs['listing'].write_text(
            ''.join(f'd\t0\t{folder}\n' for folder in folders)
            + ''.join(f'f\t10\t{staged}/{old}\n' for old in moves)
        )
        table = t.root / 'plan.tsv'
        table.write_text(
            ''.join(
                f'move\t{staged}/{old}\t{new}\t\n'
                for old, new in moves.items()
            )
            + ''.join(f'rmdir\t{folder}\t\t\n' for folder in reversed(folders))
        )

        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(table),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(
            ret.stdout,
            'note: no preview folder: INFO.yaml cover not tested\n'
            "Kodi reads 'film one' 2001 from "
            'movies/two.films/film.one.2001.mkv\n'
            "Kodi reads 'film two' 2003 from "
            'movies/two.films/film.two.2003.mkv\n'
            'check failed: 2 problems\n',
        )

    def test_check_video_below_a_movie_folder(t) -> None:
        t.inputs['listing'].write_text(
            'd\t0\tstaging\nf\t10\tstaging/a.mkv\nf\t10\tstaging/b.mp4\n'
        )
        table = t.root / 'plan.tsv'
        table.write_text(
            'move\tstaging/a.mkv\tmovies/film.2001/clips/film.2001.mkv\t\n'
            'move\tstaging/b.mp4\tmovies/film.2001/extras/film.2001.mp4\t\n'
            'rmdir\tstaging\t\t\n'
        )

        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(table),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(
            ret.stdout,
            'note: no preview folder: INFO.yaml cover not tested\n'
            'video below a movie folder: '
            'movies/film.2001/clips/film.2001.mkv\n'
            'check failed: 1 problem\n',
        )

    def test_check_episode_widths(t) -> None:
        t.inputs['listing'].write_text(
            ''.join(f'f\t10\t{path}\n' for path in WIDTHS_LISTING)
        )
        table = t.root / 'plan.tsv'
        table.write_text(WIDTHS_TABLE)

        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(table),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(
            ret.stdout,
            'note: no preview folder: INFO.yaml cover not tested\n'
            'note: no catalog: INFO.yaml entry of kept videos not tested\n'
            'episode numbers of 2 and 3 digits in shows/show.one/s01: '
            'show.one.s01e01.first.mkv, show.one.s01e100.last.mkv\n'
            'check failed: 1 problem\n',
        )

    def test_check_two_widths_in_two_folders(t) -> None:
        listing = t.root / 'folders.tsv'
        plan = t.root / 'folders-plan.tsv'
        kept = 'shows/show.one/s00/show.one.s00e01.first.mkv'
        listing.write_text(f'f\t10\t{kept}\nf\t10\tstaging/b.mkv\n')
        plan.write_text(
            f'keep\t{kept}\t{kept}\t\n'
            'move\tstaging/b.mkv\t'
            'shows/show.one/s01/show.one.s01e100.next.mkv\t\n'
        )

        ret = run('check', '--listing', str(listing), '--plan', str(plan))

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertEqual(
            ret.stdout,
            'note: no preview folder: INFO.yaml cover not tested\n'
            'note: no catalog: INFO.yaml entry of kept videos not tested\n'
            'check passed: 2 rows\n',
        )

    def test_check_bad_line(t) -> None:
        folder = t.root / 'bad-line'
        (folder / 'preview').mkdir(parents=True)
        listing = folder / 'listing.tsv'
        plan = folder / 'plan.tsv'
        listing.write_text('f\t1\tKept/x.mkv\n')
        plan.write_text('keep\tKept/x.mkv\tKept/x.mkv\t\nx\n')

        ret = run('check', '--listing', str(listing), '--plan', str(plan))

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(
            ret.stdout, 'bad line 2: 1 field\ncheck failed: 1 problem\n'
        )

    def test_check_long_number_in_a_folder_name(t) -> None:
        folder = t.root / 'long-number'
        (folder / 'preview').mkdir(parents=True)
        listing = folder / 'listing.tsv'
        plan = folder / 'plan.tsv'
        listing.write_text('f\t1\tNew/a.mkv\n')
        for count in (256, 5000):
            with t.subTest(count=count):
                name = f'{"9" * count}.2001'
                plan.write_text(
                    f'move\tNew/a.mkv\tmovies/{name}/{name}.mkv\t\n'
                )

                ret = run(
                    'check', '--listing', str(listing), '--plan', str(plan)
                )

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(
                    ret.stdout,
                    'number of over 255 digits in a path of the row: move '
                    '"New/a.mkv"; correct the path in plan.tsv, or write the '
                    'plan again\ncheck failed: 1 problem\n',
                )

    def test_check_sami_subtitle_name(t) -> None:
        old = 'staging/Some.Show.S01E01.Pilot'
        listing = t.root / 'sami.tsv'
        plan = t.root / 'sami-plan.tsv'
        listing.write_text(f'f\t9\t{old}.mkv\nf\t9\t{old}.smi\n')
        plan.write_text(
            f'move\t{old}.mkv\tshows/some.show/some.show.s01e01.pilot.mkv\t\n'
            f'move\t{old}.smi\tshows/some.show/other.name.ko.smi\t\n'
        )

        ret = run('check', '--listing', str(listing), '--plan', str(plan))

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(
            ret.stdout,
            'note: no preview folder: INFO.yaml cover not tested\n'
            'not a subtitle name: shows/some.show/other.name.ko.smi\n'
            'check failed: 1 problem\n',
        )

    def test_check_video_without_an_info_entry(t) -> None:
        planned, ret = _cover_check(
            t.inputs,
            t.plan_arguments,
            t.root / 'past-the-range',
            _COVER_SHOW.format(seasons=1),
            (_cover_episode(1, 1), _cover_episode(1, 2)),
            (
                (
                    'staging/Cover.Show.S01E05.Ep5.ts',
                    'shows/cover.show/cover.show.s01e05.ep5.ts',
                ),
            ),
        )

        t.assertEqual(planned.returncode, 0, planned.stdout)
        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(
            ret.stdout,
            'video without an INFO.yaml entry: '
            'shows/cover.show/cover.show.s01e05.ep5.ts\n'
            'check failed: 1 problem\n',
        )

    def test_check_kept_video_without_an_info_entry(t) -> None:
        out = t.root / 'in-place'
        _cover_check(
            t.inputs,
            t.plan_arguments,
            out,
            _KEPT_SHOW_CATALOG,
            ('shows/x/x.s01e01.pilot.mkv',),
        )
        (out / 'preview/shows/x/INFO.yaml').write_text(
            'files:\n  x.s01e02.mkv:\n'
        )

        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(out / 'plan.tsv'),
            '--catalog', str(t.inputs['catalog']),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(
            ret.stdout,
            'video without an INFO.yaml entry: shows/x/x.s01e01.pilot.mkv\n'
            'check failed: 1 problem\n',
        )

    def test_check_kept_entry_without_its_key(t) -> None:
        out = t.root / 'kept-entry'
        old_info = t.inputs['texts'] / 'shows/x/INFO.yaml'
        old_info.parent.mkdir(parents=True)
        old_info.write_text('files:\n  x.s01e02.mkv:\n')
        planned, _ = _cover_check(
            t.inputs,
            t.plan_arguments,
            out,
            _KEPT_ENTRY_RULES + _KEPT_SHOW_CATALOG,
            (
                'shows/x/INFO.yaml',
                'shows/x/x.s01e01.pilot.mkv',
                'shows/x/x.s01e02.mkv',
            ),
        )
        (out / 'preview/shows/x/INFO.yaml').write_text(
            'files:\n  x.s01e01.pilot.mkv:\n'
        )

        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(out / 'plan.tsv'),
            '--catalog', str(t.inputs['catalog']),
        )  # fmt: skip

        t.assertEqual(planned.returncode, 0, planned.stdout)
        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(
            ret.stdout,
            'planned INFO.yaml without a kept entry: '
            'x.s01e02.mkv in shows/x/INFO.yaml\n'
            'check failed: 1 problem\n',
        )

    def test_check_kept_video_without_a_catalog(t) -> None:
        planned, ret = _cover_check(
            t.inputs,
            t.plan_arguments,
            t.root / 'in-place',
            _KEPT_SHOW_CATALOG,
            ('shows/x/x.s01e01.pilot.mkv',),
        )

        t.assertEqual(planned.returncode, 0, planned.stdout)
        t.assertEqual(ret.returncode, 0, ret.stderr)
        t.assertEqual(
            ret.stdout,
            'note: no catalog: INFO.yaml entry of kept videos not tested\n'
            'check passed: 2 rows\n',
        )

    def test_check_videos_with_info_entries(t) -> None:
        show = _COVER_SHOW.format(seasons=1)
        episodes = tuple(_cover_episode(1, episode) for episode in (1, 2, 3))
        span = tuple(
            _cover_episode(season, episode)
            for season in (1, 2)
            for episode in (1, 2)
        )  # fmt: skip
        extras = tuple(
            f'extra/Cover.Show.{name}.WEB-DL-GRP.mkv'
            for name in ('Making.Of', 'Trailer', 'S01E02.Clip')
        )
        copies = tuple(
            f'staging/{label}/Cover.Show.S01E01.Ep1.WEB-DL-GRP.mkv'
            for label in ('a', 'b')
        )
        old_info = t.inputs['texts'] / 'shows/a/INFO.yaml'
        old_info.parent.mkdir(parents=True)
        old_info.write_text(
            'files:\n  a.s01e01.ep1.mkv:\n    source: WEB-DL\n    group: OLD\n'
        )
        kept_info = t.inputs['texts'] / 'shows/x/INFO.yaml'
        kept_info.parent.mkdir(parents=True)
        kept_info.write_text(_COVER_KEPT_INFO)

        kept_note = (
            'note: no catalog: INFO.yaml entry of kept videos not tested\n'
        )
        for label, catalog, files, note in (
            ('a range key of episodes', show, episodes, ''),
            ('a season span', _COVER_SHOW.format(seasons=2), span, ''),
            ('a film folder', _COVER_FILM,
             ('staging/Cover.Film.2001.1080p.WEB-DL-GRP.mkv',), ''),
            ('an extras key', show + _COVER_EXTRAS,
             (*episodes, *extras), ''),
            ('two placed copies', _COVER_COPIES,
             (*copies, *episodes[1:]), ''),
            ('a carried entry', _COVER_CARRIED,
             ('shows/a/INFO.yaml', 'shows/a/a.s01e01.ep1.mkv'), ''),
            ('a renamed copy beside a kept range key', _COVER_KEPT_RANGE,
             _COVER_KEPT_FILES, kept_note),
            ('two kept copies beside a kept range key', _COVER_KEPT_COPIES,
             _COVER_KEPT_COPY_FILES, kept_note),
        ):  # fmt: skip
            with t.subTest(label):
                planned, ret = _cover_check(
                    t.inputs,
                    t.plan_arguments,
                    t.root / label.replace(' ', '-'),
                    catalog,
                    files,
                )

                t.assertEqual(planned.returncode, 0, planned.stdout)
                t.assertEqual(ret.returncode, 0, ret.stdout)
                t.assertRegex(
                    ret.stdout,
                    rf'\A{re.escape(note)}check passed: \d+ rows\n\Z',
                )

    def test_check_videos_without_their_own_info_key(t) -> None:
        old_info = t.inputs['texts'] / 'shows/x/INFO.yaml'
        old_info.parent.mkdir(parents=True)
        old_info.write_text(_COVER_KEPT_INFO)

        for label, catalog, files, hand, expected in (
            (
                'a hand copy of an episode under a range key',
                _COVER_SHOW.format(seasons=1),
                (_cover_episode(1, 1), _cover_episode(1, 2)),
                (
                    'staging/Cover.Show.S01E01.Ep1.3D.HSBS.ts',
                    'shows/cover.show/cover.show.s01e01.hsbs.3d.ep1.ts',
                ),
                (
                    'video without its own INFO.yaml key: '
                    'shows/cover.show/cover.show.s01e01.ep1.mkv\n'
                    'video without its own INFO.yaml key: '
                    'shows/cover.show/cover.show.s01e01.hsbs.3d.ep1.ts\n'
                    'check failed: 2 problems\n'
                ),
            ),
            (
                'a kept video and a hand row of one episode',
                _COVER_KEPT_RANGE,
                _COVER_KEPT_FILES,
                (
                    'staging/Show.X.S01E02.Hand.mkv',
                    'shows/x/x.s01e02.hand.mkv',
                ),
                (
                    'note: no catalog: INFO.yaml entry of kept videos not tested\n'
                    'video without its own INFO.yaml key: '
                    'shows/x/x.s01e02.hand.mkv\n'
                    'video without its own INFO.yaml key: '
                    'shows/x/x.s01e02.second.mkv\n'
                    'check failed: 2 problems\n'
                ),
            ),
        ):
            with t.subTest(label):
                planned, ret = _cover_check(
                    t.inputs,
                    t.plan_arguments,
                    t.root / label.replace(' ', '-'),
                    catalog,
                    files,
                    (hand,),
                )

                t.assertEqual(planned.returncode, 0, planned.stdout)
                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(ret.stdout, expected)

    def test_check_hand_rows_without_a_planned_info(t) -> None:
        planned, ret = _cover_check(
            t.inputs,
            t.plan_arguments,
            t.root / 'hand-rows',
            _COVER_SHOW.format(seasons=1),
            (_cover_episode(1, 1), _cover_episode(1, 2)),
            (
                (
                    'staging/Hand.Show.S01E01.Ep1.ts',
                    'shows/hand.show/hand.show.s01e01.ep1.ts',
                ),
                (
                    'staging/Hand.Film.2001.mkv',
                    'movies/hand.film.2001/hand.film.2001.mkv',
                ),
            ),
        )

        t.assertEqual(planned.returncode, 0, planned.stdout)
        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertRegex(
            ret.stdout,
            r'\Anote: no planned INFO\.yaml: movies/hand\.film\.2001, '
            r'shows/hand\.show\ncheck passed: \d+ rows\n\Z',
        )

    def test_plan_stops_at_a_text_copy(t) -> None:
        copy = t.inputs['texts'] / 'shows/x/INFO.yaml'
        copy.parent.mkdir(parents=True)
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^shows/x/INFO\\.yaml$'\n"
            "action = 'remove'\n\n"
            "[[rule]]\nmatch = '^staging/'\nshow = 'x'\n"
            'regular_seasons = 1\n'
        )
        t.inputs['listing'].write_text(
            'f\t7\tshows/x/INFO.yaml\nf\t10\tstaging/X.S01E05.mkv\n'
        )
        for text, reason in (
            (
                '',
                (
                    'text copy of 0 bytes, where the listing holds 7: '
                    'shows/x/INFO.yaml; copy the file from the drive again, '
                    'or scan the drive again when the file changed'
                ),
            ),
            (
                None,
                (
                    'no file shows/x/INFO.yaml, or no text copy of it: copy '
                    'the file from the '
                    'drive to that path below the folder of --texts, or scan '
                    'the drive again when it does not hold the file'
                ),
            ),
        ):
            with t.subTest(reason):
                copy.unlink(missing_ok=True)
                if text is not None:
                    copy.write_text(text)

                ret = run(*t.plan_arguments)

                t.assertEqual(
                    (ret.returncode, ret.stdout),
                    (1, f'plan stopped: {reason}\n'),
                )
                t.assertFalse(t.out.exists())

    def test_plan_kept_files_take_the_width_of_a_new_episode(t) -> None:
        old_info = t.inputs['texts'] / 'shows/x/INFO.yaml'
        old_info.parent.mkdir(parents=True)
        old_info.write_text('files:\n  x.s01e99.d.mkv:\n    group: OLD\n')
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^shows/x/INFO\\.yaml$'\n"
            "action = 'remove'\n"
            "kept_entries = ['x.s01e99.d.mkv']\n\n"
            "[[rule]]\nmatch = '^shows/'\naction = 'keep'\n\n"
            "[[rule]]\nmatch = '^staging/'\nshow = 'x'\n"
            'regular_seasons = 2\n'
        )
        t.inputs['listing'].write_text(
            'f\t10\tshows/x/INFO.yaml\n'
            'f\t10\tshows/x/s01/x.s01e99.d.en.srt\n'
            'f\t10\tshows/x/s01/x.s01e99.d.mkv\n'
            'f\t10\tstaging/X.S01E100.mkv\n'
        )
        list_copies(t.inputs['listing'], t.inputs['texts'])

        planned = run(*t.plan_arguments)
        checked = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(t.out / 'plan.tsv'),
            '--catalog', str(t.inputs['catalog']),
        )  # fmt: skip

        t.assertEqual(planned.returncode, 0, planned.stdout)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        for row in (
            (
                'move\tshows/x/s01/x.s01e99.d.en.srt\t'
                'shows/x/s01/x.s01e099.d.en.srt\t'
            ),
            'move\tshows/x/s01/x.s01e99.d.mkv\tshows/x/s01/x.s01e099.d.mkv\t',
            'move\tstaging/X.S01E100.mkv\tshows/x/s01/x.s01e100.mkv\t',
        ):
            with t.subTest(row):
                t.assertIn(row, rows)
        t.assertIn(
            'shows/x/s01 takes 3 digits for episode 100: 2 files renamed',
            planned.stdout.splitlines(),
        )
        t.assertIn(
            '  x.s01e099.d.mkv:\n    group: OLD\n',
            (t.out / 'preview/shows/x/INFO.yaml').read_text(),
        )
        t.assertEqual(checked.returncode, 0, checked.stdout)

    def test_plan_kept_copies_take_the_width_of_a_new_episode(t) -> None:
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^shows/'\naction = 'keep'\n\n"
            "[[rule]]\nmatch = '^staging/'\nshow = 'x'\n"
            'regular_seasons = 2\n'
        )
        t.inputs['listing'].write_text(
            'f\t10\tshows/x/s01/x.s01e01.a.1080p.mkv\n'
            'f\t10\tshows/x/s01/x.s01e01.a.720p.mkv\n'
            'f\t10\tshows/x/s01/x.s01e03e04.c.mkv\n'
            'f\t10\tstaging/X.S01E100.mkv\n'
        )

        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        for row in (
            (
                'move\tshows/x/s01/x.s01e01.a.1080p.mkv\t'
                'shows/x/s01/x.s01e001.a.1080p.mkv\t'
            ),
            (
                'move\tshows/x/s01/x.s01e01.a.720p.mkv\t'
                'shows/x/s01/x.s01e001.a.720p.mkv\t'
            ),
            (
                'move\tshows/x/s01/x.s01e03e04.c.mkv\t'
                'shows/x/s01/x.s01e003e004.c.mkv\t'
            ),
        ):
            with t.subTest(row):
                t.assertIn(row, rows)
        t.assertIn('rulings: 0', ret.stdout.splitlines())

    def test_plan_renames_kept_files_back_to_2_digits_once(t) -> None:
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^shows/'\naction = 'keep'\n\n"
            "[[rule]]\nmatch = '^staging/'\nshow = 'x'\n"
            'regular_seasons = 2\n'
        )
        t.inputs['listing'].write_text(
            'f\t10\tshows/x/s01/x.s01e007.a.mkv\n'
            'f\t10\tshows/x/s01/x.s01e007.a.en.srt\n'
            'f\t10\tshows/x/s01/x.s01e008.b.mkv\n'
            'f\t10\tstaging/X.S01E12.mkv\n'
        )

        # The first plan writes the names that the second plan reads.
        ret = run(*t.plan_arguments)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertIn(
            'shows/x/s01 takes 2 digits for episode 12: 3 files renamed',
            ret.stdout.splitlines(),
        )
        written = sorted(
            row.split('\t')[2]
            for row in (t.out / 'plan.tsv').read_text().splitlines()
                if row.startswith(('keep\t', 'move\t'))
        )  # fmt: skip
        t.assertEqual(
            written,
            [
                'shows/x/s01/x.s01e07.a.en.srt',
                'shows/x/s01/x.s01e07.a.mkv',
                'shows/x/s01/x.s01e08.b.mkv',
                'shows/x/s01/x.s01e12.mkv',
            ],
        )

        t.inputs['listing'].write_text(
            ''.join(f'f\t10\t{path}\n' for path in written)
            + 'f\t10\tstaging/X.S01E13.mkv\n'
        )
        second = t.root / 'second'

        ret = run(*t.plan_arguments[:-1], str(second))

        t.assertEqual(ret.returncode, 0, ret.stdout)
        rows = (second / 'plan.tsv').read_text().splitlines()
        t.assertEqual(
            [row for row in rows if row.startswith('move\tshows/')], []
        )

    def test_plan_reads_back_a_file_of_3_episodes(t) -> None:
        t.inputs['damage'].write_text('')
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/'\nshow = 'x'\n"
            'regular_seasons = 2\nseason = 1\nepisode = 98\n'
            'episode_count = 3\n'
        )
        t.inputs['listing'].write_text('f\t10\tstaging/X.S01E98.mkv\n')

        # The first plan writes the file that the second plan reads.
        run(*t.plan_arguments)
        written = [
            row.split('\t')[2]
            for row in (t.out / 'plan.tsv').read_text().splitlines()
                if row.startswith('move\t')
        ]  # fmt: skip

        info = t.inputs['texts'] / 'shows/x/INFO.yaml'
        info.parent.mkdir(parents=True)
        info.write_text((t.out / 'preview/shows/x/INFO.yaml').read_text())
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^shows/x/INFO\\.yaml$'\n"
            "action = 'remove'\n"
            "kept_entries = ['x.s01e098e099e100.mkv']\n\n"
            "[[rule]]\nmatch = '^shows/'\naction = 'keep'\n\n"
            "[[rule]]\nmatch = '^staging/'\nshow = 'x'\n"
            'regular_seasons = 2\n'
        )
        t.inputs['listing'].write_text(
            'f\t10\tshows/x/INFO.yaml\n'
            + ''.join(f'f\t10\t{path}\n' for path in written)
            + 'f\t10\tstaging/X.S01E05.mkv\n'
        )
        list_copies(t.inputs['listing'], t.inputs['texts'])
        second = t.root / 'second'

        planned = run(*t.plan_arguments[:-1], str(second))
        checked = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(second / 'plan.tsv'),
            '--catalog', str(t.inputs['catalog']),
        )  # fmt: skip

        t.assertEqual(written, ['shows/x/s01/x.s01e098e099e100.mkv'])
        t.assertEqual(planned.returncode, 0, planned.stdout)
        rows = (second / 'plan.tsv').read_text().splitlines()
        for row in (
            (
                'keep\tshows/x/s01/x.s01e098e099e100.mkv\t'
                'shows/x/s01/x.s01e098e099e100.mkv\t'
            ),
            'move\tstaging/X.S01E05.mkv\tshows/x/s01/x.s01e005.mkv\t',
        ):
            with t.subTest(row):
                t.assertIn(row, rows)
        t.assertEqual(checked.returncode, 0, checked.stdout)

    def test_check_kept_film_folder_without_a_fitting_video(t) -> None:
        _write_films(
            t.inputs,
            'd\t0\tmovies\nd\t0\tmovies/c\nd\t0\tmovies/c/e.1999\n'
            'f\t10\tmovies/c/e.1999/x.mkv\nd\t0\tmovies/c/extras\n'
            'f\t0\tmovies/c/extras/.nomedia\n'
            'f\t10\tmovies/c/extras/c.making.of.mkv\nd\t0\tin\n'
            'f\t10\tin/f.2001.mkv\n',
            _KEPT_COLLECTION + _FILM_RULE,
        )

        planned = run(*t.plan_arguments)
        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(t.out / 'plan.tsv'),
        )  # fmt: skip

        t.assertEqual(planned.returncode, 0, planned.stdout)
        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertIn(
            'no video fits the folder name: movies/c/e.1999; give the video '
            'of the film the folder name, or give the folder the name of the '
            'video, alone or after an order tag of 3 digits, a dot and 1 '
            'digit, such as 090.0\n',
            ret.stdout,
        )

    def test_check_collection_extra_without_nomedia(t) -> None:
        t.inputs['listing'].write_text('d\t0\tin\nf\t10\tin/c.trailer.mkv\n')
        plan = t.root / 'plan.tsv'
        plan.write_text(
            'move\tin/c.trailer.mkv\tmovies/c/extras/c.trailer.mkv\t\n'
            'rmdir\tin\t\t\n'
        )

        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(plan),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertIn(
            "Kodi reads 'c trailer' from movies/c/extras/c.trailer.mkv\n",
            ret.stdout,
        )

    def test_check_collection_with_kept_extras(t) -> None:
        _write_films(
            t.inputs,
            'd\t0\tmovies\nd\t0\tmovies/c\nf\t10\tmovies/c/INFO.yaml\n'
            'd\t0\tmovies/c/extras\nf\t0\tmovies/c/extras/.nomedia\n'
            'f\t10\tmovies/c/extras/c.making.of.mkv\nd\t0\tin\n'
            'f\t10\tin/f.2001.mkv\n',
            _KEPT_COLLECTION + _FILM_RULE,
        )

        planned = run(*t.plan_arguments)
        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(t.out / 'plan.tsv'),
            '--catalog', str(t.inputs['catalog']),
        )  # fmt: skip

        t.assertEqual(planned.returncode, 0, planned.stdout)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        for kept in (
            'movies/c/INFO.yaml',
            'movies/c/extras/.nomedia',
            'movies/c/extras/c.making.of.mkv',
        ):
            t.assertIn(f'keep\t{kept}\t{kept}\t', rows)
        t.assertEqual(
            (ret.returncode, ret.stdout), (0, 'check passed: 6 rows\n')
        )

    def test_check_collection_extra_with_kept_nomedia(t) -> None:
        _write_kept_extras(
            t.inputs,
            'c.x3.mkv',
            "[[rule]]\nmatch = '^in/c[.]x3'\ncollection = 'c'\n"
            'extra = true\n\n',
        )

        planned = run(*t.plan_arguments)
        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(t.out / 'plan.tsv'),
            '--catalog', str(t.inputs['catalog']),
        )  # fmt: skip

        t.assertEqual(planned.returncode, 0, planned.stdout)
        t.assertEqual(
            (ret.returncode, ret.stdout), (0, 'check passed: 7 rows\n')
        )

    def test_plan_collection_extra_moved_to_a_film(t) -> None:
        _write_kept_extras(
            t.inputs,
            'f.2001.mkv',
            "[[rule]]\nmatch = '^movies/c/extras/c[.]x1[.]mkv$'\n"
            "movie = 'g.2002'\ncollection = 'c'\n\n" + _FILM_RULE,
        )

        planned = run(*t.plan_arguments)
        ret = run(
            'check',
            '--listing', str(t.inputs['listing']),
            '--plan', str(t.out / 'plan.tsv'),
            '--catalog', str(t.inputs['catalog']),
        )  # fmt: skip

        t.assertEqual(planned.returncode, 0, planned.stdout)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        t.assertIn(
            'move\tmovies/c/extras/c.x1.mkv\tmovies/c/g.2002/g.2002.mkv\t',
            rows,
        )
        t.assertEqual(
            (ret.returncode, ret.stdout), (0, 'check passed: 9 rows\n')
        )


def _contents(root: Path) -> dict[Path, bytes | None]:
    """Return each path below `root` with its bytes, or None for a
    folder."""
    return {
        path: None if path.is_dir() else path.read_bytes()
        for path in root.rglob('*')
    }


class ApplyCommandTests(TestCase):
    """CLI tests for the video-library preflight, apply, verify and undo
    commands."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        base = Path(folder.name)
        t.inputs = write_drive(base)
        t.out = base / 'plan'
        run(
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
        t.root = base / 'drive'
        for kind, path in LISTING:
            target = t.root / path
            if kind == 'd':
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.write_bytes(b'0123456789')
        t.common = (
            '--listing', str(t.inputs['listing']),
            '--plan', str(t.out / 'plan.tsv'),
            '--root', str(t.root),
            '--journal', str(base / 'journal.tsv'),
        )  # fmt: skip
        t.scope = ('--scope', 'shows/show.one')

    def test_apply(t) -> None:
        with t.subTest('preflight fails a full run with open rulings'):
            ret = run('preflight', *t.common)
            t.assertEqual(ret.returncode, 1)
            t.assertIn(f'row has an open ruling: {FILM}/notes.txt', ret.stdout)

        with t.subTest('preflight passes the pilot folder'):
            ret = run('preflight', *t.common, *t.scope)
            t.assertEqual(ret.returncode, 0, ret.stdout)
            t.assertEqual(ret.stdout, 'preflight passed: 4 steps\n')

        with t.subTest('a dry run changes nothing'):
            ret = run('apply', *t.common, *t.scope)
            t.assertEqual(ret.returncode, 0, ret.stdout)
            t.assertTrue(
                ret.stdout.endswith('dry run: 6 steps, nothing changed\n')
            )
            t.assertFalse((t.root / 'shows').exists())

        with t.subTest('a real run moves the pilot folder and verifies it'):
            ret = run('apply', *t.common, *t.scope, '--real')
            t.assertEqual(ret.returncode, 0, ret.stdout)
            t.assertTrue(
                ret.stdout.endswith(
                    'run done: 6 steps\nverify passed: 4 rows\n'
                )
            )
            t.assertTrue(
                (t.root / 'shows/show.one/show.one.s01e02.mkv').exists()
            )

        with t.subTest('undo moves the files back'):
            ret = run('undo', *t.common, '--real')
            t.assertEqual(ret.returncode, 0, ret.stdout)
            t.assertTrue(
                (
                    t.root
                    / f'{SHOW}/Show.One.S01E02.1080p.WEB-DL.x264-GRP.mkv'
                ).exists()
            )

    def test_apply_prints_each_folder_that_it_makes(t) -> None:
        # The second real run starts from the drive that the first one leaves.
        folders = ['make folder: shows', 'make folder: shows/show.one']
        for name, options, expected in (
            ('a dry run', (), folders),
            ('a real run', ('--real',), folders),
            ('a second real run makes none', ('--real',), []),
        ):
            with t.subTest(name):
                ret = run('apply', *t.common, *t.scope, *options)

                lines = ret.stdout.splitlines()
                made = [line for line in lines if 'folder' in line]
                t.assertEqual(ret.returncode, 0, ret.stdout)
                t.assertEqual(made, expected)

    def test_apply_creates_each_new_file_after_the_moves(t) -> None:
        with t.subTest('the plan has only folder rows after them'):
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            actions = [row.partition('\t')[0] for row in rows]
            first = actions.index('create')
            t.assertLessEqual({'move', 'remove'}, set(actions[:first]))
            t.assertEqual(
                list(dict.fromkeys(actions[first:])), ['create', 'rmdir']
            )

        with t.subTest('a scoped run has no step after them'):
            ret = run('apply', *t.common, *t.scope)

            *_, last, _ = ret.stdout.splitlines()
            t.assertEqual(last, 'create: shows/show.one/INFO.yaml')

    def test_apply_escapes_the_line_of_a_folder(t) -> None:
        t.inputs['listing'].write_text(
            'd\t0\tOld\xa0x\nf\t4\tOld\xa0x/a.txt\n'
        )
        (t.out / 'plan.tsv').write_text(
            'remove\tOld\xa0x/a.txt\t_removed/Old\xa0x/a.txt\t\n'
            'rmdir\tOld\xa0x\t\t\n'
        )
        (t.root / 'Old\xa0x').mkdir()
        (t.root / 'Old\xa0x/a.txt').write_bytes(b'0123')

        ret = run('apply', *t.common)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertIn('make folder: _removed/Old\\xa0x\n', ret.stdout)

    def test_apply_dry_run_reports_each_refused_row(t) -> None:
        old = f'{SHOW}/Show.One.S01E02.1080p.WEB-DL.x264-GRP.mkv'
        (t.root / old).write_bytes(b'grown')

        dry = run('apply', *t.common)
        real = run('apply', *t.common, '--real')

        *lines, last = dry.stdout.splitlines()
        *refusals, real_last = real.stdout.splitlines()
        count = real_last.removeprefix('run not started: ')
        t.assertEqual((dry.returncode, real.returncode), (1, 1), dry.stderr)
        t.assertEqual(
            last, f'run stopped: dry run found {count}, nothing changed'
        )
        t.assertEqual([line for line in lines if line in refusals], refusals)
        t.assertIn(f'size 5, listing says 10: {old}', refusals)
        t.assertIn(f'row has an open ruling: {FILM}/notes.txt', dry.stdout)
        t.assertIn('create: shows/show.one/INFO.yaml', lines)
        t.assertNotIn(f'move: {old} -> ', dry.stdout)
        t.assertFalse((t.root / 'shows').exists())

    def test_undo_dry_run_stops_at_a_problem(t) -> None:
        run('apply', *t.common, *t.scope, '--real')
        old = f'{SHOW}/Show.One.S01E02.1080p.WEB-DL.x264-GRP.mkv'
        new = 'shows/show.one/show.one.s01e02.mkv'
        (t.root / new).unlink()

        ret = run('undo', *t.common)

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertIn(
            f'new path missing, put the file of {old} back there: {new}\n',
            ret.stdout,
        )
        t.assertTrue(
            ret.stdout.endswith(
                'run stopped: dry run found 1 problem, nothing changed\n'
            )
        )

    def test_undo_stops_with_the_line_of_the_dry_run(t) -> None:
        run('apply', *t.common, *t.scope, '--real')
        old = f'{SHOW}/Show.One.S01E02.1080p.WEB-DL.x264-GRP.mkv'
        new = 'shows/show.one/show.one.s01e02.mkv'
        (t.root / new).unlink()

        ret = run('undo', *t.common, '--real')

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(
            ret.stdout.splitlines()[-1],
            'run stopped: new path missing, put the file of '
            f'{old} back there: {new}',
        )

    @skipIf(os.geteuid() == 0, 'the root user reads each file')
    def test_apply_stops_at_unreadable_preview(t) -> None:
        preview = t.out / 'preview/shows/show.one/INFO.yaml'
        preview.chmod(0)
        t.addCleanup(preview.chmod, 0o644)

        ret = run('apply', *t.common, *t.scope, '--real')

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(
            ret.stdout,
            'check stopped: cannot read shows/show.one/INFO.yaml: '
            'permission denied; let the tool read the file\n',
        )

    def test_apply_refuses_a_linked_preview(t) -> None:
        preview = t.out / 'preview/shows/show.one/INFO.yaml'
        outside = t.out.parent / 'outside.yaml'
        outside.write_bytes(preview.read_bytes())
        preview.unlink()
        preview.symlink_to(outside)

        ret = run('apply', *t.common, *t.scope)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertTrue(
            ret.stdout.endswith(
                'preview path leaves the preview folder: '
                'shows/show.one/INFO.yaml\ncheck failed: 1 problem\n'
            ),
            ret.stdout,
        )
        t.assertFalse((t.root / 'shows').exists())

    def test_apply_verifies_a_run_that_empties_the_root(t) -> None:
        rmtree(t.root)
        (t.root / 'Old').mkdir(parents=True)
        t.inputs['listing'].write_text('d\t0\tOld\nf\t4\tOld/bad.url\n')
        (t.out / 'plan.tsv').write_text(
            'delete\tOld/bad.url\t\t\nrmdir\tOld\t\t\n'
        )
        Path(t.common[-1]).write_text('done\tdelete\tOld/bad.url\t\n')

        ret = run('apply', *t.common, '--real')

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertEqual(
            ret.stdout,
            'removed folder: Old\nrun done: 1 step\nverify passed: 2 rows\n',
        )

    def test_commands_refuse_a_linked_preview_of_a_done_row(t) -> None:
        run('apply', *t.common, *t.scope, '--real')
        preview = t.out / 'preview/shows/show.one/INFO.yaml'
        outside = t.out.parent / 'outside.yaml'
        outside.write_bytes(preview.read_bytes())
        preview.unlink()
        preview.symlink_to(outside)
        before = _contents(t.out.parent)

        for command, *flags in (('verify',), ('undo',), ('undo', '--real')):
            with t.subTest(command, flags=flags):
                ret = run(command, *t.common, *flags)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(
                    ret.stdout,
                    'run stopped: preview path leaves the preview folder: '
                    'shows/show.one/INFO.yaml\n',
                )
                t.assertEqual(_contents(t.out.parent), before)

    def test_drive_commands_refuse_a_link_inside_the_preview(t) -> None:
        preview = t.out / 'preview/shows/show.one/INFO.yaml'
        inside = t.out / 'preview/Show X/film.x'
        inside.parent.mkdir()
        line = (
            f'bad preview file {preview}: a symbolic link; put the file '
            'itself in place of the link\n'
        )
        preview.rename(inside)
        preview.symlink_to(inside)
        before = _contents(t.out.parent)
        for command, *flags in (('preflight',), ('apply',),
                                ('apply', '--real')):  # fmt: skip
            with t.subTest(command, flags=flags):
                ret = run(command, *t.common, *t.scope, *flags)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertIn(line, ret.stdout)
                t.assertEqual(_contents(t.out.parent), before)

        # The other commands need an applied run.
        inside.rename(preview)
        run('apply', *t.common, *t.scope, '--real')
        preview.rename(inside)
        preview.symlink_to(inside)
        before = _contents(t.out.parent)
        for command, *flags in (('verify',), ('undo',), ('undo', '--real'),
                                ('delete',)):  # fmt: skip
            with t.subTest(command, flags=flags):
                ret = run(command, *t.common, *flags)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(ret.stdout, f'run stopped: {line}')
                t.assertEqual(_contents(t.out.parent), before)

    @skipIf(os.geteuid() == 0, 'the root user reads each file')
    def test_verify_lists_no_row_after_a_bad_preview_file(t) -> None:
        run('apply', *t.common, *t.scope, '--real')
        preview = t.out / 'preview/shows/show.one/INFO.yaml'
        for name, change, line in (
            ('no read permission', lambda: preview.chmod(0),
             f"[Errno 13] Permission denied: '{preview}'"),
            ('a folder in its place',
             lambda: (preview.unlink(), preview.mkdir()),
             (f'bad preview file {preview}: not a regular file; '
              'a regular file')),
        ):  # fmt: skip
            with t.subTest(name):
                change()

                ret = run('verify', *t.common)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(ret.stdout, f'run stopped: {line}\n')

    def test_commands_refuse_a_new_file_with_a_nul(t) -> None:
        new, journal = 'shows/a\0b/INFO.yaml', Path(t.common[-1])
        (t.out / 'plan.tsv').write_text(f'create\t\t{new}\t\n')
        journal.write_text(f'done\tcreate\t\t{new}\n')

        for command, *flags in (('verify',), ('undo',), ('undo', '--real')):
            with t.subTest(command, flags=flags):
                ret = run(command, *t.common, *flags)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(
                    ret.stdout,
                    'run stopped: journal line 1: path holds a NUL character: '
                    'shows/a\\x00b/INFO.yaml; give the plan and the journal '
                    'of the run, then run the command again; journal '
                    f'{journal}\n',
                )

    def test_drive_commands_stop_at_a_preview_file_over_the_limit(t) -> None:
        new = 'shows/show.one/README.md'
        preview = t.out / 'preview' / new
        preview.write_text('Note.\n')
        with (t.out / 'plan.tsv').open('a') as table:
            table.write(f'create\t\t{new}\t\n')
        line = (
            f'preview file over 33554432 bytes: {new}; run plan again; for a '
            'README.md, first give 1 or more of its notes a rule with '
            "action = 'remove'\n"
        )
        os.truncate(preview, 33554433)
        # Two cycles, because verify, undo and delete need an applied run.
        for command, *flags in (('preflight',), ('apply',),
                                ('apply', '--real')):  # fmt: skip
            with t.subTest(command, flags=flags, run='before'):
                ret = run(command, *t.common, *t.scope, *flags)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertIn(line, ret.stdout)
                t.assertFalse((t.root / 'shows').exists())

        os.truncate(preview, 6)
        run('apply', *t.common, *t.scope, '--real')
        os.truncate(preview, 33554433)
        before = _contents(t.root)
        for command, *flags in (
            ('preflight',), ('apply',), ('apply', '--real'), ('delete',),
            ('verify',), ('undo',), ('undo', '--real'),
        ):  # fmt: skip
            with t.subTest(command, flags=flags, run='after'):
                ret = run(command, *t.common, *flags)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(ret.stdout, f'run stopped: {line}')
                t.assertEqual(_contents(t.root), before)

    def test_drive_commands_stop_at_an_empty_root(t) -> None:
        rmtree(t.root)
        t.root.mkdir()
        # The delete that a stop left open looks done on an empty root.
        t.inputs['listing'].write_text('f\t4\tbad.url\n')
        (t.out / 'plan.tsv').write_text('delete\tbad.url\t\t\n')
        Path(t.common[-1]).write_text('start\tdelete\tbad.url\t\n')
        before = _contents(t.out.parent)

        for command, *flags in (
            ('preflight',), ('apply',), ('apply', '--real'), ('delete',),
            ('delete', '--real'), ('verify',), ('undo',), ('undo', '--real'),
        ):  # fmt: skip
            with t.subTest(command, flags=flags):
                ret = run(command, *t.common, *flags)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(
                    ret.stdout,
                    f'run stopped: root folder is empty: {t.root}; connect '
                    'the drive, then run the command again\n',
                )
                t.assertEqual(_contents(t.out.parent), before)

    def test_delete_refuses_a_pipe(t) -> None:
        pipe = t.root / 'bad.url'
        os.mkfifo(pipe)
        t.inputs['listing'].write_text('f\t0\tbad.url\n')
        (t.out / 'plan.tsv').write_text('delete\tbad.url\t\t\n')

        ret = run('delete', *t.common, '--real')

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertTrue(
            ret.stdout.startswith(
                'fails: old path is not a regular file: bad.url; put the '
                'listed file back there, then run the command again\n'
            ),
            ret.stdout,
        )
        t.assertTrue(pipe.is_fifo())

    def test_delete_refuses_a_missing_folder(t) -> None:
        t.inputs['listing'].write_text('d\t0\tbad\nf\t4\tbad/film.x.url\n')
        (t.out / 'plan.tsv').write_text(
            'delete\tbad/film.x.url\t\t\nrmdir\tbad\t\t\n'
        )
        journal = Path(t.common[-1])
        journal.write_text('start\tdelete\tbad/film.x.url\t\n')
        before = _contents(t.out.parent)

        ret = run('delete', *t.common, '--real')

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertTrue(
            ret.stdout.startswith(
                'fails: old path missing with its folder: bad/film.x.url; put '
                'the folder back, or make it again, then run the command '
                'again\n'
            ),
            ret.stdout,
        )
        t.assertEqual(_contents(t.out.parent), before)

    def test_delete_stops_without_a_done_step(t) -> None:
        journal = Path(t.common[-1])
        for name, prepare in (
            ('a new journal', lambda: None),
            ('an empty journal', journal.touch),
        ):
            prepare()
            before = _contents(t.out.parent)
            for flags in ((), ('--real',)):
                with t.subTest(name, flags=flags):
                    ret = run('delete', *t.common, *flags)

                    t.assertEqual(ret.returncode, 1, ret.stderr)
                    t.assertEqual(
                        ret.stdout,
                        'run stopped: journal shows no done step of the plan: '
                        f'{journal}; give the journal of the apply run, or '
                        'run apply --real first\n',
                    )
                    t.assertEqual(_contents(t.out.parent), before)

    def test_drive_commands_stop_at_a_check_stop(t) -> None:
        preview = t.out / 'preview/shows/show.one/INFO.yaml'
        preview.write_bytes(b'\xff\n')

        for command in ('preflight', 'apply', 'delete'):
            with t.subTest(command):
                ret = run(command, *t.common)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(ret.stderr, '')
                t.assertEqual(
                    ret.stdout,
                    'check stopped: cannot read shows/show.one/INFO.yaml: '
                    'not UTF-8\n',
                )

    def test_preflight_stops_at_a_planned_info_over_the_limit(t) -> None:
        preview = t.out / 'preview/shows/show.one/INFO.yaml'
        preview.write_bytes(b'x' * 1048577)

        ret = run('preflight', *t.common)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(
            ret.stdout,
            'check stopped: cannot read shows/show.one/INFO.yaml: over '
            '1048576 bytes; shorten the file under the limit\n',
        )

    def test_apply_prints_a_note_before_the_run(t) -> None:
        (t.out / 'preview/movies/film.title.2001/INFO.yaml').unlink()
        drop_create_rows(t.out / 'plan.tsv', 'movies/')

        ret = run('apply', *t.common, *t.scope)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertRegex(
            ret.stdout,
            r'\Anote: no planned INFO\.yaml: movies/film\.title\.2001\n'
            r'(?:.+\n)+dry run: 6 steps, nothing changed\n\Z',
        )

    def test_preflight_prints_a_note_first(t) -> None:
        (t.out / 'preview/movies/film.title.2001/INFO.yaml').unlink()
        drop_create_rows(t.out / 'plan.tsv', 'movies/')

        ret = run('preflight', *t.common, *t.scope)

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertEqual(
            ret.stdout,
            'note: no planned INFO.yaml: movies/film.title.2001\n'
            'preflight passed: 4 steps\n',
        )

    def test_check_reads_a_second_preview(t) -> None:
        second = t.out.parent / 'second'
        (t.out / 'preview').rename(second)
        arguments = ('check', *t.common[:4], '--preview', str(second))
        table = t.out / 'plan.tsv'
        drop_create_rows(table)

        with t.subTest('passes a part without a preview of its own'):
            ret = run(*arguments)

            t.assertEqual(ret.returncode, 0, ret.stdout)
            t.assertEqual(
                ret.stdout,
                'note: INFO.yaml from --preview: movies/film.title.2001, '
                'shows/show.one\n'
                'check passed: 14 rows\n',
            )

        with t.subTest('refuses a video that the second file does not cover'):
            table.write_text(
                table.read_text().replace(
                    'show.one.s01e02.mkv', 'show.one.s01e03.mkv'
                )
            )

            ret = run(*arguments)

            t.assertEqual(ret.returncode, 1, ret.stdout)
            t.assertEqual(
                ret.stdout,
                'note: INFO.yaml from --preview: movies/film.title.2001, '
                'shows/show.one\n'
                'video without an INFO.yaml entry: '
                'shows/show.one/show.one.s01e03.mkv\n'
                'check failed: 1 problem\n',
            )

    def test_drive_commands_read_a_second_preview(t) -> None:
        second = t.out.parent / 'second'
        (t.out / 'preview').rename(second)
        table = t.out / 'plan.tsv'
        drop_create_rows(table)
        table.write_text(
            table.read_text().replace(
                'show.one.s01e02.mkv', 'show.one.s01e03.mkv'
            )
        )

        for command in ('preflight', 'apply', 'delete'):
            with t.subTest(command):
                ret = run(command, *t.common, '--preview', str(second))

                t.assertEqual(ret.returncode, 1, ret.stdout)
                t.assertEqual(
                    ret.stdout,
                    'note: INFO.yaml from --preview: movies/film.title.2001, '
                    'shows/show.one\n'
                    'video without an INFO.yaml entry: '
                    'shows/show.one/show.one.s01e03.mkv\n'
                    'check failed: 1 problem\n',
                )

    def test_commands_refuse_a_create_row_without_its_file(t) -> None:
        second = t.out.parent / 'second'
        info = 'shows/show.one/INFO.yaml'
        (second / info).parent.mkdir(parents=True)
        (t.out / 'preview' / info).rename(second / info)

        for command, options in (
            ('check', t.common[:4]),
            ('preflight', t.common),
            ('apply', t.common),
            ('delete', t.common),
        ):
            with t.subTest(command):
                ret = run(command, *options, '--preview', str(second))

                t.assertEqual(ret.returncode, 1, ret.stdout)
                t.assertEqual(
                    ret.stdout,
                    'note: INFO.yaml from --preview: shows/show.one\n'
                    'create row without its file in the preview folder of '
                    'the plan: shows/show.one/INFO.yaml; put the file there, '
                    'or run plan again with the listing and the catalog '
                    'of this plan\n'
                    'check failed: 1 problem\n',
                )

    def test_check_refuses_an_info_file_in_both_previews(t) -> None:
        second = t.out.parent / 'second'
        info = 'shows/show.one/INFO.yaml'
        (second / info).parent.mkdir(parents=True)
        (second / info).write_bytes((t.out / 'preview' / info).read_bytes())

        ret = run('check', *t.common[:4], '--preview', str(second))

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(
            ret.stdout,
            'INFO.yaml in both preview folders: shows/show.one/INFO.yaml\n'
            'check failed: 1 problem\n',
        )

    def test_verify_and_undo_stop_at_a_bad_listing_line(t) -> None:
        listing = t.inputs['listing']
        listing.write_text(f'f\t1k\ta.mkv\n{listing.read_text()}')
        for command in ('verify', 'undo'):
            with t.subTest(command):
                ret = run(command, *t.common)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(
                    ret.stdout,
                    "run stopped: bad --listing line 1: size '1k'; "
                    'a whole number of bytes\n',
                )
                t.assertEqual(ret.stderr, '')

    def test_verify_and_undo_stop_at_a_bad_plan_line(t) -> None:
        table = t.out / 'plan.tsv'
        table.write_text(f'keep\tstaging/a.mkv\n{table.read_text()}')
        for command in ('verify', 'undo'):
            with t.subTest(command):
                ret = run(command, *t.common)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(
                    ret.stdout,
                    'run stopped: bad --plan line 1: field count 2, not 4; '
                    'action, old, new and ruling, separated by tabs\n',
                )
                t.assertEqual(ret.stderr, '')

    def test_apply_writes_no_file_of_a_second_preview(t) -> None:
        second = t.out.parent / 'second'
        info = 'shows/show.one/INFO.yaml'
        (second / info).parent.mkdir(parents=True)
        (t.out / 'preview' / info).rename(second / info)
        table = t.out / 'plan.tsv'
        table.write_text(
            table.read_text().replace(f'create\t\t{info}\t\n', '')
        )

        ret = run(
            'apply', *t.common, *t.scope, '--preview', str(second), '--real'
        )

        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertTrue(
            ret.stdout.startswith(
                'note: INFO.yaml from --preview: shows/show.one\n'
            ),
            ret.stdout,
        )
        t.assertTrue(
            ret.stdout.endswith('run done: 5 steps\nverify passed: 3 rows\n'),
            ret.stdout,
        )
        t.assertFalse((t.root / info).exists())

        # The verify command reads the journal of the run that came before.
        ret = run('verify', *t.common)
        t.assertEqual(ret.stdout, 'verify passed: 3 rows\n')

    def test_verify_and_undo_refuse_the_preview_option(t) -> None:
        for command in ('verify', 'undo'):
            with t.subTest(command):
                ret = run(command, *t.common, '--preview', str(t.out))

                t.assertEqual(ret.returncode, 2, ret.stderr)
                t.assertIn('unrecognized arguments: --preview', ret.stderr)

    def test_commands_stop_at_a_bad_second_preview(t) -> None:
        missing = t.out.parent / 'missing'
        link = t.out.parent / 'link'
        file = t.out.parent / 'file'
        (t.out.parent / 'second').mkdir()
        link.symlink_to(t.out.parent / 'second')
        file.write_text('x')

        for stop, arguments, line in (
            ('folder not found',
             ('check', *t.common[:4], '--preview', str(missing)),
             f'check stopped: preview folder not found: {missing}\n'),
            ('folder is a link',
             ('apply', *t.common, '--preview', str(link)),
             f'check stopped: preview folder is a link: {link}\n'),
            ('folder overlaps the own preview',
             ('preflight', *t.common, '--preview', str(t.out)),
             ('check stopped: preview folder overlaps the preview of the '
              f'plan: {t.out}\n')),
            ('path is a file',
             ('check', *t.common[:4], '--preview', str(file)),
             f'check stopped: preview folder is not a folder: {file}\n'),
        ):  # fmt: skip
            with t.subTest(stop):
                ret = run(*arguments)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(ret.stdout, line)

    @skipIf(os.geteuid() == 0, 'the root user enters each folder')
    def test_apply_stops_at_a_shut_second_preview(t) -> None:
        shut = t.out.parent / 'shut'
        shut.mkdir()
        shut.chmod(0o600)
        t.addCleanup(shut.chmod, 0o755)

        ret = run('apply', *t.common, '--preview', str(shut))

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(
            ret.stdout,
            f'check stopped: preview folder cannot be entered: {shut}\n',
        )

    @skipIf(os.geteuid() == 0, 'the root user reads each file')
    def test_check_stops_at_a_shut_preview_file(t) -> None:
        info = t.out / 'preview/shows/show.one/INFO.yaml'
        info.chmod(0o000)
        t.addCleanup(info.chmod, 0o644)

        ret = run('check', *t.common[:4])

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(
            ret.stdout,
            'check stopped: cannot read shows/show.one/INFO.yaml: '
            'permission denied; let the tool read the file\n',
        )

    def test_check_refuses_a_link_out_of_the_own_preview(t) -> None:
        info = t.out / 'preview/shows/show.one/INFO.yaml'
        outside = t.out.parent / 'outside.yaml'
        info.rename(outside)
        info.symlink_to(outside)

        ret = run('check', *t.common[:4])

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(
            ret.stdout,
            'preview path leaves the preview folder: '
            'shows/show.one/INFO.yaml\n'
            'check failed: 1 problem\n',
        )

    def test_check_refuses_a_linked_readme_of_the_own_preview(t) -> None:
        readme = t.out / 'preview/movies/film.title.2001/README.md'
        outside = t.out.parent / 'outside.md'
        outside.write_text('outside\n')

        for label, target in (('outside', outside), ('itself', readme)):
            with t.subTest(label):
                readme.unlink()
                readme.symlink_to(target)

                ret = run('check', *t.common[:4])

                t.assertEqual(ret.returncode, 1, ret.stdout + ret.stderr)
                t.assertEqual(
                    ret.stdout,
                    'create row without its file in the preview folder of '
                    'the plan: movies/film.title.2001/README.md; put the '
                    'file there, or run plan again with the listing and '
                    'the catalog of this plan\n'
                    'check failed: 1 problem\n',
                )

    def test_check_refuses_a_preview_folder_that_is_a_link(t) -> None:
        preview = t.out / 'preview'
        beside = t.out.parent / 'beside'
        preview.rename(beside)
        preview.symlink_to(beside)

        ret = run('check', *t.common[:4])

        t.assertEqual(ret.returncode, 1, ret.stdout + ret.stderr)
        t.assertEqual(
            ret.stdout,
            'preview path leaves the preview folder: '
            'movies/film.title.2001/INFO.yaml\n'
            'preview path leaves the preview folder: '
            'shows/show.one/INFO.yaml\n'
            'create row without its file in the preview folder of the plan: '
            'movies/film.title.2001/README.md; put the file there, or '
            'run plan again with the listing and the catalog of this plan\n'
            'check failed: 3 problems\n',
        )

    def test_check_refuses_a_link_loop_of_the_own_preview(t) -> None:
        info = t.out / 'preview/shows/show.one/INFO.yaml'
        info.unlink()
        info.symlink_to(info)

        ret = run('check', *t.common[:4])

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(
            ret.stdout,
            'preview path leaves the preview folder: '
            'shows/show.one/INFO.yaml\n'
            'check failed: 1 problem\n',
        )

    def test_verify_and_undo_refuse_a_link_loop_of_the_own_preview(t) -> None:
        run('apply', *t.common, *t.scope, '--real')
        info = t.out / 'preview/shows/show.one/INFO.yaml'
        info.unlink()
        info.symlink_to(info)
        before = tree_bytes(t.root)

        for command, *flags in (('verify',), ('undo',), ('undo', '--real')):
            with t.subTest(command, flags=flags):
                ret = run(command, *t.common, *flags)

                t.assertEqual(ret.returncode, 1, ret.stdout)
                t.assertEqual(ret.stderr, '')
                t.assertEqual(
                    ret.stdout,
                    'run stopped: preview path leaves the preview folder: '
                    'shows/show.one/INFO.yaml\n',
                )
                t.assertEqual(tree_bytes(t.root), before)

    def test_verify_refuses_a_preview_folder_that_is_a_link(t) -> None:
        run('apply', *t.common, *t.scope, '--real')
        preview = t.out / 'preview'
        beside = t.out.parent / 'beside'
        preview.rename(beside)
        preview.symlink_to(beside)

        ret = run('verify', *t.common)

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(
            ret.stdout,
            f'run stopped: preview folder of the plan is a link: {preview}; '
            'make it a folder with the files of the plan\n',
        )

    def test_verify_and_undo_refuse_a_preview_link_to_no_folder(t) -> None:
        run('apply', *t.common, *t.scope, '--real')
        preview = t.out / 'preview'
        preview.rename(t.out.parent / 'beside')
        preview.symlink_to(t.out.parent / 'gone')
        before = tree_bytes(t.root)

        for command, options in (('verify', ()), ('undo', ('--real',))):
            with t.subTest(command):
                ret = run(command, *t.common, *options)

                t.assertEqual(ret.returncode, 1, ret.stdout)
                t.assertEqual(ret.stderr, '')
                t.assertEqual(
                    ret.stdout,
                    'run stopped: preview folder of the plan is a link: '
                    f'{preview}; make it a folder with the files of the '
                    'plan\n',
                )
                t.assertEqual(tree_bytes(t.root), before)

    def test_check_refuses_a_missing_file_behind_a_folder_link(t) -> None:
        t.link_show_folder_outside()

        ret = run('check', *t.common[:4])

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(
            ret.stdout,
            'preview path leaves the preview folder: '
            'shows/show.one/INFO.yaml\n'
            'check failed: 1 problem\n',
        )

    def test_check_refuses_a_missing_file_behind_a_second_folder_link(
        t,
    ) -> None:
        drop_create_rows(t.out / 'plan.tsv', 'shows/')
        (t.out / 'preview/shows/show.one/INFO.yaml').unlink()
        second = t.out.parent / 'second'
        outside = t.out.parent / 'outside'
        outside.mkdir()
        (second / 'shows').mkdir(parents=True)
        (second / 'shows/show.one').symlink_to(outside)

        ret = run('check', *t.common[:4], '--preview', str(second))

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(
            ret.stdout,
            'note: no planned INFO.yaml: shows/show.one\n'
            '--preview path leaves its folder: shows/show.one/INFO.yaml\n'
            'check failed: 1 problem\n',
        )

    def test_verify_and_undo_refuse_a_missing_file_behind_a_folder_link(
        t,
    ) -> None:
        run('apply', *t.common, *t.scope, '--real')
        t.link_show_folder_outside()
        before = tree_bytes(t.root)

        for command, options in (('verify', ()), ('undo', ('--real',))):
            with t.subTest(command):
                ret = run(command, *t.common, *options)

                t.assertEqual(ret.returncode, 1, ret.stdout)
                t.assertEqual(ret.stderr, '')
                t.assertEqual(
                    ret.stdout,
                    'run stopped: preview path leaves the preview folder: '
                    'shows/show.one/INFO.yaml\n',
                )
                t.assertEqual(tree_bytes(t.root), before)

    def link_show_folder_outside(t) -> None:
        """Put a link to an empty folder outside the preview folder in place
        of its show folder."""
        folder = t.out / 'preview/shows/show.one'
        outside = t.out.parent / 'outside'
        outside.mkdir()
        folder.rename(t.out.parent / 'beside')
        folder.symlink_to(outside)

    def test_check_refuses_a_path_too_long_for_the_file_system(t) -> None:
        plan = t.out / 'plan.tsv'
        table = plan.read_text()
        long_name = f'shows/{"n" * 300}/INFO.yaml'
        long_path = f'movies/{("n" * 200 + "/") * 21}README.md'

        for label, path, problem in (
            (
                'name',
                long_name,
                (
                    f'new path holds a name of 300 bytes: {long_name}; '
                    'a name of at most 255 bytes\n'
                ),
            ),
            (
                'path',
                long_path,
                (
                    'create row without its file in the preview folder of the '
                    f'plan: {long_path}; put the file there, or run plan again '
                    'with the listing and the catalog of this plan\n'
                ),
            ),
        ):
            with t.subTest(label):
                plan.write_text(f'{table}create\t\t{path}\t\n')

                ret = run('check', *t.common[:4])

                t.assertEqual(ret.returncode, 1, ret.stdout)
                t.assertEqual(ret.stderr, '')
                t.assertEqual(
                    ret.stdout, f'{problem}check failed: 1 problem\n'
                )

    def test_check_refuses_a_link_out_of_a_second_preview(t) -> None:
        second = t.out.parent / 'second'
        (t.out / 'preview').rename(second)
        drop_create_rows(t.out / 'plan.tsv')
        info = second / 'shows/show.one/INFO.yaml'
        outside = t.out.parent / 'outside.yaml'
        info.rename(outside)
        info.symlink_to(outside)

        ret = run('check', *t.common[:4], '--preview', str(second))

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(
            ret.stdout,
            'note: no planned INFO.yaml: shows/show.one\n'
            'note: INFO.yaml from --preview: movies/film.title.2001\n'
            '--preview path leaves its folder: shows/show.one/INFO.yaml\n'
            'check failed: 1 problem\n',
        )

    def test_apply_run_stop(t) -> None:
        folder = t.root / 'shows/show.one'
        folder.mkdir(parents=True)
        folder.chmod(0o555)
        t.addCleanup(folder.chmod, 0o755)
        source = (
            t.root
            / SHOW
            / 'Show.One.S01E01.First.Words.1080p.WEB-DL.x264-GRP.en.srt'
        )
        target = folder / 'show.one.s01e01.first.words.en.srt'

        ret = run('apply', *t.common, *t.scope, '--real')

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(
            ret.stdout,
            f"run stopped: [Errno 13] Permission denied: '{source}' -> "
            f"'{target}'\nto reverse the steps in the journal, run undo with "
            f'--journal={t.common[-1]}\nverify passed: 0 rows\n',
        )

    @skipIf(os.geteuid() == 0, 'the root user writes in each folder')
    def test_apply_names_undo_after_a_stop(t) -> None:
        t.inputs['listing'].write_text(
            'd\t0\tOld\nf\t4\tOld/a.txt\nd\t0\tShut\nf\t4\tShut/b.txt\n'
        )
        (t.out / 'plan.tsv').write_text(
            'remove\tOld/a.txt\t_removed/Old/a.txt\t\n'
            'remove\tShut/b.txt\t_removed/Shut/b.txt\t\n'
            'rmdir\tOld\t\t\nrmdir\tShut\t\t\n'
        )
        for name in ('Old/a.txt', 'Shut/b.txt'):
            (t.root / name).parent.mkdir()
            (t.root / name).write_bytes(b'0123')
        shut = t.root / '_removed/Shut'
        shut.mkdir(parents=True)
        shut.chmod(0o555)
        t.addCleanup(shut.chmod, 0o755)
        journal = t.out.parent / 'the journal.tsv'
        arguments = (*t.common[:-1], str(journal))
        before = _contents(t.root)

        with t.subTest('the line follows the stop'):
            ret = run('apply', *arguments, '--real')

            t.assertEqual(ret.returncode, 1, ret.stderr)
            *done, stop, way_back, verified = ret.stdout.splitlines()
            t.assertEqual(
                done,
                [
                    'make folder: _removed/Old',
                    'remove: Old/a.txt -> _removed/Old/a.txt',
                ],
            )
            t.assertTrue(stop.startswith('run stopped: [Errno 13] '), stop)
            t.assertEqual(
                way_back,
                'to reverse the steps in the journal, run undo with '
                f"'--journal={journal}'",
            )
            t.assertEqual(verified, 'verify passed: 1 row')

        with t.subTest('undo with the option of that line reverses each step'):
            option = shlex.split(way_back)[-1]

            ret = run('undo', *t.common[:-2], option, '--real')

            t.assertEqual(ret.returncode, 0, ret.stdout)
            t.assertEqual(_contents(t.root), before)

    def test_apply_preflight_failed(t) -> None:
        before = sorted(t.root.rglob('*'))

        ret = run('apply', *t.common, '--real')

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertIn(f'row has an open ruling: {FILM}/notes.txt', ret.stdout)
        t.assertRegex(ret.stdout, r'run not started: \d+ problems\n$')
        t.assertEqual(sorted(t.root.rglob('*')), before)
        t.assertFalse(Path(t.common[-1]).exists())

    def test_apply_check(t) -> None:
        with (t.out / 'plan.tsv').open('a') as table:
            table.write(
                f'mvoe\t{SHOW}/www.x.example.txt\t'
                'shows/show.one/www.x.example.txt\t\n'
            )

        ret = run('apply', *t.common, *t.scope, '--real')

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertIn(f'bad row: mvoe {SHOW}/www.x.example.txt', ret.stdout)
        t.assertRegex(ret.stdout, r'check failed: \d+ problems\n$')
        t.assertFalse((t.root / 'shows').exists())

    def test_drive_commands_refuse_a_hand_row_without_an_info_entry(t) -> None:
        old = 'Show.One.S01E03.1080p.WEB-DL.x264-GRP.mkv'
        new = 'shows/show.one/show.one.s01e03.mkv'
        (t.root / old).write_bytes(b'0123456789')
        with t.inputs['listing'].open('a') as listing:
            listing.write(f'f\t10\t{old}\n')
        with (t.out / 'plan.tsv').open('a') as table:
            table.write(f'move\t{old}\t{new}\t\n')

        for command in ('preflight', 'apply'):
            with t.subTest(command):
                ret = run(command, *t.common, *t.scope)

                t.assertEqual(ret.returncode, 1, ret.stdout)
                t.assertEqual(
                    ret.stdout,
                    'video without an INFO.yaml entry: '
                    'shows/show.one/show.one.s01e03.mkv\n'
                    'check failed: 1 problem\n',
                )

    def test_apply_plan_folder(t) -> None:
        ret = run(
            'apply',
            '--listing', str(t.inputs['listing']),
            '--plan', str(t.out),
            '--root', str(t.root),
            '--journal', t.common[-1],
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(
            ret.stdout,
            f'run stopped: plan table is a folder: use {t.out}/plan.tsv\n',
        )
        t.assertEqual(ret.stderr, '')

    def test_apply_journal(t) -> None:
        journal = Path(t.common[-1])
        with t.subTest('a journal that is a link stops the run'):
            other = journal.with_name('other.tsv')
            other.touch()
            journal.symlink_to(other)

            ret = run('apply', *t.common, *t.scope, '--real')

            t.assertEqual(ret.returncode, 1, ret.stdout)
            t.assertEqual(
                ret.stdout,
                f'run stopped: journal {journal} is a symbolic link; put '
                'the journal itself in place of the link\n',
            )
            t.assertEqual(ret.stderr, '')
            t.assertEqual(other.read_bytes(), b'')
            t.assertFalse((t.root / 'shows').exists())
        journal.unlink(missing_ok=True)

        with t.subTest('a journal that is no regular file stops the run'):
            ret = run('apply', *t.common[:-1], '/dev/null', *t.scope, '--real')

            t.assertEqual(ret.returncode, 1, ret.stdout)
            t.assertEqual(
                ret.stdout,
                'run stopped: journal /dev/null is not a regular file; '
                'give a regular file\n',
            )
            t.assertEqual(ret.stderr, '')

        for command in (
            ('preflight',), ('apply',), ('apply', '--real'), ('verify',),
            ('undo',), ('delete',),
        ):  # fmt: skip
            with t.subTest('a FIFO stops the command', command=command):
                journal.unlink(missing_ok=True)
                os.mkfifo(journal)

                ret = run(*command, *t.common, timeout=10)

                t.assertEqual(ret.returncode, 1, ret.stdout)
                t.assertEqual(
                    ret.stdout,
                    f'run stopped: journal {journal} is not a regular file; '
                    'give a regular file\n',
                )
                t.assertEqual(ret.stderr, '')

            with t.subTest('a link loop stops the command', command=command):
                journal.unlink(missing_ok=True)
                journal.symlink_to(journal)

                ret = run(*command, *t.common)

                t.assertEqual(ret.returncode, 1, ret.stdout)
                t.assertEqual(ret.stderr, '')
                t.assertEqual(
                    ret.stdout,
                    f'run stopped: journal {journal} is a symbolic link; put '
                    'the journal itself in place of the link\n',
                )
                t.assertFalse((t.root / 'shows').exists())

    def test_journal_below_a_link_loop(t) -> None:
        plain = run('verify', *t.common)
        journal = Path(t.common[-1])
        loop = journal.with_name('a')
        loop.symlink_to('b')
        loop.with_name('b').symlink_to('a')
        below = str(loop / journal.name)

        # The dry run of apply does not read the journal.
        for command in (
            ('preflight',), ('apply', '--real'), ('verify',), ('undo',),
            ('delete',),
        ):  # fmt: skip
            with t.subTest(command=command):
                ret = run(*command, *t.common[:-1], below)

                t.assertEqual(ret.returncode, 1, ret.stdout)
                t.assertEqual(
                    ret.stdout,
                    f'run stopped: folder {loop} of journal {below} is a '
                    'link loop or crosses too many links; give a journal '
                    'path without it\n',
                )
                t.assertEqual(ret.stderr, '')

        with t.subTest('a journal path without the loop'):
            ret = run('verify', *t.common)

            t.assertEqual(ret.returncode, 0, ret.stdout)
            t.assertEqual(ret.stdout, plain.stdout)

    def test_root_that_does_not_open(t) -> None:
        gone = f'{t.root}-gone'
        common = [
            gone if argument == str(t.root) else argument
            for argument in t.common
        ]
        for command in ('preflight', 'apply', 'undo', 'delete', 'verify'):
            with t.subTest(command):
                ret = run(command, *common)

                t.assertEqual(ret.returncode, 1, ret.stdout)
                t.assertEqual(
                    ret.stdout.splitlines()[-1],
                    f'run stopped: root does not open: {gone}: No such file '
                    'or directory; connect the drive, or fix --root',
                )
                t.assertEqual(ret.stderr, '')

    def test_folder_without_search_permission(t) -> None:
        apply = ('apply', *t.common, *t.scope, '--real')
        for name in ('.', SHOW):
            folder = t.root / name
            with t.subTest('stops before a change', folder=name):
                folder.chmod(0o644)

                ret = run(*apply)

                folder.chmod(0o755)
                t.assertEqual(ret.returncode, 1, ret.stdout)
                t.assertIn(
                    f'folder {name} is not searchable; give the folder '
                    'search permission, then run the command again\n',
                    ret.stdout,
                )
                t.assertEqual(ret.stderr, '')
                t.assertFalse(Path(t.common[-1]).exists())

        with t.subTest('the same command runs with the permission'):
            ret = run(*apply)
            t.assertEqual(ret.returncode, 0, ret.stdout)

    def test_apply_journal_mode(t) -> None:
        t.addCleanup(os.umask, os.umask(0o077))

        ret = run('apply', *t.common, *t.scope, '--real')

        t.assertEqual(ret.returncode, 0, ret.stdout)
        mode = Path(t.common[-1]).stat().st_mode & 0o777
        t.assertEqual(mode, 0o664)

    def test_preflight_control_characters(t) -> None:
        journal = Path(t.common[-1])
        journal.write_text('done\tmove\tNew/b\x1b[2J\u202e.mkv\tx.mkv\n')

        ret = run('preflight', *t.common)

        t.assertEqual(ret.returncode, 1)
        t.assertIn(
            'journal line 1 matches no row of the plan: '
            f'move New/b\\x1b[2J\\u202e.mkv x.mkv; journal {journal}\n',
            ret.stdout,
        )
        t.assertIsNone(RAW_CONTROL.search(ret.stdout + ret.stderr))

    def test_scope(t) -> None:
        with t.subTest('delete, undo and verify take no scope'):
            for command in ('delete', 'undo', 'verify'):
                ret = run(command, *t.common, *t.scope)
                t.assertEqual(ret.returncode, 2, command)

        with t.subTest('an empty scope is an error'):
            ret = run('preflight', *t.common, '--scope', '')
            t.assertEqual(ret.returncode, 2)
            t.assertIn('scope is empty', ret.stderr)

        with t.subTest('a scope that selects no row is an error'):
            ret = run('apply', *t.common, '--scope', 'shows/none', '--real')
            t.assertEqual(ret.returncode, 1)
            t.assertEqual(ret.stdout, 'scope selects no row: shows/none\n')
            t.assertFalse((t.root / 'shows').exists())

        with t.subTest('a trailing slash selects the same rows'):
            ret = run('preflight', *t.common, '--scope', 'shows/show.one/')
            t.assertEqual(ret.returncode, 0, ret.stdout)
            t.assertEqual(ret.stdout, 'preflight passed: 4 steps\n')


class BatchOptionTests(TestCase):
    """CLI tests for the option --batch of plan and check."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.root = Path(folder.name)
        t.inputs = write_drive(t.root)
        t.batch = t.root / 'batch.json'
        t.batch.write_text(save_file_text(LISTING))
        list_copies(t.batch, t.inputs['texts'])
        t.tables = [
            argument
            for name in ('streams', 'damage', 'crc32', 'texts', 'catalog')
            for argument in (f'--{name}', str(t.inputs[name]))
        ]  # fmt: skip

    def test_plan(t) -> None:
        listed = run(
            'plan', '--listing', str(t.inputs['listing']), *t.tables,
            '--verified-on', '2001-02-03', '--out', str(t.root / 'listed'),
        )  # fmt: skip

        ret = run(
            'plan', '--batch', str(t.batch), *t.tables,
            '--verified-on', '2001-02-03', '--out', str(t.root / 'batch'),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 0, ret.stderr)
        t.assertEqual(listed.returncode, 0, listed.stderr)
        t.assertEqual(
            ret.stdout.splitlines()[1:], listed.stdout.splitlines()[1:]
        )
        t.assertEqual(
            tree_bytes(t.root / 'batch'), tree_bytes(t.root / 'listed')
        )

    def test_check(t) -> None:
        planned = run(
            'plan', '--listing', str(t.inputs['listing']), *t.tables,
            '--verified-on', '2001-02-03', '--out', str(t.root / 'plan'),
        )  # fmt: skip

        ret = run(
            'check', '--batch', str(t.batch),
            '--plan', str(t.root / 'plan' / 'plan.tsv'),
        )  # fmt: skip

        t.assertEqual(planned.returncode, 0, planned.stderr)
        t.assertEqual(ret.returncode, 0, ret.stderr)
        t.assertEqual(ret.stdout, 'check passed: 17 rows\n')

    def test_listing_and_batch(t) -> None:
        ret = run(
            'check', '--listing', str(t.inputs['listing']),
            '--batch', str(t.batch), '--plan', 'plan.tsv',
        )  # fmt: skip

        t.assertEqual(ret.returncode, 2)
        t.assertEqual(ret.stdout, '')
        t.assertEqual(
            ret.stderr.splitlines()[-1],
            'video-library check: error: argument --batch: not allowed '
            'with argument --listing',
        )


class InspectCommandTests(TestCase):
    """CLI tests for the video-library inspect command."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.root = Path(folder.name)
        t.inputs = write_drive(t.root)
        t.batch = t.root / 'batch.json'

    def test_import(t) -> None:
        with t.subTest('writes the save file that plan reads by --batch'):
            tables = [
                argument
                for name in ('streams', 'damage', 'crc32', 'texts', 'catalog')
                for argument in (f'--{name}', str(t.inputs[name]))
            ]  # fmt: skip
            listed = run(
                'plan', '--listing', str(t.inputs['listing']), *tables,
                '--verified-on', '2001-02-03', '--out', str(t.root / 'listed'),
            )  # fmt: skip

            ret = run(
                'inspect', 'import', '--listing', str(t.inputs['listing']),
                '--batch', str(t.batch),
            )  # fmt: skip

            t.assertEqual(listed.returncode, 0, listed.stderr)
            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(
                ret.stdout,
                f'save file written to {t.batch}\nfiles: 10\nfolders: 4\n',
            )
            planned = run(
                'plan', '--batch', str(t.batch), *tables,
                '--verified-on', '2001-02-03', '--out', str(t.root / 'batch'),
            )  # fmt: skip
            t.assertEqual(planned.returncode, 0, planned.stderr)
            t.assertEqual(
                tree_bytes(t.root / 'batch'), tree_bytes(t.root / 'listed')
            )

        with t.subTest('stops at a save file that exists'):
            ret = run(
                'inspect', 'import', '--listing', str(t.inputs['listing']),
                '--batch', str(t.batch),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                f'inspect stopped: save file exists: {t.batch}; import '
                'writes a new save file only\n',
            )

        listing = t.root / 'bad.tsv'
        for label, rows, line in (
            (
                'stops at a path listed 2 times',
                'f\t7\ta\nf\t9\ta\n',
                (
                    f'bad listing {listing}: files entry 2: path listed 2 '
                    'times: a; one entry per path'
                ),
            ),
            (
                'stops at a file and a folder on one path',
                'd\t4096\ta\nf\t7\ta\n',
                (
                    f'bad listing {listing}: files entry 2: path listed 2 '
                    'times: a; one entry per path'
                ),
            ),
            (
                'stops at a size below 0',
                'f\t-1\ta\n',
                (
                    "bad --listing line 2: size '-1'; a whole number of "
                    'bytes, 0 or more'
                ),
            ),
        ):
            with t.subTest(label):
                listing.write_text(f'd\t4096\t\n{rows}')
                batch = t.root / 'bad.json'

                ret = run(
                    'inspect', 'import', '--listing', str(listing),
                    '--batch', str(batch),
                )  # fmt: skip

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(ret.stdout, f'inspect stopped: {line}\n')
                t.assertFalse(batch.exists())

    def test_status(t) -> None:
        os.utime(t.inputs['listing'], (86400, 86400))
        run(
            'inspect', 'import', '--listing', str(t.inputs['listing']),
            '--batch', str(t.batch),
        )  # fmt: skip
        with t.subTest('prints the state of the save file'):
            ret = run('inspect', 'status', '--batch', str(t.batch))

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(
                ret.stdout.splitlines(),
                [
                    'batch: 10 files, 123 bytes, 4 folders; open steps: list',
                    (
                        f'save file: {t.batch}, format video-library-batch, '
                        'version 1'
                    ),
                    (
                        f'listing: {t.inputs["listing"]}, modified '
                        '1970-01-02T00:00:00Z'
                    ),
                    'step list: 0 done, 14 open',
                ],
            )

        with t.subTest('stops at a save file that is no JSON object'):
            t.batch.write_text('[]')

            ret = run('inspect', 'status', '--batch', str(t.batch))

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                f'inspect stopped: bad save file {t.batch}: not a JSON '
                'object; a JSON object with format, version, root, state and '
                'files\n',
            )

        with t.subTest('stops at a FIFO without a hang'):
            fifo = t.root / 'fifo.json'
            os.mkfifo(fifo)

            try:
                ret = run(
                    'inspect', 'status', '--batch', str(fifo), timeout=10
                )
            except subprocess.TimeoutExpired:
                t.fail('inspect status hangs at a FIFO')

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                f'inspect stopped: bad save file {fifo}: not a regular file; '
                'a regular file\n',
            )

    def test_scan(t) -> None:
        library = t.root / 'library'
        film = library / 'movies' / 'f1.2001'
        season = library / 'shows' / 'x' / 'season 01'
        film.mkdir(parents=True)
        season.mkdir(parents=True)
        (film / 'f1.2001.mkv').write_bytes(b'0123456789')
        (season / 'x s01e01.mkv').write_bytes(b'01234')
        (season / 'INFO.yaml').write_bytes(b'')
        listing = t.root / 'library.tsv'
        listing.write_text(listing_of(library))
        imported = t.root / 'imported.json'
        with t.subTest(
            'writes the save file of import, apart from state and root'
        ):
            modified = datetime.fromtimestamp(library.stat().st_mtime, UTC)
            listed = run(
                'inspect', 'import', '--listing', str(listing),
                '--batch', str(imported),
            )  # fmt: skip

            ret = run(
                'inspect', 'scan', '--root', str(library),
                '--batch', str(t.batch),
            )  # fmt: skip

            t.assertEqual(listed.returncode, 0, listed.stderr)
            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(
                ret.stdout,
                f'save file written to {t.batch}\nfiles: 3\nfolders: 5\n'
                'skipped: 0\n',
            )
            scanned = json.loads(t.batch.read_text())
            expected = json.loads(imported.read_text())
            t.assertEqual(
                scanned['state'],
                {
                    'listing': {
                        'path': str(library),
                        'modified': modified.strftime('%Y-%m-%dT%H:%M:%SZ'),
                    }
                },
            )
            t.assertEqual(scanned['root'], str(library))
            t.assertIsNone(expected['root'])
            t.assertEqual(
                {**scanned, 'state': {}, 'root': None},
                {**expected, 'state': {}},
            )

        with t.subTest('prints a line per skipped entry, in name order'):
            (library / 'movies' / 'link').symlink_to('f1.2001')
            (library / 'dangling').symlink_to('nowhere')
            os.mkfifo(library / 'fifo')
            batch = t.root / 'skips.json'

            ret = run(
                'inspect', 'scan', '--root', str(library),
                '--batch', str(batch),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(
                ret.stdout,
                f'save file written to {batch}\nfiles: 3\nfolders: 5\n'
                'skipped: 3\nskip: link: dangling\n'
                'skip: not a regular file: fifo\nskip: link: movies/link\n',
            )

        with t.subTest('stops at a save file that exists'):
            ret = run(
                'inspect', 'scan', '--root', str(library),
                '--batch', str(t.batch),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                f'inspect stopped: save file exists: {t.batch}; import '
                'writes a new save file only\n',
            )

        with t.subTest('stops at a root folder that does not exist'):
            root = t.root / 'none'
            batch = t.root / 'none.json'

            ret = run(
                'inspect', 'scan', '--root', str(root), '--batch', str(batch)
            )  # fmt: skip

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                'inspect stopped: [Errno 2] No such file or directory: '
                f"'{root}'\n",
            )
            t.assertFalse(batch.exists())

        with t.subTest('stops at a name that import refuses, with its line'):
            (library / 'f\x1b').write_bytes(b'')
            batch = t.root / 'control.json'

            ret = run(
                'inspect', 'scan', '--root', str(library),
                '--batch', str(batch),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                'inspect stopped: listing path holds a control character: '
                "'f\\x1b'\n",
            )
            t.assertFalse(batch.exists())

    def test_scan_root_that_does_not_print(t) -> None:
        for number, (raw, form) in enumerate(
            (('\n', '\\n'), ('\x1b', '\\x1b'), ('\ufffe', '\\ufffe'))
        ):
            with t.subTest('scans after the way out of the stop', form=form):
                library = t.root / f'li{raw}b'
                library.mkdir()
                (library / 'a.mkv').write_bytes(b'')
                link = t.root / f'link{number}'
                batch = t.root / f'root{number}.json'

                # Two cycles, because the way out changes the root.
                stopped = run(
                    'inspect', 'scan', '--root', str(library),
                    '--batch', str(batch),
                )  # fmt: skip

                t.assertEqual(stopped.returncode, 1, stopped.stderr)
                t.assertEqual(
                    stopped.stdout,
                    'inspect stopped: root folder holds a character that '
                    f'does not print: {t.root}/li{form}b; give the folder by '
                    'a path without it, such as a symbolic link to the '
                    'folder\n',
                )
                t.assertFalse(batch.exists())

                link.symlink_to(library)

                ret = run(
                    'inspect', 'scan', '--root', str(link),
                    '--batch', str(batch),
                )  # fmt: skip

                t.assertEqual(ret.returncode, 0, ret.stdout)
                saved = json.loads(batch.read_text())
                t.assertEqual(saved['root'], str(link))

        with t.subTest('stops at the absolute path of a relative root'):
            library = t.root.resolve() / 'lo\nw'
            library.mkdir()
            batch = t.root / 'relative.json'

            ret = run(
                'inspect', 'scan', '--root', '.', '--batch', str(batch),
                cwd=library,
            )  # fmt: skip

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                'inspect stopped: root folder holds a character that does '
                f'not print: {library.parent}/lo\\nw; give the folder by a '
                'path without it, such as a symbolic link to the folder\n',
            )
            t.assertFalse(batch.exists())


class InspectTextsCommandTests(TestCase):
    """CLI tests for the video-library inspect texts command."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.work = Path(folder.name).resolve()
        t.drive = t.work / 'drive'
        t.out = t.work / 'texts'
        t.listing = t.work / 'listing.tsv'
        for path, text in {**TEXT_DRIVE, **TEXT_FILES}.items():
            file = t.drive / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text)
        t.listing.write_text(listing_of(t.drive))

    def texts(t, *options: str) -> subprocess.CompletedProcess[str]:
        """Run the command on the listing with the folder `t.out`."""
        return run(
            'inspect', 'texts', '--listing', str(t.listing),
            '--out', str(t.out), *options,
        )  # fmt: skip

    def plan(
        t, texts: Path, rules: str = ''
    ) -> subprocess.CompletedProcess[str]:
        """Run `plan` with the folder `texts`, and with `rules` above the
        rules of the catalog, into the folder `plan-<texts>`."""
        for name, text in (
            ('streams.tsv', f'{STREAM_HEADER}\n'),
            ('damage.tsv', ''),
            ('crc32.tsv', 'path\tsize\texpected\tactual\tresult\n'),
            ('catalog.toml', f'{rules}{TEXT_CATALOG}'),
        ):
            (t.work / name).write_text(text)
        (t.work / 'streams.tsv').chmod(0o600)
        (t.work / 'crc32.tsv').chmod(0o600)
        return run(
            'plan', '--listing', str(t.listing), '--texts', str(texts),
            '--streams', str(t.work / 'streams.tsv'),
            '--damage', str(t.work / 'damage.tsv'),
            '--crc32', str(t.work / 'crc32.tsv'),
            '--catalog', str(t.work / 'catalog.toml'),
            '--verified-on', '2001-02-03',
            '--out', str(t.work / f'plan-{texts.name}'),
        )  # fmt: skip

    def test_makes_the_folder_that_plan_reads(t) -> None:
        hand = t.work / 'hand'
        for path, text in TEXT_FILES.items():
            file = hand / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text)

        ret = t.texts('--root', str(t.drive))

        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
        t.assertEqual(
            ret.stdout,
            f'text copies of {t.drive} written to {t.out}\n'
            'copies: 5; refused: 0\n',
        )
        t.assertEqual(tree_bytes(t.out), tree_bytes(hand))
        for texts in (t.out, hand):
            planned = t.plan(texts)
            t.assertEqual(planned.returncode, 0, planned.stdout)
        t.assertEqual(
            (t.work / 'plan-texts/plan.tsv').read_bytes(),
            (t.work / 'plan-hand/plan.tsv').read_bytes(),
        )

    def test_plan_stops_at_the_start_of_release_notes(t) -> None:
        note = 'movies/film.one.2001/notes.srt'
        (t.drive / note).write_text('x' * 5000)
        t.listing.write_text(listing_of(t.drive))
        rules = (
            "[[rule]]\nmatch = 'notes'\nmovie = 'film.one.2001'\n"
            'readme = true\n'
        )
        t.texts('--root', str(t.drive))

        ret = t.plan(t.out, rules)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(
            ret.stdout,
            'plan stopped: text copy of 4096 bytes, where the listing holds '
            f'5000: {note}; copy the file from the drive again, or scan the '
            'drive again when the file changed\n',
        )
        t.assertFalse((t.work / 'plan-texts').exists())
        with t.subTest('passes with the whole copy'):
            (t.out / note).write_text('x' * 5000)

            ret = t.plan(t.out, rules)

            t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)

    def test_takes_the_root_of_a_save_file(t) -> None:
        batch = t.work / 'batch.json'
        run('inspect', 'scan', '--root', str(t.drive), '--batch', str(batch))

        ret = run(
            'inspect', 'texts', '--batch', str(batch), '--out', str(t.out)
        )

        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
        t.assertEqual(sorted(tree_bytes(t.out)), sorted(TEXT_FILES))

    def test_counts_a_file_without_a_copy(t) -> None:
        (t.drive / 'movies/film.one.2001/movie.nfo').unlink()

        ret = t.texts('--root', str(t.drive))

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(
            ret.stdout,
            'refused: movies/film.one.2001/movie.nfo: changed since the '
            'listing; make a new listing\n'
            f'text copies of {t.drive} written to {t.out}\n'
            'copies: 4; refused: 1\n',
        )

    def test_stops_before_the_folder(t) -> None:
        root = ['--root', str(t.drive)]
        lies = '--out lies in the root or holds it'
        for label, out, options, line in (
            (
                'an --out in the root',
                t.drive / 'texts',
                root,
                f'{lies}: {t.drive}/texts; give a folder outside the root',
            ),
            (
                'no root',
                t.work / 'new',
                [],
                'no root in the save file; give --root <folder>',
            ),
            (
                'a root that is missing',
                t.work / 'new',
                ['--root', str(t.work / 'none')],
                (
                    f'root does not open: {t.work}/none: No such file or '
                    'directory; connect the drive, or fix --root'
                ),
            ),
            (
                'an --out in a missing folder of the root',
                t.drive / 'none/texts',
                root,
                f'{lies}: {t.drive}/none/texts; give a folder outside the root',
            ),
            (
                'an --out in a missing folder',
                t.work / 'none/new',
                root,
                (
                    f'no folder {t.work}/none for --out; make the folder, or '
                    'give another --out'
                ),
            ),
        ):
            with t.subTest(label):
                t.out = out

                ret = t.texts(*options)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(ret.stdout, f'inspect stopped: {line}\n')
                t.assertFalse(out.exists())
        with t.subTest('an empty folder at --out'):
            t.out = t.work / 'taken'
            t.out.mkdir()

            ret = t.texts(*root)

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                f'inspect stopped: --out exists: {t.out}; give a new folder\n',
            )
            t.assertEqual(list(t.out.iterdir()), [])


class UsageErrorTests(TestCase):
    """CLI tests for the usage errors of the video-library commands."""

    def test_escapes_the_argument(t) -> None:
        for label, arguments, line in (
            (
                'an unrecognized argument',
                ('skill', 'x\x07\nnext line\x1b'),
                (
                    'video-library: error: unrecognized arguments: '
                    'x\\x07\\nnext line\\x1b'
                ),
            ),
            (
                'an unknown option of tidy',
                (
                    'tidy',
                    'shows/x',
                    '--batch',
                    'b',
                    '--out',
                    'o',
                    '--zz\nquestion: x',
                ),
                (
                    'video-library: error: unrecognized arguments: '
                    '--zz\\nquestion: x'
                ),
            ),
            (
                'an ambiguous option of a command',
                ('check', '--p=x\x07\nnext line\x1b'),
                (
                    'video-library check: error: ambiguous option: '
                    '--p=x\\x07\\nnext line\\x1b could match --plan, --preview'
                ),
            ),
            (
                'an invalid value of an action of a command',
                ('inspect', 'has', '--year', '20\u280001'),
                (
                    'video-library inspect has: error: argument --year: '
                    "invalid int value: '20\\u280001'"
                ),
            ),
        ):
            with t.subTest(label):
                ret = run(*arguments)

                t.assertEqual(ret.returncode, 2)
                t.assertEqual(ret.stdout, '')
                t.assertEqual(ret.stderr.splitlines()[-1], line)

    def test_a_repeated_preview_option(t) -> None:
        for command in ('check', 'preflight', 'apply', 'delete'):
            with t.subTest(command):
                ret = run(command, '--preview', 'one', '--preview', 'two')

                t.assertEqual(ret.returncode, 2, ret.stderr)
                t.assertEqual(ret.stdout, '')
                t.assertEqual(
                    ret.stderr.splitlines()[-1],
                    f'video-library {command}: error: argument --preview: '
                    'given more than once; give the option 1 time',
                )


class SkillCommandTests(TestCase):
    """CLI tests for the video-library skill command."""

    def test_skill(t) -> None:
        ret = run('skill')

        t.assertEqual(ret.returncode, 0)
        t.assertEqual(ret.stderr, '')
        t.assertEqual(ret.stdout.partition('\n')[0], '# video-library')


class LookupCommandTests(TestCase):
    """CLI tests for the video-library lookup command."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.root = Path(folder.name)
        t.cache = t.root / 'cache'

    def test_take(t) -> None:
        with t.subTest('stores an answer file as the entry of its title'):
            answer = t.root / 'stores.json'
            answer.write_text(json.dumps(tmdb_show(recent())))

            ret = run(
                'lookup', 'take', '--answer', str(answer),
                '--cache', str(t.cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(ret.stdout, 'taken: tv 7, 2 seasons, 3 episodes\n')
            t.assertEqual(
                json.loads((t.cache / 'tv' / '7.json').read_text()),
                json.loads(answer.read_text()),
            )

        with t.subTest('stores an answer of 15 pages'):
            answer = t.root / 'pages.json'
            pages = ['https://www.themoviedb.org/tv/1001'] * 15
            document = {**tmdb_show(recent()), 'id': 1001, 'pages': pages}
            answer.write_text(json.dumps(document))

            ret = run(
                'lookup', 'take', '--answer', str(answer),
                '--cache', str(t.cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(
                ret.stdout, 'taken: tv 1001, 2 seasons, 3 episodes\n'
            )

        with t.subTest('stops at a member that breaks the entry form'):
            answer = t.root / 'api.json'
            document = {**tmdb_show(recent()), 'id': 8, 'feeder': 'api'}
            answer.write_text(json.dumps(document))

            ret = run(
                'lookup', 'take', '--answer', str(answer),
                '--cache', str(t.cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                f'lookup stopped: bad TMDb answer {answer}: member feeder: '
                '"api"; "website"\n',
            )
            t.assertFalse((t.cache / 'tv' / '8.json').exists())

        with t.subTest('stops at an answer of another title'):
            stored = t.cache / 'tv' / '7.json'
            stored.parent.mkdir(parents=True, exist_ok=True)
            stored.write_text(json.dumps(tmdb_show(recent())))
            answer = t.root / 'other.json'
            document = tmdb_show(recent())
            document['facts']['title'] = 'y'
            answer.write_text(json.dumps(document))

            ret = run(
                'lookup', 'take', '--answer', str(answer),
                '--cache', str(t.cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                f'lookup stopped: bad TMDb answer {answer}: title "y" differs '
                'from "x" of the stored entry; give --replace to store it\n',
            )

        with t.subTest('stores an answer of another title by --replace'):
            stored = t.cache / 'tv' / '7.json'
            stored.parent.mkdir(parents=True, exist_ok=True)
            stored.write_text(json.dumps(tmdb_show(recent())))
            answer = t.root / 'replace.json'
            document = tmdb_show(recent())
            document['facts']['title'] = 'y'
            answer.write_text(json.dumps(document))

            ret = run(
                'lookup', 'take', '--answer', str(answer), '--replace',
                '--cache', str(t.cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(ret.stdout, 'taken: tv 7, 2 seasons, 3 episodes\n')
            t.assertEqual(json.loads(stored.read_text()), document)

    def test_show(t) -> None:
        fetched = recent()
        store(t.cache, tmdb_show(fetched))

        with t.subTest('prints the title and its seasons'):
            ret = run('lookup', 'show', '--id', '7', '--cache', str(t.cache))

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(
                ret.stdout,
                f'title\tid=7\ttitle=x\toriginal_title=w\tyear=2001\t'
                f'fetched={fetched}\n'
                'season\tnumber=0\tname=Specials\tepisodes=1\n'
                'season\tnumber=1\tname=Season 1\tepisodes=2\n',
            )

        with t.subTest('prints the episodes of a season'):
            ret = run(
                'lookup', 'show', '--id', '7', '--season', '1',
                '--cache', str(t.cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(
                ret.stdout,
                'episode\tcode=s01e01\ttitle=x one\tair_date=2001-01-02\t'
                'runtime=24\n'
                'episode\tcode=s01e02\ttitle=x two\n',
            )

        with t.subTest('misses a show without an entry'):
            ret = run('lookup', 'show', '--id', '9', '--cache', str(t.cache))

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                "miss: tv 9; hand over the website answer with 'lookup take'\n",
            )

        with t.subTest('misses a show of a read more than 180 days ago'):
            read = datetime.now(UTC) - timedelta(days=200)
            fetched = read.strftime('%Y-%m-%dT%H:%M:%SZ')
            store(t.cache, {**tmdb_show(fetched), 'id': 6})
            expired = (read + timedelta(days=180)).strftime('%Y-%m-%d')

            ret = run('lookup', 'show', '--id', '6', '--cache', str(t.cache))

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                f'miss: tv 6 expired on {expired}; hand over a new website '
                "answer with 'lookup take'\n",
            )

        with t.subTest('leaves out an expired show of a name'):
            ret = run('lookup', 'show', '--name', 'x', '--cache', str(t.cache))

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertRegex(ret.stdout, r'^title\tid=7\t')

        with t.subTest('skips an entry that does not load'):
            (t.cache / 'tv' / '13.json').write_text('{not json')

            ret = run('lookup', 'show', '--name', 'x', '--cache', str(t.cache))

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(
                ret.stderr,
                'skipped: tv/13.json: not JSON: Expecting property name '
                'enclosed in double quotes: line 1 column 2 (char 1); a JSON '
                'object of the entry form\n',
            )

    def test_film(t) -> None:
        fetched = recent()
        store(t.cache, tmdb_film(fetched))

        ret = run('lookup', 'film', '--id', '5', '--cache', str(t.cache))

        t.assertEqual(ret.returncode, 0, ret.stderr)
        t.assertEqual(
            ret.stdout,
            f'film\tid=5\ttitle=f\tyear=2002\truntime=90\tfetched={fetched}\n',
        )

        with t.subTest('prints the film of a name and year'):
            ret = run(
                'lookup', 'film', '--name', 'F', '--year', '2002',
                '--cache', str(t.cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(
                ret.stdout,
                f'film\tid=5\ttitle=f\tyear=2002\truntime=90\tfetched={fetched}\n',
            )

        with t.subTest('misses a name without a film'):
            ret = run('lookup', 'film', '--name', 'y', '--cache', str(t.cache))

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                "miss: movie 'y'; hand over the website answer with 'lookup take'\n",
            )

    def test_pin(t) -> None:
        with t.subTest('pins a name'):
            cache = t.root / 'new'

            ret = run(
                'lookup', 'pin', '--kind', 'tv', '--name', 'X Y', '--id', '5',
                '--cache', str(cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(ret.stdout, 'pinned\tkind=tv\tname=x.y\tid=5\n')
            t.assertEqual((cache / 'pins.json').read_text(), '{"tv:x.y":5}\n')

        with t.subTest('stops on another id without --replace'):
            cache = t.root / 'other id'
            cache.mkdir()
            (cache / 'pins.json').write_text('{"tv:x.y":5}\n')

            ret = run(
                'lookup', 'pin', '--kind', 'tv', '--name', 'x y', '--id', '6',
                '--cache', str(cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                'lookup stopped: pin tv:x.y holds id 5, not 6; compare both '
                'ids, then give --replace to pin the new id\n',
            )
            t.assertEqual((cache / 'pins.json').read_text(), '{"tv:x.y":5}\n')

        with t.subTest('removes a pin'):
            cache = t.root / 'remove'
            cache.mkdir()
            (cache / 'pins.json').write_text('{"tv:x.y":5}\n')

            ret = run(
                'lookup', 'pin', '--kind', 'tv', '--name', 'x y', '--remove',
                '--cache', str(cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(ret.stdout, 'unpinned\tkind=tv\tname=x.y\tid=5\n')
            t.assertEqual((cache / 'pins.json').read_text(), '{}\n')

        with t.subTest('prints the name form of a name with a tab'):
            cache = t.root / 'tab'

            ret = run(
                'lookup', 'pin', '--kind', 'film', '--name', 'x\ty', '--id',
                '5', '--cache', str(cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(ret.stdout, 'pinned\tkind=movie\tname=x.y\tid=5\n')

        with t.subTest('stops on a name with an empty name form'):
            cache = t.root / 'empty'

            ret = run(
                'lookup', 'pin', '--kind', 'tv', '--name', '!!', '--id', '5',
                '--cache', str(cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                'lookup stopped: name "!!" has an empty name form; pin the '
                'name that the library folder uses\n',
            )
            t.assertFalse(cache.exists())

    def test_pinned_name(t) -> None:
        fetched = recent()
        other = tmdb_show(fetched)
        other['id'] = 8
        other['facts']['year'] = 2003
        with t.subTest('prints the entry of a pinned name of 2 entries'):
            cache = t.root / 'two'
            store(cache, tmdb_show(fetched))
            store(cache, other)
            (cache / 'pins.json').write_text('{"tv:x":8}\n')

            ret = run('lookup', 'show', '--name', 'x', '--cache', str(cache))

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(
                ret.stdout,
                'pin\tkind=tv\tname=x\tid=8\n'
                f'title\tid=8\ttitle=x\toriginal_title=w\tyear=2003\t'
                f'fetched={fetched}\n'
                'season\tnumber=0\tname=Specials\tepisodes=1\n'
                'season\tnumber=1\tname=Season 1\tepisodes=2\n',
            )

        with t.subTest('misses a pinned id without an entry'):
            cache = t.root / 'no entry'
            store(cache, tmdb_show(fetched))
            (cache / 'pins.json').write_text('{"tv:x":9}\n')

            ret = run('lookup', 'show', '--name', 'x', '--cache', str(cache))

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                "miss: tv 9; hand over the website answer with 'lookup take'\n",
            )

        with t.subTest('stops on a pinned entry of another year'):
            cache = t.root / 'other year'
            store(cache, tmdb_show(fetched))
            (cache / 'pins.json').write_text('{"tv:x":7}\n')

            ret = run(
                'lookup', 'show', '--name', 'x', '--year', '2003',
                '--cache', str(cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                'lookup stopped: pin tv:x holds id 7 of year 2001, not 2003; '
                "remove the pin with 'lookup pin --kind tv --name x "
                "--remove'\n",
            )

        with t.subTest('stops on a pin file that breaks its form'):
            cache = t.root / 'bad pins'
            store(cache, tmdb_show(fetched))
            (cache / 'pins.json').write_text('not json')

            ret = run('lookup', 'show', '--name', 'x', '--cache', str(cache))

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                f'lookup stopped: bad pin file {cache.resolve() / "pins.json"}: '
                'not JSON: Expecting value: line 1 column 1 (char 0); a JSON '
                'object of keys tv:<name form> or movie:<name form>, each '
                'with an id from 1 to 999999999\n',
            )

    def test_prune(t) -> None:
        read = datetime.now(UTC) - timedelta(days=200)
        old = read.strftime('%Y-%m-%dT%H:%M:%SZ')
        expiry = (read + timedelta(days=180)).strftime('%Y-%m-%d')
        with t.subTest('lists each entry past its date'):
            cache = t.root / 'list'
            store(cache, tmdb_show(old))
            store(cache, tmdb_film(recent()))

            ret = run('lookup', 'prune', '--cache', str(cache))

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(
                ret.stdout, f'expired\tkind=tv\tid=7\texpiry={expiry}\n'
            )
            t.assertTrue((cache / 'tv' / '7.json').exists())

        with t.subTest('removes each entry past its date with --real'):
            cache = t.root / 'real'
            store(cache, tmdb_show(old))
            store(cache, tmdb_film(recent()))

            ret = run('lookup', 'prune', '--real', '--cache', str(cache))

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(
                ret.stdout, f'removed\tkind=tv\tid=7\texpiry={expiry}\n'
            )
            t.assertFalse((cache / 'tv' / '7.json').exists())
            t.assertTrue((cache / 'movie' / '5.json').exists())

    def test_season_of_a_name(t) -> None:
        fetched = recent()
        with t.subTest('stops on 1 match without the season'):
            cache = t.root / 'one'
            store(cache, tmdb_show(fetched))

            ret = run(
                'lookup', 'show', '--name', 'x', '--season', '2',
                '--cache', str(cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                'lookup stopped: tv 7 holds no season 2; run lookup show '
                'without --season for its seasons\n',
            )

        with t.subTest('prints the candidates of 2 matches'):
            cache = t.root / 'two'
            store(cache, tmdb_show(fetched))
            other = tmdb_show(fetched)
            other['id'] = 10
            other['facts']['seasons'] = [
                {'number': 2, 'episodes': [{'number': 1}]}
            ]
            store(cache, other)

            ret = run(
                'lookup', 'show', '--name', 'x', '--season', '2',
                '--cache', str(cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                'candidate\tid=10\ttitle=x\tyear=2001\n'
                'candidate\tid=7\ttitle=x\tyear=2001\n',
            )

    @patch.dict(os.environ)
    def test_default_cache_folder(t) -> None:
        home = t.root / 'home'
        home.mkdir()
        os.environ['HOME'] = str(home)
        os.environ['COLUMNS'] = '1000'
        for action in ('take', 'show', 'film', 'pin', 'prune'):
            with t.subTest(f'names the default folder in {action} --help'):
                ret = run('lookup', action, '--help')

                t.assertEqual(ret.returncode, 0, ret.stderr)
                t.assertIn(
                    'The cache folder of the TMDb facts, instead of the '
                    'default folder ~/.cache/video-library/tmdb. The cache '
                    'holds the titles of a library, so it stays outside each '
                    'repo.',
                    ret.stdout,
                )

        reads = (
            ('show', '--name', 'x', "miss: tv 'x'"),
            ('film', '--id', '5', 'miss: movie 5'),
        )
        for action, option, value, miss in reads:
            with t.subTest(f'{action} misses in a default folder not made'):
                ret = run('lookup', action, option, value)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(
                    ret.stdout,
                    f"{miss}; hand over the website answer with 'lookup "
                    "take'\n",
                )
                t.assertFalse((home / '.cache').exists())

        with t.subTest('prune lists nothing in a default folder not made'):
            ret = run('lookup', 'prune')

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(ret.stdout, '')
            t.assertFalse((home / '.cache').exists())

        with t.subTest('take stores an answer in the default folder'):
            answer = t.root / 'stores.json'
            answer.write_text(json.dumps(tmdb_show(recent())))

            ret = run('lookup', 'take', '--answer', str(answer))

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(ret.stdout, 'taken: tv 7, 2 seasons, 3 episodes\n')
            cache = home / '.cache' / 'video-library' / 'tmdb'
            t.assertEqual(
                json.loads((cache / 'tv' / '7.json').read_text()),
                json.loads(answer.read_text()),
            )

        for label, value in (('an empty', ''), ('a relative', 'home')):
            with t.subTest(f'lookup stops on {label} HOME'):
                os.environ['HOME'] = value

                ret = run('lookup', 'show', '--name', 'x', cwd=t.root)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(
                    ret.stdout,
                    'lookup stopped: no home folder; give --cache <folder>\n',
                )


def recent() -> str:
    """Return the time of 1 day ago, in the form of `fetched`."""
    yesterday = datetime.now(UTC) - timedelta(days=1)
    return yesterday.strftime('%Y-%m-%dT%H:%M:%SZ')


def tmdb_show(fetched: str) -> dict[str, Any]:
    """Return the TMDb answer of the invented show `x`, id 7, read at
    `fetched`: specials and 1 regular season."""
    return {
        'format': 'video-library-tmdb',
        'version': 1,
        'kind': 'tv',
        'id': 7,
        'language': 'en-US',
        'fetched': fetched,
        'feeder': 'website',
        'pages': ['https://www.themoviedb.org/tv/7'],
        'facts': {
            'title': 'x',
            'original_title': 'w',
            'year': 2001,
            'seasons': [
                {
                    'number': 0,
                    'name': 'Specials',
                    'episodes': [{'number': 1, 'title': 'f'}],
                },
                {
                    'number': 1,
                    'name': 'Season 1',
                    'episodes': [
                        {
                            'number': 1,
                            'title': 'x one',
                            'air_date': '2001-01-02',
                            'runtime': 24,
                        },
                        {'number': 2, 'title': 'x two'},
                    ],
                },
            ],
        },
    }


def tmdb_film(fetched: str) -> dict[str, Any]:
    """Return the TMDb answer of the invented film `f`, id 5, read at
    `fetched`, without an original title."""
    return {
        'format': 'video-library-tmdb',
        'version': 1,
        'kind': 'movie',
        'id': 5,
        'language': 'en-US',
        'fetched': fetched,
        'feeder': 'website',
        'pages': ['https://www.themoviedb.org/movie/5'],
        'facts': {'title': 'f', 'year': 2002, 'runtime': 90},
    }


def store(cache: Path, document: dict[str, Any]) -> None:
    """Write `document` as the entry of its title in the cache `cache`."""
    path = cache / document['kind'] / f'{document["id"]}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document))


class InspectNodeCommandTests(TestCase):
    """CLI tests for the video-library inspect node command."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.root = Path(folder.name)
        t.listing = t.root / 'listing.tsv'
        t.listing.write_text(
            'd\t10\t\n'
            'f\t10\tshows/x/INFO.yaml\n'
            'f\t3\tshows/x/tvshow.nfo\n'
            'f\t20\tshows/x/s01/x.s01e01.a.mkv\n'
            'f\t5\tshows/x/s01/x.s01e01.a.en.srt\n'
            'f\t20\tshows/x/s01/x.s01e03.mkv\n'
        )
        t.texts = t.root / 'texts'
        (t.texts / 'shows' / 'x').mkdir(parents=True)
        (t.texts / 'shows' / 'x' / 'INFO.yaml').write_text(
            'show: x\nfiles:\n  s01e01:\n    group: g\n'
        )

    def test_node(t) -> None:
        with t.subTest('prints the records of a folder and its sub folders'):
            ret = run(
                'inspect', 'node', '--listing', str(t.listing),
                '--path', 'shows/x', '--texts', str(t.texts),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(
                ret.stdout,
                'node\tpath=shows/x\tkind=show\tname=x\tfolders=1\tcopies=2\n'
                'folder\tpath=shows/x\tkind=show\tcopies=0\n'
                'info\tpath=shows/x/INFO.yaml\tstate=read\tshow=x\tentries=1\n'
                'entry\tinfo=shows/x/INFO.yaml\tkey=s01e01\n'
                'file\tpath=shows/x/INFO.yaml\tsize=10\n'
                'file\tpath=shows/x/tvshow.nfo\tsize=3\n'
                'folder\tpath=shows/x/s01\tkind=season\tcopies=2\t'
                'codes=s01e01,s01e03\tgaps=s01e02\n'
                'copy\tpath=shows/x/s01/x.s01e01.a.mkv\tcode=s01e01\twords=a\t'
                'size=20\tfollowers=1\n'
                'copy\tpath=shows/x/s01/x.s01e03.mkv\tcode=s01e03\tsize=20\t'
                'followers=0\n',
            )

        with t.subTest('prints the line held_titles of a text copy'):
            texts = t.root / 'held'
            (texts / 'shows/x').mkdir(parents=True)
            (texts / 'shows/x/INFO.yaml').write_text(
                'held_titles: true\nfiles:\n  s01e01:\n'
            )

            ret = run(
                'inspect', 'node', '--listing', str(t.listing),
                '--path', 'shows/x', '--texts', str(texts),
            )  # fmt: skip

            t.assertIn(
                'info\tpath=shows/x/INFO.yaml\tstate=read\tentries=1\t'
                'held_titles=true\n',
                ret.stdout,
            )

        with t.subTest('reads a save file, and no copy without --texts'):
            batch = t.root / 'batch.json'
            imported = run(
                'inspect', 'import', '--listing', str(t.listing),
                '--batch', str(batch),
            )  # fmt: skip

            ret = run(
                'inspect', 'node', '--batch', str(batch), '--path', 'shows/x'
            )

            t.assertEqual(imported.returncode, 0, imported.stderr)
            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(
                ret.stdout.splitlines()[2],
                'info\tpath=shows/x/INFO.yaml\tstate=absent',
            )

        with t.subTest('stops at a folder that the listing does not hold'):
            ret = run(
                'inspect', 'node', '--listing', str(t.listing),
                '--path', 'shows/y',
            )  # fmt: skip

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout, 'inspect stopped: no listed folder shows/y\n'
            )

        with t.subTest('prints 200 records, then the skip of the next part'):
            films = t.root / 'films.tsv'
            films.write_text(
                ''.join(f'f\t1\tmovies/f/f.{n:03}.mkv\n' for n in range(250))
            )

            first = run(
                'inspect', 'node', '--listing', str(films), '--path', 'movies/f',
            )  # fmt: skip
            ret = run(
                'inspect', 'node', '--listing', str(films), '--path', 'movies/f',
                '--skip', '200',
            )  # fmt: skip

            t.assertEqual(first.returncode, 0, first.stderr)
            t.assertEqual(len(first.stdout.splitlines()), 201)
            t.assertEqual(
                first.stdout.splitlines()[-1], 'more\tlines=52\tskip=200'
            )
            t.assertEqual(ret.returncode, 0, ret.stderr)
            t.assertEqual(
                ret.stdout,
                ''.join(
                    f'copy\tpath=movies/f/f.{n:03}.mkv\twords={n:03}\t'
                    'size=1\tfollowers=0\n'
                    for n in range(198, 250)
                ),
            )


class InspectHasCommandTests(TestCase):
    """CLI tests for the video-library inspect has command."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.root = Path(folder.name)
        t.listing = t.root / 'listing.tsv'
        t.listing.write_text(
            'd\t10\t\n'
            'f\t1\tmovies/f1.2001/f1.2001.mkv\n'
            'f\t1\tmovies/f1.1999/f1.1999.mkv\n'
            'f\t1\tmovies/c/010.0.g.2002/g.2002.mkv\n'
            'f\t1\tshows/g/s01/g.s01e01.mkv\n'
            'd\t0\tshows/g/s00.the.movie\n'
            'd\t0\tshows/x.2005\n'
            'd\t0\tmovies/e.2001\n'
        )

    def test_has(t) -> None:
        for label, title, code, expected in (
            (
                'a match and a candidate of another year',
                ['--film', 'F1', '--year', '2001'],
                0,
                (
                    'match\tside=movies\tpath=movies/f1.2001\tkind=film\tname=f1\t'
                    'year=2001\tcopies=1\n'
                    'candidate\tside=movies\tpath=movies/f1.1999\tkind=film\t'
                    'name=f1\tyear=1999\twhy=other-year\n'
                ),
            ),
            (
                'a film of a collection and a candidate of the other side',
                ['--film', 'g'],
                0,
                (
                    'match\tside=movies\tpath=movies/c/010.0.g.2002\t'
                    'kind=collection-film\tname=g\tyear=2002\tcopies=1\n'
                    'candidate\tside=shows\tpath=shows/g\tkind=show\tname=g\t'
                    'why=other-side\n'
                ),
            ),
            (
                '2 matches without a year',
                ['--film', 'f1'],
                1,
                (
                    'match\tside=movies\tpath=movies/f1.1999\tkind=film\tname=f1\t'
                    'year=1999\tcopies=1\n'
                    'match\tside=movies\tpath=movies/f1.2001\tkind=film\tname=f1\t'
                    'year=2001\tcopies=1\n'
                ),
            ),
            (
                'a folder below a show',
                ['--film', 'The Movie'],
                1,
                (
                    'candidate\tside=shows\tpath=shows/g/s00.the.movie\t'
                    'kind=unknown\twhy=below-show\n'
                ),
            ),
            (
                'a folder without a video',
                ['--film', 'e', '--year', '2001'],
                1,
                (
                    'candidate\tside=movies\tpath=movies/e.2001\tkind=unknown\t'
                    'name=e\tyear=2001\twhy=no-video\n'
                ),
            ),
            (
                'a year in the name',
                ['--show', 'x 2005'],
                0,
                (
                    'match\tside=shows\tpath=shows/x.2005\tkind=show\tname=x\t'
                    'year=2005\tcopies=0\n'
                ),
            ),
            (
                'the same year in --year',
                ['--show', 'x', '--year', '2005'],
                0,
                (
                    'match\tside=shows\tpath=shows/x.2005\tkind=show\tname=x\t'
                    'year=2005\tcopies=0\n'
                ),
            ),
            (
                'a name without a word',
                ['--film', '!!!'],
                1,
                (
                    'inspect stopped: no word in the name: give a name with a '
                    'letter or a digit\n'
                ),
            ),
            (
                'none in this listing',
                ['--show', 'h', '--year', '2001'],
                1,
                'none\tname=h\tyear=2001\tscope=listing.tsv\tfolders=6\n',
            ),
        ):
            with t.subTest(label):
                ret = run(
                    'inspect', 'has', '--listing', str(t.listing), *title
                )

                t.assertEqual(ret.returncode, code, ret.stderr)
                t.assertEqual(ret.stdout, expected)

        with t.subTest('names a save file as the scope'):
            batch = t.root / 'batch.json'
            imported = run(
                'inspect', 'import', '--listing', str(t.listing),
                '--batch', str(batch),
            )  # fmt: skip

            ret = run('inspect', 'has', '--batch', str(batch), '--show', 'h')

            t.assertEqual(imported.returncode, 0, imported.stderr)
            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout, 'none\tname=h\tscope=batch.json\tfolders=6\n'
            )


class IdentifyCommandTests(TestCase):
    """CLI tests for the video-library identify command."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.root = Path(folder.name)
        t.cache = t.root / 'cache'
        t.batch = t.root / 'lib.json'
        t.arrive = t.root / 'lib' / 'arrive'
        for path in (
            'lib/movies/f1.2001/f1.2001.mkv',
            'lib/movies/h.1999/h.1999.mkv',
            'lib/shows/g/s01/g.s01e01.mkv',
        ):
            (t.root / path).parent.mkdir(parents=True, exist_ok=True)
            (t.root / path).write_bytes(b'x')
        (t.root / 'lib/shows/g/s00.m5').mkdir()
        run(
            'inspect', 'scan', '--root', str(t.root / 'lib'),
            '--batch', str(t.batch),
        )  # fmt: skip
        for path in (
            'F1.2001.1080p-GRP/F1.2001.1080p-GRP.mkv',
            'F2.2003.1080p-GRP/F2.2003.1080p-GRP.mkv',
            'F3.2002.720p-GRP/F3.2002.720p-GRP.mkv',
            'F4.1080p-GRP/F4.1080p-GRP.mkv',
            'F5 "q" \\ x (2005)/v.mkv',
        ):
            (t.arrive / path).parent.mkdir(parents=True, exist_ok=True)
            (t.arrive / path).write_bytes(b'x')
        t.fetched = recent()
        for ident, title, year in (
            (1001, 'f1', 2001),
            (1003, 'f3', 2002),
            (1004, 'f4', 2004),
            (1005, 'f4', 2005),
            (1006, 'f5 q x', 2005),
        ):
            store(
                t.cache,
                {
                    **tmdb_film(t.fetched),
                    'id': ident,
                    'pages': [f'https://www.themoviedb.org/movie/{ident}'],
                    'facts': {'title': title, 'year': year, 'runtime': 90},
                },
            )

    def test_held_film_of_1895(t) -> None:
        for year in (1895, 1896):
            store(
                t.cache,
                {
                    **tmdb_film(t.fetched),
                    'id': year,
                    'pages': [f'https://www.themoviedb.org/movie/{year}'],
                    'facts': {'title': 'f6', 'year': year, 'runtime': 90},
                },
            )
        other_name = (
            'question: the library holds the film at another name: run tidy '
            'on it first\tpath=movies/F6 (1895)\tholds=F6 (1895)\n'
        )
        same_name = (
            'question: the library holds the title: --label <word>\t'
            'path=movies/f6.1895\tholds=f6.1895\n'
        )
        for held, year, free, question in (
            ('F6 (1895)', 1895, 'yes', other_name),
            ('f6.1895', 1895, 'no', same_name),
            ('F6 (1895)', 1896, 'yes', ''),
            ('f6.1895', 1896, 'yes', ''),
        ):
            with t.subTest(held, year=year):
                base = t.root / f'{held} {year}'
                arrival = base / 'lib' / 'arrive' / 'F6.1080p-GRP'
                for folder in (base / 'lib' / 'movies' / held, arrival):
                    folder.mkdir(parents=True)
                    (folder / f'{folder.name}.mkv').write_bytes(b'x')
                t.batch = base / 'lib.json'
                run(
                    'inspect', 'scan', '--root', str(base / 'lib'),
                    '--batch', str(t.batch),
                )  # fmt: skip
                node = (
                    f'node\tpath=movies/{held}\tkind=film\tname={held}\t'
                    'folders=0\tcopies=1\n'
                    f'folder\tpath=movies/{held}\tkind=film\tcopies=1\n'
                    f'copy\tpath=movies/{held}/{held}.mkv\tsize=1\t'
                    'followers=0\n'
                )
                rule = (
                    '\n[[rule]]\n'
                    'match = "^arrive/F6\\\\.1080p\\\\-GRP/"\n'
                    f'movie = "f6.{year}"\ntmdb = {year}\n'
                )
                records = (
                    f'folder\tpath={arrival}\ttitle=F6\tvideos=1\n'
                    'none\tname=F6\tscope=lib.json\tfolders=1\n'
                    f'{node if question else ""}'
                    f'film\tid={year}\ttitle=f6\tyear={year}\truntime=90\t'
                    f'fetched={t.fetched}\n'
                    f'new\tpath=movies/f6.{year}/f6.{year}.mkv\tfree={free}\n'
                    f'{question}'
                )
                choice = (str(arrival), '--id', str(year))
                out = base / 'plan'

                ret = t.identify(*choice)
                added = run(
                    'add', '--plan', *choice, '--batch', str(t.batch),
                    '--cache', str(t.cache), '--out', str(out),
                )  # fmt: skip

                t.assertEqual(
                    (ret.returncode, ret.stdout),
                    (1, records) if question else (0, records + rule),
                )
                t.assertTrue(added.stdout.startswith(records), added.stdout)
                t.assertEqual(added.returncode, 1 if question else 0)
                t.assertEqual(out.exists(), not question)

    def identify(t, *arguments: str) -> subprocess.CompletedProcess[str]:
        """Run identify on the save file and the cache of the test."""
        return run(
            'identify', '--batch', str(t.batch), '--cache', str(t.cache),
            *arguments,
        )  # fmt: skip

    def test_identify(t) -> None:
        for label, name, title, year, held in (
            ('a hit', 'F3.2002.720p-GRP', 'F3', ['--year', '2002'], ''),
            ('a miss', 'F2.2003.1080p-GRP', 'F2', ['--year', '2003'], ''),
            ('2 candidates', 'F4.1080p-GRP', 'F4', [], ''),
            (
                'a held title',
                'F1.2001.1080p-GRP',
                'F1',
                ['--year', '2001'],
                'movies/f1.2001',
            ),
        ):
            with t.subTest(f'agrees with inspect and lookup film on {label}'):
                batch = ['--batch', str(t.batch)]
                has = run('inspect', 'has', *batch, '--film', title, *year)
                node = (
                    run('inspect', 'node', *batch, '--path', held).stdout
                    if held
                    else ''
                )
                film = run(
                    'lookup', 'film', '--name', title, *year,
                    '--cache', str(t.cache),
                )  # fmt: skip
                expected = (has.stdout + node + film.stdout).splitlines()

                ret = t.identify(str(t.arrive / name))

                lines = ret.stdout.splitlines()
                t.assertEqual(lines[1 : len(expected) + 1], expected)

        with t.subTest('agrees with lookup film on a pinned hit'):
            cache = ['--cache', str(t.cache)]
            run(
                'lookup', 'pin', '--kind', 'film', '--name', 'F4',
                '--id', '1004', *cache,
            )  # fmt: skip
            batch = ['--batch', str(t.batch)]
            has = run('inspect', 'has', *batch, '--film', 'F4')
            film = run('lookup', 'film', '--name', 'F4', *cache)
            expected = (has.stdout + film.stdout).splitlines()

            ret = t.identify(str(t.arrive / 'F4.1080p-GRP'))

            lines = ret.stdout.splitlines()
            t.assertTrue(film.stdout.startswith('pin\t'), film.stdout)
            t.assertEqual(lines[1 : len(expected) + 1], expected)

        with t.subTest('prints each folder and each question'):
            names = [
                'F3.2002.720p-GRP',
                'F2.2003.1080p-GRP',
                'F1.2001.1080p-GRP',
            ]

            ret = t.identify(*(str(t.arrive / name) for name in names))

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                f'folder\tpath={t.arrive}/F3.2002.720p-GRP\ttitle=F3\t'
                'year=2002\tvideos=1\n'
                'none\tname=F3\tyear=2002\tscope=lib.json\tfolders=3\n'
                'film\tid=1003\ttitle=f3\tyear=2002\truntime=90\t'
                f'fetched={t.fetched}\n'
                'new\tpath=movies/f3.2002/f3.2002.mkv\tfree=yes\n'
                f'folder\tpath={t.arrive}/F2.2003.1080p-GRP\ttitle=F2\t'
                'year=2003\tvideos=1\n'
                'none\tname=F2\tyear=2003\tscope=lib.json\tfolders=3\n'
                "miss: movie 'F2'; hand over the website answer with "
                "'lookup take'\n"
                'question: no cache entry: lookup take --answer <file> or '
                '--id <id>\n'
                f'folder\tpath={t.arrive}/F1.2001.1080p-GRP\ttitle=F1\t'
                'year=2001\tvideos=1\n'
                'match\tside=movies\tpath=movies/f1.2001\tkind=film\t'
                'name=f1\tyear=2001\tcopies=1\n'
                'node\tpath=movies/f1.2001\tkind=film\tname=f1\tyear=2001\t'
                'folders=0\tcopies=1\n'
                'folder\tpath=movies/f1.2001\tkind=film\tcopies=1\n'
                'copy\tpath=movies/f1.2001/f1.2001.mkv\tsize=1\t'
                'followers=0\n'
                'film\tid=1001\ttitle=f1\tyear=2001\truntime=90\t'
                f'fetched={t.fetched}\n'
                'new\tpath=movies/f1.2001/f1.2001.mkv\tfree=no\n'
                'question: the library holds the title: --label <word>\t'
                'path=movies/f1.2001\tholds=f1 2001\n'
                '\n'
                '[[rule]]\n'
                'match = "^arrive/F3\\\\.2002\\\\.720p\\\\-GRP/"\n'
                'movie = "f3.2002"\n'
                'tmdb = 1003\n',
            )

        with t.subTest('writes the keys of the flags of 1 folder'):
            ret = t.identify(
                str(t.arrive / 'F1.2001.1080p-GRP'), '--label', 'extended',
                '--custom-collection', 'c', '--order', '010.0',
            )  # fmt: skip

            t.assertEqual(ret.stderr, '')
            table = tomllib.loads(ret.stdout.split('\n\n', 1)[1])
            t.assertEqual(ret.returncode, 0, ret.stdout)
            t.assertIn(
                'new\tpath=movies/c/010.0.f1.2001/f1.2001.extended.mkv\t'
                'free=yes',
                ret.stdout.splitlines(),
            )
            t.assertEqual(
                table['rule'][0],
                {
                    'match': '^arrive/F1\\.2001\\.1080p\\-GRP/',
                    'movie': 'f1.2001',
                    'tmdb': 1001,
                    'label': 'extended',
                    'collection': 'c',
                    'order': '010.0',
                },
            )

        with t.subTest('writes a rule that fits a name with quotes'):
            name = 'F5 "q" \\ x (2005)'

            ret = t.identify(str(t.arrive / name))

            t.assertEqual(ret.stderr, '')
            table = tomllib.loads(ret.stdout.split('\n\n', 1)[1])
            rule = table['rule'][0]
            t.assertEqual(ret.returncode, 0, ret.stdout)
            t.assertEqual(rule['movie'], 'f5.q.x.2005')
            t.assertRegex(f'arrive/{name}/v.mkv', rule['match'])

        with t.subTest('asks to change a flag that the catalog refuses'):
            ret = t.identify(
                str(t.arrive / 'F1.2001.1080p-GRP'), '--label', 'Bad Label'
            )

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(ret.stderr, '')
            t.assertRegex(
                ret.stdout.splitlines()[-1],
                '^question: the catalog refuses the rule: change the flag\t'
                "refusal=bad label: 'Bad Label'; ",
            )

        for name in ('f1.2001', 'movies', 'staging', 'coll', 'extras', 'Subs'):
            with t.subTest(f'writes a rule that fits only the arrival {name}'):
                (t.arrive / name).mkdir()
                (t.arrive / name / 'v.mkv').write_bytes(b'x')
                listed = json.loads(t.batch.read_text())['files']

                ret = t.identify(
                    str(t.arrive / name), '--id', '1003', '--label', 'x'
                )

                t.assertEqual(ret.returncode, 0, ret.stdout)
                table = tomllib.loads(ret.stdout.split('\n\n', 1)[1])
                match = table['rule'][0]['match']
                fitted = [
                    entry['path']
                    for entry in listed
                        if re.search(match, entry['path'])
                ]  # fmt: skip
                t.assertEqual(match, f'^arrive/{re.escape(name)}/')
                t.assertRegex(f'arrive/{name}/v.mkv', match)
                t.assertEqual(fitted, [])

        with t.subTest('refuses an empty flag value'):
            ret = t.identify(
                str(t.arrive / 'F1.2001.1080p-GRP'), '--label', ''
            )

            t.assertEqual(ret.returncode, 2, ret.stderr)
            t.assertIn('the value is empty', ret.stderr)

        for label, arguments, expected in (
            (
                'stops at a flag with several folders',
                ['a', 'b', '--label', 'x'],
                (
                    'identify stopped: a flag needs 1 folder; edit the rule '
                    'table for several\n'
                ),
            ),
            (
                'stops at a save file that does not load',
                ['a', '--batch', 'missing.json'],
                'identify stopped: ',
            ),
        ):
            with t.subTest(label):
                ret = t.identify(*arguments)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertTrue(ret.stdout.startswith(expected), ret.stdout)

    def test_identify_a_match_of_another_arrival(t) -> None:
        store(
            t.cache,
            {
                **tmdb_film(t.fetched),
                'id': 1007,
                'pages': ['https://www.themoviedb.org/movie/1007'],
                'facts': {'title': 'f6', 'year': 2006, 'runtime': 90},
            },
        )
        for label, files, arrivals, folder in (
            (
                'relative arrivals where the name of one fits the other',
                ['c/f6/f6/v.mkv', 'c/f6/f7.2007/v.mkv'],
                ['f6', 'f7.2007'],
                t.root / 'lib/c/f6',
            ),
            (
                'an arrival named like a folder inside another arrival',
                ['d/f6/v.mkv', 'd/f7.2007/v.mkv', 'd/f7.2007/f6/a.srt'],
                [str(t.root / 'lib/d/f6'), str(t.root / 'lib/d/f7.2007')],
                t.root,
            ),
        ):
            with t.subTest(label):
                for path in files:
                    (t.root / 'lib' / path).parent.mkdir(
                        parents=True, exist_ok=True
                    )
                    (t.root / 'lib' / path).write_bytes(b'x')

                ret = run(
                    'identify', '--batch', str(t.batch),
                    '--cache', str(t.cache), *arrivals, cwd=folder,
                )  # fmt: skip

                t.assertEqual(ret.stderr, '')
                t.assertNotIn('question: the match fits', ret.stdout)
                table = tomllib.loads(ret.stdout.split('\n\n', 1)[1])
                match = table['rule'][0]['match']
                fitted = [path for path in files if re.search(match, path)]
                t.assertEqual(fitted, [files[0]])

        with t.subTest('an arrival that holds another arrival'):
            for path in ('e/f6/v.mkv', 'e/f6/f7.2007/v.mkv'):
                (t.root / 'lib' / path).parent.mkdir(parents=True)
                (t.root / 'lib' / path).write_bytes(b'x')

            ret = t.identify(
                str(t.root / 'lib/e/f6'), str(t.root / 'lib/e/f6/f7.2007')
            )

            t.assertEqual(ret.returncode, 1, ret.stdout)
            t.assertIn(
                'question: the match fits a path outside the arrival: rename '
                'the arrival folder\tfits=2\tpath=e/f6/f7.2007/\n',
                ret.stdout,
            )

    def test_identify_below_the_root(t) -> None:
        name = 'F3.2002.720p-GRP'
        rule = 'match = "^arrive/F3\\\\.2002\\\\.720p\\\\-GRP/"\n'
        lib = t.root / 'lib'
        for path, data in (
            (f'{name}/w.mkv', b'xx'),
            (f'gone/{name}/v.mkv', b'x'),
            (f'gone/{name}/gone.srt', b'x'),
            (f'sized/{name}/v.mkv', b'x'),
            (f'box/{name}/f1.2001/v.mkv', b'x'),
        ):
            (lib / path).parent.mkdir(parents=True, exist_ok=True)
            (lib / path).write_bytes(data)
        listing = t.root / 'lib.tsv'
        listing.write_text(listing_of(lib))
        imported = t.root / 'imported.json'
        rescanned = t.root / 'rescanned.json'
        outside = t.root / 'out' / name
        outside.mkdir(parents=True)
        (outside / 'v.mkv').write_bytes(b'x')
        run(
            'inspect', 'import', '--listing', str(listing),
            '--batch', str(imported),
        )  # fmt: skip
        run('inspect', 'scan', '--root', str(lib), '--batch', str(rescanned))
        (lib / 'gone' / name / 'gone.srt').unlink()
        (lib / 'sized' / name / 'v.mkv').write_bytes(b'xx')
        (lib / 'inlink').symlink_to('arrive')
        (lib / 'outlink').symlink_to(t.root / 'out')
        relative = t.root / 'relative.json'
        relative.write_text(
            imported.read_text().replace('"root": null', '"root": "lib"')
        )
        question = (
            'question: the arrival is not below the root: give a path below '
            f'it without ..\troot={lib}\n'
        )
        arrival = str(t.arrive / name)
        for label, arguments, code, expected in (
            ('takes --root of a save file without a root', [arrival, '--batch', str(imported), '--root', str(lib)], 0, rule),
            ('writes the rule of an arrival that the save file lists', [arrival, '--batch', str(rescanned)], 0, rule),
            ('stops without a root', [arrival, '--batch', str(imported)], 1, 'identify stopped: no root in the save file; give --root <folder>\n'),
            ('stops at 2 roots that differ', [arrival, '--root', str(t.root)], 1, 'identify stopped: --root is not the root of the save file; leave out --root\n'),
            ('asks to move an arrival outside the root', [str(outside)], 1, question),
            ('asks to move the root itself', [str(lib)], 1, question),
            ('asks to move an arrival with a .. part', [str(t.arrive / '..' / 'arrive' / name)], 1, question),
            ('stops at a relative root of the save file', [arrival, '--batch', str(relative)], 1, 'identify stopped: the root of the save file is not absolute; run inspect scan\n'),
            ('takes a relative --root', [arrival, '--batch', str(imported), '--root', os.path.relpath(lib)], 0, rule),
            ('asks at a listed path below a wrong --root', [arrival, '--batch', str(imported), '--root', str(t.arrive)], 1, f'question: the match fits a path outside the arrival: rename the arrival folder\tfits=1\tpath={name}/w.mkv\n'),
            ('asks at a listed file that the drive no longer holds', [str(lib / 'gone' / name), '--batch', str(rescanned)], 1, f'question: the match fits a path outside the arrival: rename the arrival folder\tfits=1\tpath=gone/{name}/gone.srt\n'),
            ('asks at a listed file of another size', [str(lib / 'sized' / name), '--batch', str(rescanned)], 1, f'question: the match fits a path outside the arrival: rename the arrival folder\tfits=1\tpath=sized/{name}/v.mkv\n'),
            # Known limit: the rule also fits a release inside the arrival.
            ('writes a rule over a release inside the arrival', [str(lib / 'box' / name), '--batch', str(rescanned)], 0, 'match = "^box/F3\\\\.2002\\\\.720p\\\\-GRP/"\n'),
            ('asks at a link above the arrival inside the root', [str(lib / 'inlink' / name)], 1, 'question: a folder above the arrival is a link: give the real path\tpath=inlink\n'),
            ('asks at a link above the arrival that leaves the root', [str(lib / 'outlink' / name)], 1, 'question: a folder above the arrival is a link: give the real path\tpath=outlink\n'),
        ):  # fmt: skip
            with t.subTest(label):
                ret = t.identify(*arguments)

                t.assertEqual(ret.returncode, code, ret.stdout)
                t.assertEqual(ret.stderr, '')
                t.assertIn(expected, ret.stdout)

    def test_identify_a_held_show(t) -> None:
        for path in (
            'shows-lib/shows/g/s01/g.s01e01.mkv',
            'shows-lib/arrive/G.2001.S02.1080p/g.2001.s02e01.mkv',
        ):
            (t.root / path).parent.mkdir(parents=True)
            (t.root / path).write_bytes(b'x')
        batch = t.root / 'shows.json'
        run(
            'inspect', 'scan', '--root', str(t.root / 'shows-lib'),
            '--batch', str(batch),
        )  # fmt: skip
        show = tmdb_show(t.fetched)
        store(
            t.cache,
            {
                **show,
                'id': 2001,
                'pages': ['https://www.themoviedb.org/tv/2001'],
                'facts': {**show['facts'], 'title': 'g', 'year': 2001},
            },
        )

        ret = t.identify(
            str(t.root / 'shows-lib/arrive/G.2001.S02.1080p'),
            '--type', 'series',
            '--batch', str(batch),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 0, ret.stderr)
        table = tomllib.loads(ret.stdout.split('\n\n', 1)[1])
        t.assertIn('new\tpath=shows/g\tfree=no', ret.stdout.splitlines())
        t.assertEqual(table['rule'][0]['show'], 'g')

    def test_identify_then_plan(t) -> None:
        inputs = write_drive(t.root)
        drive = t.root / 'drive'
        arrival = drive / 'in' / 'Show.X.2001.S01'
        arrival.mkdir(parents=True)
        (arrival / 'show.x.2001.s01e01.mkv').write_bytes(b'x')
        batch = t.root / 'drive.json'
        run('inspect', 'scan', '--root', str(drive), '--batch', str(batch))
        show = tmdb_show(t.fetched)
        facts = {**show['facts'], 'title': 'Show X', 'year': 2001}
        store(t.cache, {**show, 'facts': facts})
        tables = [
            f'--{name}={inputs[name]}'
            for name in ('streams', 'damage', 'crc32', 'texts', 'catalog')
        ]
        out = t.root / 'plan'

        identified = t.identify(
            str(arrival), '--type', 'series', '--batch', str(batch)
        )
        rule = identified.stdout.split('\n\n', 1)[1]
        inputs['catalog'].write_text(rule)
        ret = run(
            'plan', '--batch', str(batch), *tables,
            '--verified-on', '2001-02-03', '--out', str(out),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
        t.assertIn(
            '\tshows/show.x/show.x.s01e01.x.one.mkv\t',
            (out / 'plan.tsv').read_text(),
        )

    def test_identify_an_episode_without_a_title(t) -> None:
        root = t.root / 'shows-lib'
        arrival = 'in/Show.X.2001.S01'
        (root / arrival).mkdir(parents=True)
        for name in ('show.x.2001.s01e01.mkv', 'show.x.2001.s01e99.mkv'):
            (root / arrival / name).write_bytes(b'x')
        batch = t.root / 'shows.json'
        run('inspect', 'scan', '--root', str(root), '--batch', str(batch))
        show = tmdb_show(t.fetched)
        facts = {**show['facts'], 'title': 'Show X', 'year': 2001}
        store(t.cache, {**show, 'facts': facts})

        ret = t.identify(
            str(root / arrival), '--type', 'series', '--batch', str(batch)
        )

        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
        rules = tomllib.loads(ret.stdout.split('\n\n', 1)[1])['rule']
        t.assertEqual(
            [rule.get('title') for rule in rules], ['x one', None, None]
        )
        t.assertIn(
            'and the key label for a 3D video\tvideos=1\t'
            f'path={arrival}/show.x.2001.s01e99.mkv\n',
            ret.stdout,
        )


class AddCommandTests(TestCase):
    """CLI tests for the video-library add command."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)
        t.drive = t.base / 'drive'
        t.cache = t.base / 'cache'
        t.arrival = t.drive / 'incoming' / 'F.2002.1080p-GRP'
        t.arrival.mkdir(parents=True)
        (t.arrival / 'F.2002.1080p-GRP.mkv').write_bytes(b'f-video')
        (t.drive / 'movies' / 'g.1999').mkdir(parents=True)
        (t.drive / 'movies' / 'g.1999' / 'g.1999.mkv').write_bytes(b'g')
        t.batch = t.base / 'lib.json'
        scanned = run(
            'inspect', 'scan', '--root', str(t.drive), '--batch', str(t.batch)
        )
        t.assertEqual(scanned.returncode, 0, scanned.stdout + scanned.stderr)
        answer = t.base / 'f.json'
        answer.write_text(json.dumps(tmdb_film(recent())))
        taken = run(
            'lookup', 'take', '--answer', str(answer), '--cache', str(t.cache)
        )
        t.assertEqual(taken.returncode, 0, taken.stdout + taken.stderr)
        t.before = tree_bytes(t.drive)

    def test_add_plan(t) -> None:
        with t.subTest('writes the plan of a new film'):
            out = t.base / 'plan'

            ret = run(
                'add', '--plan', str(t.arrival), '--batch', str(t.batch),
                '--out', str(out), '--cache', str(t.cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
            t.assertIn(f'plan written to {out}\n', ret.stdout)
            t.assertEqual(
                sorted(path.name for path in out.iterdir()),
                [
                    'DISAGREEMENTS.txt',
                    'PLAN.txt',
                    'RULINGS.txt',
                    'catalog.toml',
                    'listing.tsv',
                    'plan.tsv',
                    'preview',
                ],
            )
            t.assertIn(
                'f\t7\tincoming/F.2002.1080p-GRP/F.2002.1080p-GRP.mkv\n',
                (out / 'listing.tsv').read_text(),
            )
            t.assertIn('movies/f.2002/', (out / 'plan.tsv').read_text())
            t.assertEqual(tree_bytes(t.drive), t.before)

        with t.subTest('writes no plan for an arrival with a question'):
            out = t.base / 'asked'
            other = t.drive / 'incoming' / 'H.2003-GRP'
            other.mkdir()
            (other / 'H.2003-GRP.mkv').write_bytes(b'h')

            ret = run(
                'add', '--dryrun', str(t.arrival), str(other), '--batch',
                str(t.batch), '--out', str(out), '--cache', str(t.cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 1, ret.stdout + ret.stderr)
            t.assertTrue(
                ret.stdout.endswith(
                    'add stopped: 1 arrival with a question; no plan written\n'
                ),
                ret.stdout,
            )
            t.assertFalse(out.exists())

        with t.subTest('refuses an --out that exists'):
            out = t.base / 'taken'
            out.mkdir()

            ret = run(
                'add', '--plan', str(t.arrival), '--batch', str(t.batch),
                '--out', str(out), '--cache', str(t.cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 1, ret.stdout + ret.stderr)
            t.assertTrue(
                ret.stdout.endswith(
                    f'plan stopped: --out exists: {out}; give a new folder\n'
                ),
                ret.stdout,
            )
            t.assertEqual(list(out.iterdir()), [])

        with t.subTest('asks about a series'):
            out = t.base / 'series'
            show = tmdb_show(recent())
            facts = {**show['facts'], 'title': 'k', 'year': 2004}
            store(t.cache, {**show, 'facts': facts})
            series = t.drive / 'incoming' / 'K.2004.S01.1080p'
            series.mkdir()
            (series / 'K.2004.S01E01.mkv').write_bytes(b'k')

            ret = run(
                'add', '--plan', str(series), '--type', 'series', '--batch',
                str(t.batch), '--out', str(out), '--cache', str(t.cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 1, ret.stdout + ret.stderr)
            t.assertIn(
                'question: add plans films only: file a series with plan\t'
                'place=incoming/K.2004.S01.1080p\n',
                ret.stdout,
            )
            t.assertFalse(out.exists())

    def test_add_plan_rest(t) -> None:
        out = t.base / 'plan'
        place = t.arrival.relative_to(t.drive).as_posix()
        (t.arrival / 'sub').mkdir()
        for name in ('.dot', 'cover.jpg', 'sub/x.txt', 'x.txt'):
            (t.arrival / name).write_text('x')
        (t.arrival / 'empty.txt').write_text('')

        ret = run(
            'add', '--plan', str(t.arrival), '--batch', str(t.batch),
            '--out', str(out), '--cache', str(t.cache),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
        t.assertEqual(
            sorted(
                row
                for row in (out / 'plan.tsv').read_text().splitlines()
                    if row.startswith('remove\t')
            ),
            [
                f'remove\t{place}/.dot\t_removed/{place}/.dot\t',
                f'remove\t{place}/cover.jpg\t_removed/{place}/cover.jpg\t',
                f'remove\t{place}/empty.txt\t_removed/{place}/empty.txt\t',
                f'remove\t{place}/sub/x.txt\t_removed/{place}/sub/x.txt\t',
                f'remove\t{place}/x.txt\t_removed/{place}/x.txt\t',
            ],
        )  # fmt: skip

        # check reads the plan that add writes, so the add asserts first.
        checked = run(
            'check', '--listing', str(out / 'listing.tsv'), '--plan',
            str(out / 'plan.tsv'), '--catalog', str(out / 'catalog.toml'),
        )  # fmt: skip

        t.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)

    def test_add_plan_replace(t) -> None:
        out = t.base / 'plan'
        place = t.arrival.relative_to(t.drive).as_posix()
        old = t.drive / 'movies' / 'f.2002'
        old.mkdir()
        ident = tmdb_film(recent())['id']
        files = {
            'f.2002.mkv': b'old-video',
            'f.2002.en.srt': b'1\n',
            'f.2002-poster.jpg': b'p',
            'INFO.yaml': f'tmdb: {ident}\nfiles:\n  f.2002.mkv:\n    group: x\n',
        }
        for name, data in files.items():
            if isinstance(data, str):
                data = data.encode()
            (old / name).write_bytes(data)
        batch = t.base / 'replace.json'
        scanned = run(
            'inspect', 'scan', '--root', str(t.drive), '--batch', str(batch)
        )
        t.assertEqual(scanned.returncode, 0, scanned.stdout + scanned.stderr)

        ret = run(
            'add', '--plan', str(t.arrival), '--replace', '--batch',
            str(batch), '--out', str(out), '--cache', str(t.cache),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
        t.assertEqual(
            sorted(
                row
                for row in (out / 'plan.tsv').read_text().splitlines()
                    if row.startswith(('create\t', 'move\t', 'remove\t'))
            ),
            [
                'create\t\tmovies/f.2002/INFO.yaml\t',
                f'move\t{place}/F.2002.1080p-GRP.mkv\tmovies/f.2002/f.2002.mkv\t',
                'remove\tmovies/f.2002/INFO.yaml\t_removed/movies/f.2002/INFO.yaml\t',
                'remove\tmovies/f.2002/f.2002-poster.jpg\t_removed/movies/f.2002/f.2002-poster.jpg\t',
                'remove\tmovies/f.2002/f.2002.en.srt\t_removed/movies/f.2002/f.2002.en.srt\t',
                'remove\tmovies/f.2002/f.2002.mkv\t_removed/movies/f.2002/f.2002.mkv\t',
            ],
        )  # fmt: skip

        # check reads the plan that add writes, so the add asserts first.
        checked = run(
            'check', '--listing', str(out / 'listing.tsv'), '--plan',
            str(out / 'plan.tsv'), '--catalog', str(out / 'catalog.toml'),
        )  # fmt: skip

        t.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)

    def test_add_plan_replace_other_type(t) -> None:
        out = t.base / 'plan'
        place = t.arrival.relative_to(t.drive).as_posix()
        old = t.drive / 'movies' / 'f.2002'
        old.mkdir()
        (old / 'f.2002.avi').write_bytes(b'old-video')
        (old / 'INFO.yaml').write_text(
            f'tmdb: {tmdb_film(recent())["id"]}\nfiles:\n  f.2002.avi:\n'
            '    group: x\n'
        )
        batch = t.base / 'replace.json'
        scanned = run(
            'inspect', 'scan', '--root', str(t.drive), '--batch', str(batch)
        )
        t.assertEqual(scanned.returncode, 0, scanned.stdout + scanned.stderr)

        ret = run(
            'add', '--plan', str(t.arrival), '--replace', '--batch',
            str(batch), '--out', str(out), '--cache', str(t.cache),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
        t.assertEqual(
            sorted(
                row
                for row in (out / 'plan.tsv').read_text().splitlines()
                    if row.startswith(('create\t', 'move\t', 'remove\t'))
            ),
            [
                'create\t\tmovies/f.2002/INFO.yaml\t',
                f'move\t{place}/F.2002.1080p-GRP.mkv\tmovies/f.2002/f.2002.mkv\t',
                'remove\tmovies/f.2002/INFO.yaml\t_removed/movies/f.2002/INFO.yaml\t',
                'remove\tmovies/f.2002/f.2002.avi\t_removed/movies/f.2002/f.2002.avi\t',
            ],
        )  # fmt: skip

    def test_add_plan_replace_two_videos(t) -> None:
        out = t.base / 'plan'
        old = t.drive / 'movies' / 'f.2002'
        old.mkdir()
        (old / 'f.2002.mkv').write_bytes(b'old-video')
        (old / 'f.2002.x.mkv').write_bytes(b'x-video')
        batch = t.base / 'replace.json'
        scanned = run(
            'inspect', 'scan', '--root', str(t.drive), '--batch', str(batch)
        )
        t.assertEqual(scanned.returncode, 0, scanned.stdout + scanned.stderr)

        ret = run(
            'add', '--plan', str(t.arrival), '--replace', '--batch',
            str(batch), '--out', str(out), '--cache', str(t.cache),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stdout + ret.stderr)
        t.assertEqual(
            ret.stdout.splitlines()[-2:],
            [
                'question: the film folder holds 2 videos: --label <word>\tpath=movies/f.2002',
                'add stopped: 1 arrival with a question; no plan written',
            ],
        )  # fmt: skip
        t.assertFalse((out / 'plan.tsv').exists())

    def test_add_plan_replace_nested_film(t) -> None:
        out = t.base / 'plan'
        old = t.drive / 'movies' / 'f.2002'
        (old / 'x.2001').mkdir(parents=True)
        (old / 'f.2002.mkv').write_bytes(b'old-video')
        (old / 'x.2001' / 'x.2001.mkv').write_bytes(b'x-video')
        (old / 'x.2001' / 'x.2001.nfo').write_bytes(b'n')
        batch = t.base / 'replace.json'
        scanned = run(
            'inspect', 'scan', '--root', str(t.drive), '--batch', str(batch)
        )
        t.assertEqual(scanned.returncode, 0, scanned.stdout + scanned.stderr)

        ret = run(
            'add', '--plan', str(t.arrival), '--replace', '--batch',
            str(batch), '--out', str(out), '--cache', str(t.cache),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stdout + ret.stderr)
        t.assertEqual(
            ret.stdout.splitlines()[-3:],
            [
                'question: the film folder holds 2 videos: --label <word>\tpath=movies/f.2002',
                'question: the film folder holds another folder: --label <word>\tpath=movies/f.2002/x.2001',
                'add stopped: 1 arrival with a question; no plan written',
            ],
        )  # fmt: skip
        t.assertFalse((out / 'plan.tsv').exists())

    def test_add_plan_replace_in_a_collection(t) -> None:
        out = t.base / 'plan'
        place = t.arrival.relative_to(t.drive).as_posix()
        collection = t.drive / 'movies' / 'c'
        (collection / 'f.2002').mkdir(parents=True)
        (collection / 'x.2001').mkdir()
        (collection / 'c-poster.jpg').write_bytes(b'p')
        (collection / 'f.2002' / 'f.2002.mkv').write_bytes(b'old-video')
        (collection / 'x.2001' / 'x.2001.mkv').write_bytes(b'x-video')
        batch = t.base / 'replace.json'
        scanned = run(
            'inspect', 'scan', '--root', str(t.drive), '--batch', str(batch)
        )
        t.assertEqual(scanned.returncode, 0, scanned.stdout + scanned.stderr)

        ret = run(
            'add', '--plan', str(t.arrival), '--replace',
            '--custom-collection', 'c', '--batch', str(batch), '--out',
            str(out), '--cache', str(t.cache),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
        rows = sorted(
            row
            for row in (out / 'plan.tsv').read_text().splitlines()
                if row.startswith(('create\t', 'keep\t', 'move\t', 'remove\t'))
        )  # fmt: skip
        t.assertEqual(
            rows,
            [
                'create\t\tmovies/c/f.2002/INFO.yaml\t',
                'keep\tmovies/c/c-poster.jpg\tmovies/c/c-poster.jpg\t',
                'keep\tmovies/c/x.2001/x.2001.mkv\tmovies/c/x.2001/x.2001.mkv\t',
                f'move\t{place}/F.2002.1080p-GRP.mkv\tmovies/c/f.2002/f.2002.mkv\t',
                'remove\tmovies/c/f.2002/f.2002.mkv\t_removed/movies/c/f.2002/f.2002.mkv\t',
            ],
        )  # fmt: skip

    def test_add_plan_replace_folder_in_extras(t) -> None:
        out = t.base / 'plan'
        old = t.drive / 'movies' / 'f.2002'
        (old / 'extras' / 'x.2001').mkdir(parents=True)
        (old / 'f.2002.mkv').write_bytes(b'old-video')
        (old / 'extras' / 'x.2001' / 'x.2001.mkv').write_bytes(b'x-video')
        batch = t.base / 'replace.json'
        scanned = run(
            'inspect', 'scan', '--root', str(t.drive), '--batch', str(batch)
        )
        t.assertEqual(scanned.returncode, 0, scanned.stdout + scanned.stderr)

        ret = run(
            'add', '--plan', str(t.arrival), '--replace', '--batch',
            str(batch), '--out', str(out), '--cache', str(t.cache),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stdout + ret.stderr)
        t.assertEqual(
            ret.stdout.splitlines()[-2:],
            [
                'question: the film folder holds another folder: --label <word>\tpath=movies/f.2002/extras/x.2001',
                'add stopped: 1 arrival with a question; no plan written',
            ],
        )  # fmt: skip
        t.assertFalse((out / 'plan.tsv').exists())

    def test_add_plan_replace_unknown_type(t) -> None:
        out = t.base / 'plan'
        old = t.drive / 'movies' / 'f.2002'
        old.mkdir()
        (old / 'f.2002.mkv').write_bytes(b'old-video')
        (old / 'x.2001.iso').write_bytes(b'x-video')
        batch = t.base / 'replace.json'
        scanned = run(
            'inspect', 'scan', '--root', str(t.drive), '--batch', str(batch)
        )
        t.assertEqual(scanned.returncode, 0, scanned.stdout + scanned.stderr)

        ret = run(
            'add', '--plan', str(t.arrival), '--replace', '--batch',
            str(batch), '--out', str(out), '--cache', str(t.cache),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stdout + ret.stderr)
        t.assertEqual(
            ret.stdout.splitlines()[-2:],
            [
                'question: the film folder holds a file of an unknown type: --label <word>\tpath=movies/f.2002/x.2001.iso',
                'add stopped: 1 arrival with a question; no plan written',
            ],
        )  # fmt: skip
        t.assertFalse((out / 'plan.tsv').exists())

    def test_add_plan_out_in_the_root(t) -> None:
        out = t.drive / 'plan'

        ret = run(
            'add', '--plan', str(t.arrival), '--batch', str(t.batch),
            '--out', str(out), '--cache', str(t.cache),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stdout + ret.stderr)
        t.assertTrue(
            ret.stdout.endswith(
                f'plan stopped: --out lies in the root or holds it: {out}; '
                'give a plan folder outside the root\n'
            ),
            ret.stdout,
        )
        t.assertFalse(out.exists())
        t.assertEqual(tree_bytes(t.drive), t.before)

    def test_add_plan_out_below_a_link_into_the_root(t) -> None:
        for name, target in (
            ('link', t.drive),
            ('inner', t.drive / 'movies'),
        ):
            with t.subTest(target=target.name):
                (t.base / name).symlink_to(target)

                ret = run(
                    'add', '--plan', str(t.arrival), '--batch', str(t.batch),
                    '--out', f'{t.base}/{name}/plan', '--cache', str(t.cache),
                )  # fmt: skip

                t.assertEqual(ret.returncode, 1, ret.stdout + ret.stderr)
                t.assertIn('plan stopped: --out lies in the root', ret.stdout)
                t.assertEqual(tree_bytes(t.drive), t.before)

    def test_add_plan_partial_plan_folder(t) -> None:
        # The plan folder fits the path limit of 4095 bytes; its first
        # file passes it, so the write fails after it makes the folder.
        deep = t.base
        while len(str(deep)) < 4086 - 201:
            deep = deep / ('d' * 200)
        deep = deep / ('d' * (4086 - len(str(deep)) - 1))
        deep.mkdir(parents=True)
        out = deep / 'plan'

        ret = run(
            'add', '--plan', str(t.arrival), '--batch', str(t.batch),
            '--out', str(out), '--cache', str(t.cache),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 1, ret.stdout + ret.stderr)
        t.assertIn('\nplan stopped: ', ret.stdout)
        t.assertTrue(deep.is_dir())
        t.assertFalse(out.exists())
        t.assertEqual(tree_bytes(t.drive), t.before)

    def test_add_plan_streams(t) -> None:
        streams = t.base / 'streams.tsv'
        header = (
            'path\tcontainer\tvideo_format\twidth\theight\tbit_depth\t'
            'hdr_format\taudio\n'
        )
        facts = '\tMatroska\tAVC\t1920\t1080\t8\t\tEnglish:AC-3:6:\n'
        video = 'incoming/F.2002.1080p-GRP/F.2002.1080p-GRP.mkv'
        note = (
            'note: no --streams file: the plan holds no stream facts; make '
            'the table with inspect streams --path <listed arrival>, and '
            '--root <folder> for an import, then run add again with '
            '--streams <file> and a new --out\n'
        )
        info = 'preview/movies/f.2002/INFO.yaml'
        with t.subTest('writes the stream facts of an arrival file'):
            out = t.base / 'plan'
            streams.write_text(f'{header}{video}{facts}')
            streams.chmod(0o600)

            ret = run(
                'add', '--plan', str(t.arrival), '--batch', str(t.batch),
                '--out', str(out), '--cache', str(t.cache),
                '--streams', str(streams),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
            t.assertNotIn('no --streams file', ret.stdout)
            t.assertIn('video: AVC', (out / info).read_text())

        with t.subTest('notes a plan without stream facts'):
            out = t.base / 'bare'

            ret = run(
                'add', '--plan', str(t.arrival), '--batch', str(t.batch),
                '--out', str(out), '--cache', str(t.cache),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
            t.assertIn(f'\n{note}', ret.stdout)
            t.assertNotIn('video: AVC', (out / info).read_text())

        with t.subTest('stops on a row of a file outside the arrivals'):
            out = t.base / 'outside'
            streams.write_text(f'{header}movies/g.1999/g.1999.mkv{facts}')

            ret = run(
                'add', '--plan', str(t.arrival), '--batch', str(t.batch),
                '--out', str(out), '--cache', str(t.cache),
                '--streams', str(streams),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 1, ret.stdout + ret.stderr)
            t.assertTrue(
                ret.stdout.endswith(
                    'plan stopped: the streams file names a path that is not '
                    'a file of an arrival: movies/g.1999/g.1999.mkv\n'
                ),
                ret.stdout,
            )
            t.assertFalse(out.exists())

        with t.subTest('stops at a file that the group can write'):
            out = t.base / 'shared'
            streams.write_text(f'{header}{video}{facts}')
            streams.chmod(0o620)

            ret = run(
                'add', '--plan', str(t.arrival), '--batch', str(t.batch),
                '--out', str(out), '--cache', str(t.cache),
                '--streams', str(streams),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 1, ret.stdout + ret.stderr)
            t.assertRegex(
                ret.stdout,
                '\nplan stopped: the owner or the mode of the streams file '
                'lets .* chmod go-w, else .* inspect streams; the file is: '
                f'{streams}\n$',
            )
            t.assertFalse(out.exists())


TIDY_ENTRIES = [
    ('d', 'shows/x'),
    ('f', 'shows/x/x.s01e01.mkv'),
    ('d', 'shows/xy'),
    ('f', 'shows/xy/xy.s01e01.mkv'),
    ('d', '_removed/shows/x'),
    ('f', '_removed/shows/x/x.s01e01.srt'),
    ('f', 'movies/f1.2001/f1.2001.mkv'),
]


# The rule of the old INFO.yaml that a stop of `plan` on `kept_entries`
# prints.
WAY_OUT = re.compile(
    r'; give "shows/x/INFO\.yaml" the rule below, above each rule that fits '
    r'it\n(\[\[rule\]\]\nmatch = .+\naction = .+\nkept_entries = .+\n)\Z'
)


def check_of(out: Path, plan: Path) -> subprocess.CompletedProcess[str]:
    """Return the run of `check` on the plan folder `plan` of the tidy in
    the folder `out`."""
    return run(
        'check', '--listing', str(out / 'listing.tsv'),
        '--plan', str(plan / 'plan.tsv'),
        '--catalog', str(out / 'catalog.toml'),
    )  # fmt: skip


def check_table(
    t: TestCase, listing: str, table: str
) -> subprocess.CompletedProcess[str]:
    """Run `check` on a hand table for the text of a listing."""
    t.inputs['listing'].write_text(listing)
    plan = t.root / 'plan.tsv'
    plan.write_text(table)
    return run(
        'check', '--listing', str(t.inputs['listing']), '--plan', str(plan)
    )


class TidyCommandTests(TestCase):
    """CLI tests for the video-library tidy command."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)
        t.batch = t.base / 'lib.json'
        saved = json.loads(save_file_text(TIDY_ENTRIES))
        saved['root'] = str(t.base / 'drive')
        t.batch.write_text(json.dumps(saved))
        t.cache = t.base / 'cache'

    def test_tidy(t) -> None:
        old = t.base / 'old'
        old.mkdir()
        drive = t.base / 'drive'
        for label, folder, out, line in (
            (
                'stops when --out exists',
                'shows/x',
                old,
                f'--out exists: {old}; give a new folder',
            ),
            (
                'stops when --out lies inside the library root',
                'shows/x',
                drive / 'tidy',
                (
                    f'--out lies inside the library root {drive}; give a '
                    'folder outside it'
                ),
            ),
            (
                'stops on a folder that the save file lacks',
                'shows/y',
                t.base / 'y',
                'the save file holds no file below shows/y',
            ),
            (
                'stops on the film side as a whole',
                'movies',
                t.base / 'f1',
                (
                    'tidy takes a film folder movies/<name>; a later '
                    'version plans movies'
                ),
            ),
        ):
            with t.subTest(label):
                ret = run(
                    'tidy', folder, '--batch', str(t.batch),
                    '--cache', str(t.cache), '--out', str(out),
                )  # fmt: skip

                t.assertEqual(
                    (ret.returncode, ret.stdout),
                    (1, f'tidy stopped: {line}\n'),
                )

        with t.subTest('writes the listing of the folder and of its twin'):
            out = t.base / 'tidy'

            ret = run(
                'tidy', 'shows/x', '--batch', str(t.batch),
                '--cache', str(t.cache), '--out', str(out),
            )  # fmt: skip

            t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
            t.assertEqual(
                (out / 'listing.tsv').read_text(),
                'd\t10\t_removed/shows/x\n'
                'f\t10\t_removed/shows/x/x.s01e01.srt\n'
                'd\t10\tshows/x\n'
                'f\t10\tshows/x/x.s01e01.mkv\n',
            )

    def test_symbol_note(t) -> None:
        folder = 'movies/film.x.2001'
        saved = json.loads(
            save_file_text(
                [('d', 'movies'), ('d', folder), ('f', f'{folder}/a.mkv')]
            )
        )
        saved['root'] = str(t.base / 'drive')
        t.batch.write_text(json.dumps(saved))
        store(
            t.cache,
            {
                **tmdb_film(recent()),
                'id': 1001,
                'pages': ['https://www.themoviedb.org/movie/1001'],
                'facts': {'title': 'Film$X', 'year': 2001, 'runtime': 90},
            },
        )

        ret = run(
            'tidy', folder, '--batch', str(t.batch),
            '--cache', str(t.cache), '--out', str(t.base / 'tidy'),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
        t.assertIn(
            "note: the title 'Film$X' loses $ in its name: to set the words "
            'by hand, change the key movie of the rule of the film folder in '
            'catalog.toml',
            ret.stdout.splitlines(),
        )

    def test_whole_title_note(t) -> None:
        video = 'shows/x/x.s01e01e02.mkv'
        saved = json.loads(
            save_file_text([('d', 'shows'), ('d', 'shows/x'), ('f', video)])
        )
        saved['root'] = str(t.base / 'drive')
        t.batch.write_text(json.dumps(saved))
        show = tmdb_show(recent())
        first, second = show['facts']['seasons'][1]['episodes']
        first['title'], second['title'] = 'A (1)', 'A (2)'
        store(t.cache, show)

        ret = run(
            'tidy', 'shows/x', '--batch', str(t.batch),
            '--cache', str(t.cache), '--out', str(t.base / 'tidy'),
        )  # fmt: skip

        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
        t.assertIn(
            f"note: the video '{video}' of 2 episodes takes the title 'A', "
            'without its part markers',
            ret.stdout.splitlines(),
        )

    def test_way_out_of_a_kept_video(t) -> None:
        videos = ['x.s01e01.mkv', 'more/x.a.avi', 'more/x.b.avi']
        episodes = ['x.s00e01.mkv', 'X.S01E01.X.One.mkv', 'X.S01E02.X.Two.mkv']
        for number, (label, names, keys, line) in enumerate(
            (
                ('keys of file names', videos, ['x.a.avi', 'x.b.avi'], ''),
                ('the key of an episode code', episodes[:2], ['s01e01'], ''),
                ('the key of a folder', videos, ['more'], ''),
                (
                    'a range key over kept videos',
                    episodes,
                    ['s01e01-s01e02'],
                    '',
                ),
                (
                    'a rule that keeps 1 of the entries',
                    videos,
                    ['x.a.avi', 'x.b.avi'],
                    'kept_entries = ["x.a.avi"]\n',
                ),
                (
                    'a rule with a key that the old file lacks',
                    videos,
                    ['x.a.avi', 'x.b.avi'],
                    'kept_entries = ["more/x.a.avi"]\n',
                ),
            )
        ):
            with t.subTest(label):
                kept = ''.join(f'  {key}:\n    group: A\n' for key in keys)
                out, words = t.tidied(
                    f'{number}',
                    [
                        *(('d', f) for f in ('shows', 'shows/x')),
                        ('d', 'shows/x/more'),
                        ('f', 'shows/x/INFO.yaml'),
                        *(('f', f'shows/x/{name}') for name in names),
                    ],
                    f'files:\n{kept}',
                )
                catalog = out / 'catalog.toml'
                # The option `keep` of the ruling of each video without a
                # code.
                text = re.sub(
                    r'(more/.*\naction = )"remove"',
                    r'\1"keep"',
                    catalog.read_text(),
                )
                rule = '/INFO\\\\.yaml\\\\Z"\naction = "remove"\n'
                t.assertEqual(text.count(rule), 1)
                keeping = text.replace(rule, f'{rule}{line}')

                # Two cycles, because the first stop gives the rule that the
                # second run reads.
                catalog.write_text(keeping)
                stopped = run(*words[1:])

                t.assertEqual(stopped.returncode, 1, stopped.stdout)
                t.assertRegex(stopped.stdout, WAY_OUT)

                told = WAY_OUT.search(stopped.stdout)[1]
                catalog.write_text(f'{told}{keeping}')
                planned = run(*words[1:])
                checked = check_of(out, out / 'plan')

                t.assertEqual(planned.returncode, 0, planned.stdout)
                t.assertEqual(checked.returncode, 0, checked.stdout)
                t.assertIn(
                    kept,
                    (out / 'plan/preview/shows/x/INFO.yaml').read_text(),
                )

    def test_way_out_of_a_range_key(t) -> None:
        kept = 'shows/x/X.S01E01.X.One.mkv'
        entries = [
            *(('d', path) for path in ('shows', 'shows/x')),
            ('f', 'shows/x/INFO.yaml'),
            ('f', kept),
            ('f', 'shows/x/x.s01e02.mkv'),
        ]
        out, words = t.tidied(
            'range', entries, 'files:\n  s01e01-s01e02:\n    group: A\n'
        )
        catalog = out / 'catalog.toml'
        plan = out / 'plan'

        # Two cycles, because the stop says what ends it.
        stopped = run(*words[1:])

        t.assertEqual(stopped.returncode, 1, stopped.stdout)
        t.assertEqual(
            stopped.stdout,
            f'plan stopped: kept videos without kept entries: {kept}; '
            'kept_entries leaves out an entry of each; in the rule of '
            '"shows/x/INFO.yaml", leave out "s01e01-s01e02", which also '
            'covers a video that the plan places, and give each kept video '
            'of such a key a rule that places it at its own path or under '
            'another name\n',
        )

        text = catalog.read_text()
        keeping = r'X\\.One\\.mkv\\Z"' + '\naction = "keep"\n'
        t.assertEqual(text.count(keeping), 1)
        placing = 'show = "x"\nregular_seasons = 1\ntitle = "x first"\n'
        catalog.write_text(
            text.replace(
                keeping, keeping.replace('action = "keep"\n', placing)
            )
        )
        planned = run(*words[1:])
        checked = check_of(out, plan)

        t.assertEqual(planned.returncode, 0, planned.stdout)
        t.assertEqual(checked.returncode, 0, checked.stdout)
        t.assertEqual(
            (plan / 'preview/shows/x/INFO.yaml').read_text().count('group: A'),
            1,
        )

    def tidied(
        t, name: str, entries: list[tuple[str, str]], info: str
    ) -> tuple[Path, list[str]]:
        """Run `tidy` on the folder `shows/x` of the saved entries `entries`
        with the text `info` of its INFO.yaml, in the folder `name`. Return
        the folder of the tidy and the words of the `plan` command that it
        prints."""
        saved = json.loads(save_file_text(entries))
        saved['root'] = str(t.base / 'drive')
        t.batch.write_text(json.dumps(saved))
        store(t.cache, tmdb_show(recent()))
        texts = t.base / name / 'texts'
        (texts / 'shows/x').mkdir(parents=True)
        (texts / 'shows/x/INFO.yaml').write_text(info)
        list_copies(t.batch, texts)
        out = t.base / name / 'tidy'
        ret = run(
            'tidy', 'shows/x', '--batch', str(t.batch),
            '--cache', str(t.cache), '--out', str(out),
        )  # fmt: skip
        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
        command = ret.stdout.splitlines()[-1]
        return out, shlex.split(command.replace('<texts>', str(texts)))

    def test_apply_of_settled_copies(t) -> None:
        pair = [f'shows/x/x.s01e01.x.one.copy{n}.mkv' for n in (1, 2)]
        drive = t.base / 'drive'
        (drive / 'shows/x').mkdir(parents=True)
        for path in pair:
            (drive / path).write_bytes(b'0123456789')
        entries = [('d', 'shows'), ('d', 'shows/x'), *(('f', p) for p in pair)]
        out, command = t.tidied('copies', entries, '')
        planned = run(*command[1:])
        plan = out / 'plan/plan.tsv'

        ret = run(
            'apply', '--listing', str(out / 'listing.tsv'),
            '--plan', str(plan), '--root', str(drive),
            '--journal', str(t.base / 'journal.tsv'),
        )  # fmt: skip

        t.assertEqual(planned.returncode, 0, planned.stdout)
        t.assertEqual(ret.returncode, 0, ret.stdout)
        t.assertTrue(
            ret.stdout.endswith('dry run: 1 step, nothing changed\n'),
            ret.stdout,
        )

    def test_question(t) -> None:
        out = t.base / 'tidy'

        ret = run(
            'tidy', 'shows/x', '--batch', str(t.batch),
            '--cache', str(t.cache), '--out', str(out),
        )  # fmt: skip

        t.assertEqual(
            (ret.returncode, ret.stdout),
            (
                0,
                (
                    'question: the cache holds no single show for the folder: '
                    "look up the show 'x' and hand over the answer with "
                    "'lookup take', or pin 1 show with 'lookup pin --kind tv "
                    "--name x --id <id>'\tpath=shows/x\n"
                ),
            ),
        )
        t.assertFalse((out / 'catalog.toml').exists())

    def test_question_of_a_year(t) -> None:
        folder = 'shows/!!.2001'
        entries = [('d', folder), ('f', f'{folder}/a.s01e01.mkv')]
        saved = json.loads(save_file_text(entries))
        saved['root'] = str(t.base / 'drive')
        t.batch.write_text(json.dumps(saved))
        show = tmdb_show(recent())
        show['facts'] |= {'title': '2001', 'year': 2001}
        starts = 'question: the cache holds no single show for the folder: '
        pin = "pin 1 show with 'lookup pin --kind tv --name 2001 --id <id>'"
        path = f'\tpath={folder}\n'
        lookup = (
            "look up the show '2001' and hand over the answer with 'lookup "
            "take', or "
        )
        other_pin = (
            "pin 1 show with 'lookup pin --kind tv --name 2001 --replace "
            "--id <id>'"
        )
        for label, cached, line in (
            ('without the show', False, f'{starts}{pin}{path}'),
            ('with the show', True, f'{starts}{pin}{path}'),
        ):
            with t.subTest(f'names the pin alone {label} in the cache'):
                cache = t.base / label
                if cached:
                    store(cache, show)

                # 3 cycles, because each step of a line changes the cache.
                asked = t.tidied_folder(folder, cache, 'asked')

                t.assertEqual((asked.returncode, asked.stdout), (0, line))

                command = asked.stdout.split("'")[1]
                pinned = run(
                    *shlex.split(command.replace('<id>', str(show['id']))),
                    '--cache', str(cache),
                )  # fmt: skip
                if not cached:
                    lacking = t.tidied_folder(folder, cache, 'lacking')
                    t.assertEqual(
                        lacking.stdout, f'{starts}{lookup}{other_pin}{path}'
                    )
                    store(cache, show)
                ret = t.tidied_folder(folder, cache, 'again')

                t.assertEqual(pinned.returncode, 0, pinned.stdout)
                t.assertEqual(ret.returncode, 0, ret.stdout)
                t.assertNotIn('question:', ret.stdout)
                t.assertTrue(
                    (t.base / f'{label} again' / 'catalog.toml').exists()
                )

    def tidied_folder(
        t, folder: str, cache: Path, name: str
    ) -> subprocess.CompletedProcess[str]:
        """Run `tidy` on `folder` with `cache`, into the folder of both
        names."""
        return run(
            'tidy', folder, '--batch', str(t.batch), '--cache', str(cache),
            '--out', str(t.base / f'{cache.name} {name}'),
        )  # fmt: skip

    def test_records(t) -> None:
        out = t.base / 'tidy'
        store(t.cache, tmdb_show(recent()))
        # The tool reads its date between the 2 reads of this test.
        before = date.today().isoformat()

        ret = run(
            'tidy', 'shows/x', '--batch', str(t.batch),
            '--cache', str(t.cache), '--out', str(out),
        )  # fmt: skip
        after = date.today().isoformat()

        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
        t.assertIn(
            ret.stdout,
            [
                'file\tpath=_removed/shows/x/x.s01e01.srt\trule=removed\n'
                'file\tpath=shows/x/x.s01e01.mkv\trule=title\trenamed=yes\n'
                'files: 2\nrulings: 0\ncase-only names: 0\nrenamed: 1\n'
                'note: no-streams.tsv, no-damage.tsv and no-crc32.tsv hold '
                'no row: a video without an entry in the old INFO.yaml gets '
                'no stream keys, no damage mark and no CRC32 value\n'
                f'video-library plan --listing={out}/listing.tsv '
                f'--streams={out}/no-streams.tsv --damage={out}/no-damage.tsv '
                f'--crc32={out}/no-crc32.tsv --catalog={out}/catalog.toml '
                f"'--texts=<texts>' --verified-on={day} --out={out}/plan\n"
                for day in (before, after)
            ],
        )

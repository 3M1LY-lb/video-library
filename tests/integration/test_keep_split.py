"""Integration tests for the stop of `plan` at a `keep` rule of a file whose
video takes a new name."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.integration.test_carry import inputs_of
from video_library.cli import main

NFO = '<episodedetails><title>Tale</title></episodedetails>\n'
KEEP = "action = 'keep'\n"
EPISODE = (
    "show = 'show.x'\nregular_seasons = 1\nseason = 1\nepisode = 1\n"
    "title = 'tale'\n"
)
FILM = "movie = 'tale.2001'\n"
CREATED = ['create', '', 'shows/show.x/INFO.yaml']


def rule(match: str, keys: str) -> str:
    """Return the table of a catalog rule."""
    return f"[[rule]]\nmatch = '{match}'\n{keys}\n"


def planned(
    base: Path, catalog: str, files: tuple[str, ...], text: str = NFO
) -> tuple[int, str, list[list[str]]]:
    """Run `plan` on the listed `files`, the first with the text copy
    `text`, and return the exit code, the printed text, and the action, the
    old path and the new path of each row."""
    inputs = inputs_of(base, text, catalog, files)
    options = [f'--{name}={path}' for name, path in inputs.items()]
    out = base / 'plan'
    with redirect_stdout(StringIO()) as printed:
        code = main(
            ['plan', *options, '--verified-on=2001-02-03', f'--out={out}']
        )
    table = out / 'plan.tsv'
    lines = table.read_text().splitlines() if table.is_file() else []
    rows = [line.split('\t')[:3] for line in lines]
    return code, printed.getvalue(), rows


class KeepSplitTests(TestCase):
    """Integration tests for video_library.cli.main: the plan of a video
    and of the files of its old stem under a `keep` rule."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def test_stop(t) -> None:
        with t.subTest('names a picture of a film'):
            code, printed, rows = planned(
                t.base / 'film',
                rule('[.]jpg$', KEEP) + rule('^movies/', FILM),
                ('movies/tale.2001/a.avi', 'movies/tale.2001/a-poster.jpg'),
            )

            t.assertEqual(
                printed,
                'plan stopped: keep rule of a file whose video takes a new '
                'name: movies/tale.2001/a-poster.jpg of '
                'movies/tale.2001/a.avi; take each of these rules out of the '
                'catalog, so that the file follows its video, or give the '
                'video a rule that keeps its name\n',
            )
            t.assertEqual((code, rows), (1, []))

        with t.subTest('names the first 20 files, then the count'):
            code, printed, rows = planned(
                t.base / 'list',
                rule('[.]srt$', KEEP) + rule('^shows/', EPISODE),
                (
                    'shows/show.x/a.avi',
                    *(f'shows/show.x/a.{n:02}.srt' for n in range(21, 0, -1)),
                ),
            )

            t.assertEqual(
                printed,
                'plan stopped: keep rule of a file whose video takes a new '
                'name: shows/show.x/a.01.srt of shows/show.x/a.avi, '
                'shows/show.x/a.02.srt of shows/show.x/a.avi, '
                'shows/show.x/a.03.srt of shows/show.x/a.avi, '
                'shows/show.x/a.04.srt of shows/show.x/a.avi, '
                'shows/show.x/a.05.srt of shows/show.x/a.avi, '
                'shows/show.x/a.06.srt of shows/show.x/a.avi, '
                'shows/show.x/a.07.srt of shows/show.x/a.avi, '
                'shows/show.x/a.08.srt of shows/show.x/a.avi, '
                'shows/show.x/a.09.srt of shows/show.x/a.avi, '
                'shows/show.x/a.10.srt of shows/show.x/a.avi, '
                'shows/show.x/a.11.srt of shows/show.x/a.avi, '
                'shows/show.x/a.12.srt of shows/show.x/a.avi, '
                'shows/show.x/a.13.srt of shows/show.x/a.avi, '
                'shows/show.x/a.14.srt of shows/show.x/a.avi, '
                'shows/show.x/a.15.srt of shows/show.x/a.avi, '
                'shows/show.x/a.16.srt of shows/show.x/a.avi, '
                'shows/show.x/a.17.srt of shows/show.x/a.avi, '
                'shows/show.x/a.18.srt of shows/show.x/a.avi, '
                'shows/show.x/a.19.srt of shows/show.x/a.avi, '
                'shows/show.x/a.20.srt of shows/show.x/a.avi and 1 more; '
                'take each of these rules out of the catalog, so that the '
                'file follows its video, or give the video a rule that keeps '
                'its name\n',
            )
            t.assertEqual((code, rows), (1, []))

    def test_nfo_file_of_an_episode(t) -> None:
        old = 'shows/show.x/a'
        new = 'shows/show.x/show.x.s01e01.tale.avi'
        rows_of_a_plan = [
            ['move', f'{old}.avi', new],
            ['keep', f'{old}.nfo', f'{old}.nfo'],
            CREATED,
        ]
        files = (f'{old}.nfo', f'{old}.avi')
        for number, (label, text, listed, stop, planned_rows) in enumerate(
            (
                ('stops at a Kodi file', NFO, files, 1, []),
                ('passes an empty file', '', files, 0, rows_of_a_plan),
                (
                    'passes release notes',
                    'notes of GRP\n',
                    files,
                    0,
                    rows_of_a_plan,
                ),
                (
                    'passes another root element',
                    '<text>Tale</text>\n',
                    files,
                    0,
                    rows_of_a_plan,
                ),
                (
                    'passes a file with a DOCTYPE',
                    f'<!DOCTYPE x>\n{NFO}',
                    files,
                    0,
                    rows_of_a_plan,
                ),
                (
                    'passes a file without a text copy',
                    '',
                    files[::-1],
                    0,
                    rows_of_a_plan,
                ),
            )
        ):
            with t.subTest(label):
                code, printed, rows = planned(
                    t.base / f'{number}',
                    rule('[.]nfo$', KEEP) + rule('^shows/', EPISODE),
                    listed,
                    text,
                )

                t.assertEqual(code, stop, printed)
                t.assertCountEqual(rows, planned_rows)

    def test_no_stop_without_a_video_of_the_file(t) -> None:
        show = (
            'shows/show.x',
            EPISODE,
            'shows/show.x/show.x.s01e01.tale.avi',
            CREATED,
        )
        film = (
            'in',
            FILM,
            'movies/tale.2001/tale.2001.avi',
            ['create', '', 'movies/tale.2001/INFO.yaml'],
        )
        for number, (name, (folder, keys, new, created)) in enumerate(
            (
                ('a-b.nfo', show),
                ('a-GRP.nfo', show),
                ('a.notes.nfo', show),
                ('a-b.en.srt', show),
                ('a-b-thumb.jpg', show),
                ('a-b.nfo', film),
                ('a-GRP.nfo', film),
                ('a-b.en.srt', film),
            )
        ):
            old, kept = f'{folder}/a.avi', f'{folder}/{name}'
            with t.subTest(kept):
                code, printed, rows = planned(
                    t.base / f'{number}',
                    rule(f'/{name}$', KEEP) + rule(f'^{folder}/', keys),
                    (kept, old),
                )

                t.assertEqual(code, 0, printed)
                t.assertCountEqual(
                    rows, [['move', old, new], ['keep', kept, kept], created]
                )

    def test_no_stop(t) -> None:
        with t.subTest('a file that the rule of the video does not match'):
            code, printed, rows = planned(
                t.base / 'look',
                rule('[.]txt$', KEEP)
                + rule('^disc/(?=[^/]*[.]avi$)', "other = 'iso'\n"),
                ('disc/A b.txt', 'disc/A b.avi'),
            )

            t.assertEqual(code, 0, printed)
            t.assertCountEqual(
                rows,
                [
                    ['move', 'disc/A b.avi', 'iso/a.b.avi'],
                    ['keep', 'disc/A b.txt', 'disc/A b.txt'],
                ],
            )

        with t.subTest('a file of an extra'):
            clip = 'shows/old/extras/Clip'
            extras = 'shows/show.x/extras'

            code, printed, rows = planned(
                t.base / 'extra',
                rule('[.]jpg$', KEEP)
                + rule('/extras/', f'{EPISODE}extra = true\n'),
                (f'{clip}.avi', f'{clip}.jpg'),
            )

            t.assertEqual(code, 0, printed)
            t.assertCountEqual(
                rows,
                [
                    ['move', f'{clip}.avi', f'{extras}/show.x.clip.avi'],
                    ['keep', f'{clip}.jpg', f'{clip}.jpg'],
                    CREATED,
                    ['create', '', f'{extras}/.nomedia'],
                ],
            )

        with t.subTest('an .nfo file of a video outside movies and shows'):
            code, printed, rows = planned(
                t.base / 'other',
                rule('[.]nfo$', KEEP) + rule('^disc/', "other = 'iso'\n"),
                ('disc/A b.nfo', 'disc/A b.avi'),
            )

            t.assertEqual(code, 0, printed)
            t.assertCountEqual(
                rows,
                [
                    ['move', 'disc/A b.avi', 'iso/a.b.avi'],
                    ['keep', 'disc/A b.nfo', 'disc/A b.nfo'],
                ],
            )

        a = 'shows/show.x/a'
        new = 'shows/show.x/show.x.s01e01.tale'
        for number, (label, keep, moved, kept, created) in enumerate(
            (
                (
                    'a kept video',
                    '^shows/',
                    {},
                    (f'{a}.nfo', f'{a}.avi', f'{a}.en.srt', f'{a}-thumb.jpg'),
                    [],
                ),
                (
                    'a video at its own path',
                    '[.](nfo|srt|jpg)$',
                    {},
                    (
                        f'{new}.nfo',
                        f'{new}.avi',
                        f'{new}.en.srt',
                        f'{new}-thumb.jpg',
                    ),
                    [CREATED],
                ),
                (
                    'a video with a new extension case only',
                    '[.]srt$',
                    {f'{new}.AVI': f'{new}.avi'},
                    (f'{new}.en.srt',),
                    [CREATED],
                ),
                (
                    'files that plan cannot move with a video',
                    '[.](txt|jpg)$',
                    {f'{a}.avi': f'{new}.avi'},
                    (f'{a}.txt', f'{a}-poster.jpg'),
                    [CREATED],
                ),
                (
                    'a file of the stem of another video',
                    '/a-b[.]',
                    {f'{a}.avi': f'{new}.avi'},
                    (f'{a}-b.avi', f'{a}-b.en.srt'),
                    [CREATED],
                ),
                (
                    'a file of a stem that a kept video has too',
                    '[.](mkv|srt)$',
                    {f'{a}.avi': f'{new}.avi'},
                    (f'{a}.mkv', f'{a}.en.srt'),
                    [CREATED],
                ),
            )
        ):
            with t.subTest(label):
                code, printed, rows = planned(
                    t.base / f'{number}',
                    rule(keep, KEEP) + rule('^shows/', EPISODE),
                    (*kept, *moved),
                )

                t.assertEqual(code, 0, printed)
                t.assertCountEqual(
                    rows,
                    [
                        *(['move', *paths] for paths in moved.items()),
                        *(['keep', path, path] for path in kept),
                        *created,
                    ],
                )

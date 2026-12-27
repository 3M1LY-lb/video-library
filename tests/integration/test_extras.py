"""Integration tests for the plan of the extras that a library folder
holds, under a rule with `extra = true`."""

import re
from contextlib import redirect_stdout
from io import StringIO
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple
from unittest import TestCase

from tests.integration.test_carry import entry, inputs_of
from tests.integration.text_copies import write_plan
from video_library.cli import main

NFO_STOP = (
    ".nfo file without a video: {}; give it a rule with action = 'keep' (it "
    "stays at its path) or 'remove' (it moves under _removed/) above each "
    'rule that fits it'
)


class Held(NamedTuple):
    """The names of a library folder below its path, and the rules of a plan
    that places each of its files."""

    folder: str
    video: str
    keys: str


SHOW = Held(
    'shows/x', 'x.s01e01.pilot.mkv', "show = 'x'\nregular_seasons = 1\n"
)
FILM = Held('movies/x.2001', 'x.2001.mkv', "movie = 'x.2001'\n")
FILM_OF_A_COLLECTION = Held(
    'movies/c/010.0.x.2001',
    'x.2001.mkv',
    "movie = 'x.2001'\ncollection = 'c'\norder = '010.0'\n",
)
# The files of `extras/` of each case, by its name.
VIDEO_CASES = {
    'a name out of the library form': ['Trailer 2.mkv'],
    'a sub folder': ['more/Clip.mkv'],
    '2 names of 1 form': ['Clip One.mkv', 'Clip.One.mkv'],
    'the shared key of the folder': ['A b.mkv', 'C d.mkv'],
    'an episode code in the name': ['x.s01e01.clip.mkv'],
    'followers out of the library form': [
        'Clip-B.jpg',
        'Clip.French.srt',
        'Clip.JPG',
        'Clip.SRT',
        'Clip.mkv',
    ],
    'a subtitle': ['Clip.en.srt', 'Clip.mkv'],
}
# The files of `extras/` of each case with a file that is no video.
OTHER_CASES = {
    'a book': ['Book One.PDF', 'Clip.mkv'],
    'a picture': ['Photo 1.jpg', 'Clip.mkv'],
    'a picture of a show folder': ['poster.jpg', 'Clip.mkv'],
    'an .nfo file': ['Clip.mkv', 'Clip.nfo'],
}
# The files of `extras/` of a folder with another name, each with its new
# name, where `x` stands for the name of the new folder.
MOVED = {
    'more/{x}.s01e01.clip.mkv': '{x}.s01e01.clip.mkv',
    'y 2.mkv': '{x}.y.2.mkv',
    'y 2.en.srt': '{x}.y.2.en.srt',
    'y 2.nfo': '{x}.y.2.nfo',
    'more/.My Notes': 'more/.My Notes',
    'more/.My Notes.txt': 'more/my.notes.txt',
    'more/Book One.PDF': 'more/book.one.pdf',
    'Photo 1.jpg': 'photo.1.jpg',
    'poster.jpg': 'poster.jpg',
}


def catalog_of(held: Held, folder: str) -> str:
    """Return the rules of a plan that places the files of `folder` into
    the folder of `held`: a rule for the old INFO.yaml, for the extras apart
    from `.nomedia`, and for each file outside `extras/`."""
    return (
        f"[[rule]]\nmatch = '^{folder}/INFO[.]yaml$'\naction = 'remove'\n\n"
        f"[[rule]]\nmatch = '^{folder}/extras/[^.]'\n{held.keys}"
        f"extra = true\n\n[[rule]]\nmatch = '^{folder}/[^/]+$'\n{held.keys}"
    )


def info_of(keys: list[str], videos: list[str]) -> str:
    """Return the text of an INFO.yaml with an entry for each key, with
    values that no other entry holds, and a CRC32 value for each of
    `videos`, each in the given order."""
    entries = [
        entry(key, f'{number}p', source=f'web{number}', group=f'GRP{number}')
        for number, key in enumerate(keys)
    ]
    values = [
        f"  {name}: 'AAAAAAA{number}'" for number, name in enumerate(videos)
    ]
    return '\n'.join(
        ['files:', *entries, 'crc32:', *values, 'crc32_verified: 2001-01-01\n']
    )


def planned(
    base: Path, held: Held, folder: str, files: list[str], info: str
) -> tuple[list[list[str]], str, int]:
    """Plan the listed `files` of `folder` into the folder of `held`, and
    return the rows, the new INFO.yaml, and the exit code of `check`."""
    paths = (f'{folder}/INFO.yaml', *(f'{folder}/{name}' for name in files))
    inputs = inputs_of(base, info, catalog_of(held, folder), paths)
    for path in paths:
        if path.endswith('.nfo'):
            show = path.endswith('/tvshow.nfo')
            root = 'tvshow' if show else 'episodedetails'
            copy = inputs['texts'] / path
            copy.parent.mkdir(exist_ok=True)
            copy.write_text(f'<{root}></{root}>\n')
    return plan_and_check(inputs, base, held)


def plan_and_check(
    inputs: dict[str, Path], base: Path, held: Held
) -> tuple[list[list[str]], str, int]:
    """Write the plan of `inputs`, and return the rows, the new INFO.yaml of
    the folder of `held`, and the exit code of `check`."""
    out = base / 'plan'
    write_plan(**inputs, verified_on='2001-02-03', out=out)
    options = ('--listing', inputs['listing'], '--plan', out / 'plan.tsv')
    catalog = ('--catalog', inputs['catalog'])
    with redirect_stdout(StringIO()):
        code = main(['check', *map(str, (*options, *catalog))])
    rows = [
        line.split('\t')[:3]
        for line in (out / 'plan.tsv').read_text().splitlines()
    ]
    text = (out / f'preview/{held.folder}/INFO.yaml').read_text()
    return rows, text, code


def replanned(
    base: Path, held: Held, rule: str
) -> tuple[list[list[str]], str, int]:
    """Plan the inputs of `planned` in `base` again, with `rule` above the
    rules of the catalog, and return the values of `planned`."""
    inputs = {
        'catalog': base / 'catalog.toml',
        'texts': base / 'texts',
    } | {
        key: base / f'{key}.tsv'
        for key in ('listing', 'streams', 'damage', 'crc32')
    }
    text = inputs['catalog'].read_text()
    inputs['catalog'].write_text(f'{rule}\n{text}')
    return plan_and_check(inputs, base, held)


def info_rows(old: str, new: str) -> list[list[str]]:
    """Return the rows of the INFO.yaml that the plan replaces."""
    return [
        ['remove', f'{old}/INFO.yaml', f'_removed/{old}/INFO.yaml'],
        ['create', '', f'{new}/INFO.yaml'],
    ]


class HeldExtrasTests(TestCase):
    """Integration tests for video_library.lib.write_plan and
    video_library.cli.main: the extras that a library folder holds."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def test_folder_that_keeps_its_name(t) -> None:
        for number, (held, (name, extras)) in enumerate(
            product((SHOW, FILM), (VIDEO_CASES | OTHER_CASES).items())
        ):
            with t.subTest(name, folder=held.folder):
                files = [
                    held.video,
                    'extras/.nomedia',
                    *(f'extras/{path}' for path in extras),
                ]
                paths = [f'{held.folder}/{path}' for path in files]
                clips = [
                    path.rpartition('/')[2]
                    for path in extras
                        if path.endswith('.mkv')
                ]  # fmt: skip
                keys = ['extras'] if 'shared key' in name else clips
                old = info_of([*keys, held.video], [*clips, held.video])

                rows, new, code = planned(
                    t.base / f'{number}',
                    held,
                    held.folder,
                    files,
                    old,
                )

                t.assertCountEqual(
                    rows,
                    [
                        *(['keep', path, path] for path in paths),
                        *info_rows(held.folder, held.folder),
                    ],
                )
                t.assertEqual(new, old)
                t.assertEqual(code, 0)

    def test_folder_that_gets_a_new_name(t) -> None:
        for number, held in enumerate((SHOW, FILM)):
            with t.subTest(folder=held.folder):
                side, name = held.folder.split('/')
                moved = {
                    f'extras/{old.format(x=name)}': (
                        f'extras/{new.format(x=name)}'
                    )
                    for old, new in MOVED.items()
                }
                moved[held.video] = held.video
                keys = [
                    [path.rpartition('/')[2] for path in paths]
                    for paths in (moved, moved.values())
                ]
                clips = [
                    [name for name in names if name.endswith('.mkv')]
                    for names in keys
                ]

                rows, new, code = planned(
                    t.base / f'{number}',
                    held,
                    f'{side}/Old Name',
                    list(moved),
                    info_of(clips[0], clips[0]),
                )

                t.assertCountEqual(
                    rows,
                    [
                        *(
                            [
                                'move',
                                f'{side}/Old Name/{old}',
                                f'{held.folder}/{path}',
                            ]
                            for old, path in moved.items()
                        ),
                        *info_rows(f'{side}/Old Name', held.folder),
                        ['create', '', f'{held.folder}/extras/.nomedia'],
                        *(
                            ['rmdir', f'{side}/Old Name{folder}', '']
                            for folder in ('', '/extras', '/extras/more')
                        ),
                    ],
                )
                t.assertEqual(new, info_of(clips[1], clips[1]))
                t.assertEqual(code, 0)

    def test_film_rule_with_a_show(t) -> None:
        held = Held(
            'movies/x.2001', 'x.2001.mkv', "movie = 'x.2001'\nshow = 'y'\n"
        )
        files = [held.video, 'extras/Book One.pdf', 'extras/Clip One.mkv']
        info = info_of(['Clip One.mkv', held.video], ['Clip One.mkv'])

        rows, _, code = planned(t.base / 'x', held, held.folder, files, info)

        t.assertCountEqual(
            rows,
            [
                *(
                    ['keep', f'{held.folder}/{path}', f'{held.folder}/{path}']
                    for path in files
                ),
                *info_rows(held.folder, held.folder),
                ['create', '', f'{held.folder}/extras/.nomedia'],
            ],
        )
        t.assertEqual(code, 0)

    def test_name_without_a_letter_or_digit(t) -> None:
        files = [SHOW.video, 'extras/\u0416.pdf']
        info = info_of([SHOW.video], [SHOW.video])

        with t.subTest('keeps the file in a folder that keeps its name'):
            rows, _, code = planned(
                t.base / 'keep', SHOW, SHOW.folder, files, info
            )

            t.assertIn(['keep', *[f'{SHOW.folder}/{files[1]}'] * 2], rows)
            t.assertEqual(code, 0)

        with t.subTest('stops in a folder that gets a new name'):
            # Two cycles, because the action rule that the stop names lets
            # the second run pass.
            base = t.base / 'move'

            with t.assertRaises(ValueError) as caught:
                planned(base, SHOW, 'shows/Old', files, info)

            stop = str(caught.exception)
            t.assertEqual(
                stop,
                'new name without a stem in the rule '
                f"'^shows/Old/extras/[^.]': shows/Old/{files[1]}; give it an "
                'action rule above each rule that fits it',
            )

            path = stop.partition("': ")[2].partition('; ')[0]
            action = f"[[rule]]\nmatch = '^{path}$'\naction = 'remove'\n"
            rows, _, code = replanned(base, SHOW, action)

            t.assertIn(['remove', path, f'_removed/{path}'], rows)
            t.assertEqual(code, 0)

    def test_way_out_of_a_stop(t) -> None:
        for number, (name, fault, way_out, keys, new) in enumerate(
            (
                (
                    'extras/\u0416.mkv',
                    'new name without a stem',
                    (
                        'rename the file by hand, or give it a rule with the '
                        'key name above each rule that fits it'
                    ),
                    f"{SHOW.keys}extra = true\nname = 'Clip'\n",
                    f'{SHOW.folder}/extras/x.clip.mkv',
                ),
                (
                    'extras/Vol. 1 notes',
                    'new name with an extension outside a-z and 0-9',
                    'give it an action rule above each rule that fits it',
                    "action = 'remove'\n",
                    '_removed/shows/Old/extras/Vol. 1 notes',
                ),
            )
        ):
            # Two cycles, because the rule that the stop names lets the
            # second run pass.
            with t.subTest(name):
                base = t.base / f'{number}'
                old = f'shows/Old/{name}'
                info = info_of([SHOW.video], [SHOW.video])

                with t.assertRaises(ValueError) as caught:
                    planned(base, SHOW, 'shows/Old', [SHOW.video, name], info)

                t.assertEqual(
                    str(caught.exception),
                    f"{fault} in the rule '^shows/Old/extras/[^.]': {old}; "
                    f'{way_out}',
                )

                rule = f"[[rule]]\nmatch = '^{re.escape(old)}$'\n{keys}"
                rows, _, code = replanned(base, SHOW, rule)

                t.assertIn([old, new], [row[1:] for row in rows])
                t.assertEqual(code, 0)

    def test_tvshow_nfo(t) -> None:
        files = [SHOW.video, 'tvshow.nfo', 'extras/tvshow.nfo']
        info = info_of([SHOW.video], [SHOW.video])
        for number, (folder, action) in enumerate(
            ((SHOW.folder, 'keep'), ('shows/Old', 'move'))
        ):
            with t.subTest(folder=folder):
                rows, _, code = planned(
                    t.base / f'{number}', SHOW, folder, files, info
                )

                t.assertEqual(
                    [row for row in rows if row[1].endswith('/tvshow.nfo')],
                    [
                        [action, f'{folder}/{path}', f'{SHOW.folder}/{path}']
                        for path in ('extras/tvshow.nfo', 'tvshow.nfo')
                    ],
                )
                t.assertEqual(code, 0)

    def test_nomedia_under_the_rule_of_the_extras(t) -> None:
        for number, folder in enumerate(('shows/x', 'shows/Old Name')):
            with t.subTest(folder=folder):
                old = f'{folder}/extras/.nomedia'
                new = 'shows/x/extras/.nomedia'
                base = t.base / f'{number}'
                inputs = inputs_of(
                    base,
                    info_of(['Clip.mkv'], ['Clip.mkv']),
                    catalog_of(SHOW, folder).replace('/[^.]', '/'),
                    (f'{folder}/INFO.yaml', f'{folder}/extras/Clip.mkv', old),
                )

                rows, _, code = plan_and_check(inputs, base, SHOW)

                action = 'keep' if old == new else 'move'
                t.assertEqual(
                    [row for row in rows if '.nomedia' in f'{row}'],
                    [[action, old, new]],
                )
                t.assertEqual(code, 0)

    def test_dot_file_under_the_rule_of_the_extras(t) -> None:
        for number, folder in enumerate((FILM.folder, 'movies/Old Name')):
            with t.subTest(folder=folder):
                old = f'{folder}/extras/.notes'
                new = f'{FILM.folder}/extras/.notes'
                base = t.base / f'{number}'
                inputs = inputs_of(
                    base,
                    info_of(['Clip.mkv'], ['Clip.mkv']),
                    catalog_of(FILM, folder).replace('/[^.]', '/'),
                    (f'{folder}/INFO.yaml', f'{folder}/extras/Clip.mkv', old),
                )

                rows, _, code = plan_and_check(inputs, base, FILM)

                action = 'keep' if old == new else 'move'
                t.assertIn([action, old, new], rows)
                t.assertEqual(code, 0)

    def test_new_extra_of_a_film(t) -> None:
        for number, held in enumerate((FILM, FILM_OF_A_COLLECTION)):
            with t.subTest(folder=held.folder):
                name = held.folder.rpartition('/')[2]
                stay = [
                    f'{held.folder}/{path}'
                    for path in (
                        held.video,
                        'extras/Book One.pdf',
                        'extras/Clip.mkv',
                    )
                ]
                base = t.base / f'{number}'
                inputs = inputs_of(
                    base,
                    info_of(['Clip.mkv', held.video], ['Clip.mkv']),
                    catalog_of(held, held.folder)
                    + f"\n[[rule]]\nmatch = '^New/'\n{held.keys}extra = true\n",
                    (
                        f'{held.folder}/INFO.yaml',
                        *stay,
                        'New/Clip Two.en.srt',
                        'New/Clip Two.mkv',
                    ),
                )

                rows, _, code = plan_and_check(inputs, base, held)

                stem = f'{held.folder}/extras/{name}.clip.two'
                t.assertCountEqual(
                    rows,
                    [
                        *(['keep', path, path] for path in stay),
                        ['move', 'New/Clip Two.en.srt', f'{stem}.en.srt'],
                        ['move', 'New/Clip Two.mkv', f'{stem}.mkv'],
                        *info_rows(held.folder, held.folder),
                        ['create', '', f'{held.folder}/extras/.nomedia'],
                        ['rmdir', 'New', ''],
                    ],
                )
                t.assertEqual(code, 0)

    def test_pictures_of_a_new_extra_of_a_film(t) -> None:
        inputs = inputs_of(
            t.base / 'x',
            info_of([FILM.video], [FILM.video]),
            catalog_of(FILM, FILM.folder)
            + f"\n[[rule]]\nmatch = '^New/'\n{FILM.keys}extra = true\n",
            (
                f'{FILM.folder}/INFO.yaml',
                f'{FILM.folder}/{FILM.video}',
                'New/Clip Two-poster.jpg',
                'New/Clip Two-thumb.jpg',
                'New/Clip Two.mkv',
            ),
        )

        rows, _, code = plan_and_check(inputs, t.base / 'x', FILM)

        stem = f'{FILM.folder}/extras/x.2001.clip.two'
        t.assertCountEqual(
            [row for row in rows if row[0] == 'move'],
            [
                ['move', 'New/Clip Two-poster.jpg', f'{stem}-poster.jpg'],
                ['move', 'New/Clip Two-thumb.jpg', f'{stem}-thumb.jpg'],
                ['move', 'New/Clip Two.mkv', f'{stem}.mkv'],
            ],
        )
        t.assertEqual(code, 0)

    def test_late_subtitle_of_a_film(t) -> None:
        inputs = inputs_of(
            t.base / 'x',
            info_of(['Clip One.mkv', FILM.video], ['Clip One.mkv']),
            f'{catalog_of(FILM, FILM.folder)}\n'
            f"[[rule]]\nmatch = '^New/'\n{FILM.keys}extra = true\n\n"
            f"[[rule]]\nmatch = '^late/'\n{FILM.keys}",
            (
                f'{FILM.folder}/INFO.yaml',
                f'{FILM.folder}/{FILM.video}',
                f'{FILM.folder}/extras/Clip One.mkv',
                'New/ja.mkv',
                'late/a.en.srt',
            ),
        )

        rows, _, code = plan_and_check(inputs, t.base / 'x', FILM)

        t.assertIn(
            ['move', 'late/a.en.srt', f'{FILM.folder}/x.2001.en.srt'], rows
        )
        t.assertEqual(code, 0)

    def test_subtitle_key_beside_a_held_extra(t) -> None:
        for number, (old, new) in enumerate(
            (
                ('Clip.srt', 'Clip.srt'),
                ('x.2001.clip.srt', 'x.2001.clip.en.srt'),
            )
        ):
            with t.subTest(old):
                base = t.base / f'{number}'
                folder = f'{FILM.folder}/extras'
                clip = old.replace('.srt', '.mkv')
                catalog = catalog_of(FILM, FILM.folder).replace(
                    'extra = true\n', "extra = true\nlanguage = 'en'\n"
                )
                files = (f'{FILM.folder}/INFO.yaml',) + tuple(
                    f'{folder}/{name}' for name in (clip, old)
                )
                inputs = inputs_of(
                    base, info_of([clip], [clip]), catalog, files
                )

                rows, _, code = plan_and_check(inputs, base, FILM)

                action = 'keep' if old == new else 'move'
                t.assertIn(
                    [action, f'{folder}/{old}', f'{folder}/{new}'], rows
                )
                t.assertEqual(code, 0)

    def test_followers_of_a_collection(t) -> None:
        folder = 'movies/c'
        stay = [
            f'{folder}/extras/{name}'
            for name in ('.nomedia', 'Clip.mkv', 'Clip.nfo')
        ]
        info = info_of(['Clip.mkv'], ['Clip.mkv'])
        catalog = (
            f"[[rule]]\nmatch = '^{folder}/INFO[.]yaml$'\n"
            f"action = 'remove'\n\n[[rule]]\nmatch = '^{folder}/'\n"
            "collection = 'c'\nextra = true\n"
        )
        inputs = inputs_of(
            t.base / 'c', info, catalog, (f'{folder}/INFO.yaml', *stay)
        )
        (inputs['texts'] / folder / 'extras').mkdir()
        (inputs['texts'] / stay[2]).write_text('<movie></movie>\n')

        rows, new, code = plan_and_check(
            inputs, t.base / 'c', Held(folder, '', '')
        )

        t.assertCountEqual(
            rows,
            [
                *(['keep', path, path] for path in stay),
                *info_rows(folder, folder),
            ],
        )
        t.assertEqual(new, info)
        t.assertEqual(code, 0)

    def test_follower_without_its_video(t) -> None:
        # Two cycles, because the keep rule that the first stop names lets
        # the second run pass.
        for name, stop in (
            (
                'A b.en.srt',
                'subtitle without a video: {}; no video matches it',
            ),
            (
                'A b.nfo',
                NFO_STOP,
            ),
            (
                'movie.nfo',
                NFO_STOP,
            ),
        ):
            with t.subTest(name):
                path = f'{FILM.folder}/extras/{name}'
                base = t.base / name
                info = info_of([FILM.video], [FILM.video])

                with t.assertRaises(ValueError) as caught:
                    planned(
                        base,
                        FILM,
                        FILM.folder,
                        [FILM.video, f'extras/{name}'],
                        info,
                    )

                t.assertEqual(str(caught.exception), stop.format(path))

                inputs = {
                    'catalog': base / 'catalog.toml',
                    'texts': base / 'texts',
                } | {
                    key: base / f'{key}.tsv'
                    for key in ('listing', 'streams', 'damage', 'crc32')
                }
                rule = f"[[rule]]\nmatch = '{path}'\naction = 'keep'\n\n"
                text = inputs['catalog'].read_text()
                inputs['catalog'].write_text(f'{rule}{text}')
                rows, _, code = plan_and_check(inputs, base, FILM)

                t.assertIn(['keep', path, path], rows)
                t.assertEqual(code, 0)

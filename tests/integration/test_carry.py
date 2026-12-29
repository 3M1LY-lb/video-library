import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.integration.test_lib import (
    STREAM_HEADER,
    listing_of,
    replacement_inputs,
)
from tests.integration.text_copies import write_plan
from video_library.info import InfoText
from video_library.lib import check_plan

SHOW_FILES = (
    'shows/x/INFO.yaml',
    'shows/x/x.s01e01.mkv',
    'shows/x/x.s01e02.mkv',
    'shows/x/x.s01e03.mkv',
)
FILM_FILES = ('movies/x.2001/INFO.yaml', 'movies/x.2001/x.2001.mkv')
SHOW_CATALOG = """
[[rule]]
match = '^shows/x/INFO\\.yaml\\Z'
action = 'remove'{kept}

[[rule]]
match = '^shows/x/x\\.s01e01\\.'
show = 'x'
regular_seasons = 1
title = 'x'{source}

[[rule]]
match = '^shows/x/'
show = 'x'
regular_seasons = 1{source}
"""
PLAIN_CATALOG = SHOW_CATALOG.format(kept='', source='')
MERGE_RULES = """
[[rule]]
match = '^shows/y/INFO\\.yaml\\Z'
action = 'remove'

[[rule]]
match = '^shows/y/'
show = 'x'
regular_seasons = 1
"""
FILM_CATALOG = """
[[rule]]
match = '^movies/x\\.2001/INFO\\.yaml\\Z'
action = 'remove'

[[rule]]
match = '^movies/x\\.2001/'
movie = 'x.2001'
"""
KEPT_CATALOG = """
[[rule]]
match = '^shows/x/INFO\\.yaml\\Z'
action = 'remove'
kept_entries = ['s01e02']

[[rule]]
match = '^shows/x/Show\\.X\\.S01E01-GRP'
show = 'x'
regular_seasons = 1

[[rule]]
match = '^shows/'
action = 'keep'
"""
KEPT_VIDEO_CATALOG = """
[[rule]]
match = '^shows/x/INFO\\.yaml\\Z'
action = '{action}'

[[rule]]
match = '^shows/'
action = 'keep'
"""
KEPT_MOVE_CATALOG = """
[[rule]]
match = '^shows/x/INFO\\.yaml\\Z'
action = 'remove'
kept_entries = ['s01e02']

[[rule]]
match = '^shows/y/INFO\\.yaml\\Z'
action = 'remove'
kept_entries = ['x.s01e01.mkv']

[[rule]]
match = '^shows/y/'
show = 'x'
regular_seasons = 1

[[rule]]
match = '^shows/'
action = 'keep'
"""
CODE_VALUE_CATALOG = """
[[rule]]
match = '^shows/x/INFO\\.yaml\\Z'
action = 'remove'
kept_entries = [{kept}]
{more}
[[rule]]
match = '^shows/'
action = 'keep'

[[rule]]
match = '^in/'
show = 'x'
regular_seasons = 1
"""
UNCUT_RULE = """
[[rule]]
match = '^in/'
show = 'x'
regular_seasons = 1
label = 'uncut'
"""
LIBRARY_RULE = """
[[rule]]
match = 'Show\\.X'
show = 'x'
regular_seasons = 1
"""
SECOND_RULE = """
[[rule]]
match = 'x\\.s01e05'
show = 'x'
regular_seasons = 1
season = 1
episode = 2
"""
CRC32_HEADER = 'path\tsize\texpected\tactual\tresult\n'
STREAM_ROW = '\t1\tMatroska\t60\t\tAVC\t\t1280\t720\t8\t\t\ten:AAC:2:\t\t\n'
OLD_CRC32 = (
    'crc32:\n'
    "  x.s01e01.mkv: 'AAAAAAA1'\n"
    "  x.s01e02.mkv: 'AAAAAAA2'\n"
    "  x.s01e03.mkv: 'AAAAAAA3'\n"
    'crc32_verified: 2001-01-01\n'
)


def entry(key: str, resolution: str, **values: str) -> str:
    """Return the lines of one INFO.yaml entry: the value `x` of each
    attribute, the group GRP, and `values` over them. An empty value
    leaves its line out."""
    attributes = {
        'resolution': resolution,
        'source': 'x',
        'video': 'x',
        'hdr': 'x',
        'audio': 'x',
        'languages': 'x',
        'edition': 'x',
        'group': 'GRP',
        'damaged': 'x',
    } | values
    lines = [
        f'    {name}: {value}'
        for name, value in attributes.items()
            if value
    ]  # fmt: skip
    return '\n'.join([f'  {key}:', *lines])


def info_of(*entries: str, crc32: str = OLD_CRC32) -> str:
    """Return the text of an INFO.yaml with the entries and the CRC32
    section."""
    return 'files:\n' + ''.join(f'{lines}\n' for lines in entries) + crc32


OLD_INFO = info_of(
    entry('x.s01e01.mkv', '480p'),
    entry('x.s01e02.mkv', '576p'),
    entry('x.s01e03.mkv', '720p'),
)


def inputs_of(
    base: Path,
    info: str,
    catalog: str,
    files: tuple[str, ...] = SHOW_FILES,
    rows: dict[str, str] | None = None,
) -> dict[str, Path]:
    """Write the plan inputs of a library folder whose old INFO.yaml is
    the first of `files`, with the rows of each input in `rows`, and
    return their paths."""
    base.mkdir()
    rows = rows or {}
    heads = {
        'streams': f'{STREAM_HEADER}\n',
        'damage': '',
        'crc32': CRC32_HEADER,
    }
    paths = {name: base / f'{name}.tsv' for name in ('listing', *heads)}
    for name, head in heads.items():
        paths[name].write_text(head + rows.get(name, ''))
    paths['streams'].chmod(0o600)
    paths['crc32'].chmod(0o600)
    paths['listing'].write_text(listing_of(list(files)))
    paths['catalog'] = base / 'catalog.toml'
    paths['catalog'].write_text(catalog)
    paths['texts'] = base / 'texts'
    copy = paths['texts'] / files[0]
    copy.parent.mkdir(parents=True)
    copy.write_text(info)
    return paths


def code_value_inputs(
    base: Path,
    files: tuple[str, ...],
    *,
    kept: tuple[str, ...] = (),
    more: str = '',
    values: str = '',
) -> dict[str, Path]:
    """Write the plan inputs of a show folder whose old INFO.yaml holds the
    CRC32 value AAAAAAA2 under s01e02 and the lines `values`, and return
    their paths. The plan keeps x.s01e01.mkv. The catalog keeps the entries
    `kept` too, and its rules `more` come before the other video rules."""
    names = ('x.s01e01.mkv', *kept)
    entries = [
        entry(name, '480p')
        for name in names
            if name.endswith('.mkv')
    ]  # fmt: skip
    info = info_of(
        *entries,
        crc32=f"crc32:\n  s01e02: 'AAAAAAA2'\n{values}"
        'crc32_verified: 2001-01-01\n',
    )
    catalog = CODE_VALUE_CATALOG.format(
        kept=', '.join(f"'{name}'" for name in names), more=more
    )
    return inputs_of(base, info, catalog, (*SHOW_FILES[:2], *files))


def batch_inputs(base: Path, info: str) -> dict[str, Path]:
    """Write the plan inputs of a batch video that replaces the library
    video shows/x/x.s01e01.mkv, with the old INFO.yaml `info`, and return
    their paths."""
    base.mkdir()
    paths = replacement_inputs(base)
    copy = paths['texts'] / 'shows/x/INFO.yaml'
    copy.parent.mkdir(parents=True)
    copy.write_text(info)
    return paths


VALUELESS = 'note: plan writes an INFO.yaml entry without a value for 1 video'
UNTAKEN = (
    'each of them shares an old key with another video or takes another '
    'number from its rule'
)
FILE_WAY = (
    'write each value that a video needs under its file name, and take each '
    'of these keys out of the old file and its copy, then scan the drive again'
)
WAY_OUT = (
    'give each value in a row of the stream table and in the keys of its '
    f'rule, such as source and group; or {FILE_WAY}'
)


def carry_notes(notes: list[str]) -> list[str]:
    """Return `notes` without the note on the videos that take only their
    first code, which `test_first_code` tests."""
    return [note for note in notes if 'first code' not in note]


def dropped_notes(
    valueless: int, keys: tuple[str, ...], refused: tuple[str, ...] = ()
) -> list[str]:
    """Return the note of a plan that writes `valueless` entries without a
    value and drops the values of the old keys `keys` of shows/x. The keys
    held the videos `refused`, or no placed video takes them."""
    parts = []
    if valueless:
        videos = 'video' if valueless == 1 else 'videos'
        parts.append(
            'plan writes an INFO.yaml entry without a value for '
            f'{valueless} {videos}'
        )
    named = ', '.join(f'{key} of shows/x/INFO.yaml' for key in keys)
    if refused:
        parts.append(
            f'no value of {named} goes to {", ".join(refused)}: {UNTAKEN}; '
            f'{WAY_OUT}'
        )
    elif keys:
        parts.append(
            f'plan drops the entry or the CRC32 value of {named}, which no '
            f'placed video takes; {FILE_WAY}'
        )
    return ['note: ' + '; '.join(parts)] if parts else []


def plan_of(
    inputs: dict[str, Path], folder: str
) -> tuple[InfoText, list[object]]:
    """Write the plan of `inputs`, and return the new INFO.yaml of the
    library folder `folder` and the problems of the check of the plan."""
    out = inputs['catalog'].parent / 'plan'
    write_plan(**inputs, verified_on='2001-02-03', out=out)
    check = check_plan(
        inputs['listing'], out / 'plan.tsv', catalog=inputs['catalog']
    )
    path = f'{folder}/INFO.yaml'
    return InfoText((out / 'preview' / path).read_text(), path), check.problems


class CarriedValuesTests(TestCase):
    """Integration tests for video_library.lib.write_plan: the values of
    the old INFO.yaml entry of a placed library video."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def test_entry_values(t) -> None:
        with t.subTest('a placed video takes each value of its old entry'):
            inputs = inputs_of(t.base / 'a', OLD_INFO, PLAIN_CATALOG)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.x.mkv': entry('x.s01e01.x.mkv', '480p'),
                    'x.s01e02.mkv': entry('x.s01e02.mkv', '576p'),
                    'x.s01e03.mkv': entry('x.s01e03.mkv', '720p'),
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('a rule key wins over the old value'):
            catalog = SHOW_CATALOG.format(kept='', source="\nsource = 'z'")
            inputs = inputs_of(t.base / 'b', OLD_INFO, catalog)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.x.mkv': entry(
                        'x.s01e01.x.mkv', '480p', source='z'
                    ),
                    'x.s01e02.mkv': entry('x.s01e02.mkv', '576p', source='z'),
                    'x.s01e03.mkv': entry('x.s01e03.mkv', '720p', source='z'),
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('an old value wins over a tag of the name'):
            files = (
                'shows/x/INFO.yaml',
                'shows/x/x.s01e01.mkv',
                'shows/x/x.s01e02.x264-GRP.mkv',
                'shows/x/x.s01e03.x264-GRP.mkv',
            )
            info = info_of(
                entry('x.s01e01.mkv', '480p'),
                entry('x.s01e02.x264-GRP.mkv', '576p', group='x'),
                entry('x.s01e03.x264-GRP.mkv', '720p', group=''),
                crc32='',
            )
            inputs = inputs_of(t.base / 'c', info, PLAIN_CATALOG, files)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.x.mkv': entry('x.s01e01.x.mkv', '480p'),
                    'x.s01e02.mkv': entry('x.s01e02.mkv', '576p', group='x'),
                    'x.s01e03.mkv': entry('x.s01e03.mkv', '720p'),
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('a row of the streams wins over the old values'):
            rows = {'streams': f'shows/x/x.s01e02.mkv{STREAM_ROW}'}
            inputs = inputs_of(
                t.base / 'd', OLD_INFO, PLAIN_CATALOG, rows=rows
            )

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.x.mkv': entry('x.s01e01.x.mkv', '480p'),
                    'x.s01e02.mkv': entry(
                        'x.s01e02.mkv',
                        '720p',
                        video='AVC',
                        hdr='',
                        audio='AAC 2.0',
                        languages='en',
                    ),
                    'x.s01e03.mkv': entry('x.s01e03.mkv', '720p'),
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('a damage record wins over the old value'):
            rows = {'damage': 'shows/x/x.s01e02.mkv\t1\tname\tsuspect\n'}
            inputs = inputs_of(
                t.base / 'f', OLD_INFO, PLAIN_CATALOG, rows=rows
            )

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.x.mkv': entry('x.s01e01.x.mkv', '480p'),
                    'x.s01e02.mkv': entry(
                        'x.s01e02.mkv', '576p', damaged='suspect'
                    ),
                    'x.s01e03.mkv': entry('x.s01e03.mkv', '720p'),
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('a video without an old entry takes no old value'):
            info = info_of(
                entry('x.s01e01.mkv', '480p'), entry('x.s01e02.mkv', '576p')
            )
            inputs = inputs_of(t.base / 'g', info, PLAIN_CATALOG)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.x.mkv': entry('x.s01e01.x.mkv', '480p'),
                    'x.s01e02.mkv': entry('x.s01e02.mkv', '576p'),
                    'x.s01e03.mkv': '  x.s01e03.mkv:',
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('a batch video takes no value of an old entry'):
            # The first plan holds no old entry, and the second plan holds
            # the old entry of the name that the batch video takes.
            today = batch_inputs(t.base / 'today', 'files:\n')
            info = info_of(entry('x.s01e01.mkv', '480p'), crc32='')
            inputs = batch_inputs(t.base / 'batch', info)

            expected, _ = plan_of(today, 'shows/x')
            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(new.entries, expected.entries)
            t.assertEqual(problems, [])

        with t.subTest('a placed film takes each value of its old entry'):
            info = info_of(entry('x.2001.mkv', '480p'), crc32='')
            inputs = inputs_of(t.base / 'i', info, FILM_CATALOG, FILM_FILES)

            new, problems = plan_of(inputs, 'movies/x.2001')

            t.assertEqual(
                new.entries, {'x.2001.mkv': entry('x.2001.mkv', '480p')}
            )
            t.assertEqual(problems, [])

        with t.subTest('an episode without a number below the folder stops'):
            files = ('shows/x/INFO.yaml', 'shows/x/a/v.mkv', 'shows/x/b/v.mkv')
            info = info_of(entry('v.mkv', '480p'), crc32='')
            inputs = inputs_of(t.base / 'p', info, PLAIN_CATALOG, files)
            out = t.base / 'p/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                "episode without a number: shows/x/a/v.mkv; rule '^shows/x/'; "
                'give it a copy of that rule that matches it alone and sets '
                "season and episode, or a rule with action = 'keep' or "
                "'remove', above each rule that fits it",
            )
            t.assertFalse(out.exists())

        with t.subTest('two videos of one old file-name key stop the plan'):
            files = (
                'shows/x/INFO.yaml',
                'shows/x/a/x.s01e01.mkv',
                'shows/x/b/x.s01e01.mkv',
                'shows/x/x.s01e02.mkv',
            )
            info = info_of(entry('x.s01e01.mkv', '480p'), crc32='')
            inputs = inputs_of(t.base / 'p2', info, PLAIN_CATALOG, files)
            out = t.base / 'p2/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'old key x.s01e01.mkv of shows/x/INFO.yaml names more than '
                'one file: shows/x/a/x.s01e01.mkv, shows/x/b/x.s01e01.mkv',
            )
            t.assertFalse(out.exists())

        with t.subTest('an episode code key gives two copies no value'):
            info = info_of(entry('s01e01', '480p'), crc32='')
            inputs = inputs_of(t.base / 'p3', info, PLAIN_CATALOG, files)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.copy1.mkv': '  x.s01e01.copy1.mkv:',
                    'x.s01e01.copy2.mkv': '  x.s01e01.copy2.mkv:',
                    'x.s01e02.mkv': '  x.s01e02.mkv:',
                },
            )
            t.assertEqual(problems, [])

        files = (
            'shows/x/INFO.yaml',
            'shows/x/x.s01e01.ja.mkv',
            'shows/x/x.s01e01.mkv',
            'shows/x/x.s01e02.mkv',
        )

        with t.subTest('an episode code key gives the one copy its values'):
            info = info_of(
                entry('x.s01e01.ja.mkv', '480p'),
                entry('s01e01', '720p'),
                crc32='',
            )
            inputs = inputs_of(t.base / 'p4', info, PLAIN_CATALOG, files)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.x.copy1.mkv': entry(
                        'x.s01e01.x.copy1.mkv', '480p'
                    ),
                    'x.s01e01.x.copy2.mkv': entry(
                        'x.s01e01.x.copy2.mkv', '720p'
                    ),
                    'x.s01e02.mkv': '  x.s01e02.mkv:',
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('a range key gives the one copy its values'):
            info = info_of(
                entry('x.s01e01.ja.mkv', '480p'),
                entry('s01e01-s01e02', '720p'),
                crc32='',
            )
            inputs = inputs_of(t.base / 'p5', info, PLAIN_CATALOG, files)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.x.copy1.mkv': entry(
                        'x.s01e01.x.copy1.mkv', '480p'
                    ),
                    'x.s01e01.x.copy2.mkv': entry(
                        'x.s01e01.x.copy2.mkv', '720p'
                    ),
                    'x.s01e02.mkv': entry('x.s01e02.mkv', '720p'),
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('a removed copy that shares the key stops the values'):
            rule = (
                "[[rule]]\nmatch = '^shows/x/x\\.s01e01\\.en'\n"
                "action = 'remove'\n"
            )
            info = info_of(
                entry('x.s01e01.ja.mkv', '480p'),
                entry('s01e01', '720p'),
                crc32='',
            )
            inputs = inputs_of(
                t.base / 'p6',
                info,
                rule + PLAIN_CATALOG,
                (*files, 'shows/x/x.s01e01.en.mkv'),
            )

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.x.copy1.mkv': entry(
                        'x.s01e01.x.copy1.mkv', '480p'
                    ),
                    'x.s01e01.x.copy2.mkv': '  x.s01e01.x.copy2.mkv:',
                    'x.s01e02.mkv': '  x.s01e02.mkv:',
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('an extra with the code of the episode has no part'):
            rule = "[[rule]]\nmatch = '^shows/x/extras/'\naction = 'keep'\n"
            info = info_of(
                entry('x.s01e01.ja.mkv', '480p'),
                entry('s01e01', '720p'),
                crc32='',
            )
            inputs = inputs_of(
                t.base / 'p7',
                info,
                rule + PLAIN_CATALOG,
                (*files, 'shows/x/extras/x.s01e01.making.mkv'),
            )

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries['x.s01e01.x.copy2.mkv'],
                entry('x.s01e01.x.copy2.mkv', '720p'),
            )
            t.assertEqual(problems, [])

        with t.subTest('two copies that share a second episode take no value'):
            info = info_of(entry('s01e01-s01e02', '480p'), crc32='')
            rule = (
                "[[rule]]\nmatch = 'e01e02'\nshow = 'x'\nregular_seasons = 1\n"
                'episode_count = 2\n\n'
            )
            inputs = inputs_of(
                t.base / 'p8',
                info,
                rule + PLAIN_CATALOG,
                (
                    'shows/x/INFO.yaml',
                    'shows/x/x.s01e01e02.mkv',
                    'shows/x/x.s01e02.mkv',
                ),
            )

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01e02.copy1.mkv': '  x.s01e01e02.copy1.mkv:',
                    'x.s01e02.copy2.mkv': '  x.s01e02.copy2.mkv:',
                },
            )
            t.assertEqual(problems, [])

        extras = (
            'shows/x/INFO.yaml',
            'shows/x/extras/a.mkv',
            'shows/x/extras/b.mkv',
        )
        placed = (
            "[[rule]]\nmatch = '^shows/x/extras/'\nshow = 'x'\n"
            'regular_seasons = 1\nseason = 1\nepisode = 1\n'
        )

        with t.subTest('a folder key gives the one copy its values'):
            info = info_of(
                entry('a.mkv', '480p'), entry('extras', '720p'), crc32=''
            )
            inputs = inputs_of(
                t.base / 'p9', info, placed + PLAIN_CATALOG, extras
            )

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.copy1.mkv': entry('x.s01e01.copy1.mkv', '480p'),
                    'x.s01e01.copy2.mkv': entry('x.s01e01.copy2.mkv', '720p'),
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('a folder key gives two copies no value'):
            info = info_of(entry('extras', '480p'), crc32='')
            inputs = inputs_of(
                t.base / 'p10', info, placed + PLAIN_CATALOG, extras
            )

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.copy1.mkv': '  x.s01e01.copy1.mkv:',
                    'x.s01e01.copy2.mkv': '  x.s01e01.copy2.mkv:',
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('a sub-folder named as the key adds no copy to it'):
            info = info_of(entry('s01e01', '480p'), crc32='')
            inputs = inputs_of(
                t.base / 'p11',
                info,
                PLAIN_CATALOG,
                (
                    'shows/x/INFO.yaml',
                    'shows/x/s01e01/x.s01e01.a.mkv',
                    'shows/x/x.s01e01.b.mkv',
                ),
            )

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.a.copy1.mkv': '  x.s01e01.a.copy1.mkv:',
                    'x.s01e01.x.copy2.mkv': '  x.s01e01.x.copy2.mkv:',
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('a range key with the name of a folder of a copy'):
            rule = (
                "[[rule]]\nmatch = '/a'\nshow = 'x'\n"
                'regular_seasons = 1\nseason = 1\nepisode = 1\n'
            )
            info = info_of(entry('s01e01-s01e02', '480p'), crc32='')
            inputs = inputs_of(
                t.base / 'p12',
                info,
                rule + PLAIN_CATALOG,
                (
                    'shows/x/INFO.yaml',
                    'shows/x/s01e01-s01e02/a.mkv',
                    'shows/x/x.s01e01.b.mkv',
                ),
            )

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.copy1.mkv': '  x.s01e01.copy1.mkv:',
                    'x.s01e01.x.copy2.mkv': '  x.s01e01.x.copy2.mkv:',
                },
            )
            t.assertEqual(problems, [])

        suspect = info_of(
            entry('x.s01e01.mkv', '480p'),
            entry('x.s01e02.mkv', '576p', damaged='suspect'),
            entry('x.s01e03.mkv', '720p'),
            crc32='',
        )

        with t.subTest('a passed test clears a carried suspect value'):
            line = 'shows/x/x.s01e02.mkv\t1\tAAAAAAA2\tAAAAAAA2\tok\n'
            rows = {'crc32': line}
            inputs = inputs_of(
                t.base / 'q1', suspect, PLAIN_CATALOG, rows=rows
            )

            new, problems = plan_of(inputs, 'shows/x')
            report = (t.base / 'q1/plan/DISAGREEMENTS.txt').read_text()

            t.assertEqual(
                new.entries['x.s01e02.mkv'],
                entry('x.s01e02.mkv', '576p', damaged=''),
            )
            t.assertEqual(problems, [])
            t.assertEqual(
                report,
                'DISAGREEMENTS\n\nThe old name and the stream data disagree '
                'on these facts.\nINFO.yaml takes the stream data.\n\n'
                'CARRIED DAMAGE MARK CLEARED\n\nThe old INFO.yaml marks '
                'these files as suspect.\nTheir CRC32 test passed, so '
                'INFO.yaml marks no damage.\n\nfile: shows/x/x.s01e02.mkv\n'
                'was: shows/x/x.s01e02.mkv\n',
            )

        with t.subTest('a carried suspect value without a test stays'):
            inputs = inputs_of(t.base / 'q2', suspect, PLAIN_CATALOG)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries['x.s01e02.mkv'],
                entry('x.s01e02.mkv', '576p', damaged='suspect'),
            )
            t.assertEqual(problems, [])

        with t.subTest('a kept entry stands beside the carried entries'):
            kept = "\nkept_entries = ['x.s01e01.mkv']"
            catalog = SHOW_CATALOG.format(kept=kept, source='')
            inputs = inputs_of(t.base / 'j', OLD_INFO, catalog)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.x.mkv': entry('x.s01e01.x.mkv', '480p'),
                    'x.s01e02.mkv': entry('x.s01e02.mkv', '576p'),
                    'x.s01e03.mkv': entry('x.s01e03.mkv', '720p'),
                },
            )
            t.assertEqual(new.crc32['x.s01e02.mkv'], 'AAAAAAA2')
            t.assertEqual(new.crc32['x.s01e03.mkv'], 'AAAAAAA3')
            t.assertEqual(new.verified_on, '2001-01-01')
            t.assertEqual(problems, [])

        with t.subTest('a video that leaves a kept folder carries'):
            kept = "\nkept_entries = ['x.s01e01.mkv']"
            catalog = SHOW_CATALOG.format(kept=kept, source='').replace(
                "'^shows/x/'\nshow = 'x'", "'^shows/x/'\nshow = 'y'"
            )
            inputs = inputs_of(t.base / 'jm', OLD_INFO, catalog)

            new, problems = plan_of(inputs, 'shows/y')

            t.assertEqual(
                new.entries,
                {
                    'y.s01e02.mkv': entry('y.s01e02.mkv', '576p'),
                    'y.s01e03.mkv': entry('y.s01e03.mkv', '720p'),
                },
            )
            t.assertEqual(
                new.crc32,
                {'y.s01e02.mkv': 'AAAAAAA2', 'y.s01e03.mkv': 'AAAAAAA3'},
            )
            t.assertEqual(problems, [])

        with t.subTest('a shared old key stops beside kept entries'):
            files = (
                'shows/x/INFO.yaml',
                'shows/x/a/x.s01e01.mkv',
                'shows/x/b/x.s01e01.mkv',
                'shows/x/x.s01e02.mkv',
            )
            info = info_of(entry('x.s01e09.mkv', '480p'))
            kept = "\nkept_entries = ['x.s01e09.mkv']"
            catalog = SHOW_CATALOG.format(kept=kept, source='')
            inputs = inputs_of(t.base / 'js', info, catalog, files)
            out = t.base / 'js/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'old key x.s01e01.mkv of shows/x/INFO.yaml names more than '
                'one file: shows/x/a/x.s01e01.mkv, shows/x/b/x.s01e01.mkv',
            )
            t.assertFalse(out.exists())

    def test_key_forms(t) -> None:
        with t.subTest('a range key that a plan wrote carries again'):
            same = info_of(
                entry('x.s01e01.mkv', '480p'),
                entry('x.s01e02.mkv', '480p'),
                entry('x.s01e03.mkv', '480p'),
            )
            files = (
                'shows/x/INFO.yaml',
                'shows/x/x.s01e01.x.mkv',
                'shows/x/x.s01e02.mkv',
                'shows/x/x.s01e03.mkv',
            )
            catalog = PLAIN_CATALOG.replace(
                "[[rule]]\nmatch = '^shows/x/'\n",
                "[[rule]]\nmatch = '^shows/x/x\\.s01e02\\.'\nshow = 'x'\n"
                "regular_seasons = 1\ntitle = 'y'\n\n"
                "[[rule]]\nmatch = '^shows/x/'\n",
            )
            first, _ = plan_of(
                inputs_of(t.base / 'l1', same, PLAIN_CATALOG), 'shows/x'
            )
            text = (t.base / 'l1/plan/preview/shows/x/INFO.yaml').read_text()
            inputs = inputs_of(t.base / 'l2', text, catalog, files)

            new, problems = plan_of(inputs, 'shows/x')

            range_entry = {'s01e01-s01e03': entry('s01e01-s01e03', '480p')}
            t.assertEqual(first.entries, range_entry)
            t.assertEqual(new.entries, range_entry)
            t.assertEqual(
                new.crc32,
                {
                    'x.s01e01.x.mkv': 'AAAAAAA1',
                    'x.s01e02.y.mkv': 'AAAAAAA2',
                    'x.s01e03.mkv': 'AAAAAAA3',
                },
            )
            t.assertEqual(new.verified_on, '2001-01-01')
            t.assertEqual(problems, [])

        with t.subTest('an episode code key carries'):
            info = info_of(entry('s01e02', '576p'), crc32='')
            inputs = inputs_of(t.base / 'm1', info, PLAIN_CATALOG)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.x.mkv': '  x.s01e01.x.mkv:',
                    'x.s01e02.mkv': entry('x.s01e02.mkv', '576p'),
                    'x.s01e03.mkv': '  x.s01e03.mkv:',
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('a code key takes the code of the old name'):
            info = info_of(entry('s01e02', '576p'), crc32='')
            catalog = SHOW_CATALOG.format(
                kept='', source='\nepisode_offset = 10'
            )
            inputs = inputs_of(t.base / 'm3', info, catalog)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e11.x.mkv': '  x.s01e11.x.mkv:',
                    'x.s01e12.mkv': entry('x.s01e12.mkv', '576p'),
                    'x.s01e13.mkv': '  x.s01e13.mkv:',
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('a folder key carries'):
            files = (
                'shows/x/INFO.yaml',
                'shows/x/x.s01e01.mkv',
                'shows/x/extras/x.one.mkv',
                'shows/x/extras/x.two.mkv',
            )
            catalog = PLAIN_CATALOG.replace(
                "[[rule]]\nmatch = '^shows/x/'\n",
                "[[rule]]\nmatch = '^shows/x/extras/'\nshow = 'x'\n"
                'regular_seasons = 1\nextra = true\n\n'
                "[[rule]]\nmatch = '^shows/x/'\n",
            )
            info = info_of(entry('extras', '576p'), crc32='')
            inputs = inputs_of(t.base / 'm2', info, catalog, files)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.x.mkv': '  x.s01e01.x.mkv:',
                    'extras': entry('extras', '576p'),
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('a folder key carries to an extra with a code'):
            extra = 'shows/x/featurettes/X.S01E01.Clip.mkv'
            info = info_of(
                entry('featurettes', '576p'), entry('s01e01', '480p'), crc32=''
            )
            inputs = inputs_of(
                t.base / 'm4',
                info,
                catalog.replace('extras', 'featurettes'),
                ('shows/x/INFO.yaml', extra),
            )

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {'x.s01e01.clip.mkv': entry('x.s01e01.clip.mkv', '576p')},
            )
            t.assertEqual(problems, [])

        with t.subTest('the entry of a file name replaces a range entry'):
            info = info_of(
                entry('s01e01-s01e03', '576p'),
                entry('x.s01e02.mkv', '720p', group=''),
                crc32='',
            )
            inputs = inputs_of(t.base / 'n1', info, PLAIN_CATALOG)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.x.mkv': entry('x.s01e01.x.mkv', '576p'),
                    'x.s01e02.mkv': entry('x.s01e02.mkv', '720p', group=''),
                    'x.s01e03.mkv': entry('x.s01e03.mkv', '576p'),
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('a rule key wins over a range entry'):
            info = info_of(entry('s01e01-s01e03', '576p'), crc32='')
            catalog = PLAIN_CATALOG.replace(
                "title = 'x'\n", "title = 'x'\nsource = 'z'\n"
            )
            inputs = inputs_of(t.base / 'n2', info, catalog)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.x.mkv': entry(
                        'x.s01e01.x.mkv', '576p', source='z'
                    ),
                    's01e02-s01e03': entry('s01e02-s01e03', '576p'),
                },
            )
            t.assertEqual(problems, [])

    def test_code_key_case(t) -> None:
        for label, folder, key, old_name in (
            ('an old name in upper case', 'n', 's01e02', 'X.S01E02.Two.mkv'),
            ('a hyphen after the code', 'h', 's01e02', 'X.S01E02-Two.mkv'),
            ('a key in upper case', 'k', 'S01E02', 'x.s01e02.Two.mkv'),
            ('a range key in upper case', 'r', 'S01E02-S01E03',
             'x.s01e02.Two.mkv'),
        ):  # fmt: skip
            with t.subTest(label):
                files = ('shows/x/INFO.yaml', f'shows/x/old/{old_name}')
                info = info_of(entry(key, '576p'), crc32='')
                inputs = inputs_of(t.base / folder, info, PLAIN_CATALOG, files)

                new, problems = plan_of(inputs, 'shows/x')

                t.assertEqual(
                    new.entries,
                    {'x.s01e02.two.mkv': entry('x.s01e02.two.mkv', '576p')},
                )
                t.assertEqual(problems, [])

        with t.subTest('a kept video under a key in upper case stops'):
            files = (
                'shows/x/INFO.yaml',
                'shows/x/Show.X.S01E01-GRP.mkv',
                'shows/x/x.s01e02.mkv',
            )
            info = info_of(entry('S01E02', '576p'), crc32='')
            catalog = KEPT_CATALOG.replace("kept_entries = ['s01e02']\n", '')
            inputs = inputs_of(t.base / 'kept', info, catalog, files)
            out = t.base / 'kept/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                caught.exception.__notes__[-1], 'kept_entries = ["S01E02"]'
            )
            t.assertFalse(out.exists())

    def test_code_key_crc32(t) -> None:
        files = (
            'shows/x/INFO.yaml',
            'shows/x/Show.X.S01E01-GRP.mkv',
            'shows/x/x.s01e02.mkv',
        )

        with t.subTest('a moved video takes the value under its code'):
            info = info_of(
                entry('s01e01', '480p'),
                crc32="crc32:\n  S01E01: 'AAAAAAA1'\n"
                'crc32_verified: 2001-01-01\n',
            )
            inputs = inputs_of(t.base / 'm', info, PLAIN_CATALOG, files[:2])

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(new.crc32, {'x.s01e01.grp.mkv': 'AAAAAAA1'})
            t.assertEqual(new.verified_on, '2001-01-01')
            t.assertEqual(problems, [])

        with t.subTest('the value of a kept video stays under its code'):
            info = info_of(
                entry('s01e01', '480p'),
                entry('s01e02', '576p'),
                crc32="crc32:\n  s01e01: 'AAAAAAA1'\n  s01e02: 'AAAAAAA2'\n"
                'crc32_verified: 2001-01-01\n',
            )
            inputs = inputs_of(t.base / 'k', info, KEPT_CATALOG, files)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.crc32,
                {'x.s01e01.grp.mkv': 'AAAAAAA1', 's01e02': 'AAAAAAA2'},
            )
            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.grp.mkv': entry('x.s01e01.grp.mkv', '480p'),
                    's01e02': entry('s01e02', '576p'),
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('a value under the code of 2 videos stays'):
            info = info_of(
                entry('s01e01', '480p'),
                crc32="crc32:\n  S01E01: 'AAAAAAA1'\n"
                'crc32_verified: 2001-01-01\n',
            )
            catalog = KEPT_CATALOG.replace('s01e02', 's01e01')
            twins = (*files[:2], 'shows/x/x.s01e01.old.mkv')
            inputs = inputs_of(t.base / 's', info, catalog, twins)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(new.crc32, {'S01E01': 'AAAAAAA1'})
            t.assertEqual(problems, [])

        with t.subTest('a kept value stays beside a moved video of its code'):
            old = (entry('s01e01', '480p'), entry('s01e02', '576p'))
            info = info_of(
                *old,
                crc32="crc32:\n  s01e01: 'AAAAAAA1'\n  s01e02: 'AAAAAAA2'\n"
                'crc32_verified: 2001-01-01\n',
            )
            catalog = KEPT_CATALOG.replace("['s", "['s01e01', 's")
            pair = (*files[:2], 'shows/x/x.s01e01e02.mkv')
            inputs = inputs_of(t.base / 'p', info, catalog, pair)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.crc32, {'s01e01': 'AAAAAAA1', 's01e02': 'AAAAAAA2'}
            )
            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.grp.copy1.mkv': '  x.s01e01.grp.copy1.mkv:',
                    's01e01': old[0],
                    's01e02': old[1],
                },
            )
            t.assertEqual(problems, [])

        for key in ('s01e02', 'x.s01e02.mkv', 's01e02-s01e03'):
            with t.subTest('a kept video with only a CRC32 value', key=key):
                info = info_of(
                    entry('s01e01', '480p'),
                    crc32=f"crc32:\n  {key}: 'AAAAAAA2'\n"
                    'crc32_verified: 2001-01-01\n',
                )
                bare = KEPT_CATALOG.replace("kept_entries = ['s01e02']\n", '')
                first = inputs_of(t.base / f'c1.{key}', info, bare, files)
                out = t.base / f'c1.{key}/plan'

                with t.assertRaises(ValueError) as caught:
                    write_plan(**first, verified_on='2001-02-03', out=out)

                line = caught.exception.__notes__[-1]
                t.assertEqual(line, f'kept_entries = ["{key}"]')
                # The printed rule keeps the value.
                ruled = KEPT_CATALOG.replace("kept_entries = ['s01e02']", line)
                then = inputs_of(t.base / f'c2.{key}', info, ruled, files)

                new, problems = plan_of(then, 'shows/x')

                t.assertEqual(new.crc32, {key: 'AAAAAAA2'})
                t.assertEqual(
                    new.entries,
                    {
                        'x.s01e01.grp.mkv': entry('x.s01e01.grp.mkv', '480p'),
                        key: f'  {key}:',
                    },
                )
                t.assertEqual(problems, [])

    def test_kept_code_value(t) -> None:
        value = {'s01e02': 'AAAAAAA2'}
        moved = {'x.s01e02.mkv': 'AAAAAAA2'}
        for name, files, more, kept, values, expected in (
            ('a new video has a value in its name',
             ('in/f1/x.s01e02[0000000C].mkv',), '', (), '',
             value | {'x.s01e02.mkv': '0000000C'}),
            ('a renumbered video brings its value',
             ('shows/x/x.s01e05.mkv',), SECOND_RULE, (),
             "  x.s01e05.mkv: 'AAAAAAA5'\n",
             value | {'x.s01e02.mkv': 'AAAAAAA5'}),
            ('a kept video answers the code',
             ('shows/x/x.s01e02.mkv', 'in/f1/Show.X.S01E02.mkv'),
             UNCUT_RULE, ('x.s01e02.mkv',), '', moved),
            ('kept_entries holds the code of a kept video',
             ('shows/x/x.s01e02.mkv', 'in/f1/Show.X.S01E02.mkv'),
             UNCUT_RULE, ('x.s01e02.mkv', 's01e02'), '', moved),
            ('a kept video of the code gets a wider number',
             ('shows/x/x.s01e02.mkv', 'in/f1/Show.X.S01E02.mkv',
              'in/f1/x.s01e100.mkv'),
             UNCUT_RULE, ('x.s01e02.mkv',), '',
             {'x.s01e002.mkv': 'AAAAAAA2'}),
            ('2 kept videos have the code, and no new video does',
             ('shows/x/x.s01e02.mkv', 'shows/x/x.s01e02.old.mkv',
              'in/f1/x.s01e03.mkv'),
             '', ('x.s01e02.mkv', 'x.s01e02.old.mkv'), '', value),
            ('a renamed video had the code',
             ('shows/x/Show.X.S01E02-GRP.mkv',), LIBRARY_RULE, ('s01e02',),
             '', value),
        ):  # fmt: skip
            with t.subTest(name):
                inputs = code_value_inputs(
                    t.base / name, files, kept=kept, more=more, values=values
                )

                new, problems = plan_of(inputs, 'shows/x')

                t.assertEqual(new.crc32, expected)
                t.assertEqual('s01e02' in new.entries, 's01e02' in kept)
                t.assertEqual(problems, [])

    def test_kept_code_value_old_name(t) -> None:
        # The file in extras has only the old name of the kept video.
        inputs = code_value_inputs(
            t.base / 'wider',
            ('shows/x/s01/x.s01e02.mkv', 'shows/x/extras/x.s01e02.mkv',
             'in/f1/x.s01e02.mkv', 'in/f1/x.s01e100.mkv'),
            more=UNCUT_RULE.replace('= 1', '= 2'),
        )  # fmt: skip

        new, problems = plan_of(inputs, 'shows/x')

        t.assertEqual(new.crc32, {'x.s01e002.mkv': 'AAAAAAA2'})
        # The old file holds no entry of the kept video.
        t.assertEqual(
            problems,
            ['video without an INFO.yaml entry: shows/x/s01/x.s01e002.mkv'],
        )

    def test_kept_code_value_chain(t) -> None:
        # Each plan reads the INFO.yaml of the plan before.
        first, uncut = 'shows/x/x.s01e01.mkv', 'shows/x/x.s01e02.uncut.mkv'
        gone_rule = (
            "\n[[rule]]\nmatch = 'x\\.s01e02\\.mkv'\naction = 'remove'\n"
        )
        extended_rule = UNCUT_RULE.replace("'uncut'", "'extended'").replace(
            '^in/', 'uncut'
        )
        info = info_of(
            entry('x.s01e01.mkv', '480p'),
            entry('x.s01e02.mkv', '480p'),
            crc32="crc32:\n  s01e02: 'AAAAAAA2'\ncrc32_verified: 2001-01-01\n",
        )
        for step, files, more, kept, expected in (
            ('a new video comes beside the kept video of the code',
             (first, 'shows/x/x.s01e02.mkv', 'in/f1/x.s01e02.mkv'),
             UNCUT_RULE, "'x.s01e01.mkv', 'x.s01e02.mkv'",
             {'x.s01e02.mkv': 'AAAAAAA2'}),
            ('the video of the code leaves',
             (first, 'shows/x/x.s01e02.mkv', uncut, 'in/f2/x.s01e03.mkv'),
             gone_rule, "'x.s01e01.mkv', 'x.s01e02.uncut.mkv'", {}),
            ('the other video gets a new name',
             (first, uncut, 'shows/x/x.s01e03.mkv'), extended_rule,
             "'x.s01e01.mkv', 'x.s01e03.mkv'", {}),
        ):  # fmt: skip
            with t.subTest(step):
                catalog = CODE_VALUE_CATALOG.format(kept=kept, more=more)
                inputs = inputs_of(
                    t.base / step, info, catalog, (SHOW_FILES[0], *files)
                )

                new, problems = plan_of(inputs, 'shows/x')

                preview = t.base / step / 'plan/preview/shows/x/INFO.yaml'
                info = preview.read_text()
                t.assertEqual(new.crc32, expected)
                t.assertEqual(problems, [])

    def test_kept_code_value_stops(t) -> None:
        new = 'in/f1/x.s01e02.mkv'
        old_rule = "\n[[rule]]\nmatch = 'old'\naction = 'remove'\n"
        fifth_rule = SECOND_RULE.replace('e05', 'e02').replace('= 2', '= 5')
        seasons_rule = UNCUT_RULE.replace('= 1', '= 2')
        for name, files, more, kept, values, covered in (
            ('a video from outside', (new,), '', (), '', 'x.s01e02.mkv'),
            ('kept_entries holds the code', (new,), '', ('s01e02',), '',
             'x.s01e02.mkv'),
            ('a video in the place of a removed video',
             ('shows/x/x.s01e02.old.mkv', new), old_rule, (), '',
             'x.s01e02.mkv'),
            ('a library video of another episode',
             ('shows/x/x.s01e05.mkv',), SECOND_RULE, (), '', 'x.s01e02.mkv'),
            ('the video of the code gets another episode',
             ('shows/x/x.s01e02.mkv', 'in/f1/Show.X.S01E02.mkv'), fifth_rule,
             (), '', 'x.s01e02.mkv'),
            ('a renamed video of the code has its own value',
             ('shows/x/Show.X.S01E02-GRP.mkv', new),
             LIBRARY_RULE + UNCUT_RULE, (),
             "  Show.X.S01E02-GRP.mkv: 'AAAAAAA3'\n", 'x.s01e02.uncut.mkv'),
            ('a kept video of the code has its own value',
             ('shows/x/x.s01e02.mkv', new), UNCUT_RULE, ('x.s01e02.mkv',),
             "  x.s01e02.mkv: 'AAAAAAA3'\n", 'x.s01e02.uncut.mkv'),
            ('a kept video with its own value gets a wider number',
             ('shows/x/x.s01e02.mkv', new, 'in/f1/x.s01e100.mkv'),
             UNCUT_RULE, ('x.s01e02.mkv',),
             "  x.s01e02.mkv: 'AAAAAAA3'\n", 'x.s01e002.uncut.mkv'),
            ('2 kept videos have the code',
             ('shows/x/x.s01e02.mkv', 'shows/x/x.s01e02.old.mkv', new),
             UNCUT_RULE, ('x.s01e02.mkv', 'x.s01e02.old.mkv'), '',
             'x.s01e02.uncut.mkv'),
            ('a kept and a removed video have the code',
             ('shows/x/x.s01e02.mkv', 'shows/x/x.s01e02.old.mkv', new),
             old_rule + UNCUT_RULE, ('x.s01e02.mkv',), '',
             'x.s01e02.uncut.mkv'),
            ('a rule renumbers a library video beside a kept video',
             ('shows/x/x.s01e02.mkv', 'shows/x/x.s01e05.mkv'),
             f"{SECOND_RULE}label = 'uncut'\n", ('x.s01e02.mkv',), '',
             'x.s01e02.uncut.mkv'),
            ('a new video beside a renamed video of a kept code',
             ('shows/x/Show.X.S01E02-GRP.mkv', new),
             LIBRARY_RULE + UNCUT_RULE, ('s01e02',), '',
             'x.s01e02.uncut.mkv'),
            ('a file in extras has the name of the kept video',
             ('shows/x/s01/x.s01e02.mkv', 'shows/x/extras/x.s01e02.mkv', new),
             UNCUT_RULE, ('x.s01e02.mkv',), '', 'x.s01e02.uncut.mkv'),
            ('a file in extras has the wider name of the kept video',
             ('shows/x/s01/x.s01e02.mkv', 'shows/x/extras/x.s01e002.mkv', new,
              'in/f1/x.s01e100.mkv'),
             seasons_rule, ('x.s01e02.mkv',), '', 'x.s01e002.uncut.mkv'),
        ):  # fmt: skip
            with t.subTest(name):
                inputs = code_value_inputs(
                    t.base / name, files, kept=kept, more=more, values=values
                )
                out = t.base / name / 'plan'

                with t.assertRaises(ValueError) as caught:
                    write_plan(**inputs, verified_on='2001-02-03', out=out)

                t.assertIn(
                    f'kept entries cover new files: {covered}; '
                    'folder shows/x: crc32 s01e02',
                    str(caught.exception),
                )
                t.assertFalse(out.exists())

    def test_code_key_answers(t) -> None:
        def block(key: str, group: str = 'A') -> str:
            return f'  {key}:\n    source: x\n    group: {group}\n'

        def values(*pairs: tuple[str, int]) -> str:
            lines = [f"  {key}: 'AAAAAAA{digit}'\n" for key, digit in pairs]
            return ''.join(
                ['crc32:\n', *lines, 'crc32_verified: 2001-01-01\n']
            )

        def both(key: str) -> str:
            return block(key) + values((key, 1))

        shared = (
            'a removed video of the same episode',
            '2 copies of 1 episode',
            'a number after the code',
            'another code form of the same episode',
        )
        old = 'x.s01e0{}.old.mkv'
        two, pair = 'X.S01E02-GRP.mkv', 'X.S01E02E03-GRP.mkv'
        held = '    episodes: s01e02-s01e03\n'
        both_kept = '  x.s01e02.grp.mkv:\n' + both('s01e02')
        both_exact = (
            block('x.s01e02.grp.copy1.mkv')
            + block('x.s01e02.grp.copy2.mkv', 'B')
            + held
            + values(
                ('x.s01e02.grp.copy1.mkv', 1), ('x.s01e02.grp.copy2.mkv', 2)
            )
        )
        for label, info, kept, videos, expected, valueless, lost in (
            ('a key of 2 episodes, a video of each', both('s01e02e03'), '',
             (two, 'X.S01E03-GRP.mkv'),
             '  s01e02-s01e03:\n', 2,
             ('s01e02e03',)),
            ('a kept key of 2 episodes, a video of each', both('s01e02e03'),
             's01e02e03', (two, 'x.s01e03.mkv'),
             '  x.s01e02.grp.mkv:\n' + both('s01e02e03'), 1, ()),
            ('a removed video of the same episode', both('s01e02'), '',
             (two, old.format(2)), '  x.s01e02.grp.mkv:\n', 1, ('s01e02',)),
            ('a removed video beside a kept key', both('s01e02'), 's01e02',
             (two, old.format(2), 'x.s01e05.mkv'), both_kept, 1, ()),
            ('a video between the 2 episodes of a key', both('s01e01e05'), '',
             ('X.S01E03-GRP.mkv',), '  x.s01e03.grp.mkv:\n', 1,
             ('s01e01e05',)),
            ('a code key and a range key around it',
             block('s01e01e03') + block('s01e01-s01e03', 'B'), '', (two,),
             block('x.s01e02.grp.mkv', 'B'), 0, ('s01e01e03',)),
            ('2 keys of 1 same episode',
             block('s01e02') + block('s01e02e03', 'B')
             + values(('s01e02', 1), ('s01e02e03', 2)), '', (two, pair),
             both_exact, 0, ()),
            ('2 keys of 1 same episode in the other order',
             block('s01e02e03', 'B') + block('s01e02')
             + values(('s01e02e03', 2), ('s01e02', 1)), '', (two, pair),
             both_exact, 0, ()),
            ('a kept video of the same episode', both('s01e02'), 's01e02',
             (two, 'x.s01e02.mkv'),
             '  x.s01e02.grp.copy1.mkv:\n' + both('s01e02'), 1, ()),
            ('2 copies of 1 episode', both('s01e02'), '',
             (two, 'X.S01E02-OLD.mkv'),
             '  x.s01e02.grp.copy1.mkv:\n  x.s01e02.old.copy2.mkv:\n', 2,
             ('s01e02',)),
            ('a key of 3 episodes', both('s01e01e02e03'), '',
             ('X.S01E01E02E03-GRP.mkv',),
             block('x.s01e01.grp.mkv') + '    episodes: s01e01-s01e03\n'
             + values(('x.s01e01.grp.mkv', 1)), 0, ()),
            ('a key of 3 episodes, a video of 2', both('s01e01e02e03'), '',
             (pair,), '  x.s01e02.grp.mkv:\n' + held, 1, ('s01e01e02e03',)),
            ('a video with a range in its name', both('s01e02'), '',
             ('X.S01E02-E03-GRP.mkv',), '  x.s01e02.grp.mkv:\n' + held, 1,
             ('s01e02',)),
            ('a key of 1 episode of 2 videos', both('s01e02'), '',
             (pair, 'X.S01E03-GRP.mkv'),
             f'  x.s01e02.grp.mkv:\n{held}  x.s01e03.grp.mkv:\n', 2,
             ('s01e02',)),
            ('2 removed videos of 1 episode',
             block('s01e01') + both('s01e02'), '',
             ('X.S01E01-GRP.mkv', old.format(2), 'x.s01e02.b.old.mkv'),
             block('x.s01e01.grp.mkv'), 0, ()),
            ('a number after the code', both('s01e02'), '',
             ('X.S01E02-720.mkv', two),
             '  x.s01e02.720.copy1.mkv:\n  x.s01e02.grp.copy2.mkv:\n', 2,
             ('s01e02',)),
            ('another code form of the same episode', both('s01e02'), '',
             ('X.1x02.NEW.mkv', two),
             '  x.s01e02.grp.copy2.mkv:\n  x.s01e02.new.copy1.mkv:\n', 2,
             ('s01e02',)),
            ('another code form alone', both('s01e02'), '',
             ('X.1x02.NEW.mkv',), both('x.s01e02.new.mkv'), 0, ()),
            ('a CRC32 value under a range key',
             block('s01e02') + values(('s01e01-s01e03', 1)), '', (two,),
             block('x.s01e02.grp.mkv'), 0, ('s01e01-s01e03',)),
            ('a kept video of 1 episode of a key', both('s01e02e03'), '',
             (pair, 'x.s01e02.mkv'), block('x.s01e02.grp.copy1.mkv') + held
             + values(('x.s01e02.grp.copy1.mkv', 1)), 0, ()),
        ):  # fmt: skip
            with t.subTest(label):
                keep = f"kept_entries = ['{kept}']\n" if kept else ''
                catalog = KEPT_CATALOG.replace(
                    "kept_entries = ['s01e02']\n", keep
                ).replace('/Show\\.X\\.S01E01-GRP', '/X')
                removed = (
                    "\n[[rule]]\nmatch = 'old\\.mkv\\Z'\naction = 'remove'\n"
                )
                base = t.base / label.replace(' ', '-')
                files = tuple(f'shows/x/{name}' for name in videos)
                inputs = inputs_of(
                    base,
                    f'files:\n{info}',
                    removed + catalog,
                    ('shows/x/INFO.yaml', *files),
                )

                ret = write_plan(
                    **inputs, verified_on='2001-02-03', out=base / 'plan'
                )
                check = check_plan(
                    inputs['listing'],
                    base / 'plan/plan.tsv',
                    catalog=inputs['catalog'],
                )

                new = base / 'plan/preview/shows/x/INFO.yaml'
                t.assertEqual(new.read_text(), f'files:\n{expected}')
                placed = tuple(path for path in files if 'old.mkv' not in path)
                refused = placed if label in shared else ()
                t.assertEqual(
                    carry_notes(ret.notes),
                    dropped_notes(valueless, lost, refused),
                )
                t.assertEqual(check.problems, [])

    def test_ruled_numbers(t) -> None:
        number = 'season = 1\nepisode = 2\n'
        pattern = "season = 1\npattern = 'Ep(?P<episode>[0-9]+)'\n"
        crc32 = "crc32:\n  {}: 'AAAAAAA1'\ncrc32_verified: 2001-01-01\n"
        named = 'X.S01E02-GRP.mkv'
        for folder, key, videos, keys, taken in (
            ('no number in a name', 's01e02', ('X.Pilot.mkv', named), number,
             [None, None]),
            ('a code in brackets', 's01e02', ('X.[S01E02].mkv', named), number,
             [None, None]),
            ('another number', 's01e02', ('X.Ep02.DD5.1x264.mkv', named),
             pattern, [None, None]),
            ('another number alone', 's01e264', ('X.Ep02.DD5.1x264.mkv',),
             number, [None]),
            ('a range key', 's01e01-s01e03', ('X.Pilot.mkv', named), number,
             [None, None]),
            ('the number of the name', 's01e02', (named,), number, ['576p']),
            ('the season of the name', 's01e02', (named,), 'season = 1\n',
             ['576p']),
            ('1 episode of 2 of the rule', 's01e02', (named,),
             'episode_count = 2\n', [None]),
        ):  # fmt: skip
            with t.subTest(f'the rule number beside {folder}'):
                rule = (
                    f"[[rule]]\nmatch = '^shows/x/{re.escape(videos[0])}'\n"
                    f"show = 'x'\nregular_seasons = 1\n{keys}\n"
                )
                files = tuple(f'shows/x/{name}' for name in videos)
                info = info_of(entry(key, '576p'), crc32=crc32.format(key))
                inputs = inputs_of(
                    t.base / folder,
                    info,
                    rule + PLAIN_CATALOG,
                    ('shows/x/INFO.yaml', *files),
                )

                new, problems = plan_of(inputs, 'shows/x')

                values = [
                    held.get('resolution') for held in new.attributes.values()
                ]
                t.assertEqual(values, taken)
                t.assertEqual(
                    [*new.crc32.values()],
                    ['AAAAAAA1'] if taken == ['576p'] else [],
                )
                t.assertEqual(problems, [])

    def test_held_keys(t) -> None:
        number = 'season = 1\nepisode = {}\n'
        wide = {'s01e01-s01e03': '576p', 's01': '480p'}
        for name, video, keys, held, taken in (
            ('the range key before the folder key', 'X.S01E02-GRP.mkv',
             number.format(2), wide, '576p'),
            ('no folder key beside the range key of another number',
             'X.S01E02-GRP.mkv', number.format(7), wide, None),
            ('no folder key beside the range key of the season',
             'X.S01E02-GRP.mkv', 'season = 3\n',
             {'s01-s02': '576p', 's01': '480p'}, None),
            ('no folder key beside the range key of 2 episodes',
             'X.S01E02-GRP.mkv', 'episode_count = 2\n', wide, None),
            ('no folder key beside the range key of the rule',
             'X.Pilot.mkv', number.format(2), wide, None),
            ('no folder key beside the code key of the rule', 'X.Pilot.mkv',
             number.format(2), {'s01e02': '576p', 's01': '480p'}, None),
            ('the folder key alone beside another number',
             'X.S01E02-GRP.mkv', number.format(7), {'s01': '480p'}, '480p'),
        ):  # fmt: skip
            with t.subTest(name):
                rule = (
                    "[[rule]]\nmatch = '^shows/x/s01/'\nshow = 'x'\n"
                    f'regular_seasons = 1\n{keys}\n'
                )
                inputs = inputs_of(
                    t.base / name.replace(' ', '-'),
                    info_of(*(entry(*pair) for pair in held.items())),
                    rule + PLAIN_CATALOG,
                    ('shows/x/INFO.yaml', f'shows/x/s01/{video}'),
                )

                new, problems = plan_of(inputs, 'shows/x')

                values = [
                    values.get('resolution')
                    for values in new.attributes.values()
                ]
                t.assertEqual(values, [taken])
                t.assertEqual(problems, [])

    def test_kept_rule_number(t) -> None:
        rule = (
            "[[rule]]\nmatch = '^shows/x/x.s01e02.grp'\naction = 'keep'\n"
            'season = 1\nepisode = 7\n\n'
        )
        inputs = inputs_of(
            t.base / 'k',
            info_of(entry('s01e02', '576p')),
            rule + PLAIN_CATALOG,
            (
                'shows/x/INFO.yaml',
                'shows/x/x.s01e02.grp.mkv',
                'shows/x/X.S01E05-GRP.mkv',
            ),
        )

        with t.assertRaises(ValueError) as caught:
            plan_of(inputs, 'shows/x')

        t.assertIn(
            'kept videos without kept entries: shows/x/x.s01e02.grp.mkv',
            str(caught.exception),
        )
        t.assertIn('kept_entries = ["s01e02"]', caught.exception.__notes__)

    def test_wide_key_note(t) -> None:
        copies = ('shows/x/x.s01e01.one.mkv', 'shows/x/x.s01e01.two.mkv')
        rule = (
            "\n[[rule]]\nmatch = '^shows/x/x\\.s01e01\\.{}'\nshow = 'x'\n"
            "regular_seasons = 1\ntitle = 'y'\nlabel = '{}'\n"
            "ruling = 'both'\n{}"
        )
        ruling = (
            "\n[[ruling]]\nid = 'both'\ncase = 'c'\noptions = ['a']\n"
            "recommendation = 'a'\noutcome = 'a'\n"
        )
        range_note = (
            'note: no value of s01e01-s01e02 of shows/x/INFO.yaml goes to '
            f'{", ".join(copies)}: {UNTAKEN}; {WAY_OUT}'
        )
        value = "edition = 'z'\n"
        for label, folder, key, rule_key, expected in (
            ('a code key beside entries with a value', 'v', 's01e01', value,
             dropped_notes(0, ('s01e01',), copies)),
            ('a code key beside entries without a value', 'n', 's01e01', '',
             dropped_notes(2, ('s01e01',), copies)),
            ('a range key', 'r', 's01e01-s01e02', value, [range_note]),
        ):  # fmt: skip
            with t.subTest(f'1 line names {label}'):
                catalog = (
                    KEPT_VIDEO_CATALOG.format(action='remove').partition(
                        "\n[[rule]]\nmatch = '^shows/'"
                    )[0]
                    + rule.format('one', 'extended', rule_key)
                    + rule.format('two', 'remastered', rule_key)
                    + ruling
                )
                info = info_of(entry(key, '480p'), crc32='')
                inputs = inputs_of(
                    t.base / folder,
                    info,
                    catalog,
                    ('shows/x/INFO.yaml', *copies),
                )

                ret = write_plan(
                    **inputs,
                    verified_on='2001-02-03',
                    out=t.base / folder / 'plan',
                )

                t.assertEqual(ret.notes, expected)

        with t.subTest('1 line names the range key of a video of 2 numbers'):
            number = "[[rule]]\nmatch = 'e02'\nshow = 'x'\n{}\n".format(
                'regular_seasons = 1\nepisode = 7\n'
            )
            inputs = inputs_of(
                t.base / 't',
                info_of(entry('s01e01-s01e03', '480p'), crc32=''),
                number + PLAIN_CATALOG,
                SHOW_FILES[::2],
            )

            ret = write_plan(
                **inputs, verified_on='2001-02-03', out=t.base / 't/plan'
            )

            t.assertEqual(
                ret.notes,
                [
                    (
                        f'{dropped_notes(1, ())[0]}; no value of '
                        's01e01-s01e03 of shows/x/INFO.yaml goes to '
                        f'{SHOW_FILES[2]}: {UNTAKEN}; {WAY_OUT}'
                    )
                ],
            )

        with t.subTest('1 line names the wider key of a shared code key'):
            files = (
                'shows/x/s01/X.S01E02-GRP.mkv',
                'shows/x/s01/x.s01e02.old.mkv',
            )
            removed = "[[rule]]\nmatch = 'old\\.mkv\\Z'\naction = 'remove'\n"
            info = info_of(
                entry('s01', '480p'), entry('s01e02', '576p'), crc32=''
            )
            inputs = inputs_of(
                t.base / 'w',
                info,
                removed + PLAIN_CATALOG,
                ('shows/x/INFO.yaml', *files),
            )

            ret = write_plan(
                **inputs, verified_on='2001-02-03', out=t.base / 'w/plan'
            )

            t.assertEqual(
                ret.notes,
                [
                    (
                        f'{VALUELESS}; plan drops the entry or the CRC32 '
                        'value of s01 of shows/x/INFO.yaml, which no placed '
                        'video takes; no value of s01e02 of shows/x/INFO.yaml '
                        f'goes to {files[0]}: {UNTAKEN}; {WAY_OUT}'
                    )
                ],
            )

    def test_key_ends(t) -> None:
        two, removed = 'X.S01E02-GRP.mkv', 'x.s01e02.old.mkv'
        wide, code = 's01e01-s01e03', 's01e02'
        for name, video, entries, crc32, named in (
            ('a range key without a video', two, ('s01e05-s01e09',), (),
             ['s01e05-s01e09']),
            ('a range key beside a code key', two, (code, wide), (), [wide]),
            ('a folder key beside a range key', f's01/{two}', (wide, 's01'),
             (), ['s01']),
            ('a folder key beside a code key', f's01/{two}', (code, 's01'),
             (), ['s01']),
            ('a key with a part letter', two, (code, 's01e02a'), ('s01e02a',),
             ['s01e02a']),
            ('a CRC32 value under a folder key', f's01/{two}', ('s01',),
             ('s01',), ['s01']),
            ('a CRC32 value under a range key', two, (wide,), (wide,),
             [wide]),
            ('a file name without a file', two, (code, 'gone.mkv'),
             ('gone.mkv',), ['gone.mkv']),
            ('the file name of a removed video', two, (code, removed),
             (removed,), []),
            ('the episode code of a removed video', 'X.S01E03-GRP.mkv',
             ('s01e03', code), (code,), []),
            ('a range key of a removed and a placed video',
             'X.S01E03-GRP.mkv', ('s01e03', wide), (), [wide]),
            ('the keys of a removed video and of a rule number',
             'X.Pilot-GRP.mkv', (code, wide), (code,), [code, wide]),
            ('5 keys', two, tuple(f's02e0{n}' for n in range(1, 6)), (),
             [f's02e0{n}' for n in range(1, 6)]),
            ('a key that the video takes', two, (code,), (code,), []),
        ):  # fmt: skip
            with t.subTest(f'the note on {name}'):
                base = t.base / name.replace(' ', '-')
                rule = (
                    "[[rule]]\nmatch = 'old\\.mkv\\Z'\naction = 'remove'\n"
                    "[[rule]]\nmatch = 'Pilot'\nshow = 'x'\n"
                    'regular_seasons = 1\nseason = 1\nepisode = 2\n'
                )
                files = (
                    'shows/x/INFO.yaml',
                    f'shows/x/{video}',
                    *([f'shows/x/{removed}'] if 'removed' in name else []),
                )
                info = info_of(
                    *(entry(key, '576p') for key in entries),
                    crc32=''.join(
                        [
                            'crc32:\n' if crc32 else '',
                            *(f"  {key}: 'AAAAAAA1'\n" for key in crc32),
                        ]
                    ),
                )
                inputs = inputs_of(base, info, rule + PLAIN_CATALOG, files)

                ret = write_plan(
                    **inputs, verified_on='2001-02-03', out=base / 'plan'
                )

                note = ''.join(ret.notes)
                found = [
                    part.partition(' of shows/x/INFO.yaml')[0].rpartition(
                        ' '
                    )[2]
                    for part in note.split(', ')
                        if ' of shows/x/INFO.yaml' in part
                ]  # fmt: skip
                t.assertEqual(found, named, note)

        with t.subTest('the note names a key beside a kept entry'):
            name = 'Show.X.S01E01-GRP.mkv'
            inputs = inputs_of(
                t.base / 'follows',
                info_of(
                    entry('s01e01', '576p'),
                    crc32=f"crc32:\n  {name}: 'AAAAAAA1'\n",
                ),
                KEPT_CATALOG.replace("['s01e02']", f"['{name}']"),
                ('shows/x/INFO.yaml', f'shows/x/{name}'),
            )

            ret = write_plan(
                **inputs, verified_on='2001-02-03', out=t.base / 'follows/plan'
            )

            t.assertIn(
                'value of s01e01 of shows/x/INFO.yaml, which no placed video',
                ''.join(ret.notes),
            )

    def test_kept_dates(t) -> None:
        files = (
            'shows/x/INFO.yaml',
            'shows/x/Show.X.S01E01-GRP.mkv',
            'shows/x/s01/Show.X.S01E02.Second.mkv',
        )
        info = (
            'files:\n  s01e02:\n    group: OLD\n'
            "crc32:\n  s01e02: '0A0B0C0D'\ncrc32_verified: 2001-02-30\n"
        )

        with t.subTest('a kept value with a date outside the calendar stops'):
            inputs = inputs_of(t.base / 'k1', info, KEPT_CATALOG, files)
            out = t.base / 'k1/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'crc32_verified 2001-02-30 of shows/x/INFO.yaml: no date of '
                'the calendar; correct the line in the old file and its copy, '
                'then scan the drive again',
            )
            t.assertFalse(out.exists())

    def test_long_old_values(t) -> None:
        long = 'x' * 301

        with t.subTest('a rule key over a long old value passes'):
            info = info_of(
                entry('x.s01e01.mkv', '480p', group=long),
                entry('x.s01e02.mkv', '576p'),
                entry('x.s01e03.mkv', '720p'),
            )
            catalog = PLAIN_CATALOG.replace(
                "title = 'x'", "title = 'x'\ngroup = 'GRP'"
            )
            inputs = inputs_of(t.base / 'l1', info, catalog)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertNotIn(long, str(new.attributes))
            t.assertEqual(problems, [])

        with t.subTest('a stream row over a long old value passes'):
            info = info_of(
                entry('x.s01e01.mkv', '480p', audio=long),
                entry('x.s01e02.mkv', '576p'),
                entry('x.s01e03.mkv', '720p'),
            )
            rows = {'streams': f'shows/x/x.s01e01.mkv{STREAM_ROW}'}
            inputs = inputs_of(t.base / 'l2', info, PLAIN_CATALOG, rows=rows)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertNotIn(long, str(new.attributes))
            t.assertEqual(problems, [])

    def test_crc32_dates(t) -> None:
        tagged = 'x.s01e02.[BBBBBBBB].mkv'
        files = (*SHOW_FILES[:2], f'shows/x/{tagged}', SHOW_FILES[3])
        info = OLD_INFO.replace('x.s01e02.mkv', f"'{tagged}'")

        with t.subTest('a test of this run beside carried values'):
            new_file = 'shows/x/x.s01e04.[BBBBBBBB].mkv'
            rows = {'crc32': f'{new_file}\t1\tBBBBBBBB\tBBBBBBBB\tok\n'}
            inputs = inputs_of(
                t.base / 'o1',
                OLD_INFO,
                PLAIN_CATALOG,
                (*SHOW_FILES, new_file),
                rows,
            )

            new, problems = plan_of(inputs, 'shows/x')
            report = inputs['catalog'].parent / 'plan/DISAGREEMENTS.txt'

            t.assertEqual(len(new.crc32), 4)
            t.assertEqual(new.verified_on, '2001-01-01')
            t.assertEqual(problems, [])
            t.assertIn(
                '\n\nCRC32 TEST DATES\n\n'
                'These INFO.yaml files hold CRC32 values of more than one '
                'test date.\nEach file holds the oldest date, or no date '
                'when a value has none.\n\nfile: shows/x/INFO.yaml\n'
                'date: 2001-01-01\nother date: 2001-02-03, values: 1\n',
                report.read_text(),
            )

        with t.subTest('the plan without a --crc32 line passes'):
            inputs = inputs_of(t.base / 'o1b', info, PLAIN_CATALOG, files)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(len(new.crc32), 3)
            t.assertEqual(new.verified_on, '2001-01-01')
            t.assertEqual(problems, [])

        with t.subTest('a carried date beside a failed test stops'):
            line = f'shows/x/{tagged}\t1\tBBBBBBBB\tCCCCCCCC\tmismatch\n'
            rows = {'crc32': line}
            inputs = inputs_of(t.base / 'o2', info, PLAIN_CATALOG, files, rows)
            out = t.base / 'o2/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'CRC32 test of this run of x.s01e02.mkv in shows/x/INFO.yaml '
                'fails the value of its name or reads another value than its '
                'old value, and the file holds a carried CRC32 value',
            )
            t.assertFalse(out.exists())

        with t.subTest('a failed line of an untagged name stops'):
            line = 'shows/x/x.s01e02.mkv\t1\tAAAAAAA2\tCCCCCCC2\tmismatch\n'
            inputs = inputs_of(
                t.base / 'u1',
                OLD_INFO,
                PLAIN_CATALOG,
                SHOW_FILES,
                {'crc32': line},
            )
            out = t.base / 'u1/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'CRC32 test of this run of x.s01e02.mkv in shows/x/INFO.yaml '
                'fails the value of its name or reads another value than its '
                'old value, and the file holds a carried CRC32 value',
            )
            t.assertFalse(out.exists())

        with t.subTest('passed lines of untagged names give the run date'):
            lines = ''.join(
                f'shows/x/x.s01e0{n}.mkv\t1\tAAAAAAA{n}\tAAAAAAA{n}\tok\n'
                for n in (1, 2, 3)
            )
            inputs = inputs_of(
                t.base / 'u2',
                OLD_INFO,
                PLAIN_CATALOG,
                SHOW_FILES,
                {'crc32': lines},
            )

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.crc32,
                {
                    'x.s01e01.x.mkv': 'AAAAAAA1',
                    'x.s01e02.mkv': 'AAAAAAA2',
                    'x.s01e03.mkv': 'AAAAAAA3',
                },
            )
            t.assertEqual(new.verified_on, '2001-02-03')
            t.assertEqual(problems, [])

        with t.subTest('a line of an untagged name without an old value'):
            line = 'shows/x/x.s01e02.mkv\t1\tAAAAAAA2\tCCCCCCC2\tmismatch\n'
            no_values = info_of(entry('x.s01e01.mkv', '480p'), crc32='')
            inputs = inputs_of(
                t.base / 'u3',
                no_values,
                PLAIN_CATALOG,
                SHOW_FILES,
                {'crc32': line},
            )

            new, _ = plan_of(inputs, 'shows/x')

            t.assertEqual(new.crc32, {})

        with t.subTest('a value without a date beside a carried date'):
            names = [f'x.s01e0{n}.[AAAAAAA{n}].mkv' for n in (1, 2, 3)]
            paths = [f'shows/x/{name}' for name in names]
            old = info_of(
                *(entry(f"'{name}'", '480p') for name in names),
                crc32=(
                    f"crc32:\n  '{names[0]}': 'AAAAAAA1'\n"
                    f"  '{names[2]}': 'AAAAAAA3'\ncrc32_verified: 2001-01-01\n"
                ),
            )
            tagged_files = ('shows/x/INFO.yaml', *paths)
            inputs = inputs_of(t.base / 'o4', old, PLAIN_CATALOG, tagged_files)

            new, problems = plan_of(inputs, 'shows/x')
            report = inputs['catalog'].parent / 'plan/DISAGREEMENTS.txt'

            t.assertEqual(len(new.crc32), 3)
            t.assertEqual(new.verified_on, '')
            t.assertEqual(problems, [])
            t.assertIn(
                'file: shows/x/INFO.yaml\ndate: no date\n'
                'other date: 2001-01-01, values: 2\n',
                report.read_text(),
            )

        with t.subTest('the plan with a test of each video passes'):
            rows = {
                'crc32': ''.join(
                    f'{path}\t1\tAAAAAAA{n}\tAAAAAAA{n}\tok\n'
                    for n, path in enumerate(paths, 1)
                )
            }
            inputs = inputs_of(
                t.base / 'o5', old, PLAIN_CATALOG, tagged_files, rows
            )

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(len(new.crc32), 3)
            t.assertEqual(new.verified_on, '2001-02-03')
            t.assertEqual(problems, [])

        with t.subTest('a carried value without a date beside a test'):
            undated = info_of(
                entry('x.s01e01.mkv', '480p'),
                crc32="crc32:\n  x.s01e01.mkv: 'AAAAAAA1'\n",
            )
            line = f'shows/x/{tagged}\t1\tBBBBBBBB\tBBBBBBBB\tok\n'
            tested = {'crc32': line}
            inputs = inputs_of(
                t.base / 'o7', undated, PLAIN_CATALOG, files, tested
            )

            new, problems = plan_of(inputs, 'shows/x')
            report = inputs['catalog'].parent / 'plan/DISAGREEMENTS.txt'

            t.assertEqual(len(new.crc32), 2)
            t.assertEqual(new.verified_on, '')
            t.assertEqual(problems, [])
            t.assertIn(
                'file: shows/x/INFO.yaml\ndate: no date\n'
                'other date: 2001-02-03, values: 1\n',
                report.read_text(),
            )

        with t.subTest('the undated plan without a --crc32 line passes'):
            inputs = inputs_of(t.base / 'o7b', undated, PLAIN_CATALOG, files)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(len(new.crc32), 2)
            t.assertEqual(new.verified_on, '')
            t.assertEqual(problems, [])

        with t.subTest('a test beside no old value takes the date of the run'):
            no_values = info_of(entry('x.s01e01.mkv', '480p'), crc32='')
            inputs = inputs_of(
                t.base / 'o8', no_values, PLAIN_CATALOG, files, tested
            )

            new, problems = plan_of(inputs, 'shows/x')
            report = inputs['catalog'].parent / 'plan/DISAGREEMENTS.txt'

            t.assertEqual(len(new.crc32), 1)
            t.assertEqual(new.verified_on, '2001-02-03')
            t.assertEqual(problems, [])
            t.assertNotIn('CRC32 TEST DATES', report.read_text())

        with t.subTest('the carried dates of two old files'):
            merged = (
                'shows/x/INFO.yaml',
                'shows/x/x.s01e01.mkv',
                'shows/y/INFO.yaml',
                'shows/y/x.s01e02.mkv',
            )
            catalog = PLAIN_CATALOG + MERGE_RULES
            first, second = (
                info_of(
                    entry(f'x.s01e0{n}.mkv', '480p'),
                    crc32=(
                        f"crc32:\n  x.s01e0{n}.mkv: 'AAAAAAA{n}'\n"
                        f'crc32_verified: 2001-01-0{n}\n'
                    ),
                )
                for n in (1, 2)
            )
            inputs = inputs_of(t.base / 'o6', first, catalog, merged)
            copy = inputs['texts'] / 'shows/y/INFO.yaml'
            copy.parent.mkdir()
            copy.write_text(second)

            new, problems = plan_of(inputs, 'shows/x')
            report = inputs['catalog'].parent / 'plan/DISAGREEMENTS.txt'

            t.assertEqual(len(new.crc32), 2)
            t.assertEqual(new.verified_on, '2001-01-01')
            t.assertEqual(problems, [])
            t.assertIn(
                'file: shows/x/INFO.yaml\ndate: 2001-01-01\n'
                'other date: 2001-01-02, values: 1\n',
                report.read_text(),
            )

        with t.subTest('the kept dates of two old files'):
            files = (
                'shows/x/INFO.yaml',
                'shows/x/s01/x.s01e02.mkv',
                'shows/y/INFO.yaml',
                'shows/y/x.s01e01.mkv',
            )
            first, second = (
                f'files:\n  {key}:\n    group: GRP\n'
                f"crc32:\n  {key}: '0000000{n}'\n"
                f'crc32_verified: 2001-01-0{n}\n'
                for n, key in ((1, 's01e02'), (2, 'x.s01e01.mkv'))
            )
            inputs = inputs_of(t.base / 'k6', first, KEPT_MOVE_CATALOG, files)
            copy = inputs['texts'] / 'shows/y/INFO.yaml'
            copy.parent.mkdir()
            copy.write_text(second)

            new, problems = plan_of(inputs, 'shows/x')
            report = inputs['catalog'].parent / 'plan/DISAGREEMENTS.txt'

            t.assertEqual(len(new.crc32), 2)
            t.assertEqual(new.verified_on, '2001-01-01')
            t.assertEqual(problems, [])
            t.assertIn(
                'file: shows/x/INFO.yaml\ndate: 2001-01-01\n'
                'other date: 2001-01-02, values: 1\n',
                report.read_text(),
            )

        with t.subTest('carried pairs of one date keep the date line'):
            inputs = inputs_of(t.base / 'o3', OLD_INFO, PLAIN_CATALOG)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(len(new.crc32), 3)
            t.assertEqual(new.verified_on, '2001-01-01')
            t.assertEqual(problems, [])

    def test_file_keys(t) -> None:
        show_files = ('shows/x/INFO.yaml', 'shows/x/x.s01e01.mkv')
        show_info = (
            'show: x\ntmdb: 1001\nfiles:\n  x.s01e01.mkv:\n    group: GRP\n'
            "crc32:\n  x.s01e01.mkv: 'AAAAAAA1'\ncrc32_verified: 2001-01-01\n"
        )
        film_info = (
            'show: x\ncollection: x\norder: 090.0\ntmdb: 1001\n'
            'files:\n  x.2001.mkv:\n    group: GRP\n'
        )

        with t.subTest('the TMDb id carries'):
            inputs = inputs_of(
                t.base / 't1', show_info, PLAIN_CATALOG, show_files
            )

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(new.tmdb, 1001)
            t.assertEqual(problems, [])

        with t.subTest('the test date carries with its pairs'):
            inputs = inputs_of(
                t.base / 't2', show_info, PLAIN_CATALOG, show_files
            )

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(new.crc32, {'x.s01e01.x.mkv': 'AAAAAAA1'})
            t.assertEqual(new.verified_on, '2001-01-01')
            t.assertEqual(problems, [])

        with t.subTest('the show of a show folder drops'):
            inputs = inputs_of(
                t.base / 't3', show_info, PLAIN_CATALOG, show_files
            )

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(new.show, '')
            t.assertEqual(problems, [])

        with t.subTest('a renamed film keeps the show, collection, order'):
            catalog = FILM_CATALOG.replace("'x.2001'", "'y.2001'")
            inputs = inputs_of(t.base / 't4', film_info, catalog, FILM_FILES)

            new, problems = plan_of(inputs, 'movies/y.2001')

            t.assertEqual(
                (new.show, new.collection, new.order), ('x', 'x', '090.0')
            )
            t.assertEqual(problems, [])

        with t.subTest('a rule key wins over the old value'):
            catalog = FILM_CATALOG + "collection = 'y'\n"
            inputs = inputs_of(t.base / 't5', film_info, catalog, FILM_FILES)

            new, problems = plan_of(inputs, 'movies/y/x.2001')

            t.assertEqual(
                (new.show, new.collection, new.order), ('x', 'y', '090.0')
            )
            t.assertEqual(problems, [])

        with t.subTest('a film that moves into a show takes no old key'):
            catalog = FILM_CATALOG.replace(
                "movie = 'x.2001'\n",
                "show = 'x'\nregular_seasons = 1\nseason = 0\nepisode = 900\n"
                "title = 'x'\nfilm_folder = 's01.x.2001'\n",
            )
            inputs = inputs_of(t.base / 't6', film_info, catalog, FILM_FILES)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual((new.show, new.collection, new.order), ('', '', ''))
            t.assertEqual(problems, [])

        with t.subTest('a film with kept entries keeps the old keys'):
            catalog = FILM_CATALOG.replace("'x.2001'", "'y.2001'").replace(
                "action = 'remove'\n",
                "action = 'remove'\nkept_entries = ['x.2001.mkv']\n",
            )
            inputs = inputs_of(t.base / 't7', film_info, catalog, FILM_FILES)

            new, problems = plan_of(inputs, 'movies/y.2001')

            t.assertEqual(
                (new.show, new.collection, new.order), ('x', 'x', '090.0')
            )
            t.assertEqual(problems, [])

        two_films = (
            *FILM_FILES,
            'movies/z.2001/INFO.yaml',
            'movies/z.2001/z.2001.mkv',
        )
        labelled = FILM_CATALOG.replace(
            "movie = 'x.2001'\n", "movie = 'x.2001'\nlabel = 'en'\n"
        ) + (
            "\n[[rule]]\nmatch = '^movies/z\\.2001/INFO\\.yaml\\Z'\n"
            "action = 'remove'\n\n[[rule]]\nmatch = '^movies/z\\.2001/'\n"
            "movie = 'x.2001'\nlabel = 'ja'\n"
        )
        for number, (name, other, sets) in enumerate((
            ('two films with two sets of film keys stop',
             ('show: y\ncollection: y\norder: 091.0\ntmdb: 1001\n'
              'files:\n  z.2001.mkv:\n    group: GRP\n'),
             ('x, x, 090.0 of movies/x.2001/x.2001.mkv',
              'y, y, 091.0 of movies/z.2001/z.2001.mkv')),
            ('a film without film keys beside one with them stops',
             'tmdb: 1001\nfiles:\n  z.2001.mkv:\n    group: GRP\n',
             ('none, none, none of movies/z.2001/z.2001.mkv',
              'x, x, 090.0 of movies/x.2001/x.2001.mkv')),
        )):  # fmt: skip
            with t.subTest(name):
                base = t.base / f'f{number}'
                inputs = inputs_of(base, film_info, labelled, two_films)
                copy = inputs['texts'] / 'movies/z.2001/INFO.yaml'
                copy.parent.mkdir()
                copy.write_text(other)
                out = base / 'plan'

                with t.assertRaises(ValueError) as caught:
                    write_plan(**inputs, verified_on='2001-02-03', out=out)

                t.assertEqual(
                    str(caught.exception),
                    'two sets of show, collection, order for '
                    f'movies/x.2001/INFO.yaml: {"; ".join(sets)}; correct the '
                    'rules, or each old file and its copy, '
                    'then scan the drive again',
                )
                t.assertFalse(out.exists())

        with t.subTest('a film without an old file joins the old set'):
            catalog = FILM_CATALOG.replace(
                "movie = 'x.2001'\n", "movie = 'x.2001'\nlabel = 'en'\n"
            ) + (
                "\n[[rule]]\nmatch = '^New/'\nmovie = 'x.2001'\nlabel = 'ja'\n"
            )
            files = (*FILM_FILES, 'New/x.2001.mkv')
            inputs = inputs_of(t.base / 'j1', film_info, catalog, files)

            new, problems = plan_of(inputs, 'movies/x.2001')

            t.assertEqual(
                (new.show, new.collection, new.order), ('x', 'x', '090.0')
            )
            t.assertEqual(problems, [])

        with t.subTest('a carried show over the value limit stops'):
            info = film_info.replace('show: x', f'show: {"x" * 301}')
            inputs = inputs_of(t.base / 't8', info, FILM_CATALOG, FILM_FILES)
            out = t.base / 't8/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'show of movies/x.2001/INFO.yaml over 300 characters: shorten '
                'the line in the old file and its copy, '
                'then scan the drive again',
            )
            t.assertFalse(out.exists())

        with t.subTest('a carried order without a collection stops'):
            info = film_info.replace('collection: x\n', '')
            inputs = inputs_of(t.base / 't9', info, FILM_CATALOG, FILM_FILES)
            out = t.base / 't9/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'order 090.0 of movies/x.2001/INFO.yaml without a collection: '
                'a new INFO.yaml cannot hold it; take the line out of the old '
                'file and its copy, '
                'then scan the drive again',
            )
            t.assertFalse(out.exists())

    def test_crc32_values(t) -> None:
        with t.subTest('a placed video takes its old value and date'):
            inputs = inputs_of(t.base / 'a', OLD_INFO, PLAIN_CATALOG)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.crc32,
                {
                    'x.s01e01.x.mkv': 'AAAAAAA1',
                    'x.s01e02.mkv': 'AAAAAAA2',
                    'x.s01e03.mkv': 'AAAAAAA3',
                },
            )
            t.assertEqual(new.verified_on, '2001-01-01')
            t.assertEqual(problems, [])

        with t.subTest('two videos of one old CRC32 key stop the plan'):
            files = (
                'shows/x/INFO.yaml',
                'shows/x/a/x.s01e01.mkv',
                'shows/x/b/x.s01e01.mkv',
                'shows/x/x.s01e02.mkv',
            )
            inputs = inputs_of(t.base / 'p', info_of(), PLAIN_CATALOG, files)
            out = t.base / 'p/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'old key x.s01e01.mkv of shows/x/INFO.yaml names more than '
                'one file: shows/x/a/x.s01e01.mkv, shows/x/b/x.s01e01.mkv',
            )
            t.assertFalse(out.exists())

        with t.subTest('an old date outside the calendar stops the plan'):
            info = OLD_INFO.replace('2001-01-01', '2001-13-01')
            inputs = inputs_of(t.base / 's', info, PLAIN_CATALOG)
            out = t.base / 's/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'crc32_verified 2001-13-01 of shows/x/INFO.yaml: no date of '
                'the calendar; correct the line in the old file and its copy, '
                'then scan the drive again',
            )
            t.assertFalse(out.exists())

        with t.subTest('a placed film takes its old value and date'):
            info = info_of(
                entry('x.2001.mkv', '480p'),
                crc32="crc32:\n  x.2001.mkv: 'AAAAAAA1'\n"
                'crc32_verified: 2001-01-01\n',
            )
            inputs = inputs_of(t.base / 'i', info, FILM_CATALOG, FILM_FILES)

            new, problems = plan_of(inputs, 'movies/x.2001')

            t.assertEqual(new.crc32, {'x.2001.mkv': 'AAAAAAA1'})
            t.assertEqual(new.verified_on, '2001-01-01')
            t.assertEqual(problems, [])

        with t.subTest('a tested value of the name wins over the old pair'):
            tagged = 'x.s01e02.[BBBBBBBB].mkv'
            files = (*SHOW_FILES[:2], f'shows/x/{tagged}', SHOW_FILES[3])
            info = info_of(
                crc32=f"crc32:\n  '{tagged}': 'AAAAAAA2'\n"
                'crc32_verified: 2001-01-01\n'
            )
            line = f'shows/x/{tagged}\t1\tBBBBBBBB\tBBBBBBBB\tok\n'
            rows = {'crc32': line}
            inputs = inputs_of(t.base / 'e', info, PLAIN_CATALOG, files, rows)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(new.crc32, {'x.s01e02.mkv': 'BBBBBBBB'})
            t.assertEqual(new.verified_on, '2001-02-03')
            t.assertEqual(problems, [])

    def test_old_file_stops(t) -> None:
        with t.subTest('a carried value over the value limit stops'):
            info = info_of(entry('x.s01e01.mkv', '480p', audio='x' * 301))
            inputs = inputs_of(t.base / 'long1', info, PLAIN_CATALOG)
            out = t.base / 'long1/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'audio of x.s01e01.mkv in shows/x/INFO.yaml over 300 '
                'characters: shorten the line in the old file and its copy, '
                'then scan the drive again',
            )
            t.assertFalse(out.exists())

        with t.subTest('a kept key that the old file lacks stops'):
            catalog = KEPT_CATALOG.replace("'s01e02'", "'s01e02\xa0'")
            inputs = inputs_of(t.base / 'lacks', OLD_INFO, catalog)
            out = t.base / 'lacks/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'no entry s01e02\\xa0 in shows/x/INFO.yaml; give '
                '"shows/x/INFO.yaml" the rule below, above each rule that '
                'fits it',
            )
            t.assertEqual(
                caught.exception.__notes__,
                [
                    '[[rule]]',
                    r'match = "^shows/x/INFO\\.yaml\\Z"',
                    'action = "remove"',
                    (
                        'kept_entries = ["x.s01e01.mkv", "x.s01e02.mkv", '
                        '"x.s01e03.mkv"]'
                    ),
                ],
            )
            t.assertFalse(out.exists())

        with t.subTest('an unreadable long line stops with its first part'):
            info = 'notes: ' + 'y' * 400 + '\n' + OLD_INFO
            inputs = inputs_of(t.base / 'notes', info, PLAIN_CATALOG)
            out = t.base / 'notes/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                "cannot read line 1 of shows/x/INFO.yaml: 'notes: "
                + 'y' * 293
                + "'...; correct the line in the old file and its copy, then "
                'scan the drive again',
            )
            t.assertFalse(out.exists())

        with t.subTest('2 letter cases of 1 episode code stop the plan'):
            info = info_of(entry('s01e02', '480p'), entry('S01E02', '576p'))
            inputs = inputs_of(t.base / 'twin', info, PLAIN_CATALOG)
            out = t.base / 'twin/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'keys s01e02 and S01E02 of shows/x/INFO.yaml name the same '
                'episodes: remove one of them in the old file and its copy, '
                'then scan the drive again',
            )
            t.assertFalse(out.exists())

        with t.subTest('an old INFO.yaml without a copy stops the plan'):
            inputs = inputs_of(t.base / 'n', OLD_INFO, PLAIN_CATALOG)
            copy = inputs['texts'] / 'shows/x/INFO.yaml'
            copy.unlink()
            out = t.base / 'n/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'no file shows/x/INFO.yaml, or no text copy of it: copy the '
                'file from the '
                'drive to that path below the folder of --texts, or scan '
                'the drive again when it does not hold the file',
            )
            t.assertFalse(out.exists())

        with t.subTest('an old INFO.yaml over the byte limit stops the plan'):
            value = 'x' * 1_048_576
            info = f'files:\n  x.s01e01.mkv:\n    group: {value}\n'
            inputs = inputs_of(t.base / 'h', info, PLAIN_CATALOG)
            out = t.base / 'h/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'old INFO.yaml over 1048576 bytes: shows/x/INFO.yaml; shorten '
                'the old file and its copy under the limit, '
                'then scan the drive again',
            )
            t.assertFalse(out.exists())

        with t.subTest('an old key that no new entry holds stops the plan'):
            info = info_of(
                entry('x.s01e01.mkv', '480p'),
                entry('x.s01e02.mkv', '576p', x='x'),
                entry('x.s01e03.mkv', '720p'),
            )
            inputs = inputs_of(t.base / 'k', info, PLAIN_CATALOG)
            out = t.base / 'k/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'key x of x.s01e02.mkv in shows/x/INFO.yaml: a new INFO.yaml '
                'cannot hold it; take the line out of the old file and its '
                'copy, then scan the drive again',
            )
            t.assertFalse(out.exists())

        with t.subTest('the stop names the range key of the old line'):
            info = info_of(
                entry('x.s01e01.mkv', '480p'),
                '  s01e02-s01e03:\n    x: x',
            )
            inputs = inputs_of(t.base / 'kr', info, PLAIN_CATALOG)
            out = t.base / 'kr/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'key x of s01e02-s01e03 in shows/x/INFO.yaml: a new '
                'INFO.yaml cannot hold it; take the line out of the old file '
                'and its copy, '
                'then scan the drive again',
            )
            t.assertFalse(out.exists())

        with t.subTest('a repeated key of the old file stops the plan'):
            info = info_of(
                entry('x.s01e01.mkv', '480p'),
                entry('x.s01e02.mkv', '576p'),
                entry('x.s01e02.mkv', '720p'),
                crc32='',
            )
            inputs = inputs_of(t.base / 'r', info, PLAIN_CATALOG)
            out = t.base / 'r/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'key x.s01e02.mkv more than once in shows/x/INFO.yaml: keep '
                'one block of it in the old file and its copy, '
                'then scan the drive again',
            )
            t.assertFalse(out.exists())

        files = (
            'shows/x/INFO.yaml',
            'shows/x/s01/Show.X.S01E02.Second.mkv',
            'staging/Show.X.S01E01-GRP.mkv',
        )
        catalog = KEPT_CATALOG.replace('^shows/x/Show', '^staging/Show')
        kept = '  s01e02:\n    group: OLD\n'
        second = '  s01e03:\n    group: OLD\n'
        for label, name, keys, repeated, other in (
            (
                '2 equal blocks of a kept key stop the plan',
                're',
                "['s01e02']",
                's01e02',
                kept,
            ),
            (
                '2 blocks of a kept key that differ stop the plan',
                'rd',
                "['s01e02']",
                's01e02',
                '  s01e02:\n    group: GRP\n',
            ),
            (
                '2 blocks of the second kept key stop the plan',
                'rs',
                "['s01e02', 's01e03']",
                's01e03',
                second * 2,
            ),
        ):
            with t.subTest(label):
                info = f'files:\n{kept}{other}'
                rules = catalog.replace("['s01e02']", keys)
                inputs = inputs_of(t.base / name, info, rules, files)
                out = t.base / name / 'plan'

                with t.assertRaises(ValueError) as caught:
                    write_plan(**inputs, verified_on='2001-02-03', out=out)

                t.assertEqual(
                    str(caught.exception),
                    f'key {repeated} more than once in shows/x/INFO.yaml: '
                    'keep one block of it in the old file and its copy, '
                    'then scan the drive again',
                )
                t.assertFalse(out.exists())

        with t.subTest('a repeated key that no rule keeps passes'):
            other = '  s01e09:\n    group: OLD\n'
            info = f'files:\n{kept}{other}{other}'
            inputs = inputs_of(t.base / 'ru', info, catalog, files)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(new.entries['s01e02'], '  s01e02:\n    group: OLD')
            t.assertEqual(problems, [])

        with t.subTest('a repeated CRC32 key of the old file stops the plan'):
            info = OLD_INFO.replace(
                "  x.s01e03.mkv: 'AAAAAAA3'\n",
                "  x.s01e02.mkv: 'BBBBBBB2'\n  x.s01e03.mkv: 'AAAAAAA3'\n",
            )
            inputs = inputs_of(t.base / 'c', info, PLAIN_CATALOG)
            out = t.base / 'c/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'crc32 key x.s01e02.mkv more than once in shows/x/INFO.yaml: '
                'keep one line of it in the old file and its copy, '
                'then scan the drive again',
            )
            t.assertFalse(out.exists())

        with t.subTest('a CRC32 date after the date of this run stops'):
            info = OLD_INFO.replace(
                'crc32_verified: 2001-01-01', 'crc32_verified: 2001-02-04'
            )
            inputs = inputs_of(t.base / 'd', info, PLAIN_CATALOG)
            out = t.base / 'd/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'crc32_verified 2001-02-04 of shows/x/INFO.yaml: after the '
                'date of this run; correct the line in the old file and its '
                'copy, then scan the drive again',
            )
            t.assertFalse(out.exists())

    def test_copies_under_a_kept_range(t) -> None:
        wide = 's01e01-s01e03'
        one, two, own = (
            'x.s01e01.one.copy1.mkv',
            'x.s01e01.two.copy2.mkv',
            'x.s01e01.two.mkv',
        )
        kept_copy, kept_other = 'x.s01e01.kept.mkv', 'x.s01e02.kept.mkv'
        catalog = (
            KEPT_CATALOG.replace('s01e02', wide)
            .replace('Show\\.X\\.S01E01-GRP', 'x\\.s01e01\\.(one|two)')
            .replace("show = 'x'", "show = 'x'\nruling = 'r'")
        ) + (
            "\n[[ruling]]\nid = 'r'\ncase = 'c'\noptions = ['a']\n"
            "recommendation = 'a'\n"
        )
        for name, videos, keys, expected in (
            ('2 placed copies beside a kept copy',
             ('x.s01e01.one.mkv', own, kept_copy), (),
             {one: '', two: ''}),
            ('1 placed copy beside a kept copy',
             ('x.s01e01.one.mkv', kept_copy), (), {one: ''}),
            ('2 placed copies beside another kept episode',
             ('x.s01e01.one.mkv', own, kept_other), (), {one: '', two: ''}),
            ('a copy that takes the values of a code key',
             ('x.s01e01.one.mkv', own, kept_other), ('s01e01', own),
             {one: '576p', two: '576p'}),
        ):  # fmt: skip
            with t.subTest(f'gives a key to {name}'):
                inputs = inputs_of(
                    t.base / name.replace(' ', '-'),
                    info_of(
                        *(entry(key, '576p') for key in (*keys, wide)),
                        crc32='',
                    ),
                    catalog,
                    (
                        'shows/x/INFO.yaml',
                        *(f'shows/x/{video}' for video in videos),
                    ),
                )

                new, problems = plan_of(inputs, 'shows/x')

                values = {
                    key: found.get('resolution', '')
                    for key, found in new.attributes.items()
                }
                t.assertEqual(values, expected | {wide: '576p'})
                t.assertEqual(problems, [])

    def test_kept_video_entries(t) -> None:
        files = ('shows/x/INFO.yaml', 'shows/x/x.s01e01.mkv')
        info = info_of(entry('x.s01e01.mkv', '480p'), crc32='')

        with t.subTest('a kept video that loses its entry stops'):
            catalog = KEPT_VIDEO_CATALOG.format(action='remove')
            inputs = inputs_of(t.base / 'r', info, catalog, files)
            out = t.base / 'r/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'kept videos that lose their entries: shows/x/x.s01e01.mkv; '
                'keep the old INFO.yaml',
            )
            t.assertFalse(out.exists())

        with t.subTest('the remedy: a kept old INFO.yaml passes the check'):
            catalog = KEPT_VIDEO_CATALOG.format(action='keep')
            inputs = inputs_of(t.base / 'k', info, catalog, files)
            out = t.base / 'k/plan'

            write_plan(**inputs, verified_on='2001-02-03', out=out)

            check = check_plan(
                inputs['listing'], out / 'plan.tsv', catalog=inputs['catalog']
            )

            t.assertEqual(check.problems, [])
            t.assertEqual(
                (out / 'plan.tsv').read_text(),
                'keep\tshows/x/INFO.yaml\tshows/x/INFO.yaml\t\n'
                'keep\tshows/x/x.s01e01.mkv\tshows/x/x.s01e01.mkv\t\n',
            )

        with t.subTest('a kept entry that reaches a new INFO.yaml passes'):
            files = (
                'shows/x/INFO.yaml',
                'shows/x/Show.X.S01E01-GRP.mkv',
                'shows/x/s01/Show.X.S01E02.Second.mkv',
            )
            info = 'files:\n  s01e02:\n    group: OLD\n'
            inputs = inputs_of(t.base / 'n', info, KEPT_CATALOG, files)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertIn('s01e02', new.entries)
            t.assertEqual(problems, [])

        for folder, key in (('', 's01e02-s01e04'), ('s01/', 's01')):
            with t.subTest('the stop names the wide key of a pair', key=key):
                old = (entry('s01e02e03', '480p'), entry(key, '576p'))
                files = (
                    'shows/x/INFO.yaml',
                    'shows/x/Show.X.S01E01-GRP.mkv',
                    f'shows/x/{folder}x.s01e02e03.mkv',
                )
                rules = KEPT_CATALOG.replace("['s01e02']", "['s01e02e03']")
                first, then = (
                    inputs_of(
                        t.base / f'{name}.{key}',
                        info_of(*old, crc32=''),
                        catalog,
                        files,
                    )
                    for name, catalog in (
                        ('w1', rules),
                        ('w2', rules.replace("']", f"', '{key}']")),
                    )
                )

                with t.assertRaises(ValueError) as caught:
                    write_plan(
                        **first,
                        verified_on='2001-02-03',
                        out=t.base / f'w1.{key}/plan',
                    )
                new, problems = plan_of(then, 'shows/x')

                t.assertEqual(
                    caught.exception.__notes__[-1],
                    f'kept_entries = ["s01e02e03", "{key}"]',
                )
                t.assertEqual(
                    new.entries,
                    {
                        'x.s01e01.grp.mkv': '  x.s01e01.grp.mkv:',
                        's01e02e03': old[0],
                        key: old[1],
                    },
                )
                t.assertEqual(problems, [])

        files = (
            'shows/x/INFO.yaml',
            'shows/x/Show.X.S01E01-GRP.mkv',
            'shows/x/x.s01e02e03.mkv',
        )
        two = info_of(
            entry('s01e02', '480p'), entry('s01e03', '576p'), crc32=''
        )
        range_info = info_of(
            entry('s01e02-s01e04', '480p'), entry('s01e02', '576p'), crc32=''
        )
        for label, folder, info, kept, left_out, pasted in (
            ('a rule without kept_entries', 'e0', two, '', '',
             '"s01e02", "s01e03"'),
            ('1 of the 2 keys of a kept video', 'e1', two,
             "kept_entries = ['s01e02']\n", ': s01e03', '"s01e02", "s01e03"'),
            ('a kept range key beside an episode code', 'e2', range_info,
             "kept_entries = ['s01e02-s01e04']\n", ': s01e02',
             '"s01e02-s01e04", "s01e02"'),
        ):  # fmt: skip
            with t.subTest(f'{label} stops with each key'):
                catalog = KEPT_CATALOG.replace(
                    "kept_entries = ['s01e02']\n", kept
                )
                inputs = inputs_of(t.base / folder, info, catalog, files)
                out = t.base / folder / 'plan'

                with t.assertRaises(ValueError) as caught:
                    write_plan(**inputs, verified_on='2001-02-03', out=out)

                t.assertEqual(
                    str(caught.exception),
                    'kept videos without kept entries: '
                    'shows/x/x.s01e02e03.mkv; kept_entries leaves out an '
                    f'entry of each{left_out}; give "shows/x/INFO.yaml" the '
                    'rule below, above each rule that fits it',
                )
                t.assertEqual(
                    caught.exception.__notes__[-1],
                    f'kept_entries = [{pasted}]',
                )
                t.assertFalse(out.exists())

        with t.subTest('the printed rule keeps each entry'):
            catalog = KEPT_CATALOG.replace(
                "['s01e02']", "['s01e02', 's01e03']"
            )
            inputs = inputs_of(t.base / 'e3', two, catalog, files)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    'x.s01e01.grp.mkv': '  x.s01e01.grp.mkv:',
                    's01e02': entry('s01e02', '480p'),
                    's01e03': entry('s01e03', '576p'),
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('the way out of a covering range key ends the stop'):
            catalog = KEPT_CATALOG.replace('S01E01-GRP', 'S01E04')
            videos = ('shows/x/Show.X.S01E04-GRP.mkv', files[2])
            inputs = inputs_of(
                t.base / 'e4', range_info, catalog, (files[0], *videos)
            )
            out = t.base / 'e4/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'kept videos without kept entries: shows/x/x.s01e02e03.mkv; '
                'kept_entries leaves out an entry of each: s01e02-s01e04; '
                'in the rule of "shows/x/INFO.yaml", leave out '
                '"s01e02-s01e04", which also covers a video that the plan '
                'places, and give each kept video of such a key a rule that '
                'places it at its own path or under another name',
            )
            t.assertFalse(out.exists())
            own_path = (
                "\n[[rule]]\nmatch = '^shows/x/x\\.s01e02e03\\.'\n"
                "show = 'x'\nregular_seasons = 1\nepisode_count = 2\n"
            )
            inputs['catalog'].write_text(own_path + catalog)

            new, problems = plan_of(inputs, 'shows/x')

            t.assertEqual(
                new.entries,
                {
                    's01e02-s01e04': entry('s01e02-s01e04', '480p'),
                    's01e02': entry('s01e02', '576p'),
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('the stop escapes the path of a kept video'):
            files = ('shows/x/INFO.yaml', 'shows/x/x\xa0.s01e01.mkv')
            info = info_of(entry('s01e01', '480p'), crc32='')
            catalog = KEPT_VIDEO_CATALOG.format(action='remove')
            inputs = inputs_of(t.base / 'e', info, catalog, files)
            out = t.base / 'e/plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'kept videos that lose their entries: '
                'shows/x/x\\xa0.s01e01.mkv; keep the old INFO.yaml',
            )
            t.assertFalse(out.exists())

    def test_kept_episode_keys(t) -> None:
        own = 'x.s01e02e03.mkv'
        for name, video, keys, moved in (
            ('a range key beside a code key', 'x.s01e02.mkv',
             ('s01e02', 's01e01-s01e04'), 'S01E05'),
            ('a folder key beside a code key', 's01/x.s01e02.mkv',
             ('s01e02', 's01'), 'S01E05'),
            ('a season range beside a range key', 'x.s01e02.mkv',
             ('s01e01-s01e04', 's01-s02'), 'S03E05'),
            ('a range key beside a file name', own,
             (own, 's01e01-s01e04'), 'S01E05'),
        ):  # fmt: skip
            rules = KEPT_CATALOG.replace('S01E01-GRP', f'{moved}-GRP')
            old = [entry(key, f'{n}p') for n, key in enumerate(keys, 1)]
            pasted = 'kept_entries = ["{}", "{}"]'.format(*keys)
            first, then = (
                inputs_of(
                    t.base / f'{n}.{name.replace(" ", "-")}',
                    info_of(*old, crc32=''),
                    rules.replace("kept_entries = ['s01e02']", kept),
                    (
                        'shows/x/INFO.yaml',
                        f'shows/x/{video}',
                        f'shows/x/Show.X.{moved}-GRP.mkv',
                    ),
                )
                for n, kept in enumerate(
                    (f"kept_entries = ['{keys[0]}']", pasted)
                )
            )
            with t.subTest(f'the stop names {name}'):
                with t.assertRaises(ValueError) as caught:
                    plan_of(first, 'shows/x')

                t.assertIn(
                    f'leaves out an entry of each: {keys[1]}; give',
                    str(caught.exception),
                )
                t.assertEqual(caught.exception.__notes__[-1], pasted)

            with t.subTest(f'the printed rule keeps {name}'):
                new, problems = plan_of(then, 'shows/x')

                t.assertEqual(
                    {key: new.entries.get(key) for key in keys},
                    dict(zip(keys, old)),
                )
                t.assertEqual(problems, [])

        for name, others, unheld, taken in (
            ('takes', (), '', '2p'),
            ('covers', (entry('s01e05', '3p'),),
             ('; the rule cannot keep "s01e01-s01e09", which also covers a '
              'video that the plan places'), '3p'),
        ):  # fmt: skip
            with t.subTest(f'the rule leaves out a key that a video {name}'):
                info = info_of(
                    entry('s01e02', '1p'),
                    entry('s01e01-s01e09', '2p'),
                    *others,
                    crc32='',
                )
                rules = KEPT_CATALOG.replace('S01E01-GRP', 'S01E05-GRP')
                first, then = (
                    inputs_of(
                        t.base / f'{name}.{n}',
                        info,
                        catalog,
                        (
                            'shows/x/INFO.yaml',
                            'shows/x/x.s01e02.mkv',
                            'shows/x/Show.X.S01E05-GRP.mkv',
                        ),
                    )
                    for n, catalog in enumerate(
                        (rules.replace("kept_entries = ['s01e02']", ''), rules)
                    )
                )

                # The second plan takes the rule that the stop prints.
                with t.assertRaises(ValueError) as caught:
                    plan_of(first, 'shows/x')
                new, problems = plan_of(then, 'shows/x')

                t.assertTrue(
                    str(caught.exception).endswith(
                        f'above each rule that fits it{unheld}'
                    ),
                    caught.exception,
                )
                t.assertEqual(
                    caught.exception.__notes__[-1],
                    'kept_entries = ["s01e02"]',
                )
                t.assertEqual(
                    new.attributes['x.s01e05.grp.mkv']['resolution'], taken
                )
                t.assertEqual(problems, [])

        with t.subTest('a video whose kept entry follows it takes no key'):
            name = 'Show.X.S01E01-GRP.mkv'
            inputs = inputs_of(
                t.base / 'follows',
                info_of(
                    entry('s01e05', '1p'),
                    entry('s01', '2p'),
                    crc32=f"crc32:\n  {name}: 'AAAAAAA1'\n",
                ),
                "[[rule]]\nmatch = 'S01E01-GRP'\nshow = 'x'\n"
                'regular_seasons = 1\n'
                + KEPT_CATALOG.replace("['s01e02']", f"['{name}', 's01e05']"),
                (
                    'shows/x/INFO.yaml',
                    f'shows/x/s01/{name}',
                    'shows/x/s01/x.s01e05.mkv',
                ),
            )

            with t.assertRaises(ValueError) as caught:
                plan_of(inputs, 'shows/x')

            t.assertIn(
                'leaves out an entry of each: s01; give', str(caught.exception)
            )

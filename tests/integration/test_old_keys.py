"""The keys and the values of an old `INFO.yaml` that a person or an older
version of the tool wrote."""

from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.integration.test_carry import (
    VALUELESS,
    carry_notes,
    dropped_notes,
    inputs_of,
)
from tests.integration.text_copies import write_plan
from video_library.check import PlanCheck
from video_library.lib import check_plan

INFO = 'shows/x/INFO.yaml'
ONE, TWO = 'shows/x/x.s01e01.mkv', 'shows/x/x.s01e02.mkv'
LONG = '9' * 5000
KEEP = "[[rule]]\nmatch = '^(shows|movies)/'\naction = 'keep'\n"


def removed(path: str = INFO, *kept: str) -> str:
    """Return the rule that removes the old INFO.yaml at `path` and keeps
    its entries `kept`."""
    keys = f'kept_entries = {[*kept]}\n' if kept else ''
    return f"[[rule]]\nmatch = '^{path}$'\naction = 'remove'\n{keys}\n"


def placed(match: str, show: str = 'x', lines: str = '') -> str:
    """Return the rule that places the videos of `match` in `show`."""
    return (
        f"[[rule]]\nmatch = '^{match}'\nshow = '{show}'\n"
        f'regular_seasons = 1\n{lines}\n'
    )


def block(key: str, source: str = 'DVD') -> str:
    """Return an entry with the value `source`."""
    return f'  {key}:\n    source: {source}\n'


def crc32(**values: str) -> str:
    """Return the CRC32 section of the values of the keys of `values`."""
    lines = ''.join(f"  {key}: '{value}'\n" for key, value in values.items())
    return f'crc32:\n{lines}crc32_verified: 2001-01-01\n'


class Plans:
    """The plans that a test writes below a folder of its own."""

    def __init__(t, test: TestCase) -> None:
        folder = TemporaryDirectory()
        test.addCleanup(folder.cleanup)
        t._base = Path(folder.name)

    def write(
        t, info: str, rules: str, files: tuple[str, ...]
    ) -> tuple[dict[str, str], list[str], Path, partial[PlanCheck]]:
        """Write the plan of `files`, the old INFO.yaml `info` first. Return
        the text of each new INFO.yaml by its folder, the notes, the preview
        folder, and a call that checks the plan as its files are then."""
        base = t._base / str(len([*t._base.iterdir()]))
        inputs = inputs_of(base, info, rules, files)
        out = base / 'plan'
        library = write_plan(**inputs, verified_on='2001-02-03', out=out)
        preview = out / 'preview'
        new = {
            str(path.parent.relative_to(preview)): path.read_text()
            for path in preview.glob('**/INFO.yaml')
        }
        check = partial(
            check_plan,
            inputs['listing'],
            out / 'plan.tsv',
            catalog=inputs['catalog'],
        )
        return new, library.notes, preview, check


class KeyNumberTests(TestCase):
    """Integration tests for video_library.lib.write_plan and check_plan: the
    season and episode numbers in the keys of an INFO.yaml."""

    def test_wide_numbers(t) -> None:
        plans = Plans(t)
        rules = removed() + placed('shows/x/')
        for name, word, key in (
            ('an episode past the range', 'key', 's01e10000'),
            ('a season past the range', 'key', 'S10000E01'),
            ('the second episode of a code', 'key', 's01e01e10000'),
            ('the end of a range', 'key', 's01e01-s01e10000'),
            ('the end of a season range', 'key', 's01-s10000'),
            ('a long episode', 'key', f's01e{LONG}'),
            ('a long season', 'key', f's{LONG}e01'),
            ('a long end of a range', 'key', f's01e01-s01e{LONG}'),
            ('a long end of a season range', 'key', f's01-s{LONG}'),
            ('many zeros', 'key', f's01e{"0" * 5000}2'),
            ('a long number in a file name', 'key', f'x.s01e{LONG}.mkv'),
            ('a CRC32 value', 'crc32 key', 's01e10000'),
            ('a CRC32 value of a long number', 'crc32 key', f's01e{LONG}'),
        ):  # fmt: skip
            with t.subTest(name):
                info = (
                    f'files:\n{block(key)}'
                    if word == 'key'
                    else crc32(**{key: 'AAAAAAA1'})
                )

                with t.assertRaises(ValueError) as caught:
                    plans.write(info, rules, (INFO, ONE, TWO))

                shown = f'{key[:300]}...' if len(key) > 300 else key
                t.assertEqual(
                    str(caught.exception),
                    f'{word} {shown} of shows/x/INFO.yaml holds a number '
                    'outside 0 to 9999 or of over 255 digits: correct the '
                    'key, or put the file name of each of its videos in its '
                    'place, in the old file and its copy, then scan the '
                    'drive again',
                )

    def test_wide_numbers_of_a_planned_file(t) -> None:
        _, _, preview, check = Plans(t).write(
            f'files:\n{block("x.s01e01.mkv")}',
            removed() + placed('shows/x/'),
            (INFO, ONE, TWO),
        )
        planned = preview / INFO
        for name, key in (
            ('the end of a range', 's01e01-s01e10000'),
            ('a long end of a range', f's01e01-s01e{LONG}'),
            ('a long end of a season range', f's01-s{LONG}'),
        ):
            with t.subTest(name):
                planned.write_text(f'files:\n{block(key)}')

                with t.assertRaises(ValueError) as caught:
                    _ = check().problems

                shown = f'{key[:300]}...' if len(key) > 300 else key
                t.assertEqual(
                    str(caught.exception),
                    f'key {shown} of shows/x/INFO.yaml holds a number outside '
                    '0 to 9999 or of over 255 digits: correct the key, or '
                    'put the file name of each of its videos in its place, '
                    'in the planned file',
                )

    def test_repeated_crc32_of_a_planned_file(t) -> None:
        _, _, preview, check = Plans(t).write(
            f'files:\n{block("x.s01e01.mkv")}',
            removed() + placed('shows/x/'),
            (INFO, ONE, TWO),
        )
        line = "  x.s01e01.mkv: 'AAAAAAA1'\n"
        (preview / INFO).write_text(
            f'files:\n{block("x.s01e01.mkv")}{block("x.s01e02.mkv")}'
            f'crc32:\n{line}{line}crc32_verified: 2001-01-01\n'
        )

        problems = check().problems

        t.assertEqual(problems, [])


class PlannedKeyTests(TestCase):
    """Integration tests for video_library.lib.check_plan: a long number in a
    planned key with the line `episodes`."""

    def setUp(t) -> None:
        _, _, preview, t.check = Plans(t).write(
            f'files:\n{block(NAME_ONE)}',
            removed() + placed('shows/x/'),
            (INFO, ONE, TWO),
        )
        t.planned = preview / INFO

    def test_number_behind_another_code(t) -> None:
        key = f'a.s01e01.b/x.s01e{LONG}.mkv'
        t.planned.write_text(f'files:\n{block(key)}    episodes: {RANGE}\n')

        with t.assertRaises(ValueError) as caught:
            _ = t.check().problems

        t.assertEqual(
            str(caught.exception),
            f'key {key[:300]}... of shows/x/INFO.yaml holds a number outside '
            '0 to 9999 or of over 255 digits: correct the key, or put the '
            'file name of each of its videos in its place, in the planned '
            'file',
        )

    def test_digits_outside_ascii(t) -> None:
        key = f'x.s01e{"\u0663" * 5000}.mkv'
        t.planned.write_text(
            f'files:\n{block(NAME_ONE)}{block(NAME_TWO)}{block(repr(key))}'
            f'    episodes: {RANGE}\n'
        )

        problems = t.check().problems

        t.assertEqual(
            problems,
            [
                (
                    f'the line episodes s01e01-s01e02 of {key[:300]}... in '
                    'shows/x/INFO.yaml does not start at the first code of '
                    'the new name: correct the line, or take it out, in the '
                    'old file and its copy, then scan the drive again'
                )
            ],
        )


class KeptRangeTests(TestCase):
    """Integration tests for video_library.lib.write_plan: a copy of an
    episode under a kept range key."""

    def test_line_of_a_copy(t) -> None:
        new, _, _, check = Plans(t).write(
            f'files:\n{block("s01e01-s01e02")}',
            removed(INFO, 's01e01-s01e02') + placed('shows/x/new/') + KEEP,
            (INFO, ONE, 'shows/x/x.s01e02e03.mkv',
             'shows/x/new/X.S01E02E03.B.mkv'),
        )  # fmt: skip

        t.assertEqual(
            new['shows/x'],
            'files:\n  x.s01e02.b.copy1.mkv:\n    episodes: s01e02-s01e03\n'
            f'{block("s01e01-s01e02")}',
        )
        t.assertEqual(check().problems, [])


FILM = 'movies/film.one.2001'
NAME_ONE, NAME_TWO = 'x.s01e01.mkv', 'x.s01e02.mkv'
FILES = (INFO, ONE, TWO)
# The first video takes its place, and each other file stays.
FIRST = placed('shows/x/x\\.s01e01\\.') + KEEP
RENAMED = placed('shows/x/', lines="title = 'b'\n")
FILM_RULE = "[[rule]]\nmatch = '^{}'\nmovie = 'film.one.2001'\n"
RANGE = 's01e01-s01e02'
IN_FOLDER = f's01/{NAME_TWO}'
# 2 files of 1 name leave the folder for 2 other folders.
SPLIT_FILES = (
    INFO, ONE, f'shows/x/extras/{NAME_TWO}', f'shows/x/featurettes/{NAME_TWO}',
)  # fmt: skip
SPLIT_RULES = placed('shows/x/extras/', 'y') + placed(
    'shows/x/featurettes/', 'z'
)
SPLIT_INFO = f'files:\n{block(NAME_ONE)}{block(NAME_TWO, "BluRay")}'
SPLIT_CRC32 = crc32(**{NAME_ONE: 'AAAAAAA1', NAME_TWO: 'AAAAAAA2'})
SPLIT_NEW = {
    'shows/y': 'files:\n  y.s01e02.mkv:\n',
    'shows/z': 'files:\n  z.s01e02.mkv:\n',
}


class OldInputTests(TestCase):
    """Integration tests for video_library.lib.write_plan and
    video_library.lib.check_plan: each form of an old INFO.yaml that a plan
    reads."""

    def test_new_entries(t) -> None:
        """Each value goes to a new entry, stays under its kept key, or has a
        note. The values of a removed video and the key `show` of a show
        folder go without one, as the README states."""
        plans = Plans(t)
        for name, files, info, rules, new, notes in (
            ('a range key and new names', FILES, f'files:\n{block(RANGE)}',
             removed() + RENAMED, {'shows/x': f'files:\n{block(RANGE)}'}, []),
            ('a range key and another folder', FILES,
             f'files:\n{block(RANGE)}', removed() + placed('shows/x/', 'y'),
             {'shows/y': f'files:\n{block(RANGE)}'}, []),
            ('a range key and an extra', FILES, f'files:\n{block(RANGE)}',
             (removed()
              + placed('shows/x/x\\.s01e01\\.', lines='extra = true\n')
              + placed('shows/x/')),
             {'shows/x': f'files:\n  {NAME_ONE}:\n{block(NAME_TWO)}'},
             [VALUELESS]),
            ('a range key and only an extra', (INFO, ONE),
             f'files:\n{block(RANGE)}{crc32(**{NAME_ONE: "AAAAAAA1"})}',
             removed() + placed('shows/x/', lines='extra = true\n'),
             {'shows/x': (f'files:\n  {NAME_ONE}:\n'
                          f'{crc32(**{NAME_ONE: "AAAAAAA1"})}')},
             dropped_notes(1, (RANGE,))),
            ('a season range key', FILES, f'files:\n{block("s01-s02")}',
             removed() + placed('shows/x/'),
             {'shows/x': f'files:\n{block(RANGE)}'}, []),
            ('the key of a folder',
             (INFO, f'shows/x/s01/{NAME_ONE}', f'shows/x/s01/{NAME_TWO}'),
             f'files:\n{block("s01")}', removed() + placed('shows/x/'),
             {'shows/x': f'files:\n{block(RANGE)}'}, []),
            ('a kept key of a folder and a copy',
             (INFO, f'shows/x/s01/{NAME_ONE}', 'shows/x/new/X.S01E01.B.mkv'),
             f'files:\n{block("s01")}',
             removed(INFO, 's01') + placed('shows/x/new/') + KEEP,
             {'shows/x': f'files:\n  x.s01e01.b.copy1.mkv:\n{block("s01")}'},
             [VALUELESS]),
            ('a kept season range key and a copy',
             (INFO, ONE, 'shows/x/new/X.S01E01.B.mkv'),
             f'files:\n{block("s01-s02")}',
             removed(INFO, 's01-s02') + placed('shows/x/new/') + KEEP,
             {'shows/x': ('files:\n  x.s01e01.b.copy1.mkv:\n'
                          f'{block("s01-s02")}')},
             [VALUELESS]),
            ('a kept file of another type', (INFO, ONE, 'shows/x/x.s01e02.xyz'),
             f'files:\n{block(NAME_ONE)}{block("x.s01e02.xyz")}',
             removed() + FIRST, {'shows/x': f'files:\n{block(NAME_ONE)}'},
             dropped_notes(0, ('x.s01e02.xyz',))),
            ('a file name in another letter case',
             ('shows/x/info.yaml', ONE), f'files:\n{block(NAME_ONE)}',
             removed('shows/x/info.yaml') + placed('shows/x/'),
             {'shows/x': f'files:\n  {NAME_ONE}:\n'}, [VALUELESS]),
            ('CR LF line ends', (INFO, ONE),
             f'files:\n{block(NAME_ONE)}'.replace('\n', '\r\n'),
             removed() + placed('shows/x/'),
             {'shows/x': f'files:\n{block(NAME_ONE)}'}, []),
            ('the key show of a show folder', (INFO, ONE),
             f"show: 'Held Show'\nfiles:\n{block(NAME_ONE)}",
             removed() + placed('shows/x/'),
             {'shows/x': f'files:\n{block(NAME_ONE)}'}, []),
            ('the keys collection and order of a film',
             (f'{FILM}/INFO.yaml', f'{FILM}/old.mkv'),
             ('collection: tale\norder: 001.0\nfiles:\n'
              f'{block("old.mkv")}'),
             removed(f'{FILM}/INFO.yaml') + FILM_RULE.format('movies/'),
             {FILM: ("collection: tale\norder: '001.0'\nfiles:\n"
                     f'{block("film.one.2001.mkv")}')}, []),
            ('only CRC32 values', (INFO, ONE),
             crc32(**{NAME_ONE: 'AAAAAAA1'}), removed() + RENAMED,
             {'shows/x': ('files:\n  x.s01e01.b.mkv:\n'
                          f'{crc32(**{"x.s01e01.b.mkv": "AAAAAAA1"})}')},
             [VALUELESS]),
            ('only a CRC32 value of no listed video', (INFO, ONE),
             crc32(**{NAME_TWO: 'AAAAAAA2'}), removed() + placed('shows/x/'),
             {'shows/x': f'files:\n  {NAME_ONE}:\n'},
             dropped_notes(1, (NAME_TWO,))),
            ('a CRC32 value of the name of a new film',
             (f'{FILM}/INFO.yaml', 'New/Film.One.2001.mkv'),
             crc32(**{'film.one.2001.mkv': 'AAAAAAA1'}),
             removed(f'{FILM}/INFO.yaml') + FILM_RULE.format('New/'),
             {FILM: 'files:\n  film.one.2001.mkv:\n'},
             [note.replace('shows/x', FILM)
              for note in dropped_notes(1, ('film.one.2001.mkv',))]),
            ('episode codes and another folder', FILES,
             (f'files:\n{block("s01e01")}{block("S01E02", "BluRay")}'
              f'{crc32(s01e01="AAAAAAA1", S01E02="AAAAAAA2")}'),
             removed() + placed('shows/x/', 'y'),
             {'shows/y': (
                 f'files:\n{block("y.s01e01.mkv")}'
                 f'{block("y.s01e02.mkv", "BluRay")}'
                 + crc32(**{'y.s01e01.mkv': 'AAAAAAA1',
                            'y.s01e02.mkv': 'AAAAAAA2'}))}, []),
            ('the CRC32 value of a removed video', FILES,
             f'files:\n{block(NAME_ONE)}{SPLIT_CRC32}',
             ("[[rule]]\nmatch = 'x\\.s01e02\\.'\naction = 'remove'\n\n"
              + removed() + placed('shows/x/')),
             {'shows/x': (f'files:\n{block(NAME_ONE)}'
                          f'{crc32(**{NAME_ONE: "AAAAAAA1"})}')}, []),
            ('2 files of a kept name leave, and 1 video comes',
             (*SPLIT_FILES, 'shows/x/new/x.s01e03.mkv'),
             f'{SPLIT_INFO}{SPLIT_CRC32}',
             (removed(INFO, NAME_ONE, NAME_TWO) + SPLIT_RULES
              + placed('shows/x/new/') + KEEP),
             SPLIT_NEW | {'shows/x': (
                 'files:\n  x.s01e03.mkv:\n'
                 f'{SPLIT_INFO.removeprefix("files:" + chr(10))}'
                 f'{crc32(**{NAME_ONE: "AAAAAAA1"})}')},
             dropped_notes(3, (NAME_TWO,))),
            ('2 files of a kept name leave, and 1 kept entry goes',
             (*SPLIT_FILES, 'shows/x/x.s01e04.mkv'),
             f'{SPLIT_INFO}{block("x.s01e04.mkv", "WEB")}{SPLIT_CRC32}',
             (removed(INFO, NAME_ONE, NAME_TWO, 'x.s01e04.mkv') + SPLIT_RULES
              + placed('shows/x/x\\.s01e04\\.', 'w') + KEEP),
             SPLIT_NEW | {
                 'shows/w': f'files:\n{block("w.s01e04.mkv", "WEB")}',
                 'shows/x': f'{SPLIT_INFO}{crc32(**{NAME_ONE: "AAAAAAA1"})}'},
             dropped_notes(2, (NAME_TWO,))),
            ('a kept episode code', FILES,
             f'files:\n{block("s01e02")}{crc32(s01e02="AAAAAAA2")}',
             removed(INFO, 's01e02') + FIRST,
             {'shows/x': (f'files:\n  {NAME_ONE}:\n{block("s01e02")}'
                          f'{crc32(s01e02="AAAAAAA2")}')}, [VALUELESS]),
            ('a key with a season folder', (INFO, ONE, f'shows/x/{IN_FOLDER}'),
             f'files:\n{block(IN_FOLDER)}', removed() + placed('shows/x/'),
             {'shows/x': f'files:\n  {RANGE}:\n'},
             dropped_notes(2, (IN_FOLDER,))),
            ('a key with a season folder of a kept video',
             (INFO, ONE, f'shows/x/{IN_FOLDER}'),
             f'files:\n{block(IN_FOLDER)}', removed() + FIRST,
             {'shows/x': f'files:\n  {NAME_ONE}:\n'},
             dropped_notes(1, (IN_FOLDER,))),
            ('a kept key with a season folder',
             (INFO, ONE, f'shows/x/{IN_FOLDER}'),
             f'files:\n{block(IN_FOLDER)}', removed(INFO, IN_FOLDER) + FIRST,
             {'shows/x': f'files:\n  {NAME_ONE}:\n{block(IN_FOLDER)}'},
             [VALUELESS]),
            ('a code of 2 episodes', (INFO, 'shows/x/x.s01e01e02.mkv'),
             f'files:\n{block("s01e01e02")}', removed() + placed('shows/x/'),
             {'shows/x': (f'files:\n{block(NAME_ONE)}'
                          f'    episodes: {RANGE}\n')}, []),
            ('leading zeros', FILES, f'files:\n{block("s01e002")}',
             removed() + placed('shows/x/'),
             {'shows/x': f'files:\n  {NAME_ONE}:\n{block(NAME_TWO)}'},
             [VALUELESS]),
            ('a kept file name with 5 digits',
             (INFO, ONE, 'shows/x/x.s01e10000.mkv'),
             f'files:\n{block("x.s01e10000.mkv")}',
             removed(INFO, 'x.s01e10000.mkv') + FIRST,
             {'shows/x': (f'files:\n  {NAME_ONE}:\n'
                          f'{block("x.s01e10000.mkv")}')}, [VALUELESS]),
        ):  # fmt: skip
            with t.subTest(name):
                ret, said, _, check = plans.write(info, rules, files)

                t.assertEqual(ret, new)
                t.assertEqual(carry_notes(said), notes)
                t.assertEqual(check().problems, [])

    def test_stops(t) -> None:
        """The first part of each stop names the file or the video. Other
        tests hold the ways out."""
        plans = Plans(t)
        crc32_two = crc32(**{NAME_TWO: 'AAAAAAA2'})
        lost = 'kept videos that lose their entries: shows/x/'
        unkept = f'kept videos without kept entries: {TWO}'
        unfiled = f'kept entries without a new file: {INFO}'
        line = f'cannot read line 3 of {INFO}: "    source: '
        for name, files, info, rules, expected in (
            ('no new INFO.yaml', (INFO, ONE), f'files:\n{block(NAME_ONE)}',
             removed() + KEEP, f'{lost}{NAME_ONE}'),
            ('only the CRC32 value of a kept video', FILES, crc32_two,
             removed() + KEEP, f'{lost}{NAME_TWO}'),
            ('the CRC32 value of a kept video', FILES,
             f'files:\n{block(NAME_ONE)}{crc32_two}', removed() + FIRST,
             unkept),
            ('the episode code of a kept video', FILES,
             f'files:\n{block("s01e02")}', removed() + FIRST, unkept),
            ('1 of 2 videos of a kept range key leaves', FILES,
             f'files:\n{block(RANGE)}',
             (removed(INFO, RANGE) + placed('shows/x/x\\.s01e01\\.', 'y')
              + KEEP), unfiled),
            ('a video with only a CRC32 value leaves', FILES,
             f'files:\n{block(NAME_TWO)}{crc32(**{NAME_ONE: "AAAAAAA1"})}',
             (removed(INFO, NAME_TWO)
              + placed('shows/x/x\\.s01e01\\.', 'y') + KEEP), unfiled),
            ('a new file takes the name of a kept extra',
             (INFO, f'shows/x/extras/{NAME_ONE}', 'shows/x/new/X.S01E01.mkv'),
             f'files:\n{block(NAME_ONE)}',
             removed(INFO, NAME_ONE) + placed('shows/x/new/') + KEEP,
             f'kept entries cover new files: {NAME_ONE}'),
            ('a line separator', (INFO, ONE),
             f"files:\n{block(NAME_ONE, "'D" + chr(0x2028) + "V'")}",
             removed() + placed('shows/x/'), f'{line}\'D\\u2028V\'"'),
            ('a next line character', (INFO, ONE),
             f"files:\n{block(NAME_ONE, "'D" + chr(0x85) + "V'")}",
             removed() + placed('shows/x/'), f'{line}\'D\\x85V\'"'),
            ('a form feed', (INFO, ONE),
             f"files:\n{block(NAME_ONE, "'D" + chr(12) + "V'")}",
             removed() + placed('shows/x/'), f'{line}\'D\\x0cV\'"'),
            ('a byte order mark', (INFO, ONE),
             f'{chr(0xFEFF)}files:\n{block(NAME_ONE)}',
             removed() + placed('shows/x/'),
             f"cannot read line 1 of {INFO}: '\\ufefffiles:'"),
        ):  # fmt: skip
            with t.subTest(name):
                with t.assertRaises(ValueError) as caught:
                    plans.write(info, rules, files)

                ret = str(caught.exception).partition(';')[0]
                t.assertEqual(ret, expected)

    def test_check_of_a_kept_key(t) -> None:
        """`check` reads a kept episode code as a kept file name: it passes
        the entry, and finds the same problem when the entry is gone."""
        found = {}
        for key in (NAME_TWO, 's01e02'):
            with t.subTest(key):
                new, _, preview, check = Plans(t).write(
                    f'files:\n{block(key)}', removed(INFO, key) + FIRST, FILES
                )
                t.assertEqual(check().problems, [])

                text = new['shows/x'].replace(block(key), '')
                (preview / INFO).write_text(text)
                found[key] = check().problems

                t.assertIn(key, found[key][0])
        t.assertEqual(
            found['s01e02'],
            [line.replace(NAME_TWO, 's01e02') for line in found[NAME_TWO]],
        )

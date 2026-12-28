"""The keys and the values of an old `INFO.yaml` that a person or an older
version of the tool wrote."""

from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.integration.test_carry import inputs_of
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

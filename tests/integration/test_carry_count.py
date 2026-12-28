import re
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.integration.test_carry import carry_notes, inputs_of
from tests.integration.text_copies import write_plan
from video_library.lib import check_plan

FOLDER = 'shows/show.x'
TALE, SECOND = 'show.x.s01e01e02.tale.avi', 'show.x.s01e02.b.avi'
ONE_CODE = 'show.x.s01e01.tale.avi'
VALUES = '    source: DVD\n    video: Xvid\n    group: GRP\n'
ONE = 'episode_count = 1\n'
LINE = '    episodes: s01e01-s01e02\n'
OLD_CRC32 = "crc32:\n  s01e01e02: 'AAAAAAA1'\ncrc32_verified: 2001-01-01\n"
CARRIED = (
    'files:\n'
    '  show.x.s01e01.tale.avi:\n'
    '    source: DVD\n'
    '    video: Xvid\n'
    f'    group: GRP\n{LINE}'
)


class EpisodeCountTests(TestCase):
    """Integration tests for video_library.lib.write_plan: the values of
    the old entry of a video whose rule changes the count of its
    episodes."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def plan(
        t,
        videos: dict[str, str],
        info: str,
        streams: str = '',
        kept: tuple[str, ...] = (),
    ) -> tuple[str, list[str]]:
        """Return the new INFO.yaml and the notes of the plan of a show
        folder: `videos` holds the rule lines of each video, `streams` the
        rows of the stream table, and `kept` the keys of
        `kept_entries`."""
        base = t.base / str(len([*t.base.iterdir()]))
        rules = [
            f"[[rule]]\nmatch = '^{FOLDER}/{re.escape(name)}$'\n"
            f"show = 'show.x'\nregular_seasons = 1\n{lines}"
            for name, lines in videos.items()
        ]
        inputs = inputs_of(
            base,
            f'files:\n{info}',
            '\n'.join(
                [
                    "[[rule]]\nmatch = 'INFO\\.yaml$'\naction = 'remove'\n"
                    + (f'kept_entries = {[*kept]}\n' if kept else '')
                ]
                + rules
            ),
            (f'{FOLDER}/INFO.yaml', *(f'{FOLDER}/{name}' for name in videos)),
            {'streams': streams},
        )
        out = base / 'plan'
        t.info = out / 'preview' / FOLDER / 'INFO.yaml'
        t.catalog = inputs['catalog']
        t.check = partial(
            check_plan,
            inputs['listing'],
            out / 'plan.tsv',
            catalog=inputs['catalog'],
        )

        ret = write_plan(**inputs, verified_on='2001-02-03', out=out)

        checked = t.check()
        t.assertEqual(checked.problems, [])
        return t.info.read_text(), carry_notes(ret.notes)

    def test_first_episodes(t) -> None:
        three = 'show.x.s01e01e02e03.tale.avi'
        for name, videos, info, expected in (
            ('a range key', {TALE: ONE}, f'  s01e01-s01e02:\n{VALUES}',
             CARRIED),
            ('a wider range key', {TALE: ONE}, f'  s01e01-s01e04:\n{VALUES}',
             CARRIED),
            ('a key of joined codes', {TALE: ONE},
             f'  s01e01e02:\n{VALUES}{OLD_CRC32}',
             (f"{CARRIED}crc32:\n  show.x.s01e01.tale.avi: 'AAAAAAA1'\n"
              'crc32_verified: 2001-01-01\n')),
            ('the number of the name in the rule',
             {TALE: f'season = 1\nepisode = 1\n{ONE}'},
             f'  s01e01-s01e02:\n{VALUES}', CARRIED),
            ('2 of 3 episodes', {three: 'episode_count = 2\n'},
             f'  s01e01-s01e03:\n{VALUES}',
             (f'files:\n  show.x.s01e01e02.tale.avi:\n{VALUES}'
              '    episodes: s01e01-s01e03\n')),
            ('2 videos of other episodes under 1 range key',
             {TALE: ONE, 'show.x.s01e03e04.b.avi': ONE},
             f'  s01e01-s01e04:\n{VALUES}',
             (f'{CARRIED}  show.x.s01e03.b.avi:\n{VALUES}'
              '    episodes: s01e03-s01e04\n')),
        ):  # fmt: skip
            with t.subTest(name):
                ret, notes = t.plan(videos, info)

                t.assertEqual(ret, expected)
                t.assertEqual(notes, [])

    def test_second_video(t) -> None:
        for name, videos, key, expected in (
            ('an episode of 1 range key', {TALE: ONE, SECOND: ''},
             's01e01-s01e02',
             (f'files:\n  show.x.s01e01.tale.avi:\n{LINE}'
              f'  show.x.s01e02.b.avi:\n{VALUES}')),
            ('an episode of 2 rules that change the count',
             {TALE: ONE, 'show.x.s01e02e03.b.avi': ONE}, 's01e01-s01e03',
             (f'files:\n  show.x.s01e01.tale.avi:\n{LINE}'
              '  show.x.s01e02.b.avi:\n'
              '    episodes: s01e02-s01e03\n')),
            ('the same joined codes',
             {TALE: ONE, 'show.x.s01e01e02.b.avi': ONE}, 's01e01e02',
             (f'files:\n  show.x.s01e01.b.copy1.avi:\n{LINE}'
              f'  show.x.s01e01.tale.copy2.avi:\n{LINE}')),
            ('the folder key', {f's01/{TALE}': ONE, f's01/{SECOND}': ''},
             's01', f'{CARRIED}  show.x.s01e02.b.avi:\n{VALUES}'),
            ('the code key of the first episode',
             {TALE: ONE, 'show.x.s01e01.b.avi': ''}, 's01e01',
             (f'files:\n  show.x.s01e01.b.copy1.avi:\n{VALUES}'
              f'  show.x.s01e01.tale.copy2.avi:\n{LINE}')),
        ):  # fmt: skip
            with t.subTest(name):
                ret, _ = t.plan(videos, f'  {key}:\n{VALUES}')

                t.assertEqual(ret, expected)

    def test_episodes_line(t) -> None:
        held = f'  show.x.s01e01.tale.avi:\n{VALUES}{LINE}'
        renamed = "title = 'other'\n"
        for name, videos, info, expected in (
            ('a later plan carries it', {ONE_CODE: renamed}, held,
             f'files:\n  show.x.s01e01.other.avi:\n{VALUES}{LINE}'),
            ('the old line goes before the old name', {TALE: ONE},
             f'  {TALE}:\n    episodes: S01E01-S01E03\n',
             ('files:\n  show.x.s01e01.tale.avi:\n'
              '    episodes: s01e01-s01e03\n')),
            ('the new name states each episode',
             {ONE_CODE: 'episode_count = 2\n'}, held,
             f'files:\n  {TALE}:\n{VALUES}'),
            ('an offset moves the first episode',
             {TALE: f'{ONE}episode_offset = 10\n'}, '  s01:\n',
             ('files:\n  show.x.s01e11.tale.avi:\n'
              '    episodes: s01e11-s01e12\n')),
            ('3 digits', {TALE: ONE, 'show.x.s01e100.b.avi': ''}, '  s01:\n',
             ('files:\n  show.x.s01e001.tale.avi:\n'
              '    episodes: s01e001-s01e002\n'
              '  show.x.s01e100.b.avi:\n')),
            ('another episode of the rule',
             {TALE: 'episode = 5\n'}, '  s01:\n',
             ('files:\n  show.x.s01e05.tale.avi:\n'
              '    episodes: s01e05-s01e06\n')),
            ('another season of the rule',
             {TALE: 'season = 2\n'}, '  s01:\n',
             ('files:\n  show.x.s02e01.tale.avi:\n'
              '    episodes: s02e01-s02e02\n')),
            ('no line for another episode and a count of the rule',
             {TALE: f'season = 1\nepisode = 5\n{ONE}'}, '  s01:\n',
             'files:\n  show.x.s01e05.tale.avi:\n'),
        ):  # fmt: skip
            with t.subTest(name):
                ret, _ = t.plan(videos, info)

                t.assertEqual(ret, expected)

    def test_episodes_stop(t) -> None:
        files = 'the old file and its copy, then scan the drive again'
        both = f': correct the line, or take it out, in {files}'
        keep = f': correct the line in {files}'
        renumbered = (
            f'{keep}; tidy tests the line by the old name: until the video '
            'has its new name, run tidy without --texts, and with --titles '
            'held or --titles database'
        )
        form = f'is not a range of 1 season, such as s01e01-s01e02{both}'
        start = 'does not start at the first code of the new name'
        for value, rule, fault in (
            ('s01e01', ONE, form),
            ('s01e01-s02e02', ONE, form),
            ('s01e02-s01e01', ONE, form),
            ('s01e01-s01e99999999', ONE, form),
            ("''", ONE, form),
            ('s01e02-s01e03', ONE, f'{start}{keep}'),
            ('s01e01-s01e02', 'season = 1\nepisode = 5\n',
             f'{start}{renumbered}'),
            ('s01e01-s01e02', f'{ONE}episode_offset = 10\n',
             f'{start}{renumbered}'),
            ('s01e01-s01e02', 'extra = true\n', f'{start}{both}'),
            ('s01e01-s01e02', 'episode_count = 3\n',
             f'ends before the last code of the new name{both}'),
        ):  # fmt: skip
            with t.subTest(value=value, rule=rule):
                info = f'  {ONE_CODE}:\n    episodes: {value}\n'

                with t.assertRaises(ValueError) as caught:
                    t.plan({ONE_CODE: rule}, info)

                t.assertEqual(
                    str(caught.exception),
                    f'the line episodes {value} of {ONE_CODE} in '
                    f'shows/show.x/INFO.yaml {fault}',
                )

        with t.subTest('the whole line of a range from another episode'):
            with t.assertRaises(ValueError) as caught:
                t.plan(
                    {ONE_CODE: ''},
                    f'  {ONE_CODE}:\n    episodes: s01e03-s01e04\n',
                )

            t.assertEqual(
                str(caught.exception),
                'the line episodes s01e03-s01e04 of show.x.s01e01.tale.avi in '
                'shows/show.x/INFO.yaml does not start at the first code of '
                'the new name: correct the line in the old file and its '
                'copy, then scan the drive again',
            )

    def test_kept_entry(t) -> None:
        """An entry of `kept_entries` holds the text of the user, so no
        command tests its line `episodes`."""
        entry = f'{VALUES}    episodes: s01e03-s01e04\n'
        third = 'show.x.s01e03.b.avi'
        for name, videos, expected in (
            ('a renamed video', {ONE_CODE: "title = 'other'\n"},
             f'files:\n  show.x.s01e01.other.avi:\n{entry}'),
            ('a video of another number',
             {ONE_CODE: 'season = 1\nepisode = 5\n'},
             f'files:\n  show.x.s01e05.tale.avi:\n{entry}'),
            ('a kept video', {ONE_CODE: "action = 'keep'\n", third: ''},
             f'files:\n  {third}:\n  {ONE_CODE}:\n{entry}'),
        ):  # fmt: skip
            with t.subTest(name):
                info = f'  {ONE_CODE}:\n{entry}'

                ret, _ = t.plan(videos, info, kept=(ONE_CODE,))

                t.assertEqual(ret, expected)

    def test_kept_entries_that_move_on(t) -> None:
        """A renamed video can take the old name of another video when the
        kept entry of that video follows it to a new name."""
        ret, _ = t.plan(
            {
                ONE_CODE: "season = 1\nepisode = 2\ntitle = 'b'\n",
                SECOND: "season = 1\nepisode = 3\ntitle = 'c'\n",
            },
            f'  {ONE_CODE}:\n    source: DVD\n  {SECOND}:\n    source: TV\n',
            kept=(ONE_CODE, SECOND),
        )

        t.assertEqual(
            ret,
            f'files:\n  {SECOND}:\n    source: DVD\n'
            '  show.x.s01e03.c.avi:\n    source: TV\n',
        )

    def test_two_kept_entries_of_one_name(t) -> None:
        """No video of the folder has the second key as its file name, so the
        entry under it does not move."""
        with t.assertRaises(ValueError) as caught:
            t.plan(
                {ONE_CODE: "title = 'b'\n"},
                f'  {ONE_CODE}:\n{VALUES}{LINE}  show.x.s01e01.b.avi:\n{VALUES}',
                kept=(ONE_CODE, 'show.x.s01e01.b.avi'),
            )

        t.assertEqual(
            str(caught.exception),
            '2 kept entries take the key show.x.s01e01.b.avi in '
            'shows/show.x/INFO.yaml: show.x.s01e01.tale.avi, which the plan '
            'renames, and show.x.s01e01.b.avi; give the renamed video '
            'another name by its rule, or take show.x.s01e01.b.avi out of '
            'kept_entries and out of the old file and its copy, then scan '
            'the drive again',
        )

    def test_ordinary_entry(t) -> None:
        """`plan` carries no kept entry of an `INFO.yaml` in a season folder
        and none under a key with a folder part. When the catalog gains such
        a key after the plan, `check` still tests the line of the video."""
        text, _ = t.plan(
            {f's01/{ONE_CODE}': "title = 'other'\n", 's01/INFO.yaml': ''},
            '  s01:\n',
        )
        t.info.write_text(f'{text}    episodes: s01e03-s01e04\n')
        rules = t.catalog.read_text()
        for path, key in (
            ('s01/INFO.yaml', ONE_CODE),
            ('INFO.yaml', f's01/{ONE_CODE}'),
        ):
            with t.subTest(path):
                t.catalog.write_text(
                    f"[[rule]]\nmatch = '^{FOLDER}/{re.escape(path)}$'\n"
                    f"action = 'remove'\nkept_entries = ['{key}']\n\n{rules}"
                )

                ret = t.check().problems

                t.assertEqual(
                    ret,
                    [
                        (
                            'the line episodes s01e03-s01e04 of '
                            'show.x.s01e01.other.avi in '
                            'shows/show.x/INFO.yaml does not start at the '
                            'first code of the new name: correct the line '
                            'in the old file and its copy, then scan the '
                            'drive again'
                        )
                    ],
                )

    def test_check(t) -> None:
        text, _ = t.plan({TALE: ONE}, f'  s01e01-s01e02:\n{VALUES}')
        for value, fault in (
            ('s01e01',
             ('is not a range of 1 season, such as s01e01-s01e02: correct '
              'the line, or take it out, in')),
            ('s01e03-s01e04',
             ('does not start at the first code of the new name: correct the '
              'line in')),
        ):  # fmt: skip
            with t.subTest(value):
                t.info.write_text(text.replace('s01e01-s01e02', value))

                ret = t.check().problems

                stop = (
                    f'the line episodes {value} of show.x.s01e01.tale.avi in '
                    f'shows/show.x/INFO.yaml {fault} the old file and its '
                    'copy, then scan the drive again'
                )
                t.assertEqual(ret, [stop])

    def test_note(t) -> None:
        moved = 'season = 1\nepisode = 5\n'
        given = f"{moved}source = 'DVD'\ngroup = 'GRP'\n"
        row = (
            f'{FOLDER}/{TALE}\t1\tAVI\t60\t\tXvid\t\t640\t480\t8\t\t\t'
            'en:MP3:2:\t\t\n'
        )
        untaken = (
            'no value of {} of shows/show.x/INFO.yaml goes to '
            'shows/show.x/show.x.s01e01e02.tale.avi: each of them shares an '
            'old key with another video or takes another number from its '
            'rule; give each value in a row of the stream table and in the '
            'keys of its rule, such as source and group; or write each value '
            'that a video needs under its file name, and take each of these '
            'keys out of the old file and its copy, then scan the drive again'
        )
        valueless = (
            'note: plan writes an INFO.yaml entry without a value for 1 '
            f'video; {untaken}'
        )
        ranged, joined = 's01e01-s01e02', 's01e01e02'
        for name, videos, key, crc32, streams, expected in (
            ('another first episode', {TALE: moved}, ranged, '', '',
             [valueless]),
            ('more episodes', {TALE: 'episode_count = 3\n'}, ranged, '', '',
             [valueless]),
            ('a second video of 1 episode', {TALE: ONE, SECOND: ''}, ranged,
             '', '', [valueless]),
            ('only the values of the rule', {TALE: given}, ranged, '', '',
             [f'note: {untaken}']),
            ('each value of the entry', {TALE: given}, ranged, '', row, []),
            ('a CRC32 value beside given values', {TALE: given}, joined,
             OLD_CRC32, row, [f'note: {untaken}']),
        ):  # fmt: skip
            with t.subTest(name):
                _, ret = t.plan(videos, f'  {key}:\n{VALUES}{crc32}', streams)

                t.assertEqual(ret, [line.format(key) for line in expected])

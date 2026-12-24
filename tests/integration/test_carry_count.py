import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.integration.test_carry import inputs_of
from tests.integration.text_copies import write_plan
from video_library.lib import check_plan

FOLDER = 'shows/show.x'
TALE, SECOND = 'show.x.s01e01e02.tale.avi', 'show.x.s01e02.b.avi'
VALUES = '    source: DVD\n    video: Xvid\n    group: GRP\n'
ONE = 'episode_count = 1\n'
OLD_CRC32 = "crc32:\n  s01e01e02: 'AAAAAAA1'\ncrc32_verified: 2001-01-01\n"
CARRIED = (
    'files:\n'
    '  show.x.s01e01.tale.avi:\n'
    '    source: DVD\n'
    '    video: Xvid\n'
    '    group: GRP\n'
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
        t, videos: dict[str, str], info: str, streams: str = ''
    ) -> tuple[str, list[str]]:
        """Return the new INFO.yaml and the notes of the plan of a show
        folder: `videos` holds the rule lines of each video, and `streams`
        the rows of the stream table."""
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
                ["[[rule]]\nmatch = 'INFO\\.yaml$'\naction = 'remove'\n"]
                + rules
            ),
            (f'{FOLDER}/INFO.yaml', *(f'{FOLDER}/{name}' for name in videos)),
            {'streams': streams},
        )
        out = base / 'plan'

        ret = write_plan(**inputs, verified_on='2001-02-03', out=out)

        check = check_plan(
            inputs['listing'], out / 'plan.tsv', catalog=inputs['catalog']
        )
        t.assertEqual(check.problems, [])
        return (out / 'preview' / FOLDER / 'INFO.yaml').read_text(), ret.notes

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
             f'files:\n  show.x.s01e01e02.tale.avi:\n{VALUES}'),
            ('2 videos of other episodes under 1 range key',
             {TALE: ONE, 'show.x.s01e03e04.b.avi': ONE},
             f'  s01e01-s01e04:\n{VALUES}',
             f'files:\n  s01e01-s01e03:\n{VALUES}'),
        ):  # fmt: skip
            with t.subTest(name):
                ret, notes = t.plan(videos, info)

                t.assertEqual(ret, expected)
                t.assertEqual(notes, [])

    def test_second_video(t) -> None:
        for name, videos, key, expected in (
            ('an episode of 1 range key', {TALE: ONE, SECOND: ''},
             's01e01-s01e02',
             ('files:\n  show.x.s01e01.tale.avi:\n'
              f'  show.x.s01e02.b.avi:\n{VALUES}')),
            ('an episode of 2 rules that change the count',
             {TALE: ONE, 'show.x.s01e02e03.b.avi': ONE}, 's01e01-s01e03',
             'files:\n  s01e01-s01e02:\n'),
            ('the same joined codes',
             {TALE: ONE, 'show.x.s01e01e02.b.avi': ONE}, 's01e01e02',
             ('files:\n  show.x.s01e01.b.copy1.avi:\n'
              '  show.x.s01e01.tale.copy2.avi:\n')),
            ('the folder key', {f's01/{TALE}': ONE, f's01/{SECOND}': ''},
             's01', f'files:\n  s01e01-s01e02:\n{VALUES}'),
            ('the code key of the first episode',
             {TALE: ONE, 'show.x.s01e01.b.avi': ''}, 's01e01',
             (f'files:\n  show.x.s01e01.b.copy1.avi:\n{VALUES}'
              '  show.x.s01e01.tale.copy2.avi:\n')),
        ):  # fmt: skip
            with t.subTest(name):
                ret, _ = t.plan(videos, f'  {key}:\n{VALUES}')

                t.assertEqual(ret, expected)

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

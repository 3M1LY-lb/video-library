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

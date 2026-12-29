"""Property of the keys of an old INFO.yaml, on drawn show folders.

The model of this module states the rules from the README text, not from the
code. The old name of a video alone gives the key that held it: its file name,
the code of its episodes, a range key, or its folder, in this order. The values
follow the video when the old file and the rule leave no doubt. Each value has
1 end: a new file, a key of `kept_entries`, the note that names its key, or the
removal of each video that its key names. The bound: 1 show folder and 1
season, no rule `pattern`, no part letter, no file-name key without a file, no
key without a value, no video of another kind than an episode, no video from
outside the library folders, and no CRC32 value in a file name.
"""

import re
from collections import Counter
from pathlib import Path
from typing import NamedTuple
from unittest import TestCase

from hypothesis import given
from hypothesis import strategies as st

from tests.cli.test_cli import STREAM_HEADER, listing_of
from tests.property.strategies import CRC32_HEADER, plan_options
from tests.property.tool import Outcome, call, work_folder

FOLDER = 'shows/show.x'
INFO = f'{FOLDER}/INFO.yaml'
# 1 word per video, so that no 2 videos share a file name.
WORDS = ('jj', 'kk', 'qq', 'vv')
# The episodes of each drawn code key. A name with the word `1x264` reads as
# episode 264.
KEY_EPISODES = ((1,), (2,), (3,), (4,), (1, 2), (2, 3), (3, 4), (264,))
SEASON = range(1, 1000)
RANGES = {
    's01e01-s01e03': range(1, 4),
    's01e02-s01e09': range(2, 10),
    's01-s02': SEASON,
}
SECTIONS = (('entry',), ('crc32',), ('entry', 'crc32'))
# `Run.strays` of a plan that does not stop at a kept CRC32 value.
NO_STRAYS: tuple[int, set[str]] = (0, set())


class CodeKeyTests(TestCase):
    """Property tests for video_library.cli.main, command `plan`: the
    values of the keys of the old INFO.yaml."""

    @given(st.deferred(lambda: folders()))
    def test_values(t, folder: 'Folder') -> None:
        """Each old value stands exactly where the model puts it
        (`Run.expected`). The note names each key with a value without a
        place, and beside them only a key that held a video without its
        values (`Run.refused`), each of them 1 time. `check` finds no
        problem of an INFO.yaml (`Run.problems`). The line `episodes` stands
        exactly where the model puts it (`Run.expected_lines`).
        When `plan` stops and prints a `kept_entries` line, the test adds that
        line, as the README asks. A stop without that line must name only
        keys that also cover a placed video (`Folder.covering`). With that
        line, `plan` stops at a kept CRC32 value exactly where the model
        says so (`Run.strays`)."""
        ret = run(folder)

        if ret.planned.code and not ret.kept:
            t.assertTrue(ret.left_out, ret)
            t.assertLessEqual(ret.left_out, ret.folder.covering, ret)
            return
        t.assertEqual(ret.covered, ret.strays, ret)
        if ret.strays != NO_STRAYS:
            return
        t.assertEqual((ret.planned.code, ret.problems), (0, []), ret)
        t.assertEqual(ret.held, ret.expected, ret)
        t.assertEqual({*ret.named} - ret.refused, ret.lost - ret.refused, ret)
        t.assertLessEqual(ret.lost, {*ret.named}, ret)
        t.assertLessEqual({*ret.named.values()}, {1}, ret)
        t.assertEqual(ret.foreign, [], ret)
        t.assertEqual(ret.lines, ret.expected_lines, ret)

    def test_uncounted(t) -> None:
        """The `keep` rule gives a video of episode 2 the number 1, so `plan`
        sees no copy of the video that it places at episode 2. The key of the
        kept file name then covers the placed video."""
        form = Form('show.x.s01e0{0}.{2}', 1)
        folder = Folder(
            (
                Video(form, 1, 'jj', 'moved', rule=2),
                Video(form, 2, 'kk', 'kept', rule=1),
            ),
            (
                Key('s01e01', 'code', frozenset({1}), ('entry',)),
                Key('s01e02', 'code', frozenset({2}), ('entry',)),
                Key('s01e03', 'code', frozenset({3}), ('entry',)),
                Key('show.x.s01e02.kk.mkv', 'name', frozenset(), ('entry',)),
            ),
        )

        ret = run(folder)

        t.assertEqual(ret.left_out, {'show.x.s01e02.kk.mkv'})
        t.assertEqual(ret.folder.covering, {'show.x.s01e02.kk.mkv'})

    def test_strays(t) -> None:
        """A video whose name does not give exactly the episode 1 gets the
        number 1. The kept video of episode 1 has a CRC32 value under its file
        name, so the value under `s01e01` belongs to neither, and `plan`
        stops."""
        form = Form('show.x.s01e0{0}.{2}', 1)
        for moved, number in (
            (form, 2),
            (Form('Show.X.Pilot-{2}', 0), 2),
            (Form('Show.X.S01E0{0}E0{1}-{2}', 2), 1),
        ):
            with t.subTest(moved.text):
                folder = Folder(
                    (
                        Video(moved, number, 'jj', 'moved', rule=1),
                        Video(form, 1, 'kk', 'kept'),
                    ),
                    (
                        Key('s01e01', 'code', frozenset({1}), ('crc32',)),
                        Key('show.x.s01e01.kk.mkv', 'name', frozenset(),
                            ('crc32',)),
                    ),
                )  # fmt: skip

                ret = run(folder)

                t.assertEqual(ret.covered, (1, {'s01e01'}))
                t.assertEqual(ret.strays, (1, {'s01e01'}))

    def test_answered(t) -> None:
        """A video of the episodes 1 and 2 gets the number 1. The kept video of
        episode 1 has an entry under its file name, but no CRC32 value. The
        value under `s01e01` goes to that name."""
        name = 'show.x.s01e01.kk.mkv'
        folder = Folder(
            (
                Video(Form('Show.X.S01E0{0}E0{1}-{2}', 2), 1, 'jj', 'moved',
                      rule=1),
                Video(Form('show.x.s01e0{0}.{2}', 1), 1, 'kk', 'kept'),
            ),
            (
                Key('s01e01', 'code', frozenset({1}), ('crc32',)),
                Key(name, 'name', frozenset(), ('entry',)),
            ),
        )  # fmt: skip
        expected = {('s01e01', 'crc32'): {name}, (name, 'entry'): {name}}

        ret = run(folder)

        t.assertEqual(ret.held, expected)
        t.assertEqual(ret.expected, expected)


class RunTests(TestCase):
    """Tests of the reader of the new INFO.yaml, on fixed texts."""

    def test_held(t) -> None:
        one, two = 'show.x.s01e01.jj.mkv', 'show.x.s01e02.kk.mkv'
        gone = f'{FOLDER}/show.x.s01e02.qq.mkv'
        plan = (
            f'move\t{FOLDER}/a.mkv\t{FOLDER}/season01/{one}\n'
            f'move\t{FOLDER}/b.mkv\t{FOLDER}/season01/{two}\n'
            f'remove\t{gone}\t_removed/{gone}\n'
        )
        span = 'files:\n  s01e01-s01e02:\n    group: G0\n'
        folder = Folder(
            (),
            (
                Key('s01', 'folder', frozenset(), ('entry',)),
                Key('s01e02', 'code', frozenset({2}), SECTIONS[2]),
            ),
        )
        for name, text, expected in (
            ('2 files under a new range key', span,
             {('s01', 'entry'): {one, two}}),
            ('a file with an entry of its own',
             f'{span}  {two}:\n    group: G1\n',
             {('s01', 'entry'): {one}, ('s01e02', 'entry'): {two}}),
            ('a file with only a CRC32 value of its own',
             f"{span}crc32:\n  {two}: 'AAAAAAA1'\n",
             {('s01', 'entry'): {one, two}, ('s01e02', 'crc32'): {two}}),
        ):  # fmt: skip
            with t.subTest(name):
                done = Outcome(code=0, stdout='', stderr='')

                ret = Run(folder, done, done, (), plan, text).held

                t.assertEqual(ret, expected)


class Form(NamedTuple):
    """A form of a video name: its text with the number of the video, the
    next number, and the word of the video, the count of the episodes that it
    states, and the number that it states in place of the number of the
    video, or 0."""

    text: str
    count: int
    other: int = 0

    def episodes(self, number: int) -> frozenset[int]:
        """The episodes that the name of the video `number` states."""
        first = self.other or number
        return frozenset(range(first, first + self.count))


# A hyphen comes before the word, because `check` reports a move that changes
# only the case of a name.
FORMS = (
    Form('show.x.s01e0{0}.{2}', 1),
    Form('Show.X.S01E0{0}-{2}', 1),
    Form('Show.X.s01E0{0}-{2}', 1),
    Form('Show.X.1x0{0}-{2}', 1),
    Form('Show X S01 E0{0} {2}', 1),
    Form('Show.X.S01E0{0}E0{1}-{2}', 2),
    Form('Show.X.Pilot-{2}', 0),
    Form('Show.X.[S01E0{0}]-{2}', 0),
    Form('Show.X.Ep0{0}.DD5.1x264-{2}', 1, 264),
)


class Video(NamedTuple):
    """1 video of the folder. `state` is `moved`, `kept`, or `removed`, `sub`
    is its old sub-folder, and `rule`, `count`, and `offset` are the episode
    number, the `episode_count`, and the `episode_offset` of its rule, or
    0."""

    form: Form
    number: int
    word: str
    state: str
    sub: str = ''
    rule: int = 0
    count: int = 0
    offset: int = 0

    @property
    def name(self) -> str:
        """The old file name of the video."""
        name = self.form.text.format(self.number, self.number + 1, self.word)
        return f'{name}.mkv'

    @property
    def path(self) -> str:
        """The old path of the video."""
        return '/'.join(filter(None, (FOLDER, self.sub, self.name)))

    @property
    def named(self) -> frozenset[int]:
        """The episodes of the old name."""
        return self.form.episodes(self.number)

    @property
    def ruled(self) -> frozenset[int]:
        """The episodes that the rule gives a moved video before its offset:
        1 episode, unless the rule counts them. Another video keeps those of
        its name, and so does a video of `drops`."""
        if self.state != 'moved' or self.drops:
            return self.named
        return self._given

    @property
    def drops(self) -> bool:
        """Whether a moved video takes only the first episodes of its
        name."""
        return (
            self.state == 'moved'
            and self._given < self.named
            and min(self.named) in self._given
        )

    @property
    def recorded(self) -> bool:
        """Whether a line `episodes` records the episodes of the old name of a
        moved video: its new name states fewer, and its rule does not give
        both another number and a count."""
        uncounted = self.state == 'moved' and not self.count
        return self.drops or (uncounted and len(self.named) > 1)

    @property
    def _given(self) -> frozenset[int]:
        """The episodes by the number and the count of the rule."""
        first = self.rule or min(self.named)
        return frozenset(range(first, first + (self.count or 1)))

    @property
    def placed(self) -> frozenset[int]:
        """The episodes of the new name of a moved video."""
        return frozenset(number + self.offset for number in self._given)

    @property
    def uncounted(self) -> frozenset[int]:
        """The episodes of the name of a kept video that `plan` does not see
        when it looks for copies, because it counts the number of the `keep`
        rule there."""
        if self.state != 'kept' or not self.rule:
            return frozenset()
        ruled = range(self.rule, self.rule + len(self.named))
        return self.named.difference(ruled)

    @property
    def catalog(self) -> str:
        """The rule of the video."""
        lines = [f"[[rule]]\nmatch = '^{re.escape(self.path)}$'"]
        if self.state == 'moved':
            lines.append("show = 'show.x'\nregular_seasons = 1")
        else:
            action = 'keep' if self.state == 'kept' else 'remove'
            lines.append(f"action = '{action}'")
        if self.rule:
            lines.append(f'season = 1\nepisode = {self.rule}')
        if self.count:
            lines.append(f'episode_count = {self.count}')
        if self.offset:
            lines.append(f'episode_offset = {self.offset}')
        return '\n'.join(lines) + '\n'


class Key(NamedTuple):
    """1 key of the old INFO.yaml. `kind` is `name`, `code`, `range`, or
    `folder`, `episodes` are those that a code or a range names, and
    `sections` are those that hold a value of the key."""

    text: str
    kind: str
    episodes: frozenset[int]
    sections: tuple[str, ...]

    @property
    def scalar(self) -> str:
        """The key as the old file writes it: in quotes with a bracket."""
        return f"'{self.text}'" if '[' in self.text else self.text


class Folder(NamedTuple):
    """The videos of the show folder and the keys of its old INFO.yaml. The
    value of a key is its place in `keys`: the group `G<place>` of its entry
    and the digit of its CRC32 value."""

    videos: tuple[Video, ...]
    keys: tuple[Key, ...]

    @property
    def info(self) -> str:
        """The text of the old INFO.yaml."""
        blocks, values = [], []
        for place, key in enumerate(self.keys):
            if 'entry' in key.sections:
                blocks.append(f'  {key.scalar}:\n    group: G{place}\n')
            if 'crc32' in key.sections:
                values.append(f"  {key.scalar}: 'AAAAAAA{place}'\n")
        crc32 = ['crc32:\n', *values] if values else []
        return ''.join(['files:\n', *blocks, *crc32])

    def write(self, work: Path) -> None:
        """Write the drive and the inputs of `plan` into `work`."""
        files = {video.path: 'video' for video in self.videos}
        for base in (work / 'library', work / 'texts'):
            for path, text in (files | {INFO: self.info}).items():
                target = base / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text)
        for name, text in (
            ('listing', listing_of(work / 'library')),
            ('streams', f'{STREAM_HEADER}\n'),
            ('damage', ''),
            ('crc32', CRC32_HEADER),
        ):
            (work / f'{name}.tsv').write_text(text)
        (work / 'streams.tsv').chmod(0o600)
        (work / 'crc32.tsv').chmod(0o600)

    def catalog(self, kept_line: str) -> str:
        """The catalog, with the line `kept_line` in the rule that removes
        the old INFO.yaml."""
        rule = f"[[rule]]\nmatch = '^{re.escape(INFO)}$'\naction = 'remove'\n"
        return '\n'.join(
            [f'{rule}{kept_line}\n', *(video.catalog for video in self.videos)]
        )

    @property
    def covering(self) -> set[str]:
        """The keys that, as a key of `kept_entries`, cover a video that the
        plan places: each range key of one of its episodes, and the file name
        of each kept video of such an episode that `plan` does not count
        (`Video.uncounted`)."""
        placed = {
            episode
            for video in self.videos
                if video.state == 'moved'
            for episode in video.placed
        }  # fmt: skip
        return {
            *(
                key.text
                for key in self.keys
                    if key.kind == 'range'
                    and key.episodes & placed
            ),
            *(video.name for video in self.videos if video.uncounted & placed),
        }  # fmt: skip

    def held_by(
        self, video: Video, section: str, episodes: frozenset[int]
    ) -> list[Key]:
        """The keys of a section that name a video of `episodes`, the most
        specific one first."""
        keys = [key for key in self.keys if section in key.sections]
        return [
            *(key for key in keys if key.text == video.name),
            *(
                key
                for key in keys
                    if key.kind == 'code'
                    and key.episodes == episodes
            ),
            *(
                key
                for key in keys
                    if key.kind == 'range'
                    and key.episodes & episodes
            ),
            *(
                key
                for key in keys
                    if key.kind == 'folder'
                    and key.text == video.sub
            ),
        ]  # fmt: skip

    def holder(self, video: Video, section: str) -> Key | None:
        """The key of a section that held a video, by its old name."""
        return next(iter(self.held_by(video, section, video.named)), None)

    def claims(self, video: Video, section: str) -> set[tuple[str, int]]:
        """The keys of a section that can hold a video by its name or by its
        rule, each with the episode of a range key, or 0. A key of a kind
        leaves out each wider kind."""
        found = {
            kind: [
                (key.text, episode)
                for episodes in (video.named, video.ruled)
                for key in self.held_by(video, section, episodes)
                    if key.kind == kind
                for episode in (episodes if kind == 'range' else (0,))
                    if kind != 'range'
                    or key == self._first_range(section, episode)
            ]
            for kind in ('name', 'code', 'range', 'folder')
        }  # fmt: skip
        return {*next(filter(None, found.values()), [])}

    def leaves(self, key: Key) -> bool:
        """Whether a key names a removed video and no video that stays, by
        its old name or by its rule."""
        states = {
            video.state
            for video in self.videos
            for episodes in (video.named, video.ruled)
                if key.text in (video.name, video.sub)
                or (key.kind == 'code' and key.episodes <= episodes)
                or (key.kind == 'range' and key.episodes & episodes)
        }  # fmt: skip
        return states == {'removed'}

    def _first_range(self, section: str, episode: int) -> Key | None:
        """The first range key of a section that names an episode."""
        return next(
            (
                key
                for key in self.keys
                    if key.kind == 'range'
                    and section in key.sections
                    and episode in key.episodes
            ),
            None,
        )  # fmt: skip

    def follows(self, video: Video, section: str, copied: bool) -> bool:
        """Whether the values of `holder` follow a moved video. A file name
        always follows. A video whose rule gives another number takes only
        the folder key, and only when no code and no range names one of its
        numbers. A code key, a wider key of 1 of 2 copies, and the range key
        of a video of `drops` must have no second video. No CRC32 value under
        a wider key follows."""
        copied = copied or (
            video.drops and self.holder(video, section).kind == 'range'
        )
        key = self.holder(video, section)
        if key is None or key.kind == 'name':
            return key is not None
        claims = self.claims(video, section)
        if video.named != video.ruled and claims != {(key.text, 0)}:
            return False
        if video.named != video.ruled and key.kind == 'code':
            return False
        if key.kind != 'code' and section == 'crc32':
            return False
        return not (key.kind == 'code' or copied) or not any(
            claims & self.claims(other, section)
            for other in self.videos
                if other != video
        )  # fmt: skip


@st.composite
def folders(draw: st.DrawFn) -> Folder:
    """Draw a folder of 1 to 4 videos, the first of them moved, so that
    `plan` writes a new INFO.yaml, and 1 to 4 keys. No 2 keys name the same
    episodes, because `plan` stops at them."""
    states = ['moved', *draw(st.lists(st.sampled_from(STATES), max_size=3))]
    alone = states.count('removed') == len(states) - 1
    videos = [
        draw(videos_of(word, state, alone))
        for word, state in zip(WORDS, states)
    ]
    texts = {
        's01' + ''.join(f'e{number:02}' for number in episodes): (
            'code',
            frozenset(episodes),
        )
        for episodes in KEY_EPISODES
    }
    texts |= {text: ('range', frozenset(RANGES[text])) for text in RANGES}
    texts['s01'] = 'folder', frozenset()
    texts |= {video.name: ('name', frozenset()) for video in videos}
    drawn = st.lists(
        st.sampled_from([*texts]), min_size=1, max_size=4, unique=True
    )
    keys = []
    for text in draw(drawn):
        kind, episodes = texts[text]
        cased = text
        if kind in ('code', 'range'):
            cased = draw(st.sampled_from((text, text.upper())))
        sections = draw(st.sampled_from(SECTIONS))
        keys.append(Key(cased, kind, episodes, sections))
    return Folder(tuple(videos), tuple(keys))


STATES = ('moved', 'kept', 'removed')


@st.composite
def videos_of(draw: st.DrawFn, word: str, state: str, alone: bool) -> Video:
    """Draw a video in `state`. The rule of a moved video gives a number to
    each name without a number, because `plan` stops at an episode without
    one, and the rule of a kept video can hold a number too. Only a video that
    is `alone`, with no other video that stays, stays at episode 264. Beside
    another video, the new names take 3 digits, and `check` can report the
    width of an old name or a kept video without an entry."""
    forms = [form for form in FORMS if state != 'kept' or not form.other]
    form, number = draw(st.sampled_from(forms)), draw(st.integers(1, 3))
    sub = draw(st.sampled_from(('', 's01')))
    rule = count = offset = 0
    if state == 'moved':
        numbered = form.count and (alone or not form.other)
        rule = draw(st.integers(0 if numbered else 1, 3))
        count = draw(st.sampled_from((0, 0, 1, 2)))
        offset = draw(st.sampled_from((0, 0, 10)))
    elif state == 'kept':
        rule = draw(st.sampled_from((0, 0, 1, 2)))
    return Video(form, number, word, state, sub, rule, count, offset)


def run(folder: Folder) -> 'Run':
    """Write the inputs of `folder`, and run `plan` and `check` on them. A
    `kept_entries` line that `plan` prints goes into the catalog of a second
    run."""
    with work_folder() as work:
        folder.write(work)
        catalog = work / 'catalog.toml'
        catalog.write_text(folder.catalog(''))
        planned, out, line = call('plan', *plan_options(work)), 'out', ''
        found = re.search(r'^kept_entries = .*$', planned.stdout, re.MULTILINE)
        if planned.code and found:
            out, line = 'again', found[0]
            catalog.write_text(folder.catalog(line))
            planned = call('plan', *plan_options(work, out))
        plan = work / out / 'plan.tsv'
        checked = call(
            'check', '--listing', str(work / 'listing.tsv'),
            '--plan', str(plan), '--catalog', str(catalog),
        )  # fmt: skip
        new = work / out / 'preview' / INFO
        return Run(
            folder,
            planned,
            checked,
            tuple(re.findall(r'"([^"]+)"', line)),
            plan.read_text() if plan.exists() else '',
            new.read_text() if new.exists() else '',
        )


class Run(NamedTuple):
    """The drawn folder, the outcomes of `plan` and `check` on it, the keys
    of `kept_entries`, the plan, and the new INFO.yaml."""

    folder: Folder
    planned: Outcome
    checked: Outcome
    kept: tuple[str, ...]
    plan: str
    text: str

    @property
    def problems(self) -> list[str]:
        """The problems that `check` reports, without its last line."""
        if not self.checked.code:
            return []
        lines = f'{self.checked.stdout}{self.checked.stderr}'.splitlines()
        # The limit: a stem that starts another stem comes from the names.
        return [
            line
            for line in lines
                if ' is a prefix of ' not in line
                and not line.startswith('check failed: ')
                and line not in self._keyless
        ]  # fmt: skip

    @property
    def _keyless(self) -> set[str]:
        """The `check` line of each kept video whose `keep` rule gives another
        number than its name, and of each placed video of an episode of that
        name without a copy mark and without a key of its own."""
        # The limit: `plan` counts the kept video under the number of its rule,
        # and `check` under its name. So `plan` sees no copy. When it gives the
        # placed video a range key, `check` asks for a key of each of the 2.
        pairs = [
            (kept, placed)
            for kept in self.folder.videos
            for placed in self.folder.videos
                if placed.state == 'moved'
                and kept.uncounted & self._new_episodes(placed)
                and not self._copied(placed)
                and f'  {self._new_name(placed)}:' not in self._entries
        ]  # fmt: skip
        return {
            f'video without its own INFO.yaml key: {self._targets[video.path]}'
            for pair in pairs
            for video in pair
        }

    def _new_episodes(self, video: Video) -> set[int]:
        """The episodes of the new name of a placed video."""
        found = re.findall(r'(?<=\d)e(\d+)', self._new_name(video))
        return {*map(int, found)}

    def _new_name(self, video: Video) -> str:
        """The new file name of a video."""
        return self._targets[video.path].rpartition('/')[2]

    @property
    def said(self) -> str:
        """The output of `plan`."""
        return self.planned.stdout + self.planned.stderr

    @property
    def left_out(self) -> set[str]:
        """The keys that a stop asks to leave out of `kept_entries`."""
        found = re.search('leave out (.*?), which also covers', self.said)
        return {*re.findall('"([^"]+)"', found[1])} if found else set()

    @property
    def covered(self) -> tuple[int, set[str]]:
        """The count of the new videos and the CRC32 keys that a stop at kept
        CRC32 values names. The new name of a video can leave out its
        word."""
        found = re.search(
            r'cover new files: ([^;]*); folder [^;]*: crc32 ([^;\n]*)',
            self.said,
        )
        if found is None:
            return NO_STRAYS
        names, keys = found.groups()
        return len(names.split(', ')), {*keys.split(', ')}

    @property
    def strays(self) -> tuple[int, set[str]]:
        """`covered` by the model: the videos of `_new_videos` of each key
        without an `_answerer`, and those keys. A later plan could give such a
        video the value of another file."""
        keys = [
            key.text
            for key in self.folder.keys
                if self._answerer(key) is None
            for _ in self._new_videos(key)
        ]  # fmt: skip
        return len(keys), {*keys}

    @property
    def _staying(self) -> list[Video]:
        """The videos that the plan does not remove."""
        return [
            video
            for video in self.folder.videos
                if video.state != 'removed'
        ]  # fmt: skip

    def _new_videos(self, key: Key) -> list[Video]:
        """The moved videos without a CRC32 value that get exactly the
        episodes of a code key, and whose old name does not give them. The
        value of the key stays beside `kept_entries` and follows no moved
        video."""
        if (
            not self.kept
            or key.kind != 'code'
            or 'crc32' not in key.sections
            or any(self._crc32_key(video) == key for video in self._staying)
        ):
            return []
        return [
            video
            for video in self._staying
                if video.state == 'moved'
                and video.placed == key.episodes != video.named
                and self._crc32_key(video) is None
        ]  # fmt: skip

    def _answerer(self, key: Key) -> Video | None:
        """The kept video that alone claims the CRC32 value of a code key
        (`Folder.claims`), or None."""
        claimers = [
            video
            for video in self.folder.videos
                if (key.text, 0) in self.folder.claims(video, 'crc32')
        ]  # fmt: skip
        alone = len(claimers) == 1 and claimers[0].state == 'kept'
        return claimers[0] if alone else None

    def _crc32_key(self, video: Video) -> Key | None:
        """The old key whose CRC32 value stands under the file name of a video
        that stays: the key of a kept file name, or the key of a value that
        follows a moved video. The value of a code key of `kept_entries`
        follows no video."""
        key = self.folder.holder(video, 'crc32')
        if key is None:
            return None
        if video.state == 'kept':
            return key if key.kind == 'name' else None
        follows = self.folder.follows(video, 'crc32', False)
        return key if follows and key.text not in self.kept else None

    @property
    def held(self) -> dict[tuple[str, str], set[str]]:
        """The keys of the new INFO.yaml that hold each old value, by the
        old key and the section. Only a key of an entry can be a new range
        key."""
        held: dict[tuple[str, str], set[str]] = {}
        for section, key, value in self._values:
            old = self.folder.keys[int(value)].text
            alone = section == 'crc32' or key in self.kept
            files = {key} if alone else self._files(key)
            held.setdefault((old, section), set()).update(files)
        return held

    @property
    def _values(self) -> list[tuple[str, str, str]]:
        """The section, the key, and the place in `Folder.keys` of each old
        value in the new INFO.yaml."""
        entry = r"^  '?([^ '].*?)'?:\n    group: G(\d)$"
        crc32 = r"^  '?([^ '].*?)'?: 'AAAAAAA(\d)'$"
        return [
            (section, *found)
            for section, form in (('entry', entry), ('crc32', crc32))
            for found in re.findall(form, self.text, re.MULTILINE)
        ]

    def _files(self, key: str) -> set[str]:
        """The new file names that a new key names. The new file gives 1
        range key to videos with the same values that follow each other."""
        span = re.fullmatch(r's01e(\d+)-s01e(\d+)', key)
        if span is None:
            return {key}
        first, last = map(int, span.groups())
        return {
            name
            for name in self._new_names
            for code in re.findall(r'^show\.x\.s01e(\d+)', name)
                if first <= int(code) <= last
                and f'  {name}:' not in self._entries
        }  # fmt: skip

    @property
    def _new_names(self) -> list[str]:
        """The new name of each file of the plan that stays in the library
        folder."""
        return [
            target.rpartition('/')[2]
            for target in self._targets.values()
                if target.startswith(f'{FOLDER}/')
        ]  # fmt: skip

    @property
    def _entries(self) -> str:
        """The section `files` of the new INFO.yaml."""
        return self.text.partition('\ncrc32:\n')[0]

    @property
    def expected(self) -> dict[tuple[str, str], set[str]]:
        """`held` by the model: the old key for a key of `kept_entries`,
        else the new name of each video that takes its values
        (`Folder.follows`). Beside `kept_entries`, a CRC32 value that no
        video takes stays under its key, but not under the file name of a
        file that leaves. The value of a key with `_new_videos` goes to its
        `_answerer`."""
        gone = {
            video.name
            for video in self.folder.videos
                if video.state == 'removed'
        }  # fmt: skip
        expected = {}
        for key in self.folder.keys:
            for section in key.sections:
                found = {
                    self._new_name(video)
                    for video in self._takers(key, section)
                }
                stays = self.kept and section == 'crc32'
                if key.text in self.kept or (
                    stays and not found and key.text not in gone
                ):
                    found = {key.text}
                if section == 'crc32' and self._new_videos(key):
                    found = {self._new_name(self._answerer(key))}
                if found:
                    expected[key.text, section] = found
        return expected

    @property
    def lines(self) -> dict[str, str]:
        """The value of each line `episodes` of the new INFO.yaml, by the key
        of its entry."""
        form = r"^  '?([^ '].*?)'?:\n(?:    group: .*\n)?    episodes: (.+)$"
        return dict(re.findall(form, self.text, re.MULTILINE))

    @property
    def expected_lines(self) -> dict[str, str]:
        """`lines` by the model: each video of `Video.recorded` has a line,
        from the episode of its new name, with as many episodes as its old
        name states. An entry of `kept_entries` stands as it is, and a copy can
        stay under a kept range key without an entry."""
        expected = {}
        for video in self.folder.videos:
            name = self._new_name(video)
            bare = f'  {name}:' not in self._entries
            under_kept = bare and self.kept and self._copied(video)
            if not video.recorded or video.name in self.kept or under_kept:
                continue
            [digits] = re.findall(r'^show\.x\.s01e(\d+)', name)
            last = int(digits) + len(video.named) - 1
            expected[name] = f's01e{digits}-s01e{last:0{len(digits)}}'
        return expected

    def _takers(self, key: Key, section: str) -> list[Video]:
        """The moved videos that take the value of `key` in a section."""
        return [
            video
            for video in self.folder.videos
                if video.state == 'moved'
                and self.folder.holder(video, section) == key
                and self.folder.follows(video, section, self._copied(video))
        ]  # fmt: skip

    def _copied(self, video: Video) -> bool:
        """Whether the plan places a video as 1 of 2 or more copies."""
        return '.copy' in self._targets[video.path]

    @property
    def _targets(self) -> dict[str, str]:
        """The new path of each file of the plan, by its old path."""
        rows = [line.split('\t') for line in self.plan.splitlines()]
        return {row[1]: row[2] for row in rows}

    @property
    def named(self) -> Counter[str]:
        """The keys that the output of `plan` names, with their counts."""
        return Counter({
            key.text: len(found)
            for key in self.folder.keys
            for found in [
                re.findall(
                    rf"(?<![\w.-]){re.escape(key.text)}'? of {INFO}", self.said
                )
            ]
                if found
        })  # fmt: skip

    @property
    def lost(self) -> set[str]:
        """The keys with a value that the model gives to no file, without
        those of `Folder.leaves`."""
        return {
            key.text
            for key in self.folder.keys
            for section in key.sections
                if (key.text, section) not in self.expected
                and not self.folder.leaves(key)
        }  # fmt: skip

    @property
    def refused(self) -> set[str]:
        """The keys that held a moved video and whose values do not follow
        it."""
        return {
            key.text
            for video in self.folder.videos
                if video.state == 'moved'
            for section in ('entry', 'crc32')
            for key in [self.folder.holder(video, section)]
                if key
                and video not in self._takers(key, section)
        }  # fmt: skip

    @property
    def foreign(self) -> list[str]:
        """The code keys of `kept_entries` with an episode that no kept
        video holds."""
        held = {
            episode
            for video in self.folder.videos
                if video.state == 'kept'
            for episode in video.named
        }  # fmt: skip
        return [
            key.text
            for key in self.folder.keys
                if key.text in self.kept
                and not key.episodes <= held
                and key.kind == 'code'
        ]  # fmt: skip

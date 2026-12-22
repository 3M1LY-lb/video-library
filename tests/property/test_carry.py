"""Properties of the carry of old INFO.yaml values, on the drawn inputs of
`carry_inputs`.

Each test reads the new INFO.yaml in the `preview/` folder of the plan,
which holds each INFO.yaml that the apply step creates. The bound of each
test: the show has 1 old INFO.yaml, each of its entries holds only a
`group`, of its video or of the show, which no rule key and no input of
the run sets, and `kept_entries` lists each kept video and no moved video.
"""

import re
from typing import NamedTuple
from unittest import TestCase

from hypothesis import assume, given

from tests.property.strategies import (
    VERIFIED_ON,
    Episode,
    Show,
    carry_inputs,
    plan_options,
)
from tests.property.tool import Outcome, call, work_folder

# A range key of season 1: its first and its last episode number.
RANGE_KEY = re.compile(r's01e([0-9]+)-s01e([0-9]+)')


class CarryTests(TestCase):
    """Property tests for video_library.cli.main, command `plan`: the
    values that the new INFO.yaml takes from the old one."""

    @given(carry_inputs())
    def test_entries(t, show: Show) -> None:
        """Each line of the old entry of a kept or moved video stands in
        the new INFO.yaml, in the entry that covers the new name of that
        video, and `check` passes the plan. The bound: that entry is the
        entry of its file name or of a range key of its episodes, because
        the strategies draw episodes only."""
        old = entries(show.info)

        ret = carry(show)

        t.assertEqual((ret.planned.code, ret.checked.code), (0, 0), ret)
        t.assertEqual(
            {name: lines & ret.entry(name) for name, lines in old.items()},
            old,
            ret.text,
        )

    @given(carry_inputs())
    def test_range_keys(t, show: Show) -> None:
        """Each range key of the new INFO.yaml starts at the first and ends
        at the last video that it stands for, each of these videos holds
        the same old value, and no other key covers one of them. The bound:
        each video holds the same stream values, and an arrival holds no
        old value."""
        ret = carry(show)

        t.assertEqual(ret.planned.code, 0, ret.planned)
        t.assertEqual(
            ret.spans, {key: Span(key, 1, []) for key in ret.spans}, ret.text
        )

    @given(carry_inputs())
    def test_crc32(t, show: Show) -> None:
        """Each CRC32 value of the old INFO.yaml stands unchanged in the
        new INFO.yaml, under the new file name of its video. The bound: no
        row of the CRC32 table tests a kept or moved video."""
        old = crc32_values(show.info)

        ret = carry(show)

        t.assertEqual(ret.planned.code, 0, ret.planned)
        t.assertEqual({name: ret.crc32(name) for name in old}, old, ret.text)

    @given(carry_inputs())
    def test_oldest_date(t, show: Show) -> None:
        """Beside a carried CRC32 value, the old value of a moved video,
        the new INFO.yaml holds the oldest test date of its values, or no
        date when a value has none. The bound: the old values share the 1
        date of the old file, and each arrival with a CRC32 tag passes the
        test of the run, on the date of the run."""
        assume(carries(show))
        expected = min(value_dates(show))

        ret = carry(show)

        t.assertEqual(ret.planned.code, 0, ret.planned)
        t.assertEqual(ret.verified, expected, ret.text)

    @given(carry_inputs())
    def test_one_date(t, show: Show) -> None:
        """Without a carried CRC32 value, the new INFO.yaml holds the test
        date of its CRC32 values when they share 1 date, and no date when
        they hold 2 dates or a value without a date. The bound: as for
        `test_oldest_date`."""
        assume(not carries(show))
        dates = value_dates(show)
        expected = min(dates) if len(dates) == 1 else ''

        ret = carry(show)

        t.assertEqual(ret.planned.code, 0, ret.planned)
        t.assertEqual(ret.verified, expected, ret.text)


def entries(text: str) -> dict[str, set[str]]:
    """The value lines of each entry under `files:` in the INFO.yaml
    `text`, by its key."""
    return {
        key: set(lines.splitlines())
        for key, lines in re.findall(
            r'^  (\S+):\n((?:    .*\n)*)', text, re.MULTILINE
        )
    }


def carry(show: Show) -> 'Carry':
    """Write the inputs of `show`, and run `plan` and `check` on them."""
    with work_folder() as work:
        show.write(work)
        plan = work / 'out' / 'plan.tsv'
        info = work / 'out' / 'preview' / 'shows' / show.name / 'INFO.yaml'
        planned = call('plan', *plan_options(work))
        checked = call(
            'check', '--listing', str(work / 'listing.tsv'),
            '--plan', str(plan), '--catalog', str(work / 'catalog.toml'),
        )  # fmt: skip
        return Carry(
            show,
            planned,
            checked,
            info.read_text() if info.exists() else '',
        )


class Carry(NamedTuple):
    """The drawn show, the outcomes of `plan` and `check` on it, and the
    text of the new INFO.yaml."""

    show: Show
    planned: Outcome
    checked: Outcome
    text: str

    def entry(self, old_name: str) -> set[str]:
        """The value lines of the new entry that covers the video with the
        old file name `old_name`: the entry of its new file name, else of
        a range key of its episode."""
        name = self._names.get(old_name, '')
        new = entries(self.text)
        keys = sorted(
            (key for key in new if covers(key, name)),
            key=lambda key: key != name,
        )
        return new[keys[0]] if keys else set()

    def crc32(self, old_name: str) -> str:
        """The new CRC32 value of the video with the old file name
        `old_name`, or ''."""
        return crc32_values(self.text).get(self._names.get(old_name, ''), '')

    @property
    def verified(self) -> str:
        """The test date of the new INFO.yaml, or ''."""
        return verified_date(self.text)

    @property
    def spans(self) -> dict[str, 'Span']:
        """The videos inside the span of each range key of the new
        INFO.yaml (`Span`), by that key."""
        return {
            key: self._span(key, int(found[1]), int(found[2]))
            for key in entries(self.text)
                if (found := RANGE_KEY.fullmatch(key))
        }  # fmt: skip

    def _span(self, key: str, first: int, last: int) -> 'Span':
        """The videos of the show with an episode number from `first` to
        `last`, the span of the range key `key`."""
        videos = [
            episode
            for episode in episodes(self.show)
                if first <= episode.number <= last
        ]  # fmt: skip
        names = [new_name(self.show, episode) for episode in videos]
        others = [
            other
            for other in entries(self.text)
                if other != key
                and any(covers(other, name) for name in names)
        ]  # fmt: skip
        return Span(
            range_key(self.show, videos),
            len({self._values[episode.number] for episode in videos}),
            others,
        )

    @property
    def _names(self) -> dict[str, str]:
        """The new file name of each kept or moved video (`new_name`), by
        its old file name, which holds 2 digits."""
        return {
            file_name(self.show, episode, 2): new_name(self.show, episode)
            for episode in (*self.show.kept, *self.show.moved)
        }

    @property
    def _values(self) -> dict[int, str]:
        """The old value of each video of the show, by its episode number:
        the group of its old entry, or '' for an arrival."""
        old = {
            episode.number: episode.group or self.show.group
            for episode in (*self.show.kept, *self.show.moved)
        }
        return {episode.number: '' for episode in self.show.arrivals} | old


def covers(key: str, name: str) -> bool:
    """Whether the entry key `key` covers the video of season 1 with the
    file name `name`: as that name, or as a range of episodes that holds
    its episode."""
    episode = re.search(r'[.]s01e([0-9]+)[.]', name)
    span = RANGE_KEY.fullmatch(key)
    if key == name:
        return True
    return bool(
        episode and span and int(span[1]) <= int(episode[1]) <= int(span[2])
    )


def crc32_values(text: str) -> dict[str, str]:
    """The CRC32 value of each file name under `crc32:` in the INFO.yaml
    `text`."""
    return dict(re.findall(r"^  (\S+): '([0-9A-F]{8})'$", text, re.MULTILINE))


def verified_date(text: str) -> str:
    """The date under `crc32_verified` in the INFO.yaml `text`, or ''."""
    found = re.search(r'^crc32_verified: (.*)$', text, re.MULTILINE)
    return found[1] if found else ''


def episodes(show: Show) -> list[Episode]:
    """Each video of `show`: the kept videos, the moved videos, and the
    arrivals."""
    return [*show.kept, *show.moved, *show.arrivals]


def new_name(show: Show, episode: Episode) -> str:
    """The file name of the video of `episode` in the season folder after
    the plan. The README rule on new names: the show name, the episode
    code, the title, and the extension, with the digits of the folder
    (`digits`) in each episode number."""
    return file_name(show, episode, digits(show))


def file_name(show: Show, episode: Episode, width: int) -> str:
    """The library name of the video of `episode`, with `width` digits in
    its episode number."""
    return f'{show.name}.s01e{episode.number:0{width}d}.{episode.title}.mkv'


def digits(show: Show) -> int:
    """The digits of each episode number in the season folder after the
    plan. The README rule for a folder without `episode_digits`: 3 when a
    video of the folder has a number of 100 or more, else 2."""
    return 3 if max(episode.number for episode in episodes(show)) >= 100 else 2


def range_key(show: Show, videos: list[Episode]) -> str:
    """The range key from the first to the last of `videos`, with the
    digits of the folder (`digits`) at each end, and episode 0 for no
    video."""
    numbers = [episode.number for episode in videos]
    width = digits(show)
    first, last = min(numbers, default=0), max(numbers, default=0)
    return f's01e{first:0{width}d}-s01e{last:0{width}d}'


class Span(NamedTuple):
    """The videos inside the span of 1 range key: the range key from the
    first to the last of them, the count of their distinct old values,
    and each other key of the new INFO.yaml that covers one of them."""

    key: str
    values: int
    others: list[str]


def carries(show: Show) -> bool:
    """Whether a moved video of `show` carries a CRC32 value of the old
    INFO.yaml."""
    return any(episode.crc32 for episode in show.moved)


def value_dates(show: Show) -> set[str]:
    """The test date of each CRC32 value of the new INFO.yaml of `show`:
    the date of the old file for an old value, '' for none, and the date
    of the run for an arrival with a CRC32 tag."""
    dates = set()
    if any(episode.crc32 for episode in (*show.kept, *show.moved)):
        dates.add(show.verified)
    if any(episode.crc32 for episode in show.arrivals):
        dates.add(VERIFIED_ON)
    return dates

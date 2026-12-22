"""Hypothesis strategies for the inputs of `plan`: a show folder of the
library and the videos that arrive for it.

Each drawn input is valid by construction, so `plan` writes a plan for
each one and stops at none: each file fits a rule of the catalog, each
video has 1 stream row, no 2 videos share an episode number, and the
catalog holds a `remove` rule with `kept_entries` for the old INFO.yaml
only when a video arrives or moves. The strategies draw episodes of
season 1 only, with no subtitle, film, or image. The old INFO.yaml holds
the CRC32 values of some of its videos, with 1 test date or none, and
the CRC32 table holds 1 passed row per arrival with a CRC32 tag. Each
name takes its letters from a small synthetic alphabet that no release
tag uses.
"""

import re
from pathlib import Path
from typing import NamedTuple

from hypothesis import strategies as st

from tests.cli.test_cli import STREAM_HEADER, listing_of

# The letters of each drawn word.
LETTERS = 'jkqvz'
# A small pool, so that 2 videos often share a title and only their
# episode numbers tell their names apart.
TITLES = st.sampled_from(('jj', 'kk'))
# A kept or moved video has a library name with 2 digits for its episode.
KEPT_NUMBERS = st.integers(1, 99)
# An arrival from episode 100 on gives its folder 3 digits.
ARRIVAL_NUMBERS = st.integers(1, 120)
# The size of each video, in bytes.
VIDEO_SIZE = 10
# The fields of a stream row after its path.
STREAM_FACTS = '\t10\tMatroska\t60\t\tAVC\t\t1920\t1080\t8\t\t\ten:AAC:2:\t\t'
CRC32_HEADER = 'path\tsize\texpected\tactual\tresult\n'
KEEP_RULE = "[[rule]]\nmatch = '^shows/'\naction = 'keep'\n"
VERIFIED_ON = '2001-02-03'
# The test date of the old INFO.yaml: none, 2 dates before the run, or
# the date of the run.
VERIFIED_DATES = ('', '2000-01-01', '2000-06-15', VERIFIED_ON)


def held_show_inputs() -> st.SearchStrategy['Show']:
    """A show folder that the library holds, with 1 to 3 kept videos and
    its old INFO.yaml, 0 to 2 videos that a rule moves into its season
    folder, and 0 to 2 videos that arrive for it."""
    return shows(kept=(1, 3), arrivals=(0, 2), moved=(0, 2))


def carry_inputs() -> st.SearchStrategy['Show']:
    """A show folder of `held_show_inputs` with 1 or 2 arrivals, so that
    `plan` writes a new INFO.yaml for it."""
    return shows(kept=(1, 3), arrivals=(1, 2), moved=(0, 2))


def arrival_inputs() -> st.SearchStrategy['Show']:
    """1 to 3 videos that arrive for a show that the library does not hold
    yet."""
    return shows(kept=(0, 0), arrivals=(1, 3))


@st.composite
def shows(
    draw: st.DrawFn,
    kept: tuple[int, int],
    arrivals: tuple[int, int],
    moved: tuple[int, int] = (0, 0),
) -> 'Show':
    """Draw a show with a number of kept videos in the range `kept`, of
    moved videos in the range `moved`, and of arrivals in the range
    `arrivals`. No 2 videos share an episode number."""
    kept_lists = st.lists(
        KEPT_NUMBERS, min_size=kept[0], max_size=kept[1], unique=True
    )
    kept_numbers = draw(kept_lists)
    moved_lists = st.lists(
        KEPT_NUMBERS.filter(lambda number: number not in kept_numbers),
        min_size=moved[0],
        max_size=moved[1],
        unique=True,
    )
    library_numbers = kept_numbers + draw(moved_lists)
    free_numbers = ARRIVAL_NUMBERS.filter(
        lambda number: number not in library_numbers
    )
    arrival_lists = st.lists(
        free_numbers, min_size=arrivals[0], max_size=arrivals[1], unique=True
    )
    numbers = library_numbers + draw(arrival_lists)
    title_lists = st.lists(
        TITLES, min_size=len(numbers), max_size=len(numbers)
    )
    crc32_lists = st.lists(
        st.booleans(), min_size=len(numbers), max_size=len(numbers)
    )
    # '' takes the group of the show, so that some old entries share it.
    # An arrival has no old entry, so nothing reads its group.
    groups = st.one_of(st.just(''), words().map(str.upper))
    group_lists = st.lists(
        groups, min_size=len(numbers), max_size=len(numbers)
    )
    episodes = [
        Episode(*row)
        for row in zip(
            numbers, draw(title_lists), draw(crc32_lists), draw(group_lists)
        )
    ]
    return Show(
        name=draw(names()),
        group=draw(words()).upper(),
        kept=tuple(episodes[: len(kept_numbers)]),
        arrivals=tuple(episodes[len(library_numbers) :]),
        moved=tuple(episodes[len(kept_numbers) : len(library_numbers)]),
        verified=draw(st.sampled_from(VERIFIED_DATES)),
    )


class Episode(NamedTuple):
    """1 video of season 1 of the show. `crc32` states whether the video
    holds a CRC32 value: in the old INFO.yaml for a video of the library,
    in a tag of its name for an arrival. `group` is the group of the old
    entry of a video of the library, or '' for the group of the show."""

    number: int
    title: str
    crc32: bool = False
    group: str = ''

    @property
    def crc32_value(self) -> str:
        """The CRC32 value of the video: its episode number in 8 hex
        digits."""
        return f'{self.number:08X}'

    @property
    def crc32_tag(self) -> str:
        """The CRC32 tag of the release name, or '' without a CRC32
        value."""
        return f'.[{self.crc32_value}]' if self.crc32 else ''


def names() -> st.SearchStrategy[str]:
    """A name of 1 or 2 words, joined by a dot."""
    return st.lists(words(), min_size=1, max_size=2).map('.'.join)


def words() -> st.SearchStrategy[str]:
    """A word of 2 to 4 letters of `LETTERS`."""
    return st.text(LETTERS, min_size=2, max_size=4)


class Show(NamedTuple):
    """A show folder of the library, the videos that it keeps, the videos
    that arrive for it, and the videos that a rule moves into its season
    folder. `group` is the group of each old entry whose video holds no
    group of its own. `verified` is the CRC32 test date of the old
    INFO.yaml, or '' for none."""

    name: str
    group: str
    kept: tuple[Episode, ...]
    arrivals: tuple[Episode, ...]
    moved: tuple[Episode, ...] = ()
    verified: str = ''

    def write(self, work: Path) -> None:
        """Write the drive into `work/library`, and the inputs of `plan`
        into `work`."""
        library = work / 'library'
        for path, data in self.drive.items():
            target = library / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        (work / 'listing.tsv').write_text(listing_of(library))
        (work / 'streams.tsv').write_text(self.streams)
        (work / 'damage.tsv').write_text('')
        (work / 'crc32.tsv').write_text(self.crc32_table)
        (work / 'catalog.toml').write_text(self.catalog)
        (work / 'texts').mkdir()
        if self.kept:
            text = work / 'texts' / self._info_path
            text.parent.mkdir(parents=True)
            text.write_text(self.info)

    @property
    def drive(self) -> dict[str, bytes]:
        """The bytes of each file of the drive, by its path. Each video
        holds its episode number in each byte."""
        files = {
            path: bytes([episode.number]) * VIDEO_SIZE
            for path, episode in zip(self._videos, self._episodes)
        }
        if self.kept:
            files[self._info_path] = self.info.encode()
        return files

    @property
    def _videos(self) -> list[str]:
        """The path of each video: the kept videos, the moved videos, then
        the arrivals."""
        return [*self._kept_paths, *self._moved_paths, *self._arrival_paths]

    @property
    def _kept_paths(self) -> list[str]:
        """The path of each kept video in its season folder."""
        return [f'shows/{self.name}/s01/{name}' for name in self._kept_names]

    @property
    def _kept_names(self) -> list[str]:
        """The library name of each kept video."""
        return [self._library_name(episode) for episode in self.kept]

    def _library_name(self, episode: Episode) -> str:
        """The library name of the video of `episode`."""
        return f'{self.name}.s01e{episode.number:02}.{episode.title}.mkv'

    @property
    def _moved_paths(self) -> list[str]:
        """The path of each moved video: in the show folder, outside its
        season folder."""
        return [
            f'shows/{self.name}/{self._library_name(episode)}'
            for episode in self.moved
        ]

    @property
    def _arrival_paths(self) -> list[str]:
        """The path of each arrival: a release name in title case, with
        the CRC32 tag of the arrival."""
        return [
            f'staging/{self._release_name}.S01E{episode.number:02}.'
            f'{title_case(episode.title)}{episode.crc32_tag}.mkv'
            for episode in self.arrivals
        ]

    @property
    def _release_name(self) -> str:
        """The name of the show in a release name."""
        return title_case(self.name)

    @property
    def _episodes(self) -> list[Episode]:
        """Each episode, in the order of `_videos`."""
        return [*self.kept, *self.moved, *self.arrivals]

    @property
    def _info_path(self) -> str:
        """The path of the old INFO.yaml of the show folder."""
        return f'shows/{self.name}/INFO.yaml'

    @property
    def info(self) -> str:
        """The text of the old INFO.yaml: 1 entry per kept or moved video,
        then the CRC32 values of these videos."""
        return f'files:\n{self._entries}{self._crc32_lines}'

    @property
    def _entries(self) -> str:
        """The lines of the entry of each kept or moved video, with the
        group of that video, else the group of the show."""
        return ''.join(
            f'  {self._library_name(episode)}:\n'
            f'    group: {episode.group or self.group}\n'
            for episode in self._old_episodes
        )

    @property
    def _old_episodes(self) -> list[Episode]:
        """Each episode of the old INFO.yaml: the kept videos, then the
        moved videos."""
        return [*self.kept, *self.moved]

    @property
    def _crc32_lines(self) -> str:
        """The `crc32:` block of the old INFO.yaml, or '' when no kept or
        moved video holds a CRC32 value."""
        if not self._crc32_values:
            return ''
        return f'crc32:\n{self._crc32_values}{self._verified_line}'

    @property
    def _crc32_values(self) -> str:
        """The line of the CRC32 value of each kept or moved video that
        holds one."""
        return ''.join(
            f"  {self._library_name(episode)}: '{episode.crc32_value}'\n"
            for episode in self._old_episodes
                if episode.crc32
        )  # fmt: skip

    @property
    def _verified_line(self) -> str:
        """The line of the test date `verified`, or '' without a date."""
        if not self.verified:
            return ''
        return f'crc32_verified: {self.verified}\n'

    @property
    def streams(self) -> str:
        """The stream table: 1 row per video."""
        return f'{STREAM_HEADER}\n' + ''.join(
            f'{path}{STREAM_FACTS}\n' for path in self._videos
        )

    @property
    def crc32_table(self) -> str:
        """The CRC32 table: 1 passed row per arrival with a CRC32 tag."""
        return CRC32_HEADER + ''.join(
            f'{path}\t{VIDEO_SIZE}\t{episode.crc32_value}\t'
            f'{episode.crc32_value}\tok\n'
            for path, episode in zip(self._arrival_paths, self.arrivals)
                if episode.crc32
        )  # fmt: skip

    @property
    def catalog(self) -> str:
        """The catalog: a `remove` rule with `kept_entries` for the old
        INFO.yaml when a video arrives or moves, a rule that places each
        moved video, a `keep` rule for the library folder, and a rule that
        places each arrival."""
        rules = []
        if self.kept and (self.arrivals or self.moved):
            rules.append(self._remove_rule)
        if self.moved:
            rules.append(self._moved_rule)
        if self.kept:
            rules.append(KEEP_RULE)
        if self.arrivals:
            rules.append(self._arrival_rule)
        return '\n'.join(rules)

    @property
    def _remove_rule(self) -> str:
        """The rule that removes the old INFO.yaml and keeps its
        entries."""
        return (
            '[[rule]]\n'
            f"match = '^shows/{re.escape(self.name)}/INFO[.]yaml$'\n"
            "action = 'remove'\n"
            f'kept_entries = [{self._kept_entries}]\n'
        )

    @property
    def _kept_entries(self) -> str:
        """The items of the TOML array `kept_entries`."""
        return ', '.join(f"'{name}'" for name in self._kept_names)

    @property
    def _moved_rule(self) -> str:
        """The rule that places each moved video in its season folder."""
        return (
            '[[rule]]\n'
            f"match = '^shows/{re.escape(self.name)}/[^/]*[.]mkv$'\n"
            f"show = '{self.name}'\n"
            'regular_seasons = 2\n'
        )

    @property
    def _arrival_rule(self) -> str:
        """The rule that places each arrival in the show folder."""
        return (
            '[[rule]]\n'
            "match = '^staging/'\n"
            f"show = '{self.name}'\n"
            'regular_seasons = 2\n'
        )


def title_case(name: str) -> str:
    """Return `name` with a capital letter at the start of each word."""
    return '.'.join(word.capitalize() for word in name.split('.'))


def plan_options(work: Path, out: str = 'out') -> list[str]:
    """Return the options of `plan` for the inputs that `Show.write`
    writes into `work`, with the plan folder `work/<out>`."""
    return [
        '--listing', str(work / 'listing.tsv'),
        '--streams', str(work / 'streams.tsv'),
        '--damage', str(work / 'damage.tsv'),
        '--crc32', str(work / 'crc32.tsv'),
        '--texts', str(work / 'texts'),
        '--catalog', str(work / 'catalog.toml'),
        '--verified-on', VERIFIED_ON,
        '--out', str(work / out),
    ]  # fmt: skip

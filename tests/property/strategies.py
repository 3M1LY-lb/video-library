"""Hypothesis strategies for the inputs of `plan`: a show folder of the
library and the videos that arrive for it.

Each drawn input is valid by construction, so `plan` writes a plan for
each one and stops at none: each file fits a rule of the catalog, each
video has 1 stream row, no 2 videos share an episode number, and the
catalog holds a `remove` rule with `kept_entries` for the old INFO.yaml
only when a video arrives. The strategies draw episodes of season 1
only, with no subtitle, film, image, or CRC32 tag. Each name takes its
letters from a small synthetic alphabet that no release tag uses.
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
# A kept video has a library name with 2 digits for its episode.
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


def held_show_inputs() -> st.SearchStrategy['Show']:
    """A show folder that the library holds, with 1 to 3 kept videos and
    its old INFO.yaml, and 0 to 2 videos that arrive for it."""
    return shows(kept=(1, 3), arrivals=(0, 2))


def arrival_inputs() -> st.SearchStrategy['Show']:
    """1 to 3 videos that arrive for a show that the library does not hold
    yet."""
    return shows(kept=(0, 0), arrivals=(1, 3))


@st.composite
def shows(
    draw: st.DrawFn, kept: tuple[int, int], arrivals: tuple[int, int]
) -> 'Show':
    """Draw a show with a number of kept videos in the range `kept` and a
    number of arrivals in the range `arrivals`. No 2 videos share an
    episode number."""
    kept_lists = st.lists(
        KEPT_NUMBERS, min_size=kept[0], max_size=kept[1], unique=True
    )
    kept_numbers = draw(kept_lists)
    free_numbers = ARRIVAL_NUMBERS.filter(
        lambda number: number not in kept_numbers
    )
    arrival_lists = st.lists(
        free_numbers, min_size=arrivals[0], max_size=arrivals[1], unique=True
    )
    numbers = kept_numbers + draw(arrival_lists)
    title_lists = st.lists(
        TITLES, min_size=len(numbers), max_size=len(numbers)
    )
    episodes = [Episode(*pair) for pair in zip(numbers, draw(title_lists))]
    return Show(
        name=draw(names()),
        group=draw(words()).upper(),
        kept=tuple(episodes[: len(kept_numbers)]),
        arrivals=tuple(episodes[len(kept_numbers) :]),
    )


class Episode(NamedTuple):
    """1 video of season 1 of the show."""

    number: int
    title: str


def names() -> st.SearchStrategy[str]:
    """A name of 1 or 2 words, joined by a dot."""
    return st.lists(words(), min_size=1, max_size=2).map('.'.join)


def words() -> st.SearchStrategy[str]:
    """A word of 2 to 4 letters of `LETTERS`."""
    return st.text(LETTERS, min_size=2, max_size=4)


class Show(NamedTuple):
    """A show folder of the library, the videos that it keeps, and the
    videos that arrive for it."""

    name: str
    group: str
    kept: tuple[Episode, ...]
    arrivals: tuple[Episode, ...]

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
        (work / 'crc32.tsv').write_text(CRC32_HEADER)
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
        """The path of each video, the kept videos first."""
        return [*self._kept_paths, *self._arrival_paths]

    @property
    def _kept_paths(self) -> list[str]:
        """The path of each kept video in its season folder."""
        return [f'shows/{self.name}/s01/{name}' for name in self._kept_names]

    @property
    def _kept_names(self) -> list[str]:
        """The library name of each kept video."""
        return [
            f'{self.name}.s01e{episode.number:02}.{episode.title}.mkv'
            for episode in self.kept
        ]

    @property
    def _arrival_paths(self) -> list[str]:
        """The path of each arrival: a release name in title case."""
        return [
            f'staging/{self._release_name}.S01E{episode.number:02}.'
            f'{title_case(episode.title)}.mkv'
            for episode in self.arrivals
        ]

    @property
    def _release_name(self) -> str:
        """The name of the show in a release name."""
        return title_case(self.name)

    @property
    def _episodes(self) -> list[Episode]:
        """Each episode, in the order of `_videos`."""
        return [*self.kept, *self.arrivals]

    @property
    def _info_path(self) -> str:
        """The path of the old INFO.yaml of the show folder."""
        return f'shows/{self.name}/INFO.yaml'

    @property
    def info(self) -> str:
        """The text of the old INFO.yaml: 1 entry per kept video."""
        return 'files:\n' + ''.join(
            f'  {name}:\n    group: {self.group}\n'
            for name in self._kept_names
        )

    @property
    def streams(self) -> str:
        """The stream table: 1 row per video."""
        return f'{STREAM_HEADER}\n' + ''.join(
            f'{path}{STREAM_FACTS}\n' for path in self._videos
        )

    @property
    def catalog(self) -> str:
        """The catalog: a `remove` rule with `kept_entries` for the old
        INFO.yaml when a video arrives, a `keep` rule for the library
        folder, and a rule that places each arrival."""
        rules = []
        if self.kept and self.arrivals:
            rules.append(self._remove_rule)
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

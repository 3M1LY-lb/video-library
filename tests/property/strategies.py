"""Hypothesis strategies for the inputs of `plan`: a show folder of the
library and the videos that arrive for it.

The strategies `held_show_inputs`, `carry_inputs`, and `arrival_inputs`
draw valid inputs only, so `plan` writes a plan for each one and stops at
none: each file fits a rule of the catalog, each video has 1 stream row,
no 2 videos share an episode number, and the catalog holds a `remove` rule
with `kept_entries` for the old INFO.yaml only when a video arrives or
moves. They draw episodes of season 1 only, with no subtitle, film, or
image. The old INFO.yaml holds the CRC32 values of some of its videos,
with 1 test date or none, and the CRC32 table holds 1 passed row per
arrival with a CRC32 tag. Each other strategy widens 1 part of a drawn
show, and `plan` stops on some of the shows that these strategies draw.
Each name takes its letters from a small synthetic alphabet that no
release tag uses.
"""

import re
from pathlib import Path
from typing import NamedTuple

from hypothesis import strategies as st

from tests.cli.test_cli import STREAM_HEADER, listing_of
from video_library.names import slug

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
# The result of a CRC32 row: the test passes, or it reads another value.
RESULTS = ('ok', 'mismatch')
# The value that a failed CRC32 test reads. No drawn video holds it.
FAILED_CRC32 = 'FFFFFFFF'
# The key of the old entries of the kept videos: the file name, the
# episode code, or 1 range key from the first to the last kept video.
OLD_KEYS = ('name', 'code', 'range')
# The group that a rule sets. No drawn group takes its letters.
RULE_GROUP = 'RR'
# The resolution of an old entry, which the stream row does not give.
OLD_RESOLUTION = '720p'
# The faults that stop `plan` where it reads them: a test date after the
# date of the run (`LATE_DATE`), and a `kept_entries` that leaves out the
# key of the first kept video.
FAULTS = ('late date', 'left out')
# The day after the date of the run.
LATE_DATE = '2001-02-04'
# The fault of `missing_keys`: `kept_entries` lists `MISSING_KEY`, which
# the old INFO.yaml lacks.
NO_ENTRY = 'no entry'
# The code of an episode that no drawn video takes.
MISSING_KEY = 's01e00'
# The show that a departure moves into. No drawn name takes its letter.
DEPARTURE_SHOW = 'xx'
# The TMDb ids of the old INFO.yaml of the show and of its neighbour.
SHOW_TMDB = 1002
NEIGHBOUR_TMDB = 1001
# Words that Kodi cuts from a film name after the first word, and file
# extensions, which it drops at the end.
CUT_WORDS = ('3D', 'Extended', 'Pal', 'DC', 'CD2', 'Web-DL', 'DTS-X',
             'Read.NFO', '1080p', 'TS', 'SE', 'Opus', 'Mod')  # fmt: skip

# A year that Kodi can read in a label.
YEAR = re.compile('(?:19|20)[0-9]{2}')


def film_titles() -> st.SearchStrategy[str]:
    """Titles of a film: words that Kodi cuts from a name after the first
    word, file extensions, year words, plain words, and any letters, in
    each letter case and with a blank, a hyphen or a dot between them."""
    words = st.one_of(
        st.sampled_from(CUT_WORDS),
        st.sampled_from(('Tale', 'Two', '2001', '1895', 'Three-D', 'Sample')),
        st.text(st.sampled_from("abdx3 .-_'&[]"), min_size=1, max_size=5),
    )
    cased = st.builds(
        lambda word, change: change(word),
        words,
        st.sampled_from((str, str.upper, str.lower)),
    )
    return st.builds(
        lambda first, rest: ''.join((first, *map(''.join, rest))),
        cased,
        st.lists(st.tuples(st.sampled_from(' -.'), cased), max_size=3),
    ).filter(slug)


def copy_names() -> st.SearchStrategy[list[str]]:
    """Return the library names of 2 to 4 copies of 1 episode, which the
    cache of `proof_document` holds or lacks. A 3D label stands after a
    title, because `tidy` keeps a 3D copy without one under a ruling."""
    title = st.sampled_from(('', 'tale', 'tale.two', 'story'))
    label = st.sampled_from(
        ('', 'copy1', 'copy2', 'copy3', 'copy10', 'extended', 'extended.copy2')
        + ('extended-cut', 'ja', '1080p', '1080p.web-grp', '3d.hsbs')
    )
    pairs = st.tuples(title, label).filter(('', '3d.hsbs').__ne__)
    copies = st.lists(pairs, min_size=2, max_size=4, unique=True)
    return st.builds(
        lambda code, pairs: [
            '.'.join(filter(None, ('show.x', code, *pair, 'mkv')))
            for pair in pairs
        ],
        st.sampled_from(('s01e01', 's01e09')),
        copies,
    )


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


def parity_inputs() -> st.SearchStrategy['Show']:
    """A show of `held_show_inputs` with the parts that the strategies of
    the chain draw. A later strategy of the chain can replace a part that
    an earlier one draws."""
    return (
        held_show_inputs()
        .flatmap(crc32_tests)
        .flatmap(old_keys)
        .flatmap(neighbours)
        .flatmap(tmdb_ids)
        .flatmap(overrides)
        .flatmap(faults)
        .flatmap(missing_keys)
        .flatmap(fault_pairs)
        .flatmap(departures)
        .flatmap(kept_neighbours)
    )


KEY_KINDS = ('episode', 'extra', 'other', 'labelled', 'plain')
# The text after the title and the episode in the name of a `KeyVideo`.
KEY_TAILS = ('', '.Extended', '.Bonus', '-GRP', '_GRP', ' GRP', ' [GRP]')
# The stem of the subtitle of a `KeyFolder`, and the tags of its new name.
KEY_SUBTITLES = (
    ('2_English', 'en'),
    ('2_English.SDH', 'en.sdh'),
    ('a.en.2.forced', 'en.forced'),
    ('a.eng.latam', 'en.latam'),
    ('a-sdh.en', 'en.sdh'),
)


@st.composite
def shows(
    draw: st.DrawFn,
    kept: tuple[int, int],
    arrivals: tuple[int, int],
    moved: tuple[int, int] = (0, 0),
) -> 'Show':
    """Draw a show with a number of kept videos in the range `kept`, of
    moved videos in the range `moved`, and of arrivals in the range
    `arrivals`. No 2 videos share an episode number. Each arrival with a
    CRC32 tag passes its CRC32 row."""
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
    group_lists = st.lists(
        st.one_of(st.just(''), groups()),
        min_size=len(numbers),
        max_size=len(numbers),
    )
    episodes = [
        Episode(*row)
        for row in zip(
            numbers, draw(title_lists), draw(crc32_lists), draw(group_lists)
        )
    ]
    return Show(
        name=draw(names()),
        group=draw(groups()),
        kept=tuple(episodes[: len(kept_numbers)]),
        arrivals=tuple(
            episode._replace(result='ok' if episode.crc32 else '')
            for episode in episodes[len(library_numbers) :]
        ),
        moved=tuple(episodes[len(kept_numbers) : len(library_numbers)]),
        verified=draw(st.sampled_from(VERIFIED_DATES)),
    )


class Episode(NamedTuple):
    """1 video of season 1 of the show. `crc32` states whether the video
    holds a CRC32 value: in the old INFO.yaml for a video of the library,
    in a tag of its name for an arrival. `group` is the group of the old
    entry of a video of the library, or '' for the group of the show.
    `result` is the result of the CRC32 row of this run for the video
    (`RESULTS`), or '' for no row. `suspect` states whether the old entry
    holds `damaged: suspect`. `damage` is the evidence of the damage row of
    the video, or '' for no row."""

    number: int
    title: str
    crc32: bool = False
    group: str = ''
    result: str = ''
    suspect: bool = False
    damage: str = ''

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

    @property
    def actual(self) -> str:
        """The value that the CRC32 row of this run reads: the CRC32 value
        when the test passes, else `FAILED_CRC32`."""
        return self.crc32_value if self.result == 'ok' else FAILED_CRC32


def names() -> st.SearchStrategy[str]:
    """A name of 1 or 2 words, joined by a dot."""
    return st.lists(words(), min_size=1, max_size=2).map('.'.join)


def words() -> st.SearchStrategy[str]:
    """A word of 2 to 4 letters of `LETTERS`."""
    return st.text(LETTERS, min_size=2, max_size=4)


def groups() -> st.SearchStrategy[str]:
    """A group: a word in capital letters."""
    return words().map(str.upper)


@st.composite
def crc32_tests(draw: st.DrawFn, show: 'Show') -> 'Show':
    """Draw `show` with a CRC32 row of this run for some of its videos,
    which passes or fails, and `damaged: suspect` in some old entries."""
    return show._replace(
        kept=tuple(draw(tested(episode)) for episode in show.kept),
        moved=tuple(draw(tested(episode)) for episode in show.moved),
        arrivals=tuple(draw(tested(episode)) for episode in show.arrivals),
    )


def tested(episode: Episode) -> st.SearchStrategy[Episode]:
    """`episode` with no CRC32 row in about half of the draws, else with a
    row of `RESULTS`, and with or without `damaged: suspect`."""
    return st.builds(
        episode._replace,
        result=st.one_of(st.just(''), st.sampled_from(RESULTS)),
        suspect=st.booleans(),
    )


def old_keys(show: 'Show') -> st.SearchStrategy['Show']:
    """`show` with a key of `OLD_KEYS` for its kept entries, the range key
    only with 2 kept videos or more."""
    keys = OLD_KEYS if len(show.kept) > 1 else OLD_KEYS[:2]
    return st.sampled_from(keys).map(lambda key: show._replace(old_keys=key))


@st.composite
def neighbours(draw: st.DrawFn, show: 'Show') -> 'Show':
    """Draw `show` with no `Neighbour`, or with 1 of 1 or 2 videos and, in
    a few draws (`one_in`), 1 or 2 stays (`neighbour_episodes`), so that
    the stops of the stays hide the outputs of few draws. No 2 videos of
    `show` and its neighbour share an episode number. Each video of
    the neighbour takes a CRC32 row of this run or none (`tested`)."""
    if not draw(st.booleans()):
        return show
    taken = [
        episode.number for episode in (*show.kept, *show.moved, *show.arrivals)
    ]
    videos = draw(neighbour_episodes(taken, (1, 2)))
    with_stays = draw(one_in(4))
    numbers = [*taken, *(episode.number for episode in videos)]
    neighbour = Neighbour(
        name=draw(names().filter(lambda name: name != show.name)),
        videos=tuple(draw(tested(video)) for video in videos),
        verified=draw(st.sampled_from(VERIFIED_DATES)),
        stays=draw(neighbour_episodes(numbers, (1, 2))) if with_stays else (),
    )
    return show._replace(neighbour=neighbour)


@st.composite
def neighbour_episodes(
    draw: st.DrawFn, taken: list[int], sizes: tuple[int, int]
) -> tuple[Episode, ...]:
    """Draw a number of episodes in the range `sizes`, each with a number
    outside `taken`, with or without an old CRC32 value, and with a group
    of its own."""
    number_lists = st.lists(
        KEPT_NUMBERS.filter(lambda number: number not in taken),
        min_size=sizes[0],
        max_size=sizes[1],
        unique=True,
    )
    return tuple(
        Episode(number, draw(TITLES), draw(st.booleans()), draw(groups()))
        for number in draw(number_lists)
    )


@st.composite
def tmdb_ids(draw: st.DrawFn, show: 'Show') -> 'Show':
    """Draw `show` with `SHOW_TMDB` in its old INFO.yaml in a few draws
    (`one_in`), and its neighbour with `NEIGHBOUR_TMDB` in a few draws."""
    tmdb = SHOW_TMDB if draw(one_in(8)) else None
    if show.neighbour is None:
        return show._replace(tmdb=tmdb)
    neighbour_tmdb = NEIGHBOUR_TMDB if draw(one_in(8)) else None
    neighbour = show.neighbour._replace(tmdb=neighbour_tmdb)
    return show._replace(tmdb=tmdb, neighbour=neighbour)


def overrides(show: 'Show') -> st.SearchStrategy['Show']:
    """`show` with or without `RULE_GROUP` on the rules that place its
    moved videos and the videos of its neighbour, and with or without
    `OLD_RESOLUTION` in each of its old entries."""
    return st.builds(
        show._replace,
        rule_group=st.sampled_from(('', RULE_GROUP)),
        old_streams=st.booleans(),
    )


def faults(show: 'Show') -> st.SearchStrategy['Show']:
    """`show` with no fault in about half of the draws, else with 1 or 2
    faults of `FAULTS`, so that a stop hides the outputs of fewer draws."""
    drawn = st.one_of(
        st.just(frozenset()),
        st.frozensets(st.sampled_from(FAULTS), min_size=1),
    )
    return drawn.map(lambda found: show._replace(faults=found))


def missing_keys(show: 'Show') -> st.SearchStrategy['Show']:
    """`show` in most draws, and `show` with the fault `NO_ENTRY` in a few
    (`one_in`). The early stop of that fault then hides the outputs of
    few draws."""
    with_fault = show._replace(faults=show.faults | {NO_ENTRY})
    return one_in(8).map(lambda found: with_fault if found else show)


def one_in(count: int) -> st.SearchStrategy[bool]:
    """True in fewer than 1 of `count` draws, because Hypothesis does not
    draw each number of a range equally often. For a `count` of 8, the
    share lies between about 1 of 30 and 1 of 10, by the chain of
    strategies."""
    return st.integers(1, count).map(lambda number: number == count)


@st.composite
def fault_pairs(draw: st.DrawFn, show: 'Show') -> 'Show':
    """Draw `show` in about half of the draws. In the other draws with 2
    kept videos or more under file names or episode codes, draw `show`
    with both faults of `FAULTS` and an old CRC32 value of its last kept
    video, so that 2 stops meet in 1 run of `plan`."""
    if len(show.kept) < 2 or show.old_keys == 'range':
        return show
    if not draw(st.booleans()):
        return show
    *first, last = show.kept
    return show._replace(
        kept=(*first, last._replace(crc32=True)), faults=frozenset(FAULTS)
    )


@st.composite
def departures(draw: st.DrawFn, show: 'Show') -> 'Show':
    """Draw `show` in most draws. In a few draws with kept videos
    (`one_in`), draw `show` with 1 departure in place of its arrivals,
    moved videos, and neighbour, and without the faults `NO_ENTRY` and
    `left out`, which can stop `plan` first. Its folder then takes no
    new video, so `plan` stops on its kept entries, which no new
    INFO.yaml takes."""
    if not show.kept or not draw(one_in(8)):
        return show
    taken = [episode.number for episode in show.kept]
    number = draw(KEPT_NUMBERS.filter(lambda number: number not in taken))
    departure = Episode(number, draw(TITLES))
    return show._replace(
        arrivals=(),
        moved=(),
        neighbour=None,
        faults=show.faults - {NO_ENTRY, 'left out'},
        departures=(departure,),
    )


@st.composite
def kept_neighbours(draw: st.DrawFn, show: 'Show') -> 'Show':
    """Draw `show` in about half of the draws. In the other draws with a
    neighbour, draw `show` with a neighbour that keeps the entries of its
    videos, and with no arrival, no moved video, no fault, and no CRC32 row
    of a kept video, so that no other stop hides the merge of the kept
    values. The first kept video and the first video of the neighbour then
    hold an old CRC32 value under 2 test dates, the older one in the old
    INFO.yaml of the show. The kept values of 2 old files then meet in 1
    new INFO.yaml."""
    if show.neighbour is None or not draw(st.booleans()):
        return show
    dates = draw(st.permutations(VERIFIED_DATES[1:]))
    verified, neighbour_verified = sorted(dates[:2])
    first, *kept = (episode._replace(result='') for episode in show.kept)
    video, *videos = show.neighbour.videos
    neighbour = show.neighbour._replace(
        videos=(video._replace(crc32=True), *videos),
        verified=neighbour_verified,
        kept=True,
    )
    return show._replace(
        kept=(first._replace(crc32=True), *kept),
        arrivals=(),
        moved=(),
        verified=verified,
        neighbour=neighbour,
        faults=frozenset(),
    )


class Neighbour(NamedTuple):
    """A second show folder of the library with 1 old INFO.yaml, whose
    videos a rule moves into the season folder of the show. `verified` is
    the CRC32 test date of its old INFO.yaml, or '' for none. With `kept`,
    the catalog removes that file with the file name of each video and
    each stay in `kept_entries`, else without `kept_entries`. `stays`
    holds the videos of its folder `s02`, which no rule moves. `tmdb` is
    the TMDb id of its old INFO.yaml, or None."""

    name: str
    videos: tuple[Episode, ...]
    verified: str = ''
    kept: bool = False
    stays: tuple[Episode, ...] = ()
    tmdb: int | None = None

    @property
    def paths(self) -> list[str]:
        """The path of each video in its season folder."""
        return self._folder.kept_paths[: len(self.videos)]

    @property
    def _folder(self) -> 'Show':
        """The show of this folder: each video and each stay is a kept
        video, with the test date `verified` and the TMDb id `tmdb`."""
        return Show(
            self.name,
            '',
            (*self.videos, *self.stays),
            (),
            verified=self.verified,
            tmdb=self.tmdb,
        )

    @property
    def stay_paths(self) -> list[str]:
        """The path of each stay in the folder `s02`, under the library
        name of a video of the first season."""
        return [
            path.replace('/s01/', '/s02/')
            for path in self._folder.kept_paths[len(self.videos) :]
        ]

    @property
    def names(self) -> list[str]:
        """The file name of each video, then of each stay."""
        return [path.rpartition('/')[2] for path in self._folder.kept_paths]

    @property
    def info_path(self) -> str:
        """The path of the old INFO.yaml of the folder."""
        return self._folder.info_path

    @property
    def info(self) -> str:
        """The text of the old INFO.yaml: the line of `tmdb`, 1 entry per
        video and per stay with its group, then the CRC32 values of those
        that hold one."""
        return self._folder.info


def crc32_block(values: str, verified: str) -> str:
    """Return the `crc32:` block of an old INFO.yaml with the CRC32 value
    lines `values` and the test date `verified`, or '' without a value."""
    if not values:
        return ''
    date = f'crc32_verified: {verified}\n' if verified else ''
    return f'crc32:\n{values}{date}'


class Show(NamedTuple):
    """A show folder of the library, the videos that it keeps, the videos
    that arrive for it, and the videos that a rule moves into its season
    folder. `group` is the group of each old entry whose video holds no
    group of its own. `verified` is the CRC32 test date of the old
    INFO.yaml, or '' for none. `old_keys` is the key of the kept entries
    (`OLD_KEYS`). `neighbour` is a second show folder whose videos move
    into this one, or None. `rule_group` is the group that the rules of
    the moved videos set, or '' for none. `old_streams` states whether
    each old entry holds `OLD_RESOLUTION`. `faults` holds the faults of
    the show (`FAULTS`, `NO_ENTRY`). `departures` holds the videos of its
    season folder that a rule moves into the show `DEPARTURE_SHOW`.
    `tmdb` is the TMDb id of the old INFO.yaml, or None. `removed` states
    whether a rule moves the first kept video under `_removed/`. `removed`
    needs a kept video."""

    name: str
    group: str
    kept: tuple[Episode, ...]
    arrivals: tuple[Episode, ...]
    moved: tuple[Episode, ...] = ()
    verified: str = ''
    old_keys: str = 'name'
    neighbour: Neighbour | None = None
    rule_group: str = ''
    old_streams: bool = False
    faults: frozenset[str] = frozenset()
    departures: tuple[Episode, ...] = ()
    tmdb: int | None = None
    removed: bool = False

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
        (work / 'streams.tsv').chmod(0o600)
        (work / 'damage.tsv').write_text(self.damage_table)
        (work / 'crc32.tsv').write_text(self.crc32_table)
        (work / 'crc32.tsv').chmod(0o600)
        (work / 'catalog.toml').write_text(self.catalog)
        (work / 'texts').mkdir()
        for path, text in self._old_files.items():
            copy = work / 'texts' / path
            copy.parent.mkdir(parents=True)
            copy.write_text(text)

    @property
    def drive(self) -> dict[str, bytes]:
        """The bytes of each file of the drive, by its path. Each video
        holds its episode number in each byte."""
        files = {
            path: bytes([episode.number]) * VIDEO_SIZE
            for path, episode in zip(self._videos, self._episodes)
        }
        old = {path: text.encode() for path, text in self._old_files.items()}
        return files | old

    @property
    def _videos(self) -> list[str]:
        """The path of each video: the kept videos, the moved videos, the
        videos and the stays of the neighbour, then the arrivals."""
        return [
            *self.kept_paths,
            *self._moved_paths,
            *self._neighbour.paths,
            *self._neighbour.stay_paths,
            *self._departure_paths,
            *self._arrival_paths,
        ]

    @property
    def kept_paths(self) -> list[str]:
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
    def _neighbour(self) -> Neighbour:
        """The neighbour, or a neighbour without videos."""
        return self.neighbour or Neighbour('', ())

    @property
    def _departure_paths(self) -> list[str]:
        """The path of each departure in the season folder of the show."""
        return [
            f'shows/{self.name}/s01/{self._library_name(episode)}'
            for episode in self.departures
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
        return [
            *self.kept,
            *self.moved,
            *self._neighbour.videos,
            *self._neighbour.stays,
            *self.departures,
            *self.arrivals,
        ]

    @property
    def _old_files(self) -> dict[str, str]:
        """The text of each old INFO.yaml, by its path: of the show folder
        when it keeps a video, and of the neighbour."""
        files = {self.info_path: self.info} if self.kept else {}
        if self.neighbour:
            files[self.neighbour.info_path] = self.neighbour.info
        return files

    @property
    def info_path(self) -> str:
        """The path of the old INFO.yaml of the show folder."""
        return f'shows/{self.name}/INFO.yaml'

    @property
    def info(self) -> str:
        """The text of the old INFO.yaml: the line of `tmdb`, 1 entry per
        kept or moved video, then the CRC32 values of these videos."""
        return f'{self._tmdb_line}files:\n{self._entries}{self._crc32_lines}'

    @property
    def _tmdb_line(self) -> str:
        """The `tmdb` line of the old INFO.yaml, or '' without `tmdb`."""
        return f'tmdb: {self.tmdb}\n' if self.tmdb else ''

    @property
    def _entries(self) -> str:
        """The lines of the old entry of each key (`_old_key`). The kept
        videos under 1 range key share the entry of the first of them."""
        entries: dict[str, str] = {}
        for episode in self._old_episodes:
            key = self._old_key(episode)
            entries.setdefault(key, self._entry_lines(episode))
        return ''.join(f'  {key}:\n{lines}' for key, lines in entries.items())

    @property
    def _old_episodes(self) -> list[Episode]:
        """Each episode of the old INFO.yaml: the kept videos, then the
        moved videos."""
        return [*self.kept, *self.moved]

    def _old_key(self, episode: Episode) -> str:
        """The key of the old entry of the video of `episode`: by
        `old_keys` for a kept video, else its library name."""
        if episode not in self.kept or self.old_keys == 'name':
            return self._library_name(episode)
        if self.old_keys == 'code':
            return f's01e{episode.number:02}'
        return self._range_key

    @property
    def _range_key(self) -> str:
        """The range key from the first to the last kept video."""
        numbers = [episode.number for episode in self.kept]
        return f's01e{min(numbers):02}-s01e{max(numbers):02}'

    def _entry_lines(self, episode: Episode) -> str:
        """The value lines of the old entry of the video of `episode`: its
        group, else the group of the show, then `OLD_RESOLUTION` with
        `old_streams`, then `damaged: suspect` for a suspect video."""
        lines = [f'    group: {episode.group or self.group}\n']
        if self.old_streams:
            lines.append(f'    resolution: {OLD_RESOLUTION}\n')
        if episode.suspect:
            lines.append('    damaged: suspect\n')
        return ''.join(lines)

    @property
    def _crc32_lines(self) -> str:
        """The `crc32:` block of the old INFO.yaml (`crc32_block`)."""
        return crc32_block(self._crc32_values, self._verified)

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
    def _verified(self) -> str:
        """The test date of the old INFO.yaml: `LATE_DATE` under the fault
        `late date`, else `verified`."""
        return LATE_DATE if 'late date' in self.faults else self.verified

    @property
    def streams(self) -> str:
        """The stream table: 1 row per video."""
        return f'{STREAM_HEADER}\n' + ''.join(
            f'{path}{STREAM_FACTS}\n' for path in self._videos
        )

    @property
    def damage_table(self) -> str:
        """The damage table: 1 row per video with a `damage`."""
        return ''.join(
            f'{path}\t{VIDEO_SIZE}\tname\t{episode.damage}\n'
            for path, episode in zip(self._videos, self._episodes)
                if episode.damage
        )  # fmt: skip

    @property
    def crc32_table(self) -> str:
        """The CRC32 table: 1 row per video with a `result`. The expected
        value of each row is the CRC32 value of its video."""
        return CRC32_HEADER + ''.join(
            f'{path}\t{VIDEO_SIZE}\t{episode.crc32_value}\t'
            f'{episode.actual}\t{episode.result}\n'
            for path, episode in zip(self._videos, self._episodes)
                if episode.result
        )  # fmt: skip

    @property
    def catalog(self) -> str:
        """The catalog: a `remove` rule with `kept_entries` for the old
        INFO.yaml when a video arrives or moves, the rules of the
        neighbour, a rule that places each moved video, a rule that places
        each departure, a `remove` rule for the first kept video under
        `removed`, a `keep` rule for the library folder, and a rule that
        places each arrival."""
        rules = []
        if self.kept and (
            self.arrivals or self.moved or self.neighbour or self.departures
        ):
            rules.append(self._remove_rule)
        if self.neighbour:
            rules.append(self._neighbour_rules)
        if self.moved:
            rules.append(self._moved_rule)
        if self.departures:
            rules.append(self._departure_rule)
        if self.removed:
            rules.append(self._removed_rule)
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
        """The items of the TOML array `kept_entries` (`_listed_keys`)."""
        return ', '.join(f"'{key}'" for key in self._listed_keys)

    @property
    def _listed_keys(self) -> list[str]:
        """The keys that `kept_entries` lists: each key of `_kept_keys`,
        without the first one under the fault `left out`, then
        `_missing_keys`."""
        if 'left out' in self.faults:
            return self._kept_keys[1:] + self._missing_keys
        return self._kept_keys + self._missing_keys

    @property
    def _kept_keys(self) -> list[str]:
        """The key of each kept video (`_old_key`), once."""
        return list(dict.fromkeys(map(self._old_key, self.kept)))

    @property
    def _missing_keys(self) -> list[str]:
        """`MISSING_KEY` under the fault `NO_ENTRY`, else no key."""
        return [MISSING_KEY] if NO_ENTRY in self.faults else []

    @property
    def _neighbour_rules(self) -> str:
        """The rule that removes the old INFO.yaml of the neighbour, with
        `_neighbour_entries`, and the rule that places its videos in the
        show."""
        folder = re.escape(self._neighbour.name)
        return (
            '[[rule]]\n'
            f"match = '^shows/{folder}/INFO[.]yaml$'\n"
            "action = 'remove'\n"
            f'{self._neighbour_entries}'
            '\n'
            '[[rule]]\n'
            f"match = '^shows/{folder}/s01/'\n"
            f"show = '{self.name}'\n"
            'regular_seasons = 2\n'
            f'{self._group_line}'
        )

    @property
    def _neighbour_entries(self) -> str:
        """The `kept_entries` line of the rule that removes the old
        INFO.yaml of the neighbour: the file name of each of its videos
        and stays when it keeps them, else ''."""
        if not self._neighbour.kept:
            return ''
        names = ', '.join(f"'{name}'" for name in self._neighbour.names)
        return f'kept_entries = [{names}]\n'

    @property
    def _group_line(self) -> str:
        """The `group` line of a rule that places an old video, or ''
        without `rule_group`."""
        return f"group = '{self.rule_group}'\n" if self.rule_group else ''

    @property
    def _moved_rule(self) -> str:
        """The rule that places each moved video in its season folder."""
        return (
            '[[rule]]\n'
            f"match = '^shows/{re.escape(self.name)}/[^/]*[.]mkv$'\n"
            f"show = '{self.name}'\n"
            'regular_seasons = 2\n'
            f'{self._group_line}'
        )

    @property
    def _departure_rule(self) -> str:
        """The rule that places each departure in the show
        `DEPARTURE_SHOW`."""
        paths = '|'.join(map(re.escape, self._departure_paths))
        return (
            '[[rule]]\n'
            f"match = '^({paths})$'\n"
            f"show = '{DEPARTURE_SHOW}'\n"
            'regular_seasons = 2\n'
        )

    @property
    def _removed_rule(self) -> str:
        """The rule that moves the first kept video under `_removed/`."""
        return (
            '[[rule]]\n'
            f"match = '^{re.escape(self.kept_paths[0])}$'\n"
            "action = 'remove'\n"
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


def write_plain_inputs(work: Path, paths: list[str], catalog: str) -> None:
    """Write the inputs of `plan` into `work`: a listing of `paths`, the
    text of the catalog, and no stream row, damage or CRC32 test."""
    listing = [f'f\t9\t{path}\n' for path in paths]
    (work / 'listing.tsv').write_text(''.join(listing))
    (work / 'streams.tsv').write_text(STREAM_HEADER)
    (work / 'streams.tsv').chmod(0o600)
    (work / 'damage.tsv').write_text('')
    (work / 'crc32.tsv').write_text(CRC32_HEADER)
    (work / 'crc32.tsv').chmod(0o600)
    (work / 'catalog.toml').write_text(catalog)
    (work / 'texts').mkdir()


@st.composite
def film_copies(draw: st.DrawFn) -> 'FilmCopies':
    """Draw 2 labelled copies of 1 film, with or without the plain copy.

    Without the plain copy, the film has a year and no label holds one,
    because `plan` does not stop at a label with a year when the name of no
    other copy starts the name of that copy, and `check` refuses it."""
    plain = draw(st.booleans())
    movies = (
        ('tale.2001', 'tale.two.1999', 'tale') if plain else ('tale.2001',)
    )
    labels = film_labels()
    if not plain:
        labels = labels.filter(lambda label: not YEAR.search(label))
    pair = draw(st.lists(labels, min_size=2, max_size=2, unique=True))
    return FilmCopies(draw(st.sampled_from(movies)), (*[''] * plain, *pair))


def film_labels() -> st.SearchStrategy[str]:
    """Labels of 1 to 3 words: words that can start a subtitle tag, longer
    words, words with a digit, year words, and any short words."""
    words = st.one_of(
        st.sampled_from(('ja', 'en', 'cut', 'dc', 'sdh', 'b', '2', '10')),
        st.sampled_from(('japanese', 'extended', 'restored', 'forced')),
        st.sampled_from(('1080p', '4k', 'v2', '1999', '2012', '1899')),
        st.text(st.sampled_from(f'{LETTERS}129'), min_size=1, max_size=5),
    )
    return st.lists(words, min_size=1, max_size=3).map('.'.join)


class FilmCopies(NamedTuple):
    """The copies of the film `movie` in the folder `in`, 1 for each of
    `labels`. The plain copy has the label ''."""

    movie: str
    labels: tuple[str, ...]

    def write(self, work: Path) -> None:
        """Write the inputs of `plan` into `work`."""
        paths = [f'in/{number}.mkv' for number in range(len(self.labels))]
        rules = [
            f"[[rule]]\nmatch = '^{path}$'\nmovie = '{self.movie}'\n"
            f"label = '{label}'\n"
            for path, label in zip(paths, self.labels, strict=True)
        ]
        write_plain_inputs(
            work, paths, ''.join(rules).replace("label = ''\n", '')
        )


def film_parts() -> st.SearchStrategy['Parts']:
    """Draw a film in 2 to 9 parts, with or without a year."""
    movies = st.sampled_from(('tale.2001', 'tale.part.two.1999', 'tale'))
    return st.builds(Parts, movies.map("movie = '{}'\n".format), _COUNTS)


def episode_parts() -> st.SearchStrategy['Parts']:
    """Draw an episode in 2 to 9 parts, with or without a title."""
    titles = st.sampled_from(('', 'tale', 'tale part 2', 'yarn 13'))
    return st.builds(Parts, titles.map(_EPISODE_KEYS.format), _COUNTS)


# The count of the files of a film or an episode in parts.
_COUNTS = st.integers(2, 9)
# The keys of each rule of an episode in parts.
_EPISODE_KEYS = (
    "show = 'show.x'\nregular_seasons = 1\nseason = 1\nepisode = 1\n"
    "title = '{}'\n"
)


class Parts(NamedTuple):
    """The parts 1 to `count` of a film or an episode in the folder `in`,
    with the lines `keys` in the rule of each."""

    keys: str
    count: int

    def write(self, work: Path) -> None:
        """Write the inputs of `plan` into `work`."""
        parts = range(1, self.count + 1)
        rules = [
            f"[[rule]]\nmatch = '^{self.old_path(part)}$'\n"
            f'{self.keys}part = {part}\n'
            for part in parts
        ]
        write_plain_inputs(work, [*map(self.old_path, parts)], ''.join(rules))

    def old_path(self, part: int) -> str:
        """Return the old path of 1 part."""
        return f'in/{part}.avi'


@st.composite
def key_folders(draw: st.DrawFn) -> 'KeyFolder':
    """Draw a folder of 1 to 4 videos beside a subtitle in `Subs/<key>/`.

    The key comes from the stem of 1 video, or from no video. A folder with
    an added extra of the episode of that video has a key that names the
    video. The folder holds 1 video per episode of a show, 1 labelled copy
    and 1 plain copy at most, because `plan` stops at 2 videos with 1 new
    path. No 2 names differ only in separators, because `plan` stops at 2
    files of 1 name."""
    videos = draw(
        st.lists(
            st.builds(
                KeyVideo,
                st.sampled_from(KEY_KINDS),
                st.sampled_from(('Alpha', 'Show.X')),
                st.sampled_from(('S01E02', 'S01E03')),
                st.sampled_from(KEY_TAILS),
            ),
            min_size=1,
            max_size=3,
            unique_by=(lambda video: video.name, lambda video: video.place),
        )
    )
    video = draw(st.sampled_from(videos))
    keys = st.sampled_from(
        (video.stem, video.stem.swapcase(), f'{video.title}.{video.code}')
    )
    used = {video.name for video in videos}
    extras = [
        extra
        for tail in KEY_TAILS
            if (extra := video._replace(kind='extra', tail=tail)).name
            not in used
    ]  # fmt: skip
    if draw(st.booleans()):
        videos.append(draw(st.sampled_from(extras)))
    else:
        keys |= st.sampled_from(
            (f'{video.stem}.WEB', 'Nobody.S01E02', 'English')
        )
        ends = st.integers(1, len(video.stem) - 1)
        keys |= ends.map(lambda end: video.stem[:end])
    return KeyFolder(
        tuple(videos),
        draw(st.booleans()),
        draw(keys),
        *draw(st.sampled_from(KEY_SUBTITLES)),
    )


class KeyVideo(NamedTuple):
    """A video of a `KeyFolder`. `kind` is `episode` or `extra` (of the
    show `title`), `other`, `labelled` or `plain` (a copy)."""

    kind: str
    title: str
    code: str
    tail: str

    @property
    def stem(self) -> str:
        """The name of the video without its extension. An extra has a word
        of its own, because the new name of an episode can end at its code."""
        word = '.Extra' if self.kind == 'extra' else ''
        return f'{self.title}.{self.code}{word}{self.tail}'

    @property
    def name(self) -> str:
        """The stem with 1 space for each inner run of separators."""
        return re.sub(r'[\W_]+', ' ', self.stem).strip()

    @property
    def place(self) -> str:
        """The part of the new path that 1 video of a folder can take."""
        if self.kind == 'episode':
            return f'{self.title}.{self.code}'
        return self.name if self.kind in ('extra', 'other') else self.kind


class KeyFolder(NamedTuple):
    """The folder `in` with `videos` and 1 subtitle in `Subs/<key>/`. `film`
    states whether the copies are copies of a film, not of an episode.
    `subtitle_stem` and `tags` are a pair of `KEY_SUBTITLES`."""

    videos: tuple[KeyVideo, ...]
    film: bool
    key: str
    subtitle_stem: str
    tags: str

    def write(self, work: Path) -> None:
        """Write the inputs of `plan` into `work`."""
        paths = [f'in/{video.stem}.mkv' for video in self.videos]
        write_plain_inputs(work, [*paths, self.subtitle], self.catalog)

    @property
    def subtitle(self) -> str:
        """The old path of the subtitle."""
        return f'in/Subs/{self.key}/{self.subtitle_stem}.srt'

    @property
    def catalog(self) -> str:
        """The catalog: a rule with only `match` for the subtitle, a rule for
        each video, and the ruling that keeps both copies of an episode."""
        rules = [
            f"[[rule]]\nmatch = '^in/(?={re.escape(video.stem)}[.]mkv$)'\n"
            f'{self._keys(video, number)}'
            for number, video in enumerate(self.videos)
        ]
        return ''.join(["[[rule]]\nmatch = '/Subs/'\n", *rules, self._ruling])

    def _keys(self, video: KeyVideo, number: int) -> str:
        """Return the keys of the rule of a video."""
        if video.kind == 'other':
            return f"other = 'other/pack.{number}'\n"
        if video.kind in ('episode', 'extra'):
            show = video.title.lower()
            extra = 'extra = true\n' if video.kind == 'extra' else ''
            return f"show = '{show}'\nregular_seasons = 1\n{extra}"
        copy = (
            "movie = 'film.one.2001'\n"
            if self.film
            else "show = 'copies'\nregular_seasons = 1\ntitle = 'pilot'\n"
        )
        label = "label = 'extended'\n" if video.kind == 'labelled' else ''
        return copy + label

    @property
    def _ruling(self) -> str:
        """The ruling of the copies case, or '' without 2 copies of 1
        episode. An open case gives the subtitle to the first copy until
        the ruling, so each case has its ruling here."""
        codes = [
            video.code
            for video in self.videos
                if video.kind in ('labelled', 'plain')
        ]  # fmt: skip
        if self.film or len(codes) < 2 or len(set(codes)) > 1:
            return ''
        return (
            f"[[ruling]]\nid = 'copies-copies.{codes[0].lower()}'\n"
            "question = 'q'\noutcome = 'both'\n"
        )

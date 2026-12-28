"""The `INFO.yaml` file of one library folder."""

import re
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from functools import cached_property
from typing import NamedTuple

from .catalog import LIBRARY_ROOTS, ORDER, Rule
from .controls import (
    CONTROLS,
    controls_escaped,
    escaped,
    quoted_if_needed,
)
from .episode_name import CODE, EpisodeName, key_codes
from .names import NAME, NAME_LIMIT
from .paths import Layout

PLAIN_SCALAR = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._,+/()'-]*(?<! )")
NON_TEXT = re.compile(
    r'y|n|yes|no|true|false|on|off|null|~|\d{4}-\d\d-\d\d|'
    r'[-+]?(?:0b[01_]+|0x[0-9a-f_]+|0o[0-7]+|\.[0-9]+|'
    r'[0-9][0-9_]*(?:\.[0-9_.]*)?(?:e[-+]?[0-9]+)?)',
    re.IGNORECASE,
)
# A range key, in each letter case as an episode code (`key_codes`).
EPISODE_RANGE = re.compile(
    's([0-9]+)e([0-9]+)-s([0-9]+)e([0-9]+)', re.ASCII | re.IGNORECASE
)
SEASON_RANGE = re.compile('s([0-9]+)-s([0-9]+)', re.ASCII | re.IGNORECASE)
# An old key that names episodes by their numbers alone.
_NUMBER_KEY = re.compile(
    f'{CODE}|{EPISODE_RANGE.pattern}|{SEASON_RANGE.pattern}',
    re.ASCII | re.IGNORECASE,
)
# The season and episode numbers of a `_NUMBER_KEY`: each number that a rule
# can give.
_KEY_NUMBERS = range(10000)
SCALAR = rf"(?:{PLAIN_SCALAR.pattern}|'(?:(?!{CONTROLS.pattern})[^']|'')*')"
NEVER = re.compile('(?!)')
NO_LINE = (NEVER, NEVER)
# The most characters of a value of an `INFO.yaml` text that `Info` or a
# stop prints.
VALUE_LIMIT = 300
# The most old keys that a line of the tool names.
KEY_COUNT = 20
# The attribute keys of a video entry of an `INFO.yaml`.
ATTRIBUTES = (
    'resolution', 'source', 'video', 'hdr', 'audio', 'languages',
    'edition', 'group', 'damaged',
)  # fmt: skip
# The key of a video entry that records the episodes of the video when
# its name states fewer.
EPISODES = 'episodes'
# The most digits of a number in a value of `EPISODES`: they hold each number
# that a rule can give.
_EPISODES_DIGITS = 5
# The attributes of a video entry that a row of the streams table gives.
STREAM_ATTRIBUTES = frozenset(
    ('resolution', 'video', 'hdr', 'audio', 'languages')
)
# The film key lines hold the values that the catalog accepts, plain or
# quoted.
COLLECTION_LINE = re.compile(
    rf"collection: ('?)(?!(?:{'|'.join(LIBRARY_ROOTS)})\1$){NAME.pattern}\1"
)
ORDER_LINE = re.compile(rf"order: ('?){ORDER.pattern}\1")
# The id line holds a TMDb id from 1 to 999999999 in ASCII digits, without
# a sign or a leading zero.
TMDB_LINE = re.compile('tmdb: [1-9][0-9]{0,8}')
# The one form of the line of a show that keeps its held titles.
HELD_LINE = 'held_titles: true'
# The way out of a line of the key `held_titles` that no read takes.
_HELD_WAY = (
    f'; write the line {HELD_LINE} 1 time, or remove it, in the file and '
    'each copy of it, then scan the drive again'
)
# The place of an edit by hand in the way out of a stop. An edit can change
# the size of the file, and `plan` stops at a copy of another size than the
# listed one.
OLD_FILES = 'the old file and its copy, then scan the drive again'
_RULES_OR_OLD_FILES = (
    'correct the rules, or each old file and its copy, then scan the drive '
    'again'
)
LINE_FORMS = {
    'show': (re.compile(rf'show: {SCALAR}'), NEVER),
    'collection': (COLLECTION_LINE, NEVER),
    'order': (ORDER_LINE, NEVER),
    'tmdb': (TMDB_LINE, NEVER),
    'held_titles': (re.compile(HELD_LINE), NEVER),
    'files': (
        re.compile('files:'),
        re.compile(rf'  {SCALAR}:|    (?!movie:)\w+: {SCALAR}'),
    ),
    'crc32': (
        re.compile('crc32:'),
        re.compile(rf"  {SCALAR}: '[0-9A-F]{{8}}'"),
    ),
    'crc32_verified': (
        re.compile('crc32_verified: [0-9]{4}-[0-9]{2}-[0-9]{2}'),
        NEVER,
    ),
}

type Code = tuple[int, int]
type _FilmKeys = tuple[str | None, str | None, str | None]


class InfoItem(NamedTuple):
    name: str
    code: Code | None
    attributes: dict[str, str]
    crc32: str
    verified: bool
    folder: str = ''
    count: int = 1
    copy: bool = False
    unkeyed: bool = False
    moved: bool = False
    in_film_folder: bool = False
    width: int = 2
    crc32_verified: str = ''
    # Whether the CRC32 value carries from the old file:
    # `Carryover.video_crc32`.
    crc32_carried: bool = False
    # Whether a CRC32 test of this run fails the value or reads another
    # value than the old value: `Carryover.video_crc32`.
    crc32_failed: bool = False

    @property
    def last_code(self) -> Code:
        """The code of the last episode of the file."""
        season, episode = self.code
        return (season, episode + self.count - 1)

    @property
    def codes(self) -> list[Code]:
        """The code of each episode of the file, or none."""
        if not self.code:
            return []
        season, first = self.code
        return [(season, first + number) for number in range(self.count)]


class InfoFile:
    """The attributes, CRC32 values and show of the files in a folder,
    the collection and the order tag of a film, the TMDb id of the show or
    the film, and whether a show keeps its held titles.

    One entry covers each run of episodes with the same attributes, and no
    range key covers an episode of a kept file. The kept entries of an
    older file follow the new entries as they stand, and its kept CRC32
    values follow the new values.
    """

    def __init__(
        self,
        items: list[InfoItem],
        show: str,
        verified_on: str,
        kept_entries: Mapping[str, str],
        kept_crc32: Mapping[str, str],
        kept_verified_on: Mapping[str, str],
        kept_files: Sequence[InfoItem],
        library_folder: str,
        collection: str = '',
        order: str = '',
        tmdb: int | None = None,
        held_titles: bool = False,
    ) -> None:
        self._items = items
        self._show = show
        self._collection = collection
        self._order = order
        self._tmdb = tmdb
        self._held_titles = held_titles
        self._verified_on = verified_on
        self._kept_entries = kept_entries
        self._kept_crc32 = kept_crc32
        self._kept_verified_on = kept_verified_on
        self._kept_files = kept_files
        self._library_folder = library_folder

    @property
    def text(self) -> str:
        """The YAML text of the file."""
        lines = [f'show: {scalar(self._show)}'] if self._show else []
        if self._collection:
            lines.append(f'collection: {scalar(self._collection)}')
            if self._order:
                lines.append(f'order: {scalar(self._order)}')
        if self._tmdb:
            lines.append(f'tmdb: {self._tmdb}')
        if self._held_titles:
            lines.append(HELD_LINE)
        lines.append('files:')
        for key, attributes in self._entries:
            lines.append(f'  {scalar(key)}:')
            lines.extend(_attribute_lines(attributes))
        lines.extend(self._kept_entries.values())
        if self._crc32:
            lines.append('crc32:')
            lines.extend(
                f"  {scalar(name)}: '{value}'"
                for name, value in self._crc32.items()
            )
        if self._crc32_verified:
            lines.append(f'crc32_verified: {self._crc32_verified}')
        return '\n'.join(lines) + '\n'

    @cached_property
    def _entries(self) -> list[tuple[str, dict[str, str]]]:
        """The key and the attributes of each entry under `files`.

        Raises
        ------
        ValueError
            A kept entry covers a new file.
        """
        if self._covered:
            names = escaped(', '.join(self._covered))
            keys = escaped(', '.join(self._cover_keys))
            raise ValueError(
                f'kept entries cover new files: {names}; '
                f'folder {escaped(self._library_folder)}: key {keys}'
            )
        entries: list[tuple[str, dict[str, str]]] = []
        run: list[InfoItem] = []
        folders: set[str] = set()
        for item in [*self._keyed, None]:
            if item and run and self._continues(run[-1], item):
                run.append(item)
                continue
            if run:
                entries.append((self._key(run), run[0].attributes))
            run = []
            if item and not item.code and item.folder:
                if item.folder not in folders:
                    folders.add(item.folder)
                    entries.extend(self._folder_entries(item.folder))
            elif item:
                run = [item]
        return entries

    @property
    def _covered(self) -> list[str]:
        """The names of the new files that a kept entry covers."""
        return [item.name for item in self._items if self._kept_covers(item)]

    def _kept_covers(self, item: InfoItem) -> bool:
        """Return whether a kept entry covers a new file.

        A kept range key stops the plan only at a library video that the
        plan moves to another path in its folder. A copy of an episode
        takes the key of its file name or stays under a kept range key, so
        only a kept key of that name stops the plan at it.
        """
        if item.name in self._kept_entries:
            return True
        if not item.code or item.copy:
            return False
        if item.moved and self._in_kept_range(item):
            return True
        season, episode = item.last_code
        return self._meets_kept(item.code, (season, episode + 1))

    def _meets_kept(self, low: Code, high: Code) -> bool:
        """Return whether a kept key of an episode file covers an episode
        code from `low` up to `high`, without `high`."""
        return any(
            max(low, start) < min(high, end) for start, end in self._kept_spans
        )

    @cached_property
    def _kept_spans(self) -> list[tuple[Code, Code]]:
        """The episode codes that each kept key of an episode file covers:
        from the first code up to the second, without it."""
        return _episode_spans(self._kept_entries)

    @cached_property
    def _cover_keys(self) -> list[str]:
        """The kept keys that cover the new files, in sorted order."""
        return sorted({
            key
            for item in self._items
            for key in self._kept_entries
                if key_covers(key, item)
        })  # fmt: skip

    @property
    def _keyed(self) -> list[InfoItem]:
        """The new files, without the copies that stay under a kept range
        key."""
        return [item for item in self._items if not self._ranged(item)]

    def _ranged(self, item: InfoItem) -> bool:
        """Return whether a kept range key covers a copy that its folder
        holds under no key of its own.

        A range entry covers the 1 file of an episode that has no entry of
        its own. With 2 or more such files (`_unkeyed_counts`), it covers no
        copy. It holds no line `EPISODES`, so a copy with that line takes a
        key of its own.
        """
        if not (item.copy and item.unkeyed) or EPISODES in item.attributes:
            return False
        if self._unkeyed_counts[item.code, item.count] > 1:
            return False
        return self._in_kept_range(item)

    @cached_property
    def _unkeyed_counts(self) -> Counter[tuple[Code | None, int]]:
        """The count of the `_unkeyed_items` that hold the same episodes, by
        their first code and their count of episodes."""
        return Counter((item.code, item.count) for item in self._unkeyed_items)

    @cached_property
    def _unkeyed_items(self) -> list[InfoItem]:
        """The new files (`InfoItem.unkeyed`) and the kept files
        (`_kept_entries`) without a key of their own."""
        return [
            *(item for item in self._items if item.unkeyed),
            *(
                item
                for item in self._kept_files
                    if item.name not in self._kept_entries
            ),
        ]  # fmt: skip

    def _in_kept_range(self, item: InfoItem) -> bool:
        """Return whether a kept range key covers an episode of a new
        file."""
        season, episode = item.last_code
        high = (season, episode + 1)
        return any(
            max(item.code, start) < min(high, end)
            for start, end in self._kept_ranges
        )

    @cached_property
    def _kept_ranges(self) -> list[tuple[Code, Code]]:
        """The episode codes that each kept range key covers: from the
        first code up to the second, without it."""
        return _range_spans(self._kept_entries)

    def _folder_entries(self, folder: str) -> list[tuple[str, dict[str, str]]]:
        """Return the entries of the files of a subfolder.

        The folder name is the key of the attributes that most of its files
        share, unless a kept entry of the folder stands for the files with
        its attributes. A file with other attributes keeps its own key.
        """
        items = [
            item
            for item in self._items
                if not item.code and item.folder == folder
        ]  # fmt: skip
        if folder in self._kept_entries:
            kept = set(self._kept_entries[folder].splitlines()[1:])
            return [
                (item.name, item.attributes)
                for item in items
                    if set(_attribute_lines(item.attributes)) != kept
            ]  # fmt: skip
        counts = Counter(tuple(item.attributes.items()) for item in items)
        shared, count = counts.most_common(1)[0]
        if count < 2:
            return [(item.name, item.attributes) for item in items]
        others = [
            (item.name, item.attributes)
            for item in items
                if tuple(item.attributes.items()) != shared
        ]  # fmt: skip
        return [(folder, dict(shared)), *others]

    @cached_property
    def _crc32(self) -> dict[str, str]:
        """The CRC32 value of each file name that has one: the new files,
        then the kept files."""
        new = {item.name: item.crc32 for item in self._items if item.crc32}
        return new | {
            name: value
            for name, value in self._kept_crc32.items()
                if name not in new
        }  # fmt: skip

    @cached_property
    def _crc32_verified(self) -> str:
        """The test date of the listed CRC32 values, or '': their one date,
        else the oldest date when the file merges dates (`_merges_dates`)
        and each value has a date.

        Raises
        ------
        ValueError
            A CRC32 test of this run fails a value beside a carried value.
        """
        if self._carries_crc32 and self._failed_names:
            name = escaped(self._failed_names[0])
            path = escaped(f'{self._library_folder}/INFO.yaml')
            raise ValueError(
                f'CRC32 test of this run of {name} in {path} fails the value '
                'of its name or reads another value than its old value, and '
                'the file holds a carried CRC32 value'
            )
        dates = set(self._test_dates.values())
        if len(dates) == 1:
            return dates.pop()
        if self._merges_dates and '' not in dates:
            return min(dates)
        return ''

    @cached_property
    def _test_dates(self) -> dict[str, str]:
        """The date on which each listed CRC32 value passed the test, by
        file name: '' for a value that failed or has no date."""
        kept = dict(self._kept_verified_on)
        return kept | {
            item.name: (
                item.crc32_verified
                or (self._verified_on if item.verified else '')
            )
            for item in self._items
                if item.crc32
        }  # fmt: skip

    @cached_property
    def _carries_crc32(self) -> bool:
        """Whether a CRC32 value of the files carries from an old file
        (`InfoItem.crc32_carried`)."""
        return any(item.crc32_carried for item in self._items)

    @cached_property
    def _failed_names(self) -> list[str]:
        """The names of the files whose CRC32 test of this run fails
        (`InfoItem.crc32_failed`)."""
        return [
            item.name
            for item in self._items
                if item.crc32_failed
        ]  # fmt: skip

    @cached_property
    def _merges_dates(self) -> bool:
        """Whether the file takes the oldest date of its values: beside a
        carried value, or with kept values of more than one date."""
        return (
            self._carries_crc32
            or len({*self._kept_verified_on.values()} - {''}) > 1
        )

    @property
    def keys(self) -> set[str]:
        """The key of each entry under `files`: the new entries and the
        kept entries."""
        return {key for key, _ in self._entries} | self._kept_entries.keys()

    @cached_property
    def crc32_dates(self) -> tuple[str, dict[str, int]] | None:
        """The test date of the file and the count of the CRC32 values of
        each other test date, when the file merges dates (`_merges_dates`)
        and the values hold more than one date; else None."""
        if self._merges_dates and self._other_dates:
            return self._crc32_verified, self._other_dates
        return None

    @cached_property
    def _other_dates(self) -> dict[str, int]:
        """The count of the CRC32 values of each test date other than the
        date of the file."""
        counts = Counter(self._test_dates.values())
        return {
            date: counts[date]
            for date in sorted(counts)
                if date != self._crc32_verified
        }  # fmt: skip

    @cached_property
    def valueless_count(self) -> int:
        """The count of the new videos whose entry holds no value of
        `ATTRIBUTES`. The count leaves out a copy under a kept range key."""
        return sum(
            not any(map(item.attributes.get, ATTRIBUTES))
            for item in self._keyed
        )

    @property
    def _season_bounds(self) -> dict[int, tuple[int, int]]:
        """The first and the last episode of each season."""
        episodes: dict[int, list[int]] = {}
        for item in self._items:
            if item.code:
                for season, episode in (item.code, item.last_code):
                    episodes.setdefault(season, []).append(episode)
        return {
            season: (min(numbers), max(numbers))
            for season, numbers in episodes.items()
        }

    def _continues(self, previous: InfoItem, item: InfoItem) -> bool:
        """Return whether `item` joins the run that `previous` ends.

        A kept entry or a kept file of an episode between the two ends the
        run. A copy of an episode, or a file under a kept range key, does
        not join a run. A file of a film folder joins only a run of its own
        folder.
        """
        if not (previous.code and item.code):
            return False
        if previous.copy or item.copy:
            return False
        if (previous.in_film_folder or item.in_film_folder) and (
            previous.folder != item.folder
        ):
            return False
        if self._in_kept_range(previous) or self._in_kept_range(item):
            return False
        season, episode = previous.last_code
        return previous.attributes == item.attributes and not (
            self._meets_held((season, episode + 1), item.code)
        )

    def _meets_held(self, low: Code, high: Code) -> bool:
        """Return whether a kept entry or a kept file covers an episode code
        from `low` up to `high`, without `high`."""
        return any(
            max(low, start) < min(high, end) for start, end in self._held_spans
        )

    @property
    def _held_spans(self) -> list[tuple[Code, Code]]:
        """The spans of `_kept_ranges`, `_kept_spans` and `_file_spans`."""
        return [*self._kept_ranges, *self._kept_spans, *self._file_spans]

    @cached_property
    def _file_spans(self) -> list[tuple[Code, Code]]:
        """The episode codes of each kept file with a code and of each new
        file in a film folder: from the first code up to the code after the
        last, without it."""
        spans = []
        for held in [*self._kept_files, *self._film_folder_items]:
            if held.code:
                season, episode = held.last_code
                spans.append((held.code, (season, episode + 1)))
        return spans

    @cached_property
    def _film_folder_items(self) -> list[InfoItem]:
        """The new files in a film folder."""
        return [
            item
            for item in self._items
                if item.in_film_folder
        ]  # fmt: skip

    def _key(self, run: list[InfoItem]) -> str:
        """Return the key of one run: a file name or a range. Each end
        of a range takes the width of its item."""
        if len(run) == 1:
            return run[0].name
        first, last = run[0].code, run[-1].last_code
        first_season, first_episode = first
        last_season, last_episode = last
        whole = (
            first_season < last_season
            and first_episode == self._season_bounds[first_season][0]
            and last_episode == self._season_bounds[last_season][1]
            and not self._meets_held((first_season, 0), (last_season + 1, 0))
        )
        if whole:
            return f's{first_season:02d}-s{last_season:02d}'
        return range_key(first, last, (run[0].width, run[-1].width))


class InfoTitle:
    """The show, the collection, the order, the TMDb id, and the choice of
    the held titles of the new INFO.yaml of one library folder, from the
    rules of its videos and from the old files."""

    _OPEN: _FilmKeys = (None, None, None)

    def __init__(
        self,
        folder: str,
        videos: Sequence['InfoVideo'],
        old_infos: Mapping[str, 'InfoText'],
        old_ids: Sequence[int],
        old_held: bool,
    ) -> None:
        self._folder = folder
        self._videos = videos
        self._old_infos = old_infos
        self._old_ids = old_ids
        self._old_held = old_held

    @property
    def show(self) -> str:
        """The show."""
        return self._facts[0]

    @property
    def collection(self) -> str:
        """The collection."""
        return self._facts[1]

    @property
    def order(self) -> str:
        """The order in the collection."""
        return self._facts[2]

    @property
    def tmdb(self) -> int | None:
        """The TMDb id: the id of the rules, else the id of the old files."""
        return self._facts[3]

    @property
    def held_titles(self) -> bool:
        """Whether the show keeps its held titles."""
        return self._facts[4]

    @cached_property
    def _facts(self) -> tuple[str, str, str, int | None, bool]:
        """The show, the collection, the order, the TMDb id, and whether
        the show keeps its held titles.

        Raises
        ------
        ValueError
            A film stops: its keys, or 2 values of 1 key in 2 films. Else
            the TMDb ids stop: 2 old ids, 2 rule ids, or a rule id against
            the old id. Else 2 rules stop with 2 values of `held_titles`.
        """
        return (
            *self._keys,
            self._rule_id or self._old_id,
            self._held_titles,
        )

    @cached_property
    def _keys(self) -> tuple[str, str, str]:
        """The show, the collection, and the order: the first value that a
        film gives to each key, else ''."""
        show, collection, order = (
            next(filter(None, values), '')
            for values in zip(self._OPEN, *self._film_keys.values())
        )
        return show, collection, order

    @cached_property
    def _rule_id(self) -> int | None:
        """The TMDb id that the rules give.

        Raises
        ------
        ValueError
            The old files give 2 ids before a rule stops. Two rules give 2
            ids, or a rule gives another id than the old files.
        """
        for ident in self._rule_ids:
            if ident != self._rule_ids[0]:
                raise ValueError(
                    f'two TMDb ids for {escaped(self._info)}: '
                    f'{min(self._rule_ids[0], ident)}, '
                    f'{max(self._rule_ids[0], ident)}; '
                    'give each rule of the folder the same tmdb'
                )
            if self._old_id not in (None, ident):
                raise ValueError(
                    f'other TMDb id for {escaped(self._info)}: the old file '
                    f'holds {self._old_id}, the rule gives {ident}; give the '
                    f'rule tmdb = {self._old_id}, or correct {OLD_FILES}'
                )
        return next(iter(self._rule_ids), None)

    @cached_property
    def _old_id(self) -> int | None:
        """The TMDb id that the old files give.

        Raises
        ------
        ValueError
            Two old files give 2 ids.
        """
        for ident in self._old_ids:
            if ident != self._old_ids[0]:
                raise ValueError(
                    f'two old TMDb ids for {escaped(self._info)}: '
                    f'{min(self._old_ids[0], ident)}, '
                    f'{max(self._old_ids[0], ident)}; {_RULES_OR_OLD_FILES}'
                )
        return next(iter(self._old_ids), None)

    @cached_property
    def _film_keys(self) -> dict[str, _FilmKeys]:
        """The show, the collection, and the order that each film gives, by
        its old path.

        Raises
        ------
        ValueError
            In old-path order: the keys of a film stop, or a film gives a
            key another value than an earlier film.
        """
        sets: dict[str, _FilmKeys] = {}
        for video in self._videos:
            if not video.rule.movie:
                continue
            keys = self._keys_of(video)
            for path, other in sets.items():
                if any(
                    one is not None and two is not None and one != two
                    for one, two in zip(other, keys, strict=True)
                ):
                    raise self._two_sets({path: other, video.path: keys})
            sets[video.path] = keys
        return sets

    @cached_property
    def _rule_ids(self) -> list[int]:
        """The TMDb id of each rule that gives one, in old-path order."""
        return [
            video.rule.tmdb
            for video in self._videos
                if video.rule.tmdb
        ]  # fmt: skip

    @cached_property
    def _held_titles(self) -> bool:
        """Whether the show keeps its held titles: the value of the rules,
        else whether an old file holds the line."""
        return self._old_held if self._rule_held is None else self._rule_held

    @cached_property
    def _rule_held(self) -> bool | None:
        """The value of `held_titles` that the rules give, or None.

        Raises
        ------
        ValueError
            Two rules give 2 values.
        """
        if len(self._rule_choices) > 1:
            raise ValueError(
                f'two values of held_titles for {escaped(self._info)}: false, '
                'true; give each rule of the folder the same held_titles'
            )
        return next(iter(self._rule_choices), None)

    @cached_property
    def _rule_choices(self) -> frozenset[bool]:
        """Each value of `held_titles` that a rule gives."""
        return frozenset(
            video.rule.held_titles
            for video in self._videos
                if video.rule.held_titles is not None
        )  # fmt: skip

    @property
    def _info(self) -> str:
        """The path of the new INFO.yaml."""
        return Layout.of(self._folder).info

    def _keys_of(self, video: 'InfoVideo') -> _FilmKeys:
        """Return the show, the collection, and the order that the film
        `video` gives: the value of its rule, else the value of its old
        INFO.yaml when its old and its new folder are below `movies/`. A key
        without a value is None when the film has no such old INFO.yaml,
        else ''.

        Raises
        ------
        ValueError
            An old value that the film takes is longer than `VALUE_LIMIT`,
            or an old order stands without a collection.
        """
        rule = video.rule
        old = self._old_infos.get(video.old_folder)
        if (
            old is None
            or not self._folder.startswith('movies/')
            or not video.old_folder.startswith('movies/')
        ):
            return (
                rule.show or None,
                rule.collection or None,
                rule.order or None,
            )
        info_path = escaped(Layout.of(video.old_folder).info)
        long = [
            key
            for key in ('show', 'collection')
                if not getattr(rule, key)
                and len(getattr(old, key)) > VALUE_LIMIT
        ]  # fmt: skip
        if long:
            raise ValueError(
                f'{long[0]} of {info_path} over {VALUE_LIMIT} characters: '
                f'shorten the line in {OLD_FILES}'
            )
        collection = rule.collection or old.collection
        order = rule.order or old.order
        if order and not collection:
            raise ValueError(
                f'order {escaped(order)} of {info_path} without a collection: '
                'a new INFO.yaml cannot hold it; take the line out of '
                f'{OLD_FILES}'
            )
        return rule.show or old.show, collection, order

    def _two_sets(self, sets: Mapping[str, _FilmKeys]) -> ValueError:
        """Return the error of 2 films that give 2 values to 1 key: the
        keys of each film with its old path."""
        texts = sorted(
            f'{_keys_text(keys)} of {escaped(path[:VALUE_LIMIT])}'
            for path, keys in sets.items()
        )
        return ValueError(
            'two sets of show, collection, order for '
            f'{escaped(self._info)}: {"; ".join(texts)}; '
            f'{_RULES_OR_OLD_FILES}'
        )


class InfoVideo(NamedTuple):
    """A video with a rule, placed into a library folder: its old path, its
    rule, and the folder of its old path."""

    path: str
    rule: Rule
    old_folder: str


def _keys_text(keys: _FilmKeys) -> str:
    """Return the show, the collection, and the order of a film for a
    message: none for an empty or open value."""
    return ', '.join(
        escaped((key or '')[:VALUE_LIMIT]) or 'none' for key in keys
    )


def held_codes(value: str) -> list[Code]:
    """Return the code of each episode that a value of the key `episodes`
    names, such as `s01e01-s01e02`. The form is 2 codes of 1 season, the
    second after the first. A value of another form gives none."""
    found = EPISODE_RANGE.fullmatch(value)
    if not found or max(map(len, found.groups())) > _EPISODES_DIGITS:
        return []
    season, first, last_season, last = map(int, found.groups())
    if season != last_season or last <= first:
        return []
    return [(season, number) for number in range(first, last + 1)]


def range_key(first: Code, last: Code, widths: tuple[int, int]) -> str:
    """Return the range from the code `first` to the code `last`, such as
    `s01e01-s01e02`, with the digit count of each episode number."""
    return '-'.join(
        f's{season:02d}e{episode:0{width}d}'
        for (season, episode), width in zip((first, last), widths, strict=True)
    )


def episodes_stop(
    value: str, codes: Sequence[Code], key: str, path: str
) -> str:
    """Return the stop of the line `episodes` with `value` in the entry `key`
    of the `INFO.yaml` at `path`, or '' for a line that fits a new name of
    the codes `codes`: a range (`held_codes`) that starts at the first code
    and holds each of them. For a new name with a code, the way out of a range
    from another code keeps the record of the episodes."""
    held = held_codes(value)
    way = 'correct the line, or take it out,'
    if not held:
        fault = 'is not a range of 1 season, such as s01e01-s01e02'
    elif held[0] not in codes[:1]:
        fault = 'does not start at the first code of the new name'
        if codes:
            way = 'correct the line'
    elif held[-1] < codes[-1]:
        fault = 'ends before the last code of the new name'
    else:
        return ''
    return (
        f'the line episodes {shown_key(value, quoted_if_needed)} of '
        f'{shown_key(key, escaped)} in {escaped(path)} {fault}: {way} in '
        f'{OLD_FILES}'
    )


def shown_key(key: str, form: Callable[[str], str]) -> str:
    """Return an old key for a line of the tool: its first `VALUE_LIMIT`
    characters in `form`, and `...` after them for a longer key."""
    cut = '...' if len(key) > VALUE_LIMIT else ''
    return f'{form(key[:VALUE_LIMIT])}{cut}'


def first_of(names: Sequence[str], count: int) -> str:
    """Return the first `count` of `names`, and the count of the others."""
    first = ', '.join(names[:count])
    more = len(names) - count
    return f'{first} and {more} more' if more > 0 else first


def scalar(value: str) -> str:
    """Return `value` as a YAML scalar that reads back as this text, with
    each control character in its escape form."""
    text = controls_escaped(value)
    if PLAIN_SCALAR.fullmatch(text) and not NON_TEXT.fullmatch(text):
        return text
    quoted = text.replace("'", "''")
    return f"'{quoted}'"


def _attribute_lines(attributes: dict[str, str]) -> list[str]:
    """Return the line of each attribute with a value, as an entry under
    `files` holds it."""
    return [
        f'    {name}: {scalar(value)}'
        for name, value in attributes.items()
            if value
    ]  # fmt: skip


def _episode_spans(keys: Iterable[str]) -> list[tuple[Code, Code]]:
    """Return the episode codes that each key of an episode file of `keys`
    covers: from the first code up to the second, without it."""
    spans = []
    for key in keys:
        codes = EpisodeName(key).codes
        if codes:
            (season, first), (_, last) = codes[0], codes[-1]
            spans.append(((season, first), (season, last + 1)))
    return spans


def key_covers(key: str, item: InfoItem) -> bool:
    """Return whether one kept key covers a new file: the key of its name,
    a key of an episode file of one of its episodes, or a range key of one
    of its episodes when the plan moves the video in its folder. A copy of
    an episode takes only the key of its name."""
    if key == item.name:
        return True
    if not item.code or item.copy:
        return False
    spans = _episode_spans([key])
    if item.moved:
        spans += _range_spans([key])
    return _holds_episode(spans, item)


def _range_spans(keys: Iterable[str]) -> list[tuple[Code, Code]]:
    """Return the episode codes that each range key of `keys` covers: from
    the first code up to the second, without it."""
    spans = []
    for key in keys:
        episodes = EPISODE_RANGE.fullmatch(key)
        seasons = SEASON_RANGE.fullmatch(key)
        if episodes:
            first, start, last, end = map(int, episodes.groups())
            spans.append(((first, start), (last, end + 1)))
        elif seasons:
            first, last = map(int, seasons.groups())
            spans.append(((first, 0), (last + 1, 0)))
    return spans


def rekeyed(entry: str, key: str) -> str:
    """Return the lines of an entry under `files`, with the key line of
    `key` in place of its own."""
    _, newline, attributes = entry.partition('\n')
    return f'  {scalar(key)}:{newline}{attributes}'


def covers(keys: Collection[str], item: InfoItem) -> bool:
    """Return whether one of `keys` is an entry of the file of `item`: its
    own key, the key of its folder, or a range key of one of its
    episodes."""
    if item.name in keys or item.folder in keys:
        return True
    if not item.code:
        return False
    return _holds_episode(_range_spans(keys), item)


def entry_keys(keys: Collection[str], item: InfoItem) -> list[str]:
    """Return each key of `keys` whose entry holds values of the file of
    `item`: the first of its `naming_keys`, and for a file of 2 episodes or
    more without a key of its name each of them."""
    found = naming_keys(keys, item)
    alone = item.count == 1 or item.name in keys
    return found[:1] if alone else found


# No module of the package calls it. The reference `library.py` of the parity
# property tests imports it.
def entry_key(keys: Collection[str], item: InfoItem) -> str | None:
    """Return the key of `keys`, other than the name of the file of `item`,
    whose entry holds the values of that file: the code key of its
    episodes, else of one of them (`code_key`), else a range key of one of
    them, else the key of its folder, or None (`wide_key`)."""
    for codes in (item.codes, *([code] for code in item.codes)):
        key = code_key(keys, codes)
        if key is not None:
            return key
    return wide_key(keys, item)


def wide_key(keys: Collection[str], item: InfoItem) -> str | None:
    """Return the key of `keys` that is a range key of an episode of the
    file of `item`, else the key of its folder, or None. An item with `copy`
    takes none."""
    if item.copy:
        return None
    for key in keys:
        if _holds_episode(_range_spans([key]), item):
            return key
    if item.folder and item.folder in keys:
        return item.folder
    return None


def naming_keys(keys: Collection[str], item: InfoItem) -> list[str]:
    """Return each key of `keys` that names the file of `item`, the most
    specific key first: the key of its name, the code key of its episodes and
    of each of them (`code_key`), each range key of one of them, and the key
    of its folder."""
    alone = [[code] for code in item.codes]
    found = [
        *(key for key in keys if key == item.name),
        *(code_key(keys, codes) for codes in (item.codes, *alone)),
        *(key for key in keys if _holds_episode(_range_spans([key]), item)),
        *(key for key in keys if key == item.folder),
    ]
    return [*dict.fromkeys(filter(None, found))]


def code_key(keys: Collection[str], codes: Iterable[Code]) -> str | None:
    """Return the first key of `keys` that is an episode code of exactly the
    episodes `codes`, or None."""
    episodes = {*codes}
    return next(
        (
            key
            for key in keys
                if episodes
                and {*key_codes(key)} == episodes
        ),
        None,
    )  # fmt: skip


def names_episodes(key: str) -> bool:
    """Return whether a key has the form of an episode code, such as
    `s01e02`, or of a range, such as `s01e01-s01e03` or `s01-s02`, in each
    letter case."""
    return bool(_code_spans([key]) or _range_spans([key]))


def _code_spans(keys: Iterable[str]) -> list[tuple[Code, Code]]:
    """Return the span of each episode that an episode code key of `keys`
    names (`key_codes`): from its code up to the next code, without it."""
    return [
        ((season, number), (season, number + 1))
        for key in keys
        for season, number in key_codes(key)
    ]


def _merged_spans(key: str) -> tuple[tuple[Code, Code], ...]:
    """Return the spans of the episodes that an episode code or a range key
    names, in order, with 2 spans that follow each other as 1 span."""
    merged: list[tuple[Code, Code]] = []
    for start, end in sorted({*_code_spans([key]), *_range_spans([key])}):
        if merged and merged[-1][1] == start:
            start = merged.pop()[0]
        merged.append((start, end))
    return tuple(merged)


def _holds_episode(spans: list[tuple[Code, Code]], item: InfoItem) -> bool:
    """Return whether one of `spans` holds an episode of the file of
    `item`."""
    if not item.code:
        return False
    season, episode = item.last_code
    high = (season, episode + 1)
    return any(max(item.code, start) < min(high, end) for start, end in spans)


def key_owner(paths: Collection[str], folder: str, key: str) -> str:
    """Return the path of the file that a bare key of an `INFO.yaml`
    names: its owner.

    Parameters
    ----------
    paths
        The listed paths.
    folder
        The folder of the `INFO.yaml`.
    key
        A key under `files` that names a file.

    Returns
    -------
    str
        `<folder>/<key>` when `paths` holds it, else the one path of
        `paths` below `folder` with the file name `key`, else ''.
    """
    path = f'{folder}/{key}'
    if path in paths:
        return path
    below = [
        other
        for other in paths
            if other.startswith(f'{folder}/')
            and other.rpartition('/')[2] == key
    ]  # fmt: skip
    return below[0] if len(below) == 1 else ''


class InfoText:
    """The text of an `INFO.yaml` file that this module wrote, and the path
    of that file for messages. `way_out` ends the error of an unreadable line
    that has no way out of its own."""

    def __init__(self, text: str, path: str, way_out: str = '') -> None:
        self._text = text
        self._path = path
        self._way_out = way_out

    @property
    def entries(self) -> dict[str, str]:
        """The lines of each entry under `files`, its key line first, by
        the key as text."""
        return dict(self._keyed_entries)

    @property
    def attributes(self) -> dict[str, dict[str, str]]:
        """The attributes of each entry under `files`, by the key as
        text.

        Raises
        ------
        ValueError
            The text holds a key under `files` more than one time.
        """
        self.refuse_repeated(self.entries)
        return {
            key: dict(_attribute(line) for line in lines.splitlines()[1:])
            for key, lines in self.entries.items()
        }

    @property
    def episode_lines(self) -> dict[str, str]:
        """The value of the line `episodes` of each entry under `files` with
        the line, by the key as text."""
        return {
            key: value
            for key, lines in self._keyed_entries
            for name, value in map(_attribute, lines.splitlines()[1:])
                if name == EPISODES
        }  # fmt: skip

    def refuse_repeated(self, keys: Iterable[str]) -> None:
        """Raise the stop at a key of `keys` that the text repeats.

        Parameters
        ----------
        keys
            The keys under `files` that the caller reads, as text.

        Raises
        ------
        ValueError
            The text holds a key of `keys` under `files` more than one
            time.
        """
        repeated = self.repeated_keys.keys() & keys
        if repeated:
            key = escaped(min(repeated)[:VALUE_LIMIT])
            raise ValueError(
                f'key {key} more than once in {escaped(self._path)}: keep one '
                f'block of it in {OLD_FILES}'
            )

    def refuse_twin_keys(self) -> None:
        """Raise the stop at 2 keys of 1 section that name the same episodes
        in 2 forms, such as `s01e01` and `S01E01`.

        Raises
        ------
        ValueError
            The text holds 2 such keys under `files` or under `crc32`.
        """
        for word, keys in (('keys', self.entries), ('crc32 keys', self.crc32)):
            firsts: dict[tuple[tuple[Code, Code], ...], str] = {}
            for key in filter(names_episodes, keys):
                first = firsts.setdefault(_merged_spans(key), key)
                if first != key:
                    names = ' and '.join(
                        escaped(name[:VALUE_LIMIT]) for name in (first, key)
                    )
                    raise ValueError(
                        f'{word} {names} of {escaped(self._path)} name the '
                        'same episodes: remove one of them in '
                        f'{OLD_FILES}'
                    )

    def refuse_wide_numbers(self, place: str = OLD_FILES) -> None:
        """Raise the stop at a key with a season or an episode number that no
        rule can give (`_has_wide_number`).

        Parameters
        ----------
        place
            The words for the files that the way out corrects.

        Raises
        ------
        ValueError
            The text holds such a key under `files` or under `crc32`.
        """
        for word, keys in (
            ('key', self.entries),
            ('crc32 key', dict(self._crc32_pairs)),
        ):
            for key in filter(_has_wide_number, keys):
                raise ValueError(
                    f'{word} {shown_key(key, escaped)} of '
                    f'{escaped(self._path)} holds a number outside 0 to '
                    f'{_KEY_NUMBERS[-1]} or of over {NAME_LIMIT} digits: '
                    'correct the key, or put the file name of each of its '
                    f'videos in its place, in {place}'
                )

    @property
    def repeated_keys(self) -> dict[str, int]:
        """The count of each key under `files` that the text holds more
        than one time."""
        counts = Counter(key for key, _ in self._keyed_entries)
        return {key: count for key, count in counts.items() if count > 1}

    @property
    def crc32(self) -> dict[str, str]:
        """The CRC32 value of each file name under `crc32`.

        Raises
        ------
        ValueError
            The text holds a file name under `crc32` more than one time.
        """
        counts = Counter(name for name, _ in self._crc32_pairs)
        repeated = sorted(
            name
            for name, count in counts.items()
                if count > 1
        )  # fmt: skip
        if repeated:
            key = escaped(repeated[0][:VALUE_LIMIT])
            raise ValueError(
                f'crc32 key {key} more than once in {escaped(self._path)}: '
                f'keep one line of it in {OLD_FILES}'
            )
        return dict(self._crc32_pairs)

    @property
    def _crc32_pairs(self) -> list[tuple[str, str]]:
        """The file name and the value of each line under `crc32`, in text
        order, with each repeat of a name."""
        pairs = [
            line.strip().rsplit(': ', 1) for line in self._section('crc32')
        ]
        return [(_unquoted(name), _unquoted(value)) for name, value in pairs]

    @property
    def verified_on(self) -> str:
        """The date under `crc32_verified`, or ''."""
        return self._value('crc32_verified')

    @property
    def show(self) -> str:
        """The value of `show`, without its quotes, or ''."""
        return _unquoted(self._value('show'))

    @property
    def collection(self) -> str:
        """The value of `collection`, without its quotes, or ''."""
        return _unquoted(self._value('collection'))

    @property
    def order(self) -> str:
        """The value of `order`, without its quotes, or ''."""
        return _unquoted(self._value('order'))

    @property
    def tmdb(self) -> int | None:
        """The TMDb id on the line `tmdb`, or None."""
        value = self._value('tmdb')
        return int(value) if value else None

    @property
    def held_titles(self) -> bool:
        """Whether the text holds the line `held_titles`."""
        return bool(self._value('held_titles'))

    @cached_property
    def _keyed_entries(self) -> list[tuple[str, str]]:
        """The key and the lines of each entry under `files`, in text
        order, with each repeat of a key."""
        blocks: list[tuple[str, list[str]]] = []
        key = ''
        for line in self._section('files'):
            if not line.startswith('    '):
                key = _unquoted(line.strip().removesuffix(':'))
                blocks.append((key, [line]))
            elif key:
                blocks[-1][1].append(line)
        return [(key, '\n'.join(lines)) for key, lines in blocks]

    def _section(self, key: str) -> list[str]:
        """Return the indented lines under one top-level key."""
        return self._sections.get(key, [])[1:]

    def _value(self, key: str) -> str:
        """Return the value on the line of one top-level key, or ''."""
        return self._sections.get(key, [''])[0].partition(': ')[2]

    @cached_property
    def _sections(self) -> dict[str, list[str]]:
        """The lines of each top-level key, its key line first, by the
        key.

        Raises
        ------
        ValueError
            A line is not one that `InfoFile` writes in its place.
        """
        sections: dict[str, list[str]] = {}
        lines: list[str] = []
        for number, line in enumerate(self._lines, start=1):
            if CONTROLS.search(line):
                raise self._unreadable(
                    number,
                    line,
                    '; remove the raw control character from the file and '
                    'each copy of it, then scan the drive again',
                )
            key = line.partition(':')[0]
            way_out = _HELD_WAY if key == 'held_titles' else self._way_out
            if line.startswith(' '):
                lines.append(line)
            elif key in sections:
                raise self._unreadable(number, line, way_out)
            else:
                lines = sections[key] = [line]
            if not _readable(lines):
                raise self._unreadable(number, line, way_out)
        return sections

    @property
    def _lines(self) -> list[str]:
        """The lines of the text, each without its line end: a line feed,
        a CR LF, a CR, or the end of the text."""
        *lines, last = (
            self._text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
        )
        return [*lines, last] if last else lines

    def _unreadable(
        self, number: int, line: str, way_out: str = ''
    ) -> ValueError:
        """Return the error of a line that `InfoFile` does not write, with
        the first `VALUE_LIMIT` characters of the line in quotes, and `...`
        after the quotes when the line holds more. `way_out` ends the text."""
        shown = escaped(repr(line[:VALUE_LIMIT]))
        cut = '...' if len(line) > VALUE_LIMIT else ''
        return BadLine(
            f'cannot read line {number} of {escaped(self._path)}: '
            f'{shown}{cut}{way_out}',
            number,
        )


class BadLine(ValueError):
    """A line of an `INFO.yaml` text that `InfoFile` does not write in its
    place, with the number of that line."""

    def __init__(self, text: str, number: int) -> None:
        super().__init__(text)
        self.number = number


def _readable(lines: list[str]) -> bool:
    """Return whether the last of the lines of a section is a line that
    `InfoFile` writes in its place."""
    key_line, body_line = LINE_FORMS.get(lines[0].partition(':')[0], NO_LINE)
    if len(lines) == 1:
        return bool(key_line.fullmatch(lines[0]))
    if len(lines) == 2 and lines[1].startswith('    '):
        return False
    return bool(body_line.fullmatch(lines[-1]))


def _has_wide_number(key: str) -> bool:
    """Return whether an old key is an episode code or a range key with a
    number outside `_KEY_NUMBERS`, or holds a number of over `NAME_LIMIT`
    digits there or in a video code of a file name or of its folder."""
    named = _NUMBER_KEY.fullmatch(key) is not None
    codes = [key] if named else EpisodeName(key).video_codes
    numbers = re.findall('[0-9]+', ' '.join(codes))
    return any(
        len(number) > NAME_LIMIT or (named and int(number) not in _KEY_NUMBERS)
        for number in numbers
    )


def _attribute(line: str) -> tuple[str, str]:
    """Return the name and the value of one attribute line of an entry."""
    name, _, value = line.strip().partition(': ')
    return name, _unquoted(value)


def _unquoted(text: str) -> str:
    """Return the text of a scalar that `scalar` may have quoted."""
    if len(text) > 1 and text[0] == text[-1] == "'":
        return text[1:-1].replace("''", "'")
    return text

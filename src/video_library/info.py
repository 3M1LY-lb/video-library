"""The `INFO.yaml` file of one library folder."""

import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from functools import cached_property
from typing import NamedTuple

from .catalog import LIBRARY_ROOTS, ORDER
from .controls import CONTROLS, controls_escaped, escaped
from .episode_name import EpisodeName
from .names import NAME

PLAIN_SCALAR = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._,+/()'-]*(?<! )")
NON_TEXT = re.compile(
    r'y|n|yes|no|true|false|on|off|null|~|\d{4}-\d\d-\d\d|'
    r'[-+]?(?:0b[01_]+|0x[0-9a-f_]+|0o[0-7]+|\.[0-9]+|'
    r'[0-9][0-9_]*(?:\.[0-9_.]*)?(?:e[-+]?[0-9]+)?)',
    re.IGNORECASE,
)
EPISODE_RANGE = re.compile('s([0-9]+)e([0-9]+)-s([0-9]+)e([0-9]+)')
SEASON_RANGE = re.compile('s([0-9]+)-s([0-9]+)')
EPISODE_CODE = re.compile('s([0-9]+)e([0-9]+)')
SCALAR = rf"(?:{PLAIN_SCALAR.pattern}|'(?:(?!{CONTROLS.pattern})[^']|'')*')"
NEVER = re.compile('(?!)')
NO_LINE = (NEVER, NEVER)
# The most characters of a value of an `INFO.yaml` text that `Info` or a
# stop prints.
VALUE_LIMIT = 300
# The film key lines hold the values that the catalog accepts, plain or
# quoted.
COLLECTION_LINE = re.compile(
    rf"collection: ('?)(?!(?:{'|'.join(LIBRARY_ROOTS)})\1$){NAME.pattern}\1"
)
ORDER_LINE = re.compile(rf"order: ('?){ORDER.pattern}\1")
# The id line holds a TMDb id from 1 to 999999999 in ASCII digits, without
# a sign or a leading zero.
TMDB_LINE = re.compile('tmdb: [1-9][0-9]{0,8}')
LINE_FORMS = {
    'show': (re.compile(rf'show: {SCALAR}'), NEVER),
    'collection': (COLLECTION_LINE, NEVER),
    'order': (ORDER_LINE, NEVER),
    'tmdb': (TMDB_LINE, NEVER),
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
    # `Library._carries_crc32`.
    crc32_carried: bool = False
    # Whether a CRC32 test of this run fails the value or reads another
    # value than the old value: `Library._fails_crc32`.
    crc32_failed: bool = False

    @property
    def last_code(self) -> Code:
        """The code of the last episode of the file."""
        season, episode = self.code
        return (season, episode + self.count - 1)


class InfoFile:
    """The attributes, CRC32 values and show of the files in a folder,
    the collection and the order tag of a film, and the TMDb id of the
    show or the film.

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
        kept_verified_on: str,
        kept_files: Sequence[InfoItem],
        library_folder: str,
        collection: str = '',
        order: str = '',
        tmdb: int | None = None,
    ) -> None:
        self._items = items
        self._show = show
        self._collection = collection
        self._order = order
        self._tmdb = tmdb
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
            names = ', '.join(self._covered)
            keys = ', '.join(self._cover_keys)
            raise ValueError(
                f'kept entries cover new files: {names}; '
                f'folder {self._library_folder}: key {keys}'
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
                if _key_covers(key, item)
        })  # fmt: skip

    @property
    def _keyed(self) -> list[InfoItem]:
        """The new files, without the copies that stay under a kept range
        key."""
        return [item for item in self._items if not self._ranged(item)]

    def _ranged(self, item: InfoItem) -> bool:
        """Return whether a kept range key covers a copy that its folder
        holds under no key of its own.

        A range entry covers each file of its episodes that has no entry of
        its own.
        """
        if not (item.copy and item.unkeyed):
            return False
        return self._in_kept_range(item)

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
        else beside a carried value the oldest date when each value has a
        date.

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
        if self._carries_crc32 and '' not in dates:
            return min(dates)
        return ''

    @cached_property
    def _test_dates(self) -> dict[str, str]:
        """The date on which each listed CRC32 value passed the test, by
        file name: '' for a value that failed or has no date."""
        kept = dict.fromkeys(self._kept_crc32, self._kept_verified_on)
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
    def crc32_dates(self) -> tuple[str, dict[str, int]] | None:
        """The test date of the file and the count of the CRC32 values of
        each other test date, when a value carries and the values hold
        more than one date; else None."""
        if self._carries_crc32 and self._other_dates:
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
        first_season, first_episode = run[0].code
        last_season, last_episode = run[-1].last_code
        whole = (
            first_season < last_season
            and first_episode == self._season_bounds[first_season][0]
            and last_episode == self._season_bounds[last_season][1]
            and not self._meets_held((first_season, 0), (last_season + 1, 0))
        )
        if whole:
            return f's{first_season:02d}-s{last_season:02d}'
        return (
            f's{first_season:02d}e{first_episode:0{run[0].width}d}-'
            f's{last_season:02d}e{last_episode:0{run[-1].width}d}'
        )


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


def _key_covers(key: str, item: InfoItem) -> bool:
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
    season, episode = item.last_code
    high = (season, episode + 1)
    return any(max(item.code, start) < min(high, end) for start, end in spans)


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
    season, episode = item.last_code
    high = (season, episode + 1)
    return any(
        max(item.code, start) < min(high, end)
        for start, end in _range_spans(keys)
    )


def entry_key(keys: Collection[str], item: InfoItem) -> str | None:
    """Return the key of `keys`, other than the name of the file of `item`,
    whose entry holds the values of that file: the key of one of its
    episode codes, else a range key of one of its episodes, else the key
    of its folder, or None. A copy of an episode takes only the key of
    its name."""
    if item.copy:
        return None
    for spans_of in (_code_spans, _range_spans):
        for key in keys:
            if _holds_episode(spans_of([key]), item):
                return key
    if item.folder and item.folder in keys:
        return item.folder
    return None


def _code_spans(keys: Iterable[str]) -> list[tuple[Code, Code]]:
    """Return the episode code that each episode code key of `keys`
    covers: from the code up to the next code, without it."""
    spans = []
    for key in keys:
        code = EPISODE_CODE.fullmatch(key)
        if code:
            season, episode = map(int, code.groups())
            spans.append(((season, episode), (season, episode + 1)))
    return spans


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
    of that file for messages."""

    def __init__(self, text: str, path: str) -> None:
        self._text = text
        self._path = path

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
        if self.repeated_keys:
            key = escaped(min(self.repeated_keys)[:VALUE_LIMIT])
            raise ValueError(
                f'key {key} more than once in {escaped(self._path)}: keep one '
                'block of it in the old file and its copy'
            )
        return {
            key: dict(_attribute(line) for line in lines.splitlines()[1:])
            for key, lines in self.entries.items()
        }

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
        pairs = [
            line.strip().rsplit(': ', 1) for line in self._section('crc32')
        ]
        counts = Counter(_unquoted(name) for name, _ in pairs)
        repeated = sorted(
            name
            for name, count in counts.items()
                if count > 1
        )  # fmt: skip
        if repeated:
            key = escaped(repeated[0][:VALUE_LIMIT])
            raise ValueError(
                f'crc32 key {key} more than once in {escaped(self._path)}: '
                'keep one line of it in the old file and its copy'
            )
        return {_unquoted(name): _unquoted(value) for name, value in pairs}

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
        for number, line in enumerate(self._text.splitlines(), start=1):
            key = line.partition(':')[0]
            if line.startswith(' '):
                lines.append(line)
            elif key in sections:
                raise self._unreadable(number, line)
            else:
                lines = sections[key] = [line]
            if not _readable(lines):
                raise self._unreadable(number, line)
        return sections

    def _unreadable(self, number: int, line: str) -> ValueError:
        """Return the error of a line that `InfoFile` does not write."""
        return BadLine(
            f'cannot read line {number} of {self._path}: {line!r}', number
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


def _attribute(line: str) -> tuple[str, str]:
    """Return the name and the value of one attribute line of an entry."""
    name, _, value = line.strip().partition(': ')
    return name, _unquoted(value)


def _unquoted(text: str) -> str:
    """Return the text of a scalar that `scalar` may have quoted."""
    if len(text) > 1 and text[0] == text[-1] == "'":
        return text[1:-1].replace("''", "'")
    return text

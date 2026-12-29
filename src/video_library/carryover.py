"""The old `INFO.yaml` values that the new files of a plan carry."""

from collections.abc import (
    Callable,
    Collection,
    Container,
    Iterable,
    Mapping,
)
from datetime import date
from functools import cached_property
from typing import NamedTuple

from .catalog import RULE_ACTIONS, Rule
from .catalog_text import entries_line, match_line, toml_value
from .controls import escaped, quoted_if_needed
from .episode_name import key_codes
from .files import LimitError, missing_copy
from .health import Crc32Table, DamageRecord
from .info import (
    ATTRIBUTES,
    EPISODES,
    KEY_COUNT,
    OLD_FILES,
    STREAM_ATTRIBUTES,
    VALUE_LIMIT,
    Code,
    InfoItem,
    InfoText,
    code_key,
    entry_keys,
    episodes_stop,
    first_of,
    held_codes,
    key_covers,
    key_owner,
    names_episodes,
    naming_keys,
    rekeyed,
    shown_key,
    wide_key,
)
from .nfo import NFO_LIMIT
from .paths import VIDEOS, Layout
from .placement import Placement, episode_codes
from .streams import StreamTable
from .tree import LibraryTree


class Carryover:
    """The kept values of the old `INFO.yaml` files of one plan, for the
    new `INFO.yaml` files that `Library` writes."""

    def __init__(
        self,
        *,
        placements: dict[str, Placement],
        tree: LibraryTree,
        rules: dict[str, Rule | None],
        targets: dict[str, str],
        videos: list[str],
        kept_videos: dict[str, list[str]],
        kept_paths: frozenset[str],
        reflowed: dict[str, str],
        sharers: frozenset[str],
        read_text: Callable[[str, int, int], str],
        sizes: dict[str, int],
        verified_on: str,
        crc32: Crc32Table,
        damage: DamageRecord,
        streams: StreamTable,
    ) -> None:
        self._placements = placements
        self._tree = tree
        self._rules = rules
        self._targets = targets
        self._videos = videos
        self._kept_videos = kept_videos
        self._kept_paths = kept_paths
        self._reflowed = reflowed
        self._sharers = sharers
        self._read_text = read_text
        self._sizes = sizes
        self._verified_on = verified_on
        self._crc32 = crc32
        self._damage = damage
        self._streams = streams

    @cached_property
    def suspects(self) -> frozenset[str]:
        """The old paths of the videos without a damage record whose old
        entry holds `damaged: suspect` and that pass the CRC32 test of this
        run."""
        return frozenset(
            path
            for path, entry in self.old_entries.items()
                if entry.get('damaged') == 'suspect'
                and path not in self._damage.reasons
                and self._crc32.results.get(path) == 'ok'
        )  # fmt: skip

    @cached_property
    def leaving_files(self) -> list[str]:
        """The old paths of the listed files that the plan takes out of the
        library roots. The name of each file is a key of the kept entries
        of its library folder, and the file owns that key, or no staying
        file of that folder has that name."""
        leaving: list[tuple[str, str, str]] = []
        staying: set[tuple[str, str]] = set()
        for path, target in self._targets.items():
            folder = self._tree.place(path).folder
            name = path.rpartition('/')[2]
            if name not in self._kept_entries.get(folder, {}):
                continue
            new_folder = self._tree.place(target).folder
            if new_folder == folder:
                staying.add((folder, name))
            elif not new_folder:
                leaving.append((folder, name, path))
        return sorted(
            path
            for folder, name, path in leaving
                if (folder, name) not in staying
                or self._owns(path)
        )  # fmt: skip

    @cached_property
    def carried(self) -> dict[str, str]:
        """The new path of each renamed or moved video, and of each kept
        file that the plan renames, whose kept entry follows it, by old
        path. The file owns a key of the kept entries of its old library
        folder."""
        carried = {}
        for path, target in self._retargeted.items():
            kept = self._kept_entries.get(self._tree.place(path).folder, {})
            if path.rpartition('/')[2] in kept and self._owns(path):
                carried[path] = target
        return carried

    @cached_property
    def kept_folders(self) -> frozenset[str]:
        """The library folders without a new video that get a new INFO.yaml
        for their kept entries: each folder that keeps a video that loses a
        kept entry, or that a renamed or moved video leaves without its
        entry.

        Raises
        ------
        ValueError
            The kept entries or CRC32 values of an old INFO.yaml have no
            new file.
            A new INFO.yaml drops the old entry of a kept video.
            The old INFO.yaml of a collection folder holds a TMDb id.
            The TMDb id of an old file reaches two new files.
            The TMDb id of an old file reaches no new file.
            The old INFO.yaml of a film folder holds the line `held_titles`.
            The line `held_titles` of an old file reaches two new files.
            The line `held_titles` of an old file reaches no new file.
            A kept video loses its old entry without a new INFO.yaml.
        """
        if self._orphans:
            paths = [Layout.of(folder).info for folder in self._orphans]
            names = escaped(', '.join(paths))
            raise ValueError(
                f'kept entries without a new file: {names}; '
                'no new INFO.yaml there'
            )
        if self._dropped:
            names = escaped(', '.join(self._dropped))
            left_out = [
                shown_key(key, quoted_if_needed) for key in self._left_out_keys
            ]
            keys = first_of(left_out, KEY_COUNT)
            raise _entries_stop(
                f'kept videos without kept entries: {names}; '
                'kept_entries leaves out an entry of each'
                + (f': {keys}' if keys else ''),
                self._dropped_ways,
            )
        if self._lost_folders:
            path = escaped(Layout.of(self._lost_folders[0]).info)
            raise ValueError(
                f'TMDb id {self.old_infos[self._lost_folders[0]].tmdb} of '
                f'{path} reaches '
                'no new INFO.yaml; keep the old file'
            )
        if self._lost_held:
            path = escaped(Layout.of(self._lost_held[0]).info)
            raise ValueError(
                f'held_titles of {path} reaches no new INFO.yaml; keep the '
                'old file'
            )
        if self._dropped_without_file:
            names = escaped(', '.join(self._dropped_without_file))
            raise ValueError(
                f'kept videos that lose their entries: {names}; '
                'keep the old INFO.yaml'
            )
        return self._alone_folders

    @cached_property
    def carried_entries(self) -> dict[str, dict[str, str]]:
        """The kept entries of each new INFO.yaml, by its folder and key.
        A carried entry names the new file. In its old library folder it
        keeps its old key, so that a new file under the old name stops the
        plan. In another library folder its key is the new file name.

        Raises
        ------
        ValueError
            A kept entry of another library folder, or a second carried
            entry, has the new file name of a carried entry as its key.
            Another kept entry of the same folder has it (`_twin_keys`).
        """
        if twins := self._twin_keys:
            folder, old_key, new_key = twins[0]
            twin = escaped(new_key)
            raise ValueError(
                f'2 kept entries take the key {twin} in '
                f'{escaped(Layout.of(folder).info)}: {escaped(old_key)}, '
                f'which the plan renames, and {twin}; give the renamed video '
                f'another name by its rule, or take {twin} out of '
                f'kept_entries and out of {OLD_FILES}'
            )
        entries = {
            folder: dict(kept) for folder, kept in self._kept_entries.items()
        }
        covered = []
        keys: dict[str, set[str]] = {}
        for path, target in self.carried.items():
            old, key = (
                self._tree.place(path).folder,
                path.rpartition('/')[2],
            )
            new = self._tree.place(target).folder
            name = target.rpartition('/')[2]
            taken = self._kept_entries.get(new, {}) | entries.get(new, {})
            if new == old:
                entries[old][key] = rekeyed(entries[old][key], name)
            elif name in taken:
                covered.append(name)
                keys.setdefault(new, set()).add(name)
            else:
                entry = rekeyed(entries[old].pop(key), name)
                entries.setdefault(new, {})[name] = entry
        if covered:
            raise _covered_error(covered, keys, 'key')
        return entries

    @cached_property
    def kept_crc32(self) -> dict[str, dict[str, str]]:
        """The CRC32 values that each new INFO.yaml keeps, by its folder:
        the values that stay in the folder of an old file
        (`_staying_crc32`), and the old value of each renamed or moved video
        and of each renamed kept file under its new name.

        Raises
        ------
        ValueError
            An old file gives a value under the new file name of a renamed
            or moved video, of a renamed kept file, or of a video of
            `_outside_without_crc32`, or under a code of `_covering_codes`.
        """
        covered = []
        keys: dict[str, set[str]] = {}
        for target in [
            *self._retargeted.values(),
            *self._outside_without_crc32,
        ]:
            name = target.rpartition('/')[2]
            folder = self._tree.place(target).folder
            if name in self._old_crc32.get(folder, {}):
                covered.append(name)
                keys.setdefault(folder, set()).add(name)
        for folder, name, key in self._covering_codes:
            covered.append(name)
            keys.setdefault(folder, set()).add(key)
        if covered:
            raise _covered_error(covered, keys, 'crc32')
        kept = dict(self._staying_crc32)
        for folder, values in self._moved_crc32.items():
            moved = {name: value for name, (value, _) in values.items()}
            kept[folder] = kept.get(folder, {}) | moved
        return kept

    @cached_property
    def dates(self) -> dict[str, dict[str, str]]:
        """The date of the CRC32 test of each kept value of each new
        INFO.yaml: by the folder of the new file, then by file name. An old
        file without a value in its folder gives no date.

        Raises
        ------
        ValueError
            The date of an old file is not a date of the calendar.
            The date is after the date of this run.
        """
        dates: dict[str, dict[str, str]] = {}
        for folder, info in self._kept_infos.items():
            if self._staying_crc32[folder]:
                verified_on = self._old_date(Layout.of(folder).info, info)
                dates[folder] = dict.fromkeys(
                    self._staying_crc32[folder], verified_on
                )
        for folder, values in self._moved_crc32.items():
            moved = {
                name: verified_on for name, (_, verified_on) in values.items()
            }
            dates[folder] = dates.get(folder, {}) | moved
        return dates

    @cached_property
    def kept_files(self) -> dict[str, list[InfoItem]]:
        """The INFO.yaml item of each kept video, by its library folder."""
        return {
            folder: [self._old_item(video) for video in videos]
            for folder, videos in self._kept_videos.items()
        }

    @cached_property
    def old_infos(self) -> dict[str, InfoText]:
        """The text of each old INFO.yaml that `plan` reads, by the folder
        of that file: each file whose rule keeps entries, and each file
        without a keep row in a folder that does not leave the library
        whole."""
        infos = dict(self._kept_infos)
        for folder in sorted(self._read_folders):
            info_path = Layout.of(folder).info
            old = self._placements.get(info_path)
            if folder not in infos and old and old.kind != 'keep':
                infos[folder] = self._old_info(info_path)
        return infos

    @cached_property
    def old_ids(self) -> dict[str, list[int]]:
        """The TMDb ids that the old files give each new INFO.yaml, by its
        folder, in the order of the old folders."""
        ids: dict[str, list[int]] = {}
        for old, folders in sorted(self._id_folders.items()):
            for folder in folders:
                ids.setdefault(folder, []).append(self.old_infos[old].tmdb)
        return ids

    @cached_property
    def held_titles(self) -> frozenset[str]:
        """The library folders whose new INFO.yaml takes the line
        `held_titles` of an old file."""
        return frozenset().union(*self._held_folders.values())

    @cached_property
    def info_folders(self) -> frozenset[str]:
        """The library folders that get a new INFO.yaml: the new folder of
        each video, and each folder with kept entries and a kept video.
        The second term is wider than `InfoRenewal.info_files`, which stops on
        such a folder unless an entry leaves it."""
        return self._video_folders | (
            self._kept_infos.keys() & self._kept_videos.keys()
        )

    @cached_property
    def new_folders(self) -> list[str]:
        """The new library folder of each video, in the order of the
        videos: an empty name for a video that leaves the library."""
        return [
            self._tree.place(self._targets[path]).folder
            for path in self._videos
        ]

    @cached_property
    def episode_counts(self) -> dict[str, int]:
        """The count of the episodes that a video holds (`_held_codes`), by
        its old path, for each video whose new name states fewer."""
        counts = {}
        for path in self._videos:
            held = len(self._held_codes(path))
            if held > self._placements[path].episode_count:
                counts[path] = held
        return counts

    @cached_property
    def video_crc32(self) -> dict[str, '_VideoCrc32']:
        """The CRC32 facts of the new entry of each video, by its old
        path."""
        return {
            path: _VideoCrc32(
                *self._crc32_of(path),
                self._carries_crc32(path),
                self._fails_crc32(path),
            )
            for path in self._videos
        }

    @cached_property
    def unkeyed(self) -> frozenset[str]:
        """The old paths of the videos that stay in their library folder
        under no key of their own in its old INFO.yaml with kept entries, and
        that take no old entry (`old_entries`)."""
        unkeyed = set()
        for path in self._videos:
            folder = self._tree.place(path).folder
            info = self._kept_infos.get(folder)
            stays = folder == self._tree.place(self._targets[path]).folder
            if (
                stays
                and info
                and path.rpartition('/')[2] not in info.entries
                and path not in self.old_entries
            ):
                unkeyed.add(path)
        return frozenset(unkeyed)

    @cached_property
    def lost_keys(self) -> list[tuple[str, str]]:
        """The library folder and the key of each `_open_keys` outside
        `_refusals`, which give the reason of the loss."""
        return [key for key in self._open_keys if key not in self._refusals]

    @cached_property
    def refused_keys(self) -> dict[tuple[str, str], list[str]]:
        """The videos of `_refusals` that still lack a value of the key
        (`_lacks_value`), by the library folder and the key."""
        lacking = {
            (folder, key): [
                path for path in paths if self._lacks_value(path, folder, key)
            ]
            for (folder, key), paths in self._refusals.items()
        }
        return {place: paths for place, paths in lacking.items() if paths}

    @property
    def _twin_keys(self) -> list[tuple[str, str, str]]:
        """The library folder, the old key, and the new key of each entry of
        `carried` that takes the key of another kept entry of its folder. A
        kept entry that follows its own video leaves its old key free."""
        places = [
            [
                (self._tree.place(path).folder, path.rpartition('/')[2])
                for path in move
            ]
            for move in self.carried.items()
        ]
        followed = [old for old, _ in places]
        return [
            (folder, key, name)
            for (folder, key), (new, name) in places
                if new == folder
                and (new, name) not in followed
                and name in self._kept_entries[folder]
        ]  # fmt: skip

    def _held_codes(self, path: str) -> list[Code]:
        """Return the episodes that a placed video holds, or none: those of
        the line `episodes` of its old entry, else those of its old name. A
        rule that gives another number (`_readings`) and the key
        `episode_count` corrects that name, so the name then gives none."""
        line = self.old_entries.get(path, {}).get(EPISODES)
        if line:
            return held_codes(line)
        named, ruled = self._readings(path)
        if named == ruled or self._rules[path].episode_count is None:
            return named
        return []

    def _lacks_value(self, path: str, folder: str, key: str) -> bool:
        """Return whether a value of the old key `key` of `folder` is open
        for one video that does not take it: an attribute of the entry that
        no input gives (`given_by`), or a CRC32 value that the folder does
        not keep, which no input ends."""
        info = self.old_infos[folder]
        if key in info.crc32 and key not in self._old_crc32.get(folder, {}):
            return True
        given = self.given_by(path)
        return any(
            value and name not in given
            for name, value in info.attributes.get(key, {}).items()
        )

    @cached_property
    def _refusals(self) -> dict[tuple[str, str], list[str]]:
        """The old paths of the placed videos that do not take the values of
        the key that held them (`_held_key`, `_taken_key`), by the library
        folder and the key. A key of `_unkept_values` counts, also when
        another video takes its values."""
        refused: dict[tuple[str, str], list[str]] = {}
        for folder, info in self.old_infos.items():
            unkept = self._unkept_values(folder, info)
            sections = [*zip((info.entries, info.crc32), unkept, strict=True)]
            for path in self._placed_videos(folder):
                held = [
                    key
                    for keys, values in sections
                    for key in [self._held_key(path, keys)]
                        if key in values
                        and self._taken_key(path, keys) is None
                ]  # fmt: skip
                for key in dict.fromkeys(held):
                    refused.setdefault((folder, key), []).append(path)
        return refused

    @cached_property
    def _open_keys(self) -> list[tuple[str, str]]:
        """The library folder and each key of an old INFO.yaml with a value
        that goes to no new file: each of `_unkept_values` that no video of
        `_placed_videos` takes (`_taken_entries`, `_crc32_key`). A kept file
        that the plan renames takes its CRC32 value along only beside kept
        entries (`_moved_crc32`). A key of `_removed_keys` does not
        count."""
        found: list[tuple[str, str]] = []
        for folder, info in self.old_infos.items():
            placed = self._placed_videos(folder)
            renamed = [
                path
                for path in self._reflowed
                    if folder in self._kept_infos
                    and self._tree.place(path).folder == folder
            ]  # fmt: skip
            taken = self._taken_entries.get(folder, set())
            moved = {
                self._crc32_key(path, info) for path in [*placed, *renamed]
            }
            entries, crc32 = self._unkept_values(folder, info)
            removed = self._removed_keys(folder, info)
            keys = [
                *(key for key in entries if key not in taken),
                *(key for key in crc32 if key not in moved),
            ]
            found += [
                (folder, key)
                for key in dict.fromkeys(keys)
                    if key not in removed
            ]  # fmt: skip
        return found

    def _unkept_values(
        self, folder: str, info: InfoText
    ) -> tuple[list[str], list[str]]:
        """Return the keys of the old INFO.yaml `info` of `folder` whose
        entry holds a value, and those with a CRC32 value, without the values
        that stay under their key (`_kept_entries`, `_old_crc32`)."""
        entries = self._kept_entries.get(folder, {})
        crc32 = self._old_crc32.get(folder, {})
        return (
            [
                key
                for key, lines in info.entries.items()
                    if '\n' in lines
                    and key not in entries
            ],
            [key for key in info.crc32 if key not in crc32],
        )  # fmt: skip

    def _placed_videos(self, folder: str) -> list[str]:
        """Return the old path of each placed video of a library folder that
        stays in the library."""
        return [
            path
            for path, new in zip(self._videos, self.new_folders, strict=True)
                if new
                and self._tree.place(path).folder == folder
        ]  # fmt: skip

    def _removed_keys(self, folder: str, info: InfoText) -> frozenset[str]:
        """Return the keys of the old INFO.yaml `info` of `folder` that name
        only videos that a `remove` rule takes out (`naming_keys`). A video
        counts by its old name and by its rule (`_old_items`). A key that
        names no video is not among them."""
        removed: set[str] = set()
        staying: set[str] = set()
        for path, placement in self._placements.items():
            if (
                placement.extension not in VIDEOS
                or self._tree.place(path).folder != folder
            ):
                continue
            found = removed if placement.kind == 'remove' else staying
            for item in self._old_items(path):
                for keys in (info.entries, info.crc32):
                    found.update(naming_keys(keys, item))
        return frozenset(removed - staying)

    def given_by(self, path: str) -> dict[str, str]:
        """Return the source of each attribute of one video that an input
        gives: 'rule' for a rule key, then 'damage' for a damage record,
        then 'streams' for a readable row of the streams. Its new entry
        does not take an old value of these attributes."""
        stream = self._streams.row(path)
        readable = stream is not None and bool(stream.container)
        recorded = path in self._damage.reasons
        rule = self._rules[path]
        given: dict[str, str] = {}
        for name in ATTRIBUTES:
            if getattr(rule, name, None) is not None:
                given[name] = 'rule'
            elif name == 'damaged' and recorded:
                given[name] = 'damage'
            elif name in STREAM_ATTRIBUTES and readable:
                given[name] = 'streams'
        return given

    @cached_property
    def old_entries(self) -> dict[str, dict[str, str]]:
        """The attributes of the old entry of each video (`_old_key`), by
        the old path of the video.

        Raises
        ------
        ValueError
            An old entry holds a key that a new entry cannot hold.
            An old value that the new entry takes is longer than
            `VALUE_LIMIT`.
            The line `episodes` of an old entry does not fit the new name.
        """
        entries = {}
        for path, info in self._old_video_infos.items():
            key = self._old_key(path, info)
            if key is not None:
                attributes = info.attributes[key]
                unknown = sorted(attributes.keys() - {*ATTRIBUTES, EPISODES})
                long = sorted(
                    key
                    for key, value in attributes.items()
                        if len(value) > VALUE_LIMIT
                        and key != EPISODES
                        and key not in self.given_by(path)
                )  # fmt: skip
                if unknown or long:
                    folder = self._tree.place(path).folder
                    info_path = escaped(Layout.of(folder).info)
                    name = escaped(key[:VALUE_LIMIT])
                    if unknown:
                        first = escaped(unknown[0][:VALUE_LIMIT])
                        more = len(unknown) - 1
                        others = f' and {more} more' if more else ''
                        raise ValueError(
                            f'key {first}{others} of {name} in {info_path}: '
                            'a new INFO.yaml cannot hold it; take the line '
                            f'out of {OLD_FILES}'
                        )
                    raise ValueError(
                        f'{escaped(long[0])} of {name} in {info_path} over '
                        f'{VALUE_LIMIT} characters: shorten the line in '
                        f'{OLD_FILES}'
                    )
                if EPISODES in attributes:
                    self._refuse_episodes(path, key, attributes[EPISODES])
                entries[path] = attributes
        return entries

    def _refuse_episodes(self, path: str, key: str, value: str) -> None:
        """Raise the stop at the line `episodes` with `value` of the old entry
        `key` of one video when it does not fit the new name
        (`episodes_stop`). `tidy` refuses a line that it reads under the old
        name and that fits only a new number, so the stop then names the run
        of `tidy` that does not read the line."""
        placement = self._placements[path]
        codes = episode_codes(placement) if placement.kind == 'episode' else []
        info_path = Layout.of(self._tree.place(path).folder).info
        stop = episodes_stop(value, codes, key, info_path)
        if not stop:
            return
        old = placement.old_codes
        named = key == path.rpartition('/')[2]
        if named and old and codes and codes[0] != old[0]:
            stop += (
                '; tidy tests the line by the old name: until the video has '
                'its new name, run tidy without --texts, and with --titles '
                'held or --titles database'
            )
        raise ValueError(stop)

    @cached_property
    def _kept_entries(self) -> dict[str, dict[str, str]]:
        """The kept entries of each old INFO.yaml, by the folder of that
        file. A key with only a CRC32 value gives an entry without a value.

        Raises
        ------
        ValueError
            The old file holds neither an entry nor a CRC32 value of a key
            that its rule keeps, or more than one entry.
        """
        kept = {}
        for path, rule in sorted(self._rules.items()):
            if not (rule and rule.kept_entries):
                continue
            folder = path.rpartition('/')[0]
            info = self._kept_infos[folder]
            blocks = info.entries
            crc32 = info.crc32
            missing = [
                key
                for key in rule.kept_entries
                    if key not in blocks
                    and key not in crc32
            ]  # fmt: skip
            if missing:
                keys = escaped(', '.join(missing))
                raise _entries_stop(
                    f'no entry {keys} in {escaped(path)}',
                    [self._way_out(folder, info)],
                )
            info.refuse_repeated(rule.kept_entries)
            kept[folder] = {
                key: blocks[key] if key in blocks else rekeyed('', key)
                for key in rule.kept_entries
            }
        return kept

    def _way_out(self, folder: str, info: InfoText) -> '_WayOut':
        """Return the way out of a stop on `kept_entries`, where `info` is
        the old INFO.yaml of `folder`: the lines of a rule with the
        held keys of its rule and the keys of `_video_keys`. A key of
        `_covering_keys` stops the plan again, so the way out then names
        that key. It also names each of `_unheld_keys`. Without a key of a
        kept video, the way out takes the key out of the rule."""
        video_keys = self._video_keys(folder, info)
        if not video_keys:
            return _WayOut(
                'the file holds no entry of a kept video: take the key out '
                'of kept_entries'
            )
        path = Layout.of(folder).info
        held = [
            key
            for key in self._rules[path].kept_entries
                if key in info.entries
                or key in info.crc32
        ]  # fmt: skip
        keys = [*dict.fromkeys([*held, *video_keys])]
        covering = self._covering_keys(folder, keys)
        if covering:
            names = ', '.join(map(toml_value, covering))
            return _WayOut(
                f'in the rule of {toml_value(path)}, leave out {names}, '
                'which also covers a video that the plan places, and give '
                'each kept video of such a key a rule that places it at its '
                'own path or under another name'
            )
        unheld = [
            shown_key(key, toml_value)
            for key in self._unheld_keys(folder, info, keys)
        ]
        names = first_of(unheld, KEY_COUNT)
        cannot = (
            f'; the rule cannot keep {names}, which also covers a video that '
            'the plan places'
        )
        return _WayOut(
            f'give {toml_value(path)} the rule below, above each rule that '
            f'fits it{cannot if unheld else ""}',
            (
                '[[rule]]',
                match_line(path),
                f'action = {toml_value(self._rules[path].action)}',
                entries_line(keys),
            ),
        )

    def _video_keys(self, folder: str, info: InfoText) -> list[str]:
        """Return the keys of the old INFO.yaml `info` of each kept video of
        `folder` (`_kept_keys`)."""
        return [
            key
            for item in self.kept_files.get(folder, [])
            for key in self._kept_keys(folder, info, item)
        ]  # fmt: skip

    def _kept_keys(
        self, folder: str, info: InfoText, item: InfoItem
    ) -> list[str]:
        """Return the keys of the old INFO.yaml `info` of `folder` that
        `kept_entries` must hold for the kept video of `item`: its
        `entry_keys`, then its `_other_keys` without `_covering_keys`."""
        others = self._other_keys(folder, info, item)
        covering = self._covering_keys(folder, others) if others else []
        return [
            *entry_keys(self._held_values(folder, info, item), item),
            *(key for key in others if key not in covering),
        ]

    def _other_keys(
        self, folder: str, info: InfoText, item: InfoItem
    ) -> list[str]:
        """Return the keys of the old INFO.yaml `info` of `folder` that name
        the kept video of `item` (`naming_keys`) beside its `entry_keys`, and
        that no placed video takes (`_taken_entries`)."""
        values = self._held_values(folder, info, item)
        needed = entry_keys(values, item)
        others = [
            key for key in naming_keys(values, item) if key not in needed
        ]
        if not others:
            return []
        taken = self._taken_entries.get(folder, set())
        return [key for key in others if key not in taken]

    @cached_property
    def _taken_entries(self) -> dict[str, set[str | None]]:
        """The keys of the old entries that the videos of the new files take
        (`_taken_key`), by the library folder of each old INFO.yaml. A video
        whose kept entry follows it takes no old entry (`carried`). The rules
        give the kept keys here, because the stop of `_kept_entries` reads
        this member."""
        taken: dict[str, set[str | None]] = {}
        for path, new in zip(self._videos, self.new_folders, strict=True):
            folder = self._tree.place(path).folder
            info = self.old_infos.get(folder)
            if info is None or not new:
                continue
            rule = self._rules.get(Layout.of(folder).info)
            name = path.rpartition('/')[2]
            if (
                rule
                and name in (rule.kept_entries or ())
                and path in self._renamed
                and self._owns(path)
            ):
                continue
            key = self._taken_key(path, info.entries)
            taken.setdefault(folder, set()).add(key)
        return taken

    def _unheld_keys(
        self, folder: str, info: InfoText, keys: Collection[str]
    ) -> list[str]:
        """Return the `_other_keys` of each kept video of `folder` outside
        the kept keys `keys`. Each of them covers a video that the plan
        places."""
        unheld = [
            key
            for item in self.kept_files.get(folder, [])
            for key in self._other_keys(folder, info, item)
                if key not in keys
        ]  # fmt: skip
        return [*dict.fromkeys(unheld)]

    def _held_values(
        self, folder: str, info: InfoText, item: InfoItem
    ) -> dict[str, str]:
        """Return the section of the old INFO.yaml `info` of `folder` that
        holds the values of the kept video of `item`: its entries, else its
        CRC32 values when no entry is one of the video. A rule with
        `kept_entries` keeps each CRC32 value, so only the entries count
        then."""
        if folder in self._kept_infos or entry_keys(info.entries, item):
            return info.entries
        return info.crc32

    def _covering_keys(self, folder: str, keys: list[str]) -> list[str]:
        """Return each key of `keys` that, as a kept key, covers a video
        that the plan places in `folder`. A renamed or moved video that owns
        a key of `keys` takes its entry along, so no key covers it."""
        items = [
            self._new_item(path)
            for path, new in zip(self._videos, self.new_folders, strict=True)
                if new == folder
                and not (
                    path in self._renamed
                    and path.rpartition('/')[2] in keys
                    and self._owns(path)
                )
        ]  # fmt: skip
        return [
            key
            for key in keys
                if any(key_covers(key, item) for item in items)
        ]  # fmt: skip

    def _new_item(self, path: str) -> InfoItem:
        """Return the INFO.yaml item of the video `path` at its new path,
        without attributes."""
        placement = self._placements[path]
        episodic = placement.kind == 'episode'
        target = self._targets[path]
        place = self._tree.place(target)
        return InfoItem(
            place.name,
            (placement.season, placement.episode) if episodic else None,
            {},
            '',
            False,
            place.sub,
            placement.episode_count if episodic else 1,
            copy=path in self._sharers,
            moved=(
                target != path
                and self._tree.place(path).folder == place.folder
            ),
        )

    def _owns(self, path: str) -> bool:
        """Return whether a listed file owns the bare key of its file name
        in the INFO.yaml of its library folder (`key_owner`)."""
        folder, name = (
            self._tree.place(path).folder,
            path.rpartition('/')[2],
        )
        return key_owner(self._placements, folder, name) == path

    @property
    def _retargeted(self) -> dict[str, str]:
        """The new path of each renamed or moved video and of each kept
        file that the plan renames, by old path."""
        return self._renamed | self._reflowed

    @cached_property
    def _outside_without_crc32(self) -> list[str]:
        """The new path of each video from outside the library folders whose
        names give no CRC32 value. A value of the names replaces a kept
        value in the new INFO.yaml."""
        return [
            self._targets[path]
            for path in self._videos
                if not self._tree.place(path).folder
                and not self._placements[path].crc32
        ]  # fmt: skip

    @cached_property
    def _covering_codes(self) -> list[tuple[str, str, str]]:
        """Each of `_new_codes` that no kept video alone answers
        (`_answered_codes`): the value has no sure owner."""
        return [
            (folder, name, key)
            for folder, name, key in self._new_codes
                if (folder, key) not in self._answered_codes
        ]  # fmt: skip

    @cached_property
    def _staying_crc32(self) -> dict[str, dict[str, str]]:
        """Each value of `_old_crc32` under its key in the new INFO.yaml: the
        new file name that `_answered_codes` gives for a code, else the old
        key."""
        return {
            folder: {
                self._answered_codes.get((folder, key), key): value
                for key, value in values.items()
            }
            for folder, values in self._old_crc32.items()
        }

    @cached_property
    def _new_codes(self) -> list[tuple[str, str, str]]:
        """The library folder, the new file name, and the key of each
        `_later_code` of a placed video that is new to these episodes in that
        folder: it comes into the folder, or its old name alone gives other
        episodes."""
        new = []
        for path in self._videos:
            code = self._later_code(path)
            if code is None:
                continue
            folder, key = code
            named, _ = self._readings(path)
            if (
                self._tree.place(path).folder != folder
                or code_key([key], named) is None
            ):
                name = self._targets[path].rpartition('/')[2]
                new.append((folder, name, key))
        return new

    @cached_property
    def _answered_codes(self) -> dict[tuple[str, str], str]:
        """The new file name of the kept video that alone answers a key of
        `_new_codes` (`_code_videos`), by its library folder and that key. A
        video whose new name already has a value answers no key, and neither
        does one that does not own the key of its new name among the new
        paths (`key_owner`)."""
        answered = {}
        for folder, _, key in self._new_codes:
            values = self._kept_infos[folder].crc32
            videos = self._code_videos(folder, key, values)
            kept = self._kept_videos.get(folder, [])
            if len(videos) != 1 or videos[0] not in kept:
                continue
            target = self._targets[videos[0]]
            name = target.rpartition('/')[2]
            owner = key_owner(self._targets.values(), folder, name)
            if name not in values and owner == target:
                answered[folder, key] = name
        return answered

    def _later_code(self, path: str) -> tuple[str, str] | None:
        """Return the new library folder of a placed video and the episode
        code in that folder whose kept CRC32 value a later plan can give it,
        or None. Only an episode has such a code. A video with a CRC32 value
        under its new file name takes no other."""
        placement = self._placements[path]
        if placement.kind != 'episode':
            return None
        target = self._targets[path]
        folder, name = (
            self._tree.place(target).folder,
            target.rpartition('/')[2],
        )
        values = self._old_crc32.get(folder, {})
        key = code_key(values, episode_codes(placement))
        if (
            key is None
            or name in values
            or name in self._moved_crc32.get(folder, {})
            or self.video_crc32[path].value
        ):
            return None
        return folder, key

    @cached_property
    def _orphans(self) -> list[str]:
        """The folders of `_entry_folders` outside `_alone_folders`, in the
        order of `_kept_entries`."""
        return [
            folder
            for folder in self._entry_folders
                if folder not in self._alone_folders
        ]  # fmt: skip

    @cached_property
    def _dropped(self) -> list[str]:
        """The kept videos of the folders of `_file_folders` that lose
        their old entry (`_dropped_in`)."""
        return self._dropped_in(self._file_folders)

    @cached_property
    def _dropped_ways(self) -> list['_WayOut']:
        """The way out of the stop on `_dropped` for each folder of
        `_dropped_folders`."""
        return [
            self._way_out(folder, self.old_infos[folder])
            for folder in sorted(self._dropped_folders)
        ]

    @cached_property
    def _left_out_keys(self) -> list[str]:
        """The keys that `kept_entries` leaves out of the keys of each kept
        video of which it keeps an entry (`_kept_keys`), for the folders of
        `_dropped_folders`."""
        left_out = []
        for folder in sorted(self._dropped_folders):
            info = self.old_infos[folder]
            kept = self._kept_entries.get(folder, {})
            left_out += [
                key
                for item in self.kept_files[folder]
                    if entry_keys(kept, item)
                for key in self._kept_keys(folder, info, item)
                    if key not in kept
            ]  # fmt: skip
        return [*dict.fromkeys(left_out)]

    @cached_property
    def _dropped_folders(self) -> frozenset[str]:
        """The library folder of each video of `_dropped`."""
        return frozenset(
            self._tree.place(path).folder for path in self._dropped
        )

    @cached_property
    def _lost_folders(self) -> list[str]:
        """The folder of each old INFO.yaml whose TMDb id reaches none of
        `_file_folders` (`_lost_in`)."""
        return self._lost_in(self._id_folders)

    @cached_property
    def _lost_held(self) -> list[str]:
        """The folder of each old INFO.yaml whose line `held_titles`
        reaches none of `_file_folders` (`_lost_in`)."""
        return self._lost_in(self._held_folders)

    def _lost_in(self, reached: Mapping[str, set[str]]) -> list[str]:
        """Return the folder of each old INFO.yaml of `reached` whose title
        fact reaches none of `_file_folders`, in sorted order."""
        return [
            folder
            for folder, folders in sorted(reached.items())
                if not folders & self._file_folders
        ]  # fmt: skip

    @cached_property
    def _dropped_without_file(self) -> list[str]:
        """The kept videos of the folders outside `_file_folders` that lose
        their old entry (`_dropped_in`)."""
        return self._dropped_in(self._kept_videos.keys() - self._file_folders)

    @cached_property
    def _alone_folders(self) -> frozenset[str]:
        """The folders of `_entry_folders` that keep a video and lose a kept
        entry, or that a renamed or moved video leaves without its entry
        (`_left_without_entry`)."""
        return frozenset(
            folder
            for folder in self._entry_folders
                if folder in self._kept_videos
                and (
                    len(self.carried_entries[folder])
                    < len(self._kept_entries[folder])
                    or folder in self._left_without_entry
                )
        )  # fmt: skip

    @cached_property
    def _old_crc32(self) -> dict[str, dict[str, str]]:
        """The CRC32 values that stay in the folder of each old INFO.yaml,
        by that folder. The value of a file name goes when an unkept listed
        file of the folder, or a kept file that the plan renames, owns the
        name, or when only such files of the folder have it. The value that
        a placed video takes goes too (`_crc32_key`)."""
        kept: dict[str, dict[str, str]] = {}
        for folder, info in self._kept_infos.items():
            staying = {
                path.rpartition('/')[2]
                for path in self._kept_paths
                    if path.startswith(f'{folder}/')
            }  # fmt: skip
            dropped = {
                path.rpartition('/')[2]
                for path in self._placements
                    if path.startswith(f'{folder}/')
                    and (
                        path in self._reflowed
                        or path not in self._kept_paths
                    )
                    and (
                        path.rpartition('/')[2] not in staying
                        or self._owns(path)
                    )
            }  # fmt: skip
            taken = {
                self._crc32_key(path, info)
                for path in self._videos
                    if path.startswith(f'{folder}/')
            }  # fmt: skip
            kept[folder] = {
                name: value
                for name, value in info.crc32.items()
                    if name not in dropped | taken
            }  # fmt: skip
        return kept

    def _crc32_key(self, path: str, info: InfoText) -> str | None:
        """Return the key under `crc32` of the old INFO.yaml `info` that
        holds the value of one file, or None: its old file name when the file
        owns that key, else the code key that it takes alone
        (`_takes_alone`). The value of a code key that the folder keeps
        stays with its entry."""
        if self._has_own_key(path, info.crc32):
            return path.rpartition('/')[2]
        key = self._code_key(path, info.crc32)
        kept = self._kept_entries.get(self._tree.place(path).folder, {})
        if key is None or key in kept:
            return None
        return key if self._takes_alone(path, key, info.crc32) else None

    def _takes_alone(self, path: str, key: str, keys: Collection[str]) -> bool:
        """Return whether one video takes the values of the code key `key`
        of `keys`: the plan places it as an episode, its old name and its
        rule give the same number (`_readings`), and no other video answers
        the key (`_code_videos`)."""
        named, ruled = self._readings(path)
        if self._placements[path].kind != 'episode' or named != ruled:
            return False
        folder = self._tree.place(path).folder
        return self._code_videos(folder, key, keys) == [path]

    def _code_key(self, path: str, keys: Collection[str]) -> str | None:
        """Return the key of `keys` that is an episode code of exactly the
        episodes of one video, by its old name or else by its rule
        (`_readings`), or None."""
        named, ruled = self._readings(path)
        return code_key(keys, named) or code_key(keys, ruled)

    def _code_videos(
        self, folder: str, key: str, keys: Collection[str]
    ) -> list[str]:
        """Return the listed videos of a library folder that answer the code
        key `key` of `keys`: each video of exactly its episodes without a key
        of its own in `keys` (`_has_own_key`). A video that the plan keeps or
        removes counts."""
        episodes = frozenset(key_codes(key))
        return [
            path
            for path in self._episode_videos.get((folder, episodes), [])
                if not self._has_own_key(path, keys)
        ]  # fmt: skip

    @cached_property
    def _episode_videos(self) -> dict[tuple[str, frozenset[Code]], list[str]]:
        """The listed videos with an episode, by their library folder and
        their episodes. A video counts under each of its `_readings`."""
        videos: dict[tuple[str, frozenset[Code]], list[str]] = {}
        for path, placement in self._placements.items():
            if placement.extension not in VIDEOS:
                continue
            folder = self._tree.place(path).folder
            readings = {*map(frozenset, self._readings(path))}
            for episodes in readings - {frozenset()}:
                videos.setdefault((folder, episodes), []).append(path)
        return videos

    @cached_property
    def _moved_crc32(self) -> dict[str, dict[str, tuple[str, str]]]:
        """The old CRC32 value (`_crc32_key`) and its test date that follow
        each renamed or moved video and each renamed kept file to its new
        file name, by its new library folder.

        Raises
        ------
        ValueError
            The date of the old file is not a date of the calendar.
        """
        moved: dict[str, dict[str, tuple[str, str]]] = {}
        for path, target in self._retargeted.items():
            info = self._kept_infos.get(self._tree.place(path).folder)
            key = self._crc32_key(path, info) if info else None
            if key is not None:
                folder = self._tree.place(target).folder
                name = target.rpartition('/')[2]
                value = (info.crc32[key], self._old_date(path, info))
                moved.setdefault(folder, {})[name] = value
        return moved

    @cached_property
    def _kept_infos(self) -> dict[str, InfoText]:
        """The text of each old INFO.yaml whose rule keeps entries, by the
        folder of that file."""
        return {
            path.rpartition('/')[0]: self._old_info(path)
            for path, rule in sorted(self._rules.items())
                if rule and rule.kept_entries
        }  # fmt: skip

    def _old_date(self, path: str, info: InfoText) -> str:
        """Return the date of the CRC32 test in the old INFO.yaml of the
        library folder of one path, or ''.

        Raises
        ------
        ValueError
            The date is not a date of the calendar.
            The date is after the date of this run (`_run_date`).
        """
        if info.verified_on:
            info_path = Layout.of(self._tree.place(path).folder).info
            try:
                tested = date.fromisoformat(info.verified_on)
            except ValueError:
                raise ValueError(
                    f'crc32_verified {escaped(info.verified_on)} of '
                    f'{escaped(info_path)}: no date of the calendar; correct '
                    f'the line in {OLD_FILES}'
                ) from None
            if tested > self._run_date:
                raise ValueError(
                    f'crc32_verified {escaped(info.verified_on)} of '
                    f'{escaped(info_path)}: after the date of this run; '
                    f'correct the line in {OLD_FILES}'
                )
        return info.verified_on

    @cached_property
    def _read_folders(self) -> frozenset[str]:
        """The library folders that do not leave the library whole: each
        folder that gets a new INFO.yaml, that keeps a video, or that a video
        or a renamed kept file leaves for another library folder."""
        return self.info_folders | {*self._left_folders, *self._kept_videos}

    def _old_info(self, path: str) -> InfoText:
        """Return the text of the copy of the old INFO.yaml at `path`.
        Raises as `old_info`, `InfoText.refuse_wide_numbers` and
        `InfoText.refuse_twin_keys` do."""
        info = old_info(self._read_text, path, self._sizes[path])
        info.refuse_wide_numbers()
        info.refuse_twin_keys()
        return info

    @cached_property
    def _id_folders(self) -> dict[str, set[str]]:
        """The library folders that take the TMDb id of each old INFO.yaml
        with an id, by the folder of that file (`_reached_folders`). No
        collection folder takes an id.

        Raises
        ------
        ValueError
            The old INFO.yaml of a collection folder holds a TMDb id.
            The TMDb id of an old file reaches two new files.
        """
        facts = {
            folder: f'TMDb id {info.tmdb}'
            for folder, info in self.old_infos.items()
                if info.tmdb
        }  # fmt: skip
        for folder in sorted(facts):
            if folder in self._collection_folders:
                raise ValueError(
                    f'{facts[folder]} of '
                    f'{escaped(Layout.of(folder).info)}: a collection folder '
                    f'holds no id; take the tmdb line out of {OLD_FILES}'
                )
        return self._reached_folders(facts, 'tmdb', self._collection_folders)

    @cached_property
    def _held_folders(self) -> dict[str, set[str]]:
        """The library folders that take the line `held_titles` of each old
        INFO.yaml with the line, by the folder of that file
        (`_reached_folders`). No film folder takes the line of a show.

        Raises
        ------
        ValueError
            The old INFO.yaml of a film folder holds the line.
            The line of an old file reaches two new files.
        """
        facts = {
            folder: 'held_titles'
            for folder, info in self.old_infos.items()
                if info.held_titles
        }  # fmt: skip
        for folder in sorted(facts):
            if folder in self._film_folders:
                raise ValueError(
                    f'held_titles of {escaped(Layout.of(folder).info)}: a '
                    'film folder holds no held titles; take the held_titles '
                    f'line out of {OLD_FILES}'
                )
        return self._reached_folders(facts, 'held_titles', self._film_folders)

    @cached_property
    def _film_folders(self) -> frozenset[str]:
        """Each folder below `movies/` with an old INFO.yaml that `plan`
        reads or with a new INFO.yaml."""
        return frozenset(
            folder
            for folder in self.old_infos.keys() | self.info_folders
                if folder.startswith('movies/')
        )  # fmt: skip

    def _reached_folders(
        self, facts: Mapping[str, str], key: str, barred: Container[str]
    ) -> dict[str, set[str]]:
        """Return the library folders that take a title fact of the old
        INFO.yaml of each folder of `facts`, by that folder: that folder,
        and the new folder of each renamed or moved video that owns its old
        file name when its old folder gets no new INFO.yaml and keeps no
        video. No folder of `barred` takes the fact of another folder.
        `facts` holds the words of each fact, and `key` names its line.

        Raises
        ------
        ValueError
            The fact of an old file reaches two new files.
        """
        folders = {folder: {folder} for folder in facts}
        for path, (old, new) in self._retargeted_folders.items():
            if (
                old in folders
                and old not in self.info_folders
                and old not in self._kept_videos
                and new not in barred
                and self._owns(path)
            ):
                folders[old].add(new)
        for old, reached in sorted(folders.items()):
            files = [
                Layout.of(folder).info
                for folder in sorted(reached & self.info_folders)
            ]
            if len(files) > 1:
                names = escaped(', '.join(files))
                raise ValueError(
                    f'{facts[old]} of {escaped(Layout.of(old).info)} '
                    f'reaches {len(files)} new files: {names}; take the '
                    f'{key} line out of {OLD_FILES}, and give each rule its '
                    f'{key}'
                )
        return folders

    @cached_property
    def _video_folders(self) -> frozenset[str]:
        """The new library folder of each video that stays in the
        library."""
        return frozenset(self.new_folders) - {''}

    def _crc32_of(self, path: str) -> tuple[str, bool, str]:
        """Return the CRC32 value of one video, whether it passed the test
        of this run, and the date of the test of an old value.

        A value of the names that the CRC32 table tests comes first, then
        the old value with its date, then a value of the names. A passed
        test of a name without a value gives the old value the date of
        this run.
        """
        if self._carries_crc32(path):
            crc32, verified_on = self._carried_crc32[path]
            return crc32, False, verified_on
        value = self._placements[path].crc32
        result = self._crc32.results.get(path)
        old = self._carried_crc32.get(path)
        if old and not value and result == 'ok':
            return old[0], True, ''
        return value, result == 'ok', ''

    def _carries_crc32(self, path: str) -> bool:
        """Return whether one video takes the old CRC32 pair of its old
        entry (`_crc32_of`): without a test of this run, or with a failed
        test of a name without a value."""
        value = self._placements[path].crc32
        result = self._crc32.results.get(path)
        if not result:
            return path in self._carried_crc32
        return path in self._carried_crc32 and not value and result != 'ok'

    def _fails_crc32(self, path: str) -> bool:
        """Return whether the CRC32 test of this run of one video fails the
        value of its names or of its old entry, or reads another value
        than its old value."""
        value = self._placements[path].crc32
        result = self._crc32.results.get(path)
        old = self._carried_crc32.get(path)
        if not result or not (value or old):
            return False
        if result == 'mismatch':
            return True
        return bool(value) and old is not None and old[0] != value

    @cached_property
    def _old_video_infos(self) -> dict[str, InfoText]:
        """The old INFO.yaml of the library folder of each video, by the
        old path of the video. A video whose kept entry follows it takes
        none: that entry carries as it stands.

        Raises
        ------
        ValueError
            An old key names more than one file (`_shared_keys`).
        """
        if self._shared_keys:
            key_path, videos = min(self._shared_keys.items())
            folder, _, key = key_path.rpartition('/')
            names = ', '.join(escaped(video) for video in sorted(videos))
            info_path = escaped(Layout.of(folder).info)
            raise ValueError(
                f'old key {escaped(key)} of {info_path} names more than one '
                f'file: {names}'
            )
        infos = {}
        for path in self._videos:
            folder = self._tree.place(path).folder
            if folder in self.old_infos and path not in self.carried:
                infos[path] = self.old_infos[folder]
        return infos

    def _old_key(self, path: str, info: InfoText) -> str | None:
        """Return the key of the old entry of one video in its old
        INFO.yaml (`_taken_key`), or None. A key that the folder keeps gives
        None: the kept entry holds the values."""
        key = self._taken_key(path, info.attributes)
        kept = self._kept_entries.get(self._tree.place(path).folder, {})
        return None if key in kept else key

    def _taken_key(self, path: str, keys: Collection[str]) -> str | None:
        """Return the key of `keys` whose values one video takes, or None:
        its `_held_key`, when the values follow the video. A refused key
        opens no other key.

        A key of its file name always follows. A code key must be of that
        video alone (`_takes_alone`). A wide key goes to a copy only as a
        sole video (`_sole_videos`), and to no video of `_dropping_sharers`
        or in doubt (`_doubts`)."""
        key = self._held_key(path, keys)
        if key is None or self._has_own_key(path, keys):
            return key
        if key_codes(key):
            return key if self._takes_alone(path, key, keys) else None
        copied = path in self._sharers and path not in self._sole_videos
        shared = copied or path in self._dropping_sharers
        return None if shared or self._doubts(path, keys) else key

    @cached_property
    def _dropping_sharers(self) -> frozenset[str]:
        """The old paths of the videos whose plan gives fewer episodes than
        their old name, and that share a range key for 1 episode with another
        video (`_wide_key_videos`). The dropped episode can be that of the
        other video, so the plan sees no copy."""
        sharers = {
            path
            for (_, _, code), paths in self._wide_key_videos.items()
                if code
                and len(paths) > 1
            for path in paths
        }  # fmt: skip
        return frozenset(
            path
            for path in sharers
                if len(self._placements[path].ruled_codes)
                < len(self._placements[path].old_codes)
        )  # fmt: skip

    def _doubts(self, path: str, keys: Collection[str]) -> bool:
        """Return whether `keys` leave open which number of one video they
        use: its name and its rule give 2 numbers (`_readings`), and a code
        key or a range key answers one of them. The key of a folder names no
        number."""
        named, ruled = self._readings(path)
        return named != ruled and (
            self._code_key(path, keys) is not None
            or any(code for _, code in self._wide_keys(path, keys))
        )

    def _held_key(self, path: str, keys: Collection[str]) -> str | None:
        """Return the key of `keys` that held one listed video, or None. The
        old name alone gives it, the most specific key first: its file name
        when the file owns that key (`_has_own_key`), the code key of its
        episodes, a range key of one of them, the key of its folder."""
        if self._has_own_key(path, keys):
            return path.rpartition('/')[2]
        item = self._old_item(path)
        return code_key(keys, item.codes) or wide_key(keys, item)

    def _has_own_key(self, path: str, keys: Collection[str]) -> bool:
        """Return whether `keys` of the old INFO.yaml of a listed file hold
        its file name and the file owns that key (`_owns`)."""
        return path.rpartition('/')[2] in keys and self._owns(path)

    @cached_property
    def _renamed(self) -> dict[str, str]:
        """The new path of each listed video that the plan renames in its
        library folder or moves to another library folder, by old path."""
        renamed = {}
        for path in self._videos:
            target = self._targets[path]
            old, new = (
                self._tree.place(path).folder,
                self._tree.place(target).folder,
            )
            named = target.rpartition('/')[2] != path.rpartition('/')[2]
            if old and new and (new != old or named):
                renamed[path] = target
        return renamed

    @cached_property
    def _entry_folders(self) -> list[str]:
        """The folders of `_kept_entries` without a new video whose new
        file takes kept entries or kept CRC32 values, or that keep a
        video. The CRC32 values count only without a kept entry."""
        folders = []
        for folder in self._kept_entries:
            facts = self.carried_entries[folder] or self.kept_crc32.get(folder)
            if folder not in self._video_folders and (
                facts or folder in self._kept_videos
            ):
                folders.append(folder)
        return folders

    def _dropped_in(self, folders: Iterable[str]) -> list[str]:
        """Return the kept videos of `folders` that lose their old entry
        (`_dropped_videos`), in sorted order."""
        return sorted(
            video
            for folder in sorted(folders)
            for video in self._dropped_videos(folder)
        )  # fmt: skip

    @cached_property
    def _file_folders(self) -> frozenset[str]:
        """The library folders that get a new INFO.yaml: the new folder of
        each video, and each folder of `_alone_folders`."""
        return self._video_folders | self._alone_folders

    @cached_property
    def _left_without_entry(self) -> frozenset[str]:
        """The old library folders of the renamed or moved videos whose
        file name is a kept key of that folder that they do not own. A
        folder counts only when the key has an owner or a kept file below
        the folder has that file name."""
        left = set()
        for path in self._renamed:
            folder, name = (
                self._tree.place(path).folder,
                path.rpartition('/')[2],
            )
            kept = self._kept_entries.get(folder, {})
            if name not in kept or path in self.carried:
                continue
            if key_owner(self._placements, folder, name) or any(
                other.startswith(f'{folder}/') and other.endswith(f'/{name}')
                for other in self._kept_paths
            ):
                left.add(folder)
        return frozenset(left)

    @cached_property
    def _run_date(self) -> date:
        """The date of this run: the value of `verified_on`.

        Raises
        ------
        ValueError
            `verified_on` is no date in the ISO form.
        """
        return date.fromisoformat(self._verified_on)

    @cached_property
    def _left_folders(self) -> list[str]:
        """The old library folder of each renamed or moved video, and of
        each renamed kept file, that leaves that folder for another one."""
        return [
            old
            for old, new in self._retargeted_folders.values()
                if old != new
        ]  # fmt: skip

    @cached_property
    def _collection_folders(self) -> frozenset[str]:
        """The library folder of each collection of the catalog."""
        return frozenset(
            Layout('movies', name).folder for name in self._tree.collections
        )

    @cached_property
    def _retargeted_folders(self) -> dict[str, tuple[str, str]]:
        """The old and the new library folder of each renamed or moved
        video and of each renamed kept file, by old path."""
        return {
            path: (
                self._tree.place(path).folder,
                self._tree.place(target).folder,
            )
            for path, target in self._retargeted.items()
        }

    @cached_property
    def _carried_crc32(self) -> dict[str, tuple[str, str]]:
        """The CRC32 value of the old entry of each video and the date of
        its test in the old file, by the old path of the video
        (`_crc32_key`)."""
        pairs = {}
        for path, info in self._old_video_infos.items():
            key = self._crc32_key(path, info)
            if key is not None:
                pairs[path] = (info.crc32[key], self._old_date(path, info))
        return pairs

    @cached_property
    def _shared_keys(self) -> dict[str, list[str]]:
        """The listed paths of each old key that more than one of them can
        own, by `<folder>/<key>`: a key of the old INFO.yaml of their
        folder (`_old_keys`) that is their file name, when
        `key_owner` gives no owner."""
        shared: dict[str, list[str]] = {}
        for path in self._placements:
            folder = self._tree.place(path).folder
            name = path.rpartition('/')[2]
            if name in self._old_keys.get(folder, ()) and not key_owner(
                self._placements, folder, name
            ):
                shared.setdefault(f'{folder}/{name}', []).append(path)
        return shared

    def _old_item(self, path: str) -> InfoItem:
        """Return the INFO.yaml item of one listed video at its old path,
        without attributes: the episodes are those of its old name
        (`_readings`)."""
        return self._old_items(path)[0]

    def _old_items(self, path: str) -> list[InfoItem]:
        """Return the INFO.yaml items of one listed video at its old path,
        without attributes: 1 by its old name and 1 by its rule
        (`_readings`)."""
        place = self._tree.place(path)
        return [
            InfoItem(
                place.name,
                codes[0] if codes else None,
                {},
                '',
                False,
                place.sub,
                len(codes) or 1,
            )
            for codes in self._readings(path)
        ]

    @cached_property
    def _sole_videos(self) -> frozenset[str]:
        """The old paths of the videos of `_wide_key_videos` that share no
        wide key. The old file does not say which video a shared key
        names."""
        groups = self._wide_key_videos.values()
        shared = {
            path
            for paths in groups
                if len(paths) > 1
            for path in paths
        }  # fmt: skip
        return frozenset().union(*groups) - shared

    @cached_property
    def _wide_key_videos(
        self,
    ) -> dict[tuple[str, str, Code | None], list[str]]:
        """The listed videos without an own key in their old INFO.yaml
        (`_has_own_key`), by their library folder and each pair of
        `_wide_keys`. A video that the plan keeps or removes counts."""
        videos: dict[tuple[str, str, Code | None], list[str]] = {}
        for path, placement in self._placements.items():
            folder = self._tree.place(path).folder
            info = self.old_infos.get(folder)
            if (
                info is None
                or placement.extension not in VIDEOS
                or self._has_own_key(path, info.entries)
            ):
                continue
            for key, code in self._wide_keys(path, info.entries):
                videos.setdefault((folder, key, code), []).append(path)
        return videos

    def _wide_keys(
        self, path: str, keys: Collection[str]
    ) -> list[tuple[str, Code | None]]:
        """Return the range key of `keys` for each episode of `_readings` of
        a listed video, with the code of the episode. Without such a key,
        return the key of the folder of the video with None in place of a
        code, because it names each file of that folder. A key of an episode
        or a range form is no folder key (`names_episodes`). A video with a
        code key (`_code_key`) has no wide key."""
        if self._code_key(path, keys) is not None:
            return []
        place = self._tree.place(path)
        pairs: list[tuple[str, Code | None]] = []
        named, ruled = self._readings(path)
        for code in dict.fromkeys([*named, *ruled]):
            item = InfoItem(place.name, code, {}, '', False)
            key = wide_key(keys, item)
            if key is not None:
                pairs.append((key, code))
        if pairs or place.sub not in keys or names_episodes(place.sub):
            return pairs
        return [(place.sub, None)]

    def _readings(self, path: str) -> tuple[list[Code], list[Code]]:
        """Return the episodes of a listed video by its old name and by its
        rule (`Placement.old_codes`, `Placement.ruled_codes`). A video that
        the plan places as another kind, such as an extra, holds none, and
        neither does a kept or removed video below `extras/`. A kept or
        removed video has no new number, so its name gives both. The name also
        gives both when the plan gives the first episodes of the name: it
        then changes only the count."""
        placement = self._placements[path]
        if placement.kind == 'episode':
            named, ruled = placement.old_codes, placement.ruled_codes
            first = ruled and named[: len(ruled)] == ruled
            return named, named if first else ruled
        in_extras = self._tree.place(path).in_extras
        if in_extras or placement.kind not in RULE_ACTIONS:
            return [], []
        return placement.old_codes, placement.old_codes

    def _dropped_videos(self, folder: str) -> list[str]:
        """Return the kept videos of a library folder that lose their entry
        when the old INFO.yaml goes, with or without a new INFO.yaml.

        A kept video loses its entry when the kept entries leave out one of
        its keys in the old file (`_kept_keys`), also under a kept range
        key.
        """
        path = Layout.of(folder).info
        videos = self._kept_videos.get(folder, [])
        old = self._placements.get(path)
        if not (videos and old and old.kind != 'keep'):
            return []
        info = self.old_infos[folder]
        kept = self._kept_entries.get(folder, {})
        items = dict(zip(videos, self.kept_files[folder]))
        return [
            video
            for video, item in items.items()
                if not kept.keys() >= {*self._kept_keys(folder, info, item)}
        ]  # fmt: skip

    @cached_property
    def _old_keys(self) -> dict[str, frozenset[str]]:
        """The keys under `files` and `crc32` of each old INFO.yaml outside
        its kept entries, by the folder of that file."""
        keys = {}
        for folder, info in self.old_infos.items():
            names = {*info.entries, *info.crc32}
            kept = self._kept_entries.get(folder, {})
            keys[folder] = frozenset(names - kept.keys())
        return keys


def old_info(
    read_text: Callable[[str, int, int], str], path: str, size: int
) -> InfoText:
    """Return the text of the copy of the old INFO.yaml at `path`.

    Parameters
    ----------
    read_text
        The reader of a text copy, by its old path, the most bytes that
        the read takes, and the size that the copy must have.
    path
        The old path of the INFO.yaml.
    size
        The listed size of the INFO.yaml.

    Raises
    ------
    OSError
        The copy cannot be read.
    ValueError
        `read_text` refuses the copy, the copy does not exist, is empty,
        or holds more than `NFO_LIMIT` bytes.
    """
    try:
        text = read_text(path, NFO_LIMIT, size)
    except LimitError:
        raise ValueError(
            f'old INFO.yaml over {NFO_LIMIT} bytes: {escaped(path)}; '
            'shorten the old file and its copy under the limit, then scan '
            'the drive again'
        ) from None
    except FileNotFoundError:
        raise missing_copy(path) from None
    if not text:
        raise ValueError(
            f'empty file {escaped(path)}, or empty text copy of it: copy the '
            'file from the drive again, or remove an empty file from the '
            'drive and scan the drive again'
        )
    return InfoText(text, path, f'; correct the line in {OLD_FILES}')


def _covered_error(
    names: list[str], keys: dict[str, set[str]], word: str
) -> ValueError:
    """Return the stop for new files that kept keys cover: the names, then
    the keys of each library folder after the word of their section, and the
    way out for a CRC32 value."""
    listed = ', '.join(names)
    parts = '; '.join(
        f'folder {folder}: {word} {", ".join(sorted(keys[folder]))}'
        for folder in sorted(keys)
    )
    way = (
        f'; take each of these crc32 lines out of {OLD_FILES}'
        if word == 'crc32'
        else ''
    )
    return ValueError(
        f'kept entries cover new files: {escaped(listed)}; {escaped(parts)}'
        f'{way}'
    )


class _WayOut(NamedTuple):
    """The way out of a stop on `kept_entries`: the clause that ends the
    stop, and the catalog lines that the clause names."""

    text: str
    lines: tuple[str, ...] = ()


def _entries_stop(text: str, ways: list[_WayOut]) -> ValueError:
    """Return the stop `text` with its ways out. Each catalog line is a
    note of the error, so that `plan` prints it on a line of its own."""
    stop = ValueError('; '.join([text, *(way.text for way in ways)]))
    for way in ways:
        for line in way.lines:
            stop.add_note(line)
    return stop


class _VideoCrc32(NamedTuple):
    """The CRC32 facts of the new entry of one video: the 3 values of
    `_crc32_of`, then `_carries_crc32` and `_fails_crc32`."""

    value: str
    verified: bool
    verified_on: str
    carried: bool
    failed: bool

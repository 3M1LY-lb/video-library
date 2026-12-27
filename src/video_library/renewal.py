"""The new `INFO.yaml` files of a plan."""

from collections.abc import Callable
from functools import cached_property

from .carryover import Carryover
from .catalog import Rule
from .controls import quoted_if_needed, quoted_list
from .health import DamageRecord
from .info import (
    ATTRIBUTES,
    EPISODES,
    InfoFile,
    InfoItem,
    InfoTitle,
    InfoVideo,
    range_key,
)
from .paths import VIDEOS, Layout
from .placement import Placement, Show
from .streams import StreamTable
from .tree import LibraryTree
from .wholefile import SHOWN_PATH


class InfoRenewal:
    """The new `INFO.yaml` files of one plan, from the videos that it
    places and the kept values of the old files (`Carryover`)."""

    def __init__(
        self,
        *,
        carryover: Carryover,
        placements: dict[str, Placement],
        tree: LibraryTree,
        rules: dict[str, Rule | None],
        targets: dict[str, str],
        videos: list[str],
        shows: dict[str, Show],
        copy_cases: dict[str, str],
        streams: StreamTable,
        damage: DamageRecord,
        verified_on: str,
        overruled: Callable[[str], bool],
    ) -> None:
        self._carryover = carryover
        self._placements = placements
        self._tree = tree
        self._rules = rules
        self._targets = targets
        self._videos = videos
        self._shows = shows
        self._copy_cases = copy_cases
        self._streams = streams
        self._damage = damage
        self._verified_on = verified_on
        self._overruled = overruled

    @cached_property
    def info_files(self) -> dict[str, str]:
        """The text of each new INFO.yaml, by its path (`_info_texts`).

        Raises
        ------
        ValueError
            A new extra or film and a kept video share one entry
            (`_kept_namesakes`). Each stop of the texts comes first.
        """
        # The read of the texts raises each of their stops first.
        if self._info_texts and self._kept_namesakes:
            info, path, kept = self._kept_namesakes[0]
            kind = self._placements[path].kind
            key = 'name' if kind == 'extra' else 'label'
            raise ValueError(
                f'files of one name in {quoted_if_needed(info)}: '
                f'{quoted_if_needed(path)}, {quoted_if_needed(kept)}; '
                'the plan keeps the second file; '
                f'give the first a rule with the key {key}'
            )
        return self._info_texts

    @cached_property
    def cleared_suspects(self) -> list[tuple[str, str]]:
        """The videos with a carried suspect value that pass the CRC32
        (`Carryover.suspects`): the old and the new path of each."""
        return [
            (path, self._targets[path])
            for path in sorted(self._carryover.suspects)
        ]

    @cached_property
    def crc32_dates(self) -> list[tuple[str, str, dict[str, int]]]:
        """The path, the test date, and the count of the CRC32 values of
        each other test date of each new INFO.yaml that merges values of
        more than one date (`InfoFile.crc32_dates`)."""
        found = []
        for path, info in self._new_infos.items():
            if info.crc32_dates:
                verified_on, others = info.crc32_dates
                found.append((path, verified_on, others))
        return found

    @cached_property
    def valueless_count(self) -> int:
        """The count of the new videos whose entry in a new INFO.yaml holds
        no value (`InfoFile.valueless_count`)."""
        return sum(info.valueless_count for info in self._new_infos.values())

    @cached_property
    def _info_texts(self) -> dict[str, str]:
        """The text of each file of `_new_infos`, by its path."""
        return {path: info.text for path, info in self._new_infos.items()}

    @cached_property
    def _new_infos(self) -> dict[str, InfoFile]:
        """The new INFO.yaml of each library folder, by its path.

        Before the title facts, the stops come in this order: a kept entry of a
        file that leaves the library, 2 new videos of one file name in one
        INFO.yaml, an entry under the new name of a carried entry, an old CRC32
        value under the new name of a renamed or moved file when a folder with
        kept entries carries none of them, kept entries or CRC32 values without
        a new file, a kept video that loses its old entry, the TMDb id of a
        collection folder, a TMDb id that reaches 2 new files, a TMDb id that
        reaches no new file, the line `held_titles` of a film folder, a line
        `held_titles` that reaches 2 new files, a line `held_titles` that
        reaches no new file, and a kept video that loses its old entry without
        a new INFO.yaml; a stop of an old INFO.yaml (a kept key
        without an entry, a size over the limit, or a CRC32 date of a carried
        or moved value that is no date or after the date of this run) comes
        where the plan first reads that value. The title facts stop in 1 pass:
        folder by folder in sorted order; in 1 folder, the films stop in
        old-path order before the TMDb ids, the old ids before the rule ids,
        and the ids before 2 values of `held_titles`. After the pass, an old
        CRC32 value under the new name of a renamed or moved file stops, then a
        `crc32_verified` of kept values that is no date or after the date of
        this run, and then the text of a new INFO.yaml stops on a kept entry
        that covers a new file.

        Raises
        ------
        ValueError
            The kept entries or CRC32 values of an old INFO.yaml have no
            new file.
            A new INFO.yaml drops the old entry of a kept video.
            A kept video loses its old entry without a new INFO.yaml.
            A kept entry names a file that leaves the library.
            Two new videos take one file name in one INFO.yaml.
            A film takes an old show longer than `VALUE_LIMIT`.
            A film takes an old collection longer than `VALUE_LIMIT`.
            A film takes an old order without a collection.
            Two films give two values to the show, collection, or order.
            Two old files give two TMDb ids to one new file.
            The TMDb id of an old file reaches no new file.
            The TMDb id of an old file reaches two new files.
            The old INFO.yaml of a collection folder holds a TMDb id.
            Two rules give two TMDb ids to one new file.
            A rule gives another TMDb id than the old file.
            The old INFO.yaml of a film folder holds the line `held_titles`.
            The line `held_titles` of an old file reaches no new file.
            The line `held_titles` of an old file reaches two new files.
            Two rules give two values of `held_titles` to one new file.
        """
        if self._carryover.leaving_files:
            names = quoted_list(self._carryover.leaving_files, SHOWN_PATH)
            raise ValueError(
                f'kept entries of files that leave their folder: {names}'
            )
        if self._new_namesakes:
            path, videos = self._new_namesakes[0]
            raise ValueError(
                f'files of one name in {quoted_if_needed(path)}: '
                f'{quoted_list(videos, SHOWN_PATH)}'
            )
        items: dict[str, list[tuple[str, InfoItem]]] = {}
        for path in self._videos:
            target = self._targets[path]
            folder = self._tree.place(target).folder
            if not folder:
                continue
            # A folder keeps its INFO.yaml when all its videos carry entries.
            items.setdefault(folder, [])
            if path not in self._carryover.carried:
                items[folder].append((target, self._info_item(path, target)))
        for folder in self._carryover.kept_folders:
            # A kept video keeps the entries that stay in its folder.
            items[folder] = []
        return {
            Layout.of(folder).info: InfoFile(
                [item for _, item in sorted(items[folder], key=_target_of)],
                show=self._info_shows[folder],
                verified_on=self._verified_on,
                kept_entries=self._kept_entries(folder),
                kept_crc32=self._carryover.kept_crc32.get(folder, {}),
                kept_verified_on=self._carryover.dates.get(folder, {}),
                kept_files=self._carryover.kept_files.get(folder, []),
                library_folder=folder,
                collection=self._info_titles[folder].collection,
                order=self._info_titles[folder].order,
                tmdb=self._info_titles[folder].tmdb,
                held_titles=self._info_titles[folder].held_titles,
            )
            for folder in sorted(items)
        }

    @cached_property
    def _new_namesakes(self) -> list[tuple[str, list[str]]]:
        """The old paths of the new videos that take one file name in one
        new INFO.yaml, with the path of that file."""
        groups: dict[tuple[str, str], list[str]] = {}
        for path in self._videos:
            folder, name = self._new_name(path)
            if folder:
                groups.setdefault((folder, name), []).append(path)
        return [
            (Layout.of(folder).info, paths)
            for (folder, _), paths in sorted(groups.items())
                if len(paths) > 1
        ]  # fmt: skip

    @cached_property
    def _kept_namesakes(self) -> list[tuple[str, str, str]]:
        """The path of the new INFO.yaml, the old path of the new video,
        and the old path of the kept video, for each new extra or film
        whose entry has the file name of a kept video as its key. A video
        at the new path of the kept video is not one."""
        namesakes = []
        for path in self._videos:
            if self._placements[path].kind == 'episode':
                continue
            folder, name = self._new_name(path)
            for kept in self._kept_names.get((folder, name), []):
                if self._targets[kept] == self._targets[path]:
                    continue
                info = Layout.of(folder).info
                if name in self._new_infos[info].keys:
                    namesakes.append((info, path, kept))
        return namesakes

    @cached_property
    def _kept_names(self) -> dict[tuple[str, str], list[str]]:
        """The old paths of the kept videos, by the library folder and the
        file name of the new path of each."""
        names: dict[tuple[str, str], list[str]] = {}
        for path, placement in self._placements.items():
            if placement.kind == 'keep' and placement.extension in VIDEOS:
                folder, name = self._new_name(path)
                if folder:
                    names.setdefault((folder, name), []).append(path)
        return names

    def _new_name(self, path: str) -> tuple[str, str]:
        """Return the library folder, or '', and the file name of the new
        path of one file."""
        target = self._targets[path]
        return self._tree.place(target).folder, target.rpartition('/')[2]

    def _info_item(self, path: str, target: str) -> InfoItem:
        """Return the INFO.yaml item of one video."""
        placement = self._placements[path]
        code = None
        count = 1
        width = 2
        if placement.kind == 'episode':
            code = (placement.season, placement.episode)
            count = placement.episode_count
            show = self._shows[self._rules[path].show]
            width = show.width(target.rpartition('/')[0])
        place = self._tree.place(target)
        crc32 = self._carryover.video_crc32[path]
        attributes = self._attributes[path]
        if value := self._episode_range(path, target):
            attributes = attributes | {EPISODES: value}
        return InfoItem(
            target.rsplit('/', 1)[-1],
            code,
            attributes,
            crc32.value,
            crc32.verified,
            place.sub,
            count,
            copy=path in self._copy_cases,
            unkeyed=path in self._carryover.unkeyed,
            moved=path in self._moved,
            in_film_folder=(
                placement.kind == 'episode' and placement.film_folder != ''
            ),
            width=width,
            crc32_verified=crc32.verified_on,
            crc32_carried=crc32.carried,
            crc32_failed=crc32.failed,
        )

    def _kept_entries(self, folder: str) -> dict[str, str]:
        """Return the kept entries of the new INFO.yaml of `folder`, by key
        (`Carryover.carried_entries`). The entry of a video whose new name
        states fewer episodes than the video holds gets the line
        `episodes`, unless it holds one."""
        entries = self._carryover.carried_entries.get(folder, {})
        for path, target in self._carryover.carried.items():
            if self._tree.place(target).folder != folder:
                continue
            # An entry that stays in its folder keeps its old key.
            stays = self._tree.place(path).folder == folder
            key = (path if stays else target).rpartition('/')[2]
            value = self._episode_range(path, target)
            if value and f'\n    {EPISODES}: ' not in entries[key]:
                entry = f'{entries[key]}\n    {EPISODES}: {value}'
                entries = entries | {key: entry}
        return entries

    def _episode_range(self, path: str, target: str) -> str:
        """Return the value of the line `episodes` of the video `path` with
        the new path `target`, or '' for a name that states each episode."""
        held = self._carryover.episode_counts.get(path)
        if not held:
            return ''
        placement = self._placements[path]
        show = self._shows[self._rules[path].show]
        width = show.width(target.rpartition('/')[0])
        first = (placement.season, placement.episode)
        last = (placement.season, placement.episode + held - 1)
        return range_key(first, last, (width, width))

    @cached_property
    def _info_shows(self) -> dict[str, str]:
        """The show of each new INFO.yaml, by its folder, in sorted folder
        order. A read of a show reads every title fact of its folder."""
        return {
            folder: self._info_titles[folder].show
            for folder in sorted(self._info_titles)
        }

    @cached_property
    def _info_titles(self) -> dict[str, InfoTitle]:
        """The title facts of each new INFO.yaml, by its folder."""
        return {
            folder: InfoTitle(
                folder,
                self._info_videos.get(folder, []),
                self._carryover.old_infos,
                self._carryover.old_ids.get(folder, []),
                old_held=folder in self._carryover.held_titles,
            )
            for folder in self._carryover.info_folders
        }

    @cached_property
    def _attributes(self) -> dict[str, dict[str, str]]:
        """The INFO.yaml attributes of each video."""
        return {path: self._attributes_of(path) for path in self._videos}

    @cached_property
    def _moved(self) -> frozenset[str]:
        """The old paths of the listed videos that the plan moves to another
        path in their library folder."""
        moved = set()
        for path in self._videos:
            target = self._targets[path]
            folder = self._tree.place(path).folder
            in_folder = (
                folder != '' and self._tree.place(target).folder == folder
            )
            if in_folder and target != path:
                moved.add(path)
        return frozenset(moved)

    @cached_property
    def _info_videos(self) -> dict[str, list[InfoVideo]]:
        """The videos with a rule of each new INFO.yaml, by its folder, in
        old-path order."""
        videos: dict[str, list[InfoVideo]] = {}
        for path, folder in zip(
            self._videos, self._carryover.new_folders, strict=True
        ):
            rule = self._rules[path]
            if folder and rule:
                video = InfoVideo(path, rule, self._tree.place(path).folder)
                videos.setdefault(folder, []).append(video)
        return videos

    def _attributes_of(self, path: str) -> dict[str, str]:
        """Return the INFO.yaml attributes of one video.

        A rule key sets an attribute first, then a row of the streams or a
        damage record, then the old entry of the video, then a tag of its
        names.
        """
        facts = self._placements[path].facts
        given = self._carryover.given_by(path)
        stream = self._streams.row(path)
        old = self._carryover.old_entries.get(path, {})
        values = {}
        for name in ATTRIBUTES:
            source = given.get(name)
            if source == 'rule':
                values[name] = str(facts[name])
            elif source == 'damage':
                values[name] = self._damage_of.get(path, '')
            elif name == 'damaged' and path in self._carryover.suspects:
                values[name] = ''
            elif source == 'streams':
                values[name] = getattr(stream, name)
            else:
                values[name] = old.get(name) or str(facts.get(name, ''))
        return values

    @cached_property
    def _damage_of(self) -> dict[str, str]:
        """The damage reason of each damaged file."""
        return {
            path: reason
            for path, reason in self._damage.reasons.items()
                if not self._overruled(path)
        }  # fmt: skip


def _target_of(pair: tuple[str, InfoItem]) -> str:
    """Return the sort key of an INFO.yaml item: its new path alone."""
    return pair[0]

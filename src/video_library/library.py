"""The plan for a whole drive: where each file goes, and what is new."""

import re
from collections import Counter
from datetime import date
from functools import cached_property
from itertools import count
from operator import attrgetter
from pathlib import Path, PurePosixPath
from typing import NamedTuple, Protocol

from .catalog import (
    LABEL_3D_PART,
    LAYOUT_WORDS,
    OVER_UNDER_WORDS,
    Catalog,
    CollectionTable,
    Rule,
    Ruling,
)
from .controls import escaped
from .episode_name import EpisodeName
from .files import LimitError
from .health import Crc32Table, DamageRecord
from .info import (
    VALUE_LIMIT,
    InfoFile,
    InfoItem,
    InfoText,
    InfoTitle,
    InfoVideo,
    covers,
    entry_key,
    key_owner,
    rekeyed,
)
from .kodi import episodes
from .listing import DriveListing, ListedFile
from .nfo import NFO_LIMIT, FilmNfo, NfoText, NfoValues
from .paths import (
    REMOVED,
    SHOW_NFO,
    VIDEOS,
    Layout,
    in_removed,
    is_video,
    read_path,
)
from .placement import (
    LANGUAGE_NAME,
    TOOL_TAGS,
    Film,
    Media,
    Placement,
    Show,
    StagedCopy,
    episode_folder,
    extra_path,
    follows_code,
    other_target,
    subtitle_tags,
)
from .release_name import ReleaseName
from .streams import StreamTable
from .tree import LibraryTree

VIDEO_KINDS = frozenset(('episode', 'extra', 'movie', 'other'))
# The kinds of an image that takes the new stem of its video.
IMAGE_FOLLOWERS = frozenset(('thumb', 'image'))
# The stop of the listed files that no rule plans, with their paths.
_UNPLANNED_STOP = (
    'unplanned files: {}; give each an action rule above each rule that '
    'fits it'
)
# A 3D label in the old order with an over-under word, such as `.ou.3d`,
# with the dot that joins it to a stem. `LABEL_3D_PART` reads the old
# order with a layout word.
_LABEL_3D = re.compile(rf'(?:\.[^.]+)*\.(?:{"|".join(OVER_UNDER_WORDS)})\.3d')
# A label with the dot that joins it to a stem. Group 1 holds its first
# word, of 2 characters or more.
_LABEL_WORDS = re.compile(r'(\.[^.]{2,})(?:\.[^.]+)*')
SUBTITLE_FOLDERS = frozenset(('subs', 'subtitles'))
_SUBTITLE_NUMBERS = range(1, 100)
ACTIONS = {
    'delete': 'delete',
    'remove': 'remove',
    'readme': 'remove',
    'keep': 'keep',
}
ATTRIBUTES = (
    'resolution', 'source', 'video', 'hdr', 'audio', 'languages',
    'edition', 'group', 'damaged',
)  # fmt: skip
STREAM_ATTRIBUTES = frozenset(
    ('resolution', 'video', 'hdr', 'audio', 'languages')
)
TRAILING_SPACE = re.compile(r'[ \t]+$', re.MULTILINE)
AUTO_RULINGS = {
    'subtitles': Ruling(
        id='subtitles',
        case=(
            'These videos have more than one subtitle file with the same '
            'language and no label. Files that the library folder already '
            'holds with the same tags count too. Kodi lists each file, so '
            'each needs its own name.'
        ),
        options=(
            (
                'a: keep all files. Each new file takes the next number of '
                'its group, after the language tag. Number 1 is the name '
                'without a number.'
            ),
            'b: keep the first file only, and move the others to _removed.',
            (
                'c: open each file and set its role, such as forced or sdh, '
                'or its region, in the catalog.'
            ),
        ),
        recommendation='a, because it keeps every file and names none '
        'of them by a guess.',
    ),
    'labels': Ruling(
        id='labels',
        case=(
            'These videos have more than one subtitle file with the same '
            'language and the same label, a region or a role. Files that '
            'the library folder already holds with the same tags count '
            'too. A label takes the place of a number, so each file needs '
            'its own label. Until a rule settles the case, the plan holds '
            'the files back under numbered names.'
        ),
        options=(
            'a: keep one file, and move the others to _removed.',
            (
                'b: open each file and give it its own region or role in '
                'the catalog.'
            ),
        ),
        recommendation='b, because it keeps every file and names none '
        'of them by a guess.',
    ),
    'subtitle-language': Ruling(
        id='subtitle-language',
        case=(
            'These subtitle names state no language, and the catalog '
            'gives none.'
        ),
        options=(
            'a: tag them und (undetermined) for now.',
            'b: open each file and tag its language.',
        ),
        recommendation='b, because Kodi shows und as an unknown language.',
    ),
    'stream-unreadable': Ruling(
        id='stream-unreadable',
        case=(
            'mediainfo read no container from these videos, so they may '
            'hold no readable stream.'
        ),
        options=(
            'a: keep them under the planned names.',
            'b: move them to _removed.',
            'c: delete them.',
        ),
        recommendation='b, because a file without a readable stream '
        'does not play.',
    ),
    'copies': Ruling(
        id='copies',
        case=(
            'This episode has more than one video file. Files that the '
            'show folder already holds count too. Kodi lists each file as '
            'a row of its own with the same episode number.'
        ),
        options=(
            (
                'a: keep one file, and move the others to _removed by a '
                'remove rule.'
            ),
            (
                'b: keep all files. Give the rule of each file a label, '
                'and rule this case in the catalog. The words of a label '
                'stand after the title, and the 3D part of the label ends '
                'the file name.'
            ),
        ),
        recommendation='a, because Kodi has no versions of an episode.',
    ),
}

type _SubtitleKey = tuple[str, str, str, str, str]


class Row(NamedTuple):
    action: str
    old: str
    new: str
    ruling: str


class RulingEntry(NamedTuple):
    ruling: Ruling
    paths: tuple[str, ...]


class Disagreement(NamedTuple):
    old: str
    new: str
    fact: str
    claim: str
    held: str


class _TextReader(Protocol):
    """The read of the text copy of a file at its old path."""

    def __call__(self, path: str, limit: int | None = None) -> str: ...


class Library:
    """The planned library of one drive, built from its listing."""

    def __init__(
        self,
        listing: DriveListing,
        catalog: Catalog,
        streams: StreamTable,
        damage: DamageRecord,
        crc32: Crc32Table,
        read_text: _TextReader,
        verified_on: str,
    ) -> None:
        self._listing = listing
        self._catalog = catalog
        self._streams = streams
        self._damage = damage
        self._crc32 = crc32
        self._read_text = read_text
        self._verified_on = verified_on

    @cached_property
    def rows(self) -> list[Row]:
        """The plan rows: files, then new files, then folders.

        Raises
        ------
        ValueError
            More than one row takes one new path.
        """
        if self._shared_problems:
            raise ValueError('; '.join(self._shared_problems))
        return self._rows

    @cached_property
    def created(self) -> dict[str, str]:
        """The text of each new file, by its library path."""
        return self._info_files | self._readmes | self._nomedia

    @cached_property
    def rulings(self) -> list[RulingEntry]:
        """Each open case with the old paths that it holds back."""
        paths: dict[str, list[str]] = {}
        for path, ruling in sorted(self._rulings_of.items()):
            paths.setdefault(ruling, []).append(path)
        catalog_ids = [key for key in self._catalog.rulings if key in paths]
        other_ids = sorted(set(paths) - set(catalog_ids))
        return [
            RulingEntry(self._ruling(key), tuple(paths[key]))
            for key in [*catalog_ids, *other_ids]
        ]

    @property
    def ruled(self) -> list[Ruling]:
        """The ruled cases of the catalog, each with its outcome."""
        rulings = self._catalog.rulings.values()
        return [ruling for ruling in rulings if ruling.outcome]

    @cached_property
    def disagreements(self) -> list[Disagreement]:
        """Each claim of an old name that the stream data contradicts."""
        found = []
        for path in self._videos:
            stream = self._streams.row(path)
            if not stream or not stream.container:
                continue
            claims = self._placements[path].facts['claims']
            found.extend(
                Disagreement(path, self._targets[path], *difference)
                for difference in stream.disagreements(claims)
            )
        return found

    @cached_property
    def cleared_suspects(self) -> list[tuple[str, str]]:
        """The videos with a carried suspect value that pass the CRC32
        (`_carried_suspects`): the old and the new path of each."""
        return [
            (path, self._targets[path])
            for path in sorted(self._carried_suspects)
        ]

    @cached_property
    def crc32_dates(self) -> list[tuple[str, str, dict[str, int]]]:
        """The path, the test date, and the count of the CRC32 values of
        each other test date of each new INFO.yaml with more than one date
        beside a carried value (`InfoFile.crc32_dates`)."""
        found = []
        for path, info in self._new_infos.items():
            if info.crc32_dates:
                date, others = info.crc32_dates
                found.append((path, date, others))
        return found

    @cached_property
    def overrides(self) -> list[tuple[str, str]]:
        """The suspect files of the damage record that pass the CRC32. The
        list leaves out the kept files."""
        return [
            (path, self._targets[path])
            for path in sorted(self._damage.reasons)
                if self._overruled(path)
                and path not in self._kept_paths
        ]  # fmt: skip

    @property
    def notes(self) -> list[str]:
        """One line for each film folder with an order tag that the plan
        fills and that holds no Kodi `.nfo` file after the plan. Kodi then
        reads the folder name, with the order tag. Then one line for an XML
        fault of a Kodi `.nfo` file of a video, one line for each value of
        the file that differs from the catalog, and one line for the values
        of the file that no collection checks. Then one line for each
        subtitle whose rule language replaces another language of its old
        name. Then one line for each folder where the plan renames kept
        files to the width of the folder."""
        return (
            [
                f'no Kodi .nfo file in {folder}: Kodi reads the folder name, '
                'with the order tag'
                for folder in sorted(self._film_folders - self._nfo_folders)
            ]
            + self._nfo_notes
            + self._language_notes
            + self._reflow_notes
        )

    @cached_property
    def actor_namesakes(self) -> frozenset[str]:
        """The old paths of the actor images that move to `_removed`: each
        image that shares its new path with a keeper of its listed size."""
        return frozenset(
            path
            for path, target in self._actor_targets.items()
                if (keeper := self._actor_keepers[target]) != path
                and self._sizes[path] == self._sizes[keeper]
        )  # fmt: skip

    @cached_property
    def _shared_problems(self) -> list[str]:
        """Each new path that more than one row takes, in new path order,
        with the old path of each of the rows and what gave the row its new
        path."""
        problems = []
        for path, rows in sorted(self._new_path_rows.items()):
            if len(rows) > 1:
                sources = sorted(map(self._source, rows))
                problems.append(
                    f'new path used {len(rows)} times: {path}; '
                    f'{" and ".join(sources)}'
                )
        return problems

    @cached_property
    def _new_path_rows(self) -> dict[str, list[Row]]:
        """The rows of each new path."""
        rows: dict[str, list[Row]] = {}
        for row in self._rows:
            if row.new:
                rows.setdefault(row.new, []).append(row)
        return rows

    def _source(self, row: Row) -> str:
        """Return the old path of a row and what gave the row its new path:
        the video that the file follows, or the rule of the file. A create
        row has no old path."""
        if not row.old:
            return 'the new file that plan creates'
        video = self._nfo_videos.get(row.old) or self._thumb_videos.get(
            row.old
        )
        if video:
            return f'{row.old} by its video {video}'
        kept = ' kept' if row.action == 'keep' else ''
        rule = self._rules[row.old]
        by = f" by rule '{rule.match.pattern}'" if rule else ''
        return f'{row.old}{kept}{by}'

    @cached_property
    def _rows(self) -> list[Row]:
        """The row of each listed file, of each new file and of each
        emptied folder, in plan order."""
        return [*self._file_rows, *self._created_rows, *self._folder_rows]

    @property
    def _file_rows(self) -> list[Row]:
        """The row of each listed file: replaced files first, then old path
        order.

        Each replaced file moves out before another row takes its path.
        """
        return [
            Row(
                self._action(path),
                path,
                self._targets[path],
                self._rulings_of.get(path, ''),
            )
            for path in sorted(self._placements, key=self._row_order)
        ]

    def _action(self, path: str) -> str:
        """Return the action of the row of one listed file."""
        if path in self.actor_namesakes:
            return 'remove'
        if path in self._reflowed:
            return 'move'
        placement = self._placements[path]
        if placement.kind in VIDEO_KINDS and self._targets[path] == path:
            return 'keep'
        return ACTIONS.get(placement.kind, 'move')

    @cached_property
    def _reflowed(self) -> dict[str, str]:
        """The new path of each kept file that the plan renames, by old
        path."""
        return {
            path: self._targets[path]
            for path in sorted(self._kept_paths)
                if self._targets[path] != path
        }  # fmt: skip

    @cached_property
    def _actor_targets(self) -> dict[str, str]:
        """The new path of each placed or kept file of an `.actors/`
        folder."""
        return {
            path: target
            for path, target in self._video_targets.items()
                if self._placements[path].kind in ('artwork', 'keep')
                and '/.actors/' in f'/{target}'
        }  # fmt: skip

    @cached_property
    def _actor_keepers(self) -> dict[str, str]:
        """The old path of the keeper of each new path of the actor
        images: the image with the first old path.

        An image that stays at its listed path outranks each other image
        of that path.
        """
        keepers: dict[str, str] = {}
        for path, target in sorted(self._actor_targets.items()):
            if path == target or target not in keepers:
                keepers[target] = path
        return keepers

    @cached_property
    def _sizes(self) -> dict[str, int]:
        """The listed size of each file, by its path."""
        return {listed.path: listed.size for listed in self._listing.files}

    def _row_order(self, path: str) -> tuple[bool, int, str]:
        """Return the sort key of a file row: replaced files first, each
        after the replaced files that its new path leads through."""
        if path not in self._replaced:
            return True, 0, path
        return False, self._moves_before(path), path

    def _moves_before(self, path: str) -> int:
        """Return the count of replaced files that the new path of a file
        leads through, each of which moves out first.

        On a cycle of new paths the count stops at the count of replaced
        files, and the plan check refuses the order.
        """
        moves = 0
        target = self._targets[path]
        while target in self._replaced and moves < len(self._replaced):
            moves += 1
            target = self._targets[target]
        return moves

    @cached_property
    def _replaced(self) -> frozenset[str]:
        """The old paths that the new path of another file takes."""
        return frozenset(self._placements) & {
            new
            for old, new in self._targets.items()
                if self._placements[old].kind != 'keep'
        }  # fmt: skip

    @property
    def _created_rows(self) -> list[Row]:
        """The row of each new file, in new path order."""
        return [
            Row('create', '', path, self._folder_ruling(path))
            for path in sorted(self.created)
        ]

    @property
    def _folder_rows(self) -> list[Row]:
        """The rmdir row of each listed folder that the plan empties, inner
        folders first."""
        folders = sorted(self._emptied_folders, key=_deepest_first)
        return [Row('rmdir', folder, '', '') for folder in folders]

    @cached_property
    def _emptied_folders(self) -> set[str]:
        """The listed folders that the plan empties."""
        return emptied_folders(
            self._listing.folders, [*self._targets.values(), *self.created]
        )

    @cached_property
    def _placements(self) -> dict[str, Placement]:
        """The placement of each listed file outside `_removed`.

        Raises
        ------
        ValueError
            The catalog leaves a file unplanned. A file of the kind
            `file` counts as unplanned when its new path, case ignored,
            is the path of another listed file or of a README.md that the
            plan creates.
            A collection of the catalog names a folder of `movies/` with a
            listed video directly inside it.
        """
        rules = {
            listed.path: self._catalog.rule(listed.path)
            for listed in self._listing.files
                if not in_removed(listed.path)
        }  # fmt: skip
        placements = {
            path: Placement(
                path,
                rule,
                movie_nfo=path in self._movie_nfos,
                listed_videos=self._listed_videos,
            )
            for path, rule in rules.items()
        }
        readme_paths = {
            _readme_path(_rule_folder(rules[path]))
            for path, placement in placements.items()
                if placement.kind == 'readme'
        }  # fmt: skip
        held = {path.casefold() for path in [*placements, *readme_paths]}
        unplanned = [
            path
            for path, placement in placements.items()
                if placement.kind == 'unplanned'
                or (
                    placement.kind == 'file'
                    and placement.other_path.casefold() in held
                )
        ]  # fmt: skip
        if unplanned:
            paths = ', '.join(unplanned)
            raise ValueError(_UNPLANNED_STOP.format(paths))
        if self._collection_problems:
            raise ValueError(self._collection_problems[0])
        return placements

    @cached_property
    def _movie_nfos(self) -> dict[str, NfoValues]:
        """The values of each listed `.nfo` file outside `_removed` whose
        rule sets neither `action` nor `readme`, and whose root element is
        one of the root elements of a Kodi `.nfo` file under that rule.

        Raises
        ------
        ValueError
            A text copy holds more than the read limit or a DOCTYPE.
        OSError
            A text copy is missing or unreadable.
        """
        return {
            listed.path: values
            for listed in self._listing.files
                if listed.path.lower().endswith('.nfo')
                and not in_removed(listed.path)
                and (rule := self._catalog.rule(listed.path))
                and not (rule.action or rule.readme)
                and (roots := _kodi_roots(rule, listed.path))
                and (values := self._nfo_text(listed.path).values)
                and values.root in roots
        }  # fmt: skip

    def _nfo_text(self, path: str) -> NfoText:
        """Return the text copy of the `.nfo` file at `path`."""
        return NfoText(self._read_text(path, NFO_LIMIT), path)

    @cached_property
    def _listed_videos(self) -> frozenset[str]:
        """The path of each listed video file, without its extension."""
        return frozenset(
            listed.path.rpartition('.')[0]
            for listed in self._listing.files
                if is_video(listed.path)
        )  # fmt: skip

    @cached_property
    def _collection_problems(self) -> list[str]:
        """The collections of the catalog that name a folder of `movies/`
        with a listed video directly inside it."""
        return [
            f'collection in the rule {rule.match.pattern!r} names a folder '
            f'of movies/ with a video: {name!r}; give the collection another '
            'name'
            for name, rule in self._catalog.collections.items()
                if name in self._listed_movie_folders
        ]  # fmt: skip

    @cached_property
    def _listed_movie_folders(self) -> set[str]:
        """The name of each folder of `movies/` with a listed video
        directly inside it, case-folded for a drive that ignores case."""
        return {
            read_path(folder).top.casefold()
            for folder in self._tree.single_films
        }

    @cached_property
    def _tree(self) -> LibraryTree:
        """The tree of the listing, with the collections of the catalog."""
        return LibraryTree(
            self._listing, collections=frozenset(self._catalog.collections)
        )

    @cached_property
    def _rules(self) -> dict[str, Rule | None]:
        """The catalog rule of each listed file."""
        return {path: self._catalog.rule(path) for path in self._placements}

    @cached_property
    def _show_members(self) -> dict[str, list[Placement]]:
        """The episodes and the extras of each show folder.

        Raises
        ------
        ValueError
            The rule of an episode or an extra gives no number of regular
            seasons.
            An episode number needs more digits than the episode_digits of
            its rule allows.
        """
        members: dict[str, list[Placement]] = {}
        for path, placement in self._placements.items():
            rule = self._rules[path]
            if rule and rule.show and placement.kind in ('episode', 'extra'):
                if rule.regular_seasons is None:
                    raise ValueError(
                        f'show rule without regular_seasons: {rule.show}'
                    )
                digits = rule.episode_digits
                if digits and placement.kind == 'episode':
                    last = (
                        (placement.episode or 0) + placement.episode_count - 1
                    )
                    if last >= 10**digits:
                        raise ValueError(
                            f'episode number {last} needs more than {digits} '
                            f'digits for {rule.show} in the rule '
                            f'{rule.match.pattern!r}: {path}'
                        )
                members.setdefault(rule.show, []).append(placement)
        return members

    @cached_property
    def _shows(self) -> dict[str, Show]:
        """The layout of each show folder."""
        return {
            folder: Show(folder, files, self._media[folder])
            for folder, files in self._show_members.items()
        }

    @cached_property
    def _media(self) -> dict[str, Media]:
        """The staged episode videos of the show folders, by show.

        It holds each show folder of the plan.

        It also holds each `shows/` folder with a kept video and no file of
        the plan.
        """
        media: dict[str, Media] = {}
        for show in self._show_members:
            media[show] = Media(self._staged(show))
        media.update(self._kept_media)
        return media

    def _staged(self, show: str) -> list[StagedCopy]:
        """Return the new episode videos with a season and the kept videos
        of one show folder, before their new names."""
        staged = list(self._new_copies.get(show, []))
        for video in self._kept_videos.get(Layout('shows', show).folder, []):
            rule = self._rules[video]
            label = rule.label if rule else ''
            staged.append(
                StagedCopy(
                    source=video,
                    show=show,
                    folder=video.rpartition('/')[0],
                    label=label,
                    labelled=bool(label) and _holds_label(video, label),
                    placement=self._placements[video],
                )
            )
        return staged

    @cached_property
    def _new_copies(self) -> dict[str, list[StagedCopy]]:
        """The new episode videos with a season, by show folder."""
        copies: dict[str, list[StagedCopy]] = {}
        for path in self._videos:
            copy = self._new_copy(path)
            if copy is not None:
                copies.setdefault(copy.show, []).append(copy)
        return copies

    def _new_copy(self, path: str) -> StagedCopy | None:
        """Return the staged copy of a new episode video with a season, or
        None for another video."""
        placement = self._placements[path]
        if placement.kind != 'episode' or placement.season is None:
            return None
        show = self._rules[path].show
        return StagedCopy(
            source=path,
            show=show,
            folder=episode_folder(show, placement, placement.regular_seasons),
            label=self._rules[path].label,
            labelled=False,
            placement=placement,
        )

    @cached_property
    def _film_media(self) -> dict[str, Media]:
        """The staged videos of each film folder, by folder: each video, new
        or kept, whose new path lies in the folder or below it.

        A stop of a new path comes before a stop of a film follower,
        because the media reads the new path of each video first.
        """
        staged: dict[str, list[StagedCopy]] = {}
        for path, target in self._video_targets.items():
            place = self._tree.place(target)
            if place.side == 'movies' and is_video(target):
                staged.setdefault(place.folder, []).append(
                    StagedCopy(
                        source=path,
                        show='',
                        folder=target.rpartition('/')[0],
                        label='',
                        labelled=False,
                        placement=self._placements[path],
                        new=target,
                    )
                )
        return {folder: Media(copies) for folder, copies in staged.items()}

    @cached_property
    def _kept_media(self) -> dict[str, Media]:
        """The staged kept videos of each show folder that holds a kept
        video and no file of the plan, by show."""
        return {
            place.top: Media(self._staged(place.top))
            for place in map(read_path, self._kept_videos)
                if place.side == 'shows'
                and place.top not in self._show_members
        }  # fmt: skip

    @cached_property
    def _targets(self) -> dict[str, str]:
        """The new path of each listed file, empty for a deleted file. A
        kept image of `_kept_follows` takes the new path there only when no
        other file takes that path, case ignored."""
        subtitles = {
            path: target for path, (target, _) in self._subtitles.items()
        }
        targets = (
            self._video_targets
            | subtitles
            | self._nfo_targets
            | self._thumb_targets
            | self._actor_namesake_targets
        )
        taken = Counter(
            target.casefold()
            for target in [*targets.values(), *self._kept_follows.values()]
        )
        return targets | {
            path: new
            for path, new in self._kept_follows.items()
                if taken[new.casefold()] == 1
        }  # fmt: skip

    @cached_property
    def _video_targets(self) -> dict[str, str]:
        """The new path of each file that is not a subtitle, a Kodi `.nfo`
        file of a video, an episode thumb or an image that follows its
        video."""
        return {
            path: self._target(path, placement)
            for path, placement in self._placements.items()
                if placement.kind not in ('subtitle', 'nfo', *IMAGE_FOLLOWERS)
        }  # fmt: skip

    @cached_property
    def _nfo_targets(self) -> dict[str, str]:
        """The new path of each Kodi `.nfo` file: the new stem of its
        video and the extension `nfo`."""
        targets = {}
        for path, video in self._nfo_videos.items():
            stem = self._video_targets[video].rsplit('.', 1)[0]
            targets[path] = f'{stem}.nfo'
        return targets

    @cached_property
    def _thumb_targets(self) -> dict[str, str]:
        """The new path of each episode thumb and of each image that
        follows its video: the new stem of its video, the tail of the old
        name (`Placement.image_tail`), such as `-thumb`, and the extension
        of the image.

        Raises
        ------
        ValueError
            An image that follows its video has its new path already, case
            ignored: it stops as an unplanned file.
        """
        targets = {}
        unmoved = []
        for path, video in self._thumb_videos.items():
            placement = self._placements[path]
            stem = self._video_targets[video].rsplit('.', 1)[0]
            target = f'{stem}{placement.image_tail}.{placement.extension}'
            targets[path] = target
            if (
                placement.kind == 'image'
                and target.casefold() == path.casefold()
            ):
                unmoved.append(path)
        if unmoved:
            paths = ', '.join(unmoved)
            raise ValueError(_UNPLANNED_STOP.format(paths))
        return targets

    @cached_property
    def _thumb_videos(self) -> dict[str, str]:
        """The video of each episode thumb and of each image that follows
        its video. The image has the path of its placed video without the
        extension (`Placement.image_owner`), then a tail such as `-thumb`,
        or it is a late thumb and takes the kept video of its episode.

        Raises
        ------
        ValueError
            An image finds neither a placed video nor a kept video, or it
            finds two placed videos of its stem.
        """
        videos = {}
        for path, placement in self._placements.items():
            if placement.kind not in IMAGE_FOLLOWERS:
                continue
            owner = placement.image_owner
            found = self._episode_videos(owner, path)
            if len(found) > 1:
                copies = ', '.join(found)
                raise ValueError(
                    f'cannot choose a copy for the {placement.kind}: {path}; '
                    f'{copies}'
                )
            if not found:
                raise ValueError(
                    f'{placement.kind} without a video: {path}; give it an '
                    'action rule above each rule that fits it'
                )
            videos[path] = found[0]
        return videos

    def _episode_videos(self, owner: str, path: str) -> list[str]:
        """Return the videos of a file that follows an episode: each placed
        video whose path without extension is `owner`, or, when no listed
        video has that path, the kept video of the episode of the file at
        `path`, if the episode has one."""
        if owner in self._listed_videos:
            return self._videos_by_stem.get(owner, [])
        kept = self._rule_video(path)
        return [kept] if kept else []

    @cached_property
    def _videos_by_stem(self) -> dict[str, list[str]]:
        """The old paths of the videos, in order, by their path without
        extension."""
        videos: dict[str, list[str]] = {}
        for video in self._videos:
            stem = video.rsplit('.', 1)[0]
            videos.setdefault(stem, []).append(video)
        return videos

    @cached_property
    def _actor_namesake_targets(self) -> dict[str, str]:
        """The new path of each actor namesake: its path under
        `_removed`.

        `_reserved` does not hold these paths, because that read makes a
        cycle, so `check` refuses a numbered path that meets one.
        """
        return {
            path: self._removed_path(path) for path in self.actor_namesakes
        }

    @cached_property
    def _film_folders(self) -> set[str]:
        """The film folder of each placed film with an order."""
        return {
            Film(self._rules[path]).folder
            for path, placement in self._placements.items()
                if placement.kind == 'movie'
                and self._rules[path].order
        }  # fmt: skip

    @cached_property
    def _nfo_folders(self) -> set[str]:
        """The folders of the new paths of the Kodi `.nfo` files of the
        videos and of the kept `.nfo` files."""
        return {
            path.rpartition('/')[0]
            for path in [*self._nfo_targets.values(), *self._kept_paths]
                if path.lower().endswith('.nfo')
        }  # fmt: skip

    @cached_property
    def _nfo_notes(self) -> list[str]:
        """One line for an XML fault of each Kodi `.nfo` file of a video,
        one line for each value of the file that differs from the
        collection table of its film, one line for the values that no
        collection checks, and one line for the file of a film with the
        root `episodedetails`, in old path order."""
        return [
            note
            for path in sorted(self._nfo_targets)
            for note in self._film_nfo(path).notes
        ]  # fmt: skip

    def _film_nfo(self, path: str) -> FilmNfo:
        """Return the Kodi `.nfo` file at `path` with the rule of its video
        and the collection table of that rule, or with an empty table when
        the catalog holds none. The file of a kept video takes its own rule
        when the rule of the video holds no collection."""
        video = self._nfo_videos[path]
        rule = self._rules[video]
        if not rule.collection and self._placements[video].kind == 'keep':
            rule = self._rules[path]
        table = self._catalog.collection_tables.get(
            rule.collection, CollectionTable(rule.collection)
        )
        return FilmNfo(
            path, self._nfo_targets[path], self._movie_nfos[path], rule, table
        )

    @cached_property
    def _language_notes(self) -> list[str]:
        """One line for each subtitle whose rule language replaces another
        language of its old name, in old path order."""
        return [
            f'rule language {placement.language} replaces '
            f'{placement.replaced_language} of the old name: {path}'
            for path, placement in sorted(self._subtitle_placements.items())
                if placement.replaced_language
        ]  # fmt: skip

    @cached_property
    def _reflow_notes(self) -> list[str]:
        """One line for each folder where the plan renames kept files to
        the width of the folder, in folder order."""
        return [
            self._reflow_note(folder, count)
            for folder, count in sorted(self._reflowed_counts.items())
        ]

    @cached_property
    def _reflowed_counts(self) -> dict[str, int]:
        """The count of the kept files that the plan renames, by their
        folder."""
        return Counter(path.rpartition('/')[0] for path in self._reflowed)

    def _reflow_note(self, folder: str, count: int) -> str:
        """Return the note of one folder where the plan renames `count`
        kept files: the width of the folder and its largest episode
        number."""
        show = self._library_shows[self._tree.place(folder).folder]
        files = 'file' if count == 1 else 'files'
        return (
            f'{folder} takes {show.width(folder)} digits for episode '
            f'{show.last_episode(folder)}: {count} {files} renamed'
        )

    @cached_property
    def _subtitles(self) -> dict[str, tuple[str, str]]:
        """The new path and the open case of each subtitle."""
        subtitles = {
            path: (target, '')
            for path, target in self._follower_targets.items()
        }
        for key, paths in self._subtitle_groups.items():
            video, *_ = key
            target = self._video_targets[video]
            held = self._held_number(key)
            ruling = self._subtitle_ruling(target, key, held + len(paths))
            for number, path in enumerate(paths, held + 1):
                subtitles[path] = (self._subtitle_path(key, number), ruling)
        return subtitles

    @cached_property
    def _follower_targets(self) -> dict[str, str]:
        """The new path of each subtitle that follows its video: the new
        stem of the video, the tags of the old name, and the extension.

        A follower lies beside its video in a library folder. Its old stem
        is the old stem of the video and then tags that the tool writes.
        Its rule does not set a subtitle key.
        """
        targets = {}
        for path, video in self._subtitle_videos.items():
            folder, _, name = path.rpartition('/')
            base = name.rsplit('.', 1)[0]
            old_stem = PurePosixPath(video).stem
            tags = base.removeprefix(old_stem)
            if (
                self._tree.place(path).folder
                and video.rpartition('/')[0] == folder
                and base.startswith(old_stem)
                and TOOL_TAGS.fullmatch(tags)
                and not _sets_subtitle_key(self._rules[path])
            ):
                stem = self._video_targets[video].rsplit('.', 1)[0]
                extension = self._subtitle_placements[path].extension
                targets[path] = f'{stem}{tags}.{extension}'
        return targets

    @property
    def _subtitle_groups(self) -> dict[_SubtitleKey, list[str]]:
        """The subtitles of each video, language, region, role and extension.

        A tagless subtitle takes no language, region or role, even when its
        old name carries a tag or a role word. A subtitle that follows its
        video is not in a group.
        """
        groups: dict[_SubtitleKey, list[str]] = {}
        for path in sorted(
            self._subtitle_videos.keys() - self._follower_targets.keys(),
            key=lambda path: (
                self._subtitle_placements[path].track,
                self._subtitle_placements[path].number,
                path,
            ),
        ):
            placement = self._subtitle_placements[path]
            rule = self._rules[path]
            tagless = bool(rule and rule.tagless)
            language = '' if tagless else placement.language or 'und'
            region = '' if tagless else placement.region
            role = '' if tagless else placement.role
            key = (
                self._subtitle_videos[path],
                language,
                region,
                role,
                placement.extension,
            )
            groups.setdefault(key, []).append(path)
        return groups

    @cached_property
    def _subtitle_videos(self) -> dict[str, str]:
        """The video of each subtitle."""
        return {
            path: self._video_of(path)
            for path, placement in self._placements.items()
                if placement.kind == 'subtitle'
        }  # fmt: skip

    @cached_property
    def _nfo_videos(self) -> dict[str, str]:
        """The video of each Kodi `.nfo` file."""
        return {
            path: self._nfo_video(path)
            for path, placement in self._placements.items()
                if placement.kind == 'nfo'
        }  # fmt: skip

    def _nfo_video(self, path: str) -> str:
        """Return the video of a Kodi `.nfo` file.

        The file of an episode takes the video of its stem, as a thumb
        does.

        A `movie.nfo` file takes the one placed or kept video in the film
        folder of its rule. A file with another name takes the video of
        its name, as a subtitle does. When a rule moves the video
        with the name of the file in its folder to `_removed` or deletes
        it, the file takes the video of the film folder of its rule, as a
        `movie.nfo` file does.

        Raises
        ------
        ValueError
            No video matches the file, the file of an episode finds two
            placed videos of its stem, or the film folder that the file
            follows holds two or more videos.
        """
        name = path.rpartition('/')[2]
        stem = path.rsplit('.', 1)[0]
        if self._rules[path].show:
            videos = self._episode_videos(stem, path)
        elif name.lower() != 'movie.nfo' and stem not in self._ruled_out_stems:
            return self._video_of(path)
        else:
            folder = Film(self._rules[path]).folder
            media = self._film_media.get(folder)
            videos = [
                copy.source
                for copy in (media.videos if media else [])
                    if copy.folder == folder
            ]  # fmt: skip
        if len(videos) > 1:
            copies = ', '.join(sorted(videos))
            raise ValueError(
                f'cannot choose a copy for the .nfo file: {path}; {copies}'
            )
        if not videos:
            raise ValueError(
                f'.nfo file without a video: {path}; give it a rule with '
                "action = 'keep' (it stays at its path) or 'remove' "
                '(it moves under _removed/) above each rule that fits it'
            )
        return videos[0]

    @cached_property
    def _ruled_out_stems(self) -> frozenset[str]:
        """The path without extension of each video that a rule moves out."""
        return frozenset(
            video.rsplit('.', 1)[0]
            for video, rule in self._rules.items()
                if rule
                and rule.action in ('remove', 'delete')
                and self._placements[video].extension in VIDEOS
        )  # fmt: skip

    @cached_property
    def _subtitle_placements(self) -> dict[str, Placement]:
        """The placement of each subtitle, given the stem of the old file
        name of its video."""
        return {
            path: Placement(path, self._rules[path], PurePosixPath(video).stem)
            for path, video in self._subtitle_videos.items()
        }

    def _held_number(self, key: _SubtitleKey) -> int:
        """Return the highest number of a subtitle group that a held path
        takes, or 0."""
        held = [
            number
            for number in _SUBTITLE_NUMBERS
                if self._subtitle_path(key, number) in self._held_paths
        ]  # fmt: skip
        return max(held, default=0)

    def _subtitle_ruling(
        self, target: str, key: _SubtitleKey, last: int
    ) -> str:
        """Return the automatic case of a subtitle group whose last file takes
        the number `last`, or ''. A group with a label opens the case
        `labels` in place of `subtitles`."""
        _, language, region, role, _ = key
        if language == 'und':
            return 'subtitle-language'
        if last > 1:
            place = self._tree.place(target)
            folder = place.folder or place.sub
            case = 'labels' if region or role else 'subtitles'
            return f'{case}-{folder.rsplit("/", 1)[-1]}'
        return ''

    def _subtitle_path(self, key: _SubtitleKey, number: int) -> str:
        """Return the new path of the subtitle with one number in a group."""
        video, language, region, role, extension = key
        stem = self._video_targets[video].rsplit('.', 1)[0]
        tags = (language, region, str(number) if number > 1 else '', role)
        return '.'.join([stem, *filter(None, tags), extension])

    @cached_property
    def _held_paths(self) -> frozenset[str]:
        """The new paths of the kept files and of the subtitles that follow
        their video."""
        return frozenset(map(self._kept_target, self._kept_paths)).union(
            self._follower_targets.values()
        )

    def _kept_target(self, path: str) -> str:
        """Return the new path of one kept file: the kept path that its
        show gives, or its old path outside a show of the plan.

        A kept file that is not a video takes the kept path only when its
        name starts with the old stem of a kept video of its folder that
        the plan renames, and the next character is `.` or `-`.
        """
        video = self._placements[path].extension in VIDEOS
        if not video and not path.startswith(self._reflowed_stems):
            return path
        show = self._library_shows.get(self._tree.place(path).folder)
        return show.kept_path(path) if show else path

    @cached_property
    def _reflowed_stems(self) -> tuple[str, ...]:
        """The old path of each kept video that the plan renames, once
        with `.` and once with `-` in place of its extension."""
        return tuple(
            f'{stem}{separator}'
            for stem in self._reflowed_videos
            for separator in '.-'
        )

    @cached_property
    def _reflowed_videos(self) -> dict[str, str]:
        """The new path without extension of each kept video that the plan
        renames, by its old path without extension."""
        return {
            path.rsplit('.', 1)[0]: new.rsplit('.', 1)[0]
            for videos in self._kept_videos.values()
            for path in videos
                if (new := self._kept_target(path)) != path
        }  # fmt: skip

    @cached_property
    def _kept_follows(self) -> dict[str, str]:
        """The new path of each kept image that follows a kept video that
        the plan renames, after `_` (`Placement.follows_video`): the new
        stem of the video (`_reflowed_videos`), then `Placement.image_tail`
        and its extension. A file of `_reflowed_stems` takes the kept path
        of its show instead."""
        return {
            path: f'{stem}{placement.image_tail}.{placement.extension}'
            for path in self._kept_paths
                if not path.startswith(self._reflowed_stems)
                and (placement := self._placements[path]).follows_video
                and (stem := self._reflowed_videos.get(placement.image_owner))
        }  # fmt: skip

    @cached_property
    def _kept_paths(self) -> frozenset[str]:
        """The paths of the kept files."""
        return frozenset(
            path
            for path, placement in self._placements.items()
                if placement.kind == 'keep'
        )  # fmt: skip

    @cached_property
    def _rulings_of(self) -> dict[str, str]:
        """The open case of each held-back file."""
        return {
            path: ruling
            for path, ruling in self._cases_of.items()
                if ruling not in self._ruled_ids
        }  # fmt: skip

    @cached_property
    def _cases_of(self) -> dict[str, str]:
        """The case of each file that a ruling decides, open or ruled.

        A kept file has no case. An open copies case outranks each other
        case of a copy, of its subtitles, of its thumb and of its image. A
        subtitle takes its own open case before the case of its video.
        """
        rulings = {}
        for path in self._videos:
            rule = self._rules[path]
            stream = self._streams.row(path)
            if path in self._open_copies:
                rulings[path] = self._open_copies[path]
            elif rule and rule.ruling:
                rulings[path] = rule.ruling
            elif stream is not None and not stream.container:
                rulings[path] = 'stream-unreadable'
        for path, placement in self._placements.items():
            rule = self._rules[path]
            if placement.kind in VIDEO_KINDS or placement.kind == 'keep':
                continue
            video = self._followed_videos.get(path, '')
            if video in self._open_copies:
                rulings[path] = self._open_copies[video]
            elif rule and rule.ruling:
                rulings[path] = rule.ruling
            elif placement.kind == 'subtitle':
                own = self._subtitles[path][1]
                open_own = '' if own in self._ruled_ids else own
                case_id = open_own or rulings.get(video) or own
                if case_id:
                    rulings[path] = case_id
            elif placement.kind in IMAGE_FOLLOWERS and video in rulings:
                rulings[path] = rulings[video]
            elif placement.kind == 'nfo':
                inherited = rulings.get(self._nfo_videos[path])
                if inherited:
                    rulings[path] = inherited
        return rulings

    @cached_property
    def _followed_videos(self) -> dict[str, str]:
        """The video of each subtitle, of each episode thumb and of each
        image that follows its video."""
        return self._subtitle_videos | self._thumb_videos

    @cached_property
    def _ruled_ids(self) -> frozenset[str]:
        """The ids of the ruled cases of the catalog."""
        return frozenset(ruling.id for ruling in self.ruled)

    @cached_property
    def _open_copies(self) -> dict[str, str]:
        """The copies case of each copy, until the catalog holds an outcome
        of the case."""
        return {
            path: case
            for path, case in self._copy_cases.items()
                if case not in self._ruled_ids
        }  # fmt: skip

    @cached_property
    def _copy_cases(self) -> dict[str, str]:
        """The copies case of each placed episode file that shares an
        episode with another episode file of its show, placed or kept.

        The id names the show folder and the first episode that the file
        shares, in the width of the widest new folder among the files
        of its case.
        """
        keys = {}
        widest = {}
        for path, copy in self._copies.items():
            if copy.kept:
                continue
            show = copy.show
            by_code = self._media[show].by_code
            texts = self._shows[show].codes(copy.placement)
            shared = [
                (code, text)
                for code, text in zip(copy.codes, texts, strict=True)
                    if len(by_code[code]) > 1
            ]  # fmt: skip
            if shared:
                code, text = shared[0]
                keys[path] = show, code
                widest[show, code] = max(
                    widest.get((show, code), text), text, key=len
                )
        return {
            path: f'copies-{show}.{widest[show, code]}'
            for path, (show, code) in keys.items()
        }

    @cached_property
    def _copies(self) -> dict[str, StagedCopy]:
        """The copies of an episode of each show that the plan places files
        in, by old path: the new copies in path order, then the kept
        copies."""
        copies = [
            copy
            for show in self._show_members
            for copy in self._media[show].copies
        ]  # fmt: skip
        new = [
            copy
            for copy in copies
                if not copy.kept
        ]  # fmt: skip
        kept = [
            copy
            for copy in copies
                if copy.kept
        ]  # fmt: skip
        ordered = [*sorted(new, key=attrgetter('source')), *kept]
        return {copy.source: copy for copy in ordered}

    @cached_property
    def _info_files(self) -> dict[str, str]:
        """The text of each new INFO.yaml, by its path (`_new_infos`)."""
        return {path: info.text for path, info in self._new_infos.items()}

    @property
    def _new_infos(self) -> dict[str, InfoFile]:
        """The new INFO.yaml of each library folder, by its path.

        Before the title facts, the stops come in this order: a kept entry of a
        file that leaves the library, 2 new videos of one file name in one
        INFO.yaml, an entry under the new name of a carried entry, an old CRC32
        value under the new name of a renamed or moved file when a folder with
        kept entries carries none of them, kept entries or CRC32 values without
        a new file, a kept video that loses its old entry, the TMDb id of a
        collection folder, a TMDb id that reaches 2 new files, and a TMDb id
        that reaches no new file; a stop of an old INFO.yaml (a kept key
        without an entry, a size over the limit, or a CRC32 date that is no
        date) comes where the plan first reads that value. The title facts stop
        in 1 pass: folder by folder in sorted order; in 1 folder, the films
        stop in old-path order before the TMDb ids, and the old ids before the
        rule ids. After the pass, an old CRC32 value under the new name of a
        renamed or moved file stops, and then the text of a new INFO.yaml stops
        on a kept entry that covers a new file.

        Raises
        ------
        ValueError
            The kept entries or CRC32 values of an old INFO.yaml have no
            new file.
            A new INFO.yaml drops the old entry of a kept video.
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
        """
        if self._leaving_entry_files:
            names = ', '.join(self._leaving_entry_files)
            raise ValueError(
                f'kept entries of files that leave their folder: {names}'
            )
        if self._new_namesakes:
            path, videos = self._new_namesakes[0]
            names = ', '.join(videos)
            raise ValueError(f'files of one name in {path}: {names}')
        items: dict[str, list[tuple[str, InfoItem]]] = {}
        for path in self._videos:
            target = self._targets[path]
            folder = self._tree.place(target).folder
            if not folder:
                continue
            # A folder keeps its INFO.yaml when all its videos carry entries.
            items.setdefault(folder, [])
            if path not in self._carried:
                items[folder].append((target, self._info_item(path, target)))
        orphans = []
        for folder, kept in self._kept_entries.items():
            held = self._carried_entries[folder]
            facts = held or self._kept_crc32.get(folder)
            if folder in items or not (facts or folder in self._kept_videos):
                continue
            if folder in self._kept_videos and (
                len(held) < len(kept) or folder in self._left_without_entry
            ):
                # A kept video keeps the entries that stay in its folder.
                items[folder] = []
            else:
                orphans.append(folder)
        if orphans:
            names = ', '.join(Layout.of(folder).info for folder in orphans)
            raise ValueError(
                f'kept entries without a new file: {names}; '
                'no new INFO.yaml there'
            )
        dropped = sorted(
            video
            for folder in sorted(items)
            for video in self._dropped_videos(folder)
        )  # fmt: skip
        if dropped:
            names = ', '.join(dropped)
            raise ValueError(
                f'kept videos without kept entries: {names}; '
                'kept_entries leaves out an entry of each'
            )
        lost = [
            folder
            for folder, reached in sorted(self._id_folders.items())
                if not reached & items.keys()
        ]  # fmt: skip
        if lost:
            path = Layout.of(lost[0]).info
            raise ValueError(
                f'TMDb id {self._old_infos[lost[0]].tmdb} of {path} reaches '
                'no new INFO.yaml; keep the old file'
            )
        # A read of the show reads every title fact of its folder.
        shows = {
            folder: self._info_titles[folder].show for folder in sorted(items)
        }
        return {
            Layout.of(folder).info: InfoFile(
                [item for _, item in sorted(items[folder], key=_target_of)],
                show=shows[folder],
                verified_on=self._verified_on,
                kept_entries=self._carried_entries.get(folder, {}),
                kept_crc32=self._kept_crc32.get(folder, {}),
                kept_verified_on=self._kept_dates.get(folder, ''),
                kept_files=self._kept_files.get(folder, []),
                library_folder=folder,
                collection=self._info_titles[folder].collection,
                order=self._info_titles[folder].order,
                tmdb=self._info_titles[folder].tmdb,
            )
            for folder in sorted(items)
        }

    def _film_keys(
        self, path: str, folder: str
    ) -> tuple[str | None, str | None, str | None]:
        """Return the show, the collection, and the order of the new
        INFO.yaml in `folder` of a placed film: the value of its rule, else
        the value of its old INFO.yaml when its old and its new folder are
        below `movies/`. A key without a value is None when the film has no
        such old INFO.yaml, else ''.

        Raises
        ------
        ValueError
            An old value that the film takes is longer than `VALUE_LIMIT`,
            or an old order stands without a collection.
        """
        rule = self._rules[path]
        old_folder = self._tree.place(path).folder
        old = self._old_infos.get(old_folder)
        if (
            old is None
            or not folder.startswith('movies/')
            or not old_folder.startswith('movies/')
        ):
            return (
                rule.show or None,
                rule.collection or None,
                rule.order or None,
            )
        info_path = escaped(Layout.of(old_folder).info)
        long = [
            key
            for key in ('show', 'collection')
                if not getattr(rule, key)
                and len(getattr(old, key)) > VALUE_LIMIT
        ]  # fmt: skip
        if long:
            raise ValueError(
                f'{long[0]} of {info_path} over {VALUE_LIMIT} characters: '
                'shorten the line in the old file and its copy'
            )
        collection = rule.collection or old.collection
        order = rule.order or old.order
        if order and not collection:
            raise ValueError(
                f'order {escaped(order)} of {info_path} without a collection: '
                'a new INFO.yaml cannot hold it; take the line out of the old '
                'file and its copy'
            )
        return rule.show or old.show, collection, order

    @cached_property
    def _info_titles(self) -> dict[str, InfoTitle]:
        """The title facts of each new INFO.yaml, by its folder."""
        return {
            folder: InfoTitle(
                folder,
                self._info_videos.get(folder, []),
                self._old_infos,
                self._folder_old_ids.get(folder, []),
            )
            for folder in self._info_folders
        }

    @cached_property
    def _info_videos(self) -> dict[str, list[InfoVideo]]:
        """The videos with a rule of each new INFO.yaml, by its folder, in
        old-path order."""
        videos: dict[str, list[InfoVideo]] = {}
        for path, folder in zip(self._videos, self._new_folders, strict=True):
            rule = self._rules[path]
            if folder and rule:
                video = InfoVideo(path, rule, self._tree.place(path).folder)
                videos.setdefault(folder, []).append(video)
        return videos

    @cached_property
    def _folder_old_ids(self) -> dict[str, list[int]]:
        """The TMDb ids that the old files give each new INFO.yaml, by its
        folder, in the order of the old folders."""
        ids: dict[str, list[int]] = {}
        for old, folders in sorted(self._id_folders.items()):
            for folder in folders:
                ids.setdefault(folder, []).append(self._old_infos[old].tmdb)
        return ids

    @cached_property
    def _leaving_entry_files(self) -> list[str]:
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
    def _new_namesakes(self) -> list[tuple[str, list[str]]]:
        """The old paths of the new videos that take one file name in one
        new INFO.yaml, with the path of that file."""
        groups: dict[tuple[str, str], list[str]] = {}
        for path in self._videos:
            target = self._targets[path]
            folder = self._tree.place(target).folder
            if folder:
                key = (folder, target.rpartition('/')[2])
                groups.setdefault(key, []).append(path)
        return [
            (Layout.of(folder).info, paths)
            for (folder, _), paths in sorted(groups.items())
                if len(paths) > 1
        ]  # fmt: skip

    @cached_property
    def _carried(self) -> dict[str, str]:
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

    @property
    def _retargeted(self) -> dict[str, str]:
        """The new path of each renamed or moved video and of each kept
        file that the plan renames, by old path."""
        return self._renamed | self._reflowed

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

    def _owns(self, path: str) -> bool:
        """Return whether a listed file owns the bare key of its file name
        in the INFO.yaml of its library folder (`key_owner`)."""
        folder, name = (
            self._tree.place(path).folder,
            path.rpartition('/')[2],
        )
        return key_owner(self._placements, folder, name) == path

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
            if name not in kept or path in self._carried:
                continue
            if key_owner(self._placements, folder, name) or any(
                other.startswith(f'{folder}/') and other.endswith(f'/{name}')
                for other in self._kept_paths
            ):
                left.add(folder)
        return frozenset(left)

    @cached_property
    def _kept_entries(self) -> dict[str, dict[str, str]]:
        """The kept entries of each old INFO.yaml, by the folder of that
        file.

        Raises
        ------
        ValueError
            The old file holds no entry of a key that its rule keeps.
        """
        kept = {}
        for path, rule in sorted(self._rules.items()):
            if not (rule and rule.kept_entries):
                continue
            folder = path.rpartition('/')[0]
            blocks = self._kept_infos[folder].entries
            missing = [key for key in rule.kept_entries if key not in blocks]
            if missing:
                raise ValueError(f'no entry {", ".join(missing)} in {path}')
            kept[folder] = {key: blocks[key] for key in rule.kept_entries}
        return kept

    @cached_property
    def _kept_infos(self) -> dict[str, InfoText]:
        """The text of each old INFO.yaml whose rule keeps entries, by the
        folder of that file."""
        return {
            path.rpartition('/')[0]: self._old_info(path)
            for path, rule in sorted(self._rules.items())
                if rule and rule.kept_entries
        }  # fmt: skip

    def _old_info(self, path: str) -> InfoText:
        """Return the text of the copy of the old INFO.yaml at `path`.

        Raises
        ------
        ValueError
            The copy holds more than `NFO_LIMIT` bytes.
        """
        try:
            text = self._read_text(path, NFO_LIMIT)
        except LimitError:
            raise ValueError(
                f'old INFO.yaml over {NFO_LIMIT} bytes: {escaped(path)}; '
                'shorten the old file and its copy under the limit'
            ) from None
        return InfoText(text, path)

    def _dropped_videos(self, folder: str) -> list[str]:
        """Return the kept videos of a library folder that lose their entry
        when a new INFO.yaml replaces the old one.

        A kept video loses its entry when the old file covers it and no
        kept entry covers it, or when the kept entries leave out the old
        key of its file name, also under a kept range key.
        """
        path = Layout.of(folder).info
        videos = self._kept_videos.get(folder, [])
        old = self._placements.get(path)
        if not (videos and old and old.kind != 'keep'):
            return []
        entries = self._old_infos[folder].entries
        kept = self._kept_entries.get(folder, {})
        left_out = entries.keys() - kept.keys()
        items = dict(zip(videos, self._kept_files[folder]))
        return [
            video
            for video, item in items.items()
                if (covers(entries, item) and not covers(kept, item))
                or item.name in left_out
        ]  # fmt: skip

    @cached_property
    def _id_folders(self) -> dict[str, set[str]]:
        """The library folders that take the TMDb id of each old INFO.yaml
        with an id, by the folder of that file: that folder, and the new
        folder of each renamed or moved video that owns its old file name
        when its old folder gets no new INFO.yaml and keeps no video. No
        collection folder takes an id.

        Raises
        ------
        ValueError
            The old INFO.yaml of a collection folder holds a TMDb id.
            The TMDb id of an old file reaches two new files.
        """
        folders = {
            folder: {folder}
            for folder, info in self._old_infos.items()
                if info.tmdb
        }  # fmt: skip
        for folder in sorted(folders):
            if folder in self._collection_folders:
                raise ValueError(
                    f'TMDb id {self._old_infos[folder].tmdb} of '
                    f'{Layout.of(folder).info}: a collection folder '
                    'holds no id; take the tmdb line out of the old file '
                    'and its copy'
                )
        for path, (old, new) in self._retargeted_folders.items():
            if (
                old in folders
                and old not in self._info_folders
                and old not in self._kept_videos
                and new not in self._collection_folders
                and self._owns(path)
            ):
                folders[old].add(new)
        for old, reached in sorted(folders.items()):
            files = [
                Layout.of(folder).info
                for folder in sorted(reached & self._info_folders)
            ]
            if len(files) > 1:
                names = ', '.join(files)
                raise ValueError(
                    f'TMDb id {self._old_infos[old].tmdb} of '
                    f'{Layout.of(old).info} '
                    f'reaches {len(files)} new files: {names}; take the tmdb '
                    'line out of the old file and its copy, and give each '
                    'rule its tmdb'
                )
        return folders

    @cached_property
    def _old_infos(self) -> dict[str, InfoText]:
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
    def _read_folders(self) -> frozenset[str]:
        """The library folders that do not leave the library whole: each
        folder that gets a new INFO.yaml, that keeps a video, or that a video
        or a renamed kept file leaves for another library folder."""
        return self._info_folders | {*self._left_folders, *self._kept_videos}

    @cached_property
    def _new_folders(self) -> list[str]:
        """The new library folder of each video, in the order of the
        videos: an empty name for a video that leaves the library."""
        return [
            self._tree.place(self._targets[path]).folder
            for path in self._videos
        ]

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
    def _collection_folders(self) -> frozenset[str]:
        """The library folder of each collection of the catalog."""
        return frozenset(
            Layout('movies', name).folder for name in self._tree.collections
        )

    @cached_property
    def _info_folders(self) -> frozenset[str]:
        """The library folders that get a new INFO.yaml: the new folder of
        each video, and each folder with kept entries and a kept video.
        The second term is wider than `_info_files`, which stops on such
        a folder unless an entry leaves it."""
        return frozenset(self._new_folders) - {''} | (
            self._kept_entries.keys() & self._kept_videos.keys()
        )

    @cached_property
    def _folder_ids(self) -> dict[str, int]:
        """The TMDb id of each new INFO.yaml, by its folder."""
        ids = dict(self._old_ids)
        ids.update(self._rule_ids)
        return ids

    @cached_property
    def _old_ids(self) -> dict[str, int]:
        """The TMDb id that each new INFO.yaml takes from the old files, by
        its folder.

        Raises
        ------
        ValueError
            Two old files give two ids to one folder.
        """
        ids: dict[str, int] = {}
        for old, folders in sorted(self._id_folders.items()):
            ident = self._old_infos[old].tmdb
            for folder in sorted(folders):
                known = ids.setdefault(folder, ident)
                if known != ident:
                    raise ValueError(
                        f'two old TMDb ids for {Layout.of(folder).info}: '
                        f'{min(known, ident)}, {max(known, ident)}; '
                        'correct the old files'
                    )
        return ids

    @cached_property
    def _rule_ids(self) -> dict[str, int]:
        """The TMDb id that the rules give each new INFO.yaml, by its
        folder.

        Raises
        ------
        ValueError
            Two rules give two ids to one folder.
            A rule gives another id than the old files of its folder.
        """
        ids: dict[str, int] = {}
        for path in self._videos:
            rule = self._rules[path]
            folder = self._tree.place(self._targets[path]).folder
            if not (rule and rule.tmdb and folder):
                continue
            ident = rule.tmdb
            known = ids.setdefault(folder, ident)
            if known != ident:
                raise ValueError(
                    f'two TMDb ids for {Layout.of(folder).info}: '
                    f'{min(known, ident)}, {max(known, ident)}; '
                    'give each rule of the folder the same tmdb'
                )
            old = self._old_ids.get(folder, ident)
            if old != ident:
                raise ValueError(
                    f'other TMDb id for {Layout.of(folder).info}: the old '
                    f'file holds {old}, the rule gives {ident}; give the rule '
                    f'tmdb = {old}, or correct the old file'
                )
        return ids

    def _kept_item(self, path: str) -> InfoItem:
        """Return the INFO.yaml item of one kept video, without attributes.

        A video under `extras/` holds no episode code.
        """
        place = self._tree.place(path)
        code = self._episode_code(path)
        episodic = None not in code and not place.in_extras
        return InfoItem(
            place.name,
            code if episodic else None,
            {},
            '',
            False,
            place.sub,
            self._placements[path].episode_count,
        )

    @cached_property
    def _carried_entries(self) -> dict[str, dict[str, str]]:
        """The kept entries of each new INFO.yaml, by its folder and key.
        A carried entry names the new file. In its old library folder it
        keeps its old key, so that a new file under the old name stops the
        plan. In another library folder its key is the new file name.

        Raises
        ------
        ValueError
            A kept entry of another library folder, or a second carried
            entry, has the new file name of a carried entry as its key.
        """
        entries = {
            folder: dict(kept) for folder, kept in self._kept_entries.items()
        }
        covered = []
        keys: dict[str, set[str]] = {}
        for path, target in self._carried.items():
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
    def _kept_crc32(self) -> dict[str, dict[str, str]]:
        """The CRC32 values that each new INFO.yaml keeps, by its folder:
        the values that stay in the folder of an old file, and the old value
        of each renamed or moved video and of each renamed kept file under
        its new name.

        Raises
        ------
        ValueError
            An old file gives a value under the new file name of a renamed
            or moved video or of a renamed kept file.
        """
        covered = []
        keys: dict[str, set[str]] = {}
        for target in self._retargeted.values():
            name = target.rpartition('/')[2]
            folder = self._tree.place(target).folder
            if name in self._old_crc32.get(folder, {}):
                covered.append(name)
                keys.setdefault(folder, set()).add(name)
        if covered:
            raise _covered_error(covered, keys, 'crc32')
        kept = dict(self._old_crc32)
        for folder, values in self._moved_crc32.items():
            moved = {name: value for name, (value, _) in values.items()}
            kept[folder] = kept.get(folder, {}) | moved
        return kept

    @cached_property
    def _old_crc32(self) -> dict[str, dict[str, str]]:
        """The CRC32 values that stay in the folder of each old INFO.yaml,
        by that folder. The value of a file name goes when an unkept listed
        file of the folder, or a kept file that the plan renames, owns the
        name, or when only such files of the folder have it."""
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
            kept[folder] = {
                name: value
                for name, value in info.crc32.items()
                    if name not in dropped
            }  # fmt: skip
        return kept

    @cached_property
    def _moved_crc32(self) -> dict[str, dict[str, tuple[str, str]]]:
        """The old CRC32 value and its test date that follow each renamed
        or moved video and each renamed kept file that owns its old file
        name to its new file name, by its new library folder."""
        moved: dict[str, dict[str, tuple[str, str]]] = {}
        for path, target in self._retargeted.items():
            old = path.rpartition('/')[2]
            info = self._kept_infos.get(self._tree.place(path).folder)
            if info and old in info.crc32 and self._owns(path):
                folder = self._tree.place(target).folder
                name = target.rpartition('/')[2]
                value = (info.crc32[old], info.verified_on)
                moved.setdefault(folder, {})[name] = value
        return moved

    @cached_property
    def _kept_dates(self) -> dict[str, str]:
        """The date of the CRC32 test of the kept values of each new
        INFO.yaml, by its folder: '' when the old files of these values
        hold two dates. An old file without a value in its folder gives no
        date."""
        dates = {
            folder: {info.verified_on}
            for folder, info in self._kept_infos.items()
                if self._old_crc32[folder]
        }  # fmt: skip
        for folder, values in self._moved_crc32.items():
            dates.setdefault(folder, set()).update(
                date for _, date in values.values()
            )
        return {
            folder: days.pop() if len(days) == 1 else ''
            for folder, days in dates.items()
        }

    @cached_property
    def _kept_files(self) -> dict[str, list[InfoItem]]:
        """The INFO.yaml item of each kept video, by its library folder."""
        return {
            folder: [self._kept_item(video) for video in videos]
            for folder, videos in self._kept_videos.items()
        }

    @cached_property
    def _attributes(self) -> dict[str, dict[str, str]]:
        """The INFO.yaml attributes of each video."""
        return {path: self._attributes_of(path) for path in self._videos}

    @cached_property
    def _damage_of(self) -> dict[str, str]:
        """The damage reason of each damaged file."""
        return {
            path: reason
            for path, reason in self._damage.reasons.items()
                if not self._overruled(path)
        }  # fmt: skip

    @cached_property
    def _readmes(self) -> dict[str, str]:
        """The README.md text of each folder with release notes."""
        sources: dict[str, list[str]] = {}
        for path in sorted(self._placements):
            rule = self._rules[path]
            if self._placements[path].kind == 'readme' and rule:
                sources.setdefault(_rule_folder(rule), []).append(path)
        return {
            _readme_path(folder): self._readme(paths)
            for folder, paths in sorted(sources.items())
        }

    @cached_property
    def _nomedia(self) -> dict[str, str]:
        """The empty .nomedia file of each extras folder without a kept one."""
        folders = {
            self._targets[path].rsplit('/', 1)[0]
            for path, placement in self._placements.items()
                if placement.kind == 'extra'
        }  # fmt: skip
        paths = {f'{folder}/.nomedia' for folder in folders}
        return {path: '' for path in sorted(paths - self._kept_paths)}

    @property
    def _videos(self) -> list[str]:
        """The old paths of the video files, in order."""
        return sorted(
            path
            for path, placement in self._placements.items()
                if placement.kind in VIDEO_KINDS
        )  # fmt: skip

    def _folder_ruling(self, path: str) -> str:
        """Return the ruling that holds back every file beside a new file.

        A new file waits when the files of its folder all wait for the
        same ruling, because that ruling can change the folder.
        """
        folder = path.rpartition('/')[0]
        rulings = {
            self._rulings_of.get(old, '')
            for old, new in self._targets.items()
                if new.startswith(f'{folder}/')
        }  # fmt: skip
        return rulings.pop() if len(rulings) == 1 else ''

    def _overruled(self, path: str) -> bool:
        """Return whether the CRC32 test clears a suspect file."""
        suspect = self._damage.reasons.get(path) == 'suspect'
        return suspect and self._crc32.results.get(path) == 'ok'

    def _target(self, path: str, placement: Placement) -> str:
        """Return the new path of one file that is not a subtitle."""
        rule = self._rules[path]
        kind = placement.kind
        if path in self._mislabelled_copies:
            raise ValueError(
                f'kept copy without its label: {path}; keep rule label '
                f"'{rule.label}'"
            )
        if path in self._reused_labels:
            raise ValueError(
                f'copy with the label of a kept copy: {path}; kept copy '
                f'{self._label_holders(path)}'
            )
        if path in self._unlabelled_copies:
            raise ValueError(f'copy without a label: {path}')
        if kind == 'delete':
            return ''
        if kind == 'keep':
            return self._kept_target(path)
        if kind in ('remove', 'readme'):
            return self._removed_path(path)
        if (
            kind == 'episode'
            and placement.season is None
            and placement.episode is not None
        ):
            raise ValueError(
                f'episode {placement.episode} without a season: {path}; '
                f"rule '{rule.match.pattern}'; give it a copy of that rule "
                'that matches it alone and sets season, or a rule with '
                "action = 'keep' or 'remove', above each rule that fits it"
            )
        if kind == 'episode' and None in (placement.season, placement.episode):
            raise ValueError(
                f'episode without a number: {path}; rule '
                f"'{rule.match.pattern}'; give it a copy of that rule that "
                'matches it alone and sets season and episode, or a rule with '
                "action = 'keep' or 'remove', above each rule that fits it"
            )
        if kind == 'extra' and not rule.show:
            return extra_path(
                Layout('movies', rule.collection).folder, placement
            )
        if kind in ('episode', 'extra'):
            label = self._provisional_labels.get(path, rule.label)
            lead, part_3d = _split_3d(label)
            new = self._shows[rule.show].path(placement, lead, part_3d)
            if kind == 'extra':
                return new
            if part_3d and not placement.title:
                raise ValueError(
                    f'3D copy of an episode without a title: {path}'
                )
            if is_3d_label(f'.{label}') and count_3d_parts(placement.title):
                raise ValueError(
                    '3D copy of an episode with a 3D part in its title: '
                    f'{path}: set the key title in the rule'
                )
            if placement.title_holds_label:
                raise ValueError(
                    'episode name that holds the label of its rule: '
                    f'{path}: set the key title in the rule'
                )
            if placement.title_holds_code:
                raise ValueError(
                    'episode title that holds an episode code: '
                    f'{path}: set the key title in the rule'
                )
            _, read = episodes(new)
            if any(sub_episode for _, _, sub_episode in read):
                name = new.rpartition('/')[2]
                raise ValueError(
                    'episode name that Kodi reads as a sub-episode in the '
                    f'rule {rule.match.pattern!r}: {name}'
                )
            return new
        if kind == 'movie':
            return Film(rule).path(placement.extension)
        if kind == 'tvshow':
            return Layout.of(_rule_folder(rule)).show_nfo
        if kind == 'artwork' and rule.show and placement.show_artwork_path:
            return f'{_rule_folder(rule)}/{placement.show_artwork_path}'
        if kind == 'artwork':
            return _artwork_target(path, rule, placement.extension)
        return other_target(path, rule, placement.extension)

    @cached_property
    def _library_shows(self) -> dict[str, Show]:
        """The layout of each show folder, by its library folder."""
        return {
            Layout('shows', name).folder: show
            for name, show in self._shows.items()
        }

    @cached_property
    def _mislabelled_copies(self) -> frozenset[str]:
        """The old paths of the kept episode files whose rule declares a
        label that the name does not hold (`_holds_label`).

        A kept episode file is a kept video with a number in a show folder,
        outside its extras. A name whose title starts or ends with the
        label word also holds the label, because the rule declares it.
        """
        return frozenset(
            path
            for media in self._media.values()
            for path in media.mislabelled
        )  # fmt: skip

    @cached_property
    def _reused_labels(self) -> frozenset[str]:
        """The old paths of the placed copies of the ruled cases whose label
        a kept copy of one of their episodes holds."""
        return frozenset(
            path
            for path, case in self._copy_cases.items()
                if case in self._ruled_ids
                and self._label_holders(path)
        )  # fmt: skip

    def _label_holders(self, path: str) -> str:
        """Return the kept copies that hold the label of the placed copy at
        `path` for one of its episodes, in sorted order and joined by a
        comma."""
        copy = self._copies[path]
        media = self._media[copy.show]
        holders = {
            holder
            for code in copy.codes
            for holder in media.kept_holders(code, copy.label)
        }  # fmt: skip
        return ', '.join(sorted(holders))

    @cached_property
    def _unlabelled_copies(self) -> frozenset[str]:
        """The old paths of the unlabelled copies of the ruled cases.

        A copy of a ruled case is a placed copy of the case, or a kept
        episode file that holds an episode of a placed copy of the case. A
        kept copy counts as one without a label unless its rule declares
        the label, because a label and a title word have the same form. A
        copy does not count when each other copy of its episodes has a
        label that `stands_beside_plain` passes.
        """
        return frozenset(
            path
            for path, copy in self._copies.items()
                if not self._ruled_episodes.isdisjoint(
                    (copy.show, code) for code in copy.codes
                )
                and path not in self._open_copies
                and not copy.label
                and not self._beside_labelled_copies(path)
        )  # fmt: skip

    def _beside_labelled_copies(self, path: str) -> bool:
        """Return whether each other copy of the episodes of an episode
        file has a label that `stands_beside_plain` passes. The caller
        passes a copy of a ruled case, so another copy exists."""
        copy = self._copies[path]
        by_code = self._media[copy.show].by_code
        labels = [
            other.label
            for code in copy.codes
            for other in by_code[code]
                if other.source != path
        ]  # fmt: skip
        return all(stands_beside_plain(f'.{label}') for label in labels)

    def _removed_path(self, path: str) -> str:
        """Return the new path of a file that moves to `_removed`: its old
        path under that folder, or, when a listed file takes that path, the
        first number before the extension that no other path takes."""
        name = PurePosixPath(REMOVED, path)
        if str(name).casefold() not in self._taken:
            return str(name)
        numbered = (
            str(name.with_stem(f'{name.stem}.{number}')) for number in count(2)
        )
        return next(
            target
            for target in numbered
                if target.casefold() not in self._reserved
        )  # fmt: skip

    @cached_property
    def _provisional_labels(self) -> dict[str, str]:
        """The provisional label of each copy of an open case whose rule
        does not hold a label: copy1, copy2, and so on, in old path order among
        the copies of the case."""
        labels = {}
        numbers: Counter[str] = Counter()
        for path, case in sorted(self._open_copies.items()):
            if not self._rules[path].label:
                numbers[case] += 1
                labels[path] = f'copy{numbers[case]}'
        return labels

    @cached_property
    def _ruled_episodes(self) -> frozenset[tuple[str, str]]:
        """The show folder and the code of each episode of each placed copy
        of a ruled case."""
        return frozenset(
            (self._copies[path].show, code)
            for path, case in self._copy_cases.items()
                if case in self._ruled_ids
            for code in self._copies[path].codes
        )  # fmt: skip

    @cached_property
    def _taken(self) -> frozenset[str]:
        """The paths under `_removed` that listed files hold, with case
        folded."""
        return removed_files(self._listing.files)

    @cached_property
    def _reserved(self) -> frozenset[str]:
        """The paths under `_removed` that listed files hold or that
        moved-out files take by their own name, with case folded."""
        return self._taken | frozenset(
            f'{REMOVED}{path}'.casefold()
            for path, placement in self._placements.items()
                if placement.kind in ('remove', 'readme')
        )  # fmt: skip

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
        crc32, verified, crc32_verified = self._crc32_of(path)
        return InfoItem(
            target.rsplit('/', 1)[-1],
            code,
            self._attributes[path],
            crc32,
            verified,
            place.sub,
            count,
            copy=path in self._copy_cases,
            unkeyed=path in self._unkeyed,
            moved=path in self._moved,
            in_film_folder=(
                placement.kind == 'episode' and placement.film_folder != ''
            ),
            width=width,
            crc32_verified=crc32_verified,
            crc32_carried=self._carries_crc32(path),
            crc32_failed=self._fails_crc32(path),
        )

    def _crc32_of(self, path: str) -> tuple[str, bool, str]:
        """Return the CRC32 value of one video, whether it passed the test
        of this run, and the date of the test of an old value.

        A value of the names that the CRC32 table tests comes first, then
        the old value with its date, then a value of the names. A passed
        test of a name without a value gives the old value the date of
        this run.
        """
        value = self._placements[path].crc32
        result = self._crc32.results.get(path)
        old = self._carried_crc32.get(path)
        if old and not value and result == 'ok':
            return old[0], True, ''
        if old and not (value and result):
            return old[0], False, old[1]
        return value, result == 'ok', ''

    @cached_property
    def _carried_crc32(self) -> dict[str, tuple[str, str]]:
        """The CRC32 value of the old entry of each video and the date of
        its test in the old file, by the old path of the video. A video
        that does not own the key of its name (`_owns`) takes none."""
        pairs = {}
        for path, info in self._old_video_infos.items():
            name = path.rpartition('/')[2]
            if name in info.crc32 and self._owns(path):
                pairs[path] = (info.crc32[name], self._old_date(path, info))
        return pairs

    def _old_date(self, path: str, info: InfoText) -> str:
        """Return the date of the CRC32 test in the old INFO.yaml of one
        video, or ''.

        Raises
        ------
        ValueError
            The date is not a date of the calendar.
        """
        if info.verified_on:
            try:
                date.fromisoformat(info.verified_on)
            except ValueError:
                info_path = Layout.of(self._tree.place(path).folder).info
                raise ValueError(
                    f'crc32_verified {escaped(info.verified_on)} of '
                    f'{escaped(info_path)}: no date of the calendar; correct '
                    'the line in the old file and its copy'
                ) from None
        return info.verified_on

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
    def _unkeyed(self) -> frozenset[str]:
        """The old paths of the videos that stay in their library folder
        under no key of their own in its old INFO.yaml with kept entries."""
        unkeyed = set()
        for path in self._videos:
            folder = self._tree.place(path).folder
            info = self._kept_infos.get(folder)
            stays = folder == self._tree.place(self._targets[path]).folder
            if stays and info and path.rpartition('/')[2] not in info.entries:
                unkeyed.add(path)
        return frozenset(unkeyed)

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

    def _attributes_of(self, path: str) -> dict[str, str]:
        """Return the INFO.yaml attributes of one video.

        A rule key sets an attribute first, then a row of the streams or a
        damage record, then the old entry of the video, then a tag of its
        names.
        """
        facts = self._placements[path].facts
        stream = self._streams.row(path)
        readable = stream is not None and bool(stream.container)
        recorded = path in self._damage.reasons
        rule = self._rules[path]
        old = self._old_entries.get(path, {})
        values = {}
        for name in ATTRIBUTES:
            if getattr(rule, name, None) is not None:
                values[name] = str(facts[name])
            elif name == 'damaged' and recorded:
                values[name] = self._damage_of.get(path, '')
            elif name == 'damaged' and path in self._carried_suspects:
                values[name] = ''
            elif name in STREAM_ATTRIBUTES and readable:
                values[name] = getattr(stream, name)
            else:
                values[name] = old.get(name) or str(facts.get(name, ''))
        return values

    @cached_property
    def _carried_suspects(self) -> frozenset[str]:
        """The old paths of the videos without a damage record whose old
        entry holds `damaged: suspect` and that pass the CRC32 test of this
        run."""
        return frozenset(
            path
            for path, entry in self._old_entries.items()
                if entry.get('damaged') == 'suspect'
                and path not in self._damage.reasons
                and self._crc32.results.get(path) == 'ok'
        )  # fmt: skip

    @cached_property
    def _old_entries(self) -> dict[str, dict[str, str]]:
        """The attributes of the old entry of each video (`_old_key`), by
        the old path of the video.

        Raises
        ------
        ValueError
            An old entry holds a key that a new entry cannot hold.
            An old value is longer than `VALUE_LIMIT`.
        """
        entries = {}
        for path, info in self._old_video_infos.items():
            key = self._old_key(path, info)
            if key is not None:
                attributes = info.attributes[key]
                unknown = sorted(attributes.keys() - ATTRIBUTES)
                long = sorted(
                    key
                    for key, value in attributes.items()
                        if len(value) > VALUE_LIMIT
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
                            'out of the old file and its copy'
                        )
                    raise ValueError(
                        f'{escaped(long[0])} of {name} in {info_path} over '
                        f'{VALUE_LIMIT} characters: shorten the line in the '
                        'old file and its copy'
                    )
                entries[path] = attributes
        return entries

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
            if folder in self._old_infos and path not in self._carried:
                infos[path] = self._old_infos[folder]
        return infos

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

    @cached_property
    def _old_keys(self) -> dict[str, frozenset[str]]:
        """The keys under `files` and `crc32` of each old INFO.yaml outside
        its kept entries, by the folder of that file."""
        keys = {}
        for folder, info in self._old_infos.items():
            names = {*info.entries, *info.crc32}
            kept = self._kept_entries.get(folder, {})
            keys[folder] = frozenset(names - kept.keys())
        return keys

    def _old_key(self, path: str, info: InfoText) -> str | None:
        """Return the key of the old entry of one video in its old
        INFO.yaml, or None: its old file name when the video owns that key
        (`_owns`), else the key of one of its episode codes, of a range of
        its episodes, or of its folder (`entry_key`). A key that the folder
        keeps gives None: its entry stands as it is."""
        name = path.rpartition('/')[2]
        if self._owns(path) and name in info.attributes:
            key = name
        else:
            key = entry_key(info.attributes, self._old_item(path))
        kept = self._kept_entries.get(self._tree.place(path).folder, {})
        return None if key in kept else key

    def _old_item(self, path: str) -> InfoItem:
        """Return the INFO.yaml item of one video at its old path: its old
        file name, the code and the count of an episode by its old file
        name, its old sub-folder, and whether it is a copy. The keys of
        the old file number the episodes as the old names do."""
        name = path.rpartition('/')[2]
        episode = self._placements[path].kind == 'episode'
        codes = EpisodeName(name).codes if episode else []
        return InfoItem(
            name,
            codes[0] if codes else None,
            {},
            '',
            False,
            self._tree.place(path).sub,
            codes[-1][1] - codes[0][1] + 1 if codes else 1,
            copy=path in self._copy_cases,
        )

    def _readme(self, paths: list[str]) -> str:
        """Return one README.md text from the release notes at `paths`."""
        texts = [_clean_text(self._read_text(path)) for path in paths]
        if len(paths) > 1:
            texts = [
                f'# {_source_name(path)}\n\n{text}'
                for path, text in zip(paths, texts)
            ]
        return '\n'.join(texts)

    def _video_of(self, path: str) -> str:
        """Return the video of a subtitle or of a movie `.nfo` file.

        A file whose folder holds no video takes the kept video that fits
        its rule. When no listed video lies in the folder, a video that the
        plan places in the film folder of its rule also counts. A subtitle
        takes a video of the folder above when its rule has
        `subtitle_folder` and a show or a film, and its path has no `Subs`
        or `Subtitles` part. The rule of that video names the same show and
        film.

        Raises
        ------
        ValueError
            No video matches the file.
        """
        parts = path.split('/')
        subtitle_indexes = [
            index
            for index, part in enumerate(parts[:-1])
                if part.lower() in SUBTITLE_FOLDERS
        ]  # fmt: skip
        in_subs = bool(subtitle_indexes)
        rule = self._rules[path]
        by_episode = (
            not in_subs
            and bool(rule and rule.subtitle_folder)
            and bool(rule.show or rule.movie)
            and self._placements[path].kind == 'subtitle'
        )
        if by_episode:
            subtitle_indexes.append(len(parts) - 2)
        stem = parts[-1].rsplit('.', 1)[0]
        key = ''
        if subtitle_indexes:
            index = subtitle_indexes[-1]
            base = '/'.join(parts[:index])
            key = parts[index + 1] if index + 2 < len(parts) else ''
        else:
            base = '/'.join(parts[:-1])
        videos = [
            video
            for video in self._videos
                if video.rpartition('/')[0] == base
        ]  # fmt: skip
        if by_episode:
            videos = [
                video
                for video in videos
                    if self._rules[video]
                    and self._rules[video].show == rule.show
                    and self._rules[video].movie == rule.movie
            ]  # fmt: skip
        placed = base not in self._video_folders
        found = (
            _matching_video(videos, stem, key, in_subs, by_episode)
            if videos
            else self._rule_video(path, placed=placed)
        )
        if found:
            return found
        if path.lower().endswith('.nfo'):
            raise ValueError(
                f'.nfo file without a video: {path}; give it a rule with '
                "action = 'keep' (it stays at its path) or 'remove' "
                '(it moves under _removed/) above each rule that fits it'
            )
        candidates = [] if videos else sorted(self._rule_videos(path, placed))
        suffix = (
            'videos that match it: ' + ', '.join(candidates)
            if candidates
            else 'no video matches it'
        )
        raise ValueError(f'subtitle without a video: {path}; {suffix}')

    def _rule_video(self, path: str, placed: bool = False) -> str:
        """Return the one video, placed or kept, of the film folder or the
        show of the rule of a file, or ''.

        With `placed`, a video that the plan places in the film folder of a
        rule with `movie` also counts. Under a rule without `label`, two or
        more videos give the plain copy that `_plain_copy` finds.
        """
        rule = self._rules[path]
        candidates = self._rule_videos(path, placed)
        if len(candidates) == 1:
            return candidates[0]
        if len(candidates) > 1 and rule and not rule.label:
            return self._plain_copy(rule, candidates)
        return ''

    def _rule_videos(self, path: str, placed: bool) -> list[str]:
        """Return the videos, placed or kept, of the film folder or the
        show of the rule of a file: the candidates of `_rule_video`."""
        rule = self._rules[path]
        if rule and rule.movie:
            film = Film(rule)
            stem = film.stem
            media = self._film_media.get(film.folder)
            return [
                copy.source
                for copy in (media.videos if media else [])
                    if placed or copy.kept
                    if not rule.label or PurePosixPath(copy.new).stem == stem
            ]  # fmt: skip
        if rule and rule.show:
            code = self._episode_code(path)
            if None in code:
                return []
            media = self._media.get(rule.show)
            return media.kept_episode(code) if media else []
        return []

    def _plain_copy(self, rule: Rule, copies: list[str]) -> str:
        """Return the one copy of `copies` without a label, when the label of
        each other copy passes `stands_beside_plain`, or ''.

        A copy of a film takes the end of its new stem after the movie as
        its label. A kept copy of an episode takes the label of its rule.
        Each other copy counts only when its new stem is the new stem of the
        plain copy with its label after it (`_labelled`).
        """
        stems = [
            PurePosixPath(self._video_targets[copy]).stem for copy in copies
        ]
        if rule.movie:
            labels = [Film(rule).label_of(stem) for stem in stems]
        else:
            labels = [self._rules[copy].label for copy in copies]
        plain_stems = [
            stem
            for stem, label in zip(stems, labels, strict=True)
                if not label
        ]  # fmt: skip
        named = len(plain_stems) == 1 and all(
            stem == _labelled(plain_stems[0], label)
            for stem, label in zip(stems, labels, strict=True)
        )
        beside = all(
            stands_beside_plain(f'.{label}')
            for label in labels
                if label
        )  # fmt: skip
        return copies[stems.index(plain_stems[0])] if named and beside else ''

    @cached_property
    def _planned(self) -> LibraryTree:
        """The tree of the library after the plan: each planned file at its
        new path, apart from the followers, which take their names from
        their video. The members of `plan` do not read it."""
        return self._tree.with_targets(self._video_targets)

    @cached_property
    def _video_folders(self) -> frozenset[str]:
        """The old folder of each listed video."""
        return frozenset(
            video.rpartition('/')[0] for video in self._listed_videos
        )

    @cached_property
    def _kept_videos(self) -> dict[str, list[str]]:
        """The kept videos, by the show or movie folder of each."""
        kept: dict[str, list[str]] = {}
        for path, placement in self._placements.items():
            if placement.kind == 'keep' and placement.extension in VIDEOS:
                kept.setdefault(self._tree.place(path).folder, []).append(path)
        return kept

    def _episode_code(self, path: str) -> tuple[int | None, int | None]:
        """Return the season and the episode number of a listed file."""
        placement = self._placements[path]
        return placement.season, placement.episode

    def _ruling(self, key: str) -> Ruling:
        """Return the ruling of one id, from the catalog or the tool."""
        if key in self._catalog.rulings:
            return self._catalog.rulings[key]
        prefix = key.partition('-')[0]
        base = prefix if prefix in ('subtitles', 'labels', 'copies') else key
        return AUTO_RULINGS[base]._replace(id=key)


def _target_of(pair: tuple[str, InfoItem]) -> str:
    """Return the sort key of an INFO.yaml item: its new path alone."""
    return pair[0]


def _clashes(
    first: tuple[str | None, ...], second: tuple[str | None, ...]
) -> bool:
    """Return whether two sets of film keys give two values to one key. A
    key of None takes any value."""
    return any(
        one is not None and two is not None and one != two
        for one, two in zip(first, second)
    )


def _two_film_sets(
    folder: str,
    first: tuple[str, tuple[str | None, ...]],
    second: tuple[str, tuple[str | None, ...]],
) -> ValueError:
    """Return the error of two sets of show, collection and order for the
    new INFO.yaml of one folder: each set with the old path of its film."""
    texts = sorted(
        f'{_film_set(keys)} of {escaped(path[:VALUE_LIMIT])}'
        for path, keys in (first, second)
    )
    return ValueError(
        'two sets of show, collection, order for '
        f'{escaped(Layout.of(folder).info)}: {"; ".join(texts)}; correct the '
        'old files or the rules'
    )


def _film_set(keys: tuple[str | None, ...]) -> str:
    """Return the show, the collection, and the order of a new INFO.yaml
    for a message: none for an empty or open value."""
    return ', '.join(
        escaped((key or '')[:VALUE_LIMIT]) or 'none' for key in keys
    )


def _merged_set(
    films: list[tuple[str, tuple[str | None, ...]]],
) -> tuple[str, str, str]:
    """Return the show, the collection, and the order of the new INFO.yaml
    of one folder from the sets of its films: the value that a film gives
    to each key, else an empty value."""
    show, collection, order = (
        next(filter(None, values), '')
        for values in zip(*(keys for _, keys in films))
    )
    return show, collection, order


def _covered_error(
    names: list[str], keys: dict[str, set[str]], word: str
) -> ValueError:
    """Return the stop for new files that kept keys cover: the names, then
    the keys of each library folder after the word of their section."""
    listed = ', '.join(names)
    parts = '; '.join(
        f'folder {folder}: {word} {", ".join(sorted(keys[folder]))}'
        for folder in sorted(keys)
    )
    return ValueError(f'kept entries cover new files: {listed}; {parts}')


def _deepest_first(folder: str) -> tuple[int, str]:
    """Return the sort key that puts inner folders first."""
    return -folder.count('/'), folder


def emptied_folders(folders: list[str], new_paths: list[str]) -> set[str]:
    """Return the listed `folders` that a plan with `new_paths` empties."""
    new_folders = {
        folder
        for path in new_paths
        for folder in folders_of(path)
    }  # fmt: skip
    return {
        folder
        for folder in folders
            if folder not in new_folders
            and not in_removed(folder)
    }  # fmt: skip


def folders_of(path: str) -> list[str]:
    """Return the folders of a relative path, from the top down."""
    parts = path.split('/')[:-1]
    return ['/'.join(parts[:end]) for end in range(1, len(parts) + 1)]


def resolves_inside(folder: Path, path: str) -> bool:
    """Return whether a relative path resolves under a folder, after each
    link of both resolves.

    Parameters
    ----------
    folder
        The folder that must hold the path.
    path
        A path relative to `folder`.

    Returns
    -------
    bool
        Whether `path` resolves to a path under `folder`.
    """
    base = folder.resolve()
    return (folder / path).resolve().is_relative_to(base)


def removed_files(files: list[ListedFile]) -> frozenset[str]:
    """Return the paths of the listed `files` under `_removed`, with case
    folded."""
    return frozenset(
        listed.path.casefold()
        for listed in files
            if in_removed(listed.path)
    )  # fmt: skip


def _rule_folder(rule: Rule) -> str:
    """Return the library folder that a rule targets."""
    if rule.movie:
        return Film(rule).folder
    if rule.show:
        return Layout('shows', rule.show).folder
    return rule.other


def _readme_path(folder: str) -> str:
    """Return the path of the README.md that `plan` writes in `folder`."""
    return f'{folder}/README.md'


def _kodi_roots(rule: Rule, path: str) -> tuple[str, ...]:
    """Return the root elements of a Kodi `.nfo` file at `path` under
    `rule`: `movie` and `episodedetails` under a rule with `movie`; under
    a rule with `show`, `tvshow` for `tvshow.nfo` in any case and
    `episodedetails` for another name; or none under another rule."""
    if rule.movie:
        return ('movie', 'episodedetails')
    if not rule.show:
        return ()
    if path.rpartition('/')[2].lower() == SHOW_NFO:
        return ('tvshow',)
    return ('episodedetails',)


def _sets_subtitle_key(rule: Rule | None) -> bool:
    """Return whether a rule sets `language`, `region`, `role` or
    `tagless`."""
    if rule is None:
        return False
    return rule.role is not None or bool(
        rule.language or rule.region or rule.tagless
    )


def _labelled(stem: str, label: str) -> str:
    """Return `stem` with the label of its copy after it, if any."""
    return f'{stem}.{label}' if label else stem


def _artwork_target(path: str, rule: Rule, extension: str) -> str:
    """Return the new path of one artwork file of a movie, or of one actor
    image of a show."""
    name = path.rsplit('/', 1)[-1]
    if '/.actors/' in f'/{path}':
        return f'{_rule_folder(rule)}/.actors/{name}'
    return Film(rule).picture_path(path, extension)


def _holds_label(path: str, label: str) -> bool:
    """Return whether the file name of `path` holds `label` as its last
    words or directly after its episode code. A label with a 3D part also
    counts when its lead follows the code and its 3D part ends the name.
    The function reads only a name with an episode code in the lower-case
    form that `Show.path` writes."""
    stem = PurePosixPath(path).stem
    lead, part_3d = _split_3d(label)
    head = stem.removesuffix(f'.{part_3d}')
    return (
        (stem.endswith(f'.{label}') and follows_code(stem, ''))
        or follows_code(stem, label)
        or (part_3d != '' and head != stem and follows_code(head, lead))
    )


def _split_3d(label: str) -> tuple[str, str]:
    """Return the lead of `label` and its 3D part (`LABEL_3D_PART`), or
    `label` and an empty 3D part when no 3D part in the order
    `3d.<layout>` ends `label`."""
    words = LABEL_3D_PART.fullmatch(f'.{label}')
    if words is None or words[2] is None:
        return label, ''
    return words[1].removeprefix('.'), words[2]


def count_3d_parts(name: str) -> int:
    """Return the number of 3D parts in `name`.

    Parameters
    ----------
    name
        Words joined by dots, such as the name of a file or a title.

    Returns
    -------
    int
        The number of words `3d` with a layout word of `LAYOUT_WORDS`
        directly after them, or, in the old order, directly before them.
    """
    words = ['', *name.split('.'), '']
    return sum(
        word == '3d' and (before in LAYOUT_WORDS or after in LAYOUT_WORDS)
        for before, word, after in zip(words, words[1:], words[2:])
    )


def stands_beside_plain(label: str) -> bool:
    """Return whether a labelled copy may stand beside the plain copy.

    A 3D label passes. Kodi pairs a subtitle with each video whose stem
    starts its name, so the first word of another label must not be or
    start a subtitle tag.

    Parameters
    ----------
    label
        The end of the stem of the labelled copy after the plain stem: a
        dot and the label.

    Returns
    -------
    bool
        True when `label` is a 3D label (`is_3d_label`), such as `.sbs.3d`
        or `.ja.3d.hsbs`, or when `label` is a dot and a label,
        its first word has 2 characters or more, such as `.extended`, and
        `TOOL_TAGS` does not read that word as a tag.
    """
    words = _LABEL_WORDS.fullmatch(label)
    return is_3d_label(label) or (
        words is not None and TOOL_TAGS.fullmatch(words[1]) is None
    )


def is_3d_label(label: str) -> bool:
    """Return whether `label` is a 3D label.

    Parameters
    ----------
    label
        A label with the dot that joins it to a stem.

    Returns
    -------
    bool
        True when `label` ends in its 3D part (`LABEL_3D_PART`), such as
        `.ja.3d.hsbs` or `.sbs.3d`, or is a 3D label in the old order with
        an over-under word (`_LABEL_3D`), such as `.ou.3d`.
    """
    return (
        _LABEL_3D.fullmatch(label) is not None
        or LABEL_3D_PART.fullmatch(label) is not None
    )


def _matching_video(
    videos: list[str], stem: str, key: str, in_subs: bool, by_episode: bool
) -> str:
    """Return the video whose name matches a subtitle, or ''.

    With `by_episode`, a subtitle stem that starts with no video stem takes
    the video of the episode that it names.
    """
    stems = {
        video.rsplit('/', 1)[-1].rsplit('.', 1)[0]: video for video in videos
    }
    if key in stems:
        return stems[key]
    if key:
        return _same_episode(stems, ReleaseName(key))
    if len(videos) == 1 and (in_subs or LANGUAGE_NAME.fullmatch(stem)):
        return videos[0]
    prefixes = [
        name
        for name in stems
            if starts_with_stem(stem, name)
    ]  # fmt: skip
    if prefixes:
        return stems[max(prefixes, key=len)]
    return _same_episode(stems, ReleaseName(stem)) if by_episode else ''


def _same_episode(stems: dict[str, str], wanted: ReleaseName) -> str:
    """Return the video of the episode that `wanted` names, or ''."""
    if wanted.episode is None:
        return ''
    for name, video in stems.items():
        found = ReleaseName(name)
        same = found.season, found.episode
        if same == (wanted.season, wanted.episode):
            return video
    return ''


def starts_with_stem(stem: str, name: str) -> bool:
    """Whether `stem` is `name`, alone or then a dot or subtitle tags."""
    if not stem.startswith(name):
        return False
    tail = stem.removeprefix(name)
    return tail == '' or tail.startswith('.') or bool(subtitle_tags(tail))


def _source_name(path: str) -> str:
    """Return the folder name of a release note, or its own name at root."""
    parts = path.split('/')
    return parts[-2] if len(parts) > 1 else parts[-1]


def _clean_text(text: str) -> str:
    """Return release notes with plain line ends, no trailing space, and
    each line in the form that `escaped` gives."""
    plain = text.lstrip('﻿').replace('\r\n', '\n').replace('\r', '\n')
    lines = TRAILING_SPACE.sub('', plain).strip('\n').split('\n')
    return '\n'.join(map(escaped, lines)) + '\n'

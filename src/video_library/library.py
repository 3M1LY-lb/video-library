"""The plan for a whole drive: where each file goes, and what is new."""

import re
from collections import Counter
from collections.abc import Collection, Iterable
from errno import ELOOP
from functools import cached_property
from itertools import count, filterfalse, permutations
from operator import attrgetter
from pathlib import Path, PurePosixPath
from typing import NamedTuple, Protocol

from .carryover import Carryover
from .catalog import (
    ENCODINGS,
    LABEL_3D_PART,
    LAYOUT,
    LAYOUT_WORDS,
    OVER_UNDER_WORDS,
    Catalog,
    CollectionTable,
    Rule,
    Ruling,
)
from .controls import escaped, quoted_if_needed, visible
from .copy_label import CopyLabel
from .files import BYTE_ORDER_MARKS, decoded, missing_copy
from .film import Film
from .health import Crc32Table, DamageRecord
from .info import KEY_COUNT, OLD_FILES, first_of, shown_key
from .kodi import clean_title, holds_sub_episode
from .listing import DriveListing, ListedFile
from .names import NAME, symbol_note
from .nfo import NFO_LIMIT, FilmNfo, NfoText, NfoValues
from .parts import PartMark, PartSet
from .paths import (
    REMOVED,
    SHOW_NFO,
    VIDEOS,
    Layout,
    SubtitlePath,
    in_removed,
    is_video,
    lies_in_extras,
    read_path,
)
from .placement import (
    ACTOR_IMAGES,
    ADVERT,
    LANGUAGE_NAME,
    TEXT_SUBTITLES,
    TOOL_TAGS,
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
from .renewal import InfoRenewal
from .streams import StreamTable
from .tree import LibraryTree

VIDEO_KINDS = frozenset(('episode', 'extra', 'movie', 'other'))
# The kinds of an image that takes the new stem of its video.
IMAGE_FOLLOWERS = frozenset(('thumb', 'image'))
# The end of the path of an image that keeps its letter case at its new path:
# a further fanart image, or a thumb with a capital letter in `-thumb`.
_KEPT_CASE = re.compile(
    r'(?:(?i:fanart[0-9]+)|-(?!thumb\.)(?i:thumb))\.[^./]+$'
)
# The stop of the listed files that no rule plans, with their paths.
_UNPLANNED_STOP = (
    'unplanned files: {}; give each an action rule above each rule that '
    'fits it'
)
# The stop of the README.md files of `Placement.left_readme`, with their
# paths.
_LEFT_README_STOP = (
    'README.md that does not follow its film, because its rule has no '
    'collection, or because its folder is a sub folder of a single film: {}; '
    "give each a rule with action = 'remove', or a rule with the movie of its "
    'film and readme = true, above each rule that fits it'
)
# The ways out for the old README.md files at the path of a new one.
_JOIN_WAYS = (
    "; give {} a rule with action = 'remove', or a copy of the rule of the "
    'new file with readme = true, which joins {} texts, above each rule '
    'that fits it'
)
# The ways out for images, or for old README.md files without a new one,
# that take one path.
_APART_WAYS = (
    "; give each of these files but 1 a rule with action = 'remove'{} above "
    'each rule that fits it'
)
_KEEP_WAY = ", or with action = 'keep' when its old path is not the new path,"
# The way out of a subtitle in a key folder beside copies.
_CASE_WAY = ', or give the case of the copies an outcome'
# A layout word in a form of a release name: an optional half word, such as
# the `half` of `half.sbs`, then the layout, in words joined by dots.
LAYOUT_FORM = re.compile(rf'(?<![^.]){LAYOUT}')
# The `3d` that a name joins to a layout word, such as `3dsbs`.
_JOINED_3D = re.compile(rf'(?<![^.])3d(?={LAYOUT})')
# A half word before a full layout word that is also a word of titles.
_TITLE_HALF = re.compile(r'(?<![^.])h(?:alf)?\.(?=(?:tab|ou)(?![^.]))')
_HALF_WORDS = frozenset(('hsbs', 'htab'))
# A 3D label in the old order with an over-under word, such as `.ou.3d`,
# with the dot that joins it to a stem. `LABEL_3D_PART` reads the old
# order with a layout word.
_LABEL_3D = re.compile(rf'(?:\.[^.]+)*\.(?:{"|".join(OVER_UNDER_WORDS)})\.3d')
# A label with the dot that joins it to a stem. Group 1 holds its first
# word, of 2 characters or more.
_LABEL_WORDS = re.compile(r'(\.[^.]{2,})(?:\.[^.]+)*')
_SUBTITLE_NUMBERS = range(1, 100)
# The most bytes that the plan reads of the text copy of a subtitle.
SUBTITLE_START = 4096
ACTIONS = {
    'delete': 'delete',
    'remove': 'remove',
    'readme': 'remove',
    'keep': 'keep',
}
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
            'gives none. Until a rule settles the case, the plan rows hold '
            'option a.'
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
            'hold no readable stream. Until a rule settles the case, the '
            'plan rows hold option a.'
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
            'a row of its own with the same episode number. Until a rule '
            'settles the case, the plan rows keep all files, and a copy '
            'without a label can take a provisional label, such as copy1.'
        ),
        options=(
            (
                'a: keep one file, and move the others to _removed by a '
                'remove rule.'
            ),
            (
                'b: keep all files. Give the rule of each file a label, '
                'apart from 1 file that may stand plain beside the others, '
                'and rule this case in the catalog. tidy writes the 3D '
                'label of an old name by itself. The words of a label '
                'stand after the title, and the 3D part of the label ends '
                'the file name. If the files are the parts of 1 episode, '
                'give each rule the key part in place of a label, and no '
                'case opens.'
            ),
        ),
        recommendation='b, because it keeps every file.',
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

    def __call__(
        self,
        path: str,
        limit: int = NFO_LIMIT,
        size: int | None = None,
        *,
        cut: bool = False,
        encoding: str = 'utf-8',
        errors: str = 'replace',
    ) -> str: ...


class _ReleaseNote(NamedTuple):
    """The text of a release note, and its fault: `bytes` when a byte does
    not decode, `mark` when that byte follows a byte order mark, or ''."""

    text: str
    fault: str = ''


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
            More than one row takes one new path, `check` refuses the
            parts of a film or an episode, the rule of a file names another
            part than its video, a `keep` rule holds a file whose
            video takes a new name, the new name of an episode copy starts
            the new name of another copy, or `check` refuses the new names
            of two copies of one film.
        """
        if self._shared_problems:
            raise ValueError('; '.join(self._shared_problems))
        if self._part_problems:
            raise ValueError('; '.join(self._part_problems))
        if self._stray_followers:
            raise ValueError(
                'file whose rule names another part than its video: '
                f'{first_of(self._stray_followers, KEY_COUNT)}; give each '
                'file a rule with the part of its video, or without the key '
                "part when the video is no part, or with action = 'remove', "
                'above each rule that fits it, or move the file beside the '
                'video of its part, then scan again'
            )
        if self._split_names:
            raise ValueError(
                'keep rule of a file whose video takes a new name: '
                f'{first_of(self._split_names, KEY_COUNT)}; take each of '
                'these rules out of the catalog, so that the file follows '
                'its video, or give the video a rule that keeps its name'
            )
        if self._prefix_copies:
            raise ValueError(
                'copy whose new name starts the new name of another copy of '
                f'its episode: {first_of(self._prefix_copies, KEY_COUNT)}; '
                'give the first file of each pair a rule that sets the keys '
                'show and label'
            )
        if self._tag_labels:
            raise ValueError(
                'film copy whose label reads as a subtitle tag: '
                f'{first_of(self._tag_labels, KEY_COUNT)}; give the first '
                'file of each pair a rule that sets the key movie and a key '
                'label that starts with a word of 4 letters or more'
            )
        if self._read_labels:
            raise ValueError(
                'film copy whose label changes the title or the year that '
                f'Kodi reads: {first_of(self._read_labels, KEY_COUNT)}; give '
                'each file of a pair a rule whose key movie ends in the '
                'year, and the first file of each pair a key label without a '
                'year'
            )
        if self._prefix_films:
            raise ValueError(
                'film copy whose new name starts the new name of another '
                f'copy: {first_of(self._prefix_films, KEY_COUNT)}; give each '
                'file of a pair a rule whose key movie ends in the year, and '
                'the first file of each pair a key label whose first word has '
                '4 letters or more; that label must not start another label '
                'of the film, and no other label may start it'
            )
        return self._rows

    @cached_property
    def created(self) -> dict[str, str]:
        """The text of each new file, by its library path."""
        return self._info_renewal.info_files | self._readmes | self._nomedia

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
        (`Carryover.suspects`): the old and the new path of each."""
        return self._info_renewal.cleared_suspects

    @cached_property
    def crc32_dates(self) -> list[tuple[str, str, dict[str, int]]]:
        """The path, the test date, and the count of the CRC32 values of
        each other test date of each new INFO.yaml that merges values of
        more than one date (`InfoFile.crc32_dates`)."""
        return self._info_renewal.crc32_dates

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
        name. Then one line for the subtitles that take `.ass` from their
        content, and one line for the ASS scripts that keep another
        extension. Then one line for the subtitles that the plan cannot
        read. Then one line for each folder where the plan renames kept
        files to the width of the folder. Then one line for the `.nfo` files
        without an XML root element that the plan removes. Then one line
        for the videos whose entry in a new INFO.yaml holds no value, for
        the old keys whose values the plan drops, and for the videos that do
        not take the values of their old key. Then
        one line for the new README.md files with a source that does not
        decode, and one line for those with a source that does not decode
        after its byte order mark. Then one line for the videos that take
        only the first code of their old name. Then one line for the late
        files that join a kept video. Then one line for the cases of
        `_settled_cases`. Then the lines for the rules whose `title`
        loses a sign in the new name."""
        return (
            [
                f'no Kodi .nfo file in {folder}: Kodi reads the folder name, '
                'with the order tag'
                for folder in sorted(self._film_folders - self._nfo_folders)
            ]
            + self._nfo_notes
            + self._language_notes
            + self._script_notes
            + self._reflow_notes
            + self._rootless_notes
            + self._valueless_notes
            + self._undecoded_notes
            + self._code_notes
            + self._late_notes
            + self._settled_notes
            + self._title_notes
        )

    @cached_property
    def web_text_note(self) -> str:
        """The note of the files of `_web_texts` with their count and the
        first of them, or an empty text without such a file."""
        if not self._web_texts:
            return ''
        return _web_text_note(len(self._web_texts), self._web_texts[0])

    @cached_property
    def _web_texts(self) -> list[str]:
        """The old path of each `.txt` file with a web address in its name
        that the plan removes, in the order of the rows."""
        return [
            row.old
            for row in self.rows
                if row.action == 'remove'
                and row.old.lower().endswith('.txt')
                and ADVERT.search(row.old.rpartition('/')[2])
        ]  # fmt: skip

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
        with the old path of each of the rows, what gave the row its new
        path, and the ways out of `_readme_ways` and `_image_ways`."""
        problems = []
        for path, rows in sorted(self._new_path_rows.items()):
            if len(rows) > 1:
                sources = sorted(map(self._source, rows))
                problems.append(
                    f'new path used {len(rows)} times: {escaped(path)}; '
                    f'{escaped(" and ".join(sources))}'
                    f'{self._readme_ways(rows)}{_image_ways(rows)}'
                )
        return problems

    def _readme_ways(self, rows: list[Row]) -> str:
        """Return the ways out for the `rows` of one new path, or an empty
        text when that path is not the path of a README.md."""
        if not rows[0].new.endswith('/README.md'):
            return ''
        # The create row has no old path.
        olds = [row.old for row in rows if row.old]
        if len(olds) == len(rows):
            moved = [row.old for row in rows if row.old != row.new]
            in_films = any(map(_in_collection_film, moved))
            return _APART_WAYS.format('' if in_films else _KEEP_WAY)
        if len(olds) == 1:
            return _JOIN_WAYS.format(escaped(olds[0]), 'both')
        return _JOIN_WAYS.format('each of these old files', 'all')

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
        videos = self._nfo_videos | self._thumb_videos | self._picture_videos
        if video := videos.get(row.old):
            return f'{row.old} by its video {video}'
        kept = ' kept' if row.action == 'keep' else ''
        rule = self._rules[row.old]
        by = f" by rule '{rule.match.pattern}'" if rule else ''
        return f'{row.old}{kept}{by}'

    @cached_property
    def _part_problems(self) -> list[str]:
        """The faults of the parts of a film or an episode, 1 time each. A
        video of 2 episodes is in 2 sets."""
        return list(
            dict.fromkeys(
                part_set.problem
                for part_set in self._film_part_sets + self._episode_part_sets
                    if part_set.problem
            )
        )  # fmt: skip

    @cached_property
    def _film_part_sets(self) -> list[PartSet]:
        """The new video names of each film folder, read as parts."""
        return [
            PartSet(folder, self._new_names(self._film_copies(folder)))
            for folder in self._film_media
        ]

    def _film_copies(self, folder: str) -> list[StagedCopy]:
        """Return the videos of a film folder, without the videos of the
        folders below it."""
        return [
            copy
            for copy in self._film_media[folder].videos
                if copy.folder == folder
        ]  # fmt: skip

    @cached_property
    def _episode_part_sets(self) -> list[PartSet]:
        """The new video names of each group of `_episode_groups`, read as
        parts."""
        return [
            PartSet(folder, self._new_names(copies), noun='an episode')
            for folder, copies in self._episode_groups
        ]

    @property
    def _episode_groups(self) -> list[tuple[str, list[StagedCopy]]]:
        """The copies of each episode in 1 folder, with that folder. The
        copies of an episode in 2 or more folders are also 1 group, with
        the show folder."""
        groups: list[tuple[str, list[StagedCopy]]] = []
        for show, media in self._media.items():
            for copies in media.by_code.values():
                folders: dict[str, list[StagedCopy]] = {}
                for copy in copies:
                    folders.setdefault(copy.folder, []).append(copy)
                groups.extend(folders.items())
                if len(folders) > 1:
                    groups.append((Layout('shows', show).folder, copies))
        return groups

    def _new_names(self, copies: list[StagedCopy]) -> list[str]:
        """Return the new name of each copy, or [] when no copy takes a new
        name that no open case holds back."""
        targets = {copy.source: self._targets[copy.source] for copy in copies}
        new = any(
            target != source and source not in self._rulings_of
            for source, target in targets.items()
        )
        names = [PurePosixPath(path).name for path in targets.values()]
        return names if new else []

    @cached_property
    def _stray_followers(self) -> list[str]:
        """Each file whose rule names another part of an episode than its
        video is, and that video, as a stop line shows them."""
        videos = self._nfo_videos | self._followed_videos
        return [
            self._stray_follower(path, video)
            for path, video in sorted(videos.items())
                if (rule := self._rules[path])
                and rule.show
                and rule.part not in (None, self._video_parts.get(video))
        ]  # fmt: skip

    def _stray_follower(self, path: str, video: str) -> str:
        """Return the file at `path`, the part of its rule, and its `video`,
        as a stop line shows them."""
        part = self._video_parts.get(video)
        found = f'part {part}' if part else 'no part'
        return (
            f'{quoted_if_needed(path)} with part = {self._rules[path].part} '
            f'beside {quoted_if_needed(video)}, which is {found}'
        )

    @cached_property
    def _split_names(self) -> list[str]:
        """Each file of `_split_files` and its video, as a stop line shows
        them."""
        return [
            f'{quoted_if_needed(path)} of {quoted_if_needed(video)}'
            for path, video in self._split_files.items()
        ]

    @cached_property
    def _split_files(self) -> dict[str, str]:
        """The video of each file that a `keep` rule parts from it, by the
        old path of the file, in order. A file of an extra is not here,
        because `tidy` writes a `keep` rule for a file of `extras/` that the
        plan cannot place."""
        return {
            path: video
            for path, rule in sorted(self._rules.items())
                if rule
                and rule.action == 'keep'
                and (video := self._renamed_videos.get(self._video_stem(path)))
                and self._placements[video].kind != 'extra'
                and self._follows(path, video)
        }  # fmt: skip

    @cached_property
    def _renamed_videos(self) -> dict[str, str]:
        """The first video of each old stem whose videos all take another
        stem, by that path without extension. A stem of a kept video is not
        here, because its kept files follow that video."""
        return {
            stem: videos[0]
            for stem, videos in self._videos_by_stem.items()
                if stem not in self._kept_stems
                and all(
                    self._video_targets[video].rsplit('.', 1)[0] != stem
                    for video in videos
                )
        }  # fmt: skip

    @cached_property
    def _prefix_copies(self) -> list[str]:
        """Each episode copy whose new name starts the new name of another
        copy of its episodes (`_starts_name`), and that copy, as a stop line
        shows them."""
        return [
            f'{quoted_if_needed(path)} beside {quoted_if_needed(other)}'
            for path, copy in self._copies.items()
            for other in self._code_sharers(copy)
                if self._starts_name(path, other)
        ]  # fmt: skip

    def _code_sharers(self, copy: StagedCopy) -> list[str]:
        """Return the old path of each copy of an episode of `copy`, with
        `copy` itself."""
        by_code = self._media[copy.show].by_code
        return list(
            dict.fromkeys(
                other.source
                for code in copy.codes
                for other in by_code[code]
            )
        )  # fmt: skip

    @cached_property
    def _tag_labels(self) -> list[str]:
        """Each film copy whose label starts with a word that a subtitle tag
        can start with, beside the plain copy of its film folder, as a stop
        line shows them."""
        return [
            _labelled_beside(labelled, plain)
            for plain, labelled in self._film_pairs
                if _film_label(plain) == ''
                and not _stands_beside_plain(_rest(plain, labelled))
        ]  # fmt: skip

    @cached_property
    def _read_labels(self) -> list[str]:
        """Each film copy whose name gives Kodi another title or another year
        than the name of a copy that starts it, beside that copy, as a stop
        line shows them."""
        return [
            _labelled_beside(labelled, other)
            for other, labelled in self._film_pairs
                if _stands_beside_plain(_rest(other, labelled))
        ]  # fmt: skip

    @cached_property
    def _prefix_films(self) -> list[str]:
        """Each labelled film copy whose new name starts the new name of
        another copy, where `_stands_beside_plain` does not pass the rest of
        the longer name, and that copy, as a stop line shows them."""
        return [
            f'{quoted_if_needed(first.source)} beside '
            f'{quoted_if_needed(second.source)}'
            for first, second in self._film_pairs
                if _film_label(first)
                and not _stands_beside_plain(_rest(first, second))
        ]  # fmt: skip

    @cached_property
    def _film_pairs(self) -> list[tuple[StagedCopy, StagedCopy]]:
        """Each two copies of one film whose new names `check` refuses
        (`_starts_name`), the copy with the shorter name first. A kept video
        is not here when its name is neither the name of the film nor that
        name with a dot and a label."""
        return [
            (first, second)
            for folder, media in self._film_media.items()
            for first, second in permutations(media.videos, 2)
                if first.folder == second.folder == folder
                and None not in (_film_label(first), _film_label(second))
                and self._starts_name(first.source, second.source)
        ]  # fmt: skip

    def _starts_name(self, first: str, second: str) -> bool:
        """Return whether `check` refuses the new names of two videos as a
        stem and a longer stem of one folder (`stems_collide`). A stem is new
        when its video takes a new name and no open case holds it back."""
        one, other = (
            PurePosixPath(self._targets[path]) for path in (first, second)
        )
        new_stems = [
            PurePosixPath(self._targets[path]).stem
            for path in (first, second)
                if self._targets[path] != path
                and path not in self._rulings_of
        ]  # fmt: skip
        return one.parent == other.parent and stems_collide(
            str(one.parent),
            one.stem,
            other.stem,
            new_stems,
            self._tree.collections,
        )

    @cached_property
    def _kept_stems(self) -> set[str]:
        """The path without extension of each kept video."""
        return {
            path.rsplit('.', 1)[0]
            for videos in self._kept_videos.values()
            for path in videos
        }

    def _video_stem(self, path: str) -> str:
        """Return the longest path without extension of a listed video that
        starts `path` before a `.` or `-` of its file name, or ''."""
        stems = [
            path[:at]
            for at, char in enumerate(path)
                if char in '.-'
                and at > path.rfind('/')
                and path[:at] in self._listed_videos
        ]  # fmt: skip
        return max(stems, key=len, default='')

    def _follows(self, path: str, video: str) -> bool:
        """Return whether the file at `path` would follow `video` under the
        rule of `video`. The `.nfo` file of an episode has exactly the stem
        of its video. A thumb with a capital letter in `-thumb` does not
        follow, so a keep rule can part it from its video."""
        rule = self._rules[video]
        placement = Placement(
            path,
            rule,
            movie_nfo=path.lower().endswith('.nfo')
            and self._is_kodi_nfo(path, rule),
            listed_videos=self._listed_videos,
        )
        name, stem = path.rsplit('.', 1)[0], video.rsplit('.', 1)[0]
        if placement.kind == 'thumb' and not name.endswith('-thumb'):
            return False
        if placement.kind in IMAGE_FOLLOWERS:
            return placement.image_owner == stem
        if placement.kind == 'nfo' and rule.show:
            return name == stem
        if placement.kind in ('subtitle', 'nfo'):
            return starts_with_stem(name, stem)
        return placement.kind == 'artwork'

    def _is_kodi_nfo(self, path: str, rule: Rule) -> bool:
        """Return whether the text of the kept `.nfo` file at `path` has a
        root element that Kodi reads under `rule`. A text that is missing,
        or that the plan refuses, has none."""
        try:
            values = self._nfo_text(path).values
        except (OSError, ValueError):
            return False
        return values.root in _kodi_roots(rule, path)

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
        if path in self.actor_namesakes or in_removed(self._targets[path]):
            return 'remove'
        if path in self._reflowed:
            return 'move'
        if self._targets[path] == path:
            return 'keep'
        return ACTIONS.get(self._placements[path].kind, 'move')

    @cached_property
    def _reflowed(self) -> dict[str, str]:
        """The new path of each kept file that the plan renames, by old
        path. A `.nomedia` file that goes to `_removed` is not one."""
        return {
            path: self._targets[path]
            for path in sorted(self._kept_paths)
                if self._targets[path] != path
                and not in_removed(self._targets[path])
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
            _readme_path(rule_folder(rules[path]))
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
            raise ValueError(
                _unplanned_stop({path: placements[path] for path in unplanned})
            )
        if self._collection_problems:
            raise ValueError(self._collection_problems[0])
        return placements

    @cached_property
    def _movie_nfos(self) -> dict[str, NfoValues]:
        """The values of each Kodi `.nfo` file: each file of `_nfo_values`
        whose root element is one of its `_nfo_roots`."""
        return {
            path: values
            for path, values in self._nfo_values.items()
                if values.root in self._nfo_roots[path]
        }  # fmt: skip

    @cached_property
    def _nfo_values(self) -> dict[str, NfoValues]:
        """The values of each `.nfo` file that the plan reads.

        Raises
        ------
        ValueError
            A text copy holds more than the read limit or a DOCTYPE.
        OSError
            A text copy is missing or unreadable.
        """
        return {path: self._nfo_text(path).values for path in self._nfo_roots}

    @cached_property
    def _nfo_roots(self) -> dict[str, tuple[str, ...]]:
        """The root elements of a Kodi `.nfo` file under the rule of each
        `.nfo` file that the plan reads. The plan reads each listed `.nfo`
        file outside `_removed` whose rule gives root elements and sets
        neither `action` nor `readme`."""
        return {
            listed.path: roots
            for listed in self._listing.files
                if listed.path.lower().endswith('.nfo')
                and not in_removed(listed.path)
                and (rule := self._catalog.rule(listed.path))
                and not (rule.action or rule.readme)
                and (roots := _kodi_roots(rule, listed.path))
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
            'collection in the rule '
            f'{escaped(repr(rule.match.pattern))} names a folder of movies/ '
            f'with a video: {escaped(repr(name))}; give the collection '
            'another name'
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
        """The episodes and the extras of each show folder. An extra under a
        rule with `movie` is an extra of the film.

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
            if (
                rule
                and rule.show
                and not rule.movie
                and placement.kind in ('episode', 'extra')
            ):
                if rule.regular_seasons is None:
                    raise ValueError(
                        'show rule without regular_seasons: '
                        f'{escaped(rule.show)}'
                    )
                digits = rule.episode_digits
                if digits and placement.kind == 'episode':
                    last = (
                        (placement.episode or 0) + placement.episode_count - 1
                    )
                    if last >= 10**digits:
                        raise ValueError(
                            f'episode number {last} needs more than {digits} '
                            f'digits for {escaped(rule.show)} in the rule '
                            f'{escaped(repr(rule.match.pattern))}: '
                            f'{escaped(path)}'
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
        other file takes that path, case ignored. A `.nomedia` file of
        `_left_nomedia` goes to `_removed`."""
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
        targets |= {
            path: new
            for path, new in self._kept_follows.items()
                if taken[new.casefold()] == 1
        }  # fmt: skip
        return targets | self._left_nomedia(targets)

    def _left_nomedia(self, targets: dict[str, str]) -> dict[str, str]:
        """Return the path under `_removed` of each file of `_bare_nomedia`
        whose folder holds no other file after the plan, letter case
        ignored: no file at its path of `targets`, no file with a `delete`
        row, which stays until `delete` runs, and no new README.md. Another
        file of `_bare_nomedia` does not hold the folder."""
        staying = [
            target or path
            for path, target in targets.items()
                if path not in self._bare_nomedia
        ]  # fmt: skip
        readmes = map(_readme_path, self._readme_sources)
        folders = {
            folder.casefold()
            for path in [*staying, *readmes]
            for folder in folders_of(path)
        }
        return {
            path: self._removed_path(path)
            for path in sorted(self._bare_nomedia)
                if path.rpartition('/')[0].casefold() not in folders
        }  # fmt: skip

    @cached_property
    def _bare_nomedia(self) -> frozenset[str]:
        """The path of each kept `.nomedia` file that no rule matches."""
        return frozenset(
            path
            for path in self._kept_paths
                if path.endswith('/.nomedia')
                and self._rules[path] is None
        )  # fmt: skip

    @cached_property
    def _video_targets(self) -> dict[str, str]:
        """The new path of each file that is not a subtitle, a Kodi `.nfo`
        file of a video, an episode thumb or an image that follows its
        video. `_thumb_targets` replaces the path of each picture of
        `_picture_videos`."""
        return {
            path: self._target(path, placement)
            for path, placement in self._placements.items()
                if placement.kind not in ('subtitle', 'nfo', *IMAGE_FOLLOWERS)
        }  # fmt: skip

    @cached_property
    def _held_extras(self) -> frozenset[str]:
        """The old path of each extra that keeps its path."""
        return frozenset(
            path
            for path in self._videos
                if self._placements[path].kind == 'extra'
                and self._video_targets[path] == path
        )  # fmt: skip

    def _stays(self, path: str, video: str) -> bool:
        """Return whether the follower `path` of `video` keeps its path:
        `video` is a held extra, and `path` lies in its folder or below."""
        folder = video.rpartition('/')[0]
        return video in self._held_extras and path.startswith(f'{folder}/')

    @cached_property
    def _nfo_targets(self) -> dict[str, str]:
        """The new path of each Kodi `.nfo` file: the new stem of its
        video and the extension `nfo`, or its old path beside a held extra
        (`_stays`)."""
        targets = {}
        for path, video in self._nfo_videos.items():
            stem = self._video_targets[video].rsplit('.', 1)[0]
            targets[path] = path if self._stays(path, video) else f'{stem}.nfo'
        return targets

    @cached_property
    def _thumb_targets(self) -> dict[str, str]:
        """The new path of each episode thumb and of each image that
        follows its video, the pictures of a film (`_picture_videos`)
        included: the new stem of its video, the tail of the old
        name (`Placement.image_tail`), such as `-thumb`, and the extension
        of the image. An image beside a held extra keeps its path
        (`_stays`)."""
        targets = {}
        videos = self._thumb_videos | self._picture_videos
        for path, video in videos.items():
            if self._stays(path, video):
                targets[path] = path
                continue
            placement = self._placements[path]
            stem = self._video_targets[video].rsplit('.', 1)[0]
            new = f'{stem}{placement.image_tail}.{placement.extension}'
            targets[path] = _image_target(path, new)
        return targets

    @cached_property
    def _thumb_videos(self) -> dict[str, str]:
        """The video of each episode thumb and of each image that follows
        its video. The image has the path of its placed video without the
        extension (`Placement.image_owner`), then a tail such as `-thumb`,
        or it is a late thumb and takes the kept video of its episode, or
        else the one video that the plan places for that episode.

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
            placed = path.rpartition('/')[0] not in self._video_folders
            found = self._episode_videos(owner, path, placed)
            if len(found) > 1:
                copies = escaped(', '.join(found))
                raise ValueError(
                    f'cannot choose a copy for the {placement.kind}: '
                    f'{escaped(path)}; {copies}; '
                    'give it an action rule above each rule that fits it'
                )
            if not found:
                raise ValueError(
                    f'{placement.kind} without a video: {escaped(path)}; '
                    'give it an action rule above each rule that fits it'
                )
            videos[path] = found[0]
        return videos

    @cached_property
    def _picture_videos(self) -> dict[str, str]:
        """The video of each artwork file of a film that follows its video,
        by the search of a Kodi `.nfo` file (`_found_video`). A rule that
        does not fit that video names the file by its own keys, so the file
        is not here."""
        videos = {}
        for path, placement in self._placements.items():
            rule = self._rules[path]
            if placement.kind != 'artwork' or placement.in_actors or rule.show:
                continue
            stem = placement.image_owner.rpartition('/')[2]
            video, _ = self._found_video(path, stem)
            if video and rule.match.search(video):
                videos[path] = video
        return videos

    def _episode_videos(
        self, owner: str, path: str, placed: bool = False
    ) -> list[str]:
        """Return the videos of a file that follows an episode: each placed
        video whose path without extension is `owner`, or, when no listed
        video has that path, the video that `_rule_video` finds for the file
        at `path`, if it finds one."""
        if owner in self._listed_videos:
            return self._videos_by_stem.get(owner, [])
        video = self._rule_video(path, placed)
        return [video] if video else []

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

        `_reserved` holds the path under `_removed` of each placed actor
        image, so that no numbered path takes the path of a namesake.
        """
        return {
            path: self._removed_path(path) for path in self.actor_namesakes
        }

    @cached_property
    def _film_folders(self) -> set[str]:
        """The film folder of each placed film with an order."""
        return {
            Film.of(self._rules[path]).folder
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
    def _script_notes(self) -> list[str]:
        """One line with the count of the subtitles that take `.ass` in
        place of another extension, and one line with the count of the ASS
        scripts that keep their extension. Then one line with the count of
        the copies that do not read. A count of 0 gives no line."""
        return [
            note_of(count)
            for note_of, count in (
                (_script_note, self._script_count),
                (_kept_script_note, self._kept_script_count),
                (_unread_note, self._unread_count),
            )
                if count
        ]  # fmt: skip

    @cached_property
    def _script_count(self) -> int:
        """The count of the files of `_ass_scripts` that take `.ass`."""
        return sum(
            self._subtitles[path][0].endswith('.ass')
            for path in self._ass_scripts
        )

    @cached_property
    def _kept_script_count(self) -> int:
        """The count of the files of `_ass_scripts` that keep their extension
        because 2 files take one path with `.ass` (`_crowded_scripts`). A
        subtitle beside a held extra (`_stays`) does not count."""
        return sum(
            not self._subtitles[path][0].endswith('.ass')
            and not self._stays(path, self._subtitle_videos[path])
            for path in self._ass_scripts
        )

    @cached_property
    def _unread_count(self) -> int:
        """The count of the subtitles of `_subtitle_starts` whose text copy
        does not read. A subtitle without a copy does not count."""
        return list(self._subtitle_starts.values()).count(None)

    @cached_property
    def _ass_scripts(self) -> frozenset[str]:
        """The old path of each subtitle of `TEXT_SUBTITLES` whose text copy
        starts as an ASS script."""
        return frozenset(
            path
            for path, start in self._subtitle_starts.items()
                if start
                and _starts_ass_script(start)
        )  # fmt: skip

    @cached_property
    def _subtitle_starts(self) -> dict[str, str | None]:
        """The start of the text copy of each subtitle of `TEXT_SUBTITLES`
        (`_subtitle_start`), by its old path."""
        return {
            path: self._subtitle_start(path)
            for path in self._subtitle_videos
                if self._placements[path].extension in TEXT_SUBTITLES
        }  # fmt: skip

    def _subtitle_start(self, path: str) -> str | None:
        """Return the start of the text copy of the subtitle at `path`, an
        empty text without a copy, or None for a copy that does not read."""
        try:
            return self._read_text(path, SUBTITLE_START, cut=True)
        except (FileNotFoundError, NotADirectoryError):
            return ''
        except (OSError, ValueError):
            return None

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
    def _rootless_notes(self) -> list[str]:
        """One line with the count of the `.nfo` files that the plan
        removes because their text gives no XML root element, and the count
        of the empty files of them, or no line without such a file."""
        if not self._rootless_nfos:
            return []
        return [
            _rootless_note(
                len(self._rootless_nfos),
                sum(values.empty for values in self._rootless_nfos),
            )
        ]

    @cached_property
    def _rootless_nfos(self) -> list[NfoValues]:
        """The values of each file of `_nfo_values` without a root element.
        The plan removes each of these files."""
        return [
            values
            for values in self._nfo_values.values()
                if not values.root
        ]  # fmt: skip

    @cached_property
    def _valueless_notes(self) -> list[str]:
        """One line with the count of the videos whose entry in a new
        INFO.yaml holds no value, with the old keys whose values the plan
        drops, and with the videos that do not take the values of their old
        key, or no line without such a video or key."""
        clauses = []
        way_out = (
            'write each value that a video needs under its file name, and '
            f'take each of these keys out of {OLD_FILES}'
        )
        if self._carryover.lost_keys:
            clauses.append(_lost_clause(self._carryover.lost_keys))
        if self._carryover.refused_keys:
            clauses.append(_refused_clause(self._carryover.refused_keys))
            way_out = (
                'give each value in a row of the stream table and in the keys '
                f'of its rule, such as source and group; or {way_out}'
            )
        if clauses:
            clauses.append(way_out)
        if self._info_renewal.valueless_count:
            note = _valueless_note(self._info_renewal.valueless_count)
            return ['; '.join([note, *clauses])]
        return [f'note: {"; ".join(clauses)}'] if clauses else []

    @cached_property
    def _code_notes(self) -> list[str]:
        """One line with the videos whose old name states 2 or more codes
        and that take only the first, because their rule holds no key
        `episode_count`, or no line without such a video."""
        videos = [
            path
            for path in sorted(self._videos)
                if self._placements[path].kind == 'episode'
                and self._rules[path].episode_count is None
                and len(self._placements[path].old_codes) > 1
        ]  # fmt: skip
        if not videos:
            return []
        note = (
            f'note: {first_code_clause(videos)}; to keep each code, give the '
            'rule of the video the key episode_count with the count of its '
            'episodes'
        )
        return [note]

    @cached_property
    def _late_notes(self) -> list[str]:
        """One line with the count of the late files of `_late_joins` and
        with the first of them, or no line without such a file."""
        if not self._late_joins:
            return []
        path, video = self._late_joins[0]
        return [_late_note(len(self._late_joins), path, video)]

    @cached_property
    def _settled_notes(self) -> list[str]:
        """One line with the count of the cases of `_settled_cases` and
        with the first of them, or no line without such a case."""
        if not self._settled_cases:
            return []
        first = min(self._settled_cases)
        return [_settled_note(len(self._settled_cases), first)]

    @cached_property
    def _title_notes(self) -> list[str]:
        """The note of each rule of `_lossy_titles`: 1 line for each rule
        (`symbol_note`), or 1 line in all for 3 rules or more."""
        if len(self._lossy_titles) > 2:
            return [_lossy_note(self._lossy_titles)]
        return [
            symbol_note(
                title, f"title of the rule '{escaped(match)}' in catalog.toml"
            )
            for match, title in self._lossy_titles.items()
        ]

    @cached_property
    def _lossy_titles(self) -> dict[str, str]:
        """The title of each rule that places an episode and whose title
        loses a sign in the name (`symbol_note`), by the `match` of the
        rule, in the order of the old paths."""
        return {
            self._placements[path].rule_match: title
            for path in sorted(self._videos)
                if self._placements[path].kind == 'episode'
                and (title := self._rules[path].title)
                and symbol_note(title, 'title')
        }  # fmt: skip

    @cached_property
    def _late_joins(self) -> list[tuple[str, str]]:
        """The old path of each late file that joins a kept video, and the
        path of that video, in old path order. A file of the library folder
        of its video is not late."""
        videos = (
            self._subtitle_videos
            | self._nfo_videos
            | self._thumb_videos
            | self._picture_videos
        )
        return [
            (path, video)
            for path, video in sorted(videos.items())
                if self._placements[video].kind == 'keep'
                and self._tree.place(path).folder
                != self._tree.place(video).folder
        ]  # fmt: skip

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
        stem of the video, the tags of the old name, and the subtitle
        extension. A script of `_crowded_scripts` keeps its extension.

        A follower lies beside its video in a library folder. Its old stem
        is the old stem of the video and then tags that the tool writes.
        Its rule does not set a subtitle key. A subtitle beside a held
        extra needs no such name and keeps its path (`_stays`). A subtitle
        key applies there only beside a path of library names, because
        `check` refuses a new name beside another path.
        """
        targets = {}
        for path, video in self._subtitle_videos.items():
            sets_key = _sets_subtitle_key(self._rules[path])
            takes_key = sets_key and _has_library_names(video)
            if self._stays(path, video) and not takes_key:
                targets[path] = path
                continue
            folder, _, name = path.rpartition('/')
            base = name.rsplit('.', 1)[0]
            old_stem = PurePosixPath(video).stem
            tags = base.removeprefix(old_stem)
            if (
                self._tree.place(path).folder
                and video.rpartition('/')[0] == folder
                and base.startswith(old_stem)
                and TOOL_TAGS.fullmatch(tags)
                and not sets_key
            ):
                stem = self._video_targets[video].rsplit('.', 1)[0]
                extension = self._subtitle_placements[path].subtitle_extension
                targets[path] = f'{stem}{tags}.{extension}'
        return targets | self._crowded_scripts(targets)

    def _crowded_scripts(self, targets: dict[str, str]) -> dict[str, str]:
        """Return the new path with the old extension of each ASS script
        of `targets` that takes `.ass` there, when another path of `targets`
        or a kept file takes that path, letter case ignored."""
        kept = map(self._kept_target, self._kept_paths)
        taken = Counter(
            target.casefold() for target in [*targets.values(), *kept]
        )
        return {
            path: target.removesuffix('ass') + self._placements[path].extension
            for path, target in targets.items()
                if path in self._ass_scripts
                and target.endswith('.ass')
                and taken[target.casefold()] > 1
        }  # fmt: skip

    @property
    def _subtitle_groups(self) -> dict[_SubtitleKey, list[str]]:
        """The subtitles of each video, language, region, role and subtitle
        extension.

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
                placement.subtitle_extension,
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
        does. When no listed video lies in its folder, a video that the plan
        places for the episode also counts.

        A `movie.nfo` file takes the one placed or kept video in the film
        folder of its rule. With `part` in the rule, only the video of that
        part counts. A file with another name takes the video of
        its name, as a subtitle does. When a rule moves the video
        with the name of the file in its folder to `_removed` or deletes
        it, the file takes the video of the film folder of its rule, as a
        `movie.nfo` file does. Under a rule with `extra`, each file takes
        the video of its name.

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
            placed = path.rpartition('/')[0] not in self._video_folders
            videos = self._episode_videos(stem, path, placed)
        elif self._rules[path].extra or (
            name.lower() != 'movie.nfo' and stem not in self._ruled_out_stems
        ):
            return self._video_of(path)
        else:
            film = Film.of(self._rules[path])
            media = self._film_media.get(film.folder)
            videos = [
                copy.source
                for copy in (media.videos if media else [])
                    if copy.folder == film.folder
                    and (
                        self._rules[path].part is None
                        or PurePosixPath(copy.new).stem == film.stem
                    )
            ]  # fmt: skip
        if len(videos) > 1:
            names = sorted(videos)
            copies = escaped(', '.join(names))
            raise ValueError(
                'cannot choose a copy for the .nfo file: '
                f'{escaped(path)}; {copies}'
            )
        if not videos:
            raise ValueError(
                f'.nfo file without a video: {escaped(path)}; give it a rule '
                "with action = 'keep' (it stays at its path) or 'remove' "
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
        name and of the new file name of its video."""
        return {
            path: Placement(
                path,
                self._rules[path],
                PurePosixPath(video).stem,
                new_video_stem=self._new_stem(video),
                ass_script=path in self._ass_scripts,
            )
            for path, video in self._subtitle_videos.items()
        }

    def _new_stem(self, video: str) -> str:
        """Return the stem of the new file name of `video`."""
        return PurePosixPath(self._video_targets[video]).stem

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

        A kept file has no case. A case of `_asked_copies` outranks each
        other case of a copy, of its subtitles, of its thumb and of its
        image. A subtitle takes its own open case before the case of its
        video. A picture of a film takes the case of its video.
        """
        rulings = {}
        for path in self._videos:
            rule = self._rules[path]
            stream = self._streams.row(path)
            if path in self._asked_copies:
                rulings[path] = self._asked_copies[path]
            elif rule and rule.ruling:
                rulings[path] = rule.ruling
            elif stream is not None and not stream.container:
                rulings[path] = 'stream-unreadable'
        for path, placement in self._placements.items():
            rule = self._rules[path]
            if placement.kind in VIDEO_KINDS or placement.kind == 'keep':
                continue
            video = self._followed_videos.get(path, '')
            if video in self._asked_copies:
                rulings[path] = self._asked_copies[video]
            elif rule and rule.ruling:
                rulings[path] = rule.ruling
            elif placement.kind == 'subtitle':
                own = self._subtitles[path][1]
                open_own = '' if own in self._ruled_ids else own
                case_id = open_own or rulings.get(video) or own
                if case_id:
                    rulings[path] = case_id
            elif video in rulings:
                rulings[path] = rulings[video]
            elif placement.kind == 'nfo':
                inherited = rulings.get(self._nfo_videos[path])
                if inherited:
                    rulings[path] = inherited
        return rulings

    @cached_property
    def _followed_videos(self) -> dict[str, str]:
        """The video of each subtitle, of each episode thumb, of each image
        that follows its video and of each picture of `_picture_videos`."""
        return (
            self._subtitle_videos | self._thumb_videos | self._picture_videos
        )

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
    def _asked_copies(self) -> dict[str, str]:
        """The case of each copy of `_open_copies` whose case is not one
        of `_settled_cases`."""
        return {
            path: case
            for path, case in self._open_copies.items()
                if case not in self._settled_cases
        }  # fmt: skip

    @cached_property
    def _settled_cases(self) -> frozenset[str]:
        """The cases of `_open_copies` that the names of the copies
        settle: no case of `_moved_cases`, and no case with a table of its
        own in the catalog."""
        cases = frozenset(self._open_copies.values())
        return cases - self._moved_cases - self._catalog.rulings.keys()

    @property
    def _moved_cases(self) -> frozenset[str]:
        """The cases of `_open_copies` with a placed copy for which
        `_keeps_names` does not hold."""
        return frozenset(
            case
            for path, case in self._open_copies.items()
                if not self._keeps_names(path)
        )  # fmt: skip

    def _keeps_names(self, path: str) -> bool:
        """Return whether the placed copy at `path` and each other copy of
        its episodes keep their paths, and no other copy has its stem, letter
        case ignored."""
        copies = self._code_sharers(self._copies[path])
        stems = [copy.rpartition('.')[0].casefold() for copy in copies]
        stem = path.rpartition('.')[0].casefold()
        return stems.count(stem) == 1 and all(
            self._video_targets[copy] == copy for copy in copies
        )

    @cached_property
    def _copy_cases(self) -> dict[str, str]:
        """The copies case of each placed episode file that shares an
        episode with another episode file of its show, placed or kept.

        The id names the show folder and the first episode that the file
        shares, in the width of the widest new folder among the files
        of its case. An episode with a part opens no case.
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
                    and not any(other.part for other in by_code[code])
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
    def _sharers(self) -> frozenset[str]:
        """The old path of each placed episode file that shares an episode
        with another episode file of its show, placed or kept."""
        return frozenset(
            path
            for path, copy in self._copies.items()
                if not copy.kept
                and len(self._code_sharers(copy)) > 1
        )  # fmt: skip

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
    def _info_renewal(self) -> InfoRenewal:
        """The new `INFO.yaml` files of the plan."""
        return InfoRenewal(
            carryover=self._carryover,
            placements=self._placements,
            tree=self._tree,
            rules=self._rules,
            targets=self._targets,
            videos=self._videos,
            shows=self._shows,
            sharers=self._sharers,
            streams=self._streams,
            damage=self._damage,
            verified_on=self._verified_on,
            overruled=self._overruled,
        )

    @cached_property
    def _carryover(self) -> Carryover:
        """The kept values of the old `INFO.yaml` files."""
        return Carryover(
            placements=self._placements,
            tree=self._tree,
            rules=self._rules,
            targets=self._targets,
            videos=self._videos,
            kept_videos=self._kept_videos,
            kept_paths=self._kept_paths,
            reflowed=self._reflowed,
            sharers=self._sharers,
            read_text=self._read_text,
            sizes=self._sizes,
            verified_on=self._verified_on,
            crc32=self._crc32,
            damage=self._damage,
            streams=self._streams,
        )

    @cached_property
    def _readmes(self) -> dict[str, str]:
        """The README.md text of each folder with release notes."""
        return {
            _readme_path(folder): self._readme(paths)
            for folder, paths in sorted(self._readme_sources.items())
        }

    @cached_property
    def _readme_sources(self) -> dict[str, list[str]]:
        """The old paths of the release notes of each folder that gets a
        new README.md, in order."""
        sources: dict[str, list[str]] = {}
        for path in sorted(self._placements):
            rule = self._rules[path]
            if self._placements[path].kind == 'readme' and rule:
                sources.setdefault(rule_folder(rule), []).append(path)
        return sources

    @cached_property
    def _nomedia(self) -> dict[str, str]:
        """The empty .nomedia file of each extras folder that gets no listed
        one."""
        folders = {
            self._tree.place(self._targets[path]).folder
            for path, placement in self._placements.items()
                if placement.kind == 'extra'
        }  # fmt: skip
        paths = {f'{Layout.of(folder).extras}/.nomedia' for folder in folders}
        listed = set(self._targets.values())
        return {path: '' for path in sorted(paths - listed)}

    @cached_property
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
                f'kept copy without its label: {escaped(path)}; keep rule '
                f"label '{escaped(rule.label)}'"
            )
        if path in self._reused_labels:
            raise ValueError(
                f'copy with the label of a kept copy: {escaped(path)}; kept '
                f'copy {escaped(self._label_holders(path))}'
            )
        if path in self._unlabelled_copies:
            raise ValueError(
                f'copy without a label: {self._unlabelled_copy(path)}'
            )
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
                f'episode {placement.episode} without a season: '
                f"{escaped(path)}; rule '{escaped(rule.match.pattern)}'; "
                'give it a copy of that rule that matches it alone and sets '
                "season, or a rule with action = 'keep' or 'remove', above "
                'each rule that fits it'
            )
        if kind == 'episode' and None in (placement.season, placement.episode):
            raise ValueError(
                f'episode without a number: {escaped(path)}; rule '
                f"'{escaped(rule.match.pattern)}'; give it a copy of that "
                'rule that matches it alone and sets season and episode, '
                "or a rule with action = 'keep' or 'remove', above each rule "
                'that fits it'
            )
        if kind == 'extra_file' or (
            kind == 'extra' and (rule.movie or not rule.show)
        ):
            return extra_path(rule_folder(rule), placement)
        if kind in ('episode', 'extra'):
            label = self._provisional_labels.get(path, rule.label)
            lead, part_3d = _split_3d(label)
            new = self._shows[rule.show].path(placement, lead, part_3d)
            if kind == 'extra':
                return new
            if twin := self._case_twin(path, new):
                pair = ' and '.join(sorted((path, twin)))
                key = (
                    'another title, the same for each part'
                    if rule.part
                    else 'a label that changes its name'
                )
                raise ValueError(
                    'copies whose names differ only in letter case: '
                    f'{escaped(pair)}; give each of them a rule with {key}'
                )
            if part_3d and not placement.title:
                raise ValueError(
                    '3D copy of an episode without a title: '
                    f'{escaped(path)}: set the key title in the rule'
                )
            if part_3d and count_3d_parts(placement.title):
                raise ValueError(
                    '3D copy of an episode with a 3D part in its title: '
                    f'{escaped(path)}: set the key title in the rule'
                )
            if placement.title_holds_label:
                raise ValueError(
                    'episode name that holds the label of its rule: '
                    f'{escaped(path)}: set the key title in the rule'
                )
            if placement.title_holds_part:
                raise ValueError(
                    'episode name that holds a part word beside the key part: '
                    f'{escaped(path)}: set the key title in the rule'
                )
            if placement.title_holds_code:
                raise ValueError(
                    'episode title that holds an episode code: '
                    f'{escaped(path)}: set the key title in the rule'
                )
            if holds_sub_episode(new):
                name = new.rpartition('/')[2]
                raise ValueError(
                    'episode name that Kodi reads as a sub-episode in the '
                    f'rule {escaped(repr(rule.match.pattern))}: '
                    f'{escaped(name)}'
                )
            return new
        if kind == 'movie':
            if placement.label_reads_as_part:
                raise ValueError(
                    f"film label that Kodi reads as a part: '{rule.label}' in "
                    f'the rule {escaped(repr(rule.match.pattern))}; give each '
                    'file of a film in parts the key part in place of label, '
                    'or give a copy of the film another label'
                )
            return Film.of(rule).path(placement.extension)
        if kind == 'tvshow':
            return Layout.of(rule_folder(rule)).show_nfo
        if kind == 'collection_readme':
            return _readme_path(Film.of(rule).collection_folder)
        if kind == 'folder_readme':
            return _readme_path(rule_folder(rule))
        if kind == 'artwork' and rule.show and placement.show_artwork_path:
            new = f'{rule_folder(rule)}/{placement.show_artwork_path}'
            return _image_target(path, new)
        if kind == 'artwork':
            new = _artwork_target(path, rule, placement.extension)
            return _image_target(path, new)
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

    def _case_twin(self, path: str, new: str) -> str:
        """Return the other placed copy whose old path differs from `path`
        only in letter case, when `new` is that path too, letter case
        ignored, or ''. `check` refuses `new` then, because the other file
        holds that name in another letter case."""
        if new.casefold() != path.casefold():
            return ''
        twins = (
            other
            for other in self._code_sharers(self._copies[path])
                if other != path
                and other in self._sharers
                and other.casefold() == path.casefold()
        )  # fmt: skip
        return next(twins, '')

    @cached_property
    def _unlabelled_copies(self) -> frozenset[str]:
        """The old paths of the unlabelled copies of the ruled cases.

        A copy of a ruled case is a placed copy of the case, or a kept
        episode file that holds an episode of a placed copy of the case. A
        kept copy counts as one without a label unless its rule declares
        the label, because a label and a title word have the same form. A
        copy does not count when each other copy of its episodes has a
        label that `_stands_beside_plain` passes.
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
        file has a label that `_stands_beside_plain` passes. The caller
        passes a copy of a case, so another copy exists."""
        return not self._refusing_copies(path)

    def _refusing_copies(self, path: str) -> list[StagedCopy]:
        """Return each other copy of the episodes of an episode file whose
        label `_stands_beside_plain` does not pass, or that has no label."""
        copy = self._copies[path]
        by_code = self._media[copy.show].by_code
        return [
            other
            for code in copy.codes
            for other in by_code[code]
                if other.source != path
                and not _stands_beside_plain(f'.{other.label}')
        ]  # fmt: skip

    def _unlabelled_copy(self, path: str) -> str:
        """Return a copy without a label, the first copy that cannot stand
        beside it, and the reason, as a stop line shows them."""
        other = self._refusing_copies(path)[0]
        reason = (
            f" with the label '{escaped(other.label)}', which reads as a "
            'subtitle tag or starts one'
            if other.label
            else ', whose rule holds no label'
        )
        return f'{escaped(path)} beside {escaped(other.source)}{reason}'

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
        does not hold a label and that `_beside_labelled_copies` does not
        let stand plain: copy1, copy2, and so on, in the order of
        `_copy_order` among those copies of the case, without the numbers
        of `_held_numbers`."""
        labels = {}
        numbers: Counter[str] = Counter()
        for path in sorted(self._open_copies, key=_copy_order):
            case = self._open_copies[path]
            label = self._rules[path].label
            if not label and not self._beside_labelled_copies(path):
                held = self._held_numbers(path)
                free = filterfalse(held.__contains__, count(numbers[case] + 1))
                numbers[case] = next(free)
                labels[path] = f'copy{numbers[case]}'
        return labels

    def _held_numbers(self, path: str) -> set[int]:
        """Return the number of the `CopyLabel` of each copy of the
        episodes of the copy at `path`: at the end of the name of a kept
        copy or of a copy whose old path differs from `path` only in letter
        case, and at the end of the label of a placed copy."""
        sharers = self._code_sharers(self._copies[path])
        copies = [self._copies[other] for other in sharers]
        twins = {
            CopyLabel(PurePosixPath(copy.source).stem).number
            for copy in copies
                if copy.source != path
                and copy.source.casefold() == path.casefold()
        }  # fmt: skip
        return twins | {
            CopyLabel(
                PurePosixPath(copy.source).stem if copy.kept else copy.label
            ).number
            for copy in copies
        }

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
        """The paths under `_removed` that listed files hold, that
        moved-out files take by their own name, and that placed actor
        images can take as namesakes, with case folded."""
        return self._taken | frozenset(
            f'{REMOVED}{path}'.casefold()
            for path, placement in self._placements.items()
                if placement.kind in ('remove', 'readme')
                or (placement.kind == 'artwork' and placement.in_actors)
        )  # fmt: skip

    def _readme(self, paths: list[str]) -> str:
        """Return one README.md text from the release notes at `paths`."""
        texts = [_clean_text(self._note_text(path)) for path in paths]
        if len(paths) > 1:
            texts = [
                f'# {escaped(_source_name(path))}\n\n{text}'
                for path, text in zip(paths, texts)
            ]
        return '\n'.join(texts)

    def _note_text(self, path: str) -> str:
        """Return the text of the release note at `path`."""
        return self._release_notes[path].text

    def _note_codec(self, path: str) -> str:
        """Return the codec of the release note at `path`: the code page
        that its rule names, or UTF-8."""
        return ENCODINGS.get(self._rules[path].encoding, 'utf-8')

    @cached_property
    def _undecoded_notes(self) -> list[str]:
        """One line for the new README.md files of `_undecoded_sources` of
        each fault."""
        return [
            note_of(len(sources), sources[0])
            for fault, note_of in (
                ('bytes', _undecoded_note),
                ('mark', _marked_note),
            )
                if (sources := self._undecoded_sources(fault))
        ]  # fmt: skip

    def _undecoded_sources(self, fault: str) -> list[str]:
        """Return the first release note with the `fault` of each new
        README.md that has one, in the order of the new folders."""
        notes = self._release_notes
        firsts = [
            next((path for path in paths if notes[path].fault == fault), '')
            for _, paths in sorted(self._readme_sources.items())
        ]
        return list(filter(None, firsts))

    @cached_property
    def _release_notes(self) -> dict[str, _ReleaseNote]:
        """The release notes of the new README.md files, by old path."""
        return {
            path: self._release_note(path)
            for _, paths in sorted(self._readme_sources.items())
            for path in paths
        }

    def _release_note(self, path: str) -> _ReleaseNote:
        """Return the release note at `path`, from 1 read."""
        codec = self._note_codec(path)
        try:
            text = self._read_text(
                path, size=self._sizes[path], encoding=codec, errors='strict'
            )
        except FileNotFoundError:
            raise missing_copy(path) from None
        except UnicodeDecodeError as error:
            # The error holds each byte of the file, the mark included.
            marked = error.object.startswith(BYTE_ORDER_MARKS)
            return _ReleaseNote(
                decoded(error.object, codec), 'mark' if marked else 'bytes'
            )
        return _ReleaseNote(text)

    def _video_of(self, path: str) -> str:
        """Return the video of a subtitle or of a movie `.nfo` file
        (`_found_video`).

        Raises
        ------
        ValueError
            No video matches the file, or `_key_videos` or
            `_key_copy` stops.
        """
        stem = path.rpartition('/')[2].rsplit('.', 1)[0]
        found, candidates = self._found_video(path, stem)
        if found:
            return found
        if path.lower().endswith('.nfo'):
            raise ValueError(
                f'.nfo file without a video: {escaped(path)}; give it a rule '
                "with action = 'keep' (it stays at its path) or 'remove' "
                '(it moves under _removed/) above each rule that fits it'
            )
        suffix = (
            'videos that match it: ' + escaped(', '.join(candidates))
            if candidates
            else 'no video matches it'
        )
        raise ValueError(
            f'subtitle without a video: {escaped(path)}; {suffix}'
        )

    def _found_video(self, path: str, stem: str) -> tuple[str, list[str]]:
        """Return the video of a follower with the name `stem`, or '', and
        the videos that match its rule when its folder gives none.

        A file whose folder holds no video takes the kept video that fits
        its rule. When no listed video lies in the folder, a video that the
        plan places for the film or the episode also counts. A subtitle
        takes a video of the folder above when its rule has
        `subtitle_folder` and a show or a film, and its path has no `Subs`
        or `Subtitles` part. The rule of that video names the same show and
        film. When no video stem is the key of a `Subs/<key>/` or
        `Subtitles/<key>/` folder, the same holds for the video that the
        episode of the key gives, if the rule of the subtitle has a show
        or a film. Without one, `_key_videos` gives the videos of a
        subtitle. When the key starts the stem of a video that can take
        the subtitle, and `_key_copy` gives no copy, only a video with such
        a stem counts.
        """
        base, key, in_subs = SubtitlePath.of(path)
        rule = self._rules[path]
        by_episode = (
            not in_subs
            and bool(rule and rule.subtitle_folder)
            and bool(rule.show or rule.movie)
            and self._placements[path].kind == 'subtitle'
        )
        if by_episode:
            base = base.rpartition('/')[0]
        videos = [
            video
            for video in self._videos
                if video.rpartition('/')[0] == base
        ]  # fmt: skip
        stems = {PurePosixPath(video).stem for video in videos}
        keyed = bool(key) and key not in stems
        by_code = keyed and bool(rule and (rule.show or rule.movie))
        by_key = keyed and self._placements[path].kind == 'subtitle'
        if by_episode or by_code:
            videos = [
                video
                for video in videos
                    if self._rules[video]
                    and self._rules[video].show == rule.show
                    and self._rules[video].movie == rule.movie
            ]  # fmt: skip
        elif by_key:
            videos = self._key_videos(path, key, videos)
        copy = self._key_copy(path, key, videos) if by_key else ''
        if by_key:
            videos = _named_videos(videos, key) or videos
        placed = base not in self._video_folders
        found = copy or (
            matching_video(videos, stem, key, in_subs, by_episode)
            if videos
            else self._rule_video(path, placed=placed)
        )
        if found or videos:
            return found, []
        return '', sorted(self._rule_videos(path, placed))

    def _key_videos(self, path: str, key: str, videos: list[str]) -> list[str]:
        """Return the videos of `videos` that can take the subtitle at
        `path`, whose rule names no show and no film.

        The videos with the episode of its folder `key` whose rules name a
        show or a film can take it, or `videos` without such a video. When
        a video has that episode, and the key starts the stem of other
        videos of `videos` and of none of these, only those other videos
        can take it.

        Raises
        ------
        ValueError
            The rules name two or more shows or films, or the key starts
            the stem of no video beside a video whose rule sets `other`.
        """
        coded = _coded_videos(videos, ReleaseName(key))
        titles = {
            video: (rule.show, rule.movie)
            for video in coded
                if (rule := self._rules[video])
                and (rule.show or rule.movie)
        }  # fmt: skip
        named = _named_videos(videos, key)
        if coded and named and titles.keys().isdisjoint(named):
            return named
        beside_other = any(
            rule.other
            for video in videos
                if (rule := self._rules[video])
        )  # fmt: skip
        if beside_other and not named:
            raise ValueError(
                f'cannot choose a video for the subtitle: {escaped(path)}; '
                f'{escaped(", ".join(videos))}; give it a rule with the show '
                'or the movie of its video, if its folder names an episode, '
                "or with action = 'keep' or 'remove', above each rule that "
                'fits it'
            )
        if len(set(titles.values())) > 1:
            raise ValueError(
                f'cannot choose a show for the subtitle: {escaped(path)}; '
                f'{escaped(", ".join(titles))}; give it a rule with the show '
                'or the movie of its video above each rule that fits it'
            )
        return list(titles) or videos

    def _key_copy(self, path: str, key: str, videos: list[str]) -> str:
        """Return the copy of `_key_copies` that takes the subtitle at
        `path` in the folder `key`, or '' without 2 copies. No video of
        `videos` has the key as its stem.

        The `label` or the `part` of the rule of the subtitle names the
        copy. Without them, only a copy whose stem starts with the key
        counts: the plain copy beside labelled copies (`_plain_copy`),
        unless `_settled_cases` holds its case, or else the one copy of that
        kind.

        Raises
        ------
        ValueError
            The label or the part is not the one of exactly 1 copy, or the
            rule has neither and the key gives no copy.
        """
        copies = self._key_copies(key, videos)
        if len(copies) < 2:
            return ''
        rule = self._rules[path]
        if rule and (rule.label or rule.part):
            found = [
                copy
                for copy in copies
                    if self._rules[copy].label == rule.label
                    and self._video_parts.get(copy, self._rules[copy].part)
                    == rule.part
            ]  # fmt: skip
        else:
            named = self._named_copies(copies, key)
            title = self._rules[copies[0]]._replace(label='')
            plain = self._plain_copy(title, copies)
            settled = self._copy_cases.get(plain) in self._settled_cases
            found = [plain] if plain in named and not settled else named
        if len(found) != 1:
            # Parts open no copies case.
            parts = any(self._rules[copy].part for copy in copies)
            case_way = '' if parts else _CASE_WAY
            raise ValueError(
                f'cannot choose a copy for the subtitle: {escaped(path)}; '
                f'{escaped(", ".join(copies))}; give the subtitle alone a '
                'rule with the label or the part of its copy, or with action '
                f"= 'keep' or 'remove', above each rule that fits it{case_way}"
            )
        return found[0]

    def _key_copies(self, key: str, videos: list[str]) -> list[str]:
        """Return the copies among `videos` that the folder `key` of a
        subtitle can mean: the copies of its episode in a ruled case or in
        a case of `_settled_cases`, the parts of its episode with the held
        ones, or the videos of 1 film with that episode. A key without an
        episode can mean each video of 1 film."""
        wanted = ReleaseName(key)
        coded = wanted.episode is not None
        same = _coded_videos(videos, wanted) if coded else videos
        held = self._held_parts(same)
        if len(same) + len(held) < 2:
            return []
        decided = self._ruled_ids | self._settled_cases
        copies = [
            video
            for video in same
                if self._placements[video].kind == 'movie'
                or (coded and self._placements[video].part)
                or (coded and self._copy_cases.get(video) in decided)
        ]  # fmt: skip
        rules = [self._rules[copy] for copy in copies]
        titles = {(rule.show, rule.movie) for rule in rules}
        return [*copies, *held] if len(titles) == 1 else []

    @cached_property
    def _video_parts(self) -> dict[str, int | None]:
        """The part of each episode video, new or kept (`StagedCopy.part`),
        by its old path."""
        return {
            copy.source: copy.part
            for media in self._media.values()
            for copy in media.copies
        }

    def _named_copies(self, copies: list[str], key: str) -> list[str]:
        """Return the copies of `copies` that the folder `key` of a subtitle
        names (`_named_videos`). Beside a held part, a key without a part
        word names no copy alone, so each of `copies` counts: the held name
        can have another form than the key."""
        held = any(self._placements[copy].kind == 'keep' for copy in copies)
        if held and not PartMark(key).number:
            return copies
        return _named_videos(copies, key)

    def _held_parts(self, videos: list[str]) -> list[str]:
        """Return the kept parts of the episodes of the new `videos`."""
        sharers = dict.fromkeys(
            other
            for video in videos
                if video in self._copies
            for other in self._code_sharers(self._copies[video])
        )  # fmt: skip
        return [
            other
            for other in sharers
                if self._copies[other].kept
                and self._copies[other].part
        ]  # fmt: skip

    def _rule_video(self, path: str, placed: bool = False) -> str:
        """Return the one video, placed or kept, of the film folder or the
        show of the rule of a file, or ''.

        With `placed`, a video that the plan places also counts. Under a
        rule without `label`, two or more videos give the plain copy that
        `_plain_copy` finds.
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
        show of the rule of a file: the candidates of `_rule_video`. An
        extra is not the film and no episode, so a rule with `extra` gives
        none, and a video whose new path lies in `extras/` does not
        count. A placed video of an episode counts only without a kept
        one, and only with the label of the rule, if the rule has one. A
        rule with `part` gives only the videos of that part."""
        rule = self._rules[path]
        if rule and rule.extra:
            return []
        if rule and rule.movie:
            film = Film.of(rule)
            stem = film.stem
            media = self._film_media.get(film.folder)
            return [
                copy.source
                for copy in (media.videos if media else [])
                    if placed or copy.kept
                    if not self._tree.place(copy.new).in_extras
                    if not (rule.label or rule.part)
                    or PurePosixPath(copy.new).stem == stem
            ]  # fmt: skip
        if rule and rule.show:
            code = self._episode_code(path)
            if None in code:
                return []
            media = self._media.get(rule.show)
            if not media:
                return []
            if rule.part:
                return [
                    copy.source
                    for copy in media.by_code.get(code, [])
                        if placed or copy.kept
                        if copy.part == rule.part
                        and copy.codes[0] == code
                ]  # fmt: skip
            kept = media.kept_episode(code)
            videos = media.placed_episode(code) if placed else []
            return kept or [
                video
                for video in videos
                    if not rule.label or self._rules[video].label == rule.label
            ]  # fmt: skip
        return []

    def _plain_copy(self, rule: Rule, copies: list[str]) -> str:
        """Return the one copy of `copies` without a label, when the label of
        each other copy passes `_stands_beside_plain`, or ''.

        A copy of a film takes the end of its new stem after the movie as
        its label. A kept copy of an episode takes the label of its rule.
        Each other copy counts only when its new stem is the new stem of the
        plain copy with its label after it (`_labelled`).
        """
        stems = [
            PurePosixPath(self._video_targets[copy]).stem for copy in copies
        ]
        if rule.movie:
            labels = [Film.of(rule).label_of(stem) for stem in stems]
        else:
            labels = [self._rules[copy].label for copy in copies]
        plain_stems = [
            stem
            for stem, label in zip(stems, labels, strict=True)
                if not label
        ]  # fmt: skip
        named = len(plain_stems) == 1 and all(
            stem == _labelled(rule, plain_stems[0], label)
            for stem, label in zip(stems, labels, strict=True)
        )
        beside = all(
            _stands_beside_plain(f'.{label}')
            for label in labels
                if label
        )  # fmt: skip
        return copies[stems.index(plain_stems[0])] if named and beside else ''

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


def _unplanned_stop(placements: dict[str, Placement]) -> str:
    """Return the stop of the unplanned files of `placements`, with the
    files of `Placement.left_readme` last."""
    readmes = [path for path in placements if placements[path].left_readme]
    others = [path for path in placements if path not in readmes]
    return '; '.join(
        stop.format(escaped(', '.join(paths)))
        for stop, paths in (
            (_UNPLANNED_STOP, others),
            (_LEFT_README_STOP, readmes),
        )
            if paths
    )  # fmt: skip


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


def leaves_folder(folder: Path, path: str) -> bool:
    """Return whether a relative path is not under a folder, by the test of
    `resolves_inside`. A path without an entry leaves the folder only at a
    link loop, or when a link on the path leads out of it.

    Parameters
    ----------
    folder
        The folder that must hold the path.
    path
        A path relative to `folder`.

    Returns
    -------
    bool
        Whether `path` resolves to a path, or meets a link loop, that is
        not under `folder`.
    """
    try:
        (folder / path).lstat()
    except OSError as error:
        return error.errno == ELOOP or not _resolves_under(
            folder, path, strict=False
        )
    return not resolves_inside(folder, path)


def _resolves_under(folder: Path, path: str, strict: bool) -> bool:
    """Return whether a relative path resolves under a folder. Only a
    `strict` test needs an entry at the path."""
    base = folder.parent.resolve() / folder.name
    try:
        return (folder / path).resolve(strict=strict).is_relative_to(base)
    except (OSError, RuntimeError):
        # On Python 3.12, Path.resolve raises RuntimeError at a link loop.
        return False


def resolves_inside(folder: Path, path: str) -> bool:
    """Return whether a relative path resolves under a folder. Each link
    resolves, but a folder that is itself a link holds no path. A path that
    does not resolve in full is not under the folder.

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
    return _resolves_under(folder, path, strict=True)


def removed_files(files: list[ListedFile]) -> frozenset[str]:
    """Return the paths of the listed `files` under `_removed`, with case
    folded."""
    return frozenset(
        listed.path.casefold()
        for listed in files
            if in_removed(listed.path)
    )  # fmt: skip


def rule_folder(rule: Rule) -> str:
    """Return the library folder that a rule targets."""
    if rule.movie:
        return Film.of(rule).folder
    if rule.show:
        return Layout('shows', rule.show).folder
    if rule.collection:
        return Film.of(rule).collection_folder
    return rule.other


def _image_ways(rows: list[Row]) -> str:
    """Return the way out for the `rows` of one new path, or an empty text
    when that path is not the path of an image, or when a row changes only
    the case of its path, because `check` refuses such a row."""
    extension = rows[0].new.rpartition('.')[2].lower()
    case_only = any(
        row.old != row.new and row.old.casefold() == row.new.casefold()
        for row in rows
    )
    if case_only or extension not in ACTOR_IMAGES:
        return ''
    return _APART_WAYS.format('')


def _in_collection_film(path: str) -> bool:
    """Return whether `path` lies in a film folder of a collection. `check`
    refuses such a folder with a kept file and without its video."""
    return read_path(path, (read_path(path).top,)).in_film


def _readme_path(folder: str) -> str:
    """Return the path of the README.md of `folder`."""
    return f'{folder}/README.md'


def _kodi_roots(rule: Rule, path: str) -> tuple[str, ...]:
    """Return the root elements of a Kodi `.nfo` file at `path` under
    `rule`: `movie` and `episodedetails` under a rule with `movie` or
    `collection`; under a rule with `show`, `tvshow` for `tvshow.nfo` in any
    case and `episodedetails` for another name; or none under another
    rule."""
    if rule.movie or rule.collection:
        return ('movie', 'episodedetails')
    if not rule.show:
        return ()
    if path.rpartition('/')[2].lower() == SHOW_NFO:
        return ('tvshow',)
    return ('episodedetails',)


def _script_note(count: int) -> str:
    """Return the note of the `count` subtitles that take `.ass` in place
    of another extension."""
    subtitles = 'subtitle' if count == 1 else 'subtitles'
    return (
        f'note: plan gives .ass to {count} {subtitles} with an ASS script '
        'under another extension'
    )


def _kept_script_note(count: int) -> str:
    """Return the note of the `count` subtitles with an ASS script that
    keep their extension."""
    subtitles = 'subtitle' if count == 1 else 'subtitles'
    return (
        f'note: plan keeps the extension of {count} {subtitles} with an ASS '
        'script: with .ass, 2 files take one name'
    )


def _unread_note(count: int) -> str:
    """Return the note of the `count` subtitles whose text copy does not
    read."""
    subtitles = 'subtitle' if count == 1 else 'subtitles'
    return (
        f'note: plan cannot read the start of {count} {subtitles}: an ASS '
        'script there keeps its extension'
    )


def _undecoded_note(count: int, path: str) -> str:
    """Return the note of the `count` new README.md files with a source
    that does not decode, such as the release note at `path`."""
    readmes = 'README.md file' if count == 1 else 'README.md files'
    return (
        f'note: the source of {count} {readmes} holds bytes that do not '
        f"decode, such as {escaped(path)}: set encoding = 'cp437' or 'cp1252' "
        'in the readme rule of the source'
    )


def _marked_note(count: int, path: str) -> str:
    """Return the note of the `count` new README.md files with a source
    whose text after its byte order mark does not decode, such as the
    release note at `path`."""
    readmes = 'README.md file' if count == 1 else 'README.md files'
    return (
        f'note: the source of {count} {readmes} holds text after its byte '
        f'order mark that does not decode, such as {escaped(path)}'
    )


def _late_note(count: int, path: str, video: str) -> str:
    """Return the note of the `count` late files that join a kept video,
    such as the file at `path` with its `video`."""
    joins = 'files join kept videos'
    if count == 1:
        joins = 'file joins a kept video'
    return (
        f'note: {count} late {joins}, such as {escaped(path)} with the video '
        f'{escaped(video)}; plan.tsv holds the full list'
    )


def _settled_note(count: int, case: str) -> str:
    """Return the note of the `count` copies cases that the plan does not
    open, such as the case with the id `case`."""
    episodes, copies = 'episodes', 'their copies keeps its name'
    if count == 1:
        episodes, copies = 'episode', 'its copies keeps its name'
    return (
        f'note: plan opens no copies case for {count} {episodes}, because '
        f'each of {copies}, such as {case}: to get such a case, give 1 of '
        'the copies a rule with another label, or write a [[ruling]] table '
        'with that id and without an outcome into the catalog'
    )


def _web_text_note(count: int, path: str) -> str:
    """Return the note of the `count` text files with a web address in
    their names that the plan removes, such as the file at `path`."""
    files = 'text files with a web address in their names'
    if count == 1:
        files = 'text file with a web address in its name'
    return (
        f'note: plan removes {count} {files}, such as {escaped(path)}; '
        'plan.tsv holds the full list'
    )


def _lossy_note(titles: dict[str, str]) -> str:
    """Return the note of 3 or more rules whose `titles`, by the `match` of
    the rule, lose a sign in their names: the first 3, and the count of the
    others."""
    names = [
        f"'{visible(title)}' of the rule '{escaped(match)}'"
        for match, title in titles.items()
    ]
    return (
        f'note: the titles of {len(titles)} rules lose a letter, a digit or '
        f'a symbol in their names: {first_of(names, 3)}: to set the words by '
        'hand, change the key title of each such rule in catalog.toml'
    )


def _starts_ass_script(text: str) -> bool:
    """Return whether the first line of `text` that is not empty is the
    first section name of an ASS script, after a byte order mark."""
    lines = text.removeprefix('\ufeff').splitlines()
    return next(filter(str.strip, lines), '').strip() == '[Script Info]'


def _rootless_note(count: int, empty: int) -> str:
    """Return the note of the `count` `.nfo` files without an XML root
    element that the plan removes, `empty` of them empty."""
    files = 'file' if count == 1 else 'files'
    return (
        f'note: plan removes {count} .nfo {files} without an XML root '
        f'element ({empty} empty): a damaged file looks the same; see the '
        'remove rows'
    )


def _lost_clause(keys: list[tuple[str, str]]) -> str:
    """Return the clause of the note on the old keys whose values the plan
    drops (`Carryover.lost_keys`)."""
    return (
        f'plan drops the entry or the CRC32 value of {_old_keys(keys)}, which '
        'no placed video takes'
    )


def _old_keys(keys: Iterable[tuple[str, str]]) -> str:
    """Return the first `KEY_COUNT` old keys, each with the INFO.yaml of its
    library folder, and the count of the others."""
    names = [
        f'{shown_key(key, quoted_if_needed)} of '
        f'{escaped(Layout.of(folder).info)}'
        for folder, key in keys
    ]
    return first_of(names, KEY_COUNT)


def _first_names(names: list[str]) -> str:
    """Return the first 3 of `names`, escaped, and the count of the others."""
    return first_of([*map(escaped, names)], 3)


def first_code_clause(videos: list[str]) -> str:
    """Return the clause of a note that names the `videos` that take only
    the first code of their old name."""
    names = first_of([*map(escaped, videos)], KEY_COUNT)
    if len(videos) == 1:
        return f'1 video gets only its first code: {names}'
    return f'{len(videos)} videos get only their first code: {names}'


def _valueless_note(count: int) -> str:
    """Return the note of the `count` videos whose entry in a new INFO.yaml
    holds no value."""
    videos = 'video' if count == 1 else 'videos'
    return (
        'note: plan writes an INFO.yaml entry without a value for '
        f'{count} {videos}'
    )


def _refused_clause(refused: dict[tuple[str, str], list[str]]) -> str:
    """Return the clause of the note on the old keys whose values do not go
    to the videos that they held (`Carryover.refused_keys`)."""
    videos = sorted({
        path
        for paths in refused.values()
        for path in paths
    })  # fmt: skip
    return (
        f'no value of {_old_keys(refused)} goes to {_first_names(videos)}: '
        'each of them shares an old key with another video or takes another '
        'number from its rule'
    )


def _sets_subtitle_key(rule: Rule | None) -> bool:
    """Return whether a rule sets `language`, `region`, `role` or
    `tagless`."""
    if rule is None:
        return False
    return rule.role is not None or bool(
        rule.language or rule.region or rule.tagless
    )


def _has_library_names(path: str) -> bool:
    """Return whether each part of `path` fits `NAME`, and no word of it is
    `sample`, which `check` refuses in a new path."""
    fits = all(map(NAME.fullmatch, path.split('/')))
    return fits and 'sample' not in re.split('[/.]', path)


def _labelled(rule: Rule, stem: str, label: str) -> str:
    """Return `stem`, the stem of the plain copy of the film or the episode
    of `rule`, with the label of another copy after it, if any."""
    if rule.movie:
        return Film(stem, label).stem
    return f'{stem}.{label}' if label else stem


def _artwork_target(path: str, rule: Rule, extension: str) -> str:
    """Return the new path of one artwork file of a movie, or of one actor
    image of a show."""
    name = path.rsplit('/', 1)[-1]
    if '/.actors/' in f'/{path}':
        if rule.movie:
            return Film.of(rule).actor_path(name)
        return f'{rule_folder(rule)}/.actors/{name}'
    return Film.of(rule).picture_path(path, extension)


def _image_target(path: str, new: str) -> str:
    """Return `new`, the new path of the image at `path`, or `path` when the
    two differ only in case and `path` fits `_KEPT_CASE`, because `check`
    refuses a move that changes only the case."""
    case_only = new != path and new.casefold() == path.casefold()
    return path if case_only and _KEPT_CASE.search(path) else new


def _labelled_beside(labelled: StagedCopy, other: StagedCopy) -> str:
    """Return a labelled film copy with its label and another copy, as a stop
    line shows them."""
    return (
        f'{quoted_if_needed(labelled.source)} with the label '
        f'{_film_label(labelled)!r} beside {quoted_if_needed(other.source)}'
    )


def _film_label(copy: StagedCopy) -> str | None:
    """Return the words of the new stem of a film copy after the name of its
    film folder, without the order tag of a film of a collection: '' for the
    plain copy, and None when the stem does not start with that name."""
    folder = f'.{PurePosixPath(copy.folder).name}'
    words = PurePosixPath(copy.new).stem.split('.')
    for end in range(len(words), 0, -1):
        if folder.endswith(f'.{".".join(words[:end])}'):
            return '.'.join(words[end:])
    return None


def _rest(first: StagedCopy, second: StagedCopy) -> str:
    """Return the end of the new stem of `second` after the new stem of
    `first`."""
    stem = PurePosixPath(second.new).stem
    return stem.removeprefix(PurePosixPath(first.new).stem)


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


def _copy_order(path: str) -> tuple[bool, int, str]:
    """Return the sort key that puts the copies of an episode in the order
    of the number of the `CopyLabel` in their old names. A name without a
    number goes last."""
    number = CopyLabel(PurePosixPath(path).stem).number
    return not number, number, path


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
    return len(_parts_3d(name))


def _parts_3d(name: str) -> list[str]:
    """Return each 3D part of the words of `name` in the order
    `3d.<layout>`. The layout word directly after `3d` goes before the one
    directly before it."""
    words = ['', *name.split('.'), '']
    return [
        f'3d.{after if after in LAYOUT_WORDS else before}'
        for before, word, after in zip(words, words[1:], words[2:])
            if word == '3d'
            and (before in LAYOUT_WORDS or after in LAYOUT_WORDS)
    ]  # fmt: skip


def label_3d(name: str) -> str:
    """Return the 3D label that a file name holds.

    Parameters
    ----------
    name
        The name of a file, in any letter case and with any signs between
        its words.

    Returns
    -------
    str
        The last 3D part of `name` in the order `3d.<layout>`, because a
        label follows the title. Without a 3D part, the last half layout
        word gives the label, because it names a 3D layout alone, or the
        text is empty. The 2 words of `half.tab` or `half.ou` name a layout
        only beside a word `3d` in `name`. An over-under word counts as `tab`
        (`LAYOUT_FORM`).
    """
    words = _JOINED_3D.sub('3d.', re.sub('[^a-z0-9]+', '.', name.lower()))
    if '3d' not in words.split('.'):
        words = _TITLE_HALF.sub('', words)
    text = LAYOUT_FORM.sub(_layout_word, words)
    halves = [f'3d.{word}' for word in text.split('.') if word in _HALF_WORDS]
    parts = _parts_3d(text) or halves
    return parts[-1] if parts else ''


def _layout_word(form: re.Match[str]) -> str:
    """Return the word of `LAYOUT_WORDS` of a match of `LAYOUT_FORM`."""
    half = 'h' if form[1] else ''
    return f'{half}{form[2].replace("ou", "tab")}'


def stems_collide(
    folder: str,
    first: str,
    second: str,
    new_stems: Collection[str],
    collections: Collection[str],
) -> bool:
    """Return whether one video stem starts a longer stem of its folder, and
    the two must not stand together.

    `plan` and `check` both apply this rule. Two stems that the library
    already holds pass. Kodi does not scan `extras/`, so a pair there passes.

    Parameters
    ----------
    folder
        The library folder of the two videos.
    first
        The stem that can start the other stem.
    second
        The other stem.
    new_stems
        The stems that the plan writes.
    collections
        The names of the collection folders.

    Returns
    -------
    bool
        True when `second` is `first` with more text after it, at least one
        of the two is new, and `second` is not a labelled copy that can stand
        beside `first`.
    """
    return (
        first != second
        and second.startswith(first)
        and (first in new_stems or second in new_stems)
        and not lies_in_extras(folder, collections)
        and not _labelled_beside_plain(folder, first, second)
    )


def _labelled_beside_plain(folder: str, first: str, second: str) -> bool:
    """Return whether the stem `second` is a labelled copy beside the
    plain stem `first`: `_stands_beside_plain` must pass the label, and
    outside `shows/`, Kodi must read one film from both stems: the same
    title and the same year."""
    place = read_path(f'{folder}/{second}')
    return _stands_beside_plain(second[len(first) :]) and (
        (place.side == 'shows' and bool(place.inner))
        or clean_title(first) == clean_title(second)
    )


def _stands_beside_plain(label: str) -> bool:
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


def matching_video(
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


def _coded_videos(videos: list[str], wanted: ReleaseName) -> list[str]:
    """Return the videos of `videos` of the episode that `wanted` names."""
    return [
        video
        for video in videos
            if _same_episode({PurePosixPath(video).stem: video}, wanted)
    ]  # fmt: skip


def _named_videos(videos: list[str], key: str) -> list[str]:
    """Return the videos of `videos` whose stem starts with the folder
    `key` of a subtitle (`_starts_with_key`)."""
    return [
        video
        for video in videos
            if _starts_with_key(PurePosixPath(video).stem, key)
    ]  # fmt: skip


def _starts_with_key(stem: str, key: str) -> bool:
    """Whether `stem` starts with `key`, letter case ignored, and the key
    ends at the end of a word of `stem`."""
    text, start = stem.casefold(), key.casefold()
    whole = not text[len(start) : len(start) + 1].isalnum()
    return whole and text.startswith(start)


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
    rows = [row.rstrip(' \t') for row in plain.split('\n')]
    lines = '\n'.join(rows).strip('\n').split('\n')
    return '\n'.join(map(escaped, lines)) + '\n'

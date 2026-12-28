"""The invariants that every plan table keeps."""

import re
from collections import Counter
from collections.abc import Container, Iterable
from errno import ENAMETOOLONG
from functools import cached_property, partial
from json import dumps
from os import X_OK, access
from pathlib import Path

from .apply import counted
from .catalog import (
    FILM_FOLDER,
    ORDER,
    ORDER_FORM,
    RULING_ID,
    Catalog,
)
from .controls import escaped, quoted_if_needed
from .episode_name import EpisodeName
from .folder_name import FolderName
from .info import (
    Code,
    InfoItem,
    InfoText,
    covers,
    episodes_stop,
    key_owner,
)
from .kodi import clean_title, episodes, stacks
from .library import (
    Row,
    count_3d_parts,
    emptied_folders,
    leaves_folder,
    resolves_inside,
    stems_collide,
)
from .listing import DriveListing, path_problem
from .names import (
    MOVIE_FOLDER,
    NAME_LIMIT,
    broken_name,
    holds_sample,
    long_names,
    name_size,
)
from .nfo import NFO_LIMIT
from .parts import PartName, PartSet
from .paths import (
    REMOVED,
    VIDEOS,
    Layout,
    collection_folders,
    collections_of,
    in_removed,
    is_video,
    lies_in_extras,
    nomedia_extras,
    read_path,
    single_film_folders,
)
from .placement import (
    IMAGES,
    LABEL_NUMBER_TAGS,
    SUBTITLES,
    TOOL_TAGS,
)
from .plan_rows import PlanRows, row_rule, table_rows, well_formed
from .standing import Standing
from .wholefile import SHOWN_PATH

# The episode code of a video name. `check` reads it apart from `plan`,
# so that it verifies what `plan` wrote. Only the digits 0 to 9 are digits
# of a code, as in `EpisodeName`.
_EPISODE_NAME = re.compile(r'\.s(\d+)((?:e\d+)+)\.', re.ASCII)
_LONG_NUMBER = re.compile(rf'\d{{{NAME_LIMIT + 1}}}')
FILE_ACTIONS = frozenset(('move', 'remove', 'delete', 'keep'))
VIDEO_EXTENSIONS = tuple(f'.{extension}' for extension in VIDEOS)
# A library folder, the first episode and the count of episodes.
type _FolderCode = tuple[str, Code, int]
SUBTITLE_EXTENSIONS = tuple(f'.{extension}' for extension in SUBTITLES)
_IMAGE_EXTENSIONS = tuple(f'.{extension}' for extension in IMAGES)
# The way out of a new file beside a kept file for the same use.
_REMOVE_ONE = "give 1 of the 2 a rule with action = 'remove'"


class PlanCheck:
    """A plan table, checked against the listing that it plans, the
    preview folder beside it, and optionally a second preview folder for
    the `INFO.yaml` cover test, the catalog that the plan read, and the
    library files that the plan leaves in its folders."""

    def __init__(
        self,
        listing: DriveListing,
        lines: list[str],
        preview: Path,
        second_preview: Path | None = None,
        catalog: Catalog | None = None,
        option: str = '--listing',
        standing: Standing | None = None,
    ) -> None:
        self._listing = listing
        self._lines = lines
        self._preview = preview
        self._second_preview = second_preview
        self._catalog = catalog
        self._option = option
        self._standing = standing

    @property
    def problems(self) -> list[str]:
        """Each broken invariant, as one line of text. With a line of
        `_long_number_problems`, no other test reads the paths."""
        if self._long_number_problems:
            return self._long_number_problems
        return [
            *self._line_problems,
            *self._row_problems,
            *self._ruling_problems,
            *self._path_problems,
            *self._long_name_problems,
            *self._preview_path_problems,
            *self._missing_file_problems,
            *self._second_path_problems,
            *self._file_problems,
            *self._shared_problems,
            *self._case_problems,
            *self._library_case_problems,
            *self._delete_problems,
            *self._name_problems,
            *self._two_3d_problems,
            *self._sample_problems,
            *self._kodi_problems,
            *self._show_name_problems,
            *self._cover_problems,
            *self._repeated_key_problems,
            *self._film_line_problems,
            *self._episode_line_problems,
            *self._kept_key_problems,
            *self._both_preview_problems,
            *self._copy_problems,
            *self._width_problems,
            *self._order_problems,
            *self._prefix_problems,
            *self._equal_stem_problems,
            *self._stack_problems,
            *self._part_problems,
            *self._subtitle_problems,
            *self._image_problems,
            *self._film_nfo_problems,
            *self._show_film_problems,
            *self._folder_problems,
        ]

    @property
    def _line_problems(self) -> list[str]:
        """Lines of the table without exactly four fields."""
        return [
            f'bad line {number}: {counted(len(fields), "field")}'
            for number, fields in enumerate(self._fields, start=1)
                if len(fields) != len(Row._fields)
        ]  # fmt: skip

    @cached_property
    def _rows(self) -> list[Row]:
        """The rows of the lines with exactly four fields."""
        return table_rows(self._lines)

    @property
    def _own(self) -> PlanRows:
        """The rows of the table, by what `apply` does with them."""
        return PlanRows(self._rows)

    @property
    def _fields(self) -> list[list[str]]:
        """The tab-separated fields of each line of the table."""
        return [line.split('\t') for line in self._lines]

    @property
    def _row_problems(self) -> list[str]:
        """Rows with an unknown action or a wrong pair of paths, with the
        paths that the action takes."""
        return [
            (
                f'bad row: {" ".join(filter(None, row[:3]))}; '
                f'{row_rule(row.action)}'
            )
            for row in self._rows
                if not well_formed(row)
        ]  # fmt: skip

    @property
    def _ruling_problems(self) -> list[str]:
        """Rows with a ruling that `RULING_ID` does not match in full."""
        return [
            f'row has a bad ruling {row.ruling!r}: {row.old or row.new}'
            for row in self._rows
                if row.ruling and not RULING_ID.fullmatch(row.ruling)
        ]  # fmt: skip

    @property
    def _path_problems(self) -> list[str]:
        """Paths of the rows that are absolute, have a `.`, `..` or empty
        part, or hold a control character, U+FFFE, or U+FFFF."""
        return [
            problem
            for row in self._rows
            for path in _row_paths(row)
                if (problem := path_problem(path))
        ]  # fmt: skip

    @property
    def _long_number_problems(self) -> list[str]:
        """Rows with a number of more than `NAME_LIMIT` digits in a path. No
        file name can hold such a number, and Python can refuse to read
        it."""
        return [
            (
                f'number of over {NAME_LIMIT} digits in a path of the row: '
                f'{row.action} {_quoted(row.old or row.new)}; correct the '
                'path in plan.tsv, or write the plan again'
            )
            for row in self._rows
                if any(map(_LONG_NUMBER.search, (row.old, row.new)))
        ]  # fmt: skip

    @property
    def _long_name_problems(self) -> list[str]:
        """New paths of the rows with a name past `NAME_LIMIT` bytes, with
        the size of the longest name. A common filesystem refuses such a
        name."""
        return [
            (
                f'new path holds a name of {size} bytes: {path}; a name of '
                f'at most {NAME_LIMIT} bytes'
            )
            for path, size in self._long_name_sizes.items()
        ]

    @cached_property
    def _long_name_sizes(self) -> dict[str, int]:
        """The size in bytes of the longest name past `NAME_LIMIT` of each
        new path of the rows that holds such a name."""
        return {
            row.new: max(map(name_size, names))
            for row in self._rows
                if (names := long_names(row.new))
        }  # fmt: skip

    @property
    def _preview_path_problems(self) -> list[str]:
        """Planned `INFO.yaml` paths that resolve outside the preview
        folder."""
        return [
            f'preview path leaves the preview folder: {path}'
            for path in self._preview_folder.leaving_paths
        ]

    @cached_property
    def _preview_folder(self) -> '_PreviewFolder':
        """The preview folder of the plan, with the paths of
        `_planned_info_paths`."""
        return _PreviewFolder(self._preview, self._planned_info_paths)

    @property
    def _missing_file_problems(self) -> list[str]:
        """Create rows whose file is not in the preview folder of the plan.
        `apply` copies each new file from that folder alone."""
        return [
            (
                'create row without its file in the preview folder of the '
                f'plan: {path}; put the file there, or run plan again with '
                'the listing and the catalog of this plan'
            )
            for path in self._created_folder.missing_paths
        ]

    @cached_property
    def _created_folder(self) -> '_PreviewFolder':
        """The preview folder of the plan, with the paths of
        `_created_file_paths`."""
        return _PreviewFolder(self._preview, self._created_file_paths)

    @property
    def _created_file_paths(self) -> list[str]:
        """The paths of `_created_paths` that pass the path tests, sorted.
        A path of `_long_name_sizes` or of the `leaving_paths` of
        `_preview_folder` is left out, because it has a line of its own."""
        return sorted(
            path
            for path in self._created_paths
                if path
                and not path_problem(path)
                and path not in self._long_name_sizes
                and path not in self._preview_folder.leaving_paths
        )  # fmt: skip

    @property
    def _second_path_problems(self) -> list[str]:
        """Planned `INFO.yaml` paths that resolve outside the second
        preview folder."""
        return [
            f'--preview path leaves its folder: {path}'
            for path in self._second_folder.leaving_paths
        ]

    @cached_property
    def _second_folder(self) -> '_PreviewFolder':
        """The second preview folder, with the paths of
        `_second_info_paths`."""
        return _PreviewFolder(self._second_preview, self._second_info_paths)

    @property
    def _file_problems(self) -> list[str]:
        """Listed files outside `_removed` that do not appear exactly once,
        and listed files under `_removed` that a row names. A new path
        names such a file with case ignored."""
        counts = Counter(
            row.old for row in self._rows if row.action in FILE_ACTIONS
        )
        listed = [listed.path for listed in self._listing.files]
        unlisted = sorted(set(counts) - set(listed))
        return [
            *(
                f'file appears {counts[path]} times: {path}'
                for path in listed
                    if not in_removed(path)
                    and counts[path] != 1
            ),
            *(
                f'row for a listed file under _removed: {path}'
                for path in listed
                    if in_removed(path)
                    and counts[path]
            ),
            *(
                (
                    f'new path meets a listed file under _removed: {row.new}; '
                    f'{self._listed_spelling(row.new)}'
                )
                for row in self._rows
                    if row.new.casefold() in self._removed_files
            ),
            *(
                (
                    f'row for an unlisted file: {path}; not a file in '
                    f'{self._option}: run plan'
                )
                for path in unlisted
            ),
        ]  # fmt: skip

    def _listed_spelling(self, path: str) -> str:
        """Return `path` when the listing holds that spelling under
        `_removed`, or else the first listed spelling of `path` with case
        ignored."""
        listed = self._removed_files[path.casefold()]
        return path if path in listed else listed[0]

    @cached_property
    def _removed_files(self) -> dict[str, list[str]]:
        """The listed spellings of each listed file under `_removed`, in
        sorted order, by path with case folded."""
        spellings: dict[str, list[str]] = {}
        for path in sorted(listed.path for listed in self._listing.files):
            if in_removed(path):
                spellings.setdefault(path.casefold(), []).append(path)
        return spellings

    @property
    def _shared_problems(self) -> list[str]:
        """New paths that more than one row takes, with the old path of
        each of the rows."""
        return [
            (
                f'new path used {len(paths)} times: {path}; rows of '
                f'{" and ".join(sorted(paths))}'
            )
            for path, paths in self._new_path_olds.items()
                if len(paths) > 1
        ]  # fmt: skip

    @property
    def _new_path_olds(self) -> dict[str, list[str]]:
        """The old path of each row, by the new path of the row. A row
        without an old path, such as a `create` row, gives its action in
        its place."""
        olds: dict[str, list[str]] = {}
        for row in self._rows:
            if row.new:
                olds.setdefault(row.new, []).append(row.old or row.action)
        return olds

    @property
    def _case_problems(self) -> list[str]:
        """Paths that meet on a filesystem that ignores case. A kept path
        meets another path only as a new path, because its file stays."""
        spellings: dict[str, set[str]] = {}
        for row in self._rows:
            if row.new:
                spellings.setdefault(row.new.casefold(), set()).add(row.new)
        # Two kept paths do not meet, because both files stay.
        problems = [
            f'new paths differ only in case: {" and ".join(sorted(names))}'
            for names in spellings.values()
                if len(names) > 1
                and not names.issubset(self._own.kept)
        ]  # fmt: skip
        olds = {
            row.old.casefold(): (index, row.old)
            for index, row in enumerate(self._rows)
                if row.action in ('move', 'remove', 'delete')
        }  # fmt: skip
        for index, row in enumerate(self._rows):
            met = olds.get(row.new.casefold()) if row.new else None
            if met and met[0] > index:
                problems.append(
                    f'new path {row.new} meets the old path of a later row: '
                    f'{met[1]}'
                )
            elif met and met[0] == index and row.old == row.new:
                problems.append(
                    f'move row onto its own path: {row.new}: '
                    'give the file a keep rule'
                )
            elif met and met[0] == index:
                problems.append(
                    'old and new paths differ only in case: '
                    f'{met[1]} and {row.new}'
                )
        return problems

    @property
    def _library_case_problems(self) -> list[str]:
        """Library folders that differ from a folder of the plan only in
        letter case."""
        if self._standing is None:
            return []
        return [
            (
                f'library folder differs only in case: {_quoted(folder)} and '
                f'{planned}; rename the library folder to {planned}, and '
                'make a new save file'
            )
            for folder, planned in self._standing.case_pairs
        ]

    @property
    def _delete_problems(self) -> list[str]:
        """New paths that meet the old path of an earlier delete row, with
        case ignored. `_case_problems` reports a later row."""
        problems = []
        deleted: dict[str, str] = {}
        for row in self._rows:
            old = deleted.get(row.new.casefold())
            if old:
                problems.append(
                    f'new path {row.new} meets the old path of a delete row: '
                    f'{old}'
                )
            if row.action == 'delete':
                deleted[row.old.casefold()] = row.old
        return problems

    @property
    def _name_problems(self) -> list[str]:
        """New library paths that break the name rules, with the first part
        of the path that breaks them."""
        return [
            (
                f'name breaks the rules: {path}; {name}: use words of a-z '
                'and 0-9, with a dot or a dash between two words'
            )
            for path in self._own.library_paths
                if (name := broken_name(path)) is not None
        ]  # fmt: skip

    @property
    def _two_3d_problems(self) -> list[str]:
        """New names of videos that hold two or more 3D parts."""
        return [
            f'two 3D parts in the name: {path}'
            for path in self._own.library_paths
                if path.endswith(VIDEO_EXTENSIONS)
                and count_3d_parts(path.rpartition('/')[2]) > 1
        ]  # fmt: skip

    @property
    def _sample_problems(self) -> list[str]:
        """New paths outside `_removed` with a part `sample`, case ignored.
        A kept path does not count."""
        return [
            f'sample in path: {row.new}'
            for row in self._rows
                if row.action != 'keep'
                and not row.new.startswith(REMOVED)
                and holds_sample(row.new)
        ]  # fmt: skip

    @property
    def _kodi_problems(self) -> list[str]:
        """Show, movie, and collection film names that Kodi reads
        otherwise than planned. A video below a folder of `movies/`, outside
        its `extras/`, gets `video below a movie folder`, and a video below
        the film folder or in the `extras/` folder of a collection gets
        none."""
        problems = []
        for path in self._own.library_paths:
            if not path.endswith(VIDEO_EXTENSIONS):
                continue
            place = read_path(path)
            folder = path.rpartition('/')[0]
            top = '/'.join(path.split('/')[:3])
            if place.side == 'shows' and not place.in_extras:
                problems.extend(_episode_problems(path))
            elif folder in self._collection_movies:
                movie = self._collection_movies[folder]
                problems.extend(_reading_problems(path, movie))
            elif (
                place.side == 'movies'
                and top not in self._collection_movies
                and top not in self._collection_extras
            ):
                problems.extend(_movie_problems(path))
        return problems

    @property
    def _show_name_problems(self) -> list[str]:
        """The folders of `_new_shows` from whose names Kodi reads another
        title, without a name past `NAME_LIMIT`, which `_long_name_problems`
        refuses."""
        return [
            _reading_line(f'shows/{name}', clean_title(name))
            for name in sorted(self._new_shows)
                if name_size(name) <= NAME_LIMIT
                and FolderName(name).misread_title
        ]  # fmt: skip

    @property
    def _new_shows(self) -> set[str]:
        """The name of each folder of `shows/` that gets a new path and that
        holds no file of the listing or of the library."""
        listed = [listed.path for listed in self._listing.files]
        held = _show_names([*listed, *self._standing_paths])
        return _show_names(self._own.library_paths) - held

    @cached_property
    def _collection_extras(self) -> set[str]:
        """The `extras/` folder of each collection folder of the plan or of
        the listing, and each `extras/` folder of a collection with a
        `.nomedia` file. Kodi reads no video of a folder with that file."""
        return {
            Layout.of(folder).extras for folder in self._all_collections
        } | self._nomedia_extras

    @property
    def _all_collections(self) -> set[str]:
        """The collection folders of the plan and of the listing."""
        return self._collections | self._listed_collections

    @property
    def _listed_collections(self) -> set[str]:
        """The collection folders of the listing: each folder of `movies/`
        above a film folder with a listed video, and without a listed video
        of its own."""
        return collection_folders(self._listed_video_folders)

    @cached_property
    def _listed_video_folders(self) -> dict[str, list[str]]:
        """The listed videos outside `extras/`, by their library folder."""
        return _videos_by_folder([
            listed.path
            for listed in self._listing.files
                if '/extras/' not in listed.path
        ])  # fmt: skip

    @property
    def _nomedia_extras(self) -> set[str]:
        """The `extras` folders two levels below `movies/` with a kept or a
        new `.nomedia` file, apart from the `extras` folder of a single
        film."""
        return nomedia_extras(
            [*self._own.library_paths, *self._own.kept],
            self._single_film_folders,
        )

    @property
    def _single_film_folders(self) -> set[str]:
        """The folders of `movies/` with a kept or a new video of their
        own."""
        return single_film_folders(
            path
            for path in [*self._own.library_paths, *self._own.kept]
                if path.endswith(VIDEO_EXTENSIONS)
        )  # fmt: skip

    @cached_property
    def _movie_info_paths(self) -> list[str]:
        """The new paths of the create rows of an `INFO.yaml` in a folder
        of `movies/` that pass the path tests, so that each read stays in
        the preview folder."""
        return [
            row.new
            for row in self._rows
                if row.action == 'create'
                and (place := read_path(row.new)).side == 'movies'
                and place.inner == 'INFO.yaml'
                and not path_problem(row.new)
        ]  # fmt: skip

    @cached_property
    def _planned_infos(self) -> dict[str, InfoText]:
        """The text of each planned `INFO.yaml` of the preview folder that
        a test reads, by its path: the texts of `_preview_folder`.

        Raises
        ------
        ValueError
            A preview file is not UTF-8, or holds more than `NFO_LIMIT` bytes.
            The tool cannot read a preview file, or cannot enter a folder on
            its path.
        """
        return self._preview_folder.read_texts()

    @property
    def _planned_info_paths(self) -> list[str]:
        """The paths of the planned `INFO.yaml` files that the tests read,
        each once: the paths of `_movie_info_paths`, then the file of each
        library folder of `_placed_videos`, then each path of `_kept_keys`,
        then each path of `_created_info_paths`."""
        return list(
            dict.fromkeys(
                self._movie_info_paths
                + [Layout.of(folder).info for folder in self._placed_videos]
                + [*self._kept_keys]
                + self._created_info_paths
            )
        )

    @cached_property
    def _placed_videos(self) -> dict[str, list[str]]:
        """The new paths of the videos that move rows place in a library
        folder, then of `_paths_in_place`, by the folder. Each path passes
        the path tests."""
        return _videos_by_folder(
            [
                row.new
                for row in self._own.library_rows
                    if row.action == 'move' and not path_problem(row.new)
            ]
            + self._paths_in_place
        )  # fmt: skip

    @cached_property
    def _paths_in_place(self) -> list[str]:
        """The paths of the keep rows in a Kodi library whose first fitting
        rule of the catalog holds no action, and that pass the path tests:
        the files that their rules place at the paths that they have. Empty
        without a catalog."""
        if self._catalog is None:
            return []
        return [
            path
            for path in self._own.kept
                if read_path(path).side
                and (rule := self._catalog.rule(path))
                and not rule.action
                and not path_problem(path)
        ]  # fmt: skip

    @cached_property
    def _kept_keys(self) -> dict[str, list[str]]:
        """The kept keys of each `INFO.yaml` of `_rule_keys` that a create
        row writes again, by its path, without each key that `_carried`
        finds."""
        return {
            path: [key for key in keys if not self._carried(path, key)]
            for path, keys in self._rule_keys.items()
                if path in self._created_paths
        }  # fmt: skip

    @property
    def _rule_keys(self) -> dict[str, tuple[str, ...]]:
        """The `kept_entries` of the first fitting rule of the catalog for
        each `INFO.yaml` in a Kodi library that a remove or delete row takes,
        by its path. Each path passes the path tests. Empty without a
        catalog."""
        if self._catalog is None:
            return {}
        return {
            row.old: tuple(rule.kept_entries)
            for row in self._rows
                if row.action in ('remove', 'delete')
                and row.old.endswith('/INFO.yaml')
                and read_path(row.old).side
                and (rule := self._catalog.rule(row.old))
                and rule.kept_entries
                and not path_problem(row.old)
        }  # fmt: skip

    def _carried(self, path: str, key: str) -> bool:
        """Return whether a move row takes the owner of `key`, a kept key
        of the `INFO.yaml` at `path` (`key_owner` on `_old_paths`). The
        cover test holds that video at its new path."""
        folder = path.rpartition('/')[0]
        return key_owner(self._old_paths, folder, key) in self._moved_paths

    @cached_property
    def _carried_paths(self) -> set[str]:
        """The new path of each file that takes its kept entry along: the
        move rows of `_kept_owners`."""
        return {
            row.new
            for row in self._rows
                if row.action == 'move'
                and row.old in self._kept_owners
        }  # fmt: skip

    @cached_property
    def _kept_owners(self) -> set[str]:
        """The old path of the owner of each key of `_rule_keys`
        (`key_owner` on `_old_paths`), and '' for a key without one. `plan`
        carries only an entry of the `INFO.yaml` of a library folder, and
        only under a key without a folder part."""
        return {
            key_owner(self._old_paths, folder, key)
            for path, keys in self._rule_keys.items()
                if (folder := path.rpartition('/')[0])
                in self._old_video_folders
            for key in keys
                if '/' not in key
        }  # fmt: skip

    @cached_property
    def _old_paths(self) -> frozenset[str]:
        """The old path of each row that has one."""
        return frozenset(
            row.old
            for row in self._rows
                if row.old
        )  # fmt: skip

    @cached_property
    def _old_video_folders(self) -> set[str]:
        """The library folder of each video of `_old_paths`."""
        return {*_videos_by_folder([*self._old_paths])}

    @cached_property
    def _moved_paths(self) -> list[str]:
        """The old paths of the move rows."""
        return [
            row.old
            for row in self._rows
                if row.action == 'move'
        ]  # fmt: skip

    @cached_property
    def _created_paths(self) -> set[str]:
        """The new paths of the create rows."""
        return {
            row.new
            for row in self._rows
                if row.action == 'create'
        }  # fmt: skip

    @cached_property
    def _created_info_paths(self) -> list[str]:
        """The new paths of the create rows of an `INFO.yaml` that pass the
        path tests."""
        return [
            row.new
            for row in self._rows
                if row.action == 'create'
                and row.new.endswith('/INFO.yaml')
                and not path_problem(row.new)
        ]  # fmt: skip

    @cached_property
    def _collection_movies(self) -> dict[str, str]:
        """The movie of each film folder of a collection, by folder: the
        folder name without its order tag."""
        return {
            folder: folder.rpartition('/')[2].removeprefix(
                f'{tag}.' if tag else ''
            )
            for folder, tag in self._order_tags.items()
        }

    @property
    def _cover_problems(self) -> list[str]:
        """Videos that no key under `files` of the `INFO.yaml` of their
        library folder in `_cover_infos` covers. A folder without such a
        file is left out."""
        return [
            f'video without an INFO.yaml entry: {path}'
            for folder, paths in self._placed_videos.items()
                if (info := self._cover_infos.get(Layout.of(folder).info))
            for path in paths
                if not covers(info.entries, _info_item(path, folder))
        ]  # fmt: skip

    @property
    def _cover_infos(self) -> dict[str, InfoText]:
        """The planned `INFO.yaml` texts of the cover test, by path: each
        text of `_planned_infos`, then each text of `_second_infos`."""
        return {**self._planned_infos, **self._second_infos}

    @cached_property
    def _second_infos(self) -> dict[str, InfoText]:
        """The texts of `_second_folder` whose path `_planned_infos` does
        not hold, by their path. Without a file of `_second_folder`,
        `_planned_infos` is not read.

        Raises
        ------
        ValueError
            A file is not UTF-8, or holds more than `NFO_LIMIT` bytes. The
            tool cannot read a file, or cannot enter a folder on its path.
        """
        if not self._second_folder.files:
            return {}
        return self._second_folder.read_texts(skipped=self._planned_infos)

    @property
    def _second_info_paths(self) -> list[str]:
        """The `INFO.yaml` path of each library folder of
        `_placed_videos`, then each path of `_kept_keys`, each once, or
        none without a second preview folder."""
        if self._second_preview is None:
            return []
        return list(
            dict.fromkeys(
                [Layout.of(folder).info for folder in self._placed_videos]
                + [*self._kept_keys]
            )
        )

    @property
    def _repeated_key_problems(self) -> list[str]:
        """Keys that `files` of a planned `INFO.yaml` in `_cover_infos`
        holds more than one time."""
        return [
            f'INFO.yaml key used {count} times: {key} in {path}'
            for path, info in self._cover_infos.items()
            for key, count in info.repeated_keys.items()
        ]  # fmt: skip

    @property
    def _film_line_problems(self) -> list[str]:
        """Planned `INFO.yaml` files below `movies/` in `_cover_infos` that
        hold the line `held_titles` of a show."""
        return [
            (
                f'held_titles in the INFO.yaml of a film folder: {path}; '
                'take the line out of the planned file'
            )
            for path, info in self._cover_infos.items()
                if read_path(path).side == 'movies'
                and info.held_titles
        ]  # fmt: skip

    @property
    def _episode_line_problems(self) -> list[str]:
        """The stop of each line `episodes` of a planned `INFO.yaml` in
        `_cover_infos` that does not fit the name of its key
        (`episodes_stop`). A kept entry stands as it is, under a key of
        `_kept_keys` or under the new name of a file of `_carried_paths`."""
        stops = []
        for path, info in self._cover_infos.items():
            folder = path.rpartition('/')[0]
            carried = self._carried_paths.intersection(
                self._placed_videos.get(folder, ())
            )
            kept = {
                *self._kept_keys.get(path, ()),
                *(new.rpartition('/')[2] for new in carried),
            }
            for key, value in info.episode_lines.items():
                if key in kept:
                    continue
                codes = _info_item(f'{folder}/{key}', folder).codes
                stops.append(episodes_stop(value, codes, key, path))
        return [stop for stop in stops if stop]

    @property
    def _kept_key_problems(self) -> list[str]:
        """Kept keys of `_kept_keys` that are not a key under `files` of
        the planned `INFO.yaml` of their path in `_cover_infos`. A path
        without such a file is left out."""
        return [
            f'planned INFO.yaml without a kept entry: {key} in {path}'
            for path, keys in self._kept_keys.items()
                if (info := self._cover_infos.get(path))
            for key in keys
                if key not in info.entries
        ]  # fmt: skip

    @property
    def _both_preview_problems(self) -> list[str]:
        """Planned `INFO.yaml` files that both preview folders hold."""
        return [
            f'INFO.yaml in both preview folders: {path}'
            for path in self._second_folder.files
                if path in self._planned_infos
        ]  # fmt: skip

    @property
    def _copy_problems(self) -> list[str]:
        """Videos of `_unkeyed_episodes` that share their folder and their
        episode code with another video there."""
        return [
            f'video without its own INFO.yaml key: {path}'
            for paths in self._unkeyed_episodes.values()
                if len(paths) > 1
            for path in paths
        ]  # fmt: skip

    @property
    def _unkeyed_episodes(self) -> dict[_FolderCode, list[str]]:
        """The paths of the videos of `_placed_videos`, then of
        `_kept_videos`, that hold an episode code and that a key under
        `files` of the planned `INFO.yaml` of their folder covers, but not
        the key of their file name, by `_FolderCode`. A kept video joins
        only a group that holds a video of `_placed_videos`."""
        groups: dict[_FolderCode, list[str]] = {}
        for folder, placed in self._placed_videos.items():
            info = self._planned_infos.get(Layout.of(folder).info)
            if not info:
                continue
            for path in placed + self._kept_videos.get(folder, []):
                item = _info_item(path, folder)
                key = (folder, item.code, item.count)
                if (
                    item.code
                    and item.name not in info.entries
                    and covers(info.entries, item)
                    and (path in placed or key in groups)
                ):
                    groups.setdefault(key, []).append(path)
        return groups

    @cached_property
    def _kept_videos(self) -> dict[str, list[str]]:
        """The paths of the videos that keep rows leave in a library
        folder, by the folder, without the paths of `_paths_in_place`."""
        return _videos_by_folder([
            path
            for path in self._own.kept
                if path not in self._paths_in_place
        ])  # fmt: skip

    @property
    def _width_problems(self) -> list[str]:
        """Folders whose episode videos hold episode numbers of more than
        one width, where a settled path holds an episode video. A kept
        or a standing video counts."""
        problems: list[str] = []
        for folder, names in self._episode_widths.items():
            if len(names) > 1 and folder in self._new_folders:
                widths = ' and '.join(map(str, names))
                examples = ', '.join(
                    self._shown_name(folder, name) for name in names.values()
                )
                problems.append(
                    f'episode numbers of {widths} digits in {folder}: '
                    f'{examples}{self._width_way_out(folder, names)}'
                )
        return problems

    def _width_way_out(self, folder: str, names: dict[int, str]) -> str:
        """Return the way out at the end of the width line of `folder` when
        one of its example `names` is a standing video. Return an empty text
        otherwise."""
        standing = {
            width: f'{folder}/{name}'
            for width, name in names.items()
                if f'{folder}/{name}' in self._standing_paths
        }  # fmt: skip
        if not standing:
            return ''
        examples = set(map(str.casefold, standing.values()))
        for row in self._own.open_rows:
            if examples.intersection(map(str.casefold, _row_paths(row))):
                return (
                    f'; the row of {_quoted(row.old or row.new)} has an open '
                    'ruling: answer it in the catalog, and run plan again'
                )
        digits = ' and '.join(map(str, standing))
        place = read_path(folder).folder
        return (
            f'; --library holds videos of {digits} digits: list all files of '
            f'{place} and the new videos in 1 listing, give '
            f'{self._renaming_rules(place)}, and run plan again'
        )

    def _renaming_rules(self, place: str) -> str:
        """Return the catalog rules with which `plan` renames each video
        outside `extras/` in the library folder `place`. A keep rule renames
        no video with a capital letter in its name, and it writes no entry
        for a video without a kept entry."""
        if self._standing.holds(f'{place}/INFO.yaml'):
            return (
                'INFO.yaml a remove rule with kept_entries, each video '
                'outside extras/ with a capital letter in its name or '
                'without an entry a rule with the show that also fits its '
                'subtitles, .nfo files and images, and each other file a '
                'keep rule'
            )
        return (
            f'each file of {place} outside extras/ a rule with the show, not '
            'a keep rule'
        )

    @property
    def _episode_widths(self) -> dict[str, dict[int, str]]:
        """The name with the highest episode number of each width of
        episode number, by folder, of the episode videos after the plan:
        the settled new paths, the held old paths, the kept paths and the
        standing paths."""
        return _widths_by_folder(
            [
                *self._own.settled,
                *self._own.held,
                *self._own.kept,
                *self._standing_paths,
            ]
        )

    def _shown_name(self, folder: str, name: str) -> str:
        """Return the file name or the stem `name` in `folder` for a line: in
        quotes and cut when a standing file has it."""
        if f'{folder}/{name}' in self._standing_names:
            return _quoted(name)
        return name

    @cached_property
    def _standing_names(self) -> set[str]:
        """The standing paths, with and without the extension."""
        return {
            text
            for path in self._standing_paths
            for text in (path, path.rpartition('.')[0])
        }

    @property
    def _standing_paths(self) -> list[str]:
        """The library files that the plan leaves in its folders, or none
        without a library."""
        return [] if self._standing is None else self._standing.paths

    @cached_property
    def _new_folders(self) -> set[str]:
        """The folders where a settled path holds an episode video."""
        return set(_widths_by_folder(self._own.settled))

    @property
    def _order_problems(self) -> list[str]:
        """Film folders without a video, film folders whose name fits no
        video stem, order tags of a wrong form, order tags that two films of
        one collection take, and collections that hold film folders with
        and without an order tag.
        In a collection without an order tag of the right form, a folder
        name with words before the movie of a stem fits no stem."""
        problems: list[str] = []
        for folder, tag in self._order_tags.items():
            plain = folder.rpartition('/')[0] not in self._numbered_collections
            if tag is None and folder not in self._video_stems:
                problems.append(
                    f'no video in the film folder: {folder}; move a video of '
                    'the film that fits the folder name into the folder, or '
                    'remove the folder'
                )
            elif tag != '' and plain:
                problems.append(
                    f'no video fits the folder name: {folder}; give the '
                    'video of the film the folder name, or give the folder '
                    'the name of the video, alone or after an order tag '
                    f'of {ORDER_FORM}'
                )
            elif tag is None:
                problems.append(
                    f'no video fits the folder name: {folder}; give the '
                    'video or the folder another name, so that the folder '
                    'name is an order tag and the name of the video'
                )
            elif tag and not ORDER.fullmatch(tag):
                problems.append(
                    f'order tag of a wrong form: {folder}; give the film an '
                    f'order tag of {ORDER_FORM}'
                )
        problems.extend(
            (
                f'order tag {tag} names {len(folders)} films in '
                f'{collection}: {", ".join(sorted(folders))}'
            )
            for (collection, tag), folders in self._tagged_films.items()
                if len(folders) > 1
        )  # fmt: skip
        problems.extend(
            (
                f'films with and without an order tag in {collection}; '
                'give each film an order, or none'
            )
            for collection in self._mixed_collections
        )
        return problems

    @cached_property
    def _numbered_collections(self) -> set[str]:
        """The collection folders that hold a film folder with an order tag
        of the right form."""
        return {collection for collection, _ in self._tagged_films}

    @property
    def _tagged_films(self) -> dict[tuple[str, str], list[str]]:
        """The film folders of each order tag of the right form, by
        collection and tag."""
        films: dict[tuple[str, str], list[str]] = {}
        for folder, tag in self._order_tags.items():
            if tag and ORDER.fullmatch(tag):
                collection = folder.rpartition('/')[0]
                films.setdefault((collection, tag), []).append(folder)
        return films

    @property
    def _order_tags(self) -> dict[str, str | None]:
        """The order tag of each film folder of a collection, by folder."""
        return {
            folder: _order_tag(folder, self._video_stems.get(folder, []))
            for folder in [*self._collection_folders, *self._kept_film_folders]
        }

    @property
    def _collection_folders(self) -> list[str]:
        """The film folders of the collections: the folders of the new
        INFO.yaml paths two levels below `movies`. The plan writes an
        INFO.yaml only in a library folder."""
        return [
            row.new.removesuffix('/INFO.yaml')
            for row in self._own.library_rows
                if row.action == 'create'
                and (place := read_path(row.new)).side == 'movies'
                and place.top
                and place.sub
                and '/' not in place.sub
                and place.name == 'INFO.yaml'
        ]  # fmt: skip

    @property
    def _kept_film_folders(self) -> list[str]:
        """The folders of the kept paths one level below a collection,
        apart from its `extras` folder."""
        return sorted({
            place.folder
            for path in self._own.kept
                if (place := read_path(path, self._collection_names)).in_film
                and '/' not in place.inner
        })  # fmt: skip

    @cached_property
    def _collection_names(self) -> set[str]:
        """The names of the folders of `_collections`."""
        return {read_path(folder).top for folder in self._collections}

    @cached_property
    def _collections(self) -> set[str]:
        """The collection folders of the new film folders. The plan table
        does not show a collection without a new film folder."""
        return {
            read_path(folder).folder for folder in self._collection_folders
        }

    @property
    def _mixed_collections(self) -> list[str]:
        """The collection folders that hold a film folder with an order tag
        of the right form and a film folder without an order tag."""
        return sorted(self._numbered_collections & self._tagless_collections)

    @property
    def _tagless_collections(self) -> set[str]:
        """The collection folders that hold a film folder without an order
        tag."""
        return {
            folder.rpartition('/')[0]
            for folder, tag in self._order_tags.items()
                if tag == ''
        }  # fmt: skip

    @property
    def _prefix_problems(self) -> list[str]:
        """Video stems that start another video stem in their folder, where
        a new path holds at least one of the two. Two kept stems do not
        meet, because a library folder can hold them from before this
        rule. `stems_collide` holds the test."""
        return [
            (
                f'stem {self._shown_name(folder, first)} is a prefix of '
                f'{self._shown_name(folder, second)} in {folder}'
            )
            for folder, names in self._new_stems.items()
            for first in self._present_stems[folder]
            for second in self._present_stems[folder]
                if stems_collide(
                    folder, first, second, names, self._all_collection_names
                )
        ]  # fmt: skip

    @property
    def _new_stems(self) -> dict[str, list[str]]:
        """The stems of the settled video paths, by folder."""
        return _stems_by_folder(self._own.settled)

    @cached_property
    def _video_stems(self) -> dict[str, list[str]]:
        """The stems of the new video paths outside `_removed` and of the
        kept video paths, by folder."""
        return _stems_by_folder([*self._own.library_paths, *self._own.kept])

    @cached_property
    def _present_stems(self) -> dict[str, list[str]]:
        """The stems of the videos of `_present_paths`, by folder. The
        tests of a collection read `_video_stems`, without the standing
        videos."""
        return _stems_by_folder(self._present_paths)

    @property
    def _present_paths(self) -> list[str]:
        """The new paths outside `_removed`, the kept paths and the
        standing paths, each 1 time. A library file can stand at the new
        path of a row with an open ruling."""
        return list(
            dict.fromkeys(
                [
                    *self._own.library_paths,
                    *self._own.kept,
                    *self._standing_paths,
                ]
            )
        )

    def _in_extras(self, folder: str) -> bool:
        """Return whether `folder` is the `extras/` folder of a show, a film,
        or a collection, or a folder below it."""
        return lies_in_extras(folder, self._all_collection_names)

    @cached_property
    def _all_collection_names(self) -> set[str]:
        """The names of the collection folders of the plan or of the
        listing."""
        return {read_path(folder).top for folder in self._all_collections}

    @property
    def _equal_stem_problems(self) -> list[str]:
        """Video stems that two or more videos of one folder take, where a
        new path holds at least one of the videos. Kodi pairs each subtitle
        and each artwork file of the stem with each of the videos. It does
        not scan `extras/`, so a pair there passes."""
        return [
            (
                f'stem {stem} names {len(names)} videos in {folder}: '
                + ', '.join(self._shown_name(folder, name) for name in names)
            )
            for folder, stems in self._stem_names.items()
            for stem, names in stems.items()
                if len(names) > 1
                and stem in self._new_stems.get(folder, [])
                and not self._in_extras(folder)
        ]  # fmt: skip

    @property
    def _stem_names(self) -> dict[str, dict[str, list[str]]]:
        """The sorted video names of each stem, by folder."""
        stems: dict[str, dict[str, list[str]]] = {}
        for folder, names in self._video_names.items():
            for name in sorted(names):
                stem = name.rsplit('.', 1)[0]
                stems.setdefault(folder, {}).setdefault(stem, []).append(name)
        return stems

    @property
    def _video_names(self) -> dict[str, set[str]]:
        """The file names of the videos of `_present_paths`, by folder."""
        return _names_by_folder(self._present_paths)

    @property
    def _stack_problems(self) -> list[str]:
        """Video names of a movie folder or of a film folder of a
        collection that Kodi stacks into one entry, where a new path holds
        at least one of the names. Kodi stacks files only in the scan of a
        movie folder, and it scans the film folder of a collection as a
        movie folder. `_part_problems` tests a stack of parts."""
        return [
            (
                'Kodi stacks '
                + ' and '.join(self._shown_name(folder, name) for name in stack)
                + f' in {quoted_if_needed(folder)}'
            )
            for folder, names in self._film_names.items()
            for stack in stacks(names)
                if set(stack) & self._new_names.get(folder, set())
                and not all(PartName.of(name).number for name in stack)
        ]  # fmt: skip

    @property
    def _part_problems(self) -> list[str]:
        """The faults of the parts of a film or an episode, 1 time each. A
        video of 2 episodes is in 2 sets."""
        return list(
            dict.fromkeys(
                part_set.problem
                for part_set in self._part_sets
                    if part_set.problem
            )
        )  # fmt: skip

    @property
    def _part_sets(self) -> list[PartSet]:
        """Each set of `_part_names` where a new path holds at least one of
        the names."""
        return [
            PartSet(folder, names, partial(self._shown_name, folder), noun)
            for noun, folder, names in self._part_names
                if names & self._new_names.get(folder, set())
        ]  # fmt: skip

    @property
    def _part_names(self) -> list[tuple[str, str, set[str]]]:
        """The noun, the folder, and the video names of each film folder and
        of each episode, for `PartSet`."""
        return [
            *(('a film', *film) for film in self._film_names.items()),
            *(('an episode', *episode) for episode in self._episode_names),
        ]

    @property
    def _episode_names(self) -> list[tuple[str, set[str]]]:
        """The folder and the video names of each episode code in each
        folder of a show, outside `extras/`."""
        episodes: dict[tuple[str, tuple[int, int]], set[str]] = {}
        for folder, names in self._video_names.items():
            if read_path(folder).side != 'shows' or self._in_extras(folder):
                continue
            for name in names:
                for code in EpisodeName(name).codes:
                    episodes.setdefault((folder, code), set()).add(name)
        return [(folder, names) for (folder, _), names in episodes.items()]

    @property
    def _film_names(self) -> dict[str, set[str]]:
        """The file names of `_video_names` of each movie folder and of
        each film folder of a collection, by folder."""
        return {
            folder: names
            for folder, names in self._video_names.items()
                if (
                    (place := read_path(folder)).side == 'movies'
                    and place.top
                    and place.folder == folder
                )
                or folder in self._collection_movies
        }  # fmt: skip

    @cached_property
    def _new_names(self) -> dict[str, set[str]]:
        """The file names of the settled video paths, by folder."""
        return _names_by_folder(self._own.settled)

    @property
    def _subtitle_problems(self) -> list[str]:
        """Subtitle names that are not a video stem of their folder, then
        the tags, then the extension. Also the settled subtitle names with
        a number beside a label."""
        problems = []
        for row in self._own.library_rows:
            path = row.new
            if not path.endswith(SUBTITLE_EXTENSIONS):
                continue
            folder, _, name = path.rpartition('/')
            base, _, extension = name.rpartition('.')
            tags = [
                base.removeprefix(stem)
                for stem in self._present_stems.get(folder, [])
                    if base.startswith(stem)
            ]  # fmt: skip
            numbered = [
                found
                for tag in tags
                    if (found := LABEL_NUMBER_TAGS.fullmatch(tag))
            ]  # fmt: skip
            fits = any(
                TOOL_TAGS.fullmatch(tag)
                for tag in tags
                    if not LABEL_NUMBER_TAGS.fullmatch(tag)
            )  # fmt: skip
            if fits:
                continue
            if not numbered:
                problems.append(f'not a subtitle name: {path}')
            elif not row.ruling:
                tagged = numbered[0]
                stem = base.removesuffix(tagged.string)
                label = ''.join(tagged.group('language', 'region', 'role'))
                problems.append(
                    f'number beside a label: {path}; the label takes its '
                    f'place: {stem}{label}.{extension}'
                )
        return problems

    @property
    def _image_problems(self) -> list[str]:
        """Settled new images beside a kept image with another extension, in
        one folder and with one stem, case ignored."""
        return [
            (
                f'new image beside a kept image of the same stem: {new} and '
                f'{kept}; {_REMOVE_ONE}'
            )
            for new in self._own.settled
                if new.lower().endswith(_IMAGE_EXTENSIONS)
            for kept in self._kept_images.get(_image_key(new), [])
                if kept.casefold() != new.casefold()
        ]  # fmt: skip

    @cached_property
    def _kept_images(self) -> dict[str, list[str]]:
        """The kept images, by path without the extension, with case
        folded."""
        images: dict[str, list[str]] = {}
        for path in self._own.kept:
            if path.lower().endswith(_IMAGE_EXTENSIONS):
                images.setdefault(_image_key(path), []).append(path)
        return images

    @property
    def _film_nfo_problems(self) -> list[str]:
        """Settled new `.nfo` files beside a kept `movie.nfo` file of
        `_kept_movie_nfos`: in `movies/` itself, in a collection folder, or
        in the folder of a film."""
        return [
            (
                f'new .nfo file beside a kept movie.nfo: {new} and {kept}; '
                f'{_REMOVE_ONE}'
            )
            for new in self._own.settled
                if new.lower().endswith('.nfo')
                and (folder := new.rpartition('/')[0].casefold())
                and (kept := self._kept_movie_nfos.get(folder))
                and new.casefold() != kept.casefold()
        ]  # fmt: skip

    @cached_property
    def _kept_movie_nfos(self) -> dict[str, str]:
        """The kept `movie.nfo` file of `movies/` itself and of each folder
        below it, such as a collection folder or the folder of a film, apart
        from the `extras/` folders, by folder with case folded."""
        return {
            folder.casefold(): path
            for path in self._own.kept
                if path.lower().endswith('/movie.nfo')
                and read_path(path).side == 'movies'
                and (folder := path.rpartition('/')[0])
                and not self._in_extras(folder)
        }  # fmt: skip

    @property
    def _show_film_problems(self) -> list[str]:
        """Regular episodes beside a `.nomedia` file in the folder of a film
        of a show, where one of the two is new."""
        return [
            (
                f'film folder {folder} holds a regular episode and a '
                f'.nomedia file: {name} and .nomedia; place the episode in '
                'its season folder, or give .nomedia a rule with action = '
                "'remove'"
            )
            for folder, files in self._show_film_files.items()
                if '.nomedia' in files
            for name, new in files.items()
                if _is_regular_episode(name)
                and (new or files['.nomedia'])
        ]  # fmt: skip

    @cached_property
    def _show_film_files(self) -> dict[str, dict[str, bool]]:
        """Whether each file in the folder of a film of a show is new, by
        folder and by file name, for the kept and the settled paths."""
        folders: dict[str, dict[str, bool]] = {}
        for paths, new in ((self._own.kept, False), (self._own.settled, True)):
            for path in paths:
                place = read_path(path)
                if place.side == 'shows' and FILM_FOLDER.fullmatch(place.sub):
                    folder = f'{place.folder}/{place.sub}'
                    folders.setdefault(folder, {})[place.name] = new
        return folders

    @property
    def _folder_problems(self) -> list[str]:
        """Listed folders that the plan empties without exactly one `rmdir`
        row in place, `rmdir` rows of the listed folders that the plan
        does not empty, and `rmdir` rows of unlisted folders. `plan` writes
        an `rmdir` row only for a folder line of the listing."""
        removed = [
            (index, row.old)
            for index, row in enumerate(self._rows)
                if row.action == 'rmdir'
        ]  # fmt: skip
        counts = Counter(folder for _, folder in removed)
        problems = [
            f'folder appears {counts[folder]} times as rmdir: {folder}'
            for folder in self._listing.folders
                if folder in self._emptied_folders
                and counts[folder] != 1
        ]  # fmt: skip
        problems.extend(
            f'rmdir row for a folder that the plan does not empty: {folder}'
            for folder in self._listing.folders
                if folder not in self._emptied_folders
                and counts[folder]
        )  # fmt: skip
        problems.extend(
            (
                f'rmdir row for an unlisted folder: {folder}; not a folder '
                f'in {self._option}: run plan'
            )
            for folder in sorted(set(counts) - set(self._listing.folders))
        )
        for index, folder in removed:
            later = self._rows[index + 1 :]
            if any(row.old.startswith(f'{folder}/') for row in later):
                problems.append(
                    f'folder {folder} is removed before a row inside it'
                )
        return problems

    @cached_property
    def _emptied_folders(self) -> set[str]:
        """The listed folders that the plan empties."""
        return emptied_folders(
            self._listing.folders, [row.new for row in self._rows]
        )

    @property
    def notes(self) -> list[str]:
        """Each test that the check skips, the folders that the second
        preview folder covers, and the count of the library videos, as one
        line of text each. A note does not refuse the plan. With a line of
        `_long_number_problems`, no note reads the paths."""
        if self._long_number_problems:
            return []
        return self._cover_notes + self._catalog_notes + self._library_notes

    @property
    def _cover_notes(self) -> list[str]:
        """The notes of the `INFO.yaml` cover test."""
        if (
            (self._placed_videos or self._kept_keys)
            and not self._preview.is_dir()
            and self._second_preview is None
        ):
            return ['note: no preview folder: INFO.yaml cover not tested']
        return [
            f'note: {text}: {", ".join(folders)}'
            for text, folders in (
                ('no planned INFO.yaml', self._folders_without_info),
                ('INFO.yaml from --preview', self._second_info_folders),
            )
                if folders
        ]  # fmt: skip

    @property
    def _catalog_notes(self) -> list[str]:
        """The note of the kept videos whose entry the check does not test
        without a catalog, or none."""
        if self._catalog is None and self._kept_videos:
            return [
                'note: no catalog: INFO.yaml entry of kept videos not tested'
            ]
        return []

    @property
    def _library_notes(self) -> list[str]:
        """The count of the videos below `shows/` or `movies/` in the save
        file, and of the videos of them that the plan leaves in its
        folders."""
        if self._standing is None:
            return []
        read = counted(len(self._standing.videos), 'video')
        beside = sum(map(is_video, self._standing.paths))
        return [
            f'note: --library: {read} read, {beside} counted beside the plan'
        ]

    @cached_property
    def _folders_without_info(self) -> list[str]:
        """The library folders of `_placed_videos` and of
        `_kept_key_folders` whose `INFO.yaml` is not in `_cover_infos`
        and does not leave `_preview_folder`, sorted, each once."""
        return sorted(
            folder
            for folder in self._placed_videos.keys() | self._kept_key_folders
                if (info := Layout.of(folder).info) not in self._cover_infos
                and info not in self._preview_folder.leaving_paths
        )  # fmt: skip

    @property
    def _kept_key_folders(self) -> set[str]:
        """The folder of each path of `_kept_keys`."""
        return {path.rpartition('/')[0] for path in self._kept_keys}

    @property
    def _second_info_folders(self) -> list[str]:
        """The library folders of the files of `_second_infos`, sorted."""
        return sorted(path.rpartition('/')[0] for path in self._second_infos)


class _PreviewFolder:
    """A preview folder, with the paths that a test looks for there. The
    folder is None only without a second preview folder, and the paths are
    then empty."""

    def __init__(self, folder: Path | None, paths: list[str]) -> None:
        self._folder = folder
        self._paths = paths

    def read_texts(self, skipped: Container[str] = ()) -> dict[str, InfoText]:
        """Return the text of each file of `files` that `skipped` does not
        hold, by its path.

        Parameters
        ----------
        skipped
            The paths that the call does not read.

        Returns
        -------
        dict[str, InfoText]
            The text of each file that the call reads, by its path.

        Raises
        ------
        ValueError
            A file is not UTF-8, or holds more than `NFO_LIMIT` bytes. The
            tool cannot read a file, or cannot enter a folder on its path.
        """
        return {
            path: _read_info(self._folder / path, path)
            for path in self.files
                if path not in skipped
        }  # fmt: skip

    @cached_property
    def files(self) -> list[str]:
        """The paths that the folder holds as files. A path of
        `leaving_paths` is left out.

        Raises
        ------
        ValueError
            The tool cannot enter a folder on the path of a file.
        """
        return [
            path
            for path in self._paths
                if path not in self.leaving_paths
                and self._holds_file(path)
        ]  # fmt: skip

    @cached_property
    def leaving_paths(self) -> list[str]:
        """The paths that resolve outside the folder, such as through a
        link."""
        return [
            path
            for path in self._paths
                if leaves_folder(self._folder, path)
        ]  # fmt: skip

    @property
    def missing_paths(self) -> list[str]:
        """The paths without a file in the folder. A file outside the
        folder, such as through a link, does not count. A path without a
        file is not resolved, because it is missing wherever it resolves.

        Raises
        ------
        ValueError
            The tool cannot enter a folder on the path of a file.
        """
        return [
            path
            for path in self._paths
                if not self._holds_file(path)
                or not resolves_inside(self._folder, path)
        ]  # fmt: skip

    def _holds_file(self, path: str) -> bool:
        """Return whether the folder holds a file at `path`. A path too
        long for the file system holds no file.

        Raises
        ------
        ValueError
            The tool cannot enter a folder of `path`.
        """
        try:
            return (self._folder / path).is_file()
        except PermissionError as error:
            raise ValueError(
                f'cannot read {escaped(path)}: permission denied; '
                'let the tool enter each folder of the path'
            ) from error
        except OSError as error:
            if error.errno != ENAMETOOLONG:
                raise
            return False


def resolve_preview(path: Path, own: Path) -> Path:
    """Return the preview folder of another plan part, resolved.

    Parameters
    ----------
    path
        The preview folder of another plan part, as the command line
        gives it.
    own
        The `preview` folder of the plan.

    Returns
    -------
    Path
        `path` with each link resolved.

    Raises
    ------
    ValueError
        `path` is a link, is missing, is not a folder, is a folder that
        the tool cannot enter, or equals, lies in or holds `own`.
    """
    if path.is_symlink():
        raise ValueError(f'preview folder is a link: {path}')
    if not path.exists():
        raise ValueError(f'preview folder not found: {path}')
    if not path.is_dir():
        raise ValueError(f'preview folder is not a folder: {path}')
    if not access(path, X_OK):
        raise ValueError(f'preview folder cannot be entered: {path}')
    folder = path.resolve()
    own_folder = own.resolve()
    if folder.is_relative_to(own_folder) or own_folder.is_relative_to(folder):
        raise ValueError(
            f'preview folder overlaps the preview of the plan: {path}'
        )
    return folder


def _quoted(text: str) -> str:
    """Return a path or a name of the library for a line: in quotes, with
    each control character escaped. A text of more than `SHOWN_PATH`
    characters is cut, with `...` behind the end quote sign."""
    mark = '...' if len(text) > SHOWN_PATH else ''
    return f'{dumps(text[:SHOWN_PATH])}{mark}'


def _row_paths(row: Row) -> tuple[str, ...]:
    """Return the old and the new path of a row, or the one path of a keep
    row."""
    if row.action == 'keep':
        return (row.old,)
    return (row.old, row.new)


def _image_key(path: str) -> str:
    """Return the path of an image without its extension, with case
    folded."""
    return path.rpartition('.')[0].casefold()


def _show_names(paths: Iterable[str]) -> set[str]:
    """Return the name of each folder of `shows/` that holds a file of
    `paths`."""
    return {
        place.top
        for place in map(read_path, paths)
            if place.side == 'shows' and place.inner
    }  # fmt: skip


def _episode_problems(path: str) -> list[str]:
    """Return the problems of one episode path."""
    show = read_path(path).top
    stem = path.rsplit('/', 1)[-1].rsplit('.', 1)[0]
    planned = re.match(rf'{re.escape(show)}\.s(\d+)((?:e\d+)+)(?:\.|$)', stem)
    if not planned:
        return [f'not an episode name: {path}']
    _, found = episodes(f'/videos/{path}')
    season = int(planned.group(1))
    wanted = [
        (season, int(episode), 0)
        for episode in re.findall(r'\d+', planned.group(2))
    ]
    if found == wanted:
        return []
    read = ', '.join(_episode_code(*episode) for episode in found) or 'none'
    return [f'Kodi reads {read} from {path}']


def _episode_code(season: int, episode: int, sub: int) -> str:
    """Return an episode as Kodi numbers it, such as `S01E02`."""
    code = f'S{season:02d}E{episode:02d}'
    return f'{code}.{sub}' if sub else code


def _is_regular_episode(name: str) -> bool:
    """Return whether a file name is the name of a video of a season other
    than 0, with case ignored. The films of a show stand in season 0."""
    code = _EPISODE_NAME.search(name.lower())
    return is_video(name) and code is not None and int(code[1]) > 0


def _movie_problems(path: str) -> list[str]:
    """Return the problems of one movie path: a video below a folder of
    `movies/` outside its `extras/`, or a reading of the file name
    otherwise than the folder name."""
    place = read_path(path)
    if '/' in place.inner and not place.in_extras:
        return [f'video below a movie folder: {path}']
    return _reading_problems(path, place.top)


def _reading_problems(path: str, movie: str) -> list[str]:
    """Return the problems of a film path against `movie`, the name of its
    film: Kodi reads the file name otherwise than `movie`. A `movie` that
    ends in a year word reads as the words before it and that year, and
    another `movie` reads as all its words and no year."""
    name = path.rsplit('/', 1)[-1]
    planned = MOVIE_FOLDER.fullmatch(movie)
    title, year = planned.groups() if planned else (movie, '')
    wanted = (title.replace('.', ' '), year)
    read = clean_title(name)
    if read == wanted:
        return []
    return [_reading_line(path, read)]


def _reading_line(path: str, read: tuple[str, str]) -> str:
    """Return the line that names `read`, the title and the year that Kodi
    reads from `path`. An empty year adds no word to the line."""
    reading = f'{read[0]!r} {read[1]}'.rstrip()
    return f'Kodi reads {reading} from {path}'


def _videos_by_folder(paths: list[str]) -> dict[str, list[str]]:
    """Return the paths of `paths` that name a video below a folder, by
    their library folder in the collections of `paths` (`collections_of`).
    Outside `shows/` and `movies/`, the first 2 parts of a path name its
    folder."""
    collections = collections_of(paths)
    videos: dict[str, list[str]] = {}
    for path in paths:
        if path.count('/') > 1 and path.endswith(VIDEO_EXTENSIONS):
            folder = read_path(path, collections).folder
            key = folder or '/'.join(path.split('/')[:2])
            videos.setdefault(key, []).append(path)
    return videos


def _read_info(file: Path, path: str) -> InfoText:
    """Return the text of the planned `INFO.yaml` file at `path`.

    Raises
    ------
    ValueError
        The file holds more than `NFO_LIMIT` bytes, or is not UTF-8. The
        tool cannot read the file. The text is one that
        `InfoText.refuse_wide_numbers` refuses.
    """
    try:
        with file.open('rb') as stream:
            data = stream.read(NFO_LIMIT + 1)
    except PermissionError as error:
        raise ValueError(
            f'cannot read {escaped(path)}: permission denied; '
            'let the tool read the file'
        ) from error
    if len(data) > NFO_LIMIT:
        raise ValueError(
            f'cannot read {escaped(path)}: over {NFO_LIMIT} bytes; '
            'shorten the file under the limit'
        )
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError as error:
        raise ValueError(f'cannot read {escaped(path)}: not UTF-8') from error
    info = InfoText(text, path)
    info.refuse_wide_numbers('the planned file')
    return info


def _info_item(path: str, folder: str) -> InfoItem:
    """Return the INFO.yaml item of a video by its new path in the library
    folder `folder`, with the episode code of its name. A video under
    `extras/` holds no episode code, as in `Carryover._old_item`."""
    inner = path.removeprefix(f'{folder}/')
    sub, _, name = inner.rpartition('/')
    found = _EPISODE_NAME.search(name)
    if not found or inner.startswith('extras/'):
        return InfoItem(name, None, {}, '', False, sub)
    season, codes = found.groups()
    numbers = codes.split('e')[1:]
    code = (int(season), int(numbers[0]))
    return InfoItem(name, code, {}, '', False, sub, len(numbers))


def _widths_by_folder(paths: list[str]) -> dict[str, dict[int, str]]:
    """Return the name with the highest episode number of each width of
    episode number, by folder, for the episode videos of `paths`.
    Each episode number of the code after the show name counts, and case
    does not matter.
    The folders ascend, and the widths of a folder ascend. A video in the
    `extras/` folder of a show is not an episode video."""
    numbers: list[tuple[str, int, int, str]] = []
    for path in paths:
        place = read_path(path)
        if (
            place.side == 'shows'
            and not place.in_extras
            and path.lower().endswith(VIDEO_EXTENSIONS)
        ):
            show = place.top
            folder, _, name = path.rpartition('/')
            code = re.match(
                rf'{re.escape(show)}\.s\d+((?:e\d+)+)',
                name,
                re.ASCII | re.IGNORECASE,
            )
            if code:
                for number in re.findall(r'\d+', code[1]):
                    numbers.append((folder, len(number), int(number), name))
    widths: dict[str, dict[int, str]] = {}
    for folder, width, _, name in sorted(numbers):
        widths.setdefault(folder, {})[width] = name
    return widths


def _order_tag(folder: str, stems: list[str]) -> str | None:
    """Return the order tag of the film folder of a collection: the part of
    the folder name before the movie of one of its video `stems`, '' when
    the folder name is that movie, or None when no stem fits. The movie is
    a whole stem, a stem without the words of its label, or the title and
    the year that Kodi reads from a stem."""
    name = folder.rpartition('/')[2]
    movies = [
        '.'.join(words[:count])
        for words in [stem.split('.') for stem in stems]
        for count in range(len(words), 0, -1)
    ]  # fmt: skip
    movies += [_read_movie(stem) for stem in stems]
    if name in movies:
        return ''
    for movie in movies:
        if movie and name.endswith(f'.{movie}'):
            return name.removesuffix(f'.{movie}')
    return None


def _read_movie(stem: str) -> str:
    """Return the title and the year that Kodi reads from `stem` in the form
    of a folder name: dotted words, and no year word without a year."""
    title, year = clean_title(stem)
    return '.'.join(f'{title} {year}'.split())


def _stems_by_folder(paths: list[str]) -> dict[str, list[str]]:
    """Return the stems of the video `paths`, by folder."""
    stems: dict[str, list[str]] = {}
    for path in paths:
        if path.endswith(VIDEO_EXTENSIONS):
            folder, _, name = path.rpartition('/')
            stems.setdefault(folder, []).append(name.rsplit('.', 1)[0])
    return stems


def _names_by_folder(paths: list[str]) -> dict[str, set[str]]:
    """Return the file names of the video `paths`, by folder."""
    names: dict[str, set[str]] = {}
    for path in paths:
        if path.endswith(VIDEO_EXTENSIONS):
            folder, _, name = path.rpartition('/')
            names.setdefault(folder, set()).add(name)
    return names

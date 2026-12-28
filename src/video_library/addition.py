"""The addition of identified arrival folders to a saved library: the
listing and the catalog of a plan that lists only the arrivals, the library
folders that they touch, and the `_removed/` twins of both.

Each walk starts below the root folder, follows no link, and stays on the
device of the root folder. The addition writes nothing.
"""

import re
from collections.abc import Iterable
from datetime import date
from functools import cached_property
from pathlib import Path
from typing import NamedTuple

from .carryover import old_info
from .catalog import Catalog
from .catalog_text import entries_line, match_line, toml_value
from .controls import escaped
from .files import catalog_text, table_lines
from .health import CRC32_HEADER, Crc32Table, DamageRecord
from .identity import SIDES, Identity
from .info import InfoText
from .library import Row
from .listing import DriveListing, Listing, path_problem
from .nfo import NFO_LIMIT
from .paths import REMOVED, Layout, is_video
from .reading import DriveScan, RootFolder
from .records import record_fields
from .streams import COLUMNS, CRC32_WRITERS, StreamTable, trusted_lines
from .wholefile import SHOWN_PATH, shown

_STREAMS_LIMIT = 1_048_576
"""The most bytes that the read of a streams file takes: 1 MiB."""
_UNPLACED = (
    'note: the plan places no video of the arrival in its film folder: if '
    'the film belongs there, correct the rules of the --catalog file, then '
    'run add again with a new --out'
)


class AdditionInputs(NamedTuple):
    """The inputs that an addition can go without: a file that is None is
    not given."""

    streams: Path | None = None
    damage: Path | None = None
    crc32: Path | None = None
    catalog: Path | None = None
    verified_on: str | None = None


class Addition:
    """The plan inputs of the addition of identified arrival folders.

    `save_file` lists the files and folders of the library. `identities`
    holds the identity of each arrival folder, each without an open
    question. `root` is the absolute root folder of the listed paths.
    `inputs` holds the optional inputs.
    """

    def __init__(
        self,
        save_file: DriveListing,
        identities: list[Identity],
        root: Path,
        inputs: AdditionInputs,
    ) -> None:
        self._save_file = save_file
        self._identities = identities
        self.root = root
        self._inputs = inputs

    @cached_property
    def listing(self) -> list[str]:
        """The listing line of each file and folder of the walks, each line
        once, in the order of a walk of the root folder.

        Raises
        ------
        OSError
            A call of the system fails on a walk.
        ValueError
            A name is not UTF-8, a walk refuses its start folder, the walk
            of an arrival lists no file, or the save file differs from the
            walk of a folder that an arrival can touch.
        """
        if self._empty_arrivals:
            raise ValueError(
                'an arrival holds no file: '
                f'{escaped(self._empty_arrivals[0])}; give the folder of its '
                'files'
            )
        if self._changed_paths:
            raise ValueError(
                'the save file differs from the drive at '
                f'{escaped(self._changed_paths[0])}; run inspect scan or '
                'inspect import again'
            )
        return sorted(self._lines, key=_walk_key)

    @cached_property
    def _empty_arrivals(self) -> list[str]:
        """The path of each arrival folder whose walk lists no file."""
        return [
            place
            for place, scan in zip(
                self._arrivals, self._arrival_scans, strict=True
            )
                if not Listing(scan.lines).files
        ]  # fmt: skip

    @cached_property
    def _changed_paths(self) -> list[str]:
        """The path of each file and folder below a folder of `_candidates`
        that the save file and the walks list differently: an entry that
        only one lists, or a file of another size; only the files when the
        save file lists no folder; each path once, in sorted order."""
        return sorted(
            {
                path
                for path, size in self._saved_entries ^ self._walked_entries
                    if size is not None or self._lists_folders
            }
        )  # fmt: skip

    @cached_property
    def _saved_entries(self) -> set[tuple[str, int | None]]:
        """The entries of the save file below a folder of `_candidates`."""
        return _entries(self._save_file, self._candidates)

    @cached_property
    def _walked_entries(self) -> set[tuple[str, int | None]]:
        """The entries of the walks below a folder of `_candidates`."""
        return _entries(Listing(self._candidate_lines), self._candidates)

    @cached_property
    def _lists_folders(self) -> bool:
        """Whether the save file lists a folder: the save file of an import
        of a listing without folder rows lists none."""
        return bool(self._save_file.folders)

    @cached_property
    def _candidate_lines(self) -> list[str]:
        """The listing lines of the walk of each folder of `_candidates`."""
        return [
            line
            for scan in self._candidate_scans.values()
            for line in scan.lines
        ]  # fmt: skip

    @cached_property
    def _lines(self) -> set[str]:
        """The listing lines of each walk."""
        return {line for scan in self._scans for line in scan.lines}

    @cached_property
    def _scans(self) -> list[DriveScan]:
        """The walk of each arrival, of each folder that an arrival can
        touch, and of each `_removed/` twin."""
        return [
            *self._arrival_scans,
            *self._candidate_scans.values(),
            *self._twin_scans,
        ]

    @cached_property
    def _arrival_scans(self) -> list[DriveScan]:
        """The walk of each arrival folder."""
        return [self._scan(place) for place in self._arrivals]

    @cached_property
    def _arrivals(self) -> list[str]:
        """The path below the root of each arrival folder."""
        return [identity.place for identity in self._identities]

    def _scan(self, start: str) -> DriveScan:
        """Return the walk of the folder `start` below the root folder."""
        return DriveScan(str(self.root), start)

    @cached_property
    def _candidate_scans(self) -> dict[str, DriveScan]:
        """The walk of each folder that an arrival can touch, by its
        path."""
        return {folder: self._scan(folder) for folder in self._candidates}

    @cached_property
    def _candidates(self) -> list[str]:
        """Each folder of `_named_folders`, then each listed folder of the
        save file whose path differs from one of them only in the case of a
        part below the first part."""
        return self._with_variants(self._named_folders)

    def _with_variants(self, folders: list[str]) -> list[str]:
        """Return each folder of `folders`, then each listed folder of the
        save file whose path differs from one of them only in the case of a
        part below its side, each folder once."""
        keys = {_variant_key(folder) for folder in folders}
        variants = [
            path
            for path in self._listed_folders
                if _variant_key(path) in keys
        ]  # fmt: skip
        return list(dict.fromkeys([*folders, *variants]))

    @cached_property
    def _listed_folders(self) -> list[str]:
        """The listed folders of the save file."""
        return self._save_file.folders

    @cached_property
    def _named_folders(self) -> list[str]:
        """Each folder of the library that holds the title of an arrival,
        then the film folder of the arrival and its collection folder, or
        the film folder itself without a collection, in the order of the
        arrivals."""
        return [
            path
            for identity in self._identities
            for path in _touched_paths(identity)
        ]  # fmt: skip

    @cached_property
    def _twin_scans(self) -> list[DriveScan]:
        """The walk of each folder of `_twins`."""
        return [self._scan(folder) for folder in self._twins]

    @cached_property
    def _twins(self) -> list[str]:
        """The `_removed/` twin of each arrival folder and of each touched
        folder, then each listed folder of the save file whose path differs
        from a twin only in the case of a part below `_removed/<side>`."""
        return self._with_variants(
            [f'_removed/{folder}' for folder in self._arrivals + self._touched]
        )

    @cached_property
    def _touched(self) -> list[str]:
        """The folders of `_candidates` that the drive holds: their walk
        lists a row."""
        return [
            folder
            for folder, scan in self._candidate_scans.items()
                if scan.lines
        ]  # fmt: skip

    @cached_property
    def skipped(self) -> list[str]:
        """The skip line of each entry that a walk leaves out, each line
        once, in the order of the walks.

        Raises
        ------
        OSError
            A call of the system fails on a walk.
        ValueError
            A name is not UTF-8, or a walk refuses its start folder.
        """
        return list(dict.fromkeys(
            line
            for scan in self._scans
            for line in scan.skipped
        ))  # fmt: skip

    @cached_property
    def catalog(self) -> str:
        """The catalog as TOML text: the rule that removes each replaced
        film folder, the rule of each INFO.yaml that the plan writes again,
        a rule that keeps each touched folder, the text of the catalog
        file, then the rule of each arrival. The first rule
        that fits a path wins, so no rule of the file moves a file of a
        touched folder.

        Raises
        ------
        OSError
            A call of the system fails on a walk, or the read of the
            catalog file or of a held INFO.yaml fails.
        ValueError
            A name is not UTF-8, a walk refuses its start folder, or the
            catalog file or a held INFO.yaml is out of form.
        """
        return '\n'.join(
            [
                *self._remove_tables,
                *self._info_tables,
                *self._keep_tables,
                *self._file_tables,
                *self._arrival_tables,
            ]
        )

    @cached_property
    def _remove_tables(self) -> list[str]:
        """The remove rule of the film folder that each arrival replaces."""
        return [
            _rule_table(identity.replaced, 'remove')
            for identity in self._identities
                if identity.replaced
        ]  # fmt: skip

    @cached_property
    def _info_tables(self) -> list[str]:
        """The remove rule of each INFO.yaml of `_held_infos`. The rule
        keeps the keys of the entries. For a file without an entry, it keeps
        the keys of the CRC32 values."""
        return [
            f'[[rule]]\n{match_line(path)}\naction = "remove"\n'
            f'{entries_line(info.entries or info.crc32)}\n'
            for path, info in self._held_infos.items()
        ]

    @cached_property
    def _held_infos(self) -> dict[str, InfoText]:
        """The text of each file of `_info_paths` that the drive holds, by
        its path."""
        return {
            path: old_info(self.read_text, path, size)
            for path, size in sorted(self._walked_entries)
                if path in self._info_paths
        }  # fmt: skip

    @cached_property
    def _info_paths(self) -> set[str]:
        """The path of the INFO.yaml in the film folder of each arrival that
        replaces no folder."""
        return {
            Layout.of(identity.film_folder).info
            for identity in self._identities
                if not identity.replaced
        }  # fmt: skip

    @cached_property
    def _keep_tables(self) -> list[str]:
        """The keep rule of each touched folder."""
        return [_rule_table(folder, 'keep') for folder in self._touched]

    @cached_property
    def _file_tables(self) -> list[str]:
        """The text of the catalog file, or no text without one. The test
        reads the file alone, because a key above its first table would
        join the last `keep` rule."""
        if self._inputs.catalog is None:
            return []
        Catalog(self._file_text).check_tables()
        return [self._file_text]

    @cached_property
    def _file_text(self) -> str:
        """The text of the catalog file."""
        return catalog_text(self._inputs.catalog)

    @cached_property
    def _arrival_tables(self) -> list[str]:
        """The rule of each arrival folder, with the `rest` key. The table
        of an identity ends in a newline."""
        return [
            f'{identity.table}rest = "remove"\n'
            for identity in self._identities
        ]

    @cached_property
    def streams(self) -> StreamTable:
        """The stream table of the plan: the table of the streams file, or
        a header line alone without one.

        Raises
        ------
        OSError
            The read of the streams file fails.
        ValueError
            Another account owns the streams file or can write it, or the
            file holds more than 1 MiB or a byte that is not UTF-8, is out
            of form, or names a path that is not a file of an arrival.
        """
        self._check_paths(self._table.paths, 'streams')
        return self._table

    @cached_property
    def _table(self) -> StreamTable:
        """The stream table of `_stream_lines`."""
        return StreamTable(self._stream_lines)

    @cached_property
    def _stream_lines(self) -> list[str]:
        """The lines of the streams file, or the header line alone."""
        if self._inputs.streams is None:
            return ['\t'.join(COLUMNS)]
        return trusted_lines(self._inputs.streams, _STREAMS_LIMIT)

    def _check_paths(self, paths: Iterable[str], noun: str) -> None:
        """Raise ValueError at the first of `paths`, the paths of the
        `noun` file, that is not a file of an arrival."""
        for path in paths:
            if path not in self._arrival_files:
                raise ValueError(
                    f'the {noun} file names a path that is not a file of an '
                    f'arrival: {shown(path, SHOWN_PATH)}'
                )

    @cached_property
    def _arrival_files(self) -> set[str]:
        """The path of each file that a walk of an arrival lists."""
        return {
            file.path
            for scan in self._arrival_scans
            for file in Listing(scan.lines).files
        }

    @cached_property
    def damage(self) -> DamageRecord:
        """The damage record of the plan: the record of the damage file, or
        an empty one.

        Raises
        ------
        OSError
            The read of the damage file fails.
        ValueError
            The damage file is not UTF-8, is out of form, or names a path
            that is not a file of an arrival.
        """
        self._check_paths(self._damage_record.reasons, 'damage')
        return self._damage_record

    @cached_property
    def _damage_record(self) -> DamageRecord:
        """The record of the damage file, or an empty one."""
        if self._inputs.damage is None:
            return DamageRecord([])
        return DamageRecord(table_lines(self._inputs.damage))

    @cached_property
    def crc32(self) -> Crc32Table:
        """The CRC32 table of the plan: the table of the CRC32 file, or a
        header line alone.

        Raises
        ------
        OSError
            The read of the CRC32 file fails.
        ValueError
            Another account owns the CRC32 file or can write it. The file
            is not UTF-8, is out of form, or names a path that is not a file
            of an arrival.
        """
        self._check_paths(self._crc32_table.results, 'crc32')
        return self._crc32_table

    @cached_property
    def _crc32_table(self) -> Crc32Table:
        """The table of the CRC32 file, or a header line alone."""
        if self._inputs.crc32 is None:
            return Crc32Table([CRC32_HEADER], Path('crc32.tsv'))
        lines = trusted_lines(self._inputs.crc32, stop=CRC32_WRITERS)
        return Crc32Table(lines, self._inputs.crc32)

    @cached_property
    def verified_on(self) -> str:
        """The date of the CRC32 test: the date that the call gives, or,
        without a CRC32 file, the date of the run in the local time zone.

        Raises
        ------
        ValueError
            The call gives a CRC32 file without the date of its test.
        """
        if self._inputs.verified_on is not None:
            return self._inputs.verified_on
        if self._inputs.crc32 is not None:
            raise ValueError(
                '--crc32 stands without --verified-on; add --verified-on '
                '<date of the CRC32 test>'
            )
        return date.today().isoformat()

    def check_rows(self, rows: list[Row]) -> None:
        """Check that the plan makes each new file in the film folder of an
        arrival, moves each removed file to the `_removed/` twin of its
        folder, removes no file of `_info_paths` without a new one, and
        deletes no file.

        Parameters
        ----------
        rows
            The rows of the plan.

        Raises
        ------
        ValueError
            A row deletes a file, or has a new path that `path_problem`
            reports. A `remove` row has its new path outside the
            `_removed/` twin of its folder, or removes a file of `_info_paths`
            that no `create` row makes again. A `move` or `create` row has
            its new path outside the film folders of the arrivals.
        """
        lost = self._info_paths - {
            row.new
            for row in rows
                if row.action == 'create'
        }  # fmt: skip
        for row in rows:
            if row.action == 'delete':
                raise ValueError(
                    'add deletes nothing, and the plan deletes '
                    f'{shown(row.old, SHOWN_PATH)}; give its rule in the '
                    '--catalog file the action remove'
                )
            if path_problem(row.new):
                raise ValueError(
                    'the plan gives a file a path that check refuses: '
                    f'{shown(row.new, SHOWN_PATH)}; correct its rule in the '
                    '--catalog file'
                )
            if row.action == 'remove' and not _is_twin(row):
                raise ValueError(
                    'the plan removes a file to the place of another folder: '
                    f'{shown(row.new, SHOWN_PATH)}; give its rule in the '
                    '--catalog file the action remove in place of other'
                )
            if row.action == 'remove' and row.old in lost:
                raise ValueError(
                    f'the plan removes {shown(row.old, SHOWN_PATH)} and makes '
                    'no new INFO.yaml there; correct the rules of the '
                    '--catalog file, so that they place a video in that '
                    'folder'
                )
            if row.action in ('move', 'create') and not row.new.startswith(
                self._film_starts
            ):
                raise ValueError(
                    'the plan makes a file outside the film folders of the '
                    f'arrivals: {shown(row.new, SHOWN_PATH)}; give its rule '
                    'in the --catalog file the movie and any collection and '
                    'order of its arrival'
                )

    @cached_property
    def _film_starts(self) -> tuple[str, ...]:
        """The film folder of each arrival, with a closing slash."""
        return tuple(
            f'{identity.film_folder}/' for identity in self._identities
        )

    def unplaced_notes(self, rows: list[Row]) -> list[list[str]]:
        """Return the fields of the note of each arrival without a video in
        its film folder.

        Parameters
        ----------
        rows
            The rows of the plan.

        Returns
        -------
        list[list[str]]
            The text and the place of each such arrival, in the order of
            the arrivals.
        """
        return [
            record_fields(_UNPLACED, place=identity.place)
            for identity in self._identities
                if not _places_video(identity, rows)
        ]  # fmt: skip

    def read_text(
        self,
        path: str,
        limit: int = NFO_LIMIT,
        size: int | None = None,
        *,
        cut: bool = False,
        encoding: str = 'utf-8',
        errors: str = 'replace',
    ) -> str:
        """Return the text of the file at the listed `path` on the drive.

        Parameters
        ----------
        path
            A listed path below an arrival or a touched folder.
        limit
            The most bytes that the read takes.
        size
            The listed size of the file, or None for any size.
        cut
            Whether a longer file gives the text of its first `limit`
            bytes in place of a stop. The read then ignores `size`.
        encoding
            The codec of the file, which a byte order mark overrules.
        errors
            The error handler of the decode, such as `strict`.

        Returns
        -------
        str
            The text of the file.

        Raises
        ------
        OSError
            A call of the system fails.
        ValueError
            The path is not below an arrival or a touched folder, the read
            refuses the file, or `cut` is false and the file holds more
            than `limit` bytes or its size is not `size`.
        """
        if not path.startswith(self._readable):
            raise ValueError(
                'the add reads no file outside the arrivals and the touched '
                f'folders: {escaped(path)}'
            )
        with RootFolder(str(self.root)) as root:
            return root.text(
                path,
                limit,
                size,
                cut=cut,
                encoding=encoding,
                errors=errors,
            )

    @cached_property
    def _readable(self) -> tuple[str, ...]:
        """The start of each path that `read_text` reads: each arrival
        folder and each touched folder, with a closing slash."""
        return tuple(
            f'{folder}/' for folder in [*self._arrivals, *self._touched]
        )


def _walk_key(line: str) -> list[str]:
    """Return the parts of the path of a listing line, which sort as a
    walk lists them."""
    return line.split('\t', 2)[2].split('/')


def _entries(
    listing: DriveListing, folders: list[str]
) -> set[tuple[str, int | None]]:
    """Return the path and the size of each file of `listing`, and the path
    of each folder with None, below a folder of `folders`."""
    starts = tuple(f'{folder}/' for folder in folders)
    entries = [*listing.files, *[(path, None) for path in listing.folders]]
    return {
        entry
        for entry in entries
            if entry[0].startswith(starts)
    }  # fmt: skip


def _variant_key(path: str) -> tuple[str, str]:
    """Return the side of `path` as it is, then the parts below it folded
    in case: `casefold` maps characters other than capitals, such as a
    long s, to a side folder. The side of a `_removed/` twin is its first
    2 parts."""
    exact = 2 if path.startswith('_removed/') else 1
    parts = path.split('/')
    return '/'.join(parts[:exact]), '/'.join(parts[exact:]).casefold()


def _touched_paths(identity: Identity) -> list[str]:
    """Return each folder that the add of `identity` touches: each folder
    that holds its title, then its film folder and its collection folder,
    or the film folder itself without a collection."""
    return [
        path
        for path in [
            *_held_paths(identity),
            identity.film_folder,
            _top_folder(identity.film_folder),
        ]
            if path
    ]  # fmt: skip


def _held_paths(identity: Identity) -> list[str]:
    """Return the path of each folder that holds the title of
    `identity`."""
    return [folder.path for folder in identity.held]


def _top_folder(path: str) -> str:
    """Return the first 2 parts of `path`: for a film folder, its
    collection folder, or the film folder itself without a collection."""
    return '/'.join(path.split('/')[:2])


def _rule_table(folder: str, action: str) -> str:
    """Return the `[[rule]]` table that gives each file below `folder` the
    `action`: `remove` moves it to `_removed/`, and `keep` keeps it at its
    path."""
    pattern = toml_value(f'^{re.escape(folder)}/')
    return f'[[rule]]\nmatch = {pattern}\naction = "{action}"\n'


def _is_twin(row: Row) -> bool:
    """Return whether the new folder of a `remove` row is the `_removed/`
    twin of its old folder."""
    old, new = (path.rpartition('/')[0] for path in (row.old, row.new))
    return new == f'{REMOVED}{old}'


def _places_video(identity: Identity, rows: list[Row]) -> bool:
    """Return whether a row of `rows` gives a video of the arrival of
    `identity` a path in its film folder."""
    return any(
        is_video(row.new)
        and row.old.startswith(f'{identity.place}/')
        and row.new.startswith(f'{identity.film_folder}/')
        for row in rows
    )


_REFUSED = (
    'question: add takes only a free folder below the root: give a folder '
    'outside the library folders and the folders that hold the title'
)
_FILMS_ONLY = 'question: add plans films only: file a series with plan'
_SHADOWED = (
    'question: add takes only an arrival outside each other arrival and the '
    'folders that the add of that arrival touches: give each arrival in a '
    'run of its own'
)


class Arrival:
    """The identity of 1 arrival folder of an addition, with the questions
    of the add.

    The add plans only a film folder below the root, outside the library
    folders, outside each folder that holds its title, and outside each
    other arrival of `identities` and the folders that the add of that
    arrival touches.
    """

    def __init__(self, identity: Identity, identities: list[Identity]) -> None:
        self._identity = identity
        self._identities = identities

    @cached_property
    def records(self) -> list[list[str]]:
        """The fields of each record of the identity, then of each question
        of the add."""
        return [*self._identity.records, *self._add_questions]

    @cached_property
    def questions(self) -> list[list[str]]:
        """The fields of each open question of the identity, then of each
        question of the add."""
        return [*self._identity.questions, *self._add_questions]

    @cached_property
    def _add_questions(self) -> list[list[str]]:
        """The question of the add about an identity without an open
        question: a refused arrival, an arrival in another arrival or in a
        folder that the add of another arrival touches, or an arrival that
        is not a film."""
        if self._identity.questions:
            return []
        if _refused(self._identity):
            return [record_fields(_REFUSED, place=self._identity.place)]
        if _shadowed(self._identity, self._identities):
            return [record_fields(_SHADOWED, place=self._identity.place)]
        if not self._identity.film_folder:
            return [record_fields(_FILMS_ONLY, place=self._identity.place)]
        return []


def _refused(identity: Identity) -> bool:
    """Return whether the add refuses the arrival of `identity`: an empty
    place or rule table, a place in a library folder, a folder of 1 part
    that holds the title, or a place at or below a folder that holds the
    title, with the place and each held path folded in case."""
    held = _held_paths(identity)
    return (
        not identity.place
        or not identity.table
        or identity.place.split('/')[0].casefold() in SIDES
        or any('/' not in path for path in held)
        or any(
            f'{identity.place}/'.casefold().startswith(f'{path}/'.casefold())
            for path in held
        )
    )


def _shadowed(identity: Identity, identities: list[Identity]) -> bool:
    """Return whether the place of `identity` lies at or below the place of
    another identity of `identities` or a folder that the add of that
    identity touches. The compare folds the case of each path."""
    place = f'{identity.place}/'.casefold()
    return any(
        place.startswith(f'{path}/'.casefold())
        for other in identities
            if other is not identity
        for path in [other.place, *_touched_paths(other)]
    )  # fmt: skip

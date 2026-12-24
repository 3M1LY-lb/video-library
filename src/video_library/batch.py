"""The save file of a batch: one JSON document of its listed paths."""

import re
from datetime import UTC, datetime
from functools import cached_property
from json import dumps, loads
from operator import itemgetter
from pathlib import Path
from types import NoneType
from typing import Any, Protocol

from .apply import counted
from .controls import SHOWN_VALUE, quoted, quoted_if_needed, typed
from .files import (
    BadFile,
    read_whole,
    table_lines,
)
from .listing import (
    ListedFile,
    Listing,
    path_problem,
)
from .wholefile import (
    SHOWN_PATH,
    BadMember,
    finite_number,
    members,
    write_whole,
)

_FORMAT = 'video-library-batch'
_VERSION = 1
# Only the owner reads a save file: it lists the titles of the library.
_FILE_MODE = 0o600
_MEMBERS = ('format', 'version', 'root', 'state', 'files')
_ENTRY = ('path', 'kind', 'size', 'mtime_ns', 'facts')
_MOST_BYTES = 256 * 1024 * 1024
_LARGEST = 2**63 - 1
_UTC_TIME = re.compile(
    r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z'
)


class SaveFile:
    """The save file of one batch: its listed paths with their values.

    The listed paths come from a drive, so the tool reads a path of the
    save file only after `_entry` accepts it.
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        self._source: str | None = None

    @property
    def name(self) -> str:
        """The file name of the save file."""
        return self._path.name

    @property
    def files(self) -> list[ListedFile]:
        """The listed files, in document order.

        Raises
        ------
        OSError
            The save file cannot be read.
        ValueError
            The save file holds no valid document.
        """
        return [
            ListedFile(path, entry['size'])
            for path, entry in self._entries.items()
                if entry['kind'] == 'f'
        ]  # fmt: skip

    @property
    def folders(self) -> list[str]:
        """The listed folders, in document order.

        Raises
        ------
        OSError
            The save file cannot be read.
        ValueError
            The save file holds no valid document.
        """
        return list(self.folder_sizes)

    @property
    def folder_sizes(self) -> dict[str, int]:
        """The size in bytes of each listed folder by its path, in document
        order.

        Raises
        ------
        OSError
            The save file cannot be read.
        ValueError
            The save file holds no valid document.
        """
        return {
            path: entry['size']
            for path, entry in self._entries.items()
                if entry['kind'] == 'd'
        }  # fmt: skip

    @property
    def root(self) -> str | None:
        """The absolute path of the root folder of the listed paths, or
        None for a save file of a listing.

        Raises
        ------
        OSError
            The save file cannot be read.
        ValueError
            The save file holds no valid document.
        """
        return self._valid_document['root']

    @property
    def status(self) -> list[str]:
        """The lines of `inspect status`. The first line holds the counts of
        the batch and each step with an open entry.

        Raises
        ------
        OSError
            The save file cannot be read.
        ValueError
            The save file holds no valid document, or its state names no
            listing.
        """
        return [
            self._counts_line,
            f'save file: {self._name}, format {_FORMAT}, version {_VERSION}',
            self._listing_line,
            *self._step_lines,
        ]

    def make(self, source: '_ListingSource') -> None:
        """Write a new save file of the listed paths of `source`.

        Parameters
        ----------
        source
            The listing lines, the state of the listing that the save file
            names, and the root folder of the listed paths or None.

        Raises
        ------
        FileExistsError
            The save file exists, also when it appears during the import.
        OSError
            The source cannot be read, or the write fails.
        ValueError
            The save path is a symbolic link, the source refuses its root
            folder, the listing reader refuses the listing, or an entry of
            the listing fails a check of the load.
        """
        if self._path.is_symlink():
            raise ValueError(
                f'save file is a symbolic link: {self._name}; import writes '
                'a regular file only'
            )
        if self._path.exists():
            raise FileExistsError(self._exists_line)
        # A stop at the root comes before the walk that gives the lines.
        root = source.root
        listing = Listing(source.lines)
        state = source.state
        self._source = state['path']
        self._document = {
            'format': _FORMAT,
            'version': _VERSION,
            'root': root,
            'state': {'listing': state},
            'files': _entries_of(listing),
        }
        try:
            write_whole(
                self._path, self._data, 'save file', new=True, mode=_FILE_MODE
            )
        except FileExistsError as error:
            raise FileExistsError(self._exists_line) from error

    @property
    def _entries(self) -> dict[str, dict[str, Any]]:
        """The valid entries by path, in document order.

        Raises
        ------
        ValueError
            The document is not valid, or 2 entries hold one path.
        """
        entries: dict[str, dict[str, Any]] = {}
        for number, value in enumerate(self._listed_entries, start=1):
            entry = self._entry(number, value)
            path = entry['path']
            if path in entries:
                raise ValueError(
                    f'{self._stop_head}: files entry {number}: path listed 2 '
                    f'times: {quoted_if_needed(path, SHOWN_PATH)}; one entry '
                    'per path'
                )
            entries[path] = entry
        return entries

    @property
    def _listed_entries(self) -> list[Any]:
        """The `files` member of a document of the known format.

        Raises
        ------
        ValueError
            The document is no JSON object, lacks a member or holds an
            unknown one, has another format or version, or holds `files`
            that are no list, a `state` that is no object, or a `root`
            that is neither null nor a text.
        """
        if type(self._document) is not dict:
            raise ValueError(
                f'{self._stop_head}: not a JSON object; a JSON object with '
                'format, version, root, state and files'
            )
        if self._missing_members:
            raise ValueError(
                f'{self._stop_head}: no member {self._missing_members[0]}; a '
                'JSON object with format, version, root, state and files'
            )
        if self._unknown_members:
            raise ValueError(
                f'{self._stop_head}: unknown member '
                f'{quoted_if_needed(self._unknown_members[0], SHOWN_VALUE)}; '
                'a JSON object with format, version, root, state and files'
            )
        if self._format != f'format {quoted(_FORMAT)}, version {_VERSION}':
            raise ValueError(
                f'{self._stop_head}: {self._format}; the tool reads format '
                f'{quoted(_FORMAT)}, version {_VERSION}'
            )
        if type(self._document['files']) is not list:
            raise ValueError(f'{self._stop_head}: files; a list of entries')
        if type(self._document['state']) is not dict:
            raise ValueError(f'{self._stop_head}: state; an object')
        if type(self._document['root']) not in (str, NoneType):
            raise ValueError(f'{self._stop_head}: root; null or a text')
        return self._document['files']

    @cached_property
    def _document(self) -> Any:
        """The parsed JSON text of the save file.

        Raises
        ------
        OSError
            The save file cannot be read.
        ValueError
            The save path is not a regular file, the save file holds more
            than 256 MiB or no JSON text in UTF-8, or it holds a member or
            a number that the load refuses.
        """
        try:
            return loads(
                read_whole(self._path, _MOST_BYTES, 'save file').decode(),
                object_pairs_hook=members,
                parse_constant=finite_number,
                parse_float=finite_number,
            )
        except (BadMember, BadFile) as error:
            raise ValueError(f'{self._stop_head}: {error}') from error
        except (ValueError, RecursionError) as error:
            raise ValueError(
                f'{self._stop_head}: not JSON: {error}; a JSON object with '
                'format, version, root, state and files'
            ) from error

    @property
    def _stop_head(self) -> str:
        """The start of a stop line on the document."""
        if self._source is not None:
            return f'bad listing {quoted_if_needed(str(self._source))}'
        return f'bad save file {self._name}'

    @property
    def _name(self) -> str:
        """The path of the save file, as a stop line prints it."""
        return quoted_if_needed(str(self._path))

    @property
    def _missing_members(self) -> list[str]:
        """The members of the schema that the document lacks."""
        return [
            name
            for name in _MEMBERS
                if name not in self._document
        ]  # fmt: skip

    @property
    def _unknown_members(self) -> list[str]:
        """The members of the document that the schema does not name."""
        return [
            name
            for name in self._document
                if name not in _MEMBERS
        ]  # fmt: skip

    @property
    def _format(self) -> str:
        """The format and the version of the document, as a stop line
        shows them."""
        return (
            f'format {typed(self._document["format"], SHOWN_VALUE)}, version '
            f'{typed(self._document["version"], SHOWN_VALUE)}'
        )

    def _entry(self, number: int, value: Any) -> dict[str, Any]:
        """Return the entry `value` at `number` in `files` when valid.

        Raises
        ------
        ValueError
            `value` is no object of the entry members alone, or holds a
            path, a kind, a size, a time or facts that the tool refuses.
        """
        if not isinstance(value, dict) or value.keys() != set(_ENTRY):
            raise ValueError(
                f'{self._stop_head}: files entry {number}; an object with '
                'path, kind, size, mtime_ns and facts'
            )
        path = value['path']
        if not isinstance(path, str) or not path:
            raise ValueError(
                f'{self._stop_head}: files entry {number}: path '
                f'{typed(path, SHOWN_VALUE)}; a non-empty text'
            )
        problem = path_problem(path, SHOWN_PATH)
        if problem:
            raise ValueError(
                f'{self._stop_head}: files entry {number}: {problem}; a path '
                'inside the root'
            )
        shown_path = quoted_if_needed(path, SHOWN_PATH)
        if value['kind'] not in ('f', 'd'):
            raise ValueError(
                f'{self._stop_head}: files entry {number}: kind of '
                f'{shown_path}: {typed(value["kind"], SHOWN_VALUE)}; f for a '
                'file or d for a folder'
            )
        size = value['size']
        if type(size) is not int or size < 0:
            raise ValueError(
                f'{self._stop_head}: files entry {number}: size of '
                f'{shown_path}: {typed(size, SHOWN_VALUE)}; a '
                'whole number of bytes, 0 or more'
            )
        if size > _LARGEST:
            raise ValueError(
                f'{self._stop_head}: files entry {number}: size of '
                f'{shown_path}: {typed(size, SHOWN_VALUE)}; a '
                f'whole number of bytes, at most {_LARGEST}'
            )
        mtime = value['mtime_ns']
        if mtime is not None and (type(mtime) is not int or mtime < 0):
            raise ValueError(
                f'{self._stop_head}: files entry {number}: mtime_ns of '
                f'{shown_path}: {typed(mtime, SHOWN_VALUE)}; a '
                'whole number of nanoseconds, 0 or more, or null'
            )
        if mtime is not None and mtime > _LARGEST:
            raise ValueError(
                f'{self._stop_head}: files entry {number}: mtime_ns of '
                f'{shown_path}: {typed(mtime, SHOWN_VALUE)}; a '
                f'whole number of nanoseconds, at most {_LARGEST}'
            )
        if type(value['facts']) is not dict:
            raise ValueError(
                f'{self._stop_head}: files entry {number}: facts of '
                f'{shown_path}: {typed(value["facts"], SHOWN_VALUE)}; an '
                'object'
            )
        return value

    @property
    def _counts_line(self) -> str:
        """The first line of `inspect status`: the counts of the batch and
        each step with an open entry."""
        return (
            f'batch: {counted(len(self.files), "file")}, '
            f'{counted(self._size, "byte")}, '
            f'{counted(len(self.folders), "folder")}; '
            f'open steps: {self._open_steps}'
        )

    @property
    def _size(self) -> int:
        """The bytes of the listed files."""
        return sum(listed.size for listed in self.files)

    @property
    def _open_steps(self) -> str:
        """The names of the steps with an open entry, or `none`."""
        return ', '.join(
            name
            for name, counts in self._steps.items()
                if counts['open']
        ) or 'none'  # fmt: skip

    @property
    def _steps(self) -> dict[str, dict[str, int]]:
        """The done and the open count of each step, by step name. The
        step `list` is done for an entry with a known change time.

        Raises
        ------
        ValueError
            The document is not valid.
        """
        return {
            'list': {
                'done': self._known_times,
                'open': len(self._entries) - self._known_times,
            }
        }

    @property
    def _known_times(self) -> int:
        """The count of the entries with a known change time."""
        return sum(
            entry['mtime_ns'] is not None for entry in self._entries.values()
        )

    @property
    def _listing_line(self) -> str:
        """The line of `inspect status` that names the listing and its
        change time."""
        return (
            f'listing: {self._listing_path}, '
            f'modified {self._listing_state["modified"]}'
        )

    @property
    def _listing_path(self) -> str:
        """The path of the listing, as `inspect status` prints it."""
        return quoted_if_needed(self._listing_state['path'], SHOWN_PATH)

    @property
    def _listing_state(self) -> dict[str, str]:
        """The path and the change time of the listing of the batch.

        Raises
        ------
        ValueError
            The state is no object with `listing`, an object of the texts
            `path` and `modified`, or `modified` is no time in the form
            `YYYY-MM-DDTHH:MM:SSZ`.
        """
        if not _names_a_listing(self._document['state']):
            raise ValueError(
                f'{self._stop_head}: state; an object with listing, an object '
                'of the texts path and modified'
            )
        if not _is_utc_time(self._document['state']['listing']['modified']):
            raise ValueError(
                f'{self._stop_head}: state; listing modified in the form '
                'YYYY-MM-DDTHH:MM:SSZ'
            )
        return self._document['state']['listing']

    @property
    def _step_lines(self) -> list[str]:
        """The line of `inspect status` of each step: its done and its open
        count."""
        return [
            f'step {name}: {counts["done"]} done, {counts["open"]} open'
            for name, counts in self._steps.items()
        ]

    @property
    def _exists_line(self) -> str:
        """The stop line of `make` at a save file that exists."""
        return (
            f'save file exists: {self._name}; import writes a new save '
            'file only'
        )

    @property
    def _data(self) -> bytes:
        """The bytes of the valid document: JSON text in UTF-8, the members
        in document order, an indent of 2, and one line feed at the end.

        Raises
        ------
        ValueError
            The document is not valid, or holds NaN or an infinity, which
            JSON does not define.
        """
        document = self._valid_document
        try:
            text = dumps(
                document, ensure_ascii=False, indent=2, allow_nan=False
            )
        except ValueError as error:
            raise ValueError(
                f'bad save file {self._name}: value NaN or an infinity; a '
                'finite number'
            ) from error
        return f'{text}\n'.encode()

    @property
    def _valid_document(self) -> dict[str, Any]:
        """The document with the entries that the load accepts.

        Raises
        ------
        ValueError
            The document is not valid.
        """
        return {**self._document, 'files': [*self._entries.values()]}


class _ListingSource(Protocol):
    """The lines of a listing, the state of the listing that a save file
    names, and the root folder of the listed paths or None."""

    @property
    def lines(self) -> list[str]: ...

    @property
    def state(self) -> dict[str, str]: ...

    @property
    def root(self) -> str | None: ...


class ListingFile:
    """A listing file, as the source of a save file.

    Parameters
    ----------
    path
        The path of the listing file.
    """

    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def lines(self) -> list[str]:
        """The lines of the listing file.

        Raises
        ------
        OSError
            The listing file cannot be read.
        ValueError
            The listing file holds no UTF-8 text.
        """
        return table_lines(self._path)

    @property
    def state(self) -> dict[str, str]:
        """The path of the listing file, and its change time in UTC."""
        return _listing_state_of(self._path)

    @property
    def root(self) -> None:
        """No root: a listing file does not name the folder that it
        lists."""
        return None


def _listing_state_of(source: Path) -> dict[str, str]:
    """Return the state of the listing at `source`: its path, and its
    change time in UTC."""
    modified = datetime.fromtimestamp(source.stat().st_mtime, UTC)
    return {
        'path': str(source),
        'modified': modified.strftime('%Y-%m-%dT%H:%M:%SZ'),
    }


def _entries_of(listing: Listing) -> list[dict[str, Any]]:
    """Return an entry of each listed path of `listing`, by path, with no
    change time and no facts. The line of the listed folder itself gives
    no entry."""
    return [
        {
            'path': path,
            'kind': kind,
            'size': size,
            'mtime_ns': None,
            'facts': {},
        }
        for kind, size, path in sorted(listing.rows, key=itemgetter(2))
            if path
    ]  # fmt: skip


def _names_a_listing(state: Any) -> bool:
    """Return whether `state` is an object with `listing`, an object of the
    texts `path` and `modified`."""
    listing = state.get('listing') if type(state) is dict else None
    return type(listing) is dict and all(
        type(listing.get(name)) is str for name in ('path', 'modified')
    )


def _is_utc_time(text: str) -> bool:
    """Return whether `text` is a time in UTC in the form
    `YYYY-MM-DDTHH:MM:SSZ`."""
    return _UTC_TIME.fullmatch(text) is not None

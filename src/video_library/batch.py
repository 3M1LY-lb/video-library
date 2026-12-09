"""The save file of a batch: one JSON document of its listed paths."""

import os
import re
from collections.abc import Iterator
from contextlib import suppress
from datetime import UTC, datetime
from errno import ENXIO
from functools import cached_property
from json import dumps, loads
from math import isfinite
from operator import itemgetter
from pathlib import Path
from secrets import token_hex
from stat import S_ISREG
from types import NoneType
from typing import Any

from video_library.apply import counted
from video_library.controls import escaped
from video_library.files import (
    FILE_MODE,
    table_lines,
)
from video_library.listing import (
    ListedFile,
    Listing,
    path_problem,
)
from video_library.noreplace import rename

_FORMAT = 'video-library-batch'
_VERSION = 1
_MEMBERS = ('format', 'version', 'root', 'state', 'files')
_ENTRY = ('path', 'kind', 'size', 'mtime_ns', 'facts')
_SHOWN = 40
_PATH_SHOWN = 200
_MOST_BYTES = 256 * 1024 * 1024
_LARGEST = 2**63 - 1
_NOT_REGULAR = 'not a regular file; a regular file'
_PARENT_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC
_TEMPORARY_FLAGS = (
    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
)
_SURROGATE = re.compile('[\ud800-\udfff]')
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
        self._source: Path | None = None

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
        return [
            path
            for path, entry in self._entries.items()
                if entry['kind'] == 'd'
        ]  # fmt: skip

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

    def make(self, source: Path) -> None:
        """Write a new save file of the listed paths of the listing at
        `source`.

        Parameters
        ----------
        source
            The path of the listing, which the save file names.

        Raises
        ------
        FileExistsError
            The save file exists, also when it appears during the import.
        OSError
            The listing cannot be read, or the write fails.
        ValueError
            The save path is a symbolic link, the listing reader refuses
            the listing, or an entry of the listing fails a check of the
            load.
        """
        if self._path.is_symlink():
            raise ValueError(
                f'save file is a symbolic link: {self._name}; import writes '
                'a regular file only'
            )
        if self._path.exists():
            raise FileExistsError(self._exists_line)
        self._source = source
        listing = Listing(table_lines(source))
        self._document = {
            'format': _FORMAT,
            'version': _VERSION,
            'root': None,
            'state': {'listing': _listing_state_of(source)},
            'files': _entries_of(listing),
        }
        try:
            _write_whole(self._path, self._data, new=True)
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
                    f'times: {_shown(path, _PATH_SHOWN)}; one entry per path'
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
                f'{_shown(dumps(self._unknown_members[0]))}; a JSON object '
                'with format, version, root, state and files'
            )
        if self._format != f'format {dumps(_FORMAT)}, version {_VERSION}':
            raise ValueError(
                f'{self._stop_head}: {self._format}; the tool reads format '
                f'{dumps(_FORMAT)}, version {_VERSION}'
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
                _read_whole(self._path).decode(),
                object_pairs_hook=_members,
                parse_constant=_finite_number,
                parse_float=_finite_number,
            )
        except (_BadMember, _BadFile) as error:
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
            return f'bad listing {escaped(str(self._source))}'
        return f'bad save file {self._name}'

    @property
    def _name(self) -> str:
        """The path of the save file, as a stop line prints it."""
        return escaped(str(self._path))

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
            f'format {_shown(dumps(self._document["format"]))}, version '
            f'{_shown(dumps(self._document["version"]))}'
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
                f'{_shown(dumps(path))}; a non-empty text'
            )
        problem = path_problem(path)
        if problem:
            raise ValueError(
                f'{self._stop_head}: files entry {number}: '
                f'{_shown(problem, _PATH_SHOWN)}; a path inside the root'
            )
        if value['kind'] not in ('f', 'd'):
            raise ValueError(
                f'{self._stop_head}: files entry {number}: kind of '
                f'{_shown(path, _PATH_SHOWN)}: '
                f'{_shown(dumps(value["kind"]))}; f for a file or d for a '
                'folder'
            )
        size = value['size']
        if type(size) is not int or size < 0:
            raise ValueError(
                f'{self._stop_head}: files entry {number}: size of '
                f'{_shown(path, _PATH_SHOWN)}: {_shown(dumps(size))}; a '
                'whole number of bytes, 0 or more'
            )
        if size > _LARGEST:
            raise ValueError(
                f'{self._stop_head}: files entry {number}: size of '
                f'{_shown(path, _PATH_SHOWN)}: {_shown(dumps(size))}; a '
                f'whole number of bytes, at most {_LARGEST}'
            )
        mtime = value['mtime_ns']
        if mtime is not None and (type(mtime) is not int or mtime < 0):
            raise ValueError(
                f'{self._stop_head}: files entry {number}: mtime_ns of '
                f'{_shown(path, _PATH_SHOWN)}: {_shown(dumps(mtime))}; a '
                'whole number of nanoseconds, 0 or more, or null'
            )
        if mtime is not None and mtime > _LARGEST:
            raise ValueError(
                f'{self._stop_head}: files entry {number}: mtime_ns of '
                f'{_shown(path, _PATH_SHOWN)}: {_shown(dumps(mtime))}; a '
                f'whole number of nanoseconds, at most {_LARGEST}'
            )
        if type(value['facts']) is not dict:
            raise ValueError(
                f'{self._stop_head}: files entry {number}: facts of '
                f'{_shown(path, _PATH_SHOWN)}: '
                f'{_shown(dumps(value["facts"]))}; an object'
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
            f'listing: {_shown(self._listing_state["path"], _PATH_SHOWN)}, '
            f'modified {self._listing_state["modified"]}'
        )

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


def _write_whole(path: Path, data: bytes, new: bool = False) -> None:
    """Write `data` to the file at `path` by a temporary file in its folder
    and a rename, so that a stop leaves the old or the new file whole.
    The new file takes the shared file mode. Each step after the open of
    the folder works by its descriptor, so that a link that replaces a
    part of the path after that open cannot redirect a step.

    Parameters
    ----------
    path
        The file to write.
    data
        The bytes of the new file.
    new
        Whether no file may exist at `path`: the rename then refuses a
        file at `path` in the same step. By default the rename replaces
        the file.

    Raises
    ------
    FileExistsError
        `new` is true, and a file exists at `path`.
    FileNotFoundError
        The folder of `path` does not exist.
    OSError
        The open of the folder, a write, the rename or a flush fails. A
        failure before the rename removes the temporary file and keeps
        the old file. A failure to flush the folder comes after the
        rename, and the new file stands.
    """
    temporary = f'.{path.name}.{token_hex(8)}'
    try:
        folder = os.open(path.parent, _PARENT_FLAGS)
    except FileNotFoundError as error:
        raise FileNotFoundError(
            f'no folder {escaped(str(path.parent))} for save file '
            f'{escaped(str(path))}'
        ) from error
    try:
        descriptor = os.open(
            temporary, _TEMPORARY_FLAGS, FILE_MODE, dir_fd=folder
        )
        try:
            with os.fdopen(descriptor, 'wb') as file:
                os.fchmod(descriptor, FILE_MODE)
                file.write(data)
                file.flush()
                os.fsync(descriptor)
            if new:
                rename(temporary, path.name, folder)
            else:
                os.replace(
                    temporary, path.name, src_dir_fd=folder, dst_dir_fd=folder
                )
        except BaseException:
            with suppress(FileNotFoundError):
                os.unlink(temporary, dir_fd=folder)
            raise
        try:
            os.fsync(folder)
        except OSError as error:
            raise OSError(
                f'save file written: {escaped(str(path))}; the flush of its '
                f'folder failed: {error}'
            ) from error
    except OSError as error:
        # A call by the folder descriptor names the file without its folder.
        if error.filename is not None:
            error.filename = str(path.parent / error.filename)
        if error.filename2 is not None:
            error.filename2 = str(path.parent / error.filename2)
        raise
    finally:
        os.close(folder)


def _shown(text: str, cut: int = _SHOWN) -> str:
    """Return `text` for a stop line: in the form that `escaped` gives,
    and cut to `cut` characters with `...` at the cut."""
    shown = escaped(text)
    if len(shown) <= cut:
        return shown
    return f'{shown[:cut]}...'


def _read_whole(path: Path) -> bytes:
    """Return the bytes of the regular file at `path`, read without a
    block. A stat refuses a file that is not regular before the open,
    and a check after the open refuses a file that changes in between.

    Raises
    ------
    OSError
        The stat, the open or the read of the file fails.
    _BadFile
        `path` is not a regular file, or the file holds more than
        `_MOST_BYTES` bytes.
    """
    if not S_ISREG(os.stat(path).st_mode):
        raise _BadFile(_NOT_REGULAR)
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK)
    except OSError as error:
        # After the stat, a socket in its place fails the open with ENXIO.
        if error.errno != ENXIO:
            raise
        raise _BadFile(_NOT_REGULAR) from error
    try:
        if not S_ISREG(os.fstat(descriptor).st_mode):
            raise _BadFile(_NOT_REGULAR)
        with os.fdopen(descriptor, 'rb', closefd=False) as file:
            data = file.read(_MOST_BYTES + 1)
    finally:
        os.close(descriptor)
    if len(data) > _MOST_BYTES:
        raise _BadFile(
            f'more than {_MOST_BYTES} bytes; a save file of at most '
            f'{_MOST_BYTES} bytes'
        )
    return data


def _members(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Return the JSON object of the members `pairs`.

    Raises
    ------
    _BadMember
        A key comes 2 times, or a key or a text of its value does not
        encode as UTF-8.
    """
    members: dict[str, Any] = {}
    for key, value in pairs:
        if key in members:
            raise _BadMember(
                f'member {_shown(dumps(key))} 2 times; one value per member'
            )
        for text in (key, *_texts(value)):
            if _SURROGATE.search(text):
                raise _BadMember(
                    f'member {_shown(dumps(key))}: '
                    f'{_shown(dumps(text))}; a text that encodes as UTF-8'
                )
        members[key] = value
    return members


def _finite_number(text: str) -> float:
    """Return the number of the JSON number text `text`.

    Raises
    ------
    _BadMember
        The number is not finite: NaN, Infinity, -Infinity, or a number
        that reads as an infinity, such as 1e999.
    """
    number = float(text)
    if not isfinite(number):
        raise _BadMember(f'value {_shown(text)}; a finite number')
    return number


class _BadMember(ValueError):
    """A member or a value of the save file that the load refuses."""


class _BadFile(ValueError):
    """A save file that the load refuses as a file."""


def _texts(value: Any) -> Iterator[str]:
    """Yield `value` when it is a text, and each text in a list `value`."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _texts(item)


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

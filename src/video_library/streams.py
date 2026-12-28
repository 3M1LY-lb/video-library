"""Stream data of the video files, as `mediainfo` reports it."""

import os
import re
from collections import Counter
from functools import cached_property, partial
from pathlib import Path
from stat import S_IWGRP, S_IWOTH
from typing import NamedTuple

from .controls import CONTROLS, quoted, quoted_if_needed, quoted_list
from .files import TABLE_LIMIT, table_lines
from .table import double_path_fault, header_fault, row_fields
from .wholefile import SHOWN_PATH

COLUMNS = (
    'path', 'container', 'video_format', 'width', 'height', 'bit_depth',
    'hdr_format', 'audio',
)  # fmt: skip
"""The columns of a stream table that the plan reads."""
HDR_NAMES = {
    'Dolby Vision': 'Dolby Vision',
    'SMPTE ST 2086': 'HDR10',
    'SMPTE ST 2094 App 4': 'HDR10+',
}
FORMAT_NAMES = {'MLP FBA': 'TrueHD'}
LAYOUTS = {1: '1.0', 2: '2.0', 6: '5.1', 8: '7.1'}
_UNFIT = re.compile(rf'{CONTROLS.pattern}|[\ud800-\udfff]')
"""Each character that a field cannot hold: a control character or a lone
surrogate, which has no UTF-8 form."""
_WRITERS = (
    'the owner or the mode of the {0} file lets another account write it, so '
    'its rows can be false; when your account owns the file and no other '
    'account wrote it, take the write access of group and others away with '
    'chmod go-w, else make a new table with inspect {0}; the file is'
)
_OTHER_WRITERS = _WRITERS.format('streams')
CRC32_WRITERS = _WRITERS.format('crc32')
"""The stop of `trusted_lines` at a CRC32 table."""
_NUMBER = re.compile(r'[0-9]{1,9}')
_TRACK = re.compile(r'[^:]*:[^:]*:([0-9]{1,9}( / [0-9]{1,9})?)?:.*')


class Track(NamedTuple):
    language: str
    format: str
    channels: int | None
    title: str


def trusted_lines(
    path: Path, limit: int = TABLE_LIMIT, stop: str = _OTHER_WRITERS
) -> list[str]:
    """Return the lines of a table that the account of the run owns and
    that the group and others cannot write.

    Parameters
    ----------
    path
        The table.
    limit
        The most bytes that the read takes.
    stop
        The stop at a table that another account owns or can write, without
        the path. By default it names a streams table.

    Returns
    -------
    list
        The lines, as `table_lines` gives them.

    Raises
    ------
    OSError
        The file cannot be read.
    ValueError
        Another account owns the table or can write it, or `table_lines`
        refuses the file.
    """
    return table_lines(path, limit, partial(check_writers, path, stop))


def check_writers(path: Path, stop: str, status: os.stat_result) -> None:
    """Refuse a table that another account owns or can write.

    Parameters
    ----------
    path
        The table.
    stop
        The text of the stop, without the path.
    status
        The status of the open table.

    Raises
    ------
    ValueError
        Another account owns the table, or the group or others can write it.
    """
    writers = status.st_mode & (S_IWGRP | S_IWOTH)
    if writers or status.st_uid != os.geteuid():
        shown_path = quoted_if_needed(str(path), SHOWN_PATH)
        raise ValueError(f'{stop}: {shown_path}')


class StreamTable:
    """The stream rows of a tab-separated table with a header line."""

    def __init__(self, lines: list[str]) -> None:
        self._lines = lines

    def row(self, path: str) -> 'StreamRow | None':
        """Return the stream row of `path`, or None when it has none.

        Raises
        ------
        ValueError
            The table is out of form.
        """
        return self._by_path.get(path)

    @cached_property
    def _by_path(self) -> dict[str, 'StreamRow']:
        """The stream row of each path."""
        return {row.path: row for row in self._rows}

    @cached_property
    def _rows(self) -> list['StreamRow']:
        """The rows of a table in form.

        Raises
        ------
        ValueError
            The table is out of form.
        """
        if self._fault:
            raise ValueError(self._fault)
        return list(self._unchecked_rows.values())

    @cached_property
    def paths(self) -> list[str]:
        """The path of each row.

        Raises
        ------
        ValueError
            The table is out of form.
        """
        return [row.path for row in self._rows]

    @cached_property
    def _fault(self) -> str:
        """The stop text of the first fault of the table, empty for a table
        in form. Each check reads a table that passes the checks above it."""
        if self._marked:
            return (
                'the streams file starts with a byte order mark; save the '
                'file as UTF-8 without the mark'
            )
        if self._header_fault:
            return self._header_fault
        if self._return_lines:
            return (
                f'line {self._return_lines[0]} of the streams file holds a '
                'carriage return; end each line with a line feed alone'
            )
        if self._missing_columns:
            names = ', '.join(self._missing_columns)
            return (
                f'the streams file lacks the columns: {names}; name each in '
                'line 1 and give each row its field'
            )
        if self._double_columns:
            names = quoted_list(self._double_columns, SHOWN_PATH)
            return (
                f'the streams file names a column twice: {names}; keep 1 '
                'column of each name, and remove each other one from line 1 '
                'and from each row'
            )
        if self._long_rows:
            return (
                f'line {self._long_rows[0]} of the streams file holds more '
                'fields than line 1 names columns; remove the extra tab or '
                'field'
            )
        if self._pathless_rows:
            return (
                f'line {self._pathless_rows[0]} of the streams file holds no '
                'path; remove the line, or give it a path'
            )
        if self._marked_rows:
            return (
                f'line {self._marked_rows[0]} of the streams file holds a '
                'path that starts with a byte order mark; save the table '
                'again without the mark, or make it again with inspect '
                'streams'
            )
        if self._short_rows:
            return (
                f'line {self._short_rows[0]} of the streams file lacks a '
                'field; give the row a field for each column of line 1'
            )
        if self._double_path_fault:
            return self._double_path_fault
        return self._row_faults[0] if self._row_faults else ''

    @cached_property
    def _marked(self) -> bool:
        """Whether the file starts with a byte order mark."""
        return ''.join(self._lines[:1]).startswith('\ufeff')

    @cached_property
    def _header_fault(self) -> str:
        """The stop text of a header line without a name, or empty."""
        return header_fault('streams', self._lines, COLUMNS)

    @cached_property
    def _return_lines(self) -> list[int]:
        """The number of each line that holds a carriage return out of
        place: at its end, or in the header line."""
        return [
            number
            for number, line in enumerate(self._lines, start=1)
                if line.endswith('\r') or (number == 1 and '\r' in line)
        ]  # fmt: skip

    @cached_property
    def _missing_columns(self) -> list[str]:
        """The needed columns that the header line lacks."""
        return [
            name for name in self._needed_columns if name not in self._names
        ]

    @cached_property
    def _needed_columns(self) -> tuple[str, ...]:
        """The columns that the table needs: only the path for a header
        line alone."""
        return COLUMNS if self._fields else COLUMNS[:1]

    @cached_property
    def _names(self) -> list[str]:
        """The column names of the header line, none for an empty table."""
        return self._lines[0].split('\t') if self._lines else []

    @cached_property
    def _double_columns(self) -> list[str]:
        """Each name that more than 1 column has."""
        return [
            name
            for name, count in self._name_counts.items()
                if count > 1
        ]  # fmt: skip

    @cached_property
    def _name_counts(self) -> dict[str, int]:
        """The number of columns of each name. A column without a name
        does not count."""
        return Counter(filter(None, self._names))

    @cached_property
    def _long_rows(self) -> list[int]:
        """The line number of each row with more fields than the header."""
        return [
            number
            for number, fields in self._fields.items()
                if len(fields) > len(self._names)
        ]  # fmt: skip

    @cached_property
    def _pathless_rows(self) -> list[int]:
        """The line number of each row without a path."""
        return [
            number
            for number, row in self._unchecked_rows.items()
                if not row.path
        ]  # fmt: skip

    @cached_property
    def _marked_rows(self) -> list[int]:
        """The line number of each row whose path starts with a byte order
        mark."""
        return [
            number
            for number, row in self._unchecked_rows.items()
                if row.path.startswith('\ufeff')
        ]  # fmt: skip

    @cached_property
    def _short_rows(self) -> list[int]:
        """The line number of each row with fewer fields than the header."""
        return [
            number
            for number, fields in self._fields.items()
                if len(fields) < len(self._names)
        ]  # fmt: skip

    @cached_property
    def _fields(self) -> dict[int, list[str]]:
        """The fields of each row, by line number. An empty line is no row."""
        return row_fields(self._lines)

    @cached_property
    def _double_path_fault(self) -> str:
        """The stop text of a path that more than 1 row names, or empty."""
        return double_path_fault('streams', self._paths_by_line, SHOWN_PATH)

    @cached_property
    def _paths_by_line(self) -> dict[int, str]:
        """The path of each row, by line number."""
        return {
            number: row.path for number, row in self._unchecked_rows.items()
        }

    @cached_property
    def _row_faults(self) -> list[str]:
        """Each fault of each row, with the line number of the row."""
        return [
            f'line {number} of the streams file {fault}'
            for number, row in self._unchecked_rows.items()
            for fault in row.faults
        ]  # fmt: skip

    @cached_property
    def _unchecked_rows(self) -> dict[int, 'StreamRow']:
        """The stream rows by line number, before the checks."""
        return {
            number: StreamRow(dict(zip(self._names, fields)))
            for number, fields in self._fields.items()
        }


class StreamRow:
    """The streams of one video file."""

    def __init__(self, fields: dict[str, str]) -> None:
        self._fields = fields

    @property
    def path(self) -> str:
        """The path of the video file, empty in a row that ends before it."""
        return self._fields.get('path', '')

    @property
    def faults(self) -> list[str]:
        """What is out of form in the row, none for a row in form."""
        return [
            *self._number_faults,
            *self._size_faults,
            *self._track_faults,
        ]

    @property
    def _number_faults(self) -> list[str]:
        """The fault of each number field that holds another text."""
        return [
            f'holds a {name} that is not a number of 1 to 9 digits: '
            f'{self._shown(name)}, for {self._shown_path}; '
            f'correct it, or leave {empty} empty'
            for name, empty in (
                ('width', 'width and height'),
                ('height', 'width and height'),
                ('bit_depth', 'bit_depth'),
            )
                if self._fields[name]
                and not _NUMBER.fullmatch(self._fields[name])
        ]  # fmt: skip

    def _shown(self, name: str) -> str:
        """Return the field `name` for a stop line."""
        return quoted(self._fields[name], SHOWN_PATH)

    @property
    def _shown_path(self) -> str:
        """The path of the video file for a stop line."""
        return quoted_if_needed(self.path, SHOWN_PATH)

    @property
    def _size_faults(self) -> list[str]:
        """The fault of a width without a height, or the reverse."""
        return [
            f'holds a {name} without a {other}: '
            f'{self._shown(name)}, for {self._shown_path}; give '
            'both or leave both empty'
            for name, other in (('width', 'height'), ('height', 'width'))
                if self._fields[name] and not self._fields[other]
        ]  # fmt: skip

    @property
    def _track_faults(self) -> list[str]:
        """The fault of each audio track out of form."""
        return [
            'holds an audio track out of form: '
            f'{quoted(cell, SHOWN_PATH)}, for {self._shown_path}; give each '
            'track as '
            '<Language>:<Format>:<Channels>:<Title>, with <Channels> as 6, '
            "as 8 / 6, or empty, and with ' | ' only between 2 tracks"
            for cell in self._track_cells
                if not _TRACK.fullmatch(cell)
        ]  # fmt: skip

    @cached_property
    def _track_cells(self) -> list[str]:
        """The text of each audio track."""
        return [cell for cell in self._fields['audio'].split(' | ') if cell]

    @property
    def container(self) -> str:
        """The container format, empty when `mediainfo` read none.

        A value of white space and control characters only reads as none.
        """
        if CONTROLS.sub('', self._fields['container']).strip():
            return self._fields['container']
        return ''

    @property
    def resolution(self) -> str:
        """The resolution class, such as `1080p`."""
        if not self._fields['width']:
            return ''
        width = int(self._fields['width'])
        height = int(self._fields['height'])
        if width >= 3200 or height >= 1700:
            return '2160p'
        if width >= 1700 or height >= 1000:
            return '1080p'
        if width >= 1200 or height >= 700:
            return '720p'
        return f'{height}p'

    @property
    def video(self) -> str:
        """The video format and its bit depth when that is 10."""
        if self._fields['bit_depth'] == '10':
            return f'{self._fields["video_format"]} 10-bit'
        return self._fields['video_format']

    @property
    def hdr(self) -> str:
        """The HDR formats, such as `Dolby Vision, HDR10`."""
        formats = filter(None, self._fields['hdr_format'].split(' / '))
        return ', '.join(HDR_NAMES.get(name, name) for name in formats)

    @property
    def audio(self) -> str:
        """The distinct audio formats with their channel layouts."""
        audio = [_track_audio(track) for track in self._tracks]
        return ', '.join(dict.fromkeys(filter(None, audio)))

    @property
    def languages(self) -> str:
        """The distinct audio languages, such as `en, ja`."""
        codes = [
            track.language.split('-')[0]
            for track in self._tracks
                if track.language
        ]  # fmt: skip
        return ', '.join(dict.fromkeys(codes))

    def disagreements(
        self, claims: dict[str, str]
    ) -> list[tuple[str, str, str]]:
        """Return each claim of a name that these streams contradict.

        Parameters
        ----------
        claims
            The stream facts that a file name claims, by fact name.

        Returns
        -------
        list
            The fact name, the claim, and what the streams hold.
        """
        return [
            (fact, claim, self._held[fact])
            for fact, claim in claims.items()
                if fact in self._held and not self._holds(fact, claim)
        ]  # fmt: skip

    @property
    def _held(self) -> dict[str, str]:
        """What the streams hold for each fact that a name can claim."""
        return {
            'resolution': self.resolution,
            'video': self.video,
            'bit depth': self.video,
            'hdr': self.hdr or 'none',
            'audio': self.audio or 'none',
            'channels': self.audio or 'none',
            'languages': self.languages or 'none',
        }

    def _holds(self, fact: str, claim: str) -> bool:
        """Return whether the streams hold the claim of one fact."""
        if fact == 'resolution':
            return claim == self.resolution
        if fact == 'video':
            return self.video.split(' ')[0] == claim
        if fact == 'bit depth':
            return '10-bit' in self.video
        if fact == 'hdr':
            names = claim.split(', ')
            return all(_hdr_held(name, self._hdr_formats) for name in names)
        if fact == 'audio':
            return set(claim.split(', ')) <= self._formats
        if fact == 'channels':
            return claim in self._layouts
        if claim == 'multi':
            return len(self._codes) >= 2
        return claim in self._codes

    @property
    def _hdr_formats(self) -> list[str]:
        """The HDR format names."""
        return self.hdr.split(', ') if self.hdr else []

    @property
    def _formats(self) -> set[str]:
        """The audio format names."""
        return {FORMAT_NAMES.get(t.format, t.format) for t in self._tracks}

    @property
    def _layouts(self) -> set[str]:
        """The audio channel layouts."""
        return {LAYOUTS.get(track.channels, '') for track in self._tracks}

    @property
    def _codes(self) -> list[str]:
        """The audio language codes."""
        return self.languages.split(', ') if self.languages else []

    @cached_property
    def _tracks(self) -> list[Track]:
        """The audio tracks."""
        parts = (cell.split(':', 3) for cell in self._track_cells)
        return [
            Track(language, name, _channel_count(channels), title)
            for language, name, channels, title in parts
        ]


def stream_line(
    path: str,
    container: str,
    video_format: str,
    size: tuple[int, int] | None,
    bit_depth: int | None,
    hdr_format: str,
    tracks: list[Track],
) -> str:
    """Return the row of 1 video in a table with the header `COLUMNS`.

    `StreamTable` reads the row back as the same values. A space replaces
    each control character and each lone surrogate of a text, and each
    colon of a language or a track format. A slash replaces each `|` of a
    track. No command calls this function yet.

    Parameters
    ----------
    path
        The path of the video file, as listed, never empty and without a
        byte order mark at its start.
    container
        The container format, empty for a video without one.
    video_format
        The format of the video track.
    size
        The width and the height, each from 0 to 999999999.
    bit_depth
        The bit depth, from 0 to 999999999.
    hdr_format
        The HDR formats, with ` / ` between them.
    tracks
        The audio tracks, each channel count from 0 to 999999999.

    Returns
    -------
    str
        The fields of the row, joined by tabs, without a line end.
    """
    width, height = size or ('', '')
    depth = '' if bit_depth is None else bit_depth
    audio = ' | '.join(map(_track_cell, tracks))
    values = [
        path, container, video_format, width, height, depth, hdr_format, audio,
    ]  # fmt: skip
    return '\t'.join(_UNFIT.sub(' ', str(value)) for value in values)


def _track_cell(track: Track) -> str:
    """Return the text of 1 audio track of a row."""
    names = [track.language, track.format]
    language, name = [text.replace(':', ' ') for text in names]
    channels = '' if track.channels is None else track.channels
    return f'{language}:{name}:{channels}:{track.title}'.replace('|', '/')


def _channel_count(value: str) -> int | None:
    """Return the first number of a channel value such as `8 / 6`, or None
    for an empty one."""
    return int(value.split(' / ')[0]) if value else None


def _hdr_held(name: str, formats: list[str]) -> bool:
    """Return whether the HDR formats hold the claimed HDR format."""
    if name == 'HDR10':
        return any(held.startswith('HDR10') for held in formats)
    return name in formats


def _track_audio(track: Track) -> str:
    """Return the format and the channel layout of one audio track, or the
    format alone without a channel count."""
    name = FORMAT_NAMES.get(track.format, track.format)
    layout = LAYOUTS.get(track.channels, f'{track.channels}ch')
    atmos = ' Atmos' if 'atmos' in track.title.lower() else ''
    if track.channels is None:
        return f'{name}{atmos}'
    return f'{name} {layout}{atmos}'

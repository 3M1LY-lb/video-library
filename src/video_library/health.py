"""Health records of the files: the damage record and the CRC32 test."""

from functools import cached_property
from pathlib import Path

from .controls import quoted, quoted_if_needed
from .table import double_path_fault, header_fault, row_fields

DAMAGE_MARKS = (
    ('TRUNCATED', 'truncated'),
    ('short copy', 'short copy'),
    ('suspect', 'suspect'),
)
_DAMAGE_COLUMNS = ('path', 'size', 'match kind', 'evidence')
# The results that a row of the CRC32 table can hold.
_CRC32_RESULTS = ('ok', 'mismatch')
_CRC32_COLUMNS = ('path', 'size', 'expected', 'actual', 'result')
CRC32_HEADER = '\t'.join(_CRC32_COLUMNS)
# The most characters of a wrong header line in a stop.
_LINE_CUT = 40


class DamageRecord:
    """The files that a damage investigation found damaged or suspect.

    Each line holds the path, the size, the match kind and the evidence.
    """

    def __init__(self, lines: list[str]) -> None:
        self._lines = lines

    @cached_property
    def reasons(self) -> dict[str, str]:
        """The short damage reason of each path.

        Raises
        ------
        ValueError
            The record is out of form.
        """
        if self._fault:
            raise ValueError(self._fault)
        return {
            path: _reason(evidence)
            for path, _, _, evidence in self._fields.values()
        }

    @cached_property
    def _fault(self) -> str:
        """The stop text of the first fault of the record, empty for a
        record in form."""
        for number, fields in self._fields.items():
            if fields[0].startswith('\ufeff'):
                return (
                    f'line {number} of the damage file holds a path that '
                    'starts with a byte order mark; save the table again '
                    'without the mark'
                )
            if len(fields) < len(_DAMAGE_COLUMNS):
                return _short_row_fault('damage', number, _DAMAGE_COLUMNS)
            if len(fields) > len(_DAMAGE_COLUMNS):
                return (
                    f'line {number} of the damage file holds more than '
                    f'{len(_DAMAGE_COLUMNS)} fields: '
                    + ', '.join(_DAMAGE_COLUMNS)
                    + '; remove the extra tab or field'
                )
        return self._double_path_fault

    @cached_property
    def _double_path_fault(self) -> str:
        """The stop text of a path that more than 1 row names, or empty."""
        return double_path_fault('damage', self._paths_by_line)

    @cached_property
    def _paths_by_line(self) -> dict[int, str]:
        """The path of each row, by line number."""
        return {number: fields[0] for number, fields in self._fields.items()}

    @cached_property
    def _fields(self) -> dict[int, list[str]]:
        """The fields of each row, by line number. An empty line is no row."""
        return row_fields(self._lines, header=False)


class Crc32Table:
    """The CRC32 test result of each tested file, from a table."""

    def __init__(self, lines: list[str], path: Path) -> None:
        self._lines = lines
        self._path = path

    @cached_property
    def results(self) -> dict[str, str]:
        """The result of each path: `ok` or `mismatch`.

        Raises
        ------
        ValueError
            The table is out of form, or a result is another text.
        """
        if self._fault:
            raise ValueError(self._fault)
        rows = self._fields.values()
        results = {path: result for path, _, _, _, result in rows}
        for path, result in results.items():
            if result not in _CRC32_RESULTS:
                raise ValueError(
                    f'bad CRC32 result: {quoted(result)}; path '
                    f'{quoted_if_needed(path)} in '
                    f'{quoted_if_needed(str(self._path))}; a result is '
                    + ' or '.join(sorted(_CRC32_RESULTS))
                )
        return results

    @cached_property
    def _fault(self) -> str:
        """The stop text of the first fault of the table, empty for a table
        in form."""
        if self._header_fault:
            return self._header_fault
        if self._columns_fault:
            return self._columns_fault
        for number, fields in self._fields.items():
            if len(fields) < len(_CRC32_COLUMNS):
                return _short_row_fault('crc32', number, _CRC32_COLUMNS)
            if len(fields) > len(_CRC32_COLUMNS):
                return (
                    f'line {number} of the crc32 file holds more than '
                    f'{len(_CRC32_COLUMNS)} fields; remove the extra tab or '
                    'field'
                )
            if not fields[0]:
                return (
                    f'line {number} of the crc32 file holds no path; remove '
                    'the line, or give it a path'
                )
        if self._double_path_fault:
            return self._double_path_fault
        return ''

    @cached_property
    def _header_fault(self) -> str:
        """The stop text of a header line without a name, or empty."""
        return header_fault('crc32', self._lines, _CRC32_COLUMNS)

    @cached_property
    def _columns_fault(self) -> str:
        """The stop text of a line 1 other than the columns in their order,
        or empty."""
        line = self._lines[0]
        if line.split('\t') == list(_CRC32_COLUMNS):
            return ''
        return (
            'line 1 of the crc32 file is not the header line: '
            f'{quoted(line, _LINE_CUT)}; correct it, or add the '
            'header line above it, with a tab between 2 columns: '
            + ', '.join(_CRC32_COLUMNS)
        )

    @cached_property
    def _double_path_fault(self) -> str:
        """The stop text of a path that more than 1 row names, or empty."""
        return double_path_fault('crc32', self._paths_by_line)

    @cached_property
    def _paths_by_line(self) -> dict[int, str]:
        """The path of each row, by line number."""
        return {number: fields[0] for number, fields in self._fields.items()}

    @cached_property
    def _fields(self) -> dict[int, list[str]]:
        """The fields of each row, by line number. An empty line is no row."""
        return row_fields(self._lines)


def _short_row_fault(file: str, number: int, columns: tuple[str, ...]) -> str:
    """Return the stop text of a row with fewer fields than columns."""
    return (
        f'line {number} of the {file} file lacks a field; give the row a field '
        'for each column: ' + ', '.join(columns)
    )


def _reason(evidence: str) -> str:
    """Return the short damage reason that the evidence names."""
    for mark, reason in DAMAGE_MARKS:
        if mark in evidence:
            return reason
    return 'damaged'

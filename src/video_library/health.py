"""Health records of the files: the damage record and the CRC32 test."""

from functools import cached_property
from pathlib import Path

DAMAGE_MARKS = (
    ('TRUNCATED', 'truncated'),
    ('short copy', 'short copy'),
    ('suspect', 'suspect'),
)
# The results that a row of the CRC32 table can hold.
_CRC32_RESULTS = ('ok', 'mismatch')


class DamageRecord:
    """The files that a damage investigation found damaged or suspect.

    Each line holds the path, the size, the match kind and the evidence.
    """

    def __init__(self, lines: list[str]) -> None:
        self._lines = lines

    @cached_property
    def reasons(self) -> dict[str, str]:
        """The short damage reason of each path."""
        rows = (line.split('\t') for line in self._lines)
        return {path: _reason(evidence) for path, _, _, evidence in rows}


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
            A result is another text.
        """
        _, *lines = self._lines
        rows = (line.split('\t') for line in lines)
        results = {path: result for path, _, _, _, result in rows}
        for path, result in results.items():
            if result not in _CRC32_RESULTS:
                raise ValueError(
                    f'bad CRC32 result: {result!r}; path {path} in '
                    f'{self._path}; a result is '
                    + ' or '.join(sorted(_CRC32_RESULTS))
                )
        return results


def _reason(evidence: str) -> str:
    """Return the short damage reason that the evidence names."""
    for mark, reason in DAMAGE_MARKS:
        if mark in evidence:
            return reason
    return 'damaged'

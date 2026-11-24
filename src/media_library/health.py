"""Health records of the files: the damage record and the CRC32 test."""

from functools import cached_property

DAMAGE_MARKS = (
    ('TRUNCATED', 'truncated'),
    ('short copy', 'short copy'),
    ('suspect', 'suspect'),
)


class DamageRecord:
    """The files that a damage investigation found damaged or suspect.

    Each line holds the path, the size, the match kind and the evidence.
    """

    def __init__(self, text: str) -> None:
        self._text = text

    @cached_property
    def reasons(self) -> dict[str, str]:
        """The short damage reason of each path."""
        lines = (line.split('\t') for line in self._text.splitlines())
        return {path: _reason(evidence) for path, _, _, evidence in lines}


class Crc32Table:
    """The CRC32 test result of each tested file, from a table."""

    def __init__(self, text: str) -> None:
        self._text = text

    @cached_property
    def results(self) -> dict[str, str]:
        """The result of each path: `ok` or `mismatch`."""
        _, *lines = self._text.splitlines()
        rows = (line.split('\t') for line in lines)
        return {path: result for path, _, _, _, result in rows}


def _reason(evidence: str) -> str:
    """Return the short damage reason that the evidence names."""
    for mark, reason in DAMAGE_MARKS:
        if mark in evidence:
            return reason
    return 'damaged'

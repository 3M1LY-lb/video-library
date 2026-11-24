"""Health records of the files: the damage record and the CRC32 test."""

from functools import cached_property


class DamageRecord:
    """The files that a damage investigation found damaged or suspect.

    Each line holds the path, the size, the match kind and the evidence.
    """

    def __init__(self, text: str) -> None:
        self._text = text

    @cached_property
    def reasons(self) -> dict[str, str]:
        """The short damage reason of each path."""
        raise NotImplementedError


class Crc32Table:
    """The CRC32 test result of each tested file, from a table."""

    def __init__(self, text: str) -> None:
        self._text = text

    @cached_property
    def results(self) -> dict[str, str]:
        """The result of each path: `ok` or `mismatch`."""
        raise NotImplementedError

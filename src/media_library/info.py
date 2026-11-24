"""The `INFO.yaml` file of one library folder."""

from functools import cached_property
from typing import NamedTuple


class InfoItem(NamedTuple):
    name: str
    code: tuple[int, int] | None
    attributes: dict[str, str]
    crc32: str
    verified: bool


class InfoFile:
    """The attributes, CRC32 values and show of the files in a folder.

    One entry covers each run of episodes with the same attributes.
    """

    def __init__(
        self, items: list[InfoItem], show: str, verified_on: str
    ) -> None:
        self._items = items
        self._show = show
        self._verified_on = verified_on

    @property
    def text(self) -> str:
        """The YAML text of the file."""
        raise NotImplementedError

    @cached_property
    def _entries(self) -> list[tuple[str, dict[str, str]]]:
        """The key and the attributes of each entry under `files`."""
        raise NotImplementedError

    @cached_property
    def _crc32(self) -> dict[str, str]:
        """The CRC32 value of each file name that has one."""
        raise NotImplementedError

    @cached_property
    def _verified(self) -> bool:
        """Whether every listed CRC32 value passed the test."""
        raise NotImplementedError


def scalar(value: str) -> str:
    """Return `value` as a YAML scalar that reads back as this text."""
    raise NotImplementedError

"""Where one file of the drive goes, and the facts its name states."""

from functools import cached_property
from typing import Protocol

from media_library.catalog import Rule

__all__ = ['Placement', 'Rule', 'Show']


class Placement:
    """One listed file, read with the catalog rule that matches it."""

    def __init__(self, path: str, rule: Rule | None) -> None:
        self._path = path
        self._rule = rule

    @property
    def kind(self) -> str:
        """What the file is: `episode`, `extra`, `movie`, `other`,
        `subtitle`, `artwork`, `readme`, `remove`, `delete`, or
        `unplanned`."""
        raise NotImplementedError

    @property
    def season(self) -> int | None:
        """The season number, or None."""
        raise NotImplementedError

    @property
    def episode(self) -> int | None:
        """The episode number, or None."""
        raise NotImplementedError

    @property
    def title(self) -> str:
        """The episode title as a dotted name, or an empty name."""
        raise NotImplementedError

    @property
    def extra_name(self) -> str:
        """The name of an extra, as a dotted name."""
        raise NotImplementedError

    @property
    def language(self) -> str:
        """The language code of a subtitle, or an empty text."""
        raise NotImplementedError

    @property
    def facts(self) -> dict[str, object]:
        """The source, edition, group and stream claims of the names."""
        raise NotImplementedError

    @property
    def crc32(self) -> str:
        """The CRC32 value in the file name, or an empty text."""
        raise NotImplementedError

    @property
    def extension(self) -> str:
        """The file extension in lower case, without its dot."""
        raise NotImplementedError


class ShowFile(Protocol):
    kind: str
    season: int | None
    episode: int | None
    title: str
    extra_name: str
    extension: str


class Show:
    """The layout of one show folder in the library."""

    def __init__(self, folder: str, placements: list[ShowFile]) -> None:
        self._folder = folder
        self._placements = placements

    @property
    def seasons(self) -> list[int]:
        """The regular season numbers on the drive, in order."""
        raise NotImplementedError

    @property
    def width(self) -> int:
        """The digit count of every episode number of the show."""
        raise NotImplementedError

    def path(self, placement: ShowFile) -> str:
        """Return the library path of an episode or an extra."""
        raise NotImplementedError

    @cached_property
    def _seasons_of(self) -> list[int | None]:
        """The season of each episode."""
        raise NotImplementedError

    @cached_property
    def _episodes_of(self) -> list[int]:
        """The number of each episode."""
        raise NotImplementedError

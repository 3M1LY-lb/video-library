"""The plan for a whole drive: where each file goes, and what is new."""

from collections.abc import Callable
from functools import cached_property
from typing import NamedTuple

from media_library.catalog import Catalog, Rule, Ruling
from media_library.health import Crc32Table, DamageRecord
from media_library.info import InfoFile, InfoItem
from media_library.listing import Listing
from media_library.placement import Placement, Show
from media_library.streams import StreamTable

__all__ = [
    'Disagreement', 'InfoFile', 'InfoItem', 'Library', 'Placement', 'Row',
    'Rule', 'Ruling', 'RulingEntry', 'Show',
]  # fmt: skip


class Row(NamedTuple):
    action: str
    old: str
    new: str
    ruling: str


class RulingEntry(NamedTuple):
    ruling: Ruling
    paths: tuple[str, ...]


class Disagreement(NamedTuple):
    old: str
    new: str
    fact: str
    claim: str
    held: str


class Library:
    """The planned library of one drive, built from its listing."""

    def __init__(
        self,
        listing: Listing,
        catalog: Catalog,
        streams: StreamTable,
        damage: DamageRecord,
        crc32: Crc32Table,
        read_text: Callable[[str], str],
        verified_on: str,
    ) -> None:
        self._listing = listing
        self._catalog = catalog
        self._streams = streams
        self._damage = damage
        self._crc32 = crc32
        self._read_text = read_text
        self._verified_on = verified_on

    @cached_property
    def rows(self) -> list[Row]:
        """The plan rows: files, then new files, then folders."""
        raise NotImplementedError

    @cached_property
    def created(self) -> dict[str, str]:
        """The text of each new file, by its library path."""
        raise NotImplementedError

    @cached_property
    def rulings(self) -> list[RulingEntry]:
        """Each open case with the old paths that it holds back."""
        raise NotImplementedError

    @cached_property
    def disagreements(self) -> list[Disagreement]:
        """Each claim of an old name that the stream data contradicts."""
        raise NotImplementedError

    @cached_property
    def overrides(self) -> list[tuple[str, str]]:
        """The suspect files of the damage record that pass the CRC32."""
        raise NotImplementedError

    @cached_property
    def _placements(self) -> dict[str, Placement]:
        """The placement of each listed file.

        Raises
        ------
        ValueError
            The catalog leaves a file unplanned."""
        raise NotImplementedError

    @cached_property
    def _rules(self) -> dict[str, Rule | None]:
        """The catalog rule of each listed file."""
        raise NotImplementedError

    @cached_property
    def _shows(self) -> dict[str, Show]:
        """The layout of each show folder."""
        raise NotImplementedError

    @cached_property
    def _targets(self) -> dict[str, str]:
        """The new path of each listed file, empty for a deleted file."""
        raise NotImplementedError

    @cached_property
    def _video_targets(self) -> dict[str, str]:
        """The new path of each file that is not a subtitle."""
        raise NotImplementedError

    @cached_property
    def _subtitles(self) -> dict[str, tuple[str, str]]:
        """The new path and the open case of each subtitle."""
        raise NotImplementedError

    @cached_property
    def _subtitle_videos(self) -> dict[str, str]:
        """The video of each subtitle."""
        raise NotImplementedError

    @cached_property
    def _rulings_of(self) -> dict[str, str]:
        """The open case of each held-back file."""
        raise NotImplementedError

    @cached_property
    def _info_files(self) -> dict[str, str]:
        """The INFO.yaml text of each library folder."""
        raise NotImplementedError

    @cached_property
    def _attributes(self) -> dict[str, dict[str, str]]:
        """The INFO.yaml attributes of each video."""
        raise NotImplementedError

    @cached_property
    def _damage_of(self) -> dict[str, str]:
        """The damage reason of each damaged file."""
        raise NotImplementedError

    @cached_property
    def _readmes(self) -> dict[str, str]:
        """The README.md text of each folder with release notes."""
        raise NotImplementedError

    @cached_property
    def _nomedia(self) -> dict[str, str]:
        """The empty .nomedia file of each extras folder."""
        raise NotImplementedError

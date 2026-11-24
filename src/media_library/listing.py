"""The listing of a drive: one line per file or folder."""

from functools import cached_property
from typing import NamedTuple


class ListedFile(NamedTuple):
    path: str
    size: int


class Listing:
    """The files and folders of a tab-separated drive listing.

    Each line holds the kind (`f` or `d`), the size in bytes, and the path
    relative to the listed folder. The root folder has an empty path.
    """

    def __init__(self, text: str) -> None:
        self._text = text

    @cached_property
    def files(self) -> list[ListedFile]:
        """The listed files, in listing order."""
        raise NotImplementedError

    @cached_property
    def folders(self) -> list[str]:
        """The listed folder paths without the root, in listing order."""
        raise NotImplementedError

    @cached_property
    def _rows(self) -> list[tuple[str, int, str]]:
        """The kind, size and path of each line.

        Raises
        ------
        ValueError
            A line holds a kind other than `f` or `d`.
        """
        raise NotImplementedError

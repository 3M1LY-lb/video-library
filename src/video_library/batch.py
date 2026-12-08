"""The save file of a batch: one JSON document of its listed paths."""

import re
from collections.abc import Iterator
from functools import cached_property
from pathlib import Path
from typing import Any

from video_library.listing import (
    ListedFile,
)

_FORMAT = 'video-library-batch'
_VERSION = 1
_MEMBERS = ('format', 'version', 'root', 'state', 'files')
_ENTRY = ('path', 'kind', 'size', 'mtime_ns', 'facts')
_SHOWN = 40
_PATH_SHOWN = 200
_SURROGATE = re.compile('[\ud800-\udfff]')


class SaveFile:
    """The save file of one batch: its listed paths with their values.

    The listed paths come from a drive, so the tool reads a path of the
    save file only after `_entry` accepts it.
    """

    def __init__(self, path: Path) -> None:
        self._path = path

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
        raise NotImplementedError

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
        raise NotImplementedError

    @property
    def _entries(self) -> dict[str, dict[str, Any]]:
        """The valid entries by path, in document order.

        Raises
        ------
        ValueError
            The document is not valid, or 2 entries hold one path.
        """
        raise NotImplementedError

    @property
    def _listed_entries(self) -> list[Any]:
        """The `files` member of a document of the known format.

        Raises
        ------
        ValueError
            The document is no JSON object, lacks a member or holds an
            unknown one, has another format or version, or holds `files`
            that are no list or a `state` that is no object.
        """
        raise NotImplementedError

    @cached_property
    def _document(self) -> Any:
        """The parsed JSON text of the save file.

        Raises
        ------
        OSError
            The save file cannot be read.
        ValueError
            The save file holds no JSON text in UTF-8, or a member that
            `_members` refuses.
        """
        raise NotImplementedError

    @property
    def _stop_head(self) -> str:
        """The start of a stop line on the document."""
        raise NotImplementedError

    @property
    def _name(self) -> str:
        """The path of the save file, as a stop line prints it."""
        raise NotImplementedError

    @property
    def _missing_members(self) -> list[str]:
        """The members of the schema that the document lacks."""
        raise NotImplementedError

    @property
    def _unknown_members(self) -> list[str]:
        """The members of the document that the schema does not name."""
        raise NotImplementedError

    @property
    def _format(self) -> str:
        """The format and the version of the document, as a stop line
        shows them."""
        raise NotImplementedError

    def _entry(self, number: int, value: Any) -> dict[str, Any]:
        """Return the entry `value` at `number` in `files` when valid.

        Raises
        ------
        ValueError
            `value` is no object of the entry members alone, or holds a
            path, a kind, a size, a time or facts that the tool refuses.
        """
        raise NotImplementedError


def _shown(text: str, cut: int = _SHOWN) -> str:
    """Return `text` for a stop line: each control character in its escape
    form, and cut to `cut` characters with `...` at the cut."""
    raise NotImplementedError


def _members(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Return the JSON object of the members `pairs`.

    Raises
    ------
    _BadMember
        A key comes 2 times, or a key or a text of its value does not
        encode as UTF-8.
    """
    raise NotImplementedError


class _BadMember(ValueError):
    """A member of the save file that the load refuses."""


def _texts(value: Any) -> Iterator[str]:
    """Yield `value` when it is a text, and each text in a list `value`."""
    raise NotImplementedError

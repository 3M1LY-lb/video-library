"""The listing of a drive: one line per file or folder."""

from functools import cached_property
from typing import NamedTuple, Protocol

from .controls import CONTROLS, quoted, quoted_if_needed

CHANGED = 'changed since the listing; make a new listing'
"""The cause at a file that is no longer the listed file."""


class ListedFile(NamedTuple):
    path: str
    size: int


class DriveListing(Protocol):
    """The listed files and folders of a drive, which a plan reads."""

    @property
    def files(self) -> list[ListedFile]: ...

    @property
    def folders(self) -> list[str]: ...


class Listing:
    """The files and folders of a tab-separated drive listing.

    Each line holds the kind (`f` or `d`), the size in bytes, and the path
    relative to the listed folder. The root folder has an empty path.
    """

    def __init__(self, lines: list[str]) -> None:
        self._lines = lines

    @cached_property
    def files(self) -> list[ListedFile]:
        """The listed files, in listing order."""
        return [
            ListedFile(path, size)
            for kind, size, path in self.rows
                if kind == 'f'
        ]  # fmt: skip

    @cached_property
    def folders(self) -> list[str]:
        """The listed folder paths without the root, in listing order."""
        return [
            path
            for kind, _, path in self.rows
                if kind == 'd' and path
        ]  # fmt: skip

    @cached_property
    def rows(self) -> list[tuple[str, int, str]]:
        """The kind, size and path of each line.

        Raises
        ------
        ValueError
            A line holds a kind other than `f` or `d`, or a path that the
            tool refuses.
            A line holds fewer than 3 fields.
            A line holds a size that `int` refuses, or a size below 0.
        """
        rows = []
        for number, line in enumerate(self._lines, start=1):
            fields = line.split('\t', 2)
            if len(fields) < 3:
                raise ValueError(
                    f'bad --listing line {number}: {len(fields)} of 3 '
                    'fields; kind, size and path, separated by tabs'
                )
            kind, size, path = fields
            if kind not in ('f', 'd'):
                raise ValueError(f'bad listing line: {quoted(kind)}')
            problem = path_problem(path)
            if problem:
                raise ValueError(f'listing {problem}')
            try:
                size_in_bytes = int(size)
            except ValueError as error:
                raise ValueError(
                    f'bad --listing line {number}: size {quoted(size)}; '
                    'a whole number of bytes'
                ) from error
            if size_in_bytes < 0:
                raise ValueError(
                    f'bad --listing line {number}: size {quoted(size)}; '
                    'a whole number of bytes, 0 or more'
                )
            rows.append((kind, size_in_bytes, path))
        return rows


def path_problem(path: str, cut: int | None = None) -> str:
    """Return why the tool refuses a relative path, or ''.

    Parameters
    ----------
    path
        A path relative to the listed folder. The empty path names that
        folder.
    cut
        The most characters of the path in the problem, or None for each
        one.

    Returns
    -------
    str
        The problem of a path that is absolute, has a `.`, `..` or empty
        part, or holds a control character, U+FFFE, or U+FFFF, with the
        path in the form that `quoted_if_needed` gives, or ''.
    """
    parts = path.split('/')
    if path.startswith('/'):
        reason = 'is absolute'
    elif {'.', '..'} & set(parts):
        reason = 'has a . or .. part'
    elif path and '' in parts:
        reason = 'has an empty part'
    elif CONTROLS.search(path):
        reason = 'holds a control character'
    elif {'\ufffe', '\uffff'} & set(path):
        # A YAML reader refuses an INFO.yaml that holds one of the two.
        reason = (
            'holds U+FFFE or U+FFFF; give the file or the folder another name'
        )
    else:
        return ''
    return f'path {reason}: {quoted_if_needed(path, cut)}'

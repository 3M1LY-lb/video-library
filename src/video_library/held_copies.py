"""The titles and the labels that the library names of the copies of 1
episode hold."""

from functools import cached_property
from typing import NamedTuple


class HeldName(NamedTuple):
    """The words of a library name after its code: the title, then the
    label, '' for the plain copy."""

    title: str
    label: str


class HeldCopies:
    """The copies of 1 episode. `words` holds the words after the code of
    each copy by its path, '' for a name that is no library name, and
    `titles` holds the title of its rule, or None. With `keeps_titles`, a new
    name takes the title of the old name, not the title of the rule."""

    def __init__(
        self,
        words: dict[str, str],
        titles: dict[str, str | None],
        *,
        keeps_titles: bool,
    ) -> None:
        self._words = words
        self._titles = titles
        self._keeps_titles = keeps_titles

    @cached_property
    def names(self) -> dict[str, HeldName]:
        """The title and the label of each copy of `_splits` whose new name
        no other copy takes, by its path: none for an episode without a
        second copy, and none for a path that another copy has in another
        letter case."""
        raise NotImplementedError

    @cached_property
    def _new_names(self) -> dict[str, HeldName]:
        """The `_new_name` of each copy of `_splits`, by its path."""
        raise NotImplementedError

    def _new_name(self, path: str) -> HeldName:
        """Return the title and the label of the new name of a copy of
        `_splits`."""
        raise NotImplementedError

    @cached_property
    def _splits(self) -> dict[str, HeldName]:
        """The title and the label of each copy whose name gives them, by
        its path (`_split`)."""
        raise NotImplementedError

    def _keeps_3d(self, path: str) -> bool:
        """Return whether the rule of a copy holds the 3D label of its name:
        `tidy` reads that label only beside a known title."""
        raise NotImplementedError

    def _split(self, path: str) -> HeldName | None:
        """Return the title and the label of the library name of a copy. The
        label is the rest of the words after the first start of `_starts`,
        when a rule can hold it (`_is_label`) and the name holds no release
        word (`_is_release`), or else a `CopyLabel`."""
        raise NotImplementedError

    def _starts(self, path: str) -> list[str]:
        """Return the words that can stand before the label of a copy, each
        with a dot after them: the title of its rule, then `_shared_words`.
        A new title without words gives none, because Kodi can read a label
        directly after the code as a part of the episode."""
        raise NotImplementedError

    @cached_property
    def _shared_words(self) -> str:
        """The words that start each library name, or '' for 1 such name."""
        raise NotImplementedError


def _is_release(words: str) -> bool:
    """Return whether the words of a name hold a release word: a group, a
    source, or a stream claim other than a resolution."""
    raise NotImplementedError


def _is_label(label: str) -> bool:
    """Return whether a rule can hold `label` as the label of a copy that is
    no 3D copy, and `check` passes it. The plain copy has the label ''."""
    raise NotImplementedError

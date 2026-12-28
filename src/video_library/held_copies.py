"""The titles and the labels that the library names of the copies of 1
episode hold."""

import re
from collections import Counter
from functools import cached_property
from itertools import takewhile
from typing import NamedTuple

from .catalog import LABEL
from .copy_label import CopyLabel
from .episode_name import EpisodeName
from .folder_name import PART_3D
from .kodi import PART_WORDS
from .library import label_3d
from .names import NAME_LIMIT, holds_sample, name_size, slug
from .placement import PART_LABEL
from .release_name import ReleaseName

# The words of an extra, which name no copy of the episode.
_EXTRA_WORDS = ('trailer', 'samples', 'behind.the.scenes')
# The spellings of a part and of an episode that the other tests of
# `_names_no_copy` do not read, such as `part.ii`, `part.two` or `ep02`.
_WRITTEN_NUMBER = re.compile(
    rf'(?:^|\.)(?:{PART_WORDS}\.?(?:[ivx]+|one|two|three|four)'
    r'|ep(?:isode)?\.?[0-9]+|e[0-9]+[a-i])(?=\.|$)'
)


class HeldName(NamedTuple):
    """The words of a library name after its code: the title, then the
    label, '' for the plain copy."""

    title: str
    label: str


class HeldCopies:
    """The copies of 1 episode. `words` holds the words after the code of
    each copy by its path, '' for a name that is no library name, and
    `titles` holds the title of its rule, or None. `read_titles` holds the
    title that `plan` reads from the name of each. With `keeps_titles`, a new
    name takes the title of the old name, not the title of the rule."""

    def __init__(
        self,
        words: dict[str, str],
        titles: dict[str, str | None],
        read_titles: dict[str, str],
        *,
        keeps_titles: bool,
    ) -> None:
        self._words = words
        self._titles = titles
        self._read_titles = read_titles
        self._keeps_titles = keeps_titles

    @cached_property
    def names(self) -> dict[str, HeldName]:
        """The title and the label of each copy of `_splits` whose new name
        no other copy takes and that `_fits` passes, by its path: none for
        an episode without a second copy, and none for a path that another
        copy has in another letter case."""
        if len(self._words) < 2:
            return {}
        counts = Counter(self._new_names.values())
        spellings = Counter(map(str.casefold, self._words))
        return {
            path: name
            for path, name in self._splits.items()
                if counts[self._new_names[path]] == 1
                and spellings[path.casefold()] == 1
                and self._fits(path)
        }  # fmt: skip

    def _fits(self, path: str) -> bool:
        """Return whether the name of a copy of `_splits` has at most
        `NAME_LIMIT` bytes with the words of its new name."""
        words = '.'.join(filter(None, self._new_names[path]))
        size = name_size(path.rpartition('/')[2]) - len(self._words[path])
        return size + len(words) <= NAME_LIMIT

    @cached_property
    def _new_names(self) -> dict[str, HeldName]:
        """The `_new_name` of each copy of `_splits`, by its path."""
        return {path: self._new_name(path) for path in self._splits}

    def _new_name(self, path: str) -> HeldName:
        """Return the title and the label of the new name of a copy of
        `_splits`."""
        name = self._splits[path]
        title = self._titles[path]
        if title is None or (self._keeps_titles and name.title):
            return name
        return name._replace(title=slug(title))

    @cached_property
    def _splits(self) -> dict[str, HeldName]:
        """The title and the label of each copy whose name gives them, by
        its path (`_split`)."""
        return {
            path: name
            for path, words in self._words.items()
                if words
                and not self._keeps_3d(path)
                and (name := self._split(path)) is not None
        }  # fmt: skip

    def _keeps_3d(self, path: str) -> bool:
        """Return whether the rule of a copy holds the 3D label of its name:
        `tidy` reads that label only beside a known title."""
        known = self._keeps_titles or self._titles[path] is not None
        return known and bool(label_3d(self._words[path]))

    def _split(self, path: str) -> HeldName | None:
        """Return the title and the label of the library name of a copy. The
        label is the rest of the words after the first start of `_starts`,
        when a rule can hold it (`_is_label`) and the name holds no release
        word (`_is_release`), or else a `CopyLabel`."""
        words = self._words[path]
        start = next(filter(f'{words}.'.startswith, self._starts(path)), '')
        label = words[len(start) :]
        if start and not _is_release(words) and _is_label(label):
            return HeldName(start[:-1], label)
        copy = CopyLabel(words)
        if not copy.number:
            return None
        return HeldName(copy.before, f'copy{copy.number}')

    def _starts(self, path: str) -> list[str]:
        """Return the words that can stand before the label of a copy, each
        with a dot after them: the title of its rule, then `_shared_words`.
        A new title without words gives none, because Kodi can read a label
        directly after the code as a part of the episode."""
        title = self._titles[path]
        words = [] if title is None else [slug(title)]
        if '' in words and not self._keeps_titles:
            return []
        return [f'{start}.' for start in (*words, self._shared_words) if start]

    @cached_property
    def _shared_words(self) -> str:
        """The words that start each of the `_own_words`, or '' when fewer
        than 2 copies have such words."""
        names = [
            words.split('.')
            for words in map(self._own_words, self._words)
                if words
        ]  # fmt: skip
        if len(names) < 2:
            return ''
        same = takewhile(
            lambda words: len(set(words)) == 1, zip(*names, strict=False)
        )
        return '.'.join(words[0] for words in same)

    def _own_words(self, path: str) -> str:
        """Return the words of a copy that `_shared_words` compares: the
        words of its name beside a title of its rule or as a held title, or
        else the title that `plan` reads. A copy label does not count, and
        neither does the title of the rule alone, because a first round can
        add both. The words end before a 3D part at the end, so no split cuts
        it. With held titles, a copy with a 3D label gives no words beside a
        title of its rule, because its new name can take that title."""
        title = self._titles[path]
        words = self._words[path]
        if title is None and not (self._keeps_titles and words):
            words = self._read_titles[path]
        own = CopyLabel(words).before
        if label_3d(own):
            if self._keeps_titles and title is not None:
                return ''
            own = PART_3D.sub('', f'.{own}')[1:]
        return '' if own == slug(title or '') else own


def _is_release(words: str) -> bool:
    """Return whether the words of a name hold a release word: a group, a
    source, or a stream claim other than a resolution."""
    name = ReleaseName(f's01e01.{words}')
    claims = name.claims.keys() - {'resolution'}
    return bool(name.group or name.source or claims)


def _is_label(label: str) -> bool:
    """Return whether a rule can hold `label` as the label of a copy that is
    no 3D copy, and `check` passes it. The plain copy has the label ''."""
    if not label:
        return True
    return (
        LABEL.fullmatch(label) is not None
        and '3d' not in label.split('.')
        and not holds_sample(label)
        and not _names_no_copy(label)
    )


def _names_no_copy(label: str) -> bool:
    """Return whether `label` holds the words of a part, of an extra or of an
    episode, such as `cd2`, `trailer` or `e02`."""
    # The season `s0` makes a code of a bare word such as `e02`.
    episodes = [EpisodeName(f'.s0{word}.').code for word in label.split('.')]
    return (
        any(episodes)
        or ReleaseName(label).episode is not None
        or PART_LABEL.search(label) is not None
        or _WRITTEN_NUMBER.search(label) is not None
        or any(f'.{words}.' in f'.{label}.' for words in _EXTRA_WORDS)
    )

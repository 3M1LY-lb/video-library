"""The title of a video of 2 or more episodes, from their titles."""

import re
from itertools import pairwise
from typing import NamedTuple

_ROMAN = ('i', 'ii', 'iii', 'iv', 'v', 'vi', 'vii', 'viii', 'ix', 'x')
_WORDS = (
    'one', 'two', 'three', 'four', 'five',
    'six', 'seven', 'eight', 'nine', 'ten',
)  # fmt: skip
_VALUES = {
    text: value
    for texts in (_ROMAN, _WORDS)
    for value, text in enumerate(texts, start=1)
}
_NUMBER = rf'([0-9]{{1,2}}|{"|".join(_VALUES)})'
_PART = r'(?:part|pt\.)\s+'
# The part marker at the end of a title: `(1)`, `(Part 1)`, or `Part 1`.
# A number without a bracket or a part word can belong to the name. ASCII
# keeps a letter such as U+0131, which has no value, from matching `i`.
PART_MARKER = re.compile(
    rf'(?:\((?:{_PART})?{_NUMBER}\)|\s{_PART}{_NUMBER})\Z',
    re.ASCII | re.IGNORECASE,
)
# The signs between a title and its part marker, 2 dashes included.
_SEPARATORS = ' ,:-\u2013\u2014'


class WholeTitle:
    """The title that the episodes of 1 video share.

    Parameters
    ----------
    titles
        The title of each episode of the video, in the order of the
        episodes: '' for an episode without a title, and None for an
        unknown episode.
    """

    def __init__(self, titles: list[str | None]) -> None:
        self._titles = titles

    @property
    def text(self) -> str | None:
        """The title of each episode when all are equal, or the text before
        the part markers when the titles are consecutive parts of 1 title,
        or None. The text is '' when each episode is known and none has a
        title."""
        if None in self._titles:
            return None
        if len(set(self._titles)) == 1:
            return self._titles[0]
        if self._consecutive:
            return self._parts[0].title or None
        return None

    @property
    def _parts(self) -> list['_Part']:
        """The part that each title names."""
        return [_part(title) for title in self._titles]

    @property
    def _consecutive(self) -> bool:
        """Whether each part follows the part before it: the same title,
        letter case ignored, and the next number."""
        return all(
            after.title.casefold() == before.title.casefold()
            and after.number == before.number + 1
            for before, after in pairwise(self._parts)
        )


class _Part(NamedTuple):
    """A title without its part marker, and the number of the marker."""

    title: str
    number: int


def _part(title: str) -> _Part:
    """Return the part that `title` names, or a part without a title when
    `title` ends in no part marker."""
    marker = PART_MARKER.search(title)
    if marker is None:
        return _Part('', 0)
    number = marker[marker.lastindex].lower()
    return _Part(
        title[: marker.start()].rstrip(_SEPARATORS),
        int(_VALUES.get(number, number)),
    )

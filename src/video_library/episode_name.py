"""The file name of an episode file in the library form,
`<show>.s01e02[e03].<words>.<ext>`."""

import re
from collections.abc import Iterable
from functools import cached_property

# The form of an episode code: the season in group 1, then the episode
# words in group 2. Only the digits 0 to 9 are episode digits.
CODE = r's([0-9]+)((?:e[0-9]+)+)'
# The code in an old name or an old key. Without `re.ASCII`, the letter s also
# matches the long s.
_ANY_CASE_CODE = re.compile(CODE, re.ASCII | re.IGNORECASE)
# The first code of an old file name as a word of its own, with the last episode
# of a range such as `S01E02-E04` or `S01E02-04` in group 4.
_OLD_NAME_CODE = re.compile(
    rf'(?<![a-z0-9])({CODE})(?:-e?([0-9]{{2,4}})(?:v[0-9])?)?(?![a-z0-9])',
    re.ASCII | re.IGNORECASE,
)
# A code that stands as a word of the name: a dot leads it, and a dot or a
# hyphen follows it. The name of a thumb holds a hyphen after the code.
_CODE_WORD = re.compile(rf'(?<=\.){CODE}(?=[.-])')
# The code of a video name: a dot leads it and a dot follows it.
_VIDEO_CODE = re.compile(rf'(?<=\.){CODE}(?=\.)')


class EpisodeName:
    """One file name of an episode file in the library, read for its
    episode code."""

    def __init__(self, name: str) -> None:
        self._name = name

    @property
    def show(self) -> str:
        """The words before the first code, or an empty text."""
        if self._code_word is None:
            return ''
        return self._name[: self._code_word.start() - 1]

    @cached_property
    def _code_word(self) -> re.Match[str] | None:
        """The first code of the name, or None."""
        return _CODE_WORD.search(self._name)

    @property
    def numbers(self) -> list[str]:
        """The episode number texts of the first code, as the name writes
        them."""
        if self._code_word is None:
            return []
        return self._code_word[2].split('e')[1:]

    def padded(self, width: int) -> str:
        """Return the name with each episode number of its first code at
        `width` digits.

        Parameters
        ----------
        width
            The count of digits of each episode number. A number keeps
            each digit that its value needs.

        Returns
        -------
        str
            The name with the new episode words, or the name when it holds
            no code.
        """
        if self._code_word is None:
            return self._name
        words = episode_words(self.numbers, width)
        return f'{self._head}{words}{self._tail}'

    @property
    def _head(self) -> str:
        """The name before the episode words of its first code."""
        return self._name[: self._code_word.start(2)]

    @property
    def _tail(self) -> str:
        """The name after the episode words of its first code."""
        return self._name[self._code_word.end(2) :]

    @property
    def codes(self) -> list[tuple[int, int]]:
        """The season and the number of each episode of the video code, or
        none."""
        if self._video_code is None:
            return []
        return [(self._season, int(number)) for number in self._video_numbers]

    @cached_property
    def _video_code(self) -> re.Match[str] | None:
        """The video code: the first code of the name that a dot follows,
        or None."""
        return _VIDEO_CODE.search(self._name)

    @property
    def _season(self) -> int:
        """The season number of the video code."""
        return int(self._video_code[1])

    @property
    def _video_numbers(self) -> list[str]:
        """The episode number texts of the video code."""
        return self._video_code[2].split('e')[1:]

    @property
    def code(self) -> str | None:
        """The video code, such as `s01e02e03`, or None."""
        if self._video_code is None:
            return None
        return self._video_code[0]

    @property
    def words(self) -> str | None:
        """The words of the name after the video code, without the
        extension, or None."""
        if self._video_code is None:
            return None
        return (
            self._name[self._video_code.end() + 1 :].rpartition('.')[0] or None
        )


def episode_words(numbers: Iterable[str], width: int) -> str:
    """Return the episode words of `numbers`, joined.

    Parameters
    ----------
    numbers
        The digit texts of the episode numbers.
    width
        The count of digits of each number.

    Returns
    -------
    str
        One word per number: `e` and the digit text without its leading
        zeros, padded with zeros to `width` digits.
    """
    return ''.join('e' + number.lstrip('0').zfill(width) for number in numbers)


def name_codes(name: str) -> list[tuple[int, int]]:
    """Return the episodes of the first word of an old file name that is an
    episode code, in each letter case (`key_codes`), and of the range that
    the word starts, such as `S01E02-E04`.

    Parameters
    ----------
    name
        The file name. Each character other than a letter `a-z` or a digit
        ends a word.

    Returns
    -------
    list[tuple[int, int]]
        The season and the number of each episode, or none.
    """
    found = _OLD_NAME_CODE.search(name)
    if found is None:
        return []
    codes = key_codes(found[1])
    season, last = codes[-1]
    later = range(last + 1, int(found[4] or 0) + 1)
    return [*codes, *((season, number) for number in later)]


def key_codes(key: str) -> list[tuple[int, int]]:
    """Return the episodes of an episode code, in each letter case.

    Parameters
    ----------
    key
        A key of an old `INFO.yaml`, such as `s01e02` or `S01E02`.

    Returns
    -------
    list[tuple[int, int]]
        The season and the number of each episode, or none when `key` is no
        episode code.
    """
    code = _ANY_CASE_CODE.fullmatch(key)
    if code is None:
        return []
    season, words = code.groups()
    numbers = words.lower().split('e')[1:]
    return [(int(season), int(number)) for number in numbers]

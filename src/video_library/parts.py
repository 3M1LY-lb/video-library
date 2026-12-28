"""The names of the parts of a film or an episode in the library."""

import re
from collections.abc import Callable, Collection
from functools import cached_property

from .controls import quoted_if_needed
from .copy_label import CopyLabel
from .kodi import stacks
from .names import slug, symbol_note
from .whole_title import PART_MARKER

# The file name of a part: the name of the film or the episode and the number
# of the part.
_PART_NAME = re.compile(r'(.+)\.cd([1-9])\.[^.]+')

# A part word in an old name, with the signs before it. No letter and no digit
# follows the number. The lookbehind starts a match only at the first sign of a
# run, so the search stays linear in the words.
_PART_MARK = re.compile(
    r'(?:^|(?<![\W_])[\W_]+)(cd|pt|part)[\W_]?([1-9])(?![^\W_])',
    re.IGNORECASE,
)
# The signs between the words of an old name.
_SEPARATORS = re.compile(r'[\s._()\[\]-]+')
# The word `sample` in an old name.
_SAMPLE = re.compile(r'(?<![^\W_])sample(?![^\W_])', re.IGNORECASE)
# The end of each fault of the parts of an episode. A title, a label or a rule
# can give the part word to a file that is no part.
_NO_PART = (
    '; a file that is no part needs a rule with show, without the key part, '
    'and with a title and a label that do not end in cd1 to cd9'
)


class PartName:
    """The name of a part.

    Parameters
    ----------
    number
        The number of the part, from 1 to 9, or None for a file that is no
        part.
    """

    def __init__(self, number: int | None) -> None:
        self.number = number

    @classmethod
    def of(cls, file_name: str) -> 'PartName':
        """Return the part that a file name of the library holds.

        Parameters
        ----------
        file_name
            The file name of a video, such as `film.one.2001.cd1.mkv`.

        Returns
        -------
        PartName
            The part, with the number None for the name of no part.
        """
        part = _PART_NAME.fullmatch(file_name)
        return cls(int(part[2]) if part else None)

    @property
    def word(self) -> str:
        """The last word of the stem of the part, `cd<number>`, or an empty
        text for a file that is no part."""
        return f'cd{self.number}' if self.number else ''


class PartMark:
    """The last part word in the words of an old name: `cd`, `pt` or `part`
    and a number from 1 to 9, in any letter case, such as `CD1` or `Part 2`.
    """

    def __init__(self, words: str) -> None:
        self._words = words

    @property
    def number(self) -> int:
        """The number of the part, or 0 without a part word."""
        return int(self._found[2]) if self._found else 0

    @property
    def before(self) -> str:
        """The words before the part word, or each word without one."""
        return (
            self._words[: self._found.start()] if self._found else self._words
        )

    @property
    def lead(self) -> str:
        """The text before the part word with each sign, or the whole text
        without one."""
        return (
            self._words[: self._found.start(1)] if self._found else self._words
        )

    @property
    def after(self) -> str:
        """The words after the part word, or '' without one."""
        return self._words[self._found.end() :] if self._found else ''

    @cached_property
    def _found(self) -> re.Match[str] | None:
        """The last part word, or None."""
        return next(reversed([*_PART_MARK.finditer(self._words)]), None)


class HeldParts:
    """The files of 1 episode, read as its parts. `words` holds the words
    after the code of the old name of each file by its path, `starts` holds
    the words before each code, and `title` is the database title of the
    episode, or None."""

    def __init__(
        self,
        words: dict[str, str],
        starts: Collection[str],
        title: str | None,
    ) -> None:
        self._words = words
        self._starts = starts
        self._title = title

    @property
    def numbers(self) -> dict[str, int]:
        """The number of each file by its path, or none without a full set:
        2 or more files with the numbers 1 to n, whose names differ only in
        the part word at their end."""
        return self._numbers if self._is_full else {}

    @property
    def _numbers(self) -> dict[str, int]:
        """The number of the part word of each file, by its path."""
        return {path: mark.number for path, mark in self._marks.items()}

    @property
    def _is_full(self) -> bool:
        """Whether the files are a full set (`numbers`)."""
        return (
            self._counts_up
            and self._ends_names
            and self._keeps_words
            and not self._holds_sample
            and self._fits_starts
            and self._fits_title
        )

    @cached_property
    def _marks(self) -> dict[str, PartMark]:
        """The part word of each old name, by its path."""
        return {path: PartMark(words) for path, words in self._words.items()}

    @property
    def _counts_up(self) -> bool:
        """Whether the numbers are 1 to n, with n of 2 or more."""
        return (
            len(self._marks) > 1
            and sorted(self._numbers.values()) == self._full_numbers
        )

    @property
    def _ends_names(self) -> bool:
        """Whether only a copy label follows each part word."""
        return not any(
            slug(CopyLabel(mark.after).before) for mark in self._marks.values()
        )

    @property
    def _keeps_words(self) -> bool:
        """Whether the words after the code hold no sign that `symbol_note`
        names as lost in a new name."""
        return not any(
            symbol_note(words, 'title') for words in self._words.values()
        )

    @property
    def _holds_sample(self) -> bool:
        """Whether a file name holds the word `sample`."""
        return any(
            _SAMPLE.search(path.rpartition('/')[2]) for path in self._words
        )

    @property
    def _fits_starts(self) -> bool:
        """Whether the names have the same words before the code."""
        return len(self._start_forms) == 1

    @property
    def _fits_title(self) -> bool:
        """Whether the names have the same words before the part word, also
        with their signs (`_leads`), and no word `3d`. Beside a database title
        with a part number of its own, these words are that title, because 2
        episodes under 1 wrong code look like 2 parts."""
        if len(self._befores) > 1 or len(self._leads) > 1:
            return False
        if '3d' in '.'.join(self._befores).split('.'):
            return False
        return not self._numbers_title or self._befores == {
            slug(self._known_title)
        }

    @property
    def _full_numbers(self) -> list[int]:
        """The numbers of a full set of the files."""
        return [*range(1, len(self._marks) + 1)]

    @property
    def _start_forms(self) -> set[tuple[str, ...]]:
        """The words before the code of each name, letter case ignored. A
        word here keeps each letter, because no new name holds it."""
        return {_folded_words(start) for start in self._starts}

    @property
    def _befores(self) -> set[str]:
        """The words before the part word of each name, as a new name writes
        them."""
        return {slug(mark.before) for mark in self._marks.values()}

    @property
    def _leads(self) -> set[tuple[str, ...]]:
        """The words before the part word of each name, each with its signs
        apart from `_SEPARATORS`."""
        return {_folded_words(mark.lead) for mark in self._marks.values()}

    @property
    def _numbers_title(self) -> bool:
        """Whether the database title holds a part word (`PartMark`) or ends
        in a part marker (`PART_MARKER`), such as `(1)` or `Part One`. The
        space before the title lets a title that is only a marker match."""
        return (
            PartMark(self._known_title).number > 0
            or PART_MARKER.search(f' {self._known_title}') is not None
        )

    @property
    def _known_title(self) -> str:
        """The database title, or an empty text."""
        return self._title or ''


def _folded_words(text: str) -> tuple[str, ...]:
    """Return the words of `text` between `_SEPARATORS`, each with its other
    signs, letter case ignored."""
    return tuple(filter(None, _SEPARATORS.split(text.casefold())))


class PartSet:
    """The video names of 1 film folder or of 1 episode, read as parts.
    `plan` and `check` both apply the test `problem`.

    Parameters
    ----------
    folder
        The folder of the videos.
    names
        The file names of the videos of the film or the episode.
    form
        Returns a name in the form of the line. `check` marks the names of
        the library this way.
    noun
        What the files are the parts of: `a film` or `an episode`.
    """

    def __init__(
        self,
        folder: str,
        names: Collection[str],
        form: Callable[[str], str] = quoted_if_needed,
        noun: str = 'a film',
    ) -> None:
        self._folder = folder
        self._names = names
        self._form = form
        self._noun = noun

    @property
    def problem(self) -> str:
        """The fault of the names and the way out. It is '' when no name is
        the name of a part (`_PART_NAME`). It is also '' for the parts 1 to n
        with 1 name before the number and n of 2 or more, 1 file each. The
        parts of a film also have 1 extension."""
        if self._joined or not self._fault:
            return self._fault
        return f'{self._fault}{_NO_PART}'

    @property
    def _joined(self) -> bool:
        """Whether Kodi joins the files: the parts of a film, and not the
        parts of an episode."""
        return self._noun == 'a film'

    @cached_property
    def _fault(self) -> str:
        """The text of `problem`, without the end that each fault of an
        episode takes."""
        if not self._files:
            return ''
        if self._others:
            return (
                f'part of {self._noun} beside a file without a part in '
                f'{self._shown_folder}: {self._form(self._placed[0])} beside '
                f'{self._form(self._others[0])}; {self._other_words}'
            )
        if self._repeated:
            return (
                f'{len(self._repeated_files)} files of part '
                f'{self._repeated} of {self._noun} in {self._shown_folder}: '
                f'{self._shown(self._repeated_files)}; '
                f'{self._repeated_words}'
            )
        if len(self._placed) == 1:
            return (
                f'only 1 part of {self._noun} in {self._shown_folder}: '
                f'{self._shown(self._placed)}; add its other parts'
                f'{self._lone_words}'
            )
        if self._missing:
            return (
                f'parts of {self._noun} without part '
                f'{", ".join(self._missing)} in {self._shown_folder}: '
                f'{self._shown(self._placed)}; '
                f'{self._gap_words}'
            )
        if self._joined and stacks(self._placed) != [self._placed]:
            return (
                'parts of a film with more than 1 extension in '
                f'{self._shown_folder}: {self._shown(self._placed)}; Kodi '
                'joins only parts with 1 extension, so convert the parts to 1 '
                'extension outside the tool, or take the key part out of '
                'their rules and give each file a label'
            )
        return ''

    @cached_property
    def _files(self) -> dict[int, list[str]]:
        """The names of the parts by number, in rising order. Only the parts
        with the name of the first part before the number count."""
        files: dict[int, list[str]] = {}
        for part in self._found:
            if part[1] == self._found[0][1]:
                files.setdefault(int(part[2]), []).append(part[0])
        return files

    @property
    def _others(self) -> list[str]:
        """The names that `_files` does not hold."""
        return sorted({*self._names} - {*self._placed})

    @property
    def _shown_folder(self) -> str:
        """The folder in the form of the line."""
        return quoted_if_needed(self._folder)

    @property
    def _placed(self) -> list[str]:
        """The names of `_files`, in the order of the parts."""
        return [name for names in self._files.values() for name in names]

    @property
    def _other_words(self) -> str:
        """The way out of a file without a part."""
        if self._joined:
            return (
                'give the other file the key part, or a rule with action = '
                "'remove'"
            )
        return (
            'give the other file or each of the parts a rule with action = '
            "'remove', or, only when the other file is a part, give it the "
            'key part and the same title'
        )

    @property
    def _repeated(self) -> int:
        """The first number that 2 or more files take, or 0."""
        return next(
            (number for number, names in self._files.items() if names[1:]), 0
        )

    @property
    def _repeated_files(self) -> list[str]:
        """The names of the part `_repeated`."""
        return self._files[self._repeated]

    def _shown(self, names: list[str]) -> str:
        """Return the names in the form of the line."""
        return ', '.join(map(self._form, names))

    @property
    def _repeated_words(self) -> str:
        """The way out of 2 files of 1 part."""
        if self._joined:
            return (
                'give each file a number of its own by the key part of its '
                "rule, or a rule with action = 'remove'; Kodi joins only "
                'parts with 1 extension'
            )
        return (
            "give each file but 1 a rule with action = 'remove', or, only "
            'when the file is another part, the number of that part by the '
            'key part of its rule'
        )

    @property
    def _lone_words(self) -> str:
        """The last words of the way out of a lone part."""
        if self._joined:
            return (
                ', take the key part out of its rule, or give the film '
                'another name'
            )
        return ''

    @property
    def _missing(self) -> list[str]:
        """The numbers below the last part that no file takes."""
        return [
            str(number)
            for number in range(1, max(self._files))
                if number not in self._files
        ]  # fmt: skip

    @property
    def _gap_words(self) -> str:
        """The way out of a gap in the numbers."""
        if self._joined:
            return (
                'number the parts from 1 without a gap by the key part of '
                'their rules'
            )
        return (
            'add the missing part, or, only when a file is that part, give '
            'it the number of that part by the key part of its rule'
        )

    @cached_property
    def _found(self) -> list[re.Match[str]]:
        """The match of each name of a part, in the order of the names."""
        return [
            part
            for name in sorted(self._names)
                if (part := _PART_NAME.fullmatch(name))
        ]  # fmt: skip

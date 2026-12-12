"""The cache of TMDb facts: one checked JSON file per show or film."""

import re
from collections.abc import Iterator
from datetime import (
    date,
    datetime,
)
from functools import cached_property
from pathlib import Path
from typing import Any

_ANSWER = 'TMDb answer'
_STORED = 'TMDb entry'
_MOST_BYTES = 4 * 1024 * 1024
_MOST_CHARS = 300
_MOST_DEPTH = 6
# A text without its closing quote runs to the end, so that the depth scan
# takes linear time.
_TEXTS = re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"?', re.DOTALL)
_BRACKETS = re.compile(r'[\[\]{}]')
_FOLDER_MODE = 0o700
_FILE_MODE = 0o600
_FIRST_TIME = '2000-01-01T00:00:00Z'
# The characters that a text of an entry never holds, by a fixed list that
# no Unicode version changes: the C0 and C1 controls, the surrogates, the
# line and paragraph separators, the controls of text direction, and the
# private-use ranges.
_REFUSED = re.compile(
    r'[\x00-\x1f\x7f-\x9f\ud800-\udfff\u2028\u2029\u202a-\u202e'
    r'\u2066-\u2069\ue000-\uf8ff\U000f0000-\U000ffffd\U00100000-\U0010fffd]'
)
_DAY = '%Y-%m-%d'
_TIME = '%Y-%m-%dT%H:%M:%SZ'
# The rule of a member: whether the entry form requires the member, and the
# rule of its value. A value rule is a range of whole numbers, a tuple of
# the allowed values, `date` or `datetime` for a text in that form, `dict`
# for an object, a dict of member rules for an object of these members, a
# list of the rule of each item and the most items, or the start of a
# text: '' allows each text.
_EPISODE = {
    'number': (True, range(1, 10000)),
    'title': (False, ''),
    'air_date': (False, date),
    'runtime': (False, range(1, 1000)),
}
_SEASON = {
    'number': (True, range(1000)),
    'name': (False, ''),
    'episodes': (True, [_EPISODE, 5000]),
}
_FACTS = {
    'tv': {
        'title': (True, ''),
        'original_title': (False, ''),
        'year': (False, range(1870, 2200)),
        'seasons': (True, [_SEASON, 500]),
    },
    'movie': {
        'title': (True, ''),
        'original_title': (False, ''),
        'year': (False, range(1870, 2200)),
        'runtime': (False, range(1, 1000)),
    },
}
_ENTRY = {
    'format': (True, ('video-library-tmdb',)),
    'version': (True, (1,)),
    'kind': (True, ('tv', 'movie')),
    'id': (True, range(1, 1000000000)),
    'language': (True, ('en-US',)),
    'fetched': (True, datetime),
    'feeder': (True, ('website',)),
    'pages': (True, ['https://www.themoviedb.org/', 10]),
    'facts': (True, dict),
}


class Cache:
    """The cache folder of TMDb facts: the entry of each show at
    `<folder>/tv/<id>.json`, and of each film at `<folder>/movie/<id>.json`.

    The cache never follows a symbolic link inside its folder.
    """

    def __init__(self, folder: Path, now: datetime) -> None:
        self._folder = folder
        self._now = now

    def take(self, answer: Path, replace: bool) -> list[str]:
        """Store the answer file at `answer` as the entry of its title, in
        place of a stored entry that does not load, and make each folder
        that the entry needs with mode 700.

        Parameters
        ----------
        answer
            An answer file of the research agent, in the entry form.
        replace
            Whether the answer may replace the entry of another title.

        Returns
        -------
        list[str]
            The line `taken: <kind> <id>`, with the counts of a show, and a
            `replaced:` line for a stored entry that does not load.

        Raises
        ------
        OSError
            A file or a folder cannot be read or written.
        ValueError
            The answer file breaks the entry form or a rule of its read, it
            names another title than the stored entry and `replace` is
            false, its entry holds more than 4 MiB, the cache holds a
            symbolic link at the place of a folder, or the cache folder has
            no parent folder.
        """
        raise NotImplementedError

    def _kind_folder(self, kind: str) -> Path:
        """Return the folder of the entries of `kind`.

        Raises
        ------
        ValueError
            The folder is a symbolic link.
        """
        raise NotImplementedError

    def _stored(self, kind: str, ident: int) -> 'Entry':
        """Return the stored entry of the title of `kind` and `ident`. The
        entry reads its file on the first read of a value.

        Raises
        ------
        FileNotFoundError
            The cache holds no entry of the title.
        OSError
            The entry cannot be read.
        ValueError
            The entry breaks the entry form, names another title or holds
            a read after the clock, or its folder is a symbolic link.
        """
        raise NotImplementedError


class Entry:
    """The TMDb facts of one show or film in the entry form: an answer file
    of the research agent, or a file of the cache.

    The file is untrusted text, so each value comes from a document that
    passed each check of the entry form.
    """

    def __init__(self, path: Path, noun: str) -> None:
        self._path = path
        self._noun = noun

    @property
    def kind(self) -> str:
        """The kind of the title: `tv` for a show, `movie` for a film.

        Raises
        ------
        OSError
            The file cannot be read.
        ValueError
            The file breaks the entry form.
        """
        raise NotImplementedError

    @cached_property
    def _document(self) -> dict[str, Any]:
        """The parsed document when it meets the entry form. Raises as
        `kind` does."""
        raise NotImplementedError

    @property
    def _problem(self) -> str | None:
        """The stop text of the first part of the document that breaks the
        entry form, or None: the members first, then the facts of its kind.
        Raises as `_parsed` does."""
        raise NotImplementedError

    @cached_property
    def _parsed(self) -> Any:
        """The JSON text of the file.

        Raises
        ------
        OSError
            The file cannot be read.
        ValueError
            The text breaks a rule of `_text`, or holds no JSON text, more
            than 6 levels of objects and lists, or a repeated member.
        """
        raise NotImplementedError

    @cached_property
    def _text(self) -> str:
        """The text of the file, read without a link.

        Raises
        ------
        FileNotFoundError
            The file does not exist.
        ValueError
            The path is a symbolic link, or the file cannot be read, is not
            regular, or holds more than 4 MiB or no text in UTF-8.
        """
        raise NotImplementedError

    @property
    def _head(self) -> str:
        """The start of a stop line on the file."""
        raise NotImplementedError

    @property
    def _facts_problem(self) -> str | None:
        """The stop text of the first part of the facts that breaks the
        rules of the facts of its kind, or None."""
        raise NotImplementedError

    @property
    def _facts_rules(self) -> dict[str, Any]:
        """The member rules of the facts of the kind of the document."""
        raise NotImplementedError

    @property
    def id(self) -> int:
        """The TMDb id of the title. Raises as `kind` does."""
        raise NotImplementedError

    @property
    def title(self) -> str:
        """The title of the show or the film. Raises as `kind` does."""
        raise NotImplementedError

    @property
    def fetched(self) -> datetime:
        """The time of the read of the TMDb pages. Raises as `kind` does."""
        raise NotImplementedError

    @property
    def data(self) -> bytes:
        """The bytes of the entry as the cache stores it: compact JSON text
        in UTF-8, the members in document order, and one line feed at the
        end. Raises as `kind` does."""
        raise NotImplementedError

    @property
    def summary(self) -> str:
        """The kind and the id of the title, and for a show the counts of
        its seasons and episodes. Raises as `kind` does."""
        raise NotImplementedError

    @property
    def _season_count(self) -> int:
        """The count of the seasons of a show, season 0 included."""
        raise NotImplementedError

    @property
    def _facts(self) -> dict[str, Any]:
        """The facts of the title. Raises as `kind` does."""
        raise NotImplementedError

    @property
    def _episode_count(self) -> int:
        """The count of the episodes of a show, in all its seasons."""
        raise NotImplementedError


class _BadEntry(ValueError):
    """A stop on an entry or an answer file, and its reason: the stop text
    without the file."""

    def __init__(self, head: str, reason: str) -> None:
        raise NotImplementedError


def _renamed(title: str, stored: str) -> bool:
    """Return whether the title `title` of an answer names another title
    than the title `stored` of the stored entry: by their slugs, or by the
    titles without regard to case when a slug is empty."""
    raise NotImplementedError


def _depth(text: str) -> int:
    """Return the most levels of objects and lists in the JSON text `text`,
    by its brackets outside its texts. A loop counts them, so that a text
    of any depth gives a number."""
    raise NotImplementedError


def _members(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Return the JSON object of the members `pairs`. The checks of the
    entry form refuse a text that does not encode, by its member path.

    Raises
    ------
    BadMember
        A key comes 2 times.
    """
    raise NotImplementedError


def _object_problems(
    value: Any, rules: dict[str, Any], where: str
) -> Iterator[str]:
    """Yield the stop text of each part of the object `value` at the member
    path `where` that breaks the member rules `rules`. The member path of
    the document is empty."""
    raise NotImplementedError


def _shown_value(value: Any) -> str:
    """Return `value` for a stop line: an object or a list by its size, so
    that the line shows no member of it, and another value in its JSON
    form, escaped and cut."""
    raise NotImplementedError


def _joined(where: str, name: str) -> str:
    """Return the member path of the member `name` of the object at the
    member path `where`."""
    raise NotImplementedError


def _problems_of(value: Any, rule: Any, where: str) -> Iterator[str]:
    """Yield the stop text of each part of `value` at the member path
    `where` that breaks the rule `rule`."""
    raise NotImplementedError


def _list_problems(value: Any, rule: Any, where: str) -> Iterator[str]:
    """Yield the stop text of each part of the list `value` at the member
    path `where` that breaks the list rule `rule`: the rule of each item
    and the most items. No 2 items of the list hold one number."""
    raise NotImplementedError


def _form(rule: Any) -> str:
    """Return the form that the rule `rule` asks for, as a stop line names
    it."""
    raise NotImplementedError


def _fits(value: Any, rule: Any) -> bool:
    """Return whether `value` meets the value rule `rule`."""
    raise NotImplementedError


def _is_form(text: str, form: str) -> bool:
    """Return whether `text` is a day or a time in the `strptime` form
    `form`, written as that form writes it."""
    raise NotImplementedError

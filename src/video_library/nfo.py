"""The `.nfo` files that Kodi reads."""

from contextlib import suppress
from functools import cached_property, partial
from typing import NamedTuple, NoReturn
from xml.parsers.expat import ExpatError, ParserCreate

from .catalog import CollectionTable, Rule
from .controls import quoted_if_needed

# The most bytes that the plan reads of the text copy of a `.nfo` file.
NFO_LIMIT = 1_048_576
# The most characters of a value of a `.nfo` file that a note shows.
_NOTE_LIMIT = 80
# The paths from the root down of the movie set, in both forms that Kodi
# reads, and of the sort title.
_SET = ('movie', 'set')
_SET_NAME = ('movie', 'set', 'name')
_SORT_TITLE = ('movie', 'sorttitle')
# The paths of the elements that an outline keeps. The outline keeps the
# first element at each path only.
_PATHS = (('movie',), _SET, _SET_NAME, _SORT_TITLE)
# The name that a kept path takes for an element name: Kodi reads the
# values of a film below the root `episodedetails` as below the root
# `movie`. The map applies at each depth, but only the root counts: no
# kept path holds the name `episodedetails` below the root.
_PATH_NAMES = {'episodedetails': 'movie'}


class FilmNfo:
    """The Kodi `.nfo` file of a film, against the collection table of its
    rule."""

    def __init__(
        self,
        old_path: str,
        path: str,
        values: 'NfoValues',
        rule: Rule,
        table: CollectionTable,
    ) -> None:
        self._old_path = old_path
        self._path = path
        self._values = values
        self._rule = rule
        self._table = table

    @property
    def notes(self) -> list[str]:
        """One line for an XML fault of the file, then one line for each
        value of the file that differs from the table: the set, then the
        sort title. Each of these lines holds the new path of the file.
        Then one line with the old path of the file for the values that no
        table checks. Then one line with the new path of the file of a
        film when its root element is `episodedetails`."""
        notes: list[str] = []
        if self._values.fault:
            notes.append(
                f'XML fault in {self._path}: the plan reads the values '
                'before the fault'
            )
        if self._set_differs:
            notes.append(
                f'set {self._shown_set} in {self._path}: the catalog gives '
                f'{self._table_set!r}'
            )
        if self._sort_title_differs:
            notes.append(
                f'sort title {self._shown_sort_title} in {self._path}: the '
                f'sort key is {self._sort_key!r}'
            )
        if self._unchecked_values:
            notes.append(
                f'{self._unchecked_values} in {self._old_path}: the rule '
                'holds no collection'
            )
        if self._episode_root:
            notes.append(
                f"film .nfo with the root 'episodedetails': {self._path}"
            )
        return notes

    @cached_property
    def _set_differs(self) -> bool:
        """Whether the table holds a set and the file holds another set,
        which no fault cuts."""
        if self._values.set is None:
            return False
        return bool(self._table_set) and self._values.set != self._table_set

    @cached_property
    def _shown_set(self) -> str:
        """The set of the file as a note shows it."""
        return _show(self._values.set)

    @cached_property
    def _table_set(self) -> str:
        """The set of the table, without the white space at its ends."""
        return self._table.set.strip()

    @cached_property
    def _sort_title_differs(self) -> bool:
        """Whether the table holds a sort prefix and the sort title of the
        file, which no fault cuts, does not fit the sort key. The sort
        title of a copy with a label fits when it starts with the sort key,
        and another sort title fits when it equals the sort key."""
        if not self._table.sort_prefix or self._values.sort_title is None:
            return False
        if self._rule.label:
            return not self._values.sort_title.startswith(self._sort_key)
        return self._values.sort_title != self._sort_key

    @cached_property
    def _shown_sort_title(self) -> str:
        """The sort title of the file as a note shows it."""
        return _show(self._values.sort_title)

    @cached_property
    def _sort_key(self) -> str:
        """The sort prefix of the table and the order tag of the rule
        without its dot, without the white space at the ends."""
        return (
            self._table.sort_prefix + self._rule.order.replace('.', '')
        ).strip()

    @cached_property
    def _unchecked_values(self) -> str:
        """The set and the sort title that the file holds, as a note shows
        them, when the rule holds `movie` and no collection, so that no
        table checks them, or ''."""
        if self._rule.collection or not self._rule.movie:
            return ''
        return ' and '.join(
            f'{name} {_show(value)}'
            for name, value in (
                ('set', self._values.set),
                ('sort title', self._values.sort_title),
            )
                if value
        )  # fmt: skip

    @cached_property
    def _episode_root(self) -> bool:
        """Whether the rule holds `movie` and the root element of the file
        is `episodedetails`."""
        return bool(self._rule.movie) and self._values.root == 'episodedetails'


def _show(value: str) -> str:
    """Return `value` in quotes as a note shows it: its first `_NOTE_LIMIT`
    characters, and `...` after the quotes when it holds more."""
    if len(value) <= _NOTE_LIMIT:
        return repr(value)
    return f'{value[:_NOTE_LIMIT]!r}...'


class NfoText:
    """The text copy of one `.nfo` file, as Kodi reads it."""

    def __init__(self, text: str, path: str) -> None:
        self._raw_text = text
        self._path = path

    @property
    def values(self) -> 'NfoValues':
        """The values of the text that the plan keeps after the read.

        Raises
        ------
        ValueError
            The text holds a DOCTYPE, which can declare an entity.
        """
        return NfoValues(
            root=self._outline.root,
            set=self._set,
            sort_title=self._outline.text(_SORT_TITLE),
            fault=self._outline.fault,
            empty=self._empty,
        )

    @cached_property
    def _outline(self) -> '_Outline':
        """The outline of the text from one read by expat. Expat stops the
        read at the first fault of the XML form.

        Raises
        ------
        ValueError
            The text holds a DOCTYPE, which can declare an entity.
        """
        outline = _Outline()
        parser = ParserCreate()
        parser.buffer_text = True
        parser.StartDoctypeDeclHandler = partial(_refuse_doctype, self._path)
        parser.StartElementHandler = outline.start
        parser.EndElementHandler = outline.end
        parser.CharacterDataHandler = outline.data
        with suppress(ExpatError):
            parser.Parse(self._raw_text, True)
        return outline

    @cached_property
    def _set(self) -> str | None:
        """The movie set: the text of the `name` element of the first `set`
        element below the root, also when that text is empty, or of the `set`
        element without a `name` element. The value is None when a fault cuts
        the `set` element."""
        if self._outline.text(_SET) is None:
            return None
        if self._outline.holds(_SET_NAME):
            return self._outline.text(_SET_NAME)
        return self._outline.text(_SET)

    @property
    def _empty(self) -> bool:
        """Whether the file is empty: a size of 0, or only white space or
        NUL bytes."""
        return not self._raw_text.replace('\0', '').strip()


class NfoValues(NamedTuple):
    """The values of one `.nfo` file that the plan keeps after the read."""

    # The name of the root element, or '' when the read meets no element.
    # Text after the root element does not count.
    root: str
    # The movie set, without the white space at its ends, or None when an
    # XML fault cuts its element.
    set: str | None
    # The sort title, without the white space at its ends, or None when an
    # XML fault cuts its element.
    sort_title: str | None
    # Whether an XML fault stops the read inside the root element.
    fault: bool
    # Whether the file is empty: a size of 0, or only white space or NUL
    # bytes.
    empty: bool


class _Outline:
    """The handlers of one read of an XML text by expat, and the values
    that the read keeps."""

    def __init__(self) -> None:
        # The name of the root element, or '' before the first element.
        self.root = ''
        # The count of the open elements.
        self._depth = 0
        # The path of the innermost open element that the outline keeps.
        self._path: tuple[str, ...] = ()
        # The text of each kept element before its first child element.
        self._texts: dict[tuple[str, ...], list[str]] = {}
        # The paths of the kept elements that close.
        self._closed: set[tuple[str, ...]] = set()
        # The text of the open element when the outline keeps it, or None.
        self._text: list[str] | None = None

    def start(self, name: str, _: object) -> None:
        """Keep the start of the element `name`."""
        self.root = self.root or name
        self._depth += 1
        path = (*self._path, _PATH_NAMES.get(name, name))
        self._text = None
        if (
            len(path) == self._depth
            and path in _PATHS
            and path not in self._texts
        ):
            self._path = path
            self._text = self._texts[path] = []

    def end(self, _: str) -> None:
        """Keep the end of the innermost open element."""
        if len(self._path) == self._depth:
            self._closed.add(self._path)
            self._path = self._path[:-1]
        self._depth -= 1
        self._text = None

    def data(self, text: str) -> None:
        """Keep `text` when it is the text of a kept element."""
        if self._text is not None:
            self._text.append(text)

    def text(self, path: tuple[str, ...]) -> str | None:
        """Return the text of the kept element at `path` before its first
        child element, without the white space at its ends: '' when the
        read meets no such element, and None when a fault cuts it."""
        if path not in self._texts:
            return ''
        if path not in self._closed:
            return None
        return ''.join(self._texts[path]).strip()

    def holds(self, path: tuple[str, ...]) -> bool:
        """Whether the read meets the kept element at `path`."""
        return path in self._texts

    @property
    def fault(self) -> bool:
        """Whether an XML fault stops the read inside the root element.
        Text after the root element does not count."""
        return self._depth > 0


def _refuse_doctype(path: str, *_: object) -> NoReturn:
    """Raise ValueError for the DOCTYPE of the `.nfo` file at `path`."""
    raise ValueError(
        f'.nfo file with a DOCTYPE: {quoted_if_needed(path)}; give it a '
        'rule with '
        "action = 'keep' (it stays at its path) or 'remove' (it moves under "
        '_removed/) above each rule that fits it'
    )

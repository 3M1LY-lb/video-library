"""The identity of an arrival folder: what its name, the saved library and
the TMDb cache say about it, and the catalog rule that files it.

The identity reads the names and the sizes in the folder, the save file
and the cache, and writes nothing. A text of a name or of a cache entry
reaches the rule only through `slug`, or as a TOML string that `Catalog`
reads back.
"""

import re
from functools import cached_property
from pathlib import Path
from typing import NamedTuple

from .batch import SaveFile
from .catalog import Rule
from .reading import DriveScan
from .tmdb import Cache, Entry
from .tree import Folder, Holdings, LibraryTree

_STOPS = (OSError, ValueError)
_NO_ENTRY = (
    'question: no cache entry: lookup take --answer <file> or --id <id>'
)
_LINK = 'the arrival is a link'
_SIDES = ('movies', 'shows')
_SURROGATE = re.compile('[\ud800-\udfff]')
_NAMESAKES = {
    ('below-show', 'unknown'): 'a namesake below a show',
    ('other-side', 'show'): 'a show of this title',
}
_TOML_ESCAPES = {'"': '\\"', '\\': '\\\\'}


class _Kind(NamedTuple):
    """The names of 1 kind of title: its cache kind, its side folder, and
    the key of its name in a rule."""

    cache: str
    side: str
    key: str


KINDS = {
    'film': _Kind('movie', 'movies', 'movie'),
    'series': _Kind('tv', 'shows', 'show'),
}


def identities(
    save_file: SaveFile,
    folders: list[Path],
    cache: Cache,
    keys: dict[str, str | int],
    kind: str | None,
) -> list['Identity']:
    """Return the identity of each arrival folder in 1 saved library.

    Parameters
    ----------
    save_file
        The save file of the library.
    folders
        The arrival folders.
    cache
        The cache of TMDb facts.
    keys
        The rule keys that the flags give, such as `label`.
    kind
        `film`, `series`, or None for a film without `--type`.

    Returns
    -------
    list[Identity]
        The identity of each folder, in the order of `folders`.

    Raises
    ------
    OSError
        The save file cannot be read.
    ValueError
        The save file has a fault.
    """
    raise NotImplementedError


class Identity:
    """The identity of 1 arrival folder: the title and the year of its
    name, the folders of the saved library that hold the title, the TMDb
    entry of the cache, and the rule that files the folder.

    `scope` names the save file of `tree`. `keys` holds the rule keys of
    the flags, and `kind` the `--type` of the folder, or None: the folder
    then reads as a film. `call` holds the identity of each arrival folder
    of the call, this one included.
    """

    def __init__(
        self,
        folder: Path,
        tree: LibraryTree,
        scope: str,
        cache: Cache,
        keys: dict[str, str | int],
        kind: str | None,
        call: list['Identity'],
    ) -> None:
        self.folder = folder
        self._tree = tree
        self._scope = scope
        self._cache = cache
        self._keys = keys
        self._raw_kind = kind
        self._call = call

    @cached_property
    def records(self) -> list[list[str]]:
        """The fields of each record of the folder, then of each
        question."""
        raise NotImplementedError

    @cached_property
    def _parts(self) -> tuple[list[list[str]], list[list[str]]]:
        """The records and the questions of the folder; after a stop of the
        library or the cache, the records of the name and the walk, with
        the stop as a question."""
        raise NotImplementedError

    @cached_property
    def _found_records(self) -> list[list[str]]:
        """The records of the name, the walk, `inspect has`, `inspect node`,
        the cache, and the new path."""
        raise NotImplementedError

    @cached_property
    def _folder_record(self) -> list[str]:
        """The `folder` record: the path as given, the title and the year
        of the name, and the count of the videos of a walk that does not
        stop."""
        raise NotImplementedError

    @cached_property
    def _title(self) -> str:
        """The title that Kodi reads from the folder name."""
        raise NotImplementedError

    @cached_property
    def _name_read(self) -> tuple[str, str]:
        """The title and the year text that Kodi reads from the folder
        name."""
        raise NotImplementedError

    @cached_property
    def _year(self) -> int | None:
        """The year of the folder name, or None."""
        raise NotImplementedError

    @cached_property
    def _walk(self) -> '_Walk':
        """The files and the skip lines of the walk of the folder, or its
        stop; an arrival that is a link stops the walk before it opens."""
        raise NotImplementedError

    @cached_property
    def _scan(self) -> DriveScan:
        """The walk of the folder: names and sizes only."""
        raise NotImplementedError

    @cached_property
    def _videos(self) -> list[str]:
        """The listed videos of the folder."""
        raise NotImplementedError

    @cached_property
    def _skip_records(self) -> list[list[str]]:
        """The `skip` line of each entry that the walk leaves out."""
        raise NotImplementedError

    @cached_property
    def _holdings(self) -> Holdings:
        """The folders of the library with the title and the year of the
        name, as `inspect has` finds them."""
        raise NotImplementedError

    @cached_property
    def _kind(self) -> _Kind:
        """The names of the kind of the folder: a film without `--type`."""
        raise NotImplementedError

    @cached_property
    def _node_records(self) -> list[list[str]]:
        """The records of `inspect node` on each folder that holds the
        film."""
        raise NotImplementedError

    @cached_property
    def _held(self) -> list[Folder]:
        """The folders that hold the title, each once: each match of the
        name, each match of the cache entry, then the film folder of the
        rule when the library lists it."""
        raise NotImplementedError

    @cached_property
    def _film_folder(self) -> str:
        """The folder of the film of the rule, or an empty text."""
        raise NotImplementedError

    @cached_property
    def _rule(self) -> Rule | None:
        """The rule of the folder, or None."""
        raise NotImplementedError

    @cached_property
    def _refusal(self) -> str:
        """The refusal of the catalog, or an empty text."""
        raise NotImplementedError

    @cached_property
    def _ruled(self) -> Rule | str | None:
        """The rule of `_table` as the catalog reads it, or the refusal of
        the catalog; None without the facts of a rule: a name form of a
        cache entry, a walk that does not stop, and a folder name in
        UTF-8."""
        raise NotImplementedError

    @cached_property
    def _answer(self) -> '_Answer':
        """The answer of the cache: by the id of `--id`; else by the title
        and the year of the name; after a miss of the year, by the title
        alone, with a question when that finds the title."""
        raise NotImplementedError

    def _lookup(self, year: int | None) -> '_Answer':
        """Return the answer of the cache on the title of the name and
        `year`, as `lookup film --name` gives it."""
        raise NotImplementedError

    def _answer_of(self, ident: int, pins: list[str]) -> '_Answer':
        """Return the answer of the entry `ident`, after the `pin` records
        `pins`."""
        raise NotImplementedError

    def _year_question(self, entry: Entry) -> str:
        """Return the question of an entry of another year than the name."""
        raise NotImplementedError

    @cached_property
    def _name_form(self) -> str:
        """The library name of the title: the slug of the cache title, with
        the year of the cache, or else of the name, after a dot; an empty
        text without a cache entry."""
        raise NotImplementedError

    @cached_property
    def _table(self) -> str:
        """The `[[rule]]` table of the folder as TOML text."""
        raise NotImplementedError

    @cached_property
    def _table_keys(self) -> dict[str, str | int]:
        """The keys of the rule: the match of the folder name, the name of
        the title, the TMDb id, then the keys of the flags."""
        raise NotImplementedError

    @cached_property
    def _match(self) -> str:
        """The match of the rule: the folder name as a path part."""
        raise NotImplementedError

    @cached_property
    def _entry_matches(self) -> list[Folder]:
        """The folders of the library with the title and the year of the
        cache entry, as `inspect has` finds them; none without a name
        form."""
        raise NotImplementedError

    @cached_property
    def _new_records(self) -> list[list[str]]:
        """The `new` record of the rule: the new path, and whether the
        library leaves it free."""
        raise NotImplementedError

    @cached_property
    def new_path(self) -> str:
        """The library path that the rule gives, or an empty text without
        a rule, without 1 video of a film, or after a stop."""
        raise NotImplementedError

    @cached_property
    def _new_path(self) -> str:
        """The library path that the rule gives: the film path with the
        extension of its 1 video, or the folder of the show; or an empty
        text."""
        raise NotImplementedError

    @cached_property
    def _extension(self) -> str:
        """The extension of the video, in lower case."""
        raise NotImplementedError

    @cached_property
    def _free(self) -> bool:
        """Whether the library lists nothing at the new path."""
        raise NotImplementedError

    @cached_property
    def _taken_paths(self) -> set[str]:
        """The listed paths that the new path can meet: the files of the
        film folder, or each folder for a series."""
        raise NotImplementedError

    @cached_property
    def _found_questions(self) -> list[list[str]]:
        """The questions of the walk, the name, the place, the videos, the
        library, the cache, the rule, the new path, the match, and the
        other arrivals."""
        raise NotImplementedError

    @cached_property
    def _walk_questions(self) -> list[list[str]]:
        """The question of a walk that stops."""
        raise NotImplementedError

    @cached_property
    def _name_questions(self) -> list[list[str]]:
        """The question of a folder name that is not UTF-8."""
        raise NotImplementedError

    @cached_property
    def _side_questions(self) -> list[list[str]]:
        """The question of an arrival below a side folder of a library."""
        raise NotImplementedError

    @cached_property
    def _sides_above(self) -> list[str]:
        """The names of library sides, such as `movies`, among the folders
        above the arrival."""
        raise NotImplementedError

    @cached_property
    def _video_questions(self) -> list[list[str]]:
        """The question of a film folder without exactly 1 video."""
        raise NotImplementedError

    @cached_property
    def _held_questions(self) -> list[list[str]]:
        """The question of each folder that holds the film, without
        `--label`."""
        raise NotImplementedError

    @cached_property
    def _namesake_questions(self) -> list[list[str]]:
        """The question of each namesake that another `--type` files,
        without `--type`."""
        raise NotImplementedError

    @cached_property
    def _namesakes(self) -> list[tuple[Folder, str]]:
        """Each candidate of `_holdings` that another `--type` files, with
        the words of its question: a namesake below a show, and a show on
        the other side."""
        raise NotImplementedError

    @cached_property
    def _answer_questions(self) -> list[list[str]]:
        """The question of the answer of the cache; a namesake question
        takes the place of the question of no entry."""
        raise NotImplementedError

    @cached_property
    def _rule_questions(self) -> list[list[str]]:
        """The question of a cache title without a name form, and of a rule
        that the catalog refuses."""
        raise NotImplementedError

    @cached_property
    def _path_questions(self) -> list[list[str]]:
        """The question of a new path with a name past 255 bytes, and of a
        film path that the library lists outside a held folder."""
        raise NotImplementedError

    @cached_property
    def _long_names(self) -> list[str]:
        """The names of the new path past 255 bytes."""
        raise NotImplementedError

    @cached_property
    def _fit_questions(self) -> list[list[str]]:
        """The question of a match that fits a path outside the arrival."""
        raise NotImplementedError

    @cached_property
    def _fits(self) -> list[str]:
        """The paths outside the arrival that the match fits, as the
        catalog searches each path."""
        raise NotImplementedError

    @cached_property
    def _pattern(self) -> re.Pattern[str]:
        """The match of the rule, compiled as the catalog compiles it."""
        raise NotImplementedError

    @cached_property
    def _outside_paths(self) -> list[str]:
        """Each folder and each listed file of the library, then the paths
        of each other arrival of the call, as a match meets them."""
        raise NotImplementedError

    @cached_property
    def _peers(self) -> list['Identity']:
        """The identities of the other arrival folders of the call."""
        raise NotImplementedError

    @cached_property
    def paths(self) -> list[str]:
        """The absolute path of the folder with a closing slash, then the
        path of each file of its walk, as the match of another arrival meets
        them."""
        raise NotImplementedError

    @cached_property
    def _root(self) -> str:
        """The absolute path of the folder with a closing slash."""
        raise NotImplementedError

    @cached_property
    def _clash_questions(self) -> list[list[str]]:
        """The question of a new path that another arrival of the call
        gets too."""
        raise NotImplementedError

    @cached_property
    def _peer_paths(self) -> list[str]:
        """The new path of each other arrival folder of the call."""
        raise NotImplementedError

    @cached_property
    def questions(self) -> list[list[str]]:
        """The fields of each open question of the folder. The first field
        ends with the flag or the command that settles the question; a
        field after it holds data."""
        raise NotImplementedError

    @cached_property
    def table(self) -> str:
        """The `[[rule]]` table of the folder as TOML text, or an empty text
        while a question is open."""
        raise NotImplementedError


class _Walk(NamedTuple):
    """The listed files and the skip lines of the walk of a folder, and the
    stop of the walk or an empty text."""

    files: list[str]
    skipped: list[str]
    stop: str


class _Answer(NamedTuple):
    """The records of the cache on a title, its entry or None, and the
    question that the answer opens or an empty text."""

    records: list[list[str]]
    entry: Entry | None
    question: str


def _fields(lines: list[str]) -> list[list[str]]:
    """Return the fields of each tab-separated record of `lines`."""
    raise NotImplementedError


def _miss_question(lines: list[str]) -> str:
    """Return the question of the lines of a miss: no entry, or 2 or more
    candidates."""
    raise NotImplementedError


def _key_text(folder: Folder) -> str:
    """Return the name and the year of a library folder, joined by a
    space."""
    raise NotImplementedError


def _toml(value: str | int) -> str:
    """Return `value` as a TOML value: an integer as it is, and a text as a
    basic string, so that the escape form of the table is the table."""
    raise NotImplementedError


def _toml_char(char: str) -> str:
    """Return 1 character of a TOML basic string: a quote and a backslash
    with a backslash before it, each character that `escaped` changes in
    its `\\U` form, and each other character as it is."""
    raise NotImplementedError

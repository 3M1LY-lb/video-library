"""The identity of an arrival folder: what its name, the saved library and
the TMDb cache say about it, and the catalog rule that files it.

The identity reads the names and the sizes in the folder, the save file
and the cache, and writes nothing. A text of a name or of a cache entry
reaches the rule only through `slug`, or as a TOML string that `Catalog`
reads back.
"""

import re
from functools import cached_property
from os.path import abspath, isabs
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from .batch import SaveFile
from .catalog import Catalog, Rule
from .catalog_text import key_lines, rule_table
from .controls import quoted
from .episode_rules import EpisodeRules, untitled
from .film import Film
from .film_folder import FilmFolder, film_videos
from .film_title import FilmTitle, misread_question, year_words
from .folder_name import FolderName, TitleRead, read_title
from .kodi import dated_text, kept_title, spaced
from .library_name import LibraryName
from .listing import ListedFile, Listing
from .names import (
    NAME_LIMIT,
    holds_sample,
    joined,
    long_names,
    slug,
    symbol_note,
)
from .paths import Layout, is_video
from .placement import (
    IMAGES,
    SUBTITLES,
    Media,
    Placement,
    Show,
    StagedCopy,
    episode_folder,
)
from .reading import DriveScan
from .records import record_fields
from .release_name import ReleaseName
from .show_folder import ShowFolder, hand_note, show_id
from .show_title import ShowTitle, show_keys
from .tmdb import Cache, Entry, Miss, pin_command
from .tree import Folder, Holdings, LibraryTree

_STOPS = (OSError, ValueError)
_NO_ENTRY = (
    'question: no cache entry: lookup take --answer <file> or --id <id>'
)
_LINK = 'the arrival is a link'
_LONG_NAME = (
    f'question: a name of the new path passes {NAME_LIMIT} bytes: write the '
    'rule by hand'
)
_LONG_TITLE = (
    f'note: the new name of a video passes {NAME_LIMIT} bytes, which check '
    'refuses: write a shorter key title in its rule by hand'
)
_NO_TITLE = (
    'note: a video keeps the words of its old name, because the cache lacks '
    'the title of its episode, or plan or check refuses that title or its 3D '
    'label: write the key title in its rule by hand, and the key label for a '
    '3D video'
)
_PARENT_LINK = 'a folder above the arrival is a link'
_SAMPLE_LABEL = (
    'question: check refuses a new path with the word sample: give another '
    '--label'
)
SIDES = ('movies', 'shows', '_removed')
_SURROGATE = re.compile('[\ud800-\udfff]')
_NAMESAKES = {
    ('below-show', 'unknown'): 'a namesake below a show',
    ('other-side', 'show'): 'a show of this title',
}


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
    root: Path | None,
    *,
    replace: bool,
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
    root
        The root folder of the listed paths that `--root` gives, or None.
    replace
        Whether `--replace` gives the arrival the place of the film folder
        that the library holds.

    Returns
    -------
    list[Identity]
        The identity of each folder, in the order of `folders`.

    Raises
    ------
    OSError
        The save file cannot be read.
    ValueError
        The save file has a fault, names no root without `--root`, or
        names a root other than `--root`.
    """
    tree = LibraryTree(save_file)
    # The save file loads here, so that its stop ends the command and does
    # not become a question of each folder.
    _ = tree.folders
    known = known_root(save_file.root, root)
    # Each identity reads the other identities of the call from this list,
    # which is full before the first read.
    call: list[Identity] = []
    call.extend(
        Identity(
            folder,
            tree,
            save_file.name,
            cache,
            keys,
            kind,
            call,
            known,
            replace=replace,
        )
        for folder in folders
    )
    return call


def known_root(saved: str | None, given: Path | None) -> Path:
    """Return the root folder of the listed paths: the root of the save
    file, or else `--root`, as an absolute path without a `..` part.

    Parameters
    ----------
    saved
        The root of the save file, or None.
    given
        The root folder that `--root` gives, or None.

    Returns
    -------
    Path
        The absolute root folder.

    Raises
    ------
    ValueError
        The root of the save file is not absolute.
        No root is known, or `--root` differs from the root of the save
        file.
    """
    if saved is not None and not isabs(saved):
        raise ValueError(
            'the root of the save file is not absolute; run inspect scan'
        )
    if given is None:
        if saved is None:
            raise ValueError('no root in the save file; give --root <folder>')
        return Path(abspath(saved))
    if saved is not None and abspath(saved) != abspath(given):
        raise ValueError(
            '--root is not the root of the save file; leave out --root'
        )
    return Path(abspath(given))


class Identity:
    """The identity of 1 arrival folder: the title and the year of its
    name, the folders of the saved library that hold the title, the TMDb
    entry of the cache, and the rule that files the folder.

    `scope` names the save file of `tree`. `keys` holds the rule keys of
    the flags, and `kind` the `--type` of the folder, or None: the folder
    then reads as a film. `call` holds the identity of each arrival folder
    of the call, this one included. `root` is the root folder of the
    listed paths. `replace` holds `--replace`: the arrival takes the place
    of the film folder of the rule.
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
        root: Path,
        *,
        replace: bool,
    ) -> None:
        self.folder = folder
        self._tree = tree
        self._scope = scope
        self._cache = cache
        self._keys = keys
        self._raw_kind = kind
        self._call = call
        self.root = root
        self._replace = replace

    @cached_property
    def records(self) -> list[list[str]]:
        """The fields of each record of the folder, then of each
        question."""
        return [*self._parts[0], *self.questions]

    @cached_property
    def _parts(self) -> tuple[list[list[str]], list[list[str]]]:
        """The records and the questions of the folder; after a stop of the
        library or the cache, the records of the name and the walk, with
        the stop as a question."""
        try:
            return self._found_records, self._found_questions
        except _STOPS as stop:
            records = [self._folder_record, *self._skip_records]
            question = record_fields(
                'question: the name or the cache stops: fix what the stop '
                'names',
                stop=str(stop),
            )
            return records, [*self._walk_questions, question]

    @cached_property
    def _found_records(self) -> list[list[str]]:
        """The records of the name, the walk, `inspect has`, `inspect node`,
        the cache, and the new path."""
        return [
            self._folder_record,
            *self._skip_records,
            *self._holdings.records,
            *self._node_records,
            *self._answer.records,
            *self._new_records,
        ]

    @cached_property
    def _folder_record(self) -> list[str]:
        """The `folder` record: the path as given, the title and the year
        of the name, and the count of the videos of a walk that does not
        stop."""
        return record_fields(
            'folder',
            path=self.folder,
            title=self._title,
            year=self._year,
            videos=None if self._walk.stop else len(self._videos),
        )

    @cached_property
    def _title(self) -> str:
        """The title of the folder name: the first of `_held_titles`, or else
        the shortest of `_kept_names`."""
        if self._held_titles:
            return self._held_titles[0]
        return self._kept_names[-1]

    @cached_property
    def _ends_title(self) -> bool:
        """Whether a year ends the title of the folder name, or a season word
        the title of a series. Without it, words that Kodi cuts can be
        release words."""
        if self._name_read[1]:
            return True
        return self._kind.key == 'show' and len(self._show_texts) > 1

    @cached_property
    def _kept_names(self) -> list[str]:
        """Each title of the words that Kodi keeps, the longest first."""
        title = kept_title(self._name_read[0])
        if self._kind.key == 'movie':
            return [title]
        return ReleaseName(title).show_names

    @cached_property
    def _names(self) -> list[str]:
        """Each title of the folder name with the words that Kodi cuts, the
        longest first; the `_kept_names` when Kodi cuts none."""
        title, cut, _ = self._title_read
        if not cut:
            return self._kept_names
        if self._kind.key == 'movie':
            return [title]
        return [*self._show_texts[:-1], title]

    @cached_property
    def _title_read(self) -> TitleRead:
        """The titles of the text before the year; for a series, of the last
        of `_show_texts`."""
        if self._kind.key == 'movie':
            return read_title(self._name_read[0])
        return read_title(self._show_texts[-1])

    @cached_property
    def _show_texts(self) -> list[str]:
        """The `show_names` of the text before the year, with the words that
        Kodi cuts."""
        return ReleaseName(spaced(self._name_read[0])).show_names

    @cached_property
    def _held_titles(self) -> list[str]:
        """Each text of the folder name that is a title of its cache entry,
        the longest first; none without an entry and after a stop of the
        cache."""
        try:
            entry = self._answer.entry
        except _STOPS:
            return []
        return [
            name
            for name in [*self._names, *self._kept_names]
                if entry is not None and slug(name) in entry.names
        ]  # fmt: skip

    @cached_property
    def _name_read(self) -> tuple[str, str]:
        """The text of the folder name before its year, and the year
        text."""
        return dated_text(self.folder.name)

    @cached_property
    def _year(self) -> int | None:
        """The year of the folder name, or None."""
        return int(self._name_read[1]) if self._name_read[1] else None

    @cached_property
    def _walk(self) -> '_Walk':
        """The files, their sizes and the skip lines of the walk of the
        folder, or its stop; an arrival that is a link, or that lies below a
        folder that is a link, stops the walk before it opens."""
        try:
            if self.folder.is_symlink():
                return _Walk([], [], _LINK)
            if self._parent_link:
                return _Walk([], [], _PARENT_LINK)
            files = Listing(self._scan.lines).files
            return _Walk(
                [file.path for file in files],
                self._scan.skipped,
                '',
                tuple(file.size for file in files),
            )
        except _STOPS as stop:
            return _Walk([], [], str(stop))

    @cached_property
    def _parent_link(self) -> str:
        """The path below the root of the first folder above the arrival
        that is a link, or an empty text."""
        for end in range(1, len(self._below)):
            place = '/'.join(self._below[:end])
            if self.root.joinpath(place).is_symlink():
                return place
        return ''

    @cached_property
    def _scan(self) -> DriveScan:
        """The walk of the folder: names and sizes only."""
        return DriveScan(str(self.folder))

    @cached_property
    def _videos(self) -> list[str]:
        """The listed videos of the folder."""
        return [path for path in self._walk.files if is_video(path)]

    @cached_property
    def _skip_records(self) -> list[list[str]]:
        """The `skip` line of each entry that the walk leaves out."""
        return [[line] for line in self._walk.skipped]

    @cached_property
    def _holdings(self) -> Holdings:
        """The folders of the library with the title and the year of the
        name, as `inspect has` finds them."""
        return Holdings(
            self._tree, self._kind.side, self._title, self._year, self._scope
        )

    @cached_property
    def _kind(self) -> _Kind:
        """The names of the kind of the folder: a film without `--type`."""
        return KINDS[self._raw_kind or 'film']

    @cached_property
    def _node_records(self) -> list[list[str]]:
        """The records of `inspect node` on each folder that holds the
        film."""
        if self._kind.key != 'movie':
            return []
        return [fields for folder in self.held for fields in folder.records]

    @cached_property
    def held(self) -> list[Folder]:
        """The folders that hold the title, each once: each match of the
        name, each match of the cache entry, then the film folder of the
        rule when the library lists it."""
        folders = [*self._holdings.matches, *self._entry_matches]
        own = self._tree.folders.get(self.film_folder)
        if own is not None:
            folders.append(own)
        return [
            folder
            for index, folder in enumerate(folders)
                if folder not in folders[:index]
        ]  # fmt: skip

    @cached_property
    def film_folder(self) -> str:
        """The folder of the film of the rule, or an empty text."""
        if self._rule is None or self._kind.key != 'movie':
            return ''
        return Film.of(self._rule).folder

    @cached_property
    def _rule(self) -> Rule | None:
        """The rule of the folder, or None."""
        return self._ruled if isinstance(self._ruled, Rule) else None

    @cached_property
    def _refusal(self) -> str:
        """The refusal of the catalog, or an empty text."""
        return self._ruled if isinstance(self._ruled, str) else ''

    @cached_property
    def _ruled(self) -> Rule | str | None:
        """The rule of `_table` as the catalog reads it, or the refusal of
        the catalog; None without the facts of a rule: a folder below the
        root, a name form of a cache entry, a walk that does not stop, a
        folder name in UTF-8, and no question of a show folder or of an
        article."""
        if (
            not self.place
            or not self._name_form
            or self._walk.stop
            or self._name_questions
            or self._show_questions
            or self._article_questions
        ):
            return None
        try:
            return Catalog(self._table).rule(f'{self.place}/')
        except ValueError as refusal:
            return str(refusal)

    @cached_property
    def place(self) -> str:
        """The path of the folder below the root, or an empty text for a
        folder that is not below the root or that names a `..` part below
        it."""
        if '..' in self._below:
            return ''
        return '/'.join(self._below)

    @cached_property
    def _below(self) -> tuple[str, ...]:
        """The parts of the absolute path of the folder below the root;
        none for a folder that is not below the root."""
        try:
            return self.folder.absolute().relative_to(self.root).parts
        except ValueError:
            return ()

    @cached_property
    def _answer(self) -> '_Answer':
        """The answer of the cache: by the id of `--id`; else the
        `_whole_answer`; else the `_kept_answer`, with a question when
        only the title that Kodi reads finds the entry of a name with
        `_ends_title`."""
        if 'tmdb' in self._keys:
            return self._answer_of(self._keys['tmdb'], [])
        if self._names == self._kept_names:
            return self._kept_answer
        whole = self._whole_answer
        if whole.question != _NO_ENTRY:
            return whole
        kept = self._kept_answer
        if kept.question or not self._ends_title:
            return kept
        return whole._replace(question=self._cut_question(kept.entry))

    @cached_property
    def _whole_answer(self) -> '_Answer':
        """The answer of the cache by `_names` and the year of the name; after
        a miss of the year, the title of `_names` without a year, with the
        question of the year."""
        dated = self._lookup(self._names, self._year)
        if dated.question != _NO_ENTRY or self._year is None:
            return dated
        undated = self._lookup(self._names, None)
        if undated.entry is None or undated.entry.year is not None:
            return dated
        return undated._replace(question=self._year_question(undated.entry))

    @cached_property
    def _kept_answer(self) -> '_Answer':
        """The answer of the cache by `_kept_names` and the year of the name;
        after a miss of the year, by the names alone, with a question when
        that finds the title of another year."""
        dated = self._lookup(self._kept_names, self._year)
        if dated.question != _NO_ENTRY or self._year is None:
            return dated
        undated = self._lookup(self._kept_names, None)
        if undated.question == _NO_ENTRY:
            return dated
        if undated.entry is None:
            return undated
        if undated.entry.year == self._year:
            # The dated miss is a doubt about another show of the name.
            return dated
        return undated._replace(question=self._year_question(undated.entry))

    def _cut_question(self, entry: Entry) -> str:
        """Return the question of an entry that has only the title that Kodi
        reads."""
        return (
            'question: Kodi cuts words of the arrival name, and the cache '
            f'holds no {quoted(self._whole_title)}{self._of_year}, but '
            f'{quoted(entry.title)}{year_words(entry)}: --id {entry.id} for that '
            'title (for another title, its id), or lookup take --answer '
            '<file> for '
            f'{quoted(self._whole_title)}'
        )

    @property
    def _whole_title(self) -> str:
        """The title with the words that Kodi cuts, in lower case."""
        return slug(self._names[-1]).replace('.', ' ')

    @property
    def _of_year(self) -> str:
        """The words ` of <year>` of `_year`, or '' without a year."""
        return f' of {self._year}' if self._year else ''

    def _lookup(self, names: list[str], year: int | None) -> '_Answer':
        """Return the answer of the cache on the titles `names` and `year`,
        as `lookup film --name` gives it."""
        start = len(self._cache.pinned)
        try:
            ident = self._find(names, year)
        except Miss as miss:
            return _Answer(
                _fields(miss.lines), None, _miss_question(miss.lines)
            )
        # `pinned` of a cache that several folders share also holds the
        # pins of the folders before this one.
        return self._answer_of(ident, self._cache.pinned[start:])

    def _find(self, names: list[str], year: int | None) -> int:
        """Return the id that the cache finds for `names` and `year`: 1 title
        of a film, or each text that can be the title of a series. Raises as
        `Cache.find` does."""
        if self._kind.key == 'movie':
            return self._cache.find('movie', names[0], year)
        return show_id(self._cache, [(title, year) for title in names])

    def _answer_of(self, ident: int, pins: list[str]) -> '_Answer':
        """Return the answer of the entry `ident`, after the `pin` records
        `pins`."""
        entry = self._cache.entry(self._kind.cache, ident)
        return _Answer(_fields([*pins, *entry.lines]), entry, '')

    def _year_question(self, entry: Entry) -> str:
        """Return the question of an entry of another year than the name."""
        stated = entry.year or 'none'
        return (
            f'question: the name gives {self._year} and the cache gives '
            f'{stated}: --id {entry.id}'
        )

    @cached_property
    def _name_form(self) -> str:
        """The library name of the title: the `_hand_name` or else the
        `_film_name` of a film, or the `_show_hand_name` or else the name of
        the `_show_title` of a show; an empty text without a cache entry."""
        if self._answer.entry is None:
            return ''
        if self._kind.key == 'movie':
            return self._hand_name or self._film_name
        return self._show_hand_name or self._show_title.name

    @cached_property
    def _film_name(self) -> str:
        """The name of the `FilmTitle` of the cache entry."""
        return FilmTitle(
            self._answer.entry.title, self._answer.entry.year, self._year
        ).name

    @cached_property
    def _hand_name(self) -> str:
        """The first of `_held_names` with the year of `_film_name`, or an
        empty text."""
        year = FolderName(self._film_name).year
        for name in self._held_names.values():
            if name and FolderName(name).year == year:
                return name
        return ''

    @cached_property
    def _held_names(self) -> dict[str, str]:
        """The name by hand (`FilmFolder.hand_name`) of each folder that holds
        the film, or an empty text, by its path."""
        return {
            path: FilmFolder(self._side_folders[path], self._cache).hand_name(
                self._answer.entry, film_videos(path, self._listed_paths)
            )
            for path, holds in self._film_folders.items()
                if holds
        }  # fmt: skip

    @cached_property
    def _show_hand_name(self) -> str:
        """The name of the first folder of the show that keeps a name by hand,
        or an empty text. Without a year in the cache entry, a folder with
        another year word than the year of the arrival name does not
        count."""
        return next(
            (
                name
                for name, holds in self._show_folders.items()
                    if holds
                    and (
                        self._answer.entry.year
                        or FolderName(name).year in (None, self._year)
                    )
                    and self._folder_hand_name(name)
            ),
            '',
        )  # fmt: skip

    def _folder_hand_name(self, name: str) -> str:
        """Return the name by hand (`ShowFolder.hand_name`) of the show folder
        `name`, or an empty text."""
        return ShowFolder(name, self._cache).hand_name(
            self._answer.entry,
            self._shows_beside(name),
            film_videos(f'shows/{name}', self._listed_paths),
        )

    def _shows_beside(self, name: str) -> list[str]:
        """Return the name of each other folder of `_library_shows` than
        `name`."""
        return [other for other in self._library_shows if other != name]

    @cached_property
    def _show_title(self) -> ShowTitle:
        """The title of the show of the cache entry."""
        return ShowTitle(
            self._answer.entry.title,
            self._answer.entry.year,
            self._year,
            self._other_shows,
        )

    @cached_property
    def _other_shows(self) -> list[str]:
        """The name of each folder of `_show_folders` of another show."""
        return [
            name
            for name, holds in self._show_folders.items()
                if holds is False
        ]  # fmt: skip

    @cached_property
    def _show_folders(self) -> dict[str, bool | None]:
        """The `_title_folders`, where the year of the arrival name chooses
        between 2 folders of a show without a year in the cache: beside a
        folder of that year, a folder of another year holds another show."""
        if self._year not in self._undated_years:
            return self._title_folders
        return {
            name: holds and FolderName(name).year in (None, self._year)
            for name, holds in self._title_folders.items()
        }

    @cached_property
    def _undated_years(self) -> set[int]:
        """The year word of each folder of the show of a cache entry without
        a year; none for an entry with a year."""
        return {
            year
            for name, holds in self._title_folders.items()
                if holds and self._answer.entry.year is None
            for year in [FolderName(name).year]
                if year is not None
        }  # fmt: skip

    @cached_property
    def _title_folders(self) -> dict[str, bool | None]:
        """The name of each folder directly in `shows/` that has a name of
        the show of the cache entry, and whether it holds that show, as
        `ShowFolder.holds` gives it; empty for a film and without a cache
        entry."""
        if self._kind.key != 'show' or self._answer.entry is None:
            return {}
        return {
            name: ShowFolder(name, self._cache).holds(self._answer.entry)
            for name in self._library_shows
                if self._has_name(name)
        }  # fmt: skip

    @cached_property
    def _library_shows(self) -> list[str]:
        """The name of each folder directly in `shows/`."""
        return [
            folder.path.removeprefix('shows/')
            for folder in self._tree.sub_folders.get('shows', [])
        ]

    def _has_name(self, name: str) -> bool:
        """Return whether the library folder name `name` has a form of
        `_known_names`, or is as a whole 1 of `_pin_names`. The folder
        objects then tell which title it holds."""
        return (
            not self._known_names.isdisjoint(FolderName(name).forms)
            or slug(name) in self._pin_names
        )

    @cached_property
    def _known_names(self) -> set[str]:
        """The `joined` form of each name by which the cache finds the title
        of its entry: each title, and the name of each pin."""
        pins = map(joined, self._pin_names)
        return self._answer.entry.joined_names.union(pins)

    @cached_property
    def _dated_names(self) -> set[str]:
        """Each of `_known_names` with the year of the cache entry behind it;
        none for an entry without a year."""
        if self._answer.entry.year is None:
            return set()
        return {
            f'{name}{self._answer.entry.year}' for name in self._known_names
        }

    @cached_property
    def _pin_names(self) -> list[str]:
        """The name form of each pin of the cache entry."""
        return self._cache.pin_names(self._kind.cache, self._answer.entry.id)

    @cached_property
    def _table(self) -> str:
        """The `[[rule]]` table of the folder as TOML text."""
        return f'[[rule]]\n{key_lines(self._table_keys)}'

    @cached_property
    def _table_keys(self) -> dict[str, str | int]:
        """The keys of the rule: the match of the folder name, the keys of
        the title, then the keys of the flags."""
        return {'match': self._match, **self._title_keys, **self._keys}

    @cached_property
    def _match(self) -> str:
        """The match of the rule: the path of the folder below the root, at
        the start of a listed path."""
        return f'^{re.escape(self.place)}/'

    @cached_property
    def _title_keys(self) -> dict[str, str | int]:
        """The keys of the title: the keys `movie` and `tmdb` of a film, or
        the `show_keys` of a show."""
        if self._kind.key == 'show':
            return show_keys(self._name_form, self._answer.entry)
        return {'movie': self._name_form, 'tmdb': self._answer.entry.id}

    @cached_property
    def _entry_matches(self) -> list[Folder]:
        """The folders of the library with the title and the year of the
        cache entry, as `inspect has` finds them, and for a film the
        `_named_films`; none without a name form."""
        if not self._name_form:
            return []
        matches = Holdings(
            self._tree,
            self._kind.side,
            self._answer.entry.title,
            self._answer.entry.year,
            self._scope,
        ).matches
        if self._kind.key != 'movie':
            return matches
        return [*matches, *self._named_films]

    @cached_property
    def _named_films(self) -> list[Folder]:
        """The film folders of `_film_folders` that hold the film, or that
        can hold it."""
        return [
            folder
            for folder in self._tree.titles
                if self._film_folders.get(folder.path, False) is not False
        ]  # fmt: skip

    @cached_property
    def _film_folders(self) -> dict[str, bool | None]:
        """The path of each film folder with a name of the cache entry,
        also with its year as a word, and whether it holds the film, as
        `FilmFolder.holds` gives it."""
        entry = self._answer.entry
        return {
            path: FilmFolder(name, self._cache).holds(entry)
            for path, name in self._side_folders.items()
                if self._has_name(name) or self._has_dated_name(name)
        }  # fmt: skip

    def _has_dated_name(self, name: str) -> bool:
        """Return whether the film folder name `name` has a form of 1 of
        `_known_names` with the year of the cache entry behind it: Kodi
        reads a year such as 1895 as a word of the title."""
        return not self._dated_names.isdisjoint(FolderName(name).forms)

    @cached_property
    def _new_records(self) -> list[list[str]]:
        """The `new` record of the rule: the new path, and whether the
        library leaves it free."""
        if not self.new_path:
            return []
        free = 'yes' if self._free else 'no'
        return [record_fields('new', path=self.new_path, free=free)]

    @cached_property
    def new_path(self) -> str:
        """The library path that the rule gives, or an empty text without
        a rule, without 1 video of a film, or after a stop."""
        try:
            return self._new_path
        except _STOPS:
            return ''

    @cached_property
    def _new_path(self) -> str:
        """The library path that the rule gives: the film path with the
        extension of its 1 video, or the folder of the show; or an empty
        text."""
        if self._rule is None:
            return ''
        if self._kind.key != 'movie':
            return Layout('shows', self._rule.show).folder
        if len(self._videos) != 1:
            return ''
        return Film.of(self._rule).path(self._extension)

    @cached_property
    def _extension(self) -> str:
        """The extension of the video, in lower case."""
        return self._videos[0].rpartition('.')[2].lower()

    @cached_property
    def _free(self) -> bool:
        """Whether the library lists nothing at the new path: for a film,
        no video at the new path with any extension."""
        if self._kind.key != 'movie':
            return self.new_path not in self._taken_paths
        return _stem(self.new_path) not in self._taken_paths

    @cached_property
    def _taken_paths(self) -> set[str]:
        """The listed paths that the new path can meet: the stem of each
        video of the film folder, or each folder for a series."""
        if self._kind.key != 'movie':
            return set(self._tree.folders)
        return {_stem(path) for path in self._film_videos}

    @cached_property
    def _film_videos(self) -> list[str]:
        """The listed videos of the film folder of the rule, without the
        videos of its subfolders."""
        return [
            file.path
            for file in self._tree.listed_files.get(self.film_folder, [])
                if is_video(file.path)
        ]  # fmt: skip

    @cached_property
    def _found_questions(self) -> list[list[str]]:
        """The `_hand_question` when `_open_questions` is empty or holds
        only `_LONG_NAME`, which gives no label and no pin. Else
        `_open_questions`."""
        if (
            self._open_questions in ([], [[_LONG_NAME]])
            and self._hand_question
        ):
            return [self._hand_question]
        return self._open_questions

    @cached_property
    def _open_questions(self) -> list[list[str]]:
        """The questions of the walk, the name, the place, the videos, the
        library, the cache, the show folders, the articles, the rule, the
        label, the pins, the new path, the match, and the other
        arrivals."""
        return [
            *self._walk_questions,
            *self._name_questions,
            *self._place_questions,
            *self._side_questions,
            *self._video_questions,
            *self._held_questions,
            *self._namesake_questions,
            *self._answer_questions,
            *self._show_questions,
            *self._article_questions,
            *self._rule_questions,
            *self._label_questions,
            *self._pin_questions,
            *self._path_questions,
            *self._fit_questions,
            *self._clash_questions,
        ]

    @cached_property
    def _walk_questions(self) -> list[list[str]]:
        """The question of a walk that stops."""
        if self._walk.stop == _PARENT_LINK:
            return [
                record_fields(
                    'question: a folder above the arrival is a link: give '
                    'the real path',
                    path=self._parent_link,
                )
            ]
        if self._walk.stop:
            return [
                record_fields(
                    'question: the walk of the folder stops: give an arrival '
                    'folder',
                    stop=self._walk.stop,
                )
            ]
        return []

    @cached_property
    def _name_questions(self) -> list[list[str]]:
        """The question of a name of the path below the root that is not
        UTF-8."""
        if _SURROGATE.search(self.place):
            return [
                ['question: the folder name is not UTF-8: rename the folder']
            ]
        return []

    @cached_property
    def _place_questions(self) -> list[list[str]]:
        """The question of an arrival that is not below the root."""
        if self.place:
            return []
        return [
            record_fields(
                'question: the arrival is not below the root: give a path '
                'below it without ..',
                root=self.root,
            )
        ]

    @cached_property
    def _side_questions(self) -> list[list[str]]:
        """The question of an arrival below a side folder of a library."""
        return [
            [
                (
                    f'question: the arrival lies below {side}/: move it '
                    'out of the library folders'
                )
            ]
            for side in self._sides_above[:1]
        ]

    @cached_property
    def _sides_above(self) -> list[str]:
        """The names of library folders, such as `movies`, among the folders
        below the root above the arrival; for an arrival at the top of the
        root, its own name."""
        return [
            part
            for part in self._below[:-1] or self._below
                if part in SIDES
        ]  # fmt: skip

    @cached_property
    def _video_questions(self) -> list[list[str]]:
        """The question of a film folder without exactly 1 video."""
        if self._kind.key != 'movie' or self._walk.stop:
            return []
        if not self._videos:
            return [
                [
                    (
                        'question: no video in the folder: give a folder '
                        'with 1 video'
                    )
                ]
            ]
        if len(self._videos) > 1:
            return [
                [
                    (
                        f'question: {len(self._videos)} videos in the '
                        f'folder: {self._videos_way}'
                    )
                ]
            ]
        return []

    @property
    def _videos_way(self) -> str:
        """The way out of a film folder with 2 or more videos: only the flag
        of a series when each video name states a season."""
        names = (path.rpartition('/')[2] for path in self._videos)
        if all(ReleaseName(name).season is not None for name in names):
            return '--type series'
        return (
            'give a folder with 1 video, or --type series for a season folder'
        )

    @cached_property
    def _held_questions(self) -> list[list[str]]:
        """The questions of the replaced film folder: the count of its
        copies, each folder in it, and each file of an unknown type in it;
        then the question of each other folder that holds the film."""
        return [
            *self._count_questions,
            *self._folder_questions,
            *self._type_questions,
            *self._holder_questions,
        ]

    @cached_property
    def _count_questions(self) -> list[list[str]]:
        """The question of a replaced film folder that holds 2 or more
        copies."""
        if not self._replaced_folder or self._copy_count < 2:
            return []
        return [
            record_fields(
                f'question: the film folder holds {self._copy_count} videos: '
                '--label <word>',
                path=self._replaced_folder,
            )
        ]

    @cached_property
    def _folder_questions(self) -> list[list[str]]:
        """The question of each folder of `_inner_folders`, with the path of
        the folder."""
        return [
            record_fields(
                'question: the film folder holds another folder: '
                '--label <word>',
                path=f'{self._replaced_folder}/{name}',
            )
            for name in self._inner_folders
        ]

    @cached_property
    def _inner_folders(self) -> list[str]:
        """The folders below the replaced film folder that hold a listed file
        at any depth, as paths below it: each folder directly in the film
        folder apart from `extras`, and each folder directly in `extras`."""
        return sorted({*map(_top_folder, self._inner_paths)} - {'extras'})

    @cached_property
    def _inner_paths(self) -> list[str]:
        """The path below the replaced film folder of each folder below it
        that holds a listed file."""
        return [
            folder.removeprefix(f'{self._replaced_folder}/')
            for folder in self._tree.listed_files
                if folder.startswith(f'{self._replaced_folder}/')
        ]  # fmt: skip

    @cached_property
    def _type_questions(self) -> list[list[str]]:
        """The question of each file of `_replaced_files` of a type that
        `_known_type` does not know."""
        return [
            record_fields(
                'question: the film folder holds a file of an unknown type: '
                '--label <word>',
                path=path,
            )
            for path in self._replaced_files
                if not _known_type(path)
        ]  # fmt: skip

    @cached_property
    def _replaced_files(self) -> list[str]:
        """The path of each listed file directly in the replaced film folder
        or directly in its `extras` folder."""
        if not self._replaced_folder:
            return []
        return [
            file.path
            for below in ('', '/extras')
            for file in self._tree.listed_files.get(
                f'{self._replaced_folder}{below}', []
            )
        ]  # fmt: skip

    @cached_property
    def _holder_questions(self) -> list[list[str]]:
        """The question of each folder of `held` that the flags do not
        settle."""
        if self._kind.key != 'movie':
            return []
        return [
            record_fields(question, path=folder.path, holds=_key_text(folder))
            for folder in self.held
            for question in [self._holder_question(folder)]
                if question
        ]  # fmt: skip

    @cached_property
    def _misread_folders(self) -> list[str]:
        """The path of each folder that holds the film and needs a name by
        hand: Kodi does not read its library name whole. None when the copy
        takes the `_hand_name` of another folder."""
        if self._hand_name:
            return []
        return [
            path
            for path, name in self._held_names.items()
                if not name
            for film in [FilmFolder(self._side_folders[path], self._cache)]
                if FolderName(film.library_name(self._answer.entry)).misreading
        ]  # fmt: skip

    def _holder_question(self, folder: Folder) -> str:
        """Return the question of a folder of `held`, or an empty text when
        `--label` settles it, or `--replace` for the replaced film
        folder."""
        question = self._film_question(folder)
        if (
            question
            or 'label' in self._keys
            or folder.path == self._replaced_folder
        ):
            return question
        return 'question: the library holds the title: --label <word>'

    def _film_question(self, folder: Folder) -> str:
        """Return the question of a folder of `held` that a copy cannot join
        yet, or an empty text. A folder of another film counts only at the
        name of the rule."""
        if not self._name_form:
            return ''
        if folder.path in self._misread_folders:
            return (
                'question: the library holds the film, and Kodi does not read '
                'its library name whole: run tidy on the folder and answer '
                'its question, then run identify again'
            )
        film = FilmFolder(folder.untagged, self._cache)
        holds = film.holds(self._answer.entry)
        ident = self._answer.entry.id
        if holds is None:
            return (
                'question: the cache does not tell the film of the folder: '
                f'{self._film_pin(film)} for this film '
                f'(for another film, its id), then --id {ident}'
            )
        if holds and folder.path != self.film_folder:
            return self._name_question(folder, film)
        # The question of a cut name comes first: no film has that name yet.
        if (
            holds
            or not self._has_rule_name(folder, film)
            or self._misread_question
        ):
            return ''
        return (
            'question: another film holds the folder of this name: run tidy '
            'on the folder, and answer its question or apply its plan, then '
            'run identify again'
        )

    def _has_rule_name(self, folder: Folder, film: FilmFolder) -> bool:
        """Return whether `folder` of `film` has the name of the rule. A
        title can start with the form of an order tag: then the folder of
        the rule counts when the rest is the name of another film, or a pin
        gives the rest to another film."""
        if slug(folder.untagged) == self._name_form:
            return True
        if folder.path != self.film_folder:
            return False
        entry = self._answer.entry
        name = LibraryName(folder.untagged, 'movie', self._cache)
        return film.other_film(entry) is not None or name.is_of_other(entry)

    def _film_pin(self, film: FilmFolder) -> str:
        """Return the command that pins the `pin_name` of `film` to the film
        of the cache entry."""
        return pin_command(
            film.pin_name,
            self._answer.entry.id,
            kind='film',
            replace=self._cache.is_pinned('movie', film.pin_name),
        )

    def _name_question(self, folder: Folder, film: FilmFolder) -> str:
        """Return the question of the folder of `film` when it lacks its
        library name or its name by hand, has another year than the rule, or
        lies in a collection, or an empty text."""
        head = 'question: the library holds the film at another name: '
        videos = film_videos(folder.path, self._listed_paths)
        hand_name = film.hand_name(self._answer.entry, videos)
        name = hand_name or film.library_name(self._answer.entry)
        in_collection = folder.place.in_film
        in_place = (
            folder.untagged == (self._hand_name or name) and not in_collection
        )
        if self._joins and (in_place or 'label' in self._keys):
            return ''
        is_second = self._joins or self._hand_name not in ('', name)
        if not in_place and (is_second or self._name_taken(folder, name)):
            return f'{head}merge its 2 folders by hand'
        is_year_word = film.has_year_word(self._answer.entry)
        if folder.untagged == name:
            # Only without a year in the cache do the 2 names differ.
            if name != self._name_form:
                year = None if is_year_word else film.year
                return f'{head}{_year_way(year)}'
            if in_collection:
                return _collection_question(folder.place.top)
            return ''
        # `tidy` stops at such a folder, or asks for its year.
        if (
            in_collection
            or len(videos) > 1
            or film.year not in (None, self._answer.entry.year)
            or is_year_word
        ):
            return f'{head}rename its folder by hand to {name}'
        return f'{head}{_rename_way(folder.untagged, name)}'

    @cached_property
    def _joins(self) -> bool:
        """Whether the copy joins a folder of the library: the film folder of
        the rule."""
        return self.film_folder in self._tree.folders

    def _name_taken(self, folder: Folder, name: str) -> bool:
        """Return whether another folder beside `folder` has the library name
        `name`, apart from an order tag."""
        # `tidy` compares the slug of each other folder with the new name.
        return any(
            slug(other.untagged) == name
            for other in self._tree.sub_folders[folder.path.rpartition('/')[0]]
                if other.path != folder.path
        )  # fmt: skip

    @cached_property
    def _replaced_folder(self) -> str:
        """The film folder of the rule with `--replace` when the library
        lists a file at the new path, or an empty text."""
        return self.film_folder if self._replace and not self._free else ''

    @cached_property
    def _copy_count(self) -> int:
        """The count of the copies below the replaced film folder, as the
        `copies` field of its `node` record gives it: each subfolder counts,
        such as the folder of another film, apart from `extras/`."""
        return self._tree.folders[self._replaced_folder].copy_count

    @cached_property
    def _namesake_questions(self) -> list[list[str]]:
        """The question of each namesake that another `--type` files,
        without `--type`."""
        if self._raw_kind is not None:
            return []
        return [
            record_fields(
                f'question: {text}: --type film or --type series',
                path=folder.path,
            )
            for folder, text in self._namesakes
        ]

    @cached_property
    def _namesakes(self) -> list[tuple[Folder, str]]:
        """Each candidate of `_holdings` that another `--type` files, with
        the words of its question: a namesake below a show, and a show on
        the other side."""
        return [
            (folder, _NAMESAKES[why, folder.kind])
            for folder, why in self._holdings.candidates
                if (why, folder.kind) in _NAMESAKES
        ]  # fmt: skip

    @cached_property
    def _answer_questions(self) -> list[list[str]]:
        """The question of the answer of the cache; a namesake question
        takes the place of the question of no entry."""
        question = self._answer.question
        if not question or (
            question == _NO_ENTRY and self._namesake_questions
        ):
            return []
        return [[question]]

    @cached_property
    def _other_year_shows(self) -> list[str]:
        """The name of each folder of the title with a year that the cache
        does not know, where the arrival name gives that year or none."""
        return [
            name
            for name in self._other_shows
                if self._year in (None, FolderName(name).year)
                and ShowFolder(name, self._cache).has_unknown_year(
                    self._answer.entry
                )
        ]  # fmt: skip

    def _other_year_question(self, name: str) -> str:
        """Return the question of the folder `name` of `_other_year_shows`: a
        pin of the whole name settles the folder."""
        ident = self._answer.entry.id
        return (
            'question: the library holds a show of this title and another '
            f'year: {pin_command(name, ident, kind="tv")} for the same show '
            f'(for another show, its id), then --id {ident}'
        )

    @cached_property
    def _show_questions(self) -> list[list[str]]:
        """The question of each folder of `_unclear_shows`, or else the
        `_held_show_question` of each folder that holds the show, and the
        question of the folder of another show at the name of the rule, and of
        each folder of `_other_year_shows`; none without a name form."""
        if not self._name_form:
            return []
        if self._unclear_shows:
            return [
                record_fields(
                    self._unclear_question(name), path=f'shows/{name}'
                )
                for name in self._unclear_shows
            ]
        return [
            *(
                question
                for name, holds in self._show_folders.items()
                    if holds
                for question in [self._held_show_question(name)]
                    if question
            ),
            *(
                record_fields(
                    'question: another show holds the folder of this name: '
                    'write the rule by hand',
                    path=f'shows/{name}',
                )
                for name in self._other_shows
                    if slug(name) == self._name_form
            ),
            *(
                record_fields(
                    self._other_year_question(name), path=f'shows/{name}'
                )
                for name in self._other_year_shows
            ),
        ]  # fmt: skip

    def _held_show_question(self, name: str) -> list[str]:
        """Return the question of the folder `name` that holds the show, or
        an empty list: the `ShowFolder.name_question`, except when
        `_needs_merge`, or else the `_other_name_question` of another name
        than the rule gives."""
        question = [] if self._needs_merge else self._show_name_question(name)
        if question or name == self._name_form:
            return question
        return record_fields(
            self._other_name_question(name), path=f'shows/{name}'
        )

    def _show_name_question(self, name: str) -> list[str]:
        """Return the `ShowFolder.name_question` of the show folder
        `name`."""
        return ShowFolder(name, self._cache).name_question(
            self._answer.entry,
            self._shows_beside(name),
            film_videos(f'shows/{name}', self._listed_paths),
        )

    def _unclear_question(self, name: str) -> str:
        """Return the text of the question of the folder `name` of
        `_unclear_shows`: the question of its year word, or else a pin of
        its words. Where the words are no title of the show, the pin takes
        the whole name."""
        question = ShowFolder(name, self._cache).question
        words = FolderName(name).words
        if words not in self._answer.entry.names:
            words = slug(name)
        if question:
            return question
        ident = self._answer.entry.id
        pinned = self._cache.is_pinned('tv', words)
        return (
            'question: the cache does not tell the show of a folder of this '
            f'name: {pin_command(words, ident, replace=pinned)} for this show '
            f'(for another show, its id), then --id {ident}'
        )

    def _other_name_question(self, name: str) -> str:
        """Return the text of the question of the folder `name` that holds
        the show at another name than the rule gives: `tidy` only where it
        gives the folder another name."""
        folder = ShowFolder(name, self._cache)
        library_name = self._folder_hand_name(name) or folder.library_name(
            self._answer.entry, self._shows_beside(name)
        )
        if self._needs_merge:
            way = 'merge its 2 folders by hand'
        elif library_name != name:
            way = _rename_way(name, library_name)
        else:
            way = _year_way(folder.year)
        return f'question: the library holds the show at another name: {way}'

    @property
    def _needs_merge(self) -> bool:
        """Whether several folders hold the show, and no year in the arrival
        name tells them apart."""
        return len(self._own_years) > 1 and not self._year_tells

    @cached_property
    def _own_years(self) -> list[int | None]:
        """The year word, or None, of each folder that holds the show."""
        return [
            FolderName(name).year
            for name, holds in self._show_folders.items()
                if holds
        ]  # fmt: skip

    @cached_property
    def _year_tells(self) -> bool:
        """Whether a year in the arrival name tells the folders of the show
        apart: the cache holds no year of the show, and each folder has a
        year word of its own."""
        return (
            self._answer.entry.year is None
            and None not in self._own_years
            and len({*self._own_years}) == len(self._own_years)
        )

    @cached_property
    def _unclear_shows(self) -> list[str]:
        """The name of each folder of `_show_folders` that can hold the show
        of the cache entry or another show."""
        return [
            name
            for name, holds in self._show_folders.items()
                if holds is None
        ]  # fmt: skip

    @cached_property
    def _article_questions(self) -> list[list[str]]:
        """The question of each folder that only an English article tells
        from the title; none where a folder holds the title."""
        if not self._name_form:
            return []
        is_film = self._kind.key == 'movie'
        held = self._film_folders if is_film else self._title_folders
        if set(held.values()) - {False}:
            return []
        title_folder = FilmFolder if is_film else ShowFolder
        entry = self._answer.entry
        return [
            record_fields(self._article_question(name), path=path)
            for path, name in self._side_folders.items()
                if title_folder(name, self._cache).differs_by_article(entry)
        ]  # fmt: skip

    def _article_question(self, name: str) -> str:
        """Return the question of the folder `name` that only an article
        tells from the title: a pin of the whole name settles the folder."""
        ident = self._answer.entry.id
        kind = 'film' if self._kind.key == 'movie' else 'tv'
        return (
            'question: only an article tells a folder from this title: '
            f'{pin_command(name, ident, kind=kind)} for the same title (for '
            f'another title, its id), then --id {ident}'
        )

    @cached_property
    def _side_folders(self) -> dict[str, str]:
        """The name of each show folder, or of each film folder without its
        order tag, by its path."""
        if self._kind.key != 'movie':
            return {f'shows/{name}': name for name in self._library_shows}
        return {
            folder.path: folder.untagged
            for folder in self._tree.titles
                if folder.place.side == 'movies'
        }  # fmt: skip

    @cached_property
    def _rule_questions(self) -> list[list[str]]:
        """The question of a cache title without a name form, or of a rule
        that the catalog refuses."""
        if self._answer.entry is not None and not self._name_form:
            return [
                [
                    (
                        'question: no letter or digit in the cache title: '
                        'write the rule by hand'
                    )
                ]
            ]
        if self._refusal:
            return [
                record_fields(
                    'question: the catalog refuses the rule: change the flag',
                    refusal=self._refusal,
                )
            ]
        return []

    @cached_property
    def _label_questions(self) -> list[list[str]]:
        """The question of a `--label` with the word `sample`."""
        if holds_sample(self._keys.get('label', '')):
            return [[_SAMPLE_LABEL]]
        return []

    @cached_property
    def _hand_question(self) -> list[str]:
        """The question of a name that only a rule by hand gives, or an empty
        list: the `_misread_question` of a film, or the question of the
        `_show_title` of a show without a `_show_hand_name`. A folder that
        holds the show asks first (`_held_show_question`)."""
        if self._misread_question:
            return [self._misread_question]
        if (
            self._kind.key == 'movie'
            or self._answer.entry is None
            or self._show_hand_name
        ):
            return []
        return self._show_title.question(self._answer.entry.id)

    @cached_property
    def _misread_question(self) -> str:
        """The `misread_question` of a film; an empty text for a show,
        without a cache entry, and beside 1 of `_misread_folders`, whose
        question comes first."""
        if self._kind.key != 'movie' or self._answer.entry is None:
            return ''
        if self._misread_folders:
            return ''
        return misread_question(
            self._answer.entry, self._name_form, self._keys.get('label', '')
        )

    @cached_property
    def _pin_questions(self) -> list[list[str]]:
        """The question of a pin that gives the name of `_new_folder` to
        another title: later commands would read the new folder as that
        title."""
        if not self._is_name_of_other:
            return []
        return [
            record_fields(
                'question: a pin gives this name to another title: '
                f'{self._library_name.pin(self._answer.entry)} for the '
                'arriving title, then run identify again',
                path=self._new_folder,
            )
        ]

    @cached_property
    def _library_name(self) -> LibraryName:
        """The name of the rule."""
        return LibraryName(self._name_form, self._kind.cache, self._cache)

    @cached_property
    def _is_name_of_other(self) -> bool:
        """Whether a pin gives the name of `_new_folder` to another
        title."""
        return bool(self._new_folder) and self._library_name.is_of_other(
            self._answer.entry
        )

    @cached_property
    def _new_folder(self) -> str:
        """The folder of the rule, or an empty text without a rule or when
        `_is_name_held`."""
        if self._rule is None or self._is_name_held:
            return ''
        return self.film_folder or self._new_path

    @cached_property
    def _is_name_held(self) -> bool:
        """Whether a folder of the library has the name of the rule, with or
        without its own year. A pin of that name also tells the title of such
        a folder."""
        return any(
            self._name_form in (slug(name), FolderName(name).words)
            for name in self._side_folders.values()
        )

    @cached_property
    def _path_questions(self) -> list[list[str]]:
        """The question of a new path with a name past `NAME_LIMIT` bytes,
        and of a film path that the library lists outside a held folder,
        without `--replace`."""
        if self._long_names:
            return [[_LONG_NAME]]
        if (
            self._kind.key == 'movie'
            and self.new_path
            and not (self._free or self._held_questions or self._replace)
        ):
            return [
                record_fields(
                    'question: the new path is taken: --label <word>',
                    path=self.new_path,
                )
            ]
        return []

    @cached_property
    def _long_names(self) -> list[str]:
        """The names of the new path past `NAME_LIMIT` bytes."""
        return long_names(self.new_path)

    @cached_property
    def _fit_questions(self) -> list[list[str]]:
        """The question of a match that fits a path outside the arrival."""
        if not self._fits:
            return []
        return [
            record_fields(
                'question: the match fits a path outside the arrival: rename '
                'the arrival folder',
                fits=len(self._fits),
                path=self._fits[0],
            )
        ]

    @cached_property
    def _fits(self) -> list[str]:
        """The paths outside the arrival that the match fits, as the
        catalog searches each path."""
        return [
            path
            for path in self._outside_paths
                if self._pattern.search(path)
        ]  # fmt: skip

    @cached_property
    def _pattern(self) -> re.Pattern[str]:
        """The match of the rule, compiled as the catalog compiles it."""
        return re.compile(self._match)

    @cached_property
    def _outside_paths(self) -> list[str]:
        """Each listed path that is not a path of the arrival, then the
        paths of each other arrival of the call, as a match meets them."""
        return [
            *(
                path
                for path in self._listed_paths
                    if path not in self._own_paths
            ),
            *(path for peer in self._peers for path in peer.paths),
        ]  # fmt: skip

    @cached_property
    def _listed_paths(self) -> list[str]:
        """Each folder and each listed file of the library, as a match
        meets them."""
        return [
            *(f'{path}/' for path in self._tree.folders),
            *(
                file.path
                for files in self._tree.listed_files.values()
                for file in files
            ),
        ]  # fmt: skip

    @cached_property
    def _own_paths(self) -> set[str]:
        """The listed paths of the arrival: each listed file that the walk
        of the arrival lists with an equal size, and each folder above it."""
        return {
            *self._own_files,
            *(
                f'{folder}/'
                for path in self._own_files
                for folder in PurePosixPath(path).parents[:-1]
            ),
        }  # fmt: skip

    @cached_property
    def _own_files(self) -> list[str]:
        """Each listed file that the walk of the arrival lists below the
        root with an equal size."""
        return [
            file.path
            for files in self._tree.listed_files.values()
            for file in files
                if file in self._walked
        ]  # fmt: skip

    @cached_property
    def _walked(self) -> set[ListedFile]:
        """The path below the root and the size of each file of the walk."""
        return {
            ListedFile(f'{self.place}/{path}', size)
            for path, size in zip(self._walk.files, self._walk.sizes)
        }

    @cached_property
    def _peers(self) -> list['Identity']:
        """The identities of the other arrival folders of the call."""
        return [peer for peer in self._call if peer is not self]

    @cached_property
    def paths(self) -> list[str]:
        """The path of the folder below the root with a closing slash, then
        the path of each file of its walk, as the match of another arrival
        meets them; none for a folder that is not below the root."""
        if not self.place:
            return []
        return [
            f'{self.place}/',
            *(f'{self.place}/{file}' for file in self._walk.files),
        ]

    @cached_property
    def _clash_questions(self) -> list[list[str]]:
        """The question of a new path that another arrival of the call
        gets too."""
        if not self.new_path or self.new_path not in self._peer_paths:
            return []
        return [
            record_fields(
                'question: another arrival gets the path: identify 1 folder '
                'with --label <word>',
                path=self.new_path,
            )
        ]

    @cached_property
    def _peer_paths(self) -> list[str]:
        """The new path of each other arrival folder of the call."""
        return [peer.new_path for peer in self._peers]

    @cached_property
    def questions(self) -> list[list[str]]:
        """The fields of each open question of the folder. The first field
        ends with the flag or the command that settles the question; a
        field after it holds data."""
        return self._parts[1]

    @cached_property
    def table(self) -> str:
        """The `_episode_tables` of the folder, then its `_table`, or an empty
        text while a question is open. The first rule that matches a path
        decides."""
        if self.questions:
            return ''
        return '\n'.join([*self._episode_tables, self._table])

    @cached_property
    def _episode_tables(self) -> list[str]:
        """The `[[rule]]` table of each of `_episode_videos` as TOML text."""
        return [
            rule_table(path, self._episode_keys(path), '')
            for path in self._episode_videos
        ]

    def _episode_keys(self, path: str) -> str:
        """Return the `EpisodeRules.keys` of the video `path`."""
        title = self._video_title(path)
        label = self._label(path, title)
        return self._episode_rules.keys(path, title, label)

    def _label(self, path: str, title: str | None) -> str:
        """Return the label of the rule of the video `path` with `title`: the
        `--label`, then the `EpisodeRules.label` of its name. A `--label` with
        a 3D part stands alone, because a name takes 1 such part."""
        label = self._episode_rules.label(path, title)
        if self._has_3d_flag or not label:
            return self._label_flag
        if not self._label_flag or label.startswith(f'{self._label_flag}.'):
            return label
        return f'{self._label_flag}.{label}'

    @cached_property
    def _label_flag(self) -> str:
        """The label that `--label` gives, or an empty text."""
        return self._keys.get('label', '')

    @cached_property
    def _has_3d_flag(self) -> bool:
        """Whether `--label` holds the word `3d`."""
        return '3d' in self._label_flag.split('.')

    def _video_title(self, path: str) -> str | None:
        """Return the title of the rule of the video `path`: its
        `EpisodeRules.title`, or None when `_is_refused` or when the name of
        the video holds a second episode code outside its range. `plan` then
        reads the words of the old name."""
        title = self._episode_rules.title(path)
        if (
            title is None
            or self._placement(path).title_holds_code
            or self._is_refused(path, title)
        ):
            return None
        return title

    def _is_refused(self, path: str, title: str) -> bool:
        """Return whether `plan` or `check` refuses `title` in the rule of the
        video `path`."""
        rules = self._episode_rules
        if self._has_3d_flag:
            case = rules.title_case(title)
        else:
            case = rules.label_case(path, title)
        return (
            bool(case)
            or holds_sample(slug(title))
            or rules.is_sub_episode(path, title)
        )

    @cached_property
    def _episode_rules(self) -> EpisodeRules:
        """The rules of `_episode_videos` under the rule of the show."""
        return EpisodeRules(
            self._answer.entry,
            show=self._rule.show,
            show_keys=key_lines(self._title_keys),
            videos=self._episode_videos,
            placement=self._placement,
            codes=self._codes,
            new_title=lambda path: self._episode_rules.title(path),
        )

    @cached_property
    def _episode_videos(self) -> list[str]:
        """The path below the root of each video of a show that states an
        episode code, outside a sample folder and `extras/`; none for a film.
        A video with the word `sample` in its name gets no rule of its
        own."""
        if self._kind.key != 'show':
            return []
        return [
            path
            for path in film_videos(self.place, self.paths)
                if self._codes(path) and not self._has_sample_name(path)
        ]  # fmt: skip

    def _codes(self, path: str) -> list[tuple[int | None, int | None]]:
        """Return the season and the number of each episode that the name of
        the video `path` states."""
        return self._placement(path).old_codes

    def _has_sample_name(self, path: str) -> bool:
        """Return whether the file name of the video `path` holds the word
        `sample`, or the title that `plan` reads in that name does."""
        return holds_sample(untitled(path, ())) or holds_sample(
            self._placement(path).title
        )

    def _placement(self, path: str) -> Placement:
        """Return the placement of the video `path` under the rule of the
        show."""
        return Placement(path, self._rule)

    @property
    def hand_note(self) -> str:
        """The `hand_note` of a show that takes the `_show_hand_name`, or an
        empty text while a question is open."""
        if (
            not self.table
            or self._kind.key == 'movie'
            or not self._show_hand_name
        ):
            return ''
        return hand_note(self._show_hand_name, self._answer.entry.title)

    @cached_property
    def symbol_note(self) -> str:
        """The `symbol_note` of the cache title of `table`, or an empty text
        while a question is open."""
        if not self.table:
            return ''
        return symbol_note(
            self._answer.entry.title, f'{self._kind.key} of the rule'
        )

    @cached_property
    def title_note(self) -> list[str]:
        """The fields of the note of `_untitled_videos`, or an empty list
        without such a video and while a question is open."""
        if not self.table or not self._untitled_videos:
            return []
        return record_fields(
            _NO_TITLE,
            videos=len(self._untitled_videos),
            path=self._untitled_videos[0],
        )

    @cached_property
    def _untitled_videos(self) -> list[str]:
        """Each of `_episode_videos` without a `_video_title`."""
        return [
            path
            for path in self._episode_videos
                if self._video_title(path) is None
        ]  # fmt: skip

    @cached_property
    def long_note(self) -> list[str]:
        """The fields of the note of `_long_videos`, or an empty list without
        such a video and while a question is open."""
        if not self.table or not self._long_videos:
            return []
        return record_fields(
            _LONG_TITLE,
            videos=len(self._long_videos),
            path=self._long_videos[0],
        )

    @cached_property
    def _long_videos(self) -> list[str]:
        """Each of `_episode_videos` whose `_video_path` holds a name of more
        than `NAME_LIMIT` bytes."""
        return [
            path
            for path in self._episode_videos
                if long_names(self._video_path(path))
        ]  # fmt: skip

    def _video_path(self, path: str) -> str:
        """Return the library path of the video `path` under its own rule."""
        title = self._video_title(path)
        rule = self._rule._replace(title=title, label=self._label(path, title))
        return self._show.path(Placement(path, rule), rule.label, '')

    @cached_property
    def _show(self) -> Show:
        """The layout of the show with the `_staged_copies`, so that an
        episode number has 3 digits beside an episode 100."""
        return Show(
            self._rule.show,
            [copy.placement for copy in self._staged_copies],
            Media(self._staged_copies),
        )

    @cached_property
    def _staged_copies(self) -> list[StagedCopy]:
        """The `_staged_copy` of each of `_episode_videos`."""
        return [self._staged_copy(path) for path in self._episode_videos]

    def _staged_copy(self, path: str) -> StagedCopy:
        """Return the staged copy of the video `path` under the rule of the
        show."""
        placement = self._placement(path)
        return StagedCopy(
            source=path,
            show=self._rule.show,
            folder=episode_folder(
                self._rule.show, placement, placement.regular_seasons
            ),
            label='',
            labelled=False,
            placement=placement,
        )

    @cached_property
    def cut_note(self) -> str:
        """The note of a film that the cache finds only without words of an
        arrival name without a year (`_drops_undated_words`), or an empty
        text while a question is open."""
        if not self.table or not self._drops_undated_words:
            return ''
        name, entry = self._names[-1], self._answer.entry
        return (
            f'note: the arrival name {slug(name)} holds more words than the '
            f'title of the film {quoted(entry.title)}{year_words(entry)}, '
            'which identify takes for it: for another film, look up that film '
            "and hand over the answer with 'lookup take', then pin the whole "
            f'name with {quoted(pin_command(name, kind="film"))}, then run '
            'identify again'
        )

    @property
    def _drops_undated_words(self) -> bool:
        """Whether Kodi cuts words of a film name without a year, and no film
        has the title with these words. An `--id` tells the film."""
        return (
            self._kind.key == 'movie'
            and self._year is None
            and 'tmdb' not in self._keys
            and self._names != self._kept_names
            and self._whole_answer.question == _NO_ENTRY
        )

    @cached_property
    def replaced(self) -> str:
        """The film folder that the add replaces, or an empty text while a
        question is open."""
        if self.questions:
            return ''
        return self._replaced_folder


class _Walk(NamedTuple):
    """The listed files and the skip lines of the walk of a folder, the stop
    of the walk or an empty text, and the size of each listed file."""

    files: list[str]
    skipped: list[str]
    stop: str
    sizes: tuple[int, ...] = ()


class _Answer(NamedTuple):
    """The records of the cache on a title, its entry or None, and the
    question that the answer opens or an empty text."""

    records: list[list[str]]
    entry: Entry | None
    question: str


def _fields(lines: list[str]) -> list[list[str]]:
    """Return the fields of each tab-separated record of `lines`."""
    return [line.split('\t') for line in lines]


def _miss_question(lines: list[str]) -> str:
    """Return the question of the lines of a miss: no entry, or 2 or more
    candidates."""
    if lines[0].startswith('miss:'):
        return _NO_ENTRY
    return f'question: {len(lines)} cache entries: --id <id>'


def _stem(path: str) -> str:
    """Return `path` without the extension of a video, and any other path
    as it is."""
    return path.rpartition('.')[0] if is_video(path) else path


def _top_folder(path: str) -> str:
    """Return the first part of a path below a film folder, or its first 2
    parts when the first part is `extras`."""
    parts = path.split('/')
    return '/'.join(parts[: 2 if parts[0] == 'extras' else 1])


def _known_type(path: str) -> bool:
    """Return whether a listed file has a type that a film folder holds by
    rule: a video, a subtitle, a `.jpg` or `.png` image, an `.nfo` file, or
    `INFO.yaml`."""
    file = PurePosixPath(path)
    extension = file.suffix.lower().removeprefix('.')
    return (
        is_video(path)
        or extension in SUBTITLES | IMAGES
        or extension == 'nfo'
        or file.name == 'INFO.yaml'
    )


def _collection_question(name: str) -> str:
    """Return the question of a film with its library name in the collection
    folder `name`."""
    head = 'question: the library holds the film in a collection: '
    if slug(name) != name:
        return (
            f'{head}rename the collection folder by hand to dotted words of '
            'a-z and 0-9'
        )
    return (
        f'{head}give the --custom-collection of its path, and the --order '
        'where its name has one'
    )


def _key_text(folder: Folder) -> str:
    """Return the name and the year of a library folder, joined by a
    space."""
    return ' '.join(str(part) for part in folder.key if part is not None)


def _year_way(year: int | None) -> str:
    """Return the step that gives the arrival name the year `year` of a held
    folder, or none."""
    if year is None:
        return 'leave the year out of the arrival name'
    return 'give the arrival name the year of the folder'


def _rename_way(held: str, name: str) -> str:
    """Return the step that gives the folder of the name `held` its library
    name `name`."""
    # `tidy` does not rename a folder when only the letter case differs.
    if held.casefold() == name.casefold():
        return f'rename its folder by hand to {name}'
    return 'run tidy on it first'

"""The cache of TMDb facts: one checked JSON file per show or film."""

import re
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import (
    UTC,
    date,
    datetime,
    timedelta,
)
from errno import ELOOP, ENOENT, ENOTDIR
from functools import cached_property
from json import (
    dumps,
    loads,
)
from os import (
    O_CLOEXEC,
    O_DIRECTORY,
    O_NOFOLLOW,
    O_RDONLY,
    close,
    environ,
    fchmod,
    unlink,
)
from os import open as os_open
from os.path import isabs, realpath
from pathlib import Path
from typing import Any

from .apply import counted
from .controls import (
    escaped,
)
from .files import (
    BadFile,
    read_whole,
)
from .names import (
    NAME,
    TMDB_IDS,
    joined,
    slug,
)
from .records import (
    record,
)
from .wholefile import (
    BadMember,
    shown,
    write_whole,
)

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
_FOLDER_FLAGS = O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC
_FIRST_TIME = '2000-01-01T00:00:00Z'
# The characters that a text of an entry never holds, by a fixed list that
# no Unicode version changes: the C0 and C1 controls, the surrogates, the
# line and paragraph separators, the controls of text direction, and the
# private-use ranges.
_REFUSED = re.compile(
    r'[\x00-\x1f\x7f-\x9f\ud800-\udfff\u2028\u2029\u202a-\u202e'
    r'\u2066-\u2069\ue000-\uf8ff\U000f0000-\U000ffffd\U00100000-\U0010fffd]'
)
_MOST_DAYS = 180
_ENTRY_NAME = re.compile(r'[1-9][0-9]*\.json')
_PIN_FILE = 'pins.json'
_PINS = 'pin file'
_MOST_PIN_BYTES = 1024 * 1024
_NO_FILE = (ENOENT, ENOTDIR, ELOOP)
_PIN_KEY = re.compile(rf'(?:tv|movie):{NAME.pattern}')
_PIN_FORM = (
    'a JSON object of keys tv:<name form> or movie:<name form>, each with '
    'an id from 1 to 999999999'
)
# A placeholder that a database gives in place of a title, in folded
# letters.
_PLACEHOLDER = re.compile(r'episode\s+[0-9]+')
_DAY = '%Y-%m-%d'
_TIME = '%Y-%m-%dT%H:%M:%SZ'
_MOST_SEASONS = 500
# An answer names the page of the show and the page of each season.
_MOST_PAGES = 1 + _MOST_SEASONS
# The rule of a member: whether the entry form requires the member, and the
# rule of its value. A value rule is a range of whole numbers, a tuple of
# the allowed values, `date` or `datetime` for a text in that form, `dict`
# for an object, a dict of member rules for an object of these members, a
# list of the rule of each item, the fewest items and the most items, or
# the start of a text: '' allows each text.
_EPISODE = {
    'number': (True, range(1, 10000)),
    'title': (False, ''),
    'air_date': (False, date),
    'runtime': (False, range(1, 1000)),
}
_SEASON = {
    'number': (True, range(1000)),
    'name': (False, ''),
    'episodes': (True, [_EPISODE, 0, 5000]),
}
_FACTS = {
    'tv': {
        'title': (True, ''),
        'original_title': (False, ''),
        'year': (False, range(1870, 2200)),
        'seasons': (True, [_SEASON, 1, _MOST_SEASONS]),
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
    'id': (True, TMDB_IDS),
    'language': (True, ('en-US',)),
    'fetched': (True, datetime),
    'feeder': (True, ('website',)),
    'pages': (True, ['https://www.themoviedb.org/', 1, _MOST_PAGES]),
    'facts': (True, dict),
}


class Cache:
    """The cache folder of TMDb facts: the entry of each show at
    `<folder>/tv/<id>.json`, and of each film at `<folder>/movie/<id>.json`.

    The cache never follows a symbolic link inside its folder. `skipped`
    holds a `skipped:` line per file of an entry name that does not load.
    `pinned` holds the `pin` record of a name that a pin answers.
    """

    def __init__(
        self, folder: Path, now: datetime, parents: tuple[Path, ...] = ()
    ) -> None:
        self._folder = folder
        self._now = now
        self._parents = parents
        self.skipped: list[str] = []
        self.pinned: list[str] = []

    @classmethod
    def default(cls, now: datetime) -> 'Cache':
        """Open the cache folder `~/.cache/video-library/tmdb` in the home
        folder of the user who runs the tool. A write makes each folder of
        that path that does not exist with mode 700.

        Parameters
        ----------
        now
            The current time, for the age rule of an entry.

        Returns
        -------
        Cache
            The cache of the default folder.

        Raises
        ------
        RuntimeError
            No home folder resolves, or `HOME` holds an empty or relative
            path.
        """
        home = environ.get('HOME')
        if home is not None and not isabs(home):
            raise RuntimeError(f'HOME holds no absolute path: {home!r}')
        tool_folder = Path.home() / '.cache' / 'video-library'
        return cls(
            tool_folder / 'tmdb',
            now,
            parents=(tool_folder.parent, tool_folder),
        )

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
        entry = Entry(answer, _ANSWER)
        if entry.fetched > self._now:
            raise ValueError(
                f'bad {_ANSWER} {escaped(str(answer))}: member fetched: '
                f'{entry.fetched:{_TIME}} lies after the clock; the time of '
                'the read, in UTC'
            )
        if self._expired(entry):
            raise ValueError(
                f'bad {_ANSWER} {escaped(str(answer))}: member fetched: '
                f'{entry.fetched:{_TIME}} expired on {entry.expiry:{_DAY}}; '
                'an answer of a read in the last 180 days'
            )
        folder = self._kind_folder(entry.kind)
        lines = [f'taken: {entry.summary}']
        try:
            stored = self._stored(entry.kind, entry.id)
        except FileNotFoundError:
            pass
        except _BadEntry as bad:
            lines.append(
                f'replaced: {entry.kind}/{entry.id}.json: {bad.reason}'
            )
        else:
            if entry.fetched < stored.fetched:
                raise ValueError(
                    f'bad {_ANSWER} {escaped(str(answer))}: member fetched: '
                    f'{entry.fetched:{_TIME}} lies before '
                    f'{stored.fetched:{_TIME}} of the stored entry; an '
                    'answer of a newer read'
                )
            if not replace and _renamed(entry.title, stored.title):
                raise ValueError(
                    f'bad {_ANSWER} {escaped(str(answer))}: title '
                    f'{shown(dumps(entry.title))} differs from '
                    f'{shown(dumps(stored.title))} of the stored entry; give '
                    '--replace to store it'
                )
        if len(entry.data) > _MOST_BYTES:
            raise ValueError(
                f'bad {_ANSWER} {escaped(str(answer))}: entry of '
                f'{len(entry.data)} bytes; an entry of at most {_MOST_BYTES} '
                'bytes'
            )
        self._make(self._folder, folder)
        write_whole(
            folder / f'{entry.id}.json',
            entry.data,
            _STORED,
            mode=_FILE_MODE,
            flags=O_NOFOLLOW,
        )
        return lines

    def read(self, kind: str, ident: int, season: int | None) -> list[str]:
        """Return the records of the entry of the title of `kind` and
        `ident`: the title and its seasons, the episodes of the season
        `season`, or the film.

        Raises
        ------
        Miss
            The cache holds no entry of the title.
            Or its entry is more than 180 days old.
        OSError
            The entry cannot be read.
        ValueError
            The entry breaks the entry form or names another title, its
            folder is a symbolic link, or the show holds no season
            `season`.
        """
        entry = self.entry(kind, ident)
        if season is None:
            return entry.lines
        return entry.episode_lines(season)

    def entry(self, kind: str, ident: int) -> 'Entry':
        """Return the entry of the title of `kind` and `ident`.

        Raises
        ------
        Miss
            The cache holds no entry of the title.
            Or its entry is more than 180 days old.
        OSError
            The entry cannot be read.
        ValueError
            The entry breaks the entry form or names another title, or
            its folder is a symbolic link.
        """
        try:
            entry = self._stored(kind, ident)
        except FileNotFoundError as error:
            raise Miss(
                f'miss: {kind} {ident}; hand over the website answer with '
                "'lookup take'"
            ) from error
        except _BadEntry as bad:
            raise ValueError(
                f"{bad}; hand over a new website answer with 'lookup take'"
            ) from bad
        if self._expired(entry):
            raise Miss(
                f'miss: {kind} {ident} expired on '
                f'{entry.expiry.strftime(_DAY)}; hand over a new website '
                "answer with 'lookup take'"
            )
        return entry

    def find(self, kind: str, name: str, year: int | None) -> int:
        """Return the id of the pin of `kind` and the slug of `name`, or
        else of the one entry of `kind` that is not expired and whose title
        or original title has the slug of `name`, of the year `year` when
        given. An entry that does not load is skipped. A pin adds its `pin`
        record to `pinned`.

        Raises
        ------
        Miss
            No entry matches, or more than one: then the miss holds 1
            `candidate` record per match. A miss on expired matches only
            names the last expiry, and is `Expired`. A miss is `Absent`
            when no entry of the name lacks a year and each entry loads.
        OSError
            The folder of `kind` cannot be read.
        ValueError
            The folder of `kind` is a symbolic link, the pin file cannot be
            read or breaks its form, or, as `OtherYear`, the pinned entry
            states another year than `year`.
        """
        wanted = slug(name)
        pinned = self._pins.ids.get(f'{kind}:{wanted}')
        if pinned is not None:
            if year is not None:
                with suppress(OSError, _BadEntry):
                    stated = self._stored(kind, pinned).year
                    if stated not in (None, year):
                        shown = 'film' if kind == 'movie' else kind
                        remove = pin_command(wanted, kind=shown, remove=True)
                        raise OtherYear(
                            f'pin {kind}:{wanted} holds id {pinned} of year '
                            f'{stated}, not {year}; remove the pin with '
                            f"'{remove}'"
                        )
            self.pinned.append(
                record('pin', kind=kind, name=wanted, id=pinned)
            )
            return pinned
        skips = len(self.skipped)
        named = [
            entry
            for entry in self._entries(kind)
                if wanted in entry.names
        ]  # fmt: skip
        found = [entry for entry in named if year in (None, entry.year)]
        fresh = [
            entry
            for entry in found
                if not self._expired(entry)
        ]  # fmt: skip
        if found and not fresh:
            last = max(entry.expiry for entry in found)
            raise Expired(
                f'miss: {kind} {name!r} expired on {last:{_DAY}}; hand over '
                "a new website answer with 'lookup take'"
            )
        if not fresh:
            # An entry that does not load can hold each title.
            doubt = len(self.skipped) > skips or any(
                entry.year is None for entry in named
            )
            raise (Miss if doubt else Absent)(
                f'miss: {kind} {name!r}; hand over the website answer with '
                "'lookup take'"
            )
        if len(fresh) > 1:
            raise Miss(*(entry.candidate for entry in fresh))
        return fresh[0].id

    def named(self, kind: str, name: str) -> list['Entry']:
        """Return each entry of `kind` that is not expired and has the
        `joined` form of `name`. An entry that does not load is skipped.

        Raises
        ------
        OSError
            The folder of `kind` cannot be read.
        ValueError
            The folder of `kind` is a symbolic link.
        """
        wanted = joined(name)
        return [
            entry
            for entry in self._entries(kind)
                if wanted in entry.joined_names
                and not self._expired(entry)
        ]  # fmt: skip

    def pin(
        self, kind: str, name: str, ident: int, replace: bool
    ) -> list[str]:
        """Pin the name `name` of `kind` to the TMDb id `ident` in the pin
        file, and make the cache folder with mode 700. A pin does not need
        an entry of the title.

        Parameters
        ----------
        kind
            `tv` or `movie`.
        name
            A name of the show or the film, such as the name of its library
            folder.
        ident
            The TMDb id of the title.
        replace
            Whether the pin may replace another id of the name.

        Returns
        -------
        list[str]
            The `pinned` record: the kind, the name form, the id, and the
            replaced id when the name held another id.

        Raises
        ------
        OSError
            The pin file or the cache folder cannot be written.
        ValueError
            The name form of `name` is empty, `ident` lies outside 1 to
            999999999, the pin file cannot be read, breaks its form, or
            would hold more than 1 MiB, or the name holds another id and
            `replace` is false.
        """
        form = _name_form(name)
        key = f'{kind}:{form}'
        if ident not in TMDB_IDS:
            raise ValueError(f'id {ident}; {_form(TMDB_IDS)}')
        ids = self._pins.ids
        old = ids.get(key, ident)
        if old != ident and not replace:
            raise ValueError(
                f'pin {key} holds id {old}, not {ident}; compare both ids, '
                'then give --replace to pin the new id'
            )
        self._make(self._folder)
        self._pins.write({**ids, key: ident})
        replaced = None if old == ident else old
        return [
            record('pinned', kind=kind, name=form, id=ident, replaced=replaced)
        ]

    def is_pinned(self, kind: str, name: str) -> bool:
        """Return whether a pin of `kind` holds the slug of `name`. Raises
        ValueError as `pin_names` does."""
        return f'{kind}:{slug(name)}' in self._pins.ids

    def pin_names(self, kind: str, ident: int) -> list[str]:
        """Return the name form of each pin of `kind` to the id `ident`, in
        the order of the names.

        Parameters
        ----------
        kind
            `tv` or `movie`.
        ident
            The TMDb id of the title.

        Returns
        -------
        list[str]
            The name forms.

        Raises
        ------
        ValueError
            The pin file cannot be read or breaks its form.
        """
        return self._pins.names(kind, ident)

    def unpin(self, kind: str, name: str) -> list[str]:
        """Remove the pin of the name `name` of `kind` from the pin file.

        Returns
        -------
        list[str]
            The `unpinned` record: the kind, the name form, and the id.

        Raises
        ------
        OSError
            The pin file cannot be written.
        ValueError
            The name form of `name` is empty, the pin file cannot be read
            or breaks its form, or the name holds no pin.
        """
        form = _name_form(name)
        key = f'{kind}:{form}'
        ids = self._pins.ids
        if key not in ids:
            raise ValueError(f'no pin {key}; the name of a pin')
        self._pins.write(
            {each: ident for each, ident in ids.items() if each != key}
        )
        return [record('unpinned', kind=kind, name=form, id=ids[key])]

    def prune(self, real: bool) -> list[str]:
        """Return the record of each entry past its date, and with `real`
        remove the file of each such entry after each record is built. A
        file that does not load or cannot be removed gets its `skipped:`
        line and stays, without a record, and the pin file stays.

        Parameters
        ----------
        real
            Whether to remove the files.

        Returns
        -------
        list[str]
            An `expired` record per entry past its date, or a `removed`
            record with `real`: the kind, the id, the expiry day, and the
            name form of each pin of the id; each pin stays.

        Raises
        ------
        OSError
            A folder cannot be read.
        ValueError
            A folder of a kind is a symbolic link, or the pin file cannot
            be read or breaks its form.
        """
        expired = [
            (kind, entry)
            for kind in _FACTS
            for entry in self._entries(kind)
                if self._expired(entry)
        ]  # fmt: skip
        head = 'removed' if real else 'expired'
        lines = [
            self._pruned_record(head, kind, entry) for kind, entry in expired
        ]
        if not real:
            return lines
        removed = []
        for line, (kind, entry) in zip(lines, expired, strict=True):
            try:
                self._remove(kind, entry.id)
            except OSError as error:
                self.skipped.append(
                    f'skipped: {kind}/{entry.id}.json: {error.strerror}; a '
                    'file that the tool can remove'
                )
            else:
                removed.append(line)
        return removed

    def _kind_folder(self, kind: str) -> Path:
        """Return the folder of the entries of `kind`.

        Raises
        ------
        ValueError
            The folder is a symbolic link.
        """
        folder = self._folder / kind
        if folder.is_symlink():
            raise ValueError(
                f'cache folder {escaped(str(folder))} is a symbolic link; '
                'a folder that lookup take makes'
            )
        return folder

    @cached_property
    def _root(self) -> Path:
        """The cache folder with each link of its path resolved, 1 time, so
        that each rule against a link applies below it."""
        return Path(realpath(self._folder))

    def _make(self, *folders: Path) -> None:
        """Make each parent folder of the default path, then each folder of
        `folders`, that does not exist, and set mode 700 on each folder that
        it makes, by a descriptor that refuses a symbolic link. A folder that
        exists keeps its mode.

        Raises
        ------
        OSError
            A folder is a symbolic link, or it cannot be made or changed.
        ValueError
            The cache folder has no parent folder.
        """
        try:
            for folder in (*self._parents, *folders):
                with suppress(FileExistsError):
                    folder.mkdir(_FOLDER_MODE)
                    with _opened(folder) as descriptor:
                        fchmod(descriptor, _FOLDER_MODE)
        except FileNotFoundError as error:
            raise ValueError(
                f'cache folder {escaped(str(self._folder))} has no parent '
                'folder; make its parent folder first, or give another '
                '--cache'
            ) from error

    @cached_property
    def _pins(self) -> 'Pins':
        """The pin file of the cache, below the resolved cache folder."""
        return Pins(self._root / _PIN_FILE)

    def _pruned_record(self, head: str, kind: str, entry: 'Entry') -> str:
        """Return the record `head` of the entry `entry` of `kind`, with the
        name form of each pin of its id. Raises as `prune` does."""
        names = self._pins.names(kind, entry.id)
        return record(
            head,
            kind=kind,
            id=entry.id,
            expiry=f'{entry.expiry:{_DAY}}',
            pin=','.join(names) or None,
        )

    def _remove(self, kind: str, ident: int) -> None:
        """Remove the entry file of `kind` and `ident` by a descriptor of
        its folder below the resolved cache folder, which refuses a
        symbolic link."""
        with _opened(self._root / kind) as folder:
            unlink(f'{ident}.json', dir_fd=folder)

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
        path = self._kind_folder(kind) / f'{ident}.json'
        entry = Entry(path, _STORED)
        head = f'bad {_STORED} {escaped(str(path))}'
        if (entry.kind, entry.id) != (kind, ident):
            raise _BadEntry(
                head,
                f'holds {entry.kind} {entry.id}; the entry of {kind} {ident} '
                'only',
            )
        if entry.fetched > self._now:
            raise _BadEntry(
                head,
                f'member fetched: {entry.fetched:{_TIME}} lies after the '
                'clock; the time of the read, in UTC',
            )
        return entry

    def _entries(self, kind: str) -> Iterator['Entry']:
        """Yield the entry of each file of `kind` that has the name
        of an entry, in the order of the file names. Add a `skipped:`
        line to `skipped` for an entry that does not load. Raises as
        `_stored` does."""
        folder = self._kind_folder(kind)
        paths = sorted(folder.iterdir()) if folder.is_dir() else []
        for path in paths:
            if _ENTRY_NAME.fullmatch(path.name):
                try:
                    entry = self._stored(kind, int(path.stem))
                except _BadEntry as bad:
                    self.skipped.append(
                        f'skipped: {kind}/{path.name}: {bad.reason}'
                    )
                    continue
                yield entry

    def _expired(self, entry: 'Entry') -> bool:
        """Return whether `entry` is more than 180 days old by the clock."""
        return self._now - entry.fetched > timedelta(days=_MOST_DAYS)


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
        return self._document['kind']

    @cached_property
    def _document(self) -> dict[str, Any]:
        """The parsed document when it meets the entry form. Raises as
        `kind` does."""
        if self._problem is not None:
            raise _BadEntry(self._head, self._problem)
        return self._parsed

    @property
    def _problem(self) -> str | None:
        """The stop text of the first part of the document that breaks the
        entry form, or None: the members first, then the facts of its kind.
        Raises as `_parsed` does."""
        if type(self._parsed) is not dict:
            return f'not a JSON object; an object with {", ".join(_ENTRY)}'
        return (
            next(_object_problems(self._parsed, _ENTRY, ''), None)
            or self._facts_problem
        )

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
        if _depth(self._text) > _MOST_DEPTH:
            raise _BadEntry(
                self._head,
                f'more than {_MOST_DEPTH} levels of objects and lists; a JSON '
                'object of the entry form',
            )
        try:
            return loads(self._text, object_pairs_hook=_members)
        except BadMember as error:
            raise _BadEntry(self._head, str(error)) from error
        except (ValueError, RecursionError) as error:
            raise _BadEntry(
                self._head,
                f'not JSON: {error}; a JSON object of the entry form',
            ) from error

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
        if self._path.is_symlink():
            raise _BadEntry(self._head, 'a symbolic link; a regular file')
        try:
            return read_whole(
                self._path, _MOST_BYTES, self._noun, flags=O_NOFOLLOW
            ).decode()
        except BadFile as error:
            raise _BadEntry(self._head, str(error)) from error
        except FileNotFoundError:
            raise
        except OSError as error:
            raise _BadEntry(
                self._head, f'{error.strerror}; a file that the tool can read'
            ) from error
        except UnicodeError as error:
            raise _BadEntry(
                self._head,
                f'not UTF-8: {error}; a JSON object of the entry form',
            ) from error

    @property
    def _head(self) -> str:
        """The start of a stop line on the file."""
        return f'bad {self._noun} {escaped(str(self._path))}'

    @property
    def _facts_problem(self) -> str | None:
        """The stop text of the first part of the facts that breaks the
        rules of the facts of its kind, or None."""
        return next(
            _object_problems(
                self._parsed['facts'], self._facts_rules, 'facts'
            ),
            None,
        )

    @property
    def _facts_rules(self) -> dict[str, Any]:
        """The member rules of the facts of the kind of the document."""
        return _FACTS[self._parsed['kind']]

    @property
    def id(self) -> int:
        """The TMDb id of the title. Raises as `kind` does."""
        return self._document['id']

    @property
    def title(self) -> str:
        """The title of the show or the film. Raises as `kind` does."""
        return self._facts['title']

    @property
    def fetched(self) -> datetime:
        """The time of the read of the TMDb pages. Raises as `kind` does."""
        return datetime.strptime(self._document['fetched'], _TIME).replace(
            tzinfo=UTC
        )

    @property
    def data(self) -> bytes:
        """The bytes of the entry as the cache stores it: compact JSON text
        in UTF-8, the members in document order, and one line feed at the
        end. Raises as `kind` does."""
        return (
            dumps(self._document, ensure_ascii=False, separators=(',', ':'))
            + '\n'
        ).encode()

    @property
    def summary(self) -> str:
        """The kind and the id of the title, and for a show the counts of
        its seasons and episodes. Raises as `kind` does."""
        if self.kind == 'movie':
            return f'movie {self.id}'
        return (
            f'tv {self.id}, {counted(self._season_count, "season")}, '
            f'{counted(self._episode_count, "episode")}'
        )

    @property
    def _season_count(self) -> int:
        """The count of the seasons of a show, season 0 included."""
        return len(self._facts['seasons'])

    @property
    def _facts(self) -> dict[str, Any]:
        """The facts of the title. Raises as `kind` does."""
        return self._document['facts']

    @property
    def _episode_count(self) -> int:
        """The count of the episodes of a show, in all its seasons."""
        return sum(
            len(season['episodes']) for season in self._facts['seasons']
        )

    @property
    def lines(self) -> list[str]:
        """The records of the title and of each of its seasons, or the
        record of the film. Raises as `kind` does."""
        if self.kind == 'movie':
            return [self._film_record]
        return [
            self._title_record,
            *map(_season_record, self._facts['seasons']),
        ]

    @property
    def _film_record(self) -> str:
        """The record of the film."""
        return record(
            'film',
            id=self.id,
            title=self._facts['title'],
            original_title=self._facts.get('original_title'),
            year=self._facts.get('year'),
            runtime=self._facts.get('runtime'),
            fetched=self._document['fetched'],
        )

    @property
    def _title_record(self) -> str:
        """The record of the title of the show."""
        return record(
            'title',
            id=self.id,
            title=self._facts['title'],
            original_title=self._facts.get('original_title'),
            year=self._facts.get('year'),
            fetched=self._document['fetched'],
        )

    @property
    def regular_seasons(self) -> int:
        """The count of the seasons of a show, season 0 not counted. Raises
        as `kind` does."""
        return sum(
            1
            for season in self._facts['seasons']
                if season['number'] > 0
        )  # fmt: skip

    @property
    def episodes(self) -> dict[tuple[int, int], str]:
        """The title of each episode of a show by its season number and its
        episode number, an empty title for an episode without one or with
        a placeholder. Raises as `kind` does."""
        return {
            (season['number'], episode['number']): _real_title(
                episode.get('title') or ''
            )
            for season in self._facts['seasons']
            for episode in season['episodes']
        }  # fmt: skip

    def episode_lines(self, season: int) -> list[str]:
        """Return the record of each episode of the season `season` of the
        show.

        Raises
        ------
        OSError
            The file cannot be read.
        ValueError
            The file breaks the entry form, or the show holds no season
            `season`.
        """
        for each in self._facts['seasons']:
            if each['number'] == season:
                return [
                    _episode_record(season, episode)
                    for episode in each['episodes']
                ]
        raise ValueError(
            f'{self.kind} {self.id} holds no season {season}; run lookup '
            'show without --season for its seasons'
        )

    @property
    def expiry(self) -> datetime:
        """The time from which the entry is too old to print: 180 days after
        its read. Raises as `kind` does."""
        return self.fetched + timedelta(days=_MOST_DAYS)

    @property
    def names(self) -> set[str]:
        """The slugs of the title and of the original title, without an
        empty slug. Raises as `kind` does."""
        return {slug(title) for title in self._titles} - {''}

    @property
    def joined_names(self) -> set[str]:
        """The `joined` form of each title of `names`. Raises as `kind`
        does."""
        return {joined(title) for title in self._titles} - {''}

    @property
    def _titles(self) -> tuple[str, str]:
        """The title and the original title, or an empty text."""
        return (self._facts['title'], self._facts.get('original_title', ''))

    @property
    def year(self) -> int | None:
        """The first-air year of the show or the release year of the film,
        or None. Raises as `kind` does."""
        return self._facts.get('year')

    @property
    def candidate(self) -> str:
        """The `candidate` record of the title. Raises as `kind` does."""
        return record(
            'candidate', id=self.id, title=self._facts['title'], year=self.year
        )


class Pins:
    """The pin file of a cache: a JSON object of the key `<kind>:<name
    form>` of each pinned name with its TMDb id, and no other text.

    The file is untrusted text, so each key and each id passes a check.
    """

    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def ids(self) -> dict[str, int]:
        """The id of each key, or no key when the pin file or its folder
        does not exist or loops.

        Raises
        ------
        ValueError
            The file cannot be read, is a symbolic link or not regular,
            holds more than 1 MiB, or is not a JSON object of keys and ids.
        """
        try:
            ids = self._parsed
        except OSError as error:
            if error.errno in _NO_FILE:
                return {}
            raise ValueError(
                f'{self._head}: {error.strerror}; a file that the tool can '
                'read'
            ) from error
        if type(ids) is not dict:
            raise ValueError(f'{self._head}: {_shown_value(ids)}; {_PIN_FORM}')
        for key, ident in ids.items():
            if not (_PIN_KEY.fullmatch(key) and _fits(ident, TMDB_IDS)):
                raise ValueError(
                    f'{self._head}: member {shown(dumps(key))}: '
                    f'{_shown_value(ident)}; {_PIN_FORM}'
                )
        return ids

    def names(self, kind: str, ident: int) -> list[str]:
        """Return the name form of each pin of `kind` to the id `ident`, in
        the order of the keys. Raises as `ids` does."""
        return [
            key.partition(':')[2]
            for key, pinned in sorted(self.ids.items())
                if key.startswith(f'{kind}:') and pinned == ident
        ]  # fmt: skip

    @property
    def _parsed(self) -> Any:
        """The JSON text of the file. Raises as `ids` does, and
        FileNotFoundError without the file."""
        if self._path.is_symlink():
            raise ValueError(f'{self._head}: a symbolic link; a regular file')
        try:
            data = read_whole(
                self._path, _MOST_PIN_BYTES, _PINS, flags=O_NOFOLLOW
            )
            return loads(data, object_pairs_hook=_members)
        except (BadFile, BadMember) as error:
            raise ValueError(f'{self._head}: {error}') from error
        except (ValueError, RecursionError) as error:
            raise ValueError(
                f'{self._head}: not JSON: {error}; {_PIN_FORM}'
            ) from error

    @property
    def _head(self) -> str:
        """The start of a stop line on the file."""
        return f'bad {_PINS} {escaped(str(self._path))}'

    def write(self, ids: dict[str, int]) -> None:
        """Write the id of each key of `ids` to the pin file, in the order
        of the keys, with mode 600.

        Raises
        ------
        OSError
            The file cannot be written.
        ValueError
            The text holds more than 1 MiB, the most that a read takes.
        """
        text = dumps(ids, sort_keys=True, separators=(',', ':'))
        data = f'{text}\n'.encode()
        if len(data) > _MOST_PIN_BYTES:
            raise ValueError(
                f'{_PINS} {escaped(str(self._path))} of {len(data)} bytes; a '
                f'{_PINS} of at most {_MOST_PIN_BYTES} bytes: remove a pin '
                'first'
            )
        write_whole(
            self._path,
            data,
            _PINS,
            mode=_FILE_MODE,
            flags=O_NOFOLLOW,
        )


def pin_command(
    name: str | None,
    ident: int | str = '<id>',
    kind: str = 'tv',
    *,
    replace: bool = False,
    remove: bool = False,
) -> str:
    """Return the `lookup pin` command of the title `name` of the kind `kind`,
    `tv` or `film`, and the TMDb id `ident`; without an id, `<id>` stands for
    the id to give. For the name None, `<show>` or `<movie>` stands last for
    the name to give. `replace` adds the flag that a held pin of the name
    needs, and `remove` gives the command that removes the pin."""
    command = f'lookup pin --kind {kind}'
    if name is None:
        given = '<movie>' if kind == 'film' else '<show>'
        return f'{command} --id {ident} --name {given}'
    if remove:
        return f'{command} --name {slug(name)} --remove'
    flag = ' --replace' if replace else ''
    return f'{command} --name {slug(name)}{flag} --id {ident}'


class Miss(ValueError):
    """A read that finds no valid entry of a title, or more than one, with
    the lines that it prints."""

    def __init__(self, *lines: str) -> None:
        super().__init__(lines[0])
        self.lines = list(lines)


class Expired(Miss):
    """A miss whose only matching entries are expired."""


class Absent(Miss):
    """A miss of a cache where no entry can be the wanted title."""


class OtherYear(ValueError):
    """A stop on a pin to a title of another year than the wanted year."""


class _BadEntry(ValueError):
    """A stop on an entry or an answer file, and its reason: the stop text
    without the file."""

    def __init__(self, head: str, reason: str) -> None:
        super().__init__(f'{head}: {reason}')
        self.reason = reason


def _renamed(title: str, stored: str) -> bool:
    """Return whether the title `title` of an answer names another title
    than the title `stored` of the stored entry: by their slugs, or by the
    titles without regard to case when a slug is empty."""
    slugs = (slug(title), slug(stored))
    if '' in slugs:
        return title.casefold() != stored.casefold()
    return slugs[0] != slugs[1]


def _name_form(name: str) -> str:
    """Return the name form of the name `name` of a pin.

    Raises
    ------
    ValueError
        The name form is empty, as for a name in a script that it drops.
    """
    form = slug(name)
    if not form:
        raise ValueError(
            f'name {shown(dumps(name))} has an empty name form; pin the name '
            'that the library folder uses'
        )
    return form


@contextmanager
def _opened(folder: Path) -> Iterator[int]:
    """Yield a descriptor of the folder `folder`, opened without a link,
    and close it at the end."""
    descriptor = os_open(folder, _FOLDER_FLAGS)
    try:
        yield descriptor
    finally:
        close(descriptor)


def _depth(text: str) -> int:
    """Return the most levels of objects and lists in the JSON text `text`,
    by its brackets outside its texts. A loop counts them, so that a text
    of any depth gives a number."""
    depth = deepest = 0
    for bracket in _BRACKETS.findall(_TEXTS.sub('""', text)):
        depth += 1 if bracket in '[{' else -1
        deepest = max(deepest, depth)
    return deepest


def _members(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Return the JSON object of the members `pairs`. The checks of the
    entry form refuse a text that does not encode, by its member path.

    Raises
    ------
    BadMember
        A key comes 2 times.
    """
    members: dict[str, Any] = {}
    for key, value in pairs:
        if key in members:
            raise BadMember(
                f'member {shown(dumps(key))} 2 times; one value per member'
            )
        members[key] = value
    return members


def _object_problems(
    value: Any, rules: dict[str, Any], where: str
) -> Iterator[str]:
    """Yield the stop text of each part of the object `value` at the member
    path `where` that breaks the member rules `rules`. The member path of
    the document is empty."""
    if type(value) is not dict:
        yield (
            f'member {where}: {_shown_value(value)}; an object with '
            f'{", ".join(rules)}'
        )
        return
    for name in value:
        if name not in rules:
            yield (
                f'member {shown(dumps(_joined(where, name)))}: unknown; an '
                f'object with {", ".join(rules)}'
            )
    for name, (required, rule) in rules.items():
        if name in value:
            yield from _problems_of(value[name], rule, _joined(where, name))
        elif required:
            yield f'member {_joined(where, name)}: missing; {_form(rule)}'


def _shown_value(value: Any) -> str:
    """Return `value` for a stop line: an object or a list by its size, so
    that the line shows no member of it, and another value in its JSON
    form, escaped and cut."""
    if type(value) is dict:
        return f'an object of {counted(len(value), "member")}'
    if type(value) is list:
        return f'a list of {counted(len(value), "item")}'
    return shown(dumps(value))


def _joined(where: str, name: str) -> str:
    """Return the member path of the member `name` of the object at the
    member path `where`."""
    return f'{where}.{name}' if where else name


def _problems_of(value: Any, rule: Any, where: str) -> Iterator[str]:
    """Yield the stop text of each part of `value` at the member path
    `where` that breaks the rule `rule`."""
    if isinstance(rule, dict):
        yield from _object_problems(value, rule, where)
    elif isinstance(rule, list):
        yield from _list_problems(value, rule, where)
    elif type(value) is str and (refused := _REFUSED.search(value)):
        yield (
            f'member {where}: holds U+{ord(refused[0]):04X}; remove it from '
            'the answer'
        )
    elif not _fits(value, rule):
        yield f'member {where}: {_shown_value(value)}; {_form(rule)}'


def _list_problems(value: Any, rule: Any, where: str) -> Iterator[str]:
    """Yield the stop text of each part of the list `value` at the member
    path `where` that breaks the list rule `rule`: the rule of each item
    and the fewest and the most items. No 2 items of the list hold one
    number."""
    item_rule, least, most = rule
    if type(value) is not list or not least <= len(value) <= most:
        yield f'member {where}: {_shown_value(value)}; {_form(rule)}'
        return
    numbers: set[int] = set()
    for position, item in enumerate(value, start=1):
        yield from _problems_of(item, item_rule, f'{where}.{position}')
        number = item.get('number') if type(item) is dict else None
        if type(number) is not int:
            continue
        if number in numbers:
            yield (
                f'member {where}.{position}.number: {number} 2 times; one '
                'item per number'
            )
        numbers.add(number)


def _form(rule: Any) -> str:
    """Return the form that the rule `rule` asks for, as a stop line names
    it."""
    if isinstance(rule, range):
        return f'a whole number from {rule.start} to {rule.stop - 1}'
    if isinstance(rule, tuple):
        return ' or '.join(dumps(each) for each in rule)
    if isinstance(rule, list):
        return f'a list of {rule[1]} to {rule[2]} items'
    if rule is dict:
        return 'an object'
    if rule is date:
        return 'a day in the form YYYY-MM-DD'
    if rule is datetime:
        return 'a time in UTC from 2000 on, in the form YYYY-MM-DDTHH:MM:SSZ'
    if rule:
        return (
            f'a text of at most {_MOST_CHARS} characters that starts with '
            f'{rule}'
        )
    return f'a text of 1 to {_MOST_CHARS} characters'


def _fits(value: Any, rule: Any) -> bool:
    """Return whether `value` meets the value rule `rule`."""
    if isinstance(rule, range):
        return type(value) is int and value in rule
    if isinstance(rule, tuple):
        return any(
            type(value) is type(each) and value == each for each in rule
        )
    if rule is dict:
        return type(value) is dict
    if type(value) is not str or not 0 < len(value) <= _MOST_CHARS:
        return False
    if rule is date:
        return _is_form(value, _DAY)
    if rule is datetime:
        return _is_form(value, _TIME) and value >= _FIRST_TIME
    return value.startswith(rule)


def _is_form(text: str, form: str) -> bool:
    """Return whether `text` is a day or a time in the `strptime` form
    `form`, written as that form writes it."""
    try:
        return datetime.strptime(text, form).strftime(form) == text
    except ValueError:
        return False


def _season_record(season: dict[str, Any]) -> str:
    """Return the record of the season `season`, with the count of its
    episodes."""
    return record(
        'season',
        number=season['number'],
        name=season.get('name'),
        episodes=len(season['episodes']),
    )


def _real_title(title: str) -> str:
    """Return the episode title `title`, or '' for a placeholder such as
    `Episode 5`."""
    if _PLACEHOLDER.fullmatch(title.strip().casefold()):
        return ''
    return title


def _episode_record(season: int, episode: dict[str, Any]) -> str:
    """Return the record of the episode `episode` of the season
    `season`."""
    return record(
        'episode',
        code=f's{season:02}e{episode["number"]:02}',
        title=episode.get('title'),
        air_date=episode.get('air_date'),
        runtime=episode.get('runtime'),
    )

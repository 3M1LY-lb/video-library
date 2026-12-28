"""The listed folders of `shows/` and `movies/`, read from a drive listing
and, when the caller gives them, the names of the collections."""

import re
from collections.abc import Callable, Mapping
from functools import cached_property
from typing import NamedTuple

from .episode_name import EpisodeName
from .folder_name import FolderName
from .info import (
    VALUE_LIMIT,
    BadLine,
    Code,
    InfoText,
)
from .listing import (
    DriveListing,
    ListedFile,
)
from .names import (
    slug,
)
from .paths import (
    Layout,
    LibraryPath,
    collection_folders,
    collections_of,
    is_video,
    nomedia_extras,
    read_path,
    single_film_folders,
)
from .placement import (
    ARTWORK_WORDS,
    FURTHER_FANART,
)
from .records import (
    record_fields,
)

_SEASON_FOLDER = re.compile('s[0-9]{2,}')
# The kind of the `extras` folder of each kind of library folder.
_EXTRAS_KINDS = {
    'show': 'show-extras',
    'film': 'film-extras',
    'collection': 'collection-extras',
    'collection-film': 'film-extras',
}
# The kinds of library folder whose other sub folders are `film-sub`.
_FILM_KINDS = frozenset(('film', 'collection-film'))
# A folder name after the season words of the folder of a film of a show,
# `s<NN>.` or `s<NN>.<k>.`, as `catalog.FILM_FOLDER` gives them.
_SHOW_FILM = re.compile(r'(?:s[0-9]{2}[.](?:[0-9]+[.])?)?(.*)')
# The Kodi artwork word of a file of a video, before the extension.
_ARTWORK = re.compile(rf'-(?:{ARTWORK_WORDS}|{FURTHER_FANART})(?=\.[^./]*$)')


class LibraryTree:
    """The listed folders of `shows/` and `movies/` of a drive listing.

    Each listed path below a side folder belongs to 1 node: a listed
    folder to its own node, and a listed file to the node of its folder.
    `texts` returns the text copy of a listed file by its path, or is None
    without text copies. `collections` names the collection folders of
    `movies/`, or is None to read them from the listing.
    """

    def __init__(
        self,
        listing: DriveListing,
        texts: Callable[[str], str] | None = None,
        collections: frozenset[str] | None = None,
    ) -> None:
        self._listing = listing
        self.texts = texts
        self._raw_collections = collections

    @cached_property
    def folders(self) -> dict[str, 'Folder']:
        """Each node of the tree, by its path, in path order."""
        return {path: Folder(self, path) for path in self._folder_paths}

    @cached_property
    def _folder_paths(self) -> list[str]:
        """The folders of `_homes` below `shows/` and `movies/`, and each
        folder below the side folder that holds them, each once, in path
        order."""
        return sorted({
            '/'.join(folder.split('/')[:end])
            for folder in self._homes.values()
                if read_path(folder).top
            for end in range(2, folder.count('/') + 2)
        })  # fmt: skip

    @cached_property
    def _homes(self) -> dict[str, str]:
        """Each listed path with the path of the folder that holds it: a
        listed folder holds itself, and a listed file holds its parent
        folder, also when the listing has no line for that folder."""
        return {
            **{path: path for path in self._listing.folders},
            **{
                file.path: file.path.rpartition('/')[0]
                for file in self._listing.files
            },
        }

    def node(self, path: str) -> 'Folder':
        """Return the node of a folder.

        Parameters
        ----------
        path
            The path of a folder, such as `shows/x/s01` or `shows/x/s01/`.

        Returns
        -------
        Folder
            The node.

        Raises
        ------
        KeyError
            The tree holds no node at `path`.
        """
        return self.folders[path.removesuffix('/')]

    def tops(self, side: str) -> list['Folder']:
        """Return the nodes directly below a side folder.

        Parameters
        ----------
        side
            `shows` or `movies`.

        Returns
        -------
        list[Folder]
            The nodes, in path order.
        """
        return self.sub_folders.get(side, [])

    @cached_property
    def sub_folders(self) -> dict[str, list['Folder']]:
        """The nodes directly below each folder, in path order, by the path
        of that folder."""
        below: dict[str, list[Folder]] = {}
        for path, folder in self.folders.items():
            below.setdefault(path.rpartition('/')[0], []).append(folder)
        return below

    @cached_property
    def outside(self) -> list[str]:
        """Each listed path that no node holds: a path off both sides, a
        side folder itself, and a file directly in a side folder. The listed
        folders come first, then the listed files."""
        return [
            path
            for path, folder in self._homes.items()
                if not read_path(folder).top
        ]  # fmt: skip

    def place(self, path: str) -> LibraryPath:
        """Return the place of a path in the library, read with the
        collections of the tree.

        Parameters
        ----------
        path
            A relative path, such as `movies/c/f1/f1.mkv`. A folder path
            takes a closing slash.

        Returns
        -------
        LibraryPath
            The place of `path`.
        """
        return read_path(path, self.collections)

    def with_targets(self, targets: Mapping[str, str]) -> 'LibraryTree':
        """Return the tree of the files of a plan at their new paths.

        Parameters
        ----------
        targets
            The new path of each listed file of the plan, by its path.

        Returns
        -------
        LibraryTree
            The tree of a `PlannedFile` for each item of `targets`, with
            the collections of this tree.

        Raises
        ------
        KeyError
            When `targets` holds a path that is not a file of the listing
            of this tree.
        """
        files = [
            PlannedFile(target, self._sizes[path], path)
            for path, target in targets.items()
        ]
        return LibraryTree(
            _PlannedListing(files, []), collections=self.collections
        )

    @cached_property
    def _sizes(self) -> dict[str, int]:
        """The size of each listed file, by its path."""
        return {file.path: file.size for file in self._listing.files}

    @cached_property
    def collections(self) -> frozenset[str]:
        """The names of the collection folders of `movies/`: the given
        names, or else each folder above a film folder with a listed video
        and without a listed video of its own (`collection_folders`), and
        each folder with a listed `extras/.nomedia` file (`_nomedia`)."""
        if self._raw_collections is not None:
            return self._raw_collections
        return frozenset(
            read_path(folder).top
            for folder in [
                *collection_folders(self.video_folders),
                *self._nomedia,
            ]
        )

    @cached_property
    def video_folders(self) -> set[str]:
        """The library folders of the listed videos outside `extras/`."""
        return {
            read_path(path, self._film_collections).folder
            for path in self._plain_videos
        }

    @cached_property
    def _film_collections(self) -> frozenset[str]:
        """The collections that place the listed videos outside `extras/`
        in their film folders."""
        return collections_of(self._plain_videos)

    @cached_property
    def _plain_videos(self) -> list[str]:
        """The paths of the listed videos outside `extras/`."""
        return [
            path
            for path in self._videos
                if '/extras/' not in path
        ]  # fmt: skip

    @cached_property
    def _videos(self) -> list[str]:
        """The paths of the listed videos."""
        return [
            path
            for path in self._file_paths
                if is_video(path)
        ]  # fmt: skip

    @cached_property
    def _file_paths(self) -> list[str]:
        """The paths of the listed files."""
        return [file.path for file in self._listing.files]

    @cached_property
    def _nomedia(self) -> set[str]:
        """The `extras` folders with a listed `.nomedia` file of the
        folders of `movies/` without a listed video of their own."""
        return nomedia_extras(self._file_paths, self.single_films)

    @cached_property
    def single_films(self) -> set[str]:
        """The folders of `movies/` with a listed video of their own."""
        return single_film_folders(self._videos)

    @cached_property
    def decided(self) -> frozenset[str]:
        """The names of the folders of `movies/` that the listing decides:
        each folder with a listed video outside `extras/` in it or below
        it, or with a listed `extras/.nomedia` file."""
        return frozenset(
            place.top
            for path in [*self._plain_videos, *self._nomedia]
                if (place := read_path(path)).side == 'movies'
        )  # fmt: skip

    @cached_property
    def titles(self) -> list['Folder']:
        """The folders of a show or a film: each show, film and film of a
        collection with a key, in path order."""
        return [
            folder
            for folder in self.folders.values()
                if folder.key is not None
                and folder.kind in ('show', 'film', 'collection-film')
        ]  # fmt: skip

    @cached_property
    def listed_files(self) -> dict[str, list[ListedFile]]:
        """The listed files by the path of their folder, each file once."""
        files: dict[str, list[ListedFile]] = {}
        for file in dict.fromkeys(self._listing.files):
            files.setdefault(file.path.rpartition('/')[0], []).append(file)
        return files


class Folder:
    """A node of a `LibraryTree`: 1 folder below `shows/` or `movies/`."""

    def __init__(self, tree: LibraryTree, path: str) -> None:
        self.path = path
        self._tree = tree

    @cached_property
    def folders(self) -> list['Folder']:
        """The nodes directly below the folder, in path order."""
        return self._tree.sub_folders.get(self.path, [])

    @cached_property
    def place(self) -> LibraryPath:
        """The place of the folder in the library. The path takes a closing
        slash, so that `read_path` reads it as a folder."""
        return self._tree.place(f'{self.path}/')

    @cached_property
    def kind(self) -> str:
        """The kind of the folder: the kind of its library folder (`_role`),
        an `extras` folder, a season, a sub folder of a film (`film-sub`),
        or `unknown`."""
        if not self.place.sub:
            return self._role
        if self.place.sub == 'extras':
            return _EXTRAS_KINDS.get(self._role, 'unknown')
        if self._role == 'show' and _SEASON_FOLDER.fullmatch(self.place.sub):
            return 'season'
        if self._role in _FILM_KINDS and not self.place.in_extras:
            return 'film-sub'
        return 'unknown'

    @cached_property
    def _role(self) -> str:
        """The kind of the library folder of the folder: `show`, `film`,
        `collection`, `collection-film`, or `unknown` for a folder of
        `movies/` that the listing does not decide."""
        if self.place.side == 'shows':
            return 'show'
        if self.place.in_film:
            if self.place.folder in self._tree.video_folders:
                return 'collection-film'
            return 'unknown'
        if self.place.top in self._tree.collections:
            return 'collection'
        if self.place.top in self._tree.decided:
            return 'film'
        return 'unknown'

    @cached_property
    def key(self) -> tuple[str, int | None] | None:
        """The name and the year of a library folder, or None for a folder
        below a library folder."""
        if self.place.sub:
            return None
        if self._key_words[1] is None:
            return self._key_words[0], None
        return self._key_words[0], int(self._key_words[1])

    @cached_property
    def _key_words(self) -> tuple[str, str | None]:
        """The name and the year word as the folder name writes them, without
        the order tag of a film of a collection. A name that does not end in
        a dot and its year, such as `F1 (2001)`, stays whole."""
        words, _, year = self.untagged.rpartition('.')
        if self._title_name.year and year == str(self._title_name.year):
            return words, year
        return self.untagged, None

    @cached_property
    def untagged(self) -> str:
        """The folder name as written, without `_order_tag`."""
        return self._name.removeprefix(self._order_tag)

    @cached_property
    def _name(self) -> str:
        """The folder name as written."""
        return self.path.rpartition('/')[2]

    @cached_property
    def _order_tag(self) -> str:
        """The order tag of the folder of a film of a collection with its
        dot, or ''."""
        if self._order is None or not self.place.in_film:
            return ''
        return f'{self._order}.'

    @cached_property
    def _order(self) -> str | None:
        """The order tag that `FolderName` reads from the folder name, such
        as `010.0`, or None."""
        return FolderName(self._name).order

    @cached_property
    def _title_name(self) -> FolderName:
        """The folder name without `_order_tag`, read for its words and its
        year: the name as written, or its slug when the name writes the tag
        in another form, as in `010.0 F1 (2001)`."""
        if self._name.startswith(self._order_tag):
            return FolderName(self.untagged)
        return FolderName(slug(self._name).removeprefix(self._order_tag))

    @cached_property
    def name_forms(self) -> set[str]:
        """The slugs of the folder name: whole, and without its year, its
        order tag, and the season words of a film of a show (`_SHOW_FILM`).
        Only an empty slug for a title without a Latin letter or a digit."""
        if not self._title_name.words:
            return {''}
        return {
            slug(self._name),
            _SHOW_FILM.fullmatch(self._title_name.words)[1],
        }

    @property
    def year(self) -> int | None:
        """The year of the folder name in any form, such as `F1 (2001)`, or
        None."""
        return self._title_name.year

    @cached_property
    def copies(self) -> list['Copy']:
        """Each listed video of the folder with the listed files that
        follow it, in path order."""
        return [Copy(video, self._followers[video]) for video in self._videos]

    @cached_property
    def _videos(self) -> list[ListedFile]:
        """The listed videos of the folder, in path order."""
        return [
            file
            for file in self._listed
                if is_video(file.path)
        ]  # fmt: skip

    @cached_property
    def _listed(self) -> list[ListedFile]:
        """The listed files of the folder, in path order."""
        return sorted(self._tree.listed_files.get(self.path, []))

    @cached_property
    def _followers(self) -> dict[ListedFile, tuple[ListedFile, ...]]:
        """The listed files that follow each video of the folder."""
        followers: dict[ListedFile, list[ListedFile]] = {
            video: [] for video in self._videos
        }
        for file, leader in self._leaders.items():
            if leader is not None:
                followers[leader].append(file)
        return {video: tuple(files) for video, files in followers.items()}

    @cached_property
    def _leaders(self) -> dict[ListedFile, ListedFile | None]:
        """The video that each other listed file of the folder follows,
        or None."""
        return {
            file: self._leader(file)
            for file in self._listed
                if not is_video(file.path)
        }  # fmt: skip

    def _leader(self, file: ListedFile) -> ListedFile | None:
        """Return the video of the longest stem of `_stems` that starts
        the path of `file`, or that path without its artwork word
        (`_ARTWORK`), or None."""
        starts = [
            path[: at + 1]
            for path in (file.path, _ARTWORK.sub('', file.path))
            for at, char in enumerate(path)
                if char == '.' and path[: at + 1] in self._stems
        ]  # fmt: skip
        return self._stems[max(starts, key=len)] if starts else None

    @cached_property
    def _stems(self) -> dict[str, ListedFile]:
        """The listed videos of the folder, by their path without the
        extension and with a closing dot."""
        return {
            f'{video.path.rpartition(".")[0]}.': video
            for video in self._videos
        }

    @cached_property
    def files(self) -> list[ListedFile]:
        """The listed files of the folder that follow no video, in path
        order."""
        return [
            file
            for file, leader in self._leaders.items()
                if leader is None
        ]  # fmt: skip

    @cached_property
    def codes(self) -> list[Code]:
        """The episode codes of the copies of the folder, each once, in
        order."""
        return sorted({
            code
            for copy in self.copies
            for code in copy.codes
        })  # fmt: skip

    @cached_property
    def gaps(self) -> list[tuple[Code, Code]]:
        """The first and the last code of each run of codes that no copy
        holds (`_missing`), by `_runs`."""
        return _runs(self._missing)

    @cached_property
    def _missing(self) -> list[Code]:
        """The codes that no copy holds, from episode 1 to the last listed
        episode of each season 1 and up, in order. Season 0 holds
        sparse codes, so it has none."""
        return [
            (season, episode)
            for season, last in self._last_episodes.items()
                if season > 0
            for episode in range(1, last)
                if (season, episode) not in self.codes
        ]  # fmt: skip

    @cached_property
    def _last_episodes(self) -> dict[int, int]:
        """The last listed episode of each season of the copies."""
        return dict(self.codes)

    @cached_property
    def _info(self) -> 'Info | None':
        """The `INFO.yaml` file of the folder (`_info_path`), or None when
        the listing lists none."""
        if any(file.path == self._info_path for file in self._listed):
            return Info(self._info_path, self._tree.texts)
        return None

    @cached_property
    def _info_path(self) -> str:
        """The path of the `INFO.yaml` file of the folder."""
        return Layout.of(self.path).info

    @cached_property
    def records(self) -> list[list[str]]:
        """The records of `inspect node` on the folder: its `node` record,
        then the records of each folder of `subtree` (`own_records`)."""
        return [
            self._node_record,
            *(
                fields
                for folder in self.subtree
                for fields in folder.own_records
            ),
        ]  # fmt: skip

    @cached_property
    def subtree(self) -> list['Folder']:
        """The folder and each folder below it, each before the folders
        below it, in path order."""
        return [
            self,
            *(
                folder
                for below in self.folders
                for folder in below.subtree
            ),
        ]  # fmt: skip

    @cached_property
    def _node_record(self) -> list[str]:
        """The `node` record: the path, the kind and the key of the folder,
        and the counts of the folders and the copies below it."""
        return record_fields(
            'node',
            path=self.path,
            kind=self.kind,
            **self.key_fields,
            folders=len(self.subtree) - 1,
            copies=self.copy_count,
        )

    @cached_property
    def key_fields(self) -> dict[str, str | int | None]:
        """The `name` and the `year` fields of `key`, both None for a folder
        below a library folder."""
        return dict(
            zip(('name', 'year'), self.key or (None, None), strict=True)
        )

    @cached_property
    def copy_count(self) -> int:
        """The count of the copies of each folder of `subtree`, apart from
        the `extras` folders below the folder."""
        return sum(
            len(folder.copies)
            for folder in self.subtree
                if '/extras/' not in f'{folder.path}/'.removeprefix(self.path)
        )  # fmt: skip

    @cached_property
    def own_records(self) -> list[list[str]]:
        """The `folder` record of the folder, then the records of its
        `INFO.yaml` file, of each copy, and of each file that follows no
        video."""
        return [
            self._folder_record,
            *self._info_records,
            *(copy.record(self._prefix) for copy in self.copies),
            *(
                record_fields('file', path=file.path, size=file.size)
                for file in self.files
            ),
        ]

    @cached_property
    def _folder_record(self) -> list[str]:
        """The `folder` record: the path, the kind, the count of the copies,
        and the runs of the codes and of the gaps."""
        return record_fields(
            'folder',
            path=self.path,
            kind=self.kind,
            copies=len(self.copies),
            codes=_runs_text(_runs(self.codes)),
            gaps=_runs_text(self.gaps),
        )

    @cached_property
    def _info_records(self) -> list[list[str]]:
        """The records of the `INFO.yaml` file of the folder, or none."""
        if self._info is None:
            return []
        return self._info.records

    @cached_property
    def _prefix(self) -> str:
        """The name and the year words of a library folder with a closing
        dot, such as `f1.2001.`, or '' for a folder below one."""
        if self.key is None:
            return ''
        return ''.join(
            f'{word}.'
            for word in self._key_words
                if word
        )  # fmt: skip


def _runs(codes: list[Code]) -> list[tuple[Code, Code]]:
    """Return the first and the last code of each run of consecutive codes
    of `codes`, in order."""
    runs: list[tuple[Code, Code]] = []
    for season, episode in codes:
        if runs and runs[-1][1] == (season, episode - 1):
            runs[-1] = (runs[-1][0], (season, episode))
        else:
            runs.append(((season, episode), (season, episode)))
    return runs


def _runs_text(runs: list[tuple[Code, Code]]) -> str | None:
    """Return the text of each run (`_run_text`), joined by commas, or None
    for no run."""
    return ','.join(_run_text(run) for run in runs) or None


def _run_text(run: tuple[Code, Code]) -> str:
    """Return a run as `s01e01-s01e04`, or as `s01e06` for 1 code."""
    first, last = (f's{season:02}e{episode:02}' for season, episode in run)
    if first == last:
        return first
    return f'{first}-{last}'


class Copy(NamedTuple):
    """A listed video and the listed files that follow it."""

    video: 'ListedFile | PlannedFile'
    followers: tuple[ListedFile, ...]

    @property
    def codes(self) -> list[Code]:
        """The episode codes in the name of the video, or none."""
        return self._episode_name.codes

    @property
    def _episode_name(self) -> EpisodeName:
        """The name of the video, read for its episode code."""
        return EpisodeName(self._name)

    def record(self, prefix: str) -> list[str]:
        """Return the `copy` record of the copy.

        Parameters
        ----------
        prefix
            The name and the year words of the library folder with a
            closing dot, such as `f1.2001.`, or ''.

        Returns
        -------
        list[str]
            The fields: the path, the episode code, the words of the name
            after the code or after `prefix`, the size, and the count of
            the followers.
        """
        return record_fields(
            'copy',
            path=self.video.path,
            code=self._code,
            words=self._words(prefix),
            size=self.video.size,
            followers=len(self.followers),
        )

    @property
    def _code(self) -> str | None:
        """The episode code of the name of the video, such as `s01e02e03`,
        or None."""
        return self._episode_name.code

    def _words(self, prefix: str) -> str | None:
        """Return the words of the name of the video after its episode
        code, or else after `prefix`, without the extension, or None."""
        if self._code is not None:
            return self._episode_name.words
        if prefix and self._name.startswith(prefix):
            rest = self._name.removeprefix(prefix)
        else:
            return None
        return rest.rpartition('.')[0] or None

    @property
    def _name(self) -> str:
        """The name of the video."""
        return self.video.path.rpartition('/')[2]


class Info:
    """The `INFO.yaml` file of a folder, read through `InfoText` from its
    text copy."""

    def __init__(self, path: str, texts: Callable[[str], str] | None) -> None:
        self._path = path
        self._texts = texts

    @cached_property
    def _state(self) -> str:
        """`absent` without a reader of the text copies or without a copy,
        `unreadable` when the copy or its text does not read (`_problem`)
        or a value passes `VALUE_LIMIT` characters (`_long`), else
        `read`."""
        if self._texts is None or isinstance(self._problem, FileNotFoundError):
            return 'absent'
        if self._problem is not None or self._long:
            return 'unreadable'
        return 'read'

    @cached_property
    def _problem(self) -> Exception | None:
        """The error of the read of the copy or of its text (`_text`), or
        None."""
        try:
            # The read of the entries reads each line of the text.
            self._text.entries  # noqa: B018
        except (ValueError, OSError) as problem:
            return problem
        return None

    @cached_property
    def _text(self) -> InfoText:
        """The text of the copy.

        Raises
        ------
        OSError, ValueError
            The copy does not read.
        """
        return InfoText(self._texts(self._path), self._path)

    @cached_property
    def _long(self) -> bool:
        """Whether a value of the text that `records` prints passes
        `VALUE_LIMIT` characters: the show, the collection, the order, or
        a key of an entry."""
        return any(
            len(value) > VALUE_LIMIT
            for value in (
                self._text.show,
                self._text.collection,
                self._text.order,
                *self._text.entries,
            )
        )

    @cached_property
    def _line(self) -> int | None:
        """The number of the line of the text that `InfoText` does not read
        (the `number` of a `BadLine`), or None."""
        if isinstance(self._problem, BadLine):
            return self._problem.number
        return None

    @cached_property
    def records(self) -> list[list[str]]:
        """The `info` record of the file, then 1 `entry` record per key of
        a text that reads."""
        return [self._record, *self._entry_records]

    @cached_property
    def _record(self) -> list[str]:
        """The `info` record: the path, the state, and `_facts`."""
        return record_fields(
            'info', path=self._path, state=self._state, **self._facts
        )

    @cached_property
    def _facts(self) -> dict[str, str | int | None]:
        """The `show`, `collection`, `order`, `entries`, `tmdb` and
        `held_titles` fields of a text that reads, the `line` field of an
        unreadable text, or none."""
        if self._state == 'read':
            return {
                'show': self._text.show or None,
                'collection': self._text.collection or None,
                'order': self._text.order or None,
                'entries': len(self._text.entries),
                'tmdb': self._text.tmdb,
                'held_titles': 'true' if self._text.held_titles else None,
            }
        if self._state == 'unreadable':
            return {'line': self._line}
        return {}

    @cached_property
    def _entry_records(self) -> list[list[str]]:
        """The `entry` record of each key of a text that reads, in text
        order."""
        if self._state != 'read':
            return []
        return [
            record_fields('entry', info=self._path, key=key)
            for key in self._text.entries
        ]


class PlannedFile(NamedTuple):
    """A file after the plan: its new path, its size and its old path."""

    path: str
    size: int
    source: str


class _PlannedListing(NamedTuple):
    """The files of a plan at their new paths, as a listing without
    folder lines."""

    files: list[PlannedFile]
    folders: list[str]


class Holdings:
    """The folders of a `LibraryTree` with the name of a show or a film:
    each match, and each candidate of another year, of the other side,
    without a video, or below a show.

    `side` is the side of the title, `shows` or `movies`, and `scope`
    names the listing of the tree.
    """

    def __init__(
        self,
        tree: LibraryTree,
        side: str,
        name: str,
        year: int | None,
        scope: str,
    ) -> None:
        self._tree = tree
        self._side = side
        self._name = name
        self._year = year
        self._scope = scope

    @cached_property
    def records(self) -> list[list[str]]:
        """The `match` and the `candidate` records, or 1 `none` record.

        Raises
        ------
        ValueError
            The name has no letter or digit.
        """
        if not self._slug:
            raise ValueError(
                'no word in the name: give a name with a letter or a digit'
            )
        return self._found_records or [self._none_record]

    @cached_property
    def found(self) -> bool:
        """Whether exactly 1 folder matches."""
        return len(self.matches) == 1

    @cached_property
    def _found_records(self) -> list[list[str]]:
        """The `match` and the `candidate` records."""
        return [*self._match_records, *self._candidate_records]

    @cached_property
    def _match_records(self) -> list[list[str]]:
        """The `match` record of each match."""
        return [
            record_fields(
                'match',
                side=folder.place.side,
                path=folder.path,
                kind=folder.kind,
                **folder.key_fields,
                copies=folder.copy_count,
            )
            for folder in self.matches
        ]

    @cached_property
    def matches(self) -> list[Folder]:
        """The namesakes on the side of the title, of the year where the
        folder and the title both state one."""
        return [
            folder
            for folder in self._namesakes
                if folder.place.side == self._side
                and (self._year is None or folder.year in (None, self._year))
        ]  # fmt: skip

    @cached_property
    def _namesakes(self) -> list[Folder]:
        """The title folders of the tree with `_slug` in their name forms."""
        return [
            folder
            for folder in self._tree.titles
                if self._slug in folder.name_forms
        ]  # fmt: skip

    @cached_property
    def _slug(self) -> str:
        """The slug of the name."""
        return slug(self._name)

    @cached_property
    def _candidate_records(self) -> list[list[str]]:
        """The `candidate` record of each candidate."""
        return [
            record_fields(
                'candidate',
                side=folder.place.side,
                path=folder.path,
                kind=folder.kind,
                **folder.key_fields,
                why=why,
            )
            for folder, why in self.candidates
        ]

    @cached_property
    def candidates(self) -> list[tuple[Folder, str]]:
        """Each namesake that does not match, with the reason:
        `other-year` on the side of the title, else `other-side`, then each
        of `_lookalikes`."""
        return [
            (folder, 'other-year')
            if folder.place.side == self._side
            else (folder, 'other-side')
            for folder in self._namesakes
                if folder not in self.matches
        ] + self._lookalikes  # fmt: skip

    @cached_property
    def _lookalikes(self) -> list[tuple[Folder, str]]:
        """Each folder of kind `unknown` with `_slug` in its name forms,
        with a key or below a show, and the reason: `no-video` for a folder
        with a key, else `below-show`."""
        return [
            (folder, 'below-show' if folder.key is None else 'no-video')
            for folder in self._tree.folders.values()
                if self._slug in folder.name_forms
                and folder.kind == 'unknown'
                and (folder.key is not None or folder.place.side == 'shows')
        ]  # fmt: skip

    @cached_property
    def _none_record(self) -> list[str]:
        """The `none` record: the name, the year, the scope, and the count
        of the folders directly below `shows/` and `movies/`."""
        return record_fields(
            'none',
            name=self._name,
            year=self._year,
            scope=self._scope,
            folders=self._top_count,
        )

    @cached_property
    def _top_count(self) -> int:
        """The count of the folders directly below `shows/` and
        `movies/`."""
        return len(self._tree.tops('shows')) + len(self._tree.tops('movies'))

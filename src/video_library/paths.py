"""The place of a relative path in the library: its library folder and the
path below that folder. `Layout` writes the path of a library folder and of
each kind of file in it."""

from collections.abc import Collection, Iterable
from typing import NamedTuple

from .catalog import LIBRARY_ROOTS

REMOVED = '_removed/'
VIDEOS = frozenset(('mkv', 'mp4', 'm4v', 'avi', 'wmv', 'flv', 'ts'))
SHOW_NFO = 'tvshow.nfo'
SUBTITLE_FOLDERS = frozenset(('subs', 'subtitles'))


def collections_of(paths: Iterable[str]) -> frozenset[str]:
    """Return the names of the folders of `movies/` with a path of `paths`
    below one of their folders other than `extras/`.

    Parameters
    ----------
    paths
        Relative paths, such as `movies/c/f1/f1.mkv`.

    Returns
    -------
    frozenset[str]
        The names, such as `c` for `movies/c/f1/f1.mkv`.
    """
    return frozenset(
        place.top
        for place in map(read_path, paths)
            if place.side == 'movies'
            and '/' in place.inner
            and not place.in_extras
    )  # fmt: skip


def collection_folders(folders: Collection[str]) -> set[str]:
    """Return the folders of `movies/` above a folder of `folders` that are
    not in `folders` themselves.

    Parameters
    ----------
    folders
        Library folders with a video, such as the film folder
        `movies/c/f1`.

    Returns
    -------
    set[str]
        The folders, such as `movies/c`.
    """
    return {
        place.folder
        for folder in folders
            if (place := read_path(folder)).side == 'movies'
            and place.folder != folder
            and place.folder not in folders
    }  # fmt: skip


def single_film_folders(videos: Iterable[str]) -> set[str]:
    """Return the folders of `movies/` that hold a video of `videos`
    directly.

    Parameters
    ----------
    videos
        Relative paths of videos, such as `movies/f.2001/f.2001.mkv`.

    Returns
    -------
    set[str]
        The folders, such as `movies/f.2001`.
    """
    return {
        place.folder
        for path in videos
            if (place := read_path(path)).side == 'movies'
            and place.name
            and '/' not in place.inner
    }  # fmt: skip


def nomedia_extras(
    paths: Iterable[str], single_films: Collection[str]
) -> set[str]:
    """Return the `extras` folders 2 levels below `movies/` with a
    `.nomedia` file of `paths`, apart from the `extras` folder of a folder
    of `single_films`.

    Parameters
    ----------
    paths
        Relative paths, such as `movies/c/extras/.nomedia`.
    single_films
        The folders of `movies/` with a video of their own, such as
        `single_film_folders` returns.

    Returns
    -------
    set[str]
        The folders, such as `movies/c/extras`.
    """
    return {
        path.removesuffix('/.nomedia')
        for path in paths
            if (place := read_path(path)).side == 'movies'
            and place.top
            and place.inner == 'extras/.nomedia'
            and place.folder not in single_films
    }  # fmt: skip


def read_path(path: str, collections: Collection[str] = ()) -> 'LibraryPath':
    """Return the place of a relative path in the library.

    Parameters
    ----------
    path
        A relative path, such as `shows/x/s01/x.s01e01.mkv`.
    collections
        The names of the collection folders of `movies/`. A path below a
        film folder of one of them takes the film folder as its library
        folder. A path in the `extras/` folder of the collection takes the
        collection folder.

    Returns
    -------
    LibraryPath
        The place of `path`.
    """
    parts = path.split('/')
    if parts[0] not in LIBRARY_ROOTS:
        return LibraryPath('', path, '', '')
    film = (
        len(parts) > 3
        and parts[0] == 'movies'
        and parts[1] in collections
        and parts[2] != 'extras'
    )
    folder = '/'.join(parts[: 3 if film else 2])
    top = parts[1] if len(parts) > 1 else ''
    return LibraryPath(folder, path[len(folder) + 1 :], parts[0], top)


def lies_in_extras(folder: str, collections: Collection[str]) -> bool:
    """Return whether a library folder is an extras folder or lies below one.

    Parameters
    ----------
    folder
        The path of the folder.
    collections
        The names of the collection folders.

    Returns
    -------
    bool
        True for the `extras/` folder of a show, a film, or a collection, and
        for a folder below it.
    """
    place = read_path(f'{folder}/', collections)
    return bool(place.side) and place.in_extras


class LibraryPath(NamedTuple):
    """The place of a relative path in the library.

    Attributes
    ----------
    folder
        The library folder: `<side>/<top>`, the film folder
        `movies/<collection>/<film>` of a named collection, or '' outside
        `shows/` and `movies/`.
    inner
        The path below `folder`, or the whole path outside `shows/` and
        `movies/`.
    side
        `shows`, `movies`, or ''.
    top
        The part of the path directly below `shows/` or `movies/`, or ''.
    """

    folder: str
    inner: str
    side: str
    top: str

    @property
    def sub(self) -> str:
        """The folder of `inner`, or '' for a file directly in `folder`."""
        return self.inner.rpartition('/')[0]

    @property
    def name(self) -> str:
        """The last part of `inner`."""
        return self.inner.rpartition('/')[2]

    @property
    def in_extras(self) -> bool:
        """Whether `inner` lies in the `extras/` folder of `folder`."""
        return self.inner.startswith('extras/')

    @property
    def in_film(self) -> bool:
        """Whether `folder` is the film folder of a collection."""
        return self.folder.count('/') == 2


class Layout(NamedTuple):
    """The layout of a library folder, such as the folder of a show, a film,
    or a collection: the path of the folder and of each kind of file in it.

    Attributes
    ----------
    side
        The first part of the folder, such as `shows` or `movies`.
    top
        The second part of the folder, or None for a folder of 1 part.
    film
        The rest of the folder below `top`, such as the film folder of a
        collection, or None for a folder of at most 2 parts.
    """

    side: str
    top: str | None = None
    film: str | None = None

    @classmethod
    def of(cls, folder: str) -> 'Layout':
        """Return the layout of a library folder.

        Parameters
        ----------
        folder
            A library folder, such as `movies/<collection>/<film>`.

        Returns
        -------
        Layout
            The layout whose `folder` is `folder`, also for a folder with an
            empty part or a closing slash.
        """
        return cls(*folder.split('/', 2))

    @property
    def folder(self) -> str:
        """The path of the library folder. An empty part stays in the path
        and a part that is None does not, so `Layout.of(f).folder` is `f`."""
        return '/'.join(
            part
            for part in self
                if part is not None
        )  # fmt: skip

    @property
    def extras(self) -> str:
        """The path of the `extras` folder of the library folder."""
        return f'{self.folder}/extras'

    @property
    def info(self) -> str:
        """The path of the `INFO.yaml` file of the library folder."""
        return f'{self.folder}/INFO.yaml'

    @property
    def show_nfo(self) -> str:
        """The path of the `tvshow.nfo` file of a show folder."""
        return f'{self.folder}/{SHOW_NFO}'

    def season(self, season: int) -> str:
        """Return the path of a season folder of a show folder.

        Parameters
        ----------
        season
            The number of the season.

        Returns
        -------
        str
            The path `<folder>/s<nn>`, with at least 2 digits.
        """
        return f'{self.folder}/s{season:02d}'


class SubtitlePath(NamedTuple):
    """The place of a file beside its video or in a subtitle folder: a
    folder with a name of `SUBTITLE_FOLDERS`, in any letter case.

    Attributes
    ----------
    base
        The folder of the video: the folder above the last subtitle folder
        of the path, or the folder of the file outside a subtitle folder.
    key
        The folder directly below that subtitle folder, such as `<key>` of
        `Subs/<key>/a.srt`, or ''.
    in_subs
        Whether the file lies in a subtitle folder.
    """

    base: str
    key: str
    in_subs: bool

    @classmethod
    def of(cls, path: str) -> 'SubtitlePath':
        """Return the place of a file.

        Parameters
        ----------
        path
            A relative path, such as `shows/x/Subs/<key>/a.srt`.

        Returns
        -------
        SubtitlePath
            The place of `path`.
        """
        folders = path.split('/')[:-1]
        indexes = [
            index
            for index, folder in enumerate(folders)
                if folder.lower() in SUBTITLE_FOLDERS
        ]  # fmt: skip
        if not indexes:
            return cls('/'.join(folders), '', False)
        below = folders[indexes[-1] + 1 :]
        base = '/'.join(folders[: indexes[-1]])
        return cls(base, below[0] if below else '', True)


def is_video(path: str) -> bool:
    """Return whether the extension of a path, in lower case, names a
    video.

    Parameters
    ----------
    path
        A relative path, such as `shows/x/s01/x.s01e01.mkv`.

    Returns
    -------
    bool
        Whether the extension is one of `VIDEOS`.
    """
    return path.rpartition('.')[2].lower() in VIDEOS


def in_removed(path: str) -> bool:
    """Return whether a relative path is the `_removed` folder or lies in
    it."""
    return f'{path}/'.startswith(REMOVED)

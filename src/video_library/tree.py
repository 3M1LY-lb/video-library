"""The listed folders of `shows/` and `movies/`, read from a drive listing
alone."""

import re
from functools import cached_property

from video_library.catalog import (
    ORDER,
)
from video_library.listing import (
    DriveListing,
)
from video_library.names import (
    YEAR_WORD,
)
from video_library.paths import (
    LibraryPath,
    read_path,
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
_KEY = re.compile(rf'(?:{ORDER.pattern}\.)?(.+?)(?:\.({YEAR_WORD}))?')


class LibraryTree:
    """The listed folders of `shows/` and `movies/` of a drive listing.

    Each listed path below a side folder belongs to 1 node: a listed
    folder to its own node, and a listed file to the node of its folder.
    """

    def __init__(self, listing: DriveListing) -> None:
        self._listing = listing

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
            The path of a folder, such as `shows/x/s01`.

        Returns
        -------
        Folder
            The node.

        Raises
        ------
        KeyError
            The tree holds no node at `path`.
        """
        return self.folders[path]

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

    @cached_property
    def collections(self) -> frozenset[str]:
        """The names of the collection folders of `movies/`: each folder
        above a film folder with a listed video and without a listed video
        of its own (`collection_folders`), and each folder with a listed
        `extras/.nomedia` file (`_nomedia`)."""
        raise NotImplementedError

    @cached_property
    def video_folders(self) -> set[str]:
        """The library folders of the listed videos outside `extras/`."""
        raise NotImplementedError

    @cached_property
    def _film_collections(self) -> frozenset[str]:
        """The collections that place the listed videos outside `extras/`
        in their film folders."""
        raise NotImplementedError

    @cached_property
    def _plain_videos(self) -> list[str]:
        """The paths of the listed videos outside `extras/`."""
        raise NotImplementedError

    @cached_property
    def _videos(self) -> list[str]:
        """The paths of the listed videos."""
        raise NotImplementedError

    @cached_property
    def _file_paths(self) -> list[str]:
        """The paths of the listed files."""
        raise NotImplementedError

    @cached_property
    def _nomedia(self) -> set[str]:
        """The `extras` folders with a listed `.nomedia` file of the
        folders of `movies/` without a listed video of their own."""
        raise NotImplementedError

    @cached_property
    def _single_films(self) -> set[str]:
        """The folders of `movies/` with a listed video of their own."""
        raise NotImplementedError

    @cached_property
    def decided(self) -> frozenset[str]:
        """The names of the folders of `movies/` that the listing decides:
        each folder with a listed video outside `extras/` in it or below
        it, or with a listed `extras/.nomedia` file."""
        raise NotImplementedError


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
        raise NotImplementedError

    @cached_property
    def kind(self) -> str:
        """The kind of the folder: the kind of its library folder (`_role`),
        an `extras` folder, a season, a sub folder of a film (`film-sub`),
        or `unknown`."""
        raise NotImplementedError

    @cached_property
    def _role(self) -> str:
        """The kind of the library folder of the folder: `show`, `film`,
        `collection`, `collection-film`, or `unknown` for a folder of
        `movies/` that the listing does not decide."""
        raise NotImplementedError

    @cached_property
    def key(self) -> tuple[str, int | None] | None:
        """The name and the year of a library folder, or None for a folder
        below a library folder."""
        raise NotImplementedError

    @cached_property
    def _key_words(self) -> tuple[str, str | None]:
        """The name and the year words of the folder name, without the
        order tag of a film of a collection."""
        raise NotImplementedError


def _is_video(path: str) -> bool:
    """Return whether the extension of a path, in lower case, names a
    video."""
    raise NotImplementedError

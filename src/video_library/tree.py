"""The listed folders of `shows/` and `movies/`, read from a drive listing
alone."""

from functools import cached_property

from video_library.listing import (
    DriveListing,
)
from video_library.paths import (
    read_path,
)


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


class Folder:
    """A node of a `LibraryTree`: 1 folder below `shows/` or `movies/`."""

    def __init__(self, tree: LibraryTree, path: str) -> None:
        self.path = path
        self._tree = tree

    @cached_property
    def folders(self) -> list['Folder']:
        """The nodes directly below the folder, in path order."""
        return self._tree.sub_folders.get(self.path, [])

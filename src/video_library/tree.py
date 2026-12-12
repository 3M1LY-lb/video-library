"""The listed folders of `shows/` and `movies/`, read from a drive listing
alone."""

from functools import cached_property

from video_library.listing import (
    DriveListing,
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
        raise NotImplementedError

    @cached_property
    def _folder_paths(self) -> list[str]:
        """The folders of `_homes` below `shows/` and `movies/`, and each
        folder below the side folder that holds them, each once, in path
        order."""
        raise NotImplementedError

    @cached_property
    def _homes(self) -> dict[str, str]:
        """Each listed path with the path of the folder that holds it: a
        listed folder holds itself, and a listed file holds its parent
        folder, also when the listing has no line for that folder."""
        raise NotImplementedError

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
        raise NotImplementedError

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
        raise NotImplementedError

    @cached_property
    def sub_folders(self) -> dict[str, list['Folder']]:
        """The nodes directly below each folder, in path order, by the path
        of that folder."""
        raise NotImplementedError

    @cached_property
    def outside(self) -> list[str]:
        """Each listed path that no node holds: a path off both sides, a
        side folder itself, and a file directly in a side folder. The listed
        folders come first, then the listed files."""
        raise NotImplementedError


class Folder:
    """A node of a `LibraryTree`: 1 folder below `shows/` or `movies/`."""

    def __init__(self, tree: LibraryTree, path: str) -> None:
        self.path = path
        self._tree = tree

    @cached_property
    def folders(self) -> list['Folder']:
        """The nodes directly below the folder, in path order."""
        raise NotImplementedError

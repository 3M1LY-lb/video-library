"""The library files that one plan table leaves in its folders."""

from functools import cached_property

from .listing import DriveListing
from .paths import read_path
from .plan_rows import PlanRows


class Standing:
    """The files that stand in the library folders of a plan after a run
    of it, apart from the files that its rows move, keep or take away. A
    row with an open ruling does none of these.

    Parameters
    ----------
    library
        The listed files of the library.
    own
        The rows of the plan table.
    """

    def __init__(self, library: DriveListing, own: PlanRows) -> None:
        self._library = library
        self._own = own

    @cached_property
    def paths(self) -> list[str]:
        """The paths of `_files` in a folder of `_folders`, without each
        path of `_row_paths`, in the order of `_files`."""
        return [
            path
            for path in self._files
                if read_path(path).folder in self._folders
                and path.casefold() not in self._row_paths
        ]  # fmt: skip

    @property
    def case_pairs(self) -> list[tuple[str, str]]:
        """Each library folder, or folder in it, that stays and differs from
        a folder of the plan only in letter case, with that folder."""
        raise NotImplementedError

    def holds(self, path: str) -> bool:
        """Return whether the library lists `path`, with case ignored."""
        return path.casefold() in map(str.casefold, self._files)

    @property
    def _files(self) -> list[str]:
        """The path of each file of the library."""
        return [listed.path for listed in self._library.files]

    @cached_property
    def _folders(self) -> set[str]:
        """The library folders that the plan moves or creates a file in."""
        return {
            place.folder
            for place in map(read_path, self._own.library_paths)
                if place.folder
        }  # fmt: skip

    @cached_property
    def _row_paths(self) -> set[str]:
        """The paths of the rows without an open ruling, with case
        folded."""
        return {path.casefold() for path in self._own.paths}

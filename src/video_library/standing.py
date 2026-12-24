"""The library files that one plan table leaves in its folders."""

from functools import cached_property

from .library import folders_of
from .listing import DriveListing
from .paths import is_video, read_path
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
        """The paths of `_staying`, each with its folder in the spelling of
        `_folders`. A drive that ignores case takes 2 folder names that
        differ only in case as 1 folder."""
        return [
            f'{self._folders.get(folder.casefold(), folder)}/{name}'
            for folder, _, name in (
                path.rpartition('/') for path in self._staying
            )
        ]

    @property
    def case_pairs(self) -> list[tuple[str, str]]:
        """Each library folder, or folder in it, that stays and differs from
        a folder of the plan only in letter case, with that folder."""
        return [
            (folder, self._folders[folder.casefold()])
            for folder in dict.fromkeys(
                folder
                for path in [*self._staying, *self._own.kept]
                for folder in _library_folders(path)
            )
                if self._folders.get(folder.casefold(), folder) != folder
        ]  # fmt: skip

    @property
    def videos(self) -> list[str]:
        """The path of each video below `shows/` or `movies/`."""
        return [
            path
            for path in self._files
                if is_video(path) and read_path(path.casefold()).side
        ]  # fmt: skip

    def holds(self, path: str) -> bool:
        """Return whether the library lists `path`, with case ignored."""
        return path.casefold() in map(str.casefold, self._files)

    @cached_property
    def _files(self) -> list[str]:
        """The path of each file of the library."""
        return [listed.path for listed in self._library.files]

    @cached_property
    def _staying(self) -> list[str]:
        """The paths of `_files` in a folder of `_folders`, without each
        path of `_row_paths`, in the order of `_files`."""
        return [
            path
            for path in self._files
                if path.casefold() not in self._row_paths
                and any(
                    folder.casefold() in self._folders
                    for folder in _library_folders(path)
                )
        ]  # fmt: skip

    @cached_property
    def _folders(self) -> dict[str, str]:
        """The library folders that the plan moves or creates a file in, and
        the folders of these files, by their names with case folded."""
        return {
            folder.casefold(): folder
            for path in self._own.library_paths
                if read_path(path).side
            for folder in _library_folders(path)
        }  # fmt: skip

    @cached_property
    def _row_paths(self) -> set[str]:
        """The paths of the rows without an open ruling, with case
        folded."""
        return {path.casefold() for path in self._own.paths}


def _library_folders(path: str) -> list[str]:
    """Return the library folder of `path`, then each folder in it that
    leads to the file."""
    return folders_of(path)[1:]

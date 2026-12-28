"""The listed videos that a run of `inspect` reads."""

from functools import cached_property

from .controls import quoted_if_needed
from .listing import DriveListing, ListedFile
from .paths import in_removed, is_video
from .wholefile import SHOWN_PATH


class VideoScope:
    """The listed videos of a library, and those in scope of 1 run.

    Parameters
    ----------
    listing
        The listed paths.
    noun
        The name of the listing in a stop line, such as `save file`.
    folders
        The listed folders that hold the videos in scope, or none for each
        listed video.
    """

    def __init__(
        self, listing: DriveListing, noun: str, folders: list[str]
    ) -> None:
        self._listing = listing
        self._noun = noun
        self._folders = folders

    @cached_property
    def videos(self) -> list[ListedFile]:
        """The videos in scope.

        Raises
        ------
        ValueError
            A folder of the scope is not listed, or the listing has a fault.
        """
        # An unlisted folder stops the run also without a listed video.
        if not self._starts:
            return self._listed
        return [
            video
            for video in self._listed
                if video.path.startswith(self._starts)
        ]  # fmt: skip

    @cached_property
    def _starts(self) -> tuple[str, ...]:
        """The start of each path below a folder of the scope. Raises
        ValueError for a folder that is not listed."""
        folders = [folder.rstrip('/') for folder in self._folders]
        for folder in folders:
            if folder not in self._listing.folders:
                name = quoted_if_needed(folder, SHOWN_PATH)
                raise ValueError(
                    f'no listed folder {name}; give --path as the '
                    f'{self._noun} lists it, such as shows/show.x'
                )
        return tuple(f'{folder}/' for folder in folders)

    @cached_property
    def _listed(self) -> list[ListedFile]:
        """The listed videos that `plan` gives a row."""
        return [
            file
            for file in self._listing.files
                if is_video(file.path) and not in_removed(file.path)
        ]  # fmt: skip

    @cached_property
    def listed_cells(self) -> set[tuple[str, str]]:
        """The path and the size of each listed video, in scope or not, as
        the cells of a table hold them."""
        return {(video.path, str(video.size)) for video in self._listed}

"""The listing and the catalog that tidy 1 folder of a library.

`tidy` reads only the save file and the TMDb cache. It does not walk a
drive, and it does not use the network.
"""

from pathlib import Path

from .batch import SaveFile
from .tmdb import Cache

# The side folders whose title folders tidy plans.
_SIDES = frozenset(('shows',))


class Tidy:
    """The tidy of 1 title folder of a library, such as `shows/x`, from the
    save file of the library and the TMDb cache."""

    def __init__(self, folder: str, batch: SaveFile, cache: Cache) -> None:
        self._folder = folder
        self._batch = batch
        self._cache = cache

    def write(self, out: Path) -> None:
        raise NotImplementedError

    @property
    def _listing(self) -> list[str]:
        raise NotImplementedError

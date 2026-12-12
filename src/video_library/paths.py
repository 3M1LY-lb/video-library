"""The place of a relative path in the library: its library folder and the
path below that folder."""

from collections.abc import Collection
from typing import NamedTuple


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
    raise NotImplementedError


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
        raise NotImplementedError

    @property
    def name(self) -> str:
        """The last part of `inner`."""
        raise NotImplementedError

    @property
    def in_extras(self) -> bool:
        """Whether `inner` lies in the `extras/` folder of `folder`."""
        raise NotImplementedError

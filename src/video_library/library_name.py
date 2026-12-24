"""The library name of a title, and the pin that gives it to a title."""

from .tmdb import Cache, Entry


class LibraryName:
    """The library name `name` of a show or a film. `kind` is the kind of the
    cache, `tv` or `movie`."""

    def __init__(self, name: str, kind: str, cache: Cache) -> None:
        self._name = name
        self._kind = kind
        self._cache = cache

    def is_of_other(self, entry: Entry) -> bool:
        """Return whether a pin gives the name to another title. A pin stays
        in the cache after its folder is gone or has another name.

        Parameters
        ----------
        entry
            The cache entry of the title that takes the name.

        Returns
        -------
        bool
            Whether the cache reads a new folder of the name as another
            title than `entry`, because of a pin.

        Raises
        ------
        OSError
            The cache cannot be read.
        ValueError
            The cache holds a fault.
        """
        raise NotImplementedError

    @property
    def _is_pinned(self) -> bool:
        """Whether a pin holds the name, with or without its year."""
        raise NotImplementedError

    @property
    def _folder(self) -> object:
        """The title that the cache finds by the name."""
        raise NotImplementedError

    def pin(self, entry: Entry) -> str:
        """Return the command that gives the name to a title.

        Parameters
        ----------
        entry
            The cache entry of the title.

        Returns
        -------
        str
            The `lookup pin` command, which also replaces another id.
        """
        raise NotImplementedError

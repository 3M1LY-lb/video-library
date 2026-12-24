"""The library name of a title, and the pin that gives it to a title."""

from .film_folder import FilmFolder
from .folder_name import FolderName
from .show_folder import ShowFolder
from .tmdb import Cache, Entry, pin_command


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
        return self._is_pinned and self._folder.holds(entry) is False

    @property
    def _is_pinned(self) -> bool:
        """Whether a pin holds the name, with or without its year."""
        return bool(self._pinned_names)

    @property
    def _pinned_names(self) -> list[str]:
        """The name and the name without its year, each when a pin holds
        it."""
        return [
            name
            for name in (self._name, FolderName(self._name).words)
                if self._cache.is_pinned(self._kind, name)
        ]  # fmt: skip

    @property
    def pinned_id(self) -> int:
        """The TMDb id of the pin of the name, or else of the name without
        its year. Only a name of `is_of_other` has it."""
        return self._cache.find(self._kind, self._pinned_names[0], None)

    @property
    def _folder(self) -> FilmFolder | ShowFolder:
        """The title that the cache finds by the name."""
        folder = FilmFolder if self._kind == 'movie' else ShowFolder
        return folder(self._name, self._cache)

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
        return pin_command(
            self._name,
            entry.id,
            kind='film' if self._kind == 'movie' else 'tv',
            replace=True,
        )

"""The library name of a film, from its cache entry and its name."""

from .names import slug


class FilmTitle:
    """The title of 1 film as the library names it.

    Parameters
    ----------
    title
        The title of the cache entry of the film.
    year
        The year of the cache entry, or None.
    name_year
        The year word of the given name of the film, or None.
    """

    def __init__(
        self, title: str, year: int | None, name_year: int | None
    ) -> None:
        self._raw_title = title
        self._year = year
        self._name_year = name_year

    @property
    def name(self) -> str:
        """The folder name of the film: the slug of the title, then a dot
        and the year; the slug alone without a year, and an empty text for
        an empty slug."""
        if self._words and self._folder_year:
            return f'{self._words}.{self._folder_year}'
        return self._words

    @property
    def _words(self) -> str:
        """The slug of the title."""
        return slug(self._raw_title)

    @property
    def _folder_year(self) -> int | None:
        """The year of the cache entry, or else the year word of the given
        name, or None. The year word can repeat the last word of the title,
        and is then no year."""
        if self._words.endswith(f'.{self._name_year}'):
            return self._year
        return self._year or self._name_year

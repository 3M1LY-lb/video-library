"""The library name of a film, from its cache entry and its name."""

from .folder_name import FolderName
from .names import holds_sample, slug
from .tmdb import Entry, pin_command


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


def misread_question(entry: Entry, name: str, label: str) -> str:
    """Return the question of a film whose name Kodi does not read whole.

    Parameters
    ----------
    entry
        The cache entry of the film.
    name
        The name that the film takes.
    label
        The label of the copy, or an empty text.

    Returns
    -------
    str
        The question with a rule by hand and a pin as its way out, or an
        empty text for a name that Kodi reads whole.
    """
    reading = FolderName(name).misreading
    if not reading:
        return ''
    cause = ', because of the word sample' if holds_sample(name) else ''
    label_key = f'label = "{label}" and ' if label else ''
    pin = pin_command(None, entry.id, kind='film')
    return (
        f"question: the database title '{entry.title}' gives the film the "
        f'name {name}, and Kodi reads {reading} from it{cause}: write the rule '
        f'of the film by hand, with {label_key}a movie name that holds the '
        'year and no 3D part, and that Kodi reads whole, then pin that name '
        f"with '{pin}'"
    )


def year_words(entry: Entry) -> str:
    """Return the words of a question for the year of a title.

    Parameters
    ----------
    entry
        The cache entry of the title.

    Returns
    -------
    str
        ` of <year>`, or ` without a year`.
    """
    return f' of {entry.year}' if entry.year else ' without a year'

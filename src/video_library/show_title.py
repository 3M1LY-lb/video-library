"""The library name of a show, from its cache entry, its given name, and the
other shows of the library, and the rule keys of the show."""

from collections.abc import Collection

from .folder_name import FolderName
from .kodi import clean_title
from .names import holds_sample, slug
from .records import record_fields
from .tmdb import Entry

# Why a show cannot take its library name, in the words of a question.
_MISREAD = 'Kodi does not read the library name of the show whole'
_SAMPLE = 'check refuses the word sample in the library name of the show'
_NO_YEAR = (
    'the cache holds no year of the show, and Kodi takes the last word of its '
    'library name for the year'
)


class ShowTitle:
    """The title of 1 show as the library names it.

    Parameters
    ----------
    title
        The title of the cache entry of the show.
    year
        The year of the cache entry, or None.
    name_year
        The year word of the given name of the show, or None.
    others
        The folder name of each other show of the library.
    """

    def __init__(
        self,
        title: str,
        year: int | None,
        name_year: int | None,
        others: Collection[str],
    ) -> None:
        self._raw_title = title
        self._year = year
        self._name_year = name_year
        self._others = others

    @property
    def name(self) -> str:
        """The folder name of the show: the slug of the title, then a dot
        and the year when another show has the same name or the slug ends
        in a year word; the slug alone without a year, and an empty text
        for an empty slug."""
        if self._words and self._folder_year and self._takes_year:
            return f'{self._words}.{self._folder_year}'
        return self._words

    @property
    def _words(self) -> str:
        """The slug of the title."""
        return slug(self._raw_title)

    @property
    def _folder_year(self) -> int | None:
        """The year of the cache entry, or else the year word of the given
        name, or None. The name can repeat the last word of a title that
        ends in a year word, so such a title takes no year of the name."""
        if self._ends_in_year:
            return self._year
        return self._year or self._name_year

    @property
    def _takes_year(self) -> bool:
        """Whether the name needs the year of the show."""
        return self._ends_in_year or self._has_namesake

    @property
    def _ends_in_year(self) -> bool:
        """Whether a reader of the slug of the title takes its last word
        for the year of the show, as in `show.1999`."""
        return FolderName(self._words).year is not None

    @property
    def _has_namesake(self) -> bool:
        """Whether another show has the slug of the title as its folder
        name, read without its year."""
        return any(
            FolderName(other).words == self._words for other in self._others
        )

    @property
    def is_unfit(self) -> bool:
        """Whether a show cannot take the name."""
        return bool(self._cause)

    @property
    def _cause(self) -> str:
        """Why a show cannot take the name, or an empty text."""
        if FolderName(self.name).misread_title:
            return _MISREAD
        if holds_sample(self.name):
            return _SAMPLE
        return _NO_YEAR if self._lacks_year else ''

    @property
    def _lacks_year(self) -> bool:
        """Whether a reader of the name takes the last word of the title for
        the year of the show, because the cache entry holds none."""
        return self._ends_in_year and self._year is None

    def question(
        self, ident: int, path: str | None = None, held: str = ''
    ) -> list[str]:
        """Return the question of a name that a show cannot take.

        Parameters
        ----------
        ident
            The TMDb id of the show.
        path
            The folder that holds the show, or None for an arrival.
        held
            The words of the question on the name of that folder, or an empty
            text.

        Returns
        -------
        list[str]
            The fields of the question, with the title, the name, and what
            Kodi reads from the name; empty for a name that a show can take.
        """
        if not self.is_unfit:
            return []
        cause = f'{self._cause}{held}'
        return record_fields(
            ': '.join(('question', cause, self._ways(ident))),
            path=path,
            title=self._raw_title,
            name=self.name,
            **self._reading,
        )

    def _ways(self, ident: int) -> str:
        """Return the steps that end the question of the show `ident`."""
        hand = (
            'write the rule of the show by hand, with another show name that '
            'Kodi reads whole and without the word sample, so that the folder '
            'and its episode files take that name, then pin that name with '
            f"'lookup pin --kind tv --name <show> --id {ident}'"
        )
        if self._cause != _NO_YEAR:
            return hand
        return (
            'look up the show and hand over an answer that holds its year '
            f"with 'lookup take', or {hand}"
        )

    @property
    def _reading(self) -> dict[str, str | None]:
        """The title and the year that Kodi reads from the name, by the field
        of each; empty for a name that `check` refuses because of a word."""
        if self._cause == _SAMPLE:
            return {}
        title, year = clean_title(self.name)
        return {'reads': title, 'year': year or None}


def show_keys(name: str, entry: Entry) -> dict[str, str | int]:
    """Return the keys that each rule of a show holds.

    Parameters
    ----------
    name
        The library name of the show.
    entry
        The cache entry of the show.

    Returns
    -------
    dict[str, str | int]
        The keys `show`, `regular_seasons` and `tmdb`, in this order.

    Raises
    ------
    OSError
        The file of the entry cannot be read.
    ValueError
        The file breaks the entry form.
    """
    return {
        'show': name,
        'regular_seasons': entry.regular_seasons,
        'tmdb': entry.id,
    }

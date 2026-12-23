"""The show of a show folder, as the TMDb cache finds it by the name of the
folder."""

from collections.abc import Iterator
from functools import cached_property

from .folder_name import FolderName
from .tmdb import Absent, Cache, Expired, Miss, pin_command

# 1 reading of a name: its words, and its year or None.
Name = tuple[str, int | None]


class ShowFolder:
    """The show of 1 show folder.

    A name that ends in a year word has 2 readings: the words before the
    year word with that year, and the whole name without a year. A pin of
    the whole name, or else a pin of the words, settles the reading.
    """

    def __init__(self, name: str, cache: Cache) -> None:
        self._name = name
        self._cache = cache

    @property
    def id(self) -> int:
        """The TMDb id of the show. Raises as `show_id` does."""
        raise NotImplementedError

    @cached_property
    def _ids(self) -> dict[str, int]:
        """The `_show_ids` of the folder name."""
        raise NotImplementedError

    @cached_property
    def _folder_name(self) -> FolderName:
        """The name, read for its words and its year word."""
        raise NotImplementedError

    @property
    def year(self) -> int | None:
        """The year word of the name, or None."""
        raise NotImplementedError

    @property
    def question(self) -> str:
        """The question of a year word with a show for each reading, with
        the pin that settles each, or an empty text."""
        raise NotImplementedError


def show_id(cache: Cache, names: list[Name]) -> int:
    """Return the TMDb id of the show that has 1 of `names`.

    Parameters
    ----------
    cache
        The cache of TMDb facts.
    names
        The names that the show can have, the most exact first.

    Returns
    -------
    int
        The id of the one show that the readings of `names` find.

    Raises
    ------
    Miss
        No reading finds a show, or 2 readings find 2 shows. Or a reading
        finds 2 shows, an expired show, or, before a show is found, an
        entry that can be the show.
    OSError
        The cache cannot be read.
    ValueError
        The cache holds a fault, or a pin of another year than the name.
    """
    raise NotImplementedError


def _only_id(cache: Cache, ids: dict[str, int]) -> int:
    """Return the one id of `ids`. Raises `Miss` with the candidates for 2
    or more."""
    raise NotImplementedError


def _show_ids(cache: Cache, names: list[Name]) -> dict[str, int]:
    """Return the id of each show that a reading of `names` finds, by the
    name that a pin of the first such reading takes. Raises as `show_id`
    does, but not for 2 readings with 2 shows."""
    raise NotImplementedError


def _readings(cache: Cache, names: list[Name]) -> Iterator[Name]:
    """Yield the readings of each of `names`: the words with their year,
    then the words and the year as 1 title. A pin leaves only its own
    reading, and the pin of the title goes first."""
    raise NotImplementedError

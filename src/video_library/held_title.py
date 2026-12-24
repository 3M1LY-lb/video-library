"""The TMDb title that a held folder can hold, by the title and the year of
its name. A year decides only between 2 entries of 1 title."""

from .tmdb import Cache, Entry


def held_id(cache: Cache, kind: str, name: str, year: int | None) -> int:
    """Return the TMDb id of the title that a held folder can hold.

    Parameters
    ----------
    cache
        The cache of TMDb facts.
    kind
        `tv` or `movie`.
    name
        The title that the folder name gives.
    year
        The year of the folder name, or None.

    Returns
    -------
    int
        The id that `Cache.find` finds, or else the id of the one entry of
        `held_entries`.

    Raises
    ------
    Miss
        No entry fits, or 2 or more fit: then the miss holds 1 `candidate`
        record per entry.
    OSError
        The cache cannot be read.
    ValueError
        The cache holds a fault, or a pin of another year than `year`.
    """
    raise NotImplementedError


def held_entries(
    cache: Cache, kind: str, name: str, year: int | None
) -> list[Entry]:
    """Return each entry whose title a held folder can hold, pins aside.
    Takes the parameters of `held_id`, and raises as `Cache.named` does."""
    raise NotImplementedError


def held_by_year(
    cache: Cache, kind: str, name: str, year: int | None, entry: Entry
) -> bool | None:
    """Return whether a held folder with a pin of another year holds the
    title of `entry`: the pin settles only what the years leave open. None
    stands for 2 or more entries that fit. Takes the parameters of `held_id`,
    and raises as `Cache.named` does."""
    raise NotImplementedError

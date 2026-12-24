"""The TMDb title that a held folder can hold, by the title and the year of
its name. A year decides only between 2 entries of 1 title."""

from .names import joined
from .tmdb import Cache, Entry, Expired, Miss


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
    try:
        return cache.find(kind, name, year)
    except Expired:
        raise
    except Miss as miss:
        entries = held_entries(cache, kind, name, year)
        if len(miss.lines) > 1 or not entries:
            raise
    if len(entries) > 1:
        raise Miss(*(entry.candidate for entry in entries))
    return entries[0].id


def held_by_year(
    cache: Cache, kind: str, name: str, year: int | None, entry: Entry
) -> bool | None:
    """Return whether a held folder with a pin of another year holds the
    title of `entry`: the pin settles only what the years leave open. None
    stands for 2 or more entries that fit. Takes the parameters of `held_id`,
    and raises as `Cache.named` does."""
    ids = [held.id for held in held_entries(cache, kind, name, year)]
    if entry.id not in ids:
        return False
    return True if len(ids) == 1 else None


def held_entries(
    cache: Cache, kind: str, name: str, year: int | None
) -> list[Entry]:
    """Return each entry whose title a held folder can hold, pins aside. A
    name such as `wordword` joins the words of each title that fits, and the
    year decides only between the entries of 1 title. Takes the parameters of
    `held_id`, and raises as `Cache.named` does."""
    named = cache.named(kind, name)
    wanted = joined(name)
    titles = {
        title
        for entry in named
        for title in entry.names
            if joined(title) == wanted
    }  # fmt: skip
    held = [
        entry
        for title in titles
        for entry in _of_year(
            [entry for entry in named if title in entry.names], year
        )
    ]
    return [entry for entry in named if entry in held]


def _of_year(entries: list[Entry], year: int | None) -> list[Entry]:
    """Return the entries of 1 title that a folder of the year `year` can
    hold: a side without a year fits each year, but an entry that states
    `year` goes before an entry without a year."""
    stated = [entry for entry in entries if year in (None, entry.year)]
    return stated or [entry for entry in entries if entry.year is None]

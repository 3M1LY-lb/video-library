"""The show of a show folder, as the TMDb cache finds it by the name of the
folder."""

import re
from collections.abc import Callable, Collection, Iterable, Iterator
from functools import cached_property, partial

from .controls import quoted
from .episode_name import CODE
from .folder_name import FolderName
from .held_title import held_by_year, held_id
from .names import holds_sample, joined, slug
from .show_title import ShowTitle
from .tmdb import Absent, Cache, Entry, Expired, Miss, OtherYear, pin_command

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
        return _only_id(self._cache, self._ids)

    @cached_property
    def _ids(self) -> dict[str, int]:
        """The `_show_ids` of the folder name."""
        return _show_ids(
            self._cache,
            [(self._folder_name.words, self._folder_name.year)],
            partial(held_id, self._cache),
        )

    @cached_property
    def _folder_name(self) -> FolderName:
        """The name, read for its words and its year word."""
        return FolderName(self._name)

    @property
    def year(self) -> int | None:
        """The year word of the name, or None."""
        return self._folder_name.year

    def holds(self, entry: Entry) -> bool | None:
        """Return whether the folder holds the show of `entry`.

        Parameters
        ----------
        entry
            The cache entry of the show.

        Returns
        -------
        bool | None
            Whether the cache finds the show for the name. Where the cache
            finds no single show, the year decides. None stands for a folder
            that can hold another show.

        Raises
        ------
        OSError
            The cache cannot be read.
        ValueError
            The cache holds a fault.
        """
        same = self._same_year(entry)
        try:
            return self.id == entry.id
        except Miss as miss:
            # Several candidates of 1 year: the year tells none of them.
            return None if same and len(miss.lines) > 1 else same
        except OtherYear:
            if not self._has_title(entry):
                return None
            return held_by_year(
                self._cache,
                'tv',
                self._folder_name.words,
                self.year,
                entry,
            )

    def _same_year(self, entry: Entry) -> bool | None:
        """Return whether the year word of the name is the year of the show
        of `entry`. None stands for a year that is not known, and for words
        that are no title of the show: the year word can then be the last
        word of the title."""
        if not self._has_title(entry) or None in (self.year, entry.year):
            return None
        return self.year == entry.year

    def _has_title(self, entry: Entry) -> bool:
        """Return whether the words of the name are a title of `entry`."""
        return joined(self._folder_name.words) in entry.joined_names

    def differs_by_article(self, entry: Entry) -> bool:
        """Return whether only an English article tells the name from a
        title of `entry`, and no other title of the cache fits the name.

        Parameters
        ----------
        entry
            The cache entry of the show.

        Returns
        -------
        bool
            Whether the 2 names are equal without the article, or with `the` at
            the end, and no pin and no cache entry settles the folder.

        Raises
        ------
        OSError
            The cache cannot be read.
        ValueError
            The cache holds a fault.
        """
        name = self._folder_name
        differs = name.differs_by_article(entry.names, entry.year)
        return differs and not self._is_known

    def has_unknown_year(self, entry: Entry) -> bool:
        """Return whether the words of the name are a title of a show, and
        its year is one that no cache entry of that title fits.

        Parameters
        ----------
        entry
            The cache entry of the show.

        Returns
        -------
        bool
            Whether the name has a title and another year than `entry`, and
            the cache does not tell which show has that year.

        Raises
        ------
        OSError
            The cache cannot be read.
        ValueError
            The cache holds a fault.
        """
        return self._same_year(entry) is False and not self._is_known

    @property
    def _is_known(self) -> bool:
        """Whether the cache finds 1 show for the name."""
        try:
            return bool(self.id)
        except (Miss, OtherYear):
            return False

    def library_name(self, entry: Entry, others: list[str]) -> str:
        """Return the name that the library gives the folder.

        Parameters
        ----------
        entry
            The cache entry of the show.
        others
            The name of each other folder directly in `shows/`.

        Returns
        -------
        str
            The name of the `ShowTitle` of the show.
        """
        return self._show_title(entry, others).name

    def _show_title(self, entry: Entry, others: list[str]) -> ShowTitle:
        """Return the title of the show of `entry` beside the show folders
        `others`."""
        return ShowTitle(entry.title, entry.year, self.year, others)

    def hand_name(
        self, entry: Entry, others: list[str], videos: Iterable[str]
    ) -> str:
        """Return the name by hand that the folder keeps in place of its
        library name.

        Parameters
        ----------
        entry
            The cache entry of the show.
        others
            The name of each other folder directly in `shows/`.
        videos
            The paths of the episode files of the folder.

        Returns
        -------
        str
            The name of the folder, when a show cannot take the library name
            (`ShowTitle.is_unfit`), and the name of the folder is another
            name without a `_hand_fault`; or an empty text.

        Raises
        ------
        OSError
            The cache cannot be read.
        ValueError
            The cache folder is a symbolic link.
        """
        title = self._show_title(entry, others)
        if not title.is_unfit or title.name == self._name:
            return ''
        return '' if self._hand_fault(entry, others, videos) else self._name

    def _hand_fault(
        self, entry: Entry, others: list[str], videos: Iterable[str]
    ) -> str:
        """Return why the name of the folder is no name by hand for the show
        of `entry`, or an empty text."""
        if slug(self._name) != self._name:
            return 'it is not dotted words of a-z and 0-9'
        if self._folder_name.misread_title:
            return 'Kodi does not read it whole'
        if holds_sample(self._name):
            return 'check refuses the word sample in it'
        if self._is_name_of_other(entry, others):
            return 'it is the library name of another show'
        if None not in (self.year, entry.year) and self.year != entry.year:
            return 'its year word is not the year of the show'
        if not any(
            re.match(
                rf'{re.escape(self._name)}\.{CODE}\.',
                slug(video.rpartition('/')[2]),
            )
            for video in videos
        ):
            return 'no episode file name starts with it and an episode code'
        return ''

    def _is_name_of_other(self, entry: Entry, others: list[str]) -> bool:
        """Return whether the name of the folder is the library name of
        another show of the cache than the show of `entry`."""
        # Beside this folder, the other show can need its year.
        return any(
            show.id != entry.id
            and slug(self._name)
            in (
                self.library_name(show, others),
                self.library_name(show, [*others, self._name]),
            )
            for show in self._named_shows
        )

    @property
    def _named_shows(self) -> list[Entry]:
        """Each show of the cache with the title of the words of the name, or
        of the whole name: its year word can be the last word of a title."""
        return [
            *self._cache.named('tv', self._folder_name.words),
            *self._cache.named('tv', self._name),
        ]

    def name_question(
        self, entry: Entry, others: list[str], videos: Collection[str]
    ) -> list[str]:
        """Return the question of a show that cannot take its library name
        and keeps no name by hand.

        Parameters
        ----------
        entry
            The cache entry of the show.
        others
            The name of each other folder directly in `shows/`.
        videos
            The paths of the episode files of the folder.

        Returns
        -------
        list[str]
            The fields of the `ShowTitle.question` with the path of the
            folder; empty without a question.

        Raises
        ------
        OSError
            The cache cannot be read.
        ValueError
            The cache folder is a symbolic link.
        """
        title = self._show_title(entry, others)
        if not title.is_unfit or self.hand_name(entry, others, videos):
            return []
        held = self._held_words(entry, others, videos)
        return title.question(entry.id, f'shows/{self._name}', held)

    def _held_words(
        self, entry: Entry, others: list[str], videos: Collection[str]
    ) -> str:
        """Return the words of the question on the `_hand_fault` of the name
        of the folder; an empty text for the library name of the show, with or
        without the year word of the folder."""
        name = self.library_name(entry, others)
        if slug(self._name) in (name, f'{name}.{self.year}'):
            return ''
        fault = self._hand_fault(entry, others, videos)
        return f'; tidy does not keep the folder name, because {fault}'

    @property
    def question(self) -> str:
        """The question of a year word with a show for each reading, with
        the pin that settles each, or an empty text."""
        try:
            ids = self._ids
        except ValueError:
            return ''
        if len(ids) < 2:
            return ''
        return (
            'question: the year word of a folder does not tell its show: '
            + ', or '.join(pin_command(*reading) for reading in ids.items())
        )


def hand_note(name: str, title: str) -> str:
    """Return the note of a show that keeps a name by hand.

    Parameters
    ----------
    name
        The name by hand.
    title
        The title of the cache entry of the show.

    Returns
    -------
    str
        The note, with the title in the form that `quoted` gives.
    """
    return (
        f'note: the show keeps the name {name} by hand, because the show cannot '
        f'take the library name of the database title {quoted(title)}'
    )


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
    return _only_id(cache, _show_ids(cache, names, cache.find))


def _only_id(cache: Cache, ids: dict[str, int]) -> int:
    """Return the one id of `ids`. Raises `Miss` with the candidates for 2
    or more."""
    if len(ids) > 1:
        raise Miss(
            *(cache.entry('tv', ident).candidate for ident in ids.values())
        )
    return next(iter(ids.values()))


def _show_ids(
    cache: Cache,
    names: list[Name],
    find: Callable[[str, str, int | None], int],
) -> dict[str, int]:
    """Return the id of each show that `find` gives for a reading of
    `names`, by the name that a pin of the first such reading takes.
    Raises as `show_id` does, but not for 2 readings with 2 shows."""
    ids: dict[str, int] = {}
    misses: list[Miss] = []
    for name, year in _readings(cache, names):
        try:
            ident = find('tv', name, year)
        except Absent as miss:
            misses.append(miss)
        except Miss as miss:
            if not ids or isinstance(miss, Expired) or len(miss.lines) > 1:
                raise
        else:
            if ident not in ids.values():
                ids[name] = ident
    if not ids:
        raise misses[0]
    return ids


def _readings(cache: Cache, names: list[Name]) -> Iterator[Name]:
    """Yield the readings of each of `names`: the words with their year,
    then the words and the year as 1 title. A pin leaves only its own
    reading, and the pin of the title goes first. Without words, only a pin
    reads the year as the title."""
    for words, year in names:
        whole = f'{words} {year}'
        if year is not None and cache.is_pinned('tv', whole):
            yield whole, None
            continue
        yield words, year
        if words and year is not None and not cache.is_pinned('tv', words):
            yield whole, None

"""The film of a film folder, as the TMDb cache finds it by the name of the
folder, and the videos of the folder."""

from collections.abc import Iterable
from contextlib import suppress
from functools import cached_property

from .film_title import FilmTitle
from .folder_name import FolderName, TitleRead
from .held_title import held_by_year, held_entries, held_id
from .library import count_3d_parts, is_3d_label
from .names import joined, slug
from .paths import is_video
from .tmdb import Cache, Entry, Miss, OtherYear


class FilmFolder:
    """The film of 1 film folder.

    `name` is the name of the folder; for a film of a collection, without
    its order tag.
    """

    def __init__(self, name: str, cache: Cache) -> None:
        self._name = name
        self._cache = cache

    @property
    def title(self) -> str:
        """The title of the name: with the words that Kodi cuts when
        `_fits_whole` holds, or else the title that Kodi reads."""
        return self._name_read[0]

    @cached_property
    def _name_read(self) -> tuple[str, str]:
        """The `title` and the year text of the name."""
        title, cut, year = self._title_read
        return (cut if cut and not self._fits_whole else title), year

    @cached_property
    def _title_read(self) -> TitleRead:
        """The titles and the year text of the name."""
        return FolderName(self._name).title_read

    @cached_property
    def _fits_whole(self) -> bool:
        """Whether a film of the cache fits the title with the words that
        Kodi cuts, or a pin of that title tells the film."""
        title, _, year = self._title_read
        whole = FilmFolder(self._name, self._cache)
        whole._name_read = (title, year)
        is_told = not self._is_pinned and whole.pinned_id is not None
        return is_told or bool(whole._fitting_films)

    @property
    def whole_title(self) -> str:
        """The title with the words that Kodi cuts before the year, when only
        the title that Kodi reads can find the film: no film fits the whole
        title, and no pin of the whole name tells the film. Else ''."""
        return self._unheld_title if self._title_read.year else ''

    @property
    def drops_undated_words(self) -> bool:
        """Whether the title that Kodi reads finds the film of a name without
        a year, but not the title with the words that Kodi cuts. Such a word
        can be a release word or a word of the title."""
        return not self._title_read.year and bool(self._unheld_title)

    @property
    def _unheld_title(self) -> str:
        """The title with the words that Kodi cuts, when no film fits it and
        no pin of the whole name tells the film. Else ''."""
        title, cut, _ = self._title_read
        if not cut or self._is_pinned or self._fits_whole:
            return ''
        return title

    @property
    def year(self) -> int | None:
        """The year of the name, or None."""
        return int(self._name_read[1]) if self._name_read[1] else None

    @property
    def id(self) -> int:
        """The TMDb id of the pin of the whole name; or else of the film of
        the title and the year of the name, or of the title alone when no
        film fits that year. Raises a miss of 2 or more `candidates`, and as
        `held_id` does."""
        if self._is_pinned:
            return self._cache.find('movie', self._name, None)
        if self.candidates:
            raise Miss(*(film.candidate for film in self.candidates))
        try:
            return self._dated_id
        except Miss as miss:
            if self.year is None or len(miss.lines) > 1:
                raise
        return self._cache.find('movie', self.title, None)

    @property
    def _dated_id(self) -> int:
        """The TMDb id of the film of the title and the year of the name, or
        else of the one film of `_ending_films`. Raises as `held_id` does."""
        try:
            return held_id(self._cache, 'movie', self.title, self.year)
        except Miss as miss:
            if len(miss.lines) > 1 or len(self._ending_films) != 1:
                raise
        return self._ending_films[0].id

    @property
    def _ending_films(self) -> list[Entry]:
        """Each film of the cache whose title and year are the words of a
        name without a year. The library name of a film ends in its year,
        and Kodi reads a year such as 1895 as a word of the title."""
        if self.year is not None:
            return []
        return [
            film
            for film in self._cache.named('movie', self._title_parts[0])
                if str(film.year) == self._title_parts[1]
        ]  # fmt: skip

    @property
    def _title_parts(self) -> tuple[str, str]:
        """The form of the title without its last word, and that word."""
        first_words, _, last_word = slug(self.title).rpartition('.')
        return first_words, last_word

    @property
    def _is_pinned(self) -> bool:
        """Whether a pin holds the whole name, with its year."""
        return self._cache.is_pinned('movie', self._name)

    @property
    def pinned_id(self) -> int | None:
        """The TMDb id of the pin of the whole name; or else of the pin of the
        title, but not of a film of another year; or None."""
        if self._is_pinned:
            return self._cache.find('movie', self._name, None)
        if self._cache.is_pinned('movie', self.title):
            with suppress(OtherYear):
                return self._cache.find('movie', self.title, self.year)
        return None

    @property
    def candidates(self) -> list[Entry]:
        """The films that the folder can hold: each of `_fitting_films` when
        2 or more fit and no pin tells the film, or an empty list. Raises as
        `Cache.named` does."""
        if self.pinned_id is not None or len(self._fitting_films) < 2:
            return []
        return self._fitting_films

    @property
    def _fitting_films(self) -> list[Entry]:
        """Each film of the cache that fits the name: by its title and its
        year, where a side without a year fits each year, or by a title that
        is the whole name. A title of the exact name goes before a title of
        which the name joins the words."""
        films = {
            film.id: film
            for film in (
                *self._dated_films,
                *self._ending_films,
                *self._whole_films,
            )
        }
        exact = [
            film
            for film in films.values()
                if self._title_forms.intersection(film.names)
        ]  # fmt: skip
        return exact or list(films.values())

    @property
    def _dated_films(self) -> list[Entry]:
        """Each film of the title of the name, but not of another year."""
        return [
            film
            for film in self._cache.named('movie', self.title)
                if None in (self.year, film.year) or film.year == self.year
        ]  # fmt: skip

    @property
    def _title_forms(self) -> set[str]:
        """The form of each title that the name can hold: the title, and the
        title with the year as a word; or, for a name without a year, the
        title without its last word."""
        if self.year is None:
            return {slug(self.title), self._title_parts[0]}
        return {slug(self.title), slug(f'{self.title} {self.year}')}

    @property
    def pin_name(self) -> str:
        """The name for a pin that tells the film of the folder: the whole
        name beside a pin of it, `candidates`, a film of `_whole_films`, or a
        `whole_title`, or else the title. A pin of the title to a film without
        a year fits each year."""
        if (
            self._is_pinned
            or self.candidates
            or self._whole_films
            or self.whole_title
        ):
            return self._name
        return self.title

    def holds(self, entry: Entry) -> bool | None:
        """Return whether the folder holds the film of `entry`.

        Parameters
        ----------
        entry
            The cache entry of the film.

        Returns
        -------
        bool | None
            Whether the cache finds the film for the name. None stands for 1
            of `candidates`, for a film that it finds beside a `whole_title`,
            or for a title of the film for which the cache finds no single
            film.

        Raises
        ------
        OSError
            The cache cannot be read.
        ValueError
            The cache holds a fault.
        """
        finds = self._finds(entry)
        return None if finds and self.whole_title else finds

    def _finds(self, entry: Entry) -> bool | None:
        """Return whether the cache finds the film of `entry` for the name.
        Unlike `holds`, a `whole_title` does not turn a find into None."""
        if self._is_pinned:
            return self.id == entry.id
        if entry.id in [film.id for film in self.candidates]:
            return None
        if self.has_year_word(entry):
            if self.pinned_id is not None:
                return self.pinned_id == entry.id
            return entry.id in [film.id for film in self._fitting_films]
        # The cache also finds a film of another year by the title alone.
        if self.year and entry.year and self.year != entry.year:
            return self._holds_other_year(entry)
        try:
            return self.id == entry.id
        except Miss:
            return None if joined(self.title) in entry.joined_names else False
        except OtherYear:
            return held_by_year(
                self._cache, 'movie', self.title, self.year, entry
            )

    def differs_by_article(self, entry: Entry) -> bool:
        """Return whether only an English article tells the name from a
        title of `entry`, and no other title of the cache fits the name.

        Parameters
        ----------
        entry
            The cache entry of the film.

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
        name = FolderName(self._name)
        differs = name.differs_by_article(entry.names, entry.year)
        return differs and not self._is_known

    @property
    def _is_known(self) -> bool:
        """Whether a pin of the whole name, or else the title and the year of
        the name, finds a film."""
        try:
            return self._is_pinned or bool(self._dated_id)
        except (Miss, OtherYear):
            return False

    def has_year_word(self, entry: Entry) -> bool:
        """Return whether the year word of the name is the last word of a
        title of the film, and no other film goes first: a pin tells the
        film, or no film fits the title and the year.

        Parameters
        ----------
        entry
            The cache entry of the film.

        Returns
        -------
        bool
            Whether the name, read whole, is a title of `entry`.

        Raises
        ------
        OSError
            The cache cannot be read.
        ValueError
            The cache folder is a symbolic link.
        """
        whole = joined(f'{self.title} {self.year}')
        if self.year is None or whole not in entry.joined_names:
            return False
        return self.pinned_id == entry.id or not held_entries(
            self._cache, 'movie', self.title, self.year
        )

    def _holds_other_year(self, entry: Entry) -> bool:
        """Return whether the folder holds the film of `entry` although the
        name gives another year: no film fits the year, and only a pin gives
        the film the name."""
        if held_entries(self._cache, 'movie', self.title, self.year):
            return False
        if joined(self.title) in entry.joined_names:
            return False
        return slug(self.title) in self._cache.pin_names('movie', entry.id)

    def library_name(self, entry: Entry) -> str:
        """Return the name that the library gives the folder.

        Parameters
        ----------
        entry
            The cache entry of the film.

        Returns
        -------
        str
            The name of the `FilmTitle` of the film. A year word of a title
            of the film gives no year.

        Raises
        ------
        OSError
            The cache cannot be read.
        ValueError
            The cache folder is a symbolic link.
        """
        year = None if self.has_year_word(entry) else self.year
        return FilmTitle(entry.title, entry.year, year).name

    def hand_name(self, entry: Entry, videos: Iterable[str]) -> str:
        """Return the name by hand that the folder keeps in place of its
        library name.

        Parameters
        ----------
        entry
            The cache entry of the film.
        videos
            The paths of the videos of the folder that can be the film.

        Returns
        -------
        str
            The name of the folder in the form of `_has_hand_form`, when
            Kodi does not read the library name whole and a video has the
            name of the folder, with or without a 3D label, or when the
            library name holds a 3D part and a video has that label; or an
            empty text, also at the name of `other_film`.

        Raises
        ------
        OSError
            The cache cannot be read.
        ValueError
            The cache folder is a symbolic link.
        """
        if not self._has_hand_form(entry) or self.other_film(entry):
            return ''
        stems = [
            slug(video.rpartition('/')[2].rpartition('.')[0])
            for video in videos
        ]
        is_labelled = any(
            stem.startswith(f'{self._name}.')
            and is_3d_label(stem.removeprefix(self._name))
            for stem in stems
        )
        name = self.library_name(entry)
        if FolderName(name).misreading:
            is_kept = is_labelled or self._name in stems
        else:
            is_kept = is_labelled and count_3d_parts(name) > 0
        return self._name if is_kept else ''

    def _has_hand_form(self, entry: Entry) -> bool:
        """Return whether the name can be a name by hand of the film of
        `entry`: a library name that Kodi reads whole, with the year of the
        film and without a 3D part. Without a year in the cache, it holds any
        year, and `tidy` asks about that year."""
        name = FolderName(self._name)
        return (
            self._name.endswith(f'.{entry.year or name.year}')
            and not count_3d_parts(self._name)
            and not name.misreading
        )

    def other_film(self, entry: Entry) -> Entry | None:
        """Return another film whose library name is the name of the folder.

        Parameters
        ----------
        entry
            The cache entry of the film that the folder holds.

        Returns
        -------
        Entry | None
            The first other film of the cache with that library name, or None,
            also when it is the library name of `entry`.

        Raises
        ------
        OSError
            The cache cannot be read.
        ValueError
            The cache holds a fault.
        """
        if self.library_name(entry) == slug(self._name):
            return None
        return next(iter(self._other_films(entry)), None)

    def _other_films(self, entry: Entry) -> list[Entry]:
        """Return each film of `_named_films` other than the film of `entry`
        whose library name is the name of the folder."""
        return [
            film
            for film in self._named_films
                if film.id != entry.id
                and self.library_name(film) == slug(self._name)
        ]  # fmt: skip

    @property
    def _named_films(self) -> list[Entry]:
        """Each film of the cache with the title of the name, each of
        `_ending_films`, and each of `_whole_films`."""
        return [
            *self._cache.named('movie', self.title),
            *self._ending_films,
            *self._whole_films,
        ]

    @property
    def _whole_films(self) -> list[Entry]:
        """Each film of which the whole name is a title: Kodi reads the last
        word of such a title as the year."""
        if self.year is None:
            return []
        return self._cache.named('movie', f'{self.title} {self.year}')


def film_videos(folder: str, paths: Iterable[str]) -> list[str]:
    """Return the videos of a film folder that can be the film.

    Parameters
    ----------
    folder
        The path of the film folder.
    paths
        The listed paths of the library.

    Returns
    -------
    list[str]
        Each video of `paths` below `folder`, outside a sample folder and
        outside `extras/`, in the order of `paths`.
    """
    return [
        path
        for path in paths
            if path.startswith(f'{folder}/')
            and is_video(path)
            and not {'sample', 'extras'}.intersection(
                path.removeprefix(folder).casefold().split('/')[:-1]
            )
    ]  # fmt: skip

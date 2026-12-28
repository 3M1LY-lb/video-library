"""The name of a show folder or a film folder, in any written form, such as
`film.one.2001` or `Film One (2001)`."""

import re
from functools import cached_property
from typing import NamedTuple

from .catalog import LAYOUT, ORDER
from .kodi import clean_title, dated_text, kept_title, spaced
from .names import YEAR_WORD, holds_sample, joined, slug, without_article

# The slug of a folder name: the words, then a year word or nothing.
_FORM = re.compile(rf'(.*?)(?:\.({YEAR_WORD}))?')
_ORDER_TAG = re.compile(rf'({ORDER.pattern})\.')
# A 3D part at the end of a title, in words joined by dots.
_PART_3D = re.compile(rf'\.(?:3d\.?{LAYOUT}|{LAYOUT}\.3d)$')


class FolderName:
    """One name of a show folder or a film folder, read by its slug."""

    def __init__(self, name: str) -> None:
        self._name = name

    @cached_property
    def title_read(self) -> 'TitleRead':
        """The titles and the year that Kodi reads from the name, with the
        words that it cuts before the year."""
        text, year = dated_text(self._name)
        return read_title(text)._replace(year=year)

    @property
    def words(self) -> str:
        """The slug of the name without the year word at its end. A name
        that is only a year word keeps it, and an order tag stays. Empty for
        a title without a Latin letter or a digit, as in `!!.2001`."""
        return self._form[1]

    @cached_property
    def _form(self) -> re.Match[str]:
        """The words and the year word of the slug. The dot before a lone
        year word gives empty words and that year."""
        return _FORM.fullmatch(
            f'.{self._slug}' if self._loses_title else self._slug
        )

    @cached_property
    def _loses_title(self) -> bool:
        """Whether Kodi reads a title before the year word, and the slug
        holds the year word alone, as for `!!.2001`."""
        year = self._name_read[1]
        return bool(year) and self._slug == year

    @cached_property
    def _name_read(self) -> tuple[str, str]:
        """The title and the year that Kodi reads from the name."""
        return clean_title(self._name)

    @cached_property
    def _slug(self) -> str:
        """The slug of the name."""
        return slug(self._name)

    @property
    def year(self) -> int | None:
        """The year word at the end of the slug, or None."""
        return int(self._form[2]) if self._form[2] else None

    @property
    def misreading(self) -> str:
        """The title and the year that Kodi reads from a video of this name,
        such as `'tale' 2001` for `tale.3d.2001`; `nothing` for a name with
        the word `sample`, because Kodi skips that video; empty when Kodi
        reads each word of the name."""
        if holds_sample(self._name):
            return 'nothing'
        title, year = clean_title(f'{self._name}.mkv')
        if slug(title) == self.words:
            return ''
        return f'{title!r} {year}'.rstrip()

    @property
    def misread_title(self) -> str:
        """The title that Kodi reads from a folder of this name, such as
        `show` for `show.3d`; empty when Kodi reads each word of the name,
        with or without a year word at its end. A folder name has no file
        extension, so Kodi drops a last word such as `opus` as if it were
        one."""
        title = self._name_read[0]
        return '' if slug(title) == self.words else title

    @property
    def forms(self) -> set[str]:
        """The `joined` form of each title of `_readings`."""
        return {joined(title) for title, _ in self._readings}

    @property
    def _readings(self) -> list[tuple[str, int | None]]:
        """Each title that the name can hold, with the year beside it or
        None: the whole name, its words, the title of `title_read`, and the
        title that Kodi reads from a name with a suffix, such as
        `Film.X.2001.1080p`, without and with the year. Only the empty words
        for a name that loses its title."""
        if self._loses_title:
            return [(self.words, self.year)]
        title, year = self._name_read
        stated = int(year) if year else None
        return [
            (self._slug, None),
            (self.words, self.year),
            (self.title_read.title, stated),
            (title, stated),
            (f'{title} {year}', None),
        ]

    def differs_by_article(self, titles: set[str], year: int | None) -> bool:
        """Return whether the name is 1 of `titles` after an English article
        is dropped.

        Parameters
        ----------
        titles
            The slugs of the names of a cache entry.
        year
            The year of the entry, or None.

        Returns
        -------
        bool
            Whether a title that the name can hold is equal to a title of
            `titles` in the form of `without_article`. 2 years that differ
            tell 2 titles.
        """
        wanted = {without_article(title) for title in titles}
        return any(
            without_article(title) in wanted
            for title, stated in self._readings
                if None in (stated, year)
                or stated == year
        )  # fmt: skip

    @property
    def order(self) -> str | None:
        """The order tag that leads the slug, such as `010.0`, or None.
        Only the caller knows whether the folder is a film of a collection:
        the title of another folder can start with such digits."""
        tag = _ORDER_TAG.match(self._slug)
        return tag[1] if tag else None


class TitleRead(NamedTuple):
    """The title of a text, with the words that Kodi cuts; the title that
    Kodi reads in its place, or an empty text when Kodi cuts no word of the
    title; and the year text of the name."""

    title: str
    cut: str
    year: str = ''


def read_title(text: str) -> TitleRead:
    """Return the titles of a text that ends where a title ends: before a
    year, or before a season word.

    Parameters
    ----------
    text
        The text of a name.

    Returns
    -------
    TitleRead
        The titles without a year. The words of a 3D part at the end of
        `text`, such as `3D.HSBS`, are no words of the title when Kodi cuts
        each of them. A part that ends in `Tab.3D` or `OU.3D`, such as
        `Half.Tab.3D`, stays in the title with each of its words. A kept
        title without a Latin letter or a digit gives an empty `cut`.
    """
    kept, whole = kept_title(text), spaced(text)
    words, kept_words = slug(whole), slug(kept)
    part = _PART_3D.search(words.replace('-', '.'))
    if (
        part
        and part.start() >= len(kept_words)
        and not part[0].endswith(('.tab.3d', '.ou.3d'))
    ):
        words = words[: part.start()]
        whole = words.replace('.', ' ')
    if kept_words in ('', words):
        return TitleRead(kept, '')
    return TitleRead(whole, kept)

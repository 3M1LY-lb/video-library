"""The rule of an episode video: its title, the count of its episodes and
its 3D label. The label functions read the name of a film too."""

import re
from collections.abc import Callable
from functools import cached_property

from .catalog_text import key_lines, toml_value
from .library import count_3d_parts, is_3d_label, label_3d
from .names import slug
from .placement import Placement
from .tmdb import Entry
from .whole_title import WholeTitle

# The stem of a library name of an episode with words after its code, which
# group 1 holds.
_LIBRARY_STEM = re.compile(
    r'[a-z0-9.-]+?\.s[0-9]+e[0-9]+(?:-?e[0-9]+)*\.([a-z0-9.-]+)'
)


class EpisodeRules:
    """The rules of the episode videos of 1 show folder.

    Parameters
    ----------
    entry
        The cache entry of the show.
    show_keys
        The keys of each rule of the show as TOML text, 1 line each.
    placement
        Returns the placement of a video under the rule of the show.
    codes
        Returns the season and the episode of each episode of a video.
    """

    def __init__(
        self,
        entry: Entry,
        *,
        show_keys: str,
        placement: Callable[[str], Placement],
        codes: Callable[[str], list[tuple[int | None, int | None]]],
    ) -> None:
        self._entry = entry
        self._show_keys = show_keys
        self._placement = placement
        self._codes = codes

    def title(self, path: str) -> str | None:
        """Return the title of the rule of the video `path`: its
        `whole_title`, or else the title of the first episode of its
        placement, or None for an episode that the cache lacks and for a
        video without an episode code."""
        placement = self._placement(path)
        if None in (placement.season, placement.episode):
            return None
        whole = self.whole_title(path)
        if whole is not None:
            return whole
        return self.episodes.get((placement.season, placement.episode))

    def whole_title(self, path: str) -> str | None:
        """Return the title that the episodes of the video `path` share, ''
        when the cache holds each episode and none has a title, or None."""
        codes = self._codes(path)
        return WholeTitle([*map(self.episodes.get, codes)]).text

    @cached_property
    def episodes(self) -> dict[tuple[int, int], str]:
        """The title of each episode of the show by its season number and
        its episode number."""
        return self._entry.episodes

    def keys(
        self, path: str, title: str | None, label: str, part: int = 0
    ) -> str:
        """Return the show keys of the video `path`, with the key `title`
        when `title` is not None, with the key `part` when `part` is not 0,
        with the line of `_count_key`, and with the key `label` when `label`
        is not empty."""
        title_key = '' if title is None else f'title = {toml_value(title)}\n'
        part_key = f'part = {part}\n' if part else ''
        video_keys = f'{title_key}{part_key}{self._count_key(path)}'
        return f'{self._show_keys}{video_keys}{label_key(label)}'

    def _count_key(self, path: str) -> str:
        """Return the line of the key `episode_count` of the video `path`: a
        TOML comment for a video whose placement keeps only 1 of its codes,
        and '' for a video of 1 episode."""
        placement = self._placement(path)
        if placement.episode_count > 1:
            return f'episode_count = {placement.episode_count}\n'
        count = len(self._codes(path))
        return f'# episode_count = {count}\n' if count > 1 else ''

    def label(self, path: str, title: str | None) -> str:
        """Return the 3D label of the name of the video `path`
        (`label_beside`), after the words that a library name holds between
        `title` and its 3D part. It is '' when `title` is None: the new name
        then holds the words of the old name."""
        if title is None:
            return ''
        label = label_beside(path, (self._entry.title, title))
        lead = _label_lead(library_words(path), slug(title))
        return f'{lead}.{label}' if lead else label


def label_key(label: str) -> str:
    """Return the line of the key `label`, or '' for an empty label."""
    return key_lines({'label': label}) if label else ''


def label_beside(path: str, titles: tuple[str, ...]) -> str:
    """Return the 3D label of the name of the file `path`. A word of a
    title of `titles` is no word of a label (`untitled`)."""
    return label_3d(untitled(path, titles))


def untitled(path: str, titles: tuple[str, ...]) -> str:
    """Return the words of the name of the file `path`, joined by dots, with
    the word `x` in place of each title of `titles` (`_without_title`)."""
    name = re.sub(r'[\[\](){},;]', ' ', path.rpartition('/')[2])
    words = slug(name).replace('-', '.')
    for title in filter(None, map(slug, titles)):
        words = _without_title(words, title.replace('-', '.'))
    return words


def _without_title(words: str, title: str) -> str:
    """Return `words` with the word `x` in place of the first copy of the
    words `title`, or, without a copy, of each layout word of `title`. Such a
    word gives no label by itself."""
    copy = rf'(?<![^.]){re.escape(title)}(?![^.])'
    if re.search(copy, words):
        return re.sub(copy, 'x', words, count=1)
    layouts = {word for word in title.split('.') if label_3d(f'3d.{word}')}
    return '.'.join(
        'x' if word in layouts else word for word in words.split('.')
    )


def _label_lead(words: str, title: str) -> str:
    """Return the words between `title` and the 3D part that ends `words`,
    or '' for words of another form or with 2 3D parts after the title."""
    tail = words.removeprefix(f'{title}.')
    if (
        tail == words
        or count_3d_parts(tail) > 1
        or not is_3d_label(f'.{tail}')
    ):
        return ''
    return '.'.join(tail.split('.')[:-2])


def library_words(path: str) -> str:
    """Return the words after the episode code of the name of the video
    `path`, or '' for a name that is no library name (`_LIBRARY_STEM`)."""
    stem = path.rpartition('/')[2].rpartition('.')[0]
    found = _LIBRARY_STEM.fullmatch(stem)
    return found[1] if found else ''


def hand_keys(words: str) -> tuple[str, str]:
    """Return the title and the label that a rule by hand gives for the
    `words` of a library name, or 2 empty texts. `plan` takes no 3D label
    without a title, and no title that starts with `3d`."""
    if words.startswith('3d'):
        return '', ''
    if count_3d_parts(words) != 1 or not is_3d_label(f'.{words}'):
        return '', ''
    title = '.'.join(words.split('.')[:-2])
    return (title, label_3d(words)) if title else ('', '')

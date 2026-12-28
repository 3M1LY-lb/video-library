"""The rule of an episode video: its title, the count of its episodes and
its 3D label. The label functions read the name of a film too."""

import re
from collections import Counter
from collections.abc import Callable
from functools import cached_property

from .catalog_text import key_lines, toml_value
from .episode_name import episode_words
from .kodi import holds_sub_episode
from .library import count_3d_parts, is_3d_label, label_3d
from .names import slug
from .placement import Placement, episode_codes
from .tmdb import Entry
from .whole_title import WholeTitle

# The season, the episode, the count of the codes, the words of the new
# title and the 3D label of a video.
type _LabelledCode = tuple[int | None, int | None, int, str, str]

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
    show
        The library name of the show.
    show_keys
        The keys of each rule of the show as TOML text, 1 line each.
    videos
        The path of each episode video of the folder.
    placement
        Returns the placement of a video under the rule of the show.
    codes
        Returns the season and the episode of each episode of a video.
    new_title
        Returns the title of the new name of a video, or None. It can
        differ from `title`, such as a title that the show keeps.
    """

    def __init__(
        self,
        entry: Entry,
        *,
        show: str,
        show_keys: str,
        videos: list[str],
        placement: Callable[[str], Placement],
        codes: Callable[[str], list[tuple[int | None, int | None]]],
        new_title: Callable[[str], str | None],
    ) -> None:
        self._entry = entry
        self._show = show
        self._show_keys = show_keys
        self._videos = videos
        self._placement = placement
        self._codes = codes
        self._new_title = new_title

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

    def label_case(self, path: str, title: str | None) -> str:
        """Return the case of the ruling of the video `path` whose 3D label
        `plan` or `check` refuses with `title`, or whose name holds the word
        `3d` without a `label`, or whose label a title hides
        (`_hides_label`), or ''."""
        if title is None:
            return ''
        label = self.label(path, title)
        titles = (self._entry.title, title)
        words = untitled(path, titles).split('.')
        if not label and '3d' not in words and not _hides_label(path, titles):
            return ''
        if case := self.title_case(title):
            return case
        if not label:
            return 'label-form'
        if self._label_counts[self._labelled_code(path)] > 1:
            return 'label-twice'
        return ''

    def title_case(self, title: str) -> str:
        """Return the case of the ruling of `title` that `plan` or `check`
        refuses beside a 3D label: a title without a word, or a 3D part in
        the show name or in the title; or ''."""
        if not slug(title):
            return 'label-title'
        if count_3d_parts(f'{self._show}.-.{slug(title)}'):
            return 'label-part'
        return ''

    @cached_property
    def _label_counts(self) -> Counter[_LabelledCode]:
        """The count of the videos of each `_labelled_code`."""
        return Counter(map(self._labelled_code, self._videos))

    def _labelled_code(self, path: str) -> _LabelledCode:
        """Return the season, the episode and the count of the codes of
        the video `path`, then the words of its `_new_title` and its `label`
        beside that title."""
        placement = self._placement(path)
        title = self._new_title(path)
        return (
            placement.season,
            placement.episode,
            placement.episode_count,
            slug(title or ''),
            self.label(path, title),
        )

    def is_sub_episode(self, path: str, title: str | None) -> bool:
        """Return whether Kodi reads the new name of the video `path` with
        `title` as a sub-episode, so that `plan` stops there. When `title` is
        None, the new name holds the words of the old name."""
        placement = self._placement(path)
        words = given_words(placement, title)
        numbers = [number for _, number in episode_codes(placement)]
        code = f's{placement.season}{episode_words(map(str, numbers), 1)}'
        return holds_sub_episode(f'{self._show}.{code}.{words}.mkv')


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


def _hides_label(path: str, titles: tuple[str, ...]) -> bool:
    """Return whether `untitled` takes the label by hand of the video
    `path` for a title of `titles`: the library name gives a hand title and
    a label (`hand_keys`), and the label holds each word of a title of
    `titles`."""
    hand_title, label = hand_keys(library_words(path))
    label_words = set(label.split('.'))
    return bool(hand_title) and any(
        label_words.issuperset(slug(title).replace('-', '.').split('.'))
        for title in titles
    )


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


def given_words(placement: Placement, title: str | None) -> str:
    """Return the words of a new name after its code: the form of `title`,
    or for None the title of `placement`, which its old name gives."""
    return placement.title if title is None else slug(title)

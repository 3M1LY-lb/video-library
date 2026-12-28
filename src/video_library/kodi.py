"""Kodi 21.3 name matching for the checks of a plan.

The expressions are the defaults of `xbmc/settings/AdvancedSettings.cpp`
at tag 21.3-Omega. The episode walk follows
`CVideoInfoScanner::EnumerateEpisodeItem`, the title walk follows
`CUtil::CleanString`, and the stack walk follows
`CFileItemList::StackFiles`. The replay leaves out the air-date check, the
Roman numeral checks and most of the extension list, which planned names do
not reach. It also leaves out the match with an empty episode group, which no
expression here makes.
"""

import re
from collections.abc import Iterable
from string import ascii_lowercase, ascii_uppercase
from typing import NamedTuple

from .names import YEAR_WORD

Episode = tuple[int, int, int]


class Expression(NamedTuple):
    label: str
    by_date: bool
    by_title: bool
    default_season: int
    pattern: re.Pattern[str]


def _compiled(*parts: str) -> re.Pattern[str]:
    """Return the caseless expression of `parts`, with case folded in ASCII
    only. Kodi compiles its episode expressions without UTF mode
    (`xbmc/utils/RegExp.cpp`), and one read of `xbmc/Util.cpp` shows the
    same constructor options for its title expressions."""
    return re.compile(''.join(parts), re.IGNORECASE | re.ASCII)


EXPRESSIONS = (
    Expression(
        'L258 sNNeNN', False, False, 1,
        _compiled(
            r's([0-9]+)[ ._x-]*e([0-9]+(?:(?:[a-i]|\.[1-9])(?![0-9]))?)',
            r'([^\\/]*)$',
        ),
    ),
    Expression(
        'L261 e/ep', False, False, 1,
        _compiled(
            r'[\._ -]?()e(?:p[ ._-]?)?',
            r'([0-9]+(?:(?:[a-i]|\.[1-9])(?![0-9]))?)([^\\/]*)$',
        ),
    ),
    Expression(
        'L264 yyyy.mm.dd', True, False, 1,
        _compiled(r'([0-9]{4})[\.-]([0-9]{2})[\.-]([0-9]{2})'),
    ),
    Expression(
        'L266 mm.dd.yyyy', True, False, 1,
        _compiled(r'([0-9]{2})[\.-]([0-9]{2})[\.-]([0-9]{4})'),
    ),
    Expression(
        'L268 NxN', False, False, 1,
        _compiled(
            r'[\\/\._ \[\(-]([0-9]+)x',
            r'([0-9]+(?:(?:[a-i]|\.[1-9])(?![0-9]))?)([^\\/]*)$',
        ),
    ),
    Expression(
        'L271 part', False, False, 1,
        _compiled(r'[\/._ -]p(?:ar)?t[_. -]()([ivx]+|[0-9]+)([._ -][^\/]*)$'),
    ),
    Expression(
        'L274 .special.', False, True, 0,
        _compiled(r'[\\/]([^\\/]+)\.special\.[a-z0-9]+$'),
    ),
    Expression(
        'L278 NNN', False, False, 1,
        _compiled(
            r'[\\/\._ -]([0-9]+)',
            r'([0-9][0-9](?:(?:[a-i]|\.[1-9])(?![0-9]))?)',
            r'([\._ -][^\\/]*)$',
        ),
    ),
)  # fmt: skip
MULTIPART = _compiled(r'^[-_ex]+([0-9]+(?:(?:[a-i]|\.[1-9])(?![0-9]))?)')
ROMAN = {'i': 1, 'v': 5, 'x': 10}
LEADING_NUMBER = re.compile(r'[0-9]*')

YEAR = re.compile(
    r'(.*[^ _\,\.\(\)\[\]\-])[ _\.\(\)\[\]\-]+'
    rf'({YEAR_WORD})'
    r'([ _\,\.\(\)\[\]\-]|[^0-9]$)?'
)
CLEANUP = (
    _compiled(
        r'[ _\,\.\(\)\[\]\-](10bit|480p|480i|576p|576i|720p|720i|1080p|'
        r'1080i|2160p|3d|aac|ac3|aka|atmos|avi|bd5|bdrip|bdremux|bluray|'
        r'brrip|cam|cd[1-9]|custom|dc|ddp|divx|divx5|dolbydigital|'
        r'dolbyvision|dsr|dsrip|dts|dts-hdma|dts-hra|dts-x|dv|dvd|dvd5|'
        r'dvd9|dvdivx|dvdrip|dvdscr|dvdscreener|extended|fragment|fs|h264|'
        r'h265|hdr|hdr10|hevc|hddvd|hdrip|hdtv|hdtvrip|hrhd|hrhdtv|'
        r'internal|limited|multisubs|nfofix|ntsc|ogg|ogm|pal|pdtv|proper|'
        r'r3|r5|read.nfo|remastered|remux|repack|rerip|retail|screener|se|'
        r'svcd|tc|telecine|telesync|truehd|ts|uhd|unrated|ws|x264|x265|'
        r'xvid|xvidvd|xxx|web-dl|webrip|www.www|\[.*\])'
        r'([ _\,\.\(\)\[\]\-]|$)'
    ),
    _compiled(r'(\[.*\])'),
)
VIDEO_EXTENSIONS = frozenset((
    '.mkv', '.mp4', '.m4v', '.avi', '.ts', '.rm', '.opus', '.mac', '.cue',
    '.sub', '.text', '.rt', '.iso', '.img', '.bin', '.dat', '.url', '.rec',
    '.mod', '.wmv', '.flv',
))  # fmt: skip
# The words of a part, such as `cd` in `cd2`.
PART_WORDS = r'(?:cd|dvd|p(?:(?:ar)?t)|dis[ck])'
STACK_EXPRESSIONS = (
    _compiled(
        rf'(.*?)([ _.-]*{PART_WORDS}[ _.-]*[0-9]+)(.*?)',
        r'(\.[^.]+)$',
    ),
    _compiled(
        rf'(.*?)([ _.-]*{PART_WORDS}[ _.-]*[a-d])(.*?)',
        r'(\.[^.]+)$',
    ),
    _compiled(r'(.*?)([ ._-]*[a-d])(.*?)(\.[^.]+)$'),
)
ASCII_LOWER = str.maketrans(ascii_uppercase, ascii_lowercase)


def episodes(path: str) -> tuple[str, list[Episode]]:
    """Return the episodes that Kodi reads from a TV show file path.

    Parameters
    ----------
    path
        The path of the file, with `/` between folders.

    Returns
    -------
    tuple
        The label of the first expression that matches, or an empty
        label, and each `(season, episode, sub-episode)` that Kodi adds.
        A match by date or by title adds no episode.
    """
    for expression in EXPRESSIONS:
        match = expression.pattern.search(path)
        if not match:
            continue
        if expression.by_date or expression.by_title:
            return expression.label, []
        first = _season_episode(match, expression.default_season)
        rest = _following(match, expression, first)
        return expression.label, [first, *rest]
    return '', []


def holds_sub_episode(path: str) -> bool:
    """Return whether Kodi reads a sub-episode from a TV show file path, such
    as `x.s01e01.5.tales.mkv`: 1 digit from 1 to 9 after the episode code and
    a dot, with no digit after it.

    Parameters
    ----------
    path
        The path of the file, with `/` between folders.

    Returns
    -------
    bool
        Whether an episode of `episodes` has a sub-episode.
    """
    _, read = episodes(path)
    return any(sub_episode for _, _, sub_episode in read)


def _following(
    match: re.Match[str], expression: Expression, first: Episode
) -> list[Episode]:
    """Return the further episodes that Kodi finds after the first match."""
    found = [first]
    remainder = match.group(3) or ''
    offset = 0
    while True:
        multipart = MULTIPART.search(remainder[offset:])
        repeat = expression.pattern.search(remainder[offset:])
        multipart_at = multipart.start() if multipart else -1
        repeat_at = repeat.start() if repeat else -1
        if multipart_at < 0 and repeat_at < 0:
            return found[1:]
        if repeat and (repeat_at <= multipart_at or multipart_at == -1):
            episode = _season_episode(repeat, expression.default_season)
            found.append(episode)
            remainder = repeat.group(3) or ''
            offset = 0
        elif multipart:
            season, _, sub = found[-1]
            digits = LEADING_NUMBER.match(multipart.group(1))[0]
            number = int(digits or 0)
            found.append((season, number, sub))
            offset += multipart_at + len(multipart[0])


def _season_episode(match: re.Match[str], default_season: int) -> Episode:
    """Return the season, episode and sub-episode of one match."""
    season_text = match.group(1) or ''
    episode_text = match.group(2) or ''
    rest = ''
    if not season_text:
        season = default_season
        episode = _roman(episode_text)
        if episode == -1:
            episode, rest = _leading_number(episode_text)
    else:
        season = int(season_text)
        episode, rest = _leading_number(episode_text)
    return season, episode, _sub_episode(rest)


def _roman(text: str) -> int:
    """Return the value of a Roman numeral, or -1 for other text."""
    letters = text.lower()
    if not letters or any(letter not in ROMAN for letter in letters):
        return -1
    total = 0
    for index, letter in enumerate(letters):
        value = ROMAN[letter]
        following = letters[index + 1 : index + 2]
        if following and ROMAN[following] > value:
            total -= value
        else:
            total += value
    return total


def _leading_number(text: str) -> tuple[int, str]:
    """Return the leading number of `text` and the text after it."""
    digits = LEADING_NUMBER.match(text)[0]
    return int(digits), text[len(digits) :]


def _sub_episode(rest: str) -> int:
    """Return the sub-episode that the text after the number names."""
    if rest[:1].isalpha():
        return ord(rest[0].lower()) - ord('a') + 1
    if rest[:1] == '.':
        return int(LEADING_NUMBER.match(rest[1:])[0] or 0)
    return 0


def clean_title(name: str) -> tuple[str, str]:
    """Return the title and the year that Kodi reads from a movie name.

    Parameters
    ----------
    name
        A file or folder name.

    Returns
    -------
    tuple
        The cleaned title and the year, or an empty year.
    """
    text, year = dated_text(name)
    return kept_title(text), year


def dated_text(name: str) -> tuple[str, str]:
    """Return the text of a movie name before its year, and the year.

    Parameters
    ----------
    name
        A file or folder name.

    Returns
    -------
    tuple
        The text and the year, or the whole name and an empty year.
    """
    dated = YEAR.search(name)
    return (dated.group(1), dated.group(2)) if dated else (name, '')


def kept_title(text: str) -> str:
    """Return the title that Kodi reads from the text before a year.

    Parameters
    ----------
    text
        The text of a movie name before its year, or a name without a year.

    Returns
    -------
    str
        The words before the first word that Kodi cuts, without a video
        extension at the end of `text`.
    """
    title = text
    dot = title.rfind('.')
    extension = title[dot:].lower() if dot >= 0 else ''
    if '/' not in extension and extension in VIDEO_EXTENSIONS:
        title = title[:dot]
    for cleanup in CLEANUP:
        token = cleanup.search(title)
        if token and token.start() > 0:
            title = title[: token.start()]
    return spaced(title)


def spaced(text: str) -> str:
    """Return the words of a name with spaces between them, as Kodi shows
    them.

    Parameters
    ----------
    text
        A name, or a part of it.

    Returns
    -------
    str
        `text` without `_` between its words, and without a dot between them
        when it holds no space.
    """
    if ' ' not in text:
        text = text.replace('.', ' ')
    return text.replace('_', ' ').strip()


def stacks(names: Iterable[str]) -> list[list[str]]:
    """Return the groups of video names that Kodi joins into one entry.

    The replay sorts the names with case folded, where
    `CFileItemList::Stack` sorts the files by label with Kodi's own
    alphanumeric compare. So the replay can miss a stack of names whose
    numbers have different lengths, such as `cd2` and `cd10`. It walks the
    video names of the plan, where Kodi walks the files of its video
    extension list. It folds the case of ASCII letters only, where Kodi
    compiles its expressions with UTF-8 awareness.

    Parameters
    ----------
    names
        The video file names of one folder.

    Returns
    -------
    list
        Each group of two or more names, in sorted order.
    """
    found = []
    rest = sorted(names, key=str.casefold)
    while rest:
        stack = _stack(rest)
        if len(stack) > 1:
            found.append(stack)
        rest = rest[len(stack) :]
    return found


def _stack(names: list[str]) -> list[str]:
    """Return the names at the start of `names` that Kodi joins into one
    entry, or the first name alone."""
    for expression in STACK_EXPRESSIONS:
        offset: int | None = 0
        while offset is not None:
            joined, offset = _walk(expression, names, offset)
            if len(joined) > 1:
                return joined
    return names[:1]


def _walk(
    expression: re.Pattern[str], names: list[str], offset: int
) -> tuple[list[str], int | None]:
    """Return the names that one walk of `expression` from `offset` joins
    with the first name, and the offset of the next walk of `expression`,
    or None."""
    first, *rest = names
    head = expression.search(first, offset)
    if not head:
        return [first], None
    parts = _parts(head)
    joined = [first]
    for second in rest:
        tail = expression.search(second, offset)
        if not tail:
            break
        other = _parts(tail)
        if other[0] != parts[0]:
            break
        if other[1] != parts[1] and other[2:] == parts[2:]:
            joined.append(second)
        elif other[1] == parts[1] and other[2] != parts[2]:
            return joined, tail.start(3)
        else:
            break
    return joined, None


def _parts(match: re.Match[str]) -> tuple[str, ...]:
    """Return the title, the volume, the ignored text and the extension of
    a stack match, with case folded in ASCII only, as Kodi compares them.
    The title runs from the start of the name."""
    parts = (match.string[: match.start(2)], *match.groups()[1:])
    return tuple(part.translate(ASCII_LOWER) for part in parts)

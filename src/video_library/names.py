"""Name rules of the library: lower case words joined by dots, and the
most bytes of 1 name of a path. It also holds the range of a TMDb id."""

import re
from unicodedata import combining, normalize

JOINERS = re.compile(r'[\s._&+/]+')
DROPPED = re.compile(r'[^a-z0-9 -]')
LOOSE_HYPHEN = re.compile(r'(?<![a-z0-9])-|-(?![a-z0-9])')
NUMBER_WORD = re.compile(r'(?<![^.])[0-9]+(?![^.])')
NAME = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*(?:\.[a-z0-9]+(?:-[a-z0-9]+)*)*')
YEAR_WORD = '19[0-9][0-9]|20[0-9][0-9]'
# A folder name in its slug form: the name, then a year word or nothing.
_KEY = re.compile(rf'(.*?)(?:\.({YEAR_WORD}))?')
MOVIE_FOLDER = re.compile(rf'(.+)\.({YEAR_WORD})')
TMDB_IDS = range(1, 1000000000)
# The limit of common filesystems: 1 name of a path holds at most this
# many bytes in UTF-8.
NAME_LIMIT = 255


def slug(text: str) -> str:
    """Return `text` as lower case words joined by dots.

    Parameters
    ----------
    text
        Free text, such as a title.

    Returns
    -------
    str
        The words of `text`. A hyphen inside a word stays, and other
        punctuation goes.
    """
    decomposed = normalize('NFKD', text.lower())
    bare = ''.join(char for char in decomposed if not combining(char))
    spaced = JOINERS.sub(' ', bare)
    kept = DROPPED.sub('', spaced)
    words = LOOSE_HYPHEN.sub(' ', kept)
    return '.'.join(words.split())


def name_key(name: str) -> tuple[str, int | None]:
    """Return the library name of a folder name without its year word, and
    that year.

    Parameters
    ----------
    name
        The name of a show folder or a film folder.

    Returns
    -------
    tuple[str, int | None]
        The slug of `name` without the year word at its end, and the year
        of that word, or None. A name that is only a year word keeps it.
    """
    found = _KEY.fullmatch(slug(name))
    year = found[2]
    return (found[1], int(year) if year else None)


def padded(name: str, width: int) -> str:
    """Return `name` with each all-digit word padded to `width` digits.

    Parameters
    ----------
    name
        A dotted name.
    width
        The digit count of each number word.

    Returns
    -------
    str
        The padded name.
    """
    return NUMBER_WORD.sub(lambda word: word[0].zfill(width), name)


def long_names(path: str) -> list[str]:
    """Return each name of `path` past `NAME_LIMIT` bytes.

    Parameters
    ----------
    path
        Names joined by `/`.

    Returns
    -------
    list[str]
        Each name of `path` whose `name_size` passes `NAME_LIMIT`, in
        path order.
    """
    return [
        name
        for name in path.split('/')
            if name_size(name) > NAME_LIMIT
    ]  # fmt: skip


def name_size(name: str) -> int:
    """Return the bytes of `name` in UTF-8.

    Parameters
    ----------
    name
        1 name of a path.

    Returns
    -------
    int
        The count of the bytes of `name`, encoded as UTF-8.
    """
    return len(name.encode())

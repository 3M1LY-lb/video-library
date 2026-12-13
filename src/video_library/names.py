"""Name rules of the library: lower case words joined by dots. It also
holds the range of a TMDb id."""

import re
from unicodedata import combining, normalize

JOINERS = re.compile(r'[\s._&+/]+')
DROPPED = re.compile(r'[^a-z0-9 -]')
LOOSE_HYPHEN = re.compile(r'(?<![a-z0-9])-|-(?![a-z0-9])')
NUMBER_WORD = re.compile(r'(?<![^.])[0-9]+(?![^.])')
NAME = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*(?:\.[a-z0-9]+(?:-[a-z0-9]+)*)*')
YEAR_WORD = '19[0-9][0-9]|20[0-9][0-9]'
MOVIE_FOLDER = re.compile(rf'(.+)\.({YEAR_WORD})')
TMDB_IDS = range(1, 1000000000)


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

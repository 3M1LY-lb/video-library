"""Name rules of the library: lower case words joined by dots, no word
`sample`, and the most bytes of 1 name of a path. It also holds the range
of a TMDb id."""

import re
from unicodedata import category, combining, normalize

from .controls import escaped, visible

JOINERS = re.compile(r'[\s._&+/]+')
DROPPED = re.compile(r'[^a-z0-9 -]')
LOOSE_HYPHEN = re.compile(r'(?<![a-z0-9])-|-(?![a-z0-9])')
NUMBER_WORD = re.compile(r'(?<![^.])[0-9]+(?![^.])')
NAME = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*(?:\.[a-z0-9]+(?:-[a-z0-9]+)*)*')
# The names of the library that do not fit `NAME`.
_MANDATED_NAMES = frozenset(('INFO.yaml', 'README.md', '.nomedia', '.actors'))
# A dot, then words of ASCII letters, digits and `_`, with 1 space or 1
# hyphen between 2 words.
_DOT_NAME = re.compile(r'\.[A-Za-z0-9_]+(?:[ -][A-Za-z0-9_]+)*')
# A sign `*` directly beside a letter, which stands for left-out letters.
_LEFT_OUT = re.compile(r'(?<=[^\W\d_])\*|\*(?=[^\W\d_])')
_ARTICLES = ('the', 'a', 'an')
# The ASCII spelling of 8 lower case letters that NFKD does not split into an
# ASCII letter and its marks.
_SPELLINGS = str.maketrans(
    {
        '\N{LATIN SMALL LETTER AE}': 'ae',
        '\N{LATIN SMALL LIGATURE OE}': 'oe',
        '\N{LATIN SMALL LETTER O WITH STROKE}': 'o',
        '\N{LATIN SMALL LETTER SHARP S}': 'ss',
        '\N{LATIN SMALL LETTER ETH}': 'd',
        '\N{LATIN SMALL LETTER THORN}': 'th',
        '\N{LATIN SMALL LETTER L WITH STROKE}': 'l',
        '\N{LATIN SMALL LETTER D WITH STROKE}': 'd',
    }
)
YEAR_WORD = '19[0-9][0-9]|20[0-9][0-9]'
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
        The words of `text`. A hyphen inside a word stays, a symbol or
        another dash breaks a word, and other punctuation goes. A letter
        of `_SPELLINGS` takes its ASCII spelling.
    """
    broken = ''.join(' ' if _breaks(char) else char for char in _bare(text))
    spaced = JOINERS.sub(' ', broken)
    kept = DROPPED.sub('', spaced)
    words = LOOSE_HYPHEN.sub(' ', kept)
    return '.'.join(words.split())


def joined(text: str) -> str:
    """Return the words of `text` without a break between them.

    Parameters
    ----------
    text
        Free text, such as a title.

    Returns
    -------
    str
        The `slug` of `text` without its dots, such as `wordword`. 2 names
        that break the words of 1 title in other places are equal in it.
    """
    return slug(text).replace('.', '')


def without_article(text: str) -> str:
    """Return the words of `text` without its English article.

    Parameters
    ----------
    text
        Free text, such as a title.

    Returns
    -------
    str
        The `joined` form of `text` without the word `the`, `a`, or `an` at
        its start, or else without `the` at its end, as in `film.x.the`. A
        last `a` or `an` stays, as in `plan.a`. A text of 1 word keeps it.
    """
    first, *rest = slug(text).split('.')
    if first in _ARTICLES and rest:
        return ''.join(rest)
    if rest and rest[-1] == 'the':
        return ''.join([first, *rest[:-1]])
    return joined(text)


def _breaks(char: str) -> bool:
    """Return whether `char` is a symbol, or a dash other than `-`."""
    return _is_symbol(char) or (category(char) == 'Pd' and char != '-')


def _is_symbol(char: str) -> bool:
    """Return whether `char` is of a Unicode category S."""
    return category(char).startswith('S')


def _bare(text: str) -> str:
    """Return `text` in lower case and decomposed, with the letters of
    `_SPELLINGS` spelled out, without its combining marks, U+0060 and
    U+00B4. The last 2 stand for an apostrophe."""
    # NFKD turns U+00B4 into a space and gives U+0060 for its variants.
    plain = text.replace('\u00b4', '').lower()
    decomposed = ''.join(map(_decomposed, plain))
    return ''.join(
        char
        for char in decomposed.translate(_SPELLINGS)
            if char != '`'
            and not combining(char)
    )  # fmt: skip


def _decomposed(char: str) -> str:
    """Return the NFKD form of `char`, in lower case for a letter, such as
    `c` for U+2102. A symbol, such as U+2122, keeps its capital letters, so
    that `slug` drops them."""
    form = normalize('NFKD', char)
    return form if _is_symbol(char) else form.lower()


def symbol_note(title: str, key: str) -> str:
    """Return the note of a title that loses a symbol, a letter or a digit
    in its name.

    Parameters
    ----------
    title
        The title that `slug` turns into a name.
    key
        The catalog key that sets the words of the name, and its rule.

    Returns
    -------
    str
        The `note:` line with the title, each sign of `_lost_symbols`, and
        `key`, or an empty text for a title that loses no such sign.
    """
    symbols = _lost_symbols(title)
    if not symbols:
        return ''
    return (
        f"note: the title '{visible(title)}' loses "
        f'{escaped(", ".join(symbols))} in its name: to set the words by '
        f'hand, change the key {key}'
    )


def _lost_symbols(text: str) -> list[str]:
    """Return each symbol, letter and digit that `slug` drops from `text`
    once, in the decomposed form that `slug` reads, and `*` for a text with
    `_LEFT_OUT`. A joiner such as `+` is no loss."""
    bare = _bare(text)
    left_out = _LEFT_OUT.search(bare) is not None
    symbols = [
        char
        for char in bare
            if (_is_symbol(char) and not JOINERS.fullmatch(char))
            or _is_dropped_letter(char)
            or (left_out and char == '*')
    ]  # fmt: skip
    return list(dict.fromkeys(symbols))


def drops_letter(text: str) -> bool:
    """Return whether `slug` drops a letter or a digit of `text`.

    Parameters
    ----------
    text
        Free text, such as a title.

    Returns
    -------
    bool
        True for a text with a letter or a digit without an ASCII form,
        such as U+0436. An apostrophe, such as U+02BC, is no loss.
    """
    return any(map(_is_dropped_letter, _bare(text)))


def _is_dropped_letter(char: str) -> bool:
    """Return whether `char` of a `_bare` text is a letter or a digit
    without an ASCII form. A modifier letter from U+02B0 to U+02FF, such as
    U+02BC, stands for an apostrophe."""
    is_modifier = '\u02b0' <= char <= '\u02ff'
    return char.isalnum() and not char.isascii() and not is_modifier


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


def broken_name(path: str) -> str | None:
    """Return the first name of `path` that breaks the name rules.

    Parameters
    ----------
    path
        Names joined by `/`.

    Returns
    -------
    str | None
        The first name that does not fit `NAME`, or None. `INFO.yaml`,
        `README.md`, `.nomedia`, `.actors`, a name directly in an
        `.actors` folder, and a file of `is_dot_name` below the `extras/`
        folder of a title break no rule. The name is empty for a double
        slash.
    """
    parts = path.split('/')
    return next(
        (
            part
            for index, part in enumerate(parts)
                if not NAME.fullmatch(part)
                and part not in _MANDATED_NAMES
                and not (index and parts[index - 1] == '.actors')
                and not _is_extras_dot_file(parts, index)
        ),
        None,
    )  # fmt: skip


def _is_extras_dot_file(parts: list[str], index: int) -> bool:
    """Return whether `parts[index]` is the last name of a path, fits
    `is_dot_name`, and lies below a folder `extras` inside a folder of
    `movies/` or `shows/`."""
    return (
        index == len(parts) - 1
        and parts[0] in ('movies', 'shows')
        and 'extras' in parts[2:index]
        and is_dot_name(parts[index])
    )


def is_dot_name(name: str) -> bool:
    """Return whether a dot file below `extras/` keeps the name `name`.

    Parameters
    ----------
    name
        1 name of a path.

    Returns
    -------
    bool
        Whether `name` fits `_DOT_NAME`, such as `.DS_Store`, and is not
        `.nomedia` or `.actors`, with case ignored. A name with a second
        dot does not fit, because it has a stem.
    """
    return _DOT_NAME.fullmatch(name) is not None and name.lower() not in (
        '.nomedia',
        '.actors',
    )


def holds_sample(path: str) -> bool:
    """Return whether a name of `path` holds the word `sample`.

    Parameters
    ----------
    path
        Names joined by `/`.

    Returns
    -------
    bool
        Whether a part of `path` between dots and slashes is `sample`, with
        case ignored.
    """
    return 'sample' in re.split(r'[/.]', path.lower())

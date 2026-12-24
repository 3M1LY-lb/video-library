"""Control characters in drive content, and their escape forms.

`CONTROLS` holds C0, DEL, C1, the bidi controls, and the line and
paragraph separators. A terminal or a text viewer acts on these
characters: they move the cursor, change the state of the terminal,
reorder the text on screen, or start a new line.

`escaped` gives the form of text that a person or an agent reads. It
also escapes each other character that `str.isprintable` rejects, such
as a format character, a private use or unassigned code point, or a
space other than the space, and each character of `_INVISIBLE`, such as
a filler or a variation selector.
`controls_escaped` gives the form of a file that the tool reads back:
it escapes the characters of `CONTROLS` only, so that a file keeps its
bytes when the tool writes it again.
"""

import re

CONTROLS = re.compile(
    r'[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028\u2029'
    r'\u202a-\u202e\u2066-\u2069]'
)

_CHECKED = re.compile(r'[^ -~]')
_INVISIBLE = re.compile(
    r'[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180d\u180f\u2800\u3164'
    r'\ufe00-\ufe0f\uffa0\U00013441\U00013442\U00016fe4\U0001d159'
    r'\U000e0100-\U000e01ef]'
)


def escaped(text: str) -> str:
    """Return `text` with each control character and each character that
    shows as nothing or as a blank in its escape form.

    Parameters
    ----------
    text
        Text from drive content, such as release notes or a stream value.

    Returns
    -------
    str
        The text with each character that `str.isprintable` rejects,
        apart from the space, and each character of `_INVISIBLE`
        replaced by its escape in a Python string literal, such as
        `\\x1b`, `\\u200b` or `\\U000e0041`.
    """
    return _CHECKED.sub(_escape, text)


def _escape(found: re.Match[str]) -> str:
    """Return the escape form of one character outside printable ASCII, or
    the character when it shows on screen."""
    if found[0].isprintable() and not _INVISIBLE.match(found[0]):
        return found[0]
    return found[0].encode('unicode_escape').decode('ascii')


def controls_escaped(text: str) -> str:
    """Return `text` with each control character in its escape form, and
    each other character as it is.

    Parameters
    ----------
    text
        Text from drive content for a file that the tool reads back, such
        as a value of an info file.

    Returns
    -------
    str
        The text with each character of `CONTROLS` replaced by its escape
        in a Python string literal, such as `\\x1b` or `\\u202e`.
    """
    return CONTROLS.sub(_escape, text)

"""Control characters in drive content, and their escape form.

The set holds C0, DEL, C1, the bidi controls, and the line and paragraph
separators. A terminal or a text viewer acts on these characters: they
move the cursor, change the state of the terminal, reorder the text on
screen, or start a new line.
"""

import re

CONTROLS = re.compile(
    r'[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028\u2029'
    r'\u202a-\u202e\u2066-\u2069]'
)


def escaped(text: str) -> str:
    """Return `text` with each control character in its escape form.

    Parameters
    ----------
    text
        Text from drive content, such as release notes or a stream value.

    Returns
    -------
    str
        The text with each character of `CONTROLS` replaced by its escape
        in a Python string literal, such as `\\x1b` or `\\u202e`.
    """
    return CONTROLS.sub(_escape, text)


def _escape(found: re.Match[str]) -> str:
    """Return the escape form of one control character."""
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
    raise NotImplementedError

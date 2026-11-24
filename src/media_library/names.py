"""Name rules of the library: lower case words joined by dots."""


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
    raise NotImplementedError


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
    raise NotImplementedError

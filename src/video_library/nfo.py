"""The `.nfo` files that Kodi reads beside a movie."""

from functools import cached_property
from typing import NamedTuple, NoReturn

# The most bytes that the plan reads of the text copy of a `.nfo` file.
NFO_LIMIT = 1_048_576


class NfoText:
    """The text copy of one `.nfo` file, as Kodi reads it."""

    def __init__(self, text: str, path: str) -> None:
        self._raw_text = text
        self._path = path

    @property
    def values(self) -> 'NfoValues':
        """The values of the text that the plan keeps after the read.

        Raises
        ------
        ValueError
            The text holds a DOCTYPE, which can declare an entity.
        """
        raise NotImplementedError

    @cached_property
    def _outline(self) -> '_Outline':
        """The outline of the text from one read by expat. Expat stops the
        read at the first fault of the XML form.

        Raises
        ------
        ValueError
            The text holds a DOCTYPE, which can declare an entity.
        """
        raise NotImplementedError


class NfoValues(NamedTuple):
    """The values of one `.nfo` file that the plan keeps after the read."""

    # Whether Kodi reads the file as the `.nfo` file of a movie: XML whose
    # root element is `movie`. Text after the root element does not count.
    movie: bool


class _Outline:
    """The handlers of one read of an XML text by expat, and the values
    that the read keeps."""

    def __init__(self) -> None:
        # The name of the root element, or '' before the first element.
        self.root = ''

    def start(self, name: str, _: object) -> None:
        """Keep the start of the element `name`."""
        raise NotImplementedError


def _refuse_doctype(path: str, *_: object) -> NoReturn:
    """Raise ValueError for the DOCTYPE of the `.nfo` file at `path`."""
    raise NotImplementedError

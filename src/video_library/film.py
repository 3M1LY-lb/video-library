"""The names of a film in the library: its folder and its files."""

import re
from collections.abc import Callable, Collection

from .catalog import Rule
from .controls import quoted_if_needed
from .paths import Layout
from .placement import ARTWORK

# The file name of a part of a film (`Film.stem`): the name of the film and
# the number of the part.
PART_NAME = re.compile(r'(.+)\.cd([1-9])\.[^.]+')


class Film:
    """The layout of one film folder in the library, and the names of one
    copy of the film in it.

    Parameters
    ----------
    name
        The library name of the film, such as `film.one.2001`.
    label
        The label of the copy, or an empty text for the plain copy.
    collection
        The folder name of the collection of the film, or an empty text.
    order
        The order tag of the film in the collection, such as `001.0`, or
        an empty text.
    part
        The number of the file in a film in parts, or None for a film in
        one file.
    """

    def __init__(
        self,
        name: str,
        label: str = '',
        collection: str = '',
        order: str = '',
        part: int | None = None,
    ) -> None:
        self._name = name
        self._label = label
        self._collection = collection
        self._order = order
        self._part = part

    @classmethod
    def of(cls, rule: Rule) -> 'Film':
        """Return the film of a catalog rule.

        Parameters
        ----------
        rule
            A rule with `movie`, or with `collection` alone.

        Returns
        -------
        Film
            The film with the movie of `rule` as its name, and with its
            label, its collection, its order, and its part.
        """
        return cls(
            rule.movie, rule.label, rule.collection, rule.order, rule.part
        )

    @property
    def folder(self) -> str:
        """The folder of the film: `movies/<name>`,
        `movies/<collection>/<order>.<name>` for a film with an order in a
        collection, or `movies/<collection>/<name>` for a film without
        one."""
        if self._order:
            return Layout(
                'movies', self._collection, f'{self._order}.{self._name}'
            ).folder
        if self._collection:
            return Layout('movies', self._collection, self._name).folder
        return Layout('movies', self._name).folder

    @property
    def collection_folder(self) -> str:
        """The folder of the collection of the film:
        `movies/<collection>`."""
        return Layout('movies', self._collection).folder

    def path(self, extension: str) -> str:
        """Return the library path of a video of the film.

        Parameters
        ----------
        extension
            The extension of the video, such as `mkv`.

        Returns
        -------
        str
            The path in `folder`, with `stem` as its stem.
        """
        return f'{self.folder}/{self.stem}.{extension}'

    @property
    def stem(self) -> str:
        """The stem of a video of the film: the name, with the label of
        the copy or the word `cd<part>` after it, if any. Kodi joins the
        files `cd1`, `cd2` and so on of one folder into one entry."""
        if self._part:
            return f'{self._name}.cd{self._part}'
        if self._label:
            return f'{self._name}.{self._label}'
        return self._name

    def picture_path(self, path: str, extension: str) -> str:
        """Return the library path of a picture of the film.

        Parameters
        ----------
        path
            The listed path of the picture. Its stem ends in a hyphen and
            an artwork word, such as `in/f-poster.jpg`.
        extension
            The extension of the picture.

        Returns
        -------
        str
            The path in `folder`, with the stem of a video and the
            artwork word of `path` as its stem.
        """
        name = path.rsplit('/', 1)[-1]
        old_stem = name.rsplit('.', 1)[0]
        kind = ARTWORK.search(old_stem).group(1)
        return f'{self.folder}/{self.stem}-{kind}.{extension}'

    def actor_path(self, name: str) -> str:
        """Return the library path of an actor image of the film.

        Parameters
        ----------
        name
            The file name of the image, such as `Actor_One.jpg`.

        Returns
        -------
        str
            The path in the folder `.actors/` of `folder`.
        """
        return f'{self.folder}/.actors/{name}'

    def label_of(self, stem: str) -> str:
        """Return the label of a copy of the film.

        Parameters
        ----------
        stem
            The stem of the new path of a video of the film.

        Returns
        -------
        str
            The end of `stem` after the name and the dot after it.
        """
        return stem.removeprefix(self._name).removeprefix('.')


class PartSet:
    """The video names of 1 film folder, read as the parts of 1 film. `plan`
    and `check` both apply the test `problem`.

    Parameters
    ----------
    folder
        The film folder.
    names
        The file names of the videos of the folder.
    form
        Returns a name in the form of the line. `check` marks the names of
        the library this way.
    """

    def __init__(
        self,
        folder: str,
        names: Collection[str],
        form: Callable[[str], str] = quoted_if_needed,
    ) -> None:
        self._folder = folder
        self._names = names
        self._form = form

    @property
    def problem(self) -> str:
        """The fault of the names and the way out. It is '' when no name is
        the name of a part (`PART_NAME`). It is also '' for the parts 1 to n
        of 1 film with n of 2 or more and 1 extension, 1 file each."""
        raise NotImplementedError

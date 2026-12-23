"""The names of a film in the library: its folder and its files."""

from .catalog import Rule
from .paths import Layout
from .placement import ARTWORK


class Film:
    """The layout of one film folder in the library: the names that the
    rule of the film gives."""

    def __init__(self, rule: Rule) -> None:
        self._rule = rule

    @property
    def folder(self) -> str:
        """The folder of the film: `movies/<movie>`,
        `movies/<collection>/<order>.<movie>` for a film with an order in a
        collection, or `movies/<collection>/<movie>` for a film without
        one."""
        if self._rule.order:
            return Layout(
                'movies',
                self._rule.collection,
                f'{self._rule.order}.{self._rule.movie}',
            ).folder
        if self._rule.collection:
            return Layout(
                'movies', self._rule.collection, self._rule.movie
            ).folder
        return Layout('movies', self._rule.movie).folder

    def path(self, extension: str) -> str:
        """Return the library path of a video of the film.

        Parameters
        ----------
        extension
            The extension of the video, such as `mkv`.

        Returns
        -------
        str
            The path in `folder`, with the movie and the label of the
            copy as its stem.
        """
        return f'{self.folder}/{self.stem}.{extension}'

    @property
    def stem(self) -> str:
        """The stem of a video of the film: the movie, with the label of
        the copy after it, if any."""
        if self._rule.label:
            return f'{self._rule.movie}.{self._rule.label}'
        return self._rule.movie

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

    def label_of(self, stem: str) -> str:
        """Return the label of a copy of the film.

        Parameters
        ----------
        stem
            The stem of the new path of a video of the film.

        Returns
        -------
        str
            The end of `stem` after the movie and the dot after it.
        """
        return stem.removeprefix(self._rule.movie).removeprefix('.')

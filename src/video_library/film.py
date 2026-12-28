"""The names of a film in the library: its folder and its files."""

import re
from collections.abc import Callable, Collection
from functools import cached_property

from .catalog import Rule
from .controls import quoted_if_needed
from .kodi import stacks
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
        if not self._files:
            return ''
        if self._others:
            return (
                'part of a film beside a file without a part in '
                f'{self._shown_folder}: {self._form(self._placed[0])} beside '
                f'{self._form(self._others[0])}; give the other file the key '
                "part, or a rule with action = 'remove'"
            )
        if self._repeated:
            return (
                f'{len(self._repeated_files)} files of part '
                f'{self._repeated} of a film in {self._shown_folder}: '
                f'{self._shown(self._repeated_files)}; give each file a '
                'number of its own by the key part of its rule, or a rule '
                "with action = 'remove'; Kodi joins only parts with 1 "
                'extension'
            )
        if len(self._placed) == 1:
            return (
                f'only 1 part of a film in {self._shown_folder}: '
                f'{self._shown(self._placed)}; add its other parts, take the '
                'key part out of its rule, or give the film another name'
            )
        if self._missing:
            return (
                f'parts of a film without part {", ".join(self._missing)} in '
                f'{self._shown_folder}: {self._shown(self._placed)}; number '
                'the parts from 1 without a gap by the key part of their rules'
            )
        if stacks(self._placed) != [self._placed]:
            return (
                'parts of a film with more than 1 extension in '
                f'{self._shown_folder}: {self._shown(self._placed)}; Kodi '
                'joins only parts with 1 extension, so convert the parts to 1 '
                'extension outside the tool, or take the key part out of '
                'their rules and give each file a label'
            )
        return ''

    @cached_property
    def _files(self) -> dict[int, list[str]]:
        """The names of the parts by number, in rising order. Only the parts
        with the film name of the first part count."""
        files: dict[int, list[str]] = {}
        for part in self._found:
            if part[1] == self._found[0][1]:
                files.setdefault(int(part[2]), []).append(part[0])
        return files

    @property
    def _others(self) -> list[str]:
        """The names that `_files` does not hold."""
        return sorted({*self._names} - {*self._placed})

    @property
    def _shown_folder(self) -> str:
        """The folder in the form of the line."""
        return quoted_if_needed(self._folder)

    @property
    def _placed(self) -> list[str]:
        """The names of `_files`, in the order of the parts."""
        return [name for names in self._files.values() for name in names]

    @property
    def _repeated(self) -> int:
        """The first number that 2 or more files take, or 0."""
        return next(
            (number for number, names in self._files.items() if names[1:]), 0
        )

    @property
    def _repeated_files(self) -> list[str]:
        """The names of the part `_repeated`."""
        return self._files[self._repeated]

    def _shown(self, names: list[str]) -> str:
        """Return the names in the form of the line."""
        return ', '.join(map(self._form, names))

    @property
    def _missing(self) -> list[str]:
        """The numbers below the last part that no file takes."""
        return [
            str(number)
            for number in range(1, max(self._files))
                if number not in self._files
        ]  # fmt: skip

    @cached_property
    def _found(self) -> list[re.Match[str]]:
        """The match of each name of a part, in the order of the names."""
        return [
            part
            for name in sorted(self._names)
                if (part := PART_NAME.fullmatch(name))
        ]  # fmt: skip

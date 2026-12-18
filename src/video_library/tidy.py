"""The listing and the catalog that tidy 1 folder of a library.

`tidy` reads only the save file and the TMDb cache. It does not walk a
drive, and it does not use the network.
"""

import re
from functools import cached_property
from os import O_NOFOLLOW
from os.path import samefile
from pathlib import Path
from typing import NamedTuple

from .batch import SaveFile
from .controls import escaped
from .identity import toml_value
from .names import YEAR_WORD, slug
from .tmdb import Cache, Entry, Miss
from .wholefile import write_whole

# The side folders whose title folders tidy plans.
_SIDES = frozenset(('shows',))
# A folder name in its slug form: the name, then a year word or nothing.
_KEY = re.compile(rf'(.*?)(?:\.({YEAR_WORD}))?')
_REMOVE = 'action = "remove"\n'
_KEEP = 'action = "keep"\n'
# The text of each case of a ruling, and its options, the recommended
# option first.
_CASES = {
    'sample': ('a file in a sample folder', ('remove', 'keep')),
    'no-code': ('a video without an episode code', ('remove', 'keep')),
    'unknown': (
        'a file of a kind that plan does not place',
        ('remove', 'keep'),
    ),
    'missing-code': (
        'the cache holds no episode of its code',
        ('place it by its code, with the title of its old name', 'remove'),
    ),
    'two-codes': (
        'a video of 2 or more episodes',
        ('the title of the first episode', 'another title'),
    ),
}


class Tidy:
    """The tidy of 1 title folder of a library, such as `shows/x`, from the
    save file of the library and the TMDb cache."""

    def __init__(self, folder: str, batch: SaveFile, cache: Cache) -> None:
        self._folder = folder
        self._batch = batch
        self._cache = cache

    def write(self, out: Path) -> None:
        """Write the files of the tidy into the new folder `out`:
        `listing.tsv`, and `catalog.toml` when the tidy has no question.

        Parameters
        ----------
        out
            A folder that does not exist, outside the library root.

        Raises
        ------
        OSError
            The save file or the cache cannot be read, or a write fails.
        ValueError
            `out` exists or lies inside the library root, the save file
            names no root, the target is not
            a show folder of the save file, or the save file or the cache
            holds a fault.
        """
        if out.exists(follow_symlinks=False):
            raise ValueError(
                f'--out exists: {escaped(str(out))}; give a new folder'
            )
        if self._inside_root(out):
            raise ValueError(
                '--out lies inside the library root '
                f'{escaped(str(self._batch.root))}; give a folder outside it'
            )
        # The files are computed before the folder exists, so that a stop
        # leaves no folder.
        self._outputs  # noqa: B018
        out.mkdir(parents=True)
        for name, text in self._outputs.items():
            write_whole(
                out / name, text.encode(), name, new=True, flags=O_NOFOLLOW
            )

    def _inside_root(self, out: Path) -> bool:
        """Return whether `out` lies inside the library root of the save
        file: by its resolved path, or by a folder above it that is the
        root, so that another path of the root counts too.

        Raises
        ------
        ValueError
            The save file names no root, as the save file of a listing.
        """
        root = self._batch.root
        if root is None:
            raise ValueError(
                'the save file names no library root: give the save file '
                'of a library'
            )
        return out.resolve().is_relative_to(Path(root).resolve()) or any(
            _same(folder, root) for folder in out.absolute().parents
        )

    @cached_property
    def _outputs(self) -> dict[str, str]:
        """The text of each file of the tidy by its name: `listing.tsv`,
        and `catalog.toml` when the tidy has no question. Raises as
        `_listing` and `_catalog` do."""
        return {
            'listing.tsv': ''.join(f'{line}\n' for line in self._listing),
            **({} if self.question else {'catalog.toml': self._catalog}),
        }

    @property
    def _listing(self) -> list[str]:
        """The listing line of each saved entry of the target folder and of
        its twin in `_removed/`, the 2 folders included, in the order of a
        walk. A folder line holds the size 0.

        Raises
        ------
        OSError
            The save file cannot be read.
        ValueError
            The target is not a folder directly in `shows/`, the save file
            holds no file below it, or the save file holds no valid
            document.
        """
        if not self._files:
            raise ValueError(
                f'the save file holds no file below {escaped(self._folder)}'
            )
        return [
            f'{kind}\t{size}\t{path}'
            for kind, size, path in sorted(self._entries, key=_walk_key)
        ]

    @property
    def _files(self) -> list[str]:
        """The path of each saved file below the target folder."""
        return [
            path
            for kind, _, path in self._entries
                if kind == 'f' and _below(path, self._folders[:1])
        ]  # fmt: skip

    @cached_property
    def _entries(self) -> list[tuple[str, int, str]]:
        """The kind, the size and the path of each saved entry of the 2
        folders of `_folders` and below them."""
        return [
            entry
            for entry in self._saved
                if _below(entry[2], self._folders)
        ]  # fmt: skip

    @property
    def _saved(self) -> list[tuple[str, int, str]]:
        """The kind, the size and the path of each saved entry. A folder
        has the size 0."""
        return [
            *(('d', 0, path) for path in self._batch.folders),
            *(('f', file.size, file.path) for file in self._batch.files),
        ]

    @property
    def _folders(self) -> tuple[str, str]:
        """The target folder and its twin in `_removed/`.

        Raises
        ------
        ValueError
            The target lies below `movies/`, or it is not a folder directly
            in a side folder of `_SIDES`.
        """
        side, _, name = self._folder.partition('/')
        if side == 'movies':
            raise ValueError(f'tidy plans shows only: {escaped(self._folder)}')
        if side not in _SIDES or not name or '/' in name:
            raise ValueError(
                f'tidy takes a folder shows/<name>: {escaped(self._folder)}'
            )
        return (self._folder, f'_removed/{self._folder}')

    @property
    def question(self) -> str:
        """The question of a show that the cache does not answer, or ''.

        Raises
        ------
        OSError
            The cache cannot be read.
        ValueError
            The cache holds a fault.
        """
        try:
            self._entry  # noqa: B018
        except Miss:
            return (
                'question: the cache holds no single show for '
                f'{escaped(self._folder)}: look up the show '
                f"'{escaped(self._name)}' and hand over the answer with "
                "'lookup take', or pin 1 show with 'lookup pin'"
            )
        if self._namesake:
            return (
                f'question: the show of {escaped(self._folder)} takes the '
                f'name {escaped(self._show)} of the show folder '
                f'{escaped(self._namesake)}: pin the show of each folder '
                "with 'lookup pin'"
            )
        return ''

    @cached_property
    def _entry(self) -> Entry:
        """The cache entry of the show of the target folder.

        Raises
        ------
        Miss
            The cache holds no entry of the show, or more than 1.
        OSError
            The cache cannot be read.
        ValueError
            The cache holds a fault.
        """
        return self._cache.entry('tv', self._show_id)

    @property
    def _show_id(self) -> int:
        """The TMDb id of the show of the folder name and its year. Raises
        as `_entry` does."""
        return self._cache.find('tv', *_name_key(self._name))

    @property
    def _name(self) -> str:
        """The name of the target folder."""
        return self._folder.partition('/')[2]

    @property
    def _namesake(self) -> str:
        """The other show folder of the save file whose name is the name of
        the show, case ignored, or ''."""
        return next(
            (
                folder
                for folder in self._other_folders
                    if slug(folder.partition('/')[2]) == self._show
            ),
            '',
        )  # fmt: skip

    @property
    def _catalog(self) -> str:
        """The catalog as TOML text. Raises as `_entry` does."""
        return self._show_table

    @property
    def _show_table(self) -> str:
        """The rule of each file below the target folder that no other rule
        matches: the show keys, without `rest`."""
        return f'[[rule]]\nmatch = {self._pattern}\n{self._show_keys}'

    @property
    def _pattern(self) -> str:
        """The match of each path below the target folder, as a TOML
        value."""
        return toml_value(f'^{re.escape(self._folder)}/')

    @cached_property
    def _show_keys(self) -> str:
        """The keys `show`, `regular_seasons` and `tmdb` of a rule of the
        show, 1 line each."""
        return (
            f'show = {toml_value(self._show)}\n'
            f'regular_seasons = {self._entry.regular_seasons}\n'
            f'tmdb = {self._entry.id}\n'
        )

    @cached_property
    def _show(self) -> str:
        """The library name of the show: the name of the cache title, with
        the year of the show when another show folder of the save file has
        that name."""
        if self._entry.year and self._title_name in self._other_names:
            return f'{self._title_name}.{self._entry.year}'
        return self._title_name

    @property
    def _title_name(self) -> str:
        """The library name of the cache title of the show."""
        return slug(self._entry.title)

    @property
    def _other_names(self) -> set[str]:
        """The name of each folder of `_other_folders`, without its
        year."""
        return {
            _name_key(folder.partition('/')[2])[0]
            for folder in self._other_folders
        }

    @property
    def _other_folders(self) -> list[str]:
        """Each other folder directly in `shows/` of the save file."""
        return [
            folder
            for folder in self._batch.folders
                if folder.count('/') == 1
                and folder.startswith('shows/')
                and folder != self._folder
        ]  # fmt: skip

    @cached_property
    def _steps(self) -> dict[str, '_Step']:
        raise NotImplementedError

    def _step(self, path: str) -> '_Step':
        raise NotImplementedError

    def _video_step(self, placement: object) -> '_Step':
        raise NotImplementedError

    @property
    def _placed_steps(self) -> dict[str, '_Step']:
        """The step of each saved file below the target folder from its
        placement, in the order of a walk."""
        raise NotImplementedError

    @property
    def _own_paths(self) -> frozenset[str]:
        """The path of each file that the plan of `_draft` moves onto its
        own path."""
        raise NotImplementedError

    @property
    def _draft(self) -> str:
        """The catalog of the placed steps without rulings, as TOML text."""
        raise NotImplementedError


class _Step(NamedTuple):
    """What the catalog does with 1 saved file: the word of its record,
    the keys of its own rule or '', and the case of its ruling or ''."""

    rule: str
    keys: str = ''
    case: str = ''


def _rule_table(path: str, keys: str, ruling: str) -> str:
    raise NotImplementedError


def _ruling_table(ruling: str, path: str, case: str) -> str:
    raise NotImplementedError


def _below(path: str, folders: tuple[str, ...]) -> bool:
    """Return whether `path` is a folder of `folders` or lies below one."""
    return any(
        path == folder or path.startswith(f'{folder}/') for folder in folders
    )


def _same(folder: Path, root: str) -> bool:
    """Return whether `folder` is the folder `root` by file identity, and
    False when either does not exist."""
    try:
        return samefile(folder, root)
    except FileNotFoundError:
        return False


def _walk_key(entry: tuple[str, int, str]) -> list[str]:
    """Return the parts of the path of a listing entry, which sort as a
    walk lists them."""
    return entry[2].split('/')


def _name_key(name: str) -> tuple[str, int | None]:
    """Return the library name of a folder name without its year word, and
    that year or None."""
    found = _KEY.fullmatch(slug(name))
    year = found[2]
    return (found[1], int(year) if year else None)


def _no_text(path: str, limit: int | None = None) -> str:
    """Return the empty text of the listed file at `path`: the plan of a
    tidy reads no file."""
    raise NotImplementedError

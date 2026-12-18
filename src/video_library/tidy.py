"""The listing and the catalog that tidy 1 folder of a library.

`tidy` reads only the save file and the TMDb cache. It does not walk a
drive, and it does not use the network.
"""

from functools import cached_property
from os import O_NOFOLLOW
from os.path import samefile
from pathlib import Path

from .batch import SaveFile
from .controls import escaped
from .tmdb import Cache, Entry
from .wholefile import write_whole

# The side folders whose title folders tidy plans.
_SIDES = frozenset(('shows',))


class Tidy:
    """The tidy of 1 title folder of a library, such as `shows/x`, from the
    save file of the library and the TMDb cache."""

    def __init__(self, folder: str, batch: SaveFile, cache: Cache) -> None:
        self._folder = folder
        self._batch = batch
        self._cache = cache

    def write(self, out: Path) -> None:
        """Write the files of the tidy into the new folder `out`.

        Parameters
        ----------
        out
            A folder that does not exist, outside the library root.

        Raises
        ------
        OSError
            The save file cannot be read, or a write fails.
        ValueError
            `out` exists or lies inside the library root, the save file
            names no root, the target is not
            a show folder of the save file, or the save file holds no valid
            document.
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
        """The text of each file of the tidy by its name. Raises as
        `_listing` does."""
        return {'listing.tsv': ''.join(f'{line}\n' for line in self._listing)}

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
        raise NotImplementedError

    @cached_property
    def _entry(self) -> Entry:
        raise NotImplementedError

    @property
    def _show_id(self) -> int:
        raise NotImplementedError

    @property
    def _show_table(self) -> str:
        raise NotImplementedError

    @cached_property
    def _show(self) -> str:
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

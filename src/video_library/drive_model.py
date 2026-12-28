"""The drive as the steps of a dry run leave it."""

from collections.abc import Iterable
from pathlib import PurePosixPath

from .drive import Drive, DriveEntry
from .library import folders_of
from .steps import CreateFile, DriveStep, MakeFolder, MoveFile

_MADE_FOLDER = DriveEntry(
    is_file=False, is_folder=True, size=0, other_device=False
)
# The model of a dry run holds no content, so a new file has no true size.
_MADE_FILE = DriveEntry(
    is_file=True, is_folder=False, size=0, other_device=False
)


class DriveModel:
    """The paths of a drive as the steps of a dry run leave them.

    The model starts equal to the drive without the `freed` paths. `take`
    changes only the model, which gives no root to write to.
    """

    def __init__(
        self, drive: 'Drive | DriveModel', freed: Iterable[str] = ()
    ) -> None:
        self._drive = drive
        self._freed = set(freed)
        self._filled: dict[str, str] = {}
        self._made: dict[str, DriveEntry] = {}

    def entry(self, path: str) -> DriveEntry | None:
        """Return the facts of the file or folder at a path, or None."""
        if path in self._freed:
            return None
        if path in self._made:
            return self._made[path]
        return self._drive.entry(self._place(path))

    def scratch_refusal(self, path: str) -> str:
        """Return why a run must not use a scratch path, or ''."""
        if path in self._freed:
            return ''
        return self._drive.scratch_refusal(path)

    def names(self, folder: str) -> list[str]:
        """Return the name of each entry of a folder that no step frees."""
        if folder in self._made and self._drive.entry(folder) is None:
            names = self._new_names(folder)
        else:
            names = self._drive.names(self._place(folder))
        return [
            name for name in names if f'{folder}/{name}' not in self._freed
        ]

    def _new_names(self, folder: str) -> list[str]:
        """Return the name of each entry that the steps put in a folder."""
        return [
            path.name
            for path in map(PurePosixPath, [*self._filled, *self._made])
                if str(path.parent) == folder
        ]  # fmt: skip

    def content(self, path: str, most: int) -> bytes:
        """Return the first `most` bytes of a file."""
        return self._drive.content(self._place(path), most)

    def take(self, step: DriveStep) -> None:
        """Take one step in the model.

        Parameters
        ----------
        step
            A step of a run, or the reversal of one.
        """
        if isinstance(step, MoveFile):
            if step.undoes:
                self._restore_folders(folders_of(step.new))
            else:
                self._make_folders(step.new)
            self._filled[step.new] = self._place(step.old)
            self._freed.discard(step.new)
            self._freed.add(step.old)
        elif isinstance(step, CreateFile):
            self._make_folders(step.path)
            self._made[step.path] = _MADE_FILE
            self._freed.discard(step.path)
        elif isinstance(step, MakeFolder):
            if step.undoes:
                self._restore_folders([*folders_of(step.path), step.path])
            else:
                self._made[step.path] = _MADE_FOLDER
        else:
            self._freed.add(step.path)

    def _make_folders(self, path: str) -> None:
        """Make each folder of a new path."""
        self._made |= dict.fromkeys(folders_of(path), _MADE_FOLDER)

    def _restore_folders(self, folders: Iterable[str]) -> None:
        """Make each folder that the model does not hold."""
        for folder in folders:
            if self.entry(folder) is None:
                self._made[folder] = _MADE_FOLDER
                self._freed.discard(folder)

    def _place(self, path: str) -> str:
        """Return the drive path that holds the content of a plan path."""
        return self._filled.get(path, path)

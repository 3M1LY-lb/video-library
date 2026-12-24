"""The steps that change a drive. Each step tests itself on a view of the
drive, and changes nothing."""

from dataclasses import dataclass, field
from typing import Protocol

from .drive import DriveEntry
from .library import Row


@dataclass(frozen=True)
class DriveStep:
    """One change of a drive, and each test that it must pass.

    A step only reads a view of the drive. `undoes` holds the journal words
    of the step that this one reverses.
    """

    undoes: Row | None = field(default=None, kw_only=True)

    def refusal(self, view: 'DriveView') -> str:
        """Return the line that refuses this step on a view of the drive,
        or ''.

        Parameters
        ----------
        view
            The drive, or the drive as the earlier steps leave it.
        """
        raise NotImplementedError

    def target_refusal(self, view: 'DriveView') -> str:
        """Return why the path that this step fills refuses it, or ''."""
        raise NotImplementedError

    def source_refusal(self, view: 'DriveView') -> str:
        """Return why the path that this step empties, or the scratch path
        of a new file, refuses it, or ''."""
        raise NotImplementedError

    @property
    def reversal(self) -> 'DriveStep | None':
        """The step that undoes this one, or None."""
        raise NotImplementedError


@dataclass(frozen=True)
class MakeFolder(DriveStep):
    """A new folder, or a removed folder that comes back."""

    path: str

    @property
    def row(self) -> Row:
        """The journal words of this step."""
        raise NotImplementedError

    @property
    def reversal(self) -> 'RemoveFolder | None':
        """The removal of the new folder, or None for a reversal."""
        raise NotImplementedError

    def target_refusal(self, view: 'DriveView') -> str:
        """Return why the path refuses a folder, or ''. A folder that is
        there passes."""
        raise NotImplementedError


@dataclass(frozen=True)
class RemoveFolder(DriveStep):
    """The removal of an empty folder: an old one, or one that a run
    made."""

    path: str

    @property
    def row(self) -> Row:
        """The journal words of this step."""
        raise NotImplementedError

    @property
    def reversal(self) -> 'MakeFolder | None':
        """The step that makes the folder again, or None for a reversal."""
        raise NotImplementedError

    def refusal(self, view: 'DriveView') -> str:
        """Return the line that refuses this step on a view of the drive,
        or ''. A folder that holds an entry stays."""
        raise NotImplementedError

    def source_refusal(self, view: 'DriveView') -> str:
        """Return why a reversal does not find the folder that the run
        made, or ''."""
        raise NotImplementedError

    def names_refusal(self, view: 'DriveView') -> str:
        """Return why a folder that holds an entry stays, or ''. The read
        fails when the folder is missing."""
        raise NotImplementedError


class DriveView(Protocol):
    """The reads of a drive, or of a model of it, that a step needs."""

    def entry(self, path: str) -> DriveEntry | None: ...

    def names(self, folder: str) -> list[str]: ...

    def content(self, path: str, most: int) -> bytes: ...

    def scratch_refusal(self, path: str) -> str: ...


def _old_folder_text(path: str, view: DriveView) -> str:
    """Return the line of the first folder of an old path that is not a
    folder on the drive, or ''."""
    raise NotImplementedError

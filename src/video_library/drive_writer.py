"""The changes of a drive in a real run."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from os.path import abspath
from pathlib import Path
from secrets import token_hex

from .drive import Drive, HeldFolders
from .files import named
from .journal import Journal
from .noreplace import rename
from .steps import DriveStep, DriveView, MoveFile, RunStopped

_PROBE_PREFIX = '.video-library-probe-'
# Each kind of step that the writer takes.
_KnownStep = MoveFile


class DriveWriter:
    """The object that changes the drive of one real run.

    Parameters
    ----------
    drive
        The open drive of the run.
    journal
        The journal of the run.
    """

    def __init__(self, drive: Drive, journal: Journal) -> None:
        self._drive = drive
        self._journal = journal
        self._is_proved = False

    def take(self, step: DriveStep) -> None:
        """Take one step of the run between its two journal lines.

        The step tests the drive before the first line. After that line it
        tests the open folders that the change then uses.

        Parameters
        ----------
        step
            The step, or the reversal of a done step.

        Raises
        ------
        NotImplementedError
            The writer does not take a step of this kind.
        RunStopped
            The step refuses the drive, the proof of `prove` fails, another
            program takes the new path, or the flush of a folder fails.
        DriveRefusal
            The root is no longer the folder that the run opened.
            The drive refuses a path of the step.
        JournalError
            The journal is missing or changed since the run read it.
        OSError
            A call of the system fails.
        """
        raise NotImplementedError

    def prove(self) -> None:
        """Prove that a rename under the root refuses to replace a file.

        The proof renames only two scratch files of its own.

        Raises
        ------
        RunStopped
            The rename replaces the file or fails.
        DriveRefusal
            The root is no longer the folder that the run opened.
        JournalError
            The journal is missing or changed since the run read it.
        OSError
            The root takes no scratch file.
        """
        self._drive.check_root()
        with self._drive.hold('.') as held:
            [root] = held.descriptors
            with (
                # A rename that replaces the second file takes the first away.
                self._scratch_file(root, missing_ok=True) as first,
                self._scratch_file(root) as second,
            ):
                failure = _probe_failure(first, second, root)
        if failure:
            raise RunStopped(f'probe failed, nothing changed: {failure}')

    @contextmanager
    def _scratch_file(
        self, root: int, *, missing_ok: bool = False
    ) -> Iterator[str]:
        """Make an empty scratch file in the open root, give its name, and
        remove it after the `with` block. With `missing_ok` the block can
        take the file away."""
        self._journal.check()
        name = f'{_PROBE_PREFIX}{token_hex(8)}'
        path = Path(abspath(self._drive.root), name)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        with named(path):
            os.close(os.open(name, flags, 0o600, dir_fd=root))
        try:
            yield name
        finally:
            try:
                with named(path):
                    os.unlink(name, dir_fd=root)
            except FileNotFoundError:
                if not missing_ok:
                    raise

    def _change(self, step: _KnownStep) -> None:
        """Test a step in the held folders of its paths, change the drive
        there, and flush each folder."""
        raise NotImplementedError

    @contextmanager
    def _errors(self, step: _KnownStep) -> Iterator[None]:
        """Name the full path of each path of a step in each OSError of the
        `with` block."""
        raise NotImplementedError

    @contextmanager
    def _hold(self, step: _KnownStep) -> Iterator[HeldFolders]:
        """Hold the folder of each path of a step open. When a folder is
        gone, the refusal of the step says which path is missing."""
        raise NotImplementedError


def _check(step: DriveStep, view: DriveView) -> None:
    """Raise RunStopped when a step refuses a view of the drive."""
    raise NotImplementedError


def _paths(step: _KnownStep) -> list[str]:
    """Return each path that a step changes. The last one is the path that
    it fills."""
    raise NotImplementedError


def _move(step: MoveFile, held: HeldFolders) -> None:
    """Rename the file of a step in the held folders."""
    raise NotImplementedError


def _flush(path: str, held: HeldFolders) -> None:
    """Flush each held folder, so that the change at a path is on the disk
    before the run goes on. The folder that a file enters comes first: a
    power cut between 2 flushes must not leave the file in no folder."""
    raise NotImplementedError


def _check_flush(root: int) -> None:
    """Raise RunStopped when the open root folder does not flush. A run then
    stops before its first change, not after it."""
    raise NotImplementedError


def _probe_failure(first: str, second: str, root: int) -> str:
    """Return why a rename of `first` onto `second`, both in the open root,
    did not refuse.

    The text is empty when the rename refuses.
    """
    try:
        rename(first, second, root, root)
    except FileExistsError:
        return ''
    except OSError as error:
        cause = f'the rename fails: {error.strerror}'
    else:
        cause = 'the rename replaces an existing file'
    return (
        f'{cause}; a run needs a rename under the root that refuses to '
        'replace a file'
    )

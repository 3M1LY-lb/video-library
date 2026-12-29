"""The changes of a drive in a real run."""

import os
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager, suppress
from os.path import abspath, samestat
from pathlib import Path, PurePosixPath
from secrets import token_hex

from .drive import Drive, HeldFolders
from .files import named
from .journal import Journal
from .library import folders_of
from .noreplace import rename
from .steps import (
    CreateFile,
    DriveStep,
    DriveView,
    MakeFolder,
    MoveFile,
    RemoveFile,
    RemoveFolder,
    RunStopped,
    preview_data,
)
from .wholefile import write_new

# The mode of a new file, less the bits of the umask.
_NEW_MODE = 0o666
_PROBE_PREFIX = '.video-library-probe-'
# This open only holds a file. It does not need permission to read the file.
_HOLD_FLAGS = os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC
# Each kind of step that the writer takes.
_KnownStep = MoveFile | CreateFile | RemoveFile | MakeFolder | RemoveFolder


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
        self._is_flushed = False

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
            The step refuses the drive or its preview file, the test of
            `prove` or `check_flush` fails, another program takes the new
            path or replaces the file to remove, the system keeps an old
            folder, or the flush of a folder fails.
        DriveRefusal
            The root is no longer the folder that the run opened.
            The drive refuses a path of the step.
        JournalError
            The journal is missing or changed since the run read it.
        OSError
            A call of the system fails.
        """
        if not isinstance(step, _KnownStep):
            raise NotImplementedError(step)
        _check(step, self._drive)
        self._test_root(step)
        begun, ended = ('undo', 'undone') if step.undoes else ('start', 'done')
        self._drive.check_root()
        self._journal.record(begun, step.row)
        self._journal.check()
        if not self._is_gone(step):
            self._change(step)
        self._journal.record(ended, step.row)

    def _test_root(self, step: _KnownStep) -> None:
        """Test the root folder 1 time for the steps that need the same
        test."""
        if _is_delete(step):
            if not self._is_flushed:
                self.check_flush()
        elif not self._is_proved:
            self.prove()

    def prove(self) -> None:
        """Prove that a rename under the root refuses to replace a file.

        The proof renames only two scratch files of its own.

        Raises
        ------
        RunStopped
            The root folder does not flush.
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
            _check_flush(root)
            with (
                # A rename that replaces the second file takes the first away.
                self._scratch_file(root, missing_ok=True) as first,
                self._scratch_file(root) as second,
            ):
                failure = _probe_failure(first, second, root)
        if failure:
            raise RunStopped(f'probe failed, nothing changed: {failure}')
        self._is_proved = True

    def check_flush(self) -> None:
        """Test that the root folder flushes. A delete renames no file, so it
        does not need the proof of `prove`.

        Raises
        ------
        RunStopped
            The root folder does not flush.
        DriveRefusal
            The root is no longer the folder that the run opened.
        """
        self._drive.check_root()
        with self._drive.hold('.') as held:
            [root] = held.descriptors
            _check_flush(root)
        self._is_flushed = True

    def settle(self, step: _KnownStep) -> None:
        """Write the second journal line of a step that a stop left open and
        that the drive shows complete.

        The flush of each folder of the step comes first. The step asks the
        held folder again for the path that it fills, or for the file that it
        removes. A folder that the step only empties can be missing, but a
        delete counts as done only when that folder opens.

        Parameters
        ----------
        step
            The step, or the reversal of a done step.

        Raises
        ------
        RunStopped
            The path that the step fills is empty, or its folder is missing.
            The file of a removal is there, the folder of a deleted file is
            missing, or the flush of a folder fails.
        DriveRefusal
            The root is no longer the folder that the run opened.
            The drive refuses a path of the step.
        JournalError
            The journal is missing or changed since the run read it.
        """
        self._drive.check_root()
        # The folder that a file enters comes first, as in `_flush`.
        for folder in reversed(dict.fromkeys(_folders(step))):
            try:
                with self._drive.hold(folder) as held:
                    _check_settled(step, folder, held)
                    _flush(_paths(step)[-1], held)
            except (FileNotFoundError, NotADirectoryError) as error:
                if _is_delete(step):
                    raise RunStopped(step.folder_text) from error
                if _fills(step, folder):
                    raise RunStopped(
                        _changed_text(_paths(step)[-1])
                    ) from error
        self._journal.record('undone' if step.undoes else 'done', step.row)

    def clear_scratch(self, step: CreateFile) -> None:
        """Remove the scratch file that a stop left, from its held folder. A
        missing file or folder passes.

        Parameters
        ----------
        step
            The step whose last journal line is its start.

        Raises
        ------
        RunStopped
            The entry at the scratch path is not a regular file.
        DriveRefusal
            The root is no longer the folder that the run opened.
            The drive refuses a folder of the path.
        JournalError
            The journal is missing or changed since the run read it.
        OSError
            A call of the system fails.
        """
        self._drive.check_root()
        with (
            suppress(FileNotFoundError),
            named(self._drive.root / step.scratch),
            self._drive.hold(_folder(step.scratch)) as held,
        ):
            if refusal := step.source_refusal(held):
                raise RunStopped(refusal)
            folder, name = held.place(step.scratch)
            self._journal.check()
            os.unlink(name, dir_fd=folder)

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

    def _is_gone(self, step: _KnownStep) -> bool:
        """Return whether a step removes a new folder that has left the
        drive. The step then counts as taken."""
        return (
            isinstance(step, RemoveFolder)
            and step.undoes is not None
            and self._drive.entry(step.path) is None
        )

    def _change(self, step: _KnownStep) -> None:
        """Test a step in the held folders of its paths, change the drive
        there, and flush each folder. A reversal that fills an old path first
        makes the missing folders of that path."""
        if step.undoes and isinstance(step, MoveFile | MakeFolder):
            _check(step, self._drive)
            self._make_folders(_paths(step)[-1])
        # An error of the preview file names no path of the drive.
        data = (
            preview_data(step.preview) if isinstance(step, CreateFile) else b''
        )
        with self._errors(step), self._hold(step) as held:
            _check(step, held)
            if isinstance(step, CreateFile):
                self._create(step, data, held)
            else:
                _act(step, held)
            _flush(_paths(step)[-1], held)

    def _make_folders(self, path: str) -> None:
        """Make each missing folder of an old path, one at a time below the
        open root. The journal holds no line of them."""
        for folder in folders_of(path):
            if self._drive.entry(folder) is not None:
                continue
            with self._drive.hold(_folder(folder)) as held:
                parent, name = held.place(folder)
                with named(self._drive.root / folder):
                    os.mkdir(name, dir_fd=parent)
                _flush(folder, held)
            self._journal.check()

    @contextmanager
    def _errors(self, step: _KnownStep) -> Iterator[None]:
        """Name the full path of each path of a step in each OSError of the
        `with` block. An error that names the preview file of a new file
        keeps its path. An old folder that the system keeps gives
        RunStopped."""
        try:
            yield
        except OSError as error:
            is_removal = isinstance(step, RemoveFile) and step.undoes
            if is_removal and error.filename == str(step.known):
                raise
            if isinstance(step, RemoveFolder) and not step.undoes:
                raise RunStopped(
                    f'cannot remove folder {step.path}: {error.strerror}'
                ) from error
            path, *other = (self._drive.root / path for path in _paths(step))
            raise OSError(
                error.errno, error.strerror, str(path), None, *map(str, other)
            ) from error

    @contextmanager
    def _hold(self, step: _KnownStep) -> Iterator[HeldFolders]:
        """Hold the folder of each path of a step open. When a folder is
        gone, the refusal of the step says which path is missing."""
        with ExitStack() as walks:
            try:
                held = walks.enter_context(self._drive.hold(*_folders(step)))
            except (FileNotFoundError, NotADirectoryError):
                _check(step, self._drive)
                raise
            yield held

    def _create(
        self, step: CreateFile, data: bytes, held: HeldFolders
    ) -> None:
        """Write a new file under its scratch name in the held folder, and
        rename it. The new path never shows a part of the file."""
        folder, scratch = held.place(step.scratch)
        _, new = held.place(step.path)
        write_new(scratch, data, _NEW_MODE, folder, flush=True)
        self._journal.check()
        try:
            rename(scratch, new, folder, folder)
        except FileExistsError as error:
            raise RunStopped(f'new path exists: {step.path}') from error


def _is_delete(step: _KnownStep) -> bool:
    """Return whether a step removes a listed file."""
    return isinstance(step, RemoveFile) and not step.undoes


def _check(step: DriveStep, view: DriveView) -> None:
    """Raise RunStopped when a step refuses a view of the drive."""
    if refusal := step.refusal(view):
        raise RunStopped(refusal)


def _paths(step: _KnownStep) -> list[str]:
    """Return each path that a step changes. The last one is the path that
    it fills."""
    if isinstance(step, MoveFile):
        return [step.old, step.new]
    if isinstance(step, CreateFile):
        return [step.scratch, step.path]
    return [step.path]


def _folders(step: _KnownStep) -> list[str]:
    """Return the folder of each path that a step changes."""
    return [_folder(path) for path in _paths(step)]


def _folder(path: str) -> str:
    """Return the folder that a path is directly in."""
    return str(PurePosixPath(path).parent)


def _act(step: _KnownStep, held: HeldFolders) -> None:
    """Change the drive in the held folders as a step says."""
    if isinstance(step, MoveFile):
        _move(step, held)
        return
    if isinstance(step, RemoveFile):
        _remove(step, held)
        return
    folder, name = held.place(step.path)
    if isinstance(step, RemoveFolder):
        os.rmdir(name, dir_fd=folder)
    # An old folder can be there again.
    elif not step.undoes or held.entry(step.path) is None:
        os.mkdir(name, dir_fd=folder)


def _move(step: MoveFile, held: HeldFolders) -> None:
    """Rename the file of a step in the held folders."""
    old_folder, old = held.place(step.old)
    new_folder, new = held.place(step.new)
    try:
        rename(old, new, old_folder, new_folder)
    except FileExistsError as error:
        side = 'old' if step.undoes else 'new'
        raise RunStopped(f'{side} path exists: {step.new}') from error


def _remove(step: RemoveFile, held: HeldFolders) -> None:
    """Remove the file of a step from its held folder, when the file that
    the step tests is still the one at the name."""
    folder, name = held.place(step.path)
    # The open file keeps its inode number, so no other file can take it.
    file = os.open(name, _HOLD_FLAGS, dir_fd=folder)
    try:
        _check(step, held)
        found = os.stat(name, dir_fd=folder, follow_symlinks=False)
        if not samestat(os.fstat(file), found):
            raise RunStopped(_changed_text(step.path))
        os.unlink(name, dir_fd=folder)
    finally:
        os.close(file)


def _check_settled(step: _KnownStep, folder: str, held: HeldFolders) -> None:
    """Raise RunStopped when the held `folder` holds the file that a step
    removes, or does not hold the entry that a step puts there."""
    path = _paths(step)[-1]
    if isinstance(step, RemoveFile):
        is_open = held.entry(path) is not None
    else:
        is_open = _fills(step, folder) and held.entry(path) is None
    if is_open:
        raise RunStopped(_changed_text(path))


def _fills(step: _KnownStep, folder: str) -> bool:
    """Return whether a step puts a file or a folder into `folder`."""
    if isinstance(step, RemoveFile | RemoveFolder):
        return False
    return folder == _folder(_paths(step)[-1])


def _changed_text(path: str) -> str:
    """Return the line of a path that another program changes during a
    step."""
    return (
        f'file changed during its step: {path}; stop each other program that '
        'writes to the drive, then run the command again'
    )


def _flush(path: str, held: HeldFolders) -> None:
    """Flush each held folder, so that the change at a path is on the disk
    before the run goes on. The folder that a file enters comes first: a
    power cut between 2 flushes must not leave the file in no folder."""
    try:
        for folder in reversed(held.descriptors):
            os.fsync(folder)
    except OSError as error:
        raise RunStopped(
            f'the flush of a folder fails after the step of {path}: '
            f'{error.strerror}'
        ) from error


def _check_flush(root: int) -> None:
    """Raise RunStopped when the open root folder does not flush. A run then
    stops before its first change, not after it."""
    try:
        os.fsync(root)
    except OSError as error:
        raise RunStopped(
            'probe failed, nothing changed: the flush of the root folder '
            f'fails: {error.strerror}'
        ) from error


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

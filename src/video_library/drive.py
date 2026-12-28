"""The library root of a drive run, and the rules of each read below it: a
path stays below the root, follows no symbolic link, and stays on the
device of the root.
"""

import os
from collections.abc import Iterator
from contextlib import (
    AbstractContextManager,
    ExitStack,
    contextmanager,
    nullcontext,
)
from os.path import realpath
from pathlib import Path, PurePosixPath
from stat import S_ISDIR, S_ISLNK, S_ISREG
from typing import NamedTuple, Self

from .controls import escaped
from .files import (
    BadFile,
    check_below,
    check_search,
    folder_below,
    is_folder_at,
    lies_in,
    named,
    other_device,
    regular_file,
)
from .names import NAME_LIMIT

_PATH_LIMIT = 4095


class Drive:
    """The library root of one run, open for the length of a `with` block.

    Each read walks from the open root to its path, one folder at a time,
    unless the caller gives the open folder of the path. No read changes
    the drive.

    Parameters
    ----------
    root
        The root folder. Only the caller names it, so it can be a link.
    """

    def __init__(self, root: Path) -> None:
        self.root = root

    def __enter__(self) -> Self:
        """Open the root folder for the reads.

        Raises
        ------
        DriveRefusal
            The root does not open.
        """
        try:
            self._descriptor = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        except OSError as error:
            raise self._closed_root(
                error,
                'give the folder read permission and each folder above it '
                'search permission, then run the command again',
            ) from error
        return self

    def _closed_root(
        self, error: OSError, permission_way: str
    ) -> 'DriveRefusal':
        """Return the refusal of a root that does not open. The way out of a
        PermissionError is `permission_way`."""
        if isinstance(error, PermissionError):
            way = permission_way
        else:
            way = 'connect the drive, or fix --root'
        return DriveRefusal(
            f'root does not open: {escaped(str(self.root))}: '
            f'{error.strerror}; {way}'
        )

    def __exit__(self, *_: object) -> None:
        """Close the root folder. A later read raises AttributeError."""
        os.close(self._descriptor)
        # The system gives the number of a closed descriptor to another file.
        del self._descriptor

    @property
    def writable(self) -> bool:
        """Whether this process can write to the root folder."""
        return os.access('.', os.W_OK, dir_fd=self._descriptor)

    def check_root(self) -> None:
        """Stop a run before a change when the root is no longer the folder
        that the run opened.

        Raises
        ------
        DriveRefusal
            The root path gives another folder, or none, or does not open.
        """
        try:
            same = is_folder_at(self.root, self._descriptor)
        except OSError as error:
            raise self._closed_root(
                error,
                'give each folder above it search permission, then run the '
                'command again',
            ) from error
        if not same:
            raise DriveRefusal(
                'root is no longer the folder that the run opened: '
                f'{escaped(str(self.root))}; run the command again'
            )

    def refusal(self, path: str) -> str:
        """Return why a run must not use a path, or ''.

        Parameters
        ----------
        path
            A path relative to the root. It does not have to exist.

        Raises
        ------
        OSError
            A call of the system fails.
        """
        try:
            self.entry(path)
        except DriveRefusal as refusal:
            return str(refusal)
        return ''

    def entry(
        self, path: str, folder: int | None = None
    ) -> 'DriveEntry | None':
        """Return the facts of the file or folder at a path, or None when
        the path or a folder of it is missing.

        Parameters
        ----------
        path
            A path relative to the root.
        folder
            The descriptor of the open folder that the path is directly
            in. By default the read walks from the root.

        Raises
        ------
        DriveRefusal
            The path leaves the root, it or a folder of it is a symbolic
            link, or a folder lies on another device than the root.
            A folder of the path gives no read or no search permission.
            The path holds a NUL, or it or a name in it is too long.
        OSError
            A call of the system fails.
        """
        with self._refusals(path):
            status = self._status(path, folder)
            if status is None:
                return None
            if S_ISLNK(status.st_mode):
                raise BadFile(
                    f'path {escaped(path)} is a symbolic link; put the '
                    'file or the folder itself in place of the link'
                )
            is_folder = S_ISDIR(status.st_mode)
            foreign = status.st_dev != self._device
            if is_folder and foreign:
                raise other_device(escaped(path))
        return DriveEntry(
            is_file=S_ISREG(status.st_mode),
            is_folder=is_folder,
            size=status.st_size,
            other_device=foreign,
        )

    def _status(
        self, path: str, folder: int | None = None
    ) -> os.stat_result | None:
        """Return the facts that the system gives for the entry at a path,
        or None when the path or a folder of it is missing. The read walks
        from the root when the caller gives no open folder of the path."""
        place = PurePosixPath(path)
        try:
            with self._parent(place, folder) as opened:
                check_search(opened, place.parent)
                return os.stat(
                    # The path of the root itself has no last name.
                    place.name or '.',
                    dir_fd=opened,
                    follow_symlinks=False,
                )
        except (FileNotFoundError, NotADirectoryError):
            return None

    def _parent(
        self, path: PurePosixPath, folder: int | None
    ) -> AbstractContextManager[int]:
        """Return a block that gives the open folder of a path: the folder
        of the caller, which stays open, or the end of a walk from the
        root."""
        if folder is None:
            return folder_below(self._descriptor, path.parent)
        return nullcontext(folder)

    @property
    def _device(self) -> int:
        """The device of the open root folder."""
        return os.fstat(self._descriptor).st_dev

    def scratch_refusal(self, path: str, folder: int | None = None) -> str:
        """Return why a run must not write or remove a scratch file at a
        path, or ''. A free path and a regular file pass, when the name
        fits.

        Parameters
        ----------
        path
            The scratch path, relative to the root.
        folder
            As for `entry`.

        Raises
        ------
        OSError
            A call of the system fails.
        """
        try:
            with self._refusals(path):
                if self.is_long_name(path):
                    raise self._long_name(path)
                status = self._status(path, folder)
        except DriveRefusal as refusal:
            return str(refusal)
        if status is None or S_ISREG(status.st_mode):
            return ''
        return (
            f'scratch path is not a regular file: {escaped(path)}; remove '
            'that entry, then run the command again'
        )

    def is_long_name(self, path: str) -> bool:
        """Return whether the last name of a path holds more bytes than a
        name can hold. A run makes no file of that name.

        Parameters
        ----------
        path
            A path relative to the root.
        """
        name = PurePosixPath(path).name
        return len(os.fsencode(name)) > self._name_limit

    def names(self, folder: str) -> list[str]:
        """Return the name of each entry of a folder.

        Parameters
        ----------
        folder
            The path of the folder, relative to the root.

        Raises
        ------
        DriveRefusal
            As for `entry`.
        OSError
            The folder does not open.
        """
        with (
            self._refusals(folder),
            folder_below(self._descriptor, PurePosixPath(folder)) as opened,
        ):
            return os.listdir(opened)

    def content(
        self, path: str, most: int, folder: int | None = None
    ) -> bytes:
        """Return the first bytes of a regular file.

        Parameters
        ----------
        path
            The path of the file, relative to the root.
        most
            The most bytes that the read takes.
        folder
            As for `entry`.

        Raises
        ------
        DriveRefusal
            As for `entry`, or the path holds no regular file.
        OSError
            The file does not open, or the read fails.
        """
        place = PurePosixPath(path)
        with (
            self._refusals(path),
            self._parent(place, folder) as opened,
        ):
            try:
                with regular_file(place.name, os.O_NOFOLLOW, opened) as file:
                    return file.read(most)
            except BadFile as error:
                raise BadFile(
                    f'bad drive file {escaped(path)}: {error}'
                ) from error

    @contextmanager
    def hold(self, *folders: str) -> Iterator['HeldFolders']:
        """Hold folders open for the length of a `with` block.

        Parameters
        ----------
        folders
            The path of each folder, relative to the root.

        Raises
        ------
        DriveRefusal
            As for `entry`.
        OSError
            A folder does not open.
        """
        held: dict[PurePosixPath, int] = {}
        with ExitStack() as walks:
            for folder in dict.fromkeys(map(PurePosixPath, folders)):
                walk = folder_below(self._descriptor, folder)
                with self._refusals(str(folder)):
                    held[folder] = walks.enter_context(walk)
            yield HeldFolders(self, held)

    @contextmanager
    def _refusals(self, path: str) -> Iterator[None]:
        """Refuse a `path` that leaves the root, holds a NUL, or is too
        long. Give each refusal of the `with` block as DriveRefusal, and each
        OSError with the full path."""
        try:
            check_below(PurePosixPath(path))
            if '\0' in path:
                raise BadFile(
                    f'path holds a NUL character: {escaped(path)}; give the '
                    'plan and the journal of the run'
                )
            self._check_length(path)
            with named(self.root / path):
                yield
        except BadFile as error:
            raise DriveRefusal(
                f'{error}, then run the command again'
            ) from error

    def _check_length(self, path: str) -> None:
        """Refuse a path that a call of the system cannot take: with the
        root it is too long, or a name in it is too long."""
        if len(os.fsencode(self.root / path)) > self._path_limit:
            raise BadFile(
                f'path is too long: {escaped(path)}; at most '
                f'{self._path_limit} bytes with --root: give --root as a '
                'shorter path of the same folder, or, while the journal '
                'holds no line, a plan with a shorter name'
            )
        # Some filesystems count a name in UTF-16 units, not in bytes. A name
        # with more characters than the limit is too long for each.
        if any(len(n) > self._name_limit for n in PurePosixPath(path).parts):
            raise self._long_name(path)

    def _long_name(self, path: str) -> BadFile:
        """Return the refusal of a path that holds a name that is too
        long."""
        return BadFile(
            f'path holds a name that is too long: {escaped(path)}; at '
            f'most {self._name_limit} bytes: when the journal holds a '
            'line, run undo --real with that journal first, with the '
            'version of the tool that wrote the line, then give a plan '
            'with a shorter name and a new journal'
        )

    @property
    def _path_limit(self) -> int:
        """The largest length of a path that the system takes."""
        limit = os.pathconf(self._descriptor, 'PC_PATH_MAX')
        # The limit of the system counts the byte that ends a path.
        return limit - 1 if limit > 0 else _PATH_LIMIT

    @property
    def _name_limit(self) -> int:
        """The largest length of a name on the filesystem of the root."""
        limit = os.pathconf(self._descriptor, 'PC_NAME_MAX')
        # A filesystem without a limit, or with an unknown one, gives 0 or -1.
        return limit if limit > 0 else NAME_LIMIT

    def holds(self, path: Path) -> bool:
        """Return whether a path of the tool lies in the root, after each
        link of both resolves.

        Parameters
        ----------
        path
            A path of the disk, such as the path of the journal.
        """
        # On Python 3.12, Path.resolve raises RuntimeError at a link loop.
        return Path(realpath(path)).is_relative_to(realpath(self.root))

    def holds_folder(self, folder: int) -> bool:
        """Return whether an open folder is the root or lies below it. The
        test walks up from the folder and reads no path.

        Parameters
        ----------
        folder
            The descriptor of the open folder. It stays open.

        Raises
        ------
        OSError
            A call of the system fails.
        """
        return lies_in(folder, os.fstat(self._descriptor))


class DriveRefusal(Exception):
    """The drive refuses its root or a path. The message names the path and
    a way out."""


class DriveEntry(NamedTuple):
    """The facts of one file or folder of the drive."""

    is_file: bool
    is_folder: bool
    size: int
    other_device: bool


class HeldFolders:
    """The reads of a drive that holds folders open.

    `entry`, `content`, and `scratch_refusal` read a path directly in a held
    folder from that folder, also after another folder takes its path. Each
    other read walks from the root.

    Parameters
    ----------
    drive
        The open drive.
    held
        The descriptor of each held folder, by its path below the root.
    """

    def __init__(self, drive: Drive, held: dict[PurePosixPath, int]) -> None:
        self._drive = drive
        self._held = held

    @property
    def descriptors(self) -> list[int]:
        """The descriptor of each held folder, in the order that `hold`
        takes the folders."""
        return list(self._held.values())

    def place(self, path: str) -> tuple[int, str]:
        """Return the descriptor of the held folder that a path is directly
        in, and the last name of the path.

        Parameters
        ----------
        path
            A path relative to the root.

        Raises
        ------
        DriveRefusal
            The path ends with no name of an entry, such as `..`.
        KeyError
            The run does not hold the folder of the path.
        """
        place = PurePosixPath(path)
        if place.name in ('', '..'):
            raise DriveRefusal(
                f'path ends with no name of an entry: {escaped(path)}; give '
                'the path of a file or a folder, then run the command again'
            )
        return self._held[place.parent], place.name

    def entry(self, path: str) -> DriveEntry | None:
        """As `Drive.entry`."""
        return self._drive.entry(path, self._folder(path))

    def _folder(self, path: str) -> int | None:
        """Return the descriptor of the held folder that a path is directly
        in, or None."""
        return self._held.get(PurePosixPath(path).parent)

    def names(self, folder: str) -> list[str]:
        """As `Drive.names`."""
        return self._drive.names(folder)

    def content(self, path: str, most: int) -> bytes:
        """As `Drive.content`."""
        return self._drive.content(path, most, self._folder(path))

    def scratch_refusal(self, path: str) -> str:
        """As `Drive.scratch_refusal`."""
        return self._drive.scratch_refusal(path, self._folder(path))

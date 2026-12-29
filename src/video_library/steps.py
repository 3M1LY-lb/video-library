"""The steps that change a drive. Each step tests itself on a view of the
drive, and changes nothing."""

import os
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path, PurePosixPath
from typing import Protocol

from .drive import DriveEntry
from .files import (
    TABLE_LIMIT,
    BadFile,
    NotRegular,
    folder_below,
    named,
    open_folder,
    read_whole,
)
from .library import Row, folders_of, leaves_folder

_PARTIAL_SUFFIX = '.video-library-partial'
# The size of a path that the listing does not hold. It is no number,
# because a listing can hold each number.
UNLISTED = 'unlisted'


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
        return self.target_refusal(view) or self.source_refusal(view)

    def target_refusal(self, view: 'DriveView') -> str:
        """Return why the path that this step fills refuses it, or ''."""
        return ''

    def source_refusal(self, view: 'DriveView') -> str:
        """Return why the path that this step empties, or the scratch path
        of a new file, refuses it, or ''."""
        return ''

    @property
    def reversal(self) -> 'DriveStep | None':
        """The step that undoes this one, or None."""
        return None


@dataclass(frozen=True)
class MoveFile(DriveStep):
    """A move of one file. `size` is its listed size, or `UNLISTED`."""

    old: str
    new: str
    size: int | str
    action: str = 'move'

    @property
    def row(self) -> Row:
        """The journal words of this step."""
        return self.undoes or Row(self.action, self.old, self.new, '')

    @property
    def reversal(self) -> 'MoveFile | None':
        """The move back, or None for a move back."""
        if self.undoes:
            return None
        return MoveFile(self.new, self.old, self.size, undoes=self.row)

    def target_refusal(self, view: 'DriveView') -> str:
        """Return why the new place of the file refuses it, or ''."""
        if not self.undoes:
            return _taken_text(self.new, view)
        if view.entry(self.new) is not None:
            return f'old path exists: {self.new}'
        return _old_folder_text(self.new, view)

    def source_refusal(self, view: 'DriveView') -> str:
        """Return why the present place of the file refuses this step, or
        ''."""
        if not self.undoes:
            return listed_refusal(self.old, self.size, view)
        found = view.entry(self.old)
        if found is None or not found.is_file:
            return (
                f'new path missing, put the file of {self.new} back there: '
                f'{self.old}'
            )
        if self.size == UNLISTED:
            return (
                f'listing does not hold the path: {self.new}; give the '
                'listing of the run, then run the command again'
            )
        if self.size != found.size:
            return (
                'new path has another size, put the listed file back '
                f'there: {self.old}'
            )
        return ''


@dataclass(frozen=True)
class CreateFile(DriveStep):
    """A new file with the content of a preview file."""

    path: str
    preview: Path

    @property
    def row(self) -> Row:
        """The journal words of this step."""
        return Row('create', '', self.path, '')

    @property
    def scratch(self) -> str:
        """The path of the scratch file, beside the new file."""
        new = PurePosixPath(self.path)
        return str(new.with_name(f'.{new.name}{_PARTIAL_SUFFIX}'))

    @property
    def reversal(self) -> 'RemoveFile':
        """The removal of the new file."""
        return RemoveFile(self.path, self.preview, undoes=self.row)

    def refusal(self, view: 'DriveView') -> str:
        """Return the line that refuses this step on a view of the drive,
        or ''. A resume removes the scratch file of a stop, so an entry at
        the scratch path belongs to another program."""
        if refusal := super().refusal(view):
            return refusal
        if view.entry(self.scratch) is not None:
            return f'scratch path exists: {self.scratch}'
        return ''

    def target_refusal(self, view: 'DriveView') -> str:
        """Return why the new path refuses the file, or ''."""
        return _taken_text(self.path, view)

    def source_refusal(self, view: 'DriveView') -> str:
        """Return why the drive refuses the scratch path, or ''."""
        return view.scratch_refusal(self.scratch)


@dataclass(frozen=True)
class MakeFolder(DriveStep):
    """A new folder, or a removed folder that comes back."""

    path: str

    @property
    def row(self) -> Row:
        """The journal words of this step."""
        return self.undoes or Row('mkdir', '', self.path, '')

    @property
    def reversal(self) -> 'RemoveFolder | None':
        """The removal of the new folder, or None for a reversal."""
        if self.undoes:
            return None
        return RemoveFolder(self.path, undoes=self.row)

    def target_refusal(self, view: 'DriveView') -> str:
        """Return why the path refuses a folder, or ''. A folder that is
        there passes."""
        found = view.entry(self.path)
        if not self.undoes:
            is_other = found is not None and not found.is_folder
            return f'new folder is a file: {self.path}' if is_other else ''
        if found is not None and not found.is_folder:
            return f'old path exists: {self.path}'
        return _old_folder_text(self.path, view)


@dataclass(frozen=True)
class RemoveFolder(DriveStep):
    """The removal of an empty folder: an old one, or one that a run
    made."""

    path: str

    @property
    def row(self) -> Row:
        """The journal words of this step."""
        return self.undoes or Row('rmdir', self.path, '', '')

    @property
    def reversal(self) -> 'MakeFolder | None':
        """The step that makes the folder again, or None for a reversal."""
        if self.undoes:
            return None
        return MakeFolder(self.path, undoes=self.row)

    def source_refusal(self, view: 'DriveView') -> str:
        """Return why another entry in place of the folder refuses this
        step, or ''. A folder that is gone passes."""
        found = view.entry(self.path)
        if found is None or found.is_folder:
            return ''
        if self.undoes:
            return (
                f'new folder is a file: {self.path}; move the file away, then '
                'run the command again'
            )
        return _file_text(self.path)

    def names_refusal(self, view: 'DriveView') -> str:
        """Return why a folder that holds an entry stays, or ''. The read
        fails when the folder is missing."""
        if not view.names(self.path):
            return ''
        kept = 'not empty, kept' if self.undoes else 'not empty'
        return f'{kept}: {self.path}'


@dataclass(frozen=True)
class RemoveFile(DriveStep):
    """The removal of one file.

    `known` is the listed size of a file to delete, or `UNLISTED`. For a
    file that a run made it is the preview file.
    """

    path: str
    known: int | str | Path

    @property
    def row(self) -> Row:
        """The journal words of this step."""
        return self.undoes or Row('delete', self.path, '', '')

    def refusal(self, view: 'DriveView') -> str:
        """Return the line that refuses this step on a view of the drive,
        or ''."""
        if not self.undoes:
            return listed_refusal(self.path, self.known, view)
        if is_copy(self.path, self.known, view):
            return ''
        return f'changed since the run, kept: {self.path}'

    def folder_refusal(self, view: 'DriveView') -> str:
        """Return why a file that is missing with its folder refuses its
        removal, or ''. A file in place of the folder of a new file refuses
        the removal of the folder."""
        for folder in folders_of(self.path):
            found = view.entry(folder)
            if found and found.is_folder:
                continue
            return '' if found and self.undoes else self.folder_text
        return ''

    @property
    def folder_text(self) -> str:
        """The line of a file that is missing with its folder."""
        missing = 'new file' if self.undoes else 'old path'
        return (
            f'{missing} missing with its folder: {self.path}; put the folder '
            'back, or make it again, then run the command again'
        )


@dataclass(frozen=True)
class PreviewFile:
    """The preview file of a new file. It keeps the content of its first
    read, so that the tests and the write of 1 step take the same bytes.

    `folder` is the preview folder, directly in the plan folder. `path` is
    the path of the file below it.
    """

    folder: Path
    path: str

    @property
    def refusal(self) -> str:
        """Why the tool refuses the file, or ''. A file that is missing or
        that the system does not open passes."""
        if self.folder.is_symlink():
            return (
                f'preview folder of the plan is a link: {self.folder}; '
                'make it a folder with the files of the plan'
            )
        if leaves_folder(self.folder, self.path):
            return f'preview path leaves the preview folder: {self.path}'
        failure = self._failure
        if isinstance(failure, RunStopped) and self.is_there:
            return str(failure)
        return ''

    @property
    def is_there(self) -> bool:
        """Whether the path holds a regular file. A file that the read
        refuses, or that the system does not open, is there."""
        failure = self._failure
        if isinstance(failure, RunStopped):
            return not isinstance(failure.__cause__, NotRegular)
        return not isinstance(failure, FileNotFoundError | NotADirectoryError)

    @property
    def _failure(self) -> 'OSError | RunStopped | None':
        """The error of the read, or None."""
        try:
            _ = self.data
        except (OSError, RunStopped) as error:
            return error
        return None

    @cached_property
    def data(self) -> bytes:
        """The content of the file. The read follows no link below the plan
        folder.

        Raises
        ------
        OSError
            The file does not open, or a folder of its path is missing.
        RunStopped
            The file or a folder of its path is a link, a folder does not
            open or lies on another device, the file is not regular, or it
            passes the byte limit.
        """
        try:
            with (
                named(self.full_path),
                # This open does not need read permission of the plan folder.
                open_folder(self.folder.parent, os.O_PATH) as plan,
                folder_below(plan, self._below.parent) as folder,
            ):
                return read_whole(
                    Path(self._below.name),
                    TABLE_LIMIT,
                    'preview file',
                    os.O_NOFOLLOW,
                    self._check_size,
                    folder,
                )
        except BadFile as error:
            raise RunStopped(
                f'bad preview file {self.full_path}: {error}'
            ) from error

    @property
    def full_path(self) -> Path:
        """The path of the file, with the path of its folder."""
        return self.folder / self.path

    @property
    def _below(self) -> PurePosixPath:
        """The path of the file below the plan folder."""
        return PurePosixPath(self.folder.name, self.path)

    def _check_size(self, status: os.stat_result) -> None:
        """Raise RunStopped when the open file passes the byte limit."""
        if status.st_size > TABLE_LIMIT:
            raise RunStopped(
                f'preview file over {TABLE_LIMIT} bytes: {self.path}; run '
                'plan again; for a README.md, first give 1 or more of its '
                "notes a rule with action = 'remove'"
            )


class RunStopped(Exception):
    """A real run stopped before a step that it must not take."""


class DriveView(Protocol):
    """The reads of a drive, or of a model of it, that a step needs."""

    def entry(self, path: str) -> DriveEntry | None: ...

    def names(self, folder: str) -> list[str]: ...

    def content(self, path: str, most: int) -> bytes: ...

    def scratch_refusal(self, path: str) -> str: ...


def listed_refusal(path: str, size: int | str, view: DriveView) -> str:
    """Return why a path does not hold its listed file, or ''.

    Parameters
    ----------
    path
        The old path of the file.
    size
        The listed size, or `UNLISTED`.
    view
        The view of the drive that holds the path.
    """
    found = view.entry(path)
    if found is None:
        return f'old path missing: {path}'
    if size == found.size:
        return '' if found.is_file else _kind_text(path)
    if size == UNLISTED:
        return f'size {found.size}, listing does not hold the path: {path}'
    return f'size {found.size}, listing says {size}: {path}'


def is_copy(path: str, preview: Path, view: DriveView) -> bool:
    """Return whether a path holds an unchanged copy of its preview file.

    Parameters
    ----------
    path
        The path of the new file.
    preview
        The preview file that the run copies.
    view
        The view of the drive that holds the path.

    Raises
    ------
    RunStopped
        The preview file passes the byte limit, or is no regular file.
    """
    found = view.entry(path)
    if not (found and found.is_file and preview.is_file()):
        return False
    data = preview_data(preview)
    # 1 byte more than the preview file shows a longer file.
    return view.content(path, len(data) + 1) == data


def preview_data(preview: Path) -> bytes:
    """Return the content of a preview file within the byte limit.

    Raises
    ------
    RunStopped
        The file passes the limit or is no regular file, such as after a
        change since the test of its row.
    """
    try:
        return read_whole(preview, TABLE_LIMIT, 'preview file')
    except BadFile as error:
        raise RunStopped(f'bad preview file {preview}: {error}') from error


def _kind_text(path: str) -> str:
    """Return the line of an old path that holds another entry than a
    regular file."""
    return (
        f'old path is not a regular file: {path}; put the listed file back '
        'there, then run the command again'
    )


def _taken_text(path: str, view: DriveView) -> str:
    """Return the line of a new path that holds an entry, or ''."""
    return '' if view.entry(path) is None else f'new path exists: {path}'


def _file_text(folder: str) -> str:
    """Return the line of an old folder that is not a folder on the
    drive."""
    return (
        f'old folder is a file: {folder}; move the file away, then run the '
        'command again'
    )


def _old_folder_text(path: str, view: DriveView) -> str:
    """Return the line of the first folder of an old path that is not a
    folder on the drive, or ''."""
    for folder in folders_of(path):
        found = view.entry(folder)
        if found is not None and not found.is_folder:
            return _file_text(folder)
    return ''

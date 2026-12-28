"""The table of a run of `inspect` that `plan` reads and that a later run goes
on with.
"""

import os
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from os.path import realpath
from pathlib import Path
from signal import SIG_BLOCK, SIG_SETMASK, SIGINT, pthread_sigmask

from .controls import quoted_if_needed
from .files import (
    TABLE_LIMIT,
    is_folder_at,
    named,
    open_folder,
    table_lines,
)
from .reading import RootFolder
from .streams import check_writers
from .wholefile import SHOWN_PATH, write_whole

_FILE_MODE = 0o600


class ScanTable:
    """1 table file of a run of `inspect`.

    Parameters
    ----------
    path
        The file.
    word
        The action of `inspect` that writes the table, such as `streams`.
    header
        The first line of the table.
    """

    def __init__(self, path: Path, word: str, header: str) -> None:
        self._path = path
        self._word = word
        self._header = header
        self._last_state: tuple[int, int, int] | None = None

    def check_outside(self, root: str) -> None:
        """Refuse a table in the root folder.

        Parameters
        ----------
        root
            The path of the root folder.

        Raises
        ------
        ValueError
            The table lies in the root.
        """
        if Path(realpath(self._path)).is_relative_to(realpath(root)):
            raise ValueError(
                f'--out lies in the root: {self._shown_path}; give a file '
                'outside the root'
            )

    @property
    def _shown_path(self) -> str:
        """The path of the file for a stop line."""
        return quoted_if_needed(str(self._path), SHOWN_PATH)

    @contextmanager
    def opened(self, root: RootFolder) -> Iterator[None]:
        """Open the folder of the table for the length of a `with` block.
        Each save in the block writes the table into this folder.

        Parameters
        ----------
        root
            The open root folder.

        Raises
        ------
        OSError
            The folder does not open.
        ValueError
            The folder is the root or lies below it, or does not exist.
        """
        # The test by the path also finds the root above a missing folder.
        if root.holds(Path(realpath(self._path))):
            raise self._second_name
        if not self._path.parent.is_dir():
            raise ValueError(
                f'no folder for the {self._word} file {self._shown_path}; '
                'make the folder, or give another --out'
            )
        with open_folder(self._path.parent) as folder:
            self._root, self._folder = root, folder
            try:
                self._check_open_folder()
                yield
            finally:
                del self._root, self._folder

    @property
    def _second_name(self) -> ValueError:
        """The stop at a table below another name of the root folder."""
        return ValueError(
            f'--out lies in the root by another name: {self._shown_path}; '
            'give a file in a folder outside the library'
        )

    def _check_open_folder(self) -> None:
        """Raise ValueError when the open folder is the root folder or lies
        below it."""
        with named(self._path):
            held = self._root.holds_folder(self._folder)
        if held:
            raise self._second_name

    def load(self) -> list[str]:
        """Return the lines below the header of the present table in the
        open folder, none without a file.

        Raises
        ------
        OSError
            The file cannot be read.
        ValueError
            The file is not a table of the action, or another account can
            write it.
        """
        self._last_state = None
        try:
            with named(self._path):
                lines = table_lines(
                    self._path, check=self._check_file, folder=self._folder
                )
        except FileNotFoundError:
            return []
        if lines[:1] != [self._header]:
            raise ValueError(
                f'the file at --out is not a table of inspect {self._word}: '
                f'{self._shown_path}; give another --out, or remove the file'
            )
        return lines[1:]

    def _check_file(self, status: os.stat_result) -> None:
        """Raise ValueError when another account owns the open table or can
        write it, else keep its state for the next save."""
        check_writers(self._path, self._other_writers, status)
        self._last_state = _state_of(status)

    @property
    def time_ns(self) -> int:
        """The time of the last change of the file at the load or at the last
        save, in nanoseconds, or 0 without a file."""
        return self._last_state[2] if self._last_state else 0

    @property
    def _state(self) -> tuple[int, int, int] | None:
        """The inode, the size and the time of the last change of the file
        in the open folder, or None without a file."""
        try:
            with named(self._path):
                # A path such as / has no last name.
                name = self._path.name or '.'
                status = os.lstat(name, dir_fd=self._folder)
        except FileNotFoundError:
            return None
        return _state_of(status)

    @property
    def _other_writers(self) -> str:
        """The stop at a table that another account owns or can write,
        without the path."""
        return (
            f'another account can write the {self._word} file, so its rows '
            'can be false; give a new --out in a folder that only your '
            'account can write, on a drive that holds modes, or, when no '
            'other account wrote the file, take the write access of group '
            'and others away with chmod go-w'
        )

    def save(self, lines: Iterable[str], time_ns: int | None = None) -> None:
        """Write the whole table into the open folder: the header, then
        `lines`. The file gets `time_ns` as the time of its last change, by
        default the time of the write.

        Raises
        ------
        OSError
            The write fails.
        ValueError
            The table holds more bytes than `plan` reads, the path of the
            file does not give the open folder, this folder lies in the root,
            or the file is not the file of the load or of the last save.
        """
        data = ''.join(f'{line}\n' for line in (self._header, *lines)).encode()
        if len(data) > TABLE_LIMIT:
            raise ValueError(
                f'the {self._word} table passes {TABLE_LIMIT} bytes, the most '
                'that plan reads; give --path and another --out for each part '
                'of the library'
            )
        self._check_folder()
        if self._state != self._last_state:
            raise ValueError(
                f'another program changed the {self._word} file: '
                f'{self._shown_path}; run the same command again, or '
                'give another --out'
            )
        with _interrupt_held():
            write_whole(
                self._path,
                data,
                f'{self._word} file',
                new=self._last_state is None,
                mode=_FILE_MODE,
                folder=self._folder,
                time_ns=time_ns,
            )
            self._last_state = self._state

    def _check_folder(self) -> None:
        """Raise ValueError unless the path of the file gives a file in the
        open folder, and this folder lies outside the root folder."""
        if not is_folder_at(self._path.parent, self._folder):
            raise ValueError(
                '--out is no longer in the folder that the run opened: '
                f'{self._shown_path}; run the same command again; a table '
                'that a save wrote stays in that folder'
            )
        self._check_open_folder()


def _state_of(status: os.stat_result) -> tuple[int, int, int]:
    """Return the inode, the size and the time of the last change."""
    return status.st_ino, status.st_size, status.st_mtime_ns


@contextmanager
def _interrupt_held() -> Iterator[None]:
    """Hold an interrupt from the keyboard back until the end of the
    block."""
    mask = pthread_sigmask(SIG_BLOCK, [])
    try:
        # This call can block the signal and then raise an earlier interrupt.
        pthread_sigmask(SIG_BLOCK, [SIGINT])
        yield
    finally:
        pthread_sigmask(SIG_SETMASK, mask)

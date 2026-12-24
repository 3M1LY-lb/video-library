"""The run of `inspect streams`: the listed videos in scope, the read of
each one, and the table that takes their rows.
"""

import os
from collections.abc import Callable, Iterable
from functools import cached_property
from os.path import realpath
from pathlib import Path
from typing import NamedTuple

from .apply import counted
from .batch import SaveFile
from .controls import CONTROLS, escaped
from .files import TABLE_LIMIT
from .listing import ListedFile
from .paths import in_removed, is_video
from .reading import ReadRefusal, RootFolder
from .stream_reader import SHOWN_PATH, StreamCells, StreamReader
from .streams import COLUMNS
from .wholefile import shown, write_whole

_HEADER = '\t'.join((*COLUMNS, 'size', 'mtime_ns'))
_FILE_MODE = 0o600
_NEW_SCAN = (
    'run inspect scan to a new save file, then this command with that file'
)


class StreamScan:
    """1 run of the stream reader over the listed videos of a library.

    Parameters
    ----------
    save_file
        The save file, which lists the videos.
    root
        The root folder of the listed paths.
    out
        The streams table, outside the root.
    folders
        The listed folders that hold the videos in scope, or none for each
        listed video.
    program
        The absolute path of `mediainfo`.
    say
        The function that prints 1 line.
    """

    def __init__(
        self,
        save_file: SaveFile,
        root: Path,
        out: Path,
        folders: list[str],
        program: str,
        say: Callable[[str], None],
    ) -> None:
        self._save_file = save_file
        self._root = str(root)
        self._out = out
        self._folders = folders
        self._program = program
        self._say = say
        self._outdated = False

    def run(self) -> None:
        """Read the videos in scope, and write the table.

        Raises
        ------
        OSError
            The root folder does not open, or a write fails.
        ValueError
            An argument, the save file or the reader stops the run, or a
            video in scope has no row at the end.
        """
        self._check_root()
        # An unlisted folder stops the run also without a listed video.
        _ = self._starts
        with (
            StreamReader(self._program) as reader,
            RootFolder(self._root) as root,
        ):
            program = shown(self._program, SHOWN_PATH)
            self._say(f'reader: {program}, MediaInfoLib {reader.version}')
            self._say(f'root: {shown(self._root, SHOWN_PATH)}')
            unread = self._videos
            total = len(self._videos)
            self._say(
                f'videos: {total}; read before: {total - len(unread)}; '
                f'to read: {len(unread)}'
            )
            for video in unread:
                self._read_video(video, reader, root)
        self._table.save(self._rows.values())
        self._say(f'streams file written to {self._out}')
        self._say(f'rows: {len(self._rows)}')
        if self._missing:
            raise ValueError(self._missing_stop)

    def _check_root(self) -> None:
        """Raise ValueError for a root with a control character, or for an
        `--out` in the root."""
        if CONTROLS.search(self._root):
            raise ValueError(
                'the root holds a control character: '
                f'{escaped(self._root)}; rename the folder, then run inspect '
                'scan with a new save file'
            )
        if Path(realpath(self._out)).is_relative_to(realpath(self._root)):
            raise ValueError(
                f'--out lies in the root: {self._out}; give a file outside '
                'the root'
            )

    @cached_property
    def _videos(self) -> list[ListedFile]:
        """The videos in scope."""
        if not self._folders:
            return self._listed
        return [
            video
            for video in self._listed
                if video.path.startswith(self._starts)
        ]  # fmt: skip

    @cached_property
    def _listed(self) -> list[ListedFile]:
        """The listed videos that `plan` gives a row."""
        return [
            file
            for file in self._save_file.files
                if is_video(file.path) and not in_removed(file.path)
        ]  # fmt: skip

    @cached_property
    def _starts(self) -> tuple[str, ...]:
        """The start of each path in scope. Raises ValueError for a folder
        that is not listed."""
        folders = [folder.rstrip('/') for folder in self._folders]
        for folder in folders:
            if folder not in self._save_file.folders:
                raise ValueError(
                    f'no listed folder {shown(folder, SHOWN_PATH)}; give '
                    '--path as the save file lists it, such as shows/show.x'
                )
        return tuple(f'{folder}/' for folder in folders)

    def _unread(self, root: RootFolder) -> list[ListedFile]:
        """Return the videos in scope that need a read."""
        raise NotImplementedError

    def _keeps(self, path: str, root: RootFolder) -> bool:
        """Return whether the row of `path` holds for the file on the
        drive."""
        raise NotImplementedError

    def _read_video(
        self, video: ListedFile, reader: StreamReader, root: RootFolder
    ) -> None:
        """Read 1 video. Keep its row, or print the cause of the failure."""
        path = shown(video.path, SHOWN_PATH)
        try:
            row = _row_of(video, reader, root)
        except _FailedRead as failed:
            self._say(f'failed: {failed}: {path}')
            self._outdated = self._outdated or failed.outdated
            return
        self._rows[video.path] = row
        if not row.cells.container:
            self._say(f'unreadable: {path}')

    @cached_property
    def _rows(self) -> dict[str, '_VideoRow']:
        """The rows of the table by path. Each read changes them."""
        return {}

    @cached_property
    def _table(self) -> '_StreamsFile':
        """The file that takes the rows."""
        return _StreamsFile(self._out)

    @property
    def _missing(self) -> int:
        """The count of videos in scope without a row."""
        return sum(video.path not in self._rows for video in self._videos)

    @property
    def _missing_stop(self) -> str:
        """The stop at the end for videos without a row."""
        missing = f'{counted(self._missing, "video")} without a row'
        if self._outdated:
            return f'{missing}; {_NEW_SCAN}.'
        them = 'it' if self._missing == 1 else 'them'
        return f'{missing}; run the same command again to read {them}.'


def _row_of(
    video: ListedFile, reader: StreamReader, root: RootFolder
) -> '_VideoRow':
    """Return the row of `video`. Raise _FailedRead when the reader gives
    no facts of the listed file."""
    try:
        with root.opened(video.path) as file:
            state = _state_of(file)
            if state[0] != str(video.size):
                raise _FailedRead('changed since the scan', outdated=True)
            extension = video.path.rpartition('.')[2]
            reading = reader.read(file, extension, video.size)
            if reading.cells is None:
                raise _FailedRead(reading.cause)
            if _state_of(file) != state:
                raise _FailedRead('changed during the read')
    except ReadRefusal as refusal:
        raise _FailedRead(refusal.cause, outdated=True) from refusal
    except OSError as error:
        raise _FailedRead(error.strerror) from error
    return _VideoRow(video.path, reading.cells, *state)


def _state_of(file: int) -> tuple[str, str]:
    """Return the size and the time of the last change of the open `file`,
    as the cells of a row."""
    status = os.fstat(file)
    return str(status.st_size), str(status.st_mtime_ns)


class _FailedRead(Exception):
    """A video without a row. The message is the cause. `outdated`: only
    a new save file ends the failure."""

    def __init__(self, cause: str, outdated: bool = False) -> None:
        super().__init__(cause)
        self.outdated = outdated


class _VideoRow(NamedTuple):
    """The row of 1 video, with the size and the time of the last change of
    the file that the reader read."""

    path: str
    cells: StreamCells
    size: str
    mtime_ns: str

    @classmethod
    def of(cls, line: str) -> '_VideoRow | None':
        """Return the row of a line, or None when the reader and `line`
        cannot give that line."""
        raise NotImplementedError

    @property
    def line(self) -> str:
        """The line of the row in the table."""
        return '\t'.join((self.path, *self.cells, self.size, self.mtime_ns))


class _StreamsFile:
    """The streams table at `path`, which `plan` reads."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> list[_VideoRow]:
        """Return the rows in form of the present table, none without a
        file."""
        raise NotImplementedError

    @property
    def _state(self) -> tuple[int, int, int] | None:
        """The inode, the size and the time of the last change of the file,
        or None without a file."""
        raise NotImplementedError

    def save(self, rows: Iterable[_VideoRow]) -> None:
        """Write the whole table.

        Raises
        ------
        OSError
            The write fails.
        ValueError
            The table holds more bytes than `plan` reads.
        """
        lines = [_HEADER, *(row.line for row in sorted(rows))]
        data = ''.join(f'{line}\n' for line in lines).encode('utf-8')
        if len(data) > TABLE_LIMIT:
            raise ValueError(
                f'the streams table passes {TABLE_LIMIT} bytes, the most that '
                'plan reads; give --path and another --out for each part of '
                'the library'
            )
        write_whole(
            self._path, data, 'streams file', new=True, mode=_FILE_MODE
        )

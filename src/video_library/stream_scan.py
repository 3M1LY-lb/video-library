"""The run of `inspect streams`: the listed videos in scope, the read of
each one, and the table that takes their rows.
"""

from collections.abc import Callable, Iterable
from functools import cached_property
from pathlib import Path
from typing import NamedTuple

from .batch import SaveFile
from .listing import ListedFile
from .reading import RootFolder
from .stream_reader import StreamCells, StreamReader
from .streams import COLUMNS

_HEADER = '\t'.join((*COLUMNS, 'size', 'mtime_ns'))
_FILE_MODE = 0o600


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
        raise NotImplementedError

    def _check_root(self) -> None:
        """Raise ValueError for a root with a control character, or for an
        `--out` in the root."""
        raise NotImplementedError

    @cached_property
    def _videos(self) -> list[ListedFile]:
        """The videos in scope."""
        raise NotImplementedError

    @cached_property
    def _listed(self) -> list[ListedFile]:
        """The listed videos that `plan` gives a row."""
        raise NotImplementedError

    @cached_property
    def _starts(self) -> tuple[str, ...]:
        """The start of each path in scope. Raises ValueError for a folder
        that is not listed."""
        raise NotImplementedError

    def _read_video(
        self, video: ListedFile, reader: StreamReader, root: RootFolder
    ) -> None:
        """Read 1 video. Keep its row, or print the cause of the failure."""
        raise NotImplementedError

    @cached_property
    def _rows(self) -> dict[str, '_VideoRow']:
        """The rows of the table by path. Each read changes them."""
        raise NotImplementedError

    @cached_property
    def _table(self) -> '_StreamsFile':
        """The file that takes the rows."""
        raise NotImplementedError

    @property
    def _missing(self) -> int:
        """The count of videos in scope without a row."""
        raise NotImplementedError

    @property
    def _missing_stop(self) -> str:
        """The stop at the end for videos without a row."""
        raise NotImplementedError


def _row_of(
    video: ListedFile, reader: StreamReader, root: RootFolder
) -> '_VideoRow':
    """Return the row of `video`. Raise _FailedRead when the reader gives
    no facts of the listed file."""
    raise NotImplementedError


def _state_of(file: int) -> tuple[str, str]:
    """Return the size and the time of the last change of the open `file`,
    as the cells of a row."""
    raise NotImplementedError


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

    @property
    def line(self) -> str:
        """The line of the row in the table."""
        raise NotImplementedError


class _StreamsFile:
    """The streams table at `path`, which `plan` reads."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def save(self, rows: Iterable[_VideoRow]) -> None:
        """Write the whole table.

        Raises
        ------
        OSError
            The write fails.
        ValueError
            The table holds more bytes than `plan` reads.
        """
        raise NotImplementedError

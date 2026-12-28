"""The run of `inspect crc32`: the listed videos whose names hold a CRC32
value, the test of each one, and the table that takes their rows.
"""

import re
from collections.abc import Callable
from functools import cached_property
from pathlib import Path
from time import time_ns
from typing import Any, NamedTuple

from .listing import ListedFile
from .reading import RootFolder
from .scan_table import ScanTable
from .video_scope import VideoScope

_VALUE = re.compile('[0-9A-F]{8}')
_SECONDS_PER_SAVE = 60
_MOST_FAILURES = 3
_NO_READS = (
    f'{_MOST_FAILURES} failed reads in a row; if the drive is not mounted, '
    'mount it; if it is mounted, act on the causes, or make a new listing; '
    'then run the same command again, or give --path for other folders'
)


class Crc32Scan:
    """1 run of the CRC32 test over the listed videos of a library.

    Parameters
    ----------
    scope
        The listed videos.
    root
        The root folder of the listed paths.
    out
        The CRC32 table, outside the root.
    say
        The function that prints 1 line.
    """

    def __init__(
        self,
        scope: VideoScope,
        root: Path,
        out: Path,
        say: Callable[[str], None],
    ) -> None:
        self._scope = scope
        self._root = str(root)
        self._out = out
        self._say = say
        self._start = time_ns()
        self._unchecked: set[str] = set()
        """The path of each row that no check and no test reached."""

    def run(self) -> int:
        """Test each video in scope without a row, and write the table.

        Returns
        -------
        int
            The count of the videos in scope without a row.

        Raises
        ------
        OSError
            The root folder does not open, or a write fails.
        ValueError
            An argument, the listing or the present table stops the run, or
            3 reads in a row fail.
        KeyboardInterrupt
            The user stops the run, which first saves the table.
        """
        raise NotImplementedError

    @cached_property
    def _table(self) -> ScanTable:
        """The file that takes the rows."""
        raise NotImplementedError

    @cached_property
    def _videos(self) -> list[ListedFile]:
        """The videos in scope whose names hold a CRC32 value."""
        raise NotImplementedError

    def _check_rows(self, root: RootFolder) -> None:
        """Remove each row that does not hold for the file on the drive: the
        file has another size, or a change after the time of the table.

        The row of a video that does not open stays until the test of the
        video, so that a run without its drive does not empty the table.
        """
        raise NotImplementedError

    @property
    def _untested(self) -> list[ListedFile]:
        """The videos in scope that need a test."""
        raise NotImplementedError

    @cached_property
    def _rows(self) -> dict[str, '_Crc32Row']:
        """The rows of the table by path, at first the present row of each
        listed video of an equal size. Each test changes them. Raises
        ValueError for a row of another form, because the save of the table
        would lose it."""
        raise NotImplementedError

    def _test_videos(self, videos: list[ListedFile], root: RootFolder) -> None:
        """Test each of `videos`, and save the table after a read when 60
        seconds passed since the last save. Raise _FailuresInARow after 3
        reads in a row that a fault of the drive can fail."""
        raise NotImplementedError

    def _test_video(self, video: ListedFile, root: RootFolder) -> bool:
        """Test 1 video. Keep its row, or print the cause of a failed read.
        Return whether a fault of the drive can be that cause."""
        raise NotImplementedError

    @property
    def _save_is_due(self) -> bool:
        """Whether 60 seconds passed since the last save."""
        raise NotImplementedError

    @property
    def _clock(self) -> float:
        """The seconds of a clock that never goes back."""
        raise NotImplementedError

    def _save(self) -> None:
        """Save the table, and print the count of the videos in scope with
        a row."""
        raise NotImplementedError

    def _write(self) -> None:
        """Write the rows to the table, in path order."""
        raise NotImplementedError

    @property
    def _table_time(self) -> int:
        """The time that a save gives the table. Each row holds for the
        video at the start of the run, except a row that no check
        reached: with such a row, the time of the earlier table stays, so
        that a later run finds each change."""
        raise NotImplementedError

    @property
    def _missing(self) -> int:
        """The count of the videos in scope without a row."""
        raise NotImplementedError

    @property
    def _results(self) -> list[str]:
        """The result of each video in scope with a row."""
        raise NotImplementedError

    @property
    def _counts(self) -> str:
        """The line that counts the videos in scope by their result."""
        raise NotImplementedError


def _named_value(path: str) -> str:
    """Return the CRC32 value in the name of the file at `path`, as `plan`
    reads it, or an empty text."""
    raise NotImplementedError


def _content_value(video: ListedFile, root: RootFolder) -> str:
    """Return the CRC32 value of the content of `video`, in upper case.
    Raise _NotRead when the drive does not give the whole listed file."""
    raise NotImplementedError


def _is_same_file(facts: dict[str, Any]) -> bool:
    """Return whether the file did not change during its read, and its
    name still gives it."""
    raise NotImplementedError


class _FailuresInARow(ValueError):
    """A stop after failed reads in a row."""


class _NotRead(Exception):
    """A video without a row. The message is the cause. `of_drive`: a fault
    of the whole drive can give it."""

    def __init__(self, cause: str, of_drive: bool = False) -> None:
        super().__init__(cause)
        self.of_drive = of_drive


class _Crc32Row(NamedTuple):
    """The row of 1 video: the CRC32 value of its name and of its
    content."""

    path: str
    size: str
    expected: str
    actual: str

    @classmethod
    def of(cls, line: str) -> '_Crc32Row | None':
        """Return the row of a line, or None for a line that the command
        does not write."""
        raise NotImplementedError

    @property
    def line(self) -> str:
        """The line of the row in the table."""
        raise NotImplementedError

    @property
    def result(self) -> str:
        """The result of the test, in a word of the table."""
        raise NotImplementedError

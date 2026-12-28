"""The run of `inspect crc32`: the listed videos whose names hold a CRC32
value, the test of each one, and the table that takes their rows.
"""

import os
import re
from collections.abc import Callable
from functools import cached_property
from pathlib import Path
from time import monotonic, time_ns
from typing import Any, NamedTuple

from .controls import quoted_if_needed
from .health import CRC32_COLUMNS, CRC32_HEADER
from .listing import CHANGED, ListedFile
from .reading import ReadRefusal, RootFolder
from .release_name import ReleaseName
from .scan_table import ScanTable
from .video_scope import VideoScope
from .wholefile import SHOWN_PATH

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
        self._last_save = self._clock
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
        self._table.check_outside(self._root)
        total = len(self._videos)
        with RootFolder(self._root) as root:
            self._table.check_second_name(root)
            self._say(f'root: {quoted_if_needed(self._root)}')
            self._check_rows(root)
            untested = self._untested
            kept = self._rows.keys() - {video.path for video in untested}
            self._say(
                f'videos: {total}; tested before: {total - len(untested)}; '
                f'to read: {len(untested)}'
            )
            try:
                self._test_videos(untested, root)
                self._write()
            except (_FailuresInARow, KeyboardInterrupt):
                self._save()
                raise
        self._say(f'crc32 file written to {quoted_if_needed(str(self._out))}')
        self._say(f'rows: {len(self._rows)}')
        self._say(self._counts)
        if kept:
            self._say(
                f'note: rows of an earlier run: {len(kept)}; --verified-on '
                'gives them the date of this run; a new --out tests each video'
            )
        if self._unchecked:
            self._say(
                f'note: rows without a check: {len(self._unchecked)}; the '
                'drive does not open these videos; a run without --path tests '
                'them'
            )
        return self._missing

    @cached_property
    def _table(self) -> ScanTable:
        """The file that takes the rows."""
        return ScanTable(self._out, 'crc32', CRC32_HEADER)

    @cached_property
    def _videos(self) -> list[ListedFile]:
        """The videos in scope whose names hold a CRC32 value."""
        # A listing can name a video more than 1 time.
        return [
            video
            for video in dict.fromkeys(self._scope.videos)
                if _named_value(video.path)
        ]  # fmt: skip

    def _check_rows(self, root: RootFolder) -> None:
        """Remove each row that does not hold for the file on the drive: the
        file has another size, or a change after the time of the table.
        The row of a video that does not open stays until the test of the
        video, so that a run without its drive does not empty the table.

        A time of the table after the start of the run can hide a later
        change. Then remove each row, also without the drive, and print the
        count.
        """
        # The read of the rows loads the table, which sets its time.
        rows = list(self._rows.items())
        if self._table.time_ns > self._start:
            if rows:
                self._say(
                    f'note: rows dropped: {len(rows)}; the file at --out has '
                    'a later time than this run'
                )
            self._rows.clear()
            return
        for path, row in rows:
            try:
                with root.opened(path) as file:
                    status = os.fstat(file)
            except (ReadRefusal, OSError):
                self._unchecked.add(path)
                continue
            changed = max(status.st_mtime_ns, status.st_ctime_ns)
            if (
                str(status.st_size) != row.size
                or changed > self._table.time_ns
            ):
                del self._rows[path]

    @property
    def _untested(self) -> list[ListedFile]:
        """The videos in scope that need a test, first those of the rows
        that no check reached: a save can give the table the time of this
        run only after their test."""
        tested = self._rows.keys() - self._unchecked
        return sorted(
            (video for video in self._videos if video.path not in tested),
            key=lambda video: video.path not in self._unchecked,
        )

    @cached_property
    def _rows(self) -> dict[str, '_Crc32Row']:
        """The rows of the table by path, at first the present row of each
        listed video of an equal size. Each test changes them. Raises
        ValueError for a row of another form, because the save of the table
        would lose it."""
        rows = {}
        for number, line in enumerate(self._table.load(), start=2):
            row = _Crc32Row.of(line)
            if row is None:
                out = quoted_if_needed(str(self._out), SHOWN_PATH)
                raise ValueError(
                    f'line {number} of the file at --out is not a row of '
                    f'inspect crc32: {out}; give another --out'
                )
            if (row.path, row.size) in self._scope.listed_cells:
                rows[row.path] = row
        return rows

    def _test_videos(self, videos: list[ListedFile], root: RootFolder) -> None:
        """Test each of `videos`, and save the table after a read when 60
        seconds passed since the last save. Raise _FailuresInARow after 3
        reads in a row that a fault of the drive can fail."""
        failures = 0
        for video in videos:
            failures = failures + 1 if self._test_video(video, root) else 0
            if failures == _MOST_FAILURES:
                raise _FailuresInARow(_NO_READS)
            if self._save_is_due:
                self._save()

    def _test_video(self, video: ListedFile, root: RootFolder) -> bool:
        """Test 1 video. Keep its row, or print the cause of a failed read.
        Return whether a fault of the drive can be that cause."""
        path = quoted_if_needed(video.path)
        self._rows.pop(video.path, None)
        self._unchecked.discard(video.path)
        try:
            actual = _content_value(video, root)
        except _NotRead as cause:
            self._say(f'not read: {path}: {cause}')
            return cause.of_drive
        row = _Crc32Row(
            video.path, str(video.size), _named_value(video.path), actual
        )
        self._rows[video.path] = row
        if row.result != 'ok':
            self._say(f'mismatch: {path}')
        return False

    @property
    def _save_is_due(self) -> bool:
        """Whether 60 seconds passed since the last save."""
        return self._clock - self._last_save >= _SECONDS_PER_SAVE

    @property
    def _clock(self) -> float:
        """The seconds of a clock that never goes back."""
        return monotonic()

    def _save(self) -> None:
        """Save the table, and print the count of the videos in scope with
        a row."""
        self._write()
        total = len(self._videos)
        self._say(f'saved: {total - self._missing} of {total}')

    def _write(self) -> None:
        """Write the rows to the table, in path order."""
        self._table.save(
            (row.line for row in sorted(self._rows.values())),
            self._table_time,
        )
        self._last_save = self._clock

    @property
    def _table_time(self) -> int:
        """The time that a save gives the table. Each row holds for the
        video at the start of the run, except a row that no check
        reached: with such a row, the time of the earlier table stays, so
        that a later run finds each change."""
        return self._table.time_ns if self._unchecked else self._start

    @property
    def _missing(self) -> int:
        """The count of the videos in scope without a row."""
        return len(self._videos) - len(self._results)

    @property
    def _results(self) -> list[str]:
        """The result of each video in scope with a row."""
        return [
            self._rows[video.path].result
            for video in self._videos
                if video.path in self._rows
        ]  # fmt: skip

    @property
    def _counts(self) -> str:
        """The line that counts the videos in scope by their result."""
        tested, passed = len(self._results), self._results.count('ok')
        return (
            f'tested: {tested}; ok: {passed}; differ: {tested - passed}; '
            f'not read: {self._missing}'
        )


def _named_value(path: str) -> str:
    """Return the CRC32 value in the name of the file at `path`, as `plan`
    reads it, or an empty text."""
    return ReleaseName(path.rpartition('/')[2]).crc32


def _content_value(video: ListedFile, root: RootFolder) -> str:
    """Return the CRC32 value of the content of `video`, in upper case.
    Raise _NotRead when the drive does not give the whole listed file."""
    try:
        # A file of another size does not need the long read.
        with root.opened(video.path) as file:
            size = os.fstat(file).st_size
    except ReadRefusal as refusal:
        raise _NotRead(
            refusal.cause, of_drive=refusal.cause == 'missing'
        ) from refusal
    except OSError as error:
        raise _NotRead(error.strerror, of_drive=True) from error
    if size != video.size:
        raise _NotRead(CHANGED)
    facts = root.read(video.path)
    if 'error' in facts:
        raise _NotRead(facts['error']['text'], of_drive=True)
    if facts.get('bytes') != video.size or not _is_same_file(facts):
        raise _NotRead('changed during the read; run the same command again')
    return facts['crc32'].upper()


def _is_same_file(facts: dict[str, Any]) -> bool:
    """Return whether the file did not change during its read, and its
    name still gives it."""
    before = facts['before']
    entry = {key: before[key] for key in ('dev', 'ino')}
    return before == facts['after'] and entry == facts['entry']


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
        cells = line.split('\t')
        if len(cells) != len(CRC32_COLUMNS):
            return None
        row = cls(*cells[:-1])
        if (
            row.line == line
            and row.expected
            and row.expected == _named_value(row.path)
            and _VALUE.fullmatch(row.actual)
        ):
            return row
        return None

    @property
    def line(self) -> str:
        """The line of the row in the table."""
        return '\t'.join((*self, self.result))

    @property
    def result(self) -> str:
        """The result of the test, in a word of the table."""
        return 'ok' if self.actual == self.expected else 'mismatch'

"""The run of `inspect streams`: the listed videos in scope, the read of
each one, and the table that takes their rows.
"""

import os
import re
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from functools import cached_property
from os.path import realpath
from pathlib import Path
from signal import SIG_BLOCK, SIG_SETMASK, SIGINT, pthread_sigmask
from threading import Event, Thread
from typing import NamedTuple

from .apply import counted
from .batch import SaveFile
from .controls import CONTROLS, quoted_if_needed
from .files import TABLE_LIMIT
from .listing import ListedFile
from .paths import in_removed, is_video
from .reading import ReadRefusal, RootFolder
from .stream_reader import (
    Cause,
    ReaderStop,
    StreamCells,
    StreamReader,
)
from .streams import COLUMNS, trusted_lines
from .wholefile import SHOWN_PATH, write_whole

_HEADER = '\t'.join((*COLUMNS, 'size', 'mtime_ns'))
_TIME = re.compile('-?[0-9]{1,20}')
_FILE_MODE = 0o600
_NEW_SCAN = (
    'run inspect scan to a new save file, then this command with that file'
)
_OTHER_WRITERS = (
    'another account can write the streams file, so its rows can be false; '
    'give a new --out in a folder that only your account can write, on a '
    'drive that holds modes, or, when no other account wrote the file, take '
    'the write access of group and others away with chmod go-w'
)
_DAMAGED = 'if a read fails again, play that video; plan runs without its row'
_READS_PER_SAVE = 50
_MOST_FAILURES = 3
_DRIVE_TEST_SIZE = 4096
_DRIVE_TEST_SECONDS = 10
_NO_READS = (
    f'{_MOST_FAILURES} failed reads in a row; act on their causes, then run '
    'the same command again, or give --path for other folders'
)
_NO_MOUNT = (
    f'{_MOST_FAILURES} failed reads in a row; if the drive is not mounted, '
    'mount it, then run the same command again; if it is mounted, '
    f'{_NEW_SCAN}'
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
        self._of_video = False

    def run(self) -> None:
        """Read each video in scope without a row, and write the table.

        Raises
        ------
        OSError
            The root folder does not open, or a write fails.
        ValueError
            An argument, the save file, the present table or the reader
            stops the run, 3 reads in a row fail other than at a time
            limit of a drive that answers, or a video in scope has no row
            at the end.
        KeyboardInterrupt
            The user stops the run, which first saves the table.
        """
        self._check_root()
        # An unlisted folder stops the run also without a listed video.
        _ = self._starts
        with (
            StreamReader(self._program) as reader,
            RootFolder(self._root) as root,
        ):
            self._check_out(root)
            reader.test()
            self._say(
                f'reader: {self._shown_program}, MediaInfoLib {reader.version}'
            )
            self._say(f'root: {self._shown_root}')
            unread = self._unread(root)
            total = len(self._videos)
            self._say(
                f'videos: {total}; read before: {total - len(unread)}; '
                f'to read: {len(unread)}'
            )
            try:
                self._read_videos(unread, reader, root)
                self._table.save(self._rows.values())
            except (ReaderStop, _FailuresInARow, KeyboardInterrupt):
                self._save()
                raise
        self._say(f'streams file written to {self._whole_out}')
        self._say(f'rows: {len(self._rows)}')
        if self._missing:
            raise ValueError(self._missing_stop)
        self._say(f'unreadable: {self._unreadable} of {len(unread)}')

    def _check_root(self) -> None:
        """Raise ValueError for a root with a control character, or for an
        `--out` in the root."""
        if CONTROLS.search(self._root):
            raise ValueError(
                'the root holds a control character: '
                f'{self._shown_root}; rename the folder, then run inspect '
                'scan with a new save file'
            )
        if Path(realpath(self._out)).is_relative_to(realpath(self._root)):
            raise ValueError(
                f'--out lies in the root: {self._shown_out}; give a file '
                'outside the root'
            )

    def _check_out(self, root: RootFolder) -> None:
        """Raise ValueError for an `--out` below another name of the
        root."""
        if root.holds(Path(realpath(self._out))):
            raise ValueError(
                '--out lies in the root by another name: '
                f'{self._shown_out}; give a file in a folder outside the '
                'library'
            )

    @property
    def _shown_program(self) -> str:
        """The path of the reader for a line of the run."""
        return quoted_if_needed(self._program, SHOWN_PATH)

    @property
    def _shown_root(self) -> str:
        """The path of the root for a line of the run."""
        return quoted_if_needed(self._root, SHOWN_PATH)

    @property
    def _shown_out(self) -> str:
        """The path of the table for a stop line."""
        return quoted_if_needed(str(self._out), SHOWN_PATH)

    @property
    def _whole_out(self) -> str:
        """The path of the table, without a cut, for a line of the run."""
        return quoted_if_needed(str(self._out))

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
                name = quoted_if_needed(folder, SHOWN_PATH)
                raise ValueError(
                    f'no listed folder {name}; give --path as the save file '
                    'lists it, such as shows/show.x'
                )
        return tuple(f'{folder}/' for folder in folders)

    def _unread(self, root: RootFolder) -> list[ListedFile]:
        """Return the videos in scope that need a read."""
        return [
            video
            for video in self._videos
                if not self._keeps(video.path, root)
        ]  # fmt: skip

    def _keeps(self, path: str, root: RootFolder) -> bool:
        """Return whether the row of `path` holds for the file on the drive.

        Remove a row of another size or time. The row of a video that does
        not open stays until the read of the video, so that a run without
        its drive does not empty the table.
        """
        row = self._rows.get(path)
        if row is None:
            return False
        try:
            with root.opened(path) as file:
                if _state_of(file) == (row.size, row.mtime_ns):
                    return True
        except (ReadRefusal, OSError):
            return False
        del self._rows[path]
        return False

    def _read_videos(
        self,
        videos: list[ListedFile],
        reader: StreamReader,
        root: RootFolder,
    ) -> None:
        """Read each of `videos`, and save the table after each 50 reads.
        Test the drive after 3 failed reads in a row that a fault of the
        drive can give, and test the reader after 3 others."""
        failures: list[_FailedRead] = []
        for count, video in enumerate(videos, start=1):
            failed = self._read_video(video, reader, root)
            failures = [*failures, failed] if failed else []
            of_drive = [failure for failure in failures if failure.of_drive]
            if len(of_drive) == _MOST_FAILURES:
                _check_drive(of_drive, videos[count:], root)
                failures = []
            if len(failures) - len(of_drive) == _MOST_FAILURES:
                reader.test()
                failures = []
            if count % _READS_PER_SAVE == 0:
                self._save()

    def _save(self) -> None:
        """Save the table, and print the count of the videos in scope with
        a row."""
        self._table.save(self._rows.values())
        total = len(self._videos)
        self._say(f'saved: {total - self._missing} of {total}')

    def _read_video(
        self, video: ListedFile, reader: StreamReader, root: RootFolder
    ) -> '_FailedRead | None':
        """Read 1 video. Keep its row, or print the cause of the failure
        and return it."""
        path = quoted_if_needed(video.path, SHOWN_PATH)
        self._rows.pop(video.path, None)
        try:
            row = _row_of(video, reader, root)
        except _FailedRead as failed:
            self._say(f'failed: {failed}: {path}')
            self._outdated = self._outdated or failed.outdated
            self._of_video = self._of_video or failed.of_video
            return failed
        self._rows[video.path] = row
        if not row.cells.container:
            self._say(f'unreadable: {path}')
        return None

    @cached_property
    def _rows(self) -> dict[str, '_VideoRow']:
        """The rows of the table by path, at first the present row with a
        container of each listed video of an equal size. Each read changes
        them."""
        listed = {(video.path, str(video.size)) for video in self._listed}
        return {
            row.path: row
            for row in self._table.load()
                if (row.path, row.size) in listed and row.cells.container
        }  # fmt: skip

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
        again = f'{missing}; run the same command again to read {them}'
        return f'{again}; {_DAMAGED}.' if self._of_video else f'{again}.'

    @property
    def _unreadable(self) -> int:
        """The count of videos that this run read without a container."""
        return sum(not row.cells.container for row in self._rows.values())


def _row_of(
    video: ListedFile, reader: StreamReader, root: RootFolder
) -> '_VideoRow':
    """Return the row of `video`. Raise _FailedRead when the reader gives
    no facts of the listed file, or when the read of the first bytes of a
    video without a container fails."""
    try:
        with root.opened(video.path) as file:
            state = _state_of(file)
            if state[0] != str(video.size):
                raise _FailedRead('changed since the scan', outdated=True)
            extension = video.path.rpartition('.')[2]
            reading = reader.read(file, extension, video.size)
            if reading.cells is None:
                late = reading.cause is Cause.NO_ANSWER
                raise _FailedRead(
                    reading.cause, of_drive=late, of_video=True, late=late
                )
            if not reading.cells.container:
                _check_start(file)
            if _state_of(file) != state:
                raise _FailedRead('changed during the read')
    except ReadRefusal as refusal:
        raise _FailedRead(
            refusal.cause, outdated=True, of_drive=refusal.cause == 'missing'
        ) from refusal
    except OSError as error:
        raise _FailedRead(error.strerror, of_drive=True) from error
    return _VideoRow(video.path, reading.cells, *state)


def _state_of(file: int) -> tuple[str, str]:
    """Return the size and the time of the last change of the open `file`,
    as the cells of a row."""
    status = os.fstat(file)
    return str(status.st_size), str(status.st_mtime_ns)


def _check_start(file: int) -> None:
    """Raise _FailedRead when the read of the first bytes of the open video
    `file` fails. The reader can end without an error on a drive or a video
    that fails each read."""
    try:
        os.pread(file, _DRIVE_TEST_SIZE, 0)
    except OSError as error:
        raise _FailedRead(
            error.strerror, of_drive=True, of_video=True
        ) from error


def _check_drive(
    failures: list['_FailedRead'], left: list[ListedFile], root: RootFolder
) -> None:
    """Raise _FailuresInARow after `failures`, unless each one is a time
    limit and the drive answers a short read of the next video of `left`."""
    late = all(failure.late for failure in failures)
    if late and (not left or _drive_answers(left[0].path, root)):
        return
    outdated = any(failure.outdated for failure in failures)
    stop = _NO_MOUNT if outdated else _NO_READS
    if late:
        path = quoted_if_needed(left[0].path, SHOWN_PATH)
        stop = f'{stop}; no answer to a short read of {path}'
    raise _FailuresInARow(stop)


def _drive_answers(path: str, root: RootFolder) -> bool:
    """Return whether the read of the first bytes of the listed video at
    `path` ends in time. A refusal or a failed read is also an answer, but a
    time-out error is not."""
    answered = Event()
    # The read of a drive that hangs has no end, so the exit of the tool does
    # not wait for its thread.
    thread = Thread(
        target=_read_start, args=(path, root, answered), daemon=True
    )
    thread.start()
    thread.join(_DRIVE_TEST_SECONDS)
    return answered.is_set()


def _read_start(path: str, root: RootFolder, answered: Event) -> None:
    """Read the first bytes of the listed video at `path`, then set
    `answered`, also after a refusal or a failed read, but not after a
    time-out error."""
    try:
        with root.opened(path) as file:
            os.read(file, _DRIVE_TEST_SIZE)
    except TimeoutError:
        return
    except (ReadRefusal, OSError):
        pass
    answered.set()


class _FailuresInARow(ValueError):
    """A stop after failed reads in a row."""


class _FailedRead(Exception):
    """A video without a row. The message is the cause. `outdated`: only
    a new save file ends the failure. `of_drive`: a fault of the whole drive
    can give it. `of_video`: the video itself can give it at each read.
    `late`: the reader passed its time limit."""

    def __init__(
        self,
        cause: str,
        outdated: bool = False,
        of_drive: bool = False,
        of_video: bool = False,
        late: bool = False,
    ) -> None:
        super().__init__(cause)
        self.outdated = outdated
        self.of_drive = of_drive
        self.of_video = of_video
        self.late = late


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
        path, *cells = line.split('\t')
        if len(cells) != len(StreamCells._fields) + 2:
            return None
        *facts, size, mtime_ns = cells
        row = cls(path, StreamCells(*facts), size, mtime_ns)
        if row.cells.in_form and _TIME.fullmatch(mtime_ns):
            return row
        return None

    @property
    def line(self) -> str:
        """The line of the row in the table."""
        return '\t'.join((self.path, *self.cells, self.size, self.mtime_ns))


class _StreamsFile:
    """The streams table at `path`, which `plan` reads."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._last_state: tuple[int, int, int] | None = None

    def load(self) -> list[_VideoRow]:
        """Return the rows in form of the present table, none without a
        file.

        Raises
        ------
        OSError
            The file cannot be read.
        ValueError
            The file is not a table of `inspect streams`, another account
            can write it, or its folder does not exist.
        """
        self._last_state = self._state
        if self._last_state is None:
            if not self._path.parent.is_dir():
                raise ValueError(
                    f'no folder for the streams file {self._shown_path}; make '
                    'the folder, or give another --out'
                )
            return []
        lines = trusted_lines(self._path, stop=_OTHER_WRITERS)
        if lines[:1] != [_HEADER]:
            raise ValueError(
                'the file at --out is not a table of inspect streams: '
                f'{self._shown_path}; give another --out, or remove the file'
            )
        rows = map(_VideoRow.of, lines[1:])
        return [row for row in rows if row is not None]

    @property
    def _shown_path(self) -> str:
        """The path of the file for a stop line."""
        return quoted_if_needed(str(self._path), SHOWN_PATH)

    @property
    def _state(self) -> tuple[int, int, int] | None:
        """The inode, the size and the time of the last change of the file,
        or None without a file."""
        try:
            status = os.lstat(self._path)
        except FileNotFoundError:
            return None
        return status.st_ino, status.st_size, status.st_mtime_ns

    def save(self, rows: Iterable[_VideoRow]) -> None:
        """Write the whole table.

        Raises
        ------
        OSError
            The write fails.
        ValueError
            The table holds more bytes than `plan` reads, or the file is
            not the file of the load or of the last save.
        """
        lines = [_HEADER, *(row.line for row in sorted(rows))]
        data = ''.join(f'{line}\n' for line in lines).encode('utf-8')
        if len(data) > TABLE_LIMIT:
            raise ValueError(
                f'the streams table passes {TABLE_LIMIT} bytes, the most that '
                'plan reads; give --path and another --out for each part of '
                'the library'
            )
        if self._state != self._last_state:
            raise ValueError(
                'another program changed the streams file: '
                f'{self._shown_path}; run the same command again, or '
                'give another --out'
            )
        with _interrupt_held():
            write_whole(
                self._path,
                data,
                'streams file',
                new=self._last_state is None,
                mode=_FILE_MODE,
            )
            self._last_state = self._state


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

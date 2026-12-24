"""The reader of the stream facts of 1 video.

The reader program and its output are not trusted. A video can name other
files, so the program runs in a sandbox: it has no network, no home folder,
and a read-only view of 1 video and of the libraries of the system.
"""

import os
import re
from collections.abc import Iterator
from contextlib import suppress
from enum import StrEnum
from functools import cached_property
from json import loads
from select import POLLIN, poll
from signal import SIGKILL
from stat import S_ISREG, S_ISUID
from subprocess import DEVNULL, PIPE, Popen, TimeoutExpired
from time import monotonic
from typing import IO, Any, NamedTuple, Self

from .controls import escaped
from .wholefile import shown

# An open of a FIFO without O_NONBLOCK waits.
_PROGRAM_FLAGS = os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY | os.O_CLOEXEC
_OTHERS_WRITE = 0o022
SHOWN_PATH = 200
_SANDBOX = '/usr/bin/bwrap'
# The whole command of a run. No value that fills it holds a space, apart
# from the spaces between 2 arguments.
_COMMAND = """
    /usr/bin/bwrap
    --unshare-user --unshare-all --disable-userns --cap-drop ALL
    --uid 65534 --gid 65534 --hostname reader
    --die-with-parent --new-session
    --clearenv --setenv LC_ALL C.UTF-8
    --ro-bind /usr/lib /usr/lib --ro-bind /usr/lib64 /usr/lib64
    --ro-bind /usr/bin/prlimit /usr/bin/prlimit
    --symlink usr/lib /lib --symlink usr/lib64 /lib64
    --ro-bind-fd {program} /reader {video_bind}
    --remount-ro / --chdir /
    /usr/bin/prlimit --as=2147483648 --cpu=120 --fsize=0 --core=1
    /reader {request}
"""
_VERSION = re.compile(rb'MediaInfoLib - v([0-9]{1,4}(?:\.[0-9]{1,4}){1,3})')
# The first version with a JSON output.
_OLDEST = (18, 3)
_VERSION_SECONDS = 10
_VERSION_SIZE = 4096
_KILL_SECONDS = 10
_CHUNK = 65536


class StreamReader:
    """The reader program, which stays open from `__enter__` to `__exit__`,
    so that each start runs the same file.

    Parameters
    ----------
    program
        The absolute path of `mediainfo`.
    """

    def __init__(self, program: str) -> None:
        self._path = program

    def __enter__(self) -> Self:
        """Open the program.

        Raises
        ------
        ReaderStop
            When the path is not absolute, or when the program is not a
            regular file that root or the user of the run owns and that no
            other user can write.
        """
        if not self._path.startswith('/'):
            raise ReaderStop(_Stop.NOT_ABSOLUTE, self._shown_path)
        try:
            self._program = os.open(self._path, _PROGRAM_FLAGS)
        except OSError as error:
            raise ReaderStop(
                _Stop.NOT_OPEN,
                f'{escaped(error.strerror)}: {self._shown_path}',
            ) from error
        problem = _program_problem(os.fstat(self._program))
        if problem:
            os.close(self._program)
            raise ReaderStop(problem, self._shown_path)
        return self

    def __exit__(self, *_: object) -> None:
        os.close(self._program)

    @property
    def version(self) -> str:
        """The version of MediaInfoLib, such as `24.01`.

        This start also proves that the sandbox takes each option, so read
        the version before the first video.

        Raises
        ------
        ReaderStop
            When the sandbox does not start, or when the program gives no
            version in time or a version before 18.03.
        """
        if not self._version_found:
            raise ReaderStop(
                self._version_stop, self._version_errors or self._shown_path
            )
        if tuple(map(int, self._version_found.split('.'))) < _OLDEST:
            raise ReaderStop(_Stop.OLD_VERSION, self._version_found)
        return self._version_found

    @property
    def _shown_path(self) -> str:
        """The path of the program for a stop line."""
        return shown(self._path, SHOWN_PATH)

    @property
    def _version_found(self) -> str:
        """The version in the output, or no text."""
        found = _VERSION.search(self._version_answer.output)
        return found[1].decode('ascii') if found else ''

    @property
    def _version_stop(self) -> '_Stop':
        """The stop for an answer without a version."""
        if self._version_errors.startswith('bwrap: '):
            return _Stop.SANDBOX_FAILED
        return _Stop.NO_VERSION

    @property
    def _version_errors(self) -> str:
        """The error output of the version test for a stop line."""
        errors = self._version_answer.errors
        return escaped(errors.decode('utf-8', 'backslashreplace').strip())

    @cached_property
    def _version_answer(self) -> '_Answer':
        """The answer of the program to the question for its version."""
        run = _Run(
            self._command(video_bind='', request='--Version'),
            (self._program,),
            seconds=_VERSION_SECONDS,
            size=_VERSION_SIZE,
            stderr=PIPE,
        )
        try:
            return run.answer()
        except _Failed as failed:
            stop = (
                _Stop.SLOW_VERSION
                if failed.cause is Cause.NO_ANSWER
                else _Stop.LONG_VERSION
            )
            raise ReaderStop(stop, self._shown_path) from failed

    def _command(self, video_bind: str, request: str) -> list[str]:
        """Return the command of one run."""
        return _COMMAND.format(
            program=self._program, video_bind=video_bind, request=request
        ).split()


class _Stop(StrEnum):
    """Each state that ends the run, with its way out."""

    NOT_ABSOLUTE = (
        'the reader program is not an absolute path; give --reader '
        '</absolute/path/of/mediainfo>'
    )
    NOT_OPEN = (
        'cannot open the reader program; install the package mediainfo, or '
        'give --reader </absolute/path/of/mediainfo>'
    )
    NOT_REGULAR = (
        'the reader program is not a regular file; give --reader '
        '</absolute/path/of/mediainfo>'
    )
    OTHER_OWNER = (
        'the reader program belongs to another user; give --reader with a '
        'program of root or of your account'
    )
    OTHERS_WRITE = (
        'users other than its owner can write the reader program; remove '
        'that right with chmod go-w'
    )
    NO_SANDBOX = 'no sandbox program; install the package bubblewrap'
    UNSAFE_SANDBOX = (
        'the sandbox program is not a regular file of root that only root '
        'can write and that has no setuid bit; install the package '
        'bubblewrap of the system again'
    )
    NOT_STARTED = (
        'cannot start the sandbox program; close other programs, then run '
        'the command again'
    )
    SANDBOX_FAILED = (
        'the sandbox does not start; install a bubblewrap with the options '
        '--ro-bind-fd and --disable-userns, and permit user name spaces '
        'for it'
    )
    NO_VERSION = (
        'the reader program gives no version of MediaInfoLib; give --reader '
        '</absolute/path/of/mediainfo>'
    )
    SLOW_VERSION = (
        'the reader program gives no version within 10 seconds; run the '
        'command again, or give --reader </absolute/path/of/mediainfo>'
    )
    LONG_VERSION = (
        'the reader program gives more than 4 KiB for its version; give '
        '--reader </absolute/path/of/mediainfo>'
    )
    OLD_VERSION = (
        'the reader program is older than MediaInfoLib 18.03; install a '
        'later mediainfo'
    )
    STILL_RUNS = (
        'a reader still runs 10 seconds after its kill; restart the mount '
        'of the drive or the machine, then run the command again'
    )


class ReaderStop(ValueError):
    """A stop of the run: a text of `_Stop`, and a detail after it."""

    def __init__(self, stop: _Stop, detail: str = '') -> None:
        super().__init__(f'{stop}: {detail}' if detail else str(stop))


def _program_problem(status: os.stat_result) -> _Stop | None:
    """Return why the reader does not start a program with `status`, or
    None."""
    if not S_ISREG(status.st_mode):
        return _Stop.NOT_REGULAR
    if status.st_uid not in (0, os.geteuid()):
        return _Stop.OTHER_OWNER
    if status.st_mode & _OTHERS_WRITE:
        return _Stop.OTHERS_WRITE
    return None


class _Run:
    """One start of the reader in the sandbox, which ends at its limits.

    The sandbox dies with the thread that starts it, so the main thread
    makes each run.
    """

    def __init__(
        self,
        command: list[str],
        descriptors: tuple[int, ...],
        seconds: int,
        size: int,
        stderr: int = DEVNULL,
    ) -> None:
        self._command = command
        self._descriptors = descriptors
        self._seconds = seconds
        self._size = size
        self._stderr = stderr

    def answer(self) -> '_Answer':
        """Return the exit code and the output of the run.

        Raises
        ------
        _Failed
            When the run passes its time or its output limit.
        ReaderStop
            When the sandbox program is missing, unsafe or not able to
            start, or when the reader still runs after its kill.
        """
        deadline = monotonic() + self._seconds
        pipes = self._pipes
        try:
            outputs = self._outputs(deadline)
            return _Answer(self._code(deadline), *outputs)
        except BaseException:
            self._kill()
            raise
        finally:
            for pipe in pipes:
                pipe.close()

    @property
    def _pipes(self) -> list[IO[bytes]]:
        """The open ends of the output and the error output."""
        pipes = (self._process.stdout, self._process.stderr)
        return [pipe for pipe in pipes if pipe is not None]

    @cached_property
    def _process(self) -> Popen[bytes]:
        """The process of the sandbox program."""
        _check_sandbox()
        try:
            return Popen(
                self._command,
                env={},
                stdin=DEVNULL,
                stdout=PIPE,
                stderr=self._stderr,
                cwd='/',
                start_new_session=True,
                pass_fds=self._descriptors,
                bufsize=0,
            )
        except OSError as error:
            raise ReaderStop(
                _Stop.NOT_STARTED, escaped(error.strerror)
            ) from error

    def _outputs(self, deadline: float) -> list[bytes]:
        """Return all that each pipe gives until its end."""
        outputs = {pipe.fileno(): bytearray() for pipe in self._pipes}
        for descriptor, chunk in _chunks(list(outputs), deadline):
            outputs[descriptor] += chunk
            if len(outputs[descriptor]) > self._size:
                raise _Failed(Cause.LONG_OUTPUT)
        return [bytes(output) for output in outputs.values()]

    def _code(self, deadline: float) -> int:
        """Return the exit code of the sandbox program."""
        try:
            return self._process.wait(max(deadline - monotonic(), 0))
        except TimeoutExpired as error:
            raise _Failed(Cause.NO_ANSWER) from error

    def _kill(self) -> None:
        """Kill the run and wait for its end.

        The end of the output shows the end of the reader. The end of the
        sandbox program alone does not.
        """
        # An interrupt can come after the end of the sandbox program.
        with suppress(ProcessLookupError):
            os.killpg(self._process.pid, SIGKILL)
        deadline = monotonic() + _KILL_SECONDS
        try:
            for _ in _chunks([p.fileno() for p in self._pipes], deadline):
                pass
            self._code(deadline)
        except _Failed as failed:
            raise ReaderStop(_Stop.STILL_RUNS) from failed


def _check_sandbox() -> None:
    """Raise ReaderStop when the sandbox program is missing or unsafe."""
    try:
        status = os.lstat(_SANDBOX)
    except OSError as error:
        raise ReaderStop(_Stop.NO_SANDBOX, _SANDBOX) from error
    if (
        not S_ISREG(status.st_mode)
        or status.st_uid != 0
        or status.st_mode & (_OTHERS_WRITE | S_ISUID)
    ):
        raise ReaderStop(_Stop.UNSAFE_SANDBOX, _SANDBOX)


def _chunks(
    descriptors: list[int], deadline: float
) -> Iterator[tuple[int, bytes]]:
    """Yield each part of the output with its descriptor, until each
    descriptor is at its end. Raise _Failed at the deadline."""
    waiting = poll()
    for descriptor in descriptors:
        waiting.register(descriptor, POLLIN)
    left = set(descriptors)
    while left:
        seconds = deadline - monotonic()
        if seconds <= 0:
            raise _Failed(Cause.NO_ANSWER)
        for descriptor, _ in waiting.poll(seconds * 1000):
            chunk = os.read(descriptor, _CHUNK)
            if chunk:
                yield descriptor, chunk
            else:
                waiting.unregister(descriptor)
                left.discard(descriptor)


class _Answer(NamedTuple):
    """The exit code, the output and the error output of one run."""

    code: int
    output: bytes
    errors: bytes = b''


class _Failed(Exception):
    """A video that the reader gives no facts of."""

    def __init__(self, cause: 'Cause') -> None:
        super().__init__(cause)
        self.cause = cause


class Cause(StrEnum):
    """Each cause of a failed read."""

    NO_ANSWER = 'no answer after 120 seconds'
    LONG_OUTPUT = 'more than 4 MiB of output'
    NOT_A_REPORT = 'output that is not a report on 1 video'
    OTHER_FILE = 'a report on another file'
    OTHER_SIZE = 'a report with another file size'
    MANY_TRACKS = 'more than 64 audio tracks'
    LONG_CELLS = 'more than 8 KiB of stream facts'


class _Report:
    """The JSON output of the reader for the video `name` of `size` bytes."""

    def __init__(self, output: bytes, name: str, size: int) -> None:
        self._output = output
        self._name = name
        self._size = size

    @property
    def cells(self) -> 'StreamCells':
        raise NotImplementedError

    @cached_property
    def _tracks(self) -> list[dict[str, Any]]:
        """The tracks of a report on the video. Raises _Failed for a report
        of another form, on another file, or with another file size."""
        tracks = self._media.get('track')
        if not isinstance(tracks, list) or not all(
            isinstance(track, dict) for track in tracks
        ):
            raise _Failed(Cause.NOT_A_REPORT)
        sizes = [
            track.get('FileSize')
            for track in tracks
                if track.get('@type') == 'General'
        ]  # fmt: skip
        if len(sizes) != 1:
            raise _Failed(Cause.NOT_A_REPORT)
        if sizes[0] != str(self._size):
            raise _Failed(Cause.OTHER_SIZE)
        return tracks

    @property
    def _media(self) -> dict[str, Any]:
        """The media object of the report, which names the video."""
        report = self._json
        media = report.get('media') if isinstance(report, dict) else None
        if not isinstance(media, dict):
            raise _Failed(Cause.NOT_A_REPORT)
        if media.get('@ref') != self._name:
            raise _Failed(Cause.OTHER_FILE)
        return media

    @property
    def _json(self) -> Any:
        """The JSON value of the output."""
        try:
            return loads(self._output.decode('utf-8'))
        except (ValueError, RecursionError) as error:
            raise _Failed(Cause.NOT_A_REPORT) from error


class StreamCells(NamedTuple):
    """The cells of 1 row of the streams table, apart from its path. A cell
    without a fact is empty."""

    container: str
    video_format: str
    width: str
    height: str
    bit_depth: str
    hdr_format: str
    audio: str

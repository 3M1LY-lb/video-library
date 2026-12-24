"""The reader of the stream facts of 1 video.

The reader program and its output are not trusted. A video can name other
files, so the program runs in a sandbox: it has no network, no home folder,
no key calls, and a read-only view of 1 video and of the libraries of the
system.
"""

import os
import re
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from ctypes import CDLL, c_long, get_errno
from enum import StrEnum
from functools import cached_property
from json import dumps, loads
from select import POLLIN, poll
from signal import SIGKILL
from stat import S_ISREG, S_ISUID
from struct import calcsize
from subprocess import DEVNULL, PIPE, Popen, TimeoutExpired
from time import monotonic
from typing import IO, Any, NamedTuple, Self

from .controls import SHOWN_VALUE, quoted, quoted_if_needed
from .key_calls import KEY_CALLS, KeyCalls
from .paths import VIDEOS
from .wholefile import SHOWN_PATH

# An open of a FIFO without O_NONBLOCK waits.
_PROGRAM_FLAGS = os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY | os.O_CLOEXEC
_OTHERS_WRITE = 0o022
_SANDBOX = '/usr/bin/bwrap'
_JOIN_SESSION_KEYRING = 1
# The whole command of a run, apart from the key filter, which each start
# adds. No value that fills it holds a space, apart from the spaces between
# 2 arguments.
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
_READ_SECONDS = 120
_READ_SIZE = 4 * 1024 * 1024
_KILL_SECONDS = 10
_NOT_IN_A_FORMAT = re.compile('[^A-Za-z0-9 .,+/()_-]')
_FORMAT_LENGTH = 80
_LANGUAGE = '[A-Za-z0-9-]{1,35}'
_MAX_TRACKS = 64
_MAX_CELLS = 8192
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
        """Give this process a new session keyring, and open the program.

        Raises
        ------
        ReaderStop
            When the path is not absolute, when the kernel gives no new
            keyring, or when the program is not a regular file that root or
            the user of the run owns and that no other user can write.
        """
        if not self._path.startswith('/'):
            raise ReaderStop(_Stop.NOT_ABSOLUTE, self._shown_path)
        _join_new_keyring()
        try:
            self._program = os.open(self._path, _PROGRAM_FLAGS)
        except OSError as error:
            raise ReaderStop(
                _Stop.NOT_OPEN,
                f'{error.strerror}: {self._shown_path}',
            ) from error
        problem = _program_problem(os.fstat(self._program))
        if problem:
            os.close(self._program)
            raise ReaderStop(problem, self._shown_path)
        return self

    def __exit__(self, *_: object) -> None:
        os.close(self._program)

    def test(self) -> None:
        """Start the program for its version.

        This start also proves that the sandbox takes each option, so test
        the reader before the first video, and again after failed reads.

        Raises
        ------
        ReaderStop
            When the sandbox does not start, or when the program gives no
            version in time or a version before 18.03.
        """
        run = _Run(
            self._command(video_bind='', request='--Version'),
            (self._program,),
            seconds=_VERSION_SECONDS,
            size=_VERSION_SIZE,
            stderr=PIPE,
        )
        try:
            self._version_answer = run.answer()
        except _Failed as failed:
            stop = (
                _Stop.SLOW_VERSION
                if failed.cause is Cause.NO_ANSWER
                else _Stop.LONG_VERSION
            )
            raise ReaderStop(stop, self._shown_path) from failed
        if not self.version:
            raise ReaderStop(self._version_stop, self._version_detail)
        if tuple(map(int, self.version.split('.'))) < _OLDEST:
            raise ReaderStop(_Stop.OLD_VERSION, self.version)

    @property
    def version(self) -> str:
        """The version of MediaInfoLib that the last `test` found, such as
        `24.01`, or no text."""
        found = _VERSION.search(self._version_answer.output)
        return found[1].decode('ascii') if found else ''

    def read(self, video: int, extension: str, size: int) -> 'Reading':
        """Read the stream facts of 1 video.

        Parameters
        ----------
        video
            The descriptor of the open video, which stays open.
        extension
            The extension of the video, one of `paths.VIDEOS` in any case.
        size
            The size of the open video in bytes.

        Returns
        -------
        Reading
            The cells of the video, or the cause of the failure.

        Raises
        ------
        ReaderStop
            When the sandbox program is missing, unsafe or not able to
            start, or when the reader still runs after its kill.
        ValueError
            When `extension` is not the extension of a video.
        """
        if extension.lower() not in VIDEOS:
            raise ValueError(
                'not the extension of a video: '
                f'{quoted_if_needed(extension, SHOWN_VALUE)}'
            )
        name = f'/video.{extension.lower()}'
        run = _Run(
            self._command(
                video_bind=f'--ro-bind-fd {video} {name}',
                request=f'--Output=JSON {name}',
            ),
            (self._program, video),
            seconds=_READ_SECONDS,
            size=_READ_SIZE,
        )
        try:
            answer = run.answer()
            if answer.code != 0:
                raise _Failed(Cause.ENDED)
            return Reading(cells=_Report(answer.output, name, size).cells)
        except _Failed as failed:
            return Reading(cause=failed.cause)

    @property
    def _shown_path(self) -> str:
        """The path of the program for a stop line."""
        return quoted_if_needed(self._path, SHOWN_PATH)

    @property
    def _version_stop(self) -> '_Stop':
        """The stop for an answer without a version."""
        if self._version_errors.startswith('bwrap: '):
            return _Stop.SANDBOX_FAILED
        return _Stop.NO_VERSION

    @property
    def _version_detail(self) -> str:
        """The error output of the version test for a stop line, or the path
        of the program without an error output."""
        if self._version_errors:
            return quoted(self._version_errors, SHOWN_PATH)
        return self._shown_path

    @property
    def _version_errors(self) -> str:
        """The text of the error output of the version test."""
        errors = self._version_answer.errors
        return errors.decode('utf-8', 'surrogateescape').strip()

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
    OTHER_PROCESSOR = (
        'no video was read: the tool knows the call for a new session '
        'keyring only on x86_64 and aarch64 with 64 bits; run the command '
        'on such a machine'
    )
    NO_KEYRING = (
        'no video was read: the kernel gives no new session keyring; run '
        'the command where the call keyctl is permitted'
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


def _join_new_keyring() -> None:
    """Give this process a new, empty session keyring, which each program
    that it starts inherits. Raise ReaderStop on a processor type that the
    tool does not know, and when the call fails."""
    number = _key_calls().keyctl
    syscall = CDLL(None, use_errno=True).syscall
    # Without a name, the keyring is new.
    if syscall(c_long(number), c_long(_JOIN_SESSION_KEYRING), None) < 0:
        raise ReaderStop(_Stop.NO_KEYRING, os.strerror(get_errno()))


def _key_calls() -> KeyCalls:
    """Return the key calls of this processor. Raise ReaderStop on a
    processor type that is not in `KEY_CALLS`."""
    processor = os.uname().machine
    bits = calcsize('P') * 8
    calls = KEY_CALLS.get((processor, bits))
    if calls is None:
        name = quoted_if_needed(processor, SHOWN_VALUE)
        raise ReaderStop(_Stop.OTHER_PROCESSOR, f'{name}, {bits} bits')
    return calls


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
            with _key_filter() as key_filter:
                command = [
                    self._command[0],
                    '--seccomp',
                    str(key_filter),
                    *self._command[1:],
                ]
                return Popen(
                    command,
                    env={},
                    stdin=DEVNULL,
                    stdout=PIPE,
                    stderr=self._stderr,
                    cwd='/',
                    start_new_session=True,
                    pass_fds=(*self._descriptors, key_filter),
                    bufsize=0,
                )
        except OSError as error:
            raise ReaderStop(_Stop.NOT_STARTED, error.strerror) from error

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


@contextmanager
def _key_filter() -> Iterator[int]:
    """Give the read end of a new pipe that holds the filter of the key
    calls. The end of the block closes it."""
    program = _key_calls().filter
    read_end, write_end = os.pipe()
    try:
        try:
            # A pipe takes 4096 bytes before a write waits for a read.
            os.write(write_end, program)
        finally:
            os.close(write_end)
        yield read_end
    finally:
        os.close(read_end)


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
    ENDED = 'the reader or its sandbox ended with an error'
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
        """The cells of the video. Raises _Failed for a report of another
        form and for cells above a limit."""
        cells = StreamCells(
            container=self._container,
            video_format=_format_of(self._video.get('Format')),
            width=self._size_cells[0],
            height=self._size_cells[1],
            bit_depth=_whole(self._video.get('BitDepth'), '[0-9]{1,2}'),
            hdr_format=_format_of(self._video.get('HDR_Format')),
            audio=self._audio,
        )
        if len('\t'.join(cells)) > _MAX_CELLS:
            raise _Failed(Cause.LONG_CELLS)
        return cells

    @property
    def _container(self) -> str:
        """The cell of the container, empty for a report without a name of
        a format, a video track and an audio track. Raises _Failed for each
        other report that gives an empty cell."""
        name = self._first('General').get('Format', '')
        container = _format_of(name)
        if not container and (name != '' or self._holds_streams):
            raise _Failed(Cause.NOT_A_REPORT)
        return container

    @property
    def _holds_streams(self) -> bool:
        """Whether the report has a video track or an audio track."""
        return bool(self._of_type('Video') or self._of_type('Audio'))

    @property
    def _size_cells(self) -> tuple[str, str]:
        """The width and the height, or 2 empty cells when 1 is missing."""
        width = _whole(self._video.get('Width'), '[0-9]{1,5}')
        height = _whole(self._video.get('Height'), '[0-9]{1,5}')
        return (width, height) if width and height else ('', '')

    @property
    def _audio(self) -> str:
        """The cell of the audio tracks."""
        tracks = self._of_type('Audio')
        if len(tracks) > _MAX_TRACKS:
            raise _Failed(Cause.MANY_TRACKS)
        return ' | '.join(map(_audio_track, tracks))

    @property
    def _video(self) -> dict[str, Any]:
        """The first video track."""
        return self._first('Video')

    def _first(self, kind: str) -> dict[str, Any]:
        """Return the first track of type `kind`, or an empty one."""
        return next(iter(self._of_type(kind)), {})

    def _of_type(self, kind: str) -> list[dict[str, Any]]:
        """Return the tracks of type `kind`."""
        return [t for t in self._tracks if t.get('@type') == kind]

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


def _format_of(value: Any) -> str:
    """Return the cell of a format name, with `_` for each character that
    a format name does not hold."""
    if not isinstance(value, str):
        return ''
    return _NOT_IN_A_FORMAT.sub('_', value)[:_FORMAT_LENGTH].strip(' ')


def _whole(value: Any, form: str) -> str:
    """Return `value` when the whole of it has the form of the pattern
    `form`, or no text."""
    if isinstance(value, str) and re.fullmatch(form, value, re.ASCII):
        return value
    return ''


def _audio_track(track: dict[str, Any]) -> str:
    """Return the language, the format, the channels and the title of 1
    audio track. The title is `Atmos` or empty, never the text of the
    video."""
    language = _whole(track.get('Language'), _LANGUAGE)
    channels = _whole(track.get('Channels'), '[0-9]{1,3}')
    title = track.get('Title')
    atmos = isinstance(title, str) and 'atmos' in title.lower()
    cells = (language, _format_of(track.get('Format')), channels)
    return ':'.join((*cells, 'Atmos' if atmos else ''))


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

    @property
    def in_form(self) -> bool:
        """Whether the reader can write these cells: a report that holds
        them gives them back."""
        try:
            return _Report(self._report, name='', size=0).cells == self
        except _Failed:
            return False

    @property
    def _report(self) -> bytes:
        """The JSON report that holds these cells, with a video track only
        for a cell of it."""
        general = {'FileSize': '0', 'Format': self.container}
        video = {
            'Format': self.video_format,
            'Width': self.width,
            'Height': self.height,
            'BitDepth': self.bit_depth,
            'HDR_Format': self.hdr_format,
        }
        tracks = [
            {'@type': 'General', **general},
            *([{'@type': 'Video', **video}] if any(video.values()) else []),
            *self._audio_tracks,
        ]
        media = {'@ref': '', 'track': tracks}
        return dumps({'media': media}).encode('ascii')

    @property
    def _audio_tracks(self) -> list[dict[str, str]]:
        """The audio tracks of the report that holds these cells."""
        names = ('Language', 'Format', 'Channels', 'Title')
        cells = self.audio.split(' | ') if self.audio else []
        return [
            {'@type': 'Audio', **dict(zip(names, cell.split(':', 3)))}
            for cell in cells
        ]


class Reading(NamedTuple):
    """The result of the read of 1 video: its cells, or the cause of the
    failure."""

    cells: StreamCells | None = None
    cause: Cause | None = None

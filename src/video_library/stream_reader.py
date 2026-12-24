"""The reader of the stream facts of 1 video.

The reader program and its output are not trusted. A video can name other
files, so the program runs in a sandbox: it has no network, no home folder,
and a read-only view of 1 video and of the libraries of the system.
"""

import os
from enum import StrEnum
from stat import S_ISREG
from subprocess import DEVNULL
from typing import NamedTuple, Self

from .controls import escaped
from .wholefile import shown

# An open of a FIFO without O_NONBLOCK waits.
_PROGRAM_FLAGS = os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY | os.O_CLOEXEC
_OTHERS_WRITE = 0o022
SHOWN_PATH = 200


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
    def _shown_path(self) -> str:
        """The path of the program for a stop line."""
        return shown(self._path, SHOWN_PATH)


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
    STILL_RUNS = (
        'a reader still runs 10 seconds after its kill; restart the mount '
        'of the drive or the machine, then run the command again'
    )


class ReaderStop(ValueError):
    """A stop of the run: a text of `_Stop`, and a detail after it."""

    def __init__(self, stop: _Stop, detail: str) -> None:
        super().__init__(f'{stop}: {detail}')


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
    """One start of the reader in the sandbox, which ends at its limits."""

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
        raise NotImplementedError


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

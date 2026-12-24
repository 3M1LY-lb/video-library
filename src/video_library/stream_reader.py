"""The reader of the stream facts of 1 video.

The reader program and its output are not trusted. A video can name other
files, so the program runs in a sandbox: it has no network, no home folder,
and a read-only view of 1 video and of the libraries of the system.
"""

from typing import Self


class ReaderStop(ValueError):
    """A state that ends the run, with its way out."""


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
        raise NotImplementedError

    def __exit__(self, *_: object) -> None:
        raise NotImplementedError

"""Read one listed file under a root folder, and return the facts of the
read. A fault of the drive or of the path becomes a fact, and the read
writes nothing under the root.

The facts of one read are JSON values. A key is absent when it has no
value. The first fault of a read wins: a later failed call does not
replace a refusal or an error.

========  ===========================================================
Key       Value
========  ===========================================================
at        the start of the read, as `YYYY-MM-DDTHH:MM:SSZ` (UTC)
refused   why the read does not open the file, as one fixed text:
          `link`: a part is a symbolic link
          `not a regular file`: the file is not a regular file
before    `size`, `mtime_ns`, `ctime_ns`, `dev`, `ino` of the open file,
          before the first read
bytes     the count of bytes that the read took
crc32     8 lowercase hex digits; present only when the whole read and
          each call after it pass
after     the 5 values of `before`, after the last read
entry     `dev` and `ino` of the name, by a stat after the read; `null`
          when the name is gone
error     `call`, `errno`, `text` and `offset` of a failed call: `call`
          is `open`, `stat`, `fstat`, `read` or `close`, and `offset` is
          `null` for a call before the first read
========  ===========================================================
"""

import os
from datetime import (
    datetime,
)
from typing import Any, Self

_CHUNK = 8 * 1024 * 1024
"""The count of bytes that one read call asks for: 8 MiB."""

_ROOT_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC
_FOLDER_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_FILE_FLAGS = (
    os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOCTTY
)
_TIME = '%Y-%m-%dT%H:%M:%SZ'


class RootFolder:
    """The root folder of one run, open for the length of a `with` block.

    Parameters
    ----------
    path
        The root folder. Only the caller names it.
    chunk
        The count of bytes that one read call asks for.
    """

    def __init__(self, path: str, chunk: int = _CHUNK) -> None:
        self._raw_path = path
        self._chunk = chunk

    def __enter__(self) -> Self:
        """Open the root folder for the reads.

        A root folder that is a symbolic link opens: the caller chose it.

        Raises
        ------
        OSError
            A call of the system on the root folder fails. The root
            folder is the caller's, and its fault is not a fact of a
            file.
        """
        raise NotImplementedError

    def __exit__(self, *_: object) -> None:
        """Close the root folder. A later read raises, unless it refuses
        a bad path."""
        raise NotImplementedError

    def read(self, path: str) -> dict[str, Any]:
        """Return the facts of the read of the listed file at `path`.

        A fault of the drive or of the path becomes a fact, and only a
        fault of the program raises.

        Parameters
        ----------
        path
            A listed path, relative to the root folder.

        Returns
        -------
        dict[str, Any]
            The facts as JSON values: `at`, and `refused` or each key of
            the read that has a value.
        """
        raise NotImplementedError

    def _open_file(
        self, path: str, descriptors: list[int]
    ) -> tuple[int, str, int, os.stat_result]:
        """Return a descriptor of the folder of the regular file at
        `path`, the name of the file in it, a descriptor of the file open
        for a read, and its status. Append each descriptor to
        `descriptors`. The caller closes them."""
        raise NotImplementedError

    def _read_content(self, file: int, size: int) -> dict[str, Any]:
        """Return `bytes`, and `crc32` or `error`, of a read of `file` in
        chunks. The read stops when it passes `size` and one chunk."""
        raise NotImplementedError

    def _open_part(
        self, name: str, folder: int, flags: int, descriptors: list[int]
    ) -> tuple[int, os.stat_result]:
        """Return a descriptor of `name` in the folder `folder`, open with
        `flags`, and its status. Refuse a link. Append the descriptor to
        `descriptors`. The caller closes it."""
        raise NotImplementedError


def _now() -> datetime:
    """Return the time of the clock, in UTC."""
    raise NotImplementedError


def _state_of(status: os.stat_result) -> dict[str, int]:
    """Return the size, the times of the last modification and of the
    last change, the device and the inode of `status`."""
    raise NotImplementedError


def _fstat(descriptor: int) -> os.stat_result:
    """Return the status of the open `descriptor`."""
    raise NotImplementedError


def _entry_of(name: str, folder: int) -> dict[str, int] | None:
    """Return the device and the inode of `name` in the folder `folder`,
    with no link followed, or None when the name is gone."""
    raise NotImplementedError


class _Refusal(Exception):
    """The read does not open the file. The message is the fixed text."""


class _Fault(Exception):
    """A call of the system fails: `call` names the `os` function, and
    `error` is its `OSError`."""

    def __init__(self, call: str, error: OSError) -> None:
        super().__init__(call, error)
        self.call = call
        self.error = error


def _with_fault(facts: dict[str, Any], fault: _Fault) -> dict[str, Any]:
    """Return a copy of `facts` with no `crc32`. Add the error of `fault`
    only when `facts` holds no refusal and no error: the first fault of a
    read wins."""
    raise NotImplementedError


def _error_of(call: str, error: OSError, offset: int | None) -> dict[str, Any]:
    """Return `call`, the errno and its text of `error`, and `offset`."""
    raise NotImplementedError


def _close(descriptor: int) -> None:
    """Close `descriptor`."""
    raise NotImplementedError

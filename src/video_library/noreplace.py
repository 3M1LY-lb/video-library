"""A rename that never replaces an existing target.

The rename calls the Linux `renameat2` call with `RENAME_NOREPLACE`, so
the kernel refuses an existing target in the same step as the rename.
"""

import errno
import os
from ctypes import CDLL, get_errno
from pathlib import Path

AT_FDCWD = -100
RENAME_NOREPLACE = 1


def rename(
    old: Path | str,
    new: Path | str,
    old_folder: int = AT_FDCWD,
    new_folder: int = AT_FDCWD,
) -> None:
    """Rename `old` to `new`, and never replace an existing `new`.

    Parameters
    ----------
    old
        The path of the file to rename.
    new
        The path that the file takes.
    old_folder
        The descriptor of the folder that a relative `old` resolves from.
        By default it resolves from the working folder.
    new_folder
        The descriptor of the folder that a relative `new` resolves from.
        By default it resolves from the working folder.

    Raises
    ------
    ValueError
        `old` or `new` holds a NUL, where the call would end the path.
    FileExistsError
        `new` exists.
    OSError
        The rename fails for another reason, such as a filesystem that
        does not support the flag.
    """
    if any('\0' in str(path) for path in (old, new)):
        raise ValueError('path holds a NUL')
    renameat2 = getattr(CDLL(None, use_errno=True), 'renameat2', None)
    if renameat2 is None:
        number = errno.ENOSYS
    elif renameat2(
        old_folder, os.fsencode(old), new_folder, os.fsencode(new),
        RENAME_NOREPLACE,
    ):  # fmt: skip
        number = get_errno()
    else:
        return
    raise OSError(number, os.strerror(number), str(old), None, str(new))

"""A rename that never replaces an existing target.

The rename calls the Linux `renameat2` call with `RENAME_NOREPLACE`, so
the kernel refuses an existing target in the same step as the rename.
"""

from pathlib import Path


def rename(old: Path, new: Path) -> None:
    """Rename `old` to `new`, and never replace an existing `new`.

    Raises
    ------
    FileExistsError
        `new` exists.
    OSError
        The rename fails for another reason, such as a filesystem that
        does not support the flag.
    """
    raise NotImplementedError

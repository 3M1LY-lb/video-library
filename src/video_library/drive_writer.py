"""The changes of a drive in a real run."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from os.path import abspath
from pathlib import Path
from secrets import token_hex

from .drive import Drive
from .files import named
from .journal import Journal
from .noreplace import rename
from .steps import RunStopped

_PROBE_PREFIX = '.video-library-probe-'


class DriveWriter:
    """The object that changes the drive of one real run.

    Parameters
    ----------
    drive
        The open drive of the run.
    journal
        The journal of the run.
    """

    def __init__(self, drive: Drive, journal: Journal) -> None:
        self._drive = drive
        self._journal = journal

    def prove(self) -> None:
        """Prove that a rename under the root refuses to replace a file.

        The proof renames only two scratch files of its own.

        Raises
        ------
        RunStopped
            The rename replaces the file or fails.
        DriveRefusal
            The root is no longer the folder that the run opened.
        JournalError
            The journal is missing or changed since the run read it.
        OSError
            The root takes no scratch file.
        """
        self._drive.check_root()
        with self._drive.hold('.') as held:
            [root] = held.descriptors
            with (
                # A rename that replaces the second file takes the first away.
                self._scratch_file(root, missing_ok=True) as first,
                self._scratch_file(root) as second,
            ):
                failure = _probe_failure(first, second, root)
        if failure:
            raise RunStopped(f'probe failed, nothing changed: {failure}')

    @contextmanager
    def _scratch_file(
        self, root: int, *, missing_ok: bool = False
    ) -> Iterator[str]:
        """Make an empty scratch file in the open root, give its name, and
        remove it after the `with` block. With `missing_ok` the block can
        take the file away."""
        self._journal.check()
        name = f'{_PROBE_PREFIX}{token_hex(8)}'
        path = Path(abspath(self._drive.root), name)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        with named(path):
            os.close(os.open(name, flags, 0o600, dir_fd=root))
        try:
            yield name
        finally:
            try:
                with named(path):
                    os.unlink(name, dir_fd=root)
            except FileNotFoundError:
                if not missing_ok:
                    raise


def _probe_failure(first: str, second: str, root: int) -> str:
    """Return why a rename of `first` onto `second`, both in the open root,
    did not refuse.

    The text is empty when the rename refuses.
    """
    try:
        rename(first, second, root, root)
    except FileExistsError:
        return ''
    except OSError as error:
        cause = f'the rename fails: {error.strerror}'
    else:
        cause = 'the rename replaces an existing file'
    return (
        f'{cause}; a run needs a rename under the root that refuses to '
        'replace a file'
    )

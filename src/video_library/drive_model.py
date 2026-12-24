"""The drive as the steps of a dry run leave it."""

from collections.abc import Iterable

from .drive import Drive, DriveEntry
from .library import Row, folders_of

MOVES = frozenset(('move', 'remove'))
RUN_ACTIONS = frozenset(('move', 'remove', 'create'))
_MADE_FOLDER = DriveEntry(
    is_file=False, is_folder=True, size=0, other_device=False
)
# The model of a dry run holds no content, so a new file has no true size.
_MADE_FILE = DriveEntry(
    is_file=True, is_folder=False, size=0, other_device=False
)


class DriveModel:
    """The paths of a drive as the steps of a dry run leave them.

    The model starts equal to the drive without the `freed` paths. `take`
    and `reverse` change only the model, which gives no root to write to.
    """

    def __init__(
        self, drive: 'Drive | DriveModel', freed: Iterable[str] = ()
    ) -> None:
        self._drive = drive
        self._freed = set(freed)
        self._filled: dict[str, str] = {}
        self._made: dict[str, DriveEntry] = {}

    def entry(self, path: str) -> DriveEntry | None:
        """Return the facts of the file or folder at a path, or None."""
        if path in self._freed:
            return None
        if path in self._made:
            return self._made[path]
        return self._drive.entry(self._place(path))

    def scratch_refusal(self, path: str) -> str:
        """Return why a run must not use a scratch path, or ''."""
        if path in self._freed:
            return ''
        return self._drive.scratch_refusal(path)

    def names(self, folder: str) -> list[str]:
        """Return the name of each entry of a folder that no step frees."""
        return [
            name
            for name in self._drive.names(self._place(folder))
                if f'{folder}/{name}' not in self._freed
        ]  # fmt: skip

    def content(self, path: str, most: int) -> bytes:
        """Return the first `most` bytes of a file."""
        return self._drive.content(self._place(path), most)

    def take(self, row: Row) -> None:
        """Take one step of `apply` in the model."""
        if row.action in RUN_ACTIONS:
            self._made |= dict.fromkeys(folders_of(row.new), _MADE_FOLDER)
            self._freed.discard(row.new)
        if row.action == 'create':
            self._made[row.new] = _MADE_FILE
        if row.action in MOVES:
            self._filled[row.new] = self._place(row.old)
        if row.action in MOVES or row.action == 'rmdir':
            self._freed.add(row.old)

    def reverse(self, row: Row) -> None:
        """Take the reversal of one step in the model."""
        if row.action in MOVES:
            self._filled[row.old] = self._place(row.new)
            self._freed.discard(row.old)
        if row.action != 'rmdir':
            self._freed.add(row.new)

    def _place(self, path: str) -> str:
        """Return the drive path that holds the content of a plan path."""
        return self._filled.get(path, path)

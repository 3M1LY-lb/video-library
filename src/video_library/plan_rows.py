"""The rows of one plan table."""

from .library import Row
from .paths import REMOVED

# The paths that a row of each action takes.
_ROW_RULES = {
    'move': 'an old and a new path',
    'remove': 'an old and a new path',
    'delete': 'an old path and no new path',
    'rmdir': 'an old path and no new path',
    'create': 'a new path and no old path',
    'keep': 'one path as its old and its new path',
}


class PlanRows:
    """The rows of one plan table, by what `apply` does with them."""

    def __init__(self, rows: list[Row]) -> None:
        self._rows = rows

    @property
    def paths(self) -> list[str]:
        """The old path of each row without an open ruling, then the new
        path of each. A row without one of the two gives an empty path."""
        rows = [row for row in self._rows if not row.ruling]
        return [*(row.old for row in rows), *(row.new for row in rows)]

    @property
    def library_paths(self) -> list[str]:
        """The new paths of moved and created files outside `_removed`."""
        return [row.new for row in self.library_rows]

    @property
    def settled(self) -> list[str]:
        """The new paths of the rows that move or create a file outside
        `_removed` and do not hold an open ruling. `apply` holds back a row
        with an open ruling, so its new path is provisional."""
        return [row.new for row in self.library_rows if not row.ruling]

    @property
    def held(self) -> list[str]:
        """The old paths of the rows that move or create a file outside
        `_removed` and hold an open ruling. `apply` holds back such a row,
        so its file stays at the old path."""
        return [row.old for row in self.library_rows if row.ruling]

    @property
    def open_rows(self) -> list[Row]:
        """The rows with an open ruling, which `apply` holds back."""
        return [row for row in self._rows if row.ruling]

    @property
    def library_rows(self) -> list[Row]:
        """The rows that move or create a file outside `_removed`."""
        return [
            row
            for row in self._rows
                if row.action in ('move', 'create')
                and not row.new.startswith(REMOVED)
        ]  # fmt: skip

    @property
    def kept(self) -> list[str]:
        """The paths of the kept files."""
        return [row.new for row in self._rows if row.action == 'keep']


def table_rows(lines: list[str]) -> list[Row]:
    """Return the rows of the lines with exactly four fields."""
    return [
        Row(*fields)
        for line in lines
            if len(fields := line.split('\t')) == len(Row._fields)
    ]  # fmt: skip


def row_rule(action: str) -> str:
    """Return the paths that a row of `action` takes, or the actions when
    `action` is not one."""
    if action in _ROW_RULES:
        return f'{action} takes {_ROW_RULES[action]}'
    return f'the action is one of {", ".join(_ROW_RULES)}'


def well_formed(row: Row) -> bool:
    """Return whether a row pairs its action with the right paths."""
    if row.action in ('move', 'remove'):
        return bool(row.old and row.new)
    if row.action in ('delete', 'rmdir'):
        return bool(row.old) and not row.new
    if row.action == 'create':
        return not row.old and bool(row.new)
    if row.action == 'keep':
        return bool(row.old) and row.old == row.new
    return False

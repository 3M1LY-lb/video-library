"""The plan files: the machine table and the texts for review."""

from media_library.library import Disagreement, Row, Ruling, RulingEntry

__all__ = [
    'Disagreement', 'Row', 'Ruling', 'RulingEntry', 'disagreements_text',
    'plan_table', 'plan_text', 'rulings_text',
]  # fmt: skip


def plan_table(rows: list[Row]) -> str:
    """Return `plan.tsv`: action, old path, new path and ruling per row."""
    raise NotImplementedError


def plan_text(rows: list[Row]) -> str:
    """Return `PLAN.txt`: the rows grouped by new folder."""
    raise NotImplementedError


def rulings_text(entries: list[RulingEntry]) -> str:
    """Return `RULINGS.txt`: each open case with its files."""
    raise NotImplementedError


def disagreements_text(
    found: list[Disagreement], overrides: list[tuple[str, str]]
) -> str:
    """Return `DISAGREEMENTS.txt`: name claims that the streams refute."""
    raise NotImplementedError

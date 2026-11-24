"""The invariants that every plan table keeps."""

from functools import cached_property

from media_library.library import Row
from media_library.listing import Listing

__all__ = ['PlanCheck', 'Row']


class PlanCheck:
    """A plan table, checked against the listing that it plans."""

    def __init__(self, listing: Listing, table: str) -> None:
        self._listing = listing
        self._table = table

    @property
    def problems(self) -> list[str]:
        """Each broken invariant, as one line of text."""
        raise NotImplementedError

    @property
    def _line_problems(self) -> list[str]:
        """Lines of the table without exactly four fields."""
        raise NotImplementedError

    @cached_property
    def _rows(self) -> list[Row]:
        """The rows of the table."""
        raise NotImplementedError

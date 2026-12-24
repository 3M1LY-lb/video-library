"""The library files that stand beside the rows of one plan table."""

from .listing import DriveListing
from .plan_rows import PlanRows


class Standing:
    """The files that stand in the library folders of a plan and have no
    row in its table.

    Parameters
    ----------
    library
        The listed files of the library.
    own
        The rows of the plan table.
    """

    def __init__(self, library: DriveListing, own: PlanRows) -> None:
        self._library = library
        self._own = own

    @property
    def paths(self) -> list[str]:
        raise NotImplementedError

    @property
    def _files(self) -> list[str]:
        raise NotImplementedError

    @property
    def _folders(self) -> set[str]:
        raise NotImplementedError

    @property
    def _row_paths(self) -> set[str]:
        raise NotImplementedError

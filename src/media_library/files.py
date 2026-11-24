"""The files that the tool reads and writes on disk."""

from pathlib import Path


class TextCopies:
    """Copies of the small text files of a drive, at their old paths."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def read(self, path: str) -> str:
        """Return the text of the copy of the file at the old `path`."""
        raise NotImplementedError


class PlanFolder:
    """The output folder of a plan, with its preview tree."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def write(self, files: dict[str, str], preview: dict[str, str]) -> None:
        """Write the plan files and replace the preview tree.

        Raises
        ------
        ValueError
            A path leaves the plan folder.
        """
        raise NotImplementedError

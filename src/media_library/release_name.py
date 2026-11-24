"""The facts that a release name states about its file."""


class ReleaseName:
    """One file or folder name of a release, read for its facts."""

    def __init__(self, name: str) -> None:
        self._name = name

    @property
    def season(self) -> int | None:
        """The season number, or None when the name states none."""
        raise NotImplementedError

    @property
    def episode(self) -> int | None:
        """The episode number, or None when the name states none."""
        raise NotImplementedError

    @property
    def title(self) -> str:
        """The episode title as a dotted name, or an empty name."""
        raise NotImplementedError

    @property
    def crc32(self) -> str:
        """The CRC32 value in the name, in upper case, or an empty text."""
        raise NotImplementedError

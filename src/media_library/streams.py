"""Stream data of the video files, as `mediainfo` reports it."""

from functools import cached_property
from typing import NamedTuple


class Track(NamedTuple):
    language: str
    format: str
    channels: int
    title: str


class StreamTable:
    """The stream rows of a tab-separated table with a header line."""

    def __init__(self, text: str) -> None:
        self._text = text

    def row(self, path: str) -> 'StreamRow | None':
        """Return the stream row of `path`, or None when it has none."""
        raise NotImplementedError


class StreamRow:
    """The streams of one video file."""

    def __init__(self, fields: dict[str, str]) -> None:
        self._fields = fields

    @property
    def container(self) -> str:
        """The container format, empty when `mediainfo` read none."""
        raise NotImplementedError

    @property
    def resolution(self) -> str:
        """The resolution class, such as `1080p`."""
        raise NotImplementedError

    @property
    def video(self) -> str:
        """The video format and its bit depth when that is 10."""
        raise NotImplementedError

    @property
    def hdr(self) -> str:
        """The HDR formats, such as `Dolby Vision, HDR10`."""
        raise NotImplementedError

    @property
    def audio(self) -> str:
        """The distinct audio formats with their channel layouts."""
        raise NotImplementedError

    @property
    def languages(self) -> str:
        """The distinct audio languages, such as `en, ja`."""
        raise NotImplementedError

    @cached_property
    def _tracks(self) -> list[Track]:
        """The audio tracks."""
        raise NotImplementedError

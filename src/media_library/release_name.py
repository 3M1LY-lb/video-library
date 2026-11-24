"""The facts that a release name states about its file."""

import re

from media_library.names import slug

EXTENSION = re.compile(
    r'\.(mkv|mp4|avi|srt|sub|idx|ass|ssa|nfo|txt|jpg|png|md|sfv|xml|sqlite)$',
    re.IGNORECASE,
)
SITE_PREFIX = re.compile(r'^www\.\S+\s+-\s+', re.IGNORECASE)
BRACKETS = re.compile(r'\[[^\]]*\]|\([^)]*\)')
CRC32 = re.compile(r'[\[(]([0-9a-f]{8})[\])]', re.IGNORECASE)
MARKERS = (
    re.compile(r'(?<![a-z0-9])s(\d{1,2})[ ._-]?e(\d{1,3})(?![0-9])', re.I),
    re.compile(r'(?<![a-z0-9])(\d{1,2})x(\d{2,3})(?![0-9])', re.I),
    re.compile(r'[ _]-[ _]()(\d{1,3})(?![0-9a-z])', re.I),
)
TAG_WORDS = (
    r'\d{3,4}[pi]|4k|uhd|blu-?ray|bdrip|brrip|web-?dl|web-?rip|web|hdtv|'
    r'amzn|dsnp|nf|hmax|atvp|x26[45]|h[ .]?26[45]|hevc|avc|hi10p?|'
    r'10[ .-]?bits?|ddp|dd\+?|aac|flac|opus|dts|truehd|atmos|dv|hdr10\+|'
    r'hdr(?:10)?|repack|proper|internal|remastered|imax|extended|multi|'
    r'dual[ ._-]?audio|japanese'
)
TITLE_LEAD = re.compile(r'^[ ._-]+')
TITLE_END = re.compile(
    rf'\||[ _]+-(?:[ _]|$)|(?<![a-z0-9])(?:{TAG_WORDS})(?![a-z])',
    re.IGNORECASE,
)


class ReleaseName:
    """One file or folder name of a release, read for its facts."""

    def __init__(self, name: str) -> None:
        self._name = name

    @property
    def season(self) -> int | None:
        """The season number, or None when the name states none."""
        if self._marker and self._marker.group(1):
            return int(self._marker.group(1))
        return None

    @property
    def episode(self) -> int | None:
        """The episode number, or None when the name states none."""
        if self._marker:
            return int(self._marker.group(2))
        return None

    @property
    def title(self) -> str:
        """The episode title as a dotted name, or an empty name."""
        return slug(self._title_text)

    @property
    def crc32(self) -> str:
        """The CRC32 value in the name, in upper case, or an empty text."""
        found = CRC32.search(self._stem)
        return found.group(1).upper() if found else ''

    @property
    def source(self) -> str:
        """The streaming service and the source kind, such as `NF WEB-DL`."""
        raise NotImplementedError

    @property
    def edition(self) -> str:
        """The edition, such as `Remastered`, or an empty text."""
        raise NotImplementedError

    @property
    def group(self) -> str:
        """The release group, or an empty text."""
        raise NotImplementedError

    @property
    def claims(self) -> dict[str, str]:
        """The stream facts that the name claims, by fact name."""
        raise NotImplementedError

    @property
    def _stem(self) -> str:
        """The name without its file extension."""
        return EXTENSION.sub('', self._name)

    @property
    def _framed(self) -> str:
        """The stem without a site prefix, each bracket group as a bar."""
        bare = SITE_PREFIX.sub('', self._stem)
        return BRACKETS.sub(' | ', bare)

    @property
    def _marker(self) -> re.Match[str] | None:
        """The first season and episode marker of the name."""
        for marker in MARKERS:
            found = marker.search(self._framed)
            if found:
                return found
        return None

    @property
    def _title_text(self) -> str:
        """The text between the episode marker and the first tag."""
        if not self._marker:
            return ''
        following = self._framed[self._marker.end() :]
        text = TITLE_LEAD.sub('', following)
        end = TITLE_END.search(text)
        return text[: end.start()] if end else text

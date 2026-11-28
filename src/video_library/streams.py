"""Stream data of the video files, as `mediainfo` reports it."""

from functools import cached_property
from typing import NamedTuple

HDR_NAMES = {
    'Dolby Vision': 'Dolby Vision',
    'SMPTE ST 2086': 'HDR10',
    'SMPTE ST 2094 App 4': 'HDR10+',
}
FORMAT_NAMES = {'MLP FBA': 'TrueHD'}
LAYOUTS = {1: '1.0', 2: '2.0', 6: '5.1', 8: '7.1'}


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
        return self._rows.get(path)

    @cached_property
    def _rows(self) -> dict[str, 'StreamRow']:
        """The stream row of each path."""
        header, *lines = self._lines
        names = header.split('\t')
        rows = (dict(zip(names, line.split('\t'))) for line in lines)
        return {row['path']: StreamRow(row) for row in rows}

    @property
    def _lines(self) -> list[str]:
        """The lines of the text, each ended by a line feed or by the end
        of the text."""
        *lines, last = self._text.split('\n')
        return [*lines, last] if last else lines


class StreamRow:
    """The streams of one video file."""

    def __init__(self, fields: dict[str, str]) -> None:
        self._fields = fields

    @property
    def container(self) -> str:
        """The container format, empty when `mediainfo` read none."""
        return self._fields['container']

    @property
    def resolution(self) -> str:
        """The resolution class, such as `1080p`."""
        if not self._fields['width']:
            return ''
        width = int(self._fields['width'])
        height = int(self._fields['height'])
        if width >= 3200 or height >= 1700:
            return '2160p'
        if width >= 1700 or height >= 1000:
            return '1080p'
        if width >= 1200 or height >= 700:
            return '720p'
        return f'{height}p'

    @property
    def video(self) -> str:
        """The video format and its bit depth when that is 10."""
        if self._fields['bit_depth'] == '10':
            return f'{self._fields["video_format"]} 10-bit'
        return self._fields['video_format']

    @property
    def hdr(self) -> str:
        """The HDR formats, such as `Dolby Vision, HDR10`."""
        formats = filter(None, self._fields['hdr_format'].split(' / '))
        return ', '.join(HDR_NAMES.get(name, name) for name in formats)

    @property
    def audio(self) -> str:
        """The distinct audio formats with their channel layouts."""
        audio = [_track_audio(track) for track in self._tracks]
        return ', '.join(dict.fromkeys(audio))

    @property
    def languages(self) -> str:
        """The distinct audio languages, such as `en, ja`."""
        codes = [
            track.language.split('-')[0]
            for track in self._tracks
                if track.language
        ]  # fmt: skip
        return ', '.join(dict.fromkeys(codes))

    def disagreements(
        self, claims: dict[str, str]
    ) -> list[tuple[str, str, str]]:
        """Return each claim of a name that these streams contradict.

        Parameters
        ----------
        claims
            The stream facts that a file name claims, by fact name.

        Returns
        -------
        list
            The fact name, the claim, and what the streams hold.
        """
        return [
            (fact, claim, self._held[fact])
            for fact, claim in claims.items()
                if fact in self._held and not self._holds(fact, claim)
        ]  # fmt: skip

    @property
    def _held(self) -> dict[str, str]:
        """What the streams hold for each fact that a name can claim."""
        return {
            'resolution': self.resolution,
            'video': self.video,
            'bit depth': self.video,
            'hdr': self.hdr or 'none',
            'audio': self.audio or 'none',
            'channels': self.audio or 'none',
            'languages': self.languages or 'none',
        }

    def _holds(self, fact: str, claim: str) -> bool:
        """Return whether the streams hold the claim of one fact."""
        if fact == 'resolution':
            return claim == self.resolution
        if fact == 'video':
            return self.video.split(' ')[0] == claim
        if fact == 'bit depth':
            return '10-bit' in self.video
        if fact == 'hdr':
            names = claim.split(', ')
            return all(_hdr_held(name, self._hdr_formats) for name in names)
        if fact == 'audio':
            return set(claim.split(', ')) <= self._formats
        if fact == 'channels':
            return claim in self._layouts
        if claim == 'multi':
            return len(self._codes) >= 2
        return claim in self._codes

    @property
    def _hdr_formats(self) -> list[str]:
        """The HDR format names."""
        return self.hdr.split(', ') if self.hdr else []

    @property
    def _formats(self) -> set[str]:
        """The audio format names."""
        return {FORMAT_NAMES.get(t.format, t.format) for t in self._tracks}

    @property
    def _layouts(self) -> set[str]:
        """The audio channel layouts."""
        return {LAYOUTS.get(track.channels, '') for track in self._tracks}

    @property
    def _codes(self) -> list[str]:
        """The audio language codes."""
        return self.languages.split(', ') if self.languages else []

    @cached_property
    def _tracks(self) -> list[Track]:
        """The audio tracks."""
        cells = filter(None, self._fields['audio'].split(' | '))
        parts = (cell.split(':', 3) for cell in cells)
        return [
            Track(language, name, int(channels), title)
            for language, name, channels, title in parts
        ]


def _hdr_held(name: str, formats: list[str]) -> bool:
    """Return whether the HDR formats hold the claimed HDR format."""
    if name == 'HDR10':
        return any(held.startswith('HDR10') for held in formats)
    return name in formats


def _track_audio(track: Track) -> str:
    """Return the format and the channel layout of one audio track."""
    name = FORMAT_NAMES.get(track.format, track.format)
    layout = LAYOUTS.get(track.channels, f'{track.channels}ch')
    atmos = ' Atmos' if 'atmos' in track.title.lower() else ''
    return f'{name} {layout}{atmos}'

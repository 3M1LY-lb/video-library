"""The facts that a release name states about its file."""

import re
from collections.abc import Iterator
from itertools import pairwise

from .catalog import (
    LANGUAGES,
    LAYOUT_WORDS,
    ROLES,
)
from .names import slug

Claims = tuple[tuple[str, re.Pattern[str]], ...]

EXTENSION = re.compile(
    r'\.(mkv|mp4|m4v|avi|wmv|flv|ts|srt|sub|idx|ass|ssa|smi|nfo|txt|jpg|'
    r'png|md|sfv|xml|sqlite)$',
    re.IGNORECASE,
)
SITE_PREFIX = re.compile(r'^www\.\S+\s+-\s+', re.IGNORECASE)
_BRACKET_MARKS = re.compile(r'[][()]')
_CLOSERS = {'[': ']', '(': ')'}
_SQUARE_CLOSERS = {'[': ']'}
CRC32 = re.compile(r'[\[(]([0-9a-f]{8})[\])]', re.IGNORECASE)
# Each marker has three groups: the season, the episode, and the later
# episodes of a range. An empty group holds the place of a fact that the
# form does not state. A version mark, such as `v2`, can follow a range
# and stays outside the marker.
MARKERS = (
    re.compile(
        r'(?<![a-z0-9])s(\d{1,2})[ ._-]?e(\d{1,4})'
        r'(?:(-e?\d{2,4}|(?:e\d{2,4})+)(?=(?:v\d)?(?![a-z0-9])))?(?![0-9])',
        re.IGNORECASE,
    ),
    re.compile(r'(?<![a-z0-9])(\d{1,2})x(\d{2,3})()(?![0-9])', re.IGNORECASE),
    re.compile(r'[ _]-[ _]()(\d{1,3})()(?![0-9a-z])', re.IGNORECASE),
)
# A season word without an episode, such as `S05`, `Season 5` or the first
# word of `S01-S05`.
_SEASON_WORD = re.compile(
    r'(?<![a-z0-9])(?:s|seasons?[ ._-]?)([0-9]{1,2})(?![a-z0-9])',
    re.IGNORECASE,
)
# The separators and the open bracket before a season word.
_BEFORE_END = re.compile(r'[\[( ._-]+$')
DIGITS = re.compile(r'\d+')
TAG_WORDS = (
    r'\d{3,4}[pi]|4k|uhd|blu-?ray|bdrip|brrip|web-?dl|web-?rip|web|hdtv|'
    r'amzn|dsnp|nf|hmax|atvp|x26[45]|h[ .]?26[45]|hevc|avc|hi10p?|'
    r'10[ .-]?bits?|ddp|dd\+?|aac|flac|opus|dts|truehd|atmos|dv|hdr10\+|'
    r'hdr(?:10)?|repack|proper|internal|remastered|imax|extended|multi|'
    r'dvd-?rip|dvd-?scr|ntsc|xvid|'
    r'dual[ ._-]?audio|japanese'
)
# A site tag is a bracket text that ends in a dot and 2 or 3 letters, as a
# web address does.
SITES = re.compile(r'\.[a-z]{2,3}$', re.IGNORECASE)
EDGE = r'(?<![a-z0-9])'
# iT and Amazon count only directly before a web kind, because both are
# also title words. `MA` after `DTS-`, or after `HD` and a separator, is
# part of an audio tag, such as `DTS-HD.MA`.
SERVICE = re.compile(
    rf'{EDGE}(?<!hd[ .])(amzn|dsnp|nf|hmax|atvp|pmtp|yt|(?<!hd-)(?<!dts-)ma|'
    r'(?:(?-i:iT)|amazon)(?=[ ._-]web(?:-?dl|-?rip)?(?![a-z])))'
    r'(?![a-z0-9])',
    re.IGNORECASE,
)
SERVICE_NAMES = {'amazon': 'AMZN', 'it': 'iT'}
KIND = re.compile(
    rf'{EDGE}(?:(?P<BDRip>bdrip)|(?P<BRRip>brrip)|(?P<WEBDL>web[ ._-]?dl)|'
    r'(?P<WEBRip>web[ ._-]?rip)|(?P<BluRay>blu-?ray|bd)|(?P<WEB>web)|'
    r'(?P<HDTV>hdtv)|(?P<DVDRip>dvd-?rip)|(?P<DVDScr>dvd-?scr))(?![a-z])',
    re.IGNORECASE,
)
KIND_NAMES = {'WEBDL': 'WEB-DL'}
# A lone DVD is also a title word, so it gives the source only after the
# first tag word or alone in brackets. A DVD after `HD-` or `HD.` is part
# of the medium HD DVD.
DVD = re.compile(rf'{EDGE}(?<!hd[.-])dvd(?![a-z0-9])', re.IGNORECASE)
LONE_DVD = re.compile(r'\[dvd\]|\(dvd\)', re.IGNORECASE)
EDITION = re.compile(
    rf'{EDGE}(imax|remastered|extended|unrated|uncut|theatrical|criterion)'
    r'(?![a-z])',
    re.IGNORECASE,
)
EDITION_NAMES = {'imax': 'IMAX'}
LEADING_GROUP = re.compile(r'^\[([^\]]+)\]')
# 1 word in square brackets directly after the episode marker.
MARKER_GROUP = re.compile(r'^[ ._-]*\[[^][ ._]+\]')
TRAILING_GROUP = re.compile(r'-([a-z0-9]+(?:\.[a-z0-9]+)*)$', re.IGNORECASE)
# A group can also follow a dot after a codec, a channel pair, or both, at
# the end of the name, such as `x264.5.1.GRP`. This form goes first, because
# the hyphen of a tag word, such as `WEB-DL`, can lead the other form.
DOT_GROUP = re.compile(
    rf'(?:{EDGE}(?:x26[45]|h[ .]?26[45]|hevc|avc|xvid)(?:\.[257]\.[01])?|'
    rf'{EDGE}(?<![0-9]\.)[257]\.[01])\.([a-z0-9]+)$',
    re.IGNORECASE,
)
ROLE_WORDS = '|'.join(map(re.escape, sorted(ROLES)))
# A language word, a subtitle role word, the word `sample`, `DVD`, or a part
# word after a codec and a dot, such as `ENG`, `forced` or `CD1`, is no group.
NOT_DOT_GROUP = re.compile(
    rf'{"|".join(LANGUAGES)}|{ROLE_WORDS}|sample|'
    r'dvd[0-9]*|(?:cd|p(?:ar)?t|dis[ck])[0-9]+',
    re.IGNORECASE,
)
NOT_GROUP = re.compile(
    rf'{EDGE}(?:{TAG_WORDS}|dl|rip|hd|ma|e?ac3)(?![a-z])', re.IGNORECASE
)
# The 3D format words, such as `hsbs` and `hou`, are never a group.
# TAG_WORDS and NOT_GROUP leave them out: a 3D word can stand in a title,
# and NOT_GROUP leads a channel pair.
TAG_3D = re.compile(
    rf'{EDGE}(?:3d|hou|{"|".join(LAYOUT_WORDS)})(?![a-z])', re.IGNORECASE
)
NUMBERS = re.compile(r'[0-9.]*')
LINE_END = re.compile(r'[ ._-]+$')
LETTER = re.compile(r'[a-z]', re.IGNORECASE)
RESOLUTION = re.compile(r'(?<![0-9])(\d{3,4})[pi](?![a-z])', re.IGNORECASE)
FRAME_SIZE = re.compile(r'(?<![0-9])\d{3,4}x(\d{3,4})(?![0-9])')
ULTRA_HD = re.compile(rf'{EDGE}(4k|uhd)(?![a-z])', re.IGNORECASE)
VIDEO = re.compile(
    rf'{EDGE}(?:(?P<AVC>x264|h[ .]?264|avc)|(?P<HEVC>x265|h[ .]?265|hevc))'
    r'(?![0-9])',
    re.IGNORECASE,
)
TEN_BIT = re.compile(
    rf'{EDGE}(10[ .-]?bits?|hi10p?)(?![a-z0-9])', re.IGNORECASE
)
HDR_CLAIMS = (
    (
        'Dolby Vision',
        re.compile(rf'{EDGE}(dv|dolby[ .]?vision)(?![a-z])', re.IGNORECASE),
    ),
    ('HDR10+', re.compile(r'hdr10\+|hdr10plus', re.IGNORECASE)),
    ('HDR10', re.compile(rf'{EDGE}hdr(10)?(?![0-9+a-z])', re.IGNORECASE)),
)
AUDIO_CLAIMS = (
    (
        'E-AC-3',
        re.compile(rf'{EDGE}(ddp|dd\+|e-?ac-?3)(?![a-z])', re.IGNORECASE),
    ),
    (
        'AC-3',
        re.compile(
            rf'{EDGE}(dd(?![a-z+])|(?<!e-)ac-?3(?![a-z]))', re.IGNORECASE
        ),
    ),
    ('AAC', re.compile(rf'{EDGE}aac(?![a-z])', re.IGNORECASE)),
    ('FLAC', re.compile(rf'{EDGE}flac(?![a-z])', re.IGNORECASE)),
    ('Opus', re.compile(rf'{EDGE}opus(?![a-z])', re.IGNORECASE)),
    ('DTS', re.compile(rf'{EDGE}dts(?![a-z])', re.IGNORECASE)),
    ('TrueHD', re.compile(rf'{EDGE}truehd(?![a-z])', re.IGNORECASE)),
)
LANGUAGE_CLAIMS = (
    (
        'multi',
        re.compile(rf'{EDGE}(dual[ ._-]?audio|multi)(?![a-z])', re.IGNORECASE),
    ),
    ('ja', re.compile(rf'{EDGE}japanese(?![a-z])', re.IGNORECASE)),
)
TITLE_LEAD = re.compile(r'^[ ._-]+')
TAG = re.compile(rf'(?<![a-z0-9])(?:{TAG_WORDS})(?![a-z])', re.IGNORECASE)
TITLE_END = re.compile(rf'\||[ _]+-(?:[ _]|$)|{TAG.pattern}', re.IGNORECASE)
# Lead words beyond the other patterns: PMTP and YT, which SERVICE refuses
# when a digit follows, such as `PMTP2.0`.
EXTRA_LEAD = re.compile(rf'{EDGE}(?:pmtp|yt)(?![a-z])', re.IGNORECASE)
# A channel pair claims channels only after a lead word: a release word that
# one of these patterns knows. NOT_GROUP holds the tag words and the parts of
# a split release word, such as `DL`. A number in a title, such as the order
# tag `7.1` or the title part `2.0`, has the same form.
CHANNEL_LEADS = (
    NOT_GROUP,
    SERVICE,
    KIND,
    EDITION,
    RESOLUTION,
    FRAME_SIZE,
    ULTRA_HD,
    VIDEO,
    TEN_BIT,
    *(pattern for _, pattern in HDR_CLAIMS + AUDIO_CLAIMS + LANGUAGE_CLAIMS),
    EXTRA_LEAD,
)
CHANNEL_LEAD = re.compile(
    '|'.join(pattern.pattern for pattern in CHANNEL_LEADS), re.IGNORECASE
)
# The release words of `other_words`: each lead word, a DVD alone in
# brackets, and `remux`, which claims no channels.
RELEASE_WORD = re.compile(
    rf'{CHANNEL_LEAD.pattern}|{LONE_DVD.pattern}|{EDGE}remux(?![a-z])',
    re.IGNORECASE,
)
PAIR = r'([257])[ .]([01])(?![0-9])'
# A pair after a digit, or after a digit and a dot, is the tail of a longer
# number, such as `1.5.1`.
CHANNELS = re.compile(rf'(?<![0-9])(?<![0-9]\.){PAIR}')
# A pair directly after a whole codec word, such as `x264.5.1`, counts only
# when CHANNELS finds no pair.
CODEC_CHANNELS = re.compile(
    rf'{EDGE}(?:x26[45]|h[ .]?26[45])[ .]{PAIR}', re.IGNORECASE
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
    def episode_count(self) -> int:
        """The number of episodes that the name states, 1 without a range."""
        if not self._is_range:
            return 1
        return len(self._numbers)

    @property
    def show_names(self) -> list[str]:
        """Each text that can name the show: the whole name, then the words
        before each season word, the longest first. A season word is `S05`,
        `Season 5` or a marker such as `S05E01`."""
        heads = (
            _BEFORE_END.sub('', self._name[:start])
            for start in self._season_starts
        )
        return [self._name, *filter(None, heads)]

    @property
    def _season_starts(self) -> list[int]:
        """The place of each season word, the last first."""
        return sorted(
            (
                match.start()
                for marker in (_SEASON_WORD, *MARKERS)
                for match in marker.finditer(self._name)
                    if match.group(1)
            ),
            reverse=True,
        )  # fmt: skip

    @property
    def title(self) -> str:
        """The episode title as a dotted name, or an empty name."""
        return slug(self._title_text)

    def title_after(self, words: str) -> str:
        """Return the episode title that follows `words`.

        Parameters
        ----------
        words
            Dotted words, such as a rule label.

        Returns
        -------
        str
            The title after `words` as a dotted name, when `words` follow
            the episode marker directly, in any letter case and with any
            separator. Otherwise an empty name.
        """
        joined = '[ ._-]+'.join(re.escape(word) for word in words.split('.'))
        found = re.match(
            rf'{joined}(?![a-z0-9])', self._following, re.IGNORECASE
        )
        if not found:
            return ''
        rest = self._following[found.end() :]
        return slug(_title_of(rest))

    @property
    def crc32(self) -> str:
        """The CRC32 value in the name, in upper case, or an empty text."""
        found = CRC32.search(self._stem)
        return found.group(1).upper() if found else ''

    @property
    def source(self) -> str:
        """The streaming service and the source kind, such as `NF WEB-DL`."""
        return ' '.join(filter(None, (self._service, self._kind)))

    @property
    def edition(self) -> str:
        """The edition, such as `Remastered`, or an empty text."""
        words = (word.lower() for word in EDITION.findall(self._tag_text))
        names = (EDITION_NAMES.get(word, word.title()) for word in words)
        return ', '.join(dict.fromkeys(names))

    @property
    def group(self) -> str:
        """The release group, or an empty text."""
        leading = LEADING_GROUP.match(self._bare)
        if leading and _group_like(leading.group(1)):
            return leading.group(1)
        bracketed = [
            text
            for text in _bracket_texts(self._bare)
                if _group_like(text)
        ]  # fmt: skip
        if bracketed:
            return bracketed[-1]
        if not self._group_match or _tags_only(self._group_match.group(1)):
            return ''
        tagged = TAG.search(self._core[: self._group_match.start(1)])
        return self._group_match.group(1) if tagged else ''

    @property
    def claims(self) -> dict[str, str]:
        """The stream facts that the name claims, by fact name."""
        text = self._tag_text
        claims = (
            ('resolution', _resolution(text)),
            ('video', _named_match(VIDEO, text)),
            ('bit depth', '10-bit' if TEN_BIT.search(text) else ''),
            ('hdr', _named_list(HDR_CLAIMS, text)),
            ('audio', _named_list(AUDIO_CLAIMS, text)),
            ('channels', _channels(text)),
            ('languages', _first_name(LANGUAGE_CLAIMS, text)),
        )
        return {key: value for key, value in claims if value}

    @property
    def other_words(self) -> str:
        """The text after the episode marker without the CRC32 value, the
        group after a hyphen or a dot at its end, and its release words, or
        an empty text without a marker. From the first word of `RELEASE_WORD`
        on, the text leaves out each release word and each channel pair. The
        word of `MARKER_GROUP` is the group only before such a word. Each
        other word in square brackets stays."""
        text = CRC32.sub(' ', self._marked_text)
        if lead := RELEASE_WORD.search(text):
            rest = text[lead.start() :]
            for pattern in (RELEASE_WORD, DVD, CHANNELS):
                rest = pattern.sub(' ', rest)
            text = MARKER_GROUP.sub(' ', text[: lead.start()]) + rest
        group = rf'[-.]{re.escape(self.group)}[ ._-]*$'
        return re.sub(group, '', text)

    @property
    def start_words(self) -> str:
        """The text before the episode marker, or an empty text without a
        marker."""
        if not self._marker:
            return ''
        return self._bare.partition(self._marker_text)[0]

    @property
    def _marked_text(self) -> str:
        """The text after the episode marker with its bracket groups, or an
        empty text."""
        if not self._marker:
            return ''
        return self._bare.partition(self._marker_text)[2]

    @property
    def _marker_text(self) -> str:
        """The text of the episode marker of a name that holds one."""
        return self._framed[self._marker.start() : self._marker_end]

    @property
    def _stem(self) -> str:
        """The name without its file extension."""
        return EXTENSION.sub('', self._name)

    @property
    def _bare(self) -> str:
        """The stem without a site prefix."""
        return SITE_PREFIX.sub('', self._stem)

    @property
    def _framed(self) -> str:
        """The stem without a site prefix, each bracket group as a bar."""
        return _replace_brackets(self._bare, ' | ')

    @property
    def _group_match(self) -> re.Match[str] | None:
        """The group of the core after a codec or a channel pair and a dot,
        or else after a hyphen. The word after the dot is no group in an
        episode without a title, or as a language word, a role word,
        `sample`, `DVD` or a part word."""
        if not self._dot_group:
            return self._trailing
        if self._marker and not self._title_text:
            return None
        if NOT_DOT_GROUP.fullmatch(self._dot_group.group(1)):
            return None
        return self._dot_group

    @property
    def _dot_group(self) -> re.Match[str] | None:
        """The word of the core after a codec or a channel pair and a
        dot."""
        return DOT_GROUP.search(self._core)

    @property
    def _trailing(self) -> re.Match[str] | None:
        """The trailing group of the core after a hyphen, with the hyphen."""
        return TRAILING_GROUP.search(self._core)

    @property
    def _core(self) -> str:
        """The stem without a site prefix, its bracket groups and its
        trailing separators."""
        return LINE_END.sub('', _replace_brackets(self._bare, ''))

    @property
    def _marker(self) -> re.Match[str] | None:
        """The first season and episode marker of the name."""
        for marker in MARKERS:
            found = marker.search(self._framed)
            if found:
                return found
        return None

    @property
    def _is_range(self) -> bool:
        """Whether the marker holds 2 or more episode numbers, each the
        number before it plus 1."""
        if not self._marker or not self._marker.group(3):
            return False
        return all(
            later == earlier + 1 for earlier, later in pairwise(self._numbers)
        )

    @property
    def _numbers(self) -> list[int]:
        """The episode numbers of the marker, in the order of the name."""
        return [
            int(number)
            for number in DIGITS.findall(
                self._framed, self._marker.start(2), self._marker.end()
            )
        ]

    @property
    def _service(self) -> str:
        """The streaming service of the name, or an empty text."""
        found = SERVICE.search(self._tag_text)
        tag = found.group(1) if found else ''
        return SERVICE_NAMES.get(tag.lower(), tag.upper())

    @property
    def _kind(self) -> str:
        """The source kind, such as `WEB-DL`, or an empty text."""
        if self._kind_match:
            return KIND_NAMES.get(
                self._kind_match.lastgroup, self._kind_match.lastgroup
            )
        return 'DVD' if self._lone_dvd else ''

    @property
    def _kind_match(self) -> re.Match[str] | None:
        """The first source kind word of the tag text."""
        return KIND.search(self._tag_text)

    @property
    def _lone_dvd(self) -> bool:
        """Whether the name gives DVD as its kind: alone in brackets, or
        after the first tag word."""
        return bool(LONE_DVD.search(self._tag_text)) or self._dvd_after_tag

    @property
    def _dvd_after_tag(self) -> bool:
        """Whether a lone DVD follows the first tag word."""
        if not self._first_tag:
            return False
        return DVD.search(self._tag_text, self._first_tag.end()) is not None

    @property
    def _first_tag(self) -> re.Match[str] | None:
        """The first tag word of the tag text."""
        return TAG.search(self._tag_text)

    @property
    def _tag_text(self) -> str:
        """The stem without its site prefix and its episode title."""
        if not self._title_text:
            return self._bare
        return self._bare.replace(self._title_text, ' | ', 1)

    @property
    def _title_text(self) -> str:
        """The text between the episode marker and the first tag."""
        return _title_of(self._following)

    @property
    def _following(self) -> str:
        """The text after the episode marker and its separators, or an
        empty text."""
        if not self._marker:
            return ''
        return TITLE_LEAD.sub('', self._framed[self._marker_end :])

    @property
    def _marker_end(self) -> int:
        """The end of the episode marker, with a range only when it counts."""
        return self._marker.end(3 if self._is_range else 2)


def _title_of(text: str) -> str:
    """Return the text before the first tag of `text`, without the
    separators that lead it."""
    bare = TITLE_LEAD.sub('', text)
    end = TITLE_END.search(bare)
    return bare[: end.start()] if end else bare


def _group_like(text: str) -> bool:
    """Return whether a bracket text reads as a release group name."""
    return bool(LETTER.search(text)) and not (
        SITES.search(text)
        or CRC32.fullmatch(f'[{text}]')
        or DVD.fullmatch(text)
        or TITLE_END.search(text)
        or TAG_3D.search(text)
    )


def _bracket_texts(text: str) -> list[str]:
    """Return the text inside each `[` group of `text`, as
    `_bracket_spans` reads the groups of `[` alone."""
    return [
        text[start + 1 : stop - 1]
        for start, stop in _bracket_spans(text, _SQUARE_CLOSERS)
    ]


def _tags_only(text: str) -> bool:
    """Return whether the text holds only stream tags, 3D words and
    numbers."""
    rest = NOT_GROUP.sub('', TAG_3D.sub('', text))
    return bool(NUMBERS.fullmatch(rest))


def _resolution(text: str) -> str:
    """Return the resolution class that the text claims."""
    for pattern in (RESOLUTION, FRAME_SIZE):
        found = pattern.search(text)
        if found:
            return f'{found.group(1)}p'
    return '2160p' if ULTRA_HD.search(text) else ''


def _named_match(pattern: re.Pattern[str], text: str) -> str:
    """Return the group name of the first match of `pattern`."""
    found = pattern.search(text)
    return found.lastgroup or '' if found else ''


def _named_list(claims: Claims, text: str) -> str:
    """Return the names of the claims whose pattern matches the text."""
    return ', '.join(name for name, pattern in claims if pattern.search(text))


def _first_name(claims: Claims, text: str) -> str:
    """Return the name of the first claim whose pattern matches the text."""
    return next((name for name, pattern in claims if pattern.search(text)), '')


def _channels(text: str) -> str:
    """Return the channel pair that `text` claims, such as `5.1`, or ''."""
    found = _lead_pair(text) or CODEC_CHANNELS.search(text)
    return '.'.join(found.groups()) if found else ''


def _replace_brackets(text: str, mark: str) -> str:
    """Return `text` with each bracket group of `_bracket_spans` replaced
    by `mark`."""
    pieces: list[str] = []
    end = 0
    for start, stop in _bracket_spans(text, _CLOSERS):
        pieces += [text[end:start], mark]
        end = stop
    return ''.join(pieces) + text[end:]


def _bracket_spans(
    text: str, closers: dict[str, str]
) -> Iterator[tuple[int, int]]:
    """Yield the start and the end of each bracket group of `text` in 1
    pass. A group runs from the first opener of `closers` that its closer
    follows to the first closer of its kind."""
    last_closers = {
        opener: text.rfind(closer) for opener, closer in closers.items()
    }
    awaited = ''
    start = 0
    for bracket in _BRACKET_MARKS.finditer(text):
        char, index = bracket[0], bracket.start()
        if not awaited and index < last_closers.get(char, -1):
            start, awaited = index, closers[char]
        elif char == awaited:
            yield start, index + 1
            awaited = ''


def _lead_pair(text: str) -> re.Match[str] | None:
    """Return the first channel pair from the first lead word on."""
    lead = CHANNEL_LEAD.search(text)
    return CHANNELS.search(text, lead.start()) if lead else None

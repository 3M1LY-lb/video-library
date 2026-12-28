"""Where one file of the drive goes, and the facts its name states."""

import re
from collections.abc import Iterable, Sequence
from functools import cached_property
from itertools import accumulate
from typing import NamedTuple, Protocol
from unicodedata import normalize

from .catalog import LANGUAGE_CODE, LANGUAGES, REGIONS, ROLES, Rule
from .controls import escaped
from .copy_label import COPY_WORD
from .episode_name import CODE, EpisodeName, episode_words
from .kodi import PART_WORDS, STACK_EXPRESSIONS
from .names import NAME, is_dot_name, padded, slug
from .parts import PartMark, PartName
from .paths import (
    SHOW_NFO,
    VIDEOS,
    Layout,
    LibraryPath,
    SubtitlePath,
    collections_of,
    read_path,
    single_film_folders,
)
from .release_name import ReleaseName

SUBTITLES = frozenset(('srt', 'ass', 'ssa', 'sub', 'idx', 'smi'))
# The subtitle extensions of a text format other than ASS and SSA.
TEXT_SUBTITLES = frozenset(('srt', 'sub', 'smi'))
IMAGES = frozenset(('jpg', 'png'))
# Kodi also reads an actor image with the extension `tbn`.
ACTOR_IMAGES = IMAGES | {'tbn'}
ALWAYS_REMOVED = frozenset(('nfo', 'sfv'))
ADVERT_KINDS = frozenset(('txt', *IMAGES))
# An advert file names a web address: `www.` that does not follow a
# letter or a digit of any script.
ADVERT = re.compile(r'(?<![^\W_])www\.', re.IGNORECASE)
ARTWORK_WORDS = 'poster|fanart|banner|clearlogo|landscape|thumb'
# The word of a further fanart image, such as `fanart1`.
FURTHER_FANART = 'fanart[0-9]+'
ARTWORK = re.compile(rf'-({ARTWORK_WORDS}|{FURTHER_FANART})$')
# The end of an image name after the stem of its video. A thumb of an
# episode takes `-thumb` in any case.
_ARTWORK_END = re.compile(rf'{ARTWORK.pattern}|(?i:-thumb)$')
# The words of `_ARTWORK_END` that no image tail holds (`_TAG_WORD`).
_NO_TAIL = re.compile(rf'-(?:{ARTWORK_WORDS})$')
# A show image or a season image in a name that Kodi reads, in any case:
# `<word>` or `folder`, `season<number>-<word>`, `season-all-<word>` or
# `season-specials-<word>`. Kodi maps `folder.<ext>` without a prefix to a
# thumb, a poster or a banner, so a season image does not take `folder`.
SHOW_ARTWORK = re.compile(
    r'(?:season(?:(?P<number>[0-9]+)|-(?P<group>all|specials))-(?!folder))?'
    rf'(?P<word>{ARTWORK_WORDS}|{FURTHER_FANART}|folder)',
    re.IGNORECASE | re.ASCII,
)
# A role word can hold a dot, such as `singalong.sdh`, so the pattern
# escapes each word.
_ROLE_WORDS = '|'.join(map(re.escape, ROLES))
ROLE_TAG = rf'(?:\.(?:{_ROLE_WORDS}))'
# The role words that an old subtitle name gives after a hyphen or a
# space.
_OLD_ROLES = frozenset(('forced', 'sdh'))
# A role tag of an old subtitle name: a role after a dot, or a role of
# `_OLD_ROLES` after a hyphen.
OLD_ROLE_TAG = rf'(?:{ROLE_TAG}|-(?:{"|".join(_OLD_ROLES)}))'
REGION_TAG = rf'(?:\.(?:{"|".join(REGIONS)}))'
NUMBER_TAG = r'(?:\.(?:[2-9]|[1-9][0-9]))'
# A code tag of a subtitle name: a code of two or three letters after a
# dot that is not a role.
_CODE_TAG = rf'(?:(?!{ROLE_TAG}(?:\.|$))\.{LANGUAGE_CODE})'
SUBTITLE_LANGUAGE = re.compile(
    r'(?:^\d+_|\.)([a-z]+)$', re.IGNORECASE | re.ASCII
)
# A language name alone, then a role after a hyphen, or sdh after a space.
LANGUAGE_NAME = re.compile(
    rf'({"|".join(LANGUAGES)})(?:(?:-| (?=sdh))({"|".join(_OLD_ROLES)}))?',
    re.IGNORECASE | re.ASCII,
)
# A language name, then a role after a dot, in a subtitle folder. The
# number of a track can lead it, such as in `2_English.sdh`.
_FOLDER_NAME = re.compile(
    rf'(?:\d+_)?({"|".join(LANGUAGES)})\.({_ROLE_WORDS})',
    re.IGNORECASE | re.ASCII,
)
LANGUAGE_TAG = rf'(?:[._](?:{"|".join(LANGUAGES)}))'
_REGION_NUMBER = rf'(?P<region>{REGION_TAG})?(?P<number>{NUMBER_TAG})?'
TRAILING_TAGS = rf'{_REGION_NUMBER}(?P<role>{OLD_ROLE_TAG})?'
# The forms of the tags that follow the video stem in a subtitle name, in
# the order that they apply. The first form is a language word, then an
# optional region, number and role. The second form is a role, then a
# language word and an optional region and number. The third form is a
# short word that is not a role, then the tags of the first form with a
# region or a role among them. The fourth form is a number alone, and the
# fifth form is a role alone. An underscore can also lead a language word,
# and a hyphen can also lead `forced` or `sdh`.
SUBTITLE_TAG_FORMS = (
    re.compile(
        rf'(?P<language>{LANGUAGE_TAG}){TRAILING_TAGS}',
        re.IGNORECASE | re.ASCII,
    ),
    re.compile(
        rf'(?P<role>{OLD_ROLE_TAG})(?P<language>{LANGUAGE_TAG})'
        rf'{_REGION_NUMBER}',
        re.IGNORECASE | re.ASCII,
    ),
    re.compile(
        rf'(?!{ROLE_TAG}(?:[.-]|$))(?P<code>\.{LANGUAGE_CODE})'
        rf'(?={REGION_TAG}|{NUMBER_TAG}?{OLD_ROLE_TAG}){TRAILING_TAGS}',
        re.IGNORECASE | re.ASCII,
    ),
    re.compile(rf'(?P<number>{NUMBER_TAG})'),
    re.compile(rf'(?P<role>{OLD_ROLE_TAG})', re.IGNORECASE | re.ASCII),
)
# The end of a subtitle stem that does not start with the video stem: a
# language word and a region or a role after it, or a role and a language
# word after it. No other role stands before these tags.
LATE_TAGS = re.compile(
    ''.join(rf'(?<![.-]{re.escape(role)})' for role in sorted(ROLES))
    + rf'(?:{LANGUAGE_TAG}(?!{NUMBER_TAG}?\Z)'
    rf'{REGION_TAG}?{NUMBER_TAG}?{OLD_ROLE_TAG}?'
    rf'|{OLD_ROLE_TAG}{LANGUAGE_TAG}{REGION_TAG}?{NUMBER_TAG}?)\Z',
    re.IGNORECASE | re.ASCII,
)
# The tags of a subtitle name that the tool writes: a language that is not
# a role, then a number, or an optional region and an optional role; or a
# number alone; or no tag. A label, a region or a role, takes the place of
# a number.
TOOL_TAGS = re.compile(
    rf'{_CODE_TAG}'
    rf'(?:{REGION_TAG}?{ROLE_TAG}?|{NUMBER_TAG})'
    rf'|{NUMBER_TAG}?'
)
# The tail of an image name after the stem of its video, in lower case:
# words of ASCII letters and digits, each after one `.`, `-` or `_`. A
# `/` fails it, so the tail stays in the file name.
_IMAGE_TAIL = re.compile(r'(?:[._-][a-z0-9]+)*')
# A word of an image tail, after a dot, that keeps the image off the
# route of its video: a tag that the tool reads (a number, a region, a
# role, a language, or a copy label), `sample`, which `check` refuses in
# a new path, or an artwork word.
_TAG_WORD = re.compile(
    rf'{NUMBER_TAG}|{REGION_TAG}|{ROLE_TAG}'
    rf'|\.(?:{"|".join(LANGUAGES)}|{COPY_WORD}|sample|{ARTWORK_WORDS})'
)
# The stack expressions of Kodi that read a part word, such as `cd2`.
_PART_STACKS = STACK_EXPRESSIONS[:2]
# The part word of a film label with its number or letter, as
# `_PART_STACKS` reads it. A letter `a` to `d` counts only where it ends a
# word, because `pt.br` names a language and `dvd.commentary` an edition. The
# `3` of a 3D part, as in `pt.3d.hsbs`, does not count.
PART_LABEL = re.compile(rf'{PART_WORDS}\.?(?:(?!3d\.)[0-9]|[a-d](?![a-z0-9]))')
# The tags of a subtitle name with a number beside a label, a region or a
# role. A label takes the place of a number, so `check` refuses such a
# settled name.
LABEL_NUMBER_TAGS = re.compile(
    rf'(?P<language>{_CODE_TAG})'
    rf'(?={REGION_TAG}|{NUMBER_TAG}{ROLE_TAG})'
    rf'(?P<region>{REGION_TAG}?){NUMBER_TAG}(?P<role>{ROLE_TAG}?)'
)
SUBTITLE_TRACK = re.compile(r'(\d+)_')
FACT_NAMES = ('source', 'edition', 'group')
# The way out of a stop at a file that is no video.
_ACTION_RULE = '; give it an action rule above each rule that fits it'


class Placement:
    """One listed file, read with the catalog rule that matches it."""

    def __init__(
        self,
        path: str,
        rule: Rule | None,
        video_stem: str = '',
        movie_nfo: bool = False,
        listed_videos: frozenset[str] = frozenset(),
        ass_script: bool = False,
        new_video_stem: str = '',
    ) -> None:
        self._path = path
        self._rule = rule
        self._video_stem = video_stem
        self._movie_nfo = movie_nfo
        self._listed_videos = listed_videos
        self._ass_script = ass_script
        self._new_video_stem = new_video_stem

    @property
    def kind(self) -> str:
        """What the file is: `episode`, `extra`, `movie`, `other`, `file`,
        `subtitle`, `nfo`, `tvshow`, `collection_readme`,
        `folder_readme`, `thumb`, `artwork`, `image`, `extra_file`,
        `readme`, `remove`, `delete`, `keep`, or `unplanned`."""
        rule = self._rule
        if rule and rule.action:
            return rule.action
        if rule and rule.readme:
            return 'readme'
        if self._movie_nfo:
            return self._nfo_kind
        if self._collection_readme:
            return 'collection_readme'
        if self._folder_readme:
            return 'folder_readme'
        if self._removed:
            return 'remove'
        if self.extension in SUBTITLES:
            return 'subtitle'
        if self._extra_file:
            return 'extra_file'
        if self._episode_thumb or self._late_thumb:
            return 'thumb'
        if self._artwork:
            return 'artwork'
        if self.follows_video:
            return 'image'
        if self.extension in VIDEOS and rule:
            return self._video_kind
        if self._other_file:
            return 'file'
        if not rule and self._library_nomedia:
            return 'keep'
        # An `INFO.yaml` file can hold entries that its new file drops.
        if rule and rule.rest and self._file_name.lower() != 'info.yaml':
            return rule.rest
        return 'unplanned'

    @property
    def season(self) -> int | None:
        """The season number, or None."""
        if self._rule and self._rule.season is not None:
            return self._rule.season
        if 'season' in self._pattern_groups:
            return int(self._pattern_groups['season'])
        return self._name.season

    @property
    def episode(self) -> int | None:
        """The episode number, or None."""
        if self._base_episode is None:
            return None
        offset = self._rule.episode_offset if self._rule else 0
        return self._base_episode + offset

    @property
    def episode_count(self) -> int:
        """The number of episode codes that the file takes: the count of the
        rule, else 1 for a video that the plan places as an episode, and the
        count of the old name for each other file."""
        if self._rule and self._rule.episode_count is not None:
            return self._rule.episode_count
        return 1 if self.kind == 'episode' else self._name.episode_count

    @property
    def old_codes(self) -> list[tuple[int, int]]:
        """The season and the number of each episode that the old file name
        states, or none. A rule key that renumbers the video, such as
        `episode_offset`, does not change them. A rule pattern reads a name
        without a season, and the rule season completes it."""
        return _codes(
            self._old_season, self._old_episode, self._name.episode_count
        )

    @property
    def _old_season(self) -> int | None:
        """The season number that the old file name states, else `season`."""
        if self._name.season is None:
            return self.season
        return self._name.season

    @property
    def _old_episode(self) -> int | None:
        """The episode number that the old file name states, or None. The
        group of the rule pattern counts only in a name without a season."""
        if self._name.season is None and 'episode' in self._pattern_groups:
            return int(self._pattern_groups['episode'])
        return self._name.episode

    @property
    def ruled_codes(self) -> list[tuple[int, int]]:
        """The season and the number of each episode that the video takes
        before `episode_offset`, or none: the numbers of the rule and of its
        pattern, else the first of the old name, `episode_count` in all."""
        return _codes(self.season, self._base_episode, self.episode_count)

    @property
    def title(self) -> str:
        """The episode title as a dotted name, or an empty name.

        A rule title, also an empty one, replaces the pattern title and
        the title of the old name.
        """
        if self._title_from_name:
            return self._name.title
        if self._rule and self._rule.title is not None:
            return slug(self._rule.title)
        return slug(self._pattern_groups['title'])

    @property
    def _title_from_name(self) -> bool:
        """Whether the episode title comes from the old name: the rule holds
        no title, and the pattern finds no group `title`."""
        if self._rule and self._rule.title is not None:
            return False
        return 'title' not in self._pattern_groups

    @property
    def extra_name(self) -> str:
        """The name of an extra, as a dotted name.

        A rule name that is not empty replaces the pattern name and the stem.

        Raises
        ------
        ValueError
            The new name has no stem.
        """
        name = _new_name(
            self._rule_name or self._pattern_groups.get('name', self._stem),
            'name without a stem',
            self._path,
            self._rule,
            '; rename the file by hand, or give it a rule with the key name '
            'above each rule that fits it',
        )
        width = self._rule.pad if self._rule else 0
        return padded(name, width) if width else name

    @property
    def held_path(self) -> str:
        """The old path of an extra, which it keeps in the `extras/` folder
        of a library folder that keeps its name, or an empty text for a
        video whose rule sets `name`, `pattern`, or `pad`."""
        rule = self._rule
        named = rule.name or rule.pattern or rule.pad
        return '' if named and self.extension in VIDEOS else self._path

    @property
    def extra_inner(self) -> str:
        """The path below `extras/` of a file of the kind `extra_file`, such
        as `more/book.one.pdf`, with each name in the form that `slug`
        gives.

        Raises
        ------
        ValueError
            The new name has no stem, a new folder has no name, or `check`
            refuses the extension.
        """
        _, *folders, _ = self._extras_place.inner.split('/')
        new_folders = [
            self._new_part(folder, 'folder without a name')
            for folder in folders
        ]
        return '/'.join([*new_folders, self._extra_file_name])

    def _new_part(self, old: str, fault: str) -> str:
        """Return the new name of a part of the path (`_new_name`), with a
        way out in the stop."""
        return _new_name(old, fault, self._path, self._rule, _ACTION_RULE)

    @property
    def _extra_file_name(self) -> str:
        """The new file name of a file of the kind `extra_file`. A name of
        `is_dot_name` stays, and `.nomedia` takes lower case."""
        if self._file_name.lower() == '.nomedia':
            return '.nomedia'
        if is_dot_name(self._file_name):
            return self._file_name
        return f'{self._extra_stem}{self._extra_suffix}'

    @property
    def _extra_stem(self) -> str:
        """The new stem of a file of the kind `extra_file`."""
        return self._new_part(self._stem, 'name without a stem')

    @property
    def _extra_suffix(self) -> str:
        """The extension of a file of the kind `extra_file` after its dot, or
        an empty text."""
        if not self.extension:
            return ''
        if not NAME.fullmatch(self.extension):
            fault = 'name with an extension outside a-z and 0-9'
            raise _name_error(fault, self._path, self._rule, _ACTION_RULE)
        return f'.{self.extension}'

    @property
    def _extras_place(self) -> LibraryPath:
        """The place of the file in the library, where a folder of
        `movies/<name>/` other than `extras/` is a film folder of a
        collection."""
        return read_path(self._path, (self._library_path.top,))

    @property
    def title_holds_label(self) -> bool:
        """Whether the new name doubles the label or loses the old title:
        the title starts with the label words, or ends with the first word
        or words of the label, or a title follows the label words directly
        after the episode code."""
        if not self._label or not self._title_from_name:
            return False
        return self._doubled_label or bool(self._name.title_after(self._label))

    @property
    def label_reads_as_part(self) -> bool:
        """Whether Kodi reads a part of a stack in the label of the rule,
        such as `cd1`."""
        return bool(PART_LABEL.search(self._label))

    @property
    def _label(self) -> str:
        """The label of the rule, or an empty text."""
        return self._rule.label if self._rule else ''

    @property
    def _doubled_label(self) -> bool:
        """Whether the title of the old name starts with the label words, or
        ends with the first word or words of the label."""
        return f'{self._name.title}.'.startswith(
            f'{self._label}.'
        ) or f'.{self._name.title}'.endswith(self._label_leads)

    @property
    def _label_leads(self) -> tuple[str, ...]:
        """The first word of the label, the first 2 words, and so on up to
        the whole label, each with a dot before it."""
        return tuple(
            f'.{lead}'
            for lead in accumulate(self._label.split('.'), '{}.{}'.format)
        )

    @property
    def title_holds_code(self) -> bool:
        """Whether the title of the old name holds an episode code: a whole
        code as a word, or episode words at its start."""
        if not self._title_from_name:
            return False
        return EpisodeName(f'.{self._code_text}.').code is not None

    @property
    def title_holds_part(self) -> bool:
        """Whether the title of the old name holds a part word (`PartMark`)
        beside the key `part`, so that the new name would hold 2."""
        if self.part is None or not self._title_from_name:
            return False
        return PartMark(self._name.title).number > 0

    @property
    def _code_text(self) -> str:
        """The title of the old name, read for an episode code: a title that
        starts with `e` takes the season word `s0` before it, so that
        episode words at its start read as a code."""
        if self._name.title.startswith('e'):
            return f's0{self._name.title}'
        return self._name.title

    @property
    def language(self) -> str:
        """The language code of a subtitle, or an empty text.

        The rule language replaces the language of the old name.
        """
        if self._rule and self._rule.language:
            return self._rule.language
        return self._name_language

    @property
    def _name_language(self) -> str:
        """The language code of the old name of a subtitle, or an empty
        text.

        A language tag after the video stem replaces the last word of the
        stem. A word that `LANGUAGES` does not hold is a code only before a
        region.
        """
        if 'language' in self._tags:
            return LANGUAGES[self._tags['language']]
        if 'region' in self._tags:
            return self._tags['code']
        found = self._language_name or SUBTITLE_LANGUAGE.search(self._stem)
        word = found.group(1).lower() if found else ''
        if word in LANGUAGES:
            return LANGUAGES[word]
        return ''

    @property
    def replaced_language(self) -> str:
        """The language of the old name that the rule language replaces,
        or an empty text. A tagless rule gives a name without a language,
        so it replaces none."""
        if self._rule and self._rule.tagless:
            return ''
        if self._name_language == self.language:
            return ''
        return self._name_language

    @property
    def role(self) -> str:
        """The role of a subtitle: a word of `ROLES`, or an empty text.

        A rule role, also an empty one, replaces the role tag and the role
        word of the old name.
        """
        if self._rule and self._rule.role is not None:
            return self._rule.role
        if 'role' in self._tags:
            return self._tags['role']
        return self._name_role

    @property
    def region(self) -> str:
        """The region of a subtitle, or an empty text.

        A rule region that is not empty replaces the region tag.
        """
        if self._rule and self._rule.region:
            return self._rule.region
        return self._tags.get('region', '')

    @property
    def number(self) -> int:
        """The number tag of a subtitle, or 0."""
        return int(self._tags.get('number', 0))

    @property
    def track(self) -> int:
        """The number that leads a name such as `9_English.srt`, or 0."""
        return int(self._track_prefix.group(1)) if self._track_prefix else 0

    @property
    def facts(self) -> dict[str, object]:
        """The source, edition, group and stream claims of the names.

        A rule source, edition or group, also an empty one, replaces that
        fact of the names.
        """
        facts: dict[str, object] = {
            name: self._fact(name) for name in FACT_NAMES
        }
        facts['claims'] = self._claims
        return facts

    @property
    def crc32(self) -> str:
        """The CRC32 value in the file name, or an empty text."""
        return self._name.crc32

    @property
    def extension(self) -> str:
        """The file extension in lower case, without its dot."""
        _, dot, extension = self._file_name.rpartition('.')
        return extension.lower() if dot else ''

    @property
    def subtitle_extension(self) -> str:
        """The extension of a subtitle in its new name: `ass` for an ASS
        script, else the extension of its old name."""
        return 'ass' if self._ass_script else self.extension

    @property
    def regular_seasons(self) -> int | None:
        """The number of regular seasons of the show, or None."""
        return self._rule.regular_seasons if self._rule else None

    @property
    def episode_digits(self) -> int | None:
        """The digit count of each episode number of the show, or None."""
        return self._rule.episode_digits if self._rule else None

    @property
    def rule_match(self) -> str:
        """The text of the `match` of the rule, or an empty text."""
        return self._rule.match.pattern if self._rule else ''

    @property
    def film_folder(self) -> str:
        """The folder of a film of a show, or an empty text."""
        return self._rule.film_folder if self._rule else ''

    @property
    def part(self) -> int | None:
        """The part number that the rule gives, or None."""
        return self._rule.part if self._rule else None

    @property
    def show_artwork_path(self) -> str:
        """The path of a show image or a season image in the show folder,
        in the lower-case name that Kodi reads, such as
        `season01-poster.jpg`, or an empty text."""
        if self.in_actors or not self._show_artwork:
            return ''
        return f'{self._season_artwork}{self._artwork_word}.{self.extension}'

    @property
    def _file_name(self) -> str:
        """The last part of the path."""
        return self._path.rsplit('/', 1)[-1]

    @property
    def _stem(self) -> str:
        """The file name without its extension."""
        if not self.extension:
            return self._file_name
        return self._file_name[: -len(self.extension) - 1]

    @property
    def _tags(self) -> dict[str, str]:
        """The tags in the stem tail or in the late tail, by name."""
        return subtitle_tags(self._stem_tail or self._late_tail)

    @property
    def _stem_tail(self) -> str:
        """The rest of the stem after the video stem, or an empty text."""
        if self._video_stem and self._stem.startswith(self._video_stem):
            return self._stem.removeprefix(self._video_stem)
        return ''

    @property
    def _late_tail(self) -> str:
        """The end tags of a stem that does not start with the video stem,
        or an empty text. A word of `_video_words` can belong to the title,
        so end tags with such a word give an empty text."""
        if self._stem.startswith(self._video_stem):
            return ''
        if _words(self._end_tags) & self._video_words:
            return ''
        return self._end_tags

    @property
    def _end_tags(self) -> str:
        """The text at the end of the stem that `LATE_TAGS` matches, or an
        empty text."""
        found = LATE_TAGS.search(self._stem)
        return found.group() if found else ''

    @property
    def _video_words(self) -> set[str]:
        """The words of the old stem and of the new stem of the video."""
        return _words(f'{self._video_stem} {self._new_video_stem}')

    @property
    def _language_name(self) -> re.Match[str] | None:
        """The match of the stem as a language name alone, in a subtitle
        folder also as `_FOLDER_NAME`, or None."""
        name = LANGUAGE_NAME.fullmatch(self._stem)
        if name or not SubtitlePath.of(self._path).in_subs:
            return name
        return _FOLDER_NAME.fullmatch(self._stem)

    @property
    def _name_role(self) -> str:
        """The role word of `_language_name`, in lower case, or an empty
        text."""
        if not self._language_name:
            return ''
        return (self._language_name.group(2) or '').lower()

    @property
    def _track_prefix(self) -> re.Match[str] | None:
        """The match of the track number that leads the stem, or None."""
        return SUBTITLE_TRACK.match(self._stem)

    @property
    def _name(self) -> ReleaseName:
        """The file name, read for its facts."""
        return ReleaseName(self._file_name)

    @property
    def _folders(self) -> list[ReleaseName]:
        """The folder names of the path, nearest first."""
        folders = self._path.split('/')[:-1]
        return [ReleaseName(folder) for folder in reversed(folders)]

    @property
    def _nfo_kind(self) -> str:
        """The kind of a Kodi `.nfo` file. Under a rule of the extras, a
        `tvshow.nfo` that a library folder holds in `extras/` is an
        `extra_file`."""
        if not self._show_nfo:
            return 'nfo'
        return 'extra_file' if self._extra_file else 'tvshow'

    @property
    def _show_nfo(self) -> bool:
        """Whether the file is `tvshow.nfo`, in any case, under a rule with
        `show`."""
        return (
            bool(self._rule and self._rule.show)
            and self._file_name.lower() == SHOW_NFO
        )

    @property
    def _collection_readme(self) -> bool:
        """Whether the file is the `README.md` directly in a collection
        folder of `movies/` under a rule with `collection`: the folder of
        that collection, or a collection on the drive
        (`_in_collection`)."""
        rule = self._rule
        place = self._library_path
        if not rule or not rule.collection or place.side != 'movies':
            return False
        return place.inner == 'README.md' and (
            place.top == rule.collection or self._in_collection
        )

    @property
    def _folder_readme(self) -> bool:
        """Whether the file is the `README.md` directly in a folder of
        `shows/` under a rule with `show`, or of `movies/` under a rule with
        `movie`, or in a film folder of a collection under a rule with
        `movie` and `collection`. A sub folder of a single film can look
        like such a film folder, and its rule has no `collection`. `kind`
        tests `_collection_readme` first."""
        rule = self._rule
        place = self._library_path
        if not rule:
            return False
        if self._film_readme:
            return bool(rule.movie and rule.collection)
        if place.inner != 'README.md':
            return False
        if rule.movie:
            return place.side == 'movies'
        return bool(rule.show) and place.side == 'shows'

    @property
    def left_readme(self) -> bool:
        """Whether the file is the `README.md` of a film folder of a
        collection under a rule with `movie` and without `collection`. The
        rule takes the film out of the collection, or the folder is a sub
        folder of a single film."""
        rule = self._rule
        return self._film_readme and bool(
            rule and rule.movie and not rule.collection
        )

    @property
    def _film_readme(self) -> bool:
        """Whether the file is the `README.md` directly in a film folder of
        a collection on the drive that holds a listed video."""
        place = self._extras_place
        return (
            place.in_film
            and place.inner == 'README.md'
            and self._in_collection
            and any(
                video.startswith(f'{place.folder}/')
                for video in self._listed_videos
            )
        )

    @property
    def _in_collection(self) -> bool:
        """Whether the folder of `movies/` with the file holds a listed
        video in a film folder, and none directly."""
        place = self._library_path
        return place.top in collections_of(
            self._listed_videos
        ) and place.folder not in single_film_folders(self._listed_videos)

    @property
    def _removed(self) -> bool:
        """Whether the file is release clutter that moves out."""
        name = self._file_name
        return (
            (name.startswith('.') and self.extension == 'parts')
            or self.extension in ALWAYS_REMOVED
            or '_meta.' in name
            or (
                (self.extension in ADVERT_KINDS or self._image)
                and bool(ADVERT.search(name))
                and not (
                    self._episode_thumb
                    or self._extra_artwork
                    or (self._video_artwork and self._film_artwork)
                )
            )
        )

    @property
    def _extra_file(self) -> bool:
        """Whether the file lies in the `extras/` folder of a library folder
        under a rule that places extras, is no video, and follows none. An
        `INFO.yaml` file is none, because its new file drops its entries."""
        return (
            self._rule is not None
            and self._video_kind == 'extra'
            and self._extras_place.side != ''
            and self._extras_place.in_extras
            and self._file_name.lower() != 'info.yaml'
            and self.extension not in VIDEOS
            and not self._episode_thumb
            and not self.follows_video
        )

    @property
    def _episode_thumb(self) -> bool:
        """Whether the file is the thumb of a listed video of its folder
        under a rule with `show`. Its stem is the stem of the video, then
        `-thumb` in any case."""
        return self._show_thumb and self._artwork_owner in self._listed_videos

    @property
    def _show_thumb(self) -> bool:
        """Whether the file is an image outside `.actors/` under a rule with
        `show` whose stem ends in `-thumb`, in any case."""
        return (
            bool(self._rule and self._rule.show)
            and self.extension in IMAGES
            and not self.in_actors
            and self._ends_in_thumb
        )

    @property
    def _ends_in_thumb(self) -> bool:
        """Whether the stem ends in `-thumb`, in any case. With a capital
        letter there, the stem is not the stem of a listed video of its
        folder: such an image follows that video."""
        return self._stem.endswith('-thumb') or (
            self._stem.lower().endswith('-thumb')
            and self._path_stem not in self._listed_videos
        )

    @property
    def _video_artwork(self) -> bool:
        """Whether the file is an image outside `.actors/` whose stem is
        the stem of a listed video of its folder, a hyphen, and an artwork
        word."""
        return (
            self.extension in IMAGES
            and not self.in_actors
            and bool(ARTWORK.search(self._stem))
            and self._artwork_owner in self._listed_videos
        )

    @property
    def _extra_artwork(self) -> bool:
        """Whether the file is artwork of a listed video of its folder
        under a rule of the extras of a film."""
        return (
            bool(self._rule and self._rule.movie and self._rule.extra)
            and self._video_artwork
        )

    @property
    def in_actors(self) -> bool:
        """Whether the file is in a folder `.actors/`."""
        return '/.actors/' in f'/{self._path}'

    @property
    def _artwork_owner(self) -> str:
        """The path without its extension and its artwork word."""
        return _ARTWORK_END.sub('', self._path_stem)

    @property
    def _artwork(self) -> bool:
        """Whether the file is artwork of a movie or of a show that Kodi
        reads. A rule of the extras of a film places only the actor
        images. A further fanart image that follows a video is no
        artwork."""
        if not self._image or not self._rule:
            return False
        if self.in_actors:
            return bool(self._rule.movie or self._rule.show)
        if self._rule.movie and self._rule.extra:
            return False
        if self._further_fanart and self.follows_video:
            return False
        return self._film_artwork or (
            bool(self._rule.show) and bool(self.show_artwork_path)
        )

    @property
    def _image(self) -> bool:
        """Whether the file has the extension of an image: one of
        `ACTOR_IMAGES` in `.actors/`, else one of `IMAGES`."""
        return self.extension in (ACTOR_IMAGES if self.in_actors else IMAGES)

    @property
    def _further_fanart(self) -> bool:
        """Whether the stem ends in the word of a further fanart image, such
        as `fanart1`, in any case."""
        return bool(re.search(f'{FURTHER_FANART}$', self._stem, re.IGNORECASE))

    @property
    def _film_artwork(self) -> bool:
        """Whether the stem ends in an artwork word under a rule with `movie`
        and without `show`."""
        rule = self._rule
        return bool(
            rule
            and rule.movie
            and not rule.show
            and ARTWORK.search(self._stem)
        )

    @property
    def _show_artwork(self) -> re.Match[str] | None:
        """The match of the stem as a show image or a season image, or
        None."""
        return SHOW_ARTWORK.fullmatch(self._stem)

    @property
    def _season_artwork(self) -> str:
        """The season part of a season image name that Kodi reads, such as
        `season01-`, `season-all-` or `season-specials-`, or an empty
        text."""
        if self._show_artwork['group']:
            return f'season-{self._show_artwork["group"].lower()}-'
        if self._season_number is None:
            return ''
        if self._season_number == 0:
            return 'season-specials-'
        return f'season{self._season_number:02}-'

    @property
    def _season_number(self) -> int | None:
        """The season number of a season image, or None."""
        return (
            int(self._show_artwork['number'])
            if self._show_artwork['number']
            else None
        )

    @property
    def _artwork_word(self) -> str:
        """The artwork word of a show image or a season image, in lower
        case."""
        return self._show_artwork['word'].lower()

    @property
    def _late_thumb(self) -> bool:
        """Whether the file is a late thumb under a rule with `show`: an
        image outside `.actors/` that is no show image. Its stem ends in
        `-thumb` in any case, and no listed video of its folder has the stem
        without `-thumb`."""
        return (
            self._show_thumb
            and not self.show_artwork_path
            and self._artwork_owner not in self._listed_videos
        )

    @property
    def follows_video(self) -> bool:
        """Whether the file is an image that follows a listed video of its
        folder (`image_owner`) under a rule. Its tail (`_raw_tail`) holds
        words of `_IMAGE_TAIL`, and no artwork word or tag. The artwork of
        an extra of a film follows its video too."""
        return self._extra_artwork or (
            bool(self._rule)
            and self.extension in IMAGES
            and self.image_owner in self._listed_videos
            and bool(_IMAGE_TAIL.fullmatch(self._raw_tail))
            and not self._tagged_tail
        )

    @property
    def image_owner(self) -> str:
        """The path without extension of the listed video that an image
        follows: the longest of `_image_owners`. An image with an artwork
        word, such as a thumb, and an image without such a video take the
        path without extension and artwork word."""
        if _NO_TAIL.search(self._stem) or self._ends_in_thumb:
            return self._artwork_owner
        return max(self._image_owners, key=len, default=self._artwork_owner)

    @property
    def _image_owners(self) -> list[str]:
        """The paths without extension of the listed videos that are
        `_path_stem`, or that start it before a `.`, `-` or `_`."""
        return [
            self._path_stem[:at]
            for at, char in enumerate(f'{self._path_stem}.')
                if char in '.-_'
                and self._path_stem[:at] in self._listed_videos
        ]  # fmt: skip

    @property
    def _path_stem(self) -> str:
        """The path without its extension."""
        return self._path.rpartition('.')[0]

    @property
    def _raw_tail(self) -> str:
        """The rest of `_path_stem` after `image_owner`, in lower case."""
        return self._path_stem.removeprefix(self.image_owner).lower()

    @property
    def _tagged_tail(self) -> bool:
        """Whether a word of `_raw_tail` fits `_TAG_WORD`, or Kodi reads a
        part of a stack in the tail (`_PART_STACKS`), such as `cd2`."""
        return any(
            _TAG_WORD.fullmatch(f'.{word}') for word in self._tail_words
        ) or any(
            expression.match(f'{self._raw_tail}.{self.extension}')
            for expression in _PART_STACKS
        )

    @property
    def _tail_words(self) -> list[str]:
        """The words of `_raw_tail`, without the `.`, `-` or `_` before
        each."""
        return re.split('[._-]', self._raw_tail)[1:]

    @property
    def image_tail(self) -> str:
        """`_raw_tail` with each `_` as `.`: the part of the name that an
        image keeps after the new stem of its video."""
        return self._raw_tail.replace('_', '.')

    @property
    def _video_kind(self) -> str:
        """The kind that the rule gives a video file. A rule with
        `collection` and without `movie` places an extra of the collection.
        An episode or an extra of a rule without `show`, `movie`, and
        `collection` is `unplanned`."""
        rule = self._rule
        if rule.other:
            return 'other'
        if rule.movie:
            return 'extra' if rule.extra else 'movie'
        if rule.collection:
            return 'extra'
        if not rule.show:
            return 'unplanned'
        return 'extra' if rule.extra else 'episode'

    @property
    def _other_file(self) -> bool:
        """Whether `plan` places the file, which is not a video, under a
        rule with `other`. The value is False when `check` refuses the new
        path (a part outside `NAME`, or a part `sample`), when the new path
        is the old path with case ignored, and when the new path lies in
        `movies/` or `shows/`, where the player reads extensions such as
        `iso` as videos."""
        return (
            bool(self._rule and self._rule.other)
            and all(map(NAME.fullmatch, self._other_parts))
            and 'sample' not in re.split('[/.]', self.other_path.lower())
            and self.other_path.casefold() != self._path.casefold()
            and not read_path(self.other_path).side
        )

    @property
    def _other_parts(self) -> list[str]:
        """The parts of `other_path`."""
        return self.other_path.split('/')

    @property
    def other_path(self) -> str:
        """The new path that `other_target` gives the file, or an empty
        text when it refuses the name."""
        try:
            return other_target(self._path, self._rule, self.extension)
        except ValueError:
            return ''

    @property
    def _library_nomedia(self) -> bool:
        """Whether the file is the `.nomedia` of a folder under `shows/` or
        `movies/`. `read_path` reads a `.nomedia` directly in `shows/` or
        `movies/` as a library folder, with no name below it."""
        return (
            self._library_path.folder != ''
            and self._library_path.name == '.nomedia'
        )

    @property
    def _library_path(self) -> LibraryPath:
        """The place of the file in the library."""
        return read_path(self._path)

    @property
    def _pattern_groups(self) -> dict[str, str]:
        """The named groups that the rule pattern finds in the stem."""
        pattern = self._rule.pattern if self._rule else None
        found = pattern.search(self._stem) if pattern else None
        if not found:
            return {}
        groups = found.groupdict().items()
        return {key: value for key, value in groups if value is not None}

    @property
    def _base_episode(self) -> int | None:
        """The episode number before the rule offset."""
        if self._rule and self._rule.episode is not None:
            return self._rule.episode
        if 'episode' in self._pattern_groups:
            return int(self._pattern_groups['episode'])
        return self._name.episode

    @property
    def _rule_name(self) -> str:
        """The name that the rule gives an extra, or an empty text."""
        return self._rule.name if self._rule else ''

    def _fact(self, name: str) -> str:
        """Return the rule value of a fact, or the first value of the names."""
        ruled = getattr(self._rule, name) if self._rule else None
        return self._first(name) if ruled is None else ruled

    @property
    def _claims(self) -> dict[str, str]:
        """The stream claims of the file name, then of its folders."""
        claims: dict[str, str] = {}
        for name in reversed([self._name, *self._folders]):
            claims |= name.claims
        return claims

    def _first(self, fact: str) -> str:
        """Return the first non-empty fact of the file and folder names."""
        values = (getattr(name, fact) for name in [self._name, *self._folders])
        return next(filter(None, values), '')


def _codes(
    season: int | None, first: int | None, count: int
) -> list[tuple[int, int]]:
    """Return the season and the number of each of `count` episodes from
    `first` on, or none without a season or a number."""
    if season is None or first is None:
        return []
    return [(season, number) for number in range(first, first + count)]


def other_target(path: str, rule: Rule, extension: str) -> str:
    """Return the new path of a file outside the Kodi libraries.

    Raises
    ------
    ValueError
        The match of the rule finds nothing in the path.
        The new name has no stem.
        The match ends inside the file name.
        A new folder has no name.
        The match ends inside a folder name.
    """
    found = rule.match.search(path)
    if not found:
        raise ValueError(
            f'no match of the rule {escaped(repr(rule.match.pattern))}: '
            f'{escaped(path)}'
        )
    end = found.end()
    remainder = path[end:]
    *folders, name = remainder.split('/')
    old_stem = name.rsplit('.', 1)[0]
    stem = _new_name(old_stem, 'name without a stem', path, rule)
    name_start = path.rfind('/') + 1
    if end > name_start:
        raise ValueError(
            'match ends inside the file name in the rule '
            f'{escaped(repr(rule.match.pattern))}: {escaped(path)}; '
            'end the match at a /'
        )
    new_folders = [
        _new_name(folder, 'folder without a name', path, rule)
        for folder in folders
    ]
    if path[:end].rpartition('/')[2]:
        raise ValueError(
            'match ends inside a folder name in the rule '
            f'{escaped(repr(rule.match.pattern))}: {escaped(path)}; '
            'end the match at a /'
        )
    return '/'.join([rule.other, *new_folders, f'{stem}.{extension}'])


def _new_name(
    old: str, fault: str, path: str, rule: Rule, way_out: str = ''
) -> str:
    """Return the name that `slug` gives a part of `path`, or raise
    ValueError with `fault` and `way_out` for a part without an ASCII letter
    or digit."""
    name = slug(old)
    if not name:
        raise _name_error(fault, path, rule, way_out)
    return name


def _name_error(fault: str, path: str, rule: Rule, way_out: str) -> ValueError:
    """Return the error of a new name of `path` with `fault`."""
    return ValueError(
        f'new {fault} in the rule {escaped(repr(rule.match.pattern))}: '
        f'{escaped(path)}{way_out}'
    )


class ShowFile(Protocol):
    kind: str
    season: int | None
    episode: int | None
    episode_count: int
    title: str
    extra_name: str
    held_path: str
    extra_inner: str
    extension: str
    regular_seasons: int | None
    episode_digits: int | None
    rule_match: str
    film_folder: str
    part: int | None


class Show:
    """The layout of one show folder in the library."""

    def __init__(
        self,
        folder: str,
        placements: list[ShowFile],
        media: 'Media',
    ) -> None:
        self._folder = folder
        self._placements = placements
        self._media = media

    @cached_property
    def _regular_seasons(self) -> int:
        """The number of regular seasons that the rules of the show give.

        Raises
        ------
        ValueError
            Two rules give different numbers.
        """
        if len(self._season_counts) > 1:
            raise ValueError(
                f'show rules with different regular_seasons: {self._folder}; '
                f'rules {self._match_list}'
            )
        return next(iter(self._season_counts))

    @property
    def _season_counts(self) -> set[int | None]:
        """The regular season numbers that the rules of the show give."""
        return {placement.regular_seasons for placement in self._placements}

    @property
    def _match_list(self) -> str:
        """The `match` of each rule of the show, between single quotes and
        joined by `and`."""
        return ' and '.join(f"'{text}'" for text in self._rule_matches)

    @cached_property
    def _rule_matches(self) -> list[str]:
        """The `match` of each rule of the show, in sorted order."""
        return sorted({placement.rule_match for placement in self._placements})

    def width(self, folder: str) -> int:
        """Return the digit count of every episode number in one folder
        of the show.

        A placed episode counts in its new folder, also when `apply` holds
        it back.

        Parameters
        ----------
        folder
            A library folder of the show, such as `shows/<show>/s01`.

        Returns
        -------
        int
            The count that the rules of the show give. Without it, 3
            when an episode number of the folder is 100 or more, and 2
            otherwise.
        """
        if self._episode_digits:
            return self._episode_digits
        numbers = self._media.numbers(folder)
        return 3 if max(numbers, default=0) >= 100 else 2

    @cached_property
    def _episode_digits(self) -> int | None:
        """The digit count that the rules of the show give, or None.

        Raises
        ------
        ValueError
            Two rules give different counts, or one rule gives none.
        """
        if len(self._digit_counts) > 1:
            raise ValueError(
                f'show rules with different episode_digits: {self._folder}; '
                f'rules {self._match_list}'
            )
        return next(iter(self._digit_counts), None)

    @property
    def _digit_counts(self) -> set[int | None]:
        """The digit counts that the rules of the show give."""
        return {placement.episode_digits for placement in self._placements}

    def path(self, placement: ShowFile, label: str, part_3d: str) -> str:
        """Return the library path of an episode or an extra.

        The word of a part or the label follows the title, or the episode
        code without a title, and the 3D part of the label ends the name.
        An extra does not take a label or a part. An episode with a film
        folder goes into that folder of the show.
        """
        base = Layout('shows', self._folder).folder
        if placement.kind == 'extra':
            return extra_path(base, placement)
        folder = self._folder_of(placement)
        code = self._code(placement, _episode_numbers(placement))
        part = PartName(placement.part).word
        words = (self._folder, code, placement.title, part, label, part_3d)
        name = '.'.join(filter(None, words))
        return f'{folder}/{name}.{placement.extension}'

    def _folder_of(self, placement: ShowFile) -> str:
        """Return the folder of an episode in the library: its film
        folder, its season folder, or the show folder in a show with 1
        regular season."""
        return episode_folder(self._folder, placement, self._regular_seasons)

    def _code(self, placement: ShowFile, numbers: Iterable[int]) -> str:
        """Return the code of `numbers`: the season of `placement`, then
        each number at the width of its folder."""
        width = self.width(self._folder_of(placement))
        words = episode_words(map(str, numbers), width)
        return f's{placement.season:02d}{words}'

    def codes(self, placement: ShowFile) -> list[str]:
        """Return the code of each episode of an episode file, in the form
        that `path` writes."""
        return [
            self._code(placement, [number])
            for number in _episode_numbers(placement)
        ]

    def kept_path(self, path: str) -> str:
        """Return the new path of a kept file of the show.

        In a folder where the plan places an episode, each episode number
        of the code that starts the file name takes the width of the
        folder: it gains or loses leading zeros. A number keeps each digit
        that its value needs.

        Parameters
        ----------
        path
            The path of a kept file in a folder of the show.

        Returns
        -------
        str
            The new path, or `path` when no number changes its digits.
        """
        folder, _, name = path.rpartition('/')
        if folder not in self._media.touched:
            return path
        rest = name.removeprefix(self._folder)
        episode = EpisodeName(rest)
        if rest == name or episode.show or not episode.numbers:
            return path
        return f'{folder}/{self._folder}{episode.padded(self.width(folder))}'

    def last_episode(self, folder: str) -> int:
        """Return the largest episode number of one folder of the show
        after the plan.

        Parameters
        ----------
        folder
            A folder of the show that holds an episode after the plan.

        Returns
        -------
        int
            The largest episode number of the folder.
        """
        return max(self._media.numbers(folder))


class Media:
    """The videos of one show folder or one film folder, new and kept."""

    def __init__(self, staged: Sequence['StagedCopy']) -> None:
        self._staged = staged

    def numbers(self, folder: str) -> list[int]:
        """Return every episode number of one folder of the show after the
        plan.

        Parameters
        ----------
        folder
            A library folder of the show, such as `shows/<show>/s01`.

        Returns
        -------
        list[int]
            The numbers of the new episodes that the plan places in the
            folder and of the kept episodes of the folder.
        """
        return self._numbers.get(folder, [])

    @cached_property
    def _numbers(self) -> dict[str, list[int]]:
        """Every episode number of each folder of the show after the
        plan."""
        numbers: dict[str, list[int]] = {}
        for copy in self._staged:
            if copy.placement.episode is not None:
                numbers.setdefault(copy.folder, []).extend(
                    _episode_numbers(copy.placement)
                )
        return numbers

    @cached_property
    def touched(self) -> frozenset[str]:
        """The folders where the plan places an episode."""
        return frozenset(
            copy.folder
            for copy in self._staged
                if not copy.kept
        )  # fmt: skip

    @cached_property
    def copies(self) -> list['StagedCopy']:
        """The videos with a season and an episode number, apart from the
        kept videos in the extras folder of the show: the copies of an
        episode."""
        return [
            copy
            for copy in self._staged
                if copy.placement.season is not None
                and copy.placement.episode is not None
                and not (
                    copy.kept
                    and copy.source.startswith(
                        Layout('shows', copy.show).extras + '/'
                    )
                )
        ]  # fmt: skip

    @cached_property
    def videos(self) -> list['StagedCopy']:
        """Each video, in the order of its new path."""
        return sorted(self._staged, key=lambda copy: copy.new)

    @cached_property
    def by_code(self) -> dict[tuple[int | None, int], list['StagedCopy']]:
        """The copies of each episode code, new and kept."""
        by_code: dict[tuple[int | None, int], list[StagedCopy]] = {}
        for copy in self.copies:
            for code in copy.codes:
                by_code.setdefault(code, []).append(copy)
        return by_code

    def kept_holders(
        self, code: tuple[int | None, int], label: str
    ) -> list[str]:
        """Return the kept copies of an episode whose old names hold a
        label.

        Parameters
        ----------
        code
            The season and the number of the episode.
        label
            The label that the rule of a copy declares.

        Returns
        -------
        list[str]
            The old paths of the kept copies, in the order of the copies.
        """
        return [
            copy.source
            for copy in self.by_code.get(code, [])
                if copy.kept
                and copy.labelled
                and copy.label == label
        ]  # fmt: skip

    @cached_property
    def mislabelled(self) -> frozenset[str]:
        """The kept copies whose rules declare a label that their old names
        do not hold."""
        return frozenset(
            copy.source
            for copy in self.copies
                if copy.kept
                and copy.label
                and not copy.labelled
        )  # fmt: skip

    def kept_episode(self, code: tuple[int | None, int]) -> list[str]:
        """Return the kept copies whose first episode is `code`.

        Parameters
        ----------
        code
            The season and the number of an episode.

        Returns
        -------
        list[str]
            The old paths of the kept copies, in the order of the copies.
        """
        return self._kept_episodes.get(code, [])

    def placed_episode(self, code: tuple[int | None, int]) -> list[str]:
        """Return the one video that the plan places for an episode, when
        `code` is its first episode. A lone kept copy also counts, so read
        `kept_episode` first.

        Parameters
        ----------
        code
            The season and the number of an episode.

        Returns
        -------
        list[str]
            The old path of the video, or nothing when the episode has no
            video or 2 or more videos.
        """
        copies = self.by_code.get(code, [])
        return [
            copy.source
            for copy in copies
                if len(copies) == 1
                and copy.codes[0] == code
        ]  # fmt: skip

    @cached_property
    def _kept_episodes(self) -> dict[tuple[int | None, int], list[str]]:
        """The old paths of the kept copies, in the order of the copies, by
        the code of their first episode."""
        episodes: dict[tuple[int | None, int], list[str]] = {}
        for copy in self.copies:
            if copy.kept:
                episodes.setdefault(copy.codes[0], []).append(copy.source)
        return episodes


class StagedCopy(NamedTuple):
    """One video of a show or a film, new or kept.

    Its source is the old path of the video. Its folder is the new folder
    of a new video and the old folder of a kept video.

    An episode video holds its show and the label that its rule declares,
    or ''. It does not hold its new path. Its labelled flag holds for a
    kept video whose old name holds its label, and never for a new video.

    A film video holds its new path. It does not hold a show or a label.
    """

    source: str
    show: str
    folder: str
    label: str
    labelled: bool
    placement: ShowFile
    new: str = ''

    @property
    def kept(self) -> bool:
        """Whether the plan keeps the video at its old path."""
        return self.placement.kind == 'keep'

    @property
    def codes(self) -> list[tuple[int | None, int]]:
        """The season and the number of each episode of the video."""
        return episode_codes(self.placement)

    @property
    def part(self) -> int | None:
        """The number of the video in an episode in parts, or None: the
        part of the rule for a new video, and the part of the name for a
        kept one."""
        if self.kept:
            return PartName.of(self.source.rpartition('/')[2]).number
        return self.placement.part


def extra_path(folder: str, placement: ShowFile) -> str:
    """Return the path of an extra in the `extras/` folder of the library
    folder `folder`, with the name of `folder` first. An extra name that
    starts with that name and a dot does not take it again. An extra that
    lies in that `extras/` folder already keeps its path
    (`Placement.held_path`). A file that is no video keeps its place below
    `extras/` (`Placement.extra_inner`)."""
    extras = Layout.of(folder).extras
    if placement.held_path.startswith(f'{extras}/'):
        return placement.held_path
    if placement.kind == 'extra_file':
        return f'{extras}/{placement.extra_inner}'
    title = folder.rpartition('/')[2]
    name = placement.extra_name.removeprefix(f'{title}.')
    return f'{extras}/{title}.{name}.{placement.extension}'


def episode_folder(show: str, placement: ShowFile, seasons: int) -> str:
    """Return the folder of an episode in the library: its film folder,
    its season folder, or the show folder in a show with 1 regular
    season.

    Parameters
    ----------
    show
        The show folder, without `shows/`.
    placement
        The placement of the episode.
    seasons
        The number of regular seasons of the show.

    Returns
    -------
    str
        A library folder, such as `shows/<show>/s01`.
    """
    layout = Layout('shows', show)
    season = layout.season(placement.season)
    folder = season if seasons > 1 else layout.folder
    if placement.film_folder:
        folder = Layout('shows', show, placement.film_folder).folder
    return folder


def follows_code(stem: str, words: str) -> bool:
    """Return whether `words` directly follow an episode code of `stem`.

    Parameters
    ----------
    stem
        A file name without its extension.
    words
        Words joined by dots. Empty `words` follow each code.

    Returns
    -------
    bool
        True when a code of `stem`, then `words`, stand between dots or
        at the ends of `stem`.
    """
    joined = f'.{words}' if words else ''
    pattern = rf'(?<![^.]){CODE}{re.escape(joined)}(?![^.])'
    return re.search(pattern, stem) is not None


def episode_codes(placement: ShowFile) -> list[tuple[int | None, int]]:
    """Return the season and the number of each episode of an episode
    file."""
    return [
        (placement.season, number) for number in _episode_numbers(placement)
    ]


def _episode_numbers(placement: ShowFile) -> range:
    """Return every episode number of an episode file."""
    first = placement.episode
    return range(first, first + placement.episode_count)


def subtitle_tags(tail: str) -> dict[str, str]:
    """Return the tags in the tail of a subtitle stem.

    The first form of `SUBTITLE_TAG_FORMS` that matches all of the text
    gives the tags.

    Parameters
    ----------
    tail
        The text after the video stem, or the end tags of a late
        subtitle.

    Returns
    -------
    dict[str, str]
        Each tag by name, in lower case, without the dot, hyphen or
        underscore before it. The dict is empty when no form matches.
    """
    for form in SUBTITLE_TAG_FORMS:
        found = form.fullmatch(tail)
        if found:
            return {
                name: value[1:].lower()
                for name, value in found.groupdict().items()
                    if value is not None
            }  # fmt: skip
    return {}


def _words(text: str) -> set[str]:
    """Return each run of letters and digits of `text`, with the case and
    the compatibility forms of each letter folded."""
    folded = normalize('NFKC', text).casefold()
    return set(re.findall(r'[^\W_]+', folded))


def is_text_subtitle(path: str) -> bool:
    """Return whether the extension of a path names a subtitle of
    `TEXT_SUBTITLES`, in any letter case.

    Parameters
    ----------
    path
        The path of a file.
    """
    return path.rpartition('.')[2].lower() in TEXT_SUBTITLES

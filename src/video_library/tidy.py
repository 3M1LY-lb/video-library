"""The listing, the catalog, and the inputs of `plan` without a row that
tidy 1 folder of a library.

`tidy` reads the save file, the TMDb cache, and, with a reader of the text
copies, the copy of the INFO.yaml of the show. It does not walk a drive,
and it does not use the network.
"""

import re
from collections import Counter
from collections.abc import Callable, Collection
from functools import cached_property
from os import O_NOFOLLOW
from os.path import samefile
from pathlib import Path
from typing import NamedTuple

from .batch import SaveFile
from .carryover import old_info
from .catalog import Catalog, Rule
from .catalog_text import entries_line, key_lines, match_line, toml_value
from .controls import escaped, visible
from .copy_label import CopyLabel
from .episode_name import EpisodeName, episode_words, key_codes
from .film import Film
from .film_folder import FilmFolder, film_videos
from .film_title import misread_question, year_words
from .folder_name import FolderName
from .health import CRC32_HEADER, Crc32Table, DamageRecord
from .held_copies import HeldCopies, HeldName
from .info import (
    HELD_LINE,
    KEY_COUNT,
    OLD_FILES,
    InfoText,
    episodes_stop,
    first_of,
    held_codes,
    key_owner,
)
from .kodi import episodes, holds_sub_episode
from .library import (
    IMAGE_FOLLOWERS,
    LAYOUT_FORM,
    Library,
    count_3d_parts,
    first_code_clause,
    folders_of,
    is_3d_label,
    label_3d,
    matching_video,
    rule_folder,
    starts_with_stem,
)
from .library_name import LibraryName
from .listing import Listing
from .names import (
    NAME,
    NAME_LIMIT,
    drops_letter,
    holds_sample,
    long_names,
    slug,
    symbol_note,
)
from .nfo import NFO_LIMIT, NfoText
from .parts import HeldParts, PartMark
from .paths import SHOW_NFO, SUBTITLE_FOLDERS, SubtitlePath, is_video
from .placement import (
    ACTOR_IMAGES,
    ARTWORK,
    IMAGES,
    LANGUAGE_NAME,
    Placement,
    episode_codes,
    extra_path,
    is_text_subtitle,
)
from .records import printed, record_fields
from .release_name import ReleaseName
from .show_folder import ShowFolder, hand_note
from .show_title import show_keys
from .streams import StreamTable
from .tmdb import Cache, Entry, Miss, pin_command
from .whole_title import WholeTitle
from .wholefile import write_whole

# The season and the episode of a video.
type _Code = tuple[int | None, int | None]
# The season, the episode, the count of the codes, the words of the new
# title and the 3D label of a video.
type _LabelledCode = tuple[int | None, int | None, int, str, str]

# The side folders whose title folders the show tidy plans.
_SIDES = frozenset(('shows',))
_REMOVE = 'action = "remove"\n'
_KEEP = 'action = "keep"\n'
# The file of each input of `plan` that the tidy writes, by its option.
PLAN_FILES = {
    'listing': 'listing.tsv',
    'streams': 'no-streams.tsv',
    'damage': 'no-damage.tsv',
    'crc32': 'no-crc32.tsv',
    'catalog': 'catalog.toml',
}
# The tables of a plan without streams and CRC32 results: a header alone.
_NO_STREAMS = ['path']
_NO_CRC32 = [CRC32_HEADER]
# The text of each input file of `plan` without a row that the tidy
# writes: the 2 tables above, and a damage record, which has no header.
_NO_ROWS = {
    PLAN_FILES['streams']: ''.join(f'{line}\n' for line in _NO_STREAMS),
    PLAN_FILES['damage']: '',
    PLAN_FILES['crc32']: ''.join(f'{line}\n' for line in _NO_CRC32),
}
# `plan` takes these tables only when no other account can write them.
_CLOSED_TABLES = (PLAN_FILES['streams'], PLAN_FILES['crc32'])
_CLOSED_MODE = 0o644
# The options of a ruling on a file of a film that no rule places.
# `FilmTidy._recommendation` recommends the second for a file of the film
# stem.
_HAND = ('remove it', 'place it by a hand row in the folder of the film')
# The end of the text of each case of a video that keeps its name.
_HELD = (
    '. In a folder that gets a new name, the video stays in the old folder '
    'until its rule holds the keys that the first option names. '
    'Each file that follows the video keeps its name too, by a keep rule: '
    'remove that rule when the video gets a rule by hand. Then also write '
    'action = "remove" in the rule of the old INFO.yaml where it holds keep'
)
# The end of the text of each case with the options `_HAND`, because the
# recommendation of such a case can differ from its rows.
_REMOVED_ROWS = (
    '. Until a rule settles the case, the plan rows move this file under '
    '_removed/.'
)
# The end of the option of 4 cases: with 1 title and 1 label by hand, 2
# copies take 1 name, and `plan` stops.
_OWN_LABEL = (
    '. Each of 2 or more 3D copies of an episode in 1 layout needs a label '
    'of its own, such as copy1.3d.hsbs'
)
# The text of each case of a ruling, and its options, the default
# recommendation first.
_CASES = {
    'sample': ('a file in a sample folder', ('remove', 'keep')),
    'no-code': (
        (
            'a video without an episode code; when the old INFO.yaml '
            'holds an entry of it, keep also needs that key in kept_entries'
        ),
        ('remove', 'keep'),
    ),
    'unknown': (
        'a file of a kind that plan does not place',
        ('remove', 'keep'),
    ),
    'missing-code': (
        'the cache holds no episode of its code',
        (
            (
                'place it by its code, with the title of its old name; the '
                'new name can lose words of the old name, such as those from '
                'the first release word on'
            ),
            'remove',
        ),
    ),
    'two-codes': (
        (
            'a video of 2 or more episodes. Until a rule settles the case, '
            'the plan rows hold the title of the first episode, or the title '
            'of the old name when the cache lacks that episode, and a new '
            'name without such a title ends at its code or codes.'
        ),
        ('the title of the first episode', 'another title'),
    ),
    'label-title': (
        (
            'a 3D copy of an episode whose title holds no Latin letter and '
            f'no digit, or that has no title: plan refuses it{_HELD}'
        ),
        (
            (
                'keep the name until its rule holds the keys of the show '
                f'rule, a title and the label by hand{_OWN_LABEL}'
            ),
            'remove',
        ),
    ),
    'label-part': (
        (
            'a 3D copy of an episode whose title or show name holds a 3D '
            f'part, such as 3d.tab: plan or check refuses it{_HELD}'
        ),
        (
            (
                'keep the name until its rule holds the keys of the show '
                'rule, a show without a 3D part, a title without the word '
                '3D that does not start with 1 digit from 1 to 9 (and no '
                f'second digit), and the label by hand{_OWN_LABEL}'
            ),
            'remove',
        ),
    ),
    'label-twice': (
        (
            '1 of 2 or more 3D copies of an episode in 1 layout: plan '
            f'refuses copies of 1 name{_HELD}'
        ),
        (
            (
                'keep the name until its rule holds the keys of the show '
                'rule, the title of the cache and a label of its own by hand'
            ),
            'remove',
        ),
    ),
    'label-form': (
        (
            'a 3D copy whose name holds the word 3D and no layout that tidy '
            'reads, such as hsbs or tab; a plain copy beside it, if any, '
            'takes the provisional label copy1 until this copy has its '
            f'label{_HELD}'
        ),
        (
            (
                'keep the name until its rule holds the keys of the show '
                'rule, the title of the cache and the label by hand, such as '
                f'3d.hsbs{_OWN_LABEL}'
            ),
            'remove',
        ),
    ),
    'sub-episode': (
        (
            'a video whose new name has 1 digit from 1 to 9, and no second '
            'digit, directly after its episode code: Kodi reads a '
            f'sub-episode there, and plan refuses the name{_HELD}'
        ),
        (
            (
                'keep the name until its rule holds the keys of the show '
                'rule, a title by hand that does not start with such a '
                f'digit, and for a 3D copy the label by hand{_OWN_LABEL}'
            ),
            'remove',
        ),
    ),
    'orphan': (
        'a file without its video in its folder',
        (
            'remove it',
            'keep it in place, because its video comes to this folder',
        ),
    ),
    'picture': (
        f'a folder picture that the film leaves behind{_REMOVED_ROWS}',
        _HAND,
    ),
    'extra': (
        f'a file below extras/ that no rule places{_REMOVED_ROWS}',
        _HAND,
    ),
    'held-extra': (
        (
            'a file of extras/ that the rule of the extras cannot place. '
            'The cause is 1 of these: 2 files take 1 name; its name or the '
            'name of its sub folder holds no Latin letter and no digit, or '
            'holds the word sample; its '
            'extension holds a sign outside a-z and 0-9; it is an INFO.yaml; '
            'it is a subtitle or an .nfo file without its video; it follows '
            'a video that has a ruling. '
            'To place the file, act before you apply the plan: take the word '
            'sample out of its path, give 1 of the '
            'files a name with another start or another extension, or put '
            'the video beside the subtitle or the .nfo file. Then run '
            "'inspect scan' and 'tidy' again. "
            'The option keep leaves the file at its path. '
            'When the old INFO.yaml holds an entry of a video with a ruling, '
            'plan can stop. Then give the video and its key there another '
            'name.'
        ),
        ('keep', 'remove'),
    ),
    'film-file': (
        f'a file of a kind that plan does not place{_REMOVED_ROWS}',
        _HAND,
    ),
    'film-orphan': (
        (
            'a file of a film without a video of its stem in its folder'
            f'{_REMOVED_ROWS}'
        ),
        _HAND,
    ),
}
# The placement kinds of a file that follows the video of its episode.
_FOLLOWERS = frozenset(('subtitle', 'thumb'))
# The stem of a library name of an episode with words after its code, which
# group 1 holds.
_LIBRARY_STEM = re.compile(
    r'[a-z0-9.-]+?\.s[0-9]+e[0-9]+(?:-?e[0-9]+)*\.([a-z0-9.-]+)'
)
# The name of an `.nfo` file that follows no video: the `.nfo` file of a
# show or of a season.
_FOLDER_NFO = re.compile(
    rf'{re.escape(SHOW_NFO)}|season[0-9]*\.nfo', re.IGNORECASE
)
# The name of the Kodi `.nfo` file of a film, which follows no video stem.
_MOVIE_NFO = 'movie.nfo'
# The `name` value of the record of a file whose name differs from its
# plan target only in letter case.
_CASE_NAME = 'differs from the target only in case'

# The words after the held files of `extras/` in the question of a folder
# with a new name: for a file that a new name can place, and for a subtitle
# or an `.nfo` file without its video.
_HELD_WAY = (
    'cannot move along into the new folder: give the file, or its sub folder '
    'when that name is at fault, another name (a subtitle or an .nfo file '
    'takes the stem of a video beside it), or move the file out of the show '
    'or film folder'
)
_LONE_WAY = 'has no video of its own: move it out of the show or film folder'

# The way out of a folder name whose year is not the year of a film.
_YEAR_WAY = 'correct the year of the folder name'


class _Tidy:
    """The parts of the tidy of 1 title folder of a library that a show
    folder and a film folder share. A subclass gives `_folders`, `_entry`,
    `_library_name`, `_hand_way`, `_title_table`, `_folder_keys`, `_titles`,
    `_step`, `_stays` and `_case_only`, and its `question` ends with the
    question of `_Tidy`."""

    # The rule in a note of `layout_notes`: the one that takes the label.
    _LABEL_RULE = 'the rule of the video'
    # The remedy in a note of `long_name_notes`: the keys of the catalog
    # that set the new names in a show folder.
    _REMEDY = (
        'set the key title of the rule of the video, or the key show of each '
        'rule of the show, in catalog.toml to a shorter text'
    )

    def __init__(self, folder: str, batch: SaveFile, cache: Cache) -> None:
        self._folder = folder
        self._batch = batch
        self._cache = cache

    def write(self, out: Path) -> None:
        """Write the files of the tidy into the new folder `out`:
        `listing.tsv`, and `catalog.toml` and the inputs of `plan` without
        a row when the tidy has no question.

        Parameters
        ----------
        out
            A folder that does not exist, outside the library root, with a
            path without a hidden character or a backslash.

        Raises
        ------
        OSError
            The save file or the cache cannot be read, or a write fails.
        ValueError
            `out` holds a backslash or a hidden character, exists, or lies
            inside the library root, the save file names no root, the
            target is not a folder that the tidy plans, or the save file or
            the cache holds a fault.
        """
        shown = escaped(str(out))
        if shown != str(out):
            raise ValueError(
                f'--out holds a hidden character: {shown}; choose an --out '
                'path without a hidden character'
            )
        # A shell that reads a backslash inside single quotes as an escape
        # splits the printed plan command.
        if '\\' in shown:
            raise ValueError(
                f'--out holds a backslash: {shown}; choose an --out path '
                'without a backslash'
            )
        if out.exists(follow_symlinks=False):
            raise ValueError(
                f'--out exists: {escaped(str(out))}; give a new folder'
            )
        if self._inside_root(out):
            raise ValueError(
                '--out lies inside the library root '
                f'{escaped(str(self._batch.root))}; give a folder outside it'
            )
        # The files are computed before the folder exists, so that a stop
        # leaves no folder.
        self._outputs  # noqa: B018
        out.mkdir(parents=True)
        for name, text in self._outputs.items():
            write_whole(
                out / name,
                text.encode(),
                name,
                new=True,
                mode=_CLOSED_MODE if name in _CLOSED_TABLES else None,
                flags=O_NOFOLLOW,
            )

    def _inside_root(self, out: Path) -> bool:
        """Return whether `out` lies inside the library root of the save
        file: by its resolved path, or by a folder above it that is the
        root, so that another path of the root counts too.

        Raises
        ------
        ValueError
            The save file names no root, as the save file of a listing.
        """
        root = self._batch.root
        if root is None:
            raise ValueError(
                'the save file names no library root: give the save file '
                'of a library'
            )
        return out.resolve().is_relative_to(Path(root).resolve()) or any(
            _same(folder, root) for folder in out.absolute().parents
        )

    @cached_property
    def _outputs(self) -> dict[str, str]:
        """The text of each file of the tidy by its name: `listing.tsv`,
        and `catalog.toml` and the inputs of `plan` of `_NO_ROWS` when the
        tidy has no question. Raises as `_listing` and `_catalog` do."""
        return {
            'listing.tsv': ''.join(f'{line}\n' for line in self._listing),
            **(
                {}
                if self.question
                else {'catalog.toml': self._catalog, **_NO_ROWS}
            ),
        }

    @property
    def _listing(self) -> list[str]:
        """The listing line of each saved entry of the target folder and of
        its twin in `_removed/`, the 2 folders included, in the order of a
        walk. A folder line holds the size of the folder in the save file of
        `inspect scan`.

        Raises
        ------
        OSError
            The save file cannot be read.
        ValueError
            The target is not a folder that the tidy plans (`_folders`),
            the save file holds no file below it, or the save file holds
            no valid document.
        """
        if not self._files:
            raise ValueError(
                f'the save file holds no file below {escaped(self._folder)}'
            )
        return [
            f'{kind}\t{size}\t{path}'
            for kind, size, path in sorted(self._entries, key=_walk_key)
        ]

    @property
    def _files(self) -> list[str]:
        """The path of each saved file below the target folder."""
        return [
            path
            for kind, _, path in self._entries
                if kind == 'f' and _below(path, self._folders[:1])
        ]  # fmt: skip

    @cached_property
    def _entries(self) -> list[tuple[str, int, str]]:
        """The kind, the size and the path of each saved entry of the 2
        folders of `_folders` and below them."""
        return [
            entry
            for entry in self._saved
                if _below(entry[2], self._folders)
        ]  # fmt: skip

    @property
    def _saved(self) -> list[tuple[str, int, str]]:
        """The kind, the size and the path of each saved entry."""
        return [
            *(
                ('d', size, path)
                for path, size in self._batch.folder_sizes.items()
            ),
            *(('f', file.size, file.path) for file in self._batch.files),
        ]

    @property
    def question(self) -> str:
        """The `_pin_question`, else the `_extra_question`, else the question
        of a target folder that the plan of `_draft` splits, else the
        question of `_info_question`. The plan splits each folder of
        `_split_folders`. Raises as `_entry` does."""
        if self._pin_question:
            return self._pin_question
        if self._extra_question:
            return self._extra_question
        if not self._split_folders:
            return self._info_question
        if self._clash:
            return (
                f'{self._split_text}; 2 or more files take target paths that '
                'differ only in letter case, so this version cannot tidy the '
                'folder'
            )
        if self._target_in_scan:
            return (
                f'{self._split_text}; the scan holds a folder of the target '
                'name, so this version cannot tidy the folder'
            )
        return (
            f'{self._split_text}; rename each folder to its target name, '
            "then run 'inspect scan' and 'tidy' again"
        )

    @property
    def _extra_question(self) -> str:
        """The question of each file of `extras/` that cannot move along into
        a folder with a new name, or ''. The plan would leave the file in the
        old folder. The catalog that keeps each file (`_info_kept`) splits
        no folder. Raises as `_entry` does."""
        if not self._held_clauses or self._stays or self._info_kept:
            return ''
        return (
            f'question: {"; ".join(self._held_clauses)}; then run '
            "'inspect scan' and 'tidy' again"
        )

    @property
    def _held_clauses(self) -> list[str]:
        """The part of `_extra_question` for each way out that 1 or more
        files of `_held_extras` have: these files, then the way."""
        return [
            f'{", ".join(paths)} {way}'
            for way, lone in ((_HELD_WAY, False), (_LONE_WAY, True))
                if (paths := [
                    escaped(path)
                    for path in self._held_extras
                        if self._is_lone(path) == lone
                ])
        ]  # fmt: skip

    @property
    def _held_extras(self) -> list[str]:
        """Each file of `extras/` that the plan cannot place, the videos
        before the other files. A new name for a file that follows a video
        does not place it."""
        return sorted(
            (
                path
                for path, step in self._placed_steps.items()
                    if step.case == 'held-extra'
            ),
            key=lambda path: not is_video(path),
        )  # fmt: skip

    @property
    def _pin_question(self) -> str:
        """The question of a new name of the target folder that a pin gives to
        another title, or '': the next run reads the renamed folder as that
        title. Raises as `_entry` does."""
        if not self._library_name.is_of_other(self._entry):
            return ''
        question = (
            'question: a pin gives the new name of this folder to another '
            f'title (id {self._library_name.pinned_id}): when the folder of '
            'that pin is gone or has another name, give the name to the title '
            'of this folder with '
            f"'{self._library_name.pin(self._entry)}', then run tidy again; "
            f'else {self._hand_way}; tidy asks again while the old pin stays'
        )
        return printed(record_fields(question, path=self._folder))

    @property
    def _split_folders(self) -> list[tuple[str, str]]:
        """Each pair of a saved folder and the name of a folder of
        `_new_folders`, in sorted order: the 2 paths differ only in letter
        case, and so do the 2 names. A pair whose target name the scan
        holds beside the saved folder counts only when a file stays in the
        saved folder (`_unmoved_folders`)."""
        return sorted(
            (folder, new.rpartition('/')[2])
            for folder in self._batch.folders
            for new in self._new_folders
                if folder.casefold() == new.casefold()
                and folder.rpartition('/')[2] != new.rpartition('/')[2]
                and (
                    _sibling(folder, new.rpartition('/')[2])
                    not in self._batch.folders
                    or folder in self._unmoved_folders
                )
        )  # fmt: skip

    @property
    def _new_folders(self) -> frozenset[str]:
        """Each folder of each path of `_new_paths`, at every depth."""
        return frozenset(
            folder
            for path in self._new_paths
            for folder in folders_of(path)
        )  # fmt: skip

    @property
    def _new_paths(self) -> list[str]:
        """The new path of each file that the plan of `_draft` moves by
        more than letter case or creates, other than an INFO.yaml. The
        plan of the catalog writes no INFO.yaml for a folder whose videos
        the catalog keeps. The list is empty when the plan stops (`note`).
        """
        if self.note:
            return []
        return [
            row.new
            for row in self._draft_plan.rows
                if row.action in ('move', 'create')
                and row.old.casefold() != row.new.casefold()
                and not row.new.endswith('/INFO.yaml')
        ]  # fmt: skip

    @property
    def _unmoved_folders(self) -> frozenset[str]:
        """Each folder, at every depth, of the old path of each row of the
        plan of `_draft` whose new path differs from it at most in letter
        case."""
        return frozenset(
            folder
            for row in self._draft_plan.rows
                if row.new.casefold() == row.old.casefold()
            for folder in folders_of(row.old)
        )  # fmt: skip

    @property
    def _info_question(self) -> str:
        """The question of a target folder that keeps its videos and
        loses its INFO.yaml: the rename of the folder (`_info_name`), else
        the rename of the part of `_info_part`, or ''. It is '' when the
        catalog keeps the INFO.yaml (`_info_kept`)."""
        if self._info_kept:
            return ''
        if self._info_name:
            return (
                f'question: the name of {escaped(self._folder)} differs from '
                f'the target name {escaped(self._info_name)} only in letter '
                'case, and the plan removes its INFO.yaml without a new one: '
                f'rename the folder to {escaped(self._info_name)}, then run '
                "'inspect scan' and 'tidy' again"
            )
        if not self._info_part[0]:
            return ''
        return (
            f'question: the name of {escaped(self._info_part[0])} differs '
            f'from the target name {escaped(self._info_part[1])} only in '
            f'letter case, and the plan removes {escaped(self._info_path)} '
            f'without a new one{self._info_remedy}'
        )

    @property
    def _info_kept(self) -> bool:
        """Whether the catalog keeps 1 or more saved videos below the
        target folder, and each file there but the INFO.yaml, by
        `_own_paths` or by its placed step. A file under the rule of the
        extras does not count, because `_kept_extras` keeps it. The catalog
        then keeps the old INFO.yaml at `_info_path`, where the folder holds
        one. Its plan places no video, writes no INFO.yaml, and moves no
        file but the clutter of `extras/`."""
        kept = self._own_paths.union(
            path
            for path, step in self._placed_steps.items()
                if step.rule == 'keep' or step.is_kept
        )  # fmt: skip
        return any(map(is_video, kept)) and all(
            path in kept or step.rule == 'extra'
            for path, step in self._placed_steps.items()
                if path != self._info_path
        )  # fmt: skip

    @property
    def _info_name(self) -> str:
        """The name of the folder of a new INFO.yaml of the plan of
        `_draft` whose path differs from `_info_path` only in letter case,
        or ''. The catalog keeps each video of such a folder, so the plan
        of the catalog writes no INFO.yaml there. The name is empty when
        the plan stops (`note`)."""
        if self.note or self._info_path not in self._files:
            return ''
        return next(
            (
                row.new.split('/')[1]
                for row in self._draft_plan.rows
                    if row.new != self._info_path
                    and row.new.casefold() == self._info_path.casefold()
            ),
            '',
        )  # fmt: skip

    @property
    def _info_path(self) -> str:
        """The path of the INFO.yaml of the target folder."""
        return f'{self._folder}/INFO.yaml'

    @property
    def _info_part(self) -> tuple[str, str]:
        """The path and the target name of the first part of the path of
        the first video of `_placed_videos` that differs from its target
        only in letter case (`_case_part`), when the plan of `_draft`
        writes a new INFO.yaml at `_info_path` and `_own_paths` holds each
        video of `_placed_videos`; else 2 empty texts. The plan of the
        catalog then places no video and writes no INFO.yaml."""
        if (
            self.note
            or self._info_path not in self._files
            or not self._placed_videos
            or not self._own_paths.issuperset(
                old for old, _ in self._placed_videos
            )
            or not any(
                row.new == self._info_path for row in self._draft_plan.rows
            )
        ):
            return ('', '')
        return _case_part(*self._placed_videos[0])

    @property
    def _placed_videos(self) -> list[tuple[str, str]]:
        """The old and the new path of each row of the plan of `_draft`
        that moves or keeps a saved video below the target folder, but not
        of a video of `extras/`."""
        return [
            (row.old, row.new)
            for row in self._draft_plan.rows
                if row.action in ('move', 'keep')
                and row.old in self._placed_steps
                and is_video(row.old)
                and not self._in_extras(row.old)
        ]  # fmt: skip

    @property
    def _info_remedy(self) -> str:
        """The tail of the question of `_info_part`: the rename of the
        part, or no remedy when the scan holds the folder of
        `_info_target`. For a video, the rename also covers its key in the
        old INFO.yaml."""
        if self._info_target in self._batch.folders:
            return (
                '; the scan holds a folder of the target name, so this '
                'version cannot tidy the folder'
            )
        if is_video(self._info_part[0]):
            return (
                f': rename it to {escaped(self._info_part[1])} and each '
                'other file of the stem '
                f'{escaped(self._part_name.rpartition(".")[0])} to the stem '
                f'{escaped(self._info_part[1].rpartition(".")[0])}, rename '
                f'the key {escaped(self._part_name)} to '
                f'{escaped(self._info_part[1])} in '
                f'{escaped(self._info_path)} and in its text copy, under '
                'crc32 and also under files when files holds that key, then '
                "run 'inspect scan' and 'tidy' again"
            )
        return (
            f': rename it to {escaped(self._info_part[1])}, then run '
            "'inspect scan' and 'tidy' again"
        )

    @property
    def _info_target(self) -> str:
        """The target path of the part of `_info_part`."""
        return _sibling(*self._info_part)

    @property
    def _part_name(self) -> str:
        """The name of the part of `_info_part`."""
        return self._info_part[0].rpartition('/')[2]

    @property
    def _clash(self) -> bool:
        """Whether 2 or more rows of the plan of `_draft` take paths that
        differ only in letter case: 2 keys of `_target_keys` are equal, or
        a key meets a kept path of `_kept_keys`. As in `check`, 2 kept
        paths do not meet, because both files stay."""
        return any(
            count > 1 or key in self._kept_keys
            for key, count in Counter(self._target_keys).items()
        )

    @property
    def _target_keys(self) -> list[str]:
        """The new path of each row of the plan of `_draft` that has one,
        with its letter case folded, other than the row of a file of
        `_kept_paths`."""
        return [
            row.new.casefold()
            for row in self._draft_plan.rows
                if row.new
                and row.old not in self._kept_paths
        ]  # fmt: skip

    @property
    def _kept_paths(self) -> frozenset[str]:
        """The old path of each file that the plan of the catalog keeps:
        each path of `_own_paths` and of each `keep` row of the plan of
        `_draft`."""
        return self._own_paths.union(
            row.old
            for row in self._draft_plan.rows
                if row.action == 'keep'
        )  # fmt: skip

    @property
    def _kept_keys(self) -> frozenset[str]:
        """Each path of `_kept_paths` with its letter case folded."""
        return frozenset(path.casefold() for path in self._kept_paths)

    @property
    def _target_in_scan(self) -> bool:
        """Whether the scan holds the target folder of a folder of
        `_split_folders` beside that folder."""
        return any(
            _sibling(folder, name) in self._batch.folders
            for folder, name in self._split_folders
        )

    @property
    def _split_text(self) -> str:
        """The split question up to its remedy: each folder of
        `_split_folders` with its target name."""
        return (
            'question: the plan puts a file into a folder whose name '
            'differs only in letter case from a folder of the scan: '
        ) + ', '.join(
            f'{escaped(folder)} (target name {escaped(name)})'
            for folder, name in self._split_folders
        )

    @property
    def _catalog(self) -> str:
        """The catalog as TOML text: the ruling tables, the rule of each
        file that needs a rule of its own, the rule of the extras, then the
        rule of the title folder. Raises as `_entry` does."""
        return '\n'.join(
            [
                *self._ruling_tables,
                *self._file_tables,
                *self._extras_tables(self._steps),
                self._title_table,
            ]
        )

    @property
    def _ruling_tables(self) -> list[str]:
        """The `[[ruling]]` table of each file of `_rulings`."""
        return [
            _ruling_table(
                ruling,
                path,
                self._steps[path].case,
                self._recommendation(path),
            )
            for path, ruling in self._rulings.items()
        ]

    @cached_property
    def _rulings(self) -> dict[str, str]:
        """The ruling id of each file whose step has a case, by path: the
        case, a dot, and the count of the files of that case so far."""
        counts: Counter[str] = Counter()
        rulings = {}
        for path, step in self._steps.items():
            if step.case:
                counts[step.case] += 1
                rulings[path] = f'{step.case}.{counts[step.case]}'
        return rulings

    @cached_property
    def _steps(self) -> dict[str, '_Step']:
        """The step of each saved file below the target folder, in the
        order of a walk: `_nomedia_step` for a file of `_nomedia`, `keep`
        for a file of `_kept_extras`, the placed step of each other extra
        and of a file that a `keep` rule holds, `keep` when the plan of the
        placed steps leaves the file at its own path, `_info_step` for the
        old INFO.yaml, and else its placed step."""
        return {
            path: (
                self._nomedia_step(path)
                if path in self._nomedia
                else _Step('keep', _KEEP)
                if path in self._kept_extras
                else step
                if step.rule == 'extra' or step.is_kept
                else _Step('keep', _KEEP)
                if path in self._own_paths
                else self._info_step
                if path == self._info_path
                else step
            )
            for path, step in self._placed_steps.items()
        }

    def _nomedia_step(self, path: str) -> '_Step':
        """Return the step of the file `path` of `_nomedia`, which gets no
        rule: `remove` when `_removed_paths` holds it, else `keep`."""
        return _Step('remove' if path in self._removed_paths else 'keep')

    @cached_property
    def _removed_paths(self) -> frozenset[str]:
        """The old path of each `remove` row of the plan of `_draft`. It
        holds no path when the plan stops (`note`)."""
        if self.note:
            return frozenset()
        return frozenset(
            row.old
            for row in self._draft_plan.rows
                if row.action == 'remove'
        )  # fmt: skip

    @cached_property
    def _own_paths(self) -> frozenset[str]:
        """The path of each file that the plan of `_draft` moves onto its
        own path, letter case ignored, of each file except a video or a
        file of `_is_ruled` that it keeps at its own path, and of each saved
        `.nfo` file with the name of a video of `_own_videos`. It holds no
        path when the plan stops (`note`).
        """
        if self.note:
            return frozenset()
        return frozenset(
            row.old
            for row in self._draft_plan.rows
                if row.action in ('move', 'keep')
                and row.old.casefold() == row.new.casefold()
                and (
                    row.action == 'move'
                    or not (is_video(row.old) or self._is_ruled(row.old))
                )
        ).union(
            path
            for path in self._files
                if path.lower().endswith('.nfo')
                and path.rpartition('.')[0] in self._own_videos
        )  # fmt: skip

    def _is_ruled(self, path: str) -> bool:
        """Return whether the rule of the title folder places the file
        `path`, which the plan of `_draft` keeps at its own path: a text
        subtitle, because only `plan` reads whether it is an ASS script, but
        not a subtitle of a video that the catalog keeps (`_case_starts`)."""
        return is_text_subtitle(path) and not path.casefold().startswith(
            self._case_starts
        )

    @cached_property
    def _case_starts(self) -> tuple[str, ...]:
        """The path of each video that the plan of `_draft` moves to a path
        that differs only in letter case, up to the dot of its extension,
        with its letter case folded."""
        return tuple(
            f'{row.old.rpartition(".")[0]}.'.casefold()
            for row in self._draft_plan.rows
                if row.action == 'move'
                and is_video(row.old)
                and row.old.casefold() == row.new.casefold()
        )  # fmt: skip

    @cached_property
    def note(self) -> str:
        """The note of a plan of `_draft` that stops: `note:` and its stop
        text, or ''."""
        try:
            self._draft_plan.rows  # noqa: B018
        except ValueError as stop:
            return (
                'note: tidy keeps no file at its own path, because the plan '
                f'of the catalog stops: {stop}'
            )
        return ''

    @cached_property
    def _draft_plan(self) -> Library:
        """The plan of the listing under `_draft`, as `plan` makes it
        without streams, CRC32 results and texts."""
        return Library(
            Listing(self._listing),
            Catalog(self._draft),
            StreamTable(_NO_STREAMS),
            DamageRecord([]),
            Crc32Table(_NO_CRC32, Path('crc32.tsv')),
            _no_text,
            '',
        )

    @property
    def _draft(self) -> str:
        """The catalog of the placed steps without rulings, as TOML text:
        the rule of each file that needs a rule of its own, the rule of the
        extras, then the rule of the title folder."""
        return '\n'.join(
            [
                *self._draft_tables,
                *self._extras_tables(self._placed_steps),
                self._title_table,
            ]
        )

    @property
    def _draft_tables(self) -> list[str]:
        """The rule of each file whose placed step has keys, without a
        ruling."""
        return [
            _rule_table(path, step.keys, '')
            for path, step in self._placed_steps.items()
                if step.keys
        ]  # fmt: skip

    @cached_property
    def _placed_steps(self) -> dict[str, '_Step']:
        """The step of each saved file below the target folder from its
        placement (`_placed_step`), in the order of a walk."""
        return {
            path: self._placed_step(path)
            for path in sorted(self._files, key=lambda path: path.split('/'))
        }

    def _placed_step(self, path: str) -> '_Step':
        """Return the step of the saved file `path` below the target folder
        from its placement. A file of `_nomedia` gets `keep` without a
        rule."""
        if path in self._nomedia:
            return _Step('keep')
        if self._is_extra(path):
            if self._keeps_extra(path):
                return _Step('keep', _KEEP)
            return _Step('extra')
        return self._step(path)

    def _keeps_extra(self, path: str) -> bool:
        """Return whether an extra of the path `path` gets `keep` in place
        of the rule of the extras: the target folder differs from its new
        name only in letter case, and `plan` does not move the file out.
        Under the rule, `plan` gives such an extra a new name."""
        return (
            self._stays
            and self._case_only(path)
            and not self._is_clutter(path)
        )

    @cached_property
    def _kept_extras(self) -> frozenset[str]:
        """The path of each file under the rule of the extras that gets
        `keep` beside the old INFO.yaml: none unless `_info_kept` holds,
        and no file that `plan` moves out."""
        if not self._info_kept:
            return frozenset()
        return frozenset(
            path
            for path, step in self._placed_steps.items()
                if step.rule == 'extra'
                and not self._is_clutter(path)
        )  # fmt: skip

    def _is_clutter(self, path: str) -> bool:
        """Return whether `plan` moves the file `path` of `extras/` out by
        its name. An `.nfo` file with the stem of a saved video does not
        count, because `plan` finds no video of a Kodi `.nfo` file when a
        `keep` rule holds the video."""
        stem, _, extension = path.rpartition('.')
        if extension.lower() == 'nfo' and stem in self._videos:
            return False
        return self._extra_placement(path).kind == 'remove'

    @cached_property
    def _nomedia(self) -> frozenset[str]:
        """The path of each saved `.nomedia` file below the target folder.
        `plan` decides on such a file when no rule matches it."""
        return frozenset(
            path for path in self._files if path.endswith('/.nomedia')
        )

    @cached_property
    def _own_videos(self) -> frozenset[str]:
        """The path without extension of each video that the plan of
        `_draft` leaves at its own path, letter case ignored."""
        return frozenset(
            row.old.rpartition('.')[0]
            for row in self._draft_plan.rows
                if row.old.casefold() == row.new.casefold()
                and is_video(row.old)
        )  # fmt: skip

    @property
    def _info_step(self) -> '_Step':
        """The step of the old INFO.yaml: `keep` when `_info_kept` holds,
        and else `_placed_info_step`. Where `_entries_line` is not '' and
        the folder `_stays`, the keys of that placed step end with that line
        as a TOML comment."""
        if self._info_kept:
            return _Step('keep', _KEEP)
        if not self._entries_line or not self._stays:
            return self._placed_info_step
        return self._placed_info_step._replace(
            keys=f'{self._placed_info_step.keys}# {self._entries_line}\n'
        )

    @property
    def _placed_info_step(self) -> '_Step':
        """The placed step of the old INFO.yaml."""
        return self._placed_steps[self._info_path]

    def _recommendation(self, path: str) -> str:
        """Return the recommended option of the ruling of the saved file
        `path`: the first option of its case."""
        return _CASES[self._steps[path].case][1][0]

    @property
    def _file_tables(self) -> list[str]:
        """The rule of each file whose step has keys, with its ruling."""
        return [
            _rule_table(path, step.keys, self._rulings.get(path, ''))
            for path, step in self._steps.items()
                if step.keys
        ]  # fmt: skip

    def _extras_tables(self, steps: dict[str, '_Step']) -> list[str]:
        """Return the rule of the extras, or no rule when it places no file
        of `steps`."""
        placed = any(step.rule == 'extra' for step in steps.values())
        return [self._extras_table] if placed else []

    @property
    def _extras_table(self) -> str:
        """The rule of the files below `extras/` of the target folder: the
        keys of the rule of the title folder and `extra = true`. Raises as
        `_entry` does."""
        return (
            f'[[rule]]\nmatch = {self._pattern(f"{self._folder}/extras")}\n'
            f'{self._folder_keys}extra = true\n'
        )

    @cached_property
    def records(self) -> list[list[str]]:
        """The fields of 1 `file` record per listed file, in listing order,
        then of 1 `ruling` record per ruling. Raises as `_catalog` does."""
        return [
            *map(self._file_record, self._listed),
            *map(self._ruling_record, self._rulings),
        ]

    @property
    def _listed(self) -> list[str]:
        """The path of each file of the listing, in listing order."""
        return [
            path
            for kind, _, path in sorted(self._entries, key=_walk_key)
                if kind == 'f'
        ]  # fmt: skip

    def _file_record(self, path: str) -> list[str]:
        """Return the fields of the `file` record of the listed file
        `path`: its step word, its ruling id when it has one, the `name`
        field of a file of `_case_paths`, and the field `renamed=yes` of a
        video of `_renamed`. A file of the twin folder in `_removed/` has
        the step word `removed`."""
        step = self._steps.get(path, _Step('removed'))
        return record_fields(
            'file',
            path=path,
            rule=step.rule,
            ruling=self._rulings.get(path),
            name=_CASE_NAME if path in self._case_paths else None,
            renamed='yes' if path in self._renamed else None,
        )

    @cached_property
    def _case_paths(self) -> frozenset[str]:
        """The path of each file of `_own_paths` whose stem is in
        `_case_stems`, and of each file that its own step keeps in a
        folder that `_stays`, where `_case_only` holds. The plan target of
        such a file, or of its video for an `.nfo` file, differs from it
        only in letter case."""
        return frozenset(
            path
            for path in self._own_paths
                if path.rpartition('.')[0] in self._case_stems
        ).union(
            path
            for path, step in self._placed_steps.items()
                if step.rule == 'keep'
                and self._stays
                and self._case_only(path)
        )  # fmt: skip

    @cached_property
    def _case_stems(self) -> frozenset[str]:
        """The path without extension of each file that the plan of
        `_draft` moves to a path that differs only in letter case."""
        return frozenset(
            row.old.rpartition('.')[0]
            for row in self._draft_plan.rows
                if row.old != row.new
                and row.old.casefold() == row.new.casefold()
        )  # fmt: skip

    @cached_property
    def _renamed(self) -> frozenset[str]:
        """The path of each video that the plan of `_draft` moves to a new
        name or a new folder, letter case ignored. It holds no path when the
        plan stops (`note`)."""
        if self.note:
            return frozenset()
        return frozenset(
            row.old
            for row in self._draft_plan.rows
                if row.action == 'move'
                and is_video(row.old)
                and row.old.casefold() != row.new.casefold()
        )  # fmt: skip

    def _ruling_record(self, path: str) -> list[str]:
        """Return the fields of the `ruling` record of the file `path`."""
        case = self._steps[path].case
        return record_fields(
            'ruling',
            id=self._rulings[path],
            path=path,
            case=case,
            recommendation=self._recommendation(path),
        )

    @cached_property
    def counts(self) -> Counter[str]:
        """The count of the records of each kind, such as `file`. Raises as
        `records` does."""
        return Counter(fields[0] for fields in self.records)

    @property
    def case_only_count(self) -> int:
        """The count of the files whose name differs from their plan
        target only in letter case, which the catalog keeps. Raises as
        `records` does."""
        return len(self._case_paths)

    @property
    def renamed_count(self) -> int:
        """The count of the videos that the plan of `_draft` gives a new
        name or a new folder. Raises as `records` does."""
        return len(self._renamed)

    @property
    def entries_note(self) -> str:
        """The note that tells the user to remove the # before the line of
        `_entries_line` in catalog.toml, or to keep the old INFO.yaml of a
        folder that gets a new name, or ''. Raises as `records` does."""
        if not self._entries_line:
            return ''
        if not self._stays:
            return (
                'note: if plan stops on kept videos without kept entries, '
                'write action = "keep" in place of action = "remove" in the '
                f'rule of {escaped(self._info_path)} in catalog.toml, then '
                'run plan again: the file stays in the old folder with the '
                'kept videos'
            )
        return (
            'note: if plan stops on kept videos without kept entries, '
            f'remove the # before {self._entries_line} in the rule of '
            f'{escaped(self._info_path)} in catalog.toml, then run plan '
            'again; where the old entry has an episode code or a range key '
            'over kept videos only, put that key in place of the file name; '
            'for a range key that also covers a placed video, the stop of '
            'plan names the step'
        )

    @property
    def _entries_line(self) -> str:
        """The `kept_entries` line with the file name of each video of
        `_kept_names` as a TOML text. It is '' when the catalog keeps the
        old INFO.yaml, the folder holds none, or no video keeps its path."""
        if (
            self._info_kept
            or self._info_path not in self._files
            or not self._kept_names
        ):
            return ''
        return entries_line(self._kept_names)

    @property
    def _kept_names(self) -> list[str]:
        """The file name of each video of `_own_paths` and of each video
        outside `extras/` that its placed step keeps, in sorted order."""
        return sorted(
            path.rpartition('/')[2]
            for path, step in self._placed_steps.items()
                if is_video(path)
                and (
                    path in self._own_paths
                    or (step.is_kept and not self._in_extras(path))
                )
        )  # fmt: skip

    @property
    def long_name_notes(self) -> list[str]:
        """The note of the hand step for each video of `long_videos`,
        with the remedy `_REMEDY`. Raises as `records` does."""
        return [
            f'note: a new name of {escaped(video)} or of a file that follows '
            f'it passes {NAME_LIMIT} bytes, which check refuses: '
            f'{self._REMEDY}, then run plan again{self._long_name_way(video)}'
            for video in self.long_videos
        ]

    def _long_name_way(self, video: str) -> str:
        """Return the words of a second remedy for the long name of the
        video `video`, or ''."""
        return ''

    @property
    def long_videos(self) -> list[str]:
        """The old path of each video of the plan of `_draft` whose new
        path is long (`_is_long`), in plan order. It holds no path when
        the plan stops (`note`)."""
        if self.note:
            return []
        return [
            row.old
            for row in self._draft_plan.rows
                if is_video(row.old) and self._is_long(row.new)
        ]  # fmt: skip

    @property
    def symbol_notes(self) -> list[str]:
        """The `symbol_note` of each title of `_titles` that loses a
        symbol, each once. Raises as `records` does."""
        return [
            note
            for title, key in dict.fromkeys(self._titles)
                if (note := symbol_note(title, key))
        ]  # fmt: skip

    @property
    def layout_notes(self) -> list[str]:
        """The note of the videos of `_loose_layouts`, or no note. Raises as
        `records` does."""
        words = self._loose_layouts
        if not words:
            return []
        lack = (
            '1 new name lacks'
            if len(words) == 1
            else f'{len(words)} new names lack'
        )
        videos = [f'{escaped(path)} ({word})' for path, word in words.items()]
        label = label_3d(f'3d.{next(iter(words.values()))}')
        return [
            (
                f'note: {lack} a layout word that stands without 3D in the '
                f'old name: {first_of(videos, KEY_COUNT)}; to keep such a '
                f'word as a 3D label, set the key label of {self._LABEL_RULE} '
                f'in catalog.toml, such as {_label_key(label).strip()}, then '
                'run plan'
            )
        ]

    @property
    def whole_title_notes(self) -> list[str]:
        """The note of each video of `_renamed` whose title leaves out the
        part markers of its episodes, or of each such video of `_steps`
        when the plan stops (`note`). Raises as `records` does."""
        return [
            f"note: the video '{escaped(path)}' of {step.parts} episodes "
            f'{"by its line episodes " if step.by_line else ""}takes the '
            f"title '{visible(step.title)}', without its part markers"
            for path, step in self._steps.items()
                if step.parts
                and (self.note or path in self._renamed)
        ]  # fmt: skip

    @property
    def code_notes(self) -> list[str]:
        """The notes on the episode codes of the videos of a show, or no
        note."""
        return []

    @property
    def part_notes(self) -> list[str]:
        """The notes of the parts of an episode, each with its values in
        fields after a tab: none for a film."""
        return []

    @property
    def actor_notes(self) -> list[str]:
        """The notes on the actor images of a film, or no note."""
        return []

    @property
    def image_notes(self) -> list[str]:
        """The note of the images of `_image_pairs`, which `check` refuses,
        or no note. Raises as `records` does."""
        if not self._image_pairs:
            return []
        return [
            'note: check refuses a new image beside a kept image of the same '
            'stem: '
            + '; '.join(
                f'{escaped(old)} takes the new path {escaped(new)} beside '
                f'{escaped(kept)}'
                for old, new, kept in self._image_pairs
            )
            + "; give 1 image of each pair a rule with action = 'remove' "
            'above the other rules in catalog.toml, then run plan'
        ]

    @property
    def _image_pairs(self) -> list[tuple[str, str, str]]:
        """The old and the new path of each image that the plan of `_draft`
        gives a new path, with the path of a kept image of the same new stem
        and another extension, letter case ignored. It holds no image when
        the plan stops (`note`)."""
        if self.note:
            return []
        return [
            (row.old, row.new, kept.old)
            for row in self._draft_plan.rows
                if row.action == 'move'
                and _image_key(row.new)
                and row.old.casefold() != row.new.casefold()
            for kept in self._draft_plan.rows
                if kept.old.casefold() == kept.new.casefold()
                and kept.old.casefold() != row.new.casefold()
                and _image_key(kept.old) == _image_key(row.new)
        ]  # fmt: skip

    def _is_long(self, new: str) -> bool:
        """Return whether `_long_paths` holds the new path `new` of a video
        or the new path of a file that follows it: the stem of `new`, then
        `.` or `-`."""
        stem = new.rpartition('.')[0]
        prefixes = (f'{stem}.', f'{stem}-')
        return any(path.startswith(prefixes) for path in self._long_paths)

    @cached_property
    def _long_paths(self) -> list[str]:
        """The new path of each row of the plan of `_draft` that holds a
        name past `NAME_LIMIT` bytes, as `check` measures it."""
        return [
            row.new
            for row in self._draft_plan.rows
                if long_names(row.new)
        ]  # fmt: skip

    @property
    def _name(self) -> str:
        """The name of the target folder."""
        return self._folder.partition('/')[2]

    def _is_extra(self, path: str) -> bool:
        """Return whether the rule of the extras places the saved file
        `path` of `extras/`. It places no file of a sample folder, no
        `INFO.yaml`, no file of `_is_lone`, and no file without a name of its
        own (`_named_extras`). A file that follows a video goes with that
        video. A file of `_keeps_extra` keeps its path, so it does not need
        its video or a name of its own."""
        if not self._in_extras(path) or _in_folder(path, ('sample',)):
            return False
        kind = self._extra_placement(path).kind
        if kind == 'unplanned':
            return False
        if self._keeps_extra(path):
            return True
        if self._is_lone(path) or path not in self._named_extras:
            return False
        if kind == 'subtitle':
            return self._is_extra(self._subtitle_video(path))
        video = self._stem_video(path)
        return not video or self._is_extra(video)

    def _is_lone(self, path: str) -> bool:
        """Return whether the file `path` of `extras/` is a subtitle or an
        `.nfo` file without its video."""
        if path.lower().endswith('.nfo'):
            # The `tvshow.nfo` of a show has a kind of its own and follows no
            # video.
            nfo = Placement(path, self._extras_rule, movie_nfo=True)
            return nfo.kind == 'nfo' and not self._stem_video(path)
        subtitle = self._extra_placement(path).kind == 'subtitle'
        return subtitle and not self._subtitle_video(path)

    @cached_property
    def _named_extras(self) -> frozenset[str]:
        """The path of each file of `extras/` whose name in the new plan
        (`_extra_key`) is not empty and belongs to no other file there.
        `plan` stops at 2 files of 1 new name."""
        keys = {
            path: self._extra_key(path)
            for path in self._files
                if self._in_extras(path)
                and not _in_folder(path, ('sample',))
        }  # fmt: skip
        counts = Counter(keys.values())
        return frozenset(
            path for path, key in keys.items() if key and counts[key] == 1
        )

    def _extra_key(self, path: str) -> str:
        """Return the text of the file `path` of `extras/` that no other
        file there may share: the new file name of a video, which is its key
        in the INFO.yaml, or the new path of another file. A file that `plan`
        moves out gives its old path. In a folder that keeps its name, a
        subtitle and an `.nfo` file give their old path too. In a folder with
        a new name, `plan` writes their extension in lower case and gives the
        `.nfo` file the stem of its video, so the text does so. The new path of
        another file in such a folder has its letter case folded, because a
        dot file keeps its capital letters. The text is '' for a file whose
        new name holds no letter and no digit, or whose path changes to one
        with a word `sample` that the folder does not hold: `check` refuses
        that path."""
        placement = self._extra_placement(path)
        extension = path.rpartition('.')[2].lower()
        if placement.kind == 'subtitle' or extension == 'nfo':
            stem = (self._stem_video(path) or path).rpartition('.')[0]
            return path if self._stays else f'{stem}.{extension}'
        if placement.kind == 'remove':
            return path
        folder = rule_folder(self._extras_rule)
        try:
            new = extra_path(folder, placement)
        except ValueError:
            return ''
        if new != path and holds_sample(new) and not holds_sample(folder):
            return ''
        if placement.kind != 'extra':
            return new if new == path else new.casefold()
        return new.rpartition('/')[2]

    def _stem_video(self, path: str) -> str:
        """Return the video that the image or the `.nfo` file `path` of
        `extras/` follows by its stem, or ''."""
        placement = self._extra_placement(path)
        if path.lower().endswith('.nfo'):
            stem = path.rpartition('.')[0]
        elif placement.kind in IMAGE_FOLLOWERS:
            stem = placement.image_owner
        else:
            return ''
        return self._stem_videos.get(stem, '')

    @cached_property
    def _stem_videos(self) -> dict[str, str]:
        """The path of each video of `_folder_videos` by its path without
        the extension. Of 2 videos with 1 such path, the first in the save
        file counts."""
        return {
            video.rpartition('.')[0]: video
            for videos in self._folder_videos.values()
            for video in reversed(videos)
        }

    def _in_extras(self, path: str) -> bool:
        """Return whether the saved file `path` lies below `extras/` of the
        target folder."""
        return path.startswith(f'{self._folder}/extras/')

    def _extra_placement(self, path: str) -> Placement:
        """Return the placement of the saved file `path` under the rule of
        the extras."""
        return Placement(path, self._extras_rule, listed_videos=self._videos)

    @cached_property
    def _extras_rule(self) -> Rule | None:
        """The rule of `_extras_table`, as `plan` reads it."""
        return Catalog(self._extras_table).rule(f'{self._folder}/extras/')

    def _subtitle_video(self, path: str) -> str:
        """Return the video that `plan` finds for the subtitle `path` of
        `extras/`, or ''."""
        base, key, in_subs = SubtitlePath.of(path)
        return matching_video(
            self._folder_videos.get(base, []),
            path.rpartition('/')[2].rpartition('.')[0],
            key,
            in_subs,
            by_episode=False,
        )

    @cached_property
    def _folder_videos(self) -> dict[str, list[str]]:
        """The path of each video of `_files` by its folder, in the order
        of the save file."""
        videos: dict[str, list[str]] = {}
        for path in self._files:
            if is_video(path):
                videos.setdefault(path.rpartition('/')[0], []).append(path)
        return videos

    def _pattern(self, folder: str) -> str:
        """Return the match of each path below `folder` except a file of
        `_nomedia`, as a TOML value."""
        skipped = r'(?!(?:.*/)?\.nomedia\Z)' if self._nomedia else ''
        return toml_value(f'^{re.escape(folder)}/{skipped}')

    @cached_property
    def _videos(self) -> frozenset[str]:
        """The path of each saved video below the target folder without
        its extension, the form of a listed video of `Placement`."""
        return frozenset(self._stem_videos)

    def _owner(self, name: str) -> str:
        """Return the other folder of `_other_folders` whose name has the
        library name `name`, case ignored, or ''."""
        return next(
            (
                folder
                for folder in self._other_folders
                    if _folder_name(folder) == name
            ),
            '',
        )  # fmt: skip

    @property
    def _other_folders(self) -> list[str]:
        """Each other folder of the save file directly in the side folder
        of the target folder."""
        return [
            folder
            for folder in self._batch.folders
                if folder.count('/') == 1
                and folder.startswith(f'{self._side}/')
                and folder != self._folder
        ]  # fmt: skip

    @property
    def _side(self) -> str:
        """The side folder of the target folder, such as `shows`."""
        return self._folder.partition('/')[0]


class Tidy(_Tidy):
    """The tidy of 1 show folder of a library, such as `shows/x`, from the
    save file of the library and the TMDb cache. `read_text` reads a text
    copy, by its old path, the most bytes that the read takes, and its size
    or None for any size.
    `titles` is the choice of the episode titles, `held` or `database`, or
    None. `codes` is the choice of the videos of 2 or more episodes that keep
    their codes: `held`, `first`, or `all` (`_kept_count`)."""

    def __init__(
        self,
        folder: str,
        batch: SaveFile,
        cache: Cache,
        *,
        read_text: Callable[[str, int, int | None], str] | None = None,
        titles: str | None = None,
        codes: str = 'held',
    ) -> None:
        super().__init__(folder, batch, cache)
        self._read_text = read_text
        self._title_choice = titles
        self._code_choice = codes

    @property
    def _folders(self) -> tuple[str, str]:
        """The target folder and its twin in `_removed/`.

        Raises
        ------
        ValueError
            The target is not a folder directly in a side folder of
            `_SIDES`.
        """
        if self._side not in _SIDES or not self._name or '/' in self._name:
            raise ValueError(
                f'tidy takes a folder shows/<name>: {escaped(self._folder)}'
            )
        return (self._folder, f'_removed/{self._folder}')

    @property
    def question(self) -> str:
        """The question of a show that the cache does not answer, or the
        question of `_Tidy`.

        Raises
        ------
        OSError
            The cache cannot be read.
        ValueError
            The cache holds a fault.
        """
        try:
            self._entry  # noqa: B018
        except Miss:
            if question := self._show_folder.question:
                return printed(record_fields(question, path=self._folder))
            if not _folder_name(self._folder):
                return _rename_question(self._folder)
            fields = record_fields(
                'question: the cache holds no single show for the folder: '
                f'{self._lookup_way}pin 1 show with '
                f"'{pin_command(self._name, replace=self._is_pinned)}'",
                path=self._folder,
            )
            return printed(fields)
        if not self._show:
            return (
                f"question: the title '{visible(self._entry.title)}' of the "
                f'show of {escaped(self._folder)} gives no folder name, as '
                'it holds no Latin letter and no digit: write the rule of '
                'the show by hand'
            )
        if self._namesake:
            fields = record_fields(
                f'question: the show takes the name {self._show} of another '
                f'show folder: {self._owner_way}',
                path=self._folder,
                other=self._namesake,
            )
            return printed(fields)
        if self._name_question:
            return self._name_question
        if self._title_question:
            return self._title_question
        if self._undecided:
            return (
                'question: tidy cannot tell the video of '
                f'{escaped(self._undecided)}, because a video keeps its '
                'name: give the file the stem of its video, then run '
                "'inspect scan' and 'tidy' again"
            )
        return super().question

    @property
    def _lookup_way(self) -> str:
        """The lookup of the show by its name, as the first of 2 ways, or
        '' for a year beside a title without a form, such as `!!.2001`: only
        a pin finds the show of that name. Beside such a pin, the show lacks
        its cache entry, which the lookup gives."""
        if not (self._is_pinned or FolderName(self._name).words):
            return ''
        return (
            f"look up the show '{slug(self._name)}' and hand over the answer "
            "with 'lookup take', or "
        )

    @property
    def _is_pinned(self) -> bool:
        """Whether the cache holds a pin of the folder name."""
        return self._cache.is_pinned('tv', self._name)

    @property
    def _owner_way(self) -> str:
        """The way out of a name that `_namesake` holds (`_shared_way`):
        that name is also the pin name of the other folder."""
        return _shared_way(
            'show',
            (self._show_pin(self._name), self._show_pin(self._show)),
            self._namesake_show.holds(self._entry),
            is_certain=self._is_one_show,
        )

    def _show_pin(self, name: str) -> str:
        """Return the command that pins the show name `name`, where `<id>`
        stands for the TMDb id to give. It replaces a pin of that name."""
        is_pinned = self._cache.is_pinned('tv', name)
        return pin_command(name, replace=is_pinned)

    @property
    def _namesake_show(self) -> ShowFolder:
        """The show that the cache finds by the name of `_namesake`."""
        return ShowFolder(self._namesake.partition('/')[2], self._cache)

    @property
    def _is_one_show(self) -> bool:
        """Whether the target folder and `_namesake`, which holds the show,
        hold 1 show for certain: a pin of each whole name tells the show, or
        for `_namesake` its year. Raises as `_entry` does."""
        return self._cache.is_pinned('tv', self._name) and (
            self._cache.is_pinned('tv', self._show)
            or _is_year(self._namesake_show.year, self._entry)
        )

    @property
    def _library_name(self) -> LibraryName:
        """The name that the tidy gives the show folder. Raises as `_entry`
        does."""
        return LibraryName(self._show, 'tv', self._cache)

    @property
    def _hand_way(self) -> str:
        """The steps that give the show another name by hand. Raises as
        `_entry` does."""
        return (
            'write the rule of the show by hand, with another show name, and '
            f"pin that name with '{self._hand_pin}'"
        )

    @property
    def _hand_pin(self) -> str:
        """The command that pins a name by hand to the show. Raises as
        `_entry` does."""
        return pin_command(None, self._entry.id)

    @property
    def _undecided(self) -> str:
        """The first subtitle or thumb under the show rule that can follow
        a video of `_held_stems` and that does not name its video alone, or
        ''. `plan` reads no kept video there, so it gives such a file to
        another video."""
        for path, step in self._placed_steps.items():
            placement = self._placement(path)
            if step.rule != 'show' or placement.kind not in _FOLLOWERS:
                continue
            beside = self._folder_stems.get(_code(path, placement)[0])
            named = self._named_stems(path)
            if self._held_stems & set(named or beside or self._stem_codes):
                return path
        return ''

    @property
    def _name_question(self) -> str:
        """The `ShowFolder.name_question` of the target folder, or ''. Raises
        as `_entry` does."""
        return printed(
            self._show_folder.name_question(
                self._entry, self._other_names, self._named_videos
            )
        )

    @property
    def _title_question(self) -> str:
        """The question of a show with a video of `_open_titles`, or ''.
        The saved INFO.yaml can hold the choice of the titles. The question
        asks for that choice when the run neither has it nor reads the
        file."""
        known = self._title_choice or self._read_text is not None
        if (
            known
            or self._info_path not in self._files
            or not self._open_titles
        ):
            return ''
        return (
            'question: the choice of the titles can change the name of '
            f'{len(self._open_titles)} of the videos, and tidy did not read '
            'the INFO.yaml of the show: give --texts, or --titles held, or '
            '--titles database'
        )

    @property
    def _differ_text(self) -> str:
        """The count of the videos of `_open_titles` in words, with the 1 or 2
        causes that open their titles."""
        count = len(self._open_titles)
        noun, has = 'held titles differ', 'have'
        if count == 1:
            noun, has = 'held title differs', 'has'
        text = f'{count} {noun} from the database'
        if count == len(self._other_titles):
            return text
        return f'{text} or {has} a code that the cache lacks'

    @property
    def _given_text(self) -> str:
        """The title that the plan gives the videos of `_open_titles` in a
        show that does not keep its held titles."""
        text = 'the database title'
        if len(self._open_titles) == len(self._other_titles):
            return text
        return (
            f'{text}, or for such a code the words of the old name before its '
            'first release word or its label'
        )

    @cached_property
    def _other_titles(self) -> list[str]:
        """The path of each video of `_episode_videos` whose held title
        differs from its database title (`_title_differs`)."""
        return [
            path
            for path in self._episode_videos
                if self._title_differs(path)
        ]  # fmt: skip

    @property
    def _episode_videos(self) -> list[str]:
        """The path of each saved video, but not of an extra or of a
        sample."""
        return [
            path
            for path in self._files
                if is_video(path)
                and not self._in_extras(path)
                and not _in_folder(path, ('sample',))
        ]  # fmt: skip

    @cached_property
    def _open_titles(self) -> list[str]:
        """The path of each video of `_episode_videos` whose name the choice
        of the titles can change: it holds a title, and the cache gives
        another title or lacks an episode of its code."""
        return [
            path
            for path in self._episode_videos
                if self._held_title(path, self._placement(path))
                and (
                    self._title_differs(path)
                    or not self._has_episodes(path, self._placement(path))
                )
        ]  # fmt: skip

    def _has_episodes(self, path: str, placement: Placement) -> bool:
        """Return whether the cache holds each episode of the video `path`
        of `placement`."""
        codes = self._held_codes(path, placement)
        return all(code in self._episodes for code in codes)

    def _held_codes(self, path: str, placement: Placement) -> list[_Code]:
        """Return the code of each episode of the video `path` of
        `placement`: those of its line `episodes` (`_episode_lines`), else
        those of its name.

        Raises
        ------
        ValueError
            `plan` refuses the line (`episodes_stop`).
        """
        codes = placement.old_codes
        line = self._episode_lines.get(path)
        if line is None:
            return codes
        name = path.rpartition('/')[2]
        if stop := episodes_stop(line, codes, name, self._info_path):
            raise ValueError(stop)
        return held_codes(line)

    @property
    def _key_lines(self) -> dict[str, str]:
        """The value of each line `episodes` in the text copy of the old
        INFO.yaml, by the key of its entry: none for a run without a reader,
        or without a saved INFO.yaml."""
        if self._read_text is None or self._info_path not in self._files:
            return {}
        return self._old_info.episode_lines

    @cached_property
    def _episode_lines(self) -> dict[str, str]:
        """The value of each line of `_key_lines`, by the path of the video
        that owns its key."""
        return {
            key_owner(self._files, self._folder, key): value
            for key, value in self._key_lines.items()
        }

    def _title_differs(self, path: str) -> bool:
        """Return whether the video `path` holds a title other than the
        library form of its database title. An empty database title differs
        too. A code that the cache lacks has no title to compare. The
        choice of the titles changes no name that stays. It also changes no
        name that cannot take the database title (`_is_sub_episode`)."""
        if self._step(path).is_kept:
            return False
        placement = self._placement(path)
        held = self._held_title(path, placement)
        title = self._rule_title(path, placement) if held else None
        return (
            title is not None
            and slug(held) != slug(title)
            and not self._is_sub_episode(placement, title)
        )

    @cached_property
    def _held_tidy(self) -> 'Tidy':
        """The tidy of the same folder with the held titles."""
        return Tidy(
            self._folder,
            self._batch,
            self._cache,
            read_text=self._read_text,
            titles='held',
            codes=self._code_choice,
        )

    @cached_property
    def _entry(self) -> Entry:
        """The cache entry of the show of the target folder.

        Raises
        ------
        Miss
            The cache holds no entry of the show, or more than 1.
        OSError
            The cache cannot be read.
        ValueError
            The cache holds a fault.
        """
        return self._cache.entry('tv', self._show_folder.id)

    @cached_property
    def _show_folder(self) -> ShowFolder:
        """The target folder, read for its show and the year in its
        name."""
        return ShowFolder(self._name, self._cache)

    @property
    def _namesake(self) -> str:
        """The other show folder of the save file whose name is the name of
        the show, case ignored, or ''."""
        return self._owner(self._show)

    @property
    def _title_table(self) -> str:
        """The rule of the title folder: the show rule of `_show_table`."""
        return self._show_table

    def _step(self, path: str) -> '_Step':
        """Return the step of the saved file `path` below the target
        folder."""
        parts = path.split('/')[2:]
        placement = self._placement(path)
        if any(part.casefold() == 'sample' for part in parts[:-1]):
            return _Step('ruling', _REMOVE, 'sample')
        if parts == ['INFO.yaml']:
            return _Step('remove', _REMOVE)
        if self._in_extras(path):
            return _Step('ruling', _KEEP, 'held-extra')
        if (
            len(parts) == 1
            and self._stays
            and (parts[0].lower() == SHOW_NFO or placement.kind == 'artwork')
        ):
            return _Step('keep', _KEEP)
        if is_video(path):
            return self._held_title_step(path, placement) or self._video_step(
                path, placement
            )
        if self._follows_held(path):
            return _Step('keep', _KEEP)
        if placement.kind == 'unplanned':
            return _Step('ruling', _REMOVE, 'unknown')
        if self._orphan(path, placement):
            return _Step('ruling', _REMOVE, 'orphan')
        return _Step('show')

    def _placement(self, path: str) -> Placement:
        """Return the placement of the saved file `path` under the show
        rule, with the `_kept_count` of a video that keeps its codes."""
        placement = Placement(
            path, self._show_rule, listed_videos=self._videos
        )
        count = self._kept_count(path, placement)
        if not count:
            return placement
        rule = self._show_rule._replace(episode_count=count)
        return Placement(path, rule, listed_videos=self._videos)

    def _kept_count(self, path: str, placement: Placement) -> int:
        """Return the count of the episode codes that the video `path` of
        `placement` keeps by its own rule, or 0. Under the choice `held`, a
        library name that states 2 or more codes keeps them, because it
        states a choice of the user. The choice `first` keeps none, and `all`
        keeps the code of each episode that a video holds."""
        if self._code_choice == 'first' or not is_video(path):
            return 0
        codes = placement.old_codes
        if self._code_choice == 'all':
            codes = self._held_codes(path, placement)
        elif not NAME.fullmatch(path.rpartition('/')[2]):
            return 0
        return len(codes) if len(codes) > 1 else 0

    @cached_property
    def _show_rule(self) -> Rule | None:
        """The rule of `_show_table`, as `plan` reads it."""
        return Catalog(self._show_table).rule(f'{self._folder}/')

    @property
    def _stays(self) -> bool:
        """Whether the show keeps the name of the target folder, letter
        case ignored."""
        return self._name.casefold() == self._show.casefold()

    @property
    def _info_name(self) -> str:
        """The name of `_Tidy._info_name`, else the show name for a folder
        with an INFO.yaml and an extra video that gets `keep`: without a
        placed video, the plan of `_draft` writes no new INFO.yaml."""
        if name := super()._info_name:
            return name
        if self.note or self._info_path not in self._files:
            return ''
        kept = any(
            is_video(path) and self._is_extra(path) and self._keeps_extra(path)
            for path in self._files
        )
        return self._show if kept else ''

    def _held_title_step(
        self, path: str, placement: Placement
    ) -> '_Step | None':
        """Return the step of the video `path` of `placement` with its held
        title, or None when the show does not keep its held titles or the
        video holds no title. A code that the cache lacks keeps its ruling,
        because the number of the episode is still in doubt."""
        held = self._held_title(path, placement) if self._keeps_titles else ''
        if not held:
            return None
        if case := self._label_case(path, held):
            return self._held_step(path, case)
        keys = self._title_keys(path, held)
        if self._has_episodes(path, placement):
            return _Step('title', keys, title=held)
        return _Step('ruling', keys, 'missing-code', held)

    @property
    def _keeps_titles(self) -> bool:
        """Whether the show keeps its held titles: by the choice of this
        run, else by the old INFO.yaml (`_marked`)."""
        if self._title_choice:
            return self._title_choice == 'held'
        return self._marked

    @cached_property
    def _marked(self) -> bool:
        """Whether the text copy of the old INFO.yaml holds the line
        `held_titles: true`: False for a run that reads no choice
        (`_reads_choice`). Raises as `old_info` does, and stops at a line
        that `plan` cannot read, with that line in its escape form."""
        return self._reads_choice and self._old_info.held_titles

    @property
    def _old_info(self) -> InfoText:
        """The text copy of the old INFO.yaml, which the save file lists.
        Raises as `old_info` does."""
        size = next(
            size
            for _, size, path in self._entries
                if path == self._info_path
        )  # fmt: skip
        return old_info(self._read_text, self._info_path, size)

    @property
    def _reads_choice(self) -> bool:
        """Whether this run reads the choice of the titles from the old
        INFO.yaml: with a reader, without a choice of its own, and for a
        saved INFO.yaml."""
        return (
            self._read_text is not None
            and not self._title_choice
            and self._info_path in self._files
        )

    def _new_title(self, path: str, placement: Placement) -> str | None:
        """Return the title of the new name of the video `path` of
        `placement`: its held title in a show that keeps them, or else its
        `_rule_title`."""
        held = self._held_title(path, placement) if self._keeps_titles else ''
        return held or self._rule_title(path, placement)

    def _held_title(self, path: str, placement: Placement) -> str:
        """Return the held title of the video `path` of `placement`: its
        `_name_title`, or '' for a part (`_parts`) beside a part without
        one, because the parts of an episode take 1 title."""
        code = (placement.season, placement.episode)
        parts = self._code_videos[code] if path in self._parts else []
        if not all(
            self._name_title(part, self._placement(part)) for part in parts
        ):
            return ''
        return self._name_title(path, placement)

    def _name_title(self, path: str, placement: Placement) -> str:
        """Return the title that the name of the video `path` of
        `placement` holds: the words after the code, without the 3D label
        (`_unlabelled`), the `CopyLabel` and the word of a part (`_parts`) at
        their end, or the title of `_held_names`. It is '' for a name out of
        the library form, and for a code other than the old code of
        `placement`. It is '' for words with a sign that the name drops
        (`drops_letter`), and for words without a letter or a digit. It is
        '' for words with another 3D label, which a title cannot hold beside
        the key `label`. It is '' for words that make Kodi read another
        episode or a part of one from the new name, because `plan` or
        `check` refuses that name."""
        name = EpisodeName(path.rpartition('/')[2])
        if placement.episode is None or name.codes != placement.old_codes:
            return ''
        words = name.words or ''
        if label_3d(words):
            words = self._unlabelled(path, placement, words.lower())
        held = self._held_names.get(path)
        words = held.title if held else CopyLabel(words).before
        if path in self._parts:
            words = PartMark(words).before
        if drops_letter(words) or not slug(words):
            return ''
        new = f'{self._show}.{name.code}.{slug(words)}.mkv'
        return words if _gives_codes(new, name.codes) else ''

    @cached_property
    def _held_names(self) -> dict[str, HeldName]:
        """The title and the label that the name of a video of
        `_episode_videos` holds beside another copy of its episode
        (`HeldCopies.names`), by its path. The first episode that a video
        shares gives them, as in the copies case of `plan`. The files of
        `_parts` are no copies."""
        names: dict[str, HeldName] = {}
        for _, paths in sorted(self._code_videos.items(), reverse=True):
            if self._parts.keys().isdisjoint(paths):
                names |= self._copies_of(paths).names
        return names

    @cached_property
    def _code_videos(self) -> dict[tuple[int, int], list[str]]:
        """The path of each video of `_episode_videos` that its rule places
        for an episode, by the code of each of its episodes."""
        videos: dict[tuple[int, int], list[str]] = {}
        for path in self._episode_videos:
            placement = self._placement(path)
            if None not in (placement.season, placement.episode):
                for code in episode_codes(placement):
                    videos.setdefault(code, []).append(path)
        return videos

    @cached_property
    def _parts(self) -> dict[str, int]:
        """The part number of each video whose name gives it in a full set
        of parts (`_part_numbers`) of each of its episodes, by its path."""
        loose = {
            path
            for paths, numbers in self._part_sets
                if not numbers
            for path in paths
        }  # fmt: skip
        return {
            path: number
            for _, numbers in self._part_sets
            for path, number in numbers.items()
                if path not in loose
        }  # fmt: skip

    @property
    def _part_sets(self) -> list[tuple[list[str], dict[str, int]]]:
        """The videos of each episode, with their `_part_numbers`."""
        return [
            (paths, self._part_numbers(paths))
            for paths in self._code_videos.values()
        ]

    def _part_numbers(self, paths: list[str]) -> dict[str, int]:
        """Return the `HeldParts` of the videos `paths` of 1 episode, or
        none when 1 of them holds another episode too."""
        placements = {path: self._placement(path) for path in paths}
        codes = {
            tuple(episode_codes(placement))
            for placement in placements.values()
        }
        if len(codes) > 1:
            return {}
        title = self._rule_title(paths[0], placements[paths[0]])
        return HeldParts(
            {path: _name_words(path) for path in paths},
            [*map(_start_words, paths)],
            title,
        ).numbers

    def _copies_of(self, paths: list[str]) -> HeldCopies:
        """Return the copies `paths` of 1 episode, with the words and the
        title of the rule of each."""
        return HeldCopies(
            {path: self._copy_words(path) for path in paths},
            {
                path: self._rule_title(path, self._placement(path))
                for path in paths
            },
            keeps_titles=self._keeps_titles,
        )

    def _copy_words(self, path: str) -> str:
        """Return the `_library_words` of the video `path`, or '' when Kodi
        reads a part or another code from its name."""
        codes = self._placement(path).old_codes
        reads = _gives_codes(path.rpartition('/')[2], codes)
        return _library_words(path) if reads else ''

    def _unlabelled(self, path: str, placement: Placement, words: str) -> str:
        """Return the title in the `words` of the video `path` of
        `placement` with a 3D label: the words of `_rule_title` when only its
        `_label` follows them, or else the title of `_hand_keys`."""
        title = self._rule_title(path, placement)
        if title and words == f'{slug(title)}.{self._label(path, title)}':
            return slug(title)
        return _hand_keys(words)[0]

    def _video_step(self, path: str, placement: Placement) -> '_Step':
        """Return the step of the video `path` from its `placement` under
        the show rule."""
        code = (placement.season, placement.episode)
        if None in code:
            return _Step('ruling', _REMOVE, 'no-code')
        cached = self._episodes.get(code)
        title = self._own_title(path, placement) if cached is None else cached
        whole = self._whole_title(path, placement)
        given = self._rule_title(path, placement)
        case = self._label_case(path, given)
        if case != 'label-part' and self._is_sub_episode(placement, given):
            return self._sub_episode_step(path, placement)
        if case:
            return self._held_step(path, case)
        count = len(self._held_codes(path, placement))
        if whole is not None and count > 1:
            parts = 0 if whole == cached else count
            keys = self._title_keys(path, whole)
            by_line = path in self._episode_lines
            return _Step(
                'title', keys, title=whole, parts=parts, by_line=by_line
            )
        keys = self._title_keys(path, title)
        if count > 1:
            return _Step('ruling', keys, 'two-codes', title or '')
        if cached is None:
            return _Step('ruling', keys, 'missing-code', title or '')
        return _Step('title', keys, title=cached)

    def _own_title(self, path: str, placement: Placement) -> str | None:
        """Return the title that the name of the video `path` of `placement`
        gives beside a copy label, beside another copy (`_held_names`) or
        as a part (`_parts`), or None for another name, whose title `plan`
        reads."""
        if path in self._parts:
            return PartMark(placement.title).before
        if held := self._held_names.get(path):
            return held.title
        copy = CopyLabel(placement.title)
        return copy.before if copy.number else None

    def _is_sub_episode(self, placement: Placement, title: str | None) -> bool:
        """Return whether Kodi reads the new name of the video of `placement`
        with `title` as a sub-episode, so that `plan` stops there. When
        `title` is None, the new name holds the words of the old name."""
        words = _given_words(placement, title)
        numbers = [number for _, number in episode_codes(placement)]
        code = f's{placement.season}{episode_words(map(str, numbers), 1)}'
        return holds_sub_episode(f'{self._show}.{code}.{words}.mkv')

    def _sub_episode_step(self, path: str, placement: Placement) -> '_Step':
        """Return the step of the video `path` of `placement` whose title
        makes a sub-episode (`_is_sub_episode`): its `_hand_title`, or else
        `keep` and a ruling."""
        title = self._hand_title(path, placement)
        if not title:
            return _Step('ruling', _KEEP, 'sub-episode')
        return _Step('title', self._title_keys(path, title), title=title)

    def _hand_title(self, path: str, placement: Placement) -> str:
        """Return the held title of the video `path` of `placement` when a
        rule by hand can give its name, or ''. A name with a release word,
        such as `1080p`, or with a word `3d` outside its label is an old
        name."""
        words = EpisodeName(path.rpartition('/')[2]).words or ''
        held = self._held_title(path, placement)
        if placement.title != slug(words) or '3d' in slug(held).split('.'):
            return ''
        return held

    @cached_property
    def _episodes(self) -> dict[tuple[int, int], str]:
        """The title of each episode of the show by its season number and
        its episode number."""
        return self._entry.episodes

    def _whole_title(self, path: str, placement: Placement) -> str | None:
        """Return the title that the episodes of the video `path` of
        `placement` share, '' when the cache holds each episode and none
        has a title, or None."""
        codes = self._held_codes(path, placement)
        return WholeTitle([*map(self._episodes.get, codes)]).text

    def _title_keys(self, path: str, title: str | None) -> str:
        """Return the show keys of the video `path`, with the key `title`
        when `title` is not None, with the key `part` of `_parts`, with the
        line of `_count_key`, and with the key `label` of `_any_label`."""
        title_key = '' if title is None else f'title = {toml_value(title)}\n'
        part = self._parts.get(path)
        part_key = f'part = {part}\n' if part else ''
        video_keys = f'{title_key}{part_key}{self._count_key(path)}'
        label_key = _label_key(self._any_label(path, title))
        return f'{self._show_keys}{video_keys}{label_key}'

    def _any_label(self, path: str, title: str | None) -> str:
        """Return the 3D label of the video `path` beside `title`
        (`_label`), or else the label of `_held_names`, or ''."""
        held = self._held_names.get(path)
        return self._label(path, title) or (held.label if held else '')

    def _count_key(self, path: str) -> str:
        """Return the line of the key `episode_count` of the video `path`: a
        TOML comment for a video that does not keep its codes (`_kept_count`),
        and '' for a video of 1 episode."""
        placement = self._placement(path)
        if placement.episode_count > 1:
            return f'episode_count = {placement.episode_count}\n'
        count = len(self._held_codes(path, placement))
        return f'# episode_count = {count}\n' if count > 1 else ''

    def _label_case(self, path: str, title: str | None) -> str:
        """Return the case of the ruling of the video `path` whose 3D label
        `plan` or `check` refuses with `title`, or whose name holds the word
        `3d` without a label that `tidy` reads, or whose label a title hides
        (`_hides_label`), or ''."""
        if title is None:
            return ''
        label = self._label(path, title)
        titles = (self._entry.title, title)
        words = _untitled(path, titles).split('.')
        if not label and '3d' not in words and not _hides_label(path, titles):
            return ''
        if not slug(title):
            return 'label-title'
        if count_3d_parts(f'{self._show}.-.{slug(title)}'):
            return 'label-part'
        if not label:
            return 'label-form'
        if self._label_counts[self._labelled_code(path)] > 1:
            return 'label-twice'
        return ''

    def _held_step(self, path: str, case: str) -> '_Step':
        """Return the step of the video `path` of the case `case` of
        `_label_case`: `keep` and a ruling. Where the cache title is the
        fault, a library name that holds a title and a label by hand gives
        the keys of its rule, without a ruling. Beside a show name with a 3D
        part, such a name of the target folder gets `keep` alone."""
        title, label = _hand_keys(_library_words(path))
        ruling = _Step('ruling', _KEEP, case)
        if case not in ('label-title', 'label-part') or not label:
            return ruling
        if not count_3d_parts(self._show):
            title_key = f'title = {toml_value(title)}\n'
            video_keys = f'{title_key}{self._count_key(path)}'
            return _Step(
                'title', f'{self._show_keys}{video_keys}{_label_key(label)}'
            )
        own = path.rpartition('/')[2].startswith(f'{self._name}.')
        if own and not count_3d_parts(self._name):
            return _Step('keep', _KEEP)
        return ruling

    def _rule_title(self, path: str, placement: Placement) -> str | None:
        """Return the title of the rule of the video `path` of `placement`:
        `_whole_title`, or else the title of its first episode, or None for
        an episode that the cache lacks and for a video without an episode
        code."""
        if None in (placement.season, placement.episode):
            return None
        whole = self._whole_title(path, placement)
        if whole is not None:
            return whole
        return self._episodes.get((placement.season, placement.episode))

    def _label(self, path: str, title: str | None) -> str:
        """Return the 3D label of the name of the video `path`
        (`_label_beside`), after the words that a library name holds between
        `title` and its 3D part. It is '' when `title` is None: the new name
        then holds the words of the old name."""
        if title is None:
            return ''
        label = _label_beside(path, (self._entry.title, title))
        lead = _label_lead(_library_words(path), slug(title))
        return f'{lead}.{label}' if lead else label

    def _labelled_code(self, path: str) -> _LabelledCode:
        """Return the season, the episode and the count of the codes of
        the video `path`, then the words of its `_new_title` and its `_label`
        beside that title."""
        placement = self._placement(path)
        title = self._new_title(path, placement)
        return (
            placement.season,
            placement.episode,
            placement.episode_count,
            slug(title or ''),
            self._label(path, title),
        )

    @cached_property
    def _label_counts(self) -> Counter[_LabelledCode]:
        """The count of the videos of each `_labelled_code`, without the
        videos of a sample folder and of `extras/`."""
        return Counter(
            self._labelled_code(path) for path in self._episode_videos
        )

    def _follows_held(self, path: str) -> bool:
        """Return whether the saved file `path` other than a video names
        only videos of `_held_stems` (`_named_stems`)."""
        stems = self._named_stems(path)
        return bool(stems) and stems <= self._held_stems

    def _named_stems(self, path: str) -> frozenset[str]:
        """Return the path without extension of each video that the name of
        the file `path` gives in the folder of its video: the longest stem
        that starts the name, or else each video of its episode code. A
        subtitle or a thumb without a code names the only video there. The
        name of a folder in a subtitle folder goes before the file name."""
        placement = self._placement(path)
        folder = _code(path, placement)[0]
        parts = path.removeprefix(f'{folder}/').split('/')
        name = parts[1] if len(parts) > 2 else parts[-1]
        beside = self._folder_stems.get(folder, {})
        stems = [
            stem
            for stem in beside
                if f'{folder}/{name}.'.startswith((f'{stem}.', f'{stem}-'))
        ]  # fmt: skip
        if stems:
            return frozenset([max(stems, key=len)])
        release = ReleaseName(name)
        wanted = (release.season, release.episode)
        if None in wanted:
            alone = len(beside) == 1 and placement.kind in _FOLLOWERS
            return frozenset(beside if alone else ())
        return frozenset(
            stem for stem, code in beside.items() if code == wanted
        )

    @cached_property
    def _folder_stems(self) -> dict[str, dict[str, _Code]]:
        """The videos of `_stem_codes` in each folder that holds a video, by
        the path of the folder."""
        folders: dict[str, dict[str, _Code]] = {}
        for stem, code in self._stem_codes.items():
            folders.setdefault(stem.rpartition('/')[0], {})[stem] = code
        return folders

    @cached_property
    def _stem_codes(self) -> dict[str, _Code]:
        """The season and the episode of each saved video below the target
        folder, by its path without extension."""
        return {
            path.rpartition('.')[0]: _code(path, self._placement(path))[1:]
            for path in self._files
                if is_video(path)
        }  # fmt: skip

    @cached_property
    def _held_stems(self) -> frozenset[str]:
        """The path without extension of each video that keeps its name for
        its 3D label (`_held_step`) or for a sub-episode
        (`_sub_episode_step`)."""
        return frozenset(
            path.rpartition('.')[0]
            for path in self._files
                if is_video(path)
                and not self._in_extras(path)
                and self._step(path).is_kept
        )  # fmt: skip

    def _orphan(self, path: str, placement: Placement) -> bool:
        """Return whether the saved file `path` of `placement` follows a
        video that does not stand in its folder: a subtitle or a thumb
        without a saved video of its episode, or an `.nfo` file without a
        saved video of its stem, or with one of `_removed_stems`, that is
        neither `tvshow.nfo` nor the `.nfo` file of a season. The `.nfo` file
        of a season counts too when it `_holds_episode`."""
        if path.lower().endswith('.nfo'):
            stem = path.rpartition('.')[0]
            if _FOLDER_NFO.fullmatch(
                path.rpartition('/')[2]
            ) and not self._holds_episode(path):
                return False
            return stem not in self._videos or stem in self._removed_stems
        code = _code(path, placement)
        return (
            placement.kind in _FOLLOWERS
            and None not in code
            and code not in self._video_codes
        )

    def _holds_episode(self, path: str) -> bool:
        """Return whether the text copy of the `.nfo` file `path` of a season
        holds an episode: False for a run without a reader, for `tvshow.nfo`,
        and for a copy that `plan` cannot read."""
        name = path.rpartition('/')[2].lower()
        if self._read_text is None or name == SHOW_NFO:
            return False
        try:
            text = self._read_text(path, NFO_LIMIT, None)
            root = NfoText(text, path).values.root
        except (OSError, ValueError):
            return False
        return root == 'episodedetails'

    @cached_property
    def _removed_stems(self) -> frozenset[str]:
        """The path without extension of each video that its step removes,
        such as a video without an episode code."""
        return frozenset(
            path.rpartition('.')[0]
            for path in self._files
                if is_video(path)
                and self._step(path).keys == _REMOVE
        )  # fmt: skip

    @cached_property
    def _video_codes(self) -> frozenset[tuple[str, int | None, int | None]]:
        """The `_code` of each saved video below the target folder."""
        return frozenset(
            _code(path, self._placement(path))
            for path in self._files
                if is_video(path)
        )  # fmt: skip

    def _long_name_way(self, video: str) -> str:
        """Return the words that name the option of the held titles, or ''.
        A video of `_other_titles` gets them, unless the show keeps its held
        titles, the held name is long too, or the plan of the held titles
        stops. The option is the second remedy, because it covers the whole
        show."""
        if (
            self._keeps_titles
            or video not in self._other_titles
            or self._held_tidy.note
            or video in self._held_tidy.long_videos
        ):
            return ''
        return (
            ', or run tidy again with --titles held to keep the held titles '
            'of the show'
        )

    @property
    def title_notes(self) -> list[str]:
        """The notes of a name by hand, of the held titles that differ from
        the database, of the title words that the plan does not keep, of a
        choice that tidy did not read, and of a choice that the plan does not
        record. Raises as `records` does."""
        return [
            note
            for note in (
                self._hand_note,
                self._differ_note,
                self._unread_note,
                self._unlisted_note,
                self._record_note,
            )
                if note
        ]  # fmt: skip

    @property
    def _hand_note(self) -> str:
        """The note of a show that keeps a name by hand, or ''. Raises as
        `_entry` does."""
        if not self._hand_name:
            return ''
        return hand_note(self._hand_name, self._entry.title)

    @property
    def _differ_note(self) -> str:
        """The note of the videos of `_open_titles`, with the titles that
        the plan gives them, or ''."""
        if not self._open_titles:
            return ''
        start = f'note: {self._differ_text}, and '
        if self._keeps_titles:
            return f'{start}{escaped(self._folder)} keeps its held titles'
        return (
            f'{start}the plan gives {self._given_text}: to keep the held '
            'titles of the show, run tidy again with --titles held'
        )

    @property
    def _unread_note(self) -> str:
        """The note of the videos of `_unread_titles` in a show that keeps
        its held titles, or ''."""
        if not self._keeps_titles or not self._unread_titles:
            return ''
        count = len(self._unread_titles)
        videos = '1 video holds' if count == 1 else f'{count} videos hold'
        return (
            f'note: {videos} words that tidy cannot keep, and the new name '
            'lacks them: to give another title, set the key title of the rule '
            'of the video in catalog.toml, then run plan'
        )

    @property
    def _unread_titles(self) -> list[str]:
        """The path of each video of `_episode_videos` that loses words of
        its name (`_loses_words`)."""
        return [
            path
            for path in self._episode_videos
                if self._loses_words(path)
        ]  # fmt: skip

    def _loses_words(self, path: str) -> bool:
        """Return whether the video `path` has no `_held_title` and gets a
        title that lacks a word of its name after the code
        (`ReleaseName.other_words`). For a code that the cache lacks, that is
        the title of its placement. A word of its `_any_label`, its
        `CopyLabel` and the word of a part (`_parts`) are no lost words, and
        a video that keeps its name loses no word."""
        placement = self._placement(path)
        if (
            placement.episode is None
            or self._held_title(path, placement)
            or self._step(path).is_kept
        ):
            return False
        title = self._rule_title(path, placement)
        given = _given_words(placement, title)
        words = CopyLabel(_other_words(path)).before
        if path in self._parts:
            words = PartMark(words).before
        if symbol_note(words, 'title'):
            return True
        kept = f'{given}.{self._any_label(path, title)}'
        return not {*slug(words).split('.')} <= {'', *kept.split('.')}

    @property
    def _unlisted_note(self) -> str:
        """The note of a run with a reader of the text copies whose save
        file lists no INFO.yaml of the show, or ''. A choice of this run
        needs no such file."""
        if (
            self._read_text is None
            or self._title_choice
            or self._info_path in self._files
        ):
            return ''
        return (
            f'note: the save file lists no {escaped(self._info_path)}, so '
            'tidy read no choice of the titles: when the show has that file '
            "as a regular file of that exact name, run 'inspect scan' and "
            "'tidy' again"
        )

    @property
    def _record_note(self) -> str:
        """The note of a choice of this run that the plan does not record,
        or ''. The plan writes no new INFO.yaml when `_info_kept` holds. The
        note names the edit by hand that records the choice. A folder
        without an INFO.yaml already stands for the database titles."""
        held = self._title_choice == 'held'
        if (
            not self._title_choice
            or not self._info_kept
            or not (held or self._info_path in self._files)
        ):
            return ''
        edit = (
            f'write the line {HELD_LINE} into'
            if held
            else f'take a line {HELD_LINE} out of'
        )
        return (
            f'note: the plan writes no new {escaped(self._info_path)}, so it '
            f'does not record the choice --titles {self._title_choice}: '
            f'{edit} that file and its text copy by hand, then run '
            "'inspect scan' again"
        )

    @property
    def _loose_layouts(self) -> dict[str, str]:
        """The `_loose_layout` of each video of `_episode_videos` that gets a
        new name without that word, by its path; without a plan (`note`), of
        each video that a show rule places."""
        return {
            path: word
            for path in self._episode_videos
                if self._steps[path].keys not in ('', _KEEP, _REMOVE)
                and (self.note or path in self._renamed)
                and (word := self._lost_layout(path))
        }  # fmt: skip

    def _lost_layout(self, path: str) -> str:
        """Return the `_loose_layout` of the video `path` outside the title
        of its new name and its `_held_title`."""
        placement = self._placement(path)
        title = self._steps[path].title or None
        titles = (
            _given_words(placement, title),
            self._held_title(path, placement),
        )
        return _loose_layout(path, titles, self._entry)

    @property
    def code_notes(self) -> list[str]:
        """The note of the videos that lose codes, the note of those that
        keep them by their name, and the note of the lines `episodes` that no
        run reads. Raises as `records` does."""
        notes = (
            self._first_code_note,
            self._kept_codes_note,
            self._unread_line_note,
        )
        return [note for note in notes if note]

    @property
    def _first_code_note(self) -> str:
        """The note of the videos of `_coded_videos` that keep only their
        first code, or ''."""
        videos = [
            path for path, count in self._coded_videos.items() if count == 1
        ]
        if not videos:
            return ''
        return (
            f'note: {first_code_clause(videos)}; to keep each code, remove '
            'the # before episode_count in the rule of the video in '
            'catalog.toml, or run tidy again with --codes all'
        )

    @property
    def _kept_codes_note(self) -> str:
        """The note of the videos of `_coded_videos` that keep their codes
        by their name, or ''. It is '' for a choice other than `held`."""
        videos = [
            path for path, codes in self._coded_videos.items() if codes > 1
        ]
        if self._code_choice != 'held' or not videos:
            return ''
        count = len(videos)
        keep = (
            '1 video keeps each code of its name'
            if count == 1
            else f'{count} videos keep each code of their names'
        )
        return (
            f'note: {keep}: {first_of([*map(escaped, videos)], KEY_COUNT)}; '
            'to give each video its first code, run tidy again with --codes '
            'first; for a # by hand before episode_count in the rule of the '
            'video, also take the keep rules of the files of that video out '
            'of catalog.toml, because plan stops at a keep rule that parts a '
            'file from its video'
        )

    @property
    def _unread_line_note(self) -> str:
        """The note of the entries of `_key_lines` under a key with 1 code
        (`key_codes`) that is one of `_old_codes`, or ''. `_episode_lines`
        finds no video for such a key. The note leaves out a key that is
        longer than a file name, because `plan` refuses its number. Without
        `_old_codes`, the note does not read `_key_lines`, which can stop
        the run."""
        if not self._old_codes:
            return ''
        keys = [
            escaped(key)
            for key in self._key_lines
                if len(key) <= NAME_LIMIT
                and len(codes := key_codes(key)) == 1
                and codes[0] in self._old_codes
        ]  # fmt: skip
        if not keys:
            return ''
        return (
            'note: a line episodes stands under a key with 1 code, so tidy '
            f'does not read it: {first_of(keys, KEY_COUNT)} in '
            f'{escaped(self._info_path)}; to count the episodes of the line, '
            'put the file name of the video in place of the key, or move the '
            'line into the entry of that file name when the INFO.yaml holds '
            f'one, in {OLD_FILES}'
        )

    @property
    def part_notes(self) -> list[str]:
        """The note of the episodes that `tidy` reads as parts, and the note
        of the part numbers that the new names lose, each with its values
        in fields after a tab. Raises as `records` does."""
        notes = (self._part_note, self._loose_part_note)
        return [note for note in notes if note]

    @property
    def _part_note(self) -> str:
        """The note of the episodes of `_part_episodes`, or ''."""
        if not self._part_episodes:
            return ''
        count = len(self._part_episodes)
        rules = (
            '1 episode is in parts, and each of its rules'
            if count == 1
            else f'{count} episodes are in parts, and each of their rules'
        )
        return f'note: {rules} holds the keys title and part:\t' + '\t'.join(
            self._part_episodes
        )

    @cached_property
    def _part_episodes(self) -> list[str]:
        """The show name and the code of each episode with a file of
        `_parts` whose rule holds the keys `title` and `part` without a
        ruling, in order."""
        return [
            f'{self._show}.s{season:02d}e{episode:02d}'
            for (season, episode), paths in sorted(self._code_videos.items())
                if any(
                    path in self._parts and self._steps[path].rule == 'title'
                    for path in paths
                )
        ]  # fmt: skip

    @property
    def _loose_part_note(self) -> str:
        """The note of the videos of `_loose_parts`, or ''."""
        if not self._loose_parts:
            return ''
        count = len(self._loose_parts)
        videos = (
            '1 video holds a part number, but its episode has'
            if count == 1
            else f'{count} videos hold a part number, but their episodes have'
        )
        return (
            f'note: {videos} no full set of parts:'
            f'\t{escaped(self._loose_parts[0])}'
        )

    @cached_property
    def _loose_parts(self) -> list[str]:
        """The path of each video of an episode, in order, that no `keep`
        rule holds and whose old name holds a part number outside a full set.
        The number of a part in the database title does not count."""
        videos = {
            path for paths in self._code_videos.values() for path in paths
        }
        return [path for path in sorted(videos) if self._loses_part(path)]

    def _loses_part(self, path: str) -> bool:
        """Return whether the video `path` is one of `_loose_parts`."""
        number = PartMark(_other_words(path)).number
        if not number or path in self._parts or self._steps[path].is_kept:
            return False
        title = self._rule_title(path, self._placement(path))
        return number != PartMark(title or '').number

    @cached_property
    def _coded_videos(self) -> dict[str, int]:
        """The `episode_count` of each video that a show rule places and whose
        old name states 2 or more codes, by its path, in path order."""
        placements = {
            path: self._placement(path)
            for path, step in sorted(self._steps.items())
                if is_video(path)
                and step.keys not in ('', _KEEP, _REMOVE)
        }  # fmt: skip
        return {
            path: placement.episode_count
            for path, placement in placements.items()
                if len(placement.old_codes) > 1
        }  # fmt: skip

    @cached_property
    def _old_codes(self) -> set[_Code]:
        """Each code that the old name of a video of `_episode_videos`
        states."""
        return {
            code
            for path in self._episode_videos
            for code in self._placement(path).old_codes
        }

    @property
    def _titles(self) -> list[tuple[str, str]]:
        """The title of the show, then the title of each step of `_steps`
        that has one, each with the catalog key that sets its words."""
        return [
            (
                self._entry.title,
                'show of each rule of the show in catalog.toml',
            ),
            *(
                (
                    step.title,
                    'title of each rule with this title in catalog.toml',
                )
                for step in self._steps.values()
                    if step.title
            ),
        ]  # fmt: skip

    @property
    def _show_table(self) -> str:
        """The rule of each file below the target folder that no other rule
        matches: the show keys, without `rest`."""
        return (
            f'[[rule]]\nmatch = {self._pattern(self._folder)}\n'
            f'{self._show_keys}'
        )

    @property
    def _folder_keys(self) -> str:
        """The keys of the rule of the title folder: the show keys."""
        return self._show_keys

    @cached_property
    def _show_keys(self) -> str:
        """The `show_keys` of the show and `_held_key` as TOML text, 1
        line each."""
        keys = key_lines(show_keys(self._show, self._entry))
        return f'{keys}{self._held_key}'

    @property
    def _held_key(self) -> str:
        """The line of the key `held_titles`, which gives `plan` the choice
        of this run or the choice that it read, or '' without a choice."""
        if self._keeps_titles:
            return 'held_titles = true\n'
        if self._title_choice or self._reads_choice:
            return 'held_titles = false\n'
        return ''

    @cached_property
    def _show(self) -> str:
        """The `_hand_name` of the target folder, or else the library name
        of the show. Raises as `_entry` does."""
        return self._hand_name or self._show_folder.library_name(
            self._entry, self._other_names
        )

    @cached_property
    def _hand_name(self) -> str:
        """The name by hand of the target folder (`ShowFolder.hand_name`), or
        ''. Raises as `_entry` does."""
        return self._show_folder.hand_name(
            self._entry, self._other_names, self._named_videos
        )

    @property
    def _named_videos(self) -> list[str]:
        """The `film_videos` of the target folder, as `identify` reads
        them for a name by hand."""
        return film_videos(self._folder, self._files)

    @property
    def _other_names(self) -> list[str]:
        """The name of each folder of `_other_folders`."""
        return [folder.partition('/')[2] for folder in self._other_folders]

    def _case_only(self, path: str) -> bool:
        """Return whether the saved file `path`, which its own step keeps,
        differs from its target only in letter case: the folder name
        differs from the show name."""
        return self._name != self._show


class FilmTidy(_Tidy):
    """The tidy of 1 film folder of a library, such as `movies/x`: a folder
    directly in `movies/` that holds a video directly, from the save file
    of the library and the lookup cache."""

    # The rule in a note of `layout_notes`: the one that takes the label.
    _LABEL_RULE = 'the rule of the film folder'
    # The remedy in a note of `long_name_notes`: the key of the catalog
    # that sets the new names in a film folder.
    _REMEDY = (
        'set the key movie of the rule of the film folder in catalog.toml to '
        'a shorter name'
    )

    @cached_property
    def _folders(self) -> tuple[str, str]:
        """The target folder and its twin in `_removed/`.

        Raises
        ------
        ValueError
            The target is `movies`, lies in a folder of `movies/`, holds
            no video of its own, or holds 2 or more videos outside a
            sample folder and outside `extras/`.
        """
        if not self._name:
            raise ValueError(
                'tidy takes a film folder movies/<name>; a later version '
                'plans movies'
            )
        if '/' in self._name:
            raise ValueError(
                f'{escaped(self._folder)} lies in a collection folder: a '
                'later version plans it'
            )
        if not any(path.count('/') == 2 for path in self._copies):
            raise ValueError(
                f'{escaped(self._folder)} holds no video of its own, as a '
                'collection folder: a later version plans it'
            )
        if len(self._copies) > 1:
            raise ValueError(
                f'{escaped(self._folder)} holds 2 or more videos: '
                f'{", ".join(map(escaped, self._copies))}; a later version '
                'plans such a folder'
            )
        return (self._folder, f'_removed/{self._folder}')

    @property
    def _copies(self) -> list[str]:
        """The `film_videos` of the target folder, in the order of the save
        file."""
        paths = [file.path for file in self._batch.files]
        return film_videos(self._folder, paths)

    @property
    def question(self) -> str:
        """The question of a film that the cache does not answer, or the
        question of `_Tidy`.

        Raises
        ------
        OSError
            The cache cannot be read.
        ValueError
            The cache holds a fault.
        """
        try:
            self._entry  # noqa: B018
        except Miss as miss:
            if self._film_folder.pinned_id is not None:
                return self._pinned_question(miss)
            if not slug(self._read_title):
                return (
                    f'question: the title of {escaped(self._folder)} holds no '
                    'Latin letter and no digit: rename the folder to a title '
                    'with a Latin letter or a digit'
                )
            if self._film_folder.candidates:
                return self._candidates_question
            if self._other_films:
                return self._year_question(self._other_films, _YEAR_WAY)
            fields = record_fields(
                'question: the cache holds no single film for the folder: '
                f"look up the film '{slug(self._read_title)}'{self._of_year} "
                "and hand over the answer with 'lookup take', or pin 1 film "
                f"with '{self._folder_pin}'",
                path=self._folder,
            )
            return printed(fields)
        if not self._movie:
            return (
                f"question: the title '{visible(self._entry.title)}' of the "
                f'film of {escaped(self._folder)} gives no folder name, as '
                'it holds no Latin letter and no digit: write the rule of '
                'the film by hand'
            )
        if self._other_year:
            if self._year_film:
                return self._year_film_question
            return self._year_question(
                f"the film '{visible(self._entry.title)}'{self._other_year}",
                self._year_way,
            )
        if self._name_owner:
            fields = record_fields(
                f'question: the film takes the name {self._movie} of another '
                f'film folder: {self._owner_way}',
                path=self._folder,
                other=self._name_owner,
            )
            return printed(fields)
        if self._taken_question:
            return self._taken_question
        if self._label_fault:
            return (
                f'question: {escaped(self._copies[0])} is a 3D copy, and '
                f'{self._label_fault}'
            )
        if self._bare_3d:
            return (
                f'question: {escaped(self._copies[0])} holds the word 3D, '
                f'and tidy reads no layout from it: {self._layout_way}, or '
                "take the word out, then run 'inspect scan' and 'tidy' again"
            )
        return self._misread_question or super().question or self._cut_question

    def _pinned_question(self, miss: Miss) -> str:
        """Return the question of the `miss` of the film that a pin gives to
        the folder: the miss names its id."""
        question = (
            'question: a pin gives the folder to a film without a valid cache '
            f"entry: {miss}, or pin another film with '{self._folder_pin}'"
        )
        return printed(record_fields(question, path=self._folder))

    @property
    def _folder_pin(self) -> str:
        """The `_film_pin` of the name that tells the film of the folder."""
        return self._film_pin(self._film_folder.pin_name)

    def _film_pin(self, name: str) -> str:
        """Return the command that pins the film name `name`, where `<id>`
        stands for the TMDb id to give. It replaces a pin of that name."""
        is_pinned = self._cache.is_pinned('movie', name)
        return pin_command(name, kind='film', replace=is_pinned)

    @property
    def _cut_question(self) -> str:
        """The question of a name that holds the film only without the words
        that Kodi cuts (`FilmFolder.whole_title`), or ''. Raises as `_entry`
        does."""
        title = self._film_folder.whole_title
        if not title:
            return ''
        wanted = f"'{slug(title)}'{self._of_year}"
        pin = pin_command(self._name, self._entry.id, kind='film')
        question = (
            f'question: Kodi cuts words of the name {slug(self._name)}, and '
            f'the cache holds no film {wanted}, but the film '
            f"'{self._entry.title}'{year_words(self._entry)}: when the folder "
            f"holds that film, pin it with '{pin}' (for another film, "
            f'its id); else look up the film {wanted} and hand over the '
            "answer with 'lookup take'"
        )
        return printed(record_fields(question, path=self._folder))

    @property
    def _taken_question(self) -> str:
        """The question of a film that needs a name by hand, in a folder with
        the library name of `_name_film`, or ''. Raises as `_entry`
        does."""
        if self._name_film is None or not self._needs_hand_name:
            return ''
        question = (
            f'question: a pin gives the name {slug(self._name)} to the film '
            f"'{self._entry.title}', and it is the name of the film "
            f"'{self._name_film.title}'{year_words(self._name_film)}: when "
            f"the folder holds '{self._name_film.title}', give the name to it "
            f"with '{self._name_pin}'; else {self._hand_rule}, pin that name "
            f"with '{self._hand_pin}', and then run the first command"
        )
        return printed(record_fields(question, path=self._folder))

    @property
    def _hand_rule(self) -> str:
        """The step that gives the film a name by hand."""
        return (
            'write the rule of the film by hand, with '
            f'{self._label_words}another movie name that holds the year and '
            'no 3D part, and that Kodi reads whole'
        )

    @property
    def _name_pin(self) -> str:
        """The command that gives the name of the target folder to
        `_name_film`."""
        return pin_command(
            self._name, self._name_film.id, kind='film', replace=True
        )

    @property
    def _hand_pin(self) -> str:
        """The command that pins a name by hand to the film. Raises as
        `_entry` does."""
        return pin_command(None, self._entry.id, kind='film')

    @cached_property
    def _name_film(self) -> Entry | None:
        """The other film whose library name is the name of the target folder
        (`FilmFolder.other_film`). Raises as `_entry` does."""
        return self._film_folder.other_film(self._entry)

    @property
    def _needs_hand_name(self) -> bool:
        """Whether `check` refuses the library name of the film: Kodi does
        not read it whole, or it holds a 3D part beside a 3D label. Raises as
        `_entry` does."""
        return bool(
            FolderName(self._movie).misreading
            or (self._label and count_3d_parts(self._movie))
        )

    @property
    def _label_words(self) -> str:
        """The words of a rule by hand for the 3D label of the video, or
        ''."""
        if not self._label:
            return ''
        return f'the key label = {toml_value(self._label)} and '

    @property
    def _library_name(self) -> LibraryName:
        """The name that the tidy gives the film folder. Raises as `_entry`
        does."""
        return LibraryName(self._movie, 'movie', self._cache)

    @property
    def _hand_way(self) -> str:
        """The steps that give the film another name by hand. Raises as
        `_entry` does."""
        return f"{self._hand_rule}, and pin that name with '{self._hand_pin}'"

    @property
    def _misread_question(self) -> str:
        """The `misread_question` of the film with the path of the target
        folder, or ''. Raises as `_entry` does."""
        question = misread_question(self._entry, self._movie, self._label)
        if not question:
            return ''
        return printed(record_fields(question, path=self._folder))

    @property
    def title_notes(self) -> list[str]:
        """The note of a film that keeps a name by hand because Kodi does
        not read the name of its title whole, or else the `_cut_notes`.
        Raises as `_entry` does."""
        name = self._film_folder.library_name(self._entry)
        if not FolderName(name).misreading:
            return self._cut_notes
        return [
            (
                f'note: the film keeps the name {self._movie} by hand, because '
                'Kodi does not read the name of the database title '
                f"'{visible(self._entry.title)}' whole"
            )
        ]

    @property
    def _loose_layouts(self) -> dict[str, str]:
        """The `_loose_layout` of the video of the film by its path, or an
        empty dict. Raises as `_entry` does."""
        path = self._copies[0]
        titles = (self._movie, self._read_title)
        word = _loose_layout(path, titles, self._entry)
        return {path: word} if word else {}

    @property
    def _cut_notes(self) -> list[str]:
        """The note of a film that the folder name finds only without words of
        it (`FilmFolder.drops_undated_words`), or no note. Raises as `_entry`
        does."""
        if not self._film_folder.drops_undated_words:
            return []
        film = f"'{visible(self._entry.title)}'{year_words(self._entry)}"
        return [
            (
                f'note: the name {slug(self._name)} holds more words than the '
                f'title of the film {film}, which tidy takes for the folder: '
                'for another film, look up that film and hand over the answer '
                "with 'lookup take', then pin the whole name with "
                f"'{self._film_pin(self._name)}', then run tidy again"
            )
        ]

    @property
    def actor_notes(self) -> list[str]:
        """The note of each name of `_actor_images` with 2 or more images.
        Raises as `_entry` does."""
        return [
            f'note: the actor images {" and ".join(map(_quoted, paths))} '
            'have 1 name, letter case and extension ignored: to keep 1 of '
            'them (of paths that differ only in letter case, the last), give '
            'each other one a rule with action = "remove" above each rule '
            'that fits it in catalog.toml, then run plan'
            for paths in self._actor_images.values()
                if len(paths) > 1
        ]  # fmt: skip

    @property
    def _actor_images(self) -> dict[str, list[str]]:
        """The sorted paths of the images in the `.actors/` folders below
        the target folder, by their name without its extension, letter case
        ignored. An image below `sample/` or `extras/` is not an image of
        the film itself."""
        images: dict[str, list[str]] = {}
        for path in sorted(self._files):
            if _in_folder(path, ('sample', 'extras')):
                continue
            placement = self._placement(path)
            if placement.in_actors and placement.extension in ACTOR_IMAGES:
                name = path.rpartition('/')[2].rpartition('.')[0]
                images.setdefault(name.casefold(), []).append(path)
        return images

    @property
    def _candidates_question(self) -> str:
        """The question of a folder that can hold 2 or more films: a pin of
        its whole name tells the film."""
        films = ' or '.join(
            f"the film '{film.title}'{year_words(film)} (id {film.id})"
            for film in self._film_folder.candidates
        )
        question = (
            f'question: the folder can hold {films}: pin the film that it '
            f"holds with '{self._film_pin(self._name)}'"
        )
        return printed(record_fields(question, path=self._folder))

    @property
    def _other_films(self) -> str:
        """The title and the year of each cached film of the title of the
        folder name, or '' when the name has no year or one film has it. A
        pin of that title stops the next run, because no film fits the year.
        Raises as `Cache.named` does."""
        if self._year is None or any(
            film.year == self._year for film in self._titled_films
        ):
            return ''
        return ' and '.join(
            f"'{visible(film.title)}'{year_words(film)}"
            for film in self._titled_films
        )

    @cached_property
    def _titled_films(self) -> list[Entry]:
        """Each cached film of the title of the folder name."""
        return self._cache.named('movie', self._read_title)

    @property
    def _year_film(self) -> Entry | None:
        """The first cached film of the title and the year of the folder
        name, or None."""
        films = (
            film for film in self._titled_films if film.year == self._year
        )
        return next(films, None)

    @property
    def _held_name(self) -> LibraryName:
        """The name of the target folder."""
        return LibraryName(self._name, 'movie', self._cache)

    @property
    def _year_film_question(self) -> str:
        """The question of a folder that a pin gives to a film of another
        year beside `_year_film`. Raises as `_entry` does."""
        pin = self._held_name.pin(self._year_film)
        question = (
            f"question: a pin gives the folder to the film '{self._entry.title}'"
            f'{self._other_year}, and the cache holds the film '
            f"'{self._year_film.title}' of {self._year}: when the folder holds "
            f"the film of {self._year}, give the name to it with '{pin}'; else "
            f'{self._name_way}'
        )
        return printed(record_fields(question, path=self._folder))

    @property
    def _name_way(self) -> str:
        """The step that gives the film of the folder a name of its own: its
        library name, or a name by hand, which needs the year of the film.
        When the folder has the library name, a pin of it tells the film. A
        year in the name of a film without a year brings the question back.
        Raises as `_entry` does."""
        if self._needs_hand_name:
            if self._entry.year is None:
                return (
                    'look up the film with its year, hand over the answer '
                    f"with 'lookup take', {self._hand_way}"
                )
            return self._hand_way
        if self._movie == slug(self._name):
            pin = self._held_name.pin(self._entry)
            return f"pin the name to the film{self._other_year} with '{pin}'"
        if self._entry.year is None:
            return f'rename the folder by hand to {slug(self._entry.title)}'
        return f'rename the folder by hand to {self._movie}'

    @property
    def _year_way(self) -> str:
        """The way out of a folder name with another year than its film.
        Raises as `_entry` does."""
        if self._movie == slug(self._name):
            return _YEAR_WAY
        return f'when the folder holds the cached film, {self._name_way}'

    def _year_question(self, others: str, way: str) -> str:
        """Return the question of a folder name with a year of which the
        cache holds no film, where `others` names the cached films of the
        title, and `way` is the way out without a look-up."""
        return (
            f'question: the cache holds no film of {self._year} for '
            f'{escaped(self._folder)}, but {others}: look up the film of '
            f"{self._year} and hand over the answer with 'lookup take', or {way}"
        )

    @property
    def _bare_3d(self) -> bool:
        """Whether the name of the video of the film holds the word `3d`
        outside the title and the film name, and gives no label. Raises as
        `_entry` does."""
        titles = (self._movie, self._entry.title)
        words = _untitled(self._copies[0], titles).split('.')
        return not self._label and '3d' in words

    @property
    def _layout_way(self) -> str:
        """The step that gives the video of the film a 3D label: a name with
        the layout, or `_part_way` for a film name with a 3D part. The name
        is the name by hand of the folder, or else the film name; it is
        `<folder>` where Kodi does not read the film name whole."""
        if count_3d_parts(self._movie):
            return self._part_way
        video = f'{self._name}.3d.hsbs.mkv'
        name = self._film_folder.hand_name(self._entry, [video])
        if not name:
            is_misread = FolderName(self._movie).misreading
            name = '<folder>' if is_misread else self._movie
        return (
            'give the video the name of the film and the layout, such as '
            f"'{name}.3d.hsbs'"
        )

    @property
    def _part_way(self) -> str:
        """The way out of a film name with a 3D part."""
        return (
            f'the name {self._movie} holds a 3D part; write the rule of the '
            'film by hand, with the key label, such as 3d.hsbs, and a movie '
            'name that holds the year and no 3D part, for the video name '
            '<folder>.<label>'
        )

    @property
    def _label_fault(self) -> str:
        """The reason why the 3D label of the video of the film needs an
        answer, with the way out, or ''. For an entry without a year, a year
        word of the film name counts as the year. Raises as `_entry`
        does."""
        if not self._label:
            return ''
        if self._entry.year is None and FolderName(self._movie).year is None:
            return (
                'the cache holds no year of the film; look up the film with '
                "its year and hand over the answer with 'lookup take'"
            )
        if count_3d_parts(self._movie):
            return f'check refuses its label {self._label}: {self._part_way}'
        return ''

    @property
    def _owner_way(self) -> str:
        """The way out of a name that `_name_owner` holds
        (`_shared_way`): that name is also the pin name of the other
        folder."""
        return _shared_way(
            'film',
            (self._film_pin(self._name), self._film_pin(self._movie)),
            self._owner_film.holds(self._entry),
            is_certain=self._is_one_film,
        )

    @property
    def _owner_film(self) -> FilmFolder:
        """The film that the cache finds by the name of `_name_owner`."""
        return FilmFolder(self._name_owner.partition('/')[2], self._cache)

    @property
    def _is_one_film(self) -> bool:
        """Whether the target folder and `_name_owner`, which holds the film,
        hold 1 film for certain: a pin of each whole name tells the film, or
        its year. Raises as `_entry` does."""
        return self._is_sure and (
            self._cache.is_pinned('movie', self._movie)
            or _is_year(self._owner_film.year, self._entry)
        )

    @property
    def _is_sure(self) -> bool:
        """Whether a pin of the whole name of the target folder tells the
        film, or its year beside the title of `_name_owner`, but not the
        title of a name with a `whole_title`. An original title can also be the
        title of another film. Raises as `_entry` does."""
        return self._cache.is_pinned('movie', self._name) or (
            not self._film_folder.whole_title
            and slug(self._read_title) == slug(self._owner_film.title)
            and _is_year(self._year, self._entry)
        )

    @cached_property
    def _entry(self) -> Entry:
        """The cache entry of the film of the target folder.

        Raises
        ------
        Miss
            The cache holds no entry of the film, or more than 1.
        OSError
            The cache cannot be read.
        ValueError
            The cache holds a fault.
        """
        return self._cache.entry('movie', self._film_folder.id)

    @cached_property
    def _film_folder(self) -> FilmFolder:
        """The film that the cache finds by the name of the target
        folder."""
        return FilmFolder(self._name, self._cache)

    @property
    def _read_title(self) -> str:
        """The title of the name of the target folder."""
        return self._film_folder.title

    @property
    def _year(self) -> int | None:
        """The year of the name of the target folder, or None."""
        return self._film_folder.year

    @property
    def _of_year(self) -> str:
        """The words ` of <year>` of the year of `_year`, or ''."""
        return '' if self._year is None else f' of {self._year}'

    @property
    def _other_year(self) -> str:
        """The words ` of <year>` of the cache film when its year differs
        from the year of the folder name, ` without a year` when it has no
        year, or '': only the look-up by the title alone or a pin finds
        such a film. A film without a year can fit the name (`_fits_name`).
        Raises as `_entry` does."""
        if self._year is None or self._entry.year == self._year:
            return ''
        if self._entry.year is None and self._fits_name:
            return ''
        return year_words(self._entry)

    @property
    def _fits_name(self) -> bool:
        """Whether the name of the target folder fits its film without a
        year: the title of the film ends in the year word, or the film shares
        its library name with `_year_film`. Beside `_year_film`, only a pin of
        the whole name tells the film. Raises as `_entry` does."""
        has_year_word = self._film_folder.has_year_word(self._entry)
        if not self._year_film:
            return has_year_word
        return self._cache.is_pinned('movie', self._name) and (
            has_year_word or self._movie == slug(self._name)
        )

    @property
    def _name_owner(self) -> str:
        """The other folder directly in `movies/` in the save file whose
        name is the library name of the film, case ignored, or ''."""
        return self._owner(self._movie)

    @property
    def _title_table(self) -> str:
        """The rule of each file below the target folder that no other rule
        matches: the film keys, with the key `label` of `_label`. Raises as
        `_entry` does."""
        return (
            f'[[rule]]\nmatch = {self._pattern(self._folder)}\n'
            f'{self._folder_keys}{_label_key(self._label)}'
        )

    @property
    def _folder_keys(self) -> str:
        """The keys `movie` and `tmdb` of a rule of the film, 1 line
        each."""
        return f'movie = {toml_value(self._movie)}\ntmdb = {self._entry.id}\n'

    @property
    def _label(self) -> str:
        """The 3D label of the name of the video of the film
        (`_hand_label`, or else `_label_beside`)."""
        return self._hand_label or _label_beside(
            self._copies[0], (self._entry.title,)
        )

    @property
    def _hand_label(self) -> str:
        """The 3D label of a video that a rule by hand names: the name of
        its folder, which holds the year and no 3D part, then the label. It
        is '' for a name of another form."""
        folder = slug(self._name)
        label = self._video_stem.removeprefix(f'{folder}.')
        by_hand = (
            label != self._video_stem
            and is_3d_label(f'.{label}')
            and FolderName(folder).year is not None
            and not count_3d_parts(folder)
        )
        return label_3d(label) if by_hand else ''

    @property
    def _video_stem(self) -> str:
        """The words of the name of the video of the film, without its
        extension."""
        return slug(self._copies[0].rpartition('/')[2].rpartition('.')[0])

    @property
    def _titles(self) -> list[tuple[str, str]]:
        """The title of the film with the catalog key that sets its
        words."""
        return [
            (
                self._entry.title,
                'movie of the rule of the film folder in catalog.toml',
            )
        ]

    @cached_property
    def _movie(self) -> str:
        """The name by hand of the target folder (`FilmFolder.hand_name`), or
        else the library name of the film. Raises as `_entry` does."""
        hand_name = self._film_folder.hand_name(self._entry, self._copies)
        return hand_name or self._film_folder.library_name(self._entry)

    def _step(self, path: str) -> '_Step':
        """Return the step of the saved file `path` below the target
        folder."""
        placement = self._placement(path)
        if _in_folder(path, ('sample',)):
            return _Step('ruling', _REMOVE, 'sample')
        if path == f'{self._folder}/INFO.yaml':
            return _Step('remove', _REMOVE)
        if self._in_extras(path):
            return _Step('ruling', _KEEP, 'held-extra')
        if _in_folder(path, ('extras',)):
            return _Step('ruling', _REMOVE, 'extra')
        if placement.kind == 'unplanned':
            return self._unplanned_step(path, placement)
        if self._in_place(path):
            return _Step('keep', _KEEP)
        if self._orphan(path, placement):
            return _Step('ruling', _REMOVE, 'film-orphan')
        return _Step('movie')

    def _stem_video(self, path: str) -> str:
        """Return the video of `_Tidy._stem_video` for an image, and the
        `_subtitle_video` for an `.nfo` file: under a film rule, `plan` finds
        the video of an `.nfo` file by its name as for a subtitle."""
        if path.lower().endswith('.nfo'):
            return self._subtitle_video(path)
        return super()._stem_video(path)

    def _placement(self, path: str) -> Placement:
        """Return the placement of the saved file `path` under the film
        rule."""
        return Placement(path, self._film_rule, listed_videos=self._videos)

    @cached_property
    def _film_rule(self) -> Rule | None:
        """The rule of `_title_table`, as `plan` reads it."""
        return Catalog(self._title_table).rule(f'{self._folder}/')

    def _unplanned_step(self, path: str, placement: Placement) -> '_Step':
        """Return the step of the saved file `path` of `placement` that
        `plan` does not place: `keep` for a folder picture of a folder that
        keeps its name, else `remove` and a ruling."""
        picture = (
            path.rpartition('/')[0] == self._folder
            and placement.extension in IMAGES
        )
        if not picture:
            return _Step('ruling', _REMOVE, 'film-file')
        if self._stays:
            return _Step('keep', _KEEP)
        return _Step('ruling', _REMOVE, 'picture')

    @property
    def _stays(self) -> bool:
        """Whether the film keeps the name of the target folder, letter
        case ignored."""
        return self._name.casefold() == self._movie.casefold()

    def _in_place(self, path: str) -> bool:
        """Return whether the saved file `path` stands at its own path as a
        file of the film: directly in a target folder that keeps its name,
        with a stem that takes the stem of the film once its artwork word
        goes, and that follows no video. `plan` matches no subtitle of that
        stem to a video of an old name."""
        stem = ARTWORK.sub('', path.rpartition('.')[0])
        return (
            self._stays
            and path.rpartition('/')[0] == self._folder
            and starts_with_stem(
                stem.casefold(), f'{self._folder}/{self._film.stem}'.casefold()
            )
            and not any(
                starts_with_stem(stem, video) for video in self._videos
            )
        )

    @property
    def _film(self) -> Film:
        """The film of the library name. Raises as `_entry` does."""
        return Film(self._movie)

    def _orphan(self, path: str, placement: Placement) -> bool:
        """Return whether the saved file `path` of `placement` follows a
        video that does not stand in its folder. An `.nfo` file other than
        `movie.nfo` does so without a video of its stem, and a file in a
        subtitle folder when `_unmatched` holds. Elsewhere, a subtitle does
        so when it is no language name and `plan` matches it to no video,
        and artwork outside `.actors/` when its stem without its artwork
        word is no video stem. A file below another folder that is no
        subtitle folder counts as a file of its name directly in the target
        folder."""
        stem = path.rpartition('.')[0]
        if path.lower().endswith('.nfo'):
            return (
                path.rpartition('/')[2].lower() != _MOVIE_NFO
                and stem not in self._videos
            )
        if _in_folder(path, SUBTITLE_FOLDERS):
            return self._unmatched(path, placement)
        name = stem.rpartition('/')[2]
        flat = f'{self._folder}/{name}'
        if placement.kind == 'subtitle':
            return not (
                LANGUAGE_NAME.fullmatch(name)
                or any(starts_with_stem(flat, video) for video in self._videos)
            )
        return (
            placement.kind == 'artwork'
            and not placement.in_actors
            and ARTWORK.sub('', flat) not in self._videos
        )

    def _unmatched(self, path: str, placement: Placement) -> bool:
        """Return whether `plan` matches the subtitle `path` of `placement`
        in a subtitle folder to no video: the file lies in a folder below
        the subtitle folder whose name is no video stem, and the folder
        above the subtitle folder holds a video."""
        base = _code(path, placement)[0]
        parts = path.removeprefix(f'{base}/').split('/')
        stems = {
            video.rpartition('/')[2]
            for video in self._videos
                if video.rpartition('/')[0] == base
        }  # fmt: skip
        return (
            placement.kind == 'subtitle'
            and len(parts) > 2
            and bool(stems)
            and parts[1] not in stems
        )

    def _case_only(self, path: str) -> bool:
        """Return whether the saved file `path`, which its own step keeps,
        differs from its target only in letter case: the folder name
        differs from the film name, or the stem of a file of `_in_place`
        differs from the film stem."""
        name = self._film.stem if self._in_place(path) else ''
        return not path.startswith(f'{self._film.folder}/{name}')

    def _recommendation(self, path: str) -> str:
        """Return the recommended option of the ruling of the saved file
        `path`: the hand row of `_HAND` for a file whose stem, without its
        artwork word, starts with the stem of the film, letter case
        ignored, else the option of `_Tidy`."""
        name = ARTWORK.sub('', path.rpartition('/')[2].rpartition('.')[0])
        hand = _CASES[self._steps[path].case][1] == _HAND and starts_with_stem(
            name.casefold(), self._film.stem.casefold()
        )
        return _HAND[1] if hand else super()._recommendation(path)


class _Step(NamedTuple):
    """What the catalog does with 1 saved file: the word of its record,
    the keys of its own rule or '', the case of its ruling or '', the
    title of the key `title` or '', the count of the episodes whose part
    markers that title leaves out, and whether the line `episodes` of the
    video gives its episodes."""

    rule: str
    keys: str = ''
    case: str = ''
    title: str = ''
    parts: int = 0
    by_line: bool = False

    @property
    def is_kept(self) -> bool:
        """Whether a `keep` rule holds the file, with or without a
        ruling."""
        return self.keys == _KEEP


def _other_words(path: str) -> str:
    """Return the `ReleaseName.other_words` of the file name of `path`."""
    return ReleaseName(path.rpartition('/')[2]).other_words


def _name_words(path: str) -> str:
    """Return the words after the code of the old name of the video `path`:
    the `_library_words`, which keep a label after the part word, or else
    the `_other_words`."""
    return _library_words(path) or _other_words(path)


def _start_words(path: str) -> str:
    """Return the `ReleaseName.start_words` of the file name of `path`."""
    return ReleaseName(path.rpartition('/')[2]).start_words


def _given_words(placement: Placement, title: str | None) -> str:
    """Return the words of a new name after its code: the form of `title`,
    or for None the title of `placement`, which its old name gives."""
    return placement.title if title is None else slug(title)


def _gives_codes(name: str, codes: list[_Code]) -> bool:
    """Return whether Kodi reads the file name `name` as the episodes
    `codes` alone, without a part of an episode."""
    _, read = episodes(name)
    return read == [(*code, 0) for code in codes]


def _label_beside(path: str, titles: tuple[str, ...]) -> str:
    """Return the 3D label of the name of the file `path`. A word of a
    title of `titles` is no word of a label (`_untitled`)."""
    return label_3d(_untitled(path, titles))


def _untitled(path: str, titles: tuple[str, ...]) -> str:
    """Return the words of the name of the file `path`, joined by dots, with
    the word `x` in place of each title of `titles` (`_without_title`)."""
    name = re.sub(r'[\[\](){},;]', ' ', path.rpartition('/')[2])
    words = slug(name).replace('-', '.')
    for title in filter(None, map(slug, titles)):
        words = _without_title(words, title.replace('-', '.'))
    return words


def _without_title(words: str, title: str) -> str:
    """Return `words` with the word `x` in place of the first copy of the
    words `title`, or, without a copy, of each layout word of `title`. Such a
    word gives no label by itself."""
    copy = rf'(?<![^.]){re.escape(title)}(?![^.])'
    if re.search(copy, words):
        return re.sub(copy, 'x', words, count=1)
    layouts = {word for word in title.split('.') if label_3d(f'3d.{word}')}
    return '.'.join(
        'x' if word in layouts else word for word in words.split('.')
    )


def _loose_layout(path: str, titles: tuple[str, ...], entry: Entry) -> str:
    """Return the first layout word of the name of the file `path`, with a
    word `half` before it, or '' for a name with a 3D label. A word of a
    title of `titles` or of `entry` does not count (`_untitled`)."""
    others = sorted(entry.names - {slug(entry.title)})
    words = _untitled(path, (*titles, entry.title, *others))
    found = None if label_3d(words) else LAYOUT_FORM.search(words)
    return found[0] if found else ''


def _hides_label(path: str, titles: tuple[str, ...]) -> bool:
    """Return whether `_untitled` takes the label by hand of the video
    `path` for a title of `titles`: the library name gives a hand title and
    a label (`_hand_keys`), and the label holds each word of a title of
    `titles`."""
    hand_title, label = _hand_keys(_library_words(path))
    label_words = set(label.split('.'))
    return bool(hand_title) and any(
        label_words.issuperset(slug(title).replace('-', '.').split('.'))
        for title in titles
    )


def _library_words(path: str) -> str:
    """Return the words after the episode code of the name of the video
    `path`, or '' for a name that is no library name (`_LIBRARY_STEM`)."""
    stem = path.rpartition('/')[2].rpartition('.')[0]
    found = _LIBRARY_STEM.fullmatch(stem)
    return found[1] if found else ''


def _label_lead(words: str, title: str) -> str:
    """Return the words between `title` and the 3D part that ends `words`,
    or '' for words of another form or with 2 3D parts after the title."""
    tail = words.removeprefix(f'{title}.')
    if (
        tail == words
        or count_3d_parts(tail) > 1
        or not is_3d_label(f'.{tail}')
    ):
        return ''
    return '.'.join(tail.split('.')[:-2])


def _hand_keys(words: str) -> tuple[str, str]:
    """Return the title and the label that a rule by hand gives for the
    `words` of a library name, or 2 empty texts. `plan` takes no 3D label
    without a title, and no title that starts with `3d`."""
    if words.startswith('3d'):
        return '', ''
    if count_3d_parts(words) != 1 or not is_3d_label(f'.{words}'):
        return '', ''
    title = '.'.join(words.split('.')[:-2])
    return (title, label_3d(words)) if title else ('', '')


def _label_key(label: str) -> str:
    """Return the line of the key `label`, or '' for an empty label."""
    return key_lines({'label': label}) if label else ''


def _rule_table(path: str, keys: str, ruling: str) -> str:
    """Return the `[[rule]]` table that matches only `path`, with `keys`,
    and with the ruling id `ruling` when it is not empty."""
    ruled = f'ruling = {toml_value(ruling)}\n' if ruling else ''
    return f'[[rule]]\n{match_line(path)}\n{keys}{ruled}'


def _ruling_table(
    ruling: str, path: str, case: str, recommendation: str
) -> str:
    """Return the `[[ruling]]` table with the id `ruling` of the file
    `path` of the case `case` of `_CASES`, which recommends the option
    `recommendation`."""
    text, options = _CASES[case]
    return (
        f'[[ruling]]\nid = {toml_value(ruling)}\n'
        f'case = {toml_value(f"{path}: {text}")}\n'
        f'options = [{", ".join(map(toml_value, options))}]\n'
        f'recommendation = {toml_value(recommendation)}\n'
    )


def _below(path: str, folders: tuple[str, ...]) -> bool:
    """Return whether `path` is a folder of `folders` or lies below one."""
    return any(
        path == folder or path.startswith(f'{folder}/') for folder in folders
    )


def _same(folder: Path, root: str) -> bool:
    """Return whether `folder` is the folder `root` by file identity, and
    False when either does not exist."""
    try:
        return samefile(folder, root)
    except FileNotFoundError:
        return False


def _walk_key(entry: tuple[str, int, str]) -> list[str]:
    """Return the parts of the path of a listing entry, which sort as a
    walk lists them."""
    return entry[2].split('/')


def _folder_name(folder: str) -> str:
    """Return the library name of the name of the folder `folder`."""
    return slug(folder.partition('/')[2])


def _shared_way(
    title_word: str,
    pins: tuple[str, str],
    holds: bool | None,
    *,
    is_certain: bool,
) -> str:
    """Return the way out of a library name that the target folder and
    another folder take, where `holds` tells whether the other folder holds
    the title too, and `pins` are the pin commands of the 2 folders. A merge
    is the only way when 1 pin fits both folders, or when the other folder
    holds the title and `is_certain`."""
    merge = 'merge the 2 folders by hand'
    if pins[0] == pins[1]:
        return merge
    if holds is False:
        return (
            f'that folder holds another {title_word}: run tidy on it, and '
            'answer its question or apply its plan, then run tidy again'
        )
    if holds and is_certain:
        return merge
    return (
        f'{merge}, or, when they hold 2 {title_word}s, pin the {title_word} '
        f"of each folder with '{pins[0]}' and '{pins[1]}'"
    )


def _quoted(path: str) -> str:
    """Return `path` in its escape form between quotes."""
    return f"'{escaped(path)}'"


def _is_year(year: int | None, entry: Entry) -> bool:
    """Return whether `year` is a year, and the year of `entry`."""
    return year is not None and year == entry.year


def _rename_question(folder: str) -> str:
    """Return the question of the folder `folder` whose name gives no
    library name."""
    return (
        f'question: the name of {escaped(folder)} holds no Latin letter and '
        'no digit: rename the folder to a name with a Latin letter or a digit'
    )


def _no_text(
    path: str,
    limit: int | None = None,
    size: int | None = None,
    *,
    cut: bool = False,
    encoding: str = 'utf-8',
    errors: str = 'replace',
) -> str:
    """Return the text of an INFO.yaml without an entry for the listed file
    at `path`: the plan of a tidy reads no file."""
    return 'files:\n'


def _code(
    path: str, placement: Placement
) -> tuple[str, int | None, int | None]:
    """Return the folder of the video of the file `path`, with the season
    and the episode of its `placement`: the folder of the file, or the
    folder above its last subtitle folder."""
    return (SubtitlePath.of(path).base, placement.season, placement.episode)


def _in_folder(path: str, names: Collection[str]) -> bool:
    """Return whether a folder below the title folder of the saved file
    `path` has a name of `names`, case ignored."""
    return any(part.casefold() in names for part in path.split('/')[2:-1])


def _image_key(path: str) -> str:
    """Return the path of an image without its extension, with its letter
    case folded, or '' for the path of another file."""
    stem, _, extension = path.rpartition('.')
    return stem.casefold() if extension.lower() in IMAGES else ''


def _sibling(path: str, name: str) -> str:
    """Return the path of the entry `name` in the folder of the entry
    `path`: `name` alone for an entry at the top of the scan."""
    folder, slash, _ = path.rpartition('/')
    return f'{folder}{slash}{name}'


def _case_part(old: str, new: str) -> tuple[str, str]:
    """Return the path of the first part of the path `old` whose name
    differs from the name of the part of the path `new` at the same place,
    and that name of `new`."""
    olds = old.split('/')
    news = new.split('/')
    index = next(
        index
        for index, (part, target) in enumerate(zip(olds, news, strict=True))
            if part != target
    )  # fmt: skip
    return '/'.join(olds[: index + 1]), news[index]

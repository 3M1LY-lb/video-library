"""Property of `check --library` against a model of 1 show folder."""

import re
from typing import NamedTuple
from unittest import TestCase

from hypothesis import given
from hypothesis import strategies as st

from tests.property.tool import call, work_folder

_FOLDER = 'shows/x'
_VIDEOS = ('mkv', 'mp4')


class Row(NamedTuple):
    """A row of the plan. `old` and `new` are file names of the folder, or
    None for a path outside it."""

    action: str
    old: str | None
    new: str | None
    held: bool


class Folder(NamedTuple):
    """The model: the library folder with its spelling and its file names,
    the file names of a folder beside it, and the rows of the plan part."""

    spelling: str
    library: list[str]
    beside: list[str]
    rows: list[Row]

    @property
    def two_widths(self) -> bool:
        """Whether a new video stands in a folder of 2 widths."""
        widths = {
            len(re.search(r'e(\d+)', name)[1]) for name in videos(self.seen)
        }
        return len(widths) > 1 and bool(videos(self.arrived))

    @property
    def equal_stems(self) -> bool:
        """Whether a new video shares its stem with another video."""
        return any(
            stem(name) == stem(other)
            for name in videos(self.arrived)
            for other in videos(self.named) - {name}
        )

    @property
    def lone_subtitles(self) -> set[str]:
        """The new subtitles without a video of their stem."""
        stems = {stem(name) for name in videos(self.named)}
        return {
            row.new
            for row in self.moves
            if row.new.endswith('.srt')
            and row.new.removesuffix('.en.srt') not in stems
        }

    @property
    def other_case(self) -> bool:
        """Whether a library file stays in a folder of another spelling."""
        return self.spelling != _FOLDER and bool(self.seen - self.arrived)

    @property
    def seen(self) -> set[str]:
        """The names that a person sees in the folder after `apply` and
        `delete`, which take no step for a row with an open ruling."""
        names = set(self.library)
        for row in self.rows:
            if not row.held:
                names.discard(row.old)
        return names | self.arrived | self.kept

    @property
    def named(self) -> set[str]:
        """The names of `seen`, and the new names that wait for a ruling."""
        return self.seen | {row.new for row in self.moves}

    @property
    def arrived(self) -> set[str]:
        """The new names of the moves without an open ruling."""
        return {row.new for row in self.moves if not row.held}

    @property
    def moves(self) -> list[Row]:
        """The rows that move a file into the folder or in it."""
        return [row for row in self.rows if row.action == 'move']

    @property
    def kept(self) -> set[str]:
        """The names of the kept files."""
        return {row.new for row in self.rows if row.action == 'keep'}

    @property
    def table(self) -> list[tuple[str, str, str, str]]:
        """The fields of each row of the plan table."""
        fields = []
        for index, row in enumerate(self.rows):
            old = f'{self.spelling}/{row.old}' if row.old else f'new/{index}'
            new = f'{_FOLDER}/{row.new}' if row.new else ''
            if row.action == 'remove':
                new = f'_removed/{old}'
            fields.append((row.action, old, new, 'case' if row.held else ''))
        return fields

    @property
    def paths(self) -> list[str]:
        """The paths of the save file."""
        return [
            *(f'{self.spelling}/{name}' for name in self.library),
            *(f'{_FOLDER}/s02/{name}' for name in self.beside),
        ]


def stem(name: str) -> str:
    """Return the name of a video without its extension."""
    return name.rpartition('.')[0]


def videos(names: set[str]) -> set[str]:
    """Return the names of the videos of `names`."""
    return {name for name in names if name.endswith(_VIDEOS)}


def names() -> st.SearchStrategy[str]:
    """Draw the name of an episode video or of its subtitle."""
    return st.builds(
        'x.s01e{:0{}}{}.{}'.format,
        st.sampled_from((1, 2, 10, 100)),
        st.sampled_from((2, 3)),
        st.sampled_from(('', '.a')),
        st.sampled_from((*_VIDEOS, 'en.srt')),
    )


@st.composite
def folders(draw: st.DrawFn) -> Folder:
    """Draw a library folder and the rows of a plan part: files that arrive
    under a new name, and library files that get a row. A kept file stands
    only in a folder of the spelling of the plan."""
    spelling = draw(st.sampled_from((_FOLDER, _FOLDER, 'shows/X', 'Shows/x')))
    library = draw(st.lists(names(), unique=True, min_size=1, max_size=5))
    listed = draw(st.lists(st.sampled_from(library), unique=True))
    fresh = st.one_of(names(), st.sampled_from(library))
    new = iter(draw(st.lists(fresh, unique=True, min_size=8, max_size=8)))
    actions = ('move', 'remove', 'delete', 'keep')
    if spelling != _FOLDER:
        actions = actions[:3]
    rows = []
    for old in listed:
        action = draw(st.sampled_from(actions))
        name = {'keep': old, 'move': next(new)}.get(action)
        held = action != 'keep' and draw(st.booleans())
        rows.append(Row(action, old, name, held))
    for _ in range(draw(st.integers(1, 3))):
        rows.append(Row('move', None, next(new), draw(st.booleans())))
    return Folder(spelling, library, draw(st.lists(names(), max_size=2,
                  unique=True)), rows)  # fmt: skip


class CheckLibraryTests(TestCase):
    """Property tests for video_library.cli.main, `check --library`."""

    @given(folders())
    def test_library(t, folder: Folder) -> None:
        """`check --library` refuses 2 widths, an equal stem, a subtitle
        without a video and a folder in another letter case exactly when the
        model does. The listing holds only the files with a row."""
        with work_folder() as work:
            (work / 'listing.tsv').write_text(
                ''.join(f'f\t1\t{old}\n' for _, old, _, _ in folder.table)
            )
            (work / 'plan.tsv').write_text(
                ''.join('\t'.join(row) + '\n' for row in folder.table)
            )
            (work / 'library.tsv').write_text(
                ''.join(f'f\t1\t{path}\n' for path in folder.paths)
            )
            batch = str(work / 'library.json')

            imported = call(
                'inspect', 'import', '--listing', str(work / 'library.tsv'),
                '--batch', batch,
            )  # fmt: skip
            ret = call(
                'check', '--listing', str(work / 'listing.tsv'),
                '--plan', str(work / 'plan.tsv'), '--library', batch,
            )  # fmt: skip

        lines = ret.stdout.splitlines()
        lone = f'not a subtitle name: {_FOLDER}/'
        t.assertEqual(imported.code, 0, imported.stdout)
        t.assertEqual(
            any(line.startswith('episode numbers of ') for line in lines),
            folder.two_widths,
            ret.stdout,
        )
        t.assertEqual(
            any(re.match(r'stem \S+ names ', line) for line in lines),
            folder.equal_stems,
            ret.stdout,
        )
        t.assertEqual(
            any(line.startswith('library folder differs') for line in lines),
            folder.other_case,
            ret.stdout,
        )
        t.assertEqual(
            {line.removeprefix(lone) for line in lines if lone in line},
            folder.lone_subtitles,
            ret.stdout,
        )

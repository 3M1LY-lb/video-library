"""Property of the dry runs: `apply`, `undo`, and `delete` give the answer of
the real run on a drawn drive."""

from os import mkfifo
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from hypothesis import given
from hypothesis import strategies as st

from tests.property.tool import Outcome, call, work_folder
from video_library.drive import Drive
from video_library.drive_model import DriveModel
from video_library.library import folders_of
from video_library.steps import DriveStep, RemoveFile

Item = tuple[str, str]

# The states of 1 plan row that `apply` takes, and those that it refuses.
MOVE_TAKEN = ('ready', 'started', 'stopped after')
# A `refill` item is a move, and a later move that fills its old path. These
# states belong to the later move.
REFILL_BEGUN = ('refill started', 'refill stopped after')
MOVE_REFUSED = (
    'target taken', 'target folder', 'target link', 'target of 2 rows',
    'source missing', 'source folder', 'source link', 'other size',
    'file at new folder',
)  # fmt: skip
APPLY_TAKEN = {
    'move': MOVE_TAKEN,
    'remove': MOVE_TAKEN,
    'create': MOVE_TAKEN,
    'refill': (*MOVE_TAKEN, *REFILL_BEGUN),
    'rmdir': ('ready', 'started', 'stopped after', 'holds a file'),
    'keep': ('ready',),
}
# The states of an old file that `delete` and a kept row refuse.
OLD_REFUSED = (
    'source missing', 'source folder', 'source link', 'source pipe',
    'other size',
)  # fmt: skip
APPLY_REFUSED = {
    'move': MOVE_REFUSED,
    'remove': MOVE_REFUSED,
    'create': (
        'target taken', 'target folder', 'target link', 'file at new folder',
        'scratch taken', 'scratch folder', 'preview missing',
    ),
    'rmdir': ('source link', 'file at old folder'),
    'refill': (
        'target taken', 'source missing', 'other size', 'refill missing',
        'refill other size',
    ),
    'keep': OLD_REFUSED,
}  # fmt: skip
DELETE_TAKEN = {'delete': MOVE_TAKEN}
DELETE_REFUSED = {'delete': OLD_REFUSED}
# The changes of the drive between `apply` and `undo`.
MOVE_KEPT = ('ready', 'started', 'stopped after', 'new folder holds a file')
MOVE_PROBLEMS = (
    'old path taken', 'old link', 'new missing', 'new folder missing',
    'new link', 'new other size', 'file at old folder',
)  # fmt: skip
UNDO_TAKEN = {
    'move': MOVE_KEPT,
    'remove': MOVE_KEPT,
    'create': (
        *MOVE_KEPT, 'new missing', 'changed', 'undone, folder missing',
        'folder made again',
    ),
    'rmdir': ('ready', 'started', 'stopped after'),
    'refill': MOVE_KEPT,
}  # fmt: skip
UNDO_REFUSED = {
    'move': MOVE_PROBLEMS,
    'remove': MOVE_PROBLEMS,
    'create': ('new link', 'new folder missing', 'file at new folder'),
    'rmdir': ('file at old folder', 'old link', 'old pipe'),
    'refill': MOVE_PROBLEMS,
}
STEP_LINES = (
    'make folder: ', 'move: ', 'remove: ', 'create: ', 'not empty: ',
    'remove folder if empty: ', 'done before: ',
)  # fmt: skip
UNDO_LINES = (
    'make folder: ', 'move back: ', 'remove new file: ',
    'remove new folder: ', 'changed since the run, kept: ',
    'not empty, kept: ', 'new folder missing, counts as reversed: ',
)  # fmt: skip


@st.composite
def items(
    draw: st.DrawFn,
    taken: dict[str, tuple[str, ...]],
    refused: dict[str, tuple[str, ...]],
) -> tuple[bool, list[Item]]:
    """Draw whether a run refuses its plan, then the kind and the state of
    each row. At least 1 row of a refused plan has a state of `refused`."""
    is_refused = draw(st.booleans(), 'refused')
    kinds = draw(
        st.lists(st.sampled_from(sorted(taken)), min_size=1, max_size=4)
    )
    first = draw(st.integers(0, len(kinds) - 1)) if is_refused else None
    drawn = []
    for number, kind in enumerate(kinds):
        states = refused[kind] if is_refused else taken[kind]
        if is_refused and number != first:
            states = (*taken[kind], *refused[kind])
        drawn.append((kind, draw(st.sampled_from(states))))
    return is_refused, drawn


class Work:
    """A drive, its plan, and its journal in 1 work folder."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.root = folder / 'drive'
        self.root.mkdir()
        # Each command refuses an empty root folder, and a plan can empty
        # this one.
        self.write('other.txt')
        self.rows: list[tuple[str, str, str]] = []
        self.last_rows: list[tuple[str, str, str]] = []
        self.sizes: dict[str, int] = {}

    def write(self, path: str, data: str = 'data') -> None:
        """Write a file of the drive with its folders."""
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(data)

    def spoil(self, path: str, state: str) -> None:
        """Put a folder or a link at a path, in place of its file."""
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.unlink(missing_ok=True)
        if state.endswith('folder'):
            target.mkdir()
        else:
            target.symlink_to('nowhere')

    def log(self, state: str, row: tuple[str, str, str]) -> None:
        """Append a line to the journal."""
        with (self.folder / 'journal.tsv').open('a') as journal:
            journal.write('\t'.join((state, *row)) + '\n')

    def add(self, number: int, kind: str, state: str) -> None:
        """Add the row of an item to the plan, and its state to the
        drive."""
        old, new = paths(number, kind)
        row = ('move' if kind == 'refill' else kind, old, new)
        folder = old.partition('/')[0]
        if kind == 'rmdir':
            self.last_rows.append(row)
            self.add_folder(old, state)
        elif kind == 'create':
            self.rows.append(row)
            self.add_new_file(new, state)
        else:
            self.rows.append(row)
            is_moved = state in REFILL_BEGUN
            self.add_old_file(old, new, 'stopped after' if is_moved else state)
            if kind in ('move', 'remove') and state in MOVE_TAKEN:
                self.last_rows.append(('rmdir', folder, ''))
        if state == 'target of 2 rows':
            twin = f'{folder}/twin.mkv'
            self.write(twin)
            self.sizes[twin] = 4
            self.rows.append((kind, twin, new))
        if state in ('started', 'stopped after'):
            self.log('start', row)
        if state == 'file at new folder':
            self.write(new.rpartition('/')[0])
        if kind == 'refill':
            self.add_refill(number, row, state)

    def add_refill(
        self, number: int, first: tuple[str, str, str], state: str
    ) -> None:
        """Add the row that fills the old path of the `first` row, and its
        state."""
        row = refill(number)
        _, old, new = row
        self.rows.append(row)
        self.sizes[old] = 5
        if state in APPLY_TAKEN['refill']:
            self.last_rows.append(('rmdir', old.partition('/')[0], ''))
        if state != 'refill missing':
            self.write(old, 'longer' if state.endswith('size') else 'newer')
        if state in REFILL_BEGUN:
            self.log('done', first)
            self.log('start', row)
        if state == 'refill stopped after':
            (self.root / old).rename(self.root / new)

    def add_folder(self, old: str, state: str) -> None:
        """Write the drive of a removed folder."""
        if state == 'source link':
            self.spoil(old, state)
        elif state == 'file at old folder':
            self.write(old)
        elif state != 'stopped after':
            (self.root / old).mkdir()
        if state == 'holds a file':
            self.write(f'{old}/kept.txt')

    def add_new_file(self, new: str, state: str) -> None:
        """Write the preview file and the drive of a new file."""
        folder, _, name = new.rpartition('/')
        scratch = f'{folder}/.{name}.video-library-partial'
        preview = self.folder / 'preview' / new
        preview.parent.mkdir(parents=True)
        if state != 'preview missing':
            preview.write_text('files:\n')
        if state == 'stopped after':
            self.write(new, 'files:\n')
        elif state in ('started', 'scratch taken'):
            self.write(scratch, 'fil')
        elif state == 'scratch folder':
            self.spoil(scratch, state)
        else:
            self.add_target(new, state)

    def add_old_file(self, old: str, new: str, state: str) -> None:
        """Write the drive of a moved, a kept, or a deleted file."""
        self.sizes[old] = 4
        self.write(old, 'longer' if state == 'other size' else 'data')
        if state in ('source missing', 'stopped after'):
            (self.root / old).unlink()
        if state == 'stopped after' and new:
            self.write(new)
        if state in ('source folder', 'source link'):
            self.spoil(old, state)
        if state == 'source pipe':
            # A pipe has the size 0, so only its kind refuses it.
            self.sizes[old] = 0
            (self.root / old).unlink()
            mkfifo(self.root / old)
        self.add_target(new, state)

    def add_target(self, new: str, state: str) -> None:
        """Write what stands at the new path of a row."""
        if state == 'target taken':
            self.write(new, 'other data')
        if state in ('target folder', 'target link'):
            self.spoil(new, state)

    def change(self, number: int, kind: str, state: str) -> None:
        """Change the drive after `apply` as the state of an item says."""
        is_refill = kind == 'refill'
        row = refill(number) if is_refill else (kind, *paths(number, kind))
        _, old, new = row
        folder = new.rpartition('/')[0]
        if state in ('started', 'stopped after'):
            self.log('undo', row)
        if state == 'stopped after':
            self.reverse(old, new)
        if state == 'undone, folder missing':
            self.log('undo', row)
            self.log('undone', row)
        is_gone = state.endswith('folder missing')
        if is_gone or state in ('new missing', 'file at new folder'):
            (self.root / new).unlink()
        if is_gone or state == 'file at new folder':
            (self.root / folder).rmdir()
        if state == 'file at new folder':
            self.write(folder)
        movies = self.root / 'movies'
        if state == 'undone, folder missing' and not any(movies.iterdir()):
            movies.rmdir()
        if state == 'folder made again':
            (self.root / new).unlink()
            self.log('start', ('mkdir', '', folder))
            self.log('done', ('mkdir', '', folder))
        if state == 'changed':
            self.write(new, 'changed\n')
        if state == 'new other size':
            self.write(new, 'longer')
        if state == 'new folder holds a file':
            self.write(f'{folder}/notes.txt')
        if state == 'old path taken':
            self.write(old)
        if state in ('old link', 'new link'):
            self.spoil(old if state == 'old link' else new, state)
        if state == 'old pipe':
            mkfifo(self.root / old)
        if state == 'file at old folder':
            self.write(old.partition('/')[0])

    def reverse(self, old: str, new: str) -> None:
        """Take the reversal of a row by hand."""
        if not new:
            (self.root / old).mkdir()
        elif old:
            (self.root / old).parent.mkdir(exist_ok=True)
            (self.root / new).rename(self.root / old)
        else:
            (self.root / new).unlink()

    def save(self) -> None:
        """Write the listing and the plan."""
        (self.folder / 'preview').mkdir(exist_ok=True)
        listing = ''.join(f'f\t{s}\t{p}\n' for p, s in self.sizes.items())
        (self.folder / 'listing.tsv').write_text(listing)
        rows = self.rows + self.last_rows
        plan = ''.join('\t'.join((*row, '')) + '\n' for row in rows)
        (self.folder / 'plan.tsv').write_text(plan)

    def call(self, command: str, *flags: str) -> Outcome:
        """Run a drive command on this drive, without the check of the plan
        file, which reads no drive."""
        names = {'--listing': 'listing.tsv', '--plan': 'plan.tsv',
                 '--root': 'drive', '--journal': 'journal.tsv'}  # fmt: skip
        options = [
            f'{key}={self.folder / name}' for key, name in names.items()
        ]
        with patch('video_library.cli.check_plan', autospec=True) as check:
            check.return_value.notes = check.return_value.problems = []
            return call(command, *options, *flags)

    @property
    def facts(self) -> dict[str, tuple[bool, int]]:
        """Whether each path of the drive is a folder, and the size of each
        file."""
        return {
            str(path.relative_to(self.root)): self.fact(
                path.relative_to(self.root).as_posix(),
                path.is_dir(),
                path.lstat().st_size,
            )
            for path in self.root.rglob('*')
        }

    def model_facts(self, model: DriveModel) -> dict[str, tuple[bool, int]]:
        """Return `facts` as a model holds them, for each path that the
        drive or the plan names."""
        named = set(self.facts)
        for _, *row_paths in self.rows + self.last_rows:
            for path in filter(None, row_paths):
                named |= {path, *folders_of(path)}
        entries = {path: model.entry(path) for path in named}
        return {
            path: self.fact(path, entry.is_folder, entry.size)
            for path, entry in entries.items()
                if entry
        }  # fmt: skip

    def fact(self, path: str, is_folder: bool, size: int) -> tuple[bool, int]:
        """Return the fact of 1 path, without the size of a folder and of a
        new file, whose size the model does not hold."""
        sized = not is_folder and ('create', '', path) not in self.rows
        return is_folder, size if sized else 0


def paths(number: int, kind: str) -> tuple[str, str]:
    """Return the old and the new path of an item."""
    old = f'in{number}/film.x.mkv'
    new = f'movies/film.x.{number}'
    return {
        'move': (old, f'{new}/film.x.mkv'),
        'remove': (old, f'_removed/{old}'),
        'create': ('', f'{new}/INFO.yaml'),
        'delete': (old, ''),
        'keep': (old, old),
        'rmdir': (f'in{number}', ''),
        'refill': (old, f'{new}/film.x.mkv'),
    }[kind]


def refill(number: int) -> tuple[str, str, str]:
    """Return the row that fills the old path of a `refill` item."""
    return 'move', f'late{number}/film.x.mkv', f'in{number}/film.x.mkv'


class SeenModel(DriveModel):
    """A drive model that lists its steps."""

    def __init__(self, drive: Drive | DriveModel, freed: object = ()) -> None:
        super().__init__(drive, freed)
        self.drive = drive
        self.taken: list[DriveStep] = []

    def take(self, step: DriveStep) -> None:
        self.taken.append(step)
        super().take(step)


class DryRunTests(TestCase):
    """Property tests for the dry runs of video_library.cli.main."""

    @given(items(APPLY_TAKEN, APPLY_REFUSED))
    def test_apply(t, drawn: tuple[bool, list[Item]]) -> None:
        is_refused, rows = drawn
        with work_folder() as folder:
            work = write(folder, rows)
            dry, model = t.dry_run(work, 'apply')
            real = work.call('apply', '--real')

            t.assertEqual((dry.code, real.code), (is_refused, is_refused))
            lines, summary = split(dry)
            real_lines, real_summary = split(real)
            if not is_refused:
                t.assertEqual(lines, real_lines[:-1])
                t.assertEqual(model, work.facts)
                return
            refusals = [
                line for line in lines if not line.startswith(STEP_LINES)
            ]
            t.assertIn(f'found {len(refusals)} problem', summary)
            if real_summary.startswith('run not started: '):
                # The real run then takes no step, so it meets no problem of
                # a later test.
                t.assertEqual(
                    real_lines, [r for r in refusals if r in real_lines]
                )
                return
            stop = f'run stopped: {refusals[0]}'
            t.assertIn(stop, real_lines)
            taken = real_lines[: real_lines.index(stop)]
            t.assertEqual(taken, lines[: lines.index(refusals[0])])

    @given(items(UNDO_TAKEN, UNDO_REFUSED))
    def test_undo(t, drawn: tuple[bool, list[Item]]) -> None:
        is_refused, rows = drawn
        with work_folder() as folder:
            work = write(folder, [(kind, 'ready') for kind, _ in rows])
            applied = work.call('apply', '--real')
            t.assertEqual(applied.code, 0, applied)
            for number, (kind, state) in enumerate(rows):
                work.change(number, kind, state)
            dry, model = t.dry_run(work, 'undo')
            real = work.call('undo', '--real')

            t.assertEqual((dry.code, real.code), (is_refused, is_refused))
            lines, summary = split(dry)
            real_lines, real_summary = split(real)
            if is_refused and summary == real_summary:
                # The drive refuses a path of the journal, or a new file is
                # missing with its folder.
                t.assertEqual((lines, real_lines), ([], []))
            elif is_refused:
                # The real run stops before a change, at the first problem.
                stop = real_summary.removeprefix('run stopped: ')
                refusals = [
                    line for line in lines if not line.startswith(UNDO_LINES)
                ]
                t.assertEqual((real_lines, stop), ([], refusals[0]))
            else:
                t.assertEqual(lines, real_lines)
                t.assertEqual(model, work.facts)

    @given(items(DELETE_TAKEN, DELETE_REFUSED))
    def test_delete(t, drawn: tuple[bool, list[Item]]) -> None:
        is_refused, rows = drawn
        with work_folder() as folder:
            work = write(folder, rows)
            dry, _ = t.dry_run(work, 'delete')
            lines, summary = split(dry)
            deleted = [
                line.removeprefix('delete: ').removesuffix(' (4 bytes)')
                for line in lines
                    if line.startswith('delete: ')
            ]  # fmt: skip
            modelled = {}
            if not is_refused:
                with Drive(work.root) as drive:
                    model = DriveModel(drive)
                    for path in deleted:
                        model.take(RemoveFile(path, 4))
                    modelled = work.model_facts(model)
            real = work.call('delete', '--real')

            t.assertEqual((dry.code, real.code), (is_refused, is_refused))
            real_lines, real_summary = split(real)
            if is_refused:
                t.assertEqual((lines, summary), (real_lines, real_summary))
            else:
                done = [f'deleted: {path}' for path in deleted]
                t.assertEqual(real_lines, lines + done)
                t.assertEqual(modelled, work.facts)

    def dry_run(
        t, work: Work, command: str
    ) -> tuple[Outcome, dict[str, tuple[bool, int]]]:
        """Run a command dry. Return its outcome, and the drive as the model
        of the run holds it at the end, or nothing for a run without a
        model or with a problem."""
        before = work.facts
        models: list[SeenModel] = []

        def model(*arguments: object) -> SeenModel:
            models.append(SeenModel(*arguments))
            return models[-1]

        with patch(
            'video_library.apply.DriveModel', autospec=True, side_effect=model
        ):
            dry = work.call(command)
        t.assertEqual(work.facts, before)
        if dry.code or command == 'delete':
            return dry, {}
        # The other models serve 1 row each, and take no step.
        run_model = max(models, key=lambda seen: len(seen.taken))
        with run_model.drive:
            return dry, work.model_facts(run_model)


def write(folder: Path, rows: list[Item]) -> Work:
    """Write the drive, the plan, and the journal of the drawn rows."""
    work = Work(folder)
    for number, (kind, state) in enumerate(rows):
        work.add(number, kind, state)
    work.save()
    return work


def split(outcome: Outcome) -> tuple[list[str], str]:
    """Return the lines of a run, and its summary. The line of a removed
    folder takes the words of the dry run."""
    text = outcome.stdout.replace(
        'removed folder: ', 'remove folder if empty: '
    )
    *lines, summary = text.splitlines()
    return lines, summary

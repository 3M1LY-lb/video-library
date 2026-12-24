"""Apply an approved plan to a drive, and undo or verify the result.

A real run moves each file with a rename on one filesystem that never
replaces a target. It removes only the files and folders that a run made,
and the delete rows only in `delete`. It changes no mode and no owner. A
journal outside the drive records each step before and after it runs.
"""

import os
from collections.abc import Iterable, Iterator
from functools import cached_property
from pathlib import Path
from tempfile import mkstemp

from .drive import Drive, DriveEntry, DriveRefusal
from .journal import Entry, Journal
from .library import Row, folders_of, resolves_inside
from .noreplace import rename
from .steps import (
    UNLISTED,
    CreateFile,
    DriveStep,
    MakeFolder,
    MoveFile,
    RemoveFile,
    RemoveFolder,
    is_copy,
    listed_refusal,
)

MOVES = frozenset(('move', 'remove'))
RUN_ACTIONS = frozenset(('move', 'remove', 'create'))
ACTIONS = RUN_ACTIONS | frozenset(('rmdir', 'delete', 'keep'))
PROBE_PREFIX = '.video-library-probe-'
_MADE_FOLDER = DriveEntry(
    is_file=False, is_folder=True, size=0, other_device=False
)
# The model of a dry run holds no content, so a new file has no true size.
_MADE_FILE = DriveEntry(
    is_file=True, is_folder=False, size=0, other_device=False
)


class RunStopped(Exception):
    """A real run stopped before a step that it must not take."""


class DriveRun:
    """One run of the rows of an approved plan against a drive root."""

    def __init__(
        self,
        drive: 'Drive | _DriveModel',
        rows: list[Row],
        sizes: dict[str, int],
        preview: Path,
        journal: Path,
        scope: str = '',
    ) -> None:
        self._drive = drive
        self._rows = rows
        self._sizes = sizes
        self._preview = preview
        self._journal = Journal(journal)
        self._scope = scope

    @property
    def step_count(self) -> int:
        """The number of steps of this run."""
        return len(self._steps)

    @property
    def failures(self) -> list[str]:
        """Each preflight failure of the steps and the keep rows of this
        run."""
        failures = self._run_failures
        for row in self._steps + self._kept_rows:
            failures.extend(self._row_failures(row))
        return list(dict.fromkeys(failures))

    @property
    def _run_failures(self) -> list[str]:
        """Each preflight failure of the root, the journal, and the actions
        of the plan."""
        failures = []
        if refusal := self._drive.refusal('.'):
            failures.append(refusal)
        elif not self._drive.writable:
            failures.append(f'root is not writable: {self._drive.root}')
        failures.extend(self._journal_failures)
        failures.extend(
            f'unknown action {row.action}: {row.old or row.new}'
            for row in self._rows
                if row.action not in ACTIONS
        )  # fmt: skip
        return failures

    def apply(self, real: bool) -> Iterator[str]:
        """Take the steps of this run, or only list them in a dry run.

        Yields
        ------
        str
            The line of each step, after the step, or in a dry run each
            failure of its row.

        Raises
        ------
        RunStopped
            The journal cannot serve the run, the probe fails, or a step
            meets an open ruling, a path that the drive refuses, a preview
            file outside the preview folder, an existing new path, or an
            old file that has left its path. A dry run finds a problem.
        DriveRefusal
            The root is no longer the folder that the run opened.
            The drive refuses a path of the run.
        """
        if not real:
            yield from self._dry_apply()
            return
        self._check_journal()
        self._probe()
        self._resume()
        for row in self._steps:
            refusal = self._preview_refusal(row) or self._root_refusal(row)
            if refusal:
                raise RunStopped(refusal)
            if self._done(row):
                yield _done_text(row)
            else:
                self._refuse(row)
                yield from self._take(row)

    def _dry_apply(self) -> Iterator[str]:
        """List each step of this run as a model of the drive takes it, or
        each failure of its row.

        The model takes each step before the tests of the next one, because
        a step can depend on an earlier one.

        Raises
        ------
        RunStopped
            The real run refuses a row, the root or the journal.
        """
        drive = _DriveModel(self._drive, self._leftovers)
        modelled = DriveRun(
            drive,
            self._rows,
            self._sizes,
            self._preview,
            self._journal.path,
            self._scope,
        )
        # The modelled run asks the journal that this run holds.
        modelled._journal = self._journal
        problems = dict.fromkeys(self._run_failures)
        yield from problems
        for row in self._steps + self._kept_rows:
            lines: list[str] = []
            try:
                failures = self._row_failures(row)
                if not failures and row.action != 'keep':
                    lines = modelled._model_step(row)
            except (RunStopped, DriveRefusal, OSError) as stop:
                failures = [str(stop)]
            if failures:
                # A later row then gives only its own failures.
                drive.take(row)
            failures = [line for line in failures if line not in problems]
            problems |= dict.fromkeys(failures)
            yield from failures or lines
        if problems:
            raise _dry_stop(len(problems))

    @property
    def _leftovers(self) -> list[str]:
        """The scratch path of each create row that a stop can leave, which
        the resume of a real run empties."""
        return [
            self._scratch(entry.row)
            for entry in self._last_entries
                if self._leaves_scratch(entry)
        ]  # fmt: skip

    def _model_step(self, row: Row) -> list[str]:
        """Take one step in the model of a dry run, after each read test of
        a real run, and return its lines."""
        if self._done(row):
            return [_done_text(row)]
        if line := self._kept_folder(row):
            return [line]
        self._check_step(row)
        if row.action == 'create':
            # A preview file that does not open stops the real run.
            self._preview_data(row)
        lines = [
            _step_text(MakeFolder(folder).row)
            for folder in self._new_folders(row)
        ]
        self._drive.take(row)
        return [*lines, _step_text(row)]

    def _step(self, row: Row, listed: bool = True) -> DriveStep:
        """Return the step of a row of the plan or the journal. Only a
        `listed` move tests the size of the file."""
        if row.action == 'delete':
            return self._removal(row)
        if row.action == 'rmdir':
            return RemoveFolder(row.old)
        if row.action == 'mkdir':
            return MakeFolder(row.new)
        if row.action == 'create':
            return self._new_file(row)
        return self._move(row, listed)

    @property
    def deletions(self) -> list[str]:
        """One line per delete row: its size on the drive, or its failure.

        Raises
        ------
        RunStopped
            The journal cannot serve the run.
        DriveRefusal
            The drive refuses a path of a row.
        """
        self._check_journal()
        return [self._deletion(row) for row in self._delete_rows]

    @property
    def delete_failures(self) -> list[str]:
        """Each failure of a delete row.

        Raises
        ------
        DriveRefusal
            The drive refuses a path of a row.
        """
        failures = [self._delete_failure(row) for row in self._delete_rows]
        return [failure for failure in failures if failure]

    def delete(self) -> Iterator[str]:
        """Delete the files of the delete rows, after a check of each row.

        Yields
        ------
        str
            The line of each deleted file, after the delete.

        Raises
        ------
        RunStopped
            The journal cannot serve the run, or a delete row fails the
            check.
        DriveRefusal
            The root is no longer the folder that the run opened.
            The drive refuses a path of the run.
        """
        self._check_journal()
        failures = self.delete_failures
        if failures:
            raise RunStopped(
                f'delete not started: {_failing_rows_text(failures)}'
            )
        self._resume()
        for row in self._delete_rows:
            if self._deleted(row):
                continue
            failure = self._delete_failure(row)
            if failure:
                raise RunStopped(failure)
            self._begin('start', row)
            self._path(row.old).unlink()
            self._journal.record('done', row)
            yield f'deleted: {row.old}'

    def undo(self, real: bool) -> Iterator[str]:
        """Reverse the done steps of the journal in reverse order.

        A dry run takes each reversal only in a model of the drive, and
        tests each step in that model. A real run does the same before its
        first change.

        Yields
        ------
        str
            The line of each done step, after its reversal, or in a dry
            run each problem of the step.

        Raises
        ------
        RunStopped
            The journal cannot serve the run, the preview file of a
            journal step leaves the preview folder, the probe fails, the
            drive refuses a path of a step, an old path exists, an old
            folder is a file, a moved file or a made folder is missing at
            its new path, or a dry run finds a problem.
        DriveRefusal
            The root is no longer the folder that the run opened.
            The drive refuses a path of the run.
        """
        self._check_journal()
        self._check_previews()
        if real:
            self._check_undo()
            self._probe()
            self._resume()
        drive = _DriveModel(self._drive, self._leftovers)
        problems = 0
        for row in self._undo_rows:
            self._refuse(row)
            failures = self._undo_failures(row, drive, real)
            if real and failures:
                raise RunStopped(failures[0])
            if failures:
                problems += len(failures)
                drive.reverse(row)
                yield from failures
            elif kept := self._kept_text(row, drive):
                yield kept
            elif not real:
                drive.reverse(row)
                yield _undo_text(row)
            else:
                self._begin('undo', row)
                self._reverse(row, drive)
                self._journal.record('undone', row)
                yield _undo_text(row)
        if problems:
            raise _dry_stop(problems)

    def _check_previews(self) -> None:
        """Raise RunStopped when the preview file of a journal step leaves
        the preview folder."""
        for entry in self._journal.entries:
            if refusal := self._preview_refusal(entry.row):
                raise RunStopped(refusal)

    def _check_undo(self) -> None:
        """Raise RunStopped with the first problem that a real run meets at
        a step, before the run changes anything."""
        drive = _DriveModel(self._drive, self._leftovers)
        for row in self._undo_rows:
            self._refuse(row)
            if failures := self._undo_failures(row, drive, real=True):
                raise RunStopped(failures[0])
            if not self._kept_text(row, drive):
                drive.reverse(row)

    def _undo_failures(
        self, row: Row, drive: '_DriveModel', real: bool
    ) -> list[str]:
        """Return each problem that the reversal of one step meets in the
        model of the drive. Only a dry run tests the size of a moved
        file."""
        if real or row.action not in MOVES:
            new_failure = _missing_text(row, drive.entry(row.new))
        else:
            new_failure = self._new_failure(row, drive)
        failures = [self._old_refusal(row, drive), new_failure]
        return [failure for failure in failures if failure]

    def _kept_text(self, row: Row, drive: '_DriveModel') -> str:
        """Return the line of a done step that undo does not reverse, or
        ''."""
        if row.action == 'delete':
            return f'delete has no undo: {row.old}'
        if row.action == 'create' and not self._created(row):
            return f'changed since the run, kept: {row.new}'
        if row.action == 'mkdir' and drive.names(row.new):
            return f'not empty, kept: {row.new}'
        return ''

    def _new_failure(self, row: Row, drive: '_DriveModel') -> str:
        """Return why the new path of a move does not hold the listed file,
        or ''."""
        new = drive.entry(row.new)
        if missing := _missing_text(row, new):
            return missing
        if new.size != self._expected_size(row):
            return (
                'new path has another size, put the listed file back '
                f'there: {row.new}'
            )
        return ''

    def _old_refusal(self, row: Row, drive: '_DriveModel') -> str:
        """Return why the reversal of a move or a removed folder refuses its
        old path, or ''."""
        if row.action not in MOVES and row.action != 'rmdir':
            return ''
        old = drive.entry(row.old)
        if old and (row.action in MOVES or old.is_file):
            return f'old path exists: {row.old}'
        for folder in folders_of(row.old):
            entry = drive.entry(folder)
            if entry and not entry.is_folder:
                return (
                    f'old folder is a file: {folder}; move the file away, '
                    'then run the command again'
                )
        return ''

    @property
    def done_count(self) -> int:
        """The number of done rows that verify checks."""
        return sum(row.action != 'mkdir' for row in self._done_rows)

    @property
    def verify_problems(self) -> list[str]:
        """Each done step whose result is not on the drive.

        Raises
        ------
        RunStopped
            The journal cannot serve the run.
        DriveRefusal
            The drive refuses a path of a row.
        """
        self._check_journal()
        return self._problems

    @property
    def _problems(self) -> list[str]:
        """Each done step whose result is not on the drive."""
        problems = []
        for row in self._done_rows:
            if row.action in RUN_ACTIONS:
                new = self._drive.entry(row.new)
                if new is None:
                    problems.append(f'new path missing: {row.new}')
                elif problem := self._size_problem(row, new.size):
                    problems.append(problem)
            if row.old and not self._moved_out(row):
                problems.append(f'old path still there: {row.old}')
        return problems

    def _size_problem(self, row: Row, size: int) -> str:
        """Return why the `size` of the file at the new path of a done step
        differs from the size that the listing or the preview file gives,
        or ''."""
        expected = self._expected_size(row)
        if size == expected:
            return ''
        if row.action == 'create':
            source = f'preview file has size {expected}'
        elif row.old in self._sizes:
            source = f'listing says {expected} for {row.old}'
        else:
            source = f'listing does not hold the path: {row.old}'
        return (
            f'new path has another size: {row.new}; size {size} on the '
            f'drive, {source}'
        )

    def _moved_out(self, row: Row) -> bool:
        """Return whether the old file of a row is no longer at its old
        path.

        The old path of a replaced file holds the file of its filling step
        from the start of that step until its undo is done.
        """
        filler = self._fillers.get(row.old)
        if filler and self._states.get(filler) in ('start', 'done', 'undo'):
            return True
        return not self._exists(row.old)

    def _exists(self, path: str) -> bool:
        """Return whether a path of the drive holds a file or a folder."""
        return self._drive.entry(path) is not None

    @cached_property
    def _fillers(self) -> dict[str, Row]:
        """The later row of the plan that fills each old path that a move
        empties."""
        return {
            row.new: row
            for row in self._rows
                if row.new in self._refilled
        }  # fmt: skip

    @cached_property
    def _emptiers(self) -> dict[str, Row]:
        """The earlier step that empties each path that a step fills."""
        return _emptiers_in(self._steps)

    @cached_property
    def _refilled(self) -> frozenset[str]:
        """The old paths that a later row of the plan fills."""
        return frozenset(_emptiers_in(self._rows))

    @property
    def _steps(self) -> list[Row]:
        """The rows that a run takes: all, or those of the scope folder."""
        if not self._scope:
            return [
                row
                for row in self._rows
                    if row.action in RUN_ACTIONS or row.action == 'rmdir'
            ]  # fmt: skip
        return [
            row
            for row in self._rows
                if row.action in RUN_ACTIONS and self._in_scope(row)
        ]  # fmt: skip

    @property
    def _kept_rows(self) -> list[Row]:
        """The keep rows that a preflight tests: all, or those of the scope
        folder."""
        return [
            row
            for row in self._rows
                if row.action == 'keep' and self._in_scope(row)
        ]  # fmt: skip

    def _in_scope(self, row: Row) -> bool:
        """Return whether a row lies in the scope folder, or the run has no
        scope."""
        return not self._scope or row.new.startswith(f'{self._scope}/')

    @property
    def _delete_rows(self) -> list[Row]:
        """The delete rows of the plan."""
        return [row for row in self._rows if row.action == 'delete']

    def _deletion(self, row: Row) -> str:
        """Return the line of one delete row."""
        failure = self._delete_failure(row)
        if failure:
            return f'fails: {failure}'
        if self._deleted(row):
            return f'done before: {row.old}'
        # The check of the row found the listed size on the drive.
        size = self._sizes[row.old]
        return f'delete: {row.old} ({counted(size, "byte")})'

    def _delete_failure(self, row: Row) -> str:
        """Return why a delete row fails the check, or ''."""
        refusal = self._refusal(row)
        if refusal or self._deleted(row):
            return refusal
        return self._removal(row).refusal(self._view(row))

    def _removal(self, row: Row) -> RemoveFile:
        """Return the step of a delete row."""
        return RemoveFile(row.old, self._sizes.get(row.old, UNLISTED))

    def _deleted(self, row: Row) -> bool:
        """Return whether the journal shows a row deleted: done, or started
        while its path is empty.

        A file that takes the path of a done delete is not the deleted file.
        """
        state = self._states.get(row)
        if state == 'done':
            return True
        return state == 'start' and not self._exists(row.old)

    @property
    def _journal_failures(self) -> list[str]:
        """Each reason that the journal cannot serve a run."""
        failures = []
        journal = self._journal.path
        if self._drive.holds(journal):
            failures.append(f'journal lies on the drive: {journal}')
        for entry in self._journal.entries:
            if failure := self._entry_failure(entry):
                failures.append(f'{failure}; journal {journal}')
        failures.extend(
            f'journal line {entry.number}: {refusal}; journal {journal}'
            for entry in self._last_entries
                if (refusal := self._scratch_refusal(entry))
        )  # fmt: skip
        return failures

    def _scratch_refusal(self, entry: Entry) -> str:
        """Return why the drive refuses the scratch path of a create row
        whose last journal entry is its start, or ''."""
        if not self._leaves_scratch(entry):
            return ''
        return self._new_file(entry.row).source_refusal(self._drive)

    def _leaves_scratch(self, entry: Entry) -> bool:
        """Return whether a stop at the last journal entry of a step can
        leave the scratch file of a create row. A run makes no
        scratch file with a name that is too long."""
        if (entry.state, entry.row.action) != ('start', 'create'):
            return False
        scratch = self._scratch(entry.row)
        return self._known(entry.row) and not self._drive.is_long_name(scratch)

    def _entry_failure(self, entry: Entry) -> str:
        """Return why a journal line cannot serve a run, or ''."""
        if not self._known(entry.row):
            step = ' '.join(filter(None, entry.row[:3]))
            return (
                f'journal line {entry.number} matches no row of the plan: '
                f'{step}'
            )
        refusal = self._root_refusal(entry.row)
        return f'journal line {entry.number}: {refusal}' if refusal else ''

    def _known(self, row: Row) -> bool:
        """Return whether a journal step is a step of the plan."""
        if row.action == 'mkdir':
            return row in self._plan_folders
        return row in self._plan_steps

    @cached_property
    def _plan_steps(self) -> frozenset[Row]:
        """The rows of the plan without an open ruling."""
        return frozenset(row for row in self._rows if not row.ruling)

    @cached_property
    def _plan_folders(self) -> frozenset[Row]:
        """The folder steps of the new paths of the plan."""
        return frozenset(
            MakeFolder(folder).row
            for row in self._plan_steps
                if row.action in RUN_ACTIONS
            for folder in folders_of(row.new)
        )  # fmt: skip

    def _check_journal(self) -> None:
        """Raise RunStopped when the journal cannot serve a run."""
        failures = self._journal_failures
        if failures:
            raise RunStopped(failures[0])

    def _begin(self, state: str, row: Row) -> None:
        """Write the journal entry that goes before a change of the drive
        or that a stop left out, when the root is still the folder that the
        run opened."""
        self._drive.check_root()
        self._journal.record(state, row)

    def _probe(self) -> None:
        """Prove that a rename under the root refuses to replace a file.

        The probe renames only two scratch files of its own.

        Raises
        ------
        RunStopped
            The rename replaces the file or fails.
        """
        self._drive.check_root()
        first = self._scratch_file()
        try:
            second = self._scratch_file()
            try:
                failure = _probe_failure(first, second)
            finally:
                second.unlink()
        finally:
            first.unlink(missing_ok=True)
        if failure:
            raise RunStopped(f'probe failed, nothing changed: {failure}')

    def _scratch_file(self) -> Path:
        """Make an empty scratch file of the probe under the root."""
        descriptor, name = mkstemp(prefix=PROBE_PREFIX, dir=self._path('.'))
        os.close(descriptor)
        return Path(name)

    @property
    def _done_rows(self) -> list[Row]:
        """The steps whose last journal entry is done, in journal order."""
        return [
            entry.row
            for entry in self._last_entries
                if entry.state == 'done'
        ]  # fmt: skip

    @property
    def _last_entries(self) -> list[Entry]:
        """The last journal entry of each step, in journal order."""
        last = {entry.row: entry for entry in self._journal.entries}
        return sorted(last.values())

    @property
    def _states(self) -> dict[Row, str]:
        """The last journal state of each step."""
        return {entry.row: entry.state for entry in self._last_entries}

    def _resume(self) -> None:
        """Write each entry that a stop left out after a step.

        An entry goes in only when the drive shows the step complete.
        """
        for entry in self._last_entries:
            state = self._resumed_state(entry)
            if state != entry.state:
                self._begin(state, entry.row)
            elif self._leaves_scratch(entry):
                self._drive.check_root()
                self._refuse_scratch(entry.row)
                self._partial(entry.row).unlink(missing_ok=True)

    def _refuse_scratch(self, row: Row) -> None:
        """Raise RunStopped when the drive refuses the scratch path of a
        create row."""
        if refusal := self._new_file(row).source_refusal(self._drive):
            raise RunStopped(refusal)

    def _resumed_state(self, entry: Entry) -> str:
        """Return the state of a step after a resume: a started step that
        the drive shows done is done, and a started reversal that the drive
        shows undone is undone."""
        if entry.state == 'start' and self._done(entry.row):
            return 'done'
        if entry.state == 'undo' and self._undone(entry.row):
            return 'undone'
        return entry.state

    @property
    def _undo_rows(self) -> list[Row]:
        """The steps that undo reverses, newest first: each step that a
        resume leaves done, and each reversal that a resume leaves
        started."""
        return [
            entry.row
            for entry in reversed(self._last_entries)
                if self._resumed_state(entry) in ('done', 'undo')
        ]  # fmt: skip

    def _row_failures(self, row: Row) -> list[str]:
        """Return the preflight failures of one step or keep row."""
        refusal = self._refusal(row) or self._preview_refusal(row)
        if refusal:
            return [refusal]
        if row.action == 'keep':
            return self._old_failures(row)
        if row.action == 'rmdir' or self._done(row):
            return []
        if row.action == 'create':
            failures = self._create_failures(row)
        else:
            failures = self._old_failures(row)
        problems = [self._folder_problem(name) for name in folders_of(row.new)]
        failures.extend(problem for problem in problems if problem)
        old = self._drive.entry(row.old) if row.action in MOVES else None
        taken = self._step(row).target_refusal(self._drive)
        if taken and not self._will_empty(row.new):
            failures.append(taken)
        elif old and old.other_device:
            failures.append(_device_failure(row))
        return failures

    def _create_failures(self, row: Row) -> list[str]:
        """Return why a create row cannot read its preview file or write
        its scratch file."""
        preview = self._preview_file(row)
        failures = [
            '' if preview.is_file() else f'preview file missing: {preview}',
            self._new_file(row).source_refusal(self._drive),
        ]
        return [failure for failure in failures if failure]

    def _will_empty(self, path: str) -> bool:
        """Return whether an earlier step of this run still has to move the
        file at `path` out."""
        emptier = self._emptiers.get(path)
        return emptier is not None and not self._done(emptier)

    def _folder_problem(self, folder: str) -> str:
        """Return why a step must not use a new folder, or ''.

        A step must not use a new folder that differs from an old folder
        only in case, a folder that the plan removes, or a folder that is
        a file. A new folder with the same spelling as an old folder that
        the plan does not remove is that old folder.
        """
        key = folder.casefold()
        others = self._old_spellings.get(key, set()) - {folder}
        if others or key in self._removed_folders:
            return (
                'new folder meets an old folder when case is ignored: '
                f'{folder}'
            )
        return MakeFolder(folder).refusal(self._drive)

    @cached_property
    def _old_spellings(self) -> dict[str, set[str]]:
        """The spellings of the old folders of the plan, by folded case."""
        spellings: dict[str, set[str]] = {}
        for folder in self._old_folders:
            spellings.setdefault(folder.casefold(), set()).add(folder)
        return spellings

    @cached_property
    def _old_folders(self) -> frozenset[str]:
        """The old folders of the plan."""
        folders = {row.old for row in self._rows if row.action == 'rmdir'}
        for row in self._rows:
            if row.action in MOVES or row.action == 'delete':
                folders.update(folders_of(row.old))
        return frozenset(folders)

    @cached_property
    def _removed_folders(self) -> frozenset[str]:
        """The folders that the plan removes, with case folded."""
        return frozenset(
            row.old.casefold() for row in self._rows if row.action == 'rmdir'
        )

    def _old_failures(self, row: Row) -> list[str]:
        """Return the failures of the old path of a row."""
        size = self._sizes.get(row.old, UNLISTED)
        refusal = listed_refusal(row.old, size, self._view(row))
        return [refusal] if refusal else []

    def _move(self, row: Row, listed: bool = True) -> MoveFile:
        """Return the step of a move or remove row. Only a `listed` step
        tests the size of the file."""
        size = self._sizes.get(row.old, UNLISTED) if listed else None
        return MoveFile(row.old, row.new, size, row.action)

    def _view(self, row: Row) -> '_DriveModel':
        """Return the drive for the tests of a row. Its old path is free
        when the file of the row has left it, also when a later step fills
        the path."""
        left = [row.old] if self._moved_out(row) else []
        return _DriveModel(self._drive, left)

    def _refusal(self, row: Row) -> str:
        """Return why the tool refuses a row, or ''."""
        if row.ruling:
            return (
                f'row has an open ruling: {row.old or row.new}; '
                f"ruling '{row.ruling}' is open in the plan"
            )
        return self._root_refusal(row)

    def _root_refusal(self, row: Row) -> str:
        """Return why the drive refuses a path of a row, or ''."""
        for path in filter(None, (row.old, row.new)):
            refusal = self._drive.refusal(path)
            if refusal:
                return refusal
        return ''

    def _refuse(self, row: Row) -> None:
        """Raise RunStopped when the tool refuses a row."""
        refusal = self._refusal(row)
        if refusal:
            raise RunStopped(refusal)

    def _preview_refusal(self, row: Row) -> str:
        """Return why the tool refuses the preview file of a create row,
        or ''."""
        if row.action != 'create' or resolves_inside(self._preview, row.new):
            return ''
        return f'preview path leaves the preview folder: {row.new}'

    def _done(self, row: Row) -> bool:
        """Return whether the drive already shows the result of a step."""
        if row.action == 'mkdir':
            return self._is_folder(row.new)
        if row.action in ('rmdir', 'delete'):
            return not self._exists(row.old)
        if row.action == 'create':
            return self._created(row)
        if not self._moved_out(row):
            return False
        return not self._move(row).reversal.source_refusal(self._drive)

    def _is_folder(self, path: str) -> bool:
        """Return whether a path of the drive holds a folder."""
        entry = self._drive.entry(path)
        return entry is not None and entry.is_folder

    def _created(self, row: Row) -> bool:
        """Return whether a new file holds its preview file unchanged."""
        return is_copy(row.new, self._preview_file(row), self._drive)

    def _undone(self, row: Row) -> bool:
        """Return whether the drive shows the reversal of a step."""
        if row.action == 'mkdir':
            return not self._exists(row.new)
        if row.action == 'rmdir':
            return self._is_folder(row.old)
        if self._exists(row.new):
            return False
        if row.action == 'create':
            return True
        old = self._drive.entry(row.old)
        if old is None or not old.is_file:
            return False
        return old.size == self._sizes.get(row.old)

    def _take(self, row: Row) -> Iterator[str]:
        """Take one step of a real run, and give the line of each folder and
        of the step after its write."""
        if line := self._kept_folder(row):
            yield line
            return
        self._check_step(row)
        if row.action == 'rmdir':
            self._begin('start', row)
            try:
                self._path(row.old).rmdir()
            except OSError as error:
                raise RunStopped(
                    f'cannot remove folder {row.old}: {error.strerror}'
                ) from error
            self._journal.record('done', row)
            yield f'removed folder: {row.old}'
            return
        yield from self._make_folders(row)
        # Test the row again after its folder lines.
        self._check_row(row)
        self._begin('start', row)
        if row.action == 'create':
            source = self._write_partial(row)
        else:
            source = self._path(row.old)
        try:
            rename(source, self._path(row.new))
        except FileExistsError as error:
            raise RunStopped(f'new path exists: {row.new}') from error
        self._journal.record('done', row)
        yield _step_text(row)

    def _kept_folder(self, row: Row) -> str:
        """Return the line of an old folder that a run does not remove,
        because it holds an entry, or ''."""
        if row.action != 'rmdir':
            return ''
        return RemoveFolder(row.old).refusal(self._drive)

    def _check_step(self, row: Row) -> None:
        """Raise RunStopped when the test of a step that is not done refuses
        it. The size of a moved file is a test of preflight only."""
        if row.action == 'rmdir':
            return
        if row.action == 'create':
            refusal = self._new_file(row).refusal(self._drive)
        else:
            refusal = self._move(row, listed=False).refusal(self._view(row))
        if refusal:
            raise RunStopped(refusal)

    def _check_row(self, row: Row) -> None:
        """Raise RunStopped when a read test of a step refuses its row."""
        if refusal := self._preview_refusal(row):
            raise RunStopped(refusal)
        self._check_step(row)
        for folder in folders_of(row.new):
            if problem := self._folder_problem(folder):
                raise RunStopped(problem)

    def _write_partial(self, row: Row) -> Path:
        """Write the preview file of a create row under its scratch name."""
        data = self._preview_data(row)
        partial = self._partial(row)
        with partial.open('xb') as target:
            target.write(data)
            target.flush()
            os.fsync(target.fileno())
        return partial

    def _preview_data(self, row: Row) -> bytes:
        """Return the content of the new file of a create row."""
        return self._preview_file(row).read_bytes()

    def _partial(self, row: Row) -> Path:
        """Return the drive path of the scratch file of a create row."""
        return self._path(self._scratch(row))

    def _scratch(self, row: Row) -> str:
        """Return the scratch path of a create row."""
        return self._new_file(row).scratch

    def _new_file(self, row: Row) -> CreateFile:
        """Return the step of a create row."""
        return CreateFile(row.new, self._preview_file(row))

    def _make_folders(self, row: Row) -> Iterator[str]:
        """Make each missing new folder of a step, with journal entries, and
        give its line.

        Raises
        ------
        RunStopped
            A new folder is not fit for the step.
        """
        for folder in self._new_folders(row):
            made = MakeFolder(folder).row
            self._begin('start', made)
            self._path(folder).mkdir()
            self._journal.record('done', made)
            yield _step_text(made)

    def _new_folders(self, row: Row) -> Iterator[str]:
        """Give each missing new folder of a step, after its test. The test
        of a folder waits until the caller has made the folder above."""
        for folder in folders_of(row.new):
            if problem := self._folder_problem(folder):
                raise RunStopped(problem)
            if not self._exists(folder):
                yield folder

    def _reverse(self, row: Row, drive: '_DriveModel') -> None:
        """Reverse one done step."""
        refusal = self._old_refusal(row, drive)
        if refusal:
            raise RunStopped(refusal)
        if row.action == 'mkdir':
            self._path(row.new).rmdir()
        elif row.action == 'rmdir':
            self._path(row.old).mkdir(parents=True, exist_ok=True)
        elif row.action == 'create':
            self._path(row.new).unlink()
        else:
            old = self._path(row.old)
            old.parent.mkdir(parents=True, exist_ok=True)
            try:
                rename(self._path(row.new), old)
            except FileExistsError as error:
                raise RunStopped(f'old path exists: {row.old}') from error

    def _expected_size(self, row: Row) -> int:
        """Return the size that the new path of a step must have."""
        if row.action == 'create':
            return self._preview_file(row).stat().st_size
        return self._sizes.get(row.old, -1)

    def _preview_file(self, row: Row) -> Path:
        """Return the preview file that a create row copies."""
        return self._preview / row.new

    def _path(self, path: str) -> Path:
        """Return the drive path of a relative plan path, for one change of
        the drive directly after this call.

        Raises
        ------
        JournalError
            The journal is missing or changed since the run read it.
        """
        self._journal.check()
        return self._drive.root / path


def _step_text(row: Row) -> str:
    """Return the line that names one step."""
    if row.action == 'create':
        return f'create: {row.new}'
    if row.action == 'mkdir':
        return f'make folder: {row.new}'
    if row.action == 'rmdir':
        return f'remove folder if empty: {row.old}'
    return f'{row.action}: {row.old} -> {row.new}'


def _dry_stop(problems: int) -> RunStopped:
    """Return the stop of a dry run that finds a number of problems."""
    found = counted(problems, 'problem')
    return RunStopped(f'dry run found {found}, nothing changed')


def _done_text(row: Row) -> str:
    """Return the line of a step whose result is already on the drive."""
    return f'done before: {row.old or row.new}'


def _failing_rows_text(failures: list[str]) -> str:
    """Return the count of the rows that fail the check of a delete,
    with a verb that agrees with it."""
    if len(failures) == 1:
        return '1 row fails the check'
    return f'{len(failures)} rows fail the check'


class _DriveModel:
    """The paths of a drive as the steps of a dry run leave them.

    The model starts equal to the drive without the `freed` paths. `take`
    and `reverse` change only the model, which gives no root to write to.
    """

    def __init__(
        self, drive: 'Drive | _DriveModel', freed: Iterable[str] = ()
    ) -> None:
        self._drive = drive
        self._freed = set(freed)
        self._filled: dict[str, str] = {}
        self._made: dict[str, DriveEntry] = {}

    def entry(self, path: str) -> DriveEntry | None:
        """Return the facts of the file or folder at a path, or None."""
        if path in self._freed:
            return None
        if path in self._made:
            return self._made[path]
        return self._drive.entry(self._place(path))

    def scratch_refusal(self, path: str) -> str:
        """Return why a run must not use a scratch path, or ''."""
        if path in self._freed:
            return ''
        return self._drive.scratch_refusal(path)

    def names(self, folder: str) -> list[str]:
        """Return the name of each entry of a folder that no step frees."""
        return [
            name
            for name in self._drive.names(self._place(folder))
                if f'{folder}/{name}' not in self._freed
        ]  # fmt: skip

    def content(self, path: str, most: int) -> bytes:
        """Return the first `most` bytes of a file."""
        return self._drive.content(self._place(path), most)

    def take(self, row: Row) -> None:
        """Take one step of `apply` in the model."""
        if row.action in RUN_ACTIONS:
            self._made |= dict.fromkeys(folders_of(row.new), _MADE_FOLDER)
            self._freed.discard(row.new)
        if row.action == 'create':
            self._made[row.new] = _MADE_FILE
        if row.action in MOVES:
            self._filled[row.new] = self._place(row.old)
        if row.action in MOVES or row.action == 'rmdir':
            self._freed.add(row.old)

    def reverse(self, row: Row) -> None:
        """Take the reversal of one step in the model."""
        if row.action in MOVES:
            self._filled[row.old] = self._place(row.new)
            self._freed.discard(row.old)
        if row.action != 'rmdir':
            self._freed.add(row.new)

    def _place(self, path: str) -> str:
        """Return the drive path that holds the content of a plan path."""
        return self._filled.get(path, path)


def _missing_text(row: Row, new: DriveEntry | None) -> str:
    """Return the line of a move or a made folder whose new path holds
    nothing to reverse, or ''."""
    if row.action == 'mkdir' and (new is None or not new.is_folder):
        return f'new folder missing, make it again: {row.new}'
    if row.action in MOVES and (new is None or not new.is_file):
        return (
            f'new path missing, put the file of {row.old} back there: '
            f'{row.new}'
        )
    return ''


def _undo_text(row: Row) -> str:
    """Return the line that names the reversal of one step."""
    if row.action == 'create':
        return f'remove new file: {row.new}'
    if row.action == 'rmdir':
        return f'make folder: {row.old}'
    if row.action == 'mkdir':
        return f'remove new folder: {row.new}'
    return f'move back: {row.new} -> {row.old}'


def counted(count: int, noun: str) -> str:
    """Return `count` and `noun`, in the plural unless `count` is 1.

    Parameters
    ----------
    count
        The number of things that a summary line counts.
    noun
        The singular noun of one thing. The plural adds an `s`.
    """
    return f'{count} {noun}' if count == 1 else f'{count} {noun}s'


def _probe_failure(first: Path, second: Path) -> str:
    """Return why a rename of `first` onto `second` did not refuse.

    The text is empty when the rename refuses.
    """
    try:
        rename(first, second)
    except FileExistsError:
        return ''
    except OSError as error:
        cause = f'the rename fails: {error.strerror}'
    else:
        cause = 'the rename replaces an existing file'
    return (
        f'{cause}; a run needs a rename under the root that refuses to '
        'replace a file'
    )


def _device_failure(row: Row) -> str:
    """Return the line of a move or remove row whose old path is on
    another device than the new folder of the row."""
    folder = row.new.rpartition('/')[0]
    if folder:
        side = f'new folder {folder}'
    else:
        side = f'new path {row.new} in the root'
    return (
        f'other device: {row.old}; {side}, and a rename cannot move a file '
        'to another device'
    )


def _emptiers_in(rows: list[Row]) -> dict[str, Row]:
    """Return the earlier row that empties each path that a row fills."""
    emptiers: dict[str, Row] = {}
    moved: dict[str, Row] = {}
    for row in rows:
        if row.new in moved:
            emptiers[row.new] = moved[row.new]
        if row.action in MOVES:
            moved[row.old] = row
    return emptiers

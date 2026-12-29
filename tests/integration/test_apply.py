import errno
import os
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, redirect_stdout
from ctypes import CDLL, set_errno
from functools import partial
from io import StringIO
from pathlib import Path
from shutil import copytree, rmtree
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, Mock, PropertyMock, patch

from tests.integration.test_files import other_device
from tests.integration.test_journal import journal_changed, journal_missing
from tests.integration.test_wholefile import most_file_bytes
from video_library.apply import DriveRun, Row, RunStopped
from video_library.cli import _apply
from video_library.drive import Drive, DriveRefusal
from video_library.files import read_whole
from video_library.journal import Journal, JournalError
from video_library.wholefile import read_regular

FILES = {'Old/a.mkv': b'aaaa', 'Old/a.srt': b'ss', 'Old/junk.nfo': b'n'}
ROWS = [
    Row('move', 'Old/a.mkv', 'shows/x/x.s01e01.mkv', ''),
    Row('move', 'Old/a.srt', 'shows/x/x.s01e01.en.srt', ''),
    Row('remove', 'Old/junk.nfo', '_removed/Old/junk.nfo', ''),
    Row('delete', 'Bad/bad.mkv', '', ''),
    Row('create', '', 'shows/x/INFO.yaml', ''),
    Row('rmdir', 'Bad', '', ''),
    Row('rmdir', 'Old', '', ''),
    Row('rmdir', 'Full', '', ''),
]
STOPPED_ROWS = {
    Row('move', 'Old/a.mkv', 'shows/x/x.s01e01.mkv', ''):
        'move back: shows/x/x.s01e01.mkv -> Old/a.mkv',
    Row('create', '', 'shows/x/INFO.yaml', ''):
        'remove new file: shows/x/INFO.yaml',
    Row('rmdir', 'Old', '', ''): 'make folder: Old',
    Row('mkdir', '', 'shows/x', ''): 'remove new folder: shows/x',
}  # fmt: skip


REPLACEMENT_SIZES = {
    'shows/x/INFO.yaml': 4,
    'shows/x/x.s01e01.mkv': 4,
    'New/x.s01e01.mkv': 5,
}
KEEP = Row('keep', 'Kept/k.mkv', 'Kept/k.mkv', '')
MISSING_WITH_FOLDER = (
    'old path missing with its folder: Bad/bad.mkv; put the folder back, or '
    'make it again, then run the command again'
)


class PowerCut(Exception):
    """A stop of the process between two journal entries."""


def drive(base: Path) -> dict[str, Path]:
    """Write an old drive tree, a preview tree and a journal path."""
    root = base / 'root'
    for path, data in {**FILES, 'Bad/bad.mkv': b'bbb', 'Full/k': b''}.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(data)
    preview = base / 'preview'
    (preview / 'shows/x').mkdir(parents=True)
    (preview / 'shows/x/INFO.yaml').write_text('files:\n')
    return {'root': root, 'preview': preview, 'journal': base / 'journal'}


def replacement_drive(root: Path, new: bytes = b'newer') -> list[Row]:
    """Write a show folder and a new copy `new` of one of its files under
    `root`, and return the rows that replace the old file."""
    show = root / 'shows/x'
    show.mkdir(parents=True)
    (show / 'x.s01e01.mkv').write_bytes(b'old!')
    (show / 'INFO.yaml').write_text('old\n')
    (root / 'New').mkdir()
    (root / 'New/x.s01e01.mkv').write_bytes(new)
    return [
        Row('remove', 'shows/x/INFO.yaml', '_removed/shows/x/INFO.yaml', ''),
        Row('remove', 'shows/x/x.s01e01.mkv',
            '_removed/shows/x/x.s01e01.mkv', ''),
        Row('move', 'New/x.s01e01.mkv', 'shows/x/x.s01e01.mkv', ''),
        Row('create', '', 'shows/x/INFO.yaml', ''),
        Row('rmdir', 'New', '', ''),
    ]  # fmt: skip


def tree(root: Path) -> list[str]:
    """Return each path under `root`, relative and sorted.

    A folder ends with a slash.
    """
    return sorted(
        str(path.relative_to(root)) + ('/' if path.is_dir() else '')
        for path in root.rglob('*')
    )


def snapshot(base: Path) -> dict[str, bytes | None]:
    """Return each path under `base` with its bytes, or None for a
    folder."""
    return {
        str(path.relative_to(base)): (
            None if path.is_dir() else path.read_bytes()
        )
        for path in base.rglob('*')
    }


def stop_before(state: str, row: Row) -> Callable[..., None]:
    """Return a stand-in for Journal.record that stops before one entry."""
    record = Journal.record

    def stand_in(journal: Journal, entry_state: str, entry_row: Row) -> None:
        if (entry_state, entry_row) == (state, row):
            raise PowerCut
        record(journal, entry_state, entry_row)

    return stand_in


def plant_after(state: str, row: Row, path: Path) -> Callable[..., None]:
    """Return a stand-in for Journal.record that writes `path` after one
    entry."""
    return call_after(state, row, lambda: path.write_bytes(b'planted'))


def swap_after(
    state: str, row: Row, folder: Path, outside: Path
) -> Callable[..., None]:
    """Return a stand-in for Journal.record that moves `folder` to
    `outside` after one entry, and links `folder` to it."""

    def swap() -> None:
        folder.rename(outside)
        folder.symlink_to(outside)

    return call_after(state, row, swap)


def call_after(
    state: str, row: Row, act: Callable[[], object]
) -> Callable[..., None]:
    """Return a stand-in for Journal.record that calls `act` after one
    entry."""
    record = Journal.record

    def stand_in(journal: Journal, entry_state: str, entry_row: Row) -> None:
        record(journal, entry_state, entry_row)
        if (entry_state, entry_row) == (state, row):
            act()

    return stand_in


def act_after(
    run: Iterator[str], line: str, act: Callable[[], object]
) -> Iterator[str]:
    """Give each line of a run, and call `act` after one `line`."""
    for given in run:
        yield given
        if given == line:
            act()


def renames_by(
    renameat2: Callable[..., int],
) -> AbstractContextManager[object]:
    """Return a patch that gives each rename of the tool to `renameat2`, a
    stand-in for the system call."""
    library = Mock(spec=['renameat2'], renameat2=renameat2)
    return patch(
        'video_library.noreplace.CDLL', autospec=True, return_value=library
    )


def replace_target(
    old_folder: int, old: bytes, new_folder: int, new: bytes, flags: int
) -> int:
    """Stand in for renameat2 on a drive that replaces the new path."""
    os.rename(old, new, src_dir_fd=old_folder, dst_dir_fd=new_folder)
    return 0


def reject_flag(*arguments: object) -> int:
    """Stand in for renameat2 on a drive that does not know the flag."""
    set_errno(errno.EINVAL)
    return -1


def busy(name: str) -> Callable[..., int]:
    """Return a stand-in for renameat2 on a drive where another program
    holds each file of one last name."""
    renameat2 = CDLL(None, use_errno=True).renameat2

    def stand_in(
        old_folder: int, old: bytes, new_folder: int, new: bytes, flags: int
    ) -> int:
        if Path(os.fsdecode(old)).name == name:
            set_errno(errno.EBUSY)
            return -1
        return renameat2(old_folder, old, new_folder, new, flags)

    return stand_in


def failed_flush(folder: Path) -> AbstractContextManager[object]:
    """Return a patch of os.fsync that fails at one open `folder`."""
    fsync = os.fsync

    def stand_in(descriptor: int) -> None:
        if Path(f'/proc/self/fd/{descriptor}').resolve() == folder:
            raise OSError(errno.EINVAL, os.strerror(errno.EINVAL))
        fsync(descriptor)

    return patch.object(os, 'fsync', autospec=True, side_effect=stand_in)


def act_at_stat(
    name: str, count: int, act: Callable[[], object]
) -> AbstractContextManager[object]:
    """Return a patch of os.stat that calls `act` before read number `count`
    of an entry with one last `name`."""
    stat, reads = os.stat, []

    def stand_in(path: object, **options: object) -> os.stat_result:
        if path == name:
            reads.append(path)
            if len(reads) == count:
                act()
        return stat(path, **options)

    return patch.object(os, 'stat', autospec=True, side_effect=stand_in)


def act_at_root_test(
    count: int, act: Callable[[], object]
) -> AbstractContextManager[object]:
    """Return a patch that calls `act` before test number `count` of the
    root."""
    check_root, tests = Drive.check_root, []

    def stand_in(drive: Drive) -> None:
        tests.append(drive)
        if len(tests) == count:
            act()
        check_root(drive)

    return patch.object(
        Drive, 'check_root', autospec=True, side_effect=stand_in
    )


def act_at_open(
    name: str, act: Callable[[], object]
) -> AbstractContextManager[object]:
    """Return a patch of os.open that calls `act` after an open that only
    holds the entry with one last `name`."""
    os_open = os.open

    def stand_in(path: object, *facts: int, **options: int) -> int:
        file = os_open(path, *facts, **options)
        if path == name and facts[0] & os.O_PATH:
            act()
        return file

    return patch.object(os, 'open', autospec=True, side_effect=stand_in)


def before_rename(
    act: Callable[[Path, Path], None],
) -> AbstractContextManager[object]:
    """Return a patch that calls `act` with the old and the new path just
    before each rename of the tool."""
    renameat2 = CDLL(None, use_errno=True).renameat2

    def stand_in(
        old_folder: int, old: bytes, new_folder: int, new: bytes, flags: int
    ) -> int:
        act(full_path(old_folder, old), full_path(new_folder, new))
        return renameat2(old_folder, old, new_folder, new, flags)

    return renames_by(stand_in)


def full_path(folder: int, name: bytes) -> Path:
    """Return the path of `name` below an open folder. An absolute `name`
    takes the place of the folder."""
    return Path(f'/proc/self/fd/{folder}').resolve() / os.fsdecode(name)


def on_other_device(folder: Path) -> AbstractContextManager[object]:
    """Return a patch of os.stat that gives `folder`, and each path that is
    below it at this call, another device than the drive."""
    stat = os.stat
    others = {path.stat().st_ino for path in (folder, *folder.rglob('*'))}

    def stand_in(path: object, **options: object) -> os.stat_result:
        facts = stat(path, **options)
        if facts.st_ino not in others:
            return facts
        return os.stat_result((*facts[:2], facts.st_dev + 1, *facts[3:]))

    return patch.object(os, 'stat', autospec=True, side_effect=stand_in)


def folder_link(folder: str) -> str:
    """Return the refusal of a path below a linked `folder`."""
    return (
        f'folder {folder} is a symbolic link; put the folder itself in place '
        'of the link, then run the command again'
    )


def long_name(path: str) -> str:
    """Return the refusal of a `path` whose last name is too long."""
    return (
        f'path holds a name that is too long: {path}; at most 255 bytes: '
        'when the journal holds a line, run undo --real with that journal '
        'first, with the version of the tool that wrote the line, then give '
        'a plan with a shorter name and a new journal, then run the command '
        'again'
    )


def other_kind(scratch: str) -> str:
    """Return the refusal of an entry at a `scratch` path that is not a
    regular file."""
    return (
        f'scratch path is not a regular file: {scratch}; remove that entry, '
        'then run the command again'
    )


def path_link(path: str) -> str:
    """Return the refusal of a link at `path`."""
    return (
        f'path {path} is a symbolic link; put the file or the folder itself '
        'in place of the link, then run the command again'
    )


def changed_file(path: str) -> str:
    """Return the stop of a step that meets another file at a `path`."""
    return (
        f'file changed during its step: {path}; stop each other program that '
        'writes to the drive, then run the command again'
    )


def failed_step(path: str) -> str:
    """Return the stop of a step at a `path` whose folder does not flush."""
    return (
        f'the flush of a folder fails after the step of {path}: Invalid '
        'argument'
    )


def path_of(root: Path, size: int) -> str:
    """Return a path below `root` that is `size` bytes long with `root`.
    Its last name holds 100 to 199 bytes."""
    room = size - len(os.fsencode(root)) - 1
    folders = room // 100 - 1
    return f'{"d" * 99}/' * folders + 'x' * (room - 100 * folders)


def too_long(path: str) -> str:
    """Return the refusal of a `path` that is too long with the root."""
    return (
        f'path is too long: {path}; at most 4095 bytes with --root: give '
        '--root as a shorter path of the same folder, or, while the journal '
        'holds no line, a plan with a shorter name, then run the command '
        'again'
    )


def entry_line(state: str, row: Row) -> str:
    """Return the journal line of one entry."""
    return f'{state}\t{row.action}\t{row.old}\t{row.new}\n'


class DriveRunTests(TestCase):
    """Integration tests for video_library.apply.DriveRun."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)
        t.paths = drive(t.base)
        t.root = t.paths['root']
        t.sizes = {'Old/a.mkv': 4, 'Old/a.srt': 2, 'Old/junk.nfo': 1,
                   'Bad/bad.mkv': 3, 'Full/k': 0}  # fmt: skip
        t.drive_run = t.make(ROWS)

    def make(t, rows: list[Row], scope: str = '') -> DriveRun:
        """Return a run of `rows` on the test drive."""
        return DriveRun(
            t.enterContext(Drive(t.root)), rows, t.sizes, t.paths['preview'],
            t.paths['journal'], scope=scope,
        )  # fmt: skip

    def reset(t) -> None:
        """Write the test drive again, without a journal, and open it."""
        rmtree(t.base)
        t.base.mkdir()
        t.paths = drive(t.base)
        t.drive_run = t.make(ROWS)

    def long_create(t, root: Path, size: int) -> Row:
        """Write a preview file, and return its create row. The scratch path
        of the row is `size` bytes long with `root`."""
        row = Row('create', '', path_of(root, size - 23), '')
        preview = t.paths['preview'] / row.new
        preview.parent.mkdir(parents=True)
        preview.write_text('files:\n')
        return row

    def dry_undo(t, rows: list[Row]) -> tuple[list[str], str]:
        """Return the lines of a dry run of undo, and its stop or ''."""
        return t.lines_and_stop(t.make(rows).undo(real=False))

    def dry_apply(
        t, rows: list[Row], scope: str = ''
    ) -> tuple[list[str], str]:
        """Return the lines of a dry run of apply, and its stop or ''."""
        return t.lines_and_stop(t.make(rows, scope).apply(real=False))

    def lines_and_stop(t, run: Iterator[str]) -> tuple[list[str], str]:
        """Return the lines of a run, and its stop or ''."""
        lines: list[str] = []
        try:
            lines.extend(run)
        except (RunStopped, DriveRefusal, OSError) as stop:
            return lines, str(stop)
        return lines, ''

    def stop(t, command: str, state: str, row: Row) -> None:
        """Run a real command that stops before one journal entry."""
        stand_in = stop_before(state, row)
        with (
            patch.object(
                Journal, 'record', autospec=True, side_effect=stand_in
            ),
            t.assertRaises(PowerCut),
        ):
            list(getattr(t.make(ROWS), command)(real=True))

    def stop_replacement(t, state: str = 'start') -> list[Row]:
        """Write a replacement drive, run it until the step that fills the
        emptied path stops before its `state` entry, and return its
        rows."""
        rows = replacement_drive(t.root)
        t.sizes = REPLACEMENT_SIZES
        stand_in = stop_before(state, rows[2])
        with (
            patch.object(
                Journal, 'record', autospec=True, side_effect=stand_in
            ),
            t.assertRaises(PowerCut),
        ):
            list(t.make(rows).apply(real=True))
        return rows

    def swap_folder(
        t,
        command: str,
        state: str,
        row: Row,
        folder: str,
        plan: Row | None = None,
    ) -> tuple[list[str], list[str]]:
        """Run a real command on the row of the `plan`, or on `row`, and put
        a link to a folder outside the root in place of `folder` after one
        journal entry of `row`. Return the lines of the command and the tree
        of the folder outside."""
        outside = t.base / 'outside'
        run = t.make([plan or row])
        options = {} if command == 'delete' else {'real': True}
        swap = swap_after(state, row, t.root / folder, outside)
        with patch.object(Journal, 'record', autospec=True, side_effect=swap):
            lines = list(getattr(run, command)(**options))
        t.assertTrue(outside.is_dir())
        return lines, tree(outside)

    def assert_probe_stops(
        t, command: str, renameat2: Callable[..., int], failure: str
    ) -> None:
        """Assert that a real command stops at the probe and changes
        nothing."""
        before = snapshot(t.base)
        run = t.make(ROWS)

        with (
            renames_by(renameat2),
            t.assertRaises(RunStopped) as caught,
        ):
            list(getattr(run, command)(real=True))

        t.assertEqual(
            str(caught.exception), f'probe failed, nothing changed: {failure}'
        )
        t.assertEqual(snapshot(t.base), before)

    def replace_root(t) -> None:
        """Put a copy of the root in its place, at `opened` the root."""
        t.root.rename(t.base / 'opened')
        copytree(t.base / 'opened', t.root)

    def replace_root_after(t, state: str, row: Row) -> Callable[..., None]:
        """Return a stand-in for Journal.record that replaces the root after
        one entry."""
        record = Journal.record

        def stand_in(
            journal: Journal, entry_state: str, entry_row: Row
        ) -> None:
            record(journal, entry_state, entry_row)
            if (entry_state, entry_row) == (state, row):
                t.replace_root()

        return stand_in

    def assert_root_refused(
        t, command: Callable[[DriveRun], Iterator[str]], run: DriveRun
    ) -> None:
        """Assert that a command stops at a replaced root, and changes
        neither the old root nor the new one after that."""
        with t.assertRaises(DriveRefusal) as caught:
            list(command(run))

        t.assertEqual(
            str(caught.exception),
            'root is no longer the folder that the run opened: '
            f'{t.root}; run the command again',
        )
        t.assertEqual(snapshot(t.root), snapshot(t.base / 'opened'))

    def assert_refused(t, row: Row, line: str) -> None:
        """Assert that preflight, a dry run and a real run of `row` each
        refuse it with `line` and change nothing."""
        before = tree(t.base)
        run = t.make([row])

        failures = run.failures
        t.assertEqual(failures, [line])

        dry = t.dry_apply([row])
        t.assertEqual(
            dry, ([line], 'dry run found 1 problem, nothing changed')
        )

        with t.assertRaises(RunStopped) as caught:
            list(run.apply(real=True))
        t.assertEqual(str(caught.exception), line)
        t.assertEqual(tree(t.base), before)

    def test_step_count(t) -> None:
        with t.subTest('counts every step of a full run'):
            ret = t.drive_run.step_count
            t.assertEqual(ret, 7)

        with t.subTest('counts the steps of a scoped run'):
            ret = t.make(ROWS, scope='shows/x').step_count
            t.assertEqual(ret, 3)

    def test_failures(t) -> None:
        with t.subTest('finds none on a ready drive'):
            ret = t.drive_run.failures
            t.assertEqual(ret, [])

        with t.subTest('reports every failure'):
            (t.root / 'shows/x').mkdir(parents=True)
            (t.root / 'shows/x/x.s01e01.en.srt').write_bytes(b'x')
            (t.root / 'Old/a.mkv').write_bytes(b'longer')
            (t.root / 'Old/unlisted.mkv').write_bytes(b'u')
            rows = [
                *ROWS,
                Row('move', 'Old/gone.mkv', 'shows/x/x.s01e02.mkv', ''),
                Row('move', '../outside.mkv', 'shows/x/x.s01e03.mkv', ''),
                Row('move', 'Old/a.srt', 'shows/x/x.s01e09.srt', 'case'),
                Row('move', 'Old/unlisted.mkv', 'shows/x/x.s01e04.mkv', ''),
            ]
            t.root.chmod(0o555)
            t.addCleanup(t.root.chmod, 0o755)
            ret = t.make(rows).failures
            t.assertEqual(
                ret,
                [
                    f'root is not writable: {t.root}',
                    'size 6, listing says 4: Old/a.mkv',
                    'new path exists: shows/x/x.s01e01.en.srt',
                    'old path missing: Old/gone.mkv',
                    (
                        'path leaves the root: ../outside.mkv; a path below '
                        'the root, then run the command again'
                    ),
                    (
                        'row has an open ruling: Old/a.srt; '
                        "ruling 'case' is open in the plan"
                    ),
                    'size 1, listing does not hold the path: Old/unlisted.mkv',
                ],
            )

    def test_failures_root_without_search_permission(t) -> None:
        t.root.chmod(0o644)
        t.addCleanup(t.root.chmod, 0o755)

        ret = t.make([ROWS[0]]).failures

        t.assertEqual(
            ret,
            [
                (
                    'folder . is not searchable; give the folder search '
                    'permission, then run the command again'
                ),
            ],
        )

    def test_failures_old_folder(t) -> None:
        other_case = [Row('move', 'Old/a.mkv', 'old/x/a.mkv', '')]
        removed = [
            Row('move', 'Old/a.srt', 'Old/x/a.srt', ''),
            Row('rmdir', 'Old', '', ''),
        ]
        rows = [*other_case, *removed]
        other_case_problem = (
            'new folder meets an old folder when case is ignored: old'
        )
        removed_problem = (
            'new folder meets an old folder when case is ignored: Old'
        )

        with t.subTest('preflight reports each such folder once'):
            ret = t.make(rows).failures
            t.assertEqual(ret, [other_case_problem, removed_problem])

        with t.subTest('apply does not use such a folder'):
            before = snapshot(t.base)
            with t.assertRaises(RunStopped) as caught:
                list(t.make(rows).apply(real=True))
            t.assertEqual(str(caught.exception), other_case_problem)
            t.assertEqual(snapshot(t.base), before)

        with t.subTest('preflight refuses a folder in another case'):
            ret = t.make(other_case).failures
            t.assertEqual(ret, [other_case_problem])

        with t.subTest('preflight refuses a folder that the plan removes'):
            ret = t.make(removed).failures
            t.assertEqual(ret, [removed_problem])

    def test_failures_kept_folder(t) -> None:
        show = t.root / 'shows/x'
        show.mkdir(parents=True)
        (show / 'x.s01e01.mkv').write_bytes(b'aaaa')
        (show / 'x.s01e01.en.srt').write_bytes(b'ss')
        (show / 'INFO.yaml').write_text('files:\n')
        t.sizes = {'shows/x/x.s01e01.en.srt': 2, 'shows/x/x.s01e01.mkv': 4}
        rows = [
            Row('move', 'shows/x/x.s01e01.en.srt',
                'shows/x/s01/x.s01e01.en.srt', ''),
            Row('move', 'shows/x/x.s01e01.mkv', 'shows/x/s01/x.s01e01.mkv',
                ''),
        ]  # fmt: skip

        with t.subTest('preflight accepts a new subfolder of a kept folder'):
            ret = t.make(rows).failures
            t.assertEqual(ret, [])

        with t.subTest('apply moves the files into the new subfolder'):
            ret = list(t.make(rows).apply(real=True))

            t.assertEqual(
                ret,
                [
                    'make folder: shows/x/s01',
                    (
                        'move: shows/x/x.s01e01.en.srt -> '
                        'shows/x/s01/x.s01e01.en.srt'
                    ),
                    'move: shows/x/x.s01e01.mkv -> shows/x/s01/x.s01e01.mkv',
                ],
            )
            t.assertEqual(
                tree(show),
                [
                    'INFO.yaml',
                    's01/',
                    's01/x.s01e01.en.srt',
                    's01/x.s01e01.mkv',
                ],
            )

    def test_failures_keep(t) -> None:
        kept = t.root / KEEP.old
        kept.parent.mkdir()
        kept.write_bytes(b'kk')
        t.sizes[KEEP.old] = 2
        rows = [*ROWS, KEEP]

        with t.subTest('preflight accepts a kept file of the listed size'):
            ret = t.make(rows).failures
            t.assertEqual(ret, [])

        with t.subTest('preflight reports a kept file of another size'):
            kept.write_bytes(b'kkk')
            ret = t.make(rows).failures
            t.assertEqual(ret, ['size 3, listing says 2: Kept/k.mkv'])

        with t.subTest('preflight reports a missing kept file'):
            kept.unlink()
            ret = t.make(rows).failures
            t.assertEqual(ret, ['old path missing: Kept/k.mkv'])

        with t.subTest('preflight refuses an outside kept path before a read'):
            (t.base / 'outside.mkv').write_bytes(b'outside')
            outside = Row('keep', '../outside.mkv', '../outside.mkv', '')

            ret = t.make([*ROWS, outside]).failures

            t.assertEqual(
                ret,
                [
                    (
                        'path leaves the root: ../outside.mkv; a path below '
                        'the root, then run the command again'
                    )
                ],
            )

        with t.subTest('a scoped preflight tests the kept files of its scope'):
            gone = [
                Row('keep', path, path, '')
                for path in (
                    'shows/x/gone.mkv',
                    'shows/xy/gone.mkv',
                    'Old/gone.mkv',
                )
            ]

            ret = t.make([*ROWS, *gone], scope='shows/x').failures

            t.assertEqual(ret, ['old path missing: shows/x/gone.mkv'])

    def test_replace(t) -> None:
        # Each sub-test takes the next step of one replacement, so each
        # starts from the drive and the journal that the one before left.
        rows = replacement_drive(t.root)
        t.sizes = REPLACEMENT_SIZES
        before = snapshot(t.root)

        with t.subTest('preflight accepts a path that an earlier row empties'):
            ret = t.make(rows).failures
            t.assertEqual(ret, [])

        with t.subTest('apply puts the new file in place of the old one'):
            ret = list(t.make(rows).apply(real=True))
            placed = snapshot(t.root / 'shows/x')
            kept = snapshot(t.root / '_removed/shows/x')

            t.assertEqual(
                ret,
                [
                    'make folder: _removed',
                    'make folder: _removed/shows',
                    'make folder: _removed/shows/x',
                    'remove: shows/x/INFO.yaml -> _removed/shows/x/INFO.yaml',
                    (
                        'remove: shows/x/x.s01e01.mkv -> '
                        '_removed/shows/x/x.s01e01.mkv'
                    ),
                    'move: New/x.s01e01.mkv -> shows/x/x.s01e01.mkv',
                    'create: shows/x/INFO.yaml',
                    'removed folder: New',
                ],
            )
            t.assertEqual(
                placed, {'INFO.yaml': b'files:\n', 'x.s01e01.mkv': b'newer'}
            )
            t.assertEqual(
                kept, {'INFO.yaml': b'old\n', 'x.s01e01.mkv': b'old!'}
            )

        with t.subTest('verify accepts an old path that a later row fills'):
            ret = t.make(rows).verify_problems
            t.assertEqual(ret, [])

        with t.subTest('a second run counts every row as done'):
            ret = list(t.make(rows).apply(real=True))
            t.assertEqual(
                ret,
                [
                    'done before: shows/x/INFO.yaml',
                    'done before: shows/x/x.s01e01.mkv',
                    'done before: New/x.s01e01.mkv',
                    'done before: shows/x/INFO.yaml',
                    'done before: New',
                ],
            )

        with t.subTest('undo puts the old files back'):
            ret = list(t.make(rows).undo(real=True))
            after = snapshot(t.root)

            t.assertEqual(
                ret,
                [
                    'make folder: New',
                    'remove new file: shows/x/INFO.yaml',
                    'move back: shows/x/x.s01e01.mkv -> New/x.s01e01.mkv',
                    (
                        'move back: _removed/shows/x/x.s01e01.mkv -> '
                        'shows/x/x.s01e01.mkv'
                    ),
                    (
                        'move back: _removed/shows/x/INFO.yaml -> '
                        'shows/x/INFO.yaml'
                    ),
                    'remove new folder: _removed/shows/x',
                    'remove new folder: _removed/shows',
                    'remove new folder: _removed',
                ],
            )
            t.assertEqual(after, before)

    def test_replace_stop(t) -> None:
        rows = t.stop_replacement()

        with t.subTest('preflight accepts the path that the stop emptied'):
            ret = t.make(rows).failures
            t.assertEqual(ret, [])

        with t.subTest('a rerun finishes the replacement'):
            ret = list(t.make(rows).apply(real=True))
            t.assertEqual(
                ret,
                [
                    'done before: shows/x/INFO.yaml',
                    'done before: shows/x/x.s01e01.mkv',
                    'move: New/x.s01e01.mkv -> shows/x/x.s01e01.mkv',
                    'create: shows/x/INFO.yaml',
                    'removed folder: New',
                ],
            )

        with t.subTest('verify passes after the rerun'):
            ret = t.make(rows).verify_problems
            t.assertEqual(ret, [])

    def test_replace_stop_after_rename(t) -> None:
        rows = t.stop_replacement('done')

        with t.subTest('preflight accepts the path that the stop filled'):
            ret = t.make(rows).failures
            t.assertEqual(ret, [])

        with t.subTest('a rerun counts the moves as done'):
            ret = list(t.make(rows).apply(real=True))
            t.assertEqual(
                ret,
                [
                    'done before: shows/x/INFO.yaml',
                    'done before: shows/x/x.s01e01.mkv',
                    'done before: New/x.s01e01.mkv',
                    'create: shows/x/INFO.yaml',
                    'removed folder: New',
                ],
            )

    def test_replace_stranger(t) -> None:
        rows = t.stop_replacement()
        (t.root / 'shows/x/x.s01e01.mkv').write_bytes(b'other')

        ret = t.make(rows).failures

        t.assertEqual(
            ret,
            [
                'size 5, listing says 4: shows/x/x.s01e01.mkv',
                'new path exists: _removed/shows/x/x.s01e01.mkv',
            ],
        )

    def test_replace_target_taken(t) -> None:
        rows = replacement_drive(t.root)
        t.sizes = REPLACEMENT_SIZES
        taken = t.root / '_removed/shows/x/x.s01e01.mkv'
        taken.parent.mkdir(parents=True)
        taken.write_bytes(b'prev')

        with t.subTest('preflight refuses the moved-out path'):
            ret = t.make(rows, scope='_removed').failures
            t.assertEqual(
                ret, ['new path exists: _removed/shows/x/x.s01e01.mkv']
            )

        with t.subTest('a dry run does not count the move out as done'):
            ret = t.dry_apply(rows, scope='_removed')
            t.assertEqual(
                ret,
                (
                    [
                        (
                            'remove: shows/x/INFO.yaml -> '
                            '_removed/shows/x/INFO.yaml'
                        ),
                        'new path exists: _removed/shows/x/x.s01e01.mkv',
                    ],
                    'dry run found 1 problem, nothing changed',
                ),
            )

    def test_replace_moved_out_file_gone(t) -> None:
        rows = replacement_drive(t.root, new=b'NEW!')
        t.sizes = {**REPLACEMENT_SIZES, 'New/x.s01e01.mkv': 4}
        list(t.make(rows).apply(real=True))
        (t.root / '_removed/shows/x/x.s01e01.mkv').unlink()

        with t.subTest('preflight refuses the move out'):
            ret = t.make(rows, scope='_removed').failures
            t.assertEqual(ret, ['old path missing: shows/x/x.s01e01.mkv'])

        with t.subTest('a real run stops before it moves the new copy'):
            with t.assertRaises(RunStopped) as caught:
                list(t.make(rows, scope='_removed').apply(real=True))

            t.assertEqual(
                str(caught.exception), 'old path missing: shows/x/x.s01e01.mkv'
            )
            t.assertEqual(
                (t.root / 'shows/x/x.s01e01.mkv').read_bytes(), b'NEW!'
            )

    def test_replace_undo_stop(t) -> None:
        # The undo stops between the undo line of the filling move and its
        # rename, so the new copy still holds the replaced path. The
        # stand-in stops before that line, and the test writes it.
        rows = replacement_drive(t.root)
        t.sizes = REPLACEMENT_SIZES
        list(t.make(rows).apply(real=True))
        stand_in = stop_before('undo', rows[2])
        with (
            patch.object(
                Journal, 'record', autospec=True, side_effect=stand_in
            ),
            t.assertRaises(PowerCut),
        ):
            list(t.make(rows).undo(real=True))
        with t.paths['journal'].open('a') as journal:
            journal.write(entry_line('undo', rows[2]))

        with t.subTest('verify counts the old file as moved out'):
            ret = t.make(rows).verify_problems
            t.assertEqual(ret, [])

        with t.subTest('preflight counts the move out as done'):
            ret = t.make(rows).failures
            t.assertEqual(ret, [])

    def test_replace_scope(t) -> None:
        rows = replacement_drive(t.root)
        t.sizes = REPLACEMENT_SIZES

        with t.subTest('preflight refuses a path that another scope empties'):
            ret = t.make(rows, scope='shows/x').failures
            t.assertEqual(
                ret,
                [
                    'new path exists: shows/x/x.s01e01.mkv',
                    'new path exists: shows/x/INFO.yaml',
                ],
            )

        with t.subTest('a scoped rerun counts the emptied files as done'):
            list(t.make(rows, scope='_removed').apply(real=True))
            list(t.make(rows, scope='shows/x').apply(real=True))

            ret = list(t.make(rows, scope='_removed').apply(real=True))

            t.assertEqual(
                ret,
                [
                    'done before: shows/x/INFO.yaml',
                    'done before: shows/x/x.s01e01.mkv',
                ],
            )

    def test_failures_folder_is_file(t) -> None:
        (t.root / 'shows').mkdir()
        (t.root / 'shows/x').write_bytes(b'file')

        with t.subTest('preflight reports a new folder that is a file'):
            ret = t.drive_run.failures
            t.assertEqual(ret, ['new folder is a file: shows/x'])

        with t.subTest('apply stops before it uses it'):
            before = snapshot(t.base)
            with t.assertRaises(RunStopped) as caught:
                list(t.make(ROWS).apply(real=True))
            t.assertEqual(
                str(caught.exception), 'new folder is a file: shows/x'
            )
            t.assertEqual(snapshot(t.base), before)

    def test_failures_unknown_action(t) -> None:
        rows = [*ROWS, Row('mvoe', 'Old/a.srt', 'shows/x/a.srt', '')]

        ret = t.make(rows).failures

        t.assertEqual(ret, ['unknown action mvoe: Old/a.srt'])

    def test_failures_preview(t) -> None:
        preview = t.paths['preview'] / 'shows/x/INFO.yaml'
        preview.unlink()

        with t.subTest('preflight reports a missing preview file'):
            ret = t.drive_run.failures
            t.assertEqual(ret, [f'preview file missing: {preview}'])

        with t.subTest('with a file at the new path'):
            (t.root / 'shows/x').mkdir(parents=True)
            (t.root / 'shows/x/INFO.yaml').write_text('files:\n')
            ret = t.drive_run.failures
            t.assertEqual(
                ret,
                [
                    f'preview file missing: {preview}',
                    'new path exists: shows/x/INFO.yaml',
                ],
            )

        with t.subTest('a dry run reports the create row'):
            ret, stop = t.dry_apply(ROWS)
            t.assertIn(f'preview file missing: {preview}', ret)
            t.assertNotIn('create: shows/x/INFO.yaml', ret)
            t.assertEqual(stop, 'dry run found 2 problems, nothing changed')

    def test_failures_preview_link(t) -> None:
        preview = t.paths['preview'] / 'shows/x/INFO.yaml'
        outside = t.base / 'outside.yaml'
        outside.write_bytes(preview.read_bytes())
        preview.unlink()
        preview.symlink_to(outside)
        line = 'preview path leaves the preview folder: shows/x/INFO.yaml'

        with t.subTest('preflight refuses a linked preview file'):
            ret = t.drive_run.failures
            t.assertEqual(ret, [line])

        with t.subTest('a dry run reports it'):
            ret, stop = t.dry_apply(ROWS)
            t.assertIn(line, ret)
            t.assertEqual(stop, 'dry run found 1 problem, nothing changed')

        with t.subTest('a real run stops at it before a write'):
            before = snapshot(t.base)
            run = t.make([Row('create', '', 'shows/x/INFO.yaml', '')])

            with t.assertRaises(RunStopped) as caught:
                list(run.apply(real=True))

            t.assertEqual(str(caught.exception), line)
            t.assertEqual(snapshot(t.base), before)

        with t.subTest('preflight refuses it when the drive holds its file'):
            (t.root / 'shows/x').mkdir(parents=True, exist_ok=True)
            (t.root / 'shows/x/INFO.yaml').write_bytes(outside.read_bytes())

            ret = t.drive_run.failures

            t.assertEqual(ret, [line])

        with t.subTest('preflight refuses a linked folder part'):
            t.reset()
            folder = t.paths['preview'] / 'shows/x'
            folder.rename(t.base / 'outside')
            folder.symlink_to(t.base / 'outside')

            ret = t.drive_run.failures

            t.assertEqual(ret, [line])

        with t.subTest('preflight refuses a link inside the preview folder'):
            t.reset()
            preview.rename(t.paths['preview'] / 'inside.yaml')
            preview.symlink_to(t.paths['preview'] / 'inside.yaml')

            ret = t.drive_run.failures

            t.assertEqual(
                ret,
                [
                    (
                        f'bad preview file {preview}: a symbolic link; put '
                        'the file itself in place of the link'
                    )
                ],
            )

        with t.subTest('preflight refuses a folder link inside it'):
            t.reset()
            folder.rename(t.paths['preview'] / 'inside')
            folder.symlink_to(t.paths['preview'] / 'inside')

            ret = t.drive_run.failures

            t.assertEqual(
                ret,
                [
                    (
                        f'bad preview file {preview}: folder preview/shows/x '
                        'is a symbolic link; put the folder itself in place '
                        'of the link'
                    )
                ],
            )

    def test_failures_preview_does_not_open(t) -> None:
        preview = t.paths['preview'] / 'shows/x/INFO.yaml'
        line = f"[Errno 13] Permission denied: '{preview}'"
        for name, path, mode in (
            ('a folder without search permission', preview.parent, 0o600),
            ('a file without read permission', preview, 0),
        ):
            with t.subTest(name):
                t.reset()
                before = snapshot(t.root)
                path.chmod(mode)
                out = StringIO()

                failures = t.drive_run.failures
                with redirect_stdout(out):
                    ret = _apply(t.drive_run, t.paths['journal'])
                path.chmod(0o700)

                t.assertEqual(failures, [line])
                t.assertEqual(ret, 1)
                t.assertEqual(
                    out.getvalue(), f'{line}\nrun not started: 1 problem\n'
                )
                t.assertEqual(snapshot(t.root), before)

        with t.subTest('a dry run reports it'):
            preview.chmod(0)

            ret, stop = t.dry_apply(ROWS)

            t.assertIn(line, ret)
            t.assertEqual(stop, 'dry run found 1 problem, nothing changed')

    def test_failures_preview_size(t) -> None:
        preview = t.paths['preview'] / 'shows/x/INFO.yaml'
        os.truncate(preview, 33554433)
        line = (
            'preview file over 33554432 bytes: shows/x/INFO.yaml; run plan '
            'again; for a README.md, first give 1 or more of its notes a rule '
            "with action = 'remove'"
        )

        with t.subTest('preflight refuses the preview file'):
            ret = t.drive_run.failures
            t.assertEqual(ret, [line])

        with t.subTest('a dry run reports it'):
            ret, stop = t.dry_apply(ROWS)
            t.assertIn(line, ret)
            t.assertEqual(stop, 'dry run found 1 problem, nothing changed')

        with t.subTest('a real run stops at it before a write'):
            before = snapshot(t.base)
            run = t.make([Row('create', '', 'shows/x/INFO.yaml', '')])

            with t.assertRaises(RunStopped) as caught:
                list(run.apply(real=True))

            t.assertEqual(str(caught.exception), line)
            t.assertEqual(snapshot(t.base), before)

    def test_failures_device(t) -> None:
        other_device = on_other_device(t.root / 'Old')

        with t.subTest('names a new folder that the run makes'):
            with other_device:
                ret = t.drive_run.failures

            t.assertIn(
                'other device: Old/a.mkv; new folder shows/x, and a rename '
                'cannot move a file to another device',
                ret,
            )

        with t.subTest('names a new folder that exists'):
            (t.root / 'shows/x').mkdir(parents=True)

            with other_device:
                ret = t.make(ROWS).failures

            t.assertIn(
                'other device: Old/a.mkv; new folder shows/x, and a rename '
                'cannot move a file to another device',
                ret,
            )

        with t.subTest('names a new path in the root'):
            with other_device:
                ret = t.make([Row('move', 'Old/a.mkv', 'a.mkv', '')]).failures

            t.assertIn(
                'other device: Old/a.mkv; new path a.mkv in the root, and a '
                'rename cannot move a file to another device',
                ret,
            )

        with t.subTest('names the new folder of a path that a step empties'):
            t.reset()
            rows = replacement_drive(t.root)

            with on_other_device(t.root / 'New'):
                ret = t.make(rows).failures

            t.assertIn(
                'other device: New/x.s01e01.mkv; new folder shows/x, and a '
                'rename cannot move a file to another device',
                ret,
            )

    def test_apply(t) -> None:
        with t.subTest('a dry run prints each step and changes nothing'):
            before = tree(t.root)
            ret = list(t.drive_run.apply(real=False))
            t.assertEqual(tree(t.root), before)
            t.assertEqual(
                ret[:3],
                [
                    'make folder: shows',
                    'make folder: shows/x',
                    'move: Old/a.mkv -> shows/x/x.s01e01.mkv',
                ],
            )
            t.assertIn('create: shows/x/INFO.yaml', ret)
            t.assertNotIn('delete: Bad/bad.mkv', '\n'.join(ret))
            t.assertFalse(t.paths['journal'].exists())

        with t.subTest('a real run renames, creates and removes folders'):
            inode = (t.root / 'Old/a.mkv').stat().st_ino
            mode = (t.root / 'Old/a.mkv').stat().st_mode
            ret = list(t.drive_run.apply(real=True))
            moved = t.root / 'shows/x/x.s01e01.mkv'
            t.assertEqual(moved.stat().st_ino, inode)
            t.assertEqual(moved.stat().st_mode, mode)
            t.assertEqual(
                tree(t.root),
                [
                    'Bad/',
                    'Bad/bad.mkv',
                    'Full/',
                    'Full/k',
                    '_removed/',
                    '_removed/Old/',
                    '_removed/Old/junk.nfo',
                    'shows/',
                    'shows/x/',
                    'shows/x/INFO.yaml',
                    'shows/x/x.s01e01.en.srt',
                    'shows/x/x.s01e01.mkv',
                ],
            )
            t.assertEqual(
                (t.root / 'shows/x/INFO.yaml').read_text(), 'files:\n'
            )
            t.assertFalse((t.root / 'Old').exists())
            t.assertIn('not empty: Full', ret)
            t.assertIn('done\tmove\tOld/a.mkv\tshows/x/x.s01e01.mkv\n',
                       t.paths['journal'].read_text())  # fmt: skip

        with t.subTest('a second run counts the moved rows as done'):
            ret = list(t.make(ROWS).apply(real=True))
            t.assertIn('done before: Old/a.mkv', ret)

    def test_apply_made_folders(t) -> None:
        folders = ['make folder: shows', 'make folder: shows/x']
        move = 'move: Old/a.mkv -> shows/x/x.s01e01.mkv'

        with t.subTest('a dry run lists each folder that the run makes'):
            ret = t.dry_apply(ROWS[:1])
            t.assertEqual(ret, ([*folders, move], ''))

        with t.subTest('a real run lists the folders of a step that stops'):
            stand_in = plant_after(
                'start', ROWS[0], t.root / 'shows/x/x.s01e01.mkv'
            )
            with patch.object(
                Journal, 'record', autospec=True, side_effect=stand_in
            ):
                ret = t.lines_and_stop(t.make(ROWS[:1]).apply(real=True))
            t.assertEqual(
                ret, (folders, 'new path exists: shows/x/x.s01e01.mkv')
            )

        with t.subTest('a real run lists the lines of the dry run'):
            t.reset()
            ret = list(t.make(ROWS[:1]).apply(real=True))
            t.assertEqual(ret, [*folders, move])

        with t.subTest('a real run makes a folder before it gives the line'):
            t.reset()
            made = [
                (t.root / line.removeprefix('make folder: ')).is_dir()
                for line in t.make(ROWS[:1]).apply(real=True)
                    if line in folders
            ]  # fmt: skip
            t.assertEqual(made, [True, True])

    def test_apply_tests_a_row_after_its_folder_lines(t) -> None:
        # The second sub-test starts from the drive that the first one left.
        folder = t.root / 'shows/x'
        outside = t.base / 'outside'
        before = tree(t.root)

        def swap() -> None:
            folder.rename(outside)
            folder.symlink_to(outside)

        with t.subTest('a folder that changes after its line stops the row'):
            run = t.make(ROWS[:1]).apply(real=True)

            ret = t.lines_and_stop(
                act_after(run, 'make folder: shows/x', swap)
            )

            t.assertEqual(
                ret,
                (
                    ['make folder: shows', 'make folder: shows/x'],
                    folder_link('shows/x'),
                ),
            )
            t.assertEqual((t.root / 'Old/a.mkv').read_bytes(), b'aaaa')
            t.assertEqual(tree(outside), [])
            journal = t.paths['journal'].read_text()
            t.assertNotIn(entry_line('start', ROWS[0]), journal)

        with t.subTest('undo finishes after the repair'):
            folder.unlink()
            outside.rename(folder)

            ret = list(t.make(ROWS[:1]).undo(real=True))

            t.assertEqual(
                ret, ['remove new folder: shows/x', 'remove new folder: shows']
            )
            t.assertEqual(tree(t.root), before)

    def test_apply_repeats_each_test_after_the_folder_lines(t) -> None:
        old = t.root / 'Old/a.mkv'
        folder = t.root / 'shows/x'
        preview = t.paths['preview'] / 'shows/x/INFO.yaml'
        outside = t.base / 'outside.yaml'
        for name, row, change, line in (
            ('the old file goes away', ROWS[0], old.unlink,
             'old path missing: Old/a.mkv'),
            ('the preview file changes into a link', ROWS[4],
             lambda: (preview.rename(outside), preview.symlink_to(outside)),
             'preview path leaves the preview folder: shows/x/INFO.yaml'),
            ('the new folder changes into a file', ROWS[0],
             lambda: (folder.rmdir(), folder.write_bytes(b'file')),
             'new folder is a file: shows/x'),
        ):  # fmt: skip
            with t.subTest(name):
                t.reset()
                run = t.make([row]).apply(real=True)

                ret = t.lines_and_stop(
                    act_after(run, 'make folder: shows/x', change)
                )

                t.assertEqual(
                    ret, (['make folder: shows', 'make folder: shows/x'], line)
                )
                journal = t.paths['journal'].read_text()
                t.assertNotIn(entry_line('start', row), journal)

    def test_apply_writes_the_preview_content_that_it_tests(t) -> None:
        preview = t.paths['preview'] / 'shows/x/INFO.yaml'
        run = t.make(ROWS[4:5]).apply(real=True)

        ret = list(
            act_after(
                run,
                'make folder: shows/x',
                lambda: preview.write_text('later:\n'),
            )
        )

        t.assertEqual(ret[-1], 'create: shows/x/INFO.yaml')
        t.assertEqual((t.root / 'shows/x/INFO.yaml').read_text(), 'files:\n')

    def test_reads_of_a_preview_file(t) -> None:
        run = t.make(ROWS[4:5])
        for name, act, expected, reads in (
            ('a real step reads it 1 time',
             lambda: list(run.apply(real=True)),
             ['make folder: shows', 'make folder: shows/x',
              'create: shows/x/INFO.yaml'], 1),
            ('the test before a command reads it 1 time', run.check_start,
             None, 1),
            ('preflight reads that of a done step 1 time',
             lambda: run.failures, [], 1),
            ('undo reads it before the first step and at its step',
             lambda: list(run.undo(real=True)),
             ['remove new file: shows/x/INFO.yaml',
              'remove new folder: shows/x', 'remove new folder: shows'], 2),
        ):  # fmt: skip
            with (
                t.subTest(name),
                patch(
                    'video_library.steps.read_whole',
                    autospec=True,
                    side_effect=read_whole,
                ) as read,
            ):
                ret = act()

                t.assertEqual(ret, expected)
                t.assertEqual(read.call_count, reads)
        t.assertFalse((t.root / 'shows').exists())

    def test_apply_no_overwrite(t) -> None:
        (t.root / 'shows/x').mkdir(parents=True)
        (t.root / 'shows/x/x.s01e01.mkv').write_bytes(b'keep')

        with t.assertRaises(RunStopped) as caught:
            list(t.drive_run.apply(real=True))

        t.assertEqual(
            str(caught.exception), 'new path exists: shows/x/x.s01e01.mkv'
        )
        t.assertEqual((t.root / 'shows/x/x.s01e01.mkv').read_bytes(), b'keep')
        t.assertTrue((t.root / 'Old/a.mkv').exists())

    def test_two_refusals(t) -> None:
        taken = 'new path exists: Bad/bad.mkv'
        for name, row, first in (
            ('a move', Row('move', 'Old/gone.mkv', 'Bad/bad.mkv', ''),
             ['old path missing: Old/gone.mkv']),
            ('a new file', Row('create', '', 'Bad/bad.mkv', ''),
             [f'preview file missing: {t.base}/preview/Bad/bad.mkv',
              other_kind('Bad/.bad.mkv.video-library-partial')]),
        ):  # fmt: skip
            (t.root / 'Bad/.bad.mkv.video-library-partial').mkdir(
                exist_ok=True
            )
            with t.subTest(f'preflight names the new path of {name} last'):
                ret = t.make([row]).failures
                t.assertEqual(ret, [*first, taken])

            with t.subTest(f'the step of {name} names the new path first'):
                with t.assertRaises(RunStopped) as caught:
                    list(t.make([row]).apply(real=True))
                t.assertEqual(str(caught.exception), taken)

        with t.subTest('a dry run of undo names the old path first'):
            list(t.make(ROWS[:1]).apply(real=True))
            moved = t.root / 'shows/x/x.s01e01.mkv'
            moved.rename(t.root / 'Old/a.mkv')

            ret, _ = t.dry_undo(ROWS[:1])

            t.assertEqual(
                ret[:2],
                [
                    'old path exists: Old/a.mkv',
                    (
                        'new path missing, put the file of Old/a.mkv back '
                        'there: shows/x/x.s01e01.mkv'
                    ),
                ],
            )

    def test_listed_size_below_zero(t) -> None:
        t.sizes |= {'Old/a.mkv': -1, 'Bad/bad.mkv': -1}
        with t.subTest('a move'):
            ret = t.make(ROWS[:1]).failures
            t.assertEqual(ret, ['size 4, listing says -1: Old/a.mkv'])

        with t.subTest('a delete'):
            ret = t.make(ROWS[3:4]).delete_failures
            t.assertEqual(ret, ['size 3, listing says -1: Bad/bad.mkv'])

    def test_dry_run_of_refused_folders(t) -> None:
        with t.subTest('apply lists the removal of a folder of a failed row'):
            (t.root / 'P/F').mkdir(parents=True)
            rows = [
                Row('rmdir', 'P/F', '', ''),
                Row('move', 'Old/a.mkv', 'P/F/a.mkv', ''),
                Row('rmdir', 'P', '', ''),
            ]
            meets = 'new folder meets an old folder when case is ignored'

            ret = t.dry_apply(rows)

            t.assertEqual(
                ret,
                (
                    [
                        'remove folder if empty: P/F',
                        f'{meets}: P',
                        f'{meets}: P/F',
                        'remove folder if empty: P',
                    ],
                    'dry run found 2 problems, nothing changed',
                ),
            )

        for name, removed, line in (
            ('undo makes a missing folder above an old one', 'P/F',
             'not empty, kept: P'),
            ('undo makes a folder that a run made and removed', 'P',
             'remove new folder: P'),
        ):  # fmt: skip
            with t.subTest(name):
                t.reset()
                rows = [
                    Row('create', '', 'P/INFO.yaml', ''),
                    Row('rmdir', removed, '', ''),
                ]
                steps = [Row('mkdir', '', 'P', ''), rows[1]]
                t.paths['journal'].write_text(
                    ''.join(entry_line('done', step) for step in steps)
                )

                ret = t.dry_undo(rows)
                real = t.lines_and_stop(t.make(rows).undo(real=True))

                t.assertEqual(ret, ([f'make folder: {removed}', line], ''))
                t.assertEqual(real, ret)

    def test_undo_made_folder_disappears(t) -> None:
        (t.root / 'P/F').mkdir(parents=True)
        rows = [Row('create', '', 'P/F/INFO.yaml', '')]
        journal = ''.join(
            entry_line('done', Row('mkdir', '', folder, ''))
            for folder in ('P', 'P/F')
        )
        t.paths['journal'].write_text(journal)
        made = Row('mkdir', '', 'P/F', '')
        failures_of = DriveRun._undo_failures
        tested: list[Row] = []

        def test_then_remove(
            run: DriveRun, row: Row, *arguments: object, **options: object
        ) -> list[str]:
            failures = failures_of(run, row, *arguments, **options)
            tested.append(row)
            # The run tests each step 1 time before its first change.
            if row == made and tested.count(made) == 2:
                (t.root / 'P/F').rmdir()
            return failures

        with patch.object(
            DriveRun,
            '_undo_failures',
            autospec=True,
            side_effect=test_then_remove,
        ):
            ret = t.lines_and_stop(t.make(rows).undo(real=True))

        gone = 'new folder missing, counts as reversed: P/F'
        t.assertEqual(ret, ([gone, 'remove new folder: P'], ''))
        t.assertFalse((t.root / 'P').exists())
        undone = ''.join(
            entry_line(state, Row('mkdir', '', folder, ''))
            for folder in ('P/F', 'P')
            for state in ('undo', 'undone')
        )
        t.assertEqual(t.paths['journal'].read_text(), journal + undone)

    def test_dry_undo_of_moved_new_file(t) -> None:
        (t.paths['preview'] / 'P').mkdir()
        (t.paths['preview'] / 'P/INFO.yaml').write_text('info')
        for folder in ('P', 'A'):
            (t.root / folder).mkdir()
        (t.root / 'A/y.mkv').write_text('info')
        t.sizes['P/INFO.yaml'] = 4
        rows = [
            Row('create', '', 'P/INFO.yaml', ''),
            Row('move', 'P/INFO.yaml', 'A/y.mkv', ''),
        ]
        steps = [
            Row('mkdir', '', 'P', ''),
            rows[0],
            Row('mkdir', '', 'A', ''),
            rows[1],
        ]
        t.paths['journal'].write_text(
            ''.join(entry_line('done', step) for step in steps)
        )

        ret = t.dry_undo(rows)
        real = t.lines_and_stop(t.make(rows).undo(real=True))

        t.assertEqual(
            ret,
            (
                [
                    'move back: A/y.mkv -> P/INFO.yaml',
                    'remove new folder: A',
                    'remove new file: P/INFO.yaml',
                    'remove new folder: P',
                ],
                '',
            ),
        )
        t.assertEqual(real, ret)

    def test_apply_target_appears(t) -> None:
        planted = t.root / 'shows/x/x.s01e01.mkv'
        stand_in = plant_after('start', ROWS[0], planted)

        with (
            patch.object(
                Journal, 'record', autospec=True, side_effect=stand_in
            ),
            t.assertRaises(RunStopped) as caught,
        ):
            list(t.drive_run.apply(real=True))

        t.assertEqual(
            str(caught.exception), 'new path exists: shows/x/x.s01e01.mkv'
        )
        t.assertEqual(planted.read_bytes(), b'planted')
        t.assertEqual((t.root / 'Old/a.mkv').read_bytes(), b'aaaa')

    def test_apply_target_of_new_file_appears(t) -> None:
        planted = t.root / 'shows/x/INFO.yaml'
        stand_in = plant_after('start', ROWS[4], planted)

        with patch.object(
            Journal, 'record', autospec=True, side_effect=stand_in
        ):
            _, stop = t.lines_and_stop(t.make([ROWS[4]]).apply(real=True))

        t.assertEqual(stop, 'new path exists: shows/x/INFO.yaml')
        t.assertEqual(planted.read_bytes(), b'planted')

    def test_late_change(t) -> None:
        old, new = t.root / 'Old/a.mkv', t.root / 'shows/x/x.s01e01.mkv'
        made = Row('mkdir', '', 'shows', '')
        folder, inner = t.root / 'shows', t.root / 'shows/x'
        for name, command, state, row, change, expected in (
            ('the old file is gone', 'apply', 'start', ROWS[0], old.unlink,
             'old path missing: Old/a.mkv'),
            ('a folder is at the new folder', 'apply', 'start', made,
             folder.mkdir, f"[Errno 17] File exists: '{folder}'"),
            ('a file is at the new folder', 'apply', 'start', made,
             folder.touch, 'new folder is a file: shows'),
            ('a file is at the new folder of an undo', 'undo', 'undo',
             Row('mkdir', '', 'shows/x', ''),
             lambda: (inner.rmdir(), inner.touch()),
             ('new folder is a file: shows/x; move the file away, then run '
              'the command again')),
            ('the moved file is gone', 'undo', 'undo', ROWS[0], new.unlink,
             ('new path missing, put the file of Old/a.mkv back there: '
              'shows/x/x.s01e01.mkv')),
            ('the new folder holds a file', 'undo', 'undo',
             Row('mkdir', '', 'shows/x', ''), (inner / 'late').touch,
             f"[Errno 39] Directory not empty: '{inner}'"),
        ):  # fmt: skip
            with t.subTest(name):
                t.reset()
                if command == 'undo':
                    list(t.make(ROWS[:1]).apply(real=True))
                late = call_after(state, row, change)
                run = getattr(t.make(ROWS[:1]), command)(real=True)

                with patch.object(
                    Journal, 'record', autospec=True, side_effect=late
                ):
                    _, stop = t.lines_and_stop(run)

                t.assertEqual(stop, expected)

    def test_late_file_at_old_folder(t) -> None:
        old, folder = Row('rmdir', 'Full/Empty', '', ''), t.root / 'Full/Empty'
        folder.mkdir()
        late = call_after(
            'start', old, lambda: (folder.rmdir(), folder.touch())
        )

        with patch.object(Journal, 'record', autospec=True, side_effect=late):
            ret = t.lines_and_stop(t.make([old]).apply(real=True))

        line = (
            'old folder is a file: Full/Empty; move the file away, then run '
            'the command again'
        )
        t.assertEqual(ret, ([], line))
        t.assertTrue(folder.is_file())

    def test_failed_rename(t) -> None:
        # The undo needs the drive as the second apply leaves it.
        old, new = t.root / 'Old/a.mkv', t.root / 'shows/x/x.s01e01.mkv'
        text = '[Errno 16] Device or resource busy'
        with t.subTest('a move'):
            with renames_by(busy('a.mkv')):
                _, stop = t.lines_and_stop(t.make(ROWS[:1]).apply(real=True))
            t.assertEqual(stop, f"{text}: '{old}' -> '{new}'")

        with t.subTest('a move back'):
            list(t.make(ROWS[:1]).apply(real=True))

            with renames_by(busy('x.s01e01.mkv')):
                _, stop = t.lines_and_stop(t.make(ROWS[:1]).undo(real=True))

            t.assertEqual(stop, f"{text}: '{new}' -> '{old}'")

    def test_failed_new_file(t) -> None:
        new = t.root / 'shows/x/INFO.yaml'
        scratch = new.with_name('.INFO.yaml.video-library-partial')
        paths = f"'{scratch}' -> '{new}'"
        for name, fault, expected, left in (
            ('a write that the system ends', lambda: most_file_bytes(1000),
             f'[Errno 27] File too large: {paths}', []),
            ('a flush', lambda: failed_flush(scratch),
             f'[Errno 22] Invalid argument: {paths}', []),
            ('a rename', lambda: renames_by(busy(scratch.name)),
             f'[Errno 16] Device or resource busy: {paths}', [scratch.name]),
        ):  # fmt: skip
            with t.subTest(name):
                t.reset()
                new.parent.mkdir(parents=True)
                (t.paths['preview'] / ROWS[4].new).write_bytes(b'x' * 2000)
                run = t.make([ROWS[4]])

                with fault():
                    ret = t.lines_and_stop(run.apply(real=True))

                t.assertEqual(ret, ([], expected))
                t.assertEqual(tree(new.parent), left)
                t.assertEqual(
                    t.paths['journal'].read_text(),
                    entry_line('start', ROWS[4]),
                )

                # A second cycle, because a rerun must make the file.
                again = list(t.make([ROWS[4]]).apply(real=True))
                t.assertEqual(again, ['create: shows/x/INFO.yaml'])
                t.assertEqual(tree(new.parent), ['INFO.yaml'])

        with t.subTest('a folder without write permission'):
            t.reset()
            new.parent.mkdir(parents=True)
            new.parent.chmod(0o555)
            t.addCleanup(new.parent.chmod, 0o755)

            ret = t.lines_and_stop(t.make([ROWS[4]]).apply(real=True))

            new.parent.chmod(0o755)
            t.assertEqual(ret, ([], f'[Errno 13] Permission denied: {paths}'))

        with t.subTest('a preview file that is gone'):
            t.reset()
            preview = t.paths['preview'] / ROWS[4].new
            preview.unlink()

            _, stop = t.lines_and_stop(t.make([ROWS[4]]).apply(real=True))

            t.assertEqual(
                stop, f"[Errno 2] No such file or directory: '{preview}'"
            )

    def test_new_file_mode(t) -> None:
        for umask, expected in ((0o002, 0o664), (0o027, 0o640)):
            with t.subTest(umask=oct(umask)):
                t.reset()
                (t.root / 'shows/x').mkdir(parents=True)
                run = t.make([ROWS[4]])
                before = os.umask(umask)

                try:
                    list(run.apply(real=True))
                finally:
                    os.umask(before)

                mode = (t.root / 'shows/x/INFO.yaml').stat().st_mode
                t.assertEqual(oct(mode & 0o777), oct(expected))

    def test_apply_moved_file_another_size(t) -> None:
        run = t.make(ROWS[:1])
        failures = run.failures
        (t.root / 'Old/a.mkv').write_bytes(b'grown')

        ret = t.lines_and_stop(run.apply(real=True))

        t.assertEqual(failures, [])
        t.assertEqual(ret, ([], 'size 5, listing says 4: Old/a.mkv'))
        t.assertEqual((t.root / 'Old/a.mkv').read_bytes(), b'grown')

    def test_apply_moves_a_regular_file_only(t) -> None:
        os.mkfifo(t.root / 'Old/pipe')
        t.sizes['Old/pipe'] = 0
        line = (
            'old path is not a regular file: Old/pipe; put the listed file '
            'back there, then run the command again'
        )
        for action in ('move', 'remove'):
            with t.subTest(action):
                t.assert_refused(Row(action, 'Old/pipe', 'New/pipe', ''), line)

    def test_delete_and_keep_a_regular_file_only(t) -> None:
        line = (
            'old path is not a regular file: Old/{}; put the listed file back '
            'there, then run the command again'
        )
        for name in ('deleted', 'kept'):
            os.mkfifo(t.root / 'Old' / name)
            t.sizes[f'Old/{name}'] = 0
        with t.subTest('keep'):
            keep = Row('keep', 'Old/kept', 'Old/kept', '')

            failures = t.make([keep]).failures
            dry = t.dry_apply([keep])

            t.assertEqual(failures, [line.format('kept')])
            t.assertEqual(
                dry, (failures, 'dry run found 1 problem, nothing changed')
            )

        with t.subTest('delete'):
            run = t.make([Row('delete', 'Old/deleted', '', '')])

            deletions = run.deletions
            ret = t.lines_and_stop(run.delete())

            t.assertEqual(deletions, [f'fails: {line.format("deleted")}'])
            t.assertEqual(
                ret, ([], 'delete not started: 1 row fails the check')
            )
            t.assertTrue((t.root / 'Old/deleted').is_fifo())

    def test_failed_flush(t) -> None:
        root_line = (
            'probe failed, nothing changed: the flush of the root folder '
            'fails: Invalid argument'
        )
        line = (
            'the flush of a folder fails after the step of '
            'shows/x/x.s01e01.mkv: Invalid argument'
        )
        with t.subTest('the root stops a run before its first change'):
            before = snapshot(t.base)

            with failed_flush(t.root):
                ret = t.lines_and_stop(t.make(ROWS).apply(real=True))

            t.assertEqual(ret, ([], root_line))
            t.assertEqual(snapshot(t.base), before)

        for name in ('Old', 'shows/x'):
            with t.subTest(
                'a folder of a move leaves its line open', folder=name
            ):
                t.reset()
                (t.root / 'shows/x').mkdir(parents=True)

                with failed_flush(t.root / name):
                    ret = t.lines_and_stop(t.make(ROWS[:1]).apply(real=True))

                t.assertEqual(ret, ([], line))
                t.assertEqual(
                    t.paths['journal'].read_text(),
                    entry_line('start', ROWS[0]),
                )
                again = list(t.make(ROWS[:1]).apply(real=True))
                t.assertEqual(again, ['done before: Old/a.mkv'])

        with t.subTest('the folder of a new file leaves its line open'):
            t.reset()
            (t.root / 'shows/x').mkdir(parents=True)

            with failed_flush(t.root / 'shows/x'):
                ret = t.lines_and_stop(t.make([ROWS[4]]).apply(real=True))

            file_line = (
                'the flush of a folder fails after the step of '
                'shows/x/INFO.yaml: Invalid argument'
            )
            t.assertEqual(ret, ([], file_line))
            t.assertEqual(
                t.paths['journal'].read_text(), entry_line('start', ROWS[4])
            )

            # A second cycle, because a rerun must end the open line.
            again = list(t.make([ROWS[4]]).apply(real=True))
            t.assertEqual(again, ['done before: shows/x/INFO.yaml'])

        with t.subTest('the removal of a new file leaves its line open'):
            with failed_flush(t.root / 'shows/x'):
                ret = t.lines_and_stop(t.make([ROWS[4]]).undo(real=True))

            t.assertEqual(ret, ([], file_line))
            journal = t.paths['journal'].read_text()
            t.assertTrue(journal.endswith(entry_line('undo', ROWS[4])))

            # A second cycle, because a rerun must end the open line.
            again = list(t.make([ROWS[4]]).undo(real=True))
            t.assertEqual(again, [])

    def test_resume_flush(t) -> None:
        made = Row('mkdir', '', 'shows/x', '')
        for command, state, row, folder, path in (
            ('apply', 'done', ROWS[0], 'shows/x', ROWS[0].new),
            ('apply', 'done', ROWS[0], 'Old', ROWS[0].new),
            ('apply', 'done', ROWS[4], 'shows/x', ROWS[4].new),
            ('apply', 'done', made, 'shows', made.new),
            ('undo', 'undone', ROWS[0], 'Old', ROWS[0].old),
            ('undo', 'undone', ROWS[4], 'shows/x', ROWS[4].new),
        ):
            with t.subTest(command, row=row, folder=folder):
                t.reset()
                if command == 'undo':
                    list(t.drive_run.apply(real=True))
                t.stop(command, state, row)
                before = snapshot(t.base)
                run = getattr(t.make(ROWS), command)(real=True)

                with failed_flush(t.root / folder):
                    ret = t.lines_and_stop(run)

                t.assertEqual(ret, ([], failed_step(path)))
                t.assertEqual(snapshot(t.base), before)

    def test_nul_path(t) -> None:
        row = Row('move', 'Old/a.mkv', 'mov\0ies/a.mkv', '')
        line = (
            'path holds a NUL character: mov\\x00ies/a.mkv; give the plan '
            'and the journal of the run, then run the command again'
        )
        with t.subTest('apply'):
            t.assert_refused(row, line)

        journal = t.paths['journal']
        journal.write_text(entry_line('start', row) + entry_line('done', row))
        before = snapshot(t.base)
        for real in (False, True):
            with t.subTest('undo', real=real):
                ret = t.lines_and_stop(t.make([row]).undo(real=real))

                t.assertEqual(
                    ret, ([], f'journal line 1: {line}; journal {journal}')
                )
                t.assertEqual(snapshot(t.base), before)

        with t.subTest('verify'):
            with t.assertRaises(RunStopped) as caught:
                _ = t.make([row]).verify_problems

            t.assertEqual(
                str(caught.exception),
                f'journal line 1: {line}; journal {journal}',
            )

        created = Row('create', '', 'mov\0ies/INFO.yaml', '')
        new_line = line.replace('a.mkv', 'INFO.yaml')
        journal.write_text(entry_line('done', created))
        for name, command in (
            ('undo', lambda run: list(run.undo(real=True))),
            ('verify', lambda run: run.verify_problems),
        ):
            with t.subTest(name, row='a new file'):
                run = t.make([created])
                run.check_start()

                with t.assertRaises(RunStopped) as caught:
                    command(run)

                t.assertEqual(
                    str(caught.exception),
                    f'journal line 1: {new_line}; journal {journal}',
                )

    def test_apply_link_inside_root(t) -> None:
        for name, link, target, row, line in (
            ('a move from a linked folder', 'Linked', 'Old',
             Row('move', 'Linked/a.mkv', 'shows/x/x.mkv', ''),
             folder_link('Linked')),
            ('a move into a linked folder', 'shows/x', '../Old',
             Row('move', 'Bad/bad.mkv', 'shows/x/x.mkv', ''),
             folder_link('shows/x')),
            ('a move of a link', 'Old/link.mkv', 'a.mkv',
             Row('move', 'Old/link.mkv', 'shows/x/x.mkv', ''),
             path_link('Old/link.mkv')),
            ('a new file in a linked folder', 'shows', 'Old', ROWS[4],
             folder_link('shows')),
            ('a removal of a folder in a linked folder', 'Linked', 'Old',
             Row('rmdir', 'Linked/Empty', '', ''), folder_link('Linked')),
            ('a removal of a link to a folder', 'Linked', 'Old',
             Row('rmdir', 'Linked', '', ''), path_link('Linked')),
        ):  # fmt: skip
            with t.subTest(name):
                t.reset()
                (t.root / 'Old/Empty').mkdir()
                (t.root / link).parent.mkdir(exist_ok=True)
                (t.root / link).symlink_to(target)
                t.sizes.setdefault(row.old, 4)

                t.assert_refused(row, line)

    def test_apply_dry_run_linked_new_folder(t) -> None:
        other = t.root / 'movies/other'
        for row in (
            Row('move', 'Old/a.mkv', 'movies/new/a.mkv', ''),
            Row('create', '', 'movies/new/INFO.yaml', ''),
        ):
            with t.subTest(row.action):
                t.reset()
                other.mkdir(parents=True)
                (t.root / 'movies/new').symlink_to(other)

                ret = t.dry_apply([row])

                t.assertEqual(
                    ret,
                    (
                        [folder_link('movies/new')],
                        'dry run found 1 problem, nothing changed',
                    ),
                )
                t.assertEqual(tree(other), [])

    def test_root_replaced(t) -> None:
        commands = {
            'apply': lambda run: run.apply(real=True),
            'undo': lambda run: run.undo(real=True),
            'delete': lambda run: run.delete(),
        }
        for name, command in commands.items():
            with t.subTest('before the first change', command=name):
                t.reset()
                # A plan of deletes alone needs no done step.
                run = t.make(ROWS[3:4] if name == 'delete' else ROWS)
                t.replace_root()
                t.assert_root_refused(command, run)
                t.assertFalse(t.paths['journal'].exists())

        with t.subTest('before the entry of a step that a stop left out'):
            t.reset()
            start = entry_line('start', ROWS[3])
            (t.root / 'Bad/bad.mkv').unlink()
            t.paths['journal'].write_text(start)
            run = t.make(ROWS[3:4])
            t.replace_root()

            t.assert_root_refused(commands['delete'], run)

            t.assertEqual(t.paths['journal'].read_text(), start)
            list(t.make(ROWS[3:4]).delete())
            t.assertEqual(
                t.paths['journal'].read_text(),
                start + entry_line('done', ROWS[3]),
            )

        with t.subTest('before the removal of a scratch file'):
            t.reset()
            list(t.make(ROWS[2:3]).apply(real=True))
            scratch = t.root / 'shows/x/.INFO.yaml.video-library-partial'
            scratch.parent.mkdir(parents=True)
            scratch.write_bytes(b'fil')
            with t.paths['journal'].open('a') as lines:
                lines.write(entry_line('start', ROWS[4]))
            t.replace_root()
            t.assert_root_refused(commands['delete'], t.drive_run)

        for name, state, row in (
            ('apply', 'done', Row('mkdir', '', 'shows', '')),
            ('apply', 'done', ROWS[0]),
            ('apply', 'done', ROWS[4]),
            ('undo', 'undone', ROWS[6]),
        ):
            with t.subTest('between two steps', command=name, row=row):
                t.reset()
                if name == 'undo':
                    list(t.drive_run.apply(real=True))
                swap = t.replace_root_after(state, row)
                with patch.object(
                    Journal, 'record', autospec=True, side_effect=swap
                ):
                    t.assert_root_refused(commands[name], t.make(ROWS))

    def test_apply_long_path(t) -> None:
        root, link = t.root, t.base / 'r'
        rows = [Row('move', 'Old/a.mkv', path_of(link, 4095), ''), ROWS[1]]
        line = too_long(rows[0].new)
        journal = t.paths['journal']

        def assert_line_refused(command: str) -> None:
            entries = journal.read_text().splitlines(keepends=True)
            number = entries.index(entry_line('start', rows[0])) + 1
            t.root = root
            with t.assertRaises(RunStopped) as caught:
                list(getattr(t.make(rows), command)(real=True))
            t.assertEqual(
                str(caught.exception),
                f'journal line {number}: {line}; journal {journal}',
            )

        with t.subTest('a plan with a shorter name, without a journal'):
            t.assert_refused(rows[0], line)
            t.assertFalse(journal.exists())

            ret = list(t.make([ROWS[0]]).apply(real=True))

            t.assertEqual(ret[-1], 'move: Old/a.mkv -> shows/x/x.s01e01.mkv')

        with t.subTest('a shorter root at a line of a resumed run'):
            t.reset()
            link.symlink_to(root)
            t.root = link
            stop = stop_before('start', rows[1])
            with (
                patch.object(
                    Journal, 'record', autospec=True, side_effect=stop
                ),
                t.assertRaises(PowerCut),
            ):
                list(t.make(rows).apply(real=True))
            assert_line_refused('apply')
            t.root = link

            ret = list(t.make(rows).apply(real=True))

            t.assertEqual(
                ret,
                [
                    'done before: Old/a.mkv',
                    'move: Old/a.srt -> shows/x/x.s01e01.en.srt',
                ],
            )

        with t.subTest('a shorter root at an undo'):
            assert_line_refused('undo')
            t.root = link

            list(t.make(rows).undo(real=True))

            t.assertEqual((root / 'Old/a.mkv').read_bytes(), b'aaaa')

    @patch.object(
        Drive, '_name_limit', new_callable=PropertyMock, return_value=20
    )
    def test_apply_long_name(t, name_limit: PropertyMock) -> None:
        # Each command needs the drive as the command before it leaves it.
        name = 'x' * 21
        rows = [ROWS[0], Row('move', 'Old/a.srt', f'shows/x/{name}', '')]
        with t.assertRaises(RunStopped) as caught:
            list(t.make(rows).apply(real=True))

        t.assertEqual(
            str(caught.exception),
            f'path holds a name that is too long: shows/x/{name}; at most 20 '
            'bytes: when the journal holds a line, run undo --real with that '
            'journal first, with the version of the tool that wrote the line, '
            'then give a plan with a shorter name and a new journal, then run '
            'the command again',
        )
        t.assertTrue((t.root / 'shows/x/x.s01e01.mkv').is_file())

        list(t.make(rows).undo(real=True))
        t.paths['journal'] = t.base / 'new-journal'
        ret = list(t.make(ROWS[:2]).apply(real=True))

        t.assertEqual(
            ret,
            [
                'make folder: shows',
                'make folder: shows/x',
                'move: Old/a.mkv -> shows/x/x.s01e01.mkv',
                'move: Old/a.srt -> shows/x/x.s01e01.en.srt',
            ],
        )

    def test_undo_long_scratch_path(t) -> None:
        # Each command needs the drive as the command before it leaves it.
        root, link, journal = t.root, t.base / 'r', t.paths['journal']
        link.symlink_to(root)
        before = tree(root)
        row = t.long_create(link, 4095)
        folder, _, name = row.new.rpartition('/')
        scratch = f'{folder}/.{name}.video-library-partial'
        t.root = link
        run = t.make([row])

        def cut(old: Path, new: Path) -> None:
            if new.name == name:
                raise PowerCut

        with before_rename(cut), t.assertRaises(PowerCut):
            list(run.apply(real=True))
        t.assertIn(scratch, tree(link))
        entries = journal.read_text()
        t.root = root

        with t.assertRaises(RunStopped) as caught:
            list(t.make([row]).undo(real=True))

        t.assertEqual(
            str(caught.exception),
            f'journal line {entries.count(chr(10))}: {too_long(scratch)}; '
            f'journal {journal}',
        )
        t.assertEqual(journal.read_text(), entries)
        t.root = link
        list(t.make([row]).undo(real=True))
        t.assertEqual(tree(root), before)

    def test_long_scratch_name(t) -> None:
        for name, refused in (
            ('x' * 232, False),
            ('x' * 233, True),
            ('\u00e9' * 116, False),
            ('\u00e9' * 116 + 'x', True),
        ):
            with t.subTest('a new run', size=len(os.fsencode(name))):
                t.reset()
                row = Row('create', '', f'shows/x/{name}', '')
                (t.paths['preview'] / row.new).write_text('files:\n')
                if refused:
                    scratch = f'shows/x/.{name}.video-library-partial'
                    t.assert_refused(row, long_name(scratch))
                else:
                    list(t.make([row]).apply(real=True))
                    t.assertTrue((t.root / row.new).is_file())

    def test_resume_long_scratch_name(t) -> None:
        # Each command needs the drive as the command before it leaves it.
        for name in ('x' * 240, '\u00e9' * 120):
            with t.subTest(size=len(name)):
                t.reset()
                row = Row('create', '', f'shows/x/{name}', '')
                rows = [ROWS[0], row]
                start = tree(t.root)
                list(t.make(ROWS[:1]).apply(real=True))
                with t.paths['journal'].open('a') as lines:
                    lines.write(entry_line('start', row))

                problems = t.make(rows).verify_problems
                dry = t.dry_undo(rows)
                ret = list(t.make(rows).undo(real=True))

                t.assertEqual(problems, [])
                t.assertEqual(dry, (ret, ''))
                t.assertEqual(
                    ret,
                    [
                        'move back: shows/x/x.s01e01.mkv -> Old/a.mkv',
                        'remove new folder: shows/x',
                        'remove new folder: shows',
                    ],
                )
                t.assertEqual(tree(t.root), start)

    def test_scratch_other_kind(t) -> None:
        scratch = 'shows/x/.INFO.yaml.video-library-partial'
        commands = {
            'apply': lambda run: list(run.apply(real=True)),
            'undo dry run': lambda run: list(run.undo(real=False)),
            'undo': lambda run: list(run.undo(real=True)),
            'verify': lambda run: run.verify_problems,
            'delete': lambda run: list(run.delete()),
        }
        mine, entry = t.base / 'mine', t.root / scratch
        for kind, make, remove in (
            ('a link to a file', lambda: entry.symlink_to(mine), entry.unlink),
            ('a link to nothing', lambda: entry.symlink_to('none'),
             entry.unlink),
            ('a folder', entry.mkdir, entry.rmdir),
            ('a FIFO', lambda: os.mkfifo(entry), entry.unlink),
        ):  # fmt: skip
            t.reset()
            mine.write_bytes(b'mine')
            entry.parent.mkdir(parents=True)
            make()
            with t.subTest('before the first line', kind=kind):
                t.assert_refused(ROWS[4], other_kind(scratch))

            t.paths['journal'].write_text(entry_line('start', ROWS[4]))
            before = tree(t.base)
            for name, command in commands.items():
                with t.subTest(name, kind=kind):
                    with t.assertRaises(RunStopped) as caught:
                        command(t.make(ROWS))

                    t.assertEqual(
                        str(caught.exception),
                        f'journal line 1: {other_kind(scratch)}; journal '
                        f'{t.paths["journal"]}',
                    )
                    t.assertEqual(tree(t.base), before)

            with t.subTest('goes on after the removal', kind=kind):
                remove()
                list(t.make([ROWS[4]]).apply(real=True))
                t.assertEqual((t.root / ROWS[4].new).read_text(), 'files:\n')
                t.assertEqual(mine.read_bytes(), b'mine')

    def test_resume_scratch_link(t) -> None:
        entry = t.root / 'shows/x/.INFO.yaml.video-library-partial'
        entry.parent.mkdir(parents=True)
        entry.write_bytes(b'fil')
        t.paths['journal'].write_text(entry_line('start', ROWS[4]))

        def link(old: Path, new: Path) -> None:
            entry.unlink()
            entry.symlink_to('none')

        # The run makes 1 rename, the one of the probe, before the stop.
        with before_rename(link), t.assertRaises(RunStopped) as caught:
            list(t.make(ROWS).apply(real=True))

        t.assertEqual(
            str(caught.exception),
            other_kind('shows/x/.INFO.yaml.video-library-partial'),
        )
        t.assertEqual(entry.readlink(), Path('none'))

    def test_resume_scratch_folder(t) -> None:
        row, held = ROWS[4], t.base / 'held'
        partial = t.root / 'shows/x/.INFO.yaml.video-library-partial'
        partial.parent.mkdir(parents=True)
        partial.write_bytes(b'fil')
        t.paths['journal'].write_text(entry_line('start', row))
        unlink = os.unlink

        def replace_then_unlink(path: object, **options: object) -> None:
            if Path(path).name == partial.name and not held.exists():
                partial.parent.rename(held)
                partial.parent.mkdir()
            unlink(path, **options)

        with patch.object(
            os, 'unlink', autospec=True, side_effect=replace_then_unlink
        ):
            ret = t.lines_and_stop(t.make([row]).apply(real=True))

        t.assertEqual(ret, (['create: shows/x/INFO.yaml'], ''))
        t.assertEqual(tree(held), [])

    def test_failures_scratch_path(t) -> None:
        root, link = t.root, t.base / 'r'
        for size, refused in ((4094, False), (4095, False), (4096, True)):
            with t.subTest(size):
                t.reset()
                row = t.long_create(root, size)
                folder, _, name = row.new.rpartition('/')
                scratch = f'{folder}/.{name}.video-library-partial'

                ret = t.make([row]).failures

                expected = [too_long(scratch)] if refused else []
                t.assertEqual(ret, expected)

        with t.subTest('passes a create row that is done'):
            t.reset()
            link.symlink_to(root)
            row = t.long_create(link, 4095)
            t.root = link
            list(t.make([row]).apply(real=True))
            t.root = root

            ret = t.make([row]).failures

            t.assertEqual(ret, [])
            list(t.make([row]).undo(real=True))
            t.assertFalse((root / row.new).exists())

    def test_apply_unreadable_folder(t) -> None:
        (t.root / 'Old').chmod(0o311)
        t.addCleanup((t.root / 'Old').chmod, 0o755)
        t.assert_refused(
            ROWS[0],
            'folder Old does not open: Permission denied; give the folder '
            'read permission, then run the command again',
        )

    def test_apply_link_without_target(t) -> None:
        new = t.root / 'shows/x/x.s01e01.mkv'
        new.parent.mkdir(parents=True)
        new.symlink_to('nowhere')
        t.assert_refused(ROWS[0], path_link('shows/x/x.s01e01.mkv'))
        t.assertEqual(new.readlink(), Path('nowhere'))

    def test_apply_other_device(t) -> None:
        line = (
            'other device: Old; put the folder on the device of the folder '
            'above it, then run the command again'
        )
        for name, row in (
            ('a move from the folder', ROWS[0]),
            ('a move into the folder',
             Row('move', 'Bad/bad.mkv', 'Old/x.mkv', '')),
            ('a new file in the folder', Row('create', '', 'Old/x.yaml', '')),
        ):  # fmt: skip
            with t.subTest(name), other_device(t.root / 'Old'):
                t.assert_refused(row, line)

    def test_apply_folder_swap(t) -> None:
        for folder in ('Old', 'shows/x'):
            with t.subTest('a move refuses a link', folder=folder):
                t.reset()
                (t.root / 'shows/x').mkdir(parents=True)
                before = tree(t.root / folder)

                with t.assertRaises(DriveRefusal) as caught:
                    t.swap_folder('apply', 'start', ROWS[0], folder)

                t.assertEqual(str(caught.exception), folder_link(folder))
                t.assertEqual(tree(t.base / 'outside'), before)
                t.assertTrue((t.root / 'Old/a.mkv').is_file())

        for name, row, plan, folder, before in (
            ('a new folder refuses a link', Row('mkdir', '', 'shows/x', ''),
             ROWS[0], 'shows', []),
            ('a new file refuses a link', ROWS[4], None, 'shows/x', []),
            ('the removal of a folder refuses a link',
             Row('rmdir', 'Full/Empty', '', ''), None, 'Full',
             ['Empty/', 'k']),
        ):  # fmt: skip
            with t.subTest(name):
                t.reset()
                (t.root / 'Full/Empty').mkdir()

                with t.assertRaises(DriveRefusal) as caught:
                    t.swap_folder('apply', 'start', row, folder, plan)

                t.assertEqual(str(caught.exception), folder_link(folder))
                t.assertEqual(tree(t.base / 'outside'), before)

    def test_undo_old_path_exists(t) -> None:
        # A hand move puts the file back. The new path is then empty, and
        # the test of the old path must come first.
        rows = ROWS[:1]
        list(t.make(rows).apply(real=True))
        old = t.root / 'Old/a.mkv'
        (t.root / 'shows/x/x.s01e01.mkv').rename(old)

        with t.assertRaises(RunStopped) as caught:
            list(t.make(rows).undo(real=True))

        t.assertEqual(str(caught.exception), 'old path exists: Old/a.mkv')
        t.assertEqual(old.read_bytes(), b'aaaa')

    def test_undo_old_path_appears(t) -> None:
        list(t.drive_run.apply(real=True))
        planted = t.root / 'Old/a.mkv'

        def plant(old: Path, new: Path) -> None:
            if new == planted:
                planted.write_bytes(b'planted')

        with (
            before_rename(plant),
            t.assertRaises(RunStopped) as caught,
        ):
            list(t.make(ROWS).undo(real=True))

        t.assertEqual(str(caught.exception), 'old path exists: Old/a.mkv')
        t.assertEqual(planted.read_bytes(), b'planted')
        moved = t.root / 'shows/x/x.s01e01.mkv'
        t.assertEqual(moved.read_bytes(), b'aaaa')

    def test_undo_entry_at_removed_folder(t) -> None:
        rows = [Row('rmdir', 'Removed', '', '')]
        removed = t.root / 'Removed'
        line = 'old path exists: Removed'
        for name, make in (
            ('a file', lambda: removed.write_bytes(b'file')),
            ('a FIFO', lambda: os.mkfifo(removed)),
        ):
            with t.subTest(name):
                t.reset()
                removed.mkdir()
                list(t.make(rows).apply(real=True))
                make()
                journal = t.paths['journal'].read_text()
                before = tree(t.root)

                # A dry run and a real run share one test of the old path.
                dry = t.dry_undo(rows)
                real = t.lines_and_stop(t.make(rows).undo(real=True))

                problems = 'dry run found 1 problem, nothing changed'
                t.assertEqual(dry, ([line], problems))
                t.assertEqual(real, ([], line))
                t.assertEqual(tree(t.root), before)
                t.assertEqual(t.paths['journal'].read_text(), journal)

                # The same command goes on once the entry has left the path.
                removed.unlink()
                ret = list(t.make(rows).undo(real=True))

                t.assertEqual(ret, ['make folder: Removed'])
                t.assertTrue(removed.is_dir())

    def test_probe(t) -> None:
        for renameat2, failure in (
            (
                replace_target,
                (
                    'the rename replaces an existing file; a run needs a '
                    'rename under the root that refuses to replace a file'
                ),
            ),
            (
                reject_flag,
                (
                    'the rename fails: Invalid argument; a run needs a '
                    'rename under the root that refuses to replace a file'
                ),
            ),
        ):
            with t.subTest('apply', failure=failure):
                t.reset()
                t.assert_probe_stops('apply', renameat2, failure)

            with t.subTest('undo', failure=failure):
                t.reset()
                list(t.make(ROWS).apply(real=True))
                t.assert_probe_stops('undo', renameat2, failure)

        with t.subTest('a dry run does not probe'):
            t.reset()
            with renames_by(reject_flag):
                ret = list(t.make(ROWS).apply(real=False))
            t.assertIn('move: Old/a.mkv -> shows/x/x.s01e01.mkv', ret)
            t.assertFalse(t.paths['journal'].exists())

        with t.subTest('the probe renames only its own scratch files'):
            t.reset()
            renames = []
            with before_rename(lambda *paths: renames.append(paths)):
                list(t.make(ROWS).apply(real=True))
            first, second = renames[0]
            for scratch in (first, second):
                t.assertEqual(scratch.parent, t.root)
                t.assertTrue(scratch.name.startswith('.video-library-probe-'))
            t.assertNotEqual(first, second)
            t.assertEqual(
                renames[1],
                (t.root / 'Old/a.mkv', t.root / 'shows/x/x.s01e01.mkv'),
            )
            t.assertEqual(
                [path for path in tree(t.root) if 'probe' in path], []
            )

    def test_apply_file_at_old_folder(t) -> None:
        # Each sub-test starts from the drive that the one before left.
        rows = [ROWS[0], Row('rmdir', 'Gone', '', '')]
        entry = t.root / 'Gone'
        line = (
            'old folder is a file: Gone; move the file away, then run the '
            'command again'
        )
        move = 'move: Old/a.mkv -> shows/x/x.s01e01.mkv'
        folders = ['make folder: shows', 'make folder: shows/x']
        entry.write_bytes(b'file')
        before = snapshot(t.base)

        with t.subTest('the preflight and the dry run give the line'):
            failures = t.make(rows).failures
            dry = t.dry_apply(rows)

            t.assertEqual(failures, [line])
            problems = 'dry run found 1 problem, nothing changed'
            t.assertEqual(dry, ([*folders, move, line], problems))
            t.assertEqual(snapshot(t.base), before)

        with t.subTest('a run stops at a file that comes after the preflight'):
            ret = t.lines_and_stop(t.make(rows).apply(real=True))

            t.assertEqual(ret, ([*folders, move], line))
            t.assertEqual(entry.read_bytes(), b'file')

        with t.subTest('the same command ends once the file is away'):
            entry.rename(t.base / 'aside')

            failures = t.make(rows).failures
            ret = t.lines_and_stop(t.make(rows).apply(real=True))

            t.assertEqual(failures, [])
            done = ['done before: Old/a.mkv', 'done before: Gone']
            t.assertEqual(ret, (done, ''))

    def test_apply_rmdir_error(t) -> None:
        (t.root / 'Locked/Empty').mkdir(parents=True)
        (t.root / 'Locked').chmod(0o555)
        t.addCleanup((t.root / 'Locked').chmod, 0o755)
        run = t.make([Row('rmdir', 'Locked/Empty', '', '')])

        with t.assertRaises(RunStopped) as caught:
            list(run.apply(real=True))

        t.assertEqual(
            str(caught.exception),
            'cannot remove folder Locked/Empty: Permission denied',
        )
        t.assertTrue((t.root / 'Locked/Empty').is_dir())

    def test_apply_ruling(t) -> None:
        run = t.make([Row('move', 'Old/a.mkv', 'shows/x/a.mkv', 'case')])
        with t.assertRaises(RunStopped) as caught:
            list(run.apply(real=True))
        t.assertEqual(
            str(caught.exception),
            'row has an open ruling: Old/a.mkv; '
            "ruling 'case' is open in the plan",
        )

    def test_apply_dry_run_link(t) -> None:
        outside = t.base / 'outside'
        (outside / 'x').mkdir(parents=True)
        (outside / 'x/INFO.yaml').write_text('files:\n')
        (t.root / 'shows').symlink_to(outside)

        ret = t.dry_apply([ROWS[4]])

        t.assertEqual(
            ret,
            (
                [folder_link('shows')],
                'dry run found 1 problem, nothing changed',
            ),
        )

    def test_apply_dry_run_refused_rows(t) -> None:
        held = Row('move', 'Old/a.srt', 'shows/x/x.s01e01.en.srt', 'case')
        rows = [ROWS[0], held, ROWS[2], ROWS[4]]
        (t.root / 'Old/a.mkv').write_bytes(b'grown')
        before = snapshot(t.base)

        ret = t.dry_apply(rows)

        t.assertEqual(
            ret,
            (
                [
                    'size 5, listing says 4: Old/a.mkv',
                    (
                        'row has an open ruling: Old/a.srt; ruling '
                        "'case' is open in the plan"
                    ),
                    'make folder: _removed',
                    'make folder: _removed/Old',
                    'remove: Old/junk.nfo -> _removed/Old/junk.nfo',
                    'create: shows/x/INFO.yaml',
                ],
                'dry run found 2 problems, nothing changed',
            ),
        )
        t.assertEqual(snapshot(t.base), before)

    def test_apply_dry_run_step_tests(t) -> None:
        # Preflight passes each of these rows. The test of the step in the
        # real run, after the earlier steps, refuses it.
        scratch = 'shows/x/.INFO.yaml.video-library-partial'
        file_and_folder = [
            Row('move', 'Old/a.mkv', 'shows/x', ''),
            Row('move', 'Old/a.srt', 'shows/x/a.srt', ''),
        ]
        folder_and_file = [
            Row('move', 'Old/a.srt', 'shows/x/a.srt', ''),
            Row('move', 'Old/a.mkv', 'shows/x', ''),
        ]
        for name, change, rows, line in (
            ('a file at the scratch path',
             lambda: ((t.root / 'shows/x').mkdir(parents=True),
                      (t.root / scratch).write_bytes(b'mine')),
             [ROWS[4]], f'scratch path exists: {scratch}'),
            ('an old folder that does not open',
             lambda: (t.root / 'Full').chmod(0o311), [ROWS[7]],
             ('folder Full does not open: Permission denied; give the folder '
             'read permission, then run the command again')),
            ('a folder at the file of an earlier step', lambda: None,
             file_and_folder, 'new folder is a file: shows/x'),
            ('a file at the folder of an earlier step', lambda: None,
             folder_and_file, 'new path exists: shows/x'),
        ):  # fmt: skip
            with t.subTest(name):
                t.reset()
                change()

                failures = t.make(rows).failures
                dry, stop = t.dry_apply(rows)
                _, real_stop = t.lines_and_stop(t.make(rows).apply(real=True))
                (t.root / 'Full').chmod(0o755)

                t.assertEqual(failures, [])
                t.assertEqual(dry[-1], line)
                t.assertEqual(stop, 'dry run found 1 problem, nothing changed')
                t.assertEqual(real_stop, line)

    def test_apply_dry_run_replacement(t) -> None:
        with t.subTest('a new copy that is gone is no done step'):
            rows = replacement_drive(t.root, new=b'NEW!')
            t.sizes = {**REPLACEMENT_SIZES, 'New/x.s01e01.mkv': 4}
            (t.root / 'New/x.s01e01.mkv').unlink()
            line = 'old path missing: New/x.s01e01.mkv'

            dry, stop = t.dry_apply(rows)
            _, real_stop = t.lines_and_stop(t.make(rows).apply(real=True))

            t.assertIn(line, dry)
            t.assertEqual(stop, 'dry run found 1 problem, nothing changed')
            t.assertEqual(real_stop, line)

        with t.subTest('an equal new file is made again after its move out'):
            t.reset()
            rows = replacement_drive(t.root)
            t.sizes = {**REPLACEMENT_SIZES, 'shows/x/INFO.yaml': 7}
            (t.root / 'shows/x/INFO.yaml').write_text('files:\n')

            ret = t.dry_apply(rows)

            t.assertEqual(
                ret,
                (
                    [
                        'make folder: _removed',
                        'make folder: _removed/shows',
                        'make folder: _removed/shows/x',
                        (
                            'remove: shows/x/INFO.yaml -> '
                            '_removed/shows/x/INFO.yaml'
                        ),
                        (
                            'remove: shows/x/x.s01e01.mkv -> '
                            '_removed/shows/x/x.s01e01.mkv'
                        ),
                        'move: New/x.s01e01.mkv -> shows/x/x.s01e01.mkv',
                        'create: shows/x/INFO.yaml',
                        'remove folder if empty: New',
                    ],
                    '',
                ),
            )

    def test_apply_dry_run_journal(t) -> None:
        with t.subTest('a scratch file that a stop left is no problem'):
            scratch = t.root / 'shows/x/.INFO.yaml.video-library-partial'
            scratch.parent.mkdir(parents=True)
            scratch.write_bytes(b'fil')
            t.paths['journal'].write_text(entry_line('start', ROWS[4]))
            before = snapshot(t.base)

            ret = t.dry_apply([ROWS[4]])

            t.assertEqual(ret, (['create: shows/x/INFO.yaml'], ''))
            t.assertEqual(snapshot(t.base), before)

        with t.subTest('a journal line of another plan is a problem'):
            t.reset()
            journal = t.paths['journal']
            journal.write_text(entry_line('done', ROWS[1]))

            dry, stop = t.dry_apply([ROWS[0]])

            t.assertEqual(
                dry,
                [
                    (
                        'journal line 1 matches no row of the plan: move '
                        f'Old/a.srt shows/x/x.s01e01.en.srt; journal {journal}'
                    ),
                    'make folder: shows',
                    'make folder: shows/x',
                    'move: Old/a.mkv -> shows/x/x.s01e01.mkv',
                ],
            )
            t.assertEqual(stop, 'dry run found 1 problem, nothing changed')

    def test_apply_scope(t) -> None:
        rows = [*ROWS, Row('move', 'Old/junk.nfo', 'movies/m/m.nfo', '')]
        run = t.make(rows, scope='shows/x')

        ret = list(run.apply(real=False))

        t.assertEqual(
            ret,
            [
                'make folder: shows',
                'make folder: shows/x',
                'move: Old/a.mkv -> shows/x/x.s01e01.mkv',
                'move: Old/a.srt -> shows/x/x.s01e01.en.srt',
                'create: shows/x/INFO.yaml',
            ],
        )

    def test_apply_scope_real(t) -> None:
        list(t.make(ROWS, scope='shows/x').apply(real=True))

        t.assertEqual(
            tree(t.root),
            [
                'Bad/',
                'Bad/bad.mkv',
                'Full/',
                'Full/k',
                'Old/',
                'Old/junk.nfo',
                'shows/',
                'shows/x/',
                'shows/x/INFO.yaml',
                'shows/x/x.s01e01.en.srt',
                'shows/x/x.s01e01.mkv',
            ],
        )

    def test_apply_keep(t) -> None:
        for path in ('Kept/k.mkv', 'shows/x/k.mkv'):
            (t.root / path).parent.mkdir(parents=True)
            (t.root / path).write_bytes(b'k')
            t.sizes[path] = 1

        with t.subTest('a dry run lists no step of a keep row'):
            run = t.make([*ROWS, KEEP])

            ret = list(run.apply(real=False))
            count = run.step_count

            t.assertEqual(
                ret,
                [
                    'move: Old/a.mkv -> shows/x/x.s01e01.mkv',
                    'move: Old/a.srt -> shows/x/x.s01e01.en.srt',
                    'make folder: _removed',
                    'make folder: _removed/Old',
                    'remove: Old/junk.nfo -> _removed/Old/junk.nfo',
                    'create: shows/x/INFO.yaml',
                    'not empty: Bad',
                    'remove folder if empty: Old',
                    'not empty: Full',
                ],
            )
            t.assertEqual(count, 7)

        with t.subTest('a scoped dry run lists no step of a keep row'):
            in_scope = Row('keep', 'shows/x/k.mkv', 'shows/x/k.mkv', '')
            run = t.make([*ROWS, in_scope], scope='shows/x')

            ret = list(run.apply(real=False))
            count = run.step_count

            t.assertEqual(
                ret,
                [
                    'move: Old/a.mkv -> shows/x/x.s01e01.mkv',
                    'move: Old/a.srt -> shows/x/x.s01e01.en.srt',
                    'create: shows/x/INFO.yaml',
                ],
            )
            t.assertEqual(count, 3)

    def test_apply_resume(t) -> None:
        (t.root / 'shows/x').mkdir(parents=True)
        os.rename(t.root / 'Old/a.mkv', t.root / 'shows/x/x.s01e01.mkv')

        ret = list(t.drive_run.apply(real=True))

        t.assertIn('done before: Old/a.mkv', ret)
        t.assertTrue((t.root / 'shows/x/x.s01e01.en.srt').exists())

    def test_apply_stop_before_mark(t) -> None:
        for row, undo_line in STOPPED_ROWS.items():
            with t.subTest(row.action):
                t.reset()
                before = tree(t.root)
                t.stop('apply', 'done', row)

                list(t.make(ROWS).apply(real=True))

                journal = t.paths['journal'].read_text()
                t.assertIn(entry_line('done', row), journal)
                ret = list(t.make(ROWS).undo(real=True))
                t.assertIn(undo_line, ret)
                t.assertEqual(tree(t.root), before)

    def test_apply_create(t) -> None:
        row = Row('create', '', 'shows/x/INFO.yaml', '')
        partial = t.root / 'shows/x/.INFO.yaml.video-library-partial'

        with t.subTest('writes through a scratch name and a rename'):
            renames = []
            with before_rename(lambda *paths: renames.append(paths)):
                list(t.make(ROWS).apply(real=True))
            t.assertIn((partial, t.root / 'shows/x/INFO.yaml'), renames)
            t.assertFalse(partial.exists())

        with t.subTest('a partly written file does not block a resume'):
            t.reset()
            t.stop('apply', 'start', row)
            with t.paths['journal'].open('a') as journal:
                journal.write(entry_line('start', row))
            partial.write_bytes(b'fil')

            list(t.make(ROWS).apply(real=True))

            t.assertEqual(
                (t.root / 'shows/x/INFO.yaml').read_text(), 'files:\n'
            )
            t.assertFalse(partial.exists())
            journal = t.paths['journal'].read_text()
            t.assertIn(entry_line('done', row), journal)

        with t.subTest('a file at the scratch name that no run wrote stays'):
            t.reset()
            (t.root / 'shows/x').mkdir(parents=True)
            partial.write_bytes(b'mine')
            message = (
                'scratch path exists: shows/x/.INFO.yaml.video-library-partial'
            )

            with t.assertRaises(RunStopped) as first:
                list(t.make(ROWS).apply(real=True))
            with t.assertRaises(RunStopped) as second:
                list(t.make(ROWS).apply(real=True))

            t.assertEqual(str(first.exception), message)
            t.assertEqual(str(second.exception), message)
            t.assertEqual(partial.read_bytes(), b'mine')

    def test_undo_after_stop_before_mark(t) -> None:
        for row, undo_line in STOPPED_ROWS.items():
            with t.subTest(row.action):
                t.reset()
                before = tree(t.root)
                t.stop('apply', 'done', row)

                ret = list(t.make(ROWS).undo(real=True))

                t.assertIn(undo_line, ret)
                t.assertEqual(tree(t.root), before)

    def test_undo_stop_before_mark(t) -> None:
        for row, undo_line in STOPPED_ROWS.items():
            with t.subTest(row.action):
                t.reset()
                before = tree(t.root)
                list(t.make(ROWS).apply(real=True))
                t.stop('undo', 'undone', row)

                ret = list(t.make(ROWS).undo(real=True))

                t.assertNotIn(undo_line, ret)
                journal = t.paths['journal'].read_text()
                t.assertIn(entry_line('undone', row), journal)
                t.assertEqual(tree(t.root), before)

        with t.subTest('a step that stopped before its reversal'):
            t.reset()
            before = tree(t.root)
            list(t.make(ROWS).apply(real=True))
            with t.paths['journal'].open('a') as journal:
                journal.write(entry_line('undo', ROWS[0]))

            ret = list(t.make(ROWS).undo(real=True))

            t.assertIn('move back: shows/x/x.s01e01.mkv -> Old/a.mkv', ret)
            t.assertEqual(tree(t.root), before)

    def test_undo_changed_file(t) -> None:
        for text in ('filez:\n', 'files:\n  mine: yes\n'):
            with t.subTest(text=text):
                t.reset()
                list(t.make(ROWS).apply(real=True))
                (t.root / 'shows/x/INFO.yaml').write_text(text)

                dry = list(t.make(ROWS).undo(real=False))
                ret = list(t.make(ROWS).undo(real=True))

                kept = 'changed since the run, kept: shows/x/INFO.yaml'
                t.assertIn(kept, dry)
                t.assertIn('not empty, kept: shows/x', dry)
                t.assertIn(kept, ret)
                t.assertIn('not empty, kept: shows/x', ret)
                t.assertEqual((t.root / 'shows/x/INFO.yaml').read_text(), text)

    def test_undo_new_file_late_change(t) -> None:
        new = t.root / 'shows/x/INFO.yaml'
        kept = 'changed since the run, kept: shows/x/INFO.yaml'
        for name, change, left in (
            ('a file with another text', lambda: new.write_text('filez:\n'),
             ['shows/', 'shows/x/', 'shows/x/INFO.yaml']),
            ('no file', new.unlink, ['shows/', 'shows/x/']),
            ('no folder', lambda: rmtree(new.parent), ['shows/']),
        ):  # fmt: skip
            with t.subTest(name):
                t.reset()
                list(t.make([ROWS[4]]).apply(real=True))
                late = call_after('undo', ROWS[4], change)

                with patch.object(
                    Journal, 'record', autospec=True, side_effect=late
                ):
                    ret = t.lines_and_stop(t.make([ROWS[4]]).undo(real=True))

                t.assertEqual(ret, ([], kept))
                t.assertEqual(
                    [path for path in tree(t.root) if 'shows' in path], left
                )

                # A second cycle, because the open line must not stop a rerun.
                _, stop = t.lines_and_stop(t.make([ROWS[4]]).undo(real=True))
                t.assertEqual(stop, '')

        with t.subTest('a preview file that changes after its test'):
            t.reset()
            list(t.make([ROWS[4]]).apply(real=True))
            preview = t.paths['preview'] / ROWS[4].new
            late = call_after(
                'undo', ROWS[4], lambda: preview.write_text('filez:\n')
            )

            with patch.object(
                Journal, 'record', autospec=True, side_effect=late
            ):
                ret = t.lines_and_stop(t.make([ROWS[4]]).undo(real=True))

            t.assertEqual(ret[1], '')
            t.assertFalse(new.exists())

        with t.subTest('names a preview file without read permission'):
            t.reset()
            list(t.make([ROWS[4]]).apply(real=True))
            preview.chmod(0)

            ret = t.lines_and_stop(t.make([ROWS[4]]).undo(real=True))

            t.assertEqual(
                ret, ([], f"[Errno 13] Permission denied: '{preview}'")
            )
            t.assertTrue(new.is_file())

    def test_undo_moved_file_another_size(t) -> None:
        line = (
            'new path has another size, put the listed file back there: '
            'shows/x/x.s01e01.mkv'
        )
        moved = t.root / 'shows/x/x.s01e01.mkv'
        with t.subTest('stops before a change'):
            list(t.make(ROWS).apply(real=True))
            moved.write_bytes(b'grown')
            before = snapshot(t.base)

            ret = t.lines_and_stop(t.make(ROWS).undo(real=True))

            t.assertEqual(ret, ([], line))
            t.assertEqual(snapshot(t.base), before)

        with t.subTest('stops at a change after the journal line'):
            t.reset()
            list(t.make(ROWS[:1]).apply(real=True))
            grow = call_after(
                'undo', ROWS[0], lambda: moved.write_bytes(b'grown')
            )

            with patch.object(
                Journal, 'record', autospec=True, side_effect=grow
            ):
                ret = t.lines_and_stop(t.make(ROWS[:1]).undo(real=True))

            t.assertEqual(ret, ([], line))
            t.assertEqual(moved.read_bytes(), b'grown')

    def test_undo_moved_file_unlisted(t) -> None:
        line = (
            'listing does not hold the path: Old/a.mkv; give the listing of '
            'the run, then run the command again'
        )
        list(t.make(ROWS[:1]).apply(real=True))
        del t.sizes['Old/a.mkv']
        before = snapshot(t.base)
        for name, real, expected in (
            ('a real run stops before a change', True, ([], line)),
            ('a dry run gives a problem', False,
             ([line, 'remove new folder: shows/x', 'remove new folder: shows'],
              'dry run found 1 problem, nothing changed')),
        ):  # fmt: skip
            with t.subTest(name):
                ret = t.lines_and_stop(t.make(ROWS[:1]).undo(real=real))

                t.assertEqual(ret, expected)
                t.assertEqual(snapshot(t.base), before)

    def test_undo_old_folder_missing(t) -> None:
        list(t.make(ROWS[:1]).apply(real=True))
        rmtree(t.root / 'Old')
        applied = t.paths['journal'].read_text()

        ret = list(t.make(ROWS[:1]).undo(real=True))

        t.assertEqual(
            ret,
            [
                'move back: shows/x/x.s01e01.mkv -> Old/a.mkv',
                'remove new folder: shows/x',
                'remove new folder: shows',
            ],
        )
        t.assertEqual(tree(t.root / 'Old'), ['a.mkv'])
        # The journal holds no entry for the old folder.
        reversed_rows = (
            ROWS[0],
            Row('mkdir', '', 'shows/x', ''),
            Row('mkdir', '', 'shows', ''),
        )
        undone = ''.join(
            entry_line(state, row)
            for row in reversed_rows
            for state in ('undo', 'undone')
        )
        t.assertEqual(t.paths['journal'].read_text(), applied + undone)

    def test_undo_moved_file_missing(t) -> None:
        # Each sub-test starts from the drive that the one before left.
        moved = t.root / 'shows/x/x.s01e01.mkv'
        line = (
            'new path missing, put the file of Old/a.mkv back there: '
            'shows/x/x.s01e01.mkv'
        )
        list(t.make(ROWS[:1]).apply(real=True))
        moved.rename(t.base / 'aside.mkv')
        before = tree(t.root)

        with t.subTest('a real run stops with the line of the dry run'):
            dry, _ = t.dry_undo(ROWS[:1])
            ret = t.lines_and_stop(t.make(ROWS[:1]).undo(real=True))

            t.assertIn(line, dry)
            t.assertEqual(ret, ([], line))
            t.assertEqual(tree(t.root), before)

        with t.subTest('the same command goes on when the file is back'):
            (t.base / 'aside.mkv').rename(moved)

            ret = list(t.make(ROWS[:1]).undo(real=True))

            t.assertEqual(
                ret,
                [
                    'move back: shows/x/x.s01e01.mkv -> Old/a.mkv',
                    'remove new folder: shows/x',
                    'remove new folder: shows',
                ],
            )

    def test_undo_stops_before_a_change(t) -> None:
        moved = t.root / 'shows/x/x.s01e01.mkv'
        old = t.root / 'Old'
        # Undo reaches the first row of the plan after the other 2 rows.
        rows = ROWS[:3]
        missing = (
            'new path missing, put the file of Old/a.mkv back there: '
            'shows/x/x.s01e01.mkv'
        )
        for name, change, line in (
            ('the moved file of the last step is missing', moved.unlink,
             missing),
            ('a folder is at the new path of the last step',
             lambda: (moved.unlink(), moved.mkdir()), missing),
            ('a file is at the new folder',
             lambda: (rmtree(moved.parent),
                      moved.parent.write_bytes(b'file')),
             ('new path missing, put the file of Old/a.srt back there: '
              'shows/x/x.s01e01.en.srt')),
            ('a file is at the old folder',
             lambda: (old.rmdir(), old.write_bytes(b'file')),
             ('old folder is a file: Old; move the file away, then run the '
              'command again')),
        ):  # fmt: skip
            with t.subTest(name):
                t.reset()
                list(t.make(rows).apply(real=True))
                change()
                before = snapshot(t.base)

                dry, _ = t.dry_undo(rows)
                ret = t.lines_and_stop(t.make(rows).undo(real=True))

                t.assertEqual(ret, ([], line))
                t.assertEqual(snapshot(t.base), before)
                t.assertIn(line, dry)

    def test_undo_made_folder_missing(t) -> None:
        # Each sub-test starts from the drive that the one before left.
        drive = tree(t.root)
        list(t.make(ROWS[:1]).apply(real=True))
        (t.root / 'shows/x/notes.txt').write_bytes(b'mine')
        list(t.make(ROWS[:1]).undo(real=True))
        rmtree(t.root / 'shows/x')

        with t.subTest('a file in place of the folder stops the run'):
            line = (
                'new folder is a file: shows/x; move the file away, then run '
                'the command again'
            )
            (t.root / 'shows/x').write_bytes(b'file')
            before = snapshot(t.base)

            dry, _ = t.dry_undo(ROWS[:1])
            ret = t.lines_and_stop(t.make(ROWS[:1]).undo(real=True))

            t.assertEqual(ret, ([], line))
            t.assertEqual(snapshot(t.base), before)
            t.assertEqual(dry, [line, 'remove new folder: shows'])

        with t.subTest('a missing folder counts as reversed'):
            (t.root / 'shows/x').unlink()

            dry = t.dry_undo(ROWS[:1])
            real = t.lines_and_stop(t.make(ROWS[:1]).undo(real=True))

            gone = 'new folder missing, counts as reversed: shows/x'
            t.assertEqual(real, ([gone, 'remove new folder: shows'], ''))
            t.assertEqual(dry, real)
            t.assertEqual(tree(t.root), drive)

        with t.subTest('the next run has no step left'):
            ret = list(t.make(ROWS[:1]).undo(real=True))

            t.assertEqual(ret, [])

    def test_undo_new_file_folder_missing(t) -> None:
        # Each sub-test starts from the drive that the one before left.
        rows = [Row('create', '', 'shows/x/INFO.yaml', '')]
        drive = tree(t.root)
        list(t.make(rows).apply(real=True))
        (t.root / 'shows/x').rename(t.root / 'shows/y')

        with t.subTest('stops before a change of the drive and the journal'):
            line = (
                'new file missing with its folder: shows/x/INFO.yaml; put the '
                'folder back, or make it again, then run the command again'
            )
            before = snapshot(t.base)

            dry = t.dry_undo(rows)
            real = t.lines_and_stop(t.make(rows).undo(real=True))

            t.assertEqual(dry, ([], line))
            t.assertEqual(real, ([], line))
            t.assertEqual(snapshot(t.base), before)

        with t.subTest('the same command goes on when the folder is back'):
            (t.root / 'shows/y').rename(t.root / 'shows/x')

            ret = t.lines_and_stop(t.make(rows).undo(real=True))

            lines = [
                'remove new file: shows/x/INFO.yaml',
                'remove new folder: shows/x',
                'remove new folder: shows',
            ]
            t.assertEqual(ret, (lines, ''))
            t.assertEqual(tree(t.root), drive)

    def test_undo_new_folder_made_again(t) -> None:
        # The later `mkdir` lines let undo reverse the folder before the file.
        create = Row('create', '', 'shows/x/INFO.yaml', '')
        drive = tree(t.root)
        list(t.make([create]).apply(real=True))
        rmtree(t.root / 'shows')
        with (
            patch.object(
                Journal,
                'record',
                autospec=True,
                side_effect=stop_before('start', create),
            ),
            t.assertRaises(PowerCut),
        ):
            list(t.make([create]).apply(real=True))

        dry = t.dry_undo([create])
        real = t.lines_and_stop(t.make([create]).undo(real=True))
        again = t.lines_and_stop(t.make([create]).undo(real=True))

        lines = [
            'remove new folder: shows/x',
            'remove new folder: shows',
            'changed since the run, kept: shows/x/INFO.yaml',
        ]
        t.assertEqual(dry, (lines, ''))
        t.assertEqual(real, (lines, ''))
        t.assertEqual(again, (lines[2:], ''))
        t.assertEqual(tree(t.root), drive)

    def test_check_start_empty_root(t) -> None:
        # Each sub-test starts from the drive that the one before left.
        rmtree(t.root)
        t.root.mkdir()

        with t.subTest('stops at a root folder without an entry'):
            line = (
                f'root folder is empty: {t.root}; connect the drive, then run '
                'the command again'
            )

            with t.assertRaises(RunStopped) as caught:
                t.make(ROWS).check_start()

            t.assertEqual(str(caught.exception), line)

        with t.subTest('passes a root folder that holds 1 entry'):
            (t.root / 'P').mkdir()

            ret = t.make(ROWS).check_start()

            t.assertIsNone(ret)

    def test_check_start_preview_link(t) -> None:
        create = Row('create', '', 'shows/x/INFO.yaml', '')
        line = 'preview path leaves the preview folder: shows/x/INFO.yaml'
        for name, stopped in (
            ('stops at a done create row', False),
            ('stops at a create row without its done entry', True),
        ):
            with t.subTest(name):
                t.reset()
                if stopped:
                    t.stop('apply', 'done', create)
                else:
                    list(t.make(ROWS).apply(real=True))
                preview = t.paths['preview'] / 'shows/x/INFO.yaml'
                outside = t.base / 'outside.yaml'
                outside.write_bytes(preview.read_bytes())
                preview.unlink()
                preview.symlink_to(outside)
                before = snapshot(t.base)

                with t.assertRaises(RunStopped) as caught:
                    t.make(ROWS).check_start()

                t.assertEqual(str(caught.exception), line)
                t.assertEqual(snapshot(t.base), before)

    def test_check_start_linked_preview_folder(t) -> None:
        list(t.make(ROWS).apply(real=True))
        preview = t.paths['preview']
        beside = t.base / 'beside'
        preview.rename(beside)
        preview.symlink_to(beside)
        before = snapshot(t.base)

        with t.assertRaises(RunStopped) as caught:
            t.make(ROWS).check_start()

        t.assertEqual(
            str(caught.exception),
            f'preview folder of the plan is a link: {preview}; '
            'make it a folder with the files of the plan',
        )
        t.assertEqual(snapshot(t.base), before)

    def test_undo_link_swap(t) -> None:
        for name, target in (
            ('a link to a folder outside the root', 'outside'),
            ('a link to a folder inside the root', 'root/inside'),
        ):
            with t.subTest(name):
                t.reset()
                list(t.drive_run.apply(real=True))
                behind = t.base / target
                old_folder = Row('rmdir', 'Old', '', '')
                swap = swap_after(
                    'undone', old_folder, t.root / 'shows/x', behind
                )

                with (
                    patch.object(
                        Journal, 'record', autospec=True, side_effect=swap
                    ),
                    t.assertRaises(RunStopped) as caught,
                ):
                    list(t.make(ROWS).undo(real=True))

                t.assertEqual(str(caught.exception), folder_link('shows/x'))
                t.assertEqual(
                    tree(behind),
                    ['INFO.yaml', 'x.s01e01.en.srt', 'x.s01e01.mkv'],
                )
                t.assertTrue((t.root / 'Old').is_dir())

    def test_undo_folder_swap(t) -> None:
        (t.root / 'shows/x').mkdir(parents=True)
        with t.subTest('a move back refuses a link'):
            list(t.make(ROWS[:1]).apply(real=True))

            with t.assertRaises(DriveRefusal) as caught:
                t.swap_folder('undo', 'undo', ROWS[0], 'shows/x')

            t.assertEqual(str(caught.exception), folder_link('shows/x'))
            t.assertEqual(tree(t.base / 'outside'), ['x.s01e01.mkv'])
            t.assertFalse((t.root / 'Old/a.mkv').exists())

        with t.subTest('the removal of a new file refuses a link'):
            t.reset()
            (t.root / 'shows/x').mkdir(parents=True)
            list(t.make([ROWS[4]]).apply(real=True))

            with t.assertRaises(DriveRefusal) as caught:
                t.swap_folder('undo', 'undo', ROWS[4], 'shows/x')

            t.assertEqual(str(caught.exception), folder_link('shows/x'))
            t.assertEqual(tree(t.base / 'outside'), ['INFO.yaml'])

    def test_undo_folder_step_swap(t) -> None:
        for name, step, plan, folder, held in (
            ('an old folder', Row('rmdir', 'Full/Empty', '', ''), None,
             'Full', ['k']),
            ('a new folder', Row('mkdir', '', 'shows/x', ''), ROWS[0],
             'shows', ['x/']),
        ):  # fmt: skip
            with t.subTest(name):
                t.reset()
                (t.root / 'Full/Empty').mkdir()
                list(t.make([plan or step]).apply(real=True))

                with t.assertRaises(DriveRefusal) as caught:
                    t.swap_folder('undo', 'undo', step, folder, plan)

                t.assertEqual(str(caught.exception), folder_link(folder))
                t.assertEqual(tree(t.base / 'outside'), held)

    def test_undo_old_folder_swap(t) -> None:
        move = ROWS[0]
        list(t.make([move]).apply(real=True))

        with t.assertRaises(DriveRefusal) as caught:
            t.swap_folder('undo', 'undo', move, 'Old')

        t.assertEqual(str(caught.exception), folder_link('Old'))
        t.assertEqual(tree(t.base / 'outside'), ['a.srt', 'junk.nfo'])
        t.assertTrue((t.root / 'shows/x/x.s01e01.mkv').is_file())
        journal = t.paths['journal'].read_text()
        t.assertTrue(journal.endswith(entry_line('undo', move)))

    def test_undo_dry_run(t) -> None:
        moved = t.root / 'shows/x/x.s01e01.mkv'
        folders = ['remove new folder: shows/x', 'remove new folder: shows']
        for name, change, expected in (
            ('a clean dry run lists each reversal', lambda: None,
             (['move back: shows/x/x.s01e01.mkv -> Old/a.mkv', *folders],
              '')),
            ('a moved file is missing at its new path', moved.unlink,
             ([('new path missing, put the file of Old/a.mkv back there: '
                'shows/x/x.s01e01.mkv'), *folders],
              'dry run found 1 problem, nothing changed')),
            ('a file is at an old path',
             lambda: (t.root / 'Old/a.mkv').write_bytes(b'planted'),
             (['old path exists: Old/a.mkv', *folders],
              'dry run found 1 problem, nothing changed')),
            ('a moved file has another size',
             lambda: moved.write_bytes(b'aaaaa'),
             ([('new path has another size, put the listed file back '
                'there: shows/x/x.s01e01.mkv'), *folders],
              'dry run found 1 problem, nothing changed')),
        ):  # fmt: skip
            with t.subTest(name):
                t.reset()
                list(t.make(ROWS[:1]).apply(real=True))
                change()
                before = snapshot(t.base)

                ret = t.dry_undo(ROWS[:1])

                t.assertEqual(ret, expected)
                t.assertEqual(snapshot(t.base), before)

        with t.subTest('a replacement gives no problem at the path it fills'):
            t.reset()
            rows = replacement_drive(t.root)
            t.sizes = REPLACEMENT_SIZES
            list(t.make(rows).apply(real=True))

            ret = t.dry_undo(rows)

            t.assertEqual(
                ret,
                (
                    [
                        'make folder: New',
                        'remove new file: shows/x/INFO.yaml',
                        'move back: shows/x/x.s01e01.mkv -> New/x.s01e01.mkv',
                        (
                            'move back: _removed/shows/x/x.s01e01.mkv -> '
                            'shows/x/x.s01e01.mkv'
                        ),
                        (
                            'move back: _removed/shows/x/INFO.yaml -> '
                            'shows/x/INFO.yaml'
                        ),
                        'remove new folder: _removed/shows/x',
                        'remove new folder: _removed/shows',
                        'remove new folder: _removed',
                    ],
                    '',
                ),
            )

    def test_undo_dry_run_scratch_file(t) -> None:
        row = Row('create', '', 'shows/x/INFO.yaml', '')
        partial = t.root / 'shows/x/.INFO.yaml.video-library-partial'
        before = tree(t.root)
        t.stop('apply', 'start', row)
        with t.paths['journal'].open('a') as journal:
            journal.write(entry_line('start', row))
        partial.write_bytes(b'fil')

        dry = t.dry_undo(ROWS)
        real = t.lines_and_stop(t.make(ROWS).undo(real=True))

        t.assertEqual(
            real[0][-2:],
            ['remove new folder: shows/x', 'remove new folder: shows'],
        )
        t.assertEqual(tree(t.root), before)
        t.assertEqual(dry, real)

    def test_undo(t) -> None:
        list(t.drive_run.apply(real=True))
        list(t.drive_run.delete())

        ret = list(t.drive_run.undo(real=True))

        t.assertEqual(ret[0], 'delete has no undo: Bad/bad.mkv')
        t.assertIn('move back: shows/x/x.s01e01.mkv -> Old/a.mkv', ret)
        t.assertEqual(
            tree(t.root),
            [
                'Bad/',
                'Full/',
                'Full/k',
                'Old/',
                'Old/a.mkv',
                'Old/a.srt',
                'Old/junk.nfo',
            ],
        )

    def test_undo_folders(t) -> None:
        before = tree(t.root)
        list(t.drive_run.apply(real=True))

        with t.subTest('the journal records each folder that apply makes'):
            journal = t.paths['journal'].read_text().splitlines()
            ret = [line for line in journal if '\tmkdir\t' in line]
            t.assertEqual(
                ret,
                [
                    'start\tmkdir\t\tshows',
                    'done\tmkdir\t\tshows',
                    'start\tmkdir\t\tshows/x',
                    'done\tmkdir\t\tshows/x',
                    'start\tmkdir\t\t_removed',
                    'done\tmkdir\t\t_removed',
                    'start\tmkdir\t\t_removed/Old',
                    'done\tmkdir\t\t_removed/Old',
                ],
            )

        with t.subTest('undo keeps a made folder that is not empty'):
            (t.root / 'shows/x/notes.txt').write_bytes(b'mine')
            ret = list(t.make(ROWS).undo(real=True))
            t.assertIn('not empty, kept: shows/x', ret)
            t.assertIn('not empty, kept: shows', ret)
            t.assertIn('remove new folder: _removed/Old', ret)
            t.assertEqual(
                tree(t.root),
                [*before, 'shows/', 'shows/x/', 'shows/x/notes.txt'],
            )

        with t.subTest('undo removes the made folders once they are empty'):
            (t.root / 'shows/x/notes.txt').unlink()
            ret = list(t.make(ROWS).undo(real=True))
            t.assertEqual(
                ret,
                ['remove new folder: shows/x', 'remove new folder: shows'],
            )
            t.assertEqual(tree(t.root), before)

    @patch(
        'video_library.journal.read_regular',
        autospec=True,
        side_effect=read_regular,
    )
    def test_journal_read_once(t, read: MagicMock) -> None:
        # Each command needs the drive as the command before it leaves it.
        for name, command in (
            ('dry apply', lambda run: list(run.apply(real=False))),
            ('apply', lambda run: list(run.apply(real=True))),
            ('verify', lambda run: run.verify_problems),
            ('delete', lambda run: list(run.delete())),
            ('dry undo', lambda run: list(run.undo(real=False))),
            ('undo', lambda run: list(run.undo(real=True))),
        ):
            with t.subTest(name):
                read.reset_mock()

                command(t.make(ROWS))

                t.assertEqual(read.call_count, 1)

        with t.subTest('dry apply of a replaced file'):
            t.reset()
            rows = replacement_drive(t.root)
            t.sizes = REPLACEMENT_SIZES
            read.reset_mock()

            ret = t.dry_apply(rows)

            t.assertEqual(ret[1], '')
            t.assertEqual(read.call_count, 1)

    def test_journal_malformed(t) -> None:
        commands = {
            'apply': lambda: list(t.drive_run.apply(real=True)),
            'undo': lambda: list(t.drive_run.undo(real=True)),
            'delete': lambda: list(t.drive_run.delete()),
            'verify': lambda: t.drive_run.verify_problems,
            'preflight': lambda: t.drive_run.failures,
        }
        for data, message in (
            (b'start\tmove\tOld/a.mkv\tshows/x/x.s01e01.mkv\ndone\tmo',
             "journal line 2 has no line end: 'done\\tmo'"),
            (b'done\tmove\tOld/a.mkv\n',
             "journal line 1 is malformed: 'done\\tmove\\tOld/a.mkv'"),
            (b'made\tmove\tOld/a.mkv\tshows/x/x.s01e01.mkv\n',
             ("journal line 1 is malformed: "
              "'made\\tmove\\tOld/a.mkv\\tshows/x/x.s01e01.mkv'")),
            (b'done\tmove\tOld/\xff.mkv\tx.mkv\n',
             ("journal line 1 is malformed: "
              "'done\\tmove\\tOld/\ufffd.mkv\\tx.mkv'")),
        ):  # fmt: skip
            for name, command in commands.items():
                with t.subTest(name, journal=data):
                    t.paths['journal'].write_bytes(data)
                    before = tree(t.root)

                    with t.assertRaises(JournalError) as caught:
                        command()

                    t.assertEqual(
                        str(caught.exception),
                        f'{message}; journal {t.paths["journal"]}',
                    )
                    t.assertEqual(t.paths['journal'].read_bytes(), data)
                    t.assertEqual(tree(t.root), before)

    def test_journal_foreign_entry(t) -> None:
        commands = {
            'apply': lambda: list(t.drive_run.apply(real=True)),
            'undo': lambda: list(t.drive_run.undo(real=True)),
            'undo dry run': lambda: list(t.drive_run.undo(real=False)),
            'verify': lambda: t.drive_run.verify_problems,
        }
        (t.root / 'in.txt').write_bytes(b'i')
        (t.root / 'shows/x').mkdir(parents=True)
        (t.root / 'shows/x/x.mkv').write_bytes(b'x')
        (t.root / 'other').mkdir()
        foreign = {
            'done\tmove\t../outside.txt\tin.txt\n':
                'move ../outside.txt in.txt',
            'done\tmove\tOld/x.mkv\tshows/x/x.mkv\n':
                'move Old/x.mkv shows/x/x.mkv',
            'done\tmkdir\t\tother\n': 'mkdir other',
        }  # fmt: skip
        for line, step in foreign.items():
            for name, command in commands.items():
                with t.subTest(name, line=line):
                    t.paths['journal'].write_text(line)
                    t.drive_run = t.make(ROWS)
                    before = tree(t.root)

                    with t.assertRaises(RunStopped) as caught:
                        command()

                    t.assertEqual(
                        str(caught.exception),
                        f'journal line 1 matches no row of the plan: {step}; '
                        f'journal {t.paths["journal"]}',
                    )
                    t.assertEqual(tree(t.root), before)
                    t.assertFalse((t.base / 'outside.txt').exists())
                    t.assertEqual(t.paths['journal'].read_text(), line)

        with t.subTest('preflight lists each foreign line'):
            t.paths['journal'].write_text(''.join(foreign))
            ret = t.make(ROWS).failures
            for number, step in enumerate(foreign.values(), start=1):
                t.assertIn(
                    f'journal line {number} matches no row of the plan: '
                    f'{step}; journal {t.paths["journal"]}',
                    ret,
                )

        with t.subTest('undo refuses a journal on the drive'):
            journal = t.root / 'journal.tsv'
            t.paths['journal'] = journal
            run = t.make(ROWS)
            with t.assertRaises(RunStopped) as caught:
                list(run.undo(real=True))
            t.assertEqual(
                str(caught.exception), f'journal lies on the drive: {journal}'
            )

    def test_journal_changed(t) -> None:
        journal = t.paths['journal']
        deletes = [ROWS[3], Row('delete', 'Old/junk.nfo', '', '')]
        commands = {
            'apply': lambda: t.make(ROWS).apply(real=True),
            'undo': lambda: t.make(ROWS).undo(real=True),
            'delete': lambda: t.make(deletes).delete(),
        }
        for name, line in (
            ('apply', 'move: Old/a.mkv -> shows/x/x.s01e01.mkv'),
            ('undo', 'make folder: Old'),
            ('delete', 'deleted: Bad/bad.mkv'),
        ):
            with t.subTest(name):
                t.reset()
                if name == 'undo':
                    list(commands['apply']())
                changed, held = {}, []

                def change(changed: dict = changed, held: list = held) -> None:
                    held.append(journal.read_text())
                    with journal.open('a') as lines:
                        lines.write(entry_line('done', ROWS[1]))
                    changed.update(snapshot(t.base))

                with t.assertRaises(JournalError) as caught:
                    list(act_after(commands[name](), line, change))

                t.assertEqual(
                    str(caught.exception), journal_changed(journal, held[0])
                )
                t.assertEqual(snapshot(t.base), changed)

    def test_journal_changed_before_step(t) -> None:
        journal = t.paths['journal']
        changed, held = {}, []

        def change() -> None:
            held[:] = [journal.read_text()]
            with journal.open('a') as lines:
                lines.write(entry_line('done', ROWS[1]))
            changed.clear()
            changed.update(snapshot(t.base))

        for command, state, row in (
            ('apply', 'start', Row('mkdir', '', 'shows', '')),
            ('apply', 'start', ROWS[0]),
            ('apply', 'start', ROWS[4]),
            ('apply', 'start', ROWS[6]),
            ('undo', 'undo', ROWS[6]),
            ('undo', 'undo', ROWS[4]),
            ('undo', 'undo', ROWS[0]),
            ('undo', 'undo', Row('mkdir', '', 'shows/x', '')),
            ('delete', 'start', ROWS[3]),
        ):
            with t.subTest(command, row=row):
                t.reset()
                if command != 'apply':
                    list(t.drive_run.apply(real=True))
                options = {} if command == 'delete' else {'real': True}
                run = getattr(t.make(ROWS), command)(**options)
                stand_in = call_after(state, row, change)

                with (
                    patch.object(
                        Journal, 'record', autospec=True, side_effect=stand_in
                    ),
                    t.assertRaises(JournalError) as caught,
                ):
                    list(run)

                t.assertEqual(
                    str(caught.exception), journal_changed(journal, held[0])
                )
                t.assertEqual(snapshot(t.base), changed)

        with t.subTest('apply, at the rename of a new file'):
            t.reset()
            partial = t.root / 'shows/x/.INFO.yaml.video-library-partial'
            fsync = os.fsync

            def flush_then_change(descriptor: int) -> None:
                fsync(descriptor)
                if Path(f'/proc/self/fd/{descriptor}').resolve() == partial:
                    change()

            with (
                patch.object(
                    os, 'fsync', autospec=True, side_effect=flush_then_change
                ),
                t.assertRaises(JournalError) as caught,
            ):
                list(t.drive_run.apply(real=True))

            t.assertEqual(
                str(caught.exception), journal_changed(journal, held[0])
            )
            t.assertEqual(snapshot(t.base), changed)

        with t.subTest('undo, after the parent folder of a moved file'):
            t.reset()
            list(t.make(ROWS[:1]).apply(real=True))
            rmtree(t.root / 'Old')
            mkdir = os.mkdir

            def mkdir_then_change(*place: object, **options: object) -> None:
                mkdir(*place, **options)
                change()

            with (
                patch.object(
                    os, 'mkdir', autospec=True, side_effect=mkdir_then_change
                ),
                t.assertRaises(JournalError) as caught,
            ):
                list(t.make(ROWS[:1]).undo(real=True))

            t.assertEqual(
                str(caught.exception), journal_changed(journal, held[0])
            )
            t.assertEqual(snapshot(t.base), changed)

    def test_journal_unchanged(t) -> None:
        journal = t.paths['journal']

        def replace() -> None:
            copy = t.base / 'copy'
            copy.write_bytes(journal.read_bytes())
            copy.rename(journal)

        def tear() -> None:
            with journal.open('a') as file:
                file.write('start\tmo')

        for name, change, expected in (
            ('the file of the run', lambda: None, True),
            ('another file with the same lines', replace, False),
            ('a last line that is not complete', tear, False),
            ('no file', journal.unlink, False),
        ):
            with t.subTest(name):
                t.reset()
                list(t.drive_run.apply(real=True))
                change()

                t.assertIs(t.drive_run.journal_unchanged, expected)

    def test_journal_changed_by_second_run(t) -> None:
        before = snapshot(t.root)
        second_runs = [t.make(ROWS)]

        def run_second() -> None:
            while second_runs:
                list(second_runs.pop().apply(real=True))

        stand_in = call_after('start', ROWS[0], run_second)
        with (
            patch.object(
                Journal, 'record', autospec=True, side_effect=stand_in
            ),
            t.assertRaises(JournalError),
        ):
            list(t.make(ROWS).apply(real=True))

        list(t.make(ROWS).apply(real=True))
        list(t.make(ROWS).undo(real=True))

        t.assertEqual(snapshot(t.root), before)

    def test_journal_changed_before_resume(t) -> None:
        journal = t.paths['journal']
        started = entry_line('done', ROWS[2]) + entry_line('start', ROWS[4])
        removed = t.root / ROWS[2].new
        partial = t.root / 'shows/x/.INFO.yaml.video-library-partial'

        def add() -> None:
            journal.write_text(started + entry_line('done', ROWS[4]))

        def replace() -> None:
            copy = t.base / 'copy'
            copy.write_text(started * 3)
            copy.rename(journal)

        changed = journal_changed(journal, started)
        for name, change, line in (
            ('a line of another program', add, changed),
            ('a longer file', replace, changed),
            ('no file', journal.unlink, journal_missing(journal, started)),
        ):
            for command, options in (
                ('apply', {'real': True}),
                ('undo', {'real': True}),
                ('delete', {}),
            ):
                with t.subTest(command, change=name):
                    t.reset()
                    removed.parent.mkdir(parents=True)
                    (t.root / ROWS[2].old).rename(removed)
                    partial.parent.mkdir(parents=True)
                    partial.write_bytes(b'fil')
                    journal.write_text(started)
                    before = snapshot(t.root)

                    # The first read tests the journal, and the second one
                    # comes directly before the removal of the file.
                    with (
                        act_at_stat(partial.name, 2, change),
                        t.assertRaises(JournalError) as caught,
                    ):
                        list(getattr(t.drive_run, command)(**options))

                    t.assertEqual(str(caught.exception), line)
                    t.assertEqual(snapshot(t.root), before)

    def test_journal_link(t) -> None:
        create = ROWS[4]
        commands = {
            'preflight': lambda run: run.failures,
            'apply': lambda run: list(run.apply(real=True)),
            'undo': lambda run: list(run.undo(real=True)),
            'undo dry run': lambda run: list(run.undo(real=False)),
            'delete': lambda run: run.deletions,
            'verify': lambda run: run.verify_problems,
        }
        for name, command in commands.items():
            with t.subTest(name, step='a done step'):
                t.reset()
                list(t.make([create]).apply(real=True))
                (t.root / 'shows').rename(t.root / 'behind')
                (t.root / 'shows').symlink_to('behind')

                t.assert_journal_line(create, command, path_link('shows'))

            with t.subTest(name, step='a partly written file'):
                t.reset()
                (t.root / 'behind/x').mkdir(parents=True)
                partial = 'behind/x/.INFO.yaml.video-library-partial'
                (t.root / partial).write_bytes(b'fil')
                (t.root / 'shows').symlink_to('behind')
                t.paths['journal'].write_text(entry_line('start', create))

                t.assert_journal_line(create, command, folder_link('shows'))

    def assert_journal_line(
        t, row: Row, command: Callable[[DriveRun], list[str]], cause: str
    ) -> None:
        """Assert that a command on `row` names `cause` for line 1 of the
        journal, and changes nothing."""
        before = snapshot(t.base)
        try:
            line = command(t.make([row]))[0]
        except RunStopped as stop:
            line = str(stop)
        t.assertEqual(
            line, f'journal line 1: {cause}; journal {t.paths["journal"]}'
        )
        t.assertEqual(snapshot(t.base), before)

    def test_delete(t) -> None:
        rows = [*ROWS, Row('delete', 'Full/k', '', '')]

        list(t.drive_run.apply(real=True))

        with t.subTest('lists each delete row with its size on the drive'):
            ret = t.make(rows).deletions
            t.assertEqual(
                ret,
                ['delete: Bad/bad.mkv (3 bytes)', 'delete: Full/k (0 bytes)'],
            )
            t.assertEqual(t.make(rows).delete_failures, [])

        with t.subTest('flags each row that fails, and deletes nothing'):
            (t.root / 'Bad/bad.mkv').write_bytes(b'longer!!')
            failing = [
                *rows,
                Row('delete', 'Bad/gone.mkv', '', ''),
                Row('delete', 'Old/a.mkv', '', 'case'),
                Row('delete', '../outside.mkv', '', ''),
            ]
            run = t.make(failing)
            before = snapshot(t.base)

            with t.assertRaises(RunStopped) as caught:
                list(run.delete())

            t.assertEqual(
                run.deletions,
                [
                    'fails: size 8, listing says 3: Bad/bad.mkv',
                    'delete: Full/k (0 bytes)',
                    'fails: old path missing: Bad/gone.mkv',
                    (
                        'fails: row has an open ruling: Old/a.mkv; '
                        "ruling 'case' is open in the plan"
                    ),
                    (
                        'fails: path leaves the root: ../outside.mkv; a path '
                        'below the root, then run the command again'
                    ),
                ],
            )
            t.assertEqual(len(run.delete_failures), 4)
            t.assertEqual(
                str(caught.exception),
                'delete not started: 4 rows fail the check',
            )
            t.assertEqual(snapshot(t.base), before)

        with t.subTest('prints each deleted file when a later one fails'):
            (t.root / 'Bad/bad.mkv').write_bytes(b'bbb')
            (t.root / 'Full').chmod(0o555)
            t.addCleanup((t.root / 'Full').chmod, 0o755)
            lines = []

            with t.assertRaises(PermissionError):
                lines.extend(t.make(rows).delete())

            t.assertEqual(lines, ['deleted: Bad/bad.mkv'])
            t.assertFalse((t.root / 'Bad/bad.mkv').exists())
            t.assertTrue((t.root / 'Full/k').exists())

        with t.subTest('a rerun deletes the rest and counts the deleted'):
            (t.root / 'Full').chmod(0o755)
            deletions = t.make(rows).deletions
            ret = list(t.make(rows).delete())
            t.assertEqual(
                deletions,
                ['done before: Bad/bad.mkv', 'delete: Full/k (0 bytes)'],
            )
            t.assertEqual(ret, ['deleted: Full/k'])
            t.assertFalse((t.root / 'Full/k').exists())

        with t.subTest('refuses a journal on the drive'):
            t.reset()
            journal = t.root / 'journal.tsv'
            t.paths['journal'] = journal
            run = t.make(rows)
            before = snapshot(t.base)
            for command in (lambda: run.deletions, lambda: list(run.delete())):
                with t.assertRaises(RunStopped) as caught:
                    command()
                t.assertEqual(
                    str(caught.exception),
                    f'journal lies on the drive: {journal}',
                )
            t.assertEqual(snapshot(t.base), before)

    def test_delete_without_a_done_step(t) -> None:
        journal = t.paths['journal']
        stop = (
            f'journal shows no done step of the plan: {journal}; give the '
            'journal of the apply run, or run apply --real first'
        )

        def undo_all() -> None:
            list(t.make(ROWS).apply(real=True))
            list(t.make(ROWS).undo(real=True))

        for name, prepare in (
            ('a new journal', lambda: None),
            ('an empty journal', journal.touch),
            ('a journal whose steps are undone', undo_all),
        ):
            for member, command in (
                ('deletions', lambda run: run.deletions),
                ('delete', lambda run: list(run.delete())),
            ):
                with t.subTest(name, member=member):
                    t.reset()
                    prepare()
                    before = snapshot(t.base)

                    with t.assertRaises(RunStopped) as caught:
                        command(t.make(ROWS))

                    t.assertEqual(str(caught.exception), stop)
                    t.assertEqual(snapshot(t.base), before)

        for name, applied, planned in (
            ('passes after 1 done step', ROWS[2:3], ROWS),
            ('passes a plan of deletes alone', [], ROWS[3:4]),
        ):
            with t.subTest(name):
                t.reset()
                list(t.make(applied).apply(real=True))

                deletions = t.make(planned).deletions
                ret = list(t.make(planned).delete())

                t.assertEqual(deletions, ['delete: Bad/bad.mkv (3 bytes)'])
                t.assertEqual(ret, ['deleted: Bad/bad.mkv'])

    def test_delete_link_inside_root(t) -> None:
        (t.root / 'Linked').symlink_to('Old')
        t.sizes['Linked/a.mkv'] = 4
        run = t.make([Row('delete', 'Linked/a.mkv', '', '')])
        deletions = run.deletions

        with t.assertRaises(RunStopped) as caught:
            list(run.delete())

        t.assertEqual(deletions, [f'fails: {folder_link("Linked")}'])
        t.assertEqual(
            str(caught.exception), 'delete not started: 1 row fails the check'
        )
        t.assertEqual(tree(t.root / 'Old'), ['a.mkv', 'a.srt', 'junk.nfo'])

    def test_delete_folder_swap(t) -> None:
        with t.assertRaises(DriveRefusal) as caught:
            t.swap_folder('delete', 'start', ROWS[3], 'Bad')

        t.assertEqual(str(caught.exception), folder_link('Bad'))
        t.assertEqual(tree(t.base / 'outside'), ['bad.mkv'])

    def test_delete_step(t) -> None:
        row, path, held = ROWS[3], t.root / 'Bad/bad.mkv', t.base / 'held'
        journal = t.paths['journal']
        started, done = entry_line('start', row), entry_line('done', row)
        with t.subTest('the root stops a run before its first change'):
            before = snapshot(t.base)

            with failed_flush(t.root):
                ret = t.lines_and_stop(t.make([row]).delete())

            line = (
                'probe failed, nothing changed: the flush of the root folder '
                'fails: Invalid argument'
            )
            t.assertEqual(ret, ([], line))
            t.assertEqual(snapshot(t.base), before)

        with t.subTest('the folder of the file leaves its line open'):
            t.reset()

            with failed_flush(path.parent):
                ret = t.lines_and_stop(t.make([row]).delete())

            t.assertEqual(ret, ([], failed_step('Bad/bad.mkv')))
            t.assertEqual(journal.read_text(), started)

            # A second cycle, because a rerun must end the open line.
            again = t.lines_and_stop(t.make([row]).delete())
            t.assertEqual(again, ([], ''))
            t.assertEqual(journal.read_text(), started + done)

        with t.subTest('flushes the folder of a file without permissions'):
            t.reset()
            path.chmod(0)
            flushed: list[tuple[bool, str]] = []
            fsync = os.fsync

            def flush(descriptor: int) -> None:
                fsync(descriptor)
                folder = Path(f'/proc/self/fd/{descriptor}').resolve()
                if folder == path.parent:
                    flushed.append((path.exists(), journal.read_text()))

            with patch.object(os, 'fsync', autospec=True, side_effect=flush):
                ret = t.lines_and_stop(t.make([row]).delete())

            t.assertEqual(ret, (['deleted: Bad/bad.mkv'], ''))
            t.assertEqual(flushed, [(False, started)])

        with t.subTest('acts in the folder that it tested'):
            t.reset()

            def replace_folder() -> None:
                path.parent.rename(held)
                path.parent.mkdir()

            with act_at_open(path.name, replace_folder):
                ret = t.lines_and_stop(t.make([row]).delete())

            t.assertEqual(ret, (['deleted: Bad/bad.mkv'], ''))
            t.assertEqual((held.is_dir(), tree(held)), (True, []))

        with t.subTest('keeps another file that takes the name'):
            t.reset()

            def replace_file() -> None:
                path.rename(t.base / 'first')
                path.write_bytes(b'new')

            with act_at_open(path.name, replace_file):
                ret = t.lines_and_stop(t.make([row]).delete())

            t.assertEqual(ret, ([], changed_file('Bad/bad.mkv')))
            t.assertEqual(path.read_bytes(), b'new')
            t.assertEqual(journal.read_text(), started)

        with t.subTest('stops at a file that is gone after the start line'):
            t.reset()
            late = call_after('start', row, path.unlink)

            with patch.object(
                Journal, 'record', autospec=True, side_effect=late
            ):
                ret = t.lines_and_stop(t.make([row]).delete())

            t.assertEqual(ret, ([], 'old path missing: Bad/bad.mkv'))

    def test_delete_counts(t) -> None:
        rows = [
            Row('delete', 'Old/junk.nfo', '', ''),
            Row('delete', 'Bad/gone.mkv', '', ''),
        ]
        run = t.make(rows)

        # The list of a delete and its stop each print a count of 1.
        deletions = run.deletions
        t.assertEqual(
            deletions,
            [
                'delete: Old/junk.nfo (1 byte)',
                'fails: old path missing: Bad/gone.mkv',
            ],
        )

        with t.assertRaises(RunStopped) as caught:
            list(run.delete())
        t.assertEqual(
            str(caught.exception), 'delete not started: 1 row fails the check'
        )
        t.assertTrue((t.root / 'Old/junk.nfo').is_file())

    def test_delete_stop_before_mark(t) -> None:
        list(t.drive_run.apply(real=True))
        row = Row('delete', 'Bad/bad.mkv', '', '')
        stand_in = stop_before('done', row)
        with (
            patch.object(
                Journal, 'record', autospec=True, side_effect=stand_in
            ),
            t.assertRaises(PowerCut),
        ):
            list(t.make(ROWS).delete())

        deletions = t.make(ROWS).deletions
        ret = list(t.make(ROWS).delete())

        t.assertEqual(deletions, ['done before: Bad/bad.mkv'])
        t.assertEqual(ret, [])
        journal = t.paths['journal'].read_text()
        t.assertTrue(journal.endswith(entry_line('done', row)))

    def test_delete_missing_folder(t) -> None:
        row, folder, journal = ROWS[3], t.root / 'Bad', t.paths['journal']
        started = entry_line('start', row)
        for name, change in (
            ('no entry', lambda: None),
            ('a file', folder.touch),
        ):
            with t.subTest(at_the_folder=name):
                t.reset()
                rmtree(folder)
                change()
                journal.write_text(started)
                before = snapshot(t.base)

                deletions = t.make([row]).deletions
                stops = [
                    t.lines_and_stop(command)
                    for command in (
                        t.make([row]).delete(),
                        t.make([row]).apply(real=True),
                        t.make([row]).undo(real=True),
                    )
                ]

                t.assertEqual(deletions, [f'fails: {MISSING_WITH_FOLDER}'])
                t.assertEqual(
                    stops,
                    [
                        ([], 'delete not started: 1 row fails the check'),
                        ([], ''),
                        ([], ''),
                    ],
                )
                t.assertEqual(snapshot(t.base), before)

                # The way out of the line needs a second cycle.
                folder.unlink(missing_ok=True)
                folder.mkdir()
                again = t.lines_and_stop(t.make([row]).delete())
                t.assertEqual(again, ([], ''))
                t.assertEqual(
                    journal.read_text(), started + entry_line('done', row)
                )

    def test_resume_delete(t) -> None:
        row, path, journal = (
            ROWS[3],
            t.root / 'Bad/bad.mkv',
            t.paths['journal'],
        )
        started = entry_line('start', row)

        def move() -> None:
            path.parent.rename(t.base / 'aside')

        def link() -> None:
            move()
            path.parent.symlink_to(t.base / 'aside')

        def replace() -> None:
            move()
            path.parent.mkdir()
            path.write_bytes(b'bbb')

        for name, change, line in (
            ('no folder', move, MISSING_WITH_FOLDER),
            ('a link', link, folder_link('Bad')),
            ('a folder with the file', replace, changed_file('Bad/bad.mkv')),
        ):
            with t.subTest('writes no line', at_the_folder=name):
                t.reset()
                path.unlink()
                journal.write_text(started)

                # The first test comes with the flush of the root.
                with act_at_root_test(2, change):
                    ret = t.lines_and_stop(t.make([row]).delete())

                t.assertEqual(ret, ([], line))
                t.assertEqual(journal.read_text(), started)

        with t.subTest('flushes the folder before the line'):
            t.reset()
            path.unlink()
            journal.write_text(started)

            with failed_flush(path.parent):
                ret = t.lines_and_stop(t.make([row]).delete())

            t.assertEqual(ret, ([], failed_step('Bad/bad.mkv')))
            t.assertEqual(journal.read_text(), started)

    def test_resume_filled_path(t) -> None:
        def move(folder: Path) -> None:
            folder.rename(t.base / 'aside')

        def empty(folder: Path) -> None:
            move(folder)
            folder.mkdir()

        for name, command, state, row, path in (
            ('a move', 'apply', 'done', ROWS[0], ROWS[0].new),
            ('a new file', 'apply', 'done', ROWS[4], ROWS[4].new),
            ('a move back', 'undo', 'undone', ROWS[0], ROWS[0].old),
        ):
            for at_the_folder, change in (
                ('no entry', move),
                ('an empty folder', empty),
            ):
                with t.subTest(
                    'writes no line', step=name, at_the_folder=at_the_folder
                ):
                    t.reset()
                    if command == 'undo':
                        list(t.drive_run.apply(real=True))
                    t.stop(command, state, row)
                    started = t.paths['journal'].read_text()
                    run = getattr(t.make(ROWS), command)(real=True)
                    late = partial(change, (t.root / path).parent)

                    # The first test comes with the probe.
                    with act_at_root_test(2, late):
                        ret = t.lines_and_stop(run)

                    t.assertEqual(ret, ([], changed_file(path)))
                    t.assertEqual(t.paths['journal'].read_text(), started)

    def test_delete_refilled(t) -> None:
        list(t.drive_run.apply(real=True))
        # A file of the listed size takes the path of a done delete, as a
        # later move of the plan can.
        list(t.make(ROWS).delete())
        refill = t.root / 'Bad/bad.mkv'
        refill.write_bytes(b'new')

        deletions = t.make(ROWS).deletions
        ret = list(t.make(ROWS).delete())

        t.assertEqual(deletions, ['done before: Bad/bad.mkv'])
        t.assertEqual(ret, [])
        t.assertEqual(refill.read_bytes(), b'new')

    def test_delete_changed_file(t) -> None:
        list(t.drive_run.apply(real=True))
        # The file grows after the check of all rows, between two deletes.
        deletes = t.make([*ROWS, Row('delete', 'Full/k', '', '')]).delete()
        next(deletes)
        (t.root / 'Full/k').write_bytes(b'grown')

        with t.assertRaises(RunStopped) as caught:
            next(deletes)

        t.assertEqual(str(caught.exception), 'size 5, listing says 0: Full/k')
        t.assertEqual((t.root / 'Full/k').read_bytes(), b'grown')

    def test_delete_keep(t) -> None:
        list(t.drive_run.apply(real=True))
        run = t.make([*ROWS, KEEP])

        deletions = run.deletions
        ret = list(run.delete())

        t.assertEqual(deletions, ['delete: Bad/bad.mkv (3 bytes)'])
        t.assertEqual(ret, ['deleted: Bad/bad.mkv'])

    def test_verify_problems(t) -> None:
        list(t.drive_run.apply(real=True))

        with t.subTest('finds none after a real run'):
            ret = t.drive_run.verify_problems
            t.assertEqual(ret, [])

        with t.subTest('finds a missing new path'):
            (t.root / 'shows/x/x.s01e01.en.srt').unlink()
            ret = t.drive_run.verify_problems
            t.assertEqual(ret, ['new path missing: shows/x/x.s01e01.en.srt'])

        with t.subTest('finds a new path of another size'):
            (t.root / 'shows/x/x.s01e01.mkv').write_bytes(b'aaaaa')

            ret = t.drive_run.verify_problems

            t.assertIn(
                'new path has another size: shows/x/x.s01e01.mkv; size 5 on '
                'the drive, listing says 4 for Old/a.mkv',
                ret,
            )

        with t.subTest('finds an old path that is still there'):
            (t.root / 'Old').mkdir()
            (t.root / 'Old/a.mkv').write_bytes(b'aaaa')
            ret = t.drive_run.verify_problems
            t.assertEqual(
                ret,
                [
                    (
                        'new path has another size: shows/x/x.s01e01.mkv; '
                        'size 5 on the drive, listing says 4 for Old/a.mkv'
                    ),
                    'old path still there: Old/a.mkv',
                    'new path missing: shows/x/x.s01e01.en.srt',
                    'old path still there: Old',
                ],
            )

        with t.subTest('names the preview file size of a created file'):
            (t.root / 'shows/x/INFO.yaml').write_text('files: []\n')

            ret = t.drive_run.verify_problems

            t.assertIn(
                'new path has another size: shows/x/INFO.yaml; size 10 on '
                'the drive, preview file has size 7',
                ret,
            )

        with t.subTest('names an old path that the listing does not hold'):
            del t.sizes['Old/a.mkv']

            ret = t.make(ROWS).verify_problems

            t.assertIn(
                'new path has another size: shows/x/x.s01e01.mkv; size 5 on '
                'the drive, listing does not hold the path: Old/a.mkv',
                ret,
            )

        preview = t.paths['preview'] / 'shows/x/INFO.yaml'
        for name, change, line in (
            ('stops at a preview file without read permission',
             lambda: preview.chmod(0),
             f"[Errno 13] Permission denied: '{preview}'"),
            ('stops at a folder in place of a preview file',
             lambda: (preview.unlink(), preview.mkdir()),
             (f'bad preview file {preview}: not a regular file; '
              'a regular file')),
        ):  # fmt: skip
            with t.subTest(name):
                change()

                with t.assertRaises((RunStopped, OSError)) as caught:
                    _ = t.make(ROWS).verify_problems

                t.assertEqual(str(caught.exception), line)

    def test_done_count(t) -> None:
        list(t.drive_run.apply(real=True))

        with t.subTest('counts the done rows, without made folders'):
            ret = t.drive_run.done_count
            t.assertEqual(ret, 5)

        with t.subTest('counts no row that undo reversed'):
            list(t.make(ROWS).undo(real=True))
            ret = t.make(ROWS).done_count
            t.assertEqual(ret, 0)

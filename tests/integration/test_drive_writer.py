import os
from contextlib import AbstractContextManager
from ctypes import set_errno
from errno import EEXIST
from os.path import samestat
from pathlib import Path
from shutil import rmtree
from stat import S_ISDIR
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tests.integration.test_apply import (
    before_rename,
    reject_flag,
    renames_by,
    replace_target,
)
from video_library.drive import Drive, DriveRefusal
from video_library.drive_writer import DriveWriter
from video_library.journal import Journal, JournalError
from video_library.steps import (
    CreateFile,
    MakeFolder,
    MoveFile,
    PreviewFile,
    RemoveFolder,
    Row,
    RunStopped,
)


class DriveWriterTests(TestCase):
    """Integration tests for video_library.drive_writer.DriveWriter."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)
        t.root = t.base / 'root'
        t.root.mkdir()
        drive = t.enterContext(Drive(t.root))
        t.writer = DriveWriter(drive, Journal(t.base / 'journal'))

    def journal_lines(t) -> list[str]:
        """Return the lines of the journal."""
        return (t.base / 'journal').read_text().splitlines()

    def test_take_move(t) -> None:
        old, new = t.root / 'old/a.mkv', t.root / 'new/b.mkv'
        move = MoveFile('old/a.mkv', 'new/b.mkv', 4)
        words = 'move\told/a.mkv\tnew/b.mkv'
        for folder in (old.parent, new.parent):
            folder.mkdir()
        old.write_bytes(b'data')
        with t.subTest('flushes the new folder, then the old one'):
            flushed: list[tuple[os.stat_result, int]] = []
            fsync = os.fsync

            def flush(descriptor: int) -> None:
                fsync(descriptor)
                status = os.fstat(descriptor)
                if S_ISDIR(status.st_mode) and new.exists():
                    flushed.append((status, len(t.journal_lines())))

            with patch.object(os, 'fsync', autospec=True, side_effect=flush):
                ret = t.writer.take(move)

            t.assertIsNone(ret)
            t.assertEqual(new.read_bytes(), b'data')
            t.assertFalse(old.exists())
            t.assertEqual(
                t.journal_lines(), [f'start\t{words}', f'done\t{words}']
            )
            for folder, (status, lines) in zip(
                (new.parent, old.parent), flushed, strict=True
            ):
                t.assertTrue(samestat(folder.stat(), status))
                t.assertEqual(lines, 1)

        with t.subTest('moves the file back'):
            ret = t.writer.take(move.reversal)

            t.assertIsNone(ret)
            t.assertEqual(old.read_bytes(), b'data')
            t.assertEqual(
                t.journal_lines()[2:], [f'undo\t{words}', f'undone\t{words}']
            )

        with t.subTest('acts in the folder that it tested'):
            held = t.base / 'held'

            def replace(_: Path, target: Path) -> None:
                if target == new:
                    new.parent.rename(held)
                    new.parent.mkdir()

            with before_rename(replace):
                t.writer.take(move)

            t.assertEqual(os.listdir(held), ['b.mkv'])
            t.assertEqual(os.listdir(new.parent), [])

    def test_take_new_file(t) -> None:
        new = t.root / 'a/x.yaml'
        scratch = new.with_name('.x.yaml.video-library-partial')
        preview = t.base / 'preview/a/x.yaml'
        preview.parent.mkdir(parents=True)
        preview.write_bytes(b'data')
        step = CreateFile(
            'a/x.yaml', PreviewFile(t.base / 'preview', 'a/x.yaml')
        )
        words = 'create\t\ta/x.yaml'
        new.parent.mkdir()
        fsync = os.fsync
        with t.subTest('flushes the file, then its folder'):
            flushed: list[tuple[Path, int]] = []

            def flush(descriptor: int) -> None:
                fsync(descriptor)
                path = Path(f'/proc/self/fd/{descriptor}').resolve()
                if path.is_relative_to(new.parent):
                    flushed.append((path, len(t.journal_lines())))

            with patch.object(os, 'fsync', autospec=True, side_effect=flush):
                ret = t.writer.take(step)

            t.assertIsNone(ret)
            t.assertEqual(new.read_bytes(), b'data')
            t.assertEqual(os.listdir(new.parent), ['x.yaml'])
            t.assertEqual(flushed, [(scratch, 1), (new.parent, 1)])
            t.assertEqual(
                t.journal_lines(), [f'start\t{words}', f'done\t{words}']
            )

        with t.subTest('acts in the folder that it tested'):
            new.unlink(missing_ok=True)
            held = t.base / 'held'

            def flush_then_replace(descriptor: int) -> None:
                fsync(descriptor)
                path = Path(f'/proc/self/fd/{descriptor}').resolve()
                if path == scratch:
                    new.parent.rename(held)
                    new.parent.mkdir()

            with patch.object(
                os, 'fsync', autospec=True, side_effect=flush_then_replace
            ):
                t.writer.take(step)

            t.assertEqual(os.listdir(held), ['x.yaml'])
            t.assertEqual(os.listdir(new.parent), [])

    def test_take_new_file_removal(t) -> None:
        new, held = t.root / 'a/x.yaml', t.base / 'held'
        preview = t.base / 'preview/a/x.yaml'
        preview.parent.mkdir(parents=True)
        preview.write_bytes(b'data')
        make = CreateFile(
            'a/x.yaml', PreviewFile(t.base / 'preview', 'a/x.yaml')
        )
        words = 'create\t\ta/x.yaml'
        new.parent.mkdir()
        with t.subTest('flushes the folder of the file'):
            t.writer.take(make)
            flushed: list[tuple[bool, int]] = []
            fsync = os.fsync

            def flush(descriptor: int) -> None:
                fsync(descriptor)
                path = Path(f'/proc/self/fd/{descriptor}').resolve()
                if path == new.parent:
                    flushed.append((new.exists(), len(t.journal_lines())))

            with patch.object(os, 'fsync', autospec=True, side_effect=flush):
                ret = t.writer.take(make.reversal)

            t.assertIsNone(ret)
            t.assertEqual(os.listdir(new.parent), [])
            t.assertEqual(flushed, [(False, 3)])
            t.assertEqual(
                t.journal_lines()[2:], [f'undo\t{words}', f'undone\t{words}']
            )

        with t.subTest('acts in the folder that it tested'):
            new.write_bytes(b'data')

            with replaced_before('unlink', new.parent, held):
                t.writer.take(make.reversal)

            t.assertEqual(os.listdir(held), [])
            t.assertEqual(os.listdir(new.parent), [])

        with t.subTest('keeps another file that takes the name'):
            new.write_bytes(b'data')
            os_open = os.open

            def open_then_replace(path: object, *facts: int, **options: int):
                file = os_open(path, *facts, **options)
                if path == new.name and facts[0] & os.O_PATH:
                    new.rename(t.base / 'first')
                    new.write_bytes(b'data')
                return file

            with (
                patch.object(
                    os, 'open', autospec=True, side_effect=open_then_replace
                ),
                t.assertRaises(RunStopped) as caught,
            ):
                t.writer.take(make.reversal)

            t.assertEqual(
                str(caught.exception),
                'file changed during its step: a/x.yaml; stop each other '
                'program that writes to the drive, then run the command '
                'again',
            )
            t.assertEqual(new.read_bytes(), b'data')

    def test_take_folder_steps(t) -> None:
        parent, held = t.root / 'a', t.base / 'held'
        make, remove = MakeFolder('a/b'), RemoveFolder('a/b')
        for name, step, before, after in (
            ('makes a new folder', make, [], ['b']),
            ('removes a new folder', make.reversal, ['b'], []),
            ('removes an old folder', remove, ['b'], []),
            ('makes an old folder again', remove.reversal, [], ['b']),
        ):
            with t.subTest(f'{name} in the folder that it tested'):
                rmtree(held, ignore_errors=True)
                rmtree(parent, ignore_errors=True)
                parent.mkdir()
                for folder in before:
                    (parent / folder).mkdir()
                act = 'mkdir' if after else 'rmdir'

                with replaced_before(act, parent, held):
                    ret = t.writer.take(step)

                t.assertIsNone(ret)
                t.assertEqual(os.listdir(held), after)
                t.assertEqual(os.listdir(parent), [])

    def test_take_missing_folders(t) -> None:
        moved = t.root / 'new/b.mkv'
        moved.parent.mkdir()
        moved.write_bytes(b'data')
        row = Row('move', 'old/x/y/a.mkv', 'new/b.mkv', '')
        back = MoveFile(row.new, row.old, 4, undoes=row)
        flushed: list[str] = []
        fsync = os.fsync

        def flush(descriptor: int) -> None:
            fsync(descriptor)
            path = Path(f'/proc/self/fd/{descriptor}').resolve()
            if path.is_relative_to(t.root) and (t.root / 'old').exists():
                flushed.append(str(path.relative_to(t.root)))

        with patch.object(os, 'fsync', autospec=True, side_effect=flush):
            ret = t.writer.take(back)

        t.assertIsNone(ret)
        t.assertEqual((t.root / row.old).read_bytes(), b'data')
        t.assertEqual(flushed, ['.', 'old', 'old/x', 'old/x/y', 'new'])
        t.assertEqual(len(t.journal_lines()), 2)

    def test_prove(t) -> None:
        with t.subTest('leaves the root as it was'):
            renames = []
            with before_rename(lambda *paths: renames.append(paths)):
                ret = t.writer.prove()

            t.assertIsNone(ret)
            [(first, second)] = renames
            t.assertNotEqual(first, second)
            t.assertEqual({first.parent, second.parent}, {t.root})
            t.assertEqual(os.listdir(t.root), [])

        with t.subTest('renames 2 names in the open root'):
            folders, names = [], []

            def stand_in(
                old_folder: int, old: bytes, new_folder: int, new: bytes,
                flags: int,
            ) -> int:  # fmt: skip
                folders.extend((os.fstat(old_folder), os.fstat(new_folder)))
                names.extend((old, new))
                return reject_flag()

            with renames_by(stand_in), t.assertRaises(RunStopped):
                t.writer.prove()

            status = os.stat(t.root)
            t.assertTrue(all(samestat(status, held) for held in folders))
            t.assertEqual([os.path.basename(name) for name in names], names)

        for renameat2, cause in (
            (replace_target, 'the rename replaces an existing file'),
            (reject_flag, 'the rename fails: Invalid argument'),
        ):
            with t.subTest('stops', cause=cause):
                with (
                    renames_by(renameat2),
                    t.assertRaises(RunStopped) as caught,
                ):
                    t.writer.prove()

                t.assertEqual(
                    str(caught.exception),
                    f'probe failed, nothing changed: {cause}; a run needs a '
                    'rename under the root that refuses to replace a file',
                )
                t.assertEqual(os.listdir(t.root), [])

        with t.subTest('stops when its second file is gone'):
            seconds: list[Path] = []

            def refuse(
                old_folder: int, old: bytes, new_folder: int, new: bytes,
                flags: int,
            ) -> int:  # fmt: skip
                os.unlink(new, dir_fd=new_folder)
                seconds.append(t.root / os.fsdecode(new))
                set_errno(EEXIST)
                return -1

            with (
                renames_by(refuse),
                t.assertRaises(FileNotFoundError) as caught,
            ):
                t.writer.prove()

            t.assertEqual([Path(caught.exception.filename)], seconds)
            t.assertEqual(os.listdir(t.root), [])

        with t.subTest('names the full path of an error'):
            t.root.chmod(0o555)
            t.addCleanup(t.root.chmod, 0o755)

            with t.assertRaises(PermissionError) as caught:
                t.writer.prove()

            t.root.chmod(0o755)
            t.assertRegex(
                caught.exception.filename,
                f'^{t.root}/[.]video-library-probe-[0-9a-f]+$',
            )

        with t.subTest('makes no file after a change of the journal'):
            journal = t.base / 'journal'
            journal.touch()

            with t.assertRaises(JournalError):
                t.writer.prove()

            journal.unlink()
            t.assertEqual(os.listdir(t.root), [])

        with t.subTest('makes no file at another root'):
            t.root.rename(t.base / 'opened')
            t.root.mkdir()

            with t.assertRaises(DriveRefusal):
                t.writer.prove()

            t.assertEqual(os.listdir(t.root), [])
            t.assertEqual(os.listdir(t.base / 'opened'), [])


def replaced_before(
    act: str, folder: Path, moved: Path
) -> AbstractContextManager[object]:
    """Return a patch of one function of os that first moves `folder` to
    `moved` and puts an empty folder in its place."""
    mkdir, call = os.mkdir, getattr(os, act)

    def stand_in(name: str, **options: object) -> None:
        folder.rename(moved)
        mkdir(folder)
        call(name, **options)

    return patch.object(os, act, autospec=True, side_effect=stand_in)

import os
from ctypes import set_errno
from errno import EEXIST
from os.path import samestat
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.integration.test_apply import (
    before_rename,
    reject_flag,
    renames_by,
    replace_target,
)
from video_library.drive import Drive, DriveRefusal
from video_library.drive_writer import DriveWriter
from video_library.journal import Journal, JournalError
from video_library.steps import RunStopped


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

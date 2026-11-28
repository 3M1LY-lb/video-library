from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from video_library.noreplace import rename


class RenameTests(TestCase):
    """Integration tests for video_library.noreplace.rename."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.old = Path(folder.name) / 'old'
        t.new = Path(folder.name) / 'new'
        t.old.write_bytes(b'old')

    def test_rename(t) -> None:
        with t.subTest('renames to a free path'):
            inode = t.old.stat().st_ino
            rename(t.old, t.new)
            t.assertFalse(t.old.exists())
            t.assertEqual(t.new.stat().st_ino, inode)

        with t.subTest('refuses to replace an existing path'):
            t.old.write_bytes(b'other')
            with t.assertRaises(FileExistsError) as caught:
                rename(t.old, t.new)
            t.assertEqual(caught.exception.filename, str(t.old))
            t.assertEqual(caught.exception.filename2, str(t.new))
            t.assertEqual(t.old.read_bytes(), b'other')
            t.assertEqual(t.new.read_bytes(), b'old')

        with t.subTest('refuses a path that holds a NUL'):
            free = t.old.with_name('free')
            for old, new in (
                (t.old, Path(f'{free}\0tail')),
                (Path(f'{t.old}\0tail'), free),
            ):
                with t.assertRaises(ValueError) as caught:
                    rename(old, new)
                t.assertEqual(str(caught.exception), 'path holds a NUL')
            t.assertEqual(t.old.read_bytes(), b'other')
            t.assertFalse(free.exists())

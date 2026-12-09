import json
import os
from pathlib import Path
from signal import SIGALRM, alarm, signal
from socket import AF_UNIX, socket
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import ANY

from video_library.reading import RootFolder

TIME = '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$'


def tree_of(root: Path) -> list[tuple[Path, int]]:
    """Return `root` and each path under it, with its modification time."""
    paths = [root, *sorted(root.rglob('*'))]
    return [(path, path.lstat().st_mtime_ns) for path in paths]


def lowest_free_descriptor() -> int:
    """Return the number that the next open descriptor takes."""
    descriptor = os.open(os.curdir, os.O_RDONLY)
    os.close(descriptor)
    return descriptor


class RootFolderTests(TestCase):
    """Integration tests for video_library.reading.RootFolder."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.root = Path(folder.name)
        (t.root / 'folder').mkdir()
        t.file = t.root / 'folder' / 'file.mkv'
        t.file.write_bytes(b'0123456789')

    def test___exit__(t) -> None:
        with RootFolder(str(t.root)) as root_folder:
            descriptor = root_folder._descriptor

        with t.assertRaises(OSError):
            os.fstat(descriptor)
        with t.assertRaises(AttributeError):
            root_folder.read('folder/file.mkv')

    def test_read(t) -> None:
        status = t.file.stat()
        state = {
            'size': 10,
            'mtime_ns': status.st_mtime_ns,
            'ctime_ns': status.st_ctime_ns,
            'dev': status.st_dev,
            'ino': status.st_ino,
        }
        whole = {
            'at': ANY,
            'before': state,
            'bytes': 10,
            'crc32': 'a684c7c6',
            'after': state,
            'entry': {'dev': status.st_dev, 'ino': status.st_ino},
        }
        with t.subTest('reads a file in 3 chunks and writes nothing'):
            tree = tree_of(t.root)

            with RootFolder(str(t.root), chunk=4) as root_folder:
                ret = root_folder.read('folder/file.mkv')

            t.assertEqual(ret, whole)
            t.assertRegex(ret['at'], TIME)
            t.assertEqual(json.loads(json.dumps(ret, allow_nan=False)), ret)
            t.assertEqual(tree_of(t.root), tree)
        with t.subTest('reads a file of 2 whole chunks'):
            with RootFolder(str(t.root), chunk=5) as root_folder:
                ret = root_folder.read('folder/file.mkv')
            t.assertEqual(ret, whole)
        with t.subTest('reads the file that replaced the listed name'):
            listed = t.root / 'folder' / 'listed.mkv'
            listed.write_bytes(b'old content')
            old = listed.stat()
            replacing = t.root / 'folder' / 'replacing.mkv'
            replacing.write_bytes(b'new content')
            os.replace(replacing, listed)
            new = listed.stat()

            with RootFolder(str(t.root)) as root_folder:
                ret = root_folder.read('folder/listed.mkv')

            t.assertNotEqual(new.st_ino, old.st_ino)
            t.assertEqual(ret['before']['ino'], new.st_ino)
            t.assertEqual(ret['before']['size'], 11)
            t.assertEqual(ret['crc32'], '50f6e07b')
        with t.subTest('refuses a FIFO, with no wait'):
            os.mkfifo(t.root / 'folder' / 'fifo.mkv')
            previous = signal(SIGALRM, lambda *_: t.fail('the read waits'))
            t.addCleanup(signal, SIGALRM, previous)
            t.addCleanup(alarm, 0)
            alarm(5)

            with RootFolder(str(t.root)) as root_folder:
                ret = root_folder.read('folder/fifo.mkv')
            alarm(0)

            t.assertEqual(ret, {'at': ANY, 'refused': 'not a regular file'})
        with t.subTest('closes each descriptor of a read'):
            os.mkfifo(t.root / 'folder' / 'refused.mkv')

            with RootFolder(str(t.root)) as root_folder:
                free = lowest_free_descriptor()
                root_folder.read('folder/file.mkv')
                root_folder.read('folder/refused.mkv')
                ret = lowest_free_descriptor()

            t.assertEqual(ret, free)
        for path in (
            '',
            '/folder/file.mkv',
            'folder/../folder/file.mkv',
            'folder//file.mkv',
            'folder/' + chr(0xD800),
        ):
            with t.subTest('refuses a bad path', path=path):
                with RootFolder(str(t.root)) as root_folder:
                    ret = root_folder.read(path)
                t.assertEqual(ret, {'at': ANY, 'refused': 'bad path'})
        os.symlink('file.mkv', t.root / 'folder' / 'link.mkv')
        os.symlink('folder', t.root / 'linked')
        listener = socket(AF_UNIX)
        t.addCleanup(listener.close)
        listener.bind(str(t.root / 'folder' / 'socket.mkv'))
        for path, refused in [
            ('folder/missing.mkv', 'missing'),
            ('missing/file.mkv', 'missing'),
            ('folder/link.mkv', 'link'),
            ('linked/file.mkv', 'link'),
            ('folder/socket.mkv', 'not a regular file'),
        ]:
            with t.subTest('refuses a part', path=path):
                with RootFolder(str(t.root)) as root_folder:
                    ret = root_folder.read(path)
                t.assertEqual(ret, {'at': ANY, 'refused': refused})

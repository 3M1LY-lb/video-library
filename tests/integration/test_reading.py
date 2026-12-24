import json
import os
from datetime import UTC, datetime
from pathlib import Path
from signal import SIGALRM, alarm, signal
from socket import AF_UNIX, socket
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import ANY

from video_library.reading import DriveScan, ReadRefusal, RootFolder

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

    def test_text(t) -> None:
        (t.root / 'folder' / 'notes.nfo').write_bytes(b'\xff\xfen\x00')
        (t.root / 'folder' / 'link.nfo').symlink_to('notes.nfo')
        with t.subTest('reads the text of a file below the root folder'):
            descriptor = lowest_free_descriptor()

            with RootFolder(str(t.root)) as root_folder:
                ret = root_folder.text('folder/notes.nfo', 4)

            t.assertEqual(ret, 'n')
            t.assertEqual(lowest_free_descriptor(), descriptor)
        with t.subTest('refuses a link'):
            descriptor = lowest_free_descriptor()

            with (
                RootFolder(str(t.root)) as root_folder,
                t.assertRaises(ValueError) as caught,
            ):
                root_folder.text('folder/link.nfo')

            t.assertEqual(
                str(caught.exception),
                'drive read refused: link: folder/link.nfo',
            )
            t.assertEqual(lowest_free_descriptor(), descriptor)
        with t.subTest('stops past the limit'):
            with (
                RootFolder(str(t.root)) as root_folder,
                t.assertRaises(ValueError) as caught,
            ):
                root_folder.text('folder/file.mkv', 4)

            t.assertIn(
                'text copy over 4 bytes: folder/file.mkv',
                str(caught.exception),
            )
        with t.subTest('stops past 1 MiB without a limit'):
            (t.root / 'folder' / 'big.txt').write_bytes(b'x' * 1_048_577)

            with (
                RootFolder(str(t.root)) as root_folder,
                t.assertRaises(ValueError) as caught,
            ):
                root_folder.text('folder/big.txt')

            t.assertIn(
                'text copy over 1048576 bytes: folder/big.txt',
                str(caught.exception),
            )


class RootFolderOpenedTests(TestCase):
    """Integration tests for video_library.reading.RootFolder.opened."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.root = Path(folder.name)
        (t.root / 'movies').mkdir()
        (t.root / 'movies/f1.mkv').write_bytes(b'video')
        (t.root / 'movies/link.mkv').symlink_to('f1.mkv')
        t.root_folder = t.enterContext(RootFolder(str(t.root)))

    def test_opened(t) -> None:
        free = lowest_free_descriptor()
        with t.subTest('gives the open file and closes it'):
            with t.root_folder.opened('movies/f1.mkv') as file:
                ret = os.read(file, 9)

            t.assertEqual(ret, b'video')
            t.assertEqual(lowest_free_descriptor(), free)
        for path, cause in (
            ('movies/link.mkv', 'link'),
            ('movies/f2.mkv', 'missing'),
            ('movies', 'not a regular file'),
            ('../f1.mkv', 'bad path'),
        ):
            with t.subTest(path):
                with (
                    t.assertRaises(ReadRefusal) as caught,
                    t.root_folder.opened(path),
                ):
                    pass

                t.assertEqual(caught.exception.cause, cause)
                t.assertEqual(lowest_free_descriptor(), free)


class DriveScanTests(TestCase):
    """Integration tests for video_library.reading.DriveScan."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.root = Path(folder.name)
        t.film = t.root / 'movies' / 'f1.2001'
        t.film.mkdir(parents=True)
        (t.film / 'f1.2001.mkv').write_bytes(b'0123456789')
        (t.root / 'empty').mkdir()
        (t.root / 'movies' / 'link').symlink_to('f1.2001')
        (t.root / 'dangling').symlink_to('nowhere')
        os.mkfifo(t.root / 'fifo')
        t.drive_scan = DriveScan(str(t.root))

    def test_lines(t) -> None:
        with t.subTest('lists each file and folder below the root folder'):
            folders = ('empty', 'movies', 'movies/f1.2001')
            sizes = [(t.root / path).lstat().st_size for path in folders]
            before = tree_of(t.root)
            descriptor = lowest_free_descriptor()

            ret = t.drive_scan.lines

            t.assertEqual(
                ret,
                [
                    f'd\t{sizes[0]}\tempty',
                    f'd\t{sizes[1]}\tmovies',
                    f'd\t{sizes[2]}\tmovies/f1.2001',
                    'f\t10\tmovies/f1.2001/f1.2001.mkv',
                ],
            )
            t.assertEqual(tree_of(t.root), before)
            t.assertEqual(lowest_free_descriptor(), descriptor)
        with t.subTest('lists a start folder and each entry below it'):
            descriptor = lowest_free_descriptor()

            ret = DriveScan(str(t.root), 'movies/f1.2001').lines

            t.assertEqual(
                ret,
                [
                    f'd\t{sizes[2]}\tmovies/f1.2001',
                    'f\t10\tmovies/f1.2001/f1.2001.mkv',
                ],
            )
            t.assertEqual(lowest_free_descriptor(), descriptor)
        with t.subTest('lists no row for a start folder that is missing'):
            ret = DriveScan(str(t.root), '_removed/movies/f1.2001').lines

            t.assertEqual(ret, [])
        with t.subTest('stops at a start folder that is a link'):
            descriptor = lowest_free_descriptor()

            with t.assertRaises(ValueError) as caught:
                DriveScan(str(t.root), 'movies/link').lines

            t.assertEqual(
                str(caught.exception), 'scan start link: movies/link'
            )
            t.assertEqual(lowest_free_descriptor(), descriptor)
        with t.subTest('stops at a start folder with a .. part'):
            with t.assertRaises(ValueError) as caught:
                DriveScan(str(t.root), 'movies/../movies').lines

            t.assertEqual(
                str(caught.exception),
                'scan start path has a . or .. part: movies/../movies',
            )
        with t.subTest('leaves out a folder that does not open'):
            vars(t.drive_scan).pop('_walk', None)
            (t.root / 'empty').chmod(0)
            t.addCleanup((t.root / 'empty').chmod, 0o700)

            ret = t.drive_scan.lines

            t.assertEqual(
                ret,
                [
                    f'd\t{sizes[1]}\tmovies',
                    f'd\t{sizes[2]}\tmovies/f1.2001',
                    'f\t10\tmovies/f1.2001/f1.2001.mkv',
                ],
            )
        with t.subTest('opens a root folder that is a symbolic link'):
            ret = DriveScan(str(t.root / 'movies' / 'link')).lines

            t.assertEqual(ret, ['f\t10\tf1.2001.mkv'])
        with t.subTest('stops at a root folder that is a file'):
            root = t.film / 'f1.2001.mkv'

            with t.assertRaises(NotADirectoryError) as caught:
                DriveScan(str(root)).lines

            t.assertEqual(
                str(caught.exception), f"[Errno 20] Not a directory: '{root}'"
            )
        with t.subTest('stops at a name that is not UTF-8'):
            vars(t.drive_scan).pop('_walk', None)
            (t.root / os.fsdecode(b'f\xff')).write_bytes(b'')

            with t.assertRaises(ValueError) as caught:
                t.drive_scan.lines

            t.assertEqual(
                str(caught.exception), 'scan path is not UTF-8: f\\udcff'
            )

    def test_state(t) -> None:
        modified = datetime.fromtimestamp(t.root.stat().st_mtime, UTC)

        ret = t.drive_scan.state

        t.assertEqual(
            ret,
            {
                'path': str(t.root),
                'modified': modified.strftime('%Y-%m-%dT%H:%M:%SZ'),
            },
        )

    def test_root(t) -> None:
        ret = t.drive_scan.root

        t.assertEqual(ret, str(t.root))

    def test_skipped(t) -> None:
        with t.subTest('skips each link and each special file'):
            ret = t.drive_scan.skipped

            t.assertEqual(
                ret,
                [
                    'skip: link: dangling',
                    'skip: not a regular file: fifo',
                    'skip: link: movies/link',
                ],
            )
        with t.subTest('skips a folder that does not open'):
            vars(t.drive_scan).pop('_walk', None)
            (t.root / 'empty').chmod(0)
            t.addCleanup((t.root / 'empty').chmod, 0o700)

            ret = t.drive_scan.skipped

            t.assertEqual(
                ret,
                [
                    'skip: link: dangling',
                    'skip: not readable: empty',
                    'skip: not a regular file: fifo',
                    'skip: link: movies/link',
                ],
            )

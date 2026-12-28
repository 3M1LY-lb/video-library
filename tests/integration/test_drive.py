import os
from os.path import samestat
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.integration.test_apply import on_other_device, path_of, too_long
from tests.integration.test_files import other_device
from video_library.drive import Drive, DriveEntry, DriveRefusal

FILE = DriveEntry(is_file=True, is_folder=False, size=4, other_device=False)


class DriveTests(TestCase):
    """Integration tests for video_library.drive.Drive."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)
        t.root = t.base / 'root'
        (t.root / 'a/b').mkdir(parents=True)
        (t.root / 'a/b/c.mkv').write_bytes(b'cccc')
        (t.base / 'outside').mkdir()
        (t.base / 'outside/c.mkv').write_bytes(b'outside')
        t.drive = Drive(t.root)

    def test___enter__(t) -> None:
        with t.subTest('opens a root that is a link'):
            linked = t.base / 'linked'
            linked.symlink_to(t.root)
            with Drive(linked) as opened:
                ret = opened.entry('a/b/c.mkv')
            t.assertEqual(ret, FILE)

        for name, path, cause in (
            ('refuses a missing root', 'gone\x1b',
             'No such file or directory'),
            ('refuses a root that is a file', 'outside/c.mkv',
             'Not a directory'),
        ):  # fmt: skip
            with t.subTest(name):
                shown = f'{t.base / path}'.replace('\x1b', '\\x1b')

                with (
                    t.assertRaises(DriveRefusal) as caught,
                    Drive(t.base / path),
                ):
                    t.fail('the block ran')

                t.assertEqual(
                    str(caught.exception),
                    f'root does not open: {shown}: {cause}; connect the '
                    'drive, or fix --root',
                )

        with t.subTest('refuses a root without read permission'):
            t.root.chmod(0o311)
            t.addCleanup(t.root.chmod, 0o755)

            with t.assertRaises(DriveRefusal) as caught, t.drive:
                t.fail('the block ran')

            t.assertEqual(
                str(caught.exception),
                f'root does not open: {t.root}: Permission denied; give the '
                'folder read permission and each folder above it search '
                'permission, then run the command again',
            )

        with t.subTest('opens a root after the act that the line names'):
            t.root.chmod(0o755)
            t.base.chmod(0o600)
            t.addCleanup(t.base.chmod, 0o700)

            with t.assertRaises(DriveRefusal) as caught, t.drive:
                t.fail('the block ran')

            t.base.chmod(0o700)
            t.assertEqual(
                str(caught.exception),
                f'root does not open: {t.root}: Permission denied; give the '
                'folder read permission and each folder above it search '
                'permission, then run the command again',
            )
            with t.drive as opened:
                ret = opened.entry('a/b/c.mkv')
            t.assertEqual(ret, FILE)

    def test_writable(t) -> None:
        t.addCleanup(t.root.chmod, 0o755)
        for mode, expected in ((0o755, True), (0o555, False)):
            with t.subTest(expected=expected):
                t.root.chmod(mode)
                with t.drive as opened:
                    ret = opened.writable
                t.assertIs(ret, expected)

    def test_check_root(t) -> None:
        above, away = t.base / 'above\u2800', t.base / 'away'
        above.mkdir()
        t.root.rename(above / 'root')
        shown = f'{t.base}/above\\u2800/root'
        with Drive(above / 'root') as opened:
            with t.subTest('refuses a root below a file'):
                above.rename(away)
                above.write_bytes(b'x')

                with t.assertRaises(DriveRefusal) as caught:
                    opened.check_root()

                above.unlink()
                away.rename(above)
                t.assertEqual(
                    str(caught.exception),
                    'root is no longer the folder that the run opened: '
                    f'{shown}; run the command again',
                )

            with t.subTest('refuses a root that it cannot reach'):
                above.chmod(0o644)
                t.addCleanup(above.chmod, 0o755)

                with t.assertRaises(DriveRefusal) as caught:
                    opened.check_root()

                above.chmod(0o755)
                t.assertEqual(
                    str(caught.exception),
                    f'root does not open: {shown}: Permission denied; give '
                    'each folder above it search permission, then run the '
                    'command again',
                )

            with t.subTest('refuses a root whose links form a loop'):
                (above / 'root').rename(away)
                (above / 'root').symlink_to('root')

                with t.assertRaises(DriveRefusal) as caught:
                    opened.check_root()

                (above / 'root').unlink()
                away.rename(above / 'root')
                t.assertEqual(
                    str(caught.exception),
                    f'root does not open: {shown}: Too many levels of '
                    'symbolic links; connect the drive, or fix --root',
                )

            with t.subTest('passes the same root again'):
                ret = opened.check_root()
                t.assertIsNone(ret)

    def test_refusal(t) -> None:
        (t.root / 'inside').symlink_to('a')
        (t.root / 'outside').symlink_to(t.base / 'outside')
        (t.root / 'a/file.mkv').symlink_to('b/c.mkv')
        (t.root / 'a/nowhere').symlink_to('gone')
        (t.root / 'a/odd\x1b').symlink_to('b')
        folder = 'is a symbolic link; put the folder itself in place of the'
        last = (
            'is a symbolic link; put the file or the folder itself in place '
            'of the'
        )
        for path, expected in (
            ('a/b/c.mkv', ''),
            ('a/b', ''),
            ('a/gone/x.mkv', ''),
            ('a/b/c.mkv/x', ''),
            ('/a', 'path leaves the root: /a; a path below the root'),
            ('..', 'path leaves the root: ..; a path below the root'),
            ('a/..', 'path leaves the root: a/..; a path below the root'),
            ('inside/b/c.mkv', f'folder inside {folder} link'),
            ('outside/c.mkv', f'folder outside {folder} link'),
            ('inside', f'path inside {last} link'),
            ('a/file.mkv', f'path a/file.mkv {last} link'),
            ('a/nowhere', f'path a/nowhere {last} link'),
            ('a/odd\x1b', f'path a/odd\\x1b {last} link'),
        ):
            with t.subTest(path):
                way = ', then run the command again' if expected else ''
                with t.drive as opened:
                    ret = opened.refusal(path)
                t.assertEqual(ret, expected + way)

        for name, path, device in (
            ('a folder of the path', 'a/b/c.mkv', other_device),
            ('the folder at the path', 'a/b', on_other_device),
        ):
            with t.subTest(name):
                with t.drive as opened, device(t.root / 'a/b'):
                    ret = opened.refusal(path)

                t.assertEqual(
                    ret,
                    'other device: a/b; put the folder on the device of the '
                    'folder above it, then run the command again',
                )

        long_path = path_of(t.root, 4096)
        long_name = f'gone\u2800/{"x" * 256}'
        for name, path, expected in (
            ('the longest path', path_of(t.root, 4095), ''),
            ('a longer path', long_path, too_long(long_path)),
            (
                'a long name below a missing folder',
                long_name,
                (
                    'path holds a name that is too long: gone\\u2800/'
                    f'{"x" * 256}; at most 255 bytes: when the journal holds '
                    'a line, run undo --real with that journal first, with '
                    'the version of the tool that wrote the line, then give '
                    'a plan with a shorter name and a new journal, then run '
                    'the command again'
                ),
            ),
        ):
            with t.subTest(name):
                with t.drive as opened:
                    ret = opened.refusal(path)
                t.assertEqual(ret, expected)

        with t.subTest('a folder without read permission'):
            (t.root / 'a/b').chmod(0o311)
            t.addCleanup((t.root / 'a/b').chmod, 0o755)

            with t.drive as opened:
                ret = opened.refusal('a/b/c.mkv')

            t.assertEqual(
                ret,
                'folder a/b does not open: Permission denied; give the folder '
                'read permission, then run the command again',
            )

        for name in ('a/b', 'a', '.'):
            with t.subTest('a folder without search permission', folder=name):
                (t.root / name).chmod(0o644)
                t.addCleanup((t.root / name).chmod, 0o755)

                with t.drive as opened:
                    ret = opened.refusal('a/b/c.mkv')

                (t.root / name).chmod(0o755)
                t.assertEqual(
                    ret,
                    f'folder {name} is not searchable; give the folder search '
                    'permission, then run the command again',
                )

    def test_entry(t) -> None:
        with t.subTest('gives a file and its size'):
            with t.drive as opened:
                ret = opened.entry('a/b/c.mkv')
            t.assertEqual(ret, FILE)

        for path in ('', '.'):
            with t.subTest('gives the root folder', path=path):
                with t.drive as opened:
                    ret = opened.entry(path)
                t.assertIs(ret.is_folder, True)

        with t.subTest('marks a file on another device'):
            with t.drive as opened, on_other_device(t.root / 'a/b/c.mkv'):
                ret = opened.entry('a/b/c.mkv')
            t.assertEqual(ret, FILE._replace(other_device=True))

        with t.subTest('names the full path of an error'):
            name = 'é' * 200
            with t.assertRaises(OSError) as caught, t.drive as opened:
                opened.entry(f'a/{name}')
            t.assertEqual(caught.exception.filename, f'{t.root}/a/{name}')

        with t.subTest('closes each folder of a refused walk'):
            (t.root / 'a/b/link').symlink_to('.')
            with t.drive as opened:
                before = len(os.listdir('/proc/self/fd'))
                with t.assertRaises(DriveRefusal):
                    opened.entry('a/b/link/c.mkv')
                ret = len(os.listdir('/proc/self/fd'))
            t.assertEqual(ret, before)

    def test_names(t) -> None:
        with t.subTest('gives the name of each entry'):
            with t.drive as opened:
                ret = opened.names('a')
            t.assertEqual(ret, ['b'])

        with t.subTest('refuses a link to a folder'):
            (t.root / 'inside').symlink_to('a')
            with t.assertRaises(DriveRefusal), t.drive as opened:
                opened.names('inside')

        with t.subTest('names the full path of a missing folder'):
            with (
                t.assertRaises(FileNotFoundError) as caught,
                t.drive as opened,
            ):
                opened.names('a/gone')
            t.assertEqual(caught.exception.filename, f'{t.root}/a/gone')

    def test_content(t) -> None:
        (t.root / 'a/file.mkv').symlink_to('b/c.mkv')
        with t.subTest('reads no more than the limit'):
            with t.drive as opened:
                ret = opened.content('a/b/c.mkv', 3)
            t.assertEqual(ret, b'ccc')

        for path, cause in (
            (
                'a/file.mkv',
                ('a symbolic link; put the file itself in place of the link'),
            ),
            ('a/b', 'not a regular file; a regular file'),
        ):
            with t.subTest('refuses a path without a regular file', path=path):
                with (
                    t.assertRaises(DriveRefusal) as caught,
                    t.drive as opened,
                ):
                    opened.content(path, 3)

                t.assertEqual(
                    str(caught.exception),
                    f'bad drive file {path}: {cause}, then run the command '
                    'again',
                )

    def test_holds(t) -> None:
        (t.base / 'linked').symlink_to(t.root)
        (t.base / 'loop').symlink_to('loop')
        for path, expected in (
            ('loop', False),
            ('root/journal', True),
            ('linked/a/journal', True),
            ('journal', False),
            ('root-2/journal', False),
        ):
            with t.subTest(path):
                ret = t.drive.holds(t.base / path)
                t.assertIs(ret, expected)

    def test_holds_folder(t) -> None:
        for path, expected in (
            ('root', True),
            ('root/below/folder', True),
            ('roots', False),
            ('.', False),
        ):
            with t.subTest(path):
                folder = t.base / path
                folder.mkdir(parents=True, exist_ok=True)
                descriptor = os.open(folder, os.O_RDONLY)
                t.addCleanup(os.close, descriptor)

                with t.drive:
                    ret = t.drive.holds_folder(descriptor)

                t.assertIs(ret, expected)
                t.assertTrue(os.fstat(descriptor))

    def test_hold(t) -> None:
        (t.root / 'inside').symlink_to('a')
        with t.subTest('holds each folder 1 time'):
            with t.drive as opened, opened.hold('a/b', 'a', 'a/b') as held:
                ret = [samestat(os.stat(t.root / path), os.fstat(folder))
                       for path, folder in zip(
                           ('a/b', 'a'), held.descriptors, strict=True
                       )]  # fmt: skip
            t.assertEqual(ret, [True, True])

        with t.subTest('closes each folder after the block'):
            with t.drive as opened:
                before = len(os.listdir('/proc/self/fd'))
                with opened.hold('a', 'a/b'):
                    during = len(os.listdir('/proc/self/fd'))
                ret = len(os.listdir('/proc/self/fd'))
            t.assertEqual((during, ret), (before + 2, before))

        with t.subTest('keeps an error of the block, and closes each folder'):
            stop = OSError('stop')
            with t.drive as opened:
                before = len(os.listdir('/proc/self/fd'))
                with t.assertRaises(OSError) as caught, opened.hold('a'):
                    raise stop
                ret = len(os.listdir('/proc/self/fd'))
            t.assertIs(caught.exception, stop)
            t.assertEqual(ret, before)

        with t.subTest('closes each folder at a refused one'):
            with t.drive as opened:
                before = len(os.listdir('/proc/self/fd'))
                with (
                    t.assertRaises(DriveRefusal) as caught,
                    opened.hold('a', 'inside'),
                ):
                    t.fail('the block ran')
                ret = len(os.listdir('/proc/self/fd'))
            t.assertEqual(ret, before)
            t.assertEqual(
                str(caught.exception),
                'folder inside is a symbolic link; put the folder itself in '
                'place of the link, then run the command again',
            )

        with t.subTest('refuses a folder on another device'):
            with (
                t.drive as opened,
                other_device(t.root / 'a/b'),
                t.assertRaises(DriveRefusal) as caught,
                opened.hold('a/b'),
            ):
                t.fail('the block ran')
            t.assertEqual(
                str(caught.exception),
                'other device: a/b; put the folder on the device of the '
                'folder above it, then run the command again',
            )

        with t.subTest('names the full path of a missing folder'):
            with (
                t.drive as opened,
                t.assertRaises(FileNotFoundError) as caught,
                opened.hold('a/gone'),
            ):
                t.fail('the block ran')
            t.assertEqual(caught.exception.filename, f'{t.root}/a/gone')


class HeldFoldersTests(TestCase):
    """Integration tests for video_library.drive.HeldFolders."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)
        t.root = t.base / 'root'
        t.folder = t.root / 'a/b'
        t.folder.mkdir(parents=True)
        (t.folder / 'c.mkv').write_bytes(b'cccc')
        t.drive = t.enterContext(Drive(t.root))
        t.held = t.enterContext(t.drive.hold('a/b'))

    def test_descriptors(t) -> None:
        ret = [os.listdir(folder) for folder in t.held.descriptors]
        t.assertEqual(ret, [['c.mkv']])

    def test_place(t) -> None:
        folder, name = t.held.place('a/b/c.mkv')

        status = os.stat(name, dir_fd=folder)
        t.assertEqual(status.st_size, 4)

    def test_entry(t) -> None:
        with t.subTest('gives None for a missing path'):
            ret = t.held.entry('a/b/gone')
            t.assertIsNone(ret)

        with t.subTest('refuses a link in a held folder'):
            (t.folder / 'link').symlink_to('c.mkv')
            with t.assertRaises(DriveRefusal) as caught:
                t.held.entry('a/b/link')
            t.assertEqual(
                str(caught.exception),
                'path a/b/link is a symbolic link; put the file or the '
                'folder itself in place of the link, then run the command '
                'again',
            )

        with t.subTest('refuses a held folder without search permission'):
            t.folder.chmod(0o644)
            t.addCleanup(os.chmod, t.held.descriptors[0], 0o755)

            with t.assertRaises(DriveRefusal) as caught:
                t.held.entry('a/b/c.mkv')

            t.folder.chmod(0o755)
            t.assertEqual(
                str(caught.exception),
                'folder a/b is not searchable; give the folder search '
                'permission, then run the command again',
            )

        with t.subTest('reads the held folder after a change of its path'):
            t.folder.rename(t.base / 'moved')
            t.folder.mkdir()

            held = t.held.entry('a/b/c.mkv')
            walked = t.drive.entry('a/b/c.mkv')

            t.assertEqual(held, FILE)
            t.assertIsNone(walked)

        with t.subTest('walks from the root to each other path'):
            ret = t.held.entry('a/b')
            t.assertIs(ret.is_folder, True)

    def test_names(t) -> None:
        ret = t.held.names('a')
        t.assertEqual(ret, ['b'])

    def test_content(t) -> None:
        with t.subTest('reads the first bytes'):
            ret = t.held.content('a/b/c.mkv', 3)
            t.assertEqual(ret, b'ccc')

        with t.subTest('reads the held folder after a change of its path'):
            t.folder.rename(t.base / 'moved')
            t.folder.mkdir()
            (t.folder / 'c.mkv').write_bytes(b'other')

            ret = t.held.content('a/b/c.mkv', 5)

            t.assertEqual(ret, b'cccc')

    def test_scratch_refusal(t) -> None:
        for path, expected in (
            ('a/b/free', ''),
            (
                'a/b',
                (
                    'scratch path is not a regular file: a/b; remove that '
                    'entry, then run the command again'
                ),
            ),
        ):
            with t.subTest(path):
                ret = t.held.scratch_refusal(path)
                t.assertEqual(ret, expected)

        with t.subTest('reads the held folder after a change of its path'):
            t.folder.rename(t.base / 'moved')
            t.folder.mkdir()
            (t.folder / 'c.mkv').mkdir()

            ret = t.held.scratch_refusal('a/b/c.mkv')

            t.assertEqual(ret, '')

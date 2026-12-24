import os
import stat
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from shutil import rmtree
from tempfile import TemporaryDirectory
from tracemalloc import get_traced_memory, start, stop
from typing import Any
from unittest import TestCase
from unittest.mock import patch

from video_library.files import (
    LimitError,
    PlanFolder,
    TextCopies,
    _open_folder,
    catalog_text,
    check_search,
    table_lines,
)
from video_library.nfo import NFO_LIMIT
from video_library.wholefile import write_whole

# The line breaks of str.splitlines without LF and CR.
LINE_BREAKS = '\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029'


def other_device(folder: Path) -> Any:
    """Return a patch of `os.fstat` that puts `folder` on another device
    than its parent folder."""
    return other_fact(folder, stat.ST_DEV)


def other_fact(folder: Path, place: int) -> Any:
    """Return a patch of `os.fstat` that adds 1 to the fact of `folder` at
    `place` of the result, such as `stat.ST_UID`."""
    fstat = os.fstat
    inode = folder.stat().st_ino

    def stand_in(descriptor: int) -> os.stat_result:
        facts = fstat(descriptor)
        if facts.st_ino != inode:
            return facts
        changed = facts[place] + 1
        return os.stat_result((*facts[:place], changed, *facts[place + 1 :]))

    return patch('video_library.files.os.fstat', new=stand_in)


def link_after_removal(link: Path, outside: Path) -> Any:
    """Return a patch of the removal of the old preview tree: after it, a
    link to `outside` stands at the path `link`."""

    def stand_in(*arguments: Any, **options: Any) -> None:
        rmtree(*arguments, **options)
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(outside)

    return patch(
        'video_library.files.shutil.rmtree',
        autospec=True,
        side_effect=stand_in,
    )


def link_before_write(folder: Path, moved: Path, outside: Path) -> Any:
    """Return a patch of the write of a file: before it, `folder` moves to
    `moved`, and a link to `outside` takes its place."""

    def stand_in(*arguments: Any, **options: Any) -> None:
        folder.rename(moved)
        folder.symlink_to(outside)
        write_whole(*arguments, **options)

    return patch(
        'video_library.files.write_whole', autospec=True, side_effect=stand_in
    )


def before_open(step: Callable[[], None]) -> Any:
    """Return a patch of the open of the plan folder: `step` runs before
    it, as another program does between the make and the open."""

    def stand_in(*arguments: Any, **options: Any) -> Any:
        step()
        return _open_folder(*arguments, **options)

    return patch(
        'video_library.files._open_folder', autospec=True, side_effect=stand_in
    )


def before_file(name: str, step: Callable[[], None]) -> Any:
    """Return a patch of the write of a file: at the file `name`, `step`
    runs, as another program does, and then the write fails."""

    def stand_in(path: Path, *arguments: Any, **options: Any) -> None:
        if path.name == name:
            step()
            raise OSError(28, 'No space left on device', str(path))
        write_whole(path, *arguments, **options)

    return patch(
        'video_library.files.write_whole', autospec=True, side_effect=stand_in
    )


class TableLinesTests(TestCase):
    """Integration tests for video_library.files.table_lines."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.table = Path(folder.name) / 'table.tsv'

    def test_ends_a_line_at_a_line_feed_only(t) -> None:
        t.table.write_bytes(f'a{LINE_BREAKS}b\nc\n'.encode())
        ret = table_lines(t.table)
        t.assertEqual(ret, [f'a{LINE_BREAKS}b', 'c'])

    def test_reads_a_last_line_without_a_line_feed(t) -> None:
        t.table.write_bytes(b'a\nb')
        ret = table_lines(t.table)
        t.assertEqual(ret, ['a', 'b'])

    def test_keeps_a_carriage_return(t) -> None:
        t.table.write_bytes(b'a\rb\r\nc\n')
        ret = table_lines(t.table)
        t.assertEqual(ret, ['a\rb\r', 'c'])

    def test_refuses_a_link(t) -> None:
        real = t.table.with_name('real.tsv')
        real.write_bytes(b'a\n')
        for label, target in (
            ('a link to a file', real),
            ('a link that points nowhere', t.table.with_name('missing')),
            ('a link to itself', t.table),
            ('a link to a folder', t.table.parent),
        ):
            with t.subTest(label):
                t.table.unlink(missing_ok=True)
                t.table.symlink_to(target)

                with t.assertRaises(ValueError) as caught:
                    table_lines(t.table)

                t.assertEqual(
                    str(caught.exception),
                    f'bad table {t.table}: a symbolic link; put the file '
                    'itself in place of the link',
                )

    def test_refuses_a_table_over_its_limit(t) -> None:
        t.table.write_bytes(b'a\nb\n')

        with t.assertRaises(ValueError) as caught:
            table_lines(t.table, limit=3)

        t.assertEqual(
            str(caught.exception),
            f'bad table {t.table}: more than 3 bytes; a table of at most '
            '3 bytes',
        )


class CatalogTextTests(TestCase):
    """Integration tests for video_library.files.catalog_text."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.catalog = Path(folder.name) / 'catalog.toml'

    def test_reads_each_line_end_as_path_read_text_does(t) -> None:
        t.catalog.write_bytes(b'a = 1\r\nb = 2\rc = 3\n')

        ret = catalog_text(t.catalog)

        t.assertEqual(ret, t.catalog.read_text(encoding='utf-8'))

    def test_refuses_a_link(t) -> None:
        real = t.catalog.with_name('real.toml')
        real.write_bytes(b'a = 1\n')
        t.catalog.symlink_to(real)

        with t.assertRaises(ValueError) as caught:
            catalog_text(t.catalog)

        t.assertEqual(
            str(caught.exception),
            f'bad catalog {t.catalog}: a symbolic link; put the file itself '
            'in place of the link',
        )


class TextCopiesTests(TestCase):
    """Integration tests for video_library.files.TextCopies."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.root = Path(folder.name)
        t.text_copies = TextCopies(t.root)

    def test_read(t) -> None:
        with t.subTest('default parameters'):
            (t.root / 'release').mkdir()
            (t.root / 'release' / 'whole.txt').write_bytes(b'whole copy')

            ret = t.text_copies.read('release/whole.txt')

            t.assertEqual(ret, 'whole copy')

        with t.subTest('stops a copy over NFO_LIMIT by default'):
            (t.root / 'release' / 'notes.txt').write_bytes(
                b'x' * (NFO_LIMIT + 1)
            )

            with t.assertRaises(LimitError) as caught:
                t.text_copies.read('release/notes.txt')

            t.assertEqual(
                str(caught.exception),
                'text copy over 1048576 bytes: release/notes.txt'
                "; give it a rule with action = 'keep' "
                '(it stays at its path) or '
                "'remove' (it moves under _removed/) "
                'above each rule that fits it',
            )

        for name, data, expected in (
            ('utf8.txt', 'plain ’ text'.encode(), 'plain ’ text'),
            ('utf16.txt', 'wide text'.encode('utf-16'), 'wide text'),
            ('broken.txt', b'bad \xff byte', 'bad � byte'),
        ):
            with t.subTest(name):
                (t.root / 'release').mkdir(exist_ok=True)
                (t.root / 'release' / name).write_bytes(data)
                ret = t.text_copies.read(f'release/{name}')
                t.assertEqual(ret, expected)

        with t.subTest('raises ValueError on a path that leaves the folder'):
            with t.assertRaises(ValueError) as caught:
                t.text_copies.read('../outside.txt')
            t.assertEqual(
                str(caught.exception),
                'path leaves the copies: ../outside.txt',
            )

        with t.subTest('reads a copy at the limit'):
            (t.root / 'release').mkdir(exist_ok=True)
            (t.root / 'release' / 'limit.nfo').write_bytes(b'1234')

            ret = t.text_copies.read('release/limit.nfo', limit=4)

            t.assertEqual(ret, '1234')

        with t.subTest('raises ValueError on a copy over the limit'):
            (t.root / 'release').mkdir(exist_ok=True)
            (t.root / 'release' / 'over.nfo').write_bytes(b'12345')

            with t.assertRaises(ValueError) as caught:
                t.text_copies.read('release/over.nfo', limit=4)

            t.assertEqual(
                str(caught.exception),
                'text copy over 4 bytes: release/over.nfo'
                "; give it a rule with action = 'keep' "
                '(it stays at its path) or '
                "'remove' (it moves under _removed/) "
                'above each rule that fits it',
            )

    def test_refuses_a_copy_that_is_not_a_regular_file(t) -> None:
        (t.root / 'release').mkdir()
        (t.root / 'release' / 'real.txt').write_bytes(b'notes')
        with t.subTest('refuses a link'):
            (t.root / 'release' / 'link.txt').symlink_to(
                t.root / 'release' / 'real.txt'
            )

            with t.assertRaises(ValueError) as caught:
                t.text_copies.read('release/link.txt')

            t.assertEqual(
                str(caught.exception),
                'bad text copy release/link.txt: a symbolic link; '
                'put the file itself in place of the link',
            )

        with t.subTest('refuses a FIFO without a block'):
            fifo = t.root / 'release' / 'fifo.txt'
            os.mkfifo(fifo)
            # The test holds the FIFO open for a write, so that an open
            # for a read does not wait for a writer.
            writer = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
            t.addCleanup(os.close, writer)
            os.write(writer, b'123456789')

            with t.assertRaises(ValueError) as caught:
                t.text_copies.read('release/fifo.txt', limit=4)

            t.assertEqual(
                str(caught.exception),
                'bad text copy release/fifo.txt: not a regular file; '
                'a regular file',
            )

    def test_refuses_a_folder_that_is_a_link(t) -> None:
        elsewhere = TemporaryDirectory()
        t.addCleanup(elsewhere.cleanup)
        (Path(elsewhere.name) / 'sub').mkdir()
        (Path(elsewhere.name) / 'sub' / 'notes.txt').write_bytes(b'notes')
        (t.root / 'link').symlink_to(elsewhere.name)
        (t.root / 'release').mkdir()
        (t.root / 'release' / 'link').symlink_to(elsewhere.name)
        for label, path, folder in (
            ('refuses a link as the first folder',
             'link/sub/notes.txt', 'link'),
            ('refuses a link below a folder',
             'release/link/sub/notes.txt', 'release/link'),
        ):  # fmt: skip
            with t.subTest(label):
                with t.assertRaises(ValueError) as caught:
                    t.text_copies.read(path)

                t.assertEqual(
                    str(caught.exception),
                    f'bad text copy {path}: folder {folder} is a symbolic '
                    'link; put the folder itself in place of the link',
                )

    def test_refuses_a_folder_on_another_device(t) -> None:
        (t.root / 'a' / 'b').mkdir(parents=True)
        (t.root / 'a' / 'b' / 'notes.txt').write_bytes(b'notes')
        for folder in ('a', 'a/b'):
            with t.subTest(folder):
                device = other_device(t.root / folder)

                with device, t.assertRaises(ValueError) as caught:
                    t.text_copies.read('a/b/notes.txt')

                t.assertEqual(
                    str(caught.exception),
                    f'bad text copy a/b/notes.txt: other device: {folder}; '
                    'put the folder on the device of the folder above it',
                )

    def test_refuses_a_folder_without_search_permission(t) -> None:
        (t.root / 'a/b').mkdir(parents=True)
        (t.root / 'a/b/notes.txt').write_bytes(b'notes')
        for name in ('a/b', 'a', '.'):
            with t.subTest(name):
                (t.root / name).chmod(0o644)
                t.addCleanup((t.root / name).chmod, 0o755)

                with t.assertRaises(ValueError) as caught:
                    t.text_copies.read('a/b/notes.txt')

                (t.root / name).chmod(0o755)
                t.assertEqual(
                    str(caught.exception),
                    f'bad text copy a/b/notes.txt: folder {name} is not '
                    'searchable; give the folder search permission',
                )
                ret = t.text_copies.read('a/b/notes.txt')
                t.assertEqual(ret, 'notes')

    def test_names_the_whole_path_of_a_copy_that_does_not_open(t) -> None:
        (t.root / 'file').write_bytes(b'x')
        (t.root / 'locked.txt').write_bytes(b'x')
        (t.root / 'locked.txt').chmod(0)
        for label, path, expected in (
            ('a copy without read permission', 'locked.txt',
             '[Errno 13] Permission denied'),
            ('a missing copy', 'notes.txt',
             '[Errno 2] No such file or directory'),
            ('a missing folder', 'release/notes.txt',
             '[Errno 2] No such file or directory'),
            ('a file in place of a folder', 'file/notes.txt',
             '[Errno 20] Not a directory'),
        ):  # fmt: skip
            with t.subTest(label):
                with t.assertRaises(OSError) as caught:
                    t.text_copies.read(path)

                t.assertEqual(
                    str(caught.exception), f"{expected}: '{t.root / path}'"
                )

    def test_reads_a_path_of_many_folders_in_little_memory(t) -> None:
        start()
        t.addCleanup(stop)

        with t.assertRaises(FileNotFoundError):
            t.text_copies.read('x/' * 5000 + 'notes.txt')

        _, peak = get_traced_memory()
        t.assertLess(peak, 4_194_304)

    def test_reads_below_a_root_that_is_a_link(t) -> None:
        (t.root / 'real' / 'release').mkdir(parents=True)
        (t.root / 'real' / 'release' / 'notes.txt').write_bytes(b'notes')
        (t.root / 'copies').symlink_to(t.root / 'real')

        ret = TextCopies(t.root / 'copies').read('release/notes.txt')

        t.assertEqual(ret, 'notes')


class CheckSearchTests(TestCase):
    """Integration tests for video_library.files.check_search."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.folder = Path(folder.name)

    def test_check_search(t) -> None:
        for mode in (0o755, 0o711, 0o555):
            with t.subTest('passes a folder', mode=oct(mode)):
                t.folder.chmod(mode)
                descriptor = os.open(t.folder, os.O_RDONLY)
                t.addCleanup(os.close, descriptor)

                ret = check_search(descriptor, PurePosixPath('a'))

                t.assertIsNone(ret)

        for mode in (0o644, 0o444):
            with t.subTest('refuses a folder', mode=oct(mode)):
                t.folder.chmod(mode)
                descriptor = os.open(t.folder, os.O_RDONLY)
                t.addCleanup(os.close, descriptor)

                with t.assertRaises(ValueError) as caught:
                    check_search(descriptor, PurePosixPath('a'))

                t.assertEqual(
                    str(caught.exception),
                    'folder a is not searchable; give the folder search '
                    'permission',
                )

        with t.subTest('keeps the cause of another error'):
            closed = os.open('/', os.O_RDONLY)
            os.close(closed)

            with t.assertRaises(OSError) as caught:
                check_search(closed, PurePosixPath('a'))

            t.assertEqual(
                str(caught.exception), "[Errno 9] Bad file descriptor: '.'"
            )


class PlanFolderTests(TestCase):
    """Integration tests for video_library.files.PlanFolder."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.root = Path(folder.name) / 'plan'
        t.plan_folder = PlanFolder(t.root)

    def test_write(t) -> None:
        with t.subTest('writes the files and the preview with mode 664'):
            t.plan_folder.write(
                {'plan.tsv': 'rows\n'}, preview={'shows/x/INFO.yaml': 'a\n'}
            )
            t.assertEqual((t.root / 'plan.tsv').read_text(), 'rows\n')
            info = t.root / 'preview' / 'shows' / 'x' / 'INFO.yaml'
            t.assertEqual(info.read_text(), 'a\n')
            t.assertEqual(info.stat().st_mode & 0o777, 0o664)
            t.assertEqual(info.parent.stat().st_mode & 0o777, 0o775)

        with t.subTest('replaces an older preview'):
            t.plan_folder.write({}, preview={'movies/y/INFO.yaml': 'b\n'})
            ret = sorted(
                str(path.relative_to(t.root))
                for path in t.root.rglob('*')
                    if path.is_file()
            )  # fmt: skip
            t.assertEqual(ret, ['plan.tsv', 'preview/movies/y/INFO.yaml'])

        with t.subTest('replaces a link at the path of a plan file'):
            linked = t.root.parent / 'linked.tsv'
            linked.write_text('old\n')
            (t.root / 'plan.tsv').unlink()
            (t.root / 'plan.tsv').symlink_to(linked)

            t.plan_folder.write({'plan.tsv': 'new\n'}, preview={})

            t.assertEqual(linked.read_text(), 'old\n')
            t.assertFalse((t.root / 'plan.tsv').is_symlink())
            t.assertEqual((t.root / 'plan.tsv').read_text(), 'new\n')

        with t.subTest('keeps the old file whole until the new one is whole'):
            old = t.root.parent / 'old.tsv'
            old.hardlink_to(t.root / 'plan.tsv')

            t.plan_folder.write({'plan.tsv': 'newer\n'}, preview={})

            t.assertEqual(old.read_text(), 'new\n')
            t.assertEqual((t.root / 'plan.tsv').read_text(), 'newer\n')

        with t.subTest('names a plan file that is a folder'):
            held = t.root.parent / 'held'
            (held / 'plan.tsv').mkdir(parents=True)

            with t.assertRaises(IsADirectoryError) as caught:
                PlanFolder(held).write({'plan.tsv': 'rows\n'}, preview={})

            t.assertEqual(
                str(caught.exception),
                f"[Errno 21] Is a directory: '{held / 'plan.tsv'}'",
            )
            t.assertEqual(sorted(held.iterdir()), [held / 'plan.tsv'])

        with t.subTest('replaces a file at the path of a preview folder'):
            older = t.root.parent / 'older'
            (older / 'preview').mkdir(parents=True)
            (older / 'preview' / 'shows').touch()
            (older / 'plan.tsv').touch()

            PlanFolder(older).write({}, preview={'shows/INFO.yaml': 'a\n'})

            info = older / 'preview' / 'shows' / 'INFO.yaml'
            t.assertEqual(info.read_text(), 'a\n')

        with t.subTest('keeps the group bit of a shared parent folder'):
            shared = t.root.parent / 'shared'
            shared.mkdir()
            shared.chmod(0o2775)
            plan_folder = PlanFolder(shared / 'plan')
            plan_folder.write({}, preview={'shows/x/INFO.yaml': ''})
            info = shared / 'plan' / 'preview' / 'shows' / 'x'
            t.assertTrue(info.stat().st_mode & stat.S_ISGID)

        with t.subTest('raises ValueError on a path that leaves the folder'):
            with t.assertRaises(ValueError) as caught:
                t.plan_folder.write({}, preview={'../escape.txt': ''})
            t.assertEqual(
                str(caught.exception), 'path leaves the plan: ../escape.txt'
            )

    def test_keeps_the_mode_of_a_folder_that_exists(t) -> None:
        t.root.mkdir()
        t.root.chmod(0o700)

        t.plan_folder.write({'plan.tsv': 'rows\n'}, preview={'.nomedia': ''})

        t.assertEqual(stat.S_IMODE(t.root.stat().st_mode), 0o700)
        preview = t.root / 'preview'
        t.assertEqual(preview.stat().st_mode & 0o777, 0o775)

    @patch('video_library.files.shutil.rmtree', autospec=True)
    def test_keeps_the_mode_of_a_preview_folder_that_stays(
        t, removal: Any
    ) -> None:
        preview = t.root / 'preview'
        preview.mkdir(parents=True)
        preview.chmod(0o700)
        (t.root / 'plan.tsv').touch()

        t.plan_folder.write({}, preview={'.nomedia': ''})

        removal.assert_called_once()
        t.assertEqual(stat.S_IMODE(preview.stat().st_mode), 0o700)

    def test_shares_a_new_folder(t) -> None:
        t.root.parent.chmod(0o2700)
        t.addCleanup(os.umask, os.umask(0o077))

        t.plan_folder.write({'plan.tsv': 'rows\n'}, preview={}, new=True)

        t.assertEqual(stat.S_IMODE(t.root.stat().st_mode), 0o2775)

    def test_refuses_a_file_at_the_plan_folder(t) -> None:
        t.root.touch()

        with t.assertRaises(FileExistsError) as caught:
            t.plan_folder.write({}, preview={})

        t.assertEqual(
            str(caught.exception), f"[Errno 17] File exists: '{t.root}'"
        )

    def test_refuses_a_folder_in_the_place_of_a_new_one(t) -> None:
        outside = t.root.parent / 'outside'
        moved = t.root.parent / 'moved'

        def swap_for_a_folder() -> None:
            t.root.rename(moved)
            outside.rename(t.root)

        def swap_for_a_link() -> None:
            t.root.rename(moved)
            t.root.symlink_to(outside)

        for label, step, text in (
            ('another folder', swap_for_a_folder,
             (f'bad plan folder {t.root}: another folder took its place; '
              'run the command again')),
            ('a link', swap_for_a_link,
             f"[Errno 20] Not a directory: '{t.root}'"),
        ):  # fmt: skip
            with t.subTest(label):
                outside.mkdir()
                (outside / 'letter.txt').write_text('a\n')
                outside.chmod(0o700)

                with (
                    before_open(step),
                    t.assertRaises((ValueError, OSError)) as caught,
                ):
                    t.plan_folder.write({'plan.tsv': 'rows\n'}, preview={})

                t.assertEqual(str(caught.exception), text)
                t.assertEqual(os.listdir(t.root), ['letter.txt'])
                t.assertEqual(stat.S_IMODE(t.root.stat().st_mode), 0o700)
                rmtree(t.root.resolve())
                rmtree(moved)

    def test_removes_only_its_own_files(t) -> None:
        other, moved = t.root.parent / 'other', t.root.parent / 'moved'
        files = {'plan.tsv': 'a\n', 'PLAN.txt': 'a\n'}
        preview = {'shows/x/INFO.yaml': 'a\n', 'shows/x/README.md': 'a\n'}

        def add_nothing() -> None:
            pass

        def add_a_file() -> None:
            (t.root / 'letter.txt').write_text('mine\n')

        def add_a_plan_file() -> None:
            (t.root / 'PLAN.txt').write_text('mine\n')

        def add_a_preview_file() -> None:
            (t.root / 'preview' / 'letter.txt').write_text('mine\n')

        def swap_the_folder() -> None:
            other.mkdir()
            (other / 'plan.tsv').write_text('mine\n')
            t.root.rename(moved)
            other.rename(t.root)

        for label, name, step, kept in (
            ('the folder goes', 'README.md', add_nothing, None),
            ('a file of another program', 'README.md', add_a_file,
             ['letter.txt']),
            ('another file at the name of the failed one', 'PLAN.txt',
             add_a_plan_file, ['PLAN.txt']),
            ('another file in preview', 'README.md', add_a_preview_file,
             ['preview', 'preview/letter.txt']),
            ('another folder', 'README.md', swap_the_folder, ['plan.tsv']),
        ):  # fmt: skip
            with t.subTest(label):
                with (
                    before_file(name, step),
                    t.assertRaisesRegex(OSError, 'No space left on device'),
                ):
                    PlanFolder(t.root).write(files, preview, new=True)

                t.assertEqual(t.root.exists(), kept is not None)
                left = sorted(
                    str(path.relative_to(t.root)) for path in t.root.rglob('*')
                )
                t.assertEqual(left, kept or [])
                rmtree(t.root, ignore_errors=True)
        t.assertEqual(os.listdir(moved), [])

    def test_notes_that_a_folder_with_another_file_stays(t) -> None:
        def add_a_file() -> None:
            (t.root / 'letter.txt').write_text('mine\n')

        files = {'plan.tsv': 'a\n', 'PLAN.txt': 'a\n'}
        with (
            before_file('PLAN.txt', add_a_file),
            t.assertRaises(OSError) as caught,
        ):
            t.plan_folder.write(files, preview={}, new=True)

        t.assertEqual(
            getattr(caught.exception, '__notes__', []),
            [
                (
                    f'note: the folder {t.root} stays, because it holds '
                    'another file; give the next run a new folder'
                )
            ],
        )
        t.assertEqual(os.listdir(t.root), ['letter.txt'])

    def test_removes_a_file_after_a_failed_flush_of_its_folder(t) -> None:
        fsync = os.fsync

        def stand_in(descriptor: int) -> None:
            if stat.S_ISDIR(os.fstat(descriptor).st_mode):
                raise OSError(5, 'Input/output error')
            fsync(descriptor)

        with (
            patch(
                'video_library.wholefile.os.fsync',
                autospec=True,
                side_effect=stand_in,
            ),
            t.assertRaisesRegex(OSError, 'the flush of its folder failed'),
        ):
            t.plan_folder.write({'plan.tsv': 'a\n'}, preview={}, new=True)

        t.assertFalse(t.root.exists())

    def test_removes_a_new_folder_that_does_not_open(t) -> None:
        full = OSError(24, 'Too many open files')

        with (
            patch(
                'video_library.files._open_folder',
                autospec=True,
                side_effect=full,
            ),
            t.assertRaises(OSError),
        ):
            t.plan_folder.write({'plan.tsv': 'a\n'}, preview={}, new=True)

        t.assertFalse(t.root.exists())

    def test_stops_at_a_folder_of_another_account(t) -> None:
        preview = t.root / 'preview'
        t.plan_folder.write({'plan.tsv': 'old\n'}, preview={'.nomedia': ''})
        before = sorted(t.root.rglob('*'))

        for noun, folder in (('folder', t.root), ('preview folder', preview)):
            with t.subTest(noun):
                with (
                    other_fact(folder, stat.ST_UID),
                    t.assertRaises(ValueError) as caught,
                ):
                    t.plan_folder.write(
                        {'plan.tsv': 'new\n', 'PLAN.txt': 'new\n'}, preview={}
                    )

                t.assertEqual(
                    str(caught.exception),
                    f'bad plan folder {t.root}: another account owns the '
                    f'{noun}; give a new folder',
                )
                t.assertEqual((t.root / 'plan.tsv').read_text(), 'old\n')
                t.assertEqual(sorted(t.root.rglob('*')), before)

    def test_stops_at_a_preview_without_a_plan(t) -> None:
        letter = t.root / 'preview' / 'letter.txt'
        letter.parent.mkdir(parents=True)
        letter.write_text('mine\n')

        with t.assertRaises(ValueError) as caught:
            t.plan_folder.write(
                {'plan.tsv': 'rows\n'}, preview={'.nomedia': ''}
            )

        t.assertEqual(
            str(caught.exception),
            f'bad plan folder {t.root}: a preview folder without plan.tsv; '
            'give a new folder, or remove the preview folder',
        )
        t.assertEqual(sorted(t.root.rglob('*')), [letter.parent, letter])

    def test_removes_the_old_preview_before_the_first_plan_file(t) -> None:
        t.plan_folder.write({'plan.tsv': 'old\n'}, preview={'.nomedia': ''})

        with (
            before_file('PLAN.txt', lambda: None),
            t.assertRaisesRegex(OSError, 'No space left on device'),
        ):
            t.plan_folder.write(
                {'plan.tsv': 'new\n', 'PLAN.txt': 'new\n'}, preview={}
            )

        t.assertEqual(os.listdir(t.root), ['plan.tsv'])

    def test_refuses_a_linked_folder(t) -> None:
        outside = t.root.parent / 'outside'
        outside.mkdir()
        for folder in ('preview', 'preview/shows', 'preview/shows/x'):
            with t.subTest(folder):
                link = t.root / folder
                link.parent.mkdir(parents=True)
                link.symlink_to(outside)

                with t.assertRaises(ValueError) as caught:
                    t.plan_folder.write(
                        {'plan.tsv': 'rows\n'},
                        preview={'shows/x/INFO.yaml': 'a\n'},
                    )

                t.assertEqual(
                    str(caught.exception),
                    f'bad plan folder {t.root}: folder {folder} is a '
                    'symbolic link; put the folder itself in place of the '
                    'link',
                )
                t.assertTrue(link.is_symlink())
                t.assertEqual(sorted(outside.iterdir()), [])
                t.assertFalse((t.root / 'plan.tsv').exists())
            rmtree(t.root)

    def test_refuses_a_folder_on_another_device(t) -> None:
        shows = t.root / 'preview' / 'shows'
        shows.mkdir(parents=True)
        device = other_device(shows)

        with device, t.assertRaises(ValueError) as caught:
            t.plan_folder.write(
                {'plan.tsv': 'rows\n'}, preview={'shows/INFO.yaml': 'a\n'}
            )

        t.assertEqual(
            str(caught.exception),
            f'bad plan folder {t.root}: other device: preview/shows; put '
            'the folder on the device of the folder above it',
        )
        t.assertEqual(sorted(t.root.rglob('*')), [t.root / 'preview', shows])

    def test_refuses_a_linked_preview_folder_without_a_file(t) -> None:
        outside = t.root.parent / 'outside'
        outside.mkdir()
        t.root.mkdir()
        (t.root / 'preview').symlink_to(outside)

        with t.assertRaisesRegex(ValueError, ': folder preview is a symbol'):
            t.plan_folder.write({}, preview={})

    def test_refuses_a_folder_that_a_link_replaces(t) -> None:
        outside = t.root.parent / 'outside'
        for folder in ('preview', 'preview/shows', 'preview/shows/x'):
            with t.subTest(folder):
                outside.mkdir(mode=0o700)
                swap = link_after_removal(t.root / folder, outside)

                with swap, t.assertRaises(ValueError) as caught:
                    t.plan_folder.write(
                        {}, preview={'shows/x/INFO.yaml': 'a\n'}
                    )

                t.assertEqual(
                    str(caught.exception),
                    f'bad plan folder {t.root}: folder {folder} is a '
                    'symbolic link; put the folder itself in place of the '
                    'link',
                )
                t.assertEqual(sorted(outside.iterdir()), [])
                t.assertEqual(outside.stat().st_mode & 0o777, 0o700)
            rmtree(t.root)
            rmtree(outside)

    def test_names_the_whole_path_of_a_folder_that_does_not_open(t) -> None:
        # The name is too long for a folder.
        folder = 'x' * 256
        preview = t.root / 'preview'
        preview.mkdir(parents=True)

        with t.assertRaises(OSError) as caught:
            t.plan_folder.write(
                {'plan.tsv': 'rows\n'}, preview={f'{folder}/INFO.yaml': ''}
            )

        t.assertEqual(
            str(caught.exception),
            f"[Errno 36] File name too long: '{preview / folder}'",
        )
        t.assertEqual(sorted(t.root.iterdir()), [preview])

    def test_writes_into_the_folder_that_it_opened(t) -> None:
        for label, folder, name, files, preview in (
            ('a plan file', '', 'plan.tsv', {'plan.tsv': 'a\n'}, {}),
            ('a preview file', 'preview/shows', 'x/INFO.yaml', {},
             {'shows/x/INFO.yaml': 'a\n'}),
        ):  # fmt: skip
            with t.subTest(label):
                base = t.root.parent / label
                outside, moved = base / 'outside', base / 'moved'
                (outside / 'x').mkdir(parents=True)
                plan_folder = PlanFolder(base / 'plan')
                swap = link_before_write(
                    base / 'plan' / folder, moved, outside
                )

                with swap:
                    plan_folder.write(files, preview=preview)

                t.assertEqual(sorted(outside.rglob('*')), [outside / 'x'])
                t.assertEqual((moved / name).read_text(), 'a\n')

    def test_writes_into_a_plan_folder_that_is_a_link(t) -> None:
        named = t.root.parent / 'named'
        named.mkdir()
        t.root.symlink_to(named)

        t.plan_folder.write({'plan.tsv': 'rows\n'}, preview={'.nomedia': ''})

        t.assertEqual((named / 'plan.tsv').read_text(), 'rows\n')
        t.assertEqual((named / 'preview' / '.nomedia').read_text(), '')

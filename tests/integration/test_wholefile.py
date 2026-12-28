"""Tests of the writer module, and the guard that no other module of the
package writes a file.
"""

import ast
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from resource import RLIMIT_FSIZE, getrlimit, setrlimit
from signal import SIGALRM, alarm, signal
from socket import AF_UNIX, socket
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

import video_library
from video_library.wholefile import (
    BadTarget,
    append_flushed,
    file_state,
    read_regular,
    write_new,
)

PACKAGE = Path(video_library.__file__).parent
WRITER = 'wholefile.py'
# Each write outside the writer, with its reason.
EXCEPTIONS = {
    ('apply.py', 'DriveRun._write_partial'): (
        'It makes the scratch file of a create row on the drive. A write '
        'on the drive is a step of the journal, not a file of the tool.'
    ),
    ('drive_writer.py', 'DriveWriter._scratch_file'): (
        'It makes an empty file of the rename probe on the drive, and the '
        'probe removes it.'
    ),
}
WRITE_CALLS = frozenset(
    (
        'write_text', 'write_bytes', 'touch', 'mkstemp',
        'TemporaryFile', 'SpooledTemporaryFile',
        'NamedTemporaryFile', 'copyfile', 'copyfileobj', 'copy2', 'copytree',
    )
)  # fmt: skip
# The last name alone does not tell these calls from a copy of a dict.
SHUTIL_CALLS = frozenset(('copy', 'move', 'shutil.copy', 'shutil.move'))
# An os.open for a write names one of these flags.
WRITE_FLAGS = frozenset(
    ('O_WRONLY', 'O_RDWR', 'O_CREAT', 'O_APPEND', 'O_TRUNC', 'O_TMPFILE')
)


class WriteNewTests(TestCase):
    """Integration tests for video_library.wholefile.write_new."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.folder = Path(folder.name)
        t.descriptor = os.open(folder.name, os.O_RDONLY)
        t.addCleanup(os.close, t.descriptor)

    def test_writes_a_file_with_the_longest_name(t) -> None:
        name = 'x' * 255

        write_new(name, b'data', 0o600, t.descriptor)

        file = t.folder / name
        t.assertEqual(file.read_bytes(), b'data')
        t.assertEqual(file.stat().st_mode & 0o777, 0o600)

    def test_refuses_a_taken_name(t) -> None:
        (t.folder / 'file').write_bytes(b'old')
        (t.folder / 'link').symlink_to('file')
        (t.folder / 'dangling').symlink_to('nothing')
        for name in ('file', 'link', 'dangling'):
            with t.subTest(name):
                with t.assertRaises(FileExistsError):
                    write_new(name, b'new', 0o600, t.descriptor)

                t.assertEqual((t.folder / 'file').read_bytes(), b'old')
                t.assertFalse((t.folder / 'nothing').exists())

    def test_leaves_no_part_of_a_failed_write(t) -> None:
        with (
            t.assertRaisesRegex(OSError, 'File too large'),
            most_file_bytes(100),
        ):
            write_new('file', b'x' * 200, 0o600, t.descriptor)

        t.assertEqual(list(t.folder.iterdir()), [])

    @patch.object(os, 'fsync', autospec=True, side_effect=OSError('no flush'))
    def test_leaves_no_file_of_a_failed_flush(t, fsync: MagicMock) -> None:
        with t.assertRaisesRegex(OSError, 'no flush'):
            write_new('file', b'data', 0o600, t.descriptor, flush=True)

        t.assertEqual(list(t.folder.iterdir()), [])


@contextmanager
def most_file_bytes(count: int) -> Iterator[None]:
    """Let this process write at most `count` bytes to a file, for the
    length of a `with` block."""
    soft, hard = getrlimit(RLIMIT_FSIZE)
    setrlimit(RLIMIT_FSIZE, (count, hard))
    try:
        yield
    finally:
        setrlimit(RLIMIT_FSIZE, (soft, hard))


class WriterTests(TestCase):
    """The guard on the modules of the package video_library. It cannot
    see a flag, a mode or a function that only a run knows, such as flags
    from another module."""

    def test_modules(t) -> None:
        found = {
            (str(path.relative_to(PACKAGE)), place)
            for path in PACKAGE.rglob('*.py')
                if path.name != WRITER
                and 'tests' not in path.relative_to(PACKAGE).parts
            for place in write_places(ast.parse(path.read_text()))
        }  # fmt: skip

        t.assertEqual(found, set(EXCEPTIONS))

    def test_write_places(t) -> None:
        for source in (
            "path.write_text('x')",
            "path.write_bytes(b'x')",
            "path.open('ab')",
            "path.open(mode='r+')",
            'path.open(mode)',
            "open(path, 'w')",
            "open(path, mode='x')",
            'open(path, mode)',
            "os.fdopen(descriptor, 'wb')",
            "fdopen(descriptor, 'a')",
            'os.open(path, os.O_RDWR)',
            'os_open(path, FLAGS | O_CREAT)',
            'from os import O_WRONLY as FLAG',
            'path.touch()',
            'mkstemp(dir=folder)',
            'TemporaryFile(dir=folder)',
            'SpooledTemporaryFile(dir=folder)',
            'NamedTemporaryFile(dir=folder)',
            'shutil.copyfile(old, new)',
            'shutil.copyfileobj(source, target)',
            'shutil.copy(old, new)',
            'shutil.copy2(old, new)',
            'shutil.copytree(old, new)',
            'shutil.move(old, new)',
            'move(old, new)',
        ):
            with t.subTest(source, kind='a write'):
                tree = ast.parse(f'class A:\n def b(t):\n  {source}')

                ret = list(write_places(tree))

                t.assertEqual(ret, ['A.b'])
        for source in (
            'path.open()',
            "path.open('rb')",
            'open(path)',
            'words.copy()',
            "open(path, 'r', encoding='utf-8')",
            "os.fdopen(descriptor, 'rb', closefd=False)",
            'os.open(path, os.O_RDONLY | flags, dir_fd=folder)',
        ):
            with t.subTest(source, kind='a read'):
                ret = list(write_places(ast.parse(source)))

                t.assertEqual(ret, [])


def write_places(node: ast.AST, place: str = '') -> Iterator[str]:
    """Yield the class and function path of each write of a file in the
    syntax tree `node`, which lies at `place`."""
    for child in ast.iter_child_nodes(node):
        if writes(child):
            yield place
        if isinstance(child, ast.ClassDef | ast.FunctionDef):
            yield from write_places(child, f'{place}.{child.name}'.strip('.'))
        else:
            yield from write_places(child, place)


def writes(node: ast.AST) -> bool:
    """Return whether `node` itself writes a file: a call that writes,
    makes or copies a file, an open in a write mode, or the name of a
    write flag."""
    if isinstance(node, ast.alias):
        return node.name in WRITE_FLAGS
    if not isinstance(node, ast.Call):
        return name_of(node) in WRITE_FLAGS
    name = name_of(node.func)
    return (
        name in WRITE_CALLS
        or ast.unparse(node.func) in SHUTIL_CALLS
        or (name in ('open', 'fdopen') and mode_writes(node))
    )


def name_of(node: ast.AST) -> str:
    """Return the last name of a name or an attribute, or no text."""
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ''


def mode_writes(call: ast.Call) -> bool:
    """Return whether the mode of an open is a write mode. A mode that is
    not a text in the source counts as one."""
    if ast.unparse(call.func) == 'os.open':
        # It takes flags, not a mode.
        return False
    # The mode is the first argument of a path method, and the second one
    # of open and of fdopen.
    path_method = isinstance(call.func, ast.Attribute) and (
        call.func.attr == 'open'
    )
    modes = [word.value for word in call.keywords if word.arg == 'mode']
    modes += call.args[0 if path_method else 1 :][:1]
    return any(
        not isinstance(mode, ast.Constant)
        or set(str(mode.value)) & set('wax+')
        for mode in modes
    )


def stop_the_wait(*_: object) -> None:
    """Raise at the alarm of a test."""
    raise TimeoutError('the read waits')


class AppendFlushedTests(TestCase):
    """Integration tests for video_library.wholefile.append_flushed."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.folder = Path(folder.name)
        t.path = t.folder / 'journal.tsv'

    def test_appends_the_data(t) -> None:
        t.addCleanup(os.umask, os.umask(0o077))
        with t.subTest('makes a new file with mode 664'):
            state = append_flushed(t.path, b'first\n', 'journal', None)

            t.assertEqual(t.path.read_bytes(), b'first\n')
            t.assertEqual(t.path.stat().st_mode & 0o777, 0o664)
            t.assertEqual(state, file_state(t.path))

        with t.subTest('appends to a file and keeps its mode'):
            t.path.write_bytes(b'first\n')
            t.path.chmod(0o600)

            state = append_flushed(
                t.path, b'second\n', 'journal', file_state(t.path)
            )

            t.assertEqual(t.path.read_bytes(), b'first\nsecond\n')
            t.assertEqual(t.path.stat().st_mode & 0o777, 0o600)
            t.assertEqual(state, file_state(t.path))

    def test_refuses_a_link(t) -> None:
        target = t.folder / 'target.tsv'
        for label, data in (
            ('a link to no file', None),
            ('a link to a file', b'old\n'),
        ):
            with t.subTest(label):
                if data is not None:
                    target.write_bytes(data)
                t.path.unlink(missing_ok=True)
                t.path.symlink_to(target)

                with t.assertRaises(BadTarget) as caught:
                    append_flushed(
                        t.path, b'line\n', 'journal', file_state(t.path)
                    )

                t.assertEqual(
                    str(caught.exception),
                    f'journal {t.path} is a symbolic link; put the journal '
                    'itself in place of the link',
                )
                left = target.read_bytes() if target.exists() else None
                t.assertEqual(left, data)

    def test_refuses_a_file_that_is_not_regular(t) -> None:
        fifo = t.folder / 'fifo'
        os.mkfifo(fifo)
        listener = socket(AF_UNIX)
        t.addCleanup(listener.close)
        listener.bind(str(t.folder / 'socket'))
        for path in (
            fifo, t.folder / 'socket', t.folder, Path('/dev/null')
        ):  # fmt: skip
            with t.subTest(path.name):
                with t.assertRaises(BadTarget) as caught:
                    append_flushed(
                        path, b'line\n', 'journal', file_state(path)
                    )

                t.assertEqual(
                    str(caught.exception),
                    f'journal {path} is not a regular file; give a regular '
                    'file',
                )


class ReadRegularTests(TestCase):
    """Integration tests for video_library.wholefile.read_regular."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.folder = Path(folder.name)
        t.path = t.folder / 'journal.tsv'

    def test_reads_the_whole_file(t) -> None:
        t.path.write_bytes(b'first\nsecond\n')
        ret = read_regular(t.path, 'journal', 13)
        t.assertEqual(ret, b'first\nsecond\n')

    def test_refuses_a_link(t) -> None:
        for label, target in (
            ('a link to no file', t.folder / 'missing'),
            ('a link to a file', t.folder / 'target.tsv'),
        ):
            with t.subTest(label):
                (t.folder / 'target.tsv').write_bytes(b'line\n')
                t.path.unlink(missing_ok=True)
                t.path.symlink_to(target)

                with t.assertRaises(BadTarget) as caught:
                    read_regular(t.path, 'journal', 13)

                t.assertEqual(
                    str(caught.exception),
                    f'journal {t.path} is a symbolic link; put the journal '
                    'itself in place of the link',
                )

    def test_names_a_link_loop_above_the_path(t) -> None:
        (t.folder / 'a').symlink_to('b')
        (t.folder / 'b').symlink_to('a')
        (t.folder / 'to-a').symlink_to('a')
        for label, folder, path in (
            ('the folder of the path', 'a', 'a/journal.tsv'),
            ('a folder further up', 'a', 'a/c/journal.tsv'),
            ('a link to the loop', 'to-a', 'to-a/journal.tsv'),
        ):
            with t.subTest(label):
                with t.assertRaises(BadTarget) as caught:
                    read_regular(t.folder / path, 'journal', 13)

                t.assertEqual(
                    str(caught.exception),
                    f'folder {t.folder / folder} of journal '
                    f'{t.folder / path} is a link loop or crosses too many '
                    'links; give a journal path without it',
                )

    def test_refuses_a_file_that_is_not_regular(t) -> None:
        # No process writes to the FIFO, so an open with a block waits. The
        # alarm turns the wait into an error.
        t.addCleanup(signal, SIGALRM, signal(SIGALRM, stop_the_wait))
        t.addCleanup(alarm, 0)
        alarm(10)
        fifo = t.folder / 'fifo'
        os.mkfifo(fifo)
        listener = socket(AF_UNIX)
        t.addCleanup(listener.close)
        listener.bind(str(t.folder / 'socket'))
        for path in (
            fifo, t.folder / 'socket', t.folder, Path('/dev/null')
        ):  # fmt: skip
            with t.subTest(path.name):
                with t.assertRaises(BadTarget) as caught:
                    read_regular(path, 'journal', 13)

                t.assertEqual(
                    str(caught.exception),
                    f'journal {path} is not a regular file; give a regular '
                    'file',
                )

    def test_refuses_a_file_over_the_limit(t) -> None:
        t.path.write_bytes(b'line\n')

        with t.assertRaises(BadTarget) as caught:
            read_regular(t.path, 'journal', 4)

        t.assertEqual(
            str(caught.exception),
            f'journal {t.path} holds more than 4 bytes; give a journal of '
            'at most 4 bytes',
        )

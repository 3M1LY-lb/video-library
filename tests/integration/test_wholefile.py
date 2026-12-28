"""Tests of the file writer, and the guard on each write and each change of a
folder: 1 module changes the drive, 1 module writes the files of the tool, and
each other place has a reason in `EXCEPTIONS`.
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
WRITERS = frozenset(('wholefile.py', 'drive_writer.py'))
# Each change outside the 2 writers, with its reason. None takes a step of
# a plan.
EXCEPTIONS = {
    ('batch.py', 'SaveFile.make'): 'It writes a new save file of a listing.',
    ('files.py', 'PlanFolder._file'): 'It writes a file of the plan folder.',
    ('files.py', 'PlanFolder._make'): 'It makes the plan folder.',
    ('files.py', 'PlanFolder._remove_folder'): (
        'It removes the empty plan folder of a stopped write.'
    ),
    ('files.py', 'PlanFolder._write'): (
        'It removes the old `preview` folder of the plan folder.'
    ),
    ('files.py', 'PlanFolder._folder'): (
        'It makes the folders of a preview file.'
    ),
    ('journal.py', 'Journal.record'): 'It appends a line to the journal.',
    ('scan_table.py', 'ScanTable.save'): 'It writes the table of a scan.',
    ('tidy.py', '_Tidy.write'): (
        'It makes the folder of the tidy output, and writes its files.'
    ),
    ('text_copy.py', 'TextCopy._make_folder'): (
        'It makes the folder of the text copies.'
    ),
    ('text_copy.py', 'TextCopy._write'): (
        'It writes a text copy, and makes its folders.'
    ),
    ('tmdb.py', 'Cache._make'): 'It makes the folders of the lookup cache.',
    ('tmdb.py', 'Cache._remove'): 'It removes 1 entry of the lookup cache.',
    ('tmdb.py', 'Cache.take'): 'It writes 1 entry of the lookup cache.',
    ('tmdb.py', 'Pins.write'): 'It writes the pin file of the lookup.',
}
WRITE_CALLS = frozenset(
    (
        'write_text', 'write_bytes', 'touch', 'mkstemp',
        'TemporaryFile', 'SpooledTemporaryFile',
        'NamedTemporaryFile', 'copyfile', 'copyfileobj', 'copy2', 'copytree',
        'write_new', 'rename', 'unlink', 'rmdir', 'mkdir', 'makedirs',
        'rmtree', 'symlink_to', 'hardlink_to', 'renames', 'removedirs',
        'chmod', 'chown', 'utime', 'mkfifo', 'mknod', 'ftruncate',
        'write_whole', 'append_flushed',
    )
)  # fmt: skip
# The last name alone does not tell these calls from a call of a dict, of a
# list, or of a text.
FULL_CALLS = frozenset(
    (
        'copy', 'move', 'shutil.copy', 'shutil.move', 'os.replace',
        'os.remove', 'os.link', 'os.symlink', 'os.truncate',
    )
)  # fmt: skip
# An os.open for a write names one of these flags.
WRITE_FLAGS = frozenset(
    ('O_WRONLY', 'O_RDWR', 'O_CREAT', 'O_APPEND', 'O_TRUNC', 'O_TMPFILE')
)
# `posix` holds the calls of `os` under a second name.
WRITE_NAMES = WRITE_FLAGS | {'posix'}
# `FULL_CALLS` names a call by its module, so an import that hides the name of
# the module counts as a write.
WRITE_MODULES = frozenset(('os', 'shutil'))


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
    """The guard on the modules of the package video_library. It finds only
    the calls that the sets of this module name. It passes over a call that
    only a run knows, such as a function bound to another name, or flags from
    another module. It also passes over the method `replace` of a path, because
    a text has the same method."""

    def test_modules(t) -> None:
        found = {
            (str(path.relative_to(PACKAGE)), place)
            for path in PACKAGE.rglob('*.py')
                if path.name not in WRITERS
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
            'path.rename(new)',
            'os.rename(old, new)',
            'path.unlink(missing_ok=True)',
            'os.unlink(name, dir_fd=folder)',
            'path.rmdir()',
            'os.mkdir(name, dir_fd=folder)',
            'os.makedirs(path)',
            'shutil.rmtree(path)',
            'path.symlink_to(old)',
            'path.hardlink_to(old)',
            'write_new(name, data, mode, folder)',
            'os.replace(old, new)',
            'os.remove(path)',
            'os.link(old, new)',
            'os.symlink(old, new)',
            'os.truncate(path, 0)',
            'os.ftruncate(file, 0)',
            'os.renames(old, new)',
            'os.removedirs(path)',
            'path.chmod(0o644)',
            'os.chown(path, 0, 0)',
            'os.utime(path)',
            'os.mkfifo(path)',
            'os.mknod(path)',
            'from os import unlink as u',
            'from os import remove',
            'from .noreplace import rename as put',
            "write_whole(path, b'x', 'table')",
            "append_flushed(path, b'x', 'journal', None)",
            'import os as system',
            'import shutil as files',
            'from os import *',
            'from shutil import *',
            'import posix',
            'from posix import remove',
            'posix.remove(path)',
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
            "text.replace('a', 'b')",
            'words.remove(word)',
            'from os import unlink',
            'from os import stat as facts',
            'import os, shutil',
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
    """Return whether `node` itself writes a file or changes a folder: a call
    that writes, makes, copies, renames or removes a file or a folder, an
    open in a write mode, the name of a write flag or of `posix`, or an import
    that hides such a call."""
    if isinstance(node, ast.alias):
        is_renamed = node.asname is not None and node.name in WRITE_MODULES
        return is_renamed or node.name in WRITE_NAMES
    if isinstance(node, ast.ImportFrom):
        return any(hides_write(node.module, name) for name in node.names)
    if not isinstance(node, ast.Call):
        return name_of(node) in WRITE_NAMES
    name = name_of(node.func)
    return (
        name in WRITE_CALLS
        or ast.unparse(node.func) in FULL_CALLS
        or (name in ('open', 'fdopen') and mode_writes(node))
    )


def hides_write(module: str | None, name: ast.alias) -> bool:
    """Return whether an import gives a call that writes a name that the
    guard does not find at the call."""
    if module == 'posix' or (module in WRITE_MODULES and name.name == '*'):
        return True
    if name.asname and name.name in WRITE_CALLS:
        return True
    return f'{module}.{name.name}' in FULL_CALLS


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

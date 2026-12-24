"""Tests of the stream reader with a fake reader program, and the guard that
no other module of the package starts a program.
"""

import ast
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

import video_library
from video_library.stream_reader import (
    _COMMAND,
    ReaderStop,
    StreamReader,
)

PACKAGE = Path(video_library.__file__).parent
# Modules that start programs, and the functions of os that do.
START_MODULES = frozenset(('subprocess', 'multiprocessing', 'pty'))
START_CALLS = re.compile('(exec|spawn|posix_spawn|fork|popen|system)')
SRC = 'video_library.stream_reader'
PYTHON = Path('/usr/bin/python3')
# The sandbox holds no Python, so a fake reader that is a script needs
# this 1 more bind.
WITH_PYTHON = _COMMAND.replace(
    '--remount-ro /',
    f'--ro-bind {PYTHON.resolve()} {PYTHON} --remount-ro /',
)
needs_sandbox = skipUnless(
    Path('/usr/bin/bwrap').is_file() and PYTHON.is_file(),
    'the host has no /usr/bin/bwrap or no /usr/bin/python3',
)


class StarterTests(TestCase):
    """The guard on the modules of the package video_library. It cannot
    see a start behind a name that only a run knows, such as an import by
    a computed name or an alias of the module os."""

    def test_modules(t) -> None:
        found = {
            str(path.relative_to(PACKAGE))
            for path in PACKAGE.rglob('*.py')
                if 'tests' not in path.relative_to(PACKAGE).parts
                and any(map(starts, ast.walk(ast.parse(path.read_text()))))
        }  # fmt: skip

        t.assertEqual(found, {'stream_reader.py'})

    def test_starts(t) -> None:
        for source in (
            'import subprocess',
            'import subprocess as programs',
            'from subprocess import run',
            'import multiprocessing.pool',
            'from pty import spawn',
            'from os import system',
            'from os import execv as start',
            "os.system('true')",
            "os.popen('true')",
            "os.execv('/usr/bin/true', ['true'])",
            "os.spawnv(os.P_WAIT, '/usr/bin/true', ['true'])",
            "os.posix_spawn('/usr/bin/true', ['true'], {})",
            'os.fork()',
            'os.forkpty()',
        ):
            with t.subTest(source, kind='a start'):
                ret = any(map(starts, ast.walk(ast.parse(source))))
                t.assertTrue(ret)
        for source in (
            'import os',
            'from os import open as os_open',
            'os.open(path, os.O_RDONLY)',
            'os.killpg(process, signal)',
            'platform.system()',
            'run(command)',
        ):
            with t.subTest(source, kind='no start'):
                ret = any(map(starts, ast.walk(ast.parse(source))))
                t.assertFalse(ret)


def starts(node: ast.AST) -> bool:
    """Return whether `node` itself names a way to start a program: an
    import of a module that starts one, or such a function of os."""
    if isinstance(node, ast.Import):
        return any(names_starter(alias.name) for alias in node.names)
    if isinstance(node, ast.ImportFrom):
        return names_starter(node.module or '') or (
            node.module == 'os'
            and any(START_CALLS.match(alias.name) for alias in node.names)
        )
    return (
        isinstance(node, ast.Attribute)
        and ast.unparse(node.value) == 'os'
        and START_CALLS.match(node.attr) is not None
    )


def names_starter(module: str) -> bool:
    """Return whether `module` is a module that starts programs, or lies
    in one."""
    return module.partition('.')[0] in START_MODULES


class ProgramTests(TestCase):
    """Integration tests for the program that
    video_library.stream_reader.StreamReader opens."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.program = Path(folder.name) / 'mediainfo'
        t.program.write_text('')
        t.program.chmod(0o755)
        t.reader = StreamReader(str(t.program))

    def test_holds_the_program_open(t) -> None:
        opened = t.program.stat()
        with t.reader as reader:
            t.program.rename(t.program.with_name('old'))
            t.program.write_text('another program')

            ret = os.fstat(reader._program)

            t.assertEqual(ret.st_ino, opened.st_ino)
        with t.assertRaises(OSError):
            os.fstat(reader._program)

    def test_refuses_a_program_that_others_can_write(t) -> None:
        t.program.chmod(0o777)
        with t.assertRaises(ReaderStop), t.reader:
            pass

    def test_does_not_wait_for_a_fifo(t) -> None:
        t.program.unlink()
        os.mkfifo(t.program, 0o755)
        with t.assertRaisesRegex(ReaderStop, 'not a regular file'), t.reader:
            pass


def fake_reader(case: TestCase, body: str) -> StreamReader:
    """Return a reader of a fake program that runs the Python code `body`.
    It stays open until the end of `case`."""
    folder = TemporaryDirectory()
    case.addCleanup(folder.cleanup)
    program = Path(folder.name) / 'mediainfo'
    program.write_text(f'#!{PYTHON} -I\n{body}')
    program.chmod(0o755)
    return case.enterContext(StreamReader(str(program)))


@needs_sandbox
class VersionTests(TestCase):
    """Integration tests for video_library.stream_reader.StreamReader.version
    with a fake reader in the real sandbox."""

    @patch(f'{SRC}._COMMAND', WITH_PYTHON)
    def test_gives_the_version(t) -> None:
        reader = fake_reader(t, "print('MediaInfoLib - v24.01')")
        ret = reader.version
        t.assertEqual(ret, '24.01')

    def test_starts_the_whole_command_as_it_stands(t) -> None:
        reader = t.enterContext(StreamReader('/usr/bin/true'))
        with t.assertRaisesRegex(ReaderStop, 'no version.*: /usr/bin/true$'):
            reader.version

    def test_holds_no_python(t) -> None:
        reader = fake_reader(t, "print('MediaInfoLib - v24.01')")
        with t.assertRaisesRegex(ReaderStop, 'no version.*: prlimit: .*'):
            reader.version

    @patch(f'{SRC}._COMMAND', _COMMAND.replace('--ro-bind-fd', '--absent'))
    def test_stops_when_the_sandbox_lacks_an_option(t) -> None:
        reader = t.enterContext(StreamReader('/usr/bin/true'))
        with t.assertRaisesRegex(ReaderStop, 'sandbox does.*: bwrap: .*--abs'):
            reader.version

    @patch(f'{SRC}._VERSION_SECONDS', 1)
    @patch(f'{SRC}._COMMAND', WITH_PYTHON)
    def test_stops_at_the_time_limit(t) -> None:
        reader = fake_reader(t, 'import time; time.sleep(60)')
        with t.assertRaisesRegex(ReaderStop, 'no version within 10 seconds'):
            reader.version

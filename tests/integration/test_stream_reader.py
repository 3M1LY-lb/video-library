"""Tests of the stream reader with a fake reader program, and the guard that
no other module of the package starts a program.
"""

import ast
import os
import re
import subprocess
import sys
from errno import ENOKEY, ENOSYS
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

import video_library
from video_library.stream_reader import (
    _COMMAND,
    Cause,
    ReaderStop,
    Reading,
    StreamReader,
    _Run,
)
from video_library.streams import StreamRow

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

    @patch(f'{SRC}.KEY_CALLS', {})
    def test_stops_on_a_processor_that_the_tool_does_not_know(t) -> None:
        stop = '^no video was read: the tool knows the call '
        with t.assertRaisesRegex(ReaderStop, stop), t.reader:
            pass


# The start of each fake reader that gives a report.
REPORT = """
import json, os, sys, time

def report(*formats, size=None, **audio):
    general, video, hdr = (*formats, '', '', '')[:3]
    size = str(size or os.stat(sys.argv[2]).st_size)
    print(json.dumps({'media': {'@ref': sys.argv[2], 'track': [
        {'@type': 'General', 'FileSize': size, 'Format': general},
        {'@type': 'Video', 'Format': video, 'HDR_Format': hdr},
        {'@type': 'Audio', **audio},
    ]}}))

def result_of(call, *arguments):
    try:
        return str(call(*arguments))
    except Exception as error:
        return type(error).__name__
"""


def fake_reader(case: TestCase, body: str) -> StreamReader:
    """Return a reader of a fake program that runs the Python code `body`.
    It stays open until the end of `case`."""
    return case.enterContext(StreamReader(fake_program(case, body)))


def fake_program(case: TestCase, body: str) -> str:
    """Return the path of a program that runs the Python code `body`. The
    end of `case` removes it."""
    folder = TemporaryDirectory()
    case.addCleanup(folder.cleanup)
    program = Path(folder.name) / 'mediainfo'
    program.write_text(f'#!{PYTHON} -I\n{body}')
    program.chmod(0o755)
    return str(program)


@needs_sandbox
class VersionTests(TestCase):
    """Integration tests for video_library.stream_reader.StreamReader.test
    with a fake reader in the real sandbox."""

    @patch(f'{SRC}._COMMAND', WITH_PYTHON)
    def test_gives_the_version(t) -> None:
        reader = fake_reader(t, "print('MediaInfoLib - v24.01')")
        reader.test()
        t.assertEqual(reader.version, '24.01')

    def test_starts_the_whole_command_as_it_stands(t) -> None:
        reader = t.enterContext(StreamReader('/usr/bin/true'))
        with t.assertRaisesRegex(ReaderStop, 'no version.*: /usr/bin/true$'):
            reader.test()

    def test_holds_no_python(t) -> None:
        reader = fake_reader(t, "print('MediaInfoLib - v24.01')")
        with t.assertRaisesRegex(ReaderStop, "no version.*: 'prlimit: .*"):
            reader.test()

    @patch(f'{SRC}._COMMAND', _COMMAND.replace('--ro-bind-fd', '--absent'))
    def test_stops_when_the_sandbox_lacks_an_option(t) -> None:
        reader = t.enterContext(StreamReader('/usr/bin/true'))
        with t.assertRaisesRegex(
            ReaderStop, "sandbox does.*: 'bwrap: .*--abs"
        ):
            reader.test()

    @patch(f'{SRC}._VERSION_SECONDS', 1)
    @patch(f'{SRC}._COMMAND', WITH_PYTHON)
    def test_stops_at_the_time_limit(t) -> None:
        reader = fake_reader(t, 'import time; time.sleep(60)')
        with t.assertRaisesRegex(ReaderStop, 'no version within 10 seconds'):
            reader.test()


# The number of the call keyctl, or None. The number of add_key is 2 less.
KEYCTL = {'x86_64': 250, 'aarch64': 219}.get(os.uname().machine)
# A process of its own with a new session keyring, so that no key reaches the
# keyring of the shell. It puts 1 key into that keyring, reads a video in a
# child, and then looks for the key again.
KEYED_RUN = f"""
import os, sys
from ctypes import CDLL, c_long
sys.path.insert(0, {str(PACKAGE.parent)!r})
from video_library import stream_reader

program, video = sys.argv[1:]
call = CDLL(None).syscall
if call(c_long({KEYCTL}), c_long(1), None) < 0:
    sys.exit('no new keyring')
key = call(
    c_long({KEYCTL} - 2), b'user', b'invented', b'text', c_long(4), c_long(-3)
)
child = os.fork()
if not child:
    stream_reader._COMMAND = {WITH_PYTHON!r}
    # With no number to refuse, the filter permits the search of the reader.
    calls = stream_reader._key_calls()
    permitted = calls._replace(numbers=dict.fromkeys(calls.numbers, ()))
    stream_reader._key_calls = lambda: permitted
    with stream_reader.StreamReader(program) as reader:
        print(reader.read(os.open(video, os.O_RDONLY), 'mkv', 8), flush=True)
    os._exit(0)
os.waitpid(child, 0)
found = call(
    c_long({KEYCTL}), c_long(10), c_long(-3), b'user', b'invented', c_long(0)
)
print('kept' if found == key > 0 else 'lost')
"""


@needs_sandbox
@skipUnless(KEYCTL, 'the test does not know the calls of this processor')
class KeyringTests(TestCase):
    """Integration tests for the session keyring of the reader."""

    def test_the_reader_starts_with_an_empty_session_keyring(t) -> None:
        program = fake_program(
            t,
            f'{REPORT}\n'
            'from ctypes import CDLL, c_long, get_errno\n'
            'call = CDLL(None, use_errno=True).syscall\n'
            f'key = call(c_long({KEYCTL}), c_long(10), c_long(-3),'
            ' b"user", b"invented", c_long(0))\n'
            'report("AVI", "key" if key > 0 else str(get_errno()))',
        )
        video = Path(program).with_name('film.x.2001.mkv')
        video.write_text('Matroska')

        ret = subprocess.run(
            [sys.executable, '-I', '-c', KEYED_RUN, program, str(video)],
            capture_output=True, text=True, check=False,
        )  # fmt: skip

        t.assertEqual((ret.returncode, ret.stderr), (0, ''))
        t.assertIn(f"video_format='{ENOKEY}'", ret.stdout)
        t.assertEqual(ret.stdout.splitlines()[-1], 'kept')


@needs_sandbox
@skipUnless(KEYCTL, 'the test does not know the calls of this processor')
@patch(f'{SRC}._COMMAND', WITH_PYTHON)
class KeyCallTests(TestCase):
    """Integration tests for the calls of the reader to the kernel."""

    def container(t, body: str) -> str:
        """Return the container that a fake reader with `body` reports."""
        reader = fake_reader(t, REPORT + body)
        with open(reader._path, 'rb') as video:
            size = os.fstat(video.fileno()).st_size
            return reader.read(video.fileno(), 'mkv', size).cells.container

    def test_the_reader_has_no_key_calls(t) -> None:
        # No argument of a call names a key, an address or an operation.
        ret = t.container(
            'from ctypes import CDLL, c_long, get_errno\n'
            'call = CDLL(None, use_errno=True).syscall\n'
            'def error_of(number):\n'
            '    call(c_long(number), *[c_long(-1)] * 5)\n'
            '    return str(get_errno())\n'
            f'numbers = range({KEYCTL} - 2, {KEYCTL} + 1)\n'
            'report(" ".join(map(error_of, numbers)))'
        )
        t.assertEqual(ret, f'{ENOSYS} {ENOSYS} {ENOSYS}')

    def test_the_reader_has_another_call(t) -> None:
        ret = t.container('report("a process" if os.getpid() > 0 else "")')
        t.assertEqual(ret, 'a process')


@needs_sandbox
@patch(f'{SRC}._COMMAND', WITH_PYTHON)
class ReadTests(TestCase):
    """Integration tests for video_library.stream_reader.StreamReader.read
    with a fake reader in the real sandbox."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.video = Path(folder.name) / 'show.x.s01e01.mkv'
        t.video.write_text('Matroska')
        t.descriptor = os.open(t.video, os.O_RDONLY)
        t.addCleanup(os.close, t.descriptor)
        # Each process of the fake reader that outlives it holds this text.
        t.mark = f'mark-{t.video.parent.name}'

    def read(t, body: str) -> Reading:
        """Return what a fake reader with `body` gives for the video."""
        reader = fake_reader(t, REPORT + body)
        return reader.read(t.descriptor, 'mkv', 8)

    def marked(t) -> list[str]:
        """Return the processes of the host that hold the mark."""
        found = []
        for path in Path('/proc').glob('[0-9]*/cmdline'):
            try:
                command = path.read_bytes()
            except OSError:
                # The process ended after the search.
                continue
            if t.mark.encode() in command:
                found.append(path.parent.name)
        return found

    def test_gives_a_row_that_the_streams_table_reads(t) -> None:
        ret = t.read(
            'report(open("/video.mkv").read(), "HEVC", "SMPTE ST 2086",'
            ' Language="en-US", Format="E-AC-3", Channels="6",'
            ' Title="With Atmos")'
        )

        row = StreamRow(ret.cells._asdict())
        t.assertEqual(row.container, 'Matroska')
        t.assertEqual((row.video, row.hdr), ('HEVC', 'HDR10'))
        t.assertEqual((row.audio, row.languages), ('E-AC-3 5.1 Atmos', 'en'))

    def test_reads_the_open_file_after_a_swap_of_its_name(t) -> None:
        other = t.video.with_name('film.one.2001.mkv')
        other.write_text('Another.')
        t.video.rename(t.video.with_name('old.mkv'))
        t.video.symlink_to(other)

        ret = t.read('report(open("/video.mkv").read())')

        t.assertEqual(ret.cells.container, 'Matroska')

    def test_shows_the_video_alone(t) -> None:
        ret = t.read(
            'import socket\n'
            'held = [n for n in range(99) if result_of(os.fstat, n) != '
            '"OSError"]\n'
            'names = [name for _, name in socket.if_nameindex()]\n'
            'report(" ".join(sorted(os.listdir("/"))),'
            ' " ".join(sorted(os.environ)),'
            ' " ".join(map(str, held)),'
            ' Format=" ".join((socket.gethostname(), str(os.getuid()),'
            ' *names)))'
        )

        t.assertEqual(ret.cells.container, 'lib lib64 reader usr video.mkv')
        # The sandbox program sets PWD.
        t.assertEqual(ret.cells.video_format, 'LC_ALL PWD')
        t.assertEqual(ret.cells.hdr_format, '0 1 2')
        t.assertEqual(ret.cells.audio, ':reader 65534 lo::')

    def test_refuses_each_act_outside_a_read(t) -> None:
        for label, act, refusal in (
            ('a write to the root', 'open, "/new", "w"', 'OSError'),
            ('a write to the video', 'open, "/video.mkv", "a"', 'OSError'),
            ('3 GiB of memory', 'bytearray, 3 << 30', 'MemoryError'),
            (
                'a new user name space',
                '__import__("ctypes").CDLL(None).unshare, 0x10000000',
                '-1',
            ),
        ):
            with t.subTest(label):
                ret = t.read(f'report(result_of({act}))')
                t.assertEqual(ret.cells.container, refusal)

    @patch(f'{SRC}._READ_SECONDS', 1)
    def test_ends_each_process_of_the_reader(t) -> None:
        child = (
            'child = os.fork()\n'
            'if not child:\n'
            '    os.setsid()\n'
            f'    os.execv("{PYTHON}", ["{PYTHON}", "-I", "-c",'
            f' "import time; time.sleep(60)", "{t.mark}"])\n'
            'time.sleep(0.2)\n'
        )
        for label, body, reading in (
            ('a hang', 'time.sleep(60)', Reading(cause=Cause.NO_ANSWER)),
            (
                'a hang without an output',
                'os.close(1); time.sleep(60)',
                Reading(cause=Cause.NO_ANSWER),
            ),
        ):
            with t.subTest(label):
                ret = t.read(child + body)
                t.assertEqual(ret, reading)
                t.assertEqual(t.marked(), [])

        with t.subTest('a child that outlives a good reader'):
            ret = t.read(
                f'{child}report("child %s" % (os.waitpid(child, 1)[0]))'
            )
            t.assertEqual(ret.cells.container, 'child 0')
            t.assertEqual(t.marked(), [])

    def test_ends_at_an_interrupt_after_the_end_of_the_reader(t) -> None:
        code = _Run._code
        interrupts = iter((KeyboardInterrupt, None))

        def interrupted(run: _Run, deadline: float) -> int:
            """Interrupt the run right after the first exit code."""
            ended = code(run, deadline)
            if interrupt := next(interrupts):
                raise interrupt
            return ended

        with (
            patch.object(_Run, '_code', interrupted),
            t.assertRaises(KeyboardInterrupt),
        ):
            t.read('report("AVI")')

        t.assertIsNone(next(interrupts, None))

    def test_gives_the_cause_of_a_failure(t) -> None:
        for label, body, cause in (
            (
                'a flood of output',
                'while True: os.write(1, bytes(65536))',
                Cause.LONG_OUTPUT,
            ),
            ('an exit code', 'report("AVI"); sys.exit(3)', Cause.ENDED),
            ('a crash', 'os.abort()', Cause.ENDED),
            ('another size', 'report("AVI", size=9)', Cause.OTHER_SIZE),
            ('no JSON', 'print("Matroska")', Cause.NOT_A_REPORT),
        ):
            with t.subTest(label):
                ret = t.read(body)
                t.assertEqual(ret, Reading(cause=cause))

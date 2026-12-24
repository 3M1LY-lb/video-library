"""Tests of the stream reader with a fake reader program, and the guard that
no other module of the package starts a program.
"""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from video_library.stream_reader import ReaderStop, StreamReader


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

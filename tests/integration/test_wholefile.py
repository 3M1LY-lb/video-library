import os
from pathlib import Path
from socket import AF_UNIX, socket
from tempfile import TemporaryDirectory
from unittest import TestCase

from video_library.wholefile import BadTarget, append_flushed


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
            append_flushed(t.path, b'first\n', 'journal')

            t.assertEqual(t.path.read_bytes(), b'first\n')
            t.assertEqual(t.path.stat().st_mode & 0o777, 0o664)

        with t.subTest('appends to a file and keeps its mode'):
            t.path.write_bytes(b'first\n')
            t.path.chmod(0o600)

            append_flushed(t.path, b'second\n', 'journal')

            t.assertEqual(t.path.read_bytes(), b'first\nsecond\n')
            t.assertEqual(t.path.stat().st_mode & 0o777, 0o600)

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
                    append_flushed(t.path, b'line\n', 'journal')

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
                    append_flushed(path, b'line\n', 'journal')

                t.assertEqual(
                    str(caught.exception),
                    f'journal {path} is not a regular file; give a regular '
                    'file',
                )

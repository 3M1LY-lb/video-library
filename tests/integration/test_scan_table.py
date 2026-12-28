"""Tests of the table of a run of `inspect` on real files."""

import os
from errno import EIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from video_library.reading import RootFolder
from video_library.scan_table import ScanTable


class ScanTableTests(TestCase):
    """Integration tests for video_library.scan_table.ScanTable."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.folder = Path(folder.name).resolve()
        t.root = t.folder / 'drive'
        t.tables = t.folder / 'tables'
        t.root.mkdir()
        t.tables.mkdir()
        t.table = ScanTable(t.tables / 'out.tsv', 'word', 'path')

    def write(t, row: str) -> None:
        """Write a table with 1 row at the path of the table."""
        file = t.tables / 'out.tsv'
        file.write_text(f'path\n{row}\n')
        file.chmod(0o600)

    def test_loads_the_table_of_the_open_folder(t) -> None:
        t.write('a')
        with RootFolder(str(t.root)) as root, t.table.opened(root):
            t.tables.rename(t.folder / 'moved')
            t.tables.mkdir()
            t.write('b')

            ret = t.table.load()

        t.assertEqual(ret, ['a'])
        status = (t.folder / 'moved/out.tsv').stat()
        t.assertEqual(t.table.time_ns, status.st_mtime_ns)

    def test_stops_at_a_folder_in_the_root(t) -> None:
        with RootFolder(str(t.root)) as root, t.table.opened(root):
            t.tables.rename(t.root / 'tables')
            t.tables.symlink_to(t.root / 'tables')

            with t.assertRaises(ValueError) as caught:
                t.table.save(['a'])

        t.assertEqual(
            str(caught.exception),
            f'--out lies in the root by another name: {t.tables}/out.tsv; '
            'give a file in a folder outside the library',
        )
        t.assertEqual(list((t.root / 'tables').iterdir()), [])

    def test_saves_without_an_answer_of_the_drive(t) -> None:
        status_of = os.fstat
        with RootFolder(str(t.root)) as root, t.table.opened(root):

            def fstat(descriptor: int) -> os.stat_result:
                if descriptor == root._descriptor:
                    raise OSError(EIO, 'Input/output error')
                return status_of(descriptor)

            with patch('os.fstat', fstat):
                t.table.save(['a'])

        t.assertEqual((t.tables / 'out.tsv').read_text(), 'path\na\n')

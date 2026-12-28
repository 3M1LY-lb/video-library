"""Tests of the table of a run of `inspect` on real files."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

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

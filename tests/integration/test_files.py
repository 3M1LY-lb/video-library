import stat
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from video_library.files import PlanFolder, TextCopies, table_lines

# The line breaks of str.splitlines without LF and CR.
LINE_BREAKS = '\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029'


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
                "path leaves the copies: '../outside.txt'",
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
                str(caught.exception), "path leaves the plan: '../escape.txt'"
            )

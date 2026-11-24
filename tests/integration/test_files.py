import stat
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from media_library.files import PlanFolder, TextCopies


class TextCopiesTests(TestCase):
    """Integration tests for media_library.files.TextCopies."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.root = Path(folder.name)
        t.text_copies = TextCopies(t.root)

    def test_read(t) -> None:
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


class PlanFolderTests(TestCase):
    """Integration tests for media_library.files.PlanFolder."""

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

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from video_library.journal import Journal, JournalError


class JournalTests(TestCase):
    """Integration tests for video_library.journal.Journal."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.folder = Path(folder.name)
        t.journal = Journal(t.folder / 'journal.tsv')

    def test_entries(t) -> None:
        with t.subTest('no entry before the first record'):
            ret = t.journal.entries
            t.assertEqual(ret, [])

        with t.subTest('refuses a link'):
            (t.folder / 'other.tsv').write_text('done\tmove\ta\tb\n')
            t.journal.path.symlink_to(t.folder / 'other.tsv')

            with t.assertRaises(JournalError) as caught:
                _ = Journal(t.journal.path).entries

            t.assertEqual(
                str(caught.exception),
                f'journal {t.journal.path} is a symbolic link; put the '
                'journal itself in place of the link',
            )

        for path in (t.folder, Path('/dev/null')):
            with t.subTest('refuses a file that is not regular', path=path):
                with t.assertRaises(JournalError) as caught:
                    _ = Journal(path).entries

                t.assertEqual(
                    str(caught.exception),
                    f'journal {path} is not a regular file; give a regular '
                    'file',
                )

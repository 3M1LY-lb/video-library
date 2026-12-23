from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, PropertyMock, call, patch, sentinel

from video_library import journal

JOURNAL = Path('drive-journal.tsv')


class JournalTests(TestCase):
    """Unit tests for video_library.journal.Journal."""

    def setUp(t) -> None:
        t.journal = journal.Journal(JOURNAL)

    @patch.object(journal, '_entry', autospec=True)
    @patch.object(journal.Journal, '_data', new_callable=PropertyMock)
    def test_entries(t, data: PropertyMock, entry: MagicMock) -> None:
        with t.subTest('raises at a torn last line, naming the journal'):
            data.return_value = b'start\tmove\ta\tb\ndone\tmo'

            with t.assertRaises(journal.JournalError) as caught:
                _ = t.journal.entries

            t.assertEqual(
                str(caught.exception),
                "journal line 2 has no line end: 'done\\tmo'; "
                'journal drive-journal.tsv',
            )

        with t.subTest('returns the entry of each line'):
            data.return_value = b'first\nsecond\n'
            entry.side_effect = [sentinel.first, sentinel.second]

            ret = t.journal.entries

            t.assertEqual(ret, [sentinel.first, sentinel.second])
            t.assertEqual(
                entry.call_args_list,
                [call(1, b'first', JOURNAL), call(2, b'second', JOURNAL)],
            )

    @patch.object(journal, 'read_regular', autospec=True)
    def test__data(t, read_regular: MagicMock) -> None:
        with t.subTest('returns the bytes of the journal'):
            read_regular.return_value = b'line\n'

            ret = t.journal._data

            t.assertEqual(ret, b'line\n')
            read_regular.assert_called_once_with(
                JOURNAL, 'journal', 268_435_456
            )

        for error in (FileNotFoundError, NotADirectoryError):
            with t.subTest('returns no bytes without a file', error=error):
                read_regular.reset_mock()
                read_regular.side_effect = error

                ret = t.journal._data

                t.assertEqual(ret, b'')

        with t.subTest('raises JournalError when the read refuses the path'):
            read_regular.reset_mock()
            read_regular.side_effect = journal.BadTarget('refusal')

            with t.assertRaises(journal.JournalError) as caught:
                _ = t.journal._data

            t.assertEqual(str(caught.exception), 'refusal')

    @patch.object(journal, 'append_flushed', autospec=True)
    @patch.object(journal.Journal, 'entries', new_callable=PropertyMock)
    def test_record(
        t, entries: PropertyMock, append_flushed: MagicMock
    ) -> None:
        row = journal.Row('move', 'a', 'b', '')
        entries.return_value = []

        with t.subTest('appends the line of the entry'):
            t.journal.record('start', row)

            append_flushed.assert_called_once_with(
                JOURNAL, b'start\tmove\ta\tb\n', 'journal'
            )

        with t.subTest('raises JournalError when the append refuses the path'):
            append_flushed.side_effect = journal.BadTarget('refusal')

            with t.assertRaises(journal.JournalError) as caught:
                t.journal.record('start', row)

            t.assertEqual(str(caught.exception), 'refusal')


class EntryTests(TestCase):
    """Unit tests for video_library.journal._entry."""

    def test__entry(t) -> None:
        for name, line, expected in (
            ('raises at a line without four fields', b'done\tmove\ta',
             ("journal line 3 is malformed: 'done\\tmove\\ta'; "
              'journal drive-journal.tsv')),
            ('raises at a line that is not UTF-8', b'done\tmove\t\xff\tb',
             ("journal line 3 is malformed: 'done\\tmove\\t�\\tb'; "
              'journal drive-journal.tsv')),
            ('raises at an unknown state', b'made\tmove\ta\tb',
             ("journal line 3 is malformed: 'made\\tmove\\ta\\tb'; "
              'journal drive-journal.tsv')),
            ('raises at an unknown action', b'done\tmake\ta\tb',
             ("journal line 3 is malformed: 'done\\tmake\\ta\\tb'; "
              'journal drive-journal.tsv')),
        ):  # fmt: skip
            with t.subTest(name):
                with t.assertRaises(journal.JournalError) as caught:
                    journal._entry(3, line, JOURNAL)
                t.assertEqual(str(caught.exception), expected)

        with t.subTest('returns the entry of a line'):
            ret = journal._entry(3, b'done\tmove\ta\tb', JOURNAL)
            t.assertEqual(ret, (3, 'done', ('move', 'a', 'b', '')))

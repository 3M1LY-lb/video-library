from dataclasses import replace
from unittest import TestCase
from unittest.mock import create_autospec

from video_library import steps

FILE = steps.DriveEntry(
    is_file=True, is_folder=False, size=4, other_device=False
)
FOLDER = steps.DriveEntry(
    is_file=False, is_folder=True, size=0, other_device=False
)
MADE = steps.Row('mkdir', '', 'new', '')
REMOVED = steps.Row('rmdir', 'old', '', '')
MAKE = steps.MakeFolder('new')
REMOVE_MADE = steps.RemoveFolder('new', undoes=MADE)
REMOVE_OLD = steps.RemoveFolder('old')
MAKE_AGAIN = steps.MakeFolder('old', undoes=REMOVED)
MOVE = steps.MoveFile('old/a.mkv', 'new/a.mkv', 4)
MOVE_BACK = steps.MoveFile(
    'new/a.mkv',
    'old/a.mkv',
    4,
    undoes=steps.Row('move', 'old/a.mkv', 'new/a.mkv', ''),
)


class MoveFileTests(TestCase):
    """Unit tests for video_library.steps.MoveFile."""

    def test_row(t) -> None:
        words = steps.Row('remove', 'old/a.mkv', 'new/a.mkv', '')
        for name, step, expected in (
            ('a move', MOVE, steps.Row('move', 'old/a.mkv', 'new/a.mkv', '')),
            ('a move with another action word',
             steps.MoveFile('old/a.mkv', 'new/a.mkv', 4, 'remove'), words),
            ('a move back keeps the words of the move',
             steps.MoveFile('new/a.mkv', 'old/a.mkv', 4, undoes=words),
             words),
        ):  # fmt: skip
            with t.subTest(name):
                ret = step.row
                t.assertEqual(ret, expected)

    def test_reversal(t) -> None:
        with t.subTest('a move goes back'):
            ret = MOVE.reversal
            t.assertEqual(ret, MOVE_BACK)

        with t.subTest('a move back has none'):
            ret = MOVE_BACK.reversal
            t.assertIsNone(ret)

    def test_target_refusal(t) -> None:
        folder_line = (
            'old folder is a file: old; move the file away, then run the '
            'command again'
        )
        for name, step, entries, expected in (
            ('a free new path', MOVE, {}, ''),
            ('a taken new path', MOVE, {'new/a.mkv': FILE},
             'new path exists: new/a.mkv'),
            ('a free old path', MOVE_BACK, {'old': FOLDER}, ''),
            ('an old path that holds a folder', MOVE_BACK,
             {'old': FOLDER, 'old/a.mkv': FOLDER},
             'old path exists: old/a.mkv'),
            ('an old path below a file', MOVE_BACK, {'old': FILE},
             folder_line),
        ):  # fmt: skip
            with t.subTest(name):
                ret = step.target_refusal(view(entries))
                t.assertEqual(ret, expected)

    def test_source_refusal(t) -> None:
        missing = (
            'new path missing, put the file of old/a.mkv back there: new/a.mkv'
        )
        other = (
            'new path has another size, put the listed file back there: '
            'new/a.mkv'
        )
        longer = FILE._replace(size=5)
        unsized_back = replace(MOVE_BACK, size=None)
        for name, step, entry, expected in (
            ('the listed file', MOVE, FILE, ''),
            ('no file at the old path', MOVE, None,
             'old path missing: old/a.mkv'),
            ('an old file of another size', MOVE, longer,
             'size 5, listing says 4: old/a.mkv'),
            ('the moved file', MOVE_BACK, FILE, ''),
            ('no file at the new path', MOVE_BACK, None, missing),
            ('a folder at the new path', MOVE_BACK, FOLDER, missing),
            ('a moved file of another size', MOVE_BACK, longer, other),
            ('a move back that does not test the size', unsized_back, longer,
             ''),
        ):  # fmt: skip
            with t.subTest(name):
                ret = step.source_refusal(view({step.old: entry}))
                t.assertEqual(ret, expected)

    def test_refusal(t) -> None:
        with t.subTest('tests the new path first'):
            ret = MOVE.refusal(view({'new/a.mkv': FILE}))
            t.assertEqual(ret, 'new path exists: new/a.mkv')

        with t.subTest('then tests the old path'):
            ret = MOVE.refusal(view({}))
            t.assertEqual(ret, 'old path missing: old/a.mkv')

        with t.subTest('passes a listed file and a free path'):
            ret = MOVE.refusal(view({'old/a.mkv': FILE}))
            t.assertEqual(ret, '')


class MakeFolderTests(TestCase):
    """Unit tests for video_library.steps.MakeFolder."""

    def test_row(t) -> None:
        for name, step, expected in (
            ('a new folder', MAKE, MADE),
            ('an old folder keeps the words of its removal', MAKE_AGAIN,
             REMOVED),
        ):  # fmt: skip
            with t.subTest(name):
                ret = step.row
                t.assertEqual(ret, expected)

    def test_reversal(t) -> None:
        with t.subTest('a new folder goes'):
            ret = MAKE.reversal
            t.assertEqual(ret, REMOVE_MADE)

        with t.subTest('a reversal has none'):
            ret = MAKE_AGAIN.reversal
            t.assertIsNone(ret)

    def test_refusal(t) -> None:
        below = replace(MAKE_AGAIN, path='old/below')
        for name, step, entries, expected in (
            ('a new folder at a free path', MAKE, {}, ''),
            ('a new folder that is there', MAKE, {'new': FOLDER}, ''),
            ('a new folder that is a file', MAKE, {'new': FILE},
             'new folder is a file: new'),
            ('an old folder at a free path', MAKE_AGAIN, {}, ''),
            ('an old folder that is there', MAKE_AGAIN, {'old': FOLDER}, ''),
            ('an old folder that is a file', MAKE_AGAIN, {'old': FILE},
             'old path exists: old'),
            ('an old folder below a folder', below, {'old': FOLDER}, ''),
            ('an old folder below a file', below, {'old': FILE},
             ('old folder is a file: old; move the file away, then run the '
              'command again')),
        ):  # fmt: skip
            with t.subTest(name):
                ret = step.refusal(view(entries))
                t.assertEqual(ret, expected)


class RemoveFolderTests(TestCase):
    """Unit tests for video_library.steps.RemoveFolder."""

    def test_row(t) -> None:
        for name, step, expected in (
            ('an old folder', REMOVE_OLD, REMOVED),
            ('a made folder keeps the words of its making', REMOVE_MADE,
             MADE),
        ):  # fmt: skip
            with t.subTest(name):
                ret = step.row
                t.assertEqual(ret, expected)

    def test_reversal(t) -> None:
        with t.subTest('an old folder comes back'):
            ret = REMOVE_OLD.reversal
            t.assertEqual(ret, MAKE_AGAIN)

        with t.subTest('a reversal has none'):
            ret = REMOVE_MADE.reversal
            t.assertIsNone(ret)

    def test_refusal(t) -> None:
        missing = 'new folder missing, make it again: new'
        for name, step, entry, names, expected in (
            ('an empty old folder', REMOVE_OLD, FOLDER, [], ''),
            ('an old folder that holds an entry', REMOVE_OLD, FOLDER, ['a'],
             'not empty: old'),
            ('an empty made folder', REMOVE_MADE, FOLDER, [], ''),
            ('a made folder that holds an entry', REMOVE_MADE, FOLDER, ['a'],
             'not empty, kept: new'),
            ('a made folder that is missing', REMOVE_MADE, None, [], missing),
            ('a file in place of a made folder', REMOVE_MADE, FILE, [],
             missing),
        ):  # fmt: skip
            with t.subTest(name):
                drive = view({step.path: entry})
                drive.names.side_effect = {step.path: names}.get
                ret = step.refusal(drive)
                t.assertEqual(ret, expected)

    def test_names_refusal(t) -> None:
        for name, step, names, expected in (
            ('an empty folder', REMOVE_MADE, [], ''),
            ('an old folder that holds an entry', REMOVE_OLD, ['a'],
             'not empty: old'),
            ('a made folder that holds an entry', REMOVE_MADE, ['a'],
             'not empty, kept: new'),
        ):  # fmt: skip
            with t.subTest(name):
                drive = view({})
                drive.names.side_effect = {step.path: names}.get
                ret = step.names_refusal(drive)
                t.assertEqual(ret, expected)


class ListedRefusalTests(TestCase):
    """Unit tests for video_library.steps.listed_refusal."""

    def test_listed_refusal(t) -> None:
        for name, entry, size, expected in (
            ('the listed size', FILE, 4, ''),
            ('no entry', None, 4, 'old path missing: old/a.mkv'),
            ('another size', FILE, 6, 'size 4, listing says 6: old/a.mkv'),
            ('a listed size of -1', FILE, -1,
             'size 4, listing says -1: old/a.mkv'),
            ('a path that the listing does not hold', FILE, steps.UNLISTED,
             'size 4, listing does not hold the path: old/a.mkv'),
            ('no size test', FILE, None, ''),
        ):  # fmt: skip
            with t.subTest(name):
                drive = view({'old/a.mkv': entry})
                ret = steps.listed_refusal('old/a.mkv', size, drive)
                t.assertEqual(ret, expected)


def view(entries: dict[str, steps.DriveEntry | None]) -> steps.DriveView:
    """Return a view of a drive that holds `entries`."""
    drive = create_autospec(steps.DriveView, instance=True)
    drive.entry.side_effect = entries.get
    return drive

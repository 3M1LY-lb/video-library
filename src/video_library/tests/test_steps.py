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


def view(entries: dict[str, steps.DriveEntry | None]) -> steps.DriveView:
    """Return a view of a drive that holds `entries`."""
    drive = create_autospec(steps.DriveView, instance=True)
    drive.entry.side_effect = entries.get
    return drive

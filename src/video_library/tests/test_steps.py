import os
from contextlib import nullcontext
from dataclasses import replace
from errno import EACCES, ENOENT, ENOTDIR
from pathlib import Path, PurePosixPath
from unittest import TestCase
from unittest.mock import MagicMock, Mock, call, create_autospec, patch

from video_library import steps

FILE = steps.DriveEntry(
    is_file=True, is_folder=False, size=4, other_device=False
)
FOLDER = steps.DriveEntry(
    is_file=False, is_folder=True, size=0, other_device=False
)
PIPE = steps.DriveEntry(
    is_file=False, is_folder=False, size=0, other_device=False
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
CREATED = steps.Row('create', '', 'new/INFO.yaml', '')
CREATE = steps.CreateFile('new/INFO.yaml', Path('preview'))
SCRATCH = 'new/.INFO.yaml.video-library-partial'
REMOVE_NEW = steps.RemoveFile('new/INFO.yaml', Path('preview'), undoes=CREATED)
DELETE = steps.RemoveFile('old/a.mkv', 4)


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
        for name, step, entry, expected in (
            ('the listed file', MOVE, FILE, ''),
            ('no file at the old path', MOVE, None,
             'old path missing: old/a.mkv'),
            ('an old file of another size', MOVE, longer,
             'size 5, listing says 4: old/a.mkv'),
            ('an old path that is no regular file', MOVE,
             FILE._replace(is_file=False),
             ('old path is not a regular file: old/a.mkv; put the listed file '
              'back there, then run the command again')),
            ('the moved file', MOVE_BACK, FILE, ''),
            ('no file at the new path', MOVE_BACK, None, missing),
            ('a folder at the new path', MOVE_BACK, FOLDER, missing),
            ('a moved file of another size', MOVE_BACK, longer, other),
            ('a moved file whose old path the listing does not hold',
             replace(MOVE_BACK, size=steps.UNLISTED), FILE,
             ('listing does not hold the path: old/a.mkv; give the listing '
              'of the run, then run the command again')),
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


class CreateFileTests(TestCase):
    """Unit tests for video_library.steps.CreateFile."""

    def test_row(t) -> None:
        ret = CREATE.row
        t.assertEqual(ret, steps.Row('create', '', 'new/INFO.yaml', ''))

    def test_scratch(t) -> None:
        ret = CREATE.scratch
        t.assertEqual(ret, SCRATCH)

    def test_reversal(t) -> None:
        ret = CREATE.reversal
        t.assertEqual(ret, REMOVE_NEW)

    def test_refusal(t) -> None:
        for name, entries, scratch, expected in (
            ('free paths', {}, '', ''),
            ('a taken new path comes first',
             {'new/INFO.yaml': FILE, SCRATCH: FILE}, 'scratch refusal',
             'new path exists: new/INFO.yaml'),
            ('a scratch path that the drive refuses', {SCRATCH: FOLDER},
             'scratch refusal', 'scratch refusal'),
            ('a taken scratch path', {SCRATCH: FILE}, '',
             f'scratch path exists: {SCRATCH}'),
        ):  # fmt: skip
            with t.subTest(name):
                drive = view(entries)
                drive.scratch_refusal.side_effect = {SCRATCH: scratch}.get
                ret = CREATE.refusal(drive)
                t.assertEqual(ret, expected)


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
            ('an old folder that is a pipe', MAKE_AGAIN, {'old': PIPE},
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

    def test_source_refusal(t) -> None:
        made_line = (
            'new folder is a file: new; move the file away, then run the '
            'command again'
        )
        folder_line = (
            'old folder is a file: old; move the file away, then run the '
            'command again'
        )
        for name, step, entry, expected in (
            ('an old folder', REMOVE_OLD, FOLDER, ''),
            ('an old folder that is gone', REMOVE_OLD, None, ''),
            ('a file in place of an old folder', REMOVE_OLD, FILE,
             folder_line),
            ('a made folder', REMOVE_MADE, FOLDER, ''),
            ('a made folder that is missing', REMOVE_MADE, None, ''),
            ('a file in place of a made folder', REMOVE_MADE, FILE, made_line),
        ):  # fmt: skip
            with t.subTest(name):
                ret = step.source_refusal(view({step.path: entry}))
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


class RemoveFileTests(TestCase):
    """Unit tests for video_library.steps.RemoveFile."""

    def test_row(t) -> None:
        for name, step, expected in (
            ('a delete', DELETE, steps.Row('delete', 'old/a.mkv', '', '')),
            ('a new file keeps the words of its making', REMOVE_NEW, CREATED),
        ):
            with t.subTest(name):
                ret = step.row
                t.assertEqual(ret, expected)

    def test_reversal(t) -> None:
        ret = DELETE.reversal
        t.assertIsNone(ret)

    def test_folder_refusal(t) -> None:
        way_out = (
            'put the folder back, or make it again, then run the command again'
        )
        line = f'new file missing with its folder: new/INFO.yaml; {way_out}'
        old_line = f'old path missing with its folder: old/a.mkv; {way_out}'
        for name, step, entries, expected in (
            ('a new file', REMOVE_NEW,
             {'new': FOLDER, 'new/INFO.yaml': FILE}, ''),
            ('a new file that is missing in its folder', REMOVE_NEW,
             {'new': FOLDER}, ''),
            ('a new file whose folder is missing', REMOVE_NEW, {}, line),
            ('a file in place of the folder of a new file', REMOVE_NEW,
             {'new': FILE}, ''),
            ('a listed file whose folder is missing', DELETE, {}, old_line),
            ('a file in place of the folder of a listed file', DELETE,
             {'old': FILE}, old_line),
        ):  # fmt: skip
            with t.subTest(name):
                ret = step.folder_refusal(view(entries))
                t.assertEqual(ret, expected)

    @patch.object(steps, 'is_copy', autospec=True)
    def test_refusal(t, is_copy: MagicMock) -> None:
        for name, step, entry, copied, expected in (
            ('a listed file', DELETE, FILE, False, ''),
            ('a missing file', DELETE, None, False,
             'old path missing: old/a.mkv'),
            ('a file of another size', DELETE, FILE._replace(size=5), False,
             'size 5, listing says 4: old/a.mkv'),
            ('a new file without a change', REMOVE_NEW, FILE, True, ''),
            ('a new file that changed', REMOVE_NEW, FILE, False,
             'changed since the run, kept: new/INFO.yaml'),
        ):  # fmt: skip
            with t.subTest(name):
                is_copy.reset_mock()
                is_copy.return_value = copied
                drive = view({step.path: entry})

                ret = step.refusal(drive)

                t.assertEqual(ret, expected)
                copy = call('new/INFO.yaml', Path('preview'), drive)
                t.assertEqual(
                    is_copy.mock_calls, [copy] if step is REMOVE_NEW else []
                )


class PreviewFileTests(TestCase):
    """Unit tests for video_library.steps.PreviewFile."""

    leaves_folder: MagicMock
    open_folder: MagicMock
    folder_below: MagicMock
    read_whole: MagicMock

    def setUp(t) -> None:
        for target in (
            'leaves_folder', 'open_folder', 'folder_below', 'read_whole',
        ):  # fmt: skip
            patcher = patch.object(steps, target, autospec=True)
            setattr(t, target, patcher.start())
            t.addCleanup(patcher.stop)
        t.leaves_folder.return_value = False
        t.open_folder.return_value = nullcontext(3)
        t.folder_below.return_value = nullcontext(5)
        t.read_whole.return_value = b'text'
        t.folder = MagicMock(spec=Path)
        t.folder.name = 'preview'
        t.folder.__str__.return_value = 'plan/preview'
        t.folder.__truediv__.side_effect = Path('plan/preview').joinpath
        t.folder.is_symlink.return_value = False
        t.preview_file = steps.PreviewFile(t.folder, 'new/INFO.yaml')

    def test_refusal(t) -> None:
        for name, link, leaves, stop, expected in (
            ('refuses a link in place of the folder', True, True, None,
             ('preview folder of the plan is a link: plan/preview; make it a '
              'folder with the files of the plan')),
            ('refuses a path that leaves the folder', False, True, None,
             'preview path leaves the preview folder: new/INFO.yaml'),
            ('gives the stop of the read', False, False,
             steps.BadFile('reason'),
             'bad preview file plan/preview/new/INFO.yaml: reason'),
            ('passes an entry that is no regular file', False, False,
             steps.NotRegular('reason'), ''),
            ('passes a missing file', False, False,
             FileNotFoundError(ENOENT, 'gone'), ''),
            ('passes a file that does not open', False, False,
             PermissionError(EACCES, 'denied'), ''),
            ('passes a regular file', False, False, None, ''),
        ):  # fmt: skip
            with t.subTest(name):
                t.folder.is_symlink.return_value = link
                t.leaves_folder.return_value = leaves
                t.read_whole.side_effect = stop

                ret = t.preview_file.refusal

                t.assertEqual(ret, expected)
        t.leaves_folder.assert_called_with(t.folder, 'new/INFO.yaml')

    def test_data(t) -> None:
        full_path = 'plan/preview/new/INFO.yaml'
        for name, stop, error, expected in (
            ('names the full path of a bad file', steps.BadFile('reason'),
             steps.RunStopped, f'bad preview file {full_path}: reason'),
            ('names the full path of a failed read',
             OSError(EACCES, 'denied', 'INFO.yaml'), PermissionError,
             f"[Errno 13] denied: '{full_path}'"),
        ):  # fmt: skip
            with t.subTest(name):
                t.read_whole.side_effect = stop

                with t.assertRaises(error) as caught:
                    t.preview_file.data

                t.assertEqual(str(caught.exception), expected)

        with t.subTest('reads the file 1 time below the plan folder'):
            for double in (t.open_folder, t.folder_below, t.read_whole):
                double.reset_mock()
            t.read_whole.side_effect = None

            ret = [t.preview_file.data, t.preview_file.data]

            t.assertEqual(ret, [b'text', b'text'])
            t.open_folder.assert_called_once_with(t.folder.parent, os.O_PATH)
            t.folder_below.assert_called_once_with(
                3, PurePosixPath('preview/new')
            )
            t.read_whole.assert_called_once_with(
                Path('INFO.yaml'),
                33554432,
                'preview file',
                os.O_NOFOLLOW,
                t.preview_file._check_size,
                5,
            )

    def test__check_size(t) -> None:
        status = Mock(spec=['st_size'])
        with t.subTest('passes a file of the most bytes'):
            status.st_size = 33554432
            ret = t.preview_file._check_size(status)
            t.assertIsNone(ret)

        with t.subTest('stops at a file 1 byte over the limit'):
            status.st_size = 33554433

            with t.assertRaises(steps.RunStopped) as caught:
                t.preview_file._check_size(status)

            t.assertEqual(
                str(caught.exception),
                'preview file over 33554432 bytes: new/INFO.yaml; run plan '
                'again; for a README.md, first give 1 or more of its notes a '
                "rule with action = 'remove'",
            )

    def test_is_there(t) -> None:
        for name, stop, expected in (
            ('a missing file', FileNotFoundError(ENOENT, 'gone'), False),
            ('a file in place of a folder', NotADirectoryError(ENOTDIR, 'file'),
             False),
            ('an entry that is no regular file', steps.NotRegular('reason'),
             False),
            ('a file that does not open', PermissionError(EACCES, 'denied'),
             True),
            ('a file that the read refuses', steps.BadFile('reason'), True),
            ('a regular file', None, True),
        ):  # fmt: skip
            with t.subTest(name):
                t.read_whole.side_effect = stop
                ret = t.preview_file.is_there
                t.assertIs(ret, expected)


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
            ('a pipe of the listed size', PIPE, 0,
             ('old path is not a regular file: old/a.mkv; put the listed file '
              'back there, then run the command again')),
        ):  # fmt: skip
            with t.subTest(name):
                drive = view({'old/a.mkv': entry})
                ret = steps.listed_refusal('old/a.mkv', size, drive)
                t.assertEqual(ret, expected)


class IsCopyTests(TestCase):
    """Unit tests for video_library.steps.is_copy."""

    @patch.object(steps, 'preview_data', autospec=True)
    def test_is_copy(t, preview_data: MagicMock) -> None:
        preview_data.return_value = b'text'
        for name, entry, previewed, content, expected, reads in (
            ('an equal file', FILE, True, b'text', True, 1),
            ('a longer file by 1 byte more', FILE, True, b'text+', False, 1),
            ('no entry', None, True, b'text', False, 0),
            ('a folder', FOLDER, True, b'text', False, 0),
            ('no preview file', FILE, False, b'text', False, 0),
        ):
            with t.subTest(name):
                preview = create_autospec(Path, instance=True)
                preview.is_file.return_value = previewed
                drive = view({'new/INFO.yaml': entry})
                drive.content.return_value = content

                ret = steps.is_copy('new/INFO.yaml', preview, drive)

                t.assertIs(ret, expected)
                read = call('new/INFO.yaml', 5)
                t.assertEqual(drive.content.mock_calls, [read] * reads)

    @patch.object(steps, 'preview_data', autospec=True)
    def test_limited_read(t, preview_data: MagicMock) -> None:
        preview_data.return_value = b'text'
        preview = create_autospec(Path, instance=True)
        drive = view({'new/INFO.yaml': FILE})
        drive.content.return_value = b'text'

        ret = steps.is_copy('new/INFO.yaml', preview, drive)

        t.assertIs(ret, True)
        preview_data.assert_called_once_with(preview)


class PreviewDataTests(TestCase):
    """Unit tests for video_library.steps.preview_data."""

    @patch.object(steps, 'read_whole', autospec=True)
    def test_content(t, read_whole: MagicMock) -> None:
        read_whole.return_value = b'text'
        preview = Path('preview/new/INFO.yaml')

        ret = steps.preview_data(preview)

        t.assertEqual(ret, b'text')
        read_whole.assert_called_once_with(preview, 33554432, 'preview file')

    @patch.object(steps, 'read_whole', autospec=True)
    def test_bad_file(t, read_whole: MagicMock) -> None:
        read_whole.side_effect = steps.BadFile('reason')

        with t.assertRaises(steps.RunStopped) as caught:
            steps.preview_data(Path('preview/new/INFO.yaml'))

        t.assertEqual(
            str(caught.exception),
            'bad preview file preview/new/INFO.yaml: reason',
        )


def view(entries: dict[str, steps.DriveEntry | None]) -> steps.DriveView:
    """Return a view of a drive that holds `entries`."""
    drive = create_autospec(steps.DriveView, instance=True)
    drive.entry.side_effect = entries.get
    return drive

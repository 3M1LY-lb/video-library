from contextlib import nullcontext
from errno import EACCES, EBUSY, EEXIST, EINVAL, ENOENT, ENOTDIR
from os import (
    O_CLOEXEC,
    O_CREAT,
    O_EXCL,
    O_NOFOLLOW,
    O_PATH,
    O_WRONLY,
)
from pathlib import Path
from unittest import TestCase
from unittest.mock import (
    MagicMock,
    Mock,
    call,
    create_autospec,
    patch,
    sentinel,
)

from video_library import drive_writer

SRC = 'video_library.drive_writer'
# The held folder and the last name of each path of a move.
MOVE_PLACES = {'old/a.mkv': (5, 'a.mkv'), 'new/b.mkv': (6, 'b.mkv')}


def block_of(value: object) -> MagicMock:
    """Return a double of a context manager that gives `value`."""
    block = MagicMock(spec=['__enter__', '__exit__'])
    block.__enter__.return_value = value
    return block


class DriveWriterTests(TestCase):
    """Unit tests for video_library.drive_writer.DriveWriter."""

    def setUp(t) -> None:
        t.drive = create_autospec(
            drive_writer.Drive, instance=True, root=Path('/drive')
        )
        t.journal = create_autospec(drive_writer.Journal, instance=True)
        t.writer = drive_writer.DriveWriter(t.drive, t.journal)

    def make_step(t, **facts: object) -> Mock:
        """Return a double of a move that passes each test."""
        step = create_autospec(
            drive_writer.MoveFile,
            instance=True,
            old='old/a.mkv',
            row=sentinel.row,
            **{'new': 'new/b.mkv', 'undoes': None, **facts},
        )
        step.refusal.return_value = ''
        return step

    def hold(t, places: dict[str, tuple[int, str]]) -> Mock:
        """Let the drive hold a folder for each of `places`, and return the
        double of the held folders."""
        held = create_autospec(
            drive_writer.HeldFolders,
            instance=True,
            descriptors=[folder for folder, _ in places.values()],
        )
        held.place.side_effect = places.__getitem__
        t.drive.hold.side_effect = None
        t.drive.hold.return_value = nullcontext(held)
        return held

    @patch(f'{SRC}.rename', autospec=True)
    @patch(f'{SRC}.os', autospec=True)
    @patch.object(drive_writer.DriveWriter, 'prove', autospec=True)
    def test_take(t, prove: MagicMock, os: Mock, rename: MagicMock) -> None:
        held = t.hold(MOVE_PLACES)
        doubles = {
            'prove': prove,
            'check_root': t.drive.check_root,
            'hold': t.drive.hold,
            'record': t.journal.record,
            'check': t.journal.check,
            'rename': rename,
            'fsync': os.fsync,
        }
        for name, undoes, begun, ended in (
            ('takes a move', None, 'start', 'done'),
            ('takes a move back', sentinel.move, 'undo', 'undone'),
        ):
            with t.subTest(name):
                t.writer._is_proved = False
                step = t.make_step(undoes=undoes)
                calls = Mock(spec=[])
                for double, mock in {**doubles, 'step': step}.items():
                    calls.attach_mock(mock, double)

                ret = t.writer.take(step)

                t.assertIsNone(ret)
                t.assertEqual(
                    calls.mock_calls,
                    [
                        call.step.refusal(t.drive),
                        call.prove(t.writer),
                        call.check_root(),
                        call.record(begun, sentinel.row),
                        call.check(),
                        # A reversal tests the drive before it makes a folder.
                        *([call.step.refusal(t.drive)] if undoes else []),
                        call.hold('old', 'new'),
                        call.step.refusal(held),
                        call.rename('a.mkv', 'b.mkv', 5, 6),
                        # The folder that the file enters comes first.
                        call.fsync(6),
                        call.fsync(5),
                        call.record(ended, sentinel.row),
                    ],
                )

        with t.subTest('proves the rename only 1 time'):
            prove.reset_mock()
            t.writer._is_proved = True

            ret = t.writer.take(t.make_step())

            t.assertIsNone(ret)
            prove.assert_not_called()

        with t.subTest('takes no step of another kind'):
            t.journal.record.reset_mock()
            step = create_autospec(drive_writer.DriveStep, instance=True)

            with t.assertRaises(NotImplementedError) as caught:
                t.writer.take(step)

            t.assertEqual(caught.exception.args, (step,))
            t.journal.record.assert_not_called()

    @patch(f'{SRC}.rename', autospec=True)
    @patch(f'{SRC}.os', autospec=True)
    def test_take_stops(t, os: Mock, rename: MagicMock) -> None:
        t.writer._is_proved = True
        paths = "'/drive/old/a.mkv' -> '/drive/new/b.mkv'"
        gone = OSError(ENOENT, 'gone', 'old')
        no_folder = OSError(ENOTDIR, 'a file', 'old')
        for name, refusals, undoes, hold, act, flush, expected, begun in (
            ('at a step that the drive refuses', ['stop'], None, None, None,
             None, 'stop', False),
            ('at a held folder that refuses the step', ['', 'stop'], None,
             None, None, None, 'stop', True),
            ('with the refusal of a step whose folder is gone', ['', 'stop'],
             None, gone, None, None, 'stop', True),
            ('with the refusal of a step whose folder is a file',
             ['', 'stop'], None, no_folder, None, None, 'stop', True),
            ('at a taken new path', ['', ''], None, None,
             OSError(EEXIST, 'taken'), None, 'new path exists: new/b.mkv',
             True),
            ('at a taken old path', ['', '', ''], sentinel.move, None,
             OSError(EEXIST, 'taken'), None, 'old path exists: new/b.mkv',
             True),
            ('at a flush that fails', ['', ''], None, None, None,
             OSError(EINVAL, 'no flush'),
             ('the flush of a folder fails after the step of new/b.mkv: '
              'no flush'), True),
        ):  # fmt: skip
            with t.subTest(name):
                t.journal.record.reset_mock()
                t.hold(MOVE_PLACES)
                t.drive.hold.side_effect = hold
                rename.side_effect = act
                os.fsync.side_effect = flush
                step = t.make_step(undoes=undoes)
                step.refusal.side_effect = refusals

                with t.assertRaises(drive_writer.RunStopped) as caught:
                    t.writer.take(step)

                t.assertEqual(str(caught.exception), expected)
                t.assertEqual(t.journal.record.call_count, int(begun))

        for name, hold, act, expected in (
            ('names both paths of a failed rename', None,
             OSError(EBUSY, 'busy', 'a.mkv'), f'[Errno 16] busy: {paths}'),
            ('names both paths when a folder is gone', gone, None,
             f'[Errno 2] gone: {paths}'),
        ):  # fmt: skip
            with t.subTest(name):
                t.hold(MOVE_PLACES)
                t.drive.hold.side_effect = hold
                rename.side_effect = act

                with t.assertRaises(OSError) as caught:
                    t.writer.take(t.make_step())

                t.assertEqual(str(caught.exception), expected)

    def make_folder_step(t, kind: type, undoes: object = None) -> Mock:
        """Return a double of a folder step that passes each test."""
        step = create_autospec(
            kind,
            instance=True,
            path='a/b',
            row=sentinel.row,
            undoes=undoes,
        )
        step.refusal.return_value = ''
        return step

    @patch(f'{SRC}.os', autospec=True)
    def test_take_folder_steps(t, os: Mock) -> None:
        make, remove = drive_writer.MakeFolder, drive_writer.RemoveFolder
        t.writer._is_proved = True
        mkdir, rmdir = call.mkdir('b', dir_fd=5), call.rmdir('b', dir_fd=5)
        for name, kind, undoes, entry, act in (
            ('makes a new folder', make, None, None, [mkdir]),
            ('makes an old folder again', make, sentinel.removal,
             None, [mkdir]),
            ('passes an old folder that is there again', make,
             sentinel.removal, sentinel.folder, []),
            ('removes an old folder', remove, None, None, [rmdir]),
            ('removes a new folder', remove, sentinel.made,
             sentinel.folder, [rmdir]),
        ):  # fmt: skip
            with t.subTest(name):
                held = t.hold({'a/b': (5, 'b')})
                held.entry.return_value = entry
                t.drive.entry.return_value = sentinel.folder
                t.drive.hold.reset_mock()
                step = t.make_folder_step(kind, undoes)
                calls = Mock(spec=[])
                for double, mock in (
                    ('refusal', step.refusal), ('record', t.journal.record),
                    ('mkdir', os.mkdir), ('rmdir', os.rmdir),
                    ('fsync', os.fsync),
                ):  # fmt: skip
                    calls.attach_mock(mock, double)
                begun, ended = (
                    ('undo', 'undone') if undoes else ('start', 'done')
                )

                # A reversal tests the drive before it makes a folder.
                is_again = kind is make and undoes
                again = [call.refusal(t.drive)] if is_again else []

                ret = t.writer.take(step)

                t.assertIsNone(ret)
                t.drive.hold.assert_called_once_with('a')
                t.assertEqual(
                    calls.mock_calls,
                    [
                        call.refusal(t.drive),
                        call.record(begun, sentinel.row),
                        *again,
                        call.refusal(held),
                        *act,
                        call.fsync(5),
                        call.record(ended, sentinel.row),
                    ],
                )

        with t.subTest('counts a new folder that is gone as removed'):
            t.journal.record.reset_mock()
            t.drive.hold.reset_mock()
            t.drive.entry.return_value = None

            ret = t.writer.take(t.make_folder_step(remove, sentinel.made))

            t.assertIsNone(ret)
            t.drive.hold.assert_not_called()
            t.assertEqual(
                t.journal.record.call_args_list,
                [call('undo', sentinel.row), call('undone', sentinel.row)],
            )

    @patch(f'{SRC}.os', autospec=True)
    def test_take_folder_steps_stop(t, os: Mock) -> None:
        make, remove = drive_writer.MakeFolder, drive_writer.RemoveFolder
        t.writer._is_proved = True
        t.drive.entry.return_value = sentinel.folder
        gone = OSError(ENOENT, 'gone', 'a')
        busy = OSError(EBUSY, 'busy', 'b')
        for name, kind, undoes, hold, act, error, expected in (
            ('at a new folder that the system refuses', make, None,
             None, busy, OSError, "[Errno 16] busy: '/drive/a/b'"),
            ('at an old folder that the system keeps', remove, None,
             None, busy, drive_writer.RunStopped,
             'cannot remove folder a/b: busy'),
            ('at an old folder whose parent is gone', remove, None,
             gone, None, drive_writer.RunStopped,
             'cannot remove folder a/b: gone'),
            ('at a new folder that the system keeps', remove,
             sentinel.made, None, busy, OSError,
             "[Errno 16] busy: '/drive/a/b'"),
            ('at a new folder whose parent is gone', remove,
             sentinel.made, gone, None, OSError,
             "[Errno 2] gone: '/drive/a/b'"),
        ):  # fmt: skip
            with t.subTest(name):
                t.journal.record.reset_mock()
                t.hold({'a/b': (5, 'b')})
                t.drive.hold.side_effect = hold
                os.mkdir.side_effect = os.rmdir.side_effect = act

                with t.assertRaises(error) as caught:
                    t.writer.take(t.make_folder_step(kind, undoes))

                t.assertEqual(str(caught.exception), expected)
                t.journal.record.assert_called_once()

    def make_file_step(t, kind: type, **facts: object) -> Mock:
        """Return a double of a step of 1 file that passes each test."""
        step = create_autospec(
            kind,
            instance=True,
            row=sentinel.row,
            **{'path': 'a/x.yaml', 'undoes': None, **facts},
        )
        step.refusal.return_value = ''
        return step

    @patch(f'{SRC}.preview_data', autospec=True, return_value=b'data')
    @patch(f'{SRC}.write_new', autospec=True)
    @patch(f'{SRC}.rename', autospec=True)
    @patch(f'{SRC}.os', autospec=True)
    def test_take_new_file(
        t,
        os: Mock,
        rename: MagicMock,
        write_new: MagicMock,
        preview_data: MagicMock,
    ) -> None:
        t.writer._is_proved = True
        held = t.hold({'a/.x.part': (5, '.x.part'), 'a/x.yaml': (5, 'x.yaml')})
        held.descriptors = [5]
        step = t.make_file_step(
            drive_writer.CreateFile, scratch='a/.x.part', preview=Path('p')
        )
        calls = Mock(spec=[])
        for name, double in (
            ('refusal', step.refusal), ('record', t.journal.record),
            ('check', t.journal.check), ('preview_data', preview_data),
            ('hold', t.drive.hold), ('write_new', write_new),
            ('rename', rename), ('fsync', os.fsync),
        ):  # fmt: skip
            calls.attach_mock(double, name)
        with t.subTest('writes the scratch file, then renames it'):
            ret = t.writer.take(step)

            t.assertIsNone(ret)
            t.assertEqual(
                calls.mock_calls,
                [
                    call.refusal(t.drive),
                    call.record('start', sentinel.row),
                    call.check(),
                    call.preview_data(Path('p')),
                    call.hold('a', 'a'),
                    call.refusal(held),
                    call.write_new('.x.part', b'data', 0o666, 5, flush=True),
                    call.check(),
                    call.rename('.x.part', 'x.yaml', 5, 5),
                    call.fsync(5),
                    call.record('done', sentinel.row),
                ],
            )

        with t.subTest('renames no file after a change of the journal'):
            t.hold({'a/.x.part': (5, '.x.part'), 'a/x.yaml': (5, 'x.yaml')})
            rename.reset_mock()
            t.journal.check.side_effect = [None, stop := Exception('changed')]

            with t.assertRaises(Exception) as caught:
                t.writer.take(step)

            t.assertIs(caught.exception, stop)
            rename.assert_not_called()

        t.journal.check.side_effect = None
        paths = "'/drive/a/.x.part' -> '/drive/a/x.yaml'"
        for name, write, act, error, expected in (
            ('stops at a taken new path', None, OSError(EEXIST, 'taken'),
             drive_writer.RunStopped, 'new path exists: a/x.yaml'),
            ('names both paths of a failed write', OSError(EBUSY, 'busy'),
             None, OSError, f'[Errno 16] busy: {paths}'),
            ('names both paths of a failed rename', None,
             OSError(EBUSY, 'busy', '.x.part'), OSError,
             f'[Errno 16] busy: {paths}'),
        ):  # fmt: skip
            with t.subTest(name):
                t.hold({'a/.x.part': (5, '.x.part'),
                        'a/x.yaml': (5, 'x.yaml')})  # fmt: skip
                write_new.side_effect, rename.side_effect = write, act

                with t.assertRaises(error) as caught:
                    t.writer.take(step)

                t.assertEqual(str(caught.exception), expected)

    @patch(f'{SRC}.samestat', autospec=True)
    @patch(f'{SRC}.os', autospec=True)
    def test_take_new_file_removal(t, os: Mock, samestat: MagicMock) -> None:
        t.writer._is_proved = True
        os.open.return_value = 7
        held = t.hold({'a/x.yaml': (5, 'x.yaml')})
        # The removal makes no folder, also when each folder is missing.
        t.drive.entry.return_value = None
        step = t.make_file_step(
            drive_writer.RemoveFile, undoes=sentinel.created, known=Path('p')
        )
        calls = Mock(spec=[])
        for name, double in (
            ('refusal', step.refusal), ('record', t.journal.record),
            ('check', t.journal.check), ('hold', t.drive.hold), ('os', os),
        ):  # fmt: skip
            calls.attach_mock(double, name)
        with t.subTest('holds the file open and tests it again'):
            samestat.return_value = True

            ret = t.writer.take(step)

            t.assertIsNone(ret)
            samestat.assert_called_once_with(
                os.fstat.return_value, os.stat.return_value
            )
            t.assertEqual(
                calls.mock_calls,
                [
                    call.refusal(t.drive),
                    call.record('undo', sentinel.row),
                    call.check(),
                    call.hold('a'),
                    call.refusal(held),
                    call.os.open(
                        'x.yaml', O_PATH | O_NOFOLLOW | O_CLOEXEC, dir_fd=5
                    ),
                    call.refusal(held),
                    call.os.stat('x.yaml', dir_fd=5, follow_symlinks=False),
                    call.os.fstat(7),
                    call.os.unlink('x.yaml', dir_fd=5),
                    call.os.close(7),
                    call.os.fsync(5),
                    call.record('undone', sentinel.row),
                ],
            )

        changed = (
            'file changed during its step: a/x.yaml; stop each other program '
            'that writes to the drive, then run the command again'
        )
        for name, refusals, is_same, act, error, expected, removals in (
            ('stops at a file that changes after the open',
             ['', '', 'changed'], True, None, drive_writer.RunStopped,
             'changed', 0),
            ('stops at another file at the name', ['', '', ''], False, None,
             drive_writer.RunStopped, changed, 0),
            ('names the path of a failed removal', ['', '', ''], True,
             OSError(EBUSY, 'busy', 'x.yaml'), OSError,
             "[Errno 16] busy: '/drive/a/x.yaml'", 1),
            ('keeps the path of the preview file in its error',
             ['', '', OSError(EACCES, 'denied', 'p')], True, None, OSError,
             "[Errno 13] denied: 'p'", 0),
        ):  # fmt: skip
            with t.subTest(name):
                t.hold({'a/x.yaml': (5, 'x.yaml')})
                os.reset_mock()
                step.refusal.side_effect = refusals
                samestat.return_value = is_same
                os.unlink.side_effect = act

                with t.assertRaises(error) as caught:
                    t.writer.take(step)

                t.assertEqual(str(caught.exception), expected)
                t.assertEqual(os.unlink.call_count, removals)
                os.close.assert_called_once_with(7)

    @patch(f'{SRC}._check_flush', autospec=True)
    def test_check_flush(t, check_flush: MagicMock) -> None:
        t.hold({'.': (5, '')})
        calls = Mock(spec=[])
        calls.attach_mock(t.drive.check_root, 'check_root')
        calls.attach_mock(t.drive.hold, 'hold')
        calls.attach_mock(check_flush, 'check_flush')

        ret = t.writer.check_flush()

        t.assertIsNone(ret)
        t.assertEqual(
            calls.mock_calls,
            [call.check_root(), call.hold('.'), call.check_flush(5)],
        )

    @patch.object(drive_writer.DriveWriter, 'check_flush', autospec=True)
    @patch.object(drive_writer.DriveWriter, 'prove', autospec=True)
    @patch(f'{SRC}.samestat', autospec=True)
    @patch(f'{SRC}.os', autospec=True)
    def test_take_delete(
        t,
        os: Mock,
        samestat: MagicMock,
        prove: MagicMock,
        check_flush: MagicMock,
    ) -> None:
        os.open.return_value = 7
        step = t.make_file_step(drive_writer.RemoveFile, path='a/3', known=3)
        with t.subTest('flushes the root in place of the proof'):
            held = t.hold({'a/3': (5, '3')})
            calls = Mock(spec=[])
            for name, double in (
                ('prove', prove), ('check_flush', check_flush),
                ('refusal', step.refusal), ('record', t.journal.record),
                ('unlink', os.unlink), ('fsync', os.fsync),
            ):  # fmt: skip
                calls.attach_mock(double, name)

            ret = t.writer.take(step)

            t.assertIsNone(ret)
            t.assertEqual(
                calls.mock_calls,
                [
                    call.refusal(t.drive),
                    call.check_flush(t.writer),
                    call.record('start', sentinel.row),
                    call.refusal(held),
                    call.refusal(held),
                    call.unlink('3', dir_fd=5),
                    call.fsync(5),
                    call.record('done', sentinel.row),
                ],
            )

        with t.subTest('flushes the root only 1 time'):
            prove.reset_mock()
            check_flush.reset_mock()
            t.writer._is_flushed = True

            ret = t.writer.take(step)

            t.assertIsNone(ret)
            t.assertEqual((prove.call_count, check_flush.call_count), (0, 0))

        with t.subTest('names the path of a file whose name is its size'):
            os.unlink.side_effect = OSError(EBUSY, 'busy', '3')

            with t.assertRaises(OSError) as caught:
                t.writer.take(step)

            t.assertEqual(
                str(caught.exception), "[Errno 16] busy: '/drive/a/3'"
            )

    @patch(f'{SRC}.preview_data', autospec=True)
    def test_take_new_file_without_preview(t, preview_data: MagicMock) -> None:
        t.writer._is_proved = True
        stop = OSError(EACCES, 'denied', 'preview/x.yaml')
        preview_data.side_effect = stop
        step = t.make_file_step(
            drive_writer.CreateFile, scratch='a/.x.part', preview=Path('p')
        )

        with t.assertRaises(PermissionError) as caught:
            t.writer.take(step)

        # The error keeps the path of the preview file.
        t.assertIs(caught.exception, stop)
        t.drive.hold.assert_not_called()

    def hold_each(
        t, folders: dict[str, int | OSError], entry: object = None
    ) -> None:
        """Let the drive hold each of `folders` alone by its descriptor, or
        raise its error. A held folder gives `entry` for each path."""

        def hold(folder: str) -> nullcontext:
            found = folders[folder]
            if isinstance(found, OSError):
                raise found
            held = create_autospec(
                drive_writer.HeldFolders, instance=True, descriptors=[found]
            )
            held.entry.return_value = entry
            return nullcontext(held)

        t.drive.hold.side_effect = hold

    @patch(f'{SRC}.os', autospec=True)
    def test_settle(t, os: Mock) -> None:
        create, remove = drive_writer.CreateFile, drive_writer.RemoveFile
        gone, is_file = OSError(ENOENT, 'gone'), OSError(ENOTDIR, 'a file')
        both = [call.hold('new'), call.fsync(6), call.hold('old')]
        one = [call.hold('a'), call.fsync(5)]
        filled = sentinel.filled
        for name, step, folders, entry, held, ended in (
            ('flushes the new folder of a move, then the old one',
             t.make_step(), {'old': 5, 'new': 6}, filled,
             [*both, call.fsync(5)], 'done'),
            ('ends a move back', t.make_step(undoes=sentinel.move),
             {'old': 5, 'new': 6}, filled, [*both, call.fsync(5)], 'undone'),
            ('passes a missing folder that a move empties', t.make_step(),
             {'old': gone, 'new': 6}, filled, both, 'done'),
            ('passes a file in place of that folder', t.make_step(),
             {'old': is_file, 'new': 6}, filled, both, 'done'),
            ('flushes the folder of a new file 1 time',
             t.make_file_step(create, scratch='a/.x.part'), {'a': 5}, filled,
             one, 'done'),
            ('ends a delete', t.make_file_step(remove, known=4), {'a': 5},
             None, one, 'done'),
            ('passes a new file that is gone with its folder',
             t.make_file_step(remove, undoes=sentinel.created), {'a': gone},
             None, [call.hold('a')], 'undone'),
            ('ends the removal of a folder',
             t.make_folder_step(drive_writer.RemoveFolder), {'a': 5}, None,
             one, 'done'),
            ('passes a new folder that is gone with the folder above it',
             t.make_folder_step(drive_writer.RemoveFolder, sentinel.made),
             {'a': gone}, None, [call.hold('a')], 'undone'),
        ):  # fmt: skip
            with t.subTest(name):
                t.hold_each(folders, entry)
                calls = Mock(spec=[])
                for double, mock in (
                    ('check_root', t.drive.check_root), ('hold', t.drive.hold),
                    ('fsync', os.fsync), ('record', t.journal.record),
                ):  # fmt: skip
                    calls.attach_mock(mock, double)
                    mock.reset_mock()

                ret = t.writer.settle(step)

                t.assertIsNone(ret)
                t.assertEqual(
                    calls.mock_calls,
                    [call.check_root(), *held, call.record(ended, step.row)],
                )

        changed = (
            'file changed during its step: a/x.yaml; stop each other program '
            'that writes to the drive, then run the command again'
        )
        for name, undoes, folder, entry, expected in (
            ('a deleted file that is back', None, 5, sentinel.file, changed),
            ('a removed new file that is back', sentinel.created, 5,
             sentinel.file, changed),
            ('a deleted file whose folder is missing', None, gone, None,
             'no folder'),
            ('a deleted file whose folder is a file', None, is_file, None,
             'no folder'),
        ):  # fmt: skip
            with t.subTest('writes no line', step=name):
                t.journal.record.reset_mock()
                t.hold_each({'a': folder}, entry)
                step = t.make_file_step(
                    remove, undoes=undoes, folder_text='no folder'
                )

                with t.assertRaises(drive_writer.RunStopped) as caught:
                    t.writer.settle(step)

                t.assertEqual(str(caught.exception), expected)
                t.journal.record.assert_not_called()

    @patch(f'{SRC}.os', autospec=True)
    def test_settle_filled_path(t, _: Mock) -> None:
        again = sentinel.reversed
        for name, step, path in (
            ('a move', t.make_step(), 'new/b.mkv'),
            ('a move back', t.make_step(undoes=again), 'new/b.mkv'),
            ('a new file',
             t.make_file_step(drive_writer.CreateFile, scratch='a/.x.part'),
             'a/x.yaml'),
            ('a new folder', t.make_folder_step(drive_writer.MakeFolder),
             'a/b'),
            ('a folder that comes back',
             t.make_folder_step(drive_writer.MakeFolder, again), 'a/b'),
        ):  # fmt: skip
            for at_the_folder, found in (
                ('no entry', OSError(ENOENT, 'gone')),
                ('a file', OSError(ENOTDIR, 'a file')),
                ('an empty folder', 6),
            ):
                with t.subTest(
                    'writes no line', step=name, at_the_folder=at_the_folder
                ):
                    t.journal.record.reset_mock()
                    folder = str(Path(path).parent)
                    t.hold_each({'old': 5, folder: found})

                    with t.assertRaises(drive_writer.RunStopped) as caught:
                        t.writer.settle(step)

                    t.assertEqual(
                        str(caught.exception),
                        f'file changed during its step: {path}; stop each '
                        'other program that writes to the drive, then run the '
                        'command again',
                    )
                    t.journal.record.assert_not_called()

    @patch(f'{SRC}.os', autospec=True)
    def test_clear_scratch(t, os: Mock) -> None:
        step = t.make_file_step(drive_writer.CreateFile, scratch='a/.x.part')
        step.source_refusal.return_value = ''
        places = {'a/.x.part': (5, '.x.part')}
        gone = OSError(ENOENT, 'gone')
        with t.subTest('removes the file from its held folder'):
            held = t.hold(places)
            calls = Mock(spec=[])
            for name, double in (
                ('check_root', t.drive.check_root), ('hold', t.drive.hold),
                ('source_refusal', step.source_refusal),
                ('check', t.journal.check), ('unlink', os.unlink),
            ):  # fmt: skip
                calls.attach_mock(double, name)

            ret = t.writer.clear_scratch(step)

            t.assertIsNone(ret)
            t.assertEqual(
                calls.mock_calls,
                [
                    call.check_root(),
                    call.hold('a'),
                    call.source_refusal(held),
                    call.check(),
                    call.unlink('.x.part', dir_fd=5),
                ],
            )

        for name, hold, act in (
            ('passes a missing folder', gone, None),
            ('passes a missing file', None, gone),
        ):
            with t.subTest(name):
                t.hold(places)
                t.drive.hold.side_effect = hold
                os.unlink.side_effect = act
                ret = t.writer.clear_scratch(step)
                t.assertIsNone(ret)

        with t.subTest('names the path of an error'):
            t.hold(places)
            os.unlink.side_effect = OSError(EBUSY, 'busy', '.x.part')

            with t.assertRaises(OSError) as caught:
                t.writer.clear_scratch(step)

            t.assertEqual(
                str(caught.exception), "[Errno 16] busy: '/drive/a/.x.part'"
            )

        with t.subTest('removes no entry that the drive refuses'):
            t.hold(places)
            os.unlink.reset_mock()
            step.source_refusal.return_value = 'refused'

            with t.assertRaises(drive_writer.RunStopped) as caught:
                t.writer.clear_scratch(step)

            t.assertEqual(str(caught.exception), 'refused')
            os.unlink.assert_not_called()

    @patch(f'{SRC}.rename', autospec=True)
    @patch(f'{SRC}.os', autospec=True)
    def test_take_missing_folders(t, os: Mock, rename: MagicMock) -> None:
        t.writer._is_proved = True
        step = t.make_step(new='old/x/y/a.mkv', undoes=sentinel.move)
        moved = t.hold({
            'old/a.mkv': (5, 'a.mkv'), 'old/x/y/a.mkv': (9, 'a.mkv'),
        })  # fmt: skip
        x_parent = t.hold({'old/x': (7, 'x')})
        y_parent = t.hold({'old/x/y': (8, 'y')})
        t.drive.entry.side_effect = {'old': sentinel.folder}.get
        calls = Mock(spec=[])
        for name, double in (
            ('hold', t.drive.hold), ('check', t.journal.check),
            ('mkdir', os.mkdir), ('fsync', os.fsync), ('rename', rename),
        ):  # fmt: skip
            calls.attach_mock(double, name)
        with t.subTest('makes each missing folder of an old path'):
            blocks = map(nullcontext, (x_parent, y_parent, moved))
            t.drive.hold.side_effect = blocks

            ret = t.writer.take(step)

            t.assertIsNone(ret)
            t.assertEqual(
                calls.mock_calls,
                [
                    call.check(),
                    call.hold('old'),
                    call.mkdir('x', dir_fd=7),
                    call.fsync(7),
                    call.check(),
                    call.hold('old/x'),
                    call.mkdir('y', dir_fd=8),
                    call.fsync(8),
                    call.check(),
                    call.hold('old', 'old/x/y'),
                    call.rename('a.mkv', 'a.mkv', 5, 9),
                    call.fsync(9),
                    call.fsync(5),
                ],
            )

        t.drive.hold.side_effect = None
        t.drive.hold.return_value = nullcontext(x_parent)
        with t.subTest('goes on after no change of the journal'):
            os.mkdir.reset_mock()
            rename.reset_mock()
            t.journal.check.side_effect = [None, stop := Exception('changed')]

            with t.assertRaises(Exception) as caught:
                t.writer.take(step)

            t.assertIs(caught.exception, stop)
            os.mkdir.assert_called_once_with('x', dir_fd=7)
            rename.assert_not_called()

        t.journal.check.side_effect = None
        with t.subTest('names the missing folder that the system refuses'):
            os.mkdir.side_effect = OSError(EACCES, 'denied', 'x')

            with t.assertRaises(PermissionError) as caught:
                t.writer.take(step)

            t.assertEqual(
                str(caught.exception), "[Errno 13] denied: '/drive/old/x'"
            )

        with t.subTest('names the missing folder at a flush that fails'):
            os.mkdir.side_effect = None
            os.fsync.side_effect = OSError(EINVAL, 'no flush')

            with t.assertRaises(drive_writer.RunStopped) as caught:
                t.writer.take(step)

            t.assertEqual(
                str(caught.exception),
                'the flush of a folder fails after the step of old/x: '
                'no flush',
            )

    @patch(f'{SRC}._check_flush', autospec=True)
    @patch(f'{SRC}._probe_failure', autospec=True)
    @patch.object(drive_writer.DriveWriter, '_scratch_file', autospec=True)
    def test_prove(
        t,
        new_scratch_file: MagicMock,
        probe_failure: MagicMock,
        check_flush: MagicMock,
    ) -> None:
        t.drive.hold.return_value = block_of(
            Mock(spec=['descriptors'], descriptors=[sentinel.root])
        )
        with t.subTest('passes a rename that refuses'):
            blocks = [block_of('first'), block_of('second')]
            new_scratch_file.side_effect = blocks
            probe_failure.return_value = ''

            ret = t.writer.prove()

            t.assertIsNone(ret)
            t.assertIs(t.writer._is_proved, True)
            check_flush.assert_called_once_with(sentinel.root)
            t.drive.check_root.assert_called_once_with()
            t.drive.hold.assert_called_once_with('.')
            t.assertEqual(
                new_scratch_file.call_args_list,
                [
                    call(t.writer, sentinel.root, missing_ok=True),
                    call(t.writer, sentinel.root),
                ],
            )
            probe_failure.assert_called_once_with(
                'first', 'second', sentinel.root
            )
            for block in blocks:
                block.__exit__.assert_called_once()

        with t.subTest('stops at a rename that does not refuse'):
            blocks = [block_of('first'), block_of('second')]
            new_scratch_file.side_effect = blocks
            probe_failure.return_value = 'cause'
            t.writer._is_proved = False

            with t.assertRaises(drive_writer.RunStopped) as caught:
                t.writer.prove()

            t.assertEqual(
                str(caught.exception), 'probe failed, nothing changed: cause'
            )
            t.assertIs(t.writer._is_proved, False)
            for block in blocks:
                block.__exit__.assert_called_once()

        with t.subTest('makes no scratch file when the root has no flush'):
            new_scratch_file.reset_mock()
            check_flush.side_effect = stop = Exception('no flush')

            with t.assertRaises(Exception) as caught:
                t.writer.prove()

            t.assertIs(caught.exception, stop)
            new_scratch_file.assert_not_called()

        with t.subTest('makes no scratch file at another root'):
            new_scratch_file.reset_mock()
            t.drive.check_root.side_effect = stop = Exception('another root')

            with t.assertRaises(Exception) as caught:
                t.writer.prove()

            t.assertIs(caught.exception, stop)
            new_scratch_file.assert_not_called()

    @patch(f'{SRC}.named', autospec=True)
    @patch(f'{SRC}.token_hex', autospec=True, return_value='feed')
    @patch(f'{SRC}.os', autospec=True)
    def test__scratch_file(
        t, os: Mock, token_hex: MagicMock, named: MagicMock
    ) -> None:
        os.O_WRONLY, os.O_CREAT = O_WRONLY, O_CREAT
        os.O_EXCL, os.O_NOFOLLOW = O_EXCL, O_NOFOLLOW
        name = '.video-library-probe-feed'
        with t.subTest('default parameters'):
            os.unlink.side_effect = OSError(ENOENT, 'gone')
            with (
                t.assertRaises(FileNotFoundError),
                t.writer._scratch_file(sentinel.root),
            ):
                pass

        with t.subTest('makes a new file, and removes it after the block'):
            os.reset_mock(side_effect=True)
            t.journal.check.reset_mock()
            os.open.return_value = sentinel.file

            with t.writer._scratch_file(sentinel.root) as ret:
                os.unlink.assert_not_called()

            t.assertEqual(ret, name)
            t.journal.check.assert_called_once_with()
            os.open.assert_called_once_with(
                name,
                O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW,
                0o600,
                dir_fd=sentinel.root,
            )
            os.close.assert_called_once_with(sentinel.file)
            os.unlink.assert_called_once_with(name, dir_fd=sentinel.root)

        with t.subTest('removes the file after an error of the block'):
            os.unlink.reset_mock()
            stop = Exception('stop')

            with (
                t.assertRaises(Exception) as caught,
                t.writer._scratch_file(sentinel.root),
            ):
                raise stop

            t.assertIs(caught.exception, stop)
            os.unlink.assert_called_once_with(name, dir_fd=sentinel.root)

        with t.subTest('passes a file that the block can take away'):
            os.unlink.side_effect = OSError(ENOENT, 'gone')
            with t.writer._scratch_file(sentinel.root, missing_ok=True) as ret:
                t.assertEqual(ret, name)
            os.unlink.side_effect = None

        for root, full in (
            (Path('/drive'), Path('/drive', name)),
            (Path('drive'), Path.cwd() / 'drive' / name),
        ):
            with t.subTest('names the full path in each error', root=root):
                named.reset_mock()
                t.drive.root = root

                with t.writer._scratch_file(sentinel.root) as ret:
                    t.assertEqual(named.call_args_list, [call(full)])

                t.assertEqual(ret, name)
                t.assertEqual(named.call_args_list, [call(full), call(full)])

        with t.subTest('makes no file after a change of the journal'):
            os.open.reset_mock()
            t.journal.check.side_effect = stop = Exception('changed')

            with (
                t.assertRaises(Exception) as caught,
                t.writer._scratch_file(sentinel.root),
            ):
                t.fail('the block ran')

            t.assertIs(caught.exception, stop)
            os.open.assert_not_called()


class CheckFlushTests(TestCase):
    """Unit tests for video_library.drive_writer._check_flush."""

    @patch(f'{SRC}.os', autospec=True)
    def test__check_flush(t, os: Mock) -> None:
        with t.subTest('passes a root that flushes'):
            ret = drive_writer._check_flush(sentinel.root)

            t.assertIsNone(ret)
            os.fsync.assert_called_once_with(sentinel.root)

        with t.subTest('stops at a flush that fails'):
            os.fsync.side_effect = OSError(EINVAL, 'no flush')

            with t.assertRaises(drive_writer.RunStopped) as caught:
                drive_writer._check_flush(sentinel.root)

            t.assertEqual(
                str(caught.exception),
                'probe failed, nothing changed: the flush of the root folder '
                'fails: no flush',
            )


class ProbeFailureTests(TestCase):
    """Unit tests for video_library.drive_writer._probe_failure."""

    @patch(f'{SRC}.rename', autospec=True)
    def test__probe_failure(t, rename: MagicMock) -> None:
        for name, side_effect, expected in (
            ('passes a rename that refuses to replace', FileExistsError,
             ''),
            ('fails a rename that replaces the file', None,
             ('the rename replaces an existing file; a run needs a rename '
              'under the root that refuses to replace a file')),
            ('fails a rename that fails', OSError(1, 'error text'),
             ('the rename fails: error text; a run needs a rename under the '
              'root that refuses to replace a file')),
        ):  # fmt: skip
            with t.subTest(name):
                rename.reset_mock()
                rename.side_effect = side_effect

                ret = drive_writer._probe_failure(
                    'first', 'second', sentinel.root
                )

                t.assertEqual(ret, expected)
                rename.assert_called_once_with(
                    'first', 'second', sentinel.root, sentinel.root
                )

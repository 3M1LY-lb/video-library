from pathlib import Path
from unittest import TestCase
from unittest.mock import (
    MagicMock,
    Mock,
    PropertyMock,
    call,
    create_autospec,
    patch,
)

from video_library import apply
from video_library.apply import Row

REMOVE = Row('remove', 'shows/x/a.mkv', '_removed/shows/x/a.mkv', '')
FILL = Row('move', 'New/a.mkv', 'shows/x/a.mkv', '')
KEEP = Row('keep', 'shows/x/k.mkv', 'shows/x/k.mkv', '')
OTHER_KEEP = Row('keep', 'Old/k.mkv', 'Old/k.mkv', '')
MOVE = Row('move', 'old/moved.mkv', 'new/moved.mkv', '')
OTHER_MOVE = Row('move', 'old/other.mkv', 'new/other.mkv', '')
MADE = Row('mkdir', '', 'new', '')
CREATED = Row('create', '', 'new/INFO.yaml', '')
MADE_AGAIN = Row('rmdir', 'old', '', '')
OTHER_STEP = apply.MoveFile('old/other.mkv', 'new/other.mkv', apply.UNLISTED)
FILE = apply.DriveEntry(
    is_file=True, is_folder=False, size=4, other_device=False
)
FOLDER = apply.DriveEntry(
    is_file=False, is_folder=True, size=0, other_device=False
)


class DriveRunTests(TestCase):
    """Unit tests for video_library.apply.DriveRun."""

    def setUp(t) -> None:
        t.drive_run = apply.DriveRun(
            create_autospec(apply.Drive, instance=True, root=Path('root')),
            [],
            {},
            Path('preview'),
            Path('journal'),
            # Default: scope='',
        )

    def test__step(t) -> None:
        t.drive_run._sizes = {'old/moved.mkv': 4}
        deleted = Row('delete', 'old/moved.mkv', '', '')
        remove = Row('remove', 'old/moved.mkv', 'new/moved.mkv', '')
        paths = ('old/moved.mkv', 'new/moved.mkv')
        created = apply.CreateFile(
            'new/INFO.yaml', Path('preview/new/INFO.yaml')
        )
        for name, row, listed, expected in (
            ('a move', MOVE, True, apply.MoveFile(*paths, 4)),
            ('a move that does not test the size', MOVE, False,
             apply.MoveFile(*paths, None)),
            ('a move that the listing does not hold', OTHER_MOVE, True,
             OTHER_STEP),
            ('a remove', remove, True, apply.MoveFile(*paths, 4, 'remove')),
            ('a new file', CREATED, True, created),
            ('a new folder', MADE, True, apply.MakeFolder('new')),
            ('an old folder', MADE_AGAIN, True, apply.RemoveFolder('old')),
            ('a delete', deleted, True, apply.RemoveFile('old/moved.mkv', 4)),
        ):  # fmt: skip
            with t.subTest(name):
                ret = t.drive_run._step(row, listed)
                t.assertEqual(ret, expected)

    def test__kept_rows(t) -> None:
        for name, scope, expected in (
            ('takes each keep row of a run without a scope', '',
             [KEEP, OTHER_KEEP]),
            ('takes the keep rows of the scope folder', 'shows/x', [KEEP]),
        ):  # fmt: skip
            with t.subTest(name):
                t.drive_run._rows = [FILL, KEEP, REMOVE, OTHER_KEEP]
                t.drive_run._scope = scope

                ret = t.drive_run._kept_rows

                t.assertEqual(ret, expected)

    def test__in_scope(t) -> None:
        for name, scope, new, expected in (
            ('holds each row of a run without a scope', '', 'Old/k.mkv',
             True),
            ('holds a row of the scope folder', 'shows/x', 'shows/x/k.mkv',
             True),
            ('holds no row of a folder that starts with the scope name',
             'shows/x', 'shows/xy/k.mkv', False),
        ):  # fmt: skip
            with t.subTest(name):
                t.drive_run._scope = scope
                ret = t.drive_run._in_scope(Row('keep', new, new, ''))
                t.assertIs(ret, expected)

    @patch.object(apply.DriveRun, '_dry_apply', autospec=True)
    @patch.object(apply.DriveRun, '_take', autospec=True)
    @patch.object(apply.DriveRun, '_refuse', autospec=True)
    @patch.object(apply.DriveRun, '_done', autospec=True)
    @patch.object(apply.DriveRun, '_root_refusal', autospec=True)
    @patch.object(apply.DriveRun, '_preview_refusal', autospec=True)
    @patch.object(apply.DriveRun, '_resume', autospec=True)
    @patch.object(apply.DriveRun, '_probe', autospec=True)
    @patch.object(apply.DriveRun, '_check_journal', autospec=True)
    @patch.object(apply.DriveRun, '_steps', new_callable=PropertyMock)
    def test_apply(
        t,
        run_steps: MagicMock,
        check_journal: MagicMock,
        probe: MagicMock,
        resume: MagicMock,
        preview_refusal: MagicMock,
        root_refusal: MagicMock,
        done: MagicMock,
        refuse: MagicMock,
        take: MagicMock,
        dry_apply: MagicMock,
    ) -> None:
        run_steps.return_value = [MOVE]
        take.return_value = ['taken']
        dry_apply.return_value = iter(['dry step'])
        doubles = {
            'dry_apply': dry_apply,
            'check_journal': check_journal,
            'probe': probe,
            'resume': resume,
            'preview_refusal': preview_refusal,
            'root_refusal': root_refusal,
            'done': done,
            'refuse': refuse,
            'take': take,
        }

        with t.subTest('a dry run takes no step on the drive'):
            steps = _steps(doubles)

            ret = list(t.drive_run.apply(real=False))

            t.assertEqual(ret, ['dry step'])
            t.assertEqual(steps.mock_calls, [call.dry_apply(t.drive_run)])

        with t.subTest('a real run probes first, then takes each step'):
            steps = _steps(doubles)
            preview_refusal.return_value = ''
            root_refusal.return_value = ''
            done.return_value = False

            ret = list(t.drive_run.apply(real=True))

            t.assertEqual(ret, ['taken'])
            t.assertEqual(
                steps.mock_calls,
                [
                    call.check_journal(t.drive_run),
                    call.probe(t.drive_run),
                    call.resume(t.drive_run),
                    call.preview_refusal(t.drive_run, MOVE),
                    call.root_refusal(t.drive_run, MOVE),
                    call.done(t.drive_run, MOVE),
                    call.refuse(t.drive_run, MOVE),
                    call.take(t.drive_run, MOVE),
                ],
            )

        with t.subTest('lists a step that the drive shows done'):
            preview_refusal.return_value = ''
            root_refusal.return_value = ''
            done.return_value = True

            ret = list(t.drive_run.apply(real=True))

            t.assertEqual(ret, ['done before: old/moved.mkv'])

        with t.subTest('stops at a preview file that leaves its folder'):
            preview_refusal.return_value = 'preview refusal'

            with t.assertRaises(apply.RunStopped) as caught:
                list(t.drive_run.apply(real=True))

            t.assertEqual(str(caught.exception), 'preview refusal')

        with t.subTest('stops at a path outside the root before a read'):
            steps = _steps(doubles)
            preview_refusal.return_value = ''
            root_refusal.return_value = 'root refusal'

            with t.assertRaises(apply.RunStopped) as caught:
                list(t.drive_run.apply(real=True))

            t.assertEqual(str(caught.exception), 'root refusal')
            t.assertEqual(
                steps.mock_calls,
                [
                    call.check_journal(t.drive_run),
                    call.probe(t.drive_run),
                    call.resume(t.drive_run),
                    call.preview_refusal(t.drive_run, MOVE),
                    call.root_refusal(t.drive_run, MOVE),
                ],
            )

    @patch.object(apply, '_DriveModel', autospec=True)
    @patch.object(apply.DriveRun, '_model_step', autospec=True)
    @patch.object(apply.DriveRun, '_row_failures', autospec=True)
    @patch.object(apply.DriveRun, '_kept_rows', new_callable=PropertyMock)
    @patch.object(apply.DriveRun, '_steps', new_callable=PropertyMock)
    @patch.object(apply.DriveRun, '_run_failures', new_callable=PropertyMock)
    @patch.object(apply.DriveRun, '_leftovers', new_callable=PropertyMock)
    def test__dry_apply(
        t,
        leftovers: MagicMock,
        run_failures: MagicMock,
        run_steps: MagicMock,
        kept_rows: MagicMock,
        row_failures: MagicMock,
        model_step: MagicMock,
        drive_model: MagicMock,
    ) -> None:
        drive = drive_model.return_value
        leftovers.return_value = ['new/scratch']
        run_steps.return_value = [MOVE, OTHER_MOVE]
        kept_rows.return_value = [KEEP]
        move, other = (t.drive_run, MOVE), (t.drive_run, OTHER_MOVE)
        for name, run, rows, stepped, taken, expected, count in (
            ('lists each step of a clean run', [], [[], [], []],
             [['step'], ['other step']], [], ['step', 'other step'], ''),
            ('lists the failures of a row, and goes on', [],
             [['size', 'taken'], [], []], [['other step']], [MOVE],
             ['size', 'taken', 'other step'], '2 problems'),
            ('lists a stop of a step test in the model', [], [[], [], []],
             [apply.RunStopped('stop'), ['other step']], [MOVE],
             ['stop', 'other step'], '1 problem'),
            ('lists a refusal of the drive', [], [[], [], []],
             [['step'], apply.DriveRefusal('refusal')], [OTHER_MOVE],
             ['step', 'refusal'], '1 problem'),
            ('lists a read that fails in a row test', [],
             [OSError('no read'), [], []], [['other step']], [MOVE],
             ['no read', 'other step'], '1 problem'),
            ('lists the failures of the run first', ['journal'],
             [[], [], []], [['step'], ['other step']], [],
             ['journal', 'step', 'other step'], '1 problem'),
            ('lists the failure of a keep row, which is no step', [],
             [[], [], ['kept']], [['step'], ['other step']], [KEEP],
             ['step', 'other step', 'kept'], '1 problem'),
            ('lists and counts equal failures once', [],
             [['link'], ['link'], []], [], [MOVE, OTHER_MOVE], ['link'],
             '1 problem'),
        ):  # fmt: skip
            with t.subTest(name):
                run_failures.return_value = run
                row_failures.reset_mock()
                row_failures.side_effect = rows
                model_step.side_effect = stepped
                drive.take.reset_mock()
                lines: list[str] = []
                stop = ''

                try:
                    lines.extend(t.drive_run._dry_apply())
                except apply.RunStopped as stopped:
                    stop = str(stopped)

                t.assertEqual(lines, expected)
                t.assertEqual(
                    stop,
                    count and f'dry run found {count}, nothing changed',
                )
                t.assertEqual(drive.take.mock_calls, [call(r) for r in taken])
                # Each step runs against the model, not against the drive.
                drives = {c.args[0]._drive for c in model_step.mock_calls}
                t.assertLessEqual(drives, {drive})
                t.assertEqual(
                    row_failures.mock_calls,
                    [call(*move), call(*other), call(t.drive_run, KEEP)],
                )
        drive_model.assert_called_with(t.drive_run._drive, ['new/scratch'])

    @patch.object(apply.DriveRun, '_known', autospec=True)
    @patch.object(apply.DriveRun, '_last_entries', new_callable=PropertyMock)
    def test__leftovers(t, last_entries: MagicMock, known: MagicMock) -> None:
        t.drive_run._drive.is_long_name.return_value = False
        other = Row('create', '', 'other/INFO.yaml', '')
        known.side_effect = lambda run, row: row is not other
        last_entries.return_value = [
            apply.Entry(1, 'start', MOVE),
            apply.Entry(2, 'start', CREATED),
            apply.Entry(3, 'start', other),
            apply.Entry(4, 'done', CREATED),
        ]

        ret = t.drive_run._leftovers

        t.assertEqual(ret, ['new/.INFO.yaml.video-library-partial'])

    @patch.object(apply.DriveRun, '_folder_problem', autospec=True)
    @patch.object(apply.DriveRun, '_preview_data', autospec=True)
    @patch.object(apply.DriveRun, '_check_step', autospec=True)
    @patch.object(apply.DriveRun, '_kept_folder', autospec=True)
    @patch.object(apply.DriveRun, '_done', autospec=True)
    def test__model_step(
        t,
        done: MagicMock,
        kept_folder: MagicMock,
        check_step: MagicMock,
        preview_data: MagicMock,
        folder_problem: MagicMock,
    ) -> None:
        run = t.drive_run
        run._drive = create_autospec(apply._DriveModel, instance=True)
        folder_problem.return_value = ''
        run._drive.entry.side_effect = {'kept': FOLDER}.get
        kept_move = Row('move', 'old/moved.mkv', 'kept/moved.mkv', '')
        doubles = {
            'check_step': check_step,
            'preview_data': preview_data,
            'folder_problem': folder_problem,
            'take': run._drive.take,
        }
        for name, row, is_done, kept, expected, calls in (
            ('takes no step that is done', MOVE, True, '',
             ['done before: old/moved.mkv'], []),
            ('takes no old folder that holds an entry', MADE_AGAIN, False,
             'not empty: old', ['not empty: old'], []),
            ('takes a move after its tests', MOVE, False, '',
             ['make folder: new', 'move: old/moved.mkv -> new/moved.mkv'],
             [call.check_step(run, MOVE), call.folder_problem(run, 'new'),
              call.take(MOVE)]),
            ('makes no folder that is there', kept_move, False, '',
             ['move: old/moved.mkv -> kept/moved.mkv'],
             [call.check_step(run, kept_move),
              call.folder_problem(run, 'kept'), call.take(kept_move)]),
            ('reads the preview file of a new file', CREATED, False, '',
             ['make folder: new', 'create: new/INFO.yaml'],
             [call.check_step(run, CREATED), call.preview_data(run, CREATED),
              call.folder_problem(run, 'new'), call.take(CREATED)]),
        ):  # fmt: skip
            with t.subTest(name):
                steps = _steps(doubles)
                done.return_value = is_done
                kept_folder.return_value = kept

                ret = run._model_step(row)

                t.assertEqual(ret, expected)
                t.assertEqual(steps.mock_calls, calls)

    def test__begin(t) -> None:
        t.drive_run._journal = Mock(spec=apply.Journal)
        check_root = t.drive_run._drive.check_root
        record = t.drive_run._journal.record
        steps = _steps({'check_root': check_root, 'record': record})
        with t.subTest('tests the root, then writes the entry'):
            t.drive_run._begin('start', MOVE)
            t.assertEqual(
                steps.mock_calls,
                [call.check_root(), call.record('start', MOVE)],
            )

        with t.subTest('writes no entry at another root'):
            record.reset_mock()
            check_root.side_effect = apply.RunStopped('another root')
            with t.assertRaises(apply.RunStopped):
                t.drive_run._begin('start', MOVE)
            record.assert_not_called()

    def test__path(t) -> None:
        t.drive_run._journal = create_autospec(apply.Journal, instance=True)
        with t.subTest('gives the path below the root'):
            ret = t.drive_run._path('old/moved.mkv')

            t.assertEqual(ret, Path('root/old/moved.mkv'))
            t.drive_run._journal.check.assert_called_once_with()

        with t.subTest('gives no path when the journal changed'):
            stop = apply.RunStopped('changed')
            t.drive_run._journal.check.side_effect = stop

            with t.assertRaises(apply.RunStopped) as caught:
                t.drive_run._path('old/moved.mkv')

            t.assertIs(caught.exception, stop)

    @patch.object(apply, 'mkstemp', autospec=True)
    @patch.object(apply.DriveRun, '_path', autospec=True)
    def test__scratch_file(t, path: MagicMock, mkstemp: MagicMock) -> None:
        path.side_effect = stop = apply.RunStopped('changed')

        with t.assertRaises(apply.RunStopped) as caught:
            t.drive_run._scratch_file()

        t.assertIs(caught.exception, stop)
        path.assert_called_once_with(t.drive_run, '.')
        mkstemp.assert_not_called()

    @patch.object(apply, '_DriveModel', autospec=True)
    @patch.object(apply.DriveRun, '_reverse', autospec=True)
    @patch.object(apply.DriveRun, '_check_undo', autospec=True)
    @patch.object(apply.DriveRun, '_undo_failures', autospec=True)
    @patch.object(apply.DriveRun, '_refuse', autospec=True)
    @patch.object(apply.DriveRun, '_resume', autospec=True)
    @patch.object(apply.DriveRun, '_probe', autospec=True)
    @patch.object(apply.DriveRun, '_undo_rows', new_callable=PropertyMock)
    @patch.object(apply.DriveRun, '_check_previews', autospec=True)
    @patch.object(apply.DriveRun, '_check_journal', autospec=True)
    @patch.object(apply.DriveRun, '_leftovers', new_callable=PropertyMock)
    def test_undo(
        t,
        leftovers: MagicMock,
        check_journal: MagicMock,
        check_previews: MagicMock,
        undo_rows: MagicMock,
        probe: MagicMock,
        resume: MagicMock,
        refuse: MagicMock,
        undo_failures: MagicMock,
        check_undo: MagicMock,
        reverse: MagicMock,
        drive_model: MagicMock,
    ) -> None:
        drive = drive_model.return_value
        drive.names.return_value = []
        leftovers.return_value = ['new/scratch']
        undo_failures.return_value = []
        t.drive_run._journal = Mock(spec=apply.Journal)
        doubles = {
            'check_journal': check_journal,
            'check_previews': check_previews,
            'probe': probe,
            'resume': resume,
            'refuse': refuse,
            'undo_failures': undo_failures,
            'check_undo': check_undo,
            'drive': drive,
            'record': t.drive_run._journal.record,
            'reverse': reverse,
        }

        with t.subTest('a dry run lists each problem, then stops'):
            steps = _steps(doubles)
            undo_rows.return_value = [MOVE, MADE]
            undo_failures.side_effect = [
                ['new path problem', 'old path problem'],
                ['folder problem'],
            ]
            lines: list[str] = []

            with t.assertRaises(apply.RunStopped) as caught:
                lines.extend(t.drive_run.undo(real=False))

            t.assertEqual(
                lines,
                ['new path problem', 'old path problem', 'folder problem'],
            )
            t.assertEqual(
                str(caught.exception),
                'dry run found 3 problems, nothing changed',
            )
            drive_model.assert_called_once_with(
                t.drive_run._drive, ['new/scratch']
            )
            t.assertEqual(
                steps.mock_calls,
                [
                    call.check_journal(t.drive_run),
                    call.check_previews(t.drive_run),
                    call.refuse(t.drive_run, MOVE),
                    call.undo_failures(t.drive_run, MOVE, drive, False),
                    call.drive.reverse(MOVE),
                    call.refuse(t.drive_run, MADE),
                    call.undo_failures(t.drive_run, MADE, drive, False),
                    call.drive.reverse(MADE),
                ],
            )

        with t.subTest(
            'a dry run tests each step in the model, and writes nothing'
        ):
            steps = _steps(doubles)
            undo_rows.return_value = [MOVE, MADE]
            undo_failures.side_effect = None

            ret = list(t.drive_run.undo(real=False))

            t.assertEqual(
                ret,
                [
                    'move back: new/moved.mkv -> old/moved.mkv',
                    'remove new folder: new',
                ],
            )
            t.assertEqual(
                steps.mock_calls,
                [
                    call.check_journal(t.drive_run),
                    call.check_previews(t.drive_run),
                    call.refuse(t.drive_run, MOVE),
                    call.undo_failures(t.drive_run, MOVE, drive, False),
                    call.drive.reverse(MOVE),
                    call.refuse(t.drive_run, MADE),
                    call.undo_failures(t.drive_run, MADE, drive, False),
                    call.drive.names('new'),
                    call.drive.reverse(MADE),
                ],
            )

        with t.subTest('a real run reverses a step between undo and undone'):
            steps = _steps(doubles)
            undo_rows.return_value = [MOVE]

            ret = list(t.drive_run.undo(real=True))

            t.assertEqual(ret, ['move back: new/moved.mkv -> old/moved.mkv'])
            t.assertEqual(
                steps.mock_calls,
                [
                    call.check_journal(t.drive_run),
                    call.check_previews(t.drive_run),
                    call.check_undo(t.drive_run),
                    call.probe(t.drive_run),
                    call.resume(t.drive_run),
                    call.refuse(t.drive_run, MOVE),
                    call.undo_failures(t.drive_run, MOVE, drive, True),
                    call.record('undo', MOVE),
                    call.reverse(t.drive_run, MOVE, drive),
                    call.record('undone', MOVE),
                ],
            )

        with t.subTest('a real run stops before the journal line of a step'):
            steps = _steps(doubles)
            undo_rows.return_value = [MOVE]
            undo_failures.return_value = ['stop line', 'other line']

            with t.assertRaises(apply.RunStopped) as caught:
                list(t.drive_run.undo(real=True))

            t.assertEqual(str(caught.exception), 'stop line')
            t.assertEqual(
                steps.mock_calls,
                [
                    call.check_journal(t.drive_run),
                    call.check_previews(t.drive_run),
                    call.check_undo(t.drive_run),
                    call.probe(t.drive_run),
                    call.resume(t.drive_run),
                    call.refuse(t.drive_run, MOVE),
                    call.undo_failures(t.drive_run, MOVE, drive, True),
                ],
            )

        with t.subTest('a run stops at a step that the root test refuses'):
            steps = _steps(doubles)
            undo_rows.return_value = [MOVE]
            refuse.side_effect = apply.RunStopped('root refusal')

            with t.assertRaises(apply.RunStopped) as caught:
                list(t.drive_run.undo(real=True))

            t.assertEqual(str(caught.exception), 'root refusal')
            t.assertEqual(
                steps.mock_calls,
                [
                    call.check_journal(t.drive_run),
                    call.check_previews(t.drive_run),
                    call.check_undo(t.drive_run),
                    call.probe(t.drive_run),
                    call.resume(t.drive_run),
                    call.refuse(t.drive_run, MOVE),
                ],
            )

        with t.subTest('a real run whose first test fails takes no step'):
            steps = _steps(doubles)
            check_undo.side_effect = apply.RunStopped('first problem')

            with t.assertRaises(apply.RunStopped) as caught:
                list(t.drive_run.undo(real=True))

            t.assertEqual(str(caught.exception), 'first problem')
            t.assertEqual(
                steps.mock_calls,
                [
                    call.check_journal(t.drive_run),
                    call.check_previews(t.drive_run),
                    call.check_undo(t.drive_run),
                ],
            )

    @patch.object(apply.DriveRun, '_preview_refusal', autospec=True)
    def test__check_previews(t, preview_refusal: MagicMock) -> None:
        t.drive_run._journal = create_autospec(apply.Journal, instance=True)
        t.drive_run._journal.entries = [
            apply.Entry(1, 'done', MOVE),
            apply.Entry(2, 'start', CREATED),
        ]

        with t.subTest('passes a journal whose preview files stay inside'):
            preview_refusal.return_value = ''

            ret = t.drive_run._check_previews()

            t.assertIsNone(ret)
            t.assertEqual(
                preview_refusal.mock_calls,
                [call(t.drive_run, MOVE), call(t.drive_run, CREATED)],
            )

        with t.subTest('stops at a preview file that leaves its folder'):
            preview_refusal.side_effect = ['', 'preview refusal']

            with t.assertRaises(apply.RunStopped) as caught:
                t.drive_run._check_previews()

            t.assertEqual(str(caught.exception), 'preview refusal')

    @patch.object(apply, '_DriveModel', autospec=True)
    @patch.object(apply.DriveRun, '_kept_text', autospec=True)
    @patch.object(apply.DriveRun, '_undo_failures', autospec=True)
    @patch.object(apply.DriveRun, '_refuse', autospec=True)
    @patch.object(apply.DriveRun, '_undo_rows', new_callable=PropertyMock)
    @patch.object(apply.DriveRun, '_leftovers', new_callable=PropertyMock)
    def test__check_undo(
        t,
        leftovers: MagicMock,
        undo_rows: MagicMock,
        refuse: MagicMock,
        undo_failures: MagicMock,
        kept_text: MagicMock,
        drive_model: MagicMock,
    ) -> None:
        run = t.drive_run
        drive = drive_model.return_value
        leftovers.return_value = ['new/scratch']
        undo_rows.return_value = [MOVE, MADE]
        doubles = {
            'refuse': refuse,
            'undo_failures': undo_failures,
            'kept_text': kept_text,
            'drive': drive,
        }

        with t.subTest('takes each reversal in the model, but no kept step'):
            steps = _steps(doubles)
            undo_failures.return_value = []
            kept_text.side_effect = ['', 'kept']

            ret = run._check_undo()

            t.assertIsNone(ret)
            drive_model.assert_called_once_with(run._drive, ['new/scratch'])
            t.assertEqual(
                steps.mock_calls,
                [
                    call.refuse(run, MOVE),
                    call.undo_failures(run, MOVE, drive, real=True),
                    call.kept_text(run, MOVE, drive),
                    call.drive.reverse(MOVE),
                    call.refuse(run, MADE),
                    call.undo_failures(run, MADE, drive, real=True),
                    call.kept_text(run, MADE, drive),
                ],
            )

        with t.subTest('stops with the first problem of a later step'):
            undo_failures.side_effect = [[], ['problem', 'other problem']]
            kept_text.side_effect = ['']

            with t.assertRaises(apply.RunStopped) as caught:
                run._check_undo()

            t.assertEqual(str(caught.exception), 'problem')

    @patch.object(apply.DriveRun, '_old_refusal', autospec=True)
    @patch.object(apply.DriveRun, '_new_failure', autospec=True)
    def test__undo_failures(
        t, new_failure: MagicMock, old_refusal: MagicMock
    ) -> None:
        drive = create_autospec(apply._DriveModel, instance=True)
        for name, row, entry, real, new, old, expected in (
            ('a missing made folder is the one problem of its step', MADE,
             None, False, 'new path problem', '',
             ['new folder missing, make it again: new']),
            ('a made folder that is there has no problem', MADE, FOLDER,
             False, '', '', []),
            ('a move takes the problems of its old path and its new path',
             MOVE, FILE, False, 'new path problem', 'old path problem',
             ['old path problem', 'new path problem']),
            ('a removed folder takes only the problem of its old path',
             MADE_AGAIN, None, False, 'new path problem', 'old path problem',
             ['old path problem']),
            ('a step without a problem has none', MOVE, FILE, False, '', '',
             []),
            ('a real run does not test the size of a moved file', MOVE, FILE,
             True, 'size problem', '', []),
            ('a real run takes the problems of both paths', MOVE, None, True,
             '', 'old path problem',
             ['old path problem',
              ('new path missing, put the file of old/moved.mkv back there: '
               'new/moved.mkv')]),
        ):  # fmt: skip
            with t.subTest(name):
                drive.entry.side_effect = {row.new: entry}.get
                new_failure.return_value = new
                old_refusal.return_value = old

                ret = t.drive_run._undo_failures(row, drive, real)

                t.assertEqual(ret, expected)

    @patch.object(apply.DriveRun, '_created', autospec=True)
    def test__kept_text(t, created: MagicMock) -> None:
        drive = create_autospec(apply._DriveModel, instance=True)
        deleted = Row('delete', 'old/a.mkv', '', '')
        for name, row, is_created, names, expected in (
            ('a delete has no reversal', deleted, False, [],
             'delete has no undo: old/a.mkv'),
            ('a new file that changed stays', CREATED, False, [],
             'changed since the run, kept: new/INFO.yaml'),
            ('a new file without a change goes', CREATED, True, [], ''),
            ('a made folder that holds an entry stays', MADE, False,
             ['notes.txt'], 'not empty, kept: new'),
            ('an empty made folder goes', MADE, False, [], ''),
            ('a move goes back', MOVE, False, [], ''),
        ):  # fmt: skip
            with t.subTest(name):
                created.return_value = is_created
                drive.names.return_value = names

                ret = t.drive_run._kept_text(row, drive)

                t.assertEqual(ret, expected)

    @patch.object(apply.DriveRun, '_expected_size', autospec=True)
    def test__new_failure(t, expected_size: MagicMock) -> None:
        drive = create_autospec(apply._DriveModel, instance=True)
        expected_size.return_value = 4
        for name, entry, expected in (
            ('passes the listed file at the new path', FILE, ''),
            ('fails a new path that holds nothing', None,
             ('new path missing, put the file of old/moved.mkv back there: '
              'new/moved.mkv')),
            ('fails a new path that holds a folder', FOLDER,
             ('new path missing, put the file of old/moved.mkv back there: '
              'new/moved.mkv')),
            ('fails a file of another size than the listing',
             FILE._replace(size=5),
             ('new path has another size, put the listed file back there: '
              'new/moved.mkv')),
        ):  # fmt: skip
            with t.subTest(name):
                drive.entry.side_effect = {'new/moved.mkv': entry}.get

                ret = t.drive_run._new_failure(MOVE, drive)

                t.assertEqual(ret, expected)

    def test__old_refusal(t) -> None:
        drive = create_autospec(apply._DriveModel, instance=True)
        for name, row, entry, expected in (
            ('refuses a move whose old path holds a folder', MOVE, FOLDER,
             'old path exists: old/moved.mkv'),
            ('passes a move whose old path is free', MOVE, None, ''),
            ('refuses a removed folder whose old path holds a file',
             MADE_AGAIN, FILE, 'old path exists: old'),
            ('passes a removed folder whose old path holds a folder',
             MADE_AGAIN, FOLDER, ''),
            ('passes a made folder, which has no old path', MADE, FILE, ''),
            ('passes a keep row, which has no reversal', KEEP, FILE, ''),
        ):  # fmt: skip
            with t.subTest(name):
                drive.entry.side_effect = {row.old: entry}.get

                ret = t.drive_run._old_refusal(row, drive)

                t.assertEqual(ret, expected)

        below = Row('rmdir', 'old/below', '', '')
        line = (
            'old folder is a file: old; move the file away, then run the '
            'command again'
        )
        for name, row, entry, expected in (
            ('refuses a move back below a file', MOVE, FILE, line),
            ('refuses a removed folder below a file', below, FILE, line),
            ('passes a move back into a folder', MOVE, FOLDER, ''),
        ):
            with t.subTest(name):
                drive.entry.side_effect = {'old': entry}.get

                ret = t.drive_run._old_refusal(row, drive)

                t.assertEqual(ret, expected)

    @patch.object(apply.DriveRun, '_undone', autospec=True)
    @patch.object(apply.DriveRun, '_done', autospec=True)
    def test__resumed_state(t, done: MagicMock, undone: MagicMock) -> None:
        for name, state, shown_done, shown_undone, expected in (
            ('keeps a done step', 'done', True, True, 'done'),
            ('takes a started step that the drive shows done', 'start',
             True, False, 'done'),
            ('keeps a started step that the drive does not show', 'start',
             False, True, 'start'),
            ('takes a started reversal that the drive shows undone', 'undo',
             False, True, 'undone'),
            ('keeps a started reversal that the drive does not show', 'undo',
             True, False, 'undo'),
            ('keeps an undone step', 'undone', True, True, 'undone'),
        ):  # fmt: skip
            with t.subTest(name):
                done.return_value = shown_done
                undone.return_value = shown_undone

                ret = t.drive_run._resumed_state(apply.Entry(1, state, MOVE))

                t.assertEqual(ret, expected)

    @patch.object(apply.DriveRun, '_resumed_state', autospec=True)
    @patch.object(apply.DriveRun, '_last_entries', new_callable=PropertyMock)
    def test__undo_rows(
        t, last_entries: MagicMock, resumed_state: MagicMock
    ) -> None:
        for name, state, resumed, expected in (
            ('takes a done step', 'done', 'done', [MOVE]),
            ('takes a stopped step that a resume completes', 'start', 'done',
             [MOVE]),
            ('skips a stopped step that a resume leaves open', 'start',
             'start', []),
            ('takes a stopped reversal that a resume leaves open', 'undo',
             'undo', [MOVE]),
            ('skips a stopped reversal that a resume completes', 'undo',
             'undone', []),
            ('skips an undone step', 'undone', 'undone', []),
        ):  # fmt: skip
            with t.subTest(name):
                last_entries.return_value = [apply.Entry(1, state, MOVE)]
                resumed_state.return_value = resumed

                ret = t.drive_run._undo_rows

                t.assertEqual(ret, expected)

        with t.subTest('takes the steps newest first'):
            last_entries.return_value = [
                apply.Entry(1, 'done', MOVE),
                apply.Entry(2, 'done', OTHER_MOVE),
            ]
            resumed_state.return_value = 'done'

            ret = t.drive_run._undo_rows

            t.assertEqual(ret, [OTHER_MOVE, MOVE])

    @patch.object(apply.DriveRun, '_root_refusal', autospec=True)
    def test__refusal(t, root_refusal: MagicMock) -> None:
        for name, row, refused, expected in (
            ('refuses a row with an open ruling by its old path',
             Row('move', 'old/held.mkv', 'new/held.mkv', 'held-case'), '',
             ("row has an open ruling: old/held.mkv; ruling 'held-case' "
              'is open in the plan')),
            ('refuses a create row with an open ruling by its new path',
             Row('create', '', 'new/held.yaml', 'held-case'), '',
             ("row has an open ruling: new/held.yaml; ruling 'held-case' "
              'is open in the plan')),
            ('takes the refusal of the root test', MOVE, 'root refusal',
             'root refusal'),
            ('passes a row inside the root without a ruling', MOVE,
             '', ''),
        ):  # fmt: skip
            with t.subTest(name):
                root_refusal.return_value = refused
                ret = t.drive_run._refusal(row)
                t.assertEqual(ret, expected)

    def test__root_refusal(t) -> None:
        refusal = t.drive_run._drive.refusal
        old, new = call('old/moved.mkv'), call('new/moved.mkv')
        for name, row, answers, expected, calls in (
            ('takes the refusal of the old path', MOVE, ['old refusal'],
             'old refusal', [old]),
            ('takes the refusal of the new path', MOVE, ['', 'new refusal'],
             'new refusal', [old, new]),
            ('passes a move that the drive takes', MOVE, ['', ''], '',
             [old, new]),
            ('tests the one path of a create row', CREATED, [''], '',
             [call('new/INFO.yaml')]),
        ):  # fmt: skip
            with t.subTest(name):
                refusal.reset_mock()
                refusal.side_effect = answers

                ret = t.drive_run._root_refusal(row)

                t.assertEqual(ret, expected)
                t.assertEqual(refusal.mock_calls, calls)

    @patch.object(apply.DriveRun, '_deleted', autospec=True)
    @patch.object(apply.DriveRun, '_delete_failure', autospec=True)
    def test__deletion(
        t, delete_failure: MagicMock, deleted: MagicMock
    ) -> None:
        row = Row('delete', 'old/deleted.mkv', '', '')
        for name, failure, done, size, expected in (
            ('names the failure of a row', 'failure', False, 0,
             'fails: failure'),
            ('names a row that the journal shows deleted', '', True, 0,
             'done before: old/deleted.mkv'),
            ('names a size of 1 byte', '', False, 1,
             'delete: old/deleted.mkv (1 byte)'),
            ('names a size of 3 bytes', '', False, 3,
             'delete: old/deleted.mkv (3 bytes)'),
        ):  # fmt: skip
            with t.subTest(name):
                delete_failure.return_value = failure
                deleted.return_value = done
                t.drive_run._sizes = {'old/deleted.mkv': size}

                ret = t.drive_run._deletion(row)

                t.assertEqual(ret, expected)

    @patch.object(apply.DriveRun, '_root_refusal', autospec=True)
    @patch.object(apply.DriveRun, '_known', autospec=True)
    def test__journal_failures(
        t, known: MagicMock, root_refusal: MagicMock
    ) -> None:
        drive_journal = create_autospec(apply.Journal, instance=True)
        drive_journal.path = Path('drive-journal.tsv')
        drive_journal.entries = [
            apply.Entry(1, 'done', MOVE),
            apply.Entry(2, 'done', OTHER_MOVE),
        ]
        t.drive_run._journal = drive_journal
        holds = t.drive_run._drive.holds
        for name, inside, foreign, refused, expected in (
            ('names the journal at a line that matches no row', False,
             [OTHER_MOVE], [],
             [('journal line 2 matches no row of the plan: move old/other.mkv '
               'new/other.mkv; journal drive-journal.tsv')]),
            ('names the refusal of a path of a line', False, [],
             [OTHER_MOVE],
             ['journal line 2: path refusal; journal drive-journal.tsv']),
            ('names a journal on the drive', True, [], [],
             ['journal lies on the drive: drive-journal.tsv']),
            ('passes a journal whose lines match the plan', False, [], [],
             []),
        ):  # fmt: skip
            with t.subTest(name):
                holds.reset_mock()
                holds.return_value = inside
                known.side_effect = lambda _, row, foreign=foreign: (
                    row not in foreign
                )
                root_refusal.side_effect = lambda _, row, refused=refused: (
                    'path refusal' if row in refused else ''
                )

                ret = t.drive_run._journal_failures

                t.assertEqual(ret, expected)
                holds.assert_called_once_with(drive_journal.path)

    @patch.object(apply.DriveRun, '_known', autospec=True)
    def test__scratch_refusal(t, known: MagicMock) -> None:
        refusal = t.drive_run._drive.scratch_refusal
        refusal.return_value = 'scratch refusal'
        is_long_name = t.drive_run._drive.is_long_name
        is_long_name.return_value = False
        for name, state, in_plan, expected in (
            ('refuses a started create row', 'start', True,
             'scratch refusal'),
            ('passes a done row', 'done', True, ''),
            ('passes a row whose undo started', 'undo', True, ''),
            ('passes an undone row', 'undone', True, ''),
            ('passes a row that is not in the plan', 'start', False, ''),
        ):  # fmt: skip
            with t.subTest(name):
                refusal.reset_mock()
                known.return_value = in_plan

                ret = t.drive_run._scratch_refusal(
                    apply.Entry(1, state, CREATED)
                )

                t.assertEqual(ret, expected)
                t.assertEqual(
                    refusal.mock_calls,
                    [call('new/.INFO.yaml.video-library-partial')]
                    if expected
                    else [],
                )

        with t.subTest('passes a scratch name that is too long'):
            refusal.reset_mock()
            known.return_value = is_long_name.return_value = True

            ret = t.drive_run._scratch_refusal(
                apply.Entry(1, 'start', CREATED)
            )

            t.assertEqual(ret, '')
            refusal.assert_not_called()

        with t.subTest('reads no scratch path without an entry'):
            refusal.reset_mock()
            t.drive_run._drive.holds.return_value = False
            t.drive_run._journal = create_autospec(
                apply.Journal, instance=True, path=Path('journal'), entries=[]
            )

            ret = t.drive_run._journal_failures

            t.assertEqual(ret, [])
            refusal.assert_not_called()

    def test__exists(t) -> None:
        entry = t.drive_run._drive.entry
        for found, expected in ((FILE, True), (FOLDER, True), (None, False)):
            with t.subTest(found=found):
                entry.side_effect = {'old/moved.mkv': found}.get
                ret = t.drive_run._exists('old/moved.mkv')
                t.assertIs(ret, expected)

    def test__is_folder(t) -> None:
        entry = t.drive_run._drive.entry
        for found, expected in ((FILE, False), (FOLDER, True), (None, False)):
            with t.subTest(found=found):
                entry.side_effect = {'old': found}.get
                ret = t.drive_run._is_folder('old')
                t.assertIs(ret, expected)

    @patch.object(apply.DriveRun, '_preview_file', autospec=True)
    def test__created(t, preview_file: MagicMock) -> None:
        drive = t.drive_run._drive
        preview = Mock(spec=Path)
        preview.read_bytes.return_value = b'text'
        preview_file.return_value = preview
        for name, found, previewed, content, expected in (
            ('takes a file that equals its preview file', FILE, True,
             b'text', True),
            ('refuses a longer file by 1 byte more', FILE, True, b'text+',
             False),
            ('refuses a path that holds nothing', None, True, b'text',
             False),
            ('refuses a path that holds a folder', FOLDER, True, b'text',
             False),
            ('refuses a file without its preview file', FILE, False,
             b'text', False),
        ):  # fmt: skip
            with t.subTest(name):
                drive.entry.side_effect = {'new/INFO.yaml': found}.get
                preview.is_file.return_value = previewed
                drive.content.reset_mock()
                drive.content.return_value = content

                ret = t.drive_run._created(CREATED)

                t.assertIs(ret, expected)
                read = found is FILE and previewed
                t.assertEqual(
                    drive.content.mock_calls,
                    [call('new/INFO.yaml', 5)] if read else [],
                )

    def test__undone(t) -> None:
        entry = t.drive_run._drive.entry
        t.drive_run._sizes = {'old/moved.mkv': FILE.size}
        longer = FILE._replace(size=FILE.size + 1)
        for name, found, expected in (
            ('takes the listed file at the old path',
             {'old/moved.mkv': FILE}, True),
            ('refuses a file that is still at the new path',
             {'old/moved.mkv': FILE, 'new/moved.mkv': FILE}, False),
            ('refuses 2 paths that hold nothing', {}, False),
            ('refuses a folder at the old path',
             {'old/moved.mkv': FOLDER}, False),
            ('refuses a file of another size',
             {'old/moved.mkv': longer}, False),
        ):  # fmt: skip
            with t.subTest(name):
                entry.side_effect = found.get
                ret = t.drive_run._undone(MOVE)
                t.assertIs(ret, expected)

    @patch.object(apply.DriveRun, '_old_refusal', autospec=True)
    def test__reverse_refusal(t, old_refusal: MagicMock) -> None:
        drive = create_autospec(apply._DriveModel, instance=True)
        old_refusal.return_value = 'old path problem'
        for name, row in (
            ('stops the reversal of a move', MOVE),
            ('stops the reversal of a removed folder', MADE_AGAIN),
        ):
            with t.subTest(name):
                old_refusal.reset_mock()

                with t.assertRaises(apply.RunStopped) as caught:
                    t.drive_run._reverse(row, drive)

                t.assertEqual(str(caught.exception), 'old path problem')
                old_refusal.assert_called_once_with(t.drive_run, row, drive)

    @patch.object(apply.DriveRun, '_moved_out', autospec=True)
    def test__old_failures(t, moved_out: MagicMock) -> None:
        entry = t.drive_run._drive.entry
        found = FILE._replace(size=6)
        for name, old, gone, sizes, expected in (
            ('fails a file that the listing does not hold', found, False, {},
             ['size 6, listing does not hold the path: old/moved.mkv']),
            ('fails a file of another size than the listing', found, False,
             {'old/moved.mkv': 4}, ['size 6, listing says 4: old/moved.mkv']),
            ('passes a file of the listed size', found, False,
             {'old/moved.mkv': 6}, []),
            ('fails an old path that the file has left', found, True, {},
             ['old path missing: old/moved.mkv']),
            ('fails an old path that holds nothing', None, True, {},
             ['old path missing: old/moved.mkv']),
        ):  # fmt: skip
            with t.subTest(name):
                entry.side_effect = {'old/moved.mkv': old}.get
                moved_out.return_value = gone
                t.drive_run._sizes = sizes

                ret = t.drive_run._old_failures(MOVE)

                t.assertEqual(ret, expected)

    @patch.object(apply.DriveRun, '_expected_size', autospec=True)
    def test__size_problem(t, expected_size: MagicMock) -> None:
        t.drive_run._sizes = {'old/moved.mkv': 4}
        for name, row, size, expected in (
            ('passes a file of the size of its step', MOVE, 5, ''),
            ('names the listed size of the old path', MOVE, 4,
             ('new path has another size: new/moved.mkv; size 5 on the '
              'drive, listing says 4 for old/moved.mkv')),
            ('names an old path that the listing does not hold',
             OTHER_MOVE, -1,
             ('new path has another size: new/other.mkv; size 5 on the '
              'drive, listing does not hold the path: old/other.mkv')),
            ('names the size of the preview file of a create row',
             CREATED, 3,
             ('new path has another size: new/INFO.yaml; size 5 on the '
              'drive, preview file has size 3')),
        ):  # fmt: skip
            with t.subTest(name):
                expected_size.reset_mock()
                expected_size.return_value = size

                ret = t.drive_run._size_problem(row, 5)

                t.assertEqual(ret, expected)
                expected_size.assert_called_once_with(t.drive_run, row)


def _steps(doubles: dict[str, object]) -> Mock:
    """Return a mock that records the calls of the doubles in one list."""
    steps = Mock(spec=[])
    for name, double in doubles.items():
        steps.attach_mock(double, name)
    return steps


class FailingRowsTextTests(TestCase):
    """Unit tests for video_library.apply._failing_rows_text."""

    def test__failing_rows_text(t) -> None:
        for name, failures, expected in (
            ('a singular verb for 1 row', ['failure'],
             '1 row fails the check'),
            ('a plural verb for 2 rows', ['failure', 'other failure'],
             '2 rows fail the check'),
        ):  # fmt: skip
            with t.subTest(name):
                ret = apply._failing_rows_text(failures)
                t.assertEqual(ret, expected)


class MissingTextTests(TestCase):
    """Unit tests for video_library.apply._missing_text."""

    def test__missing_text(t) -> None:
        path = (
            'new path missing, put the file of old/moved.mkv back there: '
            'new/moved.mkv'
        )
        for name, row, entry, expected in (
            ('a made folder that is missing', MADE, None,
             'new folder missing, make it again: new'),
            ('a file in place of a made folder', MADE, FILE,
             'new folder missing, make it again: new'),
            ('a made folder that is there', MADE, FOLDER, ''),
            ('a moved file that is missing', MOVE, None, path),
            ('a folder in place of a moved file', MOVE, FOLDER, path),
            ('a moved file that is there', MOVE, FILE, ''),
        ):  # fmt: skip
            with t.subTest(name):
                ret = apply._missing_text(row, entry)
                t.assertEqual(ret, expected)


class DriveModelTests(TestCase):
    """Unit tests for video_library.apply._DriveModel."""

    def setUp(t) -> None:
        t.drive = create_autospec(apply.Drive, instance=True)
        t.drive_model = apply._DriveModel(t.drive)

    def test_scratch_refusal(t) -> None:
        t.drive.scratch_refusal.return_value = 'scratch refusal'
        t.drive_model._freed = {'new/freed'}
        for name, path, expected in (
            ('passes a path that the model frees', 'new/freed', ''),
            ('takes the refusal of the drive', 'new/scratch',
             'scratch refusal'),
        ):  # fmt: skip
            with t.subTest(name):
                ret = t.drive_model.scratch_refusal(path)
                t.assertEqual(ret, expected)

    def test_entry(t) -> None:
        t.drive.entry.side_effect = {'new/moved.mkv': FILE}.get
        for name, path, freed, filled, made, expected in (
            ('reads an untouched path on the drive', 'new/moved.mkv', set(),
             {}, {}, FILE),
            ('reads a freed path as missing', 'new/moved.mkv',
             {'new/moved.mkv'}, {}, {}, None),
            ('reads a filled path at the drive path of its file',
             'old/moved.mkv', set(), {'old/moved.mkv': 'new/moved.mkv'}, {},
             FILE),
            ('reads a made folder in the model', 'new', set(), {},
             {'new': FOLDER}, FOLDER),
        ):  # fmt: skip
            with t.subTest(name):
                t.drive_model._freed = freed
                t.drive_model._filled = filled
                t.drive_model._made = made

                ret = t.drive_model.entry(path)

                t.assertEqual(ret, expected)

    def test_names(t) -> None:
        t.drive.names.side_effect = {'new': ['kept.txt', 'moved.mkv']}.get
        for name, freed, expected in (
            ('names an entry that no step moves out', {'new/moved.mkv'},
             ['kept.txt']),
            ('names nothing once each entry is freed',
             {'new/kept.txt', 'new/moved.mkv'}, []),
        ):  # fmt: skip
            with t.subTest(name):
                t.drive_model._freed = freed

                ret = t.drive_model.names('new')

                t.assertEqual(ret, expected)

    def test_content(t) -> None:
        t.drive_model._filled = {'shows/x/a.mkv': 'New/a.mkv'}
        t.drive.content.side_effect = lambda path, most: (path, most)

        ret = t.drive_model.content('shows/x/a.mkv', 5)

        t.assertEqual(ret, ('New/a.mkv', 5))

    def test_take(t) -> None:
        new_file = FILE._replace(size=0)
        for name, row, freed, filled, expected in (
            ('a move fills its new path and frees its old path', MOVE, set(),
             {},
             ({'old/moved.mkv'}, {'new/moved.mkv': 'old/moved.mkv'},
              {'new': FOLDER})),
            ('a move fills a freed new path again', MOVE, {'new/moved.mkv'},
             {},
             ({'old/moved.mkv'}, {'new/moved.mkv': 'old/moved.mkv'},
              {'new': FOLDER})),
            ('a second move takes the file of the first', MOVE, set(),
             {'old/moved.mkv': 'first.mkv'},
             ({'old/moved.mkv'},
              {'old/moved.mkv': 'first.mkv', 'new/moved.mkv': 'first.mkv'},
              {'new': FOLDER})),
            ('a new file fills a freed new path', CREATED,
             {'new/INFO.yaml'}, {},
             (set(), {}, {'new': FOLDER, 'new/INFO.yaml': new_file})),
            ('a removed folder frees its path', MADE_AGAIN, set(), {},
             ({'old'}, {}, {})),
            ('a keep row changes nothing', KEEP, set(), {}, (set(), {}, {})),
        ):  # fmt: skip
            with t.subTest(name):
                t.drive_model._freed = freed
                t.drive_model._filled = filled
                t.drive_model._made = {}

                t.drive_model.take(row)

                ret = (
                    t.drive_model._freed,
                    t.drive_model._filled,
                    t.drive_model._made,
                )
                t.assertEqual(ret, expected)
                t.assertEqual(t.drive.mock_calls, [])

    def test_reverse(t) -> None:
        for name, row, freed, filled, expected in (
            ('a move back fills the old path with the file of the new path',
             MOVE, set(), {},
             ({'new/moved.mkv'}, {'old/moved.mkv': 'new/moved.mkv'})),
            ('a move back fills a freed old path again', MOVE,
             {'old/moved.mkv'}, {},
             ({'new/moved.mkv'}, {'old/moved.mkv': 'new/moved.mkv'})),
            ('a second move back takes the file of the first', MOVE, set(),
             {'new/moved.mkv': 'first.mkv'},
             ({'new/moved.mkv'},
              {'new/moved.mkv': 'first.mkv',
               'old/moved.mkv': 'first.mkv'})),
            ('a removed folder frees its path', MADE, set(), {},
             ({'new'}, {})),
            ('a removed file frees its path', CREATED, set(), {},
             ({'new/INFO.yaml'}, {})),
            ('a folder made again changes nothing', MADE_AGAIN, set(), {},
             (set(), {})),
        ):  # fmt: skip
            with t.subTest(name):
                t.drive_model._freed = freed
                t.drive_model._filled = filled

                t.drive_model.reverse(row)

                ret = (t.drive_model._freed, t.drive_model._filled)
                t.assertEqual(ret, expected)
                t.assertEqual(t.drive.mock_calls, [])


class ProbeFailureTests(TestCase):
    """Unit tests for video_library.apply._probe_failure."""

    @patch.object(apply, 'rename', autospec=True)
    def test__probe_failure(t, rename: MagicMock) -> None:
        first = Path('first')
        second = Path('second')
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

                ret = apply._probe_failure(first, second)

                t.assertEqual(ret, expected)
                rename.assert_called_once_with(first, second)


class DeviceFailureTests(TestCase):
    """Unit tests for video_library.apply._device_failure."""

    def test__device_failure(t) -> None:
        for name, row, expected in (
            ('names the new folder of the row', MOVE,
             ('other device: old/moved.mkv; new folder new, and a rename '
              'cannot move a file to another device')),
            ('names the full new folder of a deep new path', REMOVE,
             ('other device: shows/x/a.mkv; new folder _removed/shows/x, '
              'and a rename cannot move a file to another device')),
            ('names a new path in the root',
             Row('move', 'old/moved.mkv', 'moved.mkv', ''),
             ('other device: old/moved.mkv; new path moved.mkv in the root, '
              'and a rename cannot move a file to another device')),
        ):  # fmt: skip
            with t.subTest(name):
                ret = apply._device_failure(row)
                t.assertEqual(ret, expected)


class EmptiersInTests(TestCase):
    """Unit tests for video_library.apply._emptiers_in."""

    def test__emptiers_in(t) -> None:
        for name, rows, expected in (
            ('maps a path to the earlier move that empties it',
             [REMOVE, FILL], {'shows/x/a.mkv': REMOVE}),
            ('maps a path that a create fills',
             [REMOVE, Row('create', '', 'shows/x/a.mkv', '')],
             {'shows/x/a.mkv': REMOVE}),
            ('leaves out a path that a later move empties',
             [FILL, REMOVE], {}),
            ('leaves out a path that a delete empties',
             [Row('delete', 'shows/x/a.mkv', '', ''), FILL], {}),
            ('leaves out a path that no row empties', [FILL], {}),
        ):  # fmt: skip
            with t.subTest(name):
                ret = apply._emptiers_in(rows)
                t.assertEqual(ret, expected)


class CountedTests(TestCase):
    """Unit tests for video_library.apply.counted."""

    def test_counted(t) -> None:
        for name, count, expected in (
            ('the singular for 1', 1, '1 noun'),
            ('the plural for 0', 0, '0 nouns'),
            ('the plural for 2', 2, '2 nouns'),
        ):
            with t.subTest(name):
                ret = apply.counted(count, 'noun')
                t.assertEqual(ret, expected)

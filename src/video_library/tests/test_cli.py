from collections.abc import Iterator
from io import StringIO
from pathlib import Path
from re import error as PatternError
from unittest import TestCase
from unittest.mock import Mock, patch, sentinel

from video_library.apply import RunStopped
from video_library.cli import main

SRC = 'video_library.cli'
PLAN_ARGUMENTS = [
    'plan',
    '--listing', 'l.tsv',
    '--streams', 's.tsv',
    '--damage', 'd.tsv',
    '--crc32', 'c.tsv',
    '--texts', 'texts',
    '--catalog', 'k.toml',
    '--verified-on', '2001-02-03',
    '--out', 'out',
]  # fmt: skip


def stopping(lines: list[str], stop: Exception) -> Iterator[str]:
    """Yield `lines`, then raise `stop`."""
    yield from lines
    raise stop


class MainTests(TestCase):
    """Unit tests for video_library.cli.main."""

    @patch(
        'sys.argv',
        ['program', 'check', '--listing', 'l.tsv', '--plan', 'p.tsv'],
    )
    @patch(f'{SRC}.drive_run', autospec=True)
    @patch(f'{SRC}.Path.read_text', autospec=True)
    @patch('sys.stdout', new_callable=StringIO)
    @patch(f'{SRC}.check_plan', autospec=True)
    @patch(f'{SRC}.write_plan', autospec=True)
    def test_main(
        t,
        write_plan: Mock,
        check_plan: Mock,
        stdout: StringIO,
        read_text: Mock,
        drive_run: Mock,
    ) -> None:
        with t.subTest('default parameters'):
            check_plan.return_value = []
            read_text.return_value = 'a\n'

            ret = main()

            t.assertEqual(ret, 0)
            check_plan.assert_called_once_with(Path('l.tsv'), Path('p.tsv'))

        with t.subTest('plan writes the plan and counts its rows'):
            stdout.truncate(0)
            stdout.seek(0)
            write_plan.return_value.rows = [
                Mock(spec=['action'], action=action)
                for action in ('move', 'move', 'rmdir')
            ]
            write_plan.return_value.rulings = [sentinel.ruling]

            ret = main(PLAN_ARGUMENTS)

            t.assertEqual(ret, 0)
            write_plan.assert_called_once_with(
                listing=Path('l.tsv'),
                streams=Path('s.tsv'),
                damage=Path('d.tsv'),
                crc32=Path('c.tsv'),
                texts=Path('texts'),
                catalog=Path('k.toml'),
                verified_on='2001-02-03',
                out=Path('out'),
            )
            t.assertEqual(
                stdout.getvalue(),
                'plan written to out\n'
                'rows: 3\n'
                'move: 2\n'
                'rmdir: 1\n'
                'rulings: 1\n',
            )

        for stop, expected in (
            (ValueError('show rule without regular_seasons: x'),
             'plan stopped: show rule without regular_seasons: x\n'),
            (FileNotFoundError(2, 'none', 'l.tsv'),
             "plan stopped: [Errno 2] none: 'l.tsv'\n"),
            (PatternError('missing ), unterminated subpattern', '^a(', 2),
             ('plan stopped: missing ), unterminated subpattern at '
              'position 2\n')),
        ):  # fmt: skip
            with t.subTest(
                'plan reports a stop without a traceback', stop=stop
            ):
                write_plan.reset_mock()
                stdout.truncate(0)
                stdout.seek(0)
                write_plan.side_effect = stop

                ret = main(PLAN_ARGUMENTS)

                t.assertEqual(ret, 1)
                t.assertEqual(stdout.getvalue(), expected)

        arguments = ['check', '--listing', 'l.tsv', '--plan', 'p.tsv']

        with t.subTest('check reports each problem and fails'):
            stdout.truncate(0)
            stdout.seek(0)
            check_plan.reset_mock()
            check_plan.return_value = ['one problem', 'two problem']

            ret = main(arguments)

            t.assertEqual(ret, 1)
            check_plan.assert_called_once_with(Path('l.tsv'), Path('p.tsv'))
            t.assertEqual(
                stdout.getvalue(),
                'one problem\ntwo problem\ncheck failed: 2 problems\n',
            )

        with t.subTest('check passes a plan without problems'):
            stdout.truncate(0)
            stdout.seek(0)
            check_plan.reset_mock()
            read_text.reset_mock()
            check_plan.return_value = []
            read_text.return_value = 'a\nb\n'

            ret = main(arguments)

            t.assertEqual(ret, 0)
            t.assertEqual(stdout.getvalue(), 'check passed: 2 rows\n')

        drive = ['--listing', 'l.tsv', '--plan', 'p.tsv', '--root', 'r',
                 '--journal', 'j.tsv']  # fmt: skip
        run = drive_run.return_value
        for arguments, setup, expected_code, expected_text in (
            (['preflight', *drive, '--scope', 's'],
             {'failures': [], 'step_count': 4}, 0,
             'preflight passed: 4 steps\n'),
            (['preflight', *drive], {'failures': ['bad']}, 1,
             'bad\npreflight failed: 1 problems\n'),
            (['apply', *drive], {'apply': ['move: a -> b']}, 0,
             'move: a -> b\ndry run: 1 steps, nothing changed\n'),
            (['apply', *drive, '--real'], {'failures': ['bad']}, 1,
             'bad\nrun not started: 1 problems\n'),
            (['apply', *drive, '--real'],
             {'failures': [], 'apply': ['move: a -> b', 'not empty: c'],
              'verify_problems': [], 'done_count': 1}, 0,
             ('move: a -> b\nnot empty: c\nrun done: 2 steps\n'
              'verify passed: 1 rows\n')),
            (['apply', *drive, '--real'],
             {'failures': [],
              'apply': stopping(['move: a -> b'], RunStopped('exists: c')),
              'verify_problems': [], 'done_count': 1}, 1,
             ('move: a -> b\nrun stopped: exists: c\n'
              'verify passed: 1 rows\n')),
            (['apply', *drive, '--real'],
             {'failures': [],
              'apply': stopping(['move: a -> b'], OSError(13, 'no', 'c')),
              'verify_problems': ['gone'], 'done_count': 1}, 1,
             ("move: a -> b\nrun stopped: [Errno 13] no: 'c'\n"
              'gone\nverify failed: 1 problems\n')),
            (['undo', *drive, '--real'],
             {'undo': stopping(['move back: b -> a'], RunStopped('x'))},
             1, 'move back: b -> a\nrun stopped: x\n'),
            (['verify', *drive], {'verify_problems': ['gone']}, 1,
             'gone\nverify failed: 1 problems\n'),
            (['verify', *drive],
             {'verify_problems': [], 'done_count': 3}, 0,
             'verify passed: 3 rows\n'),
            (['undo', *drive], {'undo': ['move back: b -> a']}, 0,
             'move back: b -> a\ndry run: 1 steps, nothing changed\n'),
            (['delete', *drive],
             {'deletions': ['delete: x (3 bytes)'], 'delete_failures': []}, 0,
             ('delete: x (3 bytes)\ndelete has no undo.\n'
              'dry run: 1 files, nothing changed\n')),
            (['delete', *drive, '--real'],
             {'deletions': ['fails: gone: y'], 'delete_failures': ['gone: y']},
             1, 'fails: gone: y\ndelete not started: 1 problems\n'),
            (['delete', *drive, '--real'],
             {'deletions': ['delete: x (3 bytes)'], 'delete_failures': [],
              'delete': ['deleted: x']}, 0,
             ('delete: x (3 bytes)\ndelete has no undo.\ndeleted: x\n'
              'delete done: 1 files\n')),
            (['delete', *drive, '--real'],
             {'deletions': ['delete: x (3 bytes)'], 'delete_failures': [],
              'delete': stopping(['deleted: x'], OSError(13, 'no', 'y'))}, 1,
             ('delete: x (3 bytes)\ndelete has no undo.\ndeleted: x\n'
              "run stopped: [Errno 13] no: 'y'\n")),
        ):  # fmt: skip
            with t.subTest(' '.join(arguments[:1] + arguments[-1:])):
                stdout.truncate(0)
                stdout.seek(0)
                drive_run.reset_mock()
                for name, value in setup.items():
                    if name in ('apply', 'undo', 'delete'):
                        getattr(run, name).return_value = value
                    else:
                        setattr(run, name, value)

                ret = main(arguments)

                t.assertEqual(ret, expected_code)
                t.assertEqual(stdout.getvalue(), expected_text)
                t.assertEqual(drive_run.call_args.args[:4], (
                    Path('l.tsv'), Path('p.tsv'), Path('r'), Path('j.tsv'),
                ))  # fmt: skip

        with t.subTest('apply runs the plan check before the preflight'):
            stdout.truncate(0)
            stdout.seek(0)
            drive_run.reset_mock()
            check_plan.reset_mock()
            check_plan.return_value = ['bad row: x']

            ret = main(['apply', *drive, '--real'])

            t.assertEqual(ret, 1)
            t.assertEqual(
                stdout.getvalue(), 'bad row: x\ncheck failed: 1 problems\n'
            )
            check_plan.assert_called_once_with(Path('l.tsv'), Path('p.tsv'))
            drive_run.assert_not_called()

        with t.subTest('delete runs the plan check first'):
            stdout.truncate(0)
            stdout.seek(0)
            drive_run.reset_mock()
            check_plan.reset_mock()
            check_plan.return_value = ['bad row: x']

            ret = main(['delete', *drive, '--real'])

            t.assertEqual(ret, 1)
            t.assertEqual(
                stdout.getvalue(), 'bad row: x\ncheck failed: 1 problems\n'
            )
            check_plan.assert_called_once_with(Path('l.tsv'), Path('p.tsv'))
            drive_run.assert_not_called()

        with t.subTest('a file that cannot be read stops the command'):
            stdout.truncate(0)
            stdout.seek(0)
            drive_run.side_effect = FileNotFoundError(2, 'none', 'l.tsv')

            ret = main(['verify', *drive])

            t.assertEqual(ret, 1)
            t.assertEqual(
                stdout.getvalue(), "run stopped: [Errno 2] none: 'l.tsv'\n"
            )

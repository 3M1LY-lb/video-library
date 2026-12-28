from argparse import (
    ArgumentError,
    ArgumentParser,
    ArgumentTypeError,
    Namespace,
    _SubParsersAction,
)
from collections.abc import Iterator
from contextlib import suppress
from io import StringIO
from pathlib import Path
from re import error as PatternError
from unittest import TestCase
from unittest.mock import Mock, PropertyMock, call, patch, sentinel

from video_library import cli
from video_library.apply import RunStopped
from video_library.cli import main
from video_library.drive import DriveRefusal
from video_library.journal import JournalError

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


def plan_check(problems: list[str], notes: list[str]) -> Mock:
    """Return a double of the check of a plan with `problems` and
    `notes`."""
    return Mock(spec=['notes', 'problems'], notes=notes, problems=problems)


def noted(text: str, notes: list[str]) -> ValueError:
    """Return a stop of a plan with the text `text` and the notes
    `notes`."""
    stop = ValueError(text)
    for note in notes:
        stop.add_note(note)
    return stop


class MainTests(TestCase):
    """Unit tests for video_library.cli.main."""

    @patch(f'{SRC}._batch', autospec=True)
    @patch(f'{SRC}.print_record', autospec=True)
    @patch(f'{SRC}._lookup_lines', autospec=True)
    # The double of counted marks each count, so each count site shows in
    # the expected output.
    @patch(
        f'{SRC}.counted',
        autospec=True,
        side_effect=lambda count, noun: f'[{count} {noun}]',
    )
    # The double of escaped marks each printed line, so each print site
    # shows in the expected output.
    @patch(
        f'{SRC}.escaped', autospec=True, side_effect=lambda line: f'<{line}>'
    )
    @patch(
        'sys.argv',
        ['program', 'check', '--listing', 'l.tsv', '--plan', 'p.tsv'],
    )
    @patch(f'{SRC}.drive_run', autospec=True)
    @patch(f'{SRC}.table_lines', autospec=True)
    @patch('sys.stdout', new_callable=StringIO)
    @patch(f'{SRC}.check_plan', autospec=True)
    @patch(f'{SRC}.write_plan', autospec=True)
    def test_main(
        t,
        write_plan: Mock,
        check_plan: Mock,
        stdout: StringIO,
        table_lines: Mock,
        drive_run: Mock,
        escaped: Mock,
        counted: Mock,
        lookup_lines: Mock,
        print_record: Mock,
        batch: Mock,
    ) -> None:
        with t.subTest('default parameters'):
            check_plan.return_value = plan_check([], [])
            table_lines.return_value = ['a']

            ret = main()

            t.assertEqual(ret, 0)
            check_plan.assert_called_once_with(
                Path('l.tsv'), Path('p.tsv'), None, None, None
            )

        with t.subTest('lookup runs a lookup action'):
            stdout.truncate(0)
            stdout.seek(0)
            lookup_lines.return_value = ['taken: tv 7']

            ret = main(
                ['lookup', 'take', '--answer', 'a.json', '--cache', 'c']
            )

            t.assertEqual(ret, 0)
            t.assertEqual(print_record.mock_calls, [call('taken: tv 7')])

        with t.subTest(
            'plan writes the plan, counts its rows, and prints its notes'
        ):
            stdout.truncate(0)
            stdout.seek(0)
            write_plan.return_value.rows = [
                Mock(spec=['action'], action=action)
                for action in ('move', 'move', 'rmdir')
            ]
            write_plan.return_value.rulings = [sentinel.ruling]
            write_plan.return_value.notes = ['note one', 'note two']
            write_plan.return_value.actor_namesakes = frozenset()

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
                '<plan written to out>\n'
                '<rows: 3>\n'
                '<move: 2>\n'
                '<rmdir: 1>\n'
                '<rulings: 1>\n'
                '<note one>\n'
                '<note two>\n',
            )

        with t.subTest('plan counts the actor namesakes'):
            stdout.truncate(0)
            stdout.seek(0)
            write_plan.return_value.rows = []
            write_plan.return_value.rulings = []
            write_plan.return_value.notes = []
            write_plan.return_value.actor_namesakes = frozenset(
                {'a/.actors/A_B.jpg', 'b/.actors/A_B.jpg'}
            )

            ret = main(PLAN_ARGUMENTS)

            t.assertEqual(ret, 0)
            t.assertEqual(
                stdout.getvalue(),
                '<plan written to out>\n'
                '<rows: 0>\n'
                '<actor namesakes: 2>\n'
                '<rulings: 0>\n',
            )

        for stop, expected in (
            (ValueError('show rule without regular_seasons: x'),
             '<plan stopped: show rule without regular_seasons: x>\n'),
            (FileNotFoundError(2, 'none', 'l.tsv'),
             "<plan stopped: [Errno 2] none: 'l.tsv'>\n"),
            (noted('no entry', ['a = 1', 'b = 2']),
             '<plan stopped: no entry>\n<a = 1>\n<b = 2>\n'),
            (PatternError('missing ), unterminated subpattern', '^a(', 2),
             ('<plan stopped: missing ), unterminated subpattern at '
              'position 2>\n')),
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
            check_plan.return_value = plan_check(
                ['one problem', 'two problem'], ['a note']
            )

            ret = main(arguments)

            t.assertEqual(ret, 1)
            check_plan.assert_called_once_with(
                Path('l.tsv'), Path('p.tsv'), None, None, None
            )
            t.assertEqual(
                stdout.getvalue(),
                '<a note>\n<one problem>\n<two problem>\n'
                '<check failed: [2 problem]>\n',
            )

        with t.subTest('check passes a plan without problems'):
            stdout.truncate(0)
            stdout.seek(0)
            check_plan.reset_mock()
            table_lines.reset_mock()
            check_plan.return_value = plan_check([], ['a note'])
            table_lines.return_value = ['a', 'b']

            ret = main(arguments)

            t.assertEqual(ret, 0)
            t.assertEqual(
                stdout.getvalue(), '<a note>\n<check passed: [2 row]>\n'
            )
            table_lines.assert_called_once_with(Path('p.tsv'))

        for stop, expected in (
            (IsADirectoryError('plan table is a folder: use p/plan.tsv'),
             '<check stopped: plan table is a folder: use p/plan.tsv>\n'),
            (FileNotFoundError(2, 'none', 'l.tsv'),
             "<check stopped: [Errno 2] none: 'l.tsv'>\n"),
            (ValueError('listing path is absolute: /a.mkv'),
             '<check stopped: listing path is absolute: /a.mkv>\n'),
            (UnicodeDecodeError('utf-8', b'\xff', 0, 1, 'invalid start byte'),
             ("<check stopped: 'utf-8' codec can't decode byte 0xff in "
              'position 0: invalid start byte>\n')),
        ):  # fmt: skip
            with t.subTest(
                'check reports a stop without a traceback', stop=stop
            ):
                check_plan.reset_mock()
                stdout.truncate(0)
                stdout.seek(0)
                check_plan.side_effect = stop

                ret = main(arguments)

                t.assertEqual(ret, 1)
                t.assertEqual(stdout.getvalue(), expected)

        drive = ['--listing', 'l.tsv', '--plan', 'p.tsv', '--root', 'r',
                 '--journal', 'j 1.tsv']  # fmt: skip
        run = drive_run.return_value.__enter__.return_value
        run.journal_unchanged = True
        for arguments, setup, expected_code, expected_text in (
            (['preflight', *drive, '--scope', 's'],
             {'failures': [], 'step_count': 4}, 0,
             '<preflight passed: [4 step]>\n'),
            (['preflight', *drive], {'failures': ['bad']}, 1,
             '<bad>\n<preflight failed: [1 problem]>\n'),
            (['apply', *drive], {'apply': ['move: a -> b']}, 0,
             '<move: a -> b>\n<dry run: [1 step], nothing changed>\n'),
            (['apply', *drive, '--real'], {'failures': ['bad']}, 1,
             '<bad>\n<run not started: [1 problem]>\n'),
            (['apply', *drive, '--real'],
             {'failures': [], 'apply': ['move: a -> b', 'not empty: c'],
              'verify_problems': [], 'done_count': 1}, 0,
             ('<move: a -> b>\n<not empty: c>\n<run done: [2 step]>\n'
              '<verify passed: [1 row]>\n')),
            (['apply', *drive, '--real'],
             {'failures': [],
              'apply': stopping(['move: a -> b'], RunStopped('exists: c')),
              'verify_problems': [], 'done_count': 1}, 1,
             ('<move: a -> b>\n<run stopped: exists: c>\n'
              '<to reverse the steps in the journal, run undo with '
              "'--journal=j 1.tsv'>\n"
              '<verify passed: [1 row]>\n')),
            (['apply', *drive, '--real'],
             {'failures': [],
              'apply': stopping(['move: a -> b'], OSError(13, 'no', 'c')),
              'verify_problems': ['gone'], 'done_count': 1}, 1,
             ("<move: a -> b>\n<run stopped: [Errno 13] no: 'c'>\n"
              '<to reverse the steps in the journal, run undo with '
              "'--journal=j 1.tsv'>\n"
              '<gone>\n<verify failed: [1 problem]>\n')),
            (['apply', *drive, '--real'],
             {'failures': [], 'journal_unchanged': False,
              'apply': stopping(['move: a -> b'], JournalError('missing')),
              'verify_problems': [], 'done_count': 1}, 1,
             ('<move: a -> b>\n<run stopped: missing>\n'
              '<verify passed: [1 row]>\n')),
            (['apply', *drive, '--real'],
             {'failures': [], 'journal_unchanged': False,
              'apply': stopping(['move: a -> b'], OSError(13, 'no', 'j')),
              'verify_problems': [], 'done_count': 1}, 1,
             ("<move: a -> b>\n<run stopped: [Errno 13] no: 'j'>\n"
              '<verify passed: [1 row]>\n')),
            (['undo', *drive, '--real'],
             {'undo': stopping(['move back: b -> a'], RunStopped('x'))},
             1, '<move back: b -> a>\n<run stopped: x>\n'),
            (['verify', *drive], {'verify_problems': ['gone']}, 1,
             '<gone>\n<verify failed: [1 problem]>\n'),
            (['verify', *drive],
             {'verify_problems': [], 'done_count': 3}, 0,
             '<verify passed: [3 row]>\n'),
            (['undo', *drive], {'undo': ['move back: b -> a']}, 0,
             '<move back: b -> a>\n<dry run: [1 step], nothing changed>\n'),
            (['delete', *drive],
             {'deletions': ['delete: x (3 bytes)'], 'delete_failures': []}, 0,
             ('<delete: x (3 bytes)>\n<delete has no undo.>\n'
              '<dry run: [1 file], nothing changed>\n')),
            (['delete', *drive, '--real'],
             {'deletions': ['fails: gone: y'], 'delete_failures': ['gone: y']},
             1, '<fails: gone: y>\n<delete not started: [1 problem]>\n'),
            (['delete', *drive, '--real'],
             {'deletions': ['delete: x (3 bytes)'], 'delete_failures': [],
              'delete': ['deleted: x']}, 0,
             ('<delete: x (3 bytes)>\n<delete has no undo.>\n<deleted: x>\n'
              '<delete done: [1 file]>\n')),
            (['delete', *drive, '--real'],
             {'deletions': ['delete: x (3 bytes)'], 'delete_failures': [],
              'delete': stopping(['deleted: x'], OSError(13, 'no', 'y'))}, 1,
             ('<delete: x (3 bytes)>\n<delete has no undo.>\n<deleted: x>\n'
              "<run stopped: [Errno 13] no: 'y'>\n")),
            (['undo', *drive, '--real'],
             {'undo': ['move back: b -> a']}, 0,
             '<move back: b -> a>\n<undo done: [1 step]>\n'),
            (['apply', *drive, '--scope', 's'], {'step_count': 0}, 1,
             '<scope selects no row: s>\n'),
        ):  # fmt: skip
            with t.subTest(' '.join(arguments[:1] + arguments[-1:])):
                stdout.truncate(0)
                stdout.seek(0)
                drive_run.reset_mock()
                check_plan.side_effect = None
                check_plan.return_value = plan_check([], [])
                for name, value in setup.items():
                    if name in ('apply', 'undo', 'delete'):
                        getattr(run, name).return_value = value
                    else:
                        setattr(run, name, value)

                ret = main(arguments)

                t.assertEqual(ret, expected_code)
                t.assertEqual(stdout.getvalue(), expected_text)
                t.assertEqual(drive_run.call_args.args[:4], (
                    Path('l.tsv'), Path('p.tsv'), Path('r'), Path('j 1.tsv'),
                ))  # fmt: skip

        with t.subTest('apply prints each note before the run'):
            stdout.truncate(0)
            stdout.seek(0)
            check_plan.return_value = plan_check([], ['a note'])
            run.apply.return_value = ['move: a -> b']

            ret = main(['apply', *drive])

            t.assertEqual(ret, 0)
            t.assertEqual(
                stdout.getvalue(),
                '<a note>\n<move: a -> b>\n'
                '<dry run: [1 step], nothing changed>\n',
            )

        with t.subTest('preflight prints each note before its report'):
            stdout.truncate(0)
            stdout.seek(0)
            drive_run.reset_mock()
            check_plan.reset_mock()
            check_plan.return_value = plan_check([], ['a note'])
            run.failures = []
            run.step_count = 4

            ret = main(['preflight', *drive])

            t.assertEqual(ret, 0)
            t.assertEqual(
                stdout.getvalue(), '<a note>\n<preflight passed: [4 step]>\n'
            )

        with t.subTest('apply runs the plan check before the preflight'):
            stdout.truncate(0)
            stdout.seek(0)
            drive_run.reset_mock()
            check_plan.reset_mock()
            check_plan.return_value = plan_check(['bad row: x'], ['a note'])

            ret = main(['apply', *drive, '--real'])

            t.assertEqual(ret, 1)
            t.assertEqual(
                stdout.getvalue(),
                '<a note>\n<bad row: x>\n<check failed: [1 problem]>\n',
            )
            check_plan.assert_called_once_with(
                Path('l.tsv'), Path('p.tsv'), None, None, None
            )
            drive_run.assert_not_called()

        for command in ('preflight', 'delete'):
            with t.subTest(f'{command} passes the catalog to the plan check'):
                stdout.truncate(0)
                stdout.seek(0)
                check_plan.reset_mock()
                check_plan.return_value = plan_check(['bad row: x'], [])

                ret = main([command, *drive, '--catalog', 'c.toml'])

                t.assertEqual(ret, 1)
                check_plan.assert_called_once_with(
                    Path('l.tsv'), Path('p.tsv'), None, Path('c.toml'), None
                )

        with t.subTest('delete runs the plan check first'):
            stdout.truncate(0)
            stdout.seek(0)
            drive_run.reset_mock()
            check_plan.reset_mock()
            check_plan.return_value = plan_check(['bad row: x'], ['a note'])

            ret = main(['delete', *drive, '--real'])

            t.assertEqual(ret, 1)
            t.assertEqual(
                stdout.getvalue(),
                '<a note>\n<bad row: x>\n<check failed: [1 problem]>\n',
            )
            check_plan.assert_called_once_with(
                Path('l.tsv'), Path('p.tsv'), None, None, None
            )
            drive_run.assert_not_called()

        with t.subTest('preflight runs the plan check first'):
            stdout.truncate(0)
            stdout.seek(0)
            drive_run.reset_mock()
            check_plan.reset_mock()
            check_plan.return_value = plan_check(['bad row: x'], ['a note'])

            ret = main(['preflight', *drive])

            t.assertEqual(ret, 1)
            t.assertEqual(
                stdout.getvalue(),
                '<a note>\n<bad row: x>\n<check failed: [1 problem]>\n',
            )
            check_plan.assert_called_once_with(
                Path('l.tsv'), Path('p.tsv'), None, None, None
            )
            drive_run.assert_not_called()

        for command in ('preflight', 'apply', 'delete'):
            with t.subTest(
                'a ValueError of the plan check stops the command',
                command=command,
            ):
                stdout.truncate(0)
                stdout.seek(0)
                drive_run.reset_mock()
                check_plan.side_effect = ValueError('a check stop')

                ret = main([command, *drive])

                t.assertEqual(ret, 1)
                t.assertEqual(
                    stdout.getvalue(), '<check stopped: a check stop>\n'
                )
                drive_run.assert_not_called()

        for command in ('preflight', 'apply', 'delete'):
            with t.subTest(
                'a ValueError of a check property stops the command',
                command=command,
            ):
                stdout.truncate(0)
                stdout.seek(0)
                drive_run.reset_mock()
                check_plan.side_effect = None
                check_plan.return_value = plan_check([], [])
                type(check_plan.return_value).problems = PropertyMock(
                    side_effect=ValueError('a check stop')
                )

                ret = main([command, *drive])

                t.assertEqual(ret, 1)
                t.assertEqual(
                    stdout.getvalue(), '<check stopped: a check stop>\n'
                )
                drive_run.assert_not_called()

        with t.subTest('a file that cannot be read stops the command'):
            stdout.truncate(0)
            stdout.seek(0)
            drive_run.side_effect = FileNotFoundError(2, 'none', 'l.tsv')

            ret = main(['verify', *drive])

            t.assertEqual(ret, 1)
            t.assertEqual(
                stdout.getvalue(), "<run stopped: [Errno 2] none: 'l.tsv'>\n"
            )

        with t.subTest('a refusal of the drive stops the command'):
            stdout.truncate(0)
            stdout.seek(0)
            drive_run.side_effect = DriveRefusal('root does not open')

            ret = main(['verify', *drive])

            t.assertEqual(ret, 1)
            t.assertEqual(
                stdout.getvalue(), '<run stopped: root does not open>\n'
            )

        for command in ('verify', 'undo'):
            with t.subTest(
                'a refused input line stops the command', command=command
            ):
                stdout.truncate(0)
                stdout.seek(0)
                drive_run.side_effect = ValueError('a refused line')

                ret = main([command, *drive])

                t.assertEqual(ret, 1)
                t.assertEqual(
                    stdout.getvalue(), '<run stopped: a refused line>\n'
                )

        with t.subTest('another error passes through the command'):
            drive_run.side_effect = TypeError('a fault')

            with t.assertRaises(TypeError):
                main(['verify', *drive])

        for command, inputs in (
            ('check', ['--listing', 'l.tsv', '--plan', 'p.tsv']),
            ('preflight', drive),
            ('apply', drive),
            ('delete', drive),
        ):
            with t.subTest(
                'passes --preview to the plan check', command=command
            ):
                check_plan.reset_mock()
                check_plan.side_effect = None
                check_plan.return_value = plan_check(['a problem'], [])

                ret = main([command, *inputs, '--preview', 'o'])

                t.assertEqual(ret, 1)
                check_plan.assert_called_once_with(
                    Path('l.tsv'), Path('p.tsv'), Path('o'), None, None
                )

        for command, inputs in (
            ('check', ['--listing', 'l.tsv', '--plan', 'p.tsv']),
            ('preflight', drive),
            ('apply', drive),
            ('delete', drive),
        ):
            with t.subTest(
                'passes --library to the plan check', command=command
            ):
                batch.reset_mock()
                check_plan.reset_mock()
                check_plan.return_value = plan_check(['a problem'], [])

                ret = main([command, *inputs, '--library', 'b.json'])

                t.assertEqual(ret, 1)
                batch.assert_called_once_with('b.json')
                check_plan.assert_called_once_with(
                    Path('l.tsv'),
                    Path('p.tsv'),
                    None,
                    None,
                    batch.return_value,
                )

    @patch(f'{SRC}._inspect', autospec=True)
    def test_runs_an_inspect_action(t, inspect: Mock) -> None:
        ret = main(
            ['inspect', 'import', '--listing', 'l.tsv', '--batch', 'b.json']
        )

        t.assertIs(ret, inspect.return_value)
        inspect.assert_called_once_with(
            Namespace(
                command='inspect',
                action='import',
                listing=Path('l.tsv'),
                batch=Path('b.json'),
            )
        )

    @patch(f'{SRC}._inspect', autospec=True)
    def test_runs_an_inspect_scan(t, inspect: Mock) -> None:
        ret = main(['inspect', 'scan', '--root', 'r', '--batch', 'b.json'])

        t.assertIs(ret, inspect.return_value)
        inspect.assert_called_once_with(
            Namespace(
                command='inspect',
                action='scan',
                root=Path('r'),
                batch=Path('b.json'),
            )
        )

    @patch('sys.stderr', new_callable=StringIO)
    @patch('sys.stdout', new_callable=StringIO)
    @patch(
        f'{SRC}.read_guide', autospec=True, return_value='# Guide\n\nA line.'
    )
    def test_prints_the_guide(
        t, read_guide: Mock, stdout: StringIO, stderr: StringIO
    ) -> None:
        with t.subTest('prints each line feed of the guide'):
            ret = main(['skill'])

            t.assertEqual(ret, 0)
            t.assertEqual(stdout.getvalue(), '# Guide\n\nA line.\n')
            read_guide.assert_called_once_with()
        with t.subTest('refuses an argument'):
            with t.assertRaises(SystemExit) as caught:
                main(['skill', 'x'])

            t.assertEqual(caught.exception.code, 2)
            t.assertEqual(
                stderr.getvalue().splitlines()[-1],
                'video-library: error: unrecognized arguments: x',
            )


class ParserTests(TestCase):
    """Unit tests for video_library.cli._parser."""

    def test_each_parser_is_a_command_parser(t) -> None:
        parsers = [cli._parser()]
        while parsers:
            parser = parsers.pop()
            with t.subTest(parser.prog):
                t.assertIs(type(parser), cli._CommandParser)
            for action in parser._actions:
                if isinstance(action, _SubParsersAction):
                    parsers.extend(action.choices.values())

    @patch('sys.stderr', new_callable=StringIO)
    @patch(f'{SRC}._batch', autospec=True)
    def test_refuses_a_second_library(
        t, batch: Mock, stderr: StringIO
    ) -> None:
        for command in ('check', 'preflight', 'apply', 'delete'):
            with t.subTest(command):
                with t.assertRaises(SystemExit) as caught:
                    cli._parser().parse_args(
                        [command, '--library', 'one', '--library', 'two']
                    )

                t.assertEqual(caught.exception.code, 2)
                t.assertEqual(
                    stderr.getvalue().splitlines()[-1],
                    f'video-library {command}: error: argument --library: '
                    'given more than once; give the option 1 time',
                )


class CommandParserTests(TestCase):
    """Unit tests for video_library.cli._CommandParser."""

    @patch(f'{SRC}.ArgumentParser.error', autospec=True)
    @patch(f'{SRC}.escaped', autospec=True)
    def test_error(t, escaped: Mock, error: Mock) -> None:
        parser = cli._CommandParser(prog='command')

        parser.error('raw message')

        escaped.assert_called_once_with('raw message')
        error.assert_called_once_with(parser, escaped.return_value)


class SingleUseTests(TestCase):
    """Unit tests for video_library.cli._SingleUse."""

    def setUp(t) -> None:
        t.single_use = cli._SingleUse(['--preview'], 'preview')

    def test___call__(t) -> None:
        with t.subTest('default parameters'):
            namespace = Namespace(preview=None)

            t.single_use(sentinel.parser, namespace, Path('first'))

            t.assertEqual(namespace, Namespace(preview=Path('first')))

        with t.subTest('raises ArgumentError when the option comes again'):
            namespace = Namespace(preview=Path('first'))

            with t.assertRaises(ArgumentError) as caught:
                t.single_use(
                    sentinel.parser, namespace, Path('next'), '--preview'
                )

            t.assertEqual(
                str(caught.exception),
                'argument --preview: given more than once; give the option '
                '1 time',
            )


class PrintTests(TestCase):
    """Unit tests for video_library.cli._print."""

    @patch('sys.stdout', new_callable=StringIO)
    @patch(f'{SRC}.escaped', autospec=True)
    def test__print(t, escaped: Mock, stdout: StringIO) -> None:
        escaped.return_value = 'escaped line'

        cli._print('raw line')

        t.assertEqual(stdout.getvalue(), 'escaped line\n')
        escaped.assert_called_once_with('raw line')


class ScopeTests(TestCase):
    """Unit tests for video_library.cli._scope."""

    def test_empty_scope(t) -> None:
        with t.assertRaises(ArgumentTypeError) as caught:
            cli._scope('/')
        t.assertEqual(str(caught.exception), 'scope is empty')


class AddListingTests(TestCase):
    """Unit tests for video_library.cli._add_listing."""

    def setUp(t) -> None:
        t.parser = ArgumentParser(prog='command')

    def test_listing_gives_a_path(t) -> None:
        cli._add_listing(t.parser)
        ret = t.parser.parse_args(['--listing', 'l.tsv'])
        t.assertEqual(ret.listing, Path('l.tsv'))

    @patch(f'{SRC}._batch', autospec=True)
    def test_batch_gives_a_save_file(t, batch: Mock) -> None:
        cli._add_listing(t.parser)

        ret = t.parser.parse_args(['--batch', 'b.json'])

        t.assertIs(ret.listing, batch.return_value)
        batch.assert_called_once_with('b.json')

    @patch('sys.stderr', new_callable=StringIO)
    def test_one_option_of_two(t, stderr: StringIO) -> None:
        cli._add_listing(t.parser)
        for arguments, line in (
            (
                ['--listing', 'l.tsv', '--batch', 'b.json'],
                (
                    'command: error: argument --batch: not allowed with '
                    'argument --listing'
                ),
            ),
            (
                [],
                (
                    'command: error: one of the arguments --listing --batch '
                    'is required'
                ),
            ),
        ):
            with t.subTest(line):
                stderr.truncate(0)
                stderr.seek(0)

                with t.assertRaises(SystemExit) as caught:
                    t.parser.parse_args(arguments)

                t.assertEqual(caught.exception.code, 2)
                t.assertEqual(stderr.getvalue().splitlines()[-1], line)


class BatchTests(TestCase):
    """Unit tests for video_library.cli._batch."""

    @patch(f'{SRC}.SaveFile', autospec=True)
    def test_returns_the_save_file_at_a_path(t, save_file: Mock) -> None:
        ret = cli._batch('b.json')
        t.assertIs(ret, save_file.return_value)
        save_file.assert_called_once_with(Path('b.json'))


class InspectTests(TestCase):
    """Unit tests for video_library.cli._inspect."""

    @patch('sys.stdout', new_callable=StringIO)
    @patch(f'{SRC}._inspect_lines', autospec=True)
    def test_prints_the_lines_of_an_action(
        t, inspect_lines: Mock, stdout: StringIO
    ) -> None:
        inspect_lines.return_value = ['one', 'two']
        arguments = Namespace(action='status')

        ret = cli._inspect(arguments)

        t.assertEqual(ret, 0)
        t.assertEqual(stdout.getvalue(), 'one\ntwo\n')
        inspect_lines.assert_called_once_with(arguments)

    @patch('sys.stdout', new_callable=StringIO)
    @patch(f'{SRC}._inspect_lines', autospec=True)
    def test_reports_a_stop(t, inspect_lines: Mock, stdout: StringIO) -> None:
        for stop in (ValueError('bad value'), OSError('no file')):
            with t.subTest(str(stop)):
                stdout.truncate(0)
                stdout.seek(0)
                inspect_lines.side_effect = stop

                ret = cli._inspect(Namespace(action='status'))

                t.assertEqual(ret, 1)
                t.assertEqual(stdout.getvalue(), f'inspect stopped: {stop}\n')

    @patch(f'{SRC}._inspect_lines', autospec=True, return_value=[])
    @patch(f'{SRC}._node', autospec=True)
    def test_runs_a_query_of_the_tree(
        t, node: Mock, inspect_lines: Mock
    ) -> None:
        arguments = Namespace(action='node')

        ret = cli._inspect(arguments)

        t.assertIs(ret, node.return_value)
        t.assertEqual(node.mock_calls, [call(arguments)])

    @patch(f'{SRC}._inspect_lines', autospec=True, return_value=[])
    @patch(f'{SRC}._has', autospec=True)
    def test_finds_a_title_in_the_tree(
        t, has: Mock, inspect_lines: Mock
    ) -> None:
        arguments = Namespace(action='has')

        ret = cli._inspect(arguments)

        t.assertIs(ret, has.return_value)
        t.assertEqual(has.mock_calls, [call(arguments)])


class HasTests(TestCase):
    """Unit tests for video_library.cli._has."""

    @patch(f'{SRC}.print_fields', autospec=True)
    @patch(f'{SRC}.holdings', autospec=True)
    def test_prints_the_records_of_a_title(
        t, holdings: Mock, print_fields: Mock
    ) -> None:
        arguments = Namespace(
            listing=sentinel.listing, show=None, film='f1', year=2001
        )
        for found, expected in ((True, 0), (False, 1)):
            with t.subTest(found=found):
                holdings.reset_mock()
                print_fields.reset_mock()
                holdings.return_value = Mock(
                    spec=['records', 'found'], records=[['match']], found=found
                )

                ret = cli._has(arguments)

                t.assertEqual(ret, expected)
                t.assertEqual(
                    holdings.mock_calls,
                    [call(sentinel.listing, None, 'f1', 2001)],
                )
                t.assertEqual(print_fields.mock_calls, [call(['match'])])

    @patch('sys.stdout', new_callable=StringIO)
    @patch(f'{SRC}.holdings', autospec=True)
    def test_reports_a_stop(t, holdings: Mock, stdout: StringIO) -> None:
        holdings.side_effect = ValueError('bad listing line')
        arguments = Namespace(
            listing=sentinel.listing, show='x', film=None, year=None
        )

        ret = cli._has(arguments)

        t.assertEqual(ret, 1)
        t.assertEqual(stdout.getvalue(), 'inspect stopped: bad listing line\n')


class NodeTests(TestCase):
    """Unit tests for video_library.cli._node."""

    @patch(f'{SRC}.print_fields', autospec=True)
    @patch(f'{SRC}.node_records', autospec=True)
    def test_prints_the_records_of_a_folder(
        t, node_records: Mock, print_fields: Mock
    ) -> None:
        node_records.return_value = [['node'], ['folder']]
        arguments = Namespace(
            listing=sentinel.listing, texts=sentinel.texts, path='x', skip=0
        )

        ret = cli._node(arguments)

        t.assertEqual(ret, 0)
        t.assertEqual(
            node_records.mock_calls,
            [call(sentinel.listing, sentinel.texts, 'x', 0)],
        )
        t.assertEqual(
            print_fields.mock_calls, [call(['node']), call(['folder'])]
        )

    @patch('sys.stdout', new_callable=StringIO)
    @patch(f'{SRC}.node_records', autospec=True)
    def test_reports_a_stop(t, node_records: Mock, stdout: StringIO) -> None:
        for stop in (ValueError('no listed folder y'), OSError('no file')):
            with t.subTest(str(stop)):
                stdout.truncate(0)
                stdout.seek(0)
                node_records.side_effect = stop
                arguments = Namespace(
                    listing=sentinel.listing, texts=None, path='y', skip=0
                )

                ret = cli._node(arguments)

                t.assertEqual(ret, 1)
                t.assertEqual(stdout.getvalue(), f'inspect stopped: {stop}\n')


class SkipTests(TestCase):
    """Unit tests for video_library.cli._skip."""

    def test_returns_a_count(t) -> None:
        for text, expected in (('0', 0), ('200', 200)):
            with t.subTest(text):
                ret = cli._skip(text)
                t.assertEqual(ret, expected)

    def test_refuses_a_text_other_than_a_count(t) -> None:
        for text in ('-1', 'x', '²'):
            with t.subTest(text):
                with t.assertRaises(ArgumentTypeError) as caught:
                    cli._skip(text)
                t.assertEqual(
                    str(caught.exception),
                    f'skip is no count of 0 or more: {text!r}',
                )


class DateTests(TestCase):
    """Unit tests for video_library.cli._date."""

    def test_returns_a_date(t) -> None:
        ret = cli._date('2001-02-03')
        t.assertEqual(ret, '2001-02-03')

    def test_refuses_a_text_other_than_a_date(t) -> None:
        for text, shown in (
            ('2001-02-30', "'2001-02-30'"),
            ('20010203', "'20010203'"),
            ('2001-W05-3', "'2001-W05-3'"),
            ('2001-02-03\t', "'2001-02-03\\t'"),
            ('2001-02-03\u3164', "'2001-02-03\\u3164'"),
            ('', "''"),
        ):
            with t.subTest(text):
                with t.assertRaises(ArgumentTypeError) as caught:
                    cli._date(text)
                t.assertEqual(
                    str(caught.exception),
                    'no date of the calendar in the form 2001-02-03: '
                    f'{shown}; give the date of the CRC32 test in that form',
                )


class StreamsTests(TestCase):
    """Unit tests for the action `streams` of video_library.cli."""

    @patch('sys.stdout', new_callable=StringIO)
    @patch(f'{SRC}.scan_streams', autospec=True)
    def test_streams(t, scan_streams: Mock, stdout: StringIO) -> None:
        required = ['--batch', 'b.json', '--out', 's.tsv']
        with t.subTest('default parameters'):
            ret = main(['inspect', 'streams', *required])

            t.assertEqual(ret, 0)
            [batch, *arguments] = scan_streams.call_args.args
            t.assertEqual(batch.name, 'b.json')
            t.assertEqual(
                arguments,
                [None, Path('s.tsv'), [], '/usr/bin/mediainfo', cli._print],
            )
        with t.subTest('each option'):
            ret = main(
                ['inspect', 'streams', *required, '--path', 'a', '--path',
                 'b', '--root', 'r', '--reader', '/bin/reader']
            )  # fmt: skip

            t.assertEqual(ret, 0)
            t.assertEqual(
                scan_streams.call_args.args[1:5],
                (Path('r'), Path('s.tsv'), ['a', 'b'], '/bin/reader'),
            )
        for stop in (ValueError('bad value'), OSError('no file')):
            with t.subTest(str(stop)):
                stdout.truncate(0)
                stdout.seek(0)
                scan_streams.side_effect = stop

                ret = main(['inspect', 'streams', *required])

                t.assertEqual(ret, 1)
                t.assertEqual(stdout.getvalue(), f'inspect stopped: {stop}\n')

    @patch('sys.stdout', new_callable=StringIO)
    @patch(f'{SRC}.scan_streams', autospec=True)
    def test_streams_reports_an_interrupt(
        t, scan_streams: Mock, stdout: StringIO
    ) -> None:
        # A KeyboardInterrupt that leaves a test ends the test run.
        scan_streams.side_effect = KeyboardInterrupt
        ret = None

        with suppress(KeyboardInterrupt):
            ret = main(
                ['inspect', 'streams', '--batch', 'b.json', '--out', 's.tsv']
            )

        t.assertEqual(ret, 1)
        t.assertEqual(
            stdout.getvalue(),
            'inspect stopped: an interrupt from the keyboard; run the same '
            'command again to go on\n',
        )


class Crc32Tests(TestCase):
    """Unit tests for the action `crc32` of video_library.cli."""

    def setUp(t) -> None:
        for name, target, options in (
            ('stdout', 'sys.stdout', {'new_callable': StringIO}),
            ('date', f'{SRC}.date', {'autospec': True}),
            ('scan_crc32', f'{SRC}.scan_crc32', {'autospec': True}),
        ):
            patcher = patch(target, **options)
            setattr(t, name, patcher.start())
            t.addCleanup(patcher.stop)
        t.date.today.return_value.isoformat.return_value = '2001-02-03'
        t.scan_crc32.return_value = 0

    def crc32(t, *options: str) -> int:
        """Run the action with a new standard output."""
        t.stdout.truncate(0)
        t.stdout.seek(0)
        return main(['inspect', 'crc32', *options])

    def test_crc32(t) -> None:
        required = ['--listing', 'l.tsv', '--out', 'c.tsv']
        with t.subTest('default parameters'):
            ret = t.crc32(*required)

            t.assertEqual(ret, 0)
            t.scan_crc32.assert_called_once_with(
                Path('l.tsv'), None, Path('c.tsv'), [], cli._print
            )
            t.assertEqual(
                t.stdout.getvalue(),
                'options of plan: --crc32=c.tsv --verified-on=2001-02-03\n',
            )
        with t.subTest('each option'):
            ret = t.crc32(
                '--batch', 'b.json', '--out', 'c.tsv', '--path', 'a',
                '--path', 'b', '--root', 'r',
            )  # fmt: skip

            [batch, *arguments] = t.scan_crc32.call_args.args
            t.assertEqual(ret, 0)
            t.assertEqual(batch.name, 'b.json')
            t.assertEqual(
                arguments, [Path('r'), Path('c.tsv'), ['a', 'b'], cli._print]
            )
        with t.subTest('returns 1 after a video without a row'):
            t.scan_crc32.return_value = 2
            ret = t.crc32(*required)
            t.assertEqual(ret, 1)
        for stop, line in (
            (ValueError('bad value'), 'bad value'),
            (OSError('no file'), 'no file'),
            (
                KeyboardInterrupt(),
                (
                    'an interrupt from the keyboard; run the same command '
                    'again to go on'
                ),
            ),
        ):
            with t.subTest(line):
                t.scan_crc32.side_effect = stop
                ret = None

                # A KeyboardInterrupt that leaves a test ends the test run.
                with suppress(KeyboardInterrupt):
                    ret = t.crc32(*required)

                t.assertEqual(ret, 1)
                t.assertEqual(
                    t.stdout.getvalue(), f'inspect stopped: {line}\n'
                )

    def test__plan_options(t) -> None:
        note = (
            'note: --out holds a backslash or a hidden character: inspect '
            'crc32 prints no options of plan'
        )
        options = 'options of plan: {} --verified-on=2001-02-03'
        for out, expected in (
            ('-c.tsv', options.format('--crc32=-c.tsv')),
            (
                "the 'c'.tsv",
                options.format("""'--crc32=the '"'"'c'"'"'.tsv'"""),
            ),
            ('c\\.tsv', note),
            ('c\u200b.tsv', note),
        ):
            with t.subTest(out):
                ret = cli._plan_options(Path(out))
                t.assertEqual(ret, expected)


class TextsTests(TestCase):
    """Unit tests for the action `texts` of video_library.cli."""

    @patch('sys.stdout', new_callable=StringIO)
    @patch(f'{SRC}.copy_texts', autospec=True, return_value=0)
    def test_texts(t, copy_texts: Mock, stdout: StringIO) -> None:
        required = ['inspect', 'texts', '--listing', 'l.tsv', '--out', 'o']
        with t.subTest('default parameters'):
            ret = main(required)

            t.assertEqual(ret, 0)
            copy_texts.assert_called_once_with(
                Path('l.tsv'), None, Path('o'), cli._print
            )
        with t.subTest('a save file and a root'):
            ret = main(
                ['inspect', 'texts', '--batch', 'b.json', '--out', 'o',
                 '--root', 'r']
            )  # fmt: skip

            [batch, root, _, _] = copy_texts.call_args.args
            t.assertEqual(ret, 0)
            t.assertEqual(batch.name, 'b.json')
            t.assertEqual(root, Path('r'))
        with t.subTest('returns 1 after a file without a copy'):
            copy_texts.return_value = 2

            ret = main(required)

            t.assertEqual(ret, 1)
        for stop in (
            ValueError('bad value'),
            OSError('no file'),
            cli.DriveRefusal('no root'),
        ):
            with t.subTest(str(stop)):
                stdout.truncate(0)
                stdout.seek(0)
                copy_texts.side_effect = stop

                ret = main(required)

                t.assertEqual(ret, 1)
                t.assertEqual(stdout.getvalue(), f'inspect stopped: {stop}\n')

    @patch('sys.stdout', new_callable=StringIO)
    @patch(f'{SRC}.copy_texts', autospec=True, side_effect=KeyboardInterrupt)
    def test_texts_reports_an_interrupt(
        t, copy_texts: Mock, stdout: StringIO
    ) -> None:
        ret = None

        # A KeyboardInterrupt that leaves a test ends the test run.
        with suppress(KeyboardInterrupt):
            ret = main(['inspect', 'texts', '--listing', 'l', '--out', 'o'])

        t.assertEqual(ret, 1)
        t.assertEqual(
            stdout.getvalue(),
            'inspect stopped: an interrupt from the keyboard; run the command '
            'again, with another --out when the folder exists\n',
        )


class InspectLinesTests(TestCase):
    """Unit tests for video_library.cli._inspect_lines."""

    def test_prints_the_status_of_a_save_file(t) -> None:
        arguments = Namespace(
            action='status', batch=Mock(spec=cli.SaveFile, status=['line'])
        )
        ret = cli._inspect_lines(arguments)
        t.assertEqual(ret, ['line'])

    @patch(f'{SRC}.import_listing', autospec=True)
    def test_imports_a_listing(t, import_listing: Mock) -> None:
        import_listing.return_value = Mock(
            spec=cli.SaveFile,
            files=[sentinel.first, sentinel.second],
            folders=[sentinel.folder],
        )
        arguments = Namespace(
            action='import', listing=sentinel.listing, batch=Path('b.json')
        )

        ret = cli._inspect_lines(arguments)

        t.assertEqual(
            ret, ['save file written to b.json', 'files: 2', 'folders: 1']
        )
        import_listing.assert_called_once_with(
            sentinel.listing, Path('b.json')
        )

    @patch(f'{SRC}.scan_root', autospec=True)
    def test_scans_a_root_folder(t, scan_root: Mock) -> None:
        scan_root.return_value = (
            Mock(
                spec=cli.SaveFile,
                files=[sentinel.file],
                folders=[sentinel.first, sentinel.second],
            ),
            ['skip: link: a'],
        )
        arguments = Namespace(
            action='scan', root=sentinel.root, batch=Path('b.json')
        )

        ret = cli._inspect_lines(arguments)

        t.assertEqual(
            ret,
            [
                'save file written to b.json',
                'files: 1',
                'folders: 2',
                'skipped: 1',
                'skip: link: a',
            ],
        )
        scan_root.assert_called_once_with(sentinel.root, Path('b.json'))


class LookupTests(TestCase):
    """Unit tests for video_library.cli._lookup."""

    @patch('sys.stdout', new_callable=StringIO)
    @patch(f'{SRC}._lookup_lines', autospec=True)
    @patch(f'{SRC}.datetime', autospec=True)
    @patch(f'{SRC}.Cache', autospec=True)
    def test_prints_the_lines_of_an_action(
        t, cache: Mock, datetime: Mock, lookup_lines: Mock, stdout: StringIO
    ) -> None:
        cache.return_value.skipped = []
        lookup_lines.return_value = ['taken: tv 7', 'title\tid=7']
        arguments = Namespace(cache=Path('cache'))

        ret = cli._lookup(arguments)

        t.assertEqual(ret, 0)
        t.assertEqual(stdout.getvalue(), 'taken: tv 7\ntitle\tid=7\n')
        cache.assert_called_once_with(Path('cache'), datetime.now.return_value)
        datetime.now.assert_called_once_with(cli.UTC)
        lookup_lines.assert_called_once_with(cache.return_value, arguments)

    @patch('sys.stdout', new_callable=StringIO)
    @patch(f'{SRC}._lookup_lines', autospec=True)
    def test_reports_a_stop(t, lookup_lines: Mock, stdout: StringIO) -> None:
        for stop in (ValueError('bad value'), OSError('no file')):
            with t.subTest(str(stop)):
                stdout.truncate(0)
                stdout.seek(0)
                lookup_lines.side_effect = stop

                ret = cli._lookup(Namespace(cache=Path('cache')))

                t.assertEqual(ret, 1)
                t.assertEqual(stdout.getvalue(), f'lookup stopped: {stop}\n')

    @patch('sys.stdout', new_callable=StringIO)
    @patch(f'{SRC}._lookup_lines', autospec=True)
    @patch(f'{SRC}.datetime', autospec=True)
    @patch(f'{SRC}.Cache', autospec=True)
    def test_opens_the_default_cache_without_a_cache_folder(
        t, cache: Mock, datetime: Mock, lookup_lines: Mock, stdout: StringIO
    ) -> None:
        cache.default.return_value.skipped = []
        lookup_lines.return_value = ['taken: tv 7']
        arguments = Namespace(cache=None)

        ret = cli._lookup(arguments)

        t.assertEqual(ret, 0)
        t.assertEqual(stdout.getvalue(), 'taken: tv 7\n')
        cache.default.assert_called_once_with(datetime.now.return_value)
        lookup_lines.assert_called_once_with(
            cache.default.return_value, arguments
        )

    @patch('sys.stdout', new_callable=StringIO)
    @patch(f'{SRC}.Cache', autospec=True)
    def test_stops_without_a_home_folder(
        t, cache: Mock, stdout: StringIO
    ) -> None:
        cache.default.side_effect = RuntimeError('no home')

        ret = cli._lookup(Namespace(cache=None))

        t.assertEqual(ret, 1)
        t.assertEqual(
            stdout.getvalue(),
            'lookup stopped: no home folder; give --cache <folder>\n',
        )

    @patch(f'{SRC}.print_record', autospec=True)
    @patch(f'{SRC}._lookup_lines', autospec=True)
    def test_prints_the_lines_of_a_miss(
        t, lookup_lines: Mock, print_record: Mock
    ) -> None:
        lookup_lines.side_effect = cli.Miss('miss: tv 9', 'candidate\tid=9')

        ret = cli._lookup(Namespace(cache=Path('cache')))

        t.assertEqual(ret, 1)
        t.assertEqual(
            print_record.mock_calls,
            [call('miss: tv 9'), call('candidate\tid=9')],
        )

    @patch('sys.stderr', new_callable=StringIO)
    @patch('sys.stdout', new_callable=StringIO)
    @patch(f'{SRC}._lookup_lines', autospec=True)
    @patch(f'{SRC}.Cache', autospec=True)
    def test_writes_the_skipped_lines(
        t, cache: Mock, lookup_lines: Mock, stdout: StringIO, stderr: StringIO
    ) -> None:
        cache.return_value.skipped = [
            'skipped: tv/8.json: a\x1b',
            'skipped: b',
            'skipped: b',
        ]
        rows = (
            ('after the lines', ['taken: tv 7'], 0),
            ('after a miss', cli.Miss('miss: tv 9'), 1),
            ('after a stop', ValueError('bad value'), 1),
        )
        for label, outcome, code in rows:
            with t.subTest(label):
                stderr.truncate(0)
                stderr.seek(0)
                lookup_lines.side_effect = [outcome]

                ret = cli._lookup(Namespace(cache=Path('cache')))

                t.assertEqual(ret, code)
                t.assertEqual(
                    stderr.getvalue(),
                    'skipped: tv/8.json: a\\x1b\nskipped: b\n',
                )


class LookupLinesTests(TestCase):
    """Unit tests for video_library.cli._lookup_lines."""

    def test_takes_an_answer(t) -> None:
        cache = Mock(spec=cli.Cache)
        arguments = Namespace(
            action='take', answer=Path('answer.json'), replace=True
        )

        ret = cli._lookup_lines(cache, arguments)

        t.assertIs(ret, cache.take.return_value)
        cache.take.assert_called_once_with(Path('answer.json'), True)

    @patch(f'{SRC}._read', autospec=True)
    def test_reads_a_title(t, read: Mock) -> None:
        cache = Mock(spec=cli.Cache)
        for action in ('show', 'film'):
            with t.subTest(action):
                arguments = Namespace(action=action, answer=Path('a.json'))

                ret = cli._lookup_lines(cache, arguments)

                t.assertIs(ret, read.return_value)
                read.assert_called_with(cache, arguments)

    def test_prunes_the_cache(t) -> None:
        cache = Mock(spec=cli.Cache)
        arguments = Namespace(
            action='prune', real=True, answer=Path('a.json'), replace=False
        )

        ret = cli._lookup_lines(cache, arguments)

        t.assertIs(ret, cache.prune.return_value)
        cache.prune.assert_called_once_with(True)

    @patch(f'{SRC}._pin', autospec=True)
    def test_pins_a_name(t, pin: Mock) -> None:
        cache = Mock(spec=cli.Cache)
        arguments = Namespace(
            action='pin', answer=Path('a.json'), replace=False
        )

        ret = cli._lookup_lines(cache, arguments)

        t.assertIs(ret, pin.return_value)
        pin.assert_called_once_with(cache, arguments)


class PinTests(TestCase):
    """Unit tests for video_library.cli._pin."""

    def test_pins_the_name_that_an_action_names(t) -> None:
        cache = Mock(spec=cli.Cache)
        arguments = Namespace(
            kind='film', name='f', id=5, remove=False, replace=True
        )

        ret = cli._pin(cache, arguments)

        t.assertIs(ret, cache.pin.return_value)
        cache.pin.assert_called_once_with('movie', 'f', 5, True)

    def test_removes_the_pin_of_a_name(t) -> None:
        cache = Mock(spec=cli.Cache)
        arguments = Namespace(
            kind='tv', name='x', id=None, remove=True, replace=False
        )

        ret = cli._pin(cache, arguments)

        t.assertIs(ret, cache.unpin.return_value)
        cache.unpin.assert_called_once_with('tv', 'x')


class ReadTests(TestCase):
    """Unit tests for video_library.cli._read."""

    def test_reads_the_title_that_an_action_names(t) -> None:
        cache = Mock(spec=cli.Cache)
        rows = (
            (
                'a season',
                Namespace(action='show', id=7, name=None, season=1),
                'tv',
                1,
            ),
            (
                'a show',
                Namespace(action='show', id=7, name=None, season=None),
                'tv',
                None,
            ),
            (
                'a film',
                Namespace(action='film', id=5, name=None),
                'movie',
                None,
            ),
        )
        for label, arguments, kind, season in rows:
            with t.subTest(label):
                cache.pinned = []
                cache.read.return_value = ['title']

                ret = cli._read(cache, arguments)

                t.assertEqual(ret, ['title'])
                cache.read.assert_called_with(kind, arguments.id, season)

    def test_finds_the_title_of_a_name(t) -> None:
        cache = Mock(spec=cli.Cache)
        cache.pinned = ['pin']
        cache.read.return_value = ['film']
        arguments = Namespace(action='film', id=None, name='f', year=2002)

        ret = cli._read(cache, arguments)

        t.assertEqual(ret, ['pin', 'film'])
        cache.find.assert_called_once_with('movie', 'f', 2002)
        cache.read.assert_called_once_with(
            'movie', cache.find.return_value, None
        )


class CacheTests(TestCase):
    """Unit tests for video_library.cli._cache."""

    @patch(f'{SRC}.datetime', autospec=True)
    @patch(f'{SRC}.Cache', autospec=True)
    def test__cache(t, cache: Mock, clock: Mock) -> None:
        with t.subTest('returns the cache in the folder'):
            ret = cli._cache(sentinel.folder)

            t.assertIs(ret, cache.return_value)
            cache.assert_called_once_with(
                sentinel.folder, clock.now.return_value
            )

        with t.subTest('returns the default cache'):
            ret = cli._cache(None)

            t.assertIs(ret, cache.default.return_value)
            cache.default.assert_called_once_with(clock.now.return_value)

        with t.subTest('raises ValueError without a home folder'):
            cache.reset_mock()
            cache.default.side_effect = RuntimeError('no home')

            with t.assertRaises(ValueError) as caught:
                cli._cache(None)

            t.assertEqual(
                str(caught.exception), 'no home folder; give --cache <folder>'
            )


class MainIdentifyTests(TestCase):
    """Unit tests for video_library.cli.main with the identify command."""

    @patch(f'{SRC}._identify', autospec=True)
    def test_main(t, identify: Mock) -> None:
        ret = cli.main([
            'identify', 'in/a', '--batch', 'lib.json', '--cache', 'cache',
            '--id', '1001', '--label', 'x', '--custom-collection', 'c',
            '--order', '010.0', '--type', 'film',
        ])  # fmt: skip

        arguments = identify.call_args.args[0]
        t.assertIs(ret, identify.return_value)
        t.assertEqual(
            [
                arguments.folders,
                arguments.cache,
                arguments.tmdb,
                arguments.label,
                arguments.collection,
                arguments.order,
                arguments.kind,
            ],
            [
                [cli.Path('in/a')],
                cli.Path('cache'),
                1001,
                'x',
                'c',
                '010.0',
                'film',
            ],
        )


class IdentifyTests(TestCase):
    """Unit tests for video_library.cli._identify."""

    identities: Mock
    cache: Mock
    print_fields: Mock
    stdout: StringIO
    stderr: StringIO

    def setUp(t) -> None:
        for name, target in (
            ('identities', 'identities'),
            ('cache', '_cache'),
            ('print_fields', 'print_fields'),
        ):
            patcher = patch(f'{SRC}.{target}', autospec=True)
            setattr(t, name, patcher.start())
            t.addCleanup(patcher.stop)
        for stream in ('stdout', 'stderr'):
            patcher = patch(f'sys.{stream}', new_callable=StringIO)
            setattr(t, stream, patcher.start())
            t.addCleanup(patcher.stop)
        t.cache.return_value.skipped = ['skipped: x', 'skipped: x']

    def test__identify(t) -> None:
        held = Mock(
            spec=[
                'records',
                'questions',
                'cut_note',
                'hand_note',
                'symbol_note',
                'title_note',
                'long_note',
                'table',
            ],
            records=[['folder', 'path=a'], ['question: q']],
            questions=[['question: q']],
            cut_note='',
            hand_note='',
            symbol_note='',
            title_note=[],
            long_note=[],
            table='',
        )
        free = Mock(
            spec=[
                'records',
                'questions',
                'cut_note',
                'hand_note',
                'symbol_note',
                'title_note',
                'long_note',
                'table',
            ],
            records=[['folder', 'path=b']],
            questions=[],
            cut_note='',
            hand_note='',
            symbol_note='',
            title_note=[],
            long_note=[],
            table='[[rule]]\nmovie = "f1"\n',
        )
        with t.subTest('prints the records, then the table of each rule'):
            t.identities.return_value = [free, held]

            ret = cli._identify(
                identify_arguments(folders=[sentinel.a, sentinel.b])
            )

            t.assertEqual(ret, 1)
            t.cache.assert_called_once_with(sentinel.folder)
            t.assertEqual(
                t.identities.mock_calls,
                [
                    call(
                        sentinel.batch,
                        [sentinel.a, sentinel.b],
                        t.cache.return_value,
                        {},
                        None,
                        None,
                        replace=False,
                    )
                ],
            )
            t.assertEqual(
                t.print_fields.mock_calls,
                [
                    call(['folder', 'path=b']),
                    call(['folder', 'path=a']),
                    call(['question: q']),
                ],
            )
            t.assertEqual(t.stdout.getvalue(), '\n[[rule]]\nmovie = "f1"\n')
            t.assertEqual(t.stderr.getvalue(), 'skipped: x\n')

        with t.subTest('prints the table of a folder after a question'):
            t.stdout.seek(0)
            t.stdout.truncate()
            t.print_fields.reset_mock()
            t.identities.return_value = [held, free]

            ret = cli._identify(
                identify_arguments(folders=[sentinel.a, sentinel.b])
            )

            t.assertEqual(ret, 1)
            t.assertEqual(
                t.print_fields.mock_calls,
                [
                    call(['folder', 'path=a']),
                    call(['question: q']),
                    call(['folder', 'path=b']),
                ],
            )
            t.assertEqual(t.stdout.getvalue(), '\n[[rule]]\nmovie = "f1"\n')

        with t.subTest('prints the notes of a folder before the tables'):
            t.stdout.seek(0)
            t.stdout.truncate()
            free.cut_note = 'note: c'
            free.hand_note = 'note: h'
            free.symbol_note = 'note: s'
            free.title_note = ['note: t', 'videos=1']
            free.long_note = ['note: l', 'videos=1']
            t.print_fields.reset_mock()

            ret = cli._identify(
                identify_arguments(folders=[sentinel.a, sentinel.b])
            )

            t.assertEqual(ret, 1)
            t.assertEqual(
                t.stdout.getvalue(),
                'note: c\nnote: h\nnote: s\n\n[[rule]]\nmovie = "f1"\n',
            )
            t.assertEqual(
                t.print_fields.mock_calls[-2:],
                [call(['note: t', 'videos=1']), call(['note: l', 'videos=1'])],
            )

        with t.subTest('passes the flags of 1 folder'):
            t.identities.reset_mock()
            t.identities.return_value = [free]
            free.symbol_note = ''
            free.title_note = []
            free.long_note = []

            ret = cli._identify(
                identify_arguments(
                    tmdb=1001, label='x', kind='film', root=sentinel.root
                )
            )

            t.assertEqual(ret, 0)
            t.assertEqual(
                t.identities.mock_calls,
                [
                    call(
                        sentinel.batch,
                        [sentinel.a],
                        t.cache.return_value,
                        {'tmdb': 1001, 'label': 'x'},
                        'film',
                        sentinel.root,
                        replace=False,
                    )
                ],
            )

        for label, values, expected in (
            (
                'stops at a flag with several folders',
                {'folders': [sentinel.a, sentinel.b], 'order': '010.0'},
                (
                    'identify stopped: a flag needs 1 folder; edit the rule '
                    'table for several\n'
                ),
            ),
            (
                'stops at a type with several folders',
                {'folders': [sentinel.a, sentinel.b], 'kind': 'film'},
                (
                    'identify stopped: a flag needs 1 folder; edit the rule '
                    'table for several\n'
                ),
            ),
        ):
            with t.subTest(label):
                t.identities.reset_mock()
                t.stdout.seek(0)
                t.stdout.truncate()

                ret = cli._identify(identify_arguments(**values))

                t.assertEqual(ret, 1)
                t.assertEqual(t.stdout.getvalue(), expected)
                t.identities.assert_not_called()

        for label, cache_stop, stop, expected in (
            (
                'reports a stop of the save file',
                None,
                ValueError('bad save file'),
                'identify stopped: bad save file\n',
            ),
            (
                'reports a stop of the default cache',
                ValueError('no home'),
                None,
                'identify stopped: no home\n',
            ),
        ):
            with t.subTest(label):
                t.stdout.seek(0)
                t.stdout.truncate()
                t.cache.side_effect = cache_stop
                t.identities.side_effect = stop

                ret = cli._identify(identify_arguments())

                t.assertEqual(ret, 1)
                t.assertEqual(t.stdout.getvalue(), expected)


class IdentifiedTests(TestCase):
    """Unit tests for video_library.cli._identified."""

    identities: Mock
    cache: Mock
    stdout: StringIO

    def setUp(t) -> None:
        for target in ('identities', '_cache'):
            patcher = patch(f'{SRC}.{target}', autospec=True)
            setattr(t, target.strip('_'), patcher.start())
            t.addCleanup(patcher.stop)
        patcher = patch('sys.stdout', new_callable=StringIO)
        t.stdout = patcher.start()
        t.addCleanup(patcher.stop)

    def test__identified(t) -> None:
        with t.subTest('returns the cache and the identities'):
            ret = cli._identified(
                identify_arguments(
                    label='x', root=sentinel.root, replace=True
                ),
                'add',
            )

            t.assertEqual(
                ret, (t.cache.return_value, t.identities.return_value)
            )
            t.identities.assert_called_once_with(
                sentinel.batch,
                [sentinel.a],
                t.cache.return_value,
                {'label': 'x'},
                None,
                sentinel.root,
                replace=True,
            )

        for label, values, cache_stop, stop, expected in (
            (
                'stops at a flag with several folders',
                {'folders': [sentinel.a, sentinel.b], 'kind': 'film'},
                None,
                None,
                (
                    'add stopped: a flag needs 1 folder; edit the rule '
                    'table for several\n'
                ),
            ),
            (
                'stops at --replace with several folders',
                {'folders': [sentinel.a, sentinel.b], 'replace': True},
                None,
                None,
                (
                    'add stopped: a flag needs 1 folder; edit the rule '
                    'table for several\n'
                ),
            ),
            (
                'stops at a stop of the default cache',
                {},
                ValueError('no home'),
                None,
                'add stopped: no home\n',
            ),
            (
                'stops at a stop of the save file',
                {},
                None,
                ValueError('bad save file'),
                'add stopped: bad save file\n',
            ),
        ):
            with t.subTest(label):
                t.stdout.seek(0)
                t.stdout.truncate()
                t.cache.side_effect = cache_stop
                t.identities.side_effect = stop

                ret = cli._identified(identify_arguments(**values), 'add')

                t.assertIsNone(ret)
                t.assertEqual(t.stdout.getvalue(), expected)


class PrintQuestionTests(TestCase):
    """Unit tests for video_library.cli._print_question."""

    @patch('sys.stdout', new_callable=StringIO)
    def test__print_question(t, stdout: StringIO) -> None:
        cli._print_question('question: q\x1b\tpath=shows/x')
        t.assertEqual(stdout.getvalue(), 'question: q\\x1b\tpath=shows/x\n')


class PrintSkippedTests(TestCase):
    """Unit tests for video_library.cli._print_skipped."""

    @patch('sys.stderr', new_callable=StringIO)
    def test__print_skipped(t, stderr: StringIO) -> None:
        cache = Mock(
            spec=['skipped'],
            skipped=['skipped: x', 'skipped: y\x1b', 'skipped: x'],
        )

        cli._print_skipped(cache)

        t.assertEqual(stderr.getvalue(), 'skipped: x\nskipped: y\\x1b\n')


class PrintPlanTests(TestCase):
    """Unit tests for video_library.cli._print_plan."""

    @patch('sys.stdout', new_callable=StringIO)
    def test__print_plan(t, stdout: StringIO) -> None:
        library = Mock(
            spec=['rows', 'actor_namesakes', 'rulings', 'notes'],
            rows=[
                Mock(spec=['action'], action='move'),
                Mock(spec=['action'], action='keep'),
                Mock(spec=['action'], action='move'),
            ],
            actor_namesakes=frozenset(['a']),
            rulings=[sentinel.ruling],
            notes=['note: n\x1b'],
        )

        cli._print_plan(library, Path('out'))

        t.assertEqual(
            stdout.getvalue(),
            'plan written to out\nrows: 3\nmove: 2\nkeep: 1\n'
            'actor namesakes: 1\nrulings: 1\nnote: n\\x1b\n',
        )


class ValueTests(TestCase):
    """Unit tests for video_library.cli._value."""

    def test__value(t) -> None:
        with t.subTest('returns a value'):
            ret = cli._value('x')

            t.assertEqual(ret, 'x')

        with t.subTest('raises ArgumentTypeError of an empty value'):
            with t.assertRaises(cli.ArgumentTypeError) as caught:
                cli._value('')

            t.assertEqual(str(caught.exception), 'the value is empty')


def identify_arguments(**values: object) -> Namespace:
    """Return the arguments of `identify` with 1 folder and no flag, with
    `values` in place of their defaults."""
    defaults = {
        'folders': [sentinel.a],
        'batch': sentinel.batch,
        'cache': sentinel.folder,
        'tmdb': None,
        'label': None,
        'collection': None,
        'order': None,
        'kind': None,
        'root': None,
        'replace': False,
    }
    return Namespace(**(defaults | values))


class MainAddTests(TestCase):
    """Unit tests for video_library.cli.main with the add command."""

    @patch(f'{SRC}._add', autospec=True)
    def test_main(t, add: Mock) -> None:
        for flag in ('--plan', '--dryrun'):
            with t.subTest(flag):
                ret = cli.main([
                    'add', flag, 'in/a', 'in/b', '--batch', 'lib.json',
                    '--out', 'p', '--root', 'r', '--streams', 's.tsv',
                    '--damage', 'd.tsv', '--crc32', 'c.tsv',
                    '--verified-on', '2001-02-03', '--catalog', 'c.toml',
                ])  # fmt: skip

                arguments = add.call_args.args[0]
                t.assertIs(ret, add.return_value)
                t.assertEqual(
                    [
                        arguments.plan,
                        arguments.folders,
                        arguments.out,
                        arguments.root,
                        arguments.kind,
                        arguments.streams,
                        arguments.damage,
                        arguments.crc32,
                        arguments.verified_on,
                        arguments.catalog,
                    ],
                    [
                        True,
                        [cli.Path('in/a'), cli.Path('in/b')],
                        cli.Path('p'),
                        cli.Path('r'),
                        None,
                        cli.Path('s.tsv'),
                        cli.Path('d.tsv'),
                        cli.Path('c.tsv'),
                        '2001-02-03',
                        cli.Path('c.toml'),
                    ],
                )

        with t.subTest('needs --plan'):
            with (
                patch('sys.stderr', new_callable=StringIO),
                t.assertRaises(SystemExit) as caught,
            ):
                cli.main(['add', 'in/a', '--batch', 'l.json', '--out', 'p'])

            t.assertEqual(caught.exception.code, 2)


class AddTests(TestCase):
    """Unit tests for video_library.cli._add."""

    identified: Mock
    Arrival: Mock
    print_fields: Mock
    print_skipped: Mock
    add_plan: Mock
    stdout: StringIO

    def setUp(t) -> None:
        for target in (
            '_identified', 'Arrival', 'print_fields', '_print_skipped',
            '_add_plan',
        ):  # fmt: skip
            patcher = patch(f'{SRC}.{target}', autospec=True)
            setattr(t, target.strip('_'), patcher.start())
            t.addCleanup(patcher.stop)
        patcher = patch('sys.stdout', new_callable=StringIO)
        t.stdout = patcher.start()
        t.addCleanup(patcher.stop)
        t.identified.return_value = (sentinel.cache, [sentinel.a, sentinel.b])

    def test__add(t) -> None:
        free = Mock(
            spec=['records', 'questions'],
            records=[['folder', 'path=a']],
            questions=[],
        )
        held = Mock(
            spec=['records', 'questions'],
            records=[['folder', 'path=b'], ['question: q']],
            questions=[['question: q']],
        )
        with t.subTest('plans the arrivals without a question'):
            t.Arrival.side_effect = [free, free]

            ret = cli._add(sentinel.arguments)

            t.assertIs(ret, t.add_plan.return_value)
            t.identified.assert_called_once_with(sentinel.arguments, 'add')
            t.assertEqual(
                t.Arrival.mock_calls,
                [
                    call(sentinel.a, [sentinel.a, sentinel.b]),
                    call(sentinel.b, [sentinel.a, sentinel.b]),
                ],
            )
            t.assertEqual(
                t.print_fields.mock_calls,
                [call(['folder', 'path=a']), call(['folder', 'path=a'])],
            )
            t.print_skipped.assert_called_once_with(sentinel.cache)
            t.add_plan.assert_called_once_with(
                sentinel.arguments, [sentinel.a, sentinel.b]
            )
            t.assertEqual(t.stdout.getvalue(), '')

        for label, arrivals, expected in (
            (
                'stops at a question of 1 arrival',
                [free, held],
                'add stopped: 1 arrival with a question; no plan written\n',
            ),
            (
                'counts each arrival with a question',
                [held, held],
                'add stopped: 2 arrivals with a question; no plan written\n',
            ),
        ):
            with t.subTest(label):
                t.stdout.seek(0)
                t.stdout.truncate()
                t.print_fields.reset_mock()
                t.add_plan.reset_mock()
                t.Arrival.side_effect = arrivals

                ret = cli._add(sentinel.arguments)

                t.assertEqual(ret, 1)
                t.assertEqual(t.stdout.getvalue(), expected)
                t.assertEqual(
                    t.print_fields.mock_calls[-2:],
                    [call(['folder', 'path=b']), call(['question: q'])],
                )
                t.add_plan.assert_not_called()

        with t.subTest('ends at a stop of the identities'):
            t.Arrival.reset_mock()
            t.identified.return_value = None

            ret = cli._add(sentinel.arguments)

            t.assertEqual(ret, 1)
            t.Arrival.assert_not_called()


class AddPlanTests(TestCase):
    """Unit tests for video_library.cli._add_plan."""

    Addition: Mock
    plan_addition: Mock
    print_plan: Mock
    next_commands: Mock
    stdout: StringIO

    def setUp(t) -> None:
        for target in (
            'Addition',
            'plan_addition',
            '_print_plan',
            '_next_commands',
        ):
            patcher = patch(f'{SRC}.{target}', autospec=True)
            setattr(t, target.strip('_'), patcher.start())
            t.addCleanup(patcher.stop)
        patcher = patch('sys.stdout', new_callable=StringIO)
        t.stdout = patcher.start()
        t.addCleanup(patcher.stop)
        t.arguments = Namespace(
            batch=sentinel.batch,
            out=sentinel.out,
            streams=sentinel.streams,
            damage=sentinel.damage,
            crc32=sentinel.crc32,
            catalog=sentinel.catalog,
            verified_on=sentinel.verified_on,
        )
        t.found = [
            Mock(
                spec=['root', 'symbol_note'],
                root=sentinel.root,
                symbol_note='',
            )
        ]
        t.next_commands.return_value = []
        t.plan_addition.return_value.web_text_note = ''
        t.plan_addition.return_value.rows = [sentinel.row]
        t.Addition.return_value.unplaced_notes.return_value = []

    def test__add_plan(t) -> None:
        note = (
            'note: no --streams file: the plan holds no stream facts; make '
            'the table with inspect streams --path <listed arrival>, and '
            '--root <folder> for an import, then run add again with '
            '--streams <file> and a new --out\n'
        )
        with t.subTest('prints the skip lines, then the plan'):
            t.Addition.return_value.skipped = ['skip: link: in/a\x1b']

            ret = cli._add_plan(t.arguments, t.found)

            t.assertEqual(ret, 0)
            t.Addition.assert_called_once_with(
                t.arguments.batch,
                t.found,
                sentinel.root,
                cli.AdditionInputs(
                    streams=sentinel.streams,
                    damage=sentinel.damage,
                    crc32=sentinel.crc32,
                    catalog=sentinel.catalog,
                    verified_on=sentinel.verified_on,
                ),
            )
            t.plan_addition.assert_called_once_with(
                t.Addition.return_value, sentinel.out
            )
            t.assertEqual(t.stdout.getvalue(), 'skip: link: in/a\\x1b\n')
            t.print_plan.assert_called_once_with(
                t.plan_addition.return_value, sentinel.out
            )

        with t.subTest('prints a note without a streams file'):
            t.stdout.seek(0)
            t.stdout.truncate()
            t.Addition.return_value.skipped = []
            t.arguments.streams = None

            ret = cli._add_plan(t.arguments, t.found)

            t.assertEqual(ret, 0)
            t.assertEqual(t.stdout.getvalue(), note)

        with t.subTest('prints the note of each title after the plan'):
            t.stdout.seek(0)
            t.stdout.truncate()
            t.found[0].symbol_note = 'note: s'

            ret = cli._add_plan(t.arguments, t.found)

            t.assertEqual(ret, 0)
            t.assertEqual(t.stdout.getvalue(), f'note: s\n{note}')

        with t.subTest('prints the text file note before the title note'):
            t.stdout.seek(0)
            t.stdout.truncate()
            t.plan_addition.return_value.web_text_note = 'note: w'

            ret = cli._add_plan(t.arguments, t.found)

            t.assertEqual(ret, 0)
            t.assertEqual(t.stdout.getvalue(), f'note: w\nnote: s\n{note}')

        with t.subTest('prints the note of each unplaced arrival first'):
            t.stdout.seek(0)
            t.stdout.truncate()
            unplaced_notes = t.Addition.return_value.unplaced_notes
            unplaced_notes.reset_mock()
            unplaced_notes.return_value = [
                ['note: a', 'place=in/a\x1b'],
                ['note: a', 'place=in/b'],
            ]

            ret = cli._add_plan(t.arguments, t.found)

            t.assertEqual(ret, 0)
            t.assertEqual(
                t.stdout.getvalue(),
                'note: a\tplace=in/a\\x1b\nnote: a\tplace=in/b\n'
                f'note: w\nnote: s\n{note}',
            )
            unplaced_notes.assert_called_once_with([sentinel.row])

        with t.subTest('prints the next commands after the note'):
            t.stdout.seek(0)
            t.stdout.truncate()
            t.Addition.return_value.unplaced_notes.return_value = []
            t.plan_addition.return_value.web_text_note = ''
            t.found[0].symbol_note = ''
            t.arguments.streams = None
            t.Addition.return_value.skipped = []
            t.next_commands.reset_mock()
            t.next_commands.return_value = ['check a', 'apply b']

            ret = cli._add_plan(t.arguments, t.found)

            t.assertEqual(ret, 0)
            t.assertEqual(t.stdout.getvalue(), f'{note}check a\napply b\n')
            t.next_commands.assert_called_once_with(
                sentinel.out, sentinel.root
            )
            t.next_commands.return_value = []

        for label, commands in (
            (
                'prints a note for a hidden character',
                ['check a', 'apply o\xa0b'],
            ),
            (
                'prints a note for a backslash in --out',
                ['check o\\x', 'apply o\\x r'],
            ),
            (
                'prints a note for a backslash in the root',
                ['check o', 'apply o r\\x'],
            ),
        ):
            with t.subTest(label):
                t.stdout.seek(0)
                t.stdout.truncate()
                t.arguments.streams = None
                t.Addition.return_value.skipped = []
                t.next_commands.return_value = commands

                ret = cli._add_plan(t.arguments, t.found)

                t.assertEqual(ret, 0)
                t.assertEqual(
                    t.stdout.getvalue(),
                    f'{note}'
                    'note: --out or the root holds a backslash or a hidden '
                    'character: add prints no next command\n',
                )
                t.next_commands.return_value = []

        for label, target, stop, expected in (
            (
                'reports a stop of the plan in its escape form',
                'plan_addition',
                OSError('bad name a\x1b'),
                'plan stopped: bad name a\\x1b\n',
            ),
        ):
            with t.subTest(label):
                t.stdout.seek(0)
                t.stdout.truncate()
                t.print_plan.reset_mock()
                getattr(t, target).side_effect = stop

                ret = cli._add_plan(t.arguments, t.found)

                t.assertEqual(ret, 1)
                t.assertEqual(t.stdout.getvalue(), expected)
                t.print_plan.assert_not_called()
                getattr(t, target).side_effect = None

        with t.subTest('reports a stop of a printed value'):
            t.stdout.seek(0)
            t.stdout.truncate()
            t.Addition.return_value.skipped = []
            t.print_plan.side_effect = ValueError('bad a\x1b')

            ret = cli._add_plan(t.arguments, t.found)

            t.assertEqual(ret, 1)
            t.assertEqual(t.stdout.getvalue(), 'plan stopped: bad a\\x1b\n')
            t.print_plan.side_effect = None

        with t.subTest('prints each note of a stop on a line of its own'):
            t.stdout.seek(0)
            t.stdout.truncate()
            t.plan_addition.side_effect = noted('no entry', ['a = 1', 'b\x1b'])

            ret = cli._add_plan(t.arguments, t.found)

            t.assertEqual(ret, 1)
            t.assertEqual(
                t.stdout.getvalue(),
                'plan stopped: no entry\na = 1\nb\\x1b\n',
            )


class NextCommandsTests(TestCase):
    """Unit tests for video_library.cli._next_commands."""

    def test__next_commands(t) -> None:
        with t.subTest('names the plan files, the root and the journal'):
            ret = cli._next_commands(Path('o'), Path('/r'))
            t.assertEqual(
                ret,
                [
                    (
                        'video-library check --listing=o/listing.tsv '
                        '--plan=o/plan.tsv --catalog=o/catalog.toml'
                    ),
                    (
                        'video-library preflight --listing=o/listing.tsv '
                        "--plan=o/plan.tsv --root=/r '--journal=<journal>' "
                        '--catalog=o/catalog.toml'
                    ),
                    (
                        'video-library apply --listing=o/listing.tsv '
                        "--plan=o/plan.tsv --root=/r '--journal=<journal>' "
                        '--catalog=o/catalog.toml'
                    ),
                ],
            )

        with t.subTest('quotes each option and its path as 1 shell word'):
            ret = cli._next_commands(Path('a b'), Path('/r s'))
            t.assertEqual(
                ret,
                [
                    (
                        "video-library check '--listing=a b/listing.tsv' "
                        "'--plan=a b/plan.tsv' '--catalog=a b/catalog.toml'"
                    ),
                    (
                        "video-library preflight '--listing=a b/listing.tsv' "
                        "'--plan=a b/plan.tsv' '--root=/r s' "
                        "'--journal=<journal>' '--catalog=a b/catalog.toml'"
                    ),
                    (
                        "video-library apply '--listing=a b/listing.tsv' "
                        "'--plan=a b/plan.tsv' '--root=/r s' "
                        "'--journal=<journal>' '--catalog=a b/catalog.toml'"
                    ),
                ],
            )

        with t.subTest('keeps a path that starts with - in its option word'):
            ret = cli._next_commands(Path('-o'), Path('/r'))
            t.assertEqual(
                ret,
                [
                    (
                        'video-library check --listing=-o/listing.tsv '
                        '--plan=-o/plan.tsv --catalog=-o/catalog.toml'
                    ),
                    (
                        'video-library preflight --listing=-o/listing.tsv '
                        "--plan=-o/plan.tsv --root=/r '--journal=<journal>' "
                        '--catalog=-o/catalog.toml'
                    ),
                    (
                        'video-library apply --listing=-o/listing.tsv '
                        "--plan=-o/plan.tsv --root=/r '--journal=<journal>' "
                        '--catalog=-o/catalog.toml'
                    ),
                ],
            )


class PlanCommandTests(TestCase):
    """Unit tests for video_library.cli._plan_command."""

    @patch(f'{SRC}.date', autospec=True)
    def test__plan_command(t, date: Mock) -> None:
        date.today.return_value.isoformat.return_value = '2001-02-03'

        with t.subTest('names each file of the tidy and the date'):
            ret = cli._plan_command(Path('o'))
            t.assertEqual(
                ret,
                'video-library plan --listing=o/listing.tsv '
                '--streams=o/no-streams.tsv --damage=o/no-damage.tsv '
                '--crc32=o/no-crc32.tsv --catalog=o/catalog.toml '
                "'--texts=<texts>' --verified-on=2001-02-03 --out=o/plan",
            )

        with t.subTest('quotes each option and its path as 1 shell word'):
            ret = cli._plan_command(Path('a b'))
            t.assertEqual(
                ret,
                "video-library plan '--listing=a b/listing.tsv' "
                "'--streams=a b/no-streams.tsv' '--damage=a b/no-damage.tsv' "
                "'--crc32=a b/no-crc32.tsv' '--catalog=a b/catalog.toml' "
                "'--texts=<texts>' --verified-on=2001-02-03 '--out=a b/plan'",
            )

        with t.subTest('keeps a path that starts with - in its option word'):
            ret = cli._plan_command(Path('-o'))
            t.assertEqual(
                ret,
                'video-library plan --listing=-o/listing.tsv '
                '--streams=-o/no-streams.tsv --damage=-o/no-damage.tsv '
                '--crc32=-o/no-crc32.tsv --catalog=-o/catalog.toml '
                "'--texts=<texts>' --verified-on=2001-02-03 --out=-o/plan",
            )


class MainTidyTests(TestCase):
    """Unit tests for video_library.cli.main with the tidy command."""

    @patch(f'{SRC}._tidy', autospec=True)
    def test_main(t, _tidy: Mock) -> None:
        with t.subTest('passes the options'):
            ret = main(
                ['tidy', 'shows/x', '--batch', 'b.json', '--cache', 'c',
                 '--texts', 't', '--titles', 'held', '--codes', 'all',
                 '--out', 'o']
            )  # fmt: skip

            (arguments,) = _tidy.call_args.args
            t.assertEqual(ret, _tidy.return_value)
            t.assertEqual(
                (arguments.folder, arguments.cache, arguments.out),
                ('shows/x', Path('c'), Path('o')),
            )
            t.assertEqual(
                (arguments.texts, arguments.titles, arguments.codes),
                (Path('t'), 'held', 'all'),
            )

        with t.subTest('passes no texts and no choice without the options'):
            _tidy.reset_mock()

            main(['tidy', 'shows/x', '--batch', 'b.json', '--out', 'o'])

            (arguments,) = _tidy.call_args.args
            t.assertIsNone(arguments.texts)
            t.assertIsNone(arguments.titles)
            t.assertIsNone(arguments.codes)

        with t.subTest('passes no cache folder without --cache'):
            _tidy.reset_mock()

            ret = main(['tidy', 'shows/x', '--batch', 'b.json', '--out', 'o'])

            (arguments,) = _tidy.call_args.args
            t.assertEqual(ret, _tidy.return_value)
            t.assertIsNone(arguments.cache)


class TidyTests(TestCase):
    """Unit tests for video_library.cli._tidy."""

    @patch(
        f'{SRC}._plan_command',
        autospec=True,
        return_value='video-library plan x',
    )
    @patch(f'{SRC}.FilmTidy', autospec=True)
    @patch(f'{SRC}.print_fields', autospec=True)
    @patch(f'{SRC}._print', autospec=True)
    @patch(f'{SRC}._cache', autospec=True)
    @patch(f'{SRC}.Tidy', autospec=True)
    def test__tidy(
        t,
        Tidy: Mock,
        _cache: Mock,
        _print: Mock,
        print_fields: Mock,
        FilmTidy: Mock,
        _plan_command: Mock,
    ) -> None:
        arguments = Namespace(
            folder='shows/x',
            batch=sentinel.batch,
            cache=Path('cache'),
            texts=None,
            titles='held',
            codes='first',
            out=Path('out'),
        )
        tidy = Tidy.return_value
        note = (
            'note: no-streams.tsv, no-damage.tsv and no-crc32.tsv hold no '
            'row: a video without an entry in the old INFO.yaml gets no '
            'stream keys, no damage mark and no CRC32 value'
        )

        with t.subTest('writes the files'):
            tidy.question = ''
            tidy.note = ''
            tidy.entries_note = ''
            tidy.title_notes = []
            tidy.long_name_notes = []
            tidy.records = [['file', 'path=a'], ['ruling', 'id=r']]
            tidy.counts = {'file': 1, 'ruling': 1}
            tidy.case_only_count = 2
            tidy.renamed_count = 1

            ret = cli._tidy(arguments)

            t.assertEqual(ret, 0)
            _cache.assert_called_once_with(Path('cache'))
            Tidy.assert_called_once_with(
                'shows/x',
                sentinel.batch,
                _cache.return_value,
                read_text=None,
                titles='held',
                codes='first',
            )
            tidy.write.assert_called_once_with(Path('out'))
            t.assertEqual(
                print_fields.mock_calls,
                [call(['file', 'path=a']), call(['ruling', 'id=r'])],
            )
            t.assertEqual(
                _print.mock_calls,
                [
                    call('files: 1'),
                    call('rulings: 1'),
                    call('case-only names: 2'),
                    call('renamed: 1'),
                    call(note),
                    call('video-library plan x'),
                ],
            )
            _plan_command.assert_called_once_with(Path('out'))

        with t.subTest('prints the notes of the tidy'):
            _print.reset_mock()
            tidy.note = ''
            tidy.entries_note = 'note: e'
            tidy.title_notes = ['note: t']
            tidy.long_name_notes = ['note: f', 'note: g']
            tidy.symbol_notes = ['note: h']
            tidy.layout_notes = ['note: l']
            tidy.whole_title_notes = ['note: i']
            tidy.code_notes = ['note: j']
            tidy.actor_notes = ['note: k']
            tidy.image_notes = ['note: l']
            tidy.part_notes = ['note: p\tshow.x.s01e01']

            with patch(
                f'{SRC}._print_question', autospec=True
            ) as print_question:
                ret = cli._tidy(arguments)

            print_question.assert_called_once_with('note: p\tshow.x.s01e01')
            t.assertEqual(ret, 0)
            t.assertEqual(
                _print.mock_calls,
                [
                    call('files: 1'),
                    call('rulings: 1'),
                    call('case-only names: 2'),
                    call('renamed: 1'),
                    call('note: e'),
                    call('note: t'),
                    call('note: f'),
                    call('note: g'),
                    call('note: h'),
                    call('note: l'),
                    call('note: i'),
                    call('note: j'),
                    call('note: k'),
                    call('note: l'),
                    call(note),
                    call('video-library plan x'),
                ],
            )

        with t.subTest('prints no plan command after a plan that stops'):
            _print.reset_mock()
            tidy.note = 'note: n'

            ret = cli._tidy(arguments)

            t.assertEqual(ret, 0)
            t.assertEqual(
                _print.mock_calls,
                [
                    call('files: 1'),
                    call('rulings: 1'),
                    call('case-only names: 2'),
                    call('renamed: 1'),
                    call('note: n'),
                    call('note: e'),
                    call('note: t'),
                    call('note: f'),
                    call('note: g'),
                    call('note: h'),
                    call('note: l'),
                    call('note: i'),
                    call('note: j'),
                    call('note: k'),
                    call('note: l'),
                    call(note),
                ],
            )

        with t.subTest('reports a stop'):
            _print.reset_mock()
            tidy.write.side_effect = ValueError('--out exists: out')

            ret = cli._tidy(arguments)

            t.assertEqual(ret, 1)
            _print.assert_called_once_with('tidy stopped: --out exists: out')

        with (
            t.subTest('prints the question of the tidy'),
            patch(f'{SRC}._print_question', autospec=True) as print_question,
        ):
            _print.reset_mock()
            tidy.write.side_effect = None
            tidy.question = 'question: q'

            ret = cli._tidy(arguments)

            t.assertEqual(ret, 0)
            print_question.assert_called_once_with('question: q')
            _print.assert_not_called()

        with (
            t.subTest('writes the skipped entries before a question'),
            patch(f'{SRC}._print_skipped', autospec=True) as print_skipped,
        ):
            ret = cli._tidy(arguments)

            t.assertEqual(ret, 0)
            print_skipped.assert_called_once_with(_cache.return_value)

        with t.subTest('reports a stop after the write'):
            _print.reset_mock()
            tidy.question = ''
            type(tidy).records = PropertyMock(
                side_effect=ValueError('bad cache entry')
            )

            ret = cli._tidy(arguments)

            t.assertEqual(ret, 1)
            _print.assert_called_once_with('tidy stopped: bad cache entry')

        with t.subTest('reports a stop of the default cache'):
            _print.reset_mock()
            _cache.side_effect = ValueError('no home')

            ret = cli._tidy(arguments)

            t.assertEqual(ret, 1)
            _print.assert_called_once_with('tidy stopped: no home')

        with t.subTest('picks FilmTidy for a folder of movies/'):
            _print.reset_mock()
            _cache.side_effect = None
            Tidy.reset_mock()
            arguments.folder = 'movies/x'
            arguments.titles = arguments.codes = None
            FilmTidy.return_value.question = 'question: q'

            ret = cli._tidy(arguments)

            t.assertEqual(ret, 0)
            FilmTidy.assert_called_once_with(
                'movies/x', sentinel.batch, _cache.return_value
            )
            Tidy.assert_not_called()

        with t.subTest('stops at a film with a choice of the titles'):
            _print.reset_mock()
            arguments.titles = 'held'

            ret = cli._tidy(arguments)

            t.assertEqual(ret, 1)
            _print.assert_called_once_with(
                'tidy stopped: --titles is for a show, and a film has no '
                'episode title: run tidy on movies/x again without --titles'
            )

        with t.subTest('stops at a film with a choice of the codes'):
            _print.reset_mock()
            arguments.titles, arguments.codes = None, 'all'

            ret = cli._tidy(arguments)

            t.assertEqual(ret, 1)
            _print.assert_called_once_with(
                'tidy stopped: --codes is for a show, and a film has no '
                'episode code: run tidy on movies/x again without --codes'
            )


class FolderTidyTests(TestCase):
    """Unit tests for video_library.cli._folder_tidy."""

    def test_film_folder_name(t) -> None:
        for word, titles, codes in (
            ('title', 'held', None),
            ('code', None, 'held'),
        ):
            with t.subTest(word):
                arguments = Namespace(
                    folder='movies/x\u2800\ny', batch=sentinel.batch,
                    texts=None, titles=titles, codes=codes,
                )  # fmt: skip

                with t.assertRaises(ValueError) as caught:
                    cli._folder_tidy(arguments, sentinel.cache)

                t.assertEqual(
                    str(caught.exception),
                    f'--{word}s is for a show, and a film has no episode '
                    f'{word}: run tidy on movies/x\\u2800\\ny again without '
                    f'--{word}s',
                )

    @patch(f'{SRC}.TextCopies', autospec=True)
    @patch(f'{SRC}.Tidy', autospec=True)
    def test_texts(t, Tidy: Mock, TextCopies: Mock) -> None:
        arguments = Namespace(
            folder='shows/x', batch=sentinel.batch, texts=Path('t'),
            titles=None, codes=None,
        )  # fmt: skip

        ret = cli._folder_tidy(arguments, sentinel.cache)

        t.assertEqual(ret, Tidy.return_value)
        TextCopies.assert_called_once_with(Path('t'))
        Tidy.assert_called_once_with(
            'shows/x',
            sentinel.batch,
            sentinel.cache,
            read_text=TextCopies.return_value.read,
            titles=None,
            codes='held',
        )

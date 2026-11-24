from io import StringIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch, sentinel

from media_library.cli import main

SRC = 'media_library.cli'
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


class MainTests(TestCase):
    """Unit tests for media_library.cli.main."""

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
    ) -> None:
        with t.subTest('plan writes the plan and counts its rows'):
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

        arguments = ['check', '--listing', 'l.tsv', '--plan', 'p.tsv']

        with t.subTest('check reports each problem and fails'):
            stdout.truncate(0)
            stdout.seek(0)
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
            check_plan.return_value = []
            read_text.return_value = 'a\nb\n'

            ret = main(arguments)

            t.assertEqual(ret, 0)
            t.assertEqual(stdout.getvalue(), 'check passed: 2 rows\n')

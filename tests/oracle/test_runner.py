"""Oracle tests: the runner records only a case, and keeps each drive below
its work folder."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

from tests.cli.test_cli import tree_bytes
from tests.oracle.runner import (
    _drive_table,
    _make_drive,
    drive_case_folders,
    record,
    run_drive_case,
)

SRC = 'tests.oracle.runner'


class DriveCaseFoldersTests(TestCase):
    """Oracle tests for tests.oracle.runner.drive_case_folders."""

    @patch(f'{SRC}._DRIVE_CASES', Path(__file__).with_name('missing'))
    def test_drive_case_folders(t) -> None:
        with t.assertRaises(FileNotFoundError):
            drive_case_folders()


class RunDriveCaseTests(TestCase):
    """Oracle tests for tests.oracle.runner.run_drive_case."""

    def test_run_drive_case(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        case = Path(folder.name) / 'apply' / 'case'
        case.mkdir(parents=True)
        for path in ('../film', 'in/../film', f'{folder.name}/film'):
            with t.subTest('raises ValueError for a path', path=path):
                (case / 'drive.tsv').write_text(f'd\t0\t{path}\t\n')

                with t.assertRaises(ValueError) as caught:
                    run_drive_case(case)

                t.assertEqual(
                    str(caught.exception),
                    f'case apply/case: path leaves the drive: {path}',
                )

        with t.subTest('raises ValueError for the target of a link'):
            (case / 'drive.tsv').write_text('l\t7\tlink\t"../film"\n')

            with t.assertRaises(ValueError) as caught:
                run_drive_case(case)

            t.assertEqual(
                str(caught.exception),
                'case apply/case: path leaves the drive: ../film',
            )


class DriveTableTests(TestCase):
    """Oracle tests for the drive table of tests.oracle.runner."""

    def test_drive_table(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        table = Path(folder.name) / 'drive.tsv'
        table.write_text(
            'd\t0\tin\t\n'
            'f\t6\tin/film.x\t"film x"\n'
            'l\t6\tin/link\t"film.x"\n'
            'l\t4\tnowhere\t"none"\n'
        )
        root = Path(folder.name) / 'drive'

        _make_drive(table, root)
        ret = _drive_table(root)

        t.assertEqual(ret, table.read_bytes())


class RecordTests(TestCase):
    """Oracle tests for tests.oracle.runner.record."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.case = Path(folder.name)
        t.expected = t.case / 'expected'
        t.expected.mkdir()
        (t.expected / 'old').write_bytes(b'old')

    @patch(f'{SRC}.run_case', autospec=True)
    def test_record(t, run_case: MagicMock) -> None:
        with t.subTest('refuses a folder that is no case'):
            with t.assertRaises(SystemExit) as caught:
                record(t.case)

            t.assertEqual(
                str(caught.exception),
                f'no case folder, listing.tsv is missing: {t.case}',
            )
            t.assertEqual(tree_bytes(t.expected), {'old': b'old'})
            run_case.assert_not_called()

        (t.case / 'listing.tsv').touch()
        with t.subTest('keeps the expected folder when the run fails'):
            run_case.side_effect = ValueError

            with t.assertRaises(ValueError):
                record(t.case)

            t.assertEqual(tree_bytes(t.expected), {'old': b'old'})

        with t.subTest('replaces the expected folder after the run'):
            run_case.side_effect = None
            run_case.return_value = {'run/new': b'new'}

            record(t.case)

            t.assertEqual(tree_bytes(t.expected), {'run/new': b'new'})

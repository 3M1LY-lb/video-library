from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, Mock, call, patch, sentinel

from video_library.lib import check_plan, drive_run, write_plan

SRC = 'video_library.lib'


def text_file(text: object) -> Mock:
    """Return a path double whose text is `text`."""
    path = Mock(spec=Path)
    path.read_text.return_value = text
    return path


class WritePlanTests(TestCase):
    """Unit tests for video_library.lib.write_plan."""

    library: MagicMock
    plan_folder: MagicMock

    def setUp(t) -> None:
        targets = (
            'Library', 'Listing', 'Catalog', 'StreamTable', 'DamageRecord',
            'Crc32Table', 'TextCopies', 'PlanFolder', 'plan_table',
            'plan_text', 'rulings_text', 'disagreements_text',
        )  # fmt: skip
        for target in targets:
            patcher = patch(f'{SRC}.{target}', autospec=True)
            setattr(t, target, patcher.start())
            t.addCleanup(patcher.stop)

    def test_write_plan(t) -> None:
        library = t.Library.return_value
        library.rows = sentinel.rows
        library.rulings = sentinel.rulings
        library.ruled = sentinel.ruled
        library.disagreements = sentinel.disagreements
        library.overrides = sentinel.overrides
        library.created = sentinel.created

        ret = write_plan(
            listing=text_file(sentinel.listing_text),
            streams=text_file(sentinel.streams_text),
            damage=text_file(sentinel.damage_text),
            crc32=text_file(sentinel.crc32_text),
            texts=sentinel.texts,
            catalog=text_file(sentinel.catalog_text),
            verified_on='2001-02-03',
            out=sentinel.out,
        )

        t.assertIs(ret, library)
        t.Library.assert_called_once_with(
            t.Listing.return_value,
            t.Catalog.return_value,
            t.StreamTable.return_value,
            t.DamageRecord.return_value,
            t.Crc32Table.return_value,
            t.TextCopies.return_value.read,
            '2001-02-03',
        )
        t.Listing.assert_called_once_with(sentinel.listing_text)
        t.TextCopies.assert_called_once_with(sentinel.texts)
        t.PlanFolder.assert_called_once_with(sentinel.out)
        t.PlanFolder.return_value.write.assert_called_once_with(
            {
                'plan.tsv': t.plan_table.return_value,
                'PLAN.txt': t.plan_text.return_value,
                'RULINGS.txt': t.rulings_text.return_value,
                'DISAGREEMENTS.txt': t.disagreements_text.return_value,
            },
            preview=sentinel.created,
        )
        t.rulings_text.assert_called_once_with(
            sentinel.rulings, sentinel.ruled
        )
        t.assertEqual(
            t.disagreements_text.mock_calls,
            [call(sentinel.disagreements, sentinel.overrides)],
        )


class CheckPlanTests(TestCase):
    """Unit tests for video_library.lib.check_plan."""

    @patch(f'{SRC}.Listing', autospec=True)
    @patch(f'{SRC}.PlanCheck', autospec=True)
    def test_check_plan(t, plan_check: Mock, listing: Mock) -> None:
        plan_check.return_value.problems = sentinel.problems

        ret = check_plan(
            text_file(sentinel.listing_text), text_file(sentinel.table)
        )

        t.assertIs(ret, sentinel.problems)
        listing.assert_called_once_with(sentinel.listing_text)
        plan_check.assert_called_once_with(
            listing.return_value, sentinel.table
        )


class DriveRunTests(TestCase):
    """Unit tests for video_library.lib.drive_run."""

    @patch(f'{SRC}.rows_of', autospec=True)
    @patch(f'{SRC}.Listing', autospec=True)
    @patch(f'{SRC}.DriveRun', autospec=True)
    def test_drive_run(t, run: Mock, listing: Mock, rows_of: Mock) -> None:
        listing.return_value.files = [Mock(spec=['path', 'size'], path='a',
                                           size=3)]  # fmt: skip

        plan = text_file(sentinel.table)
        plan.parent = Path('plans')

        ret = drive_run(
            text_file(sentinel.listing_text),
            plan,
            sentinel.root,
            sentinel.journal,
            scope='shows/x',
        )

        t.assertIs(ret, run.return_value)
        rows_of.assert_called_once_with(sentinel.table)
        run.assert_called_once_with(
            sentinel.root,
            rows_of.return_value,
            {'a': 3},
            Path('plans/preview'),
            sentinel.journal,
            scope='shows/x',
        )

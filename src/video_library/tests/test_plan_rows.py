from unittest import TestCase

from video_library.plan_rows import (
    PlanRows,
    Row,
    row_rule,
    table_rows,
    well_formed,
)


class PlanRowsTests(TestCase):
    """Unit tests for video_library.plan_rows.PlanRows."""

    def setUp(t) -> None:
        t.plan_rows = PlanRows([])

    def test_library_rows(t) -> None:
        moved = Row('move', 'a.mkv', 'folder/a.mkv', '')
        created = Row('create', '', 'folder/INFO.yaml', 'case')
        t.plan_rows._rows = [
            moved,
            created,
            Row('move', 'b.mkv', '_removed/b.mkv', ''),
            Row('remove', 'c.mkv', '_removed/c.mkv', ''),
            Row('keep', 'folder/d.mkv', 'folder/d.mkv', ''),
        ]

        ret = t.plan_rows.library_rows

        t.assertEqual(ret, [moved, created])

    def test_paths(t) -> None:
        t.plan_rows._rows = [
            Row('move', 'a.mkv', 'folder/a.mkv', ''),
            Row('delete', 'b.mkv', '', ''),
            Row('move', 'c.mkv', 'folder/c.mkv', 'case'),
            Row('remove', 'd.mkv', '_removed/d.mkv', 'case'),
            Row('delete', 'e.mkv', '', 'case'),
        ]

        ret = t.plan_rows.paths

        t.assertEqual(ret, ['a.mkv', 'b.mkv', 'folder/a.mkv', ''])

    def test_library_paths(t) -> None:
        t.plan_rows._rows = [
            Row('move', 'a.mkv', 'folder/a.mkv', ''),
            Row('move', 'b.mkv', 'folder/b.mkv', 'case'),
            Row('keep', 'folder/c.mkv', 'folder/c.mkv', ''),
        ]

        ret = t.plan_rows.library_paths

        t.assertEqual(ret, ['folder/a.mkv', 'folder/b.mkv'])

    def test_settled(t) -> None:
        t.plan_rows._rows = [
            Row('move', 'a.mkv', 'folder/a.mkv', ''),
            Row('create', '', 'folder/INFO.yaml', ''),
            Row('move', 'b.mkv', 'folder/b.mkv', 'case'),
            Row('create', '', 'other/INFO.yaml', 'case'),
            Row('remove', 'c.nfo', '_removed/c.nfo', ''),
            Row('keep', 'folder/d.mkv', 'folder/d.mkv', ''),
        ]

        ret = t.plan_rows.settled

        t.assertEqual(ret, ['folder/a.mkv', 'folder/INFO.yaml'])

    def test_held(t) -> None:
        t.plan_rows._rows = [
            Row('move', 'shows/x/a.mkv', 'shows/x/x.s01e001.mkv', 'case'),
            Row('create', '', 'shows/x/INFO.yaml', 'case'),
            Row('move', 'b.mkv', 'shows/x/x.s01e002.mkv', ''),
            Row('move', 'c.mkv', '_removed/c.mkv', 'case'),
            Row('keep', 'shows/x/d.mkv', 'shows/x/d.mkv', 'case'),
        ]

        ret = t.plan_rows.held

        t.assertEqual(ret, ['shows/x/a.mkv', ''])

    def test_open_rows(t) -> None:
        moved = Row('move', 'a.mkv', 'folder/a.mkv', 'case')
        deleted = Row('delete', 'b.mkv', '', 'case')
        t.plan_rows._rows = [
            moved,
            deleted,
            Row('remove', 'c.mkv', '_removed/c.mkv', ''),
        ]

        ret = t.plan_rows.open_rows

        t.assertEqual(ret, [moved, deleted])

    def test_kept(t) -> None:
        t.plan_rows._rows = [
            Row('move', 'a.mkv', 'folder/a.mkv', ''),
            Row('keep', 'folder/b.mkv', 'folder/b.mkv', ''),
            Row('delete', 'c.mkv', '', ''),
        ]

        ret = t.plan_rows.kept

        t.assertEqual(ret, ['folder/b.mkv'])


class TableRowsTests(TestCase):
    """Unit tests for video_library.plan_rows.table_rows."""

    def test_leaves_out_a_line_without_four_fields(t) -> None:
        ret = table_rows(['keep\ta\ta\t', 'move\tb\tc', ''])
        t.assertEqual(ret, [Row('keep', 'a', 'a', '')])


class RowRuleTests(TestCase):
    """Unit tests for video_library.plan_rows.row_rule."""

    def test_names_the_paths_of_the_action(t) -> None:
        ret = row_rule('delete')
        t.assertEqual(ret, 'delete takes an old path and no new path')

    def test_names_the_actions_for_an_unknown_action(t) -> None:
        ret = row_rule('copy')

        t.assertEqual(
            ret,
            'the action is one of move, remove, delete, rmdir, create, keep',
        )


class WellFormedTests(TestCase):
    """Unit tests for video_library.plan_rows.well_formed."""

    def test_takes_the_paths_of_the_action(t) -> None:
        for action, old, new in (
            ('move', 'a', 'b'),
            ('remove', 'a', 'b'),
            ('delete', 'a', ''),
            ('rmdir', 'a', ''),
            ('create', '', 'b'),
            ('keep', 'a', 'a'),
        ):
            with t.subTest(action):
                ret = well_formed(Row(action, old, new, ''))
                t.assertIs(ret, True)

    def test_refuses_other_paths(t) -> None:
        for action, old, new in (
            ('move', 'a', ''),
            ('remove', '', 'b'),
            ('delete', 'a', 'b'),
            ('rmdir', '', ''),
            ('create', 'a', 'b'),
            ('keep', 'a', 'b'),
            ('copy', 'a', 'b'),
        ):
            with t.subTest(action):
                ret = well_formed(Row(action, old, new, ''))
                t.assertIs(ret, False)

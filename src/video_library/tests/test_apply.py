from pathlib import Path
from unittest import TestCase

from video_library import apply
from video_library.apply import Row

REMOVE = Row('remove', 'shows/x/a.mkv', '_removed/shows/x/a.mkv', '')
FILL = Row('move', 'New/a.mkv', 'shows/x/a.mkv', '')
KEEP = Row('keep', 'shows/x/k.mkv', 'shows/x/k.mkv', '')
OTHER_KEEP = Row('keep', 'Old/k.mkv', 'Old/k.mkv', '')


class DriveRunTests(TestCase):
    """Unit tests for video_library.apply.DriveRun."""

    def setUp(t) -> None:
        t.drive_run = apply.DriveRun(
            Path('root'),
            [],
            {},
            Path('preview'),
            Path('journal'),
            # Default: scope='',
        )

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

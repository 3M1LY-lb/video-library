from unittest import TestCase

from media_library import apply
from media_library.apply import Row

REMOVE = Row('remove', 'shows/x/a.mkv', '_removed/shows/x/a.mkv', '')
FILL = Row('move', 'New/a.mkv', 'shows/x/a.mkv', '')


class EmptiersInTests(TestCase):
    """Unit tests for media_library.apply._emptiers_in."""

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

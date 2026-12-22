"""Property of `undo` after `apply` on the drawn inputs of
`held_show_inputs`."""

from unittest import TestCase
from unittest.mock import patch

from hypothesis import given
from hypothesis import strategies as st

from tests.cli.test_cli import tree_bytes
from tests.e2e.test_examples import tree
from tests.integration.test_apply import PowerCut, entry_line, stop_before
from tests.property.strategies import Show, held_show_inputs, plan_options
from tests.property.tool import call, work_folder
from video_library.journal import Journal


class UndoTests(TestCase):
    """Property tests for video_library.cli.main, command `undo`."""

    @given(held_show_inputs(), st.data())
    def test_undo(t, show: Show, data: st.DataObject) -> None:
        """`undo --real` gives back each file and folder of the drive, byte
        for byte, after `apply --real` of the plan of `plan`, and after a
        run of it that stops at a drawn step of each kind."""
        with work_folder() as work:
            show.write(work)
            library = work / 'library'
            journal = work / 'journal'
            start = (tree(library), tree_bytes(library))
            drive = (
                '--listing', str(work / 'listing.tsv'),
                '--plan', str(work / 'out' / 'plan.tsv'),
                '--root', str(library), '--journal', str(journal),
            )  # fmt: skip
            catalog = ('--catalog', str(work / 'catalog.toml'))

            planned = call('plan', *plan_options(work))
            applied = call('apply', *drive, *catalog, '--real')
            entries = Journal(journal).entries
            undone = call('undo', *drive, '--real')

            ret = (tree(library), tree_bytes(library))
            for outcome in (planned, applied, undone):
                t.assertEqual(outcome.code, 0, outcome)
            t.assertEqual(ret, start)

            # 1 cycle per kind of step, so that each example stops a run at
            # each kind that the plan holds.
            for action in sorted({entry.row.action for entry in entries}):
                journal.unlink(missing_ok=True)
                entry = data.draw(
                    st.sampled_from(
                        [each for each in entries if each.row.action == action]
                    ),
                    'stops before',
                )
                stand_in = stop_before(entry.state, entry.row)
                with (
                    patch.object(
                        Journal, 'record', autospec=True, side_effect=stand_in
                    ),
                    t.assertRaises(PowerCut),
                ):
                    call('apply', *drive, *catalog, '--real')
                if data.draw(st.booleans(), 'writes the entry'):
                    with journal.open('a') as lines:
                        lines.write(entry_line(entry.state, entry.row))
                undone = call('undo', *drive, '--real')

                ret = (tree(library), tree_bytes(library))
                t.assertEqual(undone.code, 0, undone)
                t.assertEqual(ret, start)

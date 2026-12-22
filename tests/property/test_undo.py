"""Property of `undo` after `apply` on the drawn inputs of
`held_show_inputs`."""

from unittest import TestCase

from hypothesis import given

from tests.cli.test_cli import tree_bytes
from tests.e2e.test_examples import tree
from tests.property.strategies import Show, held_show_inputs, plan_options
from tests.property.tool import call, work_folder


class UndoTests(TestCase):
    """Property tests for video_library.cli.main, command `undo`."""

    @given(held_show_inputs())
    def test_undo(t, show: Show) -> None:
        """`undo --real` after `apply --real` of the plan of `plan` gives
        back each file and folder of the drive, byte for byte."""
        with work_folder() as work:
            show.write(work)
            library = work / 'library'
            start = (tree(library), tree_bytes(library))
            drive = (
                '--listing', str(work / 'listing.tsv'),
                '--plan', str(work / 'out' / 'plan.tsv'),
                '--root', str(library), '--journal', str(work / 'journal'),
            )  # fmt: skip
            catalog = ('--catalog', str(work / 'catalog.toml'))

            planned = call('plan', *plan_options(work))
            applied = call('apply', *drive, *catalog, '--real')
            undone = call('undo', *drive, '--real')

            ret = (tree(library), tree_bytes(library))
        for outcome in (planned, applied, undone):
            t.assertEqual(outcome.code, 0, outcome)
        t.assertEqual(ret, start)

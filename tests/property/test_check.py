"""Property of `check` on the plans of the drawn inputs of
`arrival_inputs`."""

from unittest import TestCase

from hypothesis import given

from tests.property.strategies import Show, arrival_inputs, plan_options
from tests.property.tool import call, work_folder


class CheckTests(TestCase):
    """Property tests for video_library.cli.main, command `check`."""

    @given(arrival_inputs())
    def test_arrivals(t, show: Show) -> None:
        """`check` passes each plan that `plan` writes for the episodes that
        `arrival_inputs` draws, which arrive for a show that the library
        does not hold.

        The bound: when the library keeps files, `check` can refuse a plan
        that `plan` writes, such as for a kept name out of form, so the
        property draws no kept file. The property catches a false refusal
        of `check`, not a false pass."""
        with work_folder() as work:
            show.write(work)
            check = (
                '--listing', str(work / 'listing.tsv'),
                '--plan', str(work / 'out' / 'plan.tsv'),
                '--catalog', str(work / 'catalog.toml'),
            )  # fmt: skip

            planned = call('plan', *plan_options(work))
            ret = call('check', *check)

        t.assertEqual(planned.code, 0, planned.stdout)
        t.assertEqual(ret.code, 0, ret.stdout)

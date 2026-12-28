"""Property of `plan` and `check` on the drawn film copies of
`film_copies`."""

from unittest import TestCase

from hypothesis import given

from tests.property.strategies import FilmCopies, film_copies, plan_options
from tests.property.tool import call, work_folder


class FilmLabelTests(TestCase):
    """Property tests for video_library.cli.main, commands `plan` and
    `check`."""

    @given(film_copies())
    def test_film_copies(t, copies: FilmCopies) -> None:
        """`plan` stops at a pair of film copies, or `check` passes the plan
        that `plan` writes."""
        with work_folder() as work:
            copies.write(work)
            check = (
                '--listing', str(work / 'listing.tsv'),
                '--plan', str(work / 'out' / 'plan.tsv'),
                '--catalog', str(work / 'catalog.toml'),
            )  # fmt: skip

            planned = call('plan', *plan_options(work))
            ret = call('check', *check) if planned.code == 0 else planned

        if planned.code:
            t.assertRegex(planned.stdout, '^plan stopped: film copy whose ')
        else:
            t.assertEqual(ret.code, 0, ret.stdout)

"""Properties of `check` on the plans of the drawn inputs of
`arrival_inputs` and `film_parts`."""

from pathlib import Path
from unittest import TestCase

from hypothesis import given

from tests.property.strategies import (
    FilmParts,
    Show,
    arrival_inputs,
    film_parts,
    plan_options,
)
from tests.property.tool import Outcome, call, work_folder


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

    @given(film_parts())
    def test_film_parts(t, film: FilmParts) -> None:
        """`check` passes the plan that `plan` writes for the parts 1 to n of
        a film, and refuses the plan and the listing without 1 part, with 1
        problem.

        The bound: 3 or more parts without the last part are the parts 1 to
        n - 1, a whole film for `check`, so the property does not leave out
        the last part there."""
        with work_folder() as work:
            film.write(work)
            planned = call('plan', *plan_options(work))
            whole = _checked(work)
            table = work / 'out' / 'plan.tsv'
            rows, files = _lines(table), _lines(work / 'listing.tsv')
            refused = []
            for part in range(1, max(film.count, 3)):
                name = film.old_path(part)
                table.write_text(_without(rows, name))
                (work / 'listing.tsv').write_text(_without(files, name))
                refused.append(_checked(work))

        t.assertEqual(planned.code, 0, planned.stdout)
        t.assertEqual(whole.code, 0, whole.stdout)
        for ret in refused:
            t.assertEqual(ret.code, 1, ret.stdout)
            t.assertRegex(ret.stdout, r'parts? of a film.*\n.*: 1 problem\n')


def _checked(work: Path) -> Outcome:
    """Return the outcome of `check` on the plan table in `work`."""
    return call(
        'check',
        '--listing', str(work / 'listing.tsv'),
        '--plan', str(work / 'out' / 'plan.tsv'),
    )  # fmt: skip


def _lines(path: Path) -> list[str]:
    """Return the lines of the file at `path`, each with its line feed."""
    return path.read_text().splitlines(keepends=True)


def _without(lines: list[str], name: str) -> str:
    """Return the text of the `lines` that do not hold `name`."""
    return ''.join(line for line in lines if name not in line)

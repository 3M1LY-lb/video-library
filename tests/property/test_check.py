"""Properties of `check` on the plans of the drawn inputs of
`arrival_inputs`, `film_parts` and `episode_parts`."""

from pathlib import Path
from unittest import TestCase

from hypothesis import given

from tests.property.strategies import (
    Parts,
    Show,
    arrival_inputs,
    episode_parts,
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
    def test_film_parts(t, film: Parts) -> None:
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
            refused = _refusals(work, film)

        t.assertEqual(planned.code, 0, planned.stdout)
        t.assertEqual(whole.code, 0, whole.stdout)
        for ret in refused:
            t.assertEqual(ret.code, 1, ret.stdout)
            t.assertRegex(ret.stdout, r'parts? of a film.*\n.*: 1 problem\n')

    @given(episode_parts())
    def test_episode_parts(t, episode: Parts) -> None:
        """`check` passes the plan that `plan` writes for the parts 1 to n of
        an episode. It refuses the plan and the listing without 1 part, with
        1 problem, and with a whole file of the episode. The bound of
        `test_film_parts` holds here too."""
        beside = 'shows/show.x/show.x.s01e01.whole.avi'
        with work_folder() as work:
            episode.write(work)
            planned = call('plan', *plan_options(work))
            whole = _checked(work)
            refused = _refusals(work, episode)
            for name, line in (
                ('out/plan.tsv', f'keep\t{beside}\t{beside}\t\n'),
                ('listing.tsv', f'f\t9\t{beside}\n'),
            ):
                with (work / name).open('a') as table:
                    table.write(line)
            mixed = _checked(work)

        t.assertEqual(planned.code, 0, planned.stdout)
        t.assertEqual(whole.code, 0, whole.stdout)
        for ret in refused:
            t.assertEqual(ret.code, 1, ret.stdout)
            t.assertRegex(
                ret.stdout, r'parts? of an episode.*\n.*: 1 problem\n'
            )
        t.assertEqual(mixed.code, 1, mixed.stdout)
        t.assertIn('part of an episode beside a file', mixed.stdout)


def _refusals(work: Path, parts: Parts) -> list[Outcome]:
    """Return the outcome of `check` on the plan table and the listing in
    `work` without each part before the last, and for 2 parts also without
    the last one. The 2 files are whole again afterwards."""
    paths = (work / 'out' / 'plan.tsv', work / 'listing.tsv')
    texts = [_lines(path) for path in paths]
    refused = []
    for part in range(1, max(parts.count, 3)):
        for path, lines in zip(paths, texts, strict=True):
            path.write_text(_without(lines, parts.old_path(part)))
        refused.append(_checked(work))
    for path, lines in zip(paths, texts, strict=True):
        path.write_text(''.join(lines))
    return refused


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

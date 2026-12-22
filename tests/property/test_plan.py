"""Properties of `plan` on the drawn inputs of `held_show_inputs`."""

from pathlib import Path
from unittest import TestCase

from hypothesis import given

from tests.cli.test_cli import tree_bytes
from tests.property.strategies import Show, held_show_inputs, plan_options
from tests.property.tool import Outcome, call, work_folder


class PlanTests(TestCase):
    """Property tests for video_library.cli.main, command `plan`."""

    @given(held_show_inputs())
    def test_rows(t, show: Show) -> None:
        """`plan` writes a plan, and each new path and each old path of its
        table stands in 1 row at most."""
        with work_folder() as work:
            show.write(work)

            ret = call('plan', *plan_options(work))

            # The table exists only when `plan` passes, so the read
            # follows the first assertion.
            t.assertEqual(ret.code, 0, ret.stdout)
            table = (work / 'out' / 'plan.tsv').read_text()
        rows = [line.split('\t') for line in table.splitlines()]
        old_paths = [row[1] for row in rows if row[1]]
        new_paths = [row[2] for row in rows if row[2]]
        t.assertCountEqual(set(old_paths), old_paths)
        t.assertCountEqual(set(new_paths), new_paths)

    @given(held_show_inputs())
    def test_outputs(t, show: Show) -> None:
        """2 runs of `plan` on 1 input print the same lines and write the
        same files. Both runs share 1 process, so the property does not
        cover an order that the hash seed of a process sets."""
        with work_folder() as work:
            show.write(work)

            first = call('plan', *plan_options(work, 'out1'))
            second = call('plan', *plan_options(work, 'out2'))

            ret = outputs(work / 'out1', first)
            expected = outputs(work / 'out2', second)
        t.assertEqual(ret, expected)


def outputs(out: Path, outcome: Outcome) -> dict[str, bytes]:
    """Return the outcome of a run of `plan` and each file that it wrote
    into `out`, by name, with `<out>` in place of each path of `out`."""
    folder = str(out).encode()
    files = {
        'code': str(outcome.code).encode(),
        'stdout': outcome.stdout.encode(),
        'stderr': outcome.stderr.encode(),
        **tree_bytes(out),
    }
    return {
        name: data.replace(folder, b'<out>') for name, data in files.items()
    }

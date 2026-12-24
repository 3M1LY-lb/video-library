"""Run the oracle cases of `plan` and `check`, and record their outputs.

From the repository root, `PYTHONPATH=src python3 -m tests.oracle.runner`
records the outputs of each case in its `expected` folder. Case names after
the module name limit the record to those cases.
"""

import sys
from collections.abc import Sequence
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from shutil import copytree, ignore_patterns, rmtree
from tempfile import TemporaryDirectory

from tests.cli.test_cli import tree_bytes
from tests.integration.text_copies import list_copies
from video_library.cli import main

_CASES = Path(__file__).resolve().parent / 'cases'
_CASE_ONLY = ignore_patterns('expected', 'fact.txt')
_PLAN_INPUTS = {
    '--listing': 'listing.tsv',
    '--streams': 'streams.tsv',
    '--damage': 'damage.tsv',
    '--crc32': 'crc32.tsv',
    '--texts': 'texts',
    '--catalog': 'catalog.toml',
}
_VERIFIED_ON = '2001-02-03'
_WORK = b'<work>'


def case_folders(names: Sequence[str] = ()) -> list[Path]:
    """Return the folder of each named case, or of each case in name order
    when `names` is empty."""
    folders = [_CASES / name for name in names]
    return folders or sorted(_CASES.iterdir())


def expected_outputs(case: Path) -> dict[str, bytes]:
    """Return the recorded outputs of `case`, by name."""
    return tree_bytes(case / 'expected')


def run_case(case: Path) -> dict[str, bytes]:
    """Run `case` in a new work folder and return its outputs by name, with
    each path of the work folder replaced by `<work>`."""
    with TemporaryDirectory() as temp:
        work = Path(temp).resolve()
        copytree(case, work, ignore=_CASE_ONLY, dirs_exist_ok=True)
        streams = work / 'streams.tsv'
        if streams.exists():
            streams.chmod(0o600)
        (work / 'texts').mkdir(exist_ok=True)
        if not (work / 'plan.tsv').exists():
            list_copies(work / 'listing.tsv', work / 'texts')
        outputs = _outputs(work)
    folder = str(work).encode()
    return {
        name: data.replace(folder, _WORK) for name, data in outputs.items()
    }


def _outputs(work: Path) -> dict[str, bytes]:
    """Run `check` on the plan file of the case, or `plan` and then `check`
    on the plan that it writes, and return their outputs by name."""
    given = work / 'plan.tsv'
    if given.exists():
        return _command('check', *_check_options(work, given))
    outputs = _command('plan', *_plan_options(work))
    for name, data in tree_bytes(work / 'out').items():
        outputs[f'out/{name}'] = data
    written = work / 'out' / 'plan.tsv'
    if written.exists():
        outputs |= _command('check', *_check_options(work, written))
    return outputs


def _command(name: str, *options: str) -> dict[str, bytes]:
    """Run the command `name` in this process, and return its exit code and
    each output stream that is not empty, by name."""
    stdout, stderr = StringIO(), StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = main([name, *options])
    streams = {
        'exit': f'{code}\n',
        'stdout': stdout.getvalue(),
        'stderr': stderr.getvalue(),
    }
    return {
        f'{name}.{stream}': text.encode()
        for stream, text in streams.items()
            if text
    }  # fmt: skip


def _check_options(work: Path, table: Path) -> list[str]:
    """Return the options of `check` for `table`, with the catalog of the
    case when it holds one."""
    options = ['--listing', str(work / 'listing.tsv'), '--plan', str(table)]
    catalog = work / 'catalog.toml'
    if catalog.exists():
        options += ['--catalog', str(catalog)]
    return options


def _plan_options(work: Path) -> list[str]:
    """Return the options of `plan` for the inputs in `work`."""
    options = ['--verified-on', _VERIFIED_ON, '--out', str(work / 'out')]
    for option, name in _PLAN_INPUTS.items():
        options += [option, str(work / name)]
    return options


def record(case: Path) -> None:
    """Replace the `expected` folder of `case` with the outputs of a run
    of `case`."""
    expected = case / 'expected'
    rmtree(expected, ignore_errors=True)
    for name, data in run_case(case).items():
        path = expected / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


if __name__ == '__main__':
    for folder in case_folders(sys.argv[1:]):
        record(folder)

"""Run and record the cases of the oracle suite.

From the repository root, `PYTHONPATH=src python3 -m tests.oracle.runner`
records the outputs of each case in its `expected` folder. Case folders after
the module name limit the record to those cases.
"""

import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import redirect_stderr, redirect_stdout
from functools import partial
from io import StringIO
from json import dumps, loads
from pathlib import Path
from shutil import copytree, ignore_patterns, rmtree
from tempfile import TemporaryDirectory

from tests.cli.test_cli import tree_bytes
from tests.integration.text_copies import list_copies
from video_library.cli import main

_CASES = Path(__file__).resolve().parent / 'cases'
_DRIVE_CASES = _CASES.with_name('drive-cases')
_CASE_ONLY = ignore_patterns('expected', 'fact.txt')
_PLAN_INPUTS = {
    '--listing': 'listing.tsv',
    '--streams': 'streams.tsv',
    '--damage': 'damage.tsv',
    '--crc32': 'crc32.tsv',
    '--texts': 'texts',
    '--catalog': 'catalog.toml',
}
_DRIVE_INPUTS = {
    '--listing': 'listing.tsv',
    '--plan': 'plan.tsv',
    '--root': 'drive',
    '--journal': 'journal.tsv',
}
_ONE_RUN = {'run': ()}
_DRY_AND_REAL = {'dry': (), 'real': ('--real',)}
_VERIFIED_ON = '2001-02-03'
_WORK = b'<work>'


def case_folders() -> list[Path]:
    """Return the folder of each case of `plan` and `check`, in name
    order."""
    return sorted(_CASES.iterdir())


def drive_case_folders() -> list[Path]:
    """Return the folder of each case of a drive command, in the order of
    the command and the name."""
    return [
        case
        for command in sorted(_DRIVE_CASES.iterdir())
        for case in sorted(command.iterdir())
    ]


def expected_outputs(case: Path) -> dict[str, bytes]:
    """Return the recorded outputs of `case`, by name."""
    return tree_bytes(case / 'expected')


def run_case(case: Path) -> dict[str, bytes]:
    """Run `case` of `plan` and `check`, and return its outputs by name."""
    return _in_work_folder(case, _outputs)


def run_drive_case(case: Path) -> dict[str, bytes]:
    """Run the drive command that the parent folder of `case` names, and
    return its outputs by name.

    A command with a dry run runs dry and real, each in a new work folder.

    Raises
    ------
    ValueError
        A path or the target of a link of the drive table is absolute or
        holds a `..` part.
    """
    command = case.parent.name
    for kind, path, content in _drive_rows(case / 'drive.tsv'):
        for name in (path, loads(content)) if kind == 'l' else (path,):
            if name.startswith('/') or '..' in name.split('/'):
                raise ValueError(
                    f'case {command}/{case.name}: path leaves the drive: '
                    f'{name}'
                )
    runs = _ONE_RUN if command == 'verify' else _DRY_AND_REAL
    outputs = {}
    for run, flags in runs.items():
        drive_outputs = partial(_drive_outputs, command, flags)
        for name, data in _in_work_folder(case, drive_outputs).items():
            outputs[f'{run}/{name}'] = data
    return outputs


def _in_work_folder(
    case: Path, run: Callable[[Path], dict[str, bytes]]
) -> dict[str, bytes]:
    """Call `run` on a copy of `case` in a new work folder and return its
    outputs, with each path of the work folder replaced by `<work>`."""
    with TemporaryDirectory() as temp:
        work = Path(temp).resolve()
        copytree(case, work, ignore=_CASE_ONLY, dirs_exist_ok=True)
        outputs = run(work)
    folder = str(work).encode()
    return {
        name: data.replace(folder, _WORK) for name, data in outputs.items()
    }


def _outputs(work: Path) -> dict[str, bytes]:
    """Run `check` on the plan file of the case, or `plan` and then `check`
    on the plan that it writes, and return their outputs by name."""
    for name in ('streams.tsv', 'crc32.tsv'):
        table = work / name
        if table.exists():
            table.chmod(0o600)
    texts = work / 'texts'
    texts.mkdir(exist_ok=True)
    given = work / 'plan.tsv'
    if given.exists():
        return _command('check', *_check_options(work, given))
    list_copies(work / 'listing.tsv', texts)
    outputs = _command('plan', *_plan_options(work))
    for name, data in tree_bytes(work / 'out').items():
        outputs[f'out/{name}'] = data
    written = work / 'out' / 'plan.tsv'
    if written.exists():
        outputs |= _command('check', *_check_options(work, written))
    return outputs


def _drive_outputs(
    command: str, flags: Sequence[str], work: Path
) -> dict[str, bytes]:
    """Run a drive command on the drive of the case, and return its outputs,
    the journal and the table of the drive after the run, by name."""
    root = work / 'drive'
    _make_drive(work / 'drive.tsv', root)
    options = [
        f'{option}={work / name}' for option, name in _DRIVE_INPUTS.items()
    ]
    outputs = _command(command, *options, *flags)
    outputs['drive.tsv'] = _drive_table(root)
    journal = work / 'journal.tsv'
    if journal.exists():
        outputs['journal.tsv'] = journal.read_bytes()
    return outputs


def _make_drive(table: Path, root: Path) -> None:
    """Make the folder `root` with each folder, file and link of a drive
    table."""
    root.mkdir()
    for kind, path, content in _drive_rows(table):
        if kind == 'd':
            (root / path).mkdir()
        elif kind == 'l':
            (root / path).symlink_to(loads(content))
        else:
            (root / path).write_text(loads(content))


def _drive_rows(table: Path) -> Iterator[tuple[str, str, str]]:
    """Give the kind, the path and the content of each line of a drive
    table."""
    for line in table.read_text().splitlines():
        kind, _, path, content = line.split('\t')
        yield kind, path, content


def _drive_table(root: Path) -> bytes:
    """Return the drive table of `root`: one line per path below it."""
    paths = sorted(root.rglob('*'))
    return ''.join(_drive_line(root, path) for path in paths).encode()


def _drive_line(root: Path, path: Path) -> str:
    """Return the kind, the size, the path and the content of a path below
    `root`, separated by tabs. The content is a JSON string, the target for a
    link, or nothing for a folder."""
    name = path.relative_to(root)
    if path.is_symlink():
        target = str(path.readlink())
        return f'l\t{len(target)}\t{name}\t{dumps(target)}\n'
    if path.is_dir():
        return f'd\t0\t{name}\t\n'
    data = path.read_bytes()
    return f'f\t{len(data)}\t{name}\t{dumps(data.decode())}\n'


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
    """Return the options of `check` for `table`, with the catalog and the
    save file of the library of the case when it holds them."""
    options = ['--listing', str(work / 'listing.tsv'), '--plan', str(table)]
    catalog = work / 'catalog.toml'
    if catalog.exists():
        options += ['--catalog', str(catalog)]
    library = work / 'library.json'
    if library.exists():
        options += ['--library', str(library)]
    return options


def _plan_options(work: Path) -> list[str]:
    """Return the options of `plan` for the inputs in `work`."""
    options = ['--verified-on', _VERIFIED_ON, '--out', str(work / 'out')]
    for option, name in _PLAN_INPUTS.items():
        options += [option, str(work / name)]
    return options


def record(case: Path) -> None:
    """Replace the `expected` folder of `case` with the outputs of a run
    of `case`. A run that fails keeps the folder.

    Raises
    ------
    SystemExit
        `case` does not hold the listing that each case holds.
    """
    if not (case / 'listing.tsv').is_file():
        raise SystemExit(f'no case folder, listing.tsv is missing: {case}')
    run = run_drive_case if _DRIVE_CASES in case.parents else run_case
    outputs = run(case)
    expected = case / 'expected'
    rmtree(expected, ignore_errors=True)
    for name, data in outputs.items():
        path = expected / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


if __name__ == '__main__':
    named = [Path(argument).resolve() for argument in sys.argv[1:]]
    for folder in named or [*case_folders(), *drive_case_folders()]:
        record(folder)

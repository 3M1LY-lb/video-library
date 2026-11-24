"""The command line: `media-library plan` and `media-library check`."""

from argparse import ArgumentParser, Namespace
from collections import Counter
from pathlib import Path

from media_library.lib import check_plan, write_plan

PLAN_INPUTS = ('listing', 'streams', 'damage', 'crc32', 'texts', 'catalog')

__all__ = ['Path', 'check_plan', 'main', 'write_plan']


def main(argv: list[str]) -> int:
    """Run one command and return its exit code.

    Parameters
    ----------
    argv
        The command-line arguments after the program name.

    Returns
    -------
    int
        0 on success, 1 when the check finds a problem.
    """
    arguments = _parser().parse_args(argv)
    if arguments.command == 'plan':
        return _plan(arguments)
    return _check(arguments)


def _parser() -> ArgumentParser:
    """Return the parser of the two commands."""
    parser = ArgumentParser(prog='media-library')
    commands = parser.add_subparsers(dest='command', required=True)
    plan = commands.add_parser('plan', help='write a rename plan')
    for name in PLAN_INPUTS:
        plan.add_argument(f'--{name}', type=Path, required=True)
    plan.add_argument('--verified-on', required=True)
    plan.add_argument('--out', type=Path, required=True)
    check = commands.add_parser('check', help='check a plan table')
    check.add_argument('--listing', type=Path, required=True)
    check.add_argument('--plan', type=Path, required=True)
    return parser


def _plan(arguments: Namespace) -> int:
    """Write the plan and print its counts."""
    inputs = {name: getattr(arguments, name) for name in PLAN_INPUTS}
    library = write_plan(
        **inputs, verified_on=arguments.verified_on, out=arguments.out
    )
    counts = Counter(row.action for row in library.rows)
    print(f'plan written to {arguments.out}')
    print(f'rows: {len(library.rows)}')
    for action, count in counts.items():
        print(f'{action}: {count}')
    print(f'rulings: {len(library.rulings)}')
    return 0


def _check(arguments: Namespace) -> int:
    """Check the plan table and print each problem."""
    problems = check_plan(arguments.listing, arguments.plan)
    for problem in problems:
        print(problem)
    if problems:
        print(f'check failed: {len(problems)} problems')
        return 1
    rows = arguments.plan.read_text(encoding='utf-8').splitlines()
    print(f'check passed: {len(rows)} rows')
    return 0

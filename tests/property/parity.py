"""The parity harness of the carry of old INFO.yaml values.

`parity` runs `plan` 2 times on 1 drawn input, in 1 process: with the
reference `Library`, then with the candidate `Library`. The reference is
the `Library` of `library.py` at the commit `REFERENCE`, which
`reference_library` reads from git and loads beside the live package, with
the `placement.py` of that commit, whose names it imports. Only those 2
modules come from `REFERENCE`: each other module is the module of the tree
on both sides. The candidate is the `Library` of the work tree. At `HEAD`,
the reference is the committed code, so the 2 sides run the same code only
while the work tree holds no uncommitted edit of the 2 files. A refactor
of the carry switches the candidate: its first commit sets `REFERENCE` to
the hash of its base commit, and its later commits change the `Library` of
the tree.
"""

import sys
from functools import cache, partial
from os import environ
from pathlib import Path
from re import fullmatch
from subprocess import run
from types import ModuleType
from typing import NamedTuple
from unittest.mock import patch

from tests.property.strategies import Show, plan_options
from tests.property.test_plan import outputs
from tests.property.tool import call, work_folder
from video_library.info import InfoTitle

# The commit of the reference modules: HEAD or a commit hash of 40 hex
# digits.
REFERENCE = 'b55fdca649b0772c6793cc9ee65aabbf5e2ae255'
# The name that `plan` reads to build its Library.
BUILDER = 'video_library.lib.Library'
# The root of the repository.
ROOT = Path(__file__).resolve().parents[2]


class Parity(NamedTuple):
    """The outputs of `plan` on 1 input (`outputs`): with the reference
    Library and with the candidate Library."""

    reference: dict[str, bytes]
    candidate: dict[str, bytes]


def parity(show: Show) -> Parity:
    """Write the inputs of `show`, and run `plan` on them with the
    reference Library and with the candidate Library."""
    reference = reference_library()
    with work_folder() as work:
        show.write(work)
        with patch(BUILDER, reference):
            reference_run = call('plan', *plan_options(work, 'reference'))
        candidate_run = call('plan', *plan_options(work, 'candidate'))
        return Parity(
            outputs(work / 'reference', reference_run),
            outputs(work / 'candidate', candidate_run),
        )


@cache
def reference_library() -> type:
    """Return the class `Library` of `library.py` at the commit
    `REFERENCE`, in a module of its own beside the live package. Its import
    of `.placement` reads the `placement.py` of `REFERENCE`, and its other
    relative imports read the live package. A run needs git and the commit
    `REFERENCE` in the object store of the repository at `ROOT`: git does
    not look for a repository above `ROOT`. The read runs before
    `work_folder` changes the home folder, because git reads its
    configuration from there.

    The harness executes the text that git returns, so each read takes only
    a blob that `REFERENCE` names in the repository at `ROOT`, and a commit
    hash must first pass `_check_main`.

    Raises
    ------
    ValueError
        `REFERENCE` is neither `HEAD` nor 40 hex digits, or `_check_main`
        refuses it.
    """
    if not fullmatch('HEAD|[0-9a-f]{40}', REFERENCE):
        raise ValueError(
            f'REFERENCE is not HEAD or a commit hash: {REFERENCE!r}'
        )
    if REFERENCE != 'HEAD':
        _check_main()
    live = sys.modules['video_library.placement']
    sys.modules['video_library.placement'] = _reference_module('placement')
    try:
        library = _reference_module('library')
    finally:
        sys.modules['video_library.placement'] = live
    # The Library of `REFERENCE` gives no `old_held`, which `InfoTitle` needs.
    library.InfoTitle = partial(InfoTitle, old_held=False)
    return library.Library


def _check_main() -> None:
    """Raise ValueError when `REFERENCE` is no commit in the history of the
    local branch `main`."""
    test = run(
        [
            'git',
            '--no-replace-objects',
            'merge-base',
            '--is-ancestor',
            REFERENCE,
            'refs/heads/main',
        ],
        cwd=ROOT,
        env=git_environment(),
        check=False,
        capture_output=True,
    )
    if test.returncode:
        raise ValueError(
            f'REFERENCE is no commit of main: {REFERENCE}; set it to the '
            'base commit of the branch, and create or update the local '
            'branch main'
        )


def _reference_module(name: str) -> ModuleType:
    """Return the module `name` of the package at the commit `REFERENCE`,
    under a name of its own."""
    blob = f'{REFERENCE}:src/video_library/{name}.py'
    source = run(
        ['git', '--no-replace-objects', 'show', blob],
        cwd=ROOT,
        env=git_environment(),
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    module = ModuleType(f'video_library.{name}_reference')
    module.__package__ = 'video_library'
    sys.modules[module.__name__] = module
    code = compile(source, blob, 'exec')
    # The source is a blob of this repository.
    exec(code, module.__dict__)  # noqa: S102
    return module


def git_environment() -> dict[str, str]:
    """The environment of the git call: the environment of this process
    without its `GIT_` variables, with a ceiling at the parent of `ROOT`
    and the C locale."""
    cleared = {
        name: value
        for name, value in environ.items()
            if not name.startswith('GIT_')
    }  # fmt: skip
    return cleared | {
        'GIT_CEILING_DIRECTORIES': str(ROOT.parent),
        'LC_ALL': 'C',
    }

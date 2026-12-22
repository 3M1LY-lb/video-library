"""The parity harness of the carry of old INFO.yaml values.

`parity` runs `plan` 2 times on 1 drawn input, in 1 process: with the
reference `Library`, then with the candidate `Library`. The reference is
the `Library` of `SOURCE` at the commit `REFERENCE`, which
`reference_library` reads from git and loads beside the live package.
Only that module comes from `REFERENCE`: each other module is the module
of the tree on both sides. The candidate is the `Library` of the work
tree. At `HEAD`, the reference is the committed `library.py`, so the 2
sides run the same code only while the work tree holds no uncommitted
edit of that file. A refactor of the carry switches the candidate: its
first commit sets `REFERENCE` to the hash of its base commit, and its
later commits change the `Library` of the tree.
"""

import sys
from functools import cache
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

# The commit of the reference library.py: HEAD or a commit hash of 40 hex
# digits.
REFERENCE = 'b55fdca649b0772c6793cc9ee65aabbf5e2ae255'
# The path of the reference module in the repository.
SOURCE = 'src/video_library/library.py'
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
    """Return the class `Library` of `SOURCE` at the commit `REFERENCE`,
    in a module of its own beside the live package. Its relative imports
    read the live package. A run needs git and the commit `REFERENCE` in
    the object store of the repository at `ROOT`: git does not look for a
    repository above `ROOT`. The read runs before `work_folder` changes the
    home folder, because git reads its configuration from there.

    The harness executes the text that git returns, so the git call reads
    only the blob that `REFERENCE` names in the repository at `ROOT`.

    Raises
    ------
    ValueError
        `REFERENCE` is neither `HEAD` nor 40 hex digits.
    """
    if not fullmatch('HEAD|[0-9a-f]{40}', REFERENCE):
        raise ValueError(
            f'REFERENCE is not HEAD or a commit hash: {REFERENCE!r}'
        )
    source = run(
        ['git', '--no-replace-objects', 'show', f'{REFERENCE}:{SOURCE}'],
        cwd=ROOT,
        env=git_environment(),
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    module = ModuleType('video_library.library_reference')
    module.__package__ = 'video_library'
    sys.modules[module.__name__] = module
    code = compile(source, f'{REFERENCE}:{SOURCE}', 'exec')
    # The source is a blob of this repository.
    exec(code, module.__dict__)  # noqa: S102
    return module.Library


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

"""Run the commands of the tool in the test process, in a temporary work
folder that also stands as the home folder."""

import os
from collections.abc import Iterator
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple
from unittest.mock import patch

from video_library.cli import main


class Outcome(NamedTuple):
    """The exit code and the output streams of 1 command."""

    code: int
    stdout: str
    stderr: str


def call(*arguments: str) -> Outcome:
    """Run the command line `arguments` in this process."""
    stdout, stderr = StringIO(), StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = main(list(arguments))
    return Outcome(code, stdout.getvalue(), stderr.getvalue())


@contextmanager
def work_folder() -> Iterator[Path]:
    """Yield a new temporary folder, which is also the home folder until
    the context ends."""
    with (
        TemporaryDirectory() as temp,
        patch.dict(os.environ, {'HOME': temp}),
    ):
        yield Path(temp).resolve()

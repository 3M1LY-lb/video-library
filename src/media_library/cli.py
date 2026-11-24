"""The command line: `media-library plan` and `media-library check`."""

from pathlib import Path

from media_library.lib import check_plan, write_plan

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
    raise NotImplementedError

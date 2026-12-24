"""Oracle tests: `plan`, `check` and the drive commands keep each byte of
their outputs."""

from unittest import TestCase

from tests.oracle.runner import (
    case_folders,
    drive_case_folders,
    expected_outputs,
    run_case,
    run_drive_case,
)


class MainTests(TestCase):
    """Oracle tests for video_library.cli.main: the commands plan, check,
    apply, verify, undo and delete."""

    def test_main(t) -> None:
        for case in case_folders():
            with t.subTest(case.name):
                expected = expected_outputs(case)

                ret = run_case(case)

                t.assertEqual(_changed(ret, expected), [])

    def test_main_drive_commands(t) -> None:
        for case in drive_case_folders():
            with t.subTest(f'{case.parent.name}/{case.name}'):
                expected = expected_outputs(case)

                ret = run_drive_case(case)

                t.assertEqual(_changed(ret, expected), [])


def _changed(
    outputs: dict[str, bytes], expected: dict[str, bytes]
) -> list[str]:
    """Return the name of each output that differs from the recorded one, or
    that only one side holds."""
    names = sorted(outputs.keys() | expected.keys())
    return [
        name
        for name in names
            if outputs.get(name) != expected.get(name)
    ]  # fmt: skip

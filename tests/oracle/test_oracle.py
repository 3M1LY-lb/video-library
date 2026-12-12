"""Oracle tests: `plan` and `check` keep each byte of their outputs."""

from unittest import TestCase

from tests.oracle.runner import case_folders, expected_outputs, run_case


class MainTests(TestCase):
    """Oracle tests for video_library.cli.main: the commands plan and
    check."""

    def test_main(t) -> None:
        for case in case_folders():
            with t.subTest(case.name):
                expected = expected_outputs(case)

                ret = run_case(case)

                names = sorted(ret.keys() | expected.keys())
                changed = [
                    name
                    for name in names
                        if ret.get(name) != expected.get(name)
                ]  # fmt: skip
                t.assertEqual(changed, [])

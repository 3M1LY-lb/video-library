"""Oracle tests: the staged media of each show read no new name on the
oracle inputs."""

from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import NoReturn
from unittest import TestCase
from unittest.mock import patch

from tests.oracle.runner import case_folders
from tests.oracle.test_code_readers import case_library
from video_library.library import Library
from video_library.placement import Media, Show


class StagedMediaTests(TestCase):
    """Oracle tests for video_library.library.Library._media."""

    def test_oracle_inputs_read_no_new_name(t) -> None:
        for case in case_folders():
            if not (case / 'plan.tsv').exists():
                with t.subTest(case=case.name), _names_refused():
                    for media in _media(case):
                        ret = media.touched
                        t.assertIsInstance(ret, frozenset)
                        for folder in {copy.folder for copy in media._staged}:
                            ret = media.numbers(folder)
                            t.assertIsInstance(ret, list)
                        ret = media.copies
                        t.assertIsInstance(ret, list)
                        ret = media.by_code
                        t.assertIsInstance(ret, dict)
                        ret = media.mislabelled
                        t.assertIsInstance(ret, frozenset)
                        for copy in media.copies:
                            for code in copy.codes:
                                ret = media.kept_holders(code, copy.label)
                                t.assertIsInstance(ret, list)
                                ret = media.kept_episode(code)
                                t.assertIsInstance(ret, list)


@contextmanager
def _names_refused() -> Iterator[None]:
    """Make each reader of a new name raise inside the block."""
    with ExitStack() as stack:
        for owner, name in (
            (Library, '_target'),
            (Library, '_kept_target'),
            (Show, 'path'),
            (Show, 'codes'),
            (Show, 'width'),
            (Show, 'kept_path'),
        ):
            stack.enter_context(
                patch.object(owner, name, autospec=True, side_effect=_refuse)
            )
        stack.enter_context(
            patch.object(Library, '_planned', new=property(_refuse))
        )
        yield


def _refuse(*args: object) -> NoReturn:
    """Raise for a read of a new name."""
    raise AssertionError('the staged media read a new name')


def _media(case: Path) -> list[Media]:
    """Return the staged media of each show of `case`, or none when the
    rule checks of `case` stop the plan."""
    library = case_library(case)
    try:
        library._show_members
    except ValueError:
        return []
    return list(library._media.values())

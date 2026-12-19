"""Oracle tests: `Library._info_titles` gives the title facts that the
members on `main` give, on the oracle inputs."""

from unittest import TestCase

from tests.oracle.runner import case_folders
from tests.oracle.test_code_readers import case_library
from video_library.files import LimitError
from video_library.library import (
    Library,
    _clashes,
    _merged_set,
    _two_film_sets,
)

type Facts = dict[str, tuple[str, str, str, int | None]] | str


class InfoTitlesTests(TestCase):
    """Oracle tests for video_library.library.Library._info_titles."""

    def test__info_titles(t) -> None:
        for case in case_folders():
            if not (case / 'plan.tsv').exists():
                with t.subTest(case=case.name):
                    old = _old_facts(case_library(case))

                    ret = _new_facts(case_library(case))

                    t.assertEqual(ret, old)


def _new_facts(library: Library) -> Facts:
    """Return the title facts of each new INFO.yaml from `_info_titles`,
    read in folder order, or the text of the first stop."""
    try:
        _inputs(library)
        return {
            folder: (title.show, title.collection, title.order, title.tmdb)
            for folder, title in sorted(library._info_titles.items())
        }
    except (LimitError, OSError, ValueError) as error:
        return f'{type(error).__name__}: {error}'


def _old_facts(library: Library) -> Facts:
    """Return the title facts of each new INFO.yaml from the members that
    `_new_infos` reads on `main`, or the text of the first stop."""
    films: dict[str, list[tuple[str, tuple[str | None, ...]]]] = {}
    try:
        _inputs(library)
        for path in library._videos:
            folder = library._tree.place(library._targets[path]).folder
            rule = library._rules[path]
            if folder and rule and rule.movie:
                film = (path, library._film_keys(path, folder))
                group = films.setdefault(folder, [])
                for other in group:
                    if _clashes(other[1], film[1]):
                        raise _two_film_sets(folder, other, film)
                group.append(film)
        ids = library._folder_ids
    except (LimitError, OSError, ValueError) as error:
        return f'{type(error).__name__}: {error}'
    facts = {}
    for folder in sorted(library._info_folders):
        keys = _merged_set(films[folder]) if folder in films else ('',) * 3
        facts[folder] = (*keys, ids.get(folder))
    return facts


def _inputs(library: Library) -> tuple[object, ...]:
    """Return the members that `_new_infos` reads before the title facts,
    so that a stop of another kind stops both readers alike."""
    return (
        [
            library._tree.place(library._targets[path])
            for path in library._videos
        ],
        [library._rules[path] for path in library._videos],
        library._info_folders,
        library._old_infos,
        library._id_folders,
    )

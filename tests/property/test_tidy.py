"""Properties of `tidy` on the titles of `film_titles` and on the copies of
`copy_names`."""

from contextlib import redirect_stdout
from io import StringIO
from unittest import TestCase

from hypothesis import given
from hypothesis import strategies as st

from tests.integration.test_tidy import (
    SHOW,
    film_document,
    film_run,
    info_run,
    new_names,
    old_info,
    plan_codes,
    proof_document,
)
from tests.property.strategies import copy_names, film_titles
from tests.property.tool import work_folder


class FilmNameTests(TestCase):
    """Property tests for video_library.cli.main, command `tidy` on a film
    folder."""

    @given(film_titles(), st.sampled_from((1895, 2001, 2150)))
    def test_film_name(t, title: str, year: int) -> None:
        """`check` passes the film name that `tidy` writes, or Kodi cuts the
        name of the title or skips it for the word `sample`: `tidy` asks for a
        name by hand, and `check` refuses that name."""
        with work_folder() as work:
            base = work / 'run'
            run = film_run(
                base,
                'movies/old',
                ['movies/old/v.mkv'],
                {},
                films=[film_document({'title': title, 'year': year})],
                pins=('old',),
            )
            if run.tables:
                t.assertEqual(run.codes, [0, 0, 0, 0], run.printed)
                return
            question, _, rest = run.printed.partition(' gives the film the ')
            name = rest.removeprefix('name ').partition(', and Kodi ')[0]
            (run.tidy / 'catalog.toml').write_text(
                f"[[rule]]\nmatch = '^movies/old/'\nmovie = '{name}'\n"
                'tmdb = 1001\n'
            )

            with redirect_stdout(StringIO()):
                ret = plan_codes(base)

        t.assertIn('question: the database title ', question)
        t.assertEqual(ret, [0, 1], run.printed)


class CopyNamesTests(TestCase):
    """Property tests for video_library.cli.main, command `tidy` on the
    copies of 1 episode."""

    @given(
        copy_names(),
        st.sampled_from(('Tale', 'Other', '\u3042')),
        st.sampled_from(('database', 'held')),
    )
    def test_second_round(
        t, names: list[str], title: str, choice: str
    ) -> None:
        """A second round keeps each name and the INFO.yaml of the first
        round, and `check` passes both."""
        document = proof_document()
        document['facts']['seasons'][1]['episodes'][0]['title'] = title
        files = [f'{SHOW}/{name}' for name in names]
        with work_folder() as work:
            codes, printed, rows, info = info_run(
                work / 'first',
                [f'{SHOW}/INFO.yaml', *files],
                old_info(*files),
                document,
                flags=('--titles', choice),
            )
            t.assertEqual(codes, [0, 0, 0], printed)
            first = [f'{SHOW}/{name}' for name in new_names(rows)]

            codes, printed, rows, second = info_run(
                work / 'second',
                [f'{SHOW}/INFO.yaml', *first],
                info,
                document,
                flags=('--titles', choice),
            )

        t.assertEqual(codes, [0, 0, 0], printed)
        t.assertEqual(
            sorted(row[:3] for row in rows if row[1] in first),
            sorted(['keep', path, path] for path in first),
        )
        t.assertNotIn('copies-', ' '.join(row[3] for row in rows))
        t.assertEqual(second, info)

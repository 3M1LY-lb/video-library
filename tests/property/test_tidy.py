"""Property of `tidy` on the titles of `film_titles`."""

from contextlib import redirect_stdout
from io import StringIO
from unittest import TestCase

from hypothesis import given
from hypothesis import strategies as st

from tests.integration.test_tidy import film_document, film_run, plan_codes
from tests.property.strategies import film_titles
from tests.property.tool import work_folder


class FilmNameTests(TestCase):
    """Property tests for video_library.cli.main, command `tidy` on a film
    folder."""

    @given(film_titles(), st.sampled_from((1895, 2001, 2150)))
    def test_film_name(t, title: str, year: int) -> None:
        """`check` passes the film name that `tidy` writes, or Kodi cuts the
        name of the title: `tidy` asks for a name by hand, and `check` refuses
        that name. No title holds a word that `check` refuses for another
        reason, such as `sample`."""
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

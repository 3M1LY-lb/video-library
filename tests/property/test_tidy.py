"""Properties of `tidy` on the titles of `film_titles` and on the copies of
`copy_names`."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from typing import Any
from unittest import TestCase

from hypothesis import example, given
from hypothesis import strategies as st

from tests.integration.test_tidy import (
    SHOW,
    film_document,
    film_run,
    info_run,
    old_info,
    plan_codes,
    proof_document,
    uncommented,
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
    @example(
        names=[
            'show.x.s01e01.mkv',
            'show.x.s01e01.tale.3d.hsbs.mkv',
            'show.x.s01e01.tale.two.3d.hsbs.mkv',
        ],
        title='Other',
        choice='database',
    )
    @example(
        names=[
            'show.x.s01e09.mkv',
            'show.x.s01e09.tale.mkv',
            'show.x.s01e09.tale.extended.mkv',
        ],
        title='Tale',
        choice='database',
    )
    @example(
        names=[
            'show.x.s01e01.mkv',
            'show.x.s01e01.tale.ja.mkv',
            'show.x.s01e01.tale.extended.mkv',
        ],
        title='Other',
        choice='held',
    )
    @example(
        names=[
            'show.x.s01e09.extended.mkv',
            'show.x.s01e09.tale.copy1.mkv',
            'show.x.s01e09.tale.two.copy1.mkv',
        ],
        title='Tale',
        choice='database',
    )
    @example(
        names=[
            'show.x.s01e09.mkv',
            'show.x.s01e09.tale.3d.hou.mkv',
            'show.x.s01e09.tale.3d.hsbs.mkv',
        ],
        title='Tale',
        choice='database',
    )
    @example(
        names=[
            'show.x.s01e01.tale.mkv',
            'show.x.s01e01.tale.two.copy3.mkv',
            'show.x.s01e01.story.3d.hou.mkv',
        ],
        title='Other',
        choice='held',
    )
    def test_second_round(
        t, names: list[str], title: str, choice: str
    ) -> None:
        """`plan` and `check` pass a first round and a second round on its
        new names. Each round gives as many names in the show folder as files,
        each name 1 time. A round in which `plan` stops on kept videos without
        kept entries takes the hand step of the note of `tidy`. The second
        round keeps each name and the INFO.yaml of the first, and it opens no
        copies case."""
        document = proof_document()
        document['facts']['seasons'][1]['episodes'][0]['title'] = title
        files = [f'{SHOW}/{name}' for name in names]
        info = old_info(*files)
        with work_folder() as work:
            # Two cycles, because the second round reads the new names and
            # the INFO.yaml of the first.
            for place in ('first', 'second'):
                old_text = info
                codes, printed, rows, new_text = settled_run(
                    work / place,
                    [f'{SHOW}/INFO.yaml', *files],
                    old_text,
                    document,
                    choice,
                )
                # A plan that keeps the INFO.yaml writes no new text.
                info = new_text or old_text
                videos = [
                    row
                    for row in rows
                        if row[2].startswith(f'{SHOW}/')
                        and row[2].endswith('.mkv')
                ]  # fmt: skip
                files = [row[2] for row in videos]

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(len(files), len(names), printed)
                t.assertEqual(len(set(files)), len(names), printed)
            cases = [row[3] for row in rows if row[3].startswith('copies-')]
            t.assertEqual(files, [row[1] for row in videos], printed)
            t.assertEqual(info, old_text)
            t.assertEqual(cases, [], printed)


def settled_run(
    base: Path,
    files: list[str],
    info: str,
    document: dict[str, Any],
    choice: str,
) -> tuple[list[int], str, list[list[str]], str]:
    """Return the result of `info_run` with the titles `choice`. When `plan`
    stops on kept videos without kept entries, return the result of a new run
    that removes the # before the kept_entries line of the catalog."""
    flags = ('--titles', choice)
    asked = info_run(base, files, info, document, flags=flags)
    if '\nplan stopped: kept videos without kept entries: ' not in asked[1]:
        return asked
    settled = base.with_name(f'{base.name}-settled')
    return info_run(settled, files, info, document, uncommented, flags)

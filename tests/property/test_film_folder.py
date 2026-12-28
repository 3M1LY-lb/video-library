"""Property of `tidy` on the film of a film folder."""

import re
from typing import NamedTuple
from unittest import TestCase

from hypothesis import given
from hypothesis import strategies as st

from tests.integration.test_tidy import (
    film_document,
    store,
    write_save_file,
)
from tests.property.tool import Outcome, call, work_folder

# The words of a title, and the year of its film.
Film = tuple[tuple[str, ...], int]

# `opus` is a video extension of Kodi, so Kodi cuts it only at the end. Kodi
# cuts each other cut word after the first word, with each word behind it.
CUT_WORDS = ('extended', '3d', 'pal')
# Kodi keeps `tab`, a layout word that is also a word of titles.
WORDS = st.lists(
    st.sampled_from(('tale', 'old', 'tab', *CUT_WORDS, 'opus')),
    min_size=1,
    max_size=4,
).map(tuple)
YEAR = 2001
FORMS = ('{0}.{1}', '{0}.{1}.1080p-GRP', '{0} ({1})', '{0}.{1}.Extended')
RESULTS = ('the whole title', 'only the cut title', 'no single film')
# The ends of a name that states more words than Kodi keeps.
CUT_ENDS = (*((word,) for word in CUT_WORDS), ('tab', '3d'))


def whole(name: tuple[str, ...]) -> tuple[str, ...]:
    """Return the words of a name without the 3D part `3d tab` at its end. In
    `tab 3d`, the word `tab` is a word of the title."""
    if len(name) > 2 and name[-2:] == ('3d', 'tab'):
        return name[:-2]
    return name


def kept(name: tuple[str, ...]) -> tuple[str, ...]:
    """Return the words of a name that Kodi keeps before a year."""
    if name[-1] == 'opus' and len(name) > 1:
        name = name[:-1]
    ends = [at for at, word in enumerate(name) if at and word in CUT_WORDS]
    return name[: ends[0]] if ends else name


class State(NamedTuple):
    """The words of a folder name of the year `YEAR`, and the films of the
    cache."""

    name: tuple[str, ...]
    films: tuple[Film, ...]

    @property
    def words(self) -> tuple[str, ...]:
        """The words of the whole title."""
        return whole(self.name)

    def fitting(self, words: tuple[str, ...]) -> list[int]:
        """The place of each film of the title `words` and the year."""
        return [
            at for at, film in enumerate(self.films) if film == (words, YEAR)
        ]

    @property
    def result(self) -> str:
        """The member of `RESULTS` that the films give the name."""
        counts = [
            len(self.fitting(words)) for words in (self.words, kept(self.name))
        ]
        if counts[0] == 1:
            return RESULTS[0]
        return RESULTS[1] if counts == [0, 1] else RESULTS[2]


@st.composite
def states(draw: st.DrawFn, result: str) -> State:
    """Draw a name and films that give the name the result `result`, beside 0
    to 2 films that do not fit it."""
    name = draw(WORDS)
    if result == RESULTS[1]:
        name = (*name[:3], *draw(st.sampled_from(CUT_ENDS)))
    fits = [(whole(name), YEAR), (kept(name), YEAR)]
    titles = st.one_of(WORDS, st.sampled_from((whole(name), kept(name))))
    film = st.tuples(titles, st.sampled_from((YEAR, 2005)))
    films = draw(
        st.lists(film.filter(lambda one: one not in fits), max_size=2)
    )
    if result == RESULTS[2]:
        films += 2 * draw(st.lists(st.sampled_from(fits), max_size=1))
    else:
        films.append(fits[RESULTS.index(result)])
    return State(name, tuple(draw(st.permutations(films))))


def tidied(state: State, form: str) -> Outcome:
    """Run tidy on the folder of `state`, with its name in `form`. The id of a
    film is its place after 1000."""
    title = (' ' if ' ' in form else '.').join(state.name)
    folder = f'movies/{form.format(title, YEAR)}'
    with work_folder() as work:
        write_save_file(
            work / 'lib.json',
            work / 'drive',
            [('d', folder), ('f', f'{folder}/v.mkv')],
        )
        for ident, (words, year) in enumerate(state.films, 1000):
            facts = {'title': ' '.join(words).title(), 'year': year}
            store(work / 'cache', film_document(facts, ident))
        ret = call(
            'tidy', folder, '--batch', f'{work}/lib.json',
            '--cache', f'{work}/cache', '--out', f'{work}/out',
        )  # fmt: skip
        catalog = work / 'out/catalog.toml'
        rules = catalog.read_text() if catalog.exists() else ''
    return ret._replace(stdout=f'{ret.stdout}{rules}')


def taken_film(printed: str) -> int | None:
    """Return the id of the film that tidy gives the folder, in the rule or in
    the question about the name of that film, or None for another question."""
    if 'question:' not in printed:
        return int(re.search(r'^tmdb = (\d+)$', printed, re.MULTILINE)[1])
    named = re.search(
        r'^question: the database title .* --id (\d+)', printed, re.MULTILINE
    )
    return int(named[1]) if named else None


class FilmOfFolderTests(TestCase):
    """Property tests for video_library.cli.main, command `tidy` on a
    film."""

    def test_film(t) -> None:
        """A folder goes to a film only when exactly 1 film fits its whole
        title. When only the title that Kodi reads fits 1 film, tidy asks, and
        it names both titles."""
        for result in RESULTS:
            with t.subTest(result):
                t.check_result(result)

    def check_result(t, result: str) -> None:
        """Assert `check_film` on names of the result `result`."""

        @given(state=states(result), form=st.sampled_from(FORMS))
        def check(state: State, form: str) -> None:
            t.assertEqual(state.result, result)

            ret = tidied(state, form)

            t.assertEqual((ret.code, ret.stderr), (0, ''))
            t.check_film(state, ret.stdout)

        check()

    def check_film(t, state: State, printed: str) -> None:
        """Assert the film or the question of tidy for `state`."""
        film = taken_film(printed)
        if state.result == RESULTS[0]:
            [at] = state.fitting(state.words)
            t.assertEqual(film, 1000 + at, printed)
            return
        cut = kept(state.words)
        if state.result == RESULTS[1] and kept(cut) != cut:
            # Kodi cuts a word of the found title too: a name by hand of that
            # film comes first.
            [at] = state.fitting(cut)
            t.assertEqual(film, 1000 + at, printed)
            return
        t.assertIsNone(film, printed)
        words = '.'.join(state.words)
        asks = f"holds no film '{words}' of {YEAR}, but the film "
        t.assertEqual(asks in printed, state.result == RESULTS[1], printed)
        if state.result == RESULTS[1]:
            [at] = state.fitting(cut)
            title = ' '.join(cut).title()
            t.assertIn(f"{asks}'{title}' of {YEAR}: ", printed)
            t.assertIn(f' --id {1000 + at}', printed)

    @given(name=WORDS)
    def test_undated_film(t, name: tuple[str, ...]) -> None:
        """A name without a year goes to the film of the title that Kodi reads.
        tidy notes the whole name exactly when Kodi cuts a word of it."""
        title = kept(name)
        state = State(name, ((title, YEAR),))

        ret = tidied(state, '{0}')

        t.assertEqual((ret.code, ret.stderr), (0, ''))
        t.assertEqual(taken_film(ret.stdout), 1000, ret.stdout)
        note = f'note: the name {".".join(name)} holds more words than '
        if 'question:' not in ret.stdout:
            is_cut = title != whole(name)
            t.assertEqual(note in ret.stdout, is_cut, ret.stdout)

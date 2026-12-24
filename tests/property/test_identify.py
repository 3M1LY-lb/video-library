"""Property of `identify` on the film folder that an arrival joins."""

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple
from unittest import TestCase

from hypothesis import event, given
from hypothesis import strategies as st

from tests.integration.test_tidy import (
    film_document,
    store,
    write_save_file,
)
from tests.property.tool import call, work_folder
from video_library.tmdb import Cache

# The id, the title, and the year of a film, or None.
Film = tuple[int, str, int | None]
# The words and the year of a folder name.
Name = tuple[str, int]
# The name and the id of a pin.
Pin = tuple[str, int]


class State(NamedTuple):
    """A library, a cache, and the arrival of the first of `films`. The
    library holds the folder `name` in the form `form`, with a video of that
    name when `is_named`; or it holds only another folder when `is_gone`."""

    name: Name
    films: tuple[Film, ...]
    pins: tuple[Pin, ...]
    flags: tuple[str, ...]
    form: str = '{}.{}'
    is_named: bool = True
    is_gone: bool = False


FILMS: tuple[Film, ...] = (
    (1001, 'Tale Extended', 2001),
    (1002, 'Tale', 2001),
    (1003, 'Tale', 2001),
    (1004, 'Tale', 2005),
    (1005, 'Third', 2001),
    (1006, 'Tale 2001', None),
    (1007, 'Tale', None),
    (1008, 'Tale 2001', 2010),
)
# Limit: no name holds a word that Kodi cuts, such as `tale.extended.2001`,
# because the tool reads only `tale` from it.
NAMES: tuple[Name, ...] = (('tale', 2001), ('tale', 2005), ('third', 2001))
PINS = st.dictionaries(
    st.sampled_from(('tale', 'tale.2001', 'tale.2005', 'third.2001')),
    st.sampled_from([film[0] for film in FILMS]),
    max_size=2,
).map(lambda pins: tuple(pins.items()))
COPIES = (('--label', 'b'), ('--replace',))
FLAGS = st.sampled_from(((), *COPIES))


def named(name: Name, films: tuple[Film, ...]) -> tuple[Film, ...]:
    """Return each of `films` that fits the folder `name`: its title is the
    words of `name` and it has no other year, or its title is the whole
    name."""
    words, year = name
    return tuple(
        film
        for film in films
            if film[1].lower() == f'{words} {year}'
            or (film[1].lower() == words and film[2] in (None, year))
    )  # fmt: skip


def told(
    name: Name, films: tuple[Film, ...], pins: tuple[Pin, ...]
) -> int | None:
    """Return the id of the film that a pin tells for the folder `name`: the
    pin of the whole name; or else the pin of the words, unless `films` gives
    its film another year."""
    words, year = name
    ids = dict(pins)
    years = {ident: film_year for ident, _, film_year in films}
    if f'{words}.{year}' in ids:
        return ids[f'{words}.{year}']
    if words in ids and years.get(ids[words]) in (None, year):
        return ids[words]
    return None


def fitting(state: State) -> set[int]:
    """Return the id of each film that fits the folder of `state`."""
    pinned = told(state.name, state.films, state.pins)
    if pinned is not None:
        return {pinned}
    return {film[0] for film in named(state.name, state.films)}


@st.composite
def arrivals(draw: st.DrawFn) -> tuple[Name, Film, Film]:
    """Return a folder name, a film with that library name, and another
    film."""
    name = draw(st.sampled_from(NAMES))
    film = draw(st.sampled_from(takers(name)))
    other = draw(st.sampled_from([each for each in FILMS if each != film]))
    return name, film, other


def takers(name: Name) -> list[Film]:
    """Return each film of `FILMS` with the library name `name`."""
    return [film for film in named(name, FILMS) if film[2] in (None, name[1])]


@st.composite
def pairs(draw: st.DrawFn) -> State:
    """Return an arrival at a folder that 2 films fit, in each order of the
    years, with a pin to 1 of them or without a pin."""
    name = ('tale', 2001)
    film = draw(st.sampled_from(takers(name)))
    fitting = [each for each in named(name, FILMS) if each != film]
    other = draw(st.sampled_from(fitting))
    pinned = draw(st.sampled_from((None, None, film[0], other[0])))
    return State(
        name,
        (film, other),
        () if pinned is None else (('{}.{}'.format(*name), pinned),),
        draw(st.sampled_from(COPIES)),
    )


@st.composite
def joins(draw: st.DrawFn) -> State:
    """Return an arrival that can join the folder of its film."""
    name, film, other = draw(arrivals())
    pin = ('{}.{}'.format(*name), film[0])
    return State(
        name,
        draw(st.sampled_from(((film,), (film, other)))),
        draw(st.sampled_from(((), (pin,)))),
        draw(st.sampled_from(COPIES)),
    )


@st.composite
def refusals(draw: st.DrawFn, is_gone: bool = False) -> State:
    """Return an arrival at a name that a pin gives to another film."""
    name, film, other = draw(arrivals())
    pinned = draw(st.sampled_from(('{}.{}'.format(*name), name[0])))
    return State(
        name,
        (film, other),
        ((pinned, other[0]),),
        draw(FLAGS),
        is_gone=is_gone,
    )


STATES = st.builds(
    State,
    name=st.sampled_from(NAMES),
    films=st.lists(
        st.sampled_from(FILMS), min_size=1, max_size=3, unique=True
    ).map(tuple),
    pins=PINS,
    flags=FLAGS,
    form=st.sampled_from(('{}.{}', '{} ({})')),
    is_named=st.booleans(),
)


class FilmJoinTests(TestCase):
    """Property tests for video_library.cli.main, command `identify` on a
    film."""

    # A free draw seldom joins a folder or meets a pin of its name.
    @given(
        st.one_of(
            joins(), refusals(), pairs(), pairs(), STATES, refusals(True)
        )
    )
    def test_join(t, state: State) -> None:
        """The arrival goes into a held folder of the name only when a pin
        tells the arriving film, or when exactly 1 film fits the folder, and
        it is the arriving film. It takes the name of a folder that is gone
        only when no pin gives it to another film."""
        folder = state.form.format(*state.name)
        held = 'other.2001' if state.is_gone else folder
        ident = state.films[0][0]
        with work_folder() as work:
            arrival = work / 'drive/in/arrival.2001'
            arrival.mkdir(parents=True)
            (arrival / 'v.mkv').write_bytes(b'x')
            video = f'movies/{held}/{held if state.is_named else "v"}.mkv'
            write_save_file(
                work / 'lib.json',
                work / 'drive',
                [('d', f'movies/{held}'), ('f', video)],
            )
            for film, title, year in state.films:
                facts = {'title': title}
                if year is not None:
                    facts['year'] = year
                store(work / 'cache', film_document(facts, film))
            write_pins(work / 'cache', state.pins)

            ret = call(
                'identify', str(arrival), '--id', str(ident), *state.flags,
                '--batch', f'{work}/lib.json', '--cache', f'{work}/cache',
            )  # fmt: skip

        t.assertEqual(ret.stderr, '')
        target = r'^new\tpath=movies/{}\.{}/'.format(*state.name)
        is_filed = re.search(target, ret.stdout, re.MULTILINE)
        event(f'flag {"".join(state.flags[:1]) or "none"}')
        if 'question: another film' in ret.stdout:
            event('refused by another film')
        if 'question: the cache does not tell' in ret.stdout:
            event('refused by 2 films')
        if not is_filed or 'question:' in ret.stdout:
            return
        if state.is_gone:
            event('takes a free name')
            pinned = told(state.name, state.films, state.pins)
            t.assertIn(pinned, (None, ident), ret.stdout)
            return
        event('joins')
        t.assertEqual(fitting(state), {ident}, ret.stdout)


def write_pins(cache: Path, pins: tuple[Pin, ...]) -> None:
    """Write `pins` into the cache folder `cache`."""
    for name, ident in pins:
        Cache(cache, datetime.now(UTC)).pin('movie', name, ident, False)

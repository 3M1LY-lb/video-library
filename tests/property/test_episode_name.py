"""Property tests for video_library.episode_name: the words of an episode
name that `plan` builds from the key `title`."""

from itertools import chain
from pathlib import Path
from unittest import TestCase

from hypothesis import given
from hypothesis import strategies as st

from tests.property.strategies import LETTERS, names, words
from video_library.catalog import Catalog
from video_library.episode_name import EpisodeName
from video_library.health import Crc32Table, DamageRecord
from video_library.library import Library
from video_library.listing import Listing
from video_library.streams import StreamTable


def titles() -> st.SearchStrategy[str]:
    """A title in the library form: a word of letters, 0 to 3 words of
    letters and digits, then 0 or 1 word in the form of an episode code.
    `plan` refuses a number directly after a code."""
    word = st.text(f'{LETTERS}0123456789', min_size=1, max_size=6)
    return st.tuples(
        words().map(lambda first: [first]),
        st.lists(word, max_size=3),
        st.lists(st.just('s01e02'), max_size=1),
    ).map(lambda parts: '.'.join(chain(*parts)))


def built_name(show: str, codes: list[tuple[int, int]], title: str) -> str:
    """Return the file name that `plan` gives a video of the episodes
    `codes` under a rule with the keys `show` and `title`, and with the
    count of `codes`."""
    season = codes[0][0]
    numbers = ''.join(f'e{number:02d}' for _, number in codes)
    path = f'in/x.s{season:02d}{numbers}.mkv'
    library = Library(
        Listing(['d\t0\tin', f'f\t1\t{path}']),
        Catalog(
            f"[[rule]]\nmatch = '^in/'\nshow = '{show}'\n"
            f"regular_seasons = 1\ntitle = '{title}'\n"
            f'episode_count = {len(codes)}\n'
        ),
        StreamTable(['path']),
        DamageRecord([]),
        Crc32Table(['path\tsize\texpected\tactual\tresult'], Path('x.tsv')),
        lambda path, limit=None: '',
        '',
    )
    [new] = [row.new for row in library.rows if row.old == path]
    return new.rpartition('/')[2]


class EpisodeNameTests(TestCase):
    """Property tests for video_library.episode_name.EpisodeName."""

    @given(
        names(), titles(), st.integers(0, 1), st.integers(1, 1200),
        st.integers(1, 3),
    )  # fmt: skip
    def test_words(
        t, show: str, title: str, season: int, first: int, count: int
    ) -> None:
        codes = [(season, first + index) for index in range(count)]
        name = EpisodeName(built_name(show, codes, title))

        ret = (name.codes, name.words)

        t.assertEqual(ret, (codes, title))

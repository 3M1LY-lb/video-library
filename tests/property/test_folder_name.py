"""Property tests for video_library.folder_name: the forms in which a
person writes 1 folder name."""

import re
from unittest import TestCase

from hypothesis import given
from hypothesis import strategies as st

from tests.property.strategies import names
from video_library.folder_name import FolderName
from video_library.listing import Listing
from video_library.names import name_key
from video_library.tree import LibraryTree


class FolderNameTests(TestCase):
    """Property tests for video_library.folder_name.FolderName."""

    @given(
        names(),
        st.integers(1900, 2099),
        st.sampled_from('. _'),
        st.sampled_from(('{}.{}', '{} ({})', '{}_[{}]')),
    )
    def test_forms(t, name: str, year: int, joiner: str, form: str) -> None:
        written = name.title().replace('.', joiner)
        folder_name = FolderName(form.format(written, year))

        ret = (folder_name.words, folder_name.year)

        t.assertEqual(ret, (name, year))


# The older readers of the tree: a folder of a side, and a film of a
# collection.
FOLDER = re.compile(r'(.+?)(?:\.(19[0-9][0-9]|20[0-9][0-9]))?')
COLLECTION_FILM = re.compile(rf'(?:[0-9]{{3}}[.][0-9]\.)?{FOLDER.pattern}')
PLACES = (
    ('shows', FOLDER),
    ('movies', FOLDER),
    ('movies/c', COLLECTION_FILM),
)


def written_names() -> st.SearchStrategy[str]:
    """A folder name in any form: an order tag or none, then a word that
    starts with a letter or is a year word, then a year or none."""
    words = st.builds(
        str.__add__,
        st.sampled_from('aB'),
        st.text('aB1 .-_()!\u00e9', max_size=6),
    )
    return st.tuples(
        st.sampled_from(('', '010.0.', '010.0 ')),
        words | st.just('2001'),
        st.sampled_from(('', '.2001', ' (1999)', '.2001.1999')),
    ).map(''.join)


class ReaderParityTests(TestCase):
    """Property tests for each reader of a folder name against its older
    form."""

    @given(written_names())
    def test_name_key(t, name: str) -> None:
        folder_name = FolderName(name)

        ret = (folder_name.words, folder_name.year)

        t.assertEqual(ret, name_key(name))

    @given(written_names(), st.sampled_from(PLACES))
    def test_tree(t, name: str, place: tuple[str, re.Pattern[str]]) -> None:
        above, form = place
        path = f'{above}/{name}'
        lines = [f'd\t0\t{path}', f'f\t1\t{path}/x.mkv']
        words, year = form.fullmatch(name).groups()

        ret = LibraryTree(Listing(lines)).node(path).key

        t.assertEqual(ret, (words, int(year) if year else None))

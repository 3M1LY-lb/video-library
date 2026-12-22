"""Property tests for video_library.folder_name: the forms in which a
person writes 1 folder name."""

from unittest import TestCase

from hypothesis import given
from hypothesis import strategies as st

from tests.property.strategies import names
from video_library.folder_name import FolderName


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

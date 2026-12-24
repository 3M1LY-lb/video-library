"""Unit tests for video_library.folder_name."""

from unittest import TestCase
from unittest.mock import Mock, patch

from video_library.folder_name import FolderName

SRC = 'video_library.folder_name'


class FolderNameTests(TestCase):
    """Unit tests for video_library.folder_name.FolderName."""

    def setUp(t) -> None:
        t.folder_name = FolderName('Show X (2001)')

    def test_words(t) -> None:
        for text, expected in (
            ('show.x.2001', 'show.x'),
            ('show.x', 'show.x'),
            ('show.1999.2001', 'show.1999'),
            ('1999', '1999'),
            ('010.0.film.one.2001', '010.0.film.one'),
            ('', ''),
        ):
            with t.subTest(text):
                vars(t.folder_name).pop('_form', None)
                t.folder_name._slug = text

                ret = t.folder_name.words

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.slug', autospec=True, return_value='show.x.2001')
    def test__slug(t, slug: Mock) -> None:
        ret = t.folder_name._slug

        t.assertEqual(ret, 'show.x.2001')
        slug.assert_called_once_with('Show X (2001)')

    def test_year(t) -> None:
        for text, expected in (
            ('show.x.2001', 2001),
            ('show.x', None),
            ('show.1999.2001', 2001),
            ('1999', None),
        ):
            with t.subTest(text):
                vars(t.folder_name).pop('_form', None)
                t.folder_name._slug = text

                ret = t.folder_name.year

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.clean_title', autospec=True)
    def test_forms(t, clean_title: Mock) -> None:
        clean_title.return_value = ('Show_X', '2001')
        t.folder_name._slug = 'show.x.1080p.2001'

        ret = t.folder_name.forms

        t.assertEqual(
            ret, {'showx1080p2001', 'showx1080p', 'showx', 'showx2001'}
        )
        clean_title.assert_called_once_with('Show X (2001)')

    def test_order(t) -> None:
        for text, expected in (
            ('010.0.film.one.2001', '010.0'),
            ('film.one.010.0.2001', None),
            ('010.0', None),
            ('1010.0.film', None),
        ):
            with t.subTest(text):
                t.folder_name._slug = text

                ret = t.folder_name.order

                t.assertEqual(ret, expected)

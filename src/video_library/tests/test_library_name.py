from unittest import TestCase
from unittest.mock import Mock, PropertyMock, patch

from video_library import library_name

SRC = 'video_library.library_name'


class LibraryNameTests(TestCase):
    """Unit tests for video_library.library_name.LibraryName."""

    def setUp(t) -> None:
        t.cache = Mock(spec=library_name.Cache)
        t.film = library_name.LibraryName('f1.2001', 'movie', t.cache)
        t.show = library_name.LibraryName('s1', 'tv', t.cache)

    @patch(f'{SRC}.LibraryName._folder', new_callable=PropertyMock)
    @patch(f'{SRC}.LibraryName._is_pinned', new_callable=PropertyMock)
    def test_is_of_other(
        t, _is_pinned: PropertyMock, _folder: PropertyMock
    ) -> None:
        entry = Mock(spec=library_name.Entry)
        _folder.return_value = Mock(spec=['holds'])
        holds = _folder.return_value.holds
        for label, is_pinned, held, expected in (
            ('a pin to another title', True, False, True),
            ('a pin to the title', True, True, False),
            ('a name of 2 titles', True, None, False),
            ('no pin', False, False, False),
        ):
            with t.subTest(label):
                _is_pinned.return_value = is_pinned
                holds.return_value = held

                ret = t.film.is_of_other(entry)

                t.assertIs(ret, expected)
        holds.assert_called_with(entry)

    def test__is_pinned(t) -> None:
        for label, pins, expected in (
            ('finds a pin of the whole name', {'f1.2001'}, True),
            ('finds a pin without the year', {'f1'}, True),
            ('finds no pin', {'f1.2002'}, False),
        ):
            with t.subTest(label):
                t.cache.is_pinned.side_effect = lambda _, name, held=pins: (
                    name in held
                )

                ret = t.film._is_pinned

                t.assertIs(ret, expected)
        t.cache.is_pinned.assert_called_with('movie', 'f1')

    @patch(f'{SRC}.LibraryName._pinned_names', ['s1.2001', 's1'])
    def test_pinned_id(t) -> None:
        ret = t.show.pinned_id

        t.assertIs(ret, t.cache.find.return_value)
        t.cache.find.assert_called_once_with('tv', 's1.2001', None)

    @patch(f'{SRC}.ShowFolder', autospec=True)
    @patch(f'{SRC}.FilmFolder', autospec=True)
    def test__folder(t, film_folder: Mock, show_folder: Mock) -> None:
        for label, name, folder, text in (
            ('reads a film', t.film, film_folder, 'f1.2001'),
            ('reads a show', t.show, show_folder, 's1'),
        ):
            with t.subTest(label):
                ret = name._folder

                t.assertIs(ret, folder.return_value)
                folder.assert_called_once_with(text, t.cache)

    def test_pin(t) -> None:
        entry = Mock(spec=library_name.Entry, id=1002)
        for label, name, words in (
            ('pins a film', t.film, '--kind film --name f1.2001'),
            ('pins a show', t.show, '--kind tv --name s1'),
        ):
            with t.subTest(label):
                ret = name.pin(entry)

                t.assertEqual(ret, f'lookup pin {words} --replace --id 1002')

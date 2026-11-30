from unittest import TestCase
from unittest.mock import Mock, call, patch

from video_library.nfo import (
    NfoText,
    NfoValues,
    _Outline,
    _refuse_doctype,
)

SRC = 'video_library.nfo'


class NfoTextTests(TestCase):
    """Unit tests for video_library.nfo.NfoText."""

    def setUp(t) -> None:
        t.nfo_text = NfoText('<movie/>', 'f/film.one.nfo')

    def test_values(t) -> None:
        for name, root, movie in (
            ('a movie root', 'movie', True),
            ('another root', 'tvshow', False),
            ('no root', '', False),
        ):  # fmt: skip
            with t.subTest(name):
                t.nfo_text._outline = Mock(spec=_Outline)
                t.nfo_text._outline.root = root

                ret = t.nfo_text.values

                t.assertEqual(
                    ret,
                    NfoValues(
                        movie=movie,
                    ),
                )

    @patch(f'{SRC}._Outline', autospec=True)
    def test__outline(t, outline_class: Mock) -> None:
        outline = outline_class.return_value
        movie = [call('movie', {})]
        for name, text, expected in (
            ('a movie root', '<movie><set>set one</set></movie>\n',
             [call('movie', {}), call('set', {})]),
            ('a movie root after a byte order mark',
             '\N{BYTE ORDER MARK}<movie/>', movie),
            ('a movie root that declares UTF-16',
             '<?xml version="1.0" encoding="UTF-16"?>\n<movie/>\n', movie),
            ('a movie root with a link after it',
             '<movie/>\nhttps://example.org/film.one\n', movie),
            ('an entity of XML', '<movie>a &amp; b</movie>', movie),
            ('a fault inside an element',
             '<movie><set>set one</set><sorttitle></set></movie>',
             [call('movie', {}), call('set', {}), call('sorttitle', {})]),
            ('release text', ' GRP presents\n size: 1 GB\n', []),
            ('no text', '', []),
        ):  # fmt: skip
            with t.subTest(name):
                outline.reset_mock()
                t.nfo_text._raw_text = text
                t.nfo_text.__dict__.pop('_outline', None)

                ret = t.nfo_text._outline

                t.assertIs(ret, outline)
                t.assertEqual(outline.start.mock_calls, expected)
        for name, doctype in (
            ('an internal entity', '<!DOCTYPE movie [<!ENTITY a "aaaa">]>'),
            ('an external entity',
             '<!DOCTYPE movie [<!ENTITY a SYSTEM "file:///etc/hostname">]>'),
            ('an external DTD',
             '<!DOCTYPE movie SYSTEM "http://127.0.0.1:9/movie.dtd">'),
        ):  # fmt: skip
            with t.subTest(f'raises ValueError for {name}'):
                outline.reset_mock()
                t.nfo_text._raw_text = (
                    f'{doctype}\n<movie><title>&a;</title></movie>\n'
                )
                t.nfo_text.__dict__.pop('_outline', None)

                with t.assertRaises(ValueError) as caught:
                    t.nfo_text._outline

                t.assertEqual(
                    str(caught.exception),
                    '.nfo file with a DOCTYPE: f/film.one.nfo',
                )
                t.assertEqual(outline.mock_calls, [])


class OutlineTests(TestCase):
    """Unit tests for video_library.nfo._Outline."""

    def setUp(t) -> None:
        t.outline = _Outline()

    def test_start(t) -> None:
        for name, root, expected in (
            ('the root', '', 'movie'),
            ('an element below the root', 'tvshow', 'tvshow'),
        ):  # fmt: skip
            with t.subTest(name):
                t.outline.root = root

                t.outline.start('movie', {})

                t.assertEqual(t.outline.root, expected)


class RefuseDoctypeTests(TestCase):
    """Unit tests for video_library.nfo._refuse_doctype."""

    def test_raises_value_error(t) -> None:
        with t.assertRaises(ValueError) as caught:
            _refuse_doctype('f/film.one.nfo', 'movie', None, None, False)

        t.assertEqual(
            str(caught.exception), '.nfo file with a DOCTYPE: f/film.one.nfo'
        )

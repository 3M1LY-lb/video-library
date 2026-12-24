from unittest import TestCase
from unittest.mock import Mock, call, patch

from video_library.nfo import (
    FilmNfo,
    NfoText,
    NfoValues,
    _Outline,
    _refuse_doctype,
    _show,
)

SRC = 'video_library.nfo'
SET_LINE = "set 'set two' in x/020.0.f/f.nfo: the catalog gives 'set one'"
SORT_LINE = "sort title 'other' in x/020.0.f/f.nfo: the sort key is 'pre0200'"
FAULT_LINE = (
    'XML fault in x/020.0.f/f.nfo: the plan reads the values before the fault'
)
UNCHECKED_LINE = "set 'set two' in s/f.nfo: the rule holds no collection"
EPISODE_LINE = "film .nfo with the root 'episodedetails': x/020.0.f/f.nfo"
SET = ('movie', 'set')
NAME = ('movie', 'set', 'name')
SORT_TITLE = ('movie', 'sorttitle')


class FilmNfoTests(TestCase):
    """Unit tests for video_library.nfo.FilmNfo."""

    def setUp(t) -> None:
        t.values = Mock(spec=['root', 'set', 'sort_title', 'fault'])
        t.rule = Mock(
            spec=['order', 'label', 'collection', 'movie'],
            order='020.0',
            label='',
            movie='f',
        )
        t.table = Mock(spec=['set', 'sort_prefix'])
        t.film_nfo = FilmNfo(
            's/f.nfo', 'x/020.0.f/f.nfo', t.values, t.rule, t.table
        )

    def test_notes(t) -> None:
        for name, fault, set_differs, title_differs, expected in (
            ('no value that differs', False, False, False, []),
            ('a set', False, True, False, [SET_LINE]),
            ('a sort title', False, False, True, [SORT_LINE]),
            ('both values', False, True, True, [SET_LINE, SORT_LINE]),
            ('an XML fault', True, False, False, [FAULT_LINE]),
            ('an XML fault and both values', True, True, True,
             [FAULT_LINE, SET_LINE, SORT_LINE]),
        ):  # fmt: skip
            with t.subTest(name):
                t.values.fault = fault
                t.film_nfo._set_differs = set_differs
                t.film_nfo._shown_set = "'set two'"
                t.film_nfo._table_set = 'set one'
                t.film_nfo._sort_title_differs = title_differs
                t.film_nfo._shown_sort_title = "'other'"
                t.film_nfo._sort_key = 'pre0200'
                t.film_nfo._unchecked_values = ''
                t.film_nfo._episode_root = False

                ret = t.film_nfo.notes

                t.assertEqual(ret, expected)

        with t.subTest('values that no table checks'):
            t.values.fault = False
            t.film_nfo._set_differs = False
            t.film_nfo._sort_title_differs = False
            t.film_nfo._unchecked_values = "set 'set two'"
            t.film_nfo._episode_root = False

            ret = t.film_nfo.notes

            t.assertEqual(ret, [UNCHECKED_LINE])

        with t.subTest('an episode root'):
            t.values.fault = True
            t.film_nfo._set_differs = False
            t.film_nfo._sort_title_differs = False
            t.film_nfo._unchecked_values = "set 'set two'"
            t.film_nfo._episode_root = True

            ret = t.film_nfo.notes

            t.assertEqual(ret, [FAULT_LINE, UNCHECKED_LINE, EPISODE_LINE])

    def test__set_differs(t) -> None:
        for name, table_set, held_set, expected in (
            ('the set of the table', 'set one', 'set one', False),
            ('another set', 'set one', 'set two', True),
            ('another case', 'set one', 'Set One', True),
            ('no set in the file', 'set one', '', True),
            ('a set that a fault cuts', 'set one', None, False),
            ('no set in the table', '', 'set two', False),
        ):  # fmt: skip
            with t.subTest(name):
                t.values.set = held_set
                t.film_nfo._table_set = table_set
                t.film_nfo.__dict__.pop('_set_differs', None)

                ret = t.film_nfo._set_differs

                t.assertEqual(ret, expected)

    @patch(f'{SRC}._show', autospec=True)
    def test__shown_set(t, show: Mock) -> None:
        t.values.set = 'set two'

        ret = t.film_nfo._shown_set

        t.assertIs(ret, show.return_value)
        show.assert_called_once_with('set two')

    def test__table_set(t) -> None:
        for name, table_set, expected in (
            ('a set', 'set one', 'set one'),
            ('white space at the ends', ' \tset one\n', 'set one'),
        ):  # fmt: skip
            with t.subTest(name):
                t.table.set = table_set
                t.film_nfo.__dict__.pop('_table_set', None)

                ret = t.film_nfo._table_set

                t.assertEqual(ret, expected)

    def test__sort_title_differs(t) -> None:
        for name, prefix, label, held, expected in (
            ('the sort key', 'pre', '', 'pre0200', False),
            ('another sort title', 'pre', '', 'other', True),
            ('another case', 'pre', '', 'PRE0200', True),
            ('no sort title', 'pre', '', '', True),
            ('a sort title that a fault cuts', 'pre', '', None, False),
            ('the sort key with a suffix', 'pre', '', 'pre0200 a', True),
            ('a copy: the sort key with a suffix', 'pre', 'a', 'pre0200 a',
             False),
            ('a copy: the sort key', 'pre', 'a', 'pre0200', False),
            ('a copy: another sort title', 'pre', 'a', 'other', True),
            ('a copy: a sort title that a fault cuts', 'pre', 'a', None,
             False),
            ('no sort prefix in the table', '', '', 'other', False),
        ):  # fmt: skip
            with t.subTest(name):
                t.table.sort_prefix = prefix
                t.rule.label = label
                t.values.sort_title = held
                t.film_nfo._sort_key = 'pre0200'
                t.film_nfo.__dict__.pop('_sort_title_differs', None)

                ret = t.film_nfo._sort_title_differs

                t.assertEqual(ret, expected)

    @patch(f'{SRC}._show', autospec=True)
    def test__shown_sort_title(t, show: Mock) -> None:
        t.values.sort_title = 'other'

        ret = t.film_nfo._shown_sort_title

        t.assertIs(ret, show.return_value)
        show.assert_called_once_with('other')

    def test__sort_key(t) -> None:
        for name, prefix, expected in (
            ('a prefix', 'pre', 'pre0200'),
            ('white space at the start', ' pre', 'pre0200'),
            ('a dot in the prefix', 'p.re', 'p.re0200'),
        ):  # fmt: skip
            with t.subTest(name):
                t.table.sort_prefix = prefix
                t.film_nfo.__dict__.pop('_sort_key', None)

                ret = t.film_nfo._sort_key

                t.assertEqual(ret, expected)

    @patch(f'{SRC}._show', autospec=True)
    def test__unchecked_values(t, show: Mock) -> None:
        show.side_effect = lambda value: f'<{value}>'
        for name, collection, held_set, sort_title, expected in (
            ('a set and a sort title', '', 'set one', 'title one',
             'set <set one> and sort title <title one>'),
            ('a set', '', 'set one', '', 'set <set one>'),
            ('a sort title beside a cut set', '', None, 'title one',
             'sort title <title one>'),
            ('neither value', '', '', None, ''),
            ('a rule with a collection', 'x', 'set one', 'title one', ''),
        ):  # fmt: skip
            with t.subTest(name):
                t.rule.collection = collection
                t.values.set = held_set
                t.values.sort_title = sort_title
                t.film_nfo.__dict__.pop('_unchecked_values', None)

                ret = t.film_nfo._unchecked_values

                t.assertEqual(ret, expected)

        with t.subTest('a rule without movie'):
            t.rule.collection = ''
            t.rule.movie = ''
            t.values.set = 'set one'
            t.values.sort_title = 'title one'
            t.film_nfo.__dict__.pop('_unchecked_values', None)

            ret = t.film_nfo._unchecked_values

            t.assertEqual(ret, '')

    def test__episode_root(t) -> None:
        for name, movie, root, expected in (
            ('a film', 'f', 'episodedetails', True),
            ('a movie root', 'f', 'movie', False),
            ('a show', '', 'episodedetails', False),
        ):  # fmt: skip
            with t.subTest(name):
                t.rule.movie = movie
                t.values.root = root
                t.film_nfo.__dict__.pop('_episode_root', None)

                ret = t.film_nfo._episode_root

                t.assertEqual(ret, expected)


class ShowTests(TestCase):
    """Unit tests for video_library.nfo._show."""

    def test_quotes_a_value(t) -> None:
        ret = _show('v' * 80)
        t.assertEqual(ret, "'" + 'v' * 80 + "'")

    def test_cuts_a_long_value(t) -> None:
        ret = _show('v' * 81)
        t.assertEqual(ret, "'" + 'v' * 80 + "'...")

    def test_escapes_a_line_break(t) -> None:
        ret = _show('set\ntwo')
        t.assertEqual(ret, "'set\\ntwo'")


class NfoTextTests(TestCase):
    """Unit tests for video_library.nfo.NfoText."""

    def setUp(t) -> None:
        t.nfo_text = NfoText('<movie/>', 'f/film.one.nfo')

    def test_values(t) -> None:
        for name, root in (
            ('a movie root', 'movie'),
            ('an episode root', 'episodedetails'),
            ('no root', ''),
        ):  # fmt: skip
            with t.subTest(name):
                t.nfo_text._outline = Mock(spec=_Outline)
                t.nfo_text._outline.root = root
                t.nfo_text._outline.fault = True
                t.nfo_text._outline.text.return_value = 'pre0100'
                t.nfo_text._set = 'set one'
                t.nfo_text._raw_text = ' '

                ret = t.nfo_text.values

                t.assertEqual(
                    ret,
                    NfoValues(
                        root=root,
                        set='set one',
                        sort_title='pre0100',
                        fault=True,
                        empty=True,
                    ),
                )
                t.nfo_text._outline.text.assert_called_once_with(SORT_TITLE)

    def test__empty(t) -> None:
        for name, text, expected in (
            ('no text', '', True),
            ('white space', ' \t\r\n', True),
            ('NUL bytes', '\0\0', True),
            ('NUL bytes and white space', ' \0\n\0', True),
            ('release text', ' GRP presents\n', False),
        ):  # fmt: skip
            with t.subTest(name):
                t.nfo_text._raw_text = text

                ret = t.nfo_text._empty

                t.assertIs(ret, expected)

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
        for name, text, expected in (
            ('the end and the text of an element',
             '<movie><set>set one</set></movie>\n',
             [call.start('movie', {}), call.start('set', {}),
              call.data('set one'), call.end('set'), call.end('movie')]),
            ('an entity of XML in the text', '<movie>a &amp; b</movie>',
             [call.start('movie', {}), call.data('a & b'),
              call.end('movie')]),
            ('the calls before a fault',
             '<movie><set>set one</set><sorttitle></set></movie>',
             [call.start('movie', {}), call.start('set', {}),
              call.data('set one'), call.end('set'),
              call.start('sorttitle', {})]),
        ):  # fmt: skip
            with t.subTest(name):
                outline.reset_mock()
                t.nfo_text._raw_text = text
                t.nfo_text.__dict__.pop('_outline', None)

                ret = t.nfo_text._outline

                t.assertIs(ret, outline)
                t.assertEqual(outline.mock_calls, expected)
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
                    '.nfo file with a DOCTYPE: f/film.one.nfo'
                    "; give it a rule with action = 'keep' "
                    '(it stays at its path) or '
                    "'remove' (it moves under _removed/) "
                    'above each rule that fits it',
                )
                t.assertEqual(outline.mock_calls, [])

    def test__set(t) -> None:
        for name, texts, expected in (
            ('no name element', {SET: 'set one'}, 'set one'),
            ('a name element', {SET: 'set two', NAME: 'set one'}, 'set one'),
            ('an empty name element', {SET: 'set two', NAME: ''}, ''),
            ('a set that a fault cuts', {SET: None, NAME: 'set one'}, None),
        ):  # fmt: skip
            with t.subTest(name):
                t.nfo_text._outline = Mock(spec=['text', 'holds'])
                t.nfo_text._outline.text.side_effect = texts.get
                t.nfo_text._outline.holds.side_effect = texts.__contains__
                t.nfo_text.__dict__.pop('_set', None)

                ret = t.nfo_text._set

                t.assertEqual(ret, expected)


class OutlineTests(TestCase):
    """Unit tests for video_library.nfo._Outline."""

    def setUp(t) -> None:
        t.outline = _Outline()

    def test_start(t) -> None:
        for name, root, depth, expected in (
            ('the root', '', 0, 'movie'),
            ('an element below the root', 'tvshow', 1, 'tvshow'),
        ):  # fmt: skip
            with t.subTest(name):
                t.outline.root = root
                t.outline._depth = depth
                t.outline._path = ()
                t.outline._texts = {}

                t.outline.start('movie', {})

                t.assertEqual(t.outline.root, expected)
        for name, root, depth, path, element in (
            ('a movie root', '', 0, (), 'movie'),
            ('a set', 'movie', 1, ('movie',), 'set'),
            ('a name element of a set', 'movie', 2, SET, 'name'),
            ('a sort title', 'movie', 1, ('movie',), 'sorttitle'),
        ):  # fmt: skip
            with t.subTest(f'keeps {name}'):
                t.outline.root = root
                t.outline._depth = depth
                t.outline._path = path
                t.outline._texts = {}

                t.outline.start(element, {})

                kept = (*path, element)
                t.assertEqual(t.outline.root, root or element)
                t.assertEqual(t.outline._depth, depth + 1)
                t.assertEqual(t.outline._path, kept)
                t.assertEqual(t.outline._texts, {kept: []})
                t.assertIs(t.outline._text, t.outline._texts[kept])
        for name, root, depth, path, element, texts in (
            ('another root', '', 0, (), 'tvshow', {}),
            ('another element', 'movie', 1, ('movie',), 'title', {}),
            ('a set below another element', 'movie', 2, ('movie',), 'set',
             {}),
            ('a second set', 'movie', 1, ('movie',), 'set',
             {SET: ['set one']}),
            ('a movie element below the root', 'set', 1, (), 'movie', {}),
            ('an episode element below the root', 'movie', 1, ('movie',),
             'episodedetails', {}),
            ('an element below a name element', 'movie', 3, NAME, 'name',
             {}),
        ):  # fmt: skip
            with t.subTest(name):
                t.outline.root = root
                t.outline._depth = depth
                t.outline._path = path
                t.outline._texts = dict(texts)
                t.outline._text = ['text']

                t.outline.start(element, {})

                t.assertEqual(t.outline.root, root or element)
                t.assertEqual(t.outline._depth, depth + 1)
                t.assertEqual(t.outline._path, path)
                t.assertEqual(t.outline._texts, texts)
                t.assertIsNone(t.outline._text)

        with t.subTest('keeps an episode root at the path of a movie root'):
            t.outline.root = ''
            t.outline._depth = 0
            t.outline._path = ()
            t.outline._texts = {}

            t.outline.start('episodedetails', {})

            t.assertEqual(t.outline.root, 'episodedetails')
            t.assertEqual(t.outline._path, ('movie',))
            t.assertEqual(t.outline._texts, {('movie',): []})

    def test_end(t) -> None:
        for name, depth, path, expected, closed in (
            ('a kept element', 2, SET, ('movie',), {SET}),
            ('another element', 3, SET, SET, set()),
            ('another root', 1, (), (), set()),
        ):  # fmt: skip
            with t.subTest(name):
                t.outline._depth = depth
                t.outline._path = path
                t.outline._closed = set()
                t.outline._text = ['text']

                t.outline.end('x')

                t.assertEqual(t.outline._depth, depth - 1)
                t.assertEqual(t.outline._path, expected)
                t.assertEqual(t.outline._closed, closed)
                t.assertIsNone(t.outline._text)

    def test_data(t) -> None:
        for name, text, expected in (
            ('a kept element', ['set'], ['set', ' one']),
            ('another element', None, None),
        ):  # fmt: skip
            with t.subTest(name):
                t.outline._text = text

                t.outline.data(' one')

                t.assertEqual(t.outline._text, expected)

    def test_text(t) -> None:
        for name, path, expected in (
            ('a closed element', SET, 'set one'),
            ('an element that a fault cuts', NAME, None),
            ('no element', SORT_TITLE, ''),
        ):  # fmt: skip
            with t.subTest(name):
                t.outline._texts = {SET: ['\n set', ' one '], NAME: ['set']}
                t.outline._closed = {SET}

                ret = t.outline.text(path)

                t.assertEqual(ret, expected)

    def test_holds(t) -> None:
        for name, path, expected in (
            ('a kept element', SET, True),
            ('an empty kept element', NAME, True),
            ('no element', SORT_TITLE, False),
        ):  # fmt: skip
            with t.subTest(name):
                t.outline._texts = {SET: ['set one'], NAME: []}

                ret = t.outline.holds(path)

                t.assertEqual(ret, expected)

    def test_fault(t) -> None:
        for name, depth, expected in (
            ('no open element', 0, False),
            ('an open element', 2, True),
        ):  # fmt: skip
            with t.subTest(name):
                t.outline._depth = depth

                ret = t.outline.fault

                t.assertEqual(ret, expected)


class RefuseDoctypeTests(TestCase):
    """Unit tests for video_library.nfo._refuse_doctype."""

    def test_raises_value_error(t) -> None:
        with t.assertRaises(ValueError) as caught:
            _refuse_doctype('f/film one.nfo', 'movie', None, None, False)

        t.assertEqual(
            str(caught.exception),
            ".nfo file with a DOCTYPE: 'f/film one.nfo'"
            "; give it a rule with action = 'keep' "
            '(it stays at its path) or '
            "'remove' (it moves under _removed/) "
            'above each rule that fits it',
        )

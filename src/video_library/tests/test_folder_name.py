"""Unit tests for video_library.folder_name."""

from unittest import TestCase
from unittest.mock import Mock, patch

from video_library.folder_name import FolderName, TitleRead, read_title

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
                t.folder_name._loses_title = False

                ret = t.folder_name.words

                t.assertEqual(ret, expected)

        with t.subTest('returns no word for a lost title'):
            vars(t.folder_name).pop('_form', None)
            t.folder_name._slug = '2001'
            t.folder_name._loses_title = True

            ret = t.folder_name.words

            t.assertEqual(ret, '')

    def test__loses_title(t) -> None:
        for text, year, expected in (
            ('2001', '2001', True),
            ('2001', '', False),
            ('show.x.2001', '2001', False),
            ('', '', False),
        ):
            with t.subTest(text, year=year):
                vars(t.folder_name).pop('_loses_title', None)
                t.folder_name._name_read = ('X', year)
                t.folder_name._slug = text

                ret = t.folder_name._loses_title

                t.assertIs(ret, expected)

    @patch(f'{SRC}.clean_title', autospec=True)
    def test__name_read(t, clean_title: Mock) -> None:
        ret = t.folder_name._name_read

        t.assertIs(ret, clean_title.return_value)
        clean_title.assert_called_once_with('Show X (2001)')

    @patch(f'{SRC}.read_title', autospec=True)
    @patch(f'{SRC}.dated_text', autospec=True)
    def test_title_read(t, dated_text: Mock, read_title: Mock) -> None:
        dated_text.return_value = ('Show X', '2001')
        read_title.return_value = TitleRead('Show X', 'Show')

        ret = t.folder_name.title_read

        t.assertEqual(ret, TitleRead('Show X', 'Show', '2001'))
        dated_text.assert_called_once_with('Show X (2001)')
        read_title.assert_called_once_with('Show X')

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
                t.folder_name._loses_title = False

                ret = t.folder_name.year

                t.assertEqual(ret, expected)

        with t.subTest('returns the year beside a lost title'):
            vars(t.folder_name).pop('_form', None)
            t.folder_name._slug = '2001'
            t.folder_name._loses_title = True

            ret = t.folder_name.year

            t.assertEqual(ret, 2001)

    @patch(f'{SRC}.clean_title', autospec=True)
    def test_misreading(t, clean_title: Mock) -> None:
        for label, name, read, misreading in (
            ('a cut word', 'tale.3d.2001', ('tale', '2001'), "'tale' 2001"),
            ('no year', 'tale.3d.1895', ('tale', ''), "'tale'"),
            ('the whole name', 'tale.two.2001', ('tale two', '2001'), ''),
            ('a year word', 'tale.1895', ('tale 1895', ''), ''),
            ('another year', 'x.2001.1895', ('x', '2001'), "'x' 2001"),
            ('no sample', 'x.samples.2001', ('x samples', '2001'), ''),
        ):
            with t.subTest(label):
                clean_title.return_value = read

                ret = FolderName(name).misreading

                t.assertEqual(ret, misreading)
                clean_title.assert_any_call(f'{name}.mkv')

        with t.subTest('a sample'):
            ret = FolderName('x.sample.2001').misreading

            t.assertEqual(ret, 'nothing')

    def test_misread_title(t) -> None:
        for label, title, year, text, expected in (
            ('a cut name', 'show', '', 'show.3d', 'show'),
            ('a cut name with a year', 'show', '2001', 'show.3d.2001', 'show'),
            ('the whole name', 'show x', '', 'show.x', ''),
            (
                'the whole name with a year',
                'show x',
                '2001',
                'show.x.2001',
                '',
            ),
        ):
            with t.subTest(label):
                vars(t.folder_name).pop('_form', None)
                t.folder_name._name_read = (title, year)
                t.folder_name._slug = text
                t.folder_name._loses_title = False

                ret = t.folder_name.misread_title

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.clean_title', autospec=True)
    def test_forms(t, clean_title: Mock) -> None:
        with t.subTest('returns each title that the name can hold'):
            clean_title.return_value = ('Show_X', '2001')
            t.folder_name._slug = 'show.x.1080p.2001'
            t.folder_name._loses_title = False

            ret = t.folder_name.forms

            t.assertEqual(
                ret, {'showx1080p2001', 'showx1080p', 'showx', 'showx2001'}
            )
            clean_title.assert_called_once_with('Show X (2001)')

        with t.subTest('holds the words that Kodi cuts before the year'):
            t.folder_name.title_read = TitleRead('Show X Pal', 'Show', '2001')

            ret = t.folder_name.forms

            t.assertIn('showxpal', ret)

        with t.subTest('leaves the year word out for a lost title'):
            vars(t.folder_name).pop('_form', None)
            t.folder_name._slug = '2001'
            t.folder_name._loses_title = True

            ret = t.folder_name.forms

            t.assertEqual(ret, {''})

    @patch(f'{SRC}.without_article', autospec=True)
    @patch(f'{SRC}.clean_title', autospec=True)
    def test_differs_by_article(
        t, clean_title: Mock, without_article: Mock
    ) -> None:
        without_article.side_effect = lambda text: text.removeprefix('the.')
        for label, name, read, title, year, expected in (
            ('drops the article', 'x.2001', ('X', '2001'), 'the.x', 2001, True),
            ('tells another year', 'x.2001', ('X', '2001'), 'the.x', 2011, False),
            ('fits a title without a year', 'x.2001', ('X', '2001'), 'the.x', None, True),
            ('fits a name without a year', 'x', ('X', ''), 'the.x', 2001, True),
            ('reads the year word as a word', 'x.2049', ('X', '2049'), 'the.x.2049', 2001, True),
            ('reads a name with a suffix', 'x.2001.1080p', ('x', '2001'), 'the.x', 2001, True),
            ('tells another title', 'y.2001', ('Y', '2001'), 'the.x', 2001, False),
        ):  # fmt: skip
            with t.subTest(label):
                clean_title.return_value = read
                folder_name = FolderName(name)

                ret = folder_name.differs_by_article({title}, year)

                t.assertIs(ret, expected)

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


class ReadTitleTests(TestCase):
    """Unit tests for video_library.folder_name.read_title."""

    @patch(f'{SRC}.kept_title', autospec=True)
    def test_titles(t, kept_title: Mock) -> None:
        for label, text, kept, expected in (
            ('no cut word', 'Tale.Two', 'Tale Two', ('Tale Two', '')),
            ('a cut word', 'Tale.Extended', 'Tale', ('Tale Extended', 'Tale')),
            ('a 3D part', 'Tale.3D.HSBS', 'Tale', ('Tale', '')),
            ('a half layout', 'Tale.3D.Half-SBS', 'Tale', ('Tale', '')),
            (
                'the old order after a cut word',
                'Tale.Extended.SBS.3D',
                'Tale',
                ('tale extended', 'Tale'),
            ),
            (
                'a layout word that Kodi keeps',
                'Tale.Tab.3D',
                'Tale Tab',
                ('Tale Tab 3D', 'Tale Tab'),
            ),
            (
                'a word of titles behind a cut word',
                'Tale.Extended.Half.Tab.3D',
                'Tale',
                ('Tale Extended Half Tab 3D', 'Tale'),
            ),
            (
                'an over-under word of titles behind a cut word',
                'Tale.Extended.OU.3D',
                'Tale',
                ('Tale Extended OU 3D', 'Tale'),
            ),
            (
                'a joined half layout behind a cut word',
                'Tale.Extended.HTab.3D',
                'Tale',
                ('tale extended', 'Tale'),
            ),
            (
                'a joined half over-under layout behind a cut word',
                'Tale.Extended.HOU.3D',
                'Tale',
                ('tale extended', 'Tale'),
            ),
            ('a kept title without a word', '!!.Limited', '!!', ('!!', '')),
            (
                'a cut word before a 3D part',
                'Tale-X.Extended.3D-HTAB',
                'Tale-X',
                ('tale-x extended', 'Tale-X'),
            ),
            ('no layout', 'Tale.3D', 'Tale', ('Tale 3D', 'Tale')),
            (
                'a 3D part that starts the title',
                'Tab-3D Tale',
                'Tab',
                ('Tab-3D Tale', 'Tab'),
            ),
        ):
            with t.subTest(label):
                kept_title.return_value = kept

                ret = read_title(text)

                t.assertEqual(ret, TitleRead(*expected))
                kept_title.assert_called_with(text)

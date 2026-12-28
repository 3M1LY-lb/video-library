from unittest import TestCase
from unittest.mock import Mock, create_autospec, patch

from video_library import episode_rules

SRC = 'video_library.episode_rules'


def placement_of(
    season: int | None = None, episode: int | None = None, count: int = 1
) -> Mock:
    """Return a double of the placement of a video with the code of
    `season` and `episode` and `count` episodes."""
    return Mock(
        spec=['season', 'episode', 'episode_count', 'title'],
        season=season,
        episode=episode,
        episode_count=count,
        title='b.tale',
    )


class EpisodeRulesTests(TestCase):
    """Unit tests for video_library.episode_rules.EpisodeRules."""

    def setUp(t) -> None:
        t.entry = Mock(
            spec=['title', 'episodes'],
            title='Show X',
            episodes={(1, 1): 'Pilot One'},
        )
        t.placement = create_autospec(lambda path: None)
        t.placement.return_value = placement_of(1, 1)
        t.codes = create_autospec(lambda path: None)
        t.rules = episode_rules.EpisodeRules(
            t.entry,
            show_keys='show\n',
            placement=t.placement,
            codes=t.codes,
        )

    @patch.object(episode_rules.EpisodeRules, 'whole_title', autospec=True)
    def test_title(t, whole_title: Mock) -> None:
        for label, code, whole, title in (
            ('the shared title', (1, 1), 'Whole', 'Whole'),
            ('no title of any episode', (1, 1), '', ''),
            ('the title of the first episode', (1, 1), None, 'Pilot One'),
            ('an episode that the cache lacks', (1, 3), None, None),
        ):
            with t.subTest(label):
                whole_title.reset_mock()
                t.placement.return_value = placement_of(*code)
                whole_title.return_value = whole

                ret = t.rules.title('a.mkv')

                t.assertEqual(ret, title)
                whole_title.assert_called_with(t.rules, 'a.mkv')
        t.placement.assert_called_with('a.mkv')

        with t.subTest('a video without an episode code'):
            t.placement.return_value = placement_of()
            whole_title.return_value = 'Whole'

            ret = t.rules.title('a.mkv')

            t.assertIsNone(ret)

    @patch(f'{SRC}.WholeTitle', autospec=True)
    def test_whole_title(t, WholeTitle: Mock) -> None:
        WholeTitle.return_value = Mock(spec=['text'], text='Whole')
        t.codes.return_value = [(1, 1), (1, 2)]

        ret = t.rules.whole_title('a.mkv')

        t.assertEqual(ret, 'Whole')
        t.codes.assert_called_once_with('a.mkv')
        WholeTitle.assert_called_once_with(['Pilot One', None])

    def test_episodes(t) -> None:
        ret = t.rules.episodes
        t.assertEqual(ret, {(1, 1): 'Pilot One'})

    @patch(f'{SRC}.label_key', autospec=True, side_effect='<{}>'.format)
    @patch(f'{SRC}.toml_value', autospec=True, side_effect='<{}>'.format)
    @patch.object(
        episode_rules.EpisodeRules,
        '_count_key',
        autospec=True,
        return_value='count\n',
    )
    def test_keys(
        t, _count_key: Mock, toml_value: Mock, label_key: Mock
    ) -> None:
        with t.subTest('default parameters'):
            ret = t.rules.keys('a.mkv', 'A', '3d.tab')

            t.assertEqual(ret, 'show\ntitle = <A>\ncount\n<3d.tab>')
            _count_key.assert_called_once_with(t.rules, 'a.mkv')

        for label, title, part, line in (
            ('no title', None, 0, ''),
            ('an empty title', '', 0, 'title = <>\n'),
            ('a part', 'A', 2, 'title = <A>\npart = 2\n'),
        ):
            with t.subTest(label):
                ret = t.rules.keys('a.mkv', title, '', part)

                t.assertEqual(ret, f'show\n{line}count\n<>')

    def test__count_key(t) -> None:
        for label, kept, held, line in (
            ('a kept count', 2, 3, 'episode_count = 2\n'),
            ('a comment', 1, 3, '# episode_count = 3\n'),
            ('1 episode', 1, 1, ''),
        ):
            with t.subTest(label):
                t.placement.return_value = placement_of(1, 1, kept)
                t.codes.return_value = [(1, 1)] * held

                ret = t.rules._count_key('a.mkv')

                t.assertEqual(ret, line)
        t.placement.assert_called_with('a.mkv')
        t.codes.assert_called_with('a.mkv')

    @patch(f'{SRC}.label_beside', autospec=True, return_value='3d.tab')
    def test_label(t, label_beside: Mock) -> None:
        with t.subTest('no label without a title in the rule'):
            ret = t.rules.label('shows/x/a.mkv', None)
            t.assertEqual(ret, '')

        with t.subTest('the label beside the titles'):
            ret = t.rules.label('shows/x/a.mkv', 'A')

            t.assertEqual(ret, '3d.tab')
            label_beside.assert_called_once_with(
                'shows/x/a.mkv', ('Show X', 'A')
            )

        with t.subTest('the whole label of a library name'):
            ret = t.rules.label('shows/x/x.s01e01.a.copy1.3d.tab.mkv', 'A')
            t.assertEqual(ret, 'copy1.3d.tab')


class LabelKeyTests(TestCase):
    """Unit tests for video_library.episode_rules.label_key."""

    def test_label_key(t) -> None:
        for label, name_label, expected in (
            ('a label', '3d.tab', 'label = "3d.tab"\n'),
            ('no label', '', ''),
        ):
            with t.subTest(label):
                ret = episode_rules.label_key(name_label)
                t.assertEqual(ret, expected)


class LabelBesideTests(TestCase):
    """Unit tests for video_library.episode_rules.label_beside."""

    def test_label_beside(t) -> None:
        for label, name, titles, expected in (
            ('the label of the name', 'X.S01E01.3D.Tab', ('X',), '3d.tab'),
            ('no label of a plain name', 'X.S01E01', ('X',), ''),
            ('no label from a title', '3D.Tab.S01E01', ('3D Tab',), ''),
            (
                'the label after a title',
                '3D.Tab.S01E01.3D.Tab',
                ('3D Tab',),
                '3d.tab',
            ),
            (
                'the label after 2 titles',
                '3D.Tab.S01E01.A.3D.Sbs.3D.Hsbs',
                ('3D Tab', 'A 3D SBS'),
                '3d.hsbs',
            ),
            (
                'the label of a name without the title',
                'X.S01E01.3D.Hsbs',
                ('X', 'A 3D Tab'),
                '3d.hsbs',
            ),
            (
                'no label from a word of a title that the name lacks',
                'X.S01E01.3D.Tab',
                ('X', 'A 3D Tab'),
                '',
            ),
            (
                'no label from a layout word of a title',
                'The.Tab.3D.1080p',
                ('The Tab',),
                '',
            ),
            (
                'the label in brackets',
                'X.S01E01.[3D][HSBS]',
                ('X',),
                '3d.hsbs',
            ),
        ):
            with t.subTest(label):
                ret = episode_rules.label_beside(
                    f'shows/3d.ou/{name}.mkv', titles
                )
                t.assertEqual(ret, expected)


class UntitledTests(TestCase):
    """Unit tests for video_library.episode_rules.untitled."""

    def test_untitled(t) -> None:
        for label, name, titles, expected in (
            ('no title', 'X.S01E01.H-SBS', ('',), 'x.s01e01.h.sbs.mkv'),
            (
                'a title of whole words',
                'Tabs.Tab.3D',
                ('Tab',),
                'tabs.x.3d.mkv',
            ),
            ('a title once', 'Tab.Tab.3D', ('Tab',), 'x.tab.3d.mkv'),
            ('a title with signs', "The.Tab's.3D", ("The Tab's",), 'x.3d.mkv'),
            ('a title with a hyphen', 'A.B.3D', ('A-B',), 'x.3d.mkv'),
        ):
            with t.subTest(label):
                ret = episode_rules.untitled(f'shows/y/{name}.mkv', titles)
                t.assertEqual(ret, expected)


class WithoutTitleTests(TestCase):
    """Unit tests for video_library.episode_rules._without_title."""

    def test__without_title(t) -> None:
        for label, words, title, expected in (
            ('the first copy', 'the.tab.3d.tab', 'the.tab', 'x.3d.tab'),
            ('no part of a word', 'tabs.a', 'tab', 'tabs.a'),
            (
                'each layout word of a title in other words',
                'tale.and.tab.3d.tab',
                'tale.tab',
                'tale.and.x.3d.x',
            ),
            ('a half form', 'htab.tale', 'the.htab.tale', 'x.tale'),
            ('no other word', 'tale.3d.sbs', 'the.3d.tale', 'tale.3d.sbs'),
        ):
            with t.subTest(label):
                ret = episode_rules._without_title(words, title)
                t.assertEqual(ret, expected)


class LabelLeadTests(TestCase):
    """Unit tests for video_library.episode_rules._label_lead."""

    def test__label_lead(t) -> None:
        for words, title, expected in (
            ('a.b.copy1.3d.tab', 'a.b', 'copy1'),
            ('a.b.x.ja.hsbs.3d', 'a.b', 'x.ja'),
            ('a.b.3d.tab', 'a.b', ''),
            ('a.c.copy1.3d.tab', 'a.b', ''),
            ('a.b.copy1', 'a.b', ''),
            ('a.b.3d.sbs.c.3d.tab', 'a.b', ''),
            ('a.copy1.3d.tab', '', ''),
        ):
            with t.subTest(words):
                ret = episode_rules._label_lead(words, title)
                t.assertEqual(ret, expected)


class LibraryWordsTests(TestCase):
    """Unit tests for video_library.episode_rules.library_words."""

    def test_library_words(t) -> None:
        for name, expected in (
            ('x.s01e01.pilot.one.3d.tab.mkv', 'pilot.one.3d.tab'),
            ('x.y-z.s01e01-e02.a.mkv', 'a'),
            ('x.s01e01.mkv', ''),
            ('X.S01E01.Pilot.mkv', ''),
            ('x.pilot.mkv', ''),
        ):
            with t.subTest(name):
                ret = episode_rules.library_words(f'shows/x/{name}')
                t.assertEqual(ret, expected)


class HandKeysTests(TestCase):
    """Unit tests for video_library.episode_rules.hand_keys."""

    def test_hand_keys(t) -> None:
        for words, expected in (
            ('the.first.3d.tab', ('the.first', '3d.tab')),
            ('the.first.hsbs.3d', ('the.first', '3d.hsbs')),
            ('hsbs.3d', ('', '')),
            ('3d.hsbs', ('', '')),
            ('the.3d.tab.3d.hsbs', ('', '')),
            ('the.first', ('', '')),
            ('3d.tab.the.first', ('', '')),
            ('3d.3d.tab', ('', '')),
            ('3d-tab.3d.tab', ('', '')),
        ):
            with t.subTest(words):
                ret = episode_rules.hand_keys(words)
                t.assertEqual(ret, expected)

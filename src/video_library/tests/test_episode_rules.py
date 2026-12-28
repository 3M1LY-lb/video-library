from unittest import TestCase
from unittest.mock import Mock, call, create_autospec, patch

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
        t.new_title = create_autospec(lambda path: None)
        t.rules = episode_rules.EpisodeRules(
            t.entry,
            show='x',
            show_keys='show\n',
            videos=['a.mkv', 's1/a.mkv'],
            placement=t.placement,
            codes=t.codes,
            new_title=t.new_title,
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

    @patch.object(
        episode_rules.EpisodeRules, 'label', autospec=True, return_value=''
    )
    @patch(f'{SRC}.untitled', autospec=True)
    def test_label_case_of_a_bare_word(t, untitled: Mock, label: Mock) -> None:
        path = 'shows/x/s1/a.mkv'
        for name, words, title, case in (
            ('a word 3d without a label', 'x.3d.a', 'A', 'label-form'),
            ('no title for a rule', 'x.3d.a', '', 'label-title'),
            ('a 3D part in the title', 'x.3d.a', '3D Tab', 'label-part'),
            ('a word that holds 3d', 'x.3dx.a', 'A', ''),
            ('an episode outside the cache', 'x.3d.a', None, ''),
        ):
            with t.subTest(name):
                untitled.return_value = words

                ret = t.rules.label_case(path, title)

                t.assertEqual(ret, case)
                if title is not None:
                    untitled.assert_called_with(path, ('Show X', title))

    @patch.object(
        episode_rules.EpisodeRules, 'label', autospec=True, return_value=''
    )
    @patch(f'{SRC}._hides_label', autospec=True, return_value=True)
    def test_label_case_of_a_hidden_label(
        t, _hides_label: Mock, label: Mock
    ) -> None:
        path = 'shows/x/s1/a.mkv'
        for title, case in (
            ('3D Tab', 'label-part'),
            ('Tab', 'label-form'),
            ('3D', 'label-form'),
            ('3D-Tab', 'label-form'),
        ):
            with t.subTest(title):
                ret = t.rules.label_case(path, title)

                t.assertEqual(ret, case)
                _hides_label.assert_called_with(path, ('Show X', title))

    @patch.object(episode_rules.EpisodeRules, '_labelled_code', autospec=True)
    @patch.object(episode_rules.EpisodeRules, 'label', autospec=True)
    def test_label_case(t, label: Mock, _labelled_code: Mock) -> None:
        code = (1, 1, 1, 'a', '3d.hsbs')
        path = 'shows/x/s1/a.mkv'
        _labelled_code.return_value = code
        for name, name_label, title, show, count, case in (
            ('no case without a label', '', '', '3d.tab', 2, ''),
            ('no case of 1 3D copy', '3d.hsbs', 'A B', 'x', 1, ''),
            ('no title', '3d.hsbs', '', 'x', 1, 'label-title'),
            ('a title of no word', '3d.hsbs', '\u7b2c', 'x', 1, 'label-title'),
            ('a 3D part in the title', '3d.hsbs', '3D Tab', 'x', 1,
             'label-part'),
            ('a 3D part in the show', '3d.hsbs', 'A', '3d.tab', 1,
             'label-part'),
            ('words of the show and of the title', '3d.hsbs', 'Tab', 'x.3d',
             1, ''),
            ('3D at the start of the title', '3d.hsbs', '3D Tale', 'x', 1,
             ''),
            ('3D at the start of the show', '3d.hsbs', 'A', '3d', 1, ''),
            ('2 copies of 1 layout', '3d.hsbs', 'A', 'x', 2, 'label-twice'),
        ):  # fmt: skip
            with t.subTest(name):
                label.reset_mock()
                label.return_value = name_label
                t.rules._show = show
                t.rules._label_counts = {code: count}

                ret = t.rules.label_case(path, title)

                t.assertEqual(ret, case)
                label.assert_called_once_with(t.rules, path, title)
        _labelled_code.assert_called_with(t.rules, path)

    def test_title_case(t) -> None:
        for name, show, title, case in (
            ('a title of words', 'x', 'A B', ''),
            ('no title', 'x', '', 'label-title'),
            ('a title of no word', 'x', '\u7b2c', 'label-title'),
            ('a 3D part in the title', 'x', '3D Tab', 'label-part'),
            ('a 3D part in the show', '3d.tab', 'A', 'label-part'),
        ):
            with t.subTest(name):
                t.rules._show = show

                ret = t.rules.title_case(title)

                t.assertEqual(ret, case)

    @patch.object(episode_rules.EpisodeRules, '_labelled_code', autospec=True)
    def test__label_counts(t, _labelled_code: Mock) -> None:
        code = (1, 1, 1, 'a', '3d.tab')
        _labelled_code.return_value = code

        ret = t.rules._label_counts

        t.assertEqual(ret, {code: 2})
        t.assertEqual(
            _labelled_code.mock_calls,
            [call(t.rules, 'a.mkv'), call(t.rules, 's1/a.mkv')],
        )

    @patch.object(
        episode_rules.EpisodeRules,
        'label',
        autospec=True,
        return_value='3d.tab',
    )
    def test__labelled_code(t, label: Mock) -> None:
        t.placement.return_value = placement_of(1, 2, 3)
        for title, words in (('A Tale', 'a.tale'), (None, '')):
            with t.subTest(title):
                t.new_title.return_value = title

                ret = t.rules._labelled_code('a.mkv')

                t.assertEqual(ret, (1, 2, 3, words, '3d.tab'))
                t.placement.assert_called_with('a.mkv')
                t.new_title.assert_called_with('a.mkv')
                label.assert_called_with(t.rules, 'a.mkv', title)

    @patch(f'{SRC}.holds_sub_episode', autospec=True)
    @patch(
        f'{SRC}.episode_codes', autospec=True, return_value=[(1, 2), (1, 3)]
    )
    def test_is_sub_episode(
        t, episode_codes: Mock, holds_sub_episode: Mock
    ) -> None:
        for label, title, name in (
            ('reads the name of a title', '5 Tales', 'x.s1e2e3.5.tales'),
            ('reads the words of the old name', None, 'x.s1e2e3.b.tale'),
        ):
            with t.subTest(label):
                ret = t.rules.is_sub_episode('a.mkv', title)

                t.assertEqual(ret, holds_sub_episode.return_value)
                holds_sub_episode.assert_called_with(f'{name}.mkv')
        t.placement.assert_called_with('a.mkv')
        episode_codes.assert_called_with(t.placement.return_value)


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


class HidesLabelTests(TestCase):
    """Unit tests for video_library.episode_rules._hides_label."""

    def test__hides_label(t) -> None:
        for label, words, titles, hides in (
            ('a show title', 'pilot.3d.tab', ('3D Tab', 'Pilot'), True),
            ('an episode title', 'hand.3d.tab', ('X', '3D Tab'), True),
            ('the old order', 'hand.tab.3d', ('X', 'Tab 3D'), True),
            ('a title of 1 word', 'hand.3d.tab', ('X', '3D'), True),
            ('a hyphen in the show', 'a.3d.tab', ('3D-Tab', 'A'), True),
            ('a hyphen in the episode', 'a.3d.tab', ('X', '3D-Tab'), True),
            ('a longer one', 'the.3d.tab', ('X', 'The 3D-Tab'), False),
            ('the title alone', '3d.tab', ('X', '3D Tab'), False),
            ('the title in the old order', 'tab.3d', ('X', 'Tab 3D'), False),
            ('a longer title', 'the.3d.tab', ('X', 'The 3D Tab'), False),
            ('no label', 'pilot', ('3D Tab', 'Pilot'), False),
            ('other titles', 'hand.3d.tab', ('X', '', 'Pilot'), False),
        ):
            with t.subTest(label):
                path = f'shows/x/x.s01e01.{words}.mkv'

                ret = episode_rules._hides_label(path, titles)

                t.assertEqual(ret, hides)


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


class GivenWordsTests(TestCase):
    """Unit tests for video_library.episode_rules.given_words."""

    def test_given_words(t) -> None:
        for label, title, words in (
            ('the form of a title', 'A Tale', 'a.tale'),
            ('no words of an empty title', '', ''),
            ('the words of the old name', None, 'b.tale'),
        ):
            with t.subTest(label):
                ret = episode_rules.given_words(placement_of(1, 1), title)
                t.assertEqual(ret, words)

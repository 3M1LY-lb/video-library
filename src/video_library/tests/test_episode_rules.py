from unittest import TestCase

from video_library import episode_rules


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

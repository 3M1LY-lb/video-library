from unittest import TestCase
from unittest.mock import Mock, patch

from video_library import held_copies
from video_library.held_copies import HeldName

SRC = 'video_library.held_copies'


def copies_of(
    words: dict[str, str],
    title: str | None = None,
    *,
    keeps_titles: bool = False,
) -> held_copies.HeldCopies:
    """Return the copies with the words `words`, each with the rule title
    `title`. `plan` reads the same words as their titles."""
    return held_copies.HeldCopies(
        words, dict.fromkeys(words, title), words, keeps_titles=keeps_titles
    )


class HeldCopiesTests(TestCase):
    """Unit tests for video_library.held_copies.HeldCopies."""

    @patch.object(held_copies.HeldCopies, '_fits', autospec=True)
    def test_names(t, fits: Mock) -> None:
        fits.side_effect = lambda _, path: path != 'long'
        plain, cut = HeldName('tale', ''), HeldName('tale', 'cut')
        for label, splits, expected in (
            ('names 2 copies', {'a': plain, 'b': cut},
             {'a': plain, 'b': cut}),
            ('names no copies of 1 path in 2 letter cases',
             {'a': cut, 'A': plain}, {}),
            ('names no copy without a second one', {'a': cut}, {}),
            ('names no copies of 1 new name',
             {'a': plain, 'b': cut, 'c': cut}, {'a': plain}),
            ('names no copy of a long new name', {'a': plain, 'long': cut},
             {'a': plain}),
        ):  # fmt: skip
            with t.subTest(label):
                copies = copies_of(dict.fromkeys(splits, ''))
                copies._splits = copies._new_names = splits

                ret = copies.names

                t.assertEqual(ret, expected)

    def test__fits(t) -> None:
        path = 'x/show.x.s01e01.tale.cut.mkv'
        for label, name, expected in (
            ('a name of 255 bytes', HeldName('a' * 233, 'cut'), True),
            ('a name of 256 bytes', HeldName('a' * 234, 'cut'), False),
            ('a plain name of 255 bytes', HeldName('a' * 237, ''), True),
        ):
            with t.subTest(label):
                copies = copies_of({path: 'tale.cut'})
                copies._new_names = {path: name}

                ret = copies._fits(path)

                t.assertIs(ret, expected)

    @patch.object(held_copies.HeldCopies, '_new_name', autospec=True)
    def test__new_names(t, new_name: Mock) -> None:
        copies = copies_of({})
        copies._splits = {'a': HeldName('tale', 'cut')}

        ret = copies._new_names

        t.assertEqual(ret, {'a': new_name.return_value})
        new_name.assert_called_once_with(copies, 'a')

    def test__new_name(t) -> None:
        name, bare = HeldName('tale', 'cut'), HeldName('', 'cut')
        other = HeldName('other', 'cut')
        for label, held, title, keeps, expected in (
            ('takes the title of the rule', name, 'Other', False, other),
            ('takes the title of the old name', name, None, False, name),
            ('takes the held title', name, 'Other', True, name),
            ('takes the rule without a held title', bare, 'Other', True,
             other),
        ):  # fmt: skip
            with t.subTest(label):
                copies = copies_of({'a': ''}, title, keeps_titles=keeps)
                copies._splits = {'a': held}

                ret = copies._new_name('a')

                t.assertEqual(ret, expected)

    @patch.object(held_copies.HeldCopies, '_split', autospec=True)
    @patch.object(held_copies.HeldCopies, '_keeps_3d', autospec=True)
    def test__splits(t, keeps_3d: Mock, split: Mock) -> None:
        keeps_3d.side_effect = lambda _, path: path == '3d'
        split.side_effect = lambda _, path: None if path == 'none' else path
        copies = copies_of({'a': 'a', '3d': 'a.3d', 'none': 'b', 'old': ''})

        ret = copies._splits

        t.assertEqual(ret, {'a': 'a'})

    def test__keeps_3d(t) -> None:
        for label, words, title, keeps, expected in (
            ('beside the title of the rule', 'a.3d.hsbs', 'A', False, True),
            ('beside a held title', 'a.3d.hsbs', None, True, True),
            ('not without a title', 'a.3d.hsbs', None, False, False),
            ('not without a 3D label', 'a.extended', 'A', False, False),
        ):
            with t.subTest(label):
                copies = copies_of({'a': words}, title, keeps_titles=keeps)

                ret = copies._keeps_3d('a')

                t.assertIs(ret, expected)

    @patch(f'{SRC}._is_release', autospec=True)
    @patch.object(held_copies.HeldCopies, '_starts', autospec=True)
    def test__split(t, starts_of: Mock, is_release: Mock) -> None:
        for label, words, starts, release, expected in (
            ('gives the rest', 'tale.cut', ['tale.'], False,
             HeldName('tale', 'cut')),
            ('gives the plain copy', 'tale', ['tale.'], False,
             HeldName('tale', '')),
            ('takes the first start', 'tale.big.cut', ['tale.big.', 'tale.'],
             False, HeldName('tale.big', 'cut')),
            ('takes a start of whole words', 'tales.cut', ['tale.'], False,
             None),
            ('gives no label for a release word', 'tale.cut', ['tale.'], True,
             None),
            ('gives no label that a rule refuses', 'tale.big-cut', ['tale.'],
             False, None),
            ('keeps a copy label after a release word', 'tale.cut.copy2',
             ['tale.'], True, HeldName('tale.cut', 'copy2')),
            ('keeps a copy label without a start', 'tale.copy2', [], False,
             HeldName('tale', 'copy2')),
            ('gives no label without a start', 'tale', [], False, None),
        ):  # fmt: skip
            with t.subTest(label):
                is_release.return_value = release
                starts_of.return_value = starts
                copies = copies_of({'a': words})

                ret = copies._split('a')

                t.assertEqual(ret, expected)

    def test__starts(t) -> None:
        for label, title, keeps, shared, expected in (
            ('the title of the rule first', 'Tale One', False, 'tale',
             ['tale.one.', 'tale.']),
            ('the shared words without a title', None, False, 'tale',
             ['tale.']),
            ('nothing without shared words', None, False, '', []),
            ('nothing for a title without words', '\u3042', False, 'tale',
             []),
            ('the shared words of held titles', '\u3042', True, 'tale',
             ['tale.']),
        ):  # fmt: skip
            with t.subTest(label):
                copies = copies_of({'a': ''}, title, keeps_titles=keeps)
                copies._shared_words = shared

                ret = copies._starts('a')

                t.assertEqual(ret, expected)

    @patch.object(held_copies.HeldCopies, '_own_words', autospec=True)
    def test__shared_words(t, own_words: Mock) -> None:
        own_words.side_effect = lambda _, path: path
        for label, words, expected in (
            ('the first words', ['a.tale.cut', 'a.tale', 'a.tale.b'],
             'a.tale'),
            ('whole words', ['tale', 'tales'], ''),
            ('no words of 2 titles', ['story.cut', 'tale.cut'], ''),
            ('the words of 2 copies', ['tale.cut', '', 'tale'], 'tale'),
            ('no words of 1 copy', ['tale.cut', ''], ''),
        ):  # fmt: skip
            with t.subTest(label):
                copies = copies_of(dict.fromkeys(words, 'held'))

                ret = copies._shared_words

                t.assertEqual(ret, expected)

    def test__own_words(t) -> None:
        for label, words, read, title, keeps, expected in (
            ('the title that plan reads', 'tale.cut', 'tale', None, False,
             'tale'),
            ('the words of a held title', 'tale.cut', 'tale', None, True,
             'tale.cut'),
            ('the title that plan reads from another name', '', 'tale', None,
             True, 'tale'),
            ('the words beside the title of the rule', 'story.cut', 'story',
             'Tale', False, 'story.cut'),
            ('nothing for another name beside the title of the rule', '',
             'tale.two', 'Tale', False, ''),
            ('the words before a 3D label', 'tale.3d.hou', 'tale.3d.hou',
             None, False, 'tale'),
            ('nothing before a 3D label alone', '3d.hou', '3d.hou', None,
             False, ''),
            ('a word 3d without a layout', 'tale.3d.cut', 'tale.3d', None,
             False, 'tale.3d'),
            ('a word 3d before a 3D label', 'tale.3d.two.3d.hou',
             'tale.3d.two.3d.hou', None, False, 'tale.3d.two'),
            ('a word that starts with 3d before a 3D label',
             'tale.3days.3d.hou', 'tale.3days.3d.hou', None, False,
             'tale.3days'),
            ('the words before a 3D label beside the title of the rule',
             'story.3d.hou', 'story.3d.hou', 'Tale', False, 'story'),
            ('the words of a held title before a 3D label', 'tale.3d.hou',
             'tale.3d.hou', None, True, 'tale'),
            ('nothing for a held title before a 3D label', 'story.3d.hou',
             'story.3d.hou', 'Tale', True, ''),
            ('no copy label', 'tale.copy2', 'tale.copy2', None, False,
             'tale'),
            ('nothing for a copy label alone', 'copy2', 'copy2', None, False,
             ''),
            ('nothing for the title of the rule', 'tale.copy2', 'tale.copy2',
             'Tale', True, ''),
        ):  # fmt: skip
            with t.subTest(label):
                copies = copies_of({'a': words}, title, keeps_titles=keeps)
                copies._read_titles = {'a': read}

                ret = copies._own_words('a')

                t.assertEqual(ret, expected)


class IsReleaseTests(TestCase):
    """Unit tests for video_library.held_copies._is_release."""

    @patch(f'{SRC}.ReleaseName', autospec=True)
    def test_name(t, ReleaseName: Mock) -> None:
        for label, group, source, claims, expected in (
            ('no release word', '', '', {}, False),
            ('a resolution alone', '', '', {'resolution': '1080p'}, False),
            ('a group', 'GRP', '', {}, True),
            ('a source', '', 'x', {}, True),
            ('a stream claim', '', '', {'video': 'x', 'resolution': 'y'},
             True),
        ):  # fmt: skip
            with t.subTest(label):
                name = ReleaseName.return_value
                name.group, name.source, name.claims = group, source, claims

                ret = held_copies._is_release('tale.cut')

                t.assertIs(ret, expected)
                ReleaseName.assert_called_with('s01e01.tale.cut')


class IsLabelTests(TestCase):
    """Unit tests for video_library.held_copies._is_label."""

    def test_label(t) -> None:
        for label, expected in (
            ('', True),
            ('extended', True),
            ('extended.cut', True),
            ('1080p', True),
            ('extended-cut', False),
            ('extended.3d', False),
            ('sample', False),
            ('cut.part2', False),
        ):
            with t.subTest(label):
                ret = held_copies._is_label(label)

                t.assertIs(ret, expected)


class NamesNoCopyTests(TestCase):
    """Unit tests for video_library.held_copies._names_no_copy."""

    def test_label(t) -> None:
        for names, expected in (
            (('part2', 'cd2', 'pt2', 'disc1', 'cut.dvd.1'), True),
            (('trailer', 'samples', 'behind.the.scenes', 'cut.trailer'), True),
            (('part.ii', 'cdiv', 'cut.pt.two', 'disc.three'), True),
            (('e02', 'cut.e02', '1x02', 's01e02'), True),
            (('ep02', 'episode.2', 'cut.episode2', 'e02a'), True),
            (('extended', 'ja', 'copy2', '1080p', 'take2', 'cut.2001'), False),
            (('dvd.commentary', 'trailers.cut', 'the.scenes'), False),
            (('pt.br', 'cd.video', 'part.of.it', 'excerpt.two'), False),
        ):
            for name in names:
                with t.subTest(name):
                    ret = held_copies._names_no_copy(name)

                    t.assertIs(ret, expected)

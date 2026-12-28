import re
from collections import defaultdict
from errno import EIO, ELOOP, ENOENT
from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, Mock, PropertyMock, call, patch, sentinel

from video_library import library
from video_library.library import (
    Disagreement,
    Library,
    Row,
    RulingEntry,
    count_3d_parts,
    is_3d_label,
    label_3d,
    stems_collide,
)

SRC = 'video_library.library'
PLACEMENT_FACTS = [
    'kind', 'season', 'episode', 'episode_count', 'title', 'extra_name',
    'extension', 'language', 'role', 'region', 'track', 'facts', 'crc32',
    'number', 'show_artwork_path', 'replaced_language',
    'follows_video', 'image_owner', 'image_tail', 'subtitle_extension',
    'title_holds_label',
    'title_holds_code',
    'title_holds_part',
    'label_reads_as_part',
    'film_folder',
    'part',
    'other_path',
    'in_actors',
]  # fmt: skip


def placement(kind: str, **facts: object) -> Mock:
    """Return a placement double of one kind."""
    values = {
        'season': None, 'episode': None, 'extension': 'mkv',
        'role': '', 'region': '', 'track': 0, 'number': 0,
        'title_holds_label': False, 'title_holds_code': False,
        'title_holds_part': False, 'label_reads_as_part': False,
        'film_folder': '', 'part': None, 'in_actors': False,
        'subtitle_extension': facts.get('extension', 'mkv'),
    } | facts  # fmt: skip
    return Mock(spec=PLACEMENT_FACTS, kind=kind, **values)


def subtitle(language: str, **facts: object) -> Mock:
    """Return a subtitle placement double in one language."""
    return placement('subtitle', language=language, extension='srt', **facts)


def rule(**fields: object) -> library.Rule:
    """Return a catalog rule with the given fields."""
    return library.Rule(**({'match': re.compile('^')} | fields))


def film_media(videos: dict[str, dict[str, str]]) -> dict[str, Mock]:
    """Return a media double of each film folder of `videos`: a staged copy
    of each video of the folder, by its old path, at its new path. A video
    that stays at its path is kept."""
    return {
        folder: Mock(
            spec=['videos'],
            videos=[
                Mock(
                    spec=['source', 'new', 'folder', 'kept'],
                    source=source,
                    new=new,
                    folder=new.rpartition('/')[0],
                    kept=source == new,
                )
                for source, new in targets.items()
            ],
        )
        for folder, targets in videos.items()
    }


def film_copies(stems: list[str], folder: str = 'movies/f') -> list[Mock]:
    """Return a staged copy double of a film video for each new stem."""
    return [
        Mock(
            spec=['source', 'folder', 'new'],
            source=f'{stem}.old',
            folder=folder,
            new=f'{folder}/{stem}.mkv',
        )
        for stem in stems
    ]


def staged(
    source: str, show: str, codes: list[object], **fields: object
) -> Mock:
    """Return a staged copy double of one show with its episode codes."""
    values = {'label': '', 'kept': False, 'part': None} | fields
    return Mock(
        spec=library.StagedCopy,
        source=source,
        show=show,
        codes=codes,
        **values,
    )


def staged_media(copies: dict[str, Mock]) -> dict[str, Mock]:
    """Return a media double for each show of the staged copy doubles
    `copies`, with the copies of each episode code."""
    by_show: dict[str, dict[object, list[Mock]]] = {}
    for copy in copies.values():
        by_code = by_show.setdefault(copy.show, {})
        for code in copy.codes:
            by_code.setdefault(code, []).append(copy)
    return {
        show: Mock(spec=['by_code'], by_code=by_code)
        for show, by_code in by_show.items()
    }


class LibraryTests(TestCase):
    """Unit tests for video_library.library.Library."""

    def setUp(t) -> None:
        t.listing = Mock(spec=['files', 'folders'], files=[], folders=[])
        t.catalog = Mock(
            spec=['rule', 'rulings', 'collections'],
            rulings={},
            collections={},
        )
        t.streams = Mock(spec=['row'])
        t.damage = Mock(spec=['reasons'], reasons={})
        t.crc32 = Mock(spec=['results'], results={})
        t.read_text = Mock(spec=[])
        t.library = Library(
            t.listing,
            t.catalog,
            t.streams,
            t.damage,
            t.crc32,
            t.read_text,
            verified_on='2001-02-03',
        )

    def test_rows(t) -> None:
        with t.subTest('returns the rows'):
            t.library._rows = [Row('move', 'a/one.mkv', 'b/one.mkv', '')]
            t.library._shared_problems = []
            t.library._part_problems = []
            t.library._stray_followers = []
            t.library._split_files = {}
            t.library._prefix_copies = []
            t.library._tag_labels = []
            t.library._read_labels = []
            t.library._prefix_films = []

            ret = t.library.rows

            t.assertEqual(ret, [Row('move', 'a/one.mkv', 'b/one.mkv', '')])

        with t.subTest('stops at a shared new path'):
            t.library.__dict__.pop('rows', None)
            t.library._shared_problems = [
                'new path used 2 times: a/one.mkv; first',
                'new path used 3 times: b/two.mkv; second',
            ]

            with t.assertRaises(ValueError) as caught:
                t.library.rows

            t.assertEqual(
                str(caught.exception),
                'new path used 2 times: a/one.mkv; first; '
                'new path used 3 times: b/two.mkv; second',
            )

        with t.subTest('stops at the parts of a film that check refuses'):
            t.library.__dict__.pop('rows', None)
            t.library._shared_problems = []
            t.library._part_problems = ['first fault', 'second fault']

            with t.assertRaises(ValueError) as caught:
                t.library.rows

            t.assertEqual(str(caught.exception), 'first fault; second fault')

        with t.subTest('stops at a file that a keep rule parts from a video'):
            t.library.__dict__.pop('rows', None)
            t.library._part_problems = []
            t.library._split_names = ['one.srt of one.mkv', 'b of two.mkv']

            with t.assertRaises(ValueError) as caught:
                t.library.rows

            t.assertEqual(
                str(caught.exception),
                'keep rule of a file whose video takes a new name: one.srt '
                'of one.mkv, b of two.mkv; take each of these rules out of '
                'the catalog, so that the file follows its video, or give '
                'the video a rule that keeps its name',
            )

        with t.subTest('stops at a copy whose name starts another name'):
            t.library.__dict__.pop('rows', None)
            t.library._split_names = []
            t.library._prefix_copies = ['a.mkv beside b.mkv', 'c beside d']

            with t.assertRaises(ValueError) as caught:
                t.library.rows

            t.assertEqual(
                str(caught.exception),
                'copy whose new name starts the new name of another copy of '
                'its episode: a.mkv beside b.mkv, c beside d; give the first '
                'file of each pair a rule that sets the keys show and label',
            )

        with t.subTest('stops at a film label that reads as a subtitle tag'):
            t.library.__dict__.pop('rows', None)
            t.library._prefix_copies = []
            t.library._tag_labels = ["b with the label 'ja' beside a", 'c']

            with t.assertRaises(ValueError) as caught:
                t.library.rows

            t.assertEqual(
                str(caught.exception),
                'film copy whose label reads as a subtitle tag: b with the '
                "label 'ja' beside a, c; give the first file of each pair a "
                'rule that sets the key movie and a key label that starts '
                'with a word of 4 letters or more',
            )

        with t.subTest('stops at a film label that changes what Kodi reads'):
            t.library.__dict__.pop('rows', None)
            t.library._tag_labels = []
            t.library._read_labels = ["b with the label '1999' beside a", 'c']

            with t.assertRaises(ValueError) as caught:
                t.library.rows

            t.assertEqual(
                str(caught.exception),
                'film copy whose label changes the title or the year that '
                "Kodi reads: b with the label '1999' beside a, c; give each "
                'file of a pair a rule whose key movie ends in the year, and '
                'the first file of each pair a key label without a year',
            )

        with t.subTest('stops at a film label that starts another label'):
            t.library.__dict__.pop('rows', None)
            t.library._read_labels = []
            t.library._prefix_films = ['a.mkv beside b.mkv', 'c beside d']

            with t.assertRaises(ValueError) as caught:
                t.library.rows

            t.assertEqual(
                str(caught.exception),
                'film copy whose new name starts the new name of another '
                'copy: a.mkv beside b.mkv, c beside d; give each file of a '
                'pair a rule whose key movie ends in the year, and the first '
                'file of each pair a key label whose first word has 4 letters '
                'or more; that label must not start another label of the '
                'film, and no other label may start it',
            )

        with t.subTest('the stops come in one order, each with 20 pairs'):
            stops = {
                '_stray_followers': 'file whose rule names another part than '
                'its video',
                '_split_names': 'keep rule of a file whose video takes a new '
                'name',
                '_prefix_copies': 'copy whose new name starts the new name '
                'of another copy of its episode',
                '_tag_labels': 'film copy whose label reads as a subtitle tag',
                '_read_labels': 'film copy whose label changes the title or '
                'the year that Kodi reads',
                '_prefix_films': 'film copy whose new name starts the new '
                'name of another copy',
            }
            pairs = [f'p{number}' for number in range(22)]
            t.library._shared_problems = pairs
            for member in stops:
                setattr(t.library, member, pairs)

            with t.assertRaises(ValueError) as caught:
                t.library.rows

            t.assertEqual(str(caught.exception), '; '.join(pairs))
            t.library._shared_problems = []
            for member, stop in stops.items():
                t.library.__dict__.pop('rows', None)

                with t.assertRaises(ValueError) as caught:
                    t.library.rows

                lead = f'{stop}: {", ".join(pairs[:20])} and 2 more; '
                t.assertEqual(str(caught.exception)[: len(lead)], lead)
                setattr(t.library, member, [])

    def test__stray_followers(t) -> None:
        t.library._nfo_videos = {'a.nfo': 'one.mkv'}
        t.library._followed_videos = {
            f'{name}.srt': video
            for name, video in (
                ('b', 'one.mkv'), ('c', 'a b.mkv'), ('d', 'two.mkv'),
                ('e', 'two.mkv'), ('f', 'film.mkv'),
            )
        }  # fmt: skip
        t.library._video_parts = {'one.mkv': 1, 'two.mkv': 2, 'a b.mkv': None}
        t.library._rules = {
            'a.nfo': rule(show='x', part=2),
            'b.srt': rule(show='x', part=1),
            'c.srt': rule(show='x', part=1),
            'd.srt': rule(show='x'),
            'e.srt': None,
            'f.srt': rule(movie='x', part=2),
        }

        ret = t.library._stray_followers

        t.assertEqual(
            ret,
            [
                'a.nfo with part = 2 beside one.mkv, which is part 1',
                "c.srt with part = 1 beside 'a b.mkv', which is no part",
            ],
        )

    def test__part_problems(t) -> None:
        t.library._film_part_sets = [
            Mock(spec=['problem'], problem=problem)
            for problem in ('film fault', '')
        ]
        t.library._episode_part_sets = [
            Mock(spec=['problem'], problem=problem)
            for problem in ('fault', '', 'fault')
        ]

        ret = t.library._part_problems

        t.assertEqual(ret, ['film fault', 'fault'])

    @patch.object(Library, '_new_names', autospec=True)
    @patch.object(Library, '_film_copies', autospec=True)
    @patch(f'{SRC}.PartSet', autospec=True)
    def test__film_part_sets(
        t, part_set: Mock, film_copies: Mock, new_names: Mock
    ) -> None:
        t.library._film_media = {'movies/f': Mock(spec=[])}

        ret = t.library._film_part_sets

        t.assertEqual(ret, [part_set.return_value])
        part_set.assert_called_once_with('movies/f', new_names.return_value)
        new_names.assert_called_once_with(t.library, film_copies.return_value)
        film_copies.assert_called_once_with(t.library, 'movies/f')

    def test__film_copies(t) -> None:
        t.library._film_media = film_media(
            {
                'movies/f': {
                    'in/1.avi': 'movies/f/f.cd1.avi',
                    'in/clip.avi': 'movies/f/extras/clip.avi',
                },
            }
        )

        ret = t.library._film_copies('movies/f')

        t.assertEqual([copy.source for copy in ret], ['in/1.avi'])

    @patch.object(Library, '_new_names', autospec=True)
    @patch.object(Library, '_episode_groups', new_callable=PropertyMock)
    @patch(f'{SRC}.PartSet', autospec=True)
    def test__episode_part_sets(
        t, part_set: Mock, episode_groups: PropertyMock, new_names: Mock
    ) -> None:
        episode_groups.return_value = [('shows/x', sentinel.copies)]

        ret = t.library._episode_part_sets

        t.assertEqual(ret, [part_set.return_value])
        part_set.assert_called_once_with(
            'shows/x', new_names.return_value, noun='an episode'
        )
        new_names.assert_called_once_with(t.library, sentinel.copies)

    def test__episode_groups(t) -> None:
        one = staged('one.mkv', 'x', [1], folder='shows/x')
        two = staged('two.mkv', 'x', [1, 2], folder='shows/x')
        far = staged('far.mkv', 'x', [2], folder='shows/x/s01')
        t.library._media = staged_media(
            {copy.source: copy for copy in (one, two, far)}
        )

        ret = t.library._episode_groups

        t.assertEqual(
            ret,
            [
                ('shows/x', [one, two]),
                ('shows/x', [two]),
                ('shows/x/s01', [far]),
                ('shows/x', [two, far]),
            ],
        )

    def test__new_names(t) -> None:
        t.library._targets = {
            'in/new.mkv': 'shows/x/x.cd1.mkv',
            'in/open.mkv': 'shows/x/x.cd2.mkv',
            'shows/x/kept.mkv': 'shows/x/kept.mkv',
        }
        t.library._rulings_of = {'in/open.mkv': 'case'}
        for label, paths, expected in (
            ('the names of a new copy and a kept one',
             ['in/new.mkv', 'shows/x/kept.mkv'], ['x.cd1.mkv', 'kept.mkv']),
            ('none of kept copies', ['shows/x/kept.mkv'], []),
            ('none of a copy of an open case',
             ['in/open.mkv', 'shows/x/kept.mkv'], []),
        ):  # fmt: skip
            with t.subTest(label):
                copies = [staged(path, 'x', []) for path in paths]

                ret = t.library._new_names(copies)

                t.assertEqual(ret, expected)

    @patch.object(Library, '_starts_name', autospec=True)
    def test__prefix_copies(t, starts_name: Mock) -> None:
        one = staged('one\t.mkv', 'x', [1, 2])
        two = staged('two.mkv', 'x', [1, 2, 3])
        three = staged('three.mkv', 'x', [3])
        t.library._copies = {copy.source: copy for copy in (one, two, three)}
        t.library._media = staged_media(t.library._copies)
        starts_name.side_effect = lambda _, first, second: (
            (first, second) == ('one\t.mkv', 'two.mkv')
        )

        ret = t.library._prefix_copies

        t.assertEqual(ret, ["'one\\t.mkv' beside two.mkv"])
        t.assertEqual(
            starts_name.mock_calls,
            [
                call(t.library, 'one\t.mkv', 'one\t.mkv'),
                call(t.library, 'one\t.mkv', 'two.mkv'),
                call(t.library, 'two.mkv', 'one\t.mkv'),
                call(t.library, 'two.mkv', 'two.mkv'),
                call(t.library, 'two.mkv', 'three.mkv'),
                call(t.library, 'three.mkv', 'two.mkv'),
                call(t.library, 'three.mkv', 'three.mkv'),
            ],
        )

    @patch(f'{SRC}._stands_beside_plain', autospec=True)
    def test__tag_labels(t, stands_beside: Mock) -> None:
        plain, tag, longer = film_copies(['f', 'f.ja.b\t', 'f.extended'])
        both = film_copies(['f.ja.b\t.en'])[0]
        t.library._film_pairs = [(plain, tag), (plain, longer), (tag, both)]
        stands_beside.side_effect = lambda label: label == '.extended'

        ret = t.library._tag_labels

        t.assertEqual(
            ret, ["'f.ja.b\\t.old' with the label 'ja.b\\t' beside f.old"]
        )

    @patch(f'{SRC}._stands_beside_plain', autospec=True)
    def test__read_labels(t, stands_beside: Mock) -> None:
        plain, tag, year = film_copies(['f', 'f.ja', 'f.b\t.1999'])
        t.library._film_pairs = [(plain, tag), (plain, year), (tag, year)]
        stands_beside.side_effect = lambda label: label == '.b\t.1999'

        ret = t.library._read_labels

        t.assertEqual(
            ret,
            ["'f.b\\t.1999.old' with the label 'b\\t.1999' beside f.old"],
        )

    @patch(f'{SRC}._stands_beside_plain', autospec=True)
    def test__prefix_films(t, stands_beside: Mock) -> None:
        plain, one, both, year = film_copies(
            ['f', 'f.b\t', 'f.b\t.ja', 'f.b\t.1999']
        )
        t.library._film_pairs = [(plain, one), (one, both), (one, year)]
        stands_beside.side_effect = lambda label: label == '.1999'

        ret = t.library._prefix_films

        t.assertEqual(ret, ["'f.b\\t.old' beside 'f.b\\t.ja.old'"])

    @patch.object(Library, '_starts_name', autospec=True)
    def test__film_pairs(t, starts_name: Mock) -> None:
        folder = 'movies/c/010.0.f'
        t.library._film_media = film_media(
            {
                folder: {
                    'plain.mkv': f'{folder}/f.mkv',
                    'ja.mkv': f'{folder}/f.ja.mkv',
                    'joined.mkv': f'{folder}/fb.mkv',
                    'extra.mkv': f'{folder}/extras/f.ja.mkv',
                    'folder.mkv': f'{folder}/extras/extras.mkv',
                }
            }
        )
        starts_name.side_effect = lambda _, first, second: first == 'plain.mkv'

        ret = t.library._film_pairs

        t.assertEqual(
            [(first.source, second.source) for first, second in ret],
            [('plain.mkv', 'ja.mkv')],
        )
        t.assertEqual(
            starts_name.mock_calls,
            [
                call(t.library, 'plain.mkv', 'ja.mkv'),
                call(t.library, 'ja.mkv', 'plain.mkv'),
            ],
        )

    @patch(f'{SRC}.stems_collide', autospec=True)
    def test__starts_name(t, stems_collide: Mock) -> None:
        t.library._tree = Mock(spec=['collections'], collections={'c'})
        stems_collide.return_value = sentinel.collide
        for case, old, held, new_stems in (
            ('two new names', ('one', 'two'), [], ['a.b', 'a.b.c']),
            ('a video at its present name', ('x/y/a.b.mkv', 'two'), [],
             ['a.b.c']),
            ('a held video', ('one', 'two'), ['two'], ['a.b']),
            ('no new name', ('x/y/a.b.mkv', 'two'), ['two'], []),
        ):  # fmt: skip
            with t.subTest(case):
                stems_collide.reset_mock()
                t.library._targets = dict(
                    zip(old, ('x/y/a.b.mkv', 'x/y/a.b.c.mkv'), strict=True)
                )
                t.library._rulings_of = dict.fromkeys(held, 'open')

                ret = t.library._starts_name(*old)

                t.assertIs(ret, sentinel.collide)
                stems_collide.assert_called_once_with(
                    'x/y', 'a.b', 'a.b.c', new_stems, {'c'}
                )

        with t.subTest('false for a file of a subfolder'):
            t.library._targets = {'one': 'x/a.mkv', 'two': 'x/a.b/c.mkv'}

            ret = t.library._starts_name('one', 'two')

            t.assertIs(ret, False)

    def test__split_names(t) -> None:
        t.library._split_files = {
            'a/one\t.srt': 'a/one\t.mkv',
            'a/two.nfo': 'a/two.mkv',
        }

        ret = t.library._split_names

        t.assertEqual(
            ret,
            [
                "'a/one\\t.srt' of 'a/one\\t.mkv'",
                'a/two.nfo of a/two.mkv',
            ],
        )

    @patch.object(Library, '_follows', autospec=True)
    @patch.object(Library, '_video_stem', autospec=True)
    def test__split_files(t, video_stem: Mock, follows: Mock) -> None:
        keep = rule(action='keep')
        stems = {
            'a/two.nfo': 'a/two',
            'a/one.srt': 'a/one',
            'a/one.txt': 'a/one',
            'a/old.srt': 'a/old',
            'a/extra.jpg': 'a/extra',
        }
        t.library._rules = {
            **dict.fromkeys(stems, keep),
            'a/one.en.srt': rule(show='x'),
            'a/.nomedia': None,
        }
        t.library._renamed_videos = {
            'a/one': 'a/one.mkv',
            'a/two': 'a/two.avi',
            'a/extra': 'a/extra.mkv',
        }
        t.library._placements = {
            'a/one.mkv': placement('episode'),
            'a/two.avi': placement('movie'),
            'a/extra.mkv': placement('extra'),
        }
        video_stem.side_effect = lambda _, path: stems[path]
        follows.side_effect = lambda _, path, video: path != 'a/one.txt'

        ret = t.library._split_files

        t.assertEqual(
            list(ret.items()),
            [('a/one.srt', 'a/one.mkv'), ('a/two.nfo', 'a/two.avi')],
        )
        t.assertEqual(
            follows.mock_calls,
            [
                call(t.library, 'a/one.srt', 'a/one.mkv'),
                call(t.library, 'a/one.txt', 'a/one.mkv'),
                call(t.library, 'a/two.nfo', 'a/two.avi'),
            ],
        )

    def test__renamed_videos(t) -> None:
        t.library._video_targets = {
            'a/moved.avi': 'b/new.avi',
            'a/moved.mkv': 'b/new.mkv',
            'a/held.mkv': 'a/held.mkv',
            'a/case.MKV': 'a/case.mkv',
            'a/half.avi': 'b/half.avi',
            'a/half.mkv': 'a/half.mkv',
            'a/twin.avi': 'b/twin.avi',
            'a/twin.mkv': 'a/twin.mkv',
        }
        t.library._videos_by_stem = {
            'a/moved': ['a/moved.avi', 'a/moved.mkv'],
            'a/held': ['a/held.mkv'],
            'a/case': ['a/case.MKV'],
            'a/half': ['a/half.avi', 'a/half.mkv'],
            'a/twin': ['a/twin.avi'],
        }
        t.library._kept_stems = {'a/twin'}

        ret = t.library._renamed_videos

        t.assertEqual(ret, {'a/moved': 'a/moved.avi'})

    def test__kept_stems(t) -> None:
        t.library._kept_videos = {
            'a': ['a/one.x.mkv', 'a/two.avi'],
            'b': ['b/three.mkv'],
        }

        ret = t.library._kept_stems

        t.assertEqual(ret, {'a/one.x', 'a/two', 'b/three'})

    def test__video_stem(t) -> None:
        t.library._listed_videos = frozenset(('a/one', 'a/one-b', 'a/two.x'))
        for label, path, stem in (
            ('takes a stem before a dot', 'a/one.en.srt', 'a/one'),
            ('takes a stem before a hyphen', 'a/one-thumb.jpg', 'a/one'),
            ('takes the longest stem', 'a/one-b.en.srt', 'a/one-b'),
            ('takes no stem before another character', 'a/one_b.srt', ''),
            ('takes no stem of another folder', 'a/one.d/c.srt', ''),
        ):
            with t.subTest(label):
                ret = t.library._video_stem(path)

                t.assertEqual(ret, stem)

    @patch.object(Library, '_is_kodi_nfo', autospec=True)
    @patch(f'{SRC}.Placement', autospec=True)
    def test__follows(t, placement_class: Mock, is_kodi_nfo: Mock) -> None:
        show, film = rule(show='x'), rule(movie='x')
        other = rule(other='x')
        t.library._listed_videos = frozenset(('a/one',))
        is_kodi_nfo.side_effect = lambda _, path, video_rule: (
            video_rule is not other and path != 'a/one.bad.nfo'
        )
        for path, video_rule, kind, owner, is_nfo, follows in (
            ('a/one.x.en.srt', show, 'subtitle', '', False, True),
            ('a/one-b.en.srt', show, 'subtitle', '', False, False),
            ('a/one.NFO', show, 'nfo', '', True, True),
            ('a/one.x.nfo', show, 'nfo', '', True, False),
            ('a/one.x.nfo', film, 'nfo', '', True, True),
            ('a/one-b.nfo', film, 'nfo', '', True, False),
            ('a/one.bad.nfo', film, 'remove', '', False, False),
            ('a/one.nfo', other, 'remove', '', False, False),
            ('a/one-thumb.jpg', show, 'thumb', 'a/one', False, True),
            ('a/one-b-thumb.jpg', show, 'thumb', 'a/one-b', False, False),
            ('a/one.art.jpg', show, 'image', 'a/one', False, True),
            ('a/one.x_b.jpg', show, 'image', 'a/one.x', False, False),
            ('a/one-poster.jpg', film, 'artwork', 'a/one', False, True),
            ('a/one.txt', show, 'unplanned', '', False, False),
        ):
            with t.subTest(kind, path=path, follows=follows):
                placement_class.reset_mock()
                placement_class.return_value = placement(kind)
                placement_class.return_value.image_owner = owner
                t.library._rules = {'a/one.mkv': video_rule}

                ret = t.library._follows(path, 'a/one.mkv')

                t.assertIs(ret, follows)
                placement_class.assert_called_once_with(
                    path,
                    video_rule,
                    movie_nfo=is_nfo,
                    listed_videos=frozenset(('a/one',)),
                )

    @patch(f'{SRC}._kodi_roots', autospec=True)
    @patch.object(Library, '_nfo_text', autospec=True)
    def test__is_kodi_nfo(t, nfo_text: Mock, kodi_roots: Mock) -> None:
        video_rule = rule(show='x')
        nfo_text.return_value = Mock(spec=['values'])
        kodi_roots.return_value = ('root', 'other')
        for label, root, error, is_kodi in (
            ('a root element of the rule', 'other', None, True),
            ('another root element', 'text', None, False),
            ('a text without a root element', '', None, False),
            ('a refused text', 'root', ValueError('one.nfo'), False),
            ('a missing text', 'root', FileNotFoundError('one.nfo'), False),
        ):
            with t.subTest(label):
                kodi_roots.reset_mock()
                nfo_text.return_value.values = Mock(spec=['root'], root=root)
                nfo_text.side_effect = error

                ret = t.library._is_kodi_nfo('a/one.nfo', video_rule)

                t.assertIs(ret, is_kodi)
                nfo_text.assert_called_with(t.library, 'a/one.nfo')
                if error is None:
                    kodi_roots.assert_called_once_with(video_rule, 'a/one.nfo')

    @patch.object(library, '_image_ways', autospec=True)
    @patch.object(Library, '_readme_ways', autospec=True)
    @patch.object(Library, '_source', autospec=True)
    def test__shared_problems(
        t, source: Mock, readme_ways: Mock, image_ways: Mock
    ) -> None:
        moved = Row('move', 'b/one.jpg', 'x/poster.jpg', '')
        kept = Row('keep', 'x/poster.jpg', 'x/poster.jpg', '')
        placed = Row('move', 'a/one.jpg', 'x/poster.jpg', '')
        follower = Row('move', 'c/one.nfo', 'w/one.nfo', '')
        created = Row('create', '', 'w/one.nfo', '')
        alone = Row('move', 'd/one.mkv', 'y/one.mkv', '')
        sources = {
            moved: 'b/one.jpg by rule one',
            kept: 'x/poster.jpg kept',
            placed: 'a/one.jpg by rule two',
            follower: 'c/one\t.nfo by its video',
            created: 'the new file',
            alone: 'd/one.mkv by rule three',
        }
        t.library._new_path_rows = {
            'x/poster.jpg': [moved, kept, placed],
            'w/one\t.nfo': [follower, created],
            'y/one.mkv': [alone],
        }
        source.side_effect = lambda _, row: sources[row]
        readme_ways.side_effect = lambda _, rows: (
            '; the ways out' if rows == [follower, created] else ''
        )
        image_ways.side_effect = lambda rows: (
            '; the way out' if rows == [moved, kept, placed] else ''
        )

        ret = t.library._shared_problems

        t.assertEqual(
            ret,
            [
                (
                    'new path used 2 times: w/one\\t.nfo; '
                    'c/one\\t.nfo by its video and the new file; the ways '
                    'out'
                ),
                (
                    'new path used 3 times: x/poster.jpg; a/one.jpg by rule '
                    'two and b/one.jpg by rule one and x/poster.jpg kept; '
                    'the way out'
                ),
            ],
        )

    def test__readme_ways(t) -> None:
        created = Row('create', '', 'x/README.md', '')
        show = Row('move', 'a\t/README.md', 'x/README.md', '')
        collection = Row('keep', 'b/README.md', 'x/README.md', '')
        kept = Row('keep', 'x/README.md', 'x/README.md', '')
        other = Row('move', 'c/INFO.yaml', 'x/INFO.yaml', '')
        info = Row('create', '', 'x/INFO.yaml', '')
        new = 'movies/c/g/README.md'
        held = Row('keep', new, new, '')
        copy = Row('move', 'movies/c/f/README.md', new, '')
        single = Row('move', 'movies/f/README.md', new, '')
        ways = (
            "; give {} a rule with action = 'remove', or a copy of the rule "
            'of the new file with readme = true, which joins {} texts, '
            'above each rule that fits it'
        )
        apart = (
            '; give each of these files but 1 a rule with action = '
            "'remove', or with action = 'keep' when its old path is not the "
            'new path, above each rule that fits it'
        )
        only_remove = (
            '; give each of these files but 1 a rule with action = '
            "'remove' above each rule that fits it"
        )
        for label, rows, expected in (
            ('a README.md of a folder', [show, created],
             ways.format('a\\t/README.md', 'both')),
            ('a README.md of a collection', [collection, created],
             ways.format('b/README.md', 'both')),
            ('a kept README.md', [kept, created],
             ways.format('x/README.md', 'both')),
            ('two old files and a new file', [show, collection, created],
             ways.format('each of these old files', 'all')),
            ('two old files', [show, collection], apart),
            ('a kept file and an old file', [kept, show], apart),
            ('a single film beside a kept file of a collection film',
             [held, single], apart),
            ('a film folder of a collection', [held, copy], only_remove),
            ('a single film and a film folder of a collection',
             [single, copy], only_remove),
            ('another file', [other, info], ''),
        ):  # fmt: skip
            with t.subTest(label):
                ret = t.library._readme_ways(rows)

                t.assertEqual(ret, expected)

    def test__new_path_rows(t) -> None:
        moved = Row('move', 'a/one.jpg', 'x/poster.jpg', '')
        created = Row('create', '', 'x/poster.jpg', '')
        other = Row('move', 'b/two.mkv', 'y/two.mkv', '')
        t.library._rows = [
            moved,
            Row('delete', 'c/bad.mkv', '', ''),
            other,
            created,
            Row('rmdir', 'c', '', ''),
        ]

        ret = t.library._new_path_rows

        t.assertEqual(
            ret, {'x/poster.jpg': [moved, created], 'y/two.mkv': [other]}
        )

    def test__source(t) -> None:
        t.library._nfo_videos = {'late/one.nfo': 'shows/x/one.mkv'}
        t.library._thumb_videos = {'late/one-thumb.jpg': 'shows/x/two.mkv'}
        t.library._picture_videos = {'late/f-poster.jpg': 'movies/f/f.mkv'}
        t.library._rules = {
            'late/one.nfo': rule(match=re.compile('^late/')),
            'late/one-thumb.jpg': rule(match=re.compile('^late/')),
            'late/f-poster.jpg': rule(match=re.compile('^late/')),
            'a/one.jpg': rule(match=re.compile('^a/')),
            'shows/x/one.jpg': rule(match=re.compile('^shows/')),
            'shows/x/.nomedia': None,
            'b/one.srt': None,
        }
        for label, row, expected in (
            ('a create row', Row('create', '', 'x/INFO.yaml', ''),
             'the new file that plan creates'),
            ('a .nfo file of a video',
             Row('move', 'late/one.nfo', 'shows/x/one.nfo', ''),
             'late/one.nfo by its video shows/x/one.mkv'),
            ('a thumb of a video',
             Row('move', 'late/one-thumb.jpg', 'shows/x/two-thumb.jpg', ''),
             'late/one-thumb.jpg by its video shows/x/two.mkv'),
            ('a picture of a film',
             Row('move', 'late/f-poster.jpg', 'movies/f/f-poster.jpg', ''),
             'late/f-poster.jpg by its video movies/f/f.mkv'),
            ('a file of a rule',
             Row('move', 'a/one.jpg', 'shows/x/one.jpg', ''),
             "a/one.jpg by rule '^a/'"),
            ('a kept file of a rule',
             Row('keep', 'shows/x/one.jpg', 'shows/x/one.jpg', ''),
             "shows/x/one.jpg kept by rule '^shows/'"),
            ('a kept file without a rule',
             Row('keep', 'shows/x/.nomedia', 'shows/x/.nomedia', ''),
             'shows/x/.nomedia kept'),
            ('a file without a rule',
             Row('move', 'b/one.srt', 'shows/x/one.en.srt', ''),
             'b/one.srt'),
        ):  # fmt: skip
            with t.subTest(label):
                ret = t.library._source(row)

                t.assertEqual(ret, expected)

    def test__rows(t) -> None:
        t.library.actor_namesakes = frozenset()
        t.library._placements = {
            'b/one.mkv': placement('episode'),
            'a/junk.nfo': placement('remove'),
            'a/notes.txt': placement('readme'),
            'c/bad.mkv': placement('delete'),
        }
        t.library._targets = {
            'b/one.mkv': 'shows/x/x.s01e01.mkv',
            'a/junk.nfo': '_removed/a/junk.nfo',
            'a/notes.txt': '_removed/a/notes.txt',
            'c/bad.mkv': '',
        }
        t.library._rulings_of = {'b/one.mkv': 'case'}
        t.library.created = {'shows/x/INFO.yaml': 'text'}
        t.listing.folders = ['a', 'b', 'b/inner/deep', 'b/inner', 'c']

        ret = t.library._rows

        t.assertEqual(
            ret,
            [
                Row('remove', 'a/junk.nfo', '_removed/a/junk.nfo', ''),
                Row('remove', 'a/notes.txt', '_removed/a/notes.txt', ''),
                Row('move', 'b/one.mkv', 'shows/x/x.s01e01.mkv', 'case'),
                Row('delete', 'c/bad.mkv', '', ''),
                Row('create', '', 'shows/x/INFO.yaml', 'case'),
                Row('rmdir', 'b/inner/deep', '', ''),
                Row('rmdir', 'b/inner', '', ''),
                Row('rmdir', 'a', '', ''),
                Row('rmdir', 'b', '', ''),
                Row('rmdir', 'c', '', ''),
            ],
        )

    def test_actor_namesakes(t) -> None:
        t.library._actor_targets = {
            'c/.actors/A_B.jpg': 'movies/m/.actors/A_B.jpg',
            'b/.actors/A_B.jpg': 'movies/m/.actors/A_B.jpg',
            'a/.actors/A_B.jpg': 'movies/m/.actors/A_B.jpg',
            'a/.actors/C_D.jpg': 'movies/m/.actors/C_D.jpg',
        }
        t.library._actor_keepers = {
            'movies/m/.actors/A_B.jpg': 'a/.actors/A_B.jpg',
            'movies/m/.actors/C_D.jpg': 'a/.actors/C_D.jpg',
        }

        with t.subTest('moves out each image of the size of its keeper'):
            t.library._sizes = {
                'a/.actors/A_B.jpg': 5,
                'b/.actors/A_B.jpg': 5,
                'c/.actors/A_B.jpg': 9,
                'a/.actors/C_D.jpg': 5,
            }

            ret = t.library.actor_namesakes

            t.assertEqual(ret, frozenset({'b/.actors/A_B.jpg'}))

        with t.subTest('keeps each image of another size than its keeper'):
            t.library.__dict__.pop('actor_namesakes', None)
            t.library._sizes = {
                'a/.actors/A_B.jpg': 9,
                'b/.actors/A_B.jpg': 5,
                'c/.actors/A_B.jpg': 5,
                'a/.actors/C_D.jpg': 5,
            }

            ret = t.library.actor_namesakes

            t.assertEqual(ret, frozenset())

    def test__file_rows(t) -> None:
        t.library._rulings_of = {}
        t.library.actor_namesakes = frozenset()

        with t.subTest('puts each replaced file first'):
            t.library._placements = {
                'New/x.s01e02.mkv': placement('episode'),
                'New/x.s01e01.mkv': placement('episode'),
                'shows/x/x.s01e01.mkv': placement('remove'),
            }
            t.library._targets = {
                'New/x.s01e02.mkv': 'shows/x/x.s01e02.mkv',
                'New/x.s01e01.mkv': 'shows/x/x.s01e01.mkv',
                'shows/x/x.s01e01.mkv': '_removed/shows/x/x.s01e01.mkv',
            }
            t.library._replaced = frozenset({'shows/x/x.s01e01.mkv'})

            ret = t.library._file_rows

            t.assertEqual(
                ret,
                [
                    Row('remove', 'shows/x/x.s01e01.mkv',
                        '_removed/shows/x/x.s01e01.mkv', ''),
                    Row('move', 'New/x.s01e01.mkv', 'shows/x/x.s01e01.mkv',
                        ''),
                    Row('move', 'New/x.s01e02.mkv', 'shows/x/x.s01e02.mkv',
                        ''),
                ],
            )  # fmt: skip

        with t.subTest('moves a chain of renames from its end'):
            t.library._placements = {
                path: placement('episode')
                for path in ('s/a.mkv', 's/b.mkv', 's/c.mkv')
            }
            t.library._targets = {
                's/a.mkv': 's/b.mkv',
                's/b.mkv': 's/c.mkv',
                's/c.mkv': 's/d.mkv',
            }
            t.library._replaced = frozenset({'s/b.mkv', 's/c.mkv'})

            ret = t.library._file_rows

            t.assertEqual(
                ret,
                [
                    Row('move', 's/c.mkv', 's/d.mkv', ''),
                    Row('move', 's/b.mkv', 's/c.mkv', ''),
                    Row('move', 's/a.mkv', 's/b.mkv', ''),
                ],
            )

        with t.subTest('gives a kept file its keep row'):
            t.library._placements = {'movies/m/m.mkv': placement('keep')}
            t.library._targets = {'movies/m/m.mkv': 'movies/m/m.mkv'}
            t.library._replaced = frozenset()

            ret = t.library._file_rows

            t.assertEqual(
                ret, [Row('keep', 'movies/m/m.mkv', 'movies/m/m.mkv', '')]
            )

    def test__action(t) -> None:
        t.library._placements = {
            'a/.actors/A_B.jpg': placement('artwork', extension='jpg'),
            'b/.actors/A_B.jpg': placement('artwork', extension='jpg'),
            'shows/x/in.place.mkv': placement('extra'),
            'shows/x/in.place.jpg': placement('artwork', extension='jpg'),
            'New/moved.mkv': placement('episode'),
            'shows/x/Case.mkv': placement('episode'),
            'shows/x/kept.mkv': placement('keep'),
            'shows/x/renamed.mkv': placement('keep'),
        }
        t.library.actor_namesakes = frozenset({'b/.actors/A_B.jpg'})
        t.library._targets = {
            'a/.actors/A_B.jpg': 'movies/f/.actors/A_B.jpg',
            'shows/x/in.place.mkv': 'shows/x/in.place.mkv',
            'shows/x/in.place.jpg': 'shows/x/in.place.jpg',
            'New/moved.mkv': 'shows/x/moved.mkv',
            'shows/x/Case.mkv': 'shows/x/case.mkv',
            'shows/x/kept.mkv': 'shows/x/kept.mkv',
            'shows/x/renamed.mkv': 'shows/x/renamed.wide.mkv',
        }
        t.library._reflowed = {
            'shows/x/renamed.mkv': 'shows/x/renamed.wide.mkv'
        }

        with t.subTest('removes an actor namesake'):
            ret = t.library._action('b/.actors/A_B.jpg')
            t.assertEqual(ret, 'remove')

        with t.subTest('removes a kept file that goes to _removed'):
            t.library._placements['e/.nomedia'] = placement('keep')
            t.library._targets['e/.nomedia'] = '_removed/e/.nomedia'

            ret = t.library._action('e/.nomedia')

            t.assertEqual(ret, 'remove')

        with t.subTest('takes the action of the kind of the placement'):
            ret = t.library._action('a/.actors/A_B.jpg')
            t.assertEqual(ret, 'move')

        with t.subTest('keeps a video at its own path'):
            ret = t.library._action('shows/x/in.place.mkv')
            t.assertEqual(ret, 'keep')

        with t.subTest('keeps a non-video at its own path'):
            ret = t.library._action('shows/x/in.place.jpg')
            t.assertEqual(ret, 'keep')

        with t.subTest('moves a video to another path'):
            ret = t.library._action('New/moved.mkv')
            t.assertEqual(ret, 'move')

        with t.subTest('moves a video onto its path in another case'):
            ret = t.library._action('shows/x/Case.mkv')
            t.assertEqual(ret, 'move')

        with t.subTest('keeps a kept file at its own path'):
            ret = t.library._action('shows/x/kept.mkv')
            t.assertEqual(ret, 'keep')

        with t.subTest('moves a kept file that the plan renames'):
            ret = t.library._action('shows/x/renamed.mkv')
            t.assertEqual(ret, 'move')

    def test__reflowed(t) -> None:
        t.library._kept_paths = frozenset(
            {'shows/x/kept.mkv', 'shows/x/renamed.mkv', 'e/.nomedia'}
        )
        t.library._targets = {
            'e/.nomedia': '_removed/e/.nomedia',
            'shows/x/kept.mkv': 'shows/x/kept.mkv',
            'shows/x/renamed.mkv': 'shows/x/renamed.wide.mkv',
            'New/moved.mkv': 'shows/x/moved.mkv',
        }

        ret = t.library._reflowed

        t.assertEqual(ret, {'shows/x/renamed.mkv': 'shows/x/renamed.wide.mkv'})

    def test__actor_targets(t) -> None:
        t.library._placements = {
            'f/.actors/A_B.jpg': placement('artwork', extension='jpg'),
            'movies/m/.actors/C_D.jpg': placement('keep', extension='jpg'),
            'g/.actors/A_B.jpg': placement('remove', extension='jpg'),
            'f/m-poster.jpg': placement('artwork', extension='jpg'),
        }
        t.library._video_targets = {
            'f/.actors/A_B.jpg': 'movies/m/.actors/A_B.jpg',
            'movies/m/.actors/C_D.jpg': 'movies/m/.actors/C_D.jpg',
            'g/.actors/A_B.jpg': '_removed/g/.actors/A_B.jpg',
            'f/m-poster.jpg': 'movies/m/m-poster.jpg',
        }

        ret = t.library._actor_targets

        t.assertEqual(
            ret,
            {
                'f/.actors/A_B.jpg': 'movies/m/.actors/A_B.jpg',
                'movies/m/.actors/C_D.jpg': 'movies/m/.actors/C_D.jpg',
            },
        )

    def test__actor_keepers(t) -> None:
        with t.subTest('keeps the first old path'):
            t.library._actor_targets = {
                'b/.actors/A_B.jpg': 'movies/m/.actors/A_B.jpg',
                'a/.actors/A_B.jpg': 'movies/m/.actors/A_B.jpg',
                'c/.actors/C_D.jpg': 'movies/m/.actors/C_D.jpg',
            }

            ret = t.library._actor_keepers

            t.assertEqual(
                ret,
                {
                    'movies/m/.actors/A_B.jpg': 'a/.actors/A_B.jpg',
                    'movies/m/.actors/C_D.jpg': 'c/.actors/C_D.jpg',
                },
            )

        with t.subTest('keeps the image that the library holds at the path'):
            t.library.__dict__.pop('_actor_keepers', None)
            t.library._actor_targets = {
                'arrivals/.actors/A_B.jpg': 'movies/m/.actors/A_B.jpg',
                'movies/m/.actors/A_B.jpg': 'movies/m/.actors/A_B.jpg',
            }

            ret = t.library._actor_keepers

            t.assertEqual(
                ret, {'movies/m/.actors/A_B.jpg': 'movies/m/.actors/A_B.jpg'}
            )

    def test__sizes(t) -> None:
        t.listing.files = [
            library.ListedFile('a/.actors/A_B.jpg', 5),
            library.ListedFile('b/m.mkv', 9),
        ]

        ret = t.library._sizes

        t.assertEqual(ret, {'a/.actors/A_B.jpg': 5, 'b/m.mkv': 9})

    def test__row_order(t) -> None:
        t.library._replaced = frozenset({'b.mkv', 'c.mkv'})
        t.library._targets = {
            'a.mkv': 'b.mkv', 'b.mkv': 'c.mkv', 'c.mkv': 'd.mkv',
        }  # fmt: skip
        for path, expected in (
            ('b.mkv', (False, 1, 'b.mkv')),
            ('c.mkv', (False, 0, 'c.mkv')),
            ('a.mkv', (True, 0, 'a.mkv')),
        ):
            with t.subTest(path):
                ret = t.library._row_order(path)
                t.assertEqual(ret, expected)

    def test__moves_before(t) -> None:
        for targets, replaced, path, expected in (
            ({'c.mkv': 'd.mkv'}, set(), 'c.mkv', 0),
            ({'b.mkv': 'c.mkv', 'c.mkv': 'd.mkv'}, {'c.mkv'}, 'b.mkv', 1),
            ({'a.mkv': 'b.mkv', 'b.mkv': 'a.mkv'}, {'a.mkv', 'b.mkv'},
             'a.mkv', 2),
        ):  # fmt: skip
            with t.subTest(path, targets=targets):
                t.library._targets = targets
                t.library._replaced = frozenset(replaced)

                ret = t.library._moves_before(path)

                t.assertEqual(ret, expected)

    def test__replaced(t) -> None:
        t.library._placements = {
            'New/a.mkv': placement('episode'),
            'shows/x/a.mkv': placement('remove'),
            'movies/m/m.mkv': placement('keep'),
        }
        t.library._targets = {
            'New/a.mkv': 'shows/x/a.mkv',
            'shows/x/a.mkv': '_removed/shows/x/a.mkv',
            'movies/m/m.mkv': 'movies/m/m.mkv',
        }

        ret = t.library._replaced

        t.assertEqual(ret, frozenset({'shows/x/a.mkv'}))

    def test__created_rows(t) -> None:
        t.library.created = {
            'movies/m/INFO.yaml': '',
            'shows/x/INFO.yaml': '',
            'shows/x/extras/.nomedia': '',
        }
        t.library._targets = {
            'a.mkv': 'movies/m/m.mkv',
            'a.srt': 'movies/m/m.en.srt',
            'b.mkv': 'shows/x/s01/x.s01e01.mkv',
            'c.mkv': 'shows/x/extras/x.clip.mkv',
            'd.nfo': '_removed/d.nfo',
        }
        t.library._rulings_of = {
            'a.mkv': 'year', 'a.srt': 'year', 'c.mkv': 'clip',
        }  # fmt: skip

        ret = t.library._created_rows

        t.assertEqual(
            ret,
            [
                Row('create', '', 'movies/m/INFO.yaml', 'year'),
                Row('create', '', 'shows/x/INFO.yaml', ''),
                Row('create', '', 'shows/x/extras/.nomedia', 'clip'),
            ],
        )

    def test__folder_rows(t) -> None:
        t.library._emptied_folders = {'a', 'a/inner'}

        ret = t.library._folder_rows

        t.assertEqual(
            ret, [Row('rmdir', 'a/inner', '', ''), Row('rmdir', 'a', '', '')]
        )

    @patch(f'{SRC}.emptied_folders', autospec=True)
    def test__emptied_folders(t, emptied_folders: Mock) -> None:
        t.listing.folders = sentinel.folders
        t.library._targets = {'a.mkv': 'shows/x/x.s01e01.mkv', 'b.mkv': ''}
        t.library.created = {'movies/m/INFO.yaml': ''}

        ret = t.library._emptied_folders

        t.assertEqual(ret, emptied_folders.return_value)
        emptied_folders.assert_called_once_with(
            sentinel.folders,
            ['shows/x/x.s01e01.mkv', '', 'movies/m/INFO.yaml'],
        )

    def test_created(t) -> None:
        t.library._info_renewal = Mock(spec=library.InfoRenewal)
        t.library._info_renewal.info_files = {'shows/x/INFO.yaml': 'info'}
        t.library._readmes = {'shows/x/README.md': 'readme'}
        t.library._nomedia = {'shows/x/extras/.nomedia': ''}

        ret = t.library.created

        t.assertEqual(
            ret,
            {
                'shows/x/INFO.yaml': 'info',
                'shows/x/README.md': 'readme',
                'shows/x/extras/.nomedia': '',
            },
        )

    def test_rulings(t) -> None:
        first = library.Ruling('first', 'case', ('a: x',), 'a')
        unused = library.Ruling('unused', 'case', ('a: x',), 'a')
        t.catalog.rulings = {'first': first, 'unused': unused}
        t.library._rulings_of = {
            'b.srt': 'subtitles-film',
            'a.mkv': 'first',
            'c.mkv': 'first',
        }

        ret = t.library.rulings

        t.assertEqual(
            [(entry.ruling.id, entry.paths) for entry in ret],
            [('first', ('a.mkv', 'c.mkv')), ('subtitles-film', ('b.srt',))],
        )
        t.assertIsInstance(ret[0], RulingEntry)

    def test_ruled(t) -> None:
        settled = library.Ruling('settled', '', (), '', 'b, as ruled.')
        t.catalog.rulings = {
            'open': library.Ruling('open', 'case', ('a: x',), 'a'),
            'settled': settled,
        }

        ret = t.library.ruled

        t.assertEqual(ret, [settled])

    def test_disagreements(t) -> None:
        t.library._placements = {
            'a.mkv': placement('movie', facts={'claims': sentinel.claims}),
            'b.srt': placement('subtitle'),
            'c.mkv': placement('episode', facts={'claims': {}}),
        }
        t.library._targets = {'a.mkv': 'movies/a/a.mkv'}
        read = Mock(spec=['container', 'disagreements'], container='MKV')
        read.disagreements.return_value = [('video', 'AVC', 'HEVC')]
        unread = Mock(spec=['container', 'disagreements'], container='')
        t.streams.row.side_effect = {'a.mkv': read, 'c.mkv': unread}.get

        ret = t.library.disagreements

        t.assertEqual(
            ret,
            [Disagreement('a.mkv', 'movies/a/a.mkv', 'video', 'AVC', 'HEVC')],
        )
        read.disagreements.assert_called_once_with(sentinel.claims)
        unread.disagreements.assert_not_called()

    def test_overrides(t) -> None:
        t.damage.reasons = {
            'a.mkv': 'suspect',
            'b.mkv': 'suspect',
            'kept.mkv': 'suspect',
        }
        t.crc32.results = {
            'a.mkv': 'ok',
            'b.mkv': 'mismatch',
            'kept.mkv': 'ok',
        }
        t.library._targets = {'a.mkv': 'shows/x/a.mkv', 'kept.mkv': 'kept.mkv'}
        t.library._kept_paths = frozenset({'kept.mkv'})

        ret = t.library.overrides

        t.assertEqual(ret, [('a.mkv', 'shows/x/a.mkv')])

    def test_cleared_suspects(t) -> None:
        t.library._info_renewal = Mock(spec=library.InfoRenewal)
        t.library._info_renewal.cleared_suspects = sentinel.cleared_suspects

        ret = t.library.cleared_suspects

        t.assertEqual(ret, sentinel.cleared_suspects)

    def test_crc32_dates(t) -> None:
        t.library._info_renewal = Mock(spec=library.InfoRenewal)
        t.library._info_renewal.crc32_dates = sentinel.crc32_dates

        ret = t.library.crc32_dates

        t.assertEqual(ret, sentinel.crc32_dates)

    @patch(f'{SRC}.InfoRenewal', autospec=True)
    def test__info_renewal(t, info_renewal_class: Mock) -> None:
        t.library._carryover = sentinel.carryover
        t.library._placements = sentinel.placements
        t.library._tree = sentinel.tree
        t.library._rules = sentinel.rules
        t.library._targets = sentinel.targets
        t.library._videos = sentinel.videos
        t.library._shows = sentinel.shows
        t.library._sharers = sentinel.sharers

        ret = t.library._info_renewal

        t.assertEqual(ret, info_renewal_class.return_value)
        info_renewal_class.assert_called_once_with(
            carryover=sentinel.carryover,
            placements=sentinel.placements,
            tree=sentinel.tree,
            rules=sentinel.rules,
            targets=sentinel.targets,
            videos=sentinel.videos,
            shows=sentinel.shows,
            sharers=sentinel.sharers,
            streams=t.streams,
            damage=t.damage,
            verified_on='2001-02-03',
            overruled=t.library._overruled,
        )

    @patch(f'{SRC}.Carryover', autospec=True)
    def test__carryover(t, carryover_class: Mock) -> None:
        t.library._placements = sentinel.placements
        t.library._tree = sentinel.tree
        t.library._rules = sentinel.rules
        t.library._targets = sentinel.targets
        t.library._videos = sentinel.videos
        t.library._kept_videos = sentinel.kept_videos
        t.library._kept_paths = sentinel.kept_paths
        t.library._reflowed = sentinel.reflowed
        t.library._sharers = sentinel.sharers
        t.library._sizes = sentinel.sizes

        ret = t.library._carryover

        t.assertEqual(ret, carryover_class.return_value)
        carryover_class.assert_called_once_with(
            placements=sentinel.placements,
            tree=sentinel.tree,
            rules=sentinel.rules,
            targets=sentinel.targets,
            videos=sentinel.videos,
            kept_videos=sentinel.kept_videos,
            kept_paths=sentinel.kept_paths,
            reflowed=sentinel.reflowed,
            sharers=sentinel.sharers,
            read_text=t.read_text,
            sizes=sentinel.sizes,
            verified_on='2001-02-03',
            crc32=t.crc32,
            damage=t.damage,
            streams=t.streams,
        )

    @patch(f'{SRC}.Placement', autospec=True)
    def test__placements(t, placement_class: Mock) -> None:
        with t.subTest('leaves out the listed files under _removed'):
            t.listing.files = [
                Mock(spec=['path'], path=name)
                for name in ('a', '_removed', '_removed/b')
            ]
            t.catalog.rule.side_effect = [
                sentinel.rule_a, sentinel.rule_b, sentinel.rule_c,
            ]  # fmt: skip
            made = [
                placement('movie'), placement('remove'), placement('remove'),
            ]  # fmt: skip
            placement_class.side_effect = made
            t.library._collection_problems = []
            t.library._movie_nfos = {}
            t.library._listed_videos = sentinel.videos

            ret = t.library._placements

            t.assertEqual(ret, {'a': made[0]})
            t.assertEqual(
                placement_class.mock_calls,
                [
                    call(
                        'a',
                        sentinel.rule_a,
                        movie_nfo=False,
                        listed_videos=sentinel.videos,
                    )
                ],
            )

        with t.subTest('raises ValueError for a file at a held path'):
            placement_class.reset_mock()
            t.catalog.rule.reset_mock()
            t.library.__dict__.pop('_placements', None)
            t.library._collection_problems = []
            t.library._movie_nfos = {}
            t.library._listed_videos = sentinel.videos
            names = (
                'k/A.pdf', 'm/B.pdf', 'n/NOTES.txt', 'x/a.pdf', 'x/b.pdf',
                'x/c.pdf', 'x/d.mkv', 'x/e.pdf', 'm/C.pdf', 'x/f\t.pdf',
            )  # fmt: skip
            t.listing.files = [
                Mock(spec=['path'], path=name) for name in names
            ]
            notes_rule = rule(readme=True, other='r')
            t.catalog.rule.side_effect = [
                sentinel.rule, sentinel.rule, notes_rule, *[sentinel.rule] * 7,
            ]  # fmt: skip
            made = [
                placement('keep'), placement('remove'), placement('readme'),
                placement('file'), placement('file'), placement('file'),
                placement('other'), placement('file'), placement('file'),
                placement('file'),
            ]  # fmt: skip
            made[3].other_path = 'K/a.PDF'
            made[4].other_path = 'm/b.pdf'
            made[5].other_path = 'o/c.pdf'
            made[6].other_path = 'k/a.pdf'
            made[7].other_path = 'r/readme.md'
            made[8].other_path = 'q/c.pdf'
            made[9].other_path = 'M/c.pdf'
            for item in made:
                item.left_readme = False
            placement_class.side_effect = made

            with t.assertRaises(ValueError) as caught:
                t.library._placements

            t.assertEqual(
                str(caught.exception),
                'unplanned files: x/a.pdf, x/b.pdf, x/e.pdf, x/f\\t.pdf; '
                'give each an action rule above each rule that fits it',
            )

        with t.subTest('raises ValueError for an unplanned file'):
            placement_class.reset_mock()
            t.catalog.rule.reset_mock()
            t.library.__dict__.pop('_placements', None)
            t.library._collection_problems = []
            t.library._movie_nfos = {}
            t.library._listed_videos = sentinel.videos
            t.listing.files = [
                Mock(spec=['path'], path=name) for name in ('a', 'b')
            ]
            t.catalog.rule.side_effect = [sentinel.rule_a, sentinel.rule_b]
            made = [
                placement('movie'), placement('unplanned', left_readme=False),
            ]  # fmt: skip
            placement_class.side_effect = made

            with t.assertRaises(ValueError) as caught:
                t.library._placements

            t.assertEqual(
                str(caught.exception),
                'unplanned files: b; give each an action rule above each rule '
                'that fits it',
            )
            t.assertEqual(
                placement_class.mock_calls,
                [
                    call(
                        'a',
                        sentinel.rule_a,
                        movie_nfo=False,
                        listed_videos=sentinel.videos,
                    ),
                    call(
                        'b',
                        sentinel.rule_b,
                        movie_nfo=False,
                        listed_videos=sentinel.videos,
                    ),
                ],
            )

        with t.subTest('marks each movie .nfo file'):
            placement_class.reset_mock()
            t.catalog.rule.reset_mock()
            t.library.__dict__.pop('_placements', None)
            t.listing.files = [
                Mock(spec=['path'], path=name) for name in ('f.nfo', 'r.nfo')
            ]
            t.catalog.rule.side_effect = [sentinel.rule_f, sentinel.rule_r]
            made = [placement('nfo'), placement('remove')]
            placement_class.side_effect = made
            t.library._collection_problems = []
            t.library._movie_nfos = {'f.nfo': sentinel.nfo_text}
            t.library._listed_videos = sentinel.videos

            ret = t.library._placements

            t.assertEqual(ret, {'f.nfo': made[0], 'r.nfo': made[1]})
            t.assertEqual(
                placement_class.mock_calls,
                [
                    call(
                        'f.nfo',
                        sentinel.rule_f,
                        movie_nfo=True,
                        listed_videos=sentinel.videos,
                    ),
                    call(
                        'r.nfo',
                        sentinel.rule_r,
                        movie_nfo=False,
                        listed_videos=sentinel.videos,
                    ),
                ],
            )

        with t.subTest('raises ValueError for a collection problem'):
            placement_class.reset_mock()
            t.catalog.rule.reset_mock()
            t.library.__dict__.pop('_placements', None)
            t.library._movie_nfos = {}
            t.library._listed_videos = sentinel.videos
            t.listing.files = [Mock(spec=['path'], path='a')]
            t.catalog.rule.side_effect = [sentinel.rule_a]
            placement_class.side_effect = [placement('movie')]
            t.library._collection_problems = ['first', 'second']

            with t.assertRaises(ValueError) as caught:
                t.library._placements

            t.assertEqual(str(caught.exception), 'first')

    def test__movie_nfos(t) -> None:
        nfos = {
            name: Mock(spec=['root'], root=root)
            for name, root in (
                ('f.nfo', 'movie'),
                ('e.nfo', 'episodedetails'),
                ('r.nfo', 'tvshow'),
                ('plain.nfo', ''),
            )
        }
        t.library._nfo_values = nfos
        t.library._nfo_roots = dict.fromkeys(nfos, ('movie', 'episodedetails'))

        ret = t.library._movie_nfos

        t.assertEqual(ret, {name: nfos[name] for name in ('f.nfo', 'e.nfo')})

    @patch.object(Library, '_nfo_text', autospec=True)
    def test__nfo_values(t, nfo_text: Mock) -> None:
        t.library._nfo_roots = {'f.nfo': ('movie',), 'e.nfo': ('movie',)}
        nfo_text.side_effect = [
            Mock(spec=['values'], values=values)
            for values in (sentinel.film, sentinel.episode)
        ]

        ret = t.library._nfo_values

        t.assertEqual(ret, {'f.nfo': sentinel.film, 'e.nfo': sentinel.episode})
        t.assertEqual(
            nfo_text.mock_calls,
            [call(t.library, 'f.nfo'), call(t.library, 'e.nfo')],
        )

    def test__nfo_roots(t) -> None:
        film_rule = rule(movie='f', collection='x', order='010.0')
        rules = {
            'f/f.nfo': film_rule,
            'f/F.NFO': film_rule,
            'f/f.mkv': film_rule,
            'f/action.nfo': rule(
                action='remove', movie='f', collection='x', order='010.0'
            ),
            'f/readme.nfo': rule(
                readme=True, movie='f', collection='x', order='010.0'
            ),
            's/e.nfo': rule(show='x'),
            's/tvshow.nfo': rule(show='x'),
            'm/m.nfo': rule(movie='m'),
            'n/n.nfo': None,
            'o/o.nfo': rule(),
            '_removed/f/f.nfo': film_rule,
        }
        t.listing.files = [Mock(spec=['path'], path=name) for name in rules]
        t.catalog.rule.side_effect = rules.get

        ret = t.library._nfo_roots

        t.assertEqual(
            ret,
            {
                'f/f.nfo': ('movie', 'episodedetails'),
                'f/F.NFO': ('movie', 'episodedetails'),
                's/e.nfo': ('episodedetails',),
                's/tvshow.nfo': ('tvshow',),
                'm/m.nfo': ('movie', 'episodedetails'),
            },
        )

    @patch(f'{SRC}.NfoText', autospec=True)
    def test__nfo_text(t, nfo_text: Mock) -> None:
        t.read_text.return_value = sentinel.text

        ret = t.library._nfo_text('f/f.nfo')

        t.assertIs(ret, nfo_text.return_value)
        t.read_text.assert_called_once_with('f/f.nfo', 1048576)
        nfo_text.assert_called_once_with(sentinel.text, 'f/f.nfo')

    def test_notes(t) -> None:
        t.library._film_folders = {
            'movies/x/020.0.b',
            'movies/x/010.0.a',
            'movies/x/030.0.c',
        }
        t.library._nfo_folders = {'movies/x/030.0.c', 'movies/x/040.0.d'}
        t.library._nfo_notes = ['nfo note one', 'nfo note two']
        t.library._language_notes = ['language note']
        t.library._script_notes = ['script note']
        t.library._reflow_notes = ['reflow note']
        t.library._rootless_notes = ['rootless note']
        t.library._valueless_notes = ['valueless note']
        t.library._undecoded_notes = ['undecoded note']
        t.library._code_notes = ['code note']
        t.library._late_notes = ['late note']
        t.library._settled_notes = ['settled note']
        t.library._title_notes = ['title note']

        ret = t.library.notes

        t.assertEqual(
            ret,
            [
                (
                    'no Kodi .nfo file in movies/x/010.0.a: Kodi reads the folder '
                    'name, with the order tag'
                ),
                (
                    'no Kodi .nfo file in movies/x/020.0.b: Kodi reads the folder '
                    'name, with the order tag'
                ),
                'nfo note one',
                'nfo note two',
                'language note',
                'script note',
                'reflow note',
                'rootless note',
                'valueless note',
                'undecoded note',
                'code note',
                'late note',
                'settled note',
                'title note',
            ],
        )

    @patch(f'{SRC}._late_note', autospec=True)
    def test__late_notes(t, late_note: Mock) -> None:
        with t.subTest('no line without a late file'):
            t.library._late_joins = []

            ret = t.library._late_notes

            t.assertEqual(ret, [])

        with t.subTest('gives the count and the first file'):
            t.library.__dict__.pop('_late_notes', None)
            t.library._late_joins = [('a.srt', 'a.mkv'), ('b.srt', 'b.mkv')]

            ret = t.library._late_notes

            t.assertEqual(ret, [late_note.return_value])
            late_note.assert_called_once_with(2, 'a.srt', 'a.mkv')

    @patch(f'{SRC}._web_text_note', autospec=True)
    def test_web_text_note(t, web_text_note: Mock) -> None:
        with t.subTest('no note without such a file'):
            t.library._web_texts = []

            ret = t.library.web_text_note

            t.assertEqual(ret, '')

        with t.subTest('gives the count and the first file'):
            t.library.__dict__.pop('web_text_note', None)
            t.library._web_texts = ['in/www.b.txt', 'in/www.a.txt']

            ret = t.library.web_text_note

            t.assertEqual(ret, web_text_note.return_value)
            web_text_note.assert_called_once_with(2, 'in/www.b.txt')

    def test__web_texts(t) -> None:
        t.library.rows = [
            library.Row(action, old, 'new', '')
            for action, old in (
                ('remove', 'in/www.b.txt'),
                ('remove', 'in/sub/Film WWW.a.TXT'),
                ('remove', 'in/notes.txt'),
                ('remove', 'in/www.a/notes.txt'),
                ('remove', 'in/awww.a.txt'),
                ('remove', 'in/www.a.jpg'),
                ('move', 'in/www.c.txt'),
            )
        ]

        ret = t.library._web_texts

        t.assertEqual(ret, ['in/www.b.txt', 'in/sub/Film WWW.a.TXT'])

    @patch(f'{SRC}._lossy_note', autospec=True)
    @patch(f'{SRC}.symbol_note', autospec=True)
    def test__title_notes(t, symbol_note: Mock, lossy_note: Mock) -> None:
        with t.subTest('no line without such a rule'):
            t.library._lossy_titles = {}

            ret = t.library._title_notes

            t.assertEqual(ret, [])

        with t.subTest('1 line for each of 2 rules'):
            t.library.__dict__.pop('_title_notes', None)
            t.library._lossy_titles = {'^a\u200b': 'A', '^b': 'B'}

            ret = t.library._title_notes

            t.assertEqual(ret, [symbol_note.return_value] * 2)
            t.assertEqual(
                symbol_note.mock_calls,
                [
                    call('A', "title of the rule '^a\\u200b' in catalog.toml"),
                    call('B', "title of the rule '^b' in catalog.toml"),
                ],
            )

        with t.subTest('1 line in all for 3 rules'):
            t.library.__dict__.pop('_title_notes', None)
            titles = {'^a': 'A', '^b': 'B', '^c': 'C'}
            t.library._lossy_titles = titles

            ret = t.library._title_notes

            t.assertEqual(ret, [lossy_note.return_value])
            lossy_note.assert_called_once_with(titles)

    @patch(f'{SRC}.symbol_note', autospec=True)
    def test__lossy_titles(t, symbol_note: Mock) -> None:
        symbol_note.side_effect = lambda title, _: title.replace('plain', '')
        cases = {
            'b.mkv': ('episode', '^b', 'lossy b'),
            'a.mkv': ('episode', '^a', 'lossy a'),
            'a2.mkv': ('episode', '^a', 'lossy a'),
            'film.mkv': ('movie', '^film', 'lossy film'),
            'plain.mkv': ('episode', '^plain', 'plain'),
            'untitled.mkv': ('episode', '^untitled', None),
        }
        t.library._videos = list(cases)
        t.library._placements = {
            path: Mock(
                spec=['kind', 'rule_match'], kind=kind, rule_match=match
            )
            for path, (kind, match, _) in cases.items()
        }
        t.library._rules = {
            path: Mock(spec=['title'], title=title)
            for path, (_, _, title) in cases.items()
        }

        ret = t.library._lossy_titles

        t.assertEqual(
            list(ret.items()), [('^a', 'lossy a'), ('^b', 'lossy b')]
        )

    @patch(f'{SRC}._settled_note', autospec=True)
    def test__settled_notes(t, settled_note: Mock) -> None:
        with t.subTest('no line without a settled case'):
            t.library._settled_cases = frozenset()

            ret = t.library._settled_notes

            t.assertEqual(ret, [])

        with t.subTest('1 line for the settled cases'):
            t.library.__dict__.pop('_settled_notes', None)
            t.library._settled_cases = frozenset({'copies-b', 'copies-a'})

            ret = t.library._settled_notes

            t.assertEqual(ret, [settled_note.return_value])
            settled_note.assert_called_once_with(2, 'copies-a')

    def test__late_joins(t) -> None:
        episode, film = 'shows/x/x.s01e01.mkv', 'movies/m/m.mkv'
        t.library._subtitle_videos = {
            'late/b.srt': episode,
            'late/new.srt': 'late/new.mkv',
            'late/renamed.srt': 'shows/x/Show.X.S01E02.mkv',
            'shows/x/x.s01e01.english.srt': episode,
        }
        t.library._nfo_videos = {'late/a.nfo': episode}
        t.library._thumb_videos = {'late/a-thumb.jpg': episode}
        t.library._picture_videos = {'late/poster.jpg': film}
        t.library._placements = {
            episode: placement('keep'),
            film: placement('keep'),
            'late/new.mkv': placement('episode'),
            'shows/x/Show.X.S01E02.mkv': placement('episode'),
        }
        t.library._tree = Mock(spec=['place'])
        t.library._tree.place.side_effect = lambda path: Mock(
            spec=['folder'],
            folder='' if path.startswith('late/') else path.rpartition('/')[0],
        )

        ret = t.library._late_joins

        t.assertEqual(
            ret,
            [
                ('late/a-thumb.jpg', episode),
                ('late/a.nfo', episode),
                ('late/b.srt', episode),
                ('late/poster.jpg', film),
            ],
        )

    def test__code_notes(t) -> None:
        way = (
            '; to keep each code, give the rule of the video the key '
            'episode_count with the count of its episodes'
        )
        for label, videos, kind, given, codes, notes in (
            ('1 video', ['a\u2800'], 'episode', None, 2,
             [f'note: 1 video gets only its first code: a\\u2800{way}']),
            ('2 videos', ['b', 'a'], 'episode', None, 3,
             [f'note: 2 videos get only their first code: a, b{way}']),
            ('a rule with the key', ['a'], 'episode', 1, 2, []),
            ('a name of 1 code', ['a'], 'episode', None, 1, []),
            ('an extra', ['a'], 'extra', None, 2, []),
        ):  # fmt: skip
            with t.subTest(label):
                t.library.__dict__.pop('_code_notes', None)
                t.library._videos = videos
                t.library._rules = dict.fromkeys(
                    videos, Mock(spec=['episode_count'], episode_count=given)
                )
                t.library._placements = dict.fromkeys(
                    videos,
                    Mock(
                        spec=['kind', 'old_codes'],
                        kind=kind,
                        old_codes=[(1, 1)] * codes,
                    ),
                )

                ret = t.library._code_notes

                t.assertEqual(ret, notes)

    @patch(f'{SRC}._rootless_note', autospec=True)
    def test__rootless_notes(t, rootless_note: Mock) -> None:
        with t.subTest('no line without such a file'):
            t.library._rootless_nfos = []

            ret = t.library._rootless_notes

            t.assertEqual(ret, [])

        with t.subTest('counts the files and the empty files of them'):
            t.library.__dict__.pop('_rootless_notes', None)
            t.library._rootless_nfos = [
                Mock(spec=['empty'], empty=empty)
                for empty in (True, False, True)
            ]

            ret = t.library._rootless_notes

            t.assertEqual(ret, [rootless_note.return_value])
            rootless_note.assert_called_once_with(3, 2)

    def test__rootless_nfos(t) -> None:
        nfos = {
            f'{name}.nfo': Mock(spec=['root'], root=root)
            for name, root in (
                ('without_a_root', ''),
                ('kodi_root', 'movie'),
                ('other_root', 'tvshow'),
            )
        }
        t.library._nfo_values = nfos

        ret = t.library._rootless_nfos

        t.assertEqual(ret, [nfos['without_a_root.nfo']])

    @patch(f'{SRC}._refused_clause', autospec=True)
    @patch(f'{SRC}._lost_clause', autospec=True)
    @patch(f'{SRC}._valueless_note', autospec=True)
    def test__valueless_notes(
        t, valueless_note: Mock, lost_clause: Mock, refused_clause: Mock
    ) -> None:
        t.library._info_renewal = Mock(spec=library.InfoRenewal)
        t.library._carryover = Mock(
            spec=['lost_keys', 'refused_keys'],
            lost_keys=[],
            refused_keys={},
        )
        valueless_note.return_value = '<valueless note>'
        with t.subTest('no line without such a video'):
            t.library._info_renewal.valueless_count = 0

            ret = t.library._valueless_notes

            t.assertEqual(ret, [])

        for count in (1, 3):
            with t.subTest('one line for the videos', count=count):
                valueless_note.reset_mock()
                t.library.__dict__.pop('_valueless_notes', None)
                t.library._info_renewal.valueless_count = count

                ret = t.library._valueless_notes

                t.assertEqual(ret, [valueless_note.return_value])
                valueless_note.assert_called_once_with(count)

        lost_clause.return_value = '<lost clause>'
        refused_clause.return_value = '<refused clause>'
        way_out = (
            'write each value that a video needs under its file name, and '
            'take each of these keys out of the old file and its copy, then '
            'scan the drive again'
        )
        given = (
            'give each value in a row of the stream table and in the keys of '
            'its rule, such as source and group; or'
        )
        lost, refused = [('x', 's01e01')], {('x', 's01-s02'): ['b.mkv']}
        for name, count, keys, held, expected in (
            ('a lost key', 0, lost, {}, 'note: <lost clause>;'),
            ('a lost key beside such a video', 2, lost, {},
             '<valueless note>; <lost clause>;'),
            ('a refused key', 0, [], refused,
             f'note: <refused clause>; {given}'),
            ('each of the 3', 2, lost, refused,
             f'<valueless note>; <lost clause>; <refused clause>; {given}'),
        ):  # fmt: skip
            with t.subTest(f'one line in all with {name}'):
                lost_clause.reset_mock()
                refused_clause.reset_mock()
                t.library.__dict__.pop('_valueless_notes', None)
                t.library._info_renewal.valueless_count = count
                t.library._carryover.lost_keys = keys
                t.library._carryover.refused_keys = held

                ret = t.library._valueless_notes

                t.assertEqual(ret, [f'{expected} {way_out}'])
                t.assertEqual(
                    lost_clause.mock_calls,
                    [call(lost)] if keys else [],
                )
                t.assertEqual(
                    refused_clause.mock_calls,
                    [call(refused)] if held else [],
                )

    def test__language_notes(t) -> None:
        t.library._subtitle_placements = {
            'b.srt': subtitle('de', replaced_language='en'),
            'a.srt': subtitle('de', replaced_language='it'),
            'c.srt': subtitle('de', replaced_language=''),
        }

        ret = t.library._language_notes

        t.assertEqual(
            ret,
            [
                'rule language de replaces it of the old name: a.srt',
                'rule language de replaces en of the old name: b.srt',
            ],
        )

    @patch(f'{SRC}.Film', autospec=True)
    def test__film_folders(t, film_class: Mock) -> None:
        film_class.of.side_effect = lambda film: Mock(
            spec=['folder'], folder=f'{film.movie} folder'
        )
        t.library._placements = {
            'a.mkv': placement('movie'),
            'b.mkv': placement('movie'),
            'b.nfo': placement('nfo', extension='nfo'),
            'e.mkv': placement('episode'),
            'm.mkv': placement('movie'),
            'p.mkv': placement('movie'),
        }
        t.library._rules = {
            'a.mkv': rule(movie='a', collection='x', order='010.0'),
            'b.mkv': rule(
                movie='b', collection='x', order='020.0', label='hd'
            ),
            'b.nfo': rule(movie='b', collection='x', order='030.0'),
            'e.mkv': rule(show='s'),
            'm.mkv': rule(movie='m'),
            'p.mkv': rule(movie='p', collection='x'),
        }

        ret = t.library._film_folders

        t.assertEqual(ret, {'a folder', 'b folder'})
        films = [t.library._rules['a.mkv'], t.library._rules['b.mkv']]
        t.assertEqual(film_class.mock_calls, [call.of(film) for film in films])

    def test__nfo_folders(t) -> None:
        t.library._nfo_targets = {'f/f.nfo': 'movies/x/010.0.a/a.nfo'}
        t.library._kept_paths = frozenset(
            {
                'movies/x/020.0.b/b.nfo',
                'movies/x/030.0.c/c.mkv',
                'movies/x/040.0.d/D.NFO',
            }
        )

        ret = t.library._nfo_folders

        t.assertEqual(
            ret, {'movies/x/010.0.a', 'movies/x/020.0.b', 'movies/x/040.0.d'}
        )

    @patch(f'{SRC}._unread_note', autospec=True)
    @patch(f'{SRC}._kept_script_note', autospec=True)
    @patch(f'{SRC}._script_note', autospec=True)
    def test__script_notes(
        t, script_note: Mock, kept_note: Mock, unread_note: Mock
    ) -> None:
        t.library._unread_count = 0
        for count, kept_count, notes in (
            (0, 0, []),
            (2, 0, [script_note.return_value]),
            (0, 3, [kept_note.return_value]),
            (2, 3, [script_note.return_value, kept_note.return_value]),
        ):
            with t.subTest(count=count, kept_count=kept_count):
                t.library.__dict__.pop('_script_notes', None)
                t.library._script_count = count
                t.library._kept_script_count = kept_count

                ret = t.library._script_notes

                t.assertEqual(ret, notes)
        script_note.assert_called_with(2)
        kept_note.assert_called_with(3)
        with t.subTest('notes the copies that do not read last'):
            t.library.__dict__.pop('_script_notes', None)
            t.library._script_count = 2
            t.library._kept_script_count = 3
            t.library._unread_count = 4

            ret = t.library._script_notes

            t.assertEqual(
                ret,
                [
                    script_note.return_value,
                    kept_note.return_value,
                    unread_note.return_value,
                ],
            )
            unread_note.assert_called_once_with(4)

    def test__script_count(t) -> None:
        t.library._ass_scripts = frozenset({'a.srt', 'b.srt', 'x/c.srt'})
        t.library._subtitles = {
            'a.srt': ('m/a.ass', ''),
            'b.srt': ('m/b.ass', 'subtitles-m'),
            'x/c.srt': ('m/c.srt', ''),
            'd.ass': ('m/d.ass', ''),
        }

        ret = t.library._script_count

        t.assertEqual(ret, 2)

    @patch.object(Library, '_stays', autospec=True)
    def test__kept_script_count(t, stays: Mock) -> None:
        stays.side_effect = lambda _, *paths: paths == ('x/c.srt', 'x/c.mkv')
        t.library._ass_scripts = frozenset({'a.srt', 'b.srt', 'x/c.srt'})
        t.library._subtitle_videos = {
            'a.srt': 'a.mkv',
            'b.srt': 'b.mkv',
            'x/c.srt': 'x/c.mkv',
        }
        t.library._subtitles = {
            'a.srt': ('m/a.ass', ''),
            'b.srt': ('m/b.srt', ''),
            'x/c.srt': ('x/c.srt', ''),
        }

        ret = t.library._kept_script_count

        t.assertEqual(ret, 1)

    def test__unread_count(t) -> None:
        t.library._subtitle_starts = {
            'a.srt': None,
            'b.srt': '',
            'c.srt': 'one',
            'd.srt': None,
        }

        ret = t.library._unread_count

        t.assertEqual(ret, 2)

    @patch(f'{SRC}._starts_ass_script', autospec=True)
    def test__ass_scripts(t, starts_ass_script: Mock) -> None:
        starts_ass_script.side_effect = 'script'.__eq__
        t.library._subtitle_starts = {
            'script.srt': 'script',
            'other.srt': 'other',
            'no_copy.srt': '',
            'link.srt': None,
        }

        ret = t.library._ass_scripts

        t.assertEqual(ret, {'script.srt'})

    @patch.object(Library, '_subtitle_start', autospec=True)
    def test__subtitle_starts(t, subtitle_start: Mock) -> None:
        subtitle_start.side_effect = lambda _, path: f'start of {path}'
        paths = ['a.srt', 'a.sub', 'a.smi', 'a.ass', 'a.ssa', 'a.idx']
        t.library._subtitle_videos = dict.fromkeys(paths, 'a.mkv')
        t.library._placements = {
            path: placement('subtitle', extension=path[-3:]) for path in paths
        }

        ret = t.library._subtitle_starts

        t.assertEqual(
            ret,
            {
                'a.srt': 'start of a.srt',
                'a.sub': 'start of a.sub',
                'a.smi': 'start of a.smi',
            },
        )

    def test__subtitle_start(t) -> None:
        with t.subTest('reads the first 4096 bytes of the copy'):
            t.read_text.return_value = 'one'

            ret = t.library._subtitle_start('a.srt')

            t.assertEqual(ret, 'one')
            t.read_text.assert_called_once_with('a.srt', 4096, cut=True)
        for error, expected in (
            (FileNotFoundError, ''),
            (NotADirectoryError, ''),
            (PermissionError, None),
            (ValueError, None),
        ):
            with t.subTest('stops at no error', error=error):
                t.read_text.side_effect = error

                ret = t.library._subtitle_start('a.srt')

                t.assertEqual(ret, expected)

    @patch.object(Library, '_reflow_note', autospec=True)
    def test__reflow_notes(t, reflow_note: Mock) -> None:
        reflow_note.side_effect = lambda _, folder, count: f'{folder}: {count}'
        t.library._reflowed_counts = {'shows/x/s02': 1, 'shows/x/s01': 7}

        ret = t.library._reflow_notes

        t.assertEqual(ret, ['shows/x/s01: 7', 'shows/x/s02: 1'])

    def test__reflowed_counts(t) -> None:
        t.library._reflowed = {
            'shows/x/s01/one.mkv': 'shows/x/s01/one.wide.mkv',
            'shows/x/s01/one.en.srt': 'shows/x/s01/one.wide.en.srt',
            'shows/x/s02/two.mkv': 'shows/x/s02/two.wide.mkv',
        }

        ret = t.library._reflowed_counts

        t.assertEqual(ret, {'shows/x/s01': 2, 'shows/x/s02': 1})

    def test__reflow_note(t) -> None:
        tree = Mock(spec=library.LibraryTree)
        t.library._tree = tree
        tree.place.return_value = Mock(spec=['folder'], folder='shows/x')
        show = Mock(spec=library.Show)
        show.width.return_value = 3
        show.last_episode.return_value = 100
        t.library._library_shows = {'shows/x': show}

        with t.subTest('names files in the plural'):
            ret = t.library._reflow_note('shows/x/s01', 7)

            t.assertEqual(
                ret,
                'shows/x/s01 takes 3 digits for episode 100: 7 files renamed',
            )
            t.assertEqual(
                tree.place.mock_calls,
                [call('shows/x/s01')],
            )
            t.assertEqual(show.width.mock_calls, [call('shows/x/s01')])
            t.assertEqual(show.last_episode.mock_calls, [call('shows/x/s01')])

        with t.subTest('names one file in the singular'):
            tree.place.reset_mock()
            show.reset_mock()

            ret = t.library._reflow_note('shows/x/s01', 1)

            t.assertEqual(
                ret,
                'shows/x/s01 takes 3 digits for episode 100: 1 file renamed',
            )

    @patch.object(Library, '_film_nfo', autospec=True)
    def test__nfo_notes(t, film_nfo: Mock) -> None:
        t.library._nfo_targets = {
            'f/b.nfo': 'movies/x/010.0.b/b.nfo',
            'f/a.nfo': 'movies/x/020.0.a/a.nfo',
            'f/c.nfo': 'movies/x/030.0.c/c.nfo',
        }
        film_nfo.side_effect = [
            Mock(spec=['notes'], notes=['note a1', 'note a2']),
            Mock(spec=['notes'], notes=['note b']),
            Mock(spec=['notes'], notes=[]),
        ]

        ret = t.library._nfo_notes

        t.assertEqual(ret, ['note a1', 'note a2', 'note b'])
        t.assertEqual(
            film_nfo.mock_calls,
            [
                call(t.library, 'f/a.nfo'),
                call(t.library, 'f/b.nfo'),
                call(t.library, 'f/c.nfo'),
            ],
        )

    @patch(f'{SRC}.FilmNfo', autospec=True)
    def test__film_nfo(t, film_nfo: Mock) -> None:
        t.library._nfo_targets = {
            'f/a.nfo': 'movies/x/010.0.a/a.nfo',
            'f/b.nfo': 'movies/y/010.0.b/b.nfo',
            'f/c.nfo': 'movies/x/020.0.c/c.nfo',
            'f/d.nfo': 'movies/d/d.nfo',
            'f/e.nfo': 'movies/x/030.0.e/e.nfo',
        }
        t.library._movie_nfos = {
            'f/a.nfo': sentinel.values_a,
            'f/b.nfo': sentinel.values_b,
            'f/c.nfo': sentinel.values_c,
            'f/d.nfo': sentinel.values_d,
            'f/e.nfo': sentinel.values_e,
        }
        t.library._nfo_videos = {
            'f/a.nfo': 'f/a.mkv',
            'f/b.nfo': 'f/b.mkv',
            'f/c.nfo': 'movies/x/020.0.c/c.mkv',
            'f/d.nfo': 'f/d.mkv',
            'f/e.nfo': 'movies/x/030.0.e/e.mkv',
        }
        t.library._placements = {
            'movies/x/020.0.c/c.mkv': placement('keep'),
            'f/d.mkv': placement('movie'),
            'movies/x/030.0.e/e.mkv': placement('keep'),
        }
        t.library._rules = {
            'f/a.nfo': rule(movie='a', collection='x', order='090.0'),
            'f/a.mkv': rule(
                movie='a', collection='x', order='010.0', label='hd'
            ),
            'f/b.mkv': rule(movie='b', collection='y', order='010.0'),
            'f/c.nfo': rule(movie='c', collection='x', order='020.0'),
            'movies/x/020.0.c/c.mkv': rule(),
            'f/d.nfo': rule(movie='d', collection='x', order='030.0'),
            'f/d.mkv': rule(movie='d'),
            'f/e.nfo': rule(movie='e', collection='y', order='040.0'),
            'movies/x/030.0.e/e.mkv': rule(
                movie='e', collection='x', order='030.0'
            ),
        }
        t.catalog.collection_tables = {'x': sentinel.table_x}

        with t.subTest('a collection with a table'):
            ret = t.library._film_nfo('f/a.nfo')

            t.assertIs(ret, film_nfo.return_value)
            film_nfo.assert_called_once_with(
                'f/a.nfo',
                'movies/x/010.0.a/a.nfo',
                sentinel.values_a,
                t.library._rules['f/a.mkv'],
                sentinel.table_x,
            )

        with t.subTest('a collection without a table'):
            film_nfo.reset_mock()

            ret = t.library._film_nfo('f/b.nfo')

            t.assertIs(ret, film_nfo.return_value)
            film_nfo.assert_called_once_with(
                'f/b.nfo',
                'movies/y/010.0.b/b.nfo',
                sentinel.values_b,
                t.library._rules['f/b.mkv'],
                library.CollectionTable('y'),
            )

        with t.subTest('a kept video'):
            film_nfo.reset_mock()

            ret = t.library._film_nfo('f/c.nfo')

            t.assertIs(ret, film_nfo.return_value)
            film_nfo.assert_called_once_with(
                'f/c.nfo',
                'movies/x/020.0.c/c.nfo',
                sentinel.values_c,
                t.library._rules['f/c.nfo'],
                sentinel.table_x,
            )

        with t.subTest('a kept video under a rule with a collection'):
            film_nfo.reset_mock()

            ret = t.library._film_nfo('f/e.nfo')

            t.assertIs(ret, film_nfo.return_value)
            film_nfo.assert_called_once_with(
                'f/e.nfo',
                'movies/x/030.0.e/e.nfo',
                sentinel.values_e,
                t.library._rules['movies/x/030.0.e/e.mkv'],
                sentinel.table_x,
            )

        with t.subTest('a placed video outside a collection'):
            film_nfo.reset_mock()

            ret = t.library._film_nfo('f/d.nfo')

            t.assertIs(ret, film_nfo.return_value)
            film_nfo.assert_called_once_with(
                'f/d.nfo',
                'movies/d/d.nfo',
                sentinel.values_d,
                t.library._rules['f/d.mkv'],
                library.CollectionTable(''),
            )

    def test__listed_videos(t) -> None:
        t.listing.files = [
            Mock(spec=['path'], path=name)
            for name in ('x/a.b.mkv', 'x/C.MP4', 'x/a.b-poster.jpg', 'x/mkv')
        ]

        ret = t.library._listed_videos

        t.assertEqual(ret, frozenset({'x/a.b', 'x/C'}))

    def test__collection_problems(t) -> None:
        t.catalog.collections = {
            name: rule(match=re.compile(pattern))
            for name, pattern in (
                ('x', '^x/'),
                ('sa\u3164ga', '^staging\u3164/'),
            )
        }
        t.library._listed_movie_folders = {'sa\u3164ga', 'film.2001'}

        ret = t.library._collection_problems

        t.assertEqual(
            ret,
            [
                (
                    "collection in the rule '^staging\\u3164/' names a "
                    "folder of movies/ with a video: 'sa\\u3164ga'; "
                    'give the collection another name'
                )
            ],
        )

    def test__listed_movie_folders(t) -> None:
        for title, path, expected in (
            ('takes a folder with a video', 'movies/saga/film.mkv', {'saga'}),
            ('folds the case of the name', 'movies/Saga/film.mkv', {'saga'}),
            ('takes a folder with a video named .mkv', 'movies/f/.mkv', {'f'}),
            (
                'leaves out a file that is not a video',
                'movies/saga/film.nfo',
                set(),
            ),
            (
                'leaves out a video below a sub-folder',
                'movies/film.2001/sub/clip.mkv',
                set(),
            ),
            (
                'leaves out a video directly in movies/',
                'movies/top.mkv',
                set(),
            ),
            ('leaves out a video outside movies/', 'staging/x/a.mkv', set()),
        ):
            with t.subTest(title):
                t.library.__dict__.pop('_listed_movie_folders', None)
                t.library.__dict__.pop('_tree', None)
                t.listing.files = [Mock(spec=['path'], path=path)]

                ret = t.library._listed_movie_folders

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.LibraryTree', autospec=True)
    def test__tree(t, library_tree_class: Mock) -> None:
        for label, collections, expected in (
            (
                'gives the collections of the catalog',
                {'c': sentinel.rule},
                frozenset({'c'}),
            ),
            ('gives an empty set without collections', {}, frozenset()),
        ):
            with t.subTest(label):
                library_tree_class.reset_mock()
                t.library.__dict__.pop('_tree', None)
                t.catalog.collections = collections

                ret = t.library._tree

                t.assertIs(ret, library_tree_class.return_value)
                library_tree_class.assert_called_once_with(
                    t.listing, collections=expected
                )

    @patch(f'{SRC}.Show', autospec=True)
    def test__shows(t, show_class: Mock) -> None:
        t.library._show_members = {'x': [sentinel.episode, sentinel.extra]}
        t.library._media = {'x': sentinel.media}

        ret = t.library._shows

        t.assertEqual(ret, {'x': show_class.return_value})
        show_class.assert_called_once_with(
            'x', [sentinel.episode, sentinel.extra], sentinel.media
        )

    def test__show_members(t) -> None:
        with t.subTest('groups the episodes and the extras of each show'):
            episode = placement('episode')
            extra = placement('extra')
            t.library._placements = {
                'a.mkv': episode,
                'b.mkv': extra,
                'c.mkv': placement('movie'),
                'd.mkv': placement('extra'),
            }
            t.library._rules = {
                'a.mkv': rule(show='x', regular_seasons=1),
                'b.mkv': rule(show='x', regular_seasons=1),
                'c.mkv': rule(movie='m.2001', show='x'),
                'd.mkv': rule(movie='m.2001', show='x', extra=True),
            }

            ret = t.library._show_members

            t.assertEqual(ret, {'x': [episode, extra]})

        with t.subTest('raises ValueError for a rule without the number'):
            t.library.__dict__.pop('_show_members', None)
            t.library._placements = {'b.mkv': placement('extra')}
            t.library._rules = {'b.mkv': rule(show='x\ty', extra=True)}

            with t.assertRaises(ValueError) as caught:
                t.library._show_members

            t.assertEqual(
                str(caught.exception),
                'show rule without regular_seasons: x\\ty',
            )

        with t.subTest('groups episodes whose numbers fit the digits'):
            t.library.__dict__.pop('_show_members', None)
            episode = placement('episode', episode=98, episode_count=2)
            extra = placement('extra', episode=150, episode_count=1)
            t.library._placements = {'a.mkv': episode, 'b.mkv': extra}
            t.library._rules = {
                'a.mkv': rule(show='x', regular_seasons=1, episode_digits=2),
                'b.mkv': rule(show='x', regular_seasons=1, episode_digits=2),
            }

            ret = t.library._show_members

            t.assertEqual(ret, {'x': [episode, extra]})

        for episode_number, count in ((99, 2), (100, 1)):
            with t.subTest(
                'raises ValueError for an episode number with more digits',
                episode=episode_number,
                count=count,
            ):
                t.library.__dict__.pop('_show_members', None)
                t.library._placements = {
                    'a\t.mkv': placement(
                        'episode', episode=episode_number, episode_count=count
                    )
                }
                t.library._rules = {
                    'a\t.mkv': rule(
                        match=re.compile('^\u3164'),
                        show='x\ty',
                        regular_seasons=1,
                        episode_digits=2,
                    )
                }

                with t.assertRaises(ValueError) as caught:
                    t.library._show_members

                t.assertEqual(
                    str(caught.exception),
                    'episode number 100 needs more than 2 digits for '
                    "x\\ty in the rule '^\\u3164': a\\t.mkv",
                )

    @patch.object(Library, '_staged', autospec=True)
    @patch(f'{SRC}.Media', autospec=True)
    def test__media(t, media_class: Mock, staged: Mock) -> None:
        t.library._show_members = {'x': [], 'y': []}
        t.library._kept_media = {}

        ret = t.library._media

        t.assertEqual(
            ret,
            {'x': media_class.return_value, 'y': media_class.return_value},
        )
        t.assertEqual(
            staged.mock_calls, [call(t.library, 'x'), call(t.library, 'y')]
        )
        t.assertEqual(
            media_class.mock_calls,
            [call(staged.return_value), call(staged.return_value)],
        )

        with t.subTest('adds the staged media of the kept show folders'):
            del t.library._media
            t.library._kept_media = {'z': sentinel.kept}

            ret = t.library._media

            t.assertEqual(ret['z'], sentinel.kept)

    def test__staged(t) -> None:
        t.library._new_copies = {'x': [sentinel.new]}
        t.library._kept_videos = {
            'shows/x': ['shows/x/s01/x.s01e01.mkv', 'shows/x/x.mkv'],
            'shows/y': ['shows/y/y.s01e01.mkv'],
        }
        t.library._placements = {
            'shows/x/s01/x.s01e01.mkv': sentinel.first,
            'shows/x/x.mkv': sentinel.second,
        }
        t.library._rules = {
            'shows/x/s01/x.s01e01.mkv': rule(action='keep', label='en'),
            'shows/x/x.mkv': None,
        }

        with t.subTest('stages the new videos, then each kept video'):
            ret = t.library._staged('x')

            t.assertEqual(
                ret,
                [
                    sentinel.new,
                    library.StagedCopy(
                        source='shows/x/s01/x.s01e01.mkv',
                        show='x',
                        folder='shows/x/s01',
                        label='en',
                        labelled=False,
                        placement=sentinel.first,
                    ),
                    library.StagedCopy(
                        source='shows/x/x.mkv',
                        show='x',
                        folder='shows/x',
                        label='',
                        labelled=False,
                        placement=sentinel.second,
                    ),
                ],
            )
            t.assertEqual(t.library._new_copies, {'x': [sentinel.new]})

        with t.subTest('stages nothing for a show without videos'):
            ret = t.library._staged('z')

            t.assertEqual(ret, [])

        with t.subTest('marks a kept video whose name holds its label'):
            video = 'shows/x/x.s01e02.en.mkv'
            t.library._kept_videos = {'shows/x': [video]}
            t.library._placements = {video: sentinel.labelled}
            t.library._rules = {video: rule(action='keep', label='en')}

            ret = t.library._staged('x')

            t.assertIs(ret[-1].labelled, True)

    @patch.object(Library, '_new_copy', autospec=True)
    @patch.object(Library, '_videos', new=['a.mkv', 'b.mkv', 'c.mkv', 'd.mkv'])
    def test__new_copies(t, new_copy: Mock) -> None:
        first = Mock(spec=['show'], show='x')
        second = Mock(spec=['show'], show='y')
        third = Mock(spec=['show'], show='x')
        new_copy.side_effect = [first, None, second, third]

        ret = t.library._new_copies

        t.assertEqual(ret, {'x': [first, third], 'y': [second]})
        t.assertEqual(
            new_copy.mock_calls,
            [call(t.library, path) for path in t.library._videos],
        )

    @patch(f'{SRC}.episode_folder', autospec=True)
    def test__new_copy(t, episode_folder: Mock) -> None:
        t.library._rules = {'a.mkv': rule(show='x', regular_seasons=2)}

        with t.subTest('stages a new episode with a season'):
            episode = Mock(
                spec=['kind', 'season', 'regular_seasons'],
                kind='episode',
                season=1,
                regular_seasons=2,
            )
            t.library._placements = {'a.mkv': episode}

            ret = t.library._new_copy('a.mkv')

            t.assertEqual(
                ret,
                library.StagedCopy(
                    source='a.mkv',
                    show='x',
                    folder=episode_folder.return_value,
                    label='',
                    labelled=False,
                    placement=episode,
                ),
            )
            episode_folder.assert_called_once_with('x', episode, 2)

        for kind, season in (('episode', None), ('extra', 1), ('keep', 1)):
            with t.subTest('stages no other video', kind=kind, season=season):
                t.library._placements = {
                    'a.mkv': placement(kind, season=season)
                }

                ret = t.library._new_copy('a.mkv')

                t.assertIsNone(ret)

    @patch(f'{SRC}.is_video', autospec=True)
    @patch(f'{SRC}.Media', autospec=True)
    def test__film_media(t, media_class: Mock, is_video: Mock) -> None:
        files = (
            ('in/f.mkv', 'movies/f/f.mkv', 'movies', 'movies/f'),
            ('in/x.mkv', 'movies/f/extras/x.mkv', 'movies', 'movies/f'),
            ('movies/f/k.mkv', 'movies/f/k.mkv', 'movies', 'movies/f'),
            ('in/g.mkv', 'movies/g/g.mkv', 'movies', 'movies/g'),
            ('in/p.jpg', 'movies/f/p.jpg', 'movies', 'movies/f'),
            ('in/e.mkv', 'shows/s/e.mkv', 'shows', 'shows/s'),
        )
        t.library._video_targets = {old: new for old, new, _, _ in files}
        kinds = {'in/x.mkv': 'other', 'movies/f/k.mkv': 'keep'}
        t.library._placements = {
            old: placement(kinds.get(old, 'movie')) for old, *_ in files
        }
        t.library._tree = Mock(spec=['place'])
        t.library._tree.place.side_effect = {
            new: Mock(spec=['side', 'folder'], side=side, folder=folder)
            for _, new, side, folder in files
        }.get
        is_video.side_effect = lambda path: path.endswith('.mkv')
        media_class.side_effect = [sentinel.f, sentinel.g]
        copies = {
            old: library.StagedCopy(
                source=old,
                show='',
                folder=folder,
                label='',
                labelled=False,
                placement=t.library._placements[old],
                new=new,
            )
            for old, new, folder in (
                ('in/f.mkv', 'movies/f/f.mkv', 'movies/f'),
                ('in/x.mkv', 'movies/f/extras/x.mkv', 'movies/f/extras'),
                ('movies/f/k.mkv', 'movies/f/k.mkv', 'movies/f'),
                ('in/g.mkv', 'movies/g/g.mkv', 'movies/g'),
            )
        }

        ret = t.library._film_media

        t.assertEqual(ret, {'movies/f': sentinel.f, 'movies/g': sentinel.g})
        t.assertEqual(
            media_class.mock_calls,
            [
                call(
                    [
                        copies['in/f.mkv'],
                        copies['in/x.mkv'],
                        copies['movies/f/k.mkv'],
                    ]
                ),
                call([copies['in/g.mkv']]),
            ],
        )

    @patch.object(Library, '_staged', autospec=True)
    @patch(f'{SRC}.Media', autospec=True)
    def test__kept_media(t, media_class: Mock, staged: Mock) -> None:
        t.library._show_members = {'x': []}
        t.library._kept_videos = {
            'shows/x': ['shows/x/x.s01e01.mkv'],
            'shows/y': ['shows/y/y.s01e01.mkv'],
            'movies/m.2001': ['movies/m.2001/m.2001.mkv'],
        }

        ret = t.library._kept_media

        t.assertEqual(ret, {'y': media_class.return_value})
        staged.assert_called_once_with(t.library, 'y')
        media_class.assert_called_once_with(staged.return_value)

    @patch(f'{SRC}.holds_sub_episode', autospec=True)
    def test__targets(t, holds_sub_episode: Mock) -> None:
        t.library._left_nomedia = Mock(spec=[], return_value={})
        t.library._actor_namesake_targets = {}
        t.library._kept_follows = {}

        with t.subTest('places each kind of file'):
            holds_sub_episode.return_value = False
            show = Mock(spec=['path'])
            show.path.return_value = 'shows/x/x.s01e01.mkv'
            t.library._shows = {'x': show}
            t.library._subtitles = {'s.srt': ('movies/m/m.en.srt', '')}
            t.library._nfo_targets = {'f/f.nfo': 'movies/x/010.0.f/f.nfo'}
            t.library._thumb_targets = {
                'e-thumb.jpg': 'shows/x/x.s01e01-thumb.jpg'
            }
            episode = placement('episode', season=1, episode=1)
            labelled = placement('episode', season=1, episode=1)
            t.library._provisional_labels = {}
            t.library._unlabelled_copies = frozenset()
            t.library._mislabelled_copies = frozenset()
            t.library._reused_labels = frozenset()
            cases = (
                ('e.mkv', episode,
                 rule(show='x'),
                 'shows/x/x.s01e01.mkv'),
                ('l/e.mkv', labelled,
                 rule(show='x', label='ja'),
                 'shows/x/x.s01e01.mkv'),
                ('f/m.mkv', placement('movie'), rule(movie='m.2001'),
                 'movies/m.2001/m.2001.mkv'),
                ('l/m.mkv', placement('movie'),
                 rule(movie='m.2001', label='en'),
                 'movies/m.2001/m.2001.en.mkv'),
                ('f/m-poster.jpg', placement('artwork', extension='jpg'),
                 rule(movie='m.2001'), 'movies/m.2001/m.2001-poster.jpg'),
                ('f/.actors/A_B.jpg', placement('artwork'),
                 rule(movie='m.2001'), 'movies/m.2001/.actors/A_B.jpg'),
                ('l/m-poster.jpg', placement('artwork', extension='jpg'),
                 rule(movie='m.2001', label='en'),
                 'movies/m.2001/m.2001.en-poster.jpg'),
                ('l/.actors/A_B.jpg', placement('artwork'),
                 rule(movie='m.2001', label='en'),
                 'movies/m.2001/.actors/A_B.jpg'),
                ('Pack/Sub Dir/Clip 1.mp4',
                 placement('other', extension='mp4'),
                 rule(match=re.compile('^Pack/'), other='other/pack'),
                 'other/pack/sub.dir/clip.1.mp4'),
                ('n.nfo', placement('remove'), None, '_removed/n.nfo'),
                ('r.txt', placement('readme'), rule(show='x', readme=True),
                 '_removed/r.txt'),
                ('d.mkv', placement('delete'), rule(action='delete'), ''),
                ('k/k.srt', placement('keep', extension='srt'),
                 rule(action='keep'), 'k/k.srt'),
                ('s.srt', placement('subtitle'), None, 'movies/m/m.en.srt'),
                ('f/f.nfo', placement('nfo', extension='nfo'),
                 rule(movie='f', collection='x', order='010.0'),
                 'movies/x/010.0.f/f.nfo'),
                ('e-thumb.jpg', placement('thumb', extension='jpg'),
                 rule(show='x'), 'shows/x/x.s01e01-thumb.jpg'),
                ('s/S1/Season01-Poster.JPG',
                 placement('artwork', show_artwork_path='season01-poster.jpg'),
                 rule(show='x'), 'shows/x/season01-poster.jpg'),
                ('s/S1/.actors/A_B.jpg',
                 placement('artwork', show_artwork_path=''),
                 rule(show='x'), 'shows/x/.actors/A_B.jpg'),
                ('s/S1/TVShow.NFO', placement('tvshow'),
                 rule(show='x'), 'shows/x/tvshow.nfo'),
                ('movies/m/README.md', placement('folder_readme'),
                 rule(movie='m.2001'), 'movies/m.2001/README.md'),
                ('movies/old/README.md', placement('collection_readme'),
                 rule(movie='m.2001', collection='c'), 'movies/c/README.md'),
            )  # fmt: skip
            t.library._placements = {case[0]: case[1] for case in cases}
            t.library._rules = {case[0]: case[2] for case in cases}

            ret = t.library._targets

            t.assertEqual(ret, {case[0]: case[3] for case in cases})
            t.assertEqual(
                show.path.call_args_list,
                [call(episode, '', ''), call(labelled, 'ja', '')],
            )

        for numbers in ({'season': 1}, {}):
            with t.subTest(
                'raises ValueError for an episode without a number',
                numbers=numbers,
            ):
                t.library.__dict__.pop('_targets', None)
                t.library.__dict__.pop('_video_targets', None)
                t.library._placements = {
                    'n\t.mkv': placement('episode', **numbers)
                }
                t.library._rules = {
                    'n\t.mkv': rule(match=re.compile('^n\t'), show='x')
                }
                t.library._subtitles = {}
                t.library._nfo_targets = {}
                t.library._thumb_targets = {}

                with t.assertRaises(ValueError) as caught:
                    t.library._targets

                t.assertEqual(
                    str(caught.exception),
                    "episode without a number: n\\t.mkv; rule '^n\\t'; give "
                    'it a copy of that rule that matches it alone and sets '
                    "season and episode, or a rule with action = 'keep' or "
                    "'remove', above each rule that fits it",
                )

        with t.subTest('raises ValueError for an episode without a season'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            t.library._placements = {
                'n\t.mkv': placement('episode', episode=5)
            }
            t.library._rules = {
                'n\t.mkv': rule(match=re.compile('^n\t'), show='x')
            }

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                "episode 5 without a season: n\\t.mkv; rule '^n\\t'; give "
                'it a copy of that rule that matches it alone and sets '
                "season, or a rule with action = 'keep' or 'remove', above "
                'each rule that fits it',
            )

        with t.subTest('gives a copy its provisional label'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            show.reset_mock()
            copy = placement('episode', season=1, episode=1)
            t.library._placements = {'c/e.mkv': copy}
            t.library._rules = {'c/e.mkv': rule(show='x')}
            t.library._provisional_labels = {'c/e.mkv': 'copy1'}

            ret = t.library._targets

            t.assertEqual(ret, {'c/e.mkv': 'shows/x/x.s01e01.mkv'})
            show.path.assert_called_once_with(copy, 'copy1', '')

        with t.subTest('raises ValueError for the first copy without a label'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            t.library._placements = {
                'kept\t.mkv': placement('keep', season=1, episode=1),
                'placed.mkv': placement('episode', season=1, episode=1),
            }
            t.library._rules = {
                'kept\t.mkv': rule(action='keep'),
                'placed.mkv': rule(show='x'),
            }
            t.library._unlabelled_copies = frozenset({
                'placed.mkv', 'kept\t.mkv',
            })  # fmt: skip
            t.library._unlabelled_copy = Mock(
                spec=[], side_effect='{} and the reason'.format
            )

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                'copy without a label: kept\t.mkv and the reason',
            )

        with t.subTest('raises ValueError for a kept copy without its label'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            t.library._placements = {
                'kept\t.mkv': placement('keep', season=1, episode=1),
            }
            t.library._rules = {
                'kept\t.mkv': rule(action='keep', label='e\tn')
            }
            t.library._unlabelled_copies = frozenset()
            t.library._mislabelled_copies = frozenset({'kept\t.mkv'})

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                'kept copy without its label: kept\\t.mkv; keep rule label '
                "'e\\tn'",
            )

        with t.subTest('raises ValueError for a copy with a kept label'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            t.library._placements = {
                'placed\t.mkv': placement('episode', season=1, episode=1),
            }
            t.library._rules = {'placed\t.mkv': rule(show='x', label='en')}
            t.library._unlabelled_copies = frozenset()
            t.library._mislabelled_copies = frozenset()
            t.library._reused_labels = frozenset({'placed\t.mkv'})
            placed_copy = staged('placed\t.mkv', 'x', ['s01e01'], label='en')
            t.library._copies = {'placed\t.mkv': placed_copy}
            holders_media = Mock(spec=['kept_holders'])
            holders_media.kept_holders.return_value = ['kept\t.mkv']
            t.library._media = {'x': holders_media}

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                'copy with the label of a kept copy: placed\\t.mkv; '
                'kept copy kept\\t.mkv',
            )

        with t.subTest('raises ValueError for a name with a sub-episode'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            holds_sub_episode.reset_mock()
            holds_sub_episode.return_value = True
            show = Mock(spec=['path'])
            show.path.return_value = 'shows/x/x.s01e01\t.3d.mkv'
            t.library._shows = {'x': show}
            t.library._subtitles = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            t.library._placements = {
                'e.mkv': placement('episode', season=1, episode=1),
            }
            t.library._rules = {
                'e.mkv': rule(match=re.compile('^e\u3164'), show='x'),
            }
            t.library._reused_labels = frozenset()

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                'episode name that Kodi reads as a sub-episode in the rule '
                "'^e\\u3164': x.s01e01\\t.3d.mkv",
            )
            holds_sub_episode.assert_called_once_with(
                'shows/x/x.s01e01\t.3d.mkv'
            )

        with t.subTest('passes the lead and the 3D part to the show'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            holds_sub_episode.return_value = False
            show = Mock(spec=['path'])
            show.path.return_value = 'shows/x/x.s01e01.ja.pilot.3d.hsbs.mkv'
            t.library._shows = {'x': show}
            t.library._subtitles = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            titled = placement('episode', season=1, episode=1, title='pilot')
            t.library._placements = {'e.mkv': titled}
            t.library._rules = {'e.mkv': rule(show='x', label='ja.3d.hsbs')}
            t.library._reused_labels = frozenset()

            ret = t.library._targets

            t.assertEqual(
                ret, {'e.mkv': 'shows/x/x.s01e01.ja.pilot.3d.hsbs.mkv'}
            )
            show.path.assert_called_once_with(titled, 'ja', '3d.hsbs')

        with t.subTest('raises ValueError for a name with the rule label'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            show = Mock(spec=['path'])
            show.path.return_value = 'shows/x/x.s01e01.en.pilot.en.mkv'
            t.library._shows = {'x': show}
            t.library._subtitles = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            named = placement(
                'episode', season=1, episode=1, title_holds_label=True
            )
            t.library._placements = {'S/X.S01E01.En\t.Pilot.mkv': named}
            t.library._rules = {
                'S/X.S01E01.En\t.Pilot.mkv': rule(show='x', label='en'),
            }
            t.library._reused_labels = frozenset()

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                'episode name that holds the label of its rule: '
                'S/X.S01E01.En\\t.Pilot.mkv: set the key title in the rule',
            )

        with t.subTest('raises ValueError for a title with an episode code'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            show = Mock(spec=['path'])
            show.path.return_value = 'shows/x/x.s01e01.e03.pilot.mkv'
            t.library._shows = {'x': show}
            t.library._subtitles = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            named = placement(
                'episode', season=1, episode=1, title_holds_code=True
            )
            t.library._placements = {'S/X.S01E01E03\t.Pilot.mkv': named}
            t.library._rules = {'S/X.S01E01E03\t.Pilot.mkv': rule(show='x')}
            t.library._reused_labels = frozenset()

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                'episode title that holds an episode code: '
                'S/X.S01E01E03\\t.Pilot.mkv: set the key title in the rule',
            )

        with t.subTest('raises the label stop first for a name with both'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            show = Mock(spec=['path'])
            show.path.return_value = 'shows/x/x.s01e01.en.s01e02.en.mkv'
            t.library._shows = {'x': show}
            t.library._subtitles = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            named = placement(
                'episode',
                season=1,
                episode=1,
                title_holds_label=True,
                title_holds_code=True,
            )
            t.library._placements = {'S/X.S01E01.En.S01E02.mkv': named}
            t.library._rules = {
                'S/X.S01E01.En.S01E02.mkv': rule(show='x', label='en')
            }
            t.library._reused_labels = frozenset()

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                'episode name that holds the label of its rule: '
                'S/X.S01E01.En.S01E02.mkv: set the key title in the rule',
            )

        with t.subTest('raises ValueError for a 3D copy with a coded title'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            holds_sub_episode.return_value = False
            show = Mock(spec=['path'])
            show.path.return_value = 'shows/x/x.s01e01.e03.ja.3d.hsbs.mkv'
            t.library._shows = {'x': show}
            t.library._subtitles = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            coded = placement(
                'episode',
                season=1,
                episode=1,
                title='e03',
                title_holds_code=True,
            )
            t.library._placements = {'e.mkv': coded}
            t.library._rules = {'e.mkv': rule(show='x', label='ja.3d.hsbs')}
            t.library._reused_labels = frozenset()

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                'episode title that holds an episode code: e.mkv: '
                'set the key title in the rule',
            )

        with t.subTest('raises ValueError for a 3D episode without a title'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            holds_sub_episode.return_value = False
            show = Mock(spec=['path'])
            show.path.return_value = 'shows/x/x.s01e01.ja.3d.hsbs.mkv'
            t.library._shows = {'x': show}
            t.library._subtitles = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            untitled = placement('episode', season=1, episode=1, title='')
            t.library._placements = {'e\t.mkv': untitled}
            t.library._rules = {'e\t.mkv': rule(show='x', label='ja.3d.hsbs')}
            t.library._reused_labels = frozenset()

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                '3D copy of an episode without a title: e\\t.mkv: '
                'set the key title in the rule',
            )

        with t.subTest('raises ValueError for a 3D part in a title'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            holds_sub_episode.return_value = False
            show = Mock(spec=['path'])
            show.path.return_value = 'shows/x/x.s01e01.ja.3d.hsbs.mkv'
            t.library._shows = {'x': show}
            t.library._subtitles = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            titled = placement(
                'episode', season=1, episode=1, title='hsbs.3d.pilot'
            )
            t.library._placements = {'e\t.mkv': titled}
            t.library._rules = {'e\t.mkv': rule(show='x', label='3d.hsbs')}
            t.library._reused_labels = frozenset()

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                '3D copy of an episode with a 3D part in its title: e\\t.mkv: '
                'set the key title in the rule',
            )

        with t.subTest('places a 3D episode with 3d in its title'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            holds_sub_episode.return_value = False
            new = 'shows/x/x.s01e01.the.3d.pilot.3d.hsbs.mkv'
            show = Mock(spec=['path'])
            show.path.return_value = new
            t.library._shows = {'x': show}
            t.library._subtitles = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            titled = placement(
                'episode', season=1, episode=1, title='the.3d.pilot'
            )
            t.library._placements = {'e.mkv': titled}
            t.library._rules = {'e.mkv': rule(show='x', label='3d.hsbs')}
            t.library._reused_labels = frozenset()

            ret = t.library._targets

            t.assertEqual(ret, {'e.mkv': new})
            show.path.assert_called_once_with(titled, '', '3d.hsbs')

        with t.subTest('places a 2D episode with 3d in its title'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            holds_sub_episode.return_value = False
            show = Mock(spec=['path'])
            show.path.return_value = 'shows/x/x.s01e01.ja.3d.pilot.mkv'
            t.library._shows = {'x': show}
            t.library._subtitles = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            titled = placement(
                'episode', season=1, episode=1, title='3d.pilot'
            )
            t.library._placements = {'e.mkv': titled}
            t.library._rules = {'e.mkv': rule(show='x', label='ja')}
            t.library._reused_labels = frozenset()

            ret = t.library._targets

            t.assertEqual(ret, {'e.mkv': 'shows/x/x.s01e01.ja.3d.pilot.mkv'})
            show.path.assert_called_once_with(titled, 'ja', '')

        with t.subTest('places an extra with a sub-episode name'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            holds_sub_episode.reset_mock()
            holds_sub_episode.return_value = True
            show = Mock(spec=['path'])
            show.path.return_value = 'shows/x/extras/x.s01e01.3d.mkv'
            t.library._shows = {'x': show}
            t.library._subtitles = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            t.library._placements = {'x.mkv': placement('extra')}
            t.library._rules = {'x.mkv': rule(show='x')}
            t.library._reused_labels = frozenset()

            ret = t.library._targets

            t.assertEqual(ret, {'x.mkv': 'shows/x/extras/x.s01e01.3d.mkv'})

        with t.subTest('sends each actor namesake to _removed'):
            t.library.__dict__.pop('_targets', None)
            t.library._video_targets = {
                'a/.actors/A_B.jpg': 'movies/m/.actors/A_B.jpg'
            }
            t.library._subtitles = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            t.library._actor_namesake_targets = {
                'a/.actors/A_B.jpg': '_removed/a/.actors/A_B.jpg'
            }

            ret = t.library._targets

            t.assertEqual(
                ret, {'a/.actors/A_B.jpg': '_removed/a/.actors/A_B.jpg'}
            )

        with t.subTest('gives a kept image its follow path when it is free'):
            t.library.__dict__.pop('_targets', None)
            t.library._subtitles = {}
            t.library._actor_namesake_targets = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            t.library._video_targets = {'k/a_art.jpg': 'k/a_art.jpg'}
            t.library._kept_follows = {'k/a_art.jpg': 'k/b.art.jpg'}

            ret = t.library._targets

            t.assertEqual(ret, {'k/a_art.jpg': 'k/b.art.jpg'})

        with t.subTest('keeps a kept image whose follow path is taken'):
            t.library.__dict__.pop('_targets', None)
            t.library._subtitles = {}
            t.library._actor_namesake_targets = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            t.library._video_targets = {
                'k/c_art.jpg': 'k/c_art.jpg',
                'k/c.Art.jpg': 'k/d.Art.jpg',
            }
            t.library._kept_follows = {'k/c_art.jpg': 'k/d.art.jpg'}

            ret = t.library._targets

            t.assertEqual(
                ret,
                {'k/c_art.jpg': 'k/c_art.jpg', 'k/c.Art.jpg': 'k/d.Art.jpg'},
            )

        with t.subTest('keeps 2 kept images of 1 follow path'):
            t.library.__dict__.pop('_targets', None)
            t.library._subtitles = {}
            t.library._actor_namesake_targets = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            t.library._video_targets = {
                'k/e_art.jpg': 'k/e_art.jpg',
                'k/e_Art.jpg': 'k/e_Art.jpg',
            }
            t.library._kept_follows = {
                'k/e_art.jpg': 'k/f.art.jpg',
                'k/e_Art.jpg': 'k/f.art.jpg',
            }

            ret = t.library._targets

            t.assertEqual(
                ret,
                {'k/e_art.jpg': 'k/e_art.jpg', 'k/e_Art.jpg': 'k/e_Art.jpg'},
            )

    @patch(f'{SRC}.Film', autospec=True)
    @patch.object(Library, '_kept_target', autospec=True)
    @patch(f'{SRC}.extra_path', autospec=True)
    @patch.object(Library, '_case_twin', autospec=True)
    def test__target(
        t,
        case_twin: Mock,
        extra_path: Mock,
        kept_target: Mock,
        film_class: Mock,
    ) -> None:
        film_class.of.return_value = film_class.return_value
        t.library._rules = {
            'x/c.mkv': rule(collection='coll', extra=True),
            'shows/x/s01/x.kept.mkv': rule(action='keep'),
            'x/f1.mkv': rule(movie='f1'),
        }
        t.library._mislabelled_copies = frozenset()
        t.library._reused_labels = frozenset()
        t.library._unlabelled_copies = frozenset()

        with t.subTest('places an extra of a collection'):
            film_class.return_value.collection_folder = 'movies/coll'
            extra_path.return_value = 'movies/coll/extras/coll.c.mkv'
            extra = placement('extra')

            ret = t.library._target('x/c.mkv', extra)

            t.assertEqual(ret, 'movies/coll/extras/coll.c.mkv')
            t.assertEqual(extra_path.mock_calls, [call('movies/coll', extra)])
            film_class.of.assert_called_once_with(t.library._rules['x/c.mkv'])

        with t.subTest('places a file of extras/ that is no video'):
            t.library._rules['shows/x/extras/a.pdf'] = rule(show='x')
            extra_path.reset_mock()
            extra_path.return_value = 'shows/x/extras/a.pdf'
            book = placement('extra_file', extension='pdf')

            ret = t.library._target('shows/x/extras/a.pdf', book)

            t.assertEqual(ret, 'shows/x/extras/a.pdf')
            t.assertEqual(extra_path.mock_calls, [call('shows/x', book)])

        with t.subTest('places an extra of a film whose rule sets a show'):
            path = 'movies/m/extras/A.mkv'
            t.library._rules[path] = rule(movie='m', show='x', extra=True)
            film_class.return_value.folder = 'movies/m'
            extra_path.reset_mock()
            extra_path.return_value = path
            extra = placement('extra')

            ret = t.library._target(path, extra)

            t.assertEqual(ret, path)
            t.assertEqual(extra_path.mock_calls, [call('movies/m', extra)])

        with t.subTest('takes the target of a kept file'):
            kept_target.return_value = 'shows/x/s01/x.kept.wide.mkv'
            kept = placement('keep')

            ret = t.library._target('shows/x/s01/x.kept.mkv', kept)

            t.assertEqual(ret, 'shows/x/s01/x.kept.wide.mkv')
            t.assertEqual(
                kept_target.mock_calls,
                [call(t.library, 'shows/x/s01/x.kept.mkv')],
            )

        with t.subTest('places a video of a film'):
            film_class.reset_mock()
            film = t.library._rules['x/f1.mkv']
            film_class.return_value.path.return_value = 'film path'

            ret = t.library._target('x/f1.mkv', placement('movie'))

            t.assertEqual(ret, 'film path')
            t.assertEqual(
                film_class.mock_calls, [call.of(film), call().path('mkv')]
            )

        with t.subTest('stops at 2 names that differ in letter case'):
            path = 'x/T\t.mkv'
            t.library._rules[path] = rule(show='x')
            t.library._provisional_labels = {}
            t.library._shows = {'x': Mock(spec=library.Show)}
            new = 'x/t.mkv'
            t.library._shows['x'].path.return_value = new
            case_twin.return_value = 'x/A\t.mkv'

            with t.assertRaises(ValueError) as caught:
                t.library._target(
                    path, placement('episode', season=1, episode=1)
                )

            t.assertEqual(
                str(caught.exception),
                'copies whose names differ only in letter case: x/A\\t.mkv '
                'and x/T\\t.mkv; give each of them a rule with a label that '
                'changes its name',
            )
            case_twin.assert_called_once_with(t.library, path, new)

        with t.subTest('stops at 2 parts that differ in letter case'):
            t.library._rules[path] = rule(show='x', part=1)

            with t.assertRaises(ValueError) as caught:
                t.library._target(
                    path, placement('episode', season=1, episode=1)
                )

            t.assertEqual(
                str(caught.exception),
                'copies whose names differ only in letter case: x/A\\t.mkv '
                'and x/T\\t.mkv; give each of them a rule with another title, '
                'the same for each part',
            )

        with t.subTest('stops at a title with a part word'):
            case_twin.return_value = ''
            named = placement(
                'episode', season=1, episode=1, title_holds_part=True
            )

            with t.assertRaises(ValueError) as caught:
                t.library._target(path, named)

            t.assertEqual(
                str(caught.exception),
                'episode name that holds a part word beside the key part: '
                'x/T\\t.mkv: set the key title in the rule',
            )

        with t.subTest('stops at a film label that reads as a part'):
            t.library._rules['x/f2.mkv'] = rule(movie='f2', label='cd1')
            part = placement('movie', label_reads_as_part=True)

            with t.assertRaises(ValueError) as caught:
                t.library._target('x/f2.mkv', part)

            t.assertEqual(
                str(caught.exception),
                "film label that Kodi reads as a part: 'cd1' in the rule "
                "'^'; give each file of a film in parts the key part in "
                'place of label, or give a copy of the film another label',
            )

    def test__library_shows(t) -> None:
        x, y = Mock(spec=library.Show), Mock(spec=library.Show)
        t.library._shows = {'x': x, 'y.z': y}

        ret = t.library._library_shows

        t.assertEqual(ret, {'shows/x': x, 'shows/y.z': y})

    @patch.object(Library, '_removed_path', autospec=True)
    def test__actor_namesake_targets(t, removed_path: Mock) -> None:
        removed_path.return_value = '_removed/a/.actors/A_B.jpg'
        t.library.actor_namesakes = frozenset({'a/.actors/A_B.jpg'})

        ret = t.library._actor_namesake_targets

        t.assertEqual(ret, {'a/.actors/A_B.jpg': '_removed/a/.actors/A_B.jpg'})
        removed_path.assert_called_once_with(t.library, 'a/.actors/A_B.jpg')

    def test__mislabelled_copies(t) -> None:
        t.library._media = {
            show: Mock(spec=['mislabelled'], mislabelled=frozenset(paths))
            for show, paths in (
                ('x', ['shows/x/x.s01e02.mkv']),
                ('y', []),
                ('z', ['shows/z/z.s01e01.mkv', 'shows/z/z.s01e02.mkv']),
            )
        }

        ret = t.library._mislabelled_copies

        t.assertEqual(
            ret,
            frozenset({
                'shows/x/x.s01e02.mkv', 'shows/z/z.s01e01.mkv',
                'shows/z/z.s01e02.mkv',
            }),
        )  # fmt: skip

    @patch.object(Library, '_label_holders', autospec=True)
    def test__reused_labels(t, label_holders: Mock) -> None:
        files = {
            'reused.mkv': ('kept.en.mkv', 'copies-x.s01e01'),
            'pair.mkv': ('kept.ja.mkv', 'copies-x.s01e01'),
            'own.mkv': ('', 'copies-x.s01e01'),
            'open.mkv': ('kept.en.mkv', 'copies-x.s01e03'),
            'other-show.mkv': ('', 'copies-y.s01e01'),
        }
        label_holders.side_effect = lambda _, path: files[path][0]
        t.library._copy_cases = {
            path: case for path, (_, case) in files.items()
        }
        t.library._ruled_ids = frozenset({
            'copies-x.s01e01', 'copies-y.s01e01',
        })  # fmt: skip

        ret = t.library._reused_labels

        t.assertEqual(ret, frozenset({'reused.mkv', 'pair.mkv'}))

    def test__label_holders(t) -> None:
        codes = ['s01e01', 's01e02', 's01e03']
        t.library._copies = {
            'placed.mkv': staged('placed.mkv', 'x', codes, label='en'),
        }
        holders = {
            's01e01': ['kept-b.mkv'],
            's01e02': ['kept-a.mkv', 'kept-b.mkv'],
            's01e03': [],
        }
        media = Mock(spec=['kept_holders'])
        media.kept_holders.side_effect = lambda code, _: holders[code]
        t.library._media = {'x': media}

        ret = t.library._label_holders('placed.mkv')

        t.assertEqual(ret, 'kept-a.mkv, kept-b.mkv')
        t.assertEqual(
            media.kept_holders.mock_calls,
            [call(code, 'en') for code in codes],
        )

    def test__case_twin(t) -> None:
        copies = [
            staged('x/A.mkv', 'x', ['s01e01']),
            staged('x/a.mkv', 'x', ['s01e01']),
            staged('x/b.mkv', 'x', ['s01e01']),
            staged('x/C.mkv', 'x', ['s01e02']),
            staged('x/c.mkv', 'x', ['s01e02'], kept=True),
        ]
        t.library._copies = {copy.source: copy for copy in copies}
        t.library._media = staged_media(t.library._copies)
        t.library._sharers = frozenset(
            copy.source for copy in copies if not copy.kept
        )

        for label, path, new, expected in (
            ('a move to the name of the other', 'x/A.mkv', 'x/a.mkv',
             'x/a.mkv'),
            ('a kept name', 'x/a.mkv', 'x/a.mkv', 'x/A.mkv'),
            ('none for another new name', 'x/A.mkv', 'x/a.one.mkv', ''),
            ('none for the new name of another copy', 'x/A.mkv', 'x/b.mkv',
             ''),
            ('none without a second name', 'x/b.mkv', 'x/B.mkv', ''),
            ('none for a kept copy', 'x/C.mkv', 'x/c.mkv', ''),
        ):  # fmt: skip
            with t.subTest(label):
                ret = t.library._case_twin(path, new)

                t.assertEqual(ret, expected)

    @patch.object(Library, '_beside_labelled_copies', autospec=True)
    def test__unlabelled_copies(t, beside_labelled_copies: Mock) -> None:
        beside_labelled_copies.side_effect = lambda _, path: (
            path == 'plain.mkv'
        )
        files = {
            'unlabelled.mkv': ('x', ['s01e01'], rule(show='x')),
            'labelled.mkv': ('x', ['s01e01'], rule(show='x', label='label')),
            'kept.mkv': ('x', ['s01e01'], rule(action='keep')),
            'kept-en.mkv': ('x', ['s01e01'], rule(action='keep', label='en')),
            'kept-pair.mkv': ('x', ['s01e02', 's01e03'], rule(action='keep')),
            'kept-unruled.mkv': ('x', ['s01e04'], rule(action='keep')),
            'unruled.mkv': ('x', ['s01e04'], rule(show='x')),
            'open.mkv': ('x', ['s01e03'], rule(show='x')),
            'other-show.mkv': ('y', ['s01e01'], rule(show='y')),
            'plain.mkv': ('x', ['s01e05'], rule(show='x')),
        }
        t.library._copies = {
            path: staged(path, show, codes, label=file_rule.label)
            for path, (show, codes, file_rule) in files.items()
        }
        t.library._ruled_episodes = frozenset({
            ('x', 's01e01'), ('x', 's01e03'), ('x', 's01e05'),
        })  # fmt: skip
        t.library._kept_paths = frozenset({
            'kept.mkv', 'kept-pair.mkv', 'kept-unruled.mkv',
            'kept-en.mkv',
        })  # fmt: skip
        t.library._open_copies = {'open.mkv': 'copies-x.s01e03'}

        ret = t.library._unlabelled_copies

        t.assertEqual(
            ret, frozenset({'unlabelled.mkv', 'kept.mkv', 'kept-pair.mkv'})
        )

    def test__beside_labelled_copies(t) -> None:
        files = {
            'plain.mkv': ('x', ['s01e01', 's01e02'], rule(show='x')),
            'hsbs.mkv': ('x', ['s01e01'], rule(show='x', label='hsbs.3d')),
            'kept.mkv': (
                'x',
                ['s01e02'],
                rule(action='keep', label='htab.3d'),
            ),
            'other-show.mkv': ('y', ['s01e01'], rule(show='y')),
            '3d-ja.mkv': ('x', ['s01e04'], rule(show='x', label='htab.3d')),
            'ja.mkv': ('x', ['s01e04'], rule(show='x', label='ja')),
            'by-ja.mkv': ('x', ['s01e04'], rule(show='x')),
            'titled.mkv': ('x', ['s01e05'], rule(show='x')),
            'edition.mkv': ('x', ['s01e05'], rule(show='x', label='extended')),
            'kept-plain.mkv': ('x', ['s01e06'], rule(action='keep')),
            'placed.mkv': ('x', ['s01e06'], rule(show='x', label='extended')),
            'kept-cut.mkv': ('x', ['s01e07'], rule(action='keep')),
            'cut.mkv': ('x', ['s01e07'], rule(show='x', label='cut')),
        }
        t.library._copies = {
            path: staged(path, show, codes, label=file_rule.label)
            for path, (show, codes, file_rule) in files.items()
        }
        t.library._media = staged_media(t.library._copies)

        for name, path, expected in (
            ('true when each other copy has a 3D label', 'plain.mkv', True),
            ('false beside a copy with another label', 'by-ja.mkv', False),
            ('false beside a copy without a label', 'hsbs.mkv', False),
            ('true beside an edition copy', 'titled.mkv', True),
            ('true for a kept copy beside an edition', 'kept-plain.mkv', True),
            (
                'false beside a label that reads as a tag',
                'kept-cut.mkv',
                False,
            ),
        ):
            with t.subTest(name):
                ret = t.library._beside_labelled_copies(path)

                t.assertIs(ret, expected)

    @patch(f'{SRC}._stands_beside_plain', autospec=True)
    def test__refusing_copies(t, stands_beside: Mock) -> None:
        copies = [
            staged('plain.mkv', 'x', ['s01e01', 's01e02']),
            staged('long.mkv', 'x', ['s01e01'], label='long'),
            staged('bare.mkv', 'x', ['s01e01']),
            staged('ja.mkv', 'x', ['s01e02'], label='ja'),
            staged('other.mkv', 'x', ['s01e03'], label='ja'),
        ]
        t.library._copies = {copy.source: copy for copy in copies}
        t.library._media = staged_media(t.library._copies)
        stands_beside.side_effect = lambda label: label == '.long'

        ret = t.library._refusing_copies('plain.mkv')

        t.assertEqual([copy.source for copy in ret], ['bare.mkv', 'ja.mkv'])

    @patch.object(Library, '_refusing_copies', autospec=True)
    def test__unlabelled_copy(t, refusing_copies: Mock) -> None:
        for case, label, expected in (
            ('names the label', 'ja\t',
             ('a\\t.mkv beside b\\t.mkv with the label '
              "'ja\\t', which reads as a subtitle tag or starts one")),
            ('names a copy without a label', '',
             'a\\t.mkv beside b\\t.mkv, whose rule holds no label'),
        ):  # fmt: skip
            with t.subTest(case):
                refusing_copies.reset_mock()
                refusing_copies.return_value = [
                    staged('b\t.mkv', 'x', [1], label=label),
                    staged('c.mkv', 'x', [1], label='en'),
                ]

                ret = t.library._unlabelled_copy('a\t.mkv')

                t.assertEqual(ret, expected)
                refusing_copies.assert_called_once_with(t.library, 'a\t.mkv')

    def test__removed_path(t) -> None:
        t.library._taken = frozenset({
            '_removed/shows/x/info.yaml',
            '_removed/shows/x/info.2.yaml',
            '_removed/full/k',
            '_removed/a/x.mkv',
        })  # fmt: skip
        t.library._reserved = t.library._taken | {'_removed/a/x.2.mkv'}
        for path, expected in (
            ('a/junk.nfo', '_removed/a/junk.nfo'),
            ('shows/x/INFO.yaml', '_removed/shows/x/INFO.3.yaml'),
            ('Full/k', '_removed/Full/k.2'),
            ('a/x.mkv', '_removed/a/x.3.mkv'),
            ('a/x.2.mkv', '_removed/a/x.2.mkv'),
        ):
            with t.subTest(path):
                ret = t.library._removed_path(path)
                t.assertEqual(ret, expected)

    @patch.object(Library, '_held_numbers', autospec=True)
    @patch.object(Library, '_beside_labelled_copies', autospec=True)
    def test__provisional_labels(
        t, beside_labelled_copies: Mock, held_numbers: Mock
    ) -> None:
        beside_labelled_copies.side_effect = lambda _, path: (
            path == 'plain.mkv'
        )
        held_numbers.side_effect = lambda _, path: (
            {0, 1, 3} if path.startswith('held') else {0}
        )
        t.library._open_copies = {
            'c.mkv': 'copies-x.s01e01',
            'b.mkv': 'copies-x.s01e01',
            'a.mkv': 'copies-x.s01e01',
            'a.copy10.mkv': 'copies-x.s01e01',
            'a.copy9.mkv': 'copies-x.s01e01',
            'd.mkv': 'copies-x.s01e02',
            'plain.mkv': 'copies-x.s01e03',
            'held.a.mkv': 'copies-x.s01e04',
            'held.b.mkv': 'copies-x.s01e04',
        }
        t.library._rules = {
            'a.mkv': rule(show='x'),
            'b.mkv': rule(show='x', label='ja'),
            'c.mkv': rule(show='x'),
            'a.copy10.mkv': rule(show='x'),
            'a.copy9.mkv': rule(show='x'),
            'd.mkv': rule(show='x'),
            'plain.mkv': rule(show='x'),
            'held.a.mkv': rule(show='x'),
            'held.b.mkv': rule(show='x'),
        }

        ret = t.library._provisional_labels

        t.assertEqual(
            ret,
            {
                'a.copy9.mkv': 'copy1',
                'a.copy10.mkv': 'copy2',
                'a.mkv': 'copy3',
                'c.mkv': 'copy4',
                'd.mkv': 'copy1',
                'held.a.mkv': 'copy2',
                'held.b.mkv': 'copy4',
            },
        )

    def test__held_numbers(t) -> None:
        copies = [
            staged('in/a.copy7.mkv', 'x', ['s01e01']),
            staged('in/t.copy5.mkv', 'x', ['s01e03']),
            staged('in/T.copy5.mkv', 'x', ['s01e03']),
            staged('in/b.mkv', 'x', ['s01e01'], label='cut.copy2'),
            staged('k/a.copy3.mkv', 'x', ['s01e01'], kept=True),
            staged('in/c.mkv', 'x', ['s01e02'], label='copy4'),
        ]
        t.library._copies = {copy.source: copy for copy in copies}
        t.library._media = staged_media(t.library._copies)

        for label, path, expected in (
            ('of the other copies', 'in/a.copy7.mkv', {0, 2, 3}),
            ('of a name in another letter case', 'in/t.copy5.mkv', {0, 5}),
        ):
            with t.subTest(label):
                ret = t.library._held_numbers(path)

                t.assertEqual(ret, expected)

    def test__ruled_episodes(t) -> None:
        files = {
            'ruled.mkv': ('x', ['s01e01'], 'copies-x.s01e01'),
            'ruled-pair.mkv': ('x', ['s01e02', 's01e03'], 'copies-x.s01e03'),
            'open.mkv': ('x', ['s01e04'], 'copies-x.s01e04'),
            'other-show.mkv': ('y', ['s01e01'], 'copies-y.s01e01'),
        }
        t.library._copy_cases = {
            path: case for path, (_, _, case) in files.items()
        }
        t.library._copies = {
            path: staged(path, show, codes)
            for path, (show, codes, _) in files.items()
        }
        t.library._ruled_ids = frozenset({
            'copies-x.s01e01', 'copies-x.s01e03', 'copies-y.s01e01',
        })  # fmt: skip

        ret = t.library._ruled_episodes

        t.assertEqual(
            ret,
            frozenset({
                ('x', 's01e01'), ('x', 's01e02'), ('x', 's01e03'),
                ('y', 's01e01'),
            }),
        )  # fmt: skip

    def test__reserved(t) -> None:
        t.library._taken = frozenset({'_removed/a/x.mkv'})
        t.library._placements = {
            'a/X.2.mkv': placement('remove'),
            'a/n.txt': placement('readme'),
            'b.mkv': placement('episode'),
            'a/.actors/Namesake.jpg': placement('artwork', in_actors=True),
            'a/.actors/Kept.jpg': placement('keep', in_actors=True),
            'a/Poster.jpg': placement('artwork'),
        }

        ret = t.library._reserved

        t.assertEqual(
            ret,
            frozenset(
                {
                    '_removed/a/x.mkv',
                    '_removed/a/x.2.mkv',
                    '_removed/a/n.txt',
                    '_removed/a/.actors/namesake.jpg',
                }
            ),
        )

    @patch(f'{SRC}.removed_files', autospec=True)
    def test__taken(t, removed_files: Mock) -> None:
        t.listing.files = sentinel.files

        ret = t.library._taken

        t.assertEqual(ret, removed_files.return_value)
        removed_files.assert_called_once_with(sentinel.files)

    def test__subtitles(t) -> None:
        t.library._placements = {
            'S/Show.S01E01.mkv': placement('episode'),
            'S/Show.S01E01.srt': subtitle(''),
            'S/Show.S01E01.es.srt': subtitle('es'),
            'F/Film.mkv': placement('movie'),
            'F/Subs/2_English.srt': subtitle('en'),
            'F/Subs/3_English.srt': subtitle('en'),
            'F/Subs/English SDH.srt': subtitle('en', role='sdh'),
            'F/Subs/4_Spanish.srt': subtitle(
                'es', region='latam', role='forced'
            ),
            'F/Subs/5_Spanish.srt': subtitle(
                'es', region='latam', role='forced'
            ),
            'T/Show.S02E03.x265.mkv': placement('episode'),
            'T/Subs/Show.S02E03.x265-G/2_English.srt': subtitle('en'),
            'F/Subs/Film.idx': placement(
                'subtitle', language='en', extension='idx'
            ),
            'F/Subs/Second.idx': placement(
                'subtitle', language='en', extension='idx'
            ),
        }
        t.library._subtitle_placements = t.library._placements
        t.library._rules = {path: None for path in t.library._placements}
        t.library._rules['F/Subs/Film.idx'] = rule(movie='m', tagless=True)
        t.library._rules['F/Subs/Second.idx'] = rule(movie='m', tagless=True)
        t.library._video_targets = {
            'S/Show.S01E01.mkv': 'shows/x/x.s01e01.mkv',
            'F/Film.mkv': 'movies/film.2001/film.2001.mkv',
            'T/Show.S02E03.x265.mkv': 'shows/x/s02/x.s02e03.mkv',
        }
        t.library._held_paths = frozenset()

        ret = t.library._subtitles

        t.assertEqual(
            ret,
            {
                'S/Show.S01E01.srt': (
                    'shows/x/x.s01e01.und.srt',
                    'subtitle-language',
                ),
                'S/Show.S01E01.es.srt': ('shows/x/x.s01e01.es.srt', ''),
                'F/Subs/2_English.srt': (
                    'movies/film.2001/film.2001.en.srt',
                    'subtitles-film.2001',
                ),
                'F/Subs/3_English.srt': (
                    'movies/film.2001/film.2001.en.2.srt',
                    'subtitles-film.2001',
                ),
                'F/Subs/English SDH.srt': (
                    'movies/film.2001/film.2001.en.sdh.srt',
                    '',
                ),
                'F/Subs/4_Spanish.srt': (
                    'movies/film.2001/film.2001.es.latam.forced.srt',
                    'labels-film.2001',
                ),
                'F/Subs/5_Spanish.srt': (
                    'movies/film.2001/film.2001.es.latam.2.forced.srt',
                    'labels-film.2001',
                ),
                'T/Subs/Show.S02E03.x265-G/2_English.srt': (
                    'shows/x/s02/x.s02e03.en.srt',
                    '',
                ),
                'F/Subs/Film.idx': (
                    'movies/film.2001/film.2001.idx',
                    'subtitles-film.2001',
                ),
                'F/Subs/Second.idx': (
                    'movies/film.2001/film.2001.2.idx',
                    'subtitles-film.2001',
                ),
            },
        )

        with t.subTest('numbers the new files of a group after a held name'):
            t.library.__dict__.pop('_subtitles', None)
            t.library._subtitle_videos = {
                'F/Subs/2_English.srt': 'F/Film.mkv',
                'F/Subs/3_English.srt': 'F/Film.mkv',
            }
            t.library._subtitle_placements = {
                'F/Subs/2_English.srt': subtitle('en'),
                'F/Subs/3_English.srt': subtitle('en'),
            }
            t.library._rules = dict.fromkeys(t.library._subtitle_videos)
            t.library._video_targets = {
                'F/Film.mkv': 'movies/film.2001/film.2001.mkv'
            }
            t.library._held_paths = frozenset(
                {'movies/film.2001/film.2001.en.srt'}
            )

            ret = t.library._subtitles

            t.assertEqual(
                ret,
                {
                    'F/Subs/2_English.srt': (
                        'movies/film.2001/film.2001.en.2.srt',
                        'subtitles-film.2001',
                    ),
                    'F/Subs/3_English.srt': (
                        'movies/film.2001/film.2001.en.3.srt',
                        'subtitles-film.2001',
                    ),
                },
            )

        with t.subTest('opens the case of one new file beside a held name'):
            t.library.__dict__.pop('_subtitles', None)
            t.library._subtitle_videos = {'F/English.srt': 'F/Film.mkv'}
            t.library._subtitle_placements = {'F/English.srt': subtitle('en')}
            t.library._rules = {'F/English.srt': None}
            t.library._video_targets = {
                'F/Film.mkv': 'movies/film.2001/film.2001.mkv'
            }
            t.library._held_paths = frozenset(
                {'movies/film.2001/film.2001.en.srt'}
            )

            ret = t.library._subtitles

            t.assertEqual(
                ret,
                {
                    'F/English.srt': (
                        'movies/film.2001/film.2001.en.2.srt',
                        'subtitles-film.2001',
                    ),
                },
            )

        for held, new in (
            ({'film.2001.en.sdh.srt'}, 'film.2001.en.2.sdh.srt'),
            (
                {'film.2001.en.sdh.srt', 'film.2001.en.2.sdh.srt'},
                'film.2001.en.3.sdh.srt',
            ),
        ):
            with t.subTest('a held label opens the labels case', new=new):
                t.library.__dict__.pop('_subtitles', None)
                t.library._subtitle_videos = {
                    'F/English SDH.srt': 'F/Film.mkv'
                }
                t.library._subtitle_placements = {
                    'F/English SDH.srt': subtitle('en', role='sdh')
                }
                t.library._rules = {'F/English SDH.srt': None}
                t.library._video_targets = {
                    'F/Film.mkv': 'movies/film.2001/film.2001.mkv'
                }
                t.library._held_paths = frozenset(
                    f'movies/film.2001/{name}' for name in held
                )

                ret = t.library._subtitles

                t.assertEqual(
                    ret,
                    {
                        'F/English SDH.srt': (
                            f'movies/film.2001/{new}',
                            'labels-film.2001',
                        ),
                    },
                )

        with t.subTest('gives each follower its new path and an empty case'):
            t.library.__dict__.pop('_subtitles', None)
            t.library._follower_targets = {
                'movies/m/m.it.srt': 'movies/m/m.en.it.srt'
            }
            t.library._subtitle_videos = {
                'movies/m/m.it.srt': 'movies/m/m.mp4'
            }

            ret = t.library._subtitles

            t.assertEqual(
                ret, {'movies/m/m.it.srt': ('movies/m/m.en.it.srt', '')}
            )

    def test__nfo_targets(t) -> None:
        t.library._held_extras = frozenset({'shows/x/extras/A.mkv'})
        t.library._nfo_videos = {
            'shows/x/extras/A.NFO': 'shows/x/extras/A.mkv',
            'late/a.nfo': 'shows/x/extras/A.mkv',
            'f/f.nfo': 'f/f.mkv',
            'h/f.hd.nfo': 'h/f.mkv',
            'late/k.nfo': 'movies/x/010.0.k/k.mkv',
        }
        t.library._video_targets = {
            'f/f.mkv': 'movies/x/010.0.f/f.mkv',
            'h/f.mkv': 'movies/x/010.0.f/f.hd.mkv',
            'movies/x/010.0.k/k.mkv': 'movies/x/010.0.k/k.mkv',
            'shows/x/extras/A.mkv': 'shows/x/extras/A.mkv',
        }

        ret = t.library._nfo_targets

        t.assertEqual(
            ret,
            {
                'shows/x/extras/A.NFO': 'shows/x/extras/A.NFO',
                'late/a.nfo': 'shows/x/extras/A.nfo',
                'f/f.nfo': 'movies/x/010.0.f/f.nfo',
                'h/f.hd.nfo': 'movies/x/010.0.f/f.hd.nfo',
                'late/k.nfo': 'movies/x/010.0.k/k.nfo',
            },
        )

    def test__held_extras(t) -> None:
        t.library._placements = {
            'a/A.mkv': placement('extra'),
            'a/B.mkv': placement('extra'),
            'a/C.mkv': placement('episode'),
        }
        t.library._videos = ['a/A.mkv', 'a/B.mkv', 'a/C.mkv']
        t.library._video_targets = {
            'a/A.mkv': 'a/A.mkv',
            'a/B.mkv': 'a/b.mkv',
            'a/C.mkv': 'a/C.mkv',
        }

        ret = t.library._held_extras

        t.assertEqual(ret, frozenset({'a/A.mkv'}))

    def test__thumb_targets(t) -> None:
        t.library._held_extras = frozenset({'x/extras/A.mkv'})
        t.library._picture_videos = {}

        with t.subTest('keeps the image of a held extra at its path'):
            t.library._thumb_videos = {'x/extras/A_B.JPG': 'x/extras/A.mkv'}

            ret = t.library._thumb_targets

            t.assertEqual(ret, {'x/extras/A_B.JPG': 'x/extras/A_B.JPG'})

        t.library.__dict__.pop('_thumb_targets', None)
        with t.subTest('gives the new path of each thumb and image'):
            t.library._thumb_videos = {
                's/a-thumb.jpg': 's/a.mkv',
                'c/a-thumb.PNG': 'c/a.mkv',
                's/a_art.jpg': 's/a.mkv',
            }
            t.library._video_targets = {
                's/a.mkv': 'shows/x/x.s01e01.mkv',
                'c/a.mkv': 'shows/x/x.s01e01.copy1.mkv',
            }
            t.library._placements = {
                's/a-thumb.jpg': placement(
                    'thumb', extension='jpg', image_tail='-thumb'
                ),
                'c/a-thumb.PNG': placement(
                    'thumb', extension='png', image_tail='-thumb'
                ),
                's/a_art.jpg': placement(
                    'image', extension='jpg', image_tail='.art'
                ),
            }

            ret = t.library._thumb_targets

            t.assertEqual(
                ret,
                {
                    's/a-thumb.jpg': 'shows/x/x.s01e01-thumb.jpg',
                    'c/a-thumb.PNG': 'shows/x/x.s01e01.copy1-thumb.png',
                    's/a_art.jpg': 'shows/x/x.s01e01.art.jpg',
                },
            )

        with t.subTest('gives the new path of each picture of a film'):
            t.library.__dict__.pop('_thumb_targets', None)
            t.library._thumb_videos = {}
            t.library._picture_videos = {'f/a.ext-poster.jpg': 'f/a.ext.mkv'}
            t.library._video_targets = {'f/a.ext.mkv': 'movies/a/a.long.mkv'}
            t.library._placements = {
                'f/a.ext-poster.jpg': placement(
                    'artwork', extension='jpg', image_tail='-poster'
                )
            }

            ret = t.library._thumb_targets

            t.assertEqual(
                ret, {'f/a.ext-poster.jpg': 'movies/a/a.long-poster.jpg'}
            )

        t.library._picture_videos = {}
        with t.subTest('gives an image at its new path that path'):
            t.library.__dict__.pop('_thumb_targets', None)
            t.library._thumb_videos = {
                'm/f\t.jpg': 'm/f\t.mkv',
                'm/f\t.Art.jpg': 'm/f\t.mkv',
                'm/f\t-thumb.jpg': 'm/f\t.mkv',
            }
            t.library._video_targets = {'m/f\t.mkv': 'm/f\t.mkv'}
            t.library._placements = {
                'm/f\t.jpg': placement(
                    'image', extension='jpg', image_tail=''
                ),
                'm/f\t.Art.jpg': placement(
                    'image', extension='jpg', image_tail='.art'
                ),
                'm/f\t-thumb.jpg': placement(
                    'thumb', extension='jpg', image_tail='-thumb'
                ),
            }

            ret = t.library._thumb_targets

            t.assertEqual(
                ret,
                {
                    'm/f\t.jpg': 'm/f\t.jpg',
                    'm/f\t.Art.jpg': 'm/f\t.art.jpg',
                    'm/f\t-thumb.jpg': 'm/f\t-thumb.jpg',
                },
            )

    @patch.object(Library, '_rule_video', autospec=True)
    def test__thumb_videos(t, rule_video: Mock) -> None:
        t.library._videos_by_stem = {
            's/a': ['s/a.mkv'],
            's/b': ['s/b.mp4'],
            's/e': ['s/e\t.mkv', 's/e.mp4'],
        }
        t.library._listed_videos = frozenset({'s/a', 's/b', 's/c', 's/e'})
        t.library._video_folders = frozenset({'s'})
        rule_video.return_value = 'shows/x/x.s01e01.mkv'
        with t.subTest('finds the video of each episode thumb'):
            t.library._placements = {
                's/a.mkv': placement('episode'),
                's/a-thumb.jpg': placement('thumb', image_owner='s/a'),
                's/b-thumb.png': placement('thumb', image_owner='s/b'),
                's/b-poster.jpg': placement('artwork', extension='jpg'),
                's/b_art.jpg': placement('image', image_owner='s/b'),
            }

            ret = t.library._thumb_videos

            t.assertEqual(
                ret,
                {
                    's/a-thumb.jpg': 's/a.mkv',
                    's/b-thumb.png': 's/b.mp4',
                    's/b_art.jpg': 's/b.mp4',
                },
            )

        with t.subTest('raises ValueError for an image without a video'):
            t.library.__dict__.pop('_thumb_videos', None)
            t.library._placements = {
                's/c\t.jpg': placement('image', image_owner='s/c'),
            }

            with t.assertRaises(ValueError) as caught:
                t.library._thumb_videos

            t.assertEqual(
                str(caught.exception),
                'image without a video: s/c\\t.jpg; '
                'give it an action rule above each rule that fits it',
            )

        with t.subTest('raises ValueError for an image of two videos'):
            t.library.__dict__.pop('_thumb_videos', None)
            t.library._placements = {
                's/e\t.jpg': placement('image', image_owner='s/e'),
            }

            with t.assertRaises(ValueError) as caught:
                t.library._thumb_videos

            t.assertEqual(
                str(caught.exception),
                'cannot choose a copy for the image: s/e\\t.jpg; '
                's/e\\t.mkv, s/e.mp4; give it an action rule above each '
                'rule that fits it',
            )

        with t.subTest('raises ValueError for a thumb without a video'):
            t.library.__dict__.pop('_thumb_videos', None)
            t.library._placements = {
                's/c-thumb.jpg': placement('thumb', image_owner='s/c'),
            }

            with t.assertRaises(ValueError) as caught:
                t.library._thumb_videos

            t.assertEqual(
                str(caught.exception),
                'thumb without a video: s/c-thumb.jpg; '
                'give it an action rule above each rule that fits it',
            )

        with t.subTest('raises ValueError for two videos of its stem'):
            t.library.__dict__.pop('_thumb_videos', None)
            t.library._placements = {
                's/e-thumb.jpg': placement('thumb', image_owner='s/e'),
            }

            with t.assertRaises(ValueError) as caught:
                t.library._thumb_videos

            t.assertEqual(
                str(caught.exception),
                'cannot choose a copy for the thumb: s/e-thumb.jpg; '
                's/e\\t.mkv, s/e.mp4; give it an action rule above each '
                'rule that fits it',
            )

        with t.subTest('takes the kept or placed video of a late thumb'):
            t.library.__dict__.pop('_thumb_videos', None)
            t.library._placements = {
                'late/d-thumb.jpg': placement('thumb', image_owner='late/d'),
            }

            ret = t.library._thumb_videos

            t.assertEqual(ret, {'late/d-thumb.jpg': 'shows/x/x.s01e01.mkv'})
            rule_video.assert_called_once_with(
                t.library, 'late/d-thumb.jpg', True
            )

        with t.subTest('takes the kept video in a folder with a video'):
            rule_video.reset_mock()
            t.library.__dict__.pop('_thumb_videos', None)
            t.library._placements = {
                's/d-thumb.jpg': placement('thumb', image_owner='s/d'),
            }

            ret = t.library._thumb_videos

            t.assertEqual(ret, {'s/d-thumb.jpg': 'shows/x/x.s01e01.mkv'})
            rule_video.assert_called_once_with(
                t.library, 's/d-thumb.jpg', False
            )

        with t.subTest('raises ValueError for a late thumb without a video'):
            t.library.__dict__.pop('_thumb_videos', None)
            t.library._placements = {
                'late/none-thumb.jpg': placement(
                    'thumb', image_owner='late/none'
                ),
            }
            rule_video.return_value = ''

            with t.assertRaises(ValueError) as caught:
                t.library._thumb_videos

            t.assertEqual(
                str(caught.exception),
                'thumb without a video: late/none-thumb.jpg; '
                'give it an action rule above each rule that fits it',
            )

    @patch.object(Library, '_rule_video', autospec=True)
    def test__episode_videos(t, rule_video: Mock) -> None:
        t.library._videos_by_stem = {
            's/a': ['s/a.mkv'],
            's/e': ['s/e.mkv', 's/e.mp4'],
        }
        t.library._listed_videos = frozenset({'s/a', 's/b', 's/e'})
        rule_video.return_value = 'shows/x/x.s01e01.mkv'

        with t.subTest('default parameters'):
            ret = t.library._episode_videos('late/c', 'late/c.nfo')

            t.assertEqual(ret, ['shows/x/x.s01e01.mkv'])
            rule_video.assert_called_once_with(t.library, 'late/c.nfo', False)

        for owner, expected in (
            ('s/a', ['s/a.mkv']),
            ('s/b', []),
            ('s/e', ['s/e.mkv', 's/e.mp4']),
        ):
            with t.subTest(owner=owner):
                ret = t.library._episode_videos(owner, f'{owner}.nfo')

                t.assertEqual(ret, expected)

        with t.subTest('a late file of an episode without a kept video'):
            rule_video.return_value = ''

            ret = t.library._episode_videos('late/d', 'late/d.nfo', True)

            t.assertEqual(ret, [])

        t.assertEqual(
            rule_video.mock_calls,
            [
                call(t.library, 'late/c.nfo', False),
                call(t.library, 'late/d.nfo', True),
            ],
        )

    def test__videos_by_stem(t) -> None:
        t.library._placements = {
            's/a.mkv': placement('episode'),
            's/a.mp4': placement('episode', extension='mp4'),
            's/b.x.mp4': placement('movie', extension='mp4'),
            's/a-thumb.jpg': placement('thumb', extension='jpg'),
            's/c.mkv': placement('remove'),
            's/c.mp4': placement('episode', extension='mp4'),
        }

        ret = t.library._videos_by_stem

        t.assertEqual(
            ret,
            {
                's/a': ['s/a.mkv', 's/a.mp4'],
                's/b.x': ['s/b.x.mp4'],
                's/c': ['s/c.mp4'],
            },
        )

    def test__followed_videos(t) -> None:
        t.library._subtitle_videos = {'s/a.en.srt': 's/a.mkv'}
        t.library._thumb_videos = {'s/a-thumb.jpg': 's/a.mkv'}
        t.library._picture_videos = {'f/f-poster.jpg': 'f/f.mkv'}

        ret = t.library._followed_videos

        t.assertEqual(
            ret,
            {
                's/a.en.srt': 's/a.mkv',
                's/a-thumb.jpg': 's/a.mkv',
                'f/f-poster.jpg': 'f/f.mkv',
            },
        )

    def test__cases_of(t) -> None:
        t.library._placements = {
            'v.mkv': placement('episode'),
            'v-thumb.jpg': placement('thumb', extension='jpg'),
        }
        t.library._rules = dict.fromkeys(t.library._placements, rule(show='x'))
        t.library._followed_videos = {'v-thumb.jpg': 'v.mkv'}
        unreadable = Mock(spec=['container'], container='')
        for label, copies, stream, expected in (
            ('a thumb takes the open copies case of its video',
             {'v.mkv': 'copies-x.s01e01'}, None, 'copies-x.s01e01'),
            ('a thumb takes the case of a held video',
             {}, unreadable, 'stream-unreadable'),
        ):  # fmt: skip
            with t.subTest(label):
                t.library.__dict__.pop('_cases_of', None)
                t.library._asked_copies = copies
                t.streams.row.return_value = stream

                ret = t.library._cases_of

                t.assertEqual(
                    ret, {'v.mkv': expected, 'v-thumb.jpg': expected}
                )

        with t.subTest('a thumb of a video without a case has no case'):
            t.library.__dict__.pop('_cases_of', None)
            t.library._asked_copies = {}
            t.streams.row.return_value = None

            ret = t.library._cases_of

            t.assertEqual(ret, {})

        with t.subTest('a picture of a film takes the case of its video'):
            t.library.__dict__.pop('_cases_of', None)
            t.library._placements = {
                'v.mkv': placement('movie'),
                'v-poster.jpg': placement('artwork', extension='jpg'),
            }
            t.library._rules = dict.fromkeys(
                t.library._placements, rule(movie='f')
            )
            t.library._followed_videos = {'v-poster.jpg': 'v.mkv'}
            t.library._asked_copies = {}
            t.streams.row.return_value = unreadable

            ret = t.library._cases_of

            t.assertEqual(
                ret,
                {
                    'v.mkv': 'stream-unreadable',
                    'v-poster.jpg': 'stream-unreadable',
                },
            )

        for label, ruled, expected in (
            ('a subtitle takes its own open case before the case of its video',
             frozenset(), 'labels-x'),
            ('a subtitle takes the case of its video after its own case',
             frozenset({'labels-x'}), 'stream-unreadable'),
        ):  # fmt: skip
            with t.subTest(label):
                t.library.__dict__.pop('_cases_of', None)
                t.library._placements = {
                    'v.mkv': placement('episode'),
                    'v.en.srt': placement('subtitle'),
                }
                t.library._rules = dict.fromkeys(
                    t.library._placements, rule(show='x')
                )
                t.library._followed_videos = {'v.en.srt': 'v.mkv'}
                t.library._subtitles = {
                    'v.en.srt': (sentinel.subtitle, 'labels-x')
                }
                t.library._asked_copies = {}
                t.library._ruled_ids = ruled
                t.streams.row.return_value = unreadable

                ret = t.library._cases_of

                t.assertEqual(
                    ret, {'v.mkv': 'stream-unreadable', 'v.en.srt': expected}
                )

    @patch.object(Library, '_nfo_video', autospec=True)
    def test__nfo_videos(t, nfo_video: Mock) -> None:
        t.library._placements = {
            'f/f.nfo': placement('nfo', extension='nfo'),
            'f/f.mkv': placement('movie'),
            'f/r.nfo': placement('remove', extension='nfo'),
        }
        nfo_video.return_value = 'f/f.mkv'

        ret = t.library._nfo_videos

        t.assertEqual(ret, {'f/f.nfo': 'f/f.mkv'})
        t.assertEqual(nfo_video.mock_calls, [call(t.library, 'f/f.nfo')])

    @patch.object(Library, '_episode_videos', autospec=True)
    @patch.object(Library, '_video_of', autospec=True)
    def test__nfo_video(t, video_of: Mock, episode_videos: Mock) -> None:
        film = rule(movie='f', collection='x', order='010.0')
        t.library._rules = defaultdict(
            lambda: film,
            {'e/e.nfo': rule(show='x'), 'late/e.nfo': rule(show='x')},
        )
        t.library._video_folders = frozenset({'e'})
        t.library._placements = {
            's/f.mkv': placement('movie'),
            's/g.mkv': placement('movie'),
            'movies/x/010.0.f/k.mkv': placement('keep'),
            'movies/x/010.0.f/INFO.yaml': placement('keep', extension='yaml'),
        }
        t.library._ruled_out_stems = frozenset(('s/r', 's/d', 's/z'))

        with t.subTest('takes the video of the name of another .nfo file'):
            video_of.return_value = 'o/o.mkv'

            ret = t.library._nfo_video('o/o.nfo')

            t.assertEqual(ret, 'o/o.mkv')
            t.assertEqual(video_of.mock_calls, [call(t.library, 'o/o.nfo')])

        with t.subTest('takes no film for a movie.nfo file of the extras'):
            path = 'x/extras/movie.nfo'
            t.library._rules[path] = rule(movie='f', extra=True)
            video_of.reset_mock()
            video_of.return_value = 'x/extras/movie.mkv'

            ret = t.library._nfo_video(path)

            t.assertEqual(ret, 'x/extras/movie.mkv')
            t.assertEqual(video_of.mock_calls, [call(t.library, path)])

        with t.subTest('takes the one film of the film folder of its rule'):
            t.library._film_media = film_media(
                {
                    'movies/x/010.0.f': {
                        's/f.mkv': 'movies/x/010.0.f/f.mkv',
                        's/x.mkv': 'movies/x/010.0.f/extras/x.mkv',
                    },
                    'movies/x/020.0.g': {'s/g.mkv': 'movies/x/020.0.g/g.mkv'},
                }
            )

            ret = t.library._nfo_video('s/Movie.nfo')

            t.assertEqual(ret, 's/f.mkv')

        with t.subTest('raises ValueError for two copies of the film'):
            t.library._film_media = film_media(
                {
                    'movies/x/010.0.f': {
                        's/f\t.mkv': 'movies/x/010.0.f/f.mkv',
                        'movies/x/010.0.f/k.mkv': 'movies/x/010.0.f/k.mkv',
                    },
                }
            )

            with t.assertRaises(ValueError) as caught:
                t.library._nfo_video('s\tt/Movie.nfo')

            t.assertEqual(
                str(caught.exception),
                'cannot choose a copy for the .nfo file: s\\tt/Movie.nfo; '
                'movies/x/010.0.f/k.mkv, s/f\\t.mkv',
            )

        with t.subTest('takes the film with the part of its rule'):
            path = 'in/movie.nfo'
            t.library._rules[path] = rule(movie='f', part=2)
            t.library._film_media = film_media(
                {
                    'movies/f': {
                        'in/1.avi': 'movies/f/f.cd1.avi',
                        'in/2.avi': 'movies/f/f.cd2.avi',
                    },
                }
            )

            ret = t.library._nfo_video(path)

            t.assertEqual(ret, 'in/2.avi')

        with t.subTest('raises ValueError for a film folder without a video'):
            t.library._film_media = film_media(
                {
                    'movies/x/020.0.g': {'s/g.mkv': 'movies/x/020.0.g/g.mkv'},
                }
            )

            with t.assertRaises(ValueError) as caught:
                t.library._nfo_video('s\tt/Movie.nfo')

            t.assertEqual(
                str(caught.exception),
                '.nfo file without a video: s\\tt/Movie.nfo'
                "; give it a rule with action = 'keep' "
                '(it stays at its path) or '
                "'remove' (it moves under _removed/) "
                'above each rule that fits it',
            )

        with t.subTest('takes the film of its rule for a ruled-out video'):
            t.library._film_media = film_media(
                {
                    'movies/x/010.0.f': {'s/f.mkv': 'movies/x/010.0.f/f.mkv'},
                }
            )
            video_of.reset_mock()
            video_of.return_value = 's/g.mkv'

            removed = t.library._nfo_video('s/r.nfo')
            deleted = t.library._nfo_video('s/d.nfo')

            t.assertEqual((removed, deleted), ('s/f.mkv', 's/f.mkv'))
            video_of.assert_not_called()

        for path in ('s/n.nfo', 'z/r.nfo', 's/r.a.nfo', 's/en.nfo'):
            with t.subTest(
                'raises the error of _video_of without a ruled-out video',
                path=path,
            ):
                error = ValueError(f'.nfo file without a video: {path}')
                video_of.side_effect = error

                with t.assertRaises(ValueError) as caught:
                    t.library._nfo_video(path)

                t.assertIs(caught.exception, error)

        with t.subTest('takes the video of the stem of an episode .nfo'):
            episode_videos.return_value = ['e/e.mkv']

            ret = t.library._nfo_video('e/e.nfo')

            t.assertEqual(ret, 'e/e.mkv')
            episode_videos.assert_called_once_with(
                t.library, 'e/e', 'e/e.nfo', False
            )

        with t.subTest('lets a placed video take a late episode .nfo'):
            episode_videos.reset_mock()
            episode_videos.return_value = ['e/e.mkv']

            ret = t.library._nfo_video('late/e.nfo')

            t.assertEqual(ret, 'e/e.mkv')
            episode_videos.assert_called_once_with(
                t.library, 'late/e', 'late/e.nfo', True
            )

        with t.subTest('raises ValueError for an episode .nfo without video'):
            episode_videos.return_value = []

            with t.assertRaises(ValueError) as caught:
                t.library._nfo_video('e/e.nfo')

            t.assertEqual(
                str(caught.exception),
                '.nfo file without a video: e/e.nfo'
                "; give it a rule with action = 'keep' "
                '(it stays at its path) or '
                "'remove' (it moves under _removed/) "
                'above each rule that fits it',
            )

        with t.subTest('raises ValueError for two videos of an episode .nfo'):
            episode_videos.return_value = ['e/e.mkv', 'e/e.mp4']

            with t.assertRaises(ValueError) as caught:
                t.library._nfo_video('e/e.nfo')

            t.assertEqual(
                str(caught.exception),
                'cannot choose a copy for the .nfo file: e/e.nfo; '
                'e/e.mkv, e/e.mp4',
            )

    def test__ruled_out_stems(t) -> None:
        t.library._rules = {
            's/r.mkv': rule(action='remove'),
            's/d.mkv': rule(action='delete'),
            'z/r.mkv': rule(action='remove'),
            's/k.mkv': rule(action='keep'),
            's/x_meta.mkv': rule(movie='f', collection='x', order='010.0'),
            's/u.mkv': None,
            's/t.txt': rule(action='remove'),
        }
        t.library._placements = {
            's/r.mkv': placement('remove'),
            's/d.mkv': placement('delete'),
            'z/r.mkv': placement('remove'),
            's/k.mkv': placement('keep'),
            's/x_meta.mkv': placement('remove'),
            's/u.mkv': placement('remove'),
            's/t.txt': placement('remove', extension='txt'),
        }

        ret = t.library._ruled_out_stems

        t.assertEqual(ret, frozenset(('s/r', 's/d', 'z/r')))

    def test__follower_targets(t) -> None:
        t.library._video_targets = {
            'movies/m/m.mp4': 'movies/m/m.en.mp4',
            'shows/x/x.s01e01.mkv': 'shows/x/s01/x.s01e01.mkv',
            'movies/k/k.mkv': 'movies/k/k.mkv',
            'staging/s/s.mkv': 'movies/s/s.mkv',
        }
        t.library._crowded_scripts = Mock(spec=[], return_value={})

        for name, path, video, fields in (
            ('beside it', 'x/extras/A.French.SRT', 'x/extras/A.mkv', {}),
            ('in a folder below', 'x/extras/Subs/A.srt', 'x/extras/A.mkv', {}),
            ('with a language for a stem out of the library form',
             'x/extras/A.srt', 'x/extras/A.mkv', {'language': 'en'}),
            ('with a role for a folder out of the library form',
             'x/extras/B/a.srt', 'x/extras/B/a.mkv', {'role': 'sdh'}),
            ('with a language for an extension in upper case',
             'x/extras/a.srt', 'x/extras/a.MKV', {'language': 'en'}),
            ('with a language in a folder sample',
             'x/extras/sample/a.srt', 'x/extras/sample/a.mkv',
             {'language': 'en'}),
        ):  # fmt: skip
            with t.subTest('keeps the subtitle of a held extra', case=name):
                t.library.__dict__.pop('_follower_targets', None)
                t.library._held_extras = frozenset({video})
                t.library._subtitle_videos = {path: video}
                t.library._rules = {path: rule(show='x', extra=True, **fields)}

                ret = t.library._follower_targets

                t.assertEqual(ret, {path: path})

        with t.subTest('leaves out a subtitle key beside a name in form'):
            t.library.__dict__.pop('_follower_targets', None)
            path = 'x/extras/a.srt'
            t.library._held_extras = frozenset({'x/extras/a.mkv'})
            t.library._subtitle_videos = {path: 'x/extras/a.mkv'}
            t.library._rules = {path: rule(show='x', tagless=True)}

            ret = t.library._follower_targets

            t.assertEqual(ret, {})

        t.library.__dict__.pop('_follower_targets', None)
        with t.subTest('gives each follower the new stem of its video'):
            t.library._subtitle_videos = {
                'movies/m/m.en.srt': 'movies/m/m.mp4',
                'movies/m/m.es.2.srt': 'movies/m/m.mp4',
                'movies/m/m.de.forced.srt': 'movies/m/m.mp4',
                'movies/m/m.it.srt': 'movies/m/m.mp4',
                'movies/m/m.pt.2.srt': 'movies/m/m.mp4',
                'movies/m/m.srt': 'movies/m/m.mp4',
                'movies/m/m.3.SRT': 'movies/m/m.mp4',
                'shows/x/x.s01e01.en.srt': 'shows/x/x.s01e01.mkv',
                'movies/k/k.en.srt': 'movies/k/k.mkv',
            }
            t.library._rules = dict.fromkeys(
                t.library._subtitle_videos, rule(movie='m', label='en')
            )
            t.library._rules['movies/k/k.en.srt'] = None
            t.library._subtitle_placements = dict.fromkeys(
                t.library._subtitle_videos, subtitle('')
            )

            ret = t.library._follower_targets

            t.assertEqual(
                ret,
                {
                    'movies/m/m.en.srt': 'movies/m/m.en.en.srt',
                    'movies/m/m.es.2.srt': 'movies/m/m.en.es.2.srt',
                    'movies/m/m.de.forced.srt': 'movies/m/m.en.de.forced.srt',
                    'movies/m/m.it.srt': 'movies/m/m.en.it.srt',
                    'movies/m/m.pt.2.srt': 'movies/m/m.en.pt.2.srt',
                    'movies/m/m.srt': 'movies/m/m.en.srt',
                    'movies/m/m.3.SRT': 'movies/m/m.en.3.srt',
                    'shows/x/x.s01e01.en.srt': 'shows/x/s01/x.s01e01.en.srt',
                    'movies/k/k.en.srt': 'movies/k/k.en.srt',
                },
            )

        for name, path, video, path_rule in (
            ('leaves out a subtitle outside a library folder',
             'staging/s/s.en.srt', 'staging/s/s.mkv', None),
            ('leaves out a subtitle in another folder than its video',
             'movies/m/Subs/m.en.srt', 'movies/m/m.mp4', None),
            ('leaves out a stem that does not start with the video stem',
             'movies/m/.en.srt', 'movies/m/m.mp4', None),
            ('leaves out a word that is not a tag',
             'movies/m/m.commentary.srt', 'movies/m/m.mp4', None),
            ('leaves out a language name',
             'movies/m/m.English.srt', 'movies/m/m.mp4', None),
            ('leaves out a number beside a role',
             'movies/m/m.en.2.sdh.srt', 'movies/m/m.mp4', None),
            ('leaves out a number beside a region',
             'movies/m/m.es.latam.2.srt', 'movies/m/m.mp4', None),
            ('leaves out a subtitle whose rule sets a subtitle key',
             'movies/m/m.en.srt', 'movies/m/m.mp4', rule(role='')),
        ):  # fmt: skip
            with t.subTest(name):
                t.library.__dict__.pop('_follower_targets', None)
                t.library._subtitle_videos = {path: video}
                t.library._rules = {path: path_rule}
                t.library._subtitle_placements = {path: subtitle('')}

                ret = t.library._follower_targets

                t.assertEqual(ret, {})

        with t.subTest('takes the subtitle extension'):
            t.library.__dict__.pop('_follower_targets', None)
            path = 'movies/m/m.en.srt'
            t.library._subtitle_videos = {path: 'movies/m/m.mp4'}
            t.library._rules = {path: None}
            t.library._subtitle_placements = {
                path: subtitle('en', subtitle_extension='ass')
            }

            ret = t.library._follower_targets

            t.assertEqual(ret, {path: 'movies/m/m.en.en.ass'})
            t.library._crowded_scripts.assert_called_with(
                {path: 'movies/m/m.en.en.ass'}
            )

        with t.subTest('keeps the extension of a crowded script'):
            t.library.__dict__.pop('_follower_targets', None)
            t.library._crowded_scripts.return_value = {
                path: 'movies/m/m.en.en.srt'
            }

            ret = t.library._follower_targets

            t.assertEqual(ret, {path: 'movies/m/m.en.en.srt'})

    @patch.object(Library, '_kept_target', autospec=True)
    def test__crowded_scripts(t, kept_target: Mock) -> None:
        kept_target.side_effect = lambda _, path: path.replace('old/', 'm/')
        t.library._ass_scripts = frozenset({'a.srt', 'a.sub'})
        t.library._placements = {
            'a.srt': placement('subtitle', extension='srt'),
            'a.sub': placement('subtitle', extension='sub'),
        }
        for name, targets, kept, expected in (
            ('no other file', {'a.srt': 'm/a.ass'}, ['old/b.ass'], {}),
            ('a follower', {'a.srt': 'm/b.ass', 'a.ass': 'm/b.ass'}, [],
             {'a.srt': 'm/b.srt'}),
            ('a kept file', {'a.srt': 'm/a.ass'}, ['old/a.ass'],
             {'a.srt': 'm/a.srt'}),
            ('another letter case', {'a.srt': 'm/A.ass'}, ['old/a.ASS'],
             {'a.srt': 'm/A.srt'}),
            ('2 scripts', {'a.srt': 'm/a.ass', 'a.sub': 'm/a.ass'}, [],
             {'a.srt': 'm/a.srt', 'a.sub': 'm/a.sub'}),
            ('a script that keeps its path', {'a.srt': 'a.srt'}, ['a.srt'],
             {}),
        ):  # fmt: skip
            with t.subTest(name):
                t.library._kept_paths = frozenset(kept)

                ret = t.library._crowded_scripts(targets)

                t.assertEqual(ret, expected)

    def test__subtitle_groups(t) -> None:
        with t.subTest(
            'groups by video, language, region, role and extension'
        ):
            t.library._subtitle_placements = {
                'F/Subs/3_English.srt': subtitle('en'),
                'F/Subs/2_English.srt': subtitle('en'),
                'F/Forced.srt': subtitle('en', role='forced'),
                'F/Film.es.srt': subtitle('es'),
                'F/Latam.srt': subtitle('es', region='latam'),
                'F/Film.srt': subtitle(''),
                'F/Film.idx': placement(
                    'subtitle',
                    language='en',
                    extension='idx',
                    role='sdh',
                    region='latam',
                ),
                'G/Other.en.srt': subtitle('en'),
            }
            t.library._rules = dict.fromkeys(t.library._subtitle_placements)
            t.library._rules['F/Film.idx'] = rule(tagless=True)
            t.library._subtitle_videos = {
                'F/Subs/3_English.srt': 'F/video.mkv',
                'F/Subs/2_English.srt': 'F/video.mkv',
                'F/Forced.srt': 'F/video.mkv',
                'F/Film.es.srt': 'F/video.mkv',
                'F/Latam.srt': 'F/video.mkv',
                'F/Film.srt': 'F/video.mkv',
                'F/Film.idx': 'F/video.mkv',
                'G/Other.en.srt': 'G/video.mkv',
            }

            ret = t.library._subtitle_groups

            t.assertEqual(
                ret,
                {
                    ('F/video.mkv', 'en', '', '', 'srt'): [
                        'F/Subs/2_English.srt',
                        'F/Subs/3_English.srt',
                    ],
                    ('F/video.mkv', 'en', '', 'forced', 'srt'): [
                        'F/Forced.srt',
                    ],
                    ('F/video.mkv', 'es', '', '', 'srt'): ['F/Film.es.srt'],
                    ('F/video.mkv', 'es', 'latam', '', 'srt'): ['F/Latam.srt'],
                    ('F/video.mkv', 'und', '', '', 'srt'): ['F/Film.srt'],
                    ('F/video.mkv', '', '', '', 'idx'): ['F/Film.idx'],
                    ('G/video.mkv', 'en', '', '', 'srt'): ['G/Other.en.srt'],
                },
            )

        with t.subTest('orders each group by track, number, then path'):
            t.library._subtitle_placements = {
                'F/Subs/10_English.srt': subtitle('en', track=10),
                'F/Film.en.2.srt': subtitle('en', number=2),
                'F/Film.en.srt': subtitle('en'),
                'F/Subs/9_English.srt': subtitle('en', track=9),
                'F/English.srt': subtitle('en'),
            }
            t.library._rules = dict.fromkeys(t.library._subtitle_placements)
            t.library._subtitle_videos = dict.fromkeys(
                t.library._subtitle_placements, 'F/video.mkv'
            )

            ret = t.library._subtitle_groups

            t.assertEqual(
                ret,
                {
                    ('F/video.mkv', 'en', '', '', 'srt'): [
                        'F/English.srt',
                        'F/Film.en.srt',
                        'F/Film.en.2.srt',
                        'F/Subs/9_English.srt',
                        'F/Subs/10_English.srt',
                    ],
                },
            )

        with t.subTest('leaves out each follower'):
            t.library._subtitle_placements = {
                'movies/m/m.en.srt': subtitle('en'),
                'F/Subs/2_English.srt': subtitle('en'),
            }
            t.library._rules = dict.fromkeys(t.library._subtitle_placements)
            t.library._subtitle_videos = dict.fromkeys(
                t.library._subtitle_placements, 'movies/m/m.mp4'
            )
            t.library._follower_targets = {
                'movies/m/m.en.srt': 'movies/m/m.en.en.srt'
            }

            ret = t.library._subtitle_groups

            t.assertEqual(
                ret,
                {
                    ('movies/m/m.mp4', 'en', '', '', 'srt'): [
                        'F/Subs/2_English.srt',
                    ],
                },
            )

        with t.subTest('groups by the subtitle extension'):
            t.library._subtitle_placements = {
                'F/srt_text.srt': subtitle('en'),
                'F/ass_script.srt': subtitle('en', subtitle_extension='ass'),
            }
            t.library._rules = dict.fromkeys(t.library._subtitle_placements)
            t.library._subtitle_videos = dict.fromkeys(
                t.library._subtitle_placements, 'F/video.mkv'
            )
            t.library._follower_targets = {}

            ret = t.library._subtitle_groups

            t.assertEqual(
                ret,
                {
                    ('F/video.mkv', 'en', '', '', 'srt'): ['F/srt_text.srt'],
                    ('F/video.mkv', 'en', '', '', 'ass'): ['F/ass_script.srt'],
                },
            )

    @patch(f'{SRC}.Placement', autospec=True)
    def test__subtitle_placements(t, placement_class: Mock) -> None:
        t.library._subtitle_videos = {
            'F/Film.2001.en.srt': 'F/Film.2001.1080p.mkv',
            'G/Subs/2_English.srt': 'G/Show.S01E01.mkv',
        }
        t.library._rules = {
            'F/Film.2001.en.srt': sentinel.rule_f,
            'G/Subs/2_English.srt': sentinel.rule_g,
        }
        t.library._video_targets = {
            'F/Film.2001.1080p.mkv': 'movies/film.2001/film.2001.mkv',
            'G/Show.S01E01.mkv': 'shows/show/show.s01e01.mkv',
        }
        t.library._ass_scripts = frozenset({'G/Subs/2_English.srt'})
        placement_class.side_effect = [sentinel.film_en, sentinel.show_en]

        ret = t.library._subtitle_placements

        t.assertEqual(
            ret,
            {
                'F/Film.2001.en.srt': sentinel.film_en,
                'G/Subs/2_English.srt': sentinel.show_en,
            },
        )
        t.assertEqual(
            placement_class.mock_calls,
            [
                call(
                    'F/Film.2001.en.srt',
                    sentinel.rule_f,
                    'Film.2001.1080p',
                    new_video_stem='film.2001',
                    ass_script=False,
                ),
                call(
                    'G/Subs/2_English.srt',
                    sentinel.rule_g,
                    'Show.S01E01',
                    new_video_stem='show.s01e01',
                    ass_script=True,
                ),
            ],
        )

    def test__new_stem(t) -> None:
        t.library._video_targets = {'F/old.mkv': 'movies/film/new.stem.mkv'}

        ret = t.library._new_stem('F/old.mkv')

        t.assertEqual(ret, 'new.stem')

    def test__held_number(t) -> None:
        key = ('F/Film.mkv', 'en', '', '', 'srt')
        t.library._video_targets = {
            'F/Film.mkv': 'movies/film.2001/film.2001.mkv'
        }

        with t.subTest('returns 0 when no held path is a group name'):
            t.library._held_paths = frozenset({
                'movies/film.2001/film.2001.EN.srt',
                'movies/film.2001/film.2001.commentary.srt',
                'movies/film.2001/film.2001.en.sdh.srt',
                'movies/other/film.2001.en.srt',
            })  # fmt: skip

            ret = t.library._held_number(key)

            t.assertEqual(ret, 0)

        with t.subTest('returns 1 for a held name without a number'):
            t.library._held_paths = frozenset(
                {'movies/film.2001/film.2001.en.srt'}
            )

            ret = t.library._held_number(key)

            t.assertEqual(ret, 1)

        with t.subTest('returns the highest held number past a gap'):
            t.library._held_paths = frozenset({
                'movies/film.2001/film.2001.en.srt',
                'movies/film.2001/film.2001.en.3.srt',
            })  # fmt: skip

            ret = t.library._held_number(key)

            t.assertEqual(ret, 3)

        with t.subTest('returns a held number 99'):
            t.library._held_paths = frozenset(
                {'movies/film.2001/film.2001.en.99.srt'}
            )

            ret = t.library._held_number(key)

            t.assertEqual(ret, 99)

        with t.subTest('returns 0 for a held number 100'):
            t.library._held_paths = frozenset(
                {'movies/film.2001/film.2001.en.100.srt'}
            )

            ret = t.library._held_number(key)

            t.assertEqual(ret, 0)

    def test__subtitle_ruling(t) -> None:
        t.catalog.collections = {'c': sentinel.rule}
        key = ('f.mkv', 'en', '', '', '')

        ret = t.library._subtitle_ruling('movies/c/f/f.en.srt', key, 2)

        t.assertEqual(ret, 'subtitles-f')

    def test__subtitle_path(t) -> None:
        t.library._video_targets = {
            'F/Film.mkv': 'movies/film.2001/film.2001.mkv'
        }
        for name, number, key, expected in (
            ('gives number 1 no number tag', 1,
             ('F/Film.mkv', 'es', 'latam', 'forced', 'srt'),
             'movies/film.2001/film.2001.es.latam.forced.srt'),
            ('puts a number past 1 after the region', 2,
             ('F/Film.mkv', 'es', 'latam', 'forced', 'srt'),
             'movies/film.2001/film.2001.es.latam.2.forced.srt'),
            ('gives a tagless number 1 the video stem alone', 1,
             ('F/Film.mkv', '', '', '', 'idx'),
             'movies/film.2001/film.2001.idx'),
            ('gives a tagless number past 1 the number alone', 2,
             ('F/Film.mkv', '', '', '', 'idx'),
             'movies/film.2001/film.2001.2.idx'),
        ):  # fmt: skip
            with t.subTest(name):
                ret = t.library._subtitle_path(key, number)
                t.assertEqual(ret, expected)

    @patch.object(Library, '_kept_target', autospec=True)
    def test__held_paths(t, kept_target: Mock) -> None:
        kept_target.side_effect = lambda _, path: f'new/{path}'
        t.library._kept_paths = frozenset({'kept.srt'})
        t.library._follower_targets = {'follower.srt': 'new/follower.srt'}

        ret = t.library._held_paths

        t.assertEqual(ret, frozenset({'new/kept.srt', 'new/follower.srt'}))

    def test__kept_target(t) -> None:
        tree = Mock(spec=library.LibraryTree)
        t.library._tree = tree

        with t.subTest('takes the kept path that its show gives'):
            tree.place.return_value = Mock(spec=['folder'], folder='shows/x')
            show = Mock(spec=library.Show)
            show.kept_path.return_value = 'shows/x/s01/x.s01e099.d.mkv'
            t.library._library_shows = {'shows/x': show}
            t.library._placements = {
                'shows/x/s01/x.s01e99.d.mkv': placement('keep')
            }

            ret = t.library._kept_target('shows/x/s01/x.s01e99.d.mkv')

            t.assertEqual(ret, 'shows/x/s01/x.s01e099.d.mkv')
            t.assertEqual(
                show.kept_path.mock_calls,
                [call('shows/x/s01/x.s01e99.d.mkv')],
            )
            t.assertEqual(
                tree.place.mock_calls,
                [call('shows/x/s01/x.s01e99.d.mkv')],
            )

        with t.subTest('keeps its path outside a show of the plan'):
            tree.place.reset_mock()
            tree.place.return_value = Mock(spec=['folder'], folder='movies/m')
            t.library._library_shows = {}
            t.library._placements = {'movies/m/m.kept.mkv': placement('keep')}

            ret = t.library._kept_target('movies/m/m.kept.mkv')

            t.assertEqual(ret, 'movies/m/m.kept.mkv')

        with t.subTest('renames a file that starts with a renamed stem'):
            tree.place.reset_mock()
            tree.place.return_value = Mock(spec=['folder'], folder='shows/x')
            show = Mock(spec=library.Show)
            show.kept_path.return_value = 'shows/x/s01/x.s01e099.d.en.srt'
            t.library._library_shows = {'shows/x': show}
            t.library._placements = {
                'shows/x/s01/x.s01e99.d.en.srt': placement(
                    'keep', extension='srt'
                ),
            }
            t.library._reflowed_stems = (
                'shows/x/s01/x.s01e99.d.',
                'shows/x/s01/x.s01e99.d-',
            )

            ret = t.library._kept_target('shows/x/s01/x.s01e99.d.en.srt')

            t.assertEqual(ret, 'shows/x/s01/x.s01e099.d.en.srt')

        with t.subTest('keeps a file that follows no renamed video'):
            tree.place.reset_mock()
            tree.place.return_value = Mock(spec=['folder'], folder='shows/x')
            show = Mock(spec=library.Show)
            show.kept_path.return_value = 'shows/x/s01/x.s01e050.gone.en.srt'
            t.library._library_shows = {'shows/x': show}
            t.library._placements = {
                'shows/x/s01/x.s01e50.gone.en.srt': placement(
                    'keep', extension='srt'
                ),
            }
            t.library._reflowed_stems = (
                'shows/x/s01/x.s01e99.d.',
                'shows/x/s01/x.s01e99.d-',
            )

            ret = t.library._kept_target('shows/x/s01/x.s01e50.gone.en.srt')

            t.assertEqual(ret, 'shows/x/s01/x.s01e50.gone.en.srt')

        with t.subTest('keeps a file of a longer episode code'):
            tree.place.reset_mock()
            tree.place.return_value = Mock(spec=['folder'], folder='shows/x')
            show = Mock(spec=library.Show)
            show.kept_path.return_value = 'shows/x/s01/x.s01e010.en.srt'
            t.library._library_shows = {'shows/x': show}
            t.library._placements = {
                'shows/x/s01/x.s01e10.en.srt': placement(
                    'keep', extension='srt'
                ),
            }
            t.library._reflowed_stems = (
                'shows/x/s01/x.s01e1.',
                'shows/x/s01/x.s01e1-',
            )

            ret = t.library._kept_target('shows/x/s01/x.s01e10.en.srt')

            t.assertEqual(ret, 'shows/x/s01/x.s01e10.en.srt')

        with t.subTest('keeps a file of a longer title'):
            tree.place.reset_mock()
            tree.place.return_value = Mock(spec=['folder'], folder='shows/x')
            show = Mock(spec=library.Show)
            show.kept_path.return_value = 'shows/x/s01/x.s01e005.ab.en.srt'
            t.library._library_shows = {'shows/x': show}
            t.library._placements = {
                'shows/x/s01/x.s01e05.ab.en.srt': placement(
                    'keep', extension='srt'
                ),
            }
            t.library._reflowed_stems = (
                'shows/x/s01/x.s01e05.a.',
                'shows/x/s01/x.s01e05.a-',
            )

            ret = t.library._kept_target('shows/x/s01/x.s01e05.ab.en.srt')

            t.assertEqual(ret, 'shows/x/s01/x.s01e05.ab.en.srt')

    @patch.object(Library, '_kept_target', autospec=True)
    def test__reflowed_stems(t, kept_target: Mock) -> None:
        targets = {
            'shows/x/s01/x.s01e99.d.mkv': 'shows/x/s01/x.s01e099.d.mkv',
            'shows/x/s01/x.s01e100.e.mkv': 'shows/x/s01/x.s01e100.e.mkv',
            'shows/y/s01/y.s01e5.mkv': 'shows/y/s01/y.s01e005.mkv',
        }
        kept_target.side_effect = lambda _, path: targets[path]
        t.library._kept_videos = {
            'shows/x': [
                'shows/x/s01/x.s01e99.d.mkv',
                'shows/x/s01/x.s01e100.e.mkv',
            ],
            'shows/y': ['shows/y/s01/y.s01e5.mkv'],
        }

        ret = t.library._reflowed_stems

        t.assertEqual(
            ret,
            (
                'shows/x/s01/x.s01e99.d.',
                'shows/x/s01/x.s01e99.d-',
                'shows/y/s01/y.s01e5.',
                'shows/y/s01/y.s01e5-',
            ),
        )

    @patch.object(Library, '_kept_target', autospec=True)
    def test__reflowed_videos(t, kept_target: Mock) -> None:
        targets = {
            'shows/x/s01/x.s01e99.d.mkv': 'shows/x/s01/x.s01e099.d.mkv',
            'shows/x/s01/x.s01e100.e.mkv': 'shows/x/s01/x.s01e100.e.mkv',
        }
        kept_target.side_effect = lambda _, path: targets[path]
        t.library._kept_videos = {'shows/x': list(targets)}

        ret = t.library._reflowed_videos

        t.assertEqual(
            ret, {'shows/x/s01/x.s01e99.d': 'shows/x/s01/x.s01e099.d'}
        )

    def test__kept_follows(t) -> None:
        t.library._reflowed_videos = {
            'shows/x/s01/x.s01e99.d': 'shows/x/s01/x.s01e099.d'
        }
        t.library._reflowed_stems = (
            'shows/x/s01/x.s01e99.d.',
            'shows/x/s01/x.s01e99.d-',
        )
        t.library._placements = {
            'shows/x/s01/x.s01e99.d_art.jpg': placement(
                'keep',
                extension='jpg',
                follows_video=True,
                image_owner='shows/x/s01/x.s01e99.d',
                image_tail='.art',
            ),
            'shows/x/s01/x.s01e99.d.art.jpg': placement(
                'keep',
                extension='jpg',
                follows_video=True,
                image_owner='shows/x/s01/x.s01e99.d',
                image_tail='.art',
            ),
            'shows/x/s01/x.s01e99.d_cover.jpg': placement(
                'keep',
                extension='jpg',
                follows_video=False,
                image_owner='shows/x/s01/x.s01e99.d',
                image_tail='.cover',
            ),
            'shows/x/s01/x.s01e05_art.jpg': placement(
                'keep',
                extension='jpg',
                follows_video=True,
                image_owner='shows/x/s01/x.s01e05',
                image_tail='.art',
            ),
        }
        t.library._kept_paths = frozenset(t.library._placements)

        ret = t.library._kept_follows

        t.assertEqual(
            ret,
            {
                'shows/x/s01/x.s01e99.d_art.jpg': (
                    'shows/x/s01/x.s01e099.d.art.jpg'
                )
            },
        )

    def test__kept_paths(t) -> None:
        t.library._placements = {
            'kept/kept.en.srt': placement('keep', extension='srt'),
            'kept/kept.mkv': placement('keep'),
            'New/new.en.srt': subtitle('en'),
            'New/new.mkv': placement('movie'),
        }

        ret = t.library._kept_paths

        t.assertEqual(ret, frozenset({'kept/kept.en.srt', 'kept/kept.mkv'}))

    def test__rulings_of(t) -> None:
        t.library._placements = {
            'a.mkv': placement('episode'),
            'a.srt': placement('subtitle'),
            'b.mkv': placement('movie'),
            'b.srt': placement('subtitle'),
            'c.srt': placement('subtitle'),
            'd.mkv': placement('movie'),
            'b.nfo': placement('nfo', extension='nfo'),
            'd.nfo': placement('nfo', extension='nfo'),
            'k.mkv': placement('keep'),
        }
        t.library._rules = {
            'a.mkv': rule(show='x', ruling='case'),
            'a.srt': rule(show='x', ruling='case'),
            'b.mkv': rule(movie='m'),
            'b.srt': rule(movie='m'),
            'c.srt': rule(movie='m'),
            'd.mkv': rule(movie='n'),
            'b.nfo': rule(movie='m', collection='x', order='010.0'),
            'd.nfo': rule(movie='n', collection='x', order='020.0'),
            'k.mkv': rule(action='keep', ruling='case'),
        }
        t.library._subtitles = {
            'a.srt': ('x', 'subtitles-x'),
            'b.srt': ('y', 'subtitles-m'),
            'c.srt': ('z', ''),
        }
        t.library._subtitle_videos = {
            'a.srt': 'a.mkv', 'b.srt': 'b.mkv', 'c.srt': 'd.mkv',
        }  # fmt: skip
        t.library._nfo_videos = {'b.nfo': 'b.mkv', 'd.nfo': 'd.mkv'}
        t.library._thumb_videos = {'d.jpg': 'd.mkv'}
        t.streams.row.side_effect = {
            'a.mkv': Mock(spec=['container'], container='MKV'),
            'b.mkv': Mock(spec=['container'], container='MKV'),
            'd.mkv': Mock(spec=['container'], container=''),
            'g.mkv': Mock(spec=['container'], container=''),
        }.get
        t.catalog.rulings = {
            'subtitles-n': library.Ruling('subtitles-n', '', (), '', 'a'),
        }
        t.library._placements['e.srt'] = subtitle('en')
        t.library._placements['d.jpg'] = placement('image')
        t.library._rules['d.jpg'] = rule(show='x')
        t.library._rules['e.srt'] = rule(movie='n')
        t.library._subtitles['e.srt'] = ('w', 'subtitles-n')
        t.library._subtitle_videos['e.srt'] = 'b.mkv'
        for path in ('f.mkv', 'g.mkv'):
            t.library._placements[path] = placement('episode')
        t.library._placements['f.srt'] = subtitle('en')
        t.library._subtitles['f.srt'] = ('v', '')
        t.library._subtitle_videos['f.srt'] = 'f.mkv'
        t.library._rules |= {
            'f.mkv': rule(show='x', ruling='case'),
            'f.srt': rule(show='x', ruling='case'),
            'g.mkv': rule(show='x'),
        }
        t.library._asked_copies = {
            'f.mkv': 'copies-x.s01e01',
            'g.mkv': 'copies-x.s01e02',
        }

        ret = t.library._rulings_of

        t.assertEqual(
            ret,
            {
                'a.mkv': 'case',
                'a.srt': 'case',
                'b.srt': 'subtitles-m',
                'c.srt': 'stream-unreadable',
                'd.mkv': 'stream-unreadable',
                'd.nfo': 'stream-unreadable',
                'd.jpg': 'stream-unreadable',
                'f.mkv': 'copies-x.s01e01',
                'f.srt': 'copies-x.s01e01',
                'g.mkv': 'copies-x.s01e02',
            },
        )

    def test__open_copies(t) -> None:
        t.library._copy_cases = {
            'a.mkv': 'copies-x.s01e01',
            'b.mkv': 'copies-x.s01e02',
        }
        t.catalog.rulings = {
            'copies-x.s01e02': library.Ruling(
                'copies-x.s01e02', '', (), '', 'b: keep both.'
            ),
        }

        ret = t.library._open_copies

        t.assertEqual(ret, {'a.mkv': 'copies-x.s01e01'})

    def test__asked_copies(t) -> None:
        t.library._open_copies = {'a.mkv': 'open', 'b.mkv': 'settled'}
        t.library._settled_cases = frozenset({'settled'})

        ret = t.library._asked_copies

        t.assertEqual(ret, {'a.mkv': 'open'})

    @patch.object(Library, '_moved_cases', new_callable=PropertyMock)
    def test__settled_cases(t, moved_cases: PropertyMock) -> None:
        t.library._open_copies = {
            'a.mkv': 'settled',
            'b.mkv': 'settled',
            'c.mkv': 'moved',
            'd.mkv': 'asked',
        }
        t.catalog.rulings = {'asked': sentinel.ruling}
        moved_cases.return_value = frozenset({'moved'})

        ret = t.library._settled_cases

        t.assertEqual(ret, frozenset({'settled'}))

    @patch.object(Library, '_keeps_names', autospec=True)
    def test__moved_cases(t, keeps_names: Mock) -> None:
        keeps_names.side_effect = lambda _, path: path != 'moved.mkv'
        t.library._open_copies = {
            'a.mkv': 'settled',
            'b.mkv': 'half',
            'moved.mkv': 'half',
        }

        ret = t.library._moved_cases

        t.assertEqual(ret, frozenset({'half'}))

    def test__keeps_names(t) -> None:
        copies = [
            staged(path, 'x', codes, kept=path == 'x/kept.mkv')
            for path, codes in (
                ('x/a.mkv', ['s01e01']), ('x/b.mkv', ['s01e01']),
                ('x/twin.mkv', ['s01e02']), ('x/Twin.avi', ['s01e02']),
                ('x/kept.mkv', ['s01e03']), ('x/kept.avi', ['s01e03']),
                ('x/c.mkv', ['s01e04']), ('x/moved.mkv', ['s01e04', 's01e05']),
            )
        ]  # fmt: skip
        t.library._copies = {copy.source: copy for copy in copies}
        t.library._media = staged_media(t.library._copies)
        t.library._video_targets = {
            copy.source: copy.source for copy in copies
        } | {'x/moved.mkv': 'x/new.mkv'}
        for label, path, expected in (
            ('copies at their own paths', 'x/a.mkv', True),
            ('not a moved copy', 'x/moved.mkv', False),
            ('not a copy beside a moved copy', 'x/c.mkv', False),
            ('not a copy with the stem of another one', 'x/twin.mkv', False),
            ('not a copy with the stem of a kept one', 'x/kept.avi', False),
        ):
            with t.subTest(label):
                ret = t.library._keeps_names(path)

                t.assertIs(ret, expected)

    def test__copy_cases(t) -> None:
        # A narrow copy comes before (f) and after (e) a wide copy of its
        # case. The kept copy j is wide, and its case stays narrow. An
        # episode with the part p opens no case, also for its copy q.
        files = {
            'f.mkv': ('x', [(1, 1)], ['s01e01']),
            'a.mkv': ('x', [(1, 1)], ['s01e001']),
            'b.mkv': ('x', [(1, 1)], ['s01e001']),
            'd.mkv': ('x', [(1, 2), (1, 3)], ['s01e002', 's01e003']),
            'e.mkv': ('x', [(1, 3)], ['s01e03']),
            'k.mkv': ('x', [(1, 1)], ['s01e001']),
            'o.mkv': ('x', [(1, 4)], ['s01e04']),
            'j.mkv': ('x', [(1, 4)], ['s01e004']),
            'y.mkv': ('y', [(1, 1)], ['s01e01']),
            'p.mkv': ('y', [(1, 2)], ['s01e02']),
            'q.mkv': ('y', [(1, 2), (1, 3)], ['s01e02', 's01e03']),
            'r.mkv': ('y', [(1, 3)], ['s01e03']),
            's.mkv': ('y', [(1, 2)], ['s01e02']),
        }
        t.library._copies = {
            path: staged(
                path,
                show,
                codes,
                kept=path in {'j.mkv', 'k.mkv'},
                part=1 if path == 'p.mkv' else None,
                placement=placement('episode'),
            )
            for path, (show, codes, _) in files.items()
        }
        t.library._shows = {}
        for name in ('x', 'y'):
            texts = {
                t.library._copies[path].placement: codes
                for path, (show, _, codes) in files.items()
                    if show == name
            }  # fmt: skip
            t.library._shows[name] = Mock(spec=['codes'])
            t.library._shows[name].codes.side_effect = texts.__getitem__
        t.library._media = staged_media(t.library._copies)

        ret = t.library._copy_cases

        t.assertEqual(
            ret,
            {
                'a.mkv': 'copies-x.s01e001',
                'b.mkv': 'copies-x.s01e001',
                'd.mkv': 'copies-x.s01e003',
                'e.mkv': 'copies-x.s01e003',
                'f.mkv': 'copies-x.s01e001',
                'o.mkv': 'copies-x.s01e04',
                'q.mkv': 'copies-y.s01e03',
                'r.mkv': 'copies-y.s01e03',
            },
        )

    @patch.object(Library, '_code_sharers', autospec=True)
    def test__sharers(t, code_sharers: Mock) -> None:
        sharers = {
            'placed.mkv': ['placed.mkv', 'kept.mkv'],
            'kept.mkv': ['placed.mkv', 'kept.mkv'],
            'sole.mkv': ['sole.mkv'],
        }
        t.library._copies = {
            path: staged(path, 'x', [], kept=path == 'kept.mkv')
            for path in sharers
        }
        code_sharers.side_effect = lambda _, copy: sharers[copy.source]

        ret = t.library._sharers

        t.assertEqual(ret, frozenset({'placed.mkv'}))

    def test__copies(t) -> None:
        copies = {
            path: staged(path, show, [], kept=kept)
            for path, show, kept in (
                ('b.mkv', 'x', False),
                ('shows/x/x.s01e01.mkv', 'x', True),
                ('d.mkv', 'x', False),
                ('a.mkv', 'y', False),
                ('shows/y/y.s01e01.mkv', 'y', True),
                ('c.mkv', 'y', False),
                ('shows/z/z.s01e01.mkv', 'z', True),
            )
        }
        t.library._show_members = {'x': [], 'y': []}
        t.library._media = {
            show: Mock(
                spec=['copies'],
                copies=[
                    copy
                    for copy in copies.values()
                        if copy.show == show
                ],
            )
            for show in ('x', 'y', 'z')
        }  # fmt: skip

        ret = t.library._copies

        t.assertEqual(
            list(ret.items()),
            [
                (path, copies[path])
                for path in (
                    'a.mkv',
                    'b.mkv',
                    'c.mkv',
                    'd.mkv',
                    'shows/x/x.s01e01.mkv',
                    'shows/y/y.s01e01.mkv',
                )
            ],
        )

    def test__overruled(t) -> None:
        t.damage.reasons = {
            'a.mkv': 'truncated',
            'b.mkv': 'suspect',
            'c.mkv': 'suspect',
        }
        t.crc32.results = {'a.mkv': 'ok', 'b.mkv': 'ok'}

        with t.subTest('clears no file without a suspect record'):
            ret = t.library._overruled('a.mkv')

            t.assertIs(ret, False)

        with t.subTest('clears a suspect file that passes the CRC32'):
            ret = t.library._overruled('b.mkv')

            t.assertIs(ret, True)

        with t.subTest('clears no suspect file without a passed CRC32'):
            ret = t.library._overruled('c.mkv')

            t.assertIs(ret, False)

    def test__readmes(t) -> None:
        t.library._placements = {
            'S1/Read Me.txt': placement('readme'),
            'S2/Read Me.txt': placement('readme'),
            'F/info.md': placement('readme'),
            'P/notes.txt': placement('readme'),
        }
        t.library._rules = {
            'S1/Read Me.txt': rule(show='x', readme=True),
            'S2/Read Me.txt': rule(show='x', readme=True),
            'F/info.md': rule(movie='m.2001', readme=True),
            'P/notes.txt': rule(other='other/pack', readme=True),
        }
        t.library._note_text = Mock(spec=[])
        t.library._note_text.side_effect = {
            'S1/Read Me.txt': '﻿Line one  \r\nLine two\r\n\r\n',
            'S2/Read Me.txt': 'Other\r\n',
            'F/info.md': 'Plain text',
            'P/notes.txt': 'Pack notes',
        }.get

        ret = t.library._readmes

        t.assertEqual(
            ret,
            {
                'movies/m.2001/README.md': 'Plain text\n',
                'other/pack/README.md': 'Pack notes\n',
                'shows/x/README.md': (
                    '# S1\n\nLine one\nLine two\n\n# S2\n\nOther\n'
                ),
            },
        )

    def test__readme_sources(t) -> None:
        t.library._placements = {
            'S2/Read Me.txt': placement('readme'),
            'S1/Read Me.txt': placement('readme'),
            'F/info.md': placement('readme'),
            'F/other.md': placement('remove'),
        }
        t.library._rules = {
            'S2/Read Me.txt': rule(show='x', readme=True),
            'S1/Read Me.txt': rule(show='x', readme=True),
            'F/info.md': rule(movie='m.2001', readme=True),
            'F/other.md': rule(movie='n.2001', rest='remove'),
        }

        ret = t.library._readme_sources

        t.assertEqual(
            ret,
            {
                'movies/m.2001': ['F/info.md'],
                'shows/x': ['S1/Read Me.txt', 'S2/Read Me.txt'],
            },
        )

    def test__readme(t) -> None:
        t.library._note_text = Mock(
            spec=[], side_effect={'a.txt': 'One', 'b.txt': 'Two'}.get
        )
        ret = t.library._readme(['a.txt', 'b.txt'])
        t.assertEqual(ret, '# a.txt\n\nOne\n\n# b.txt\n\nTwo\n')

        with t.subTest('a heading shows an invisible character'):
            paths = ['movies/Old\u200bName/a.txt', 'movies/Old Name/a.txt']
            t.library._note_text = Mock(spec=[], return_value='One')

            ret = t.library._readme(paths)

            t.assertEqual(
                ret, '# Old\\u200bName\n\nOne\n\n# Old Name\n\nOne\n'
            )

    def test__note_text(t) -> None:
        t.library._release_notes = {'a.txt': library._ReleaseNote('notes')}
        ret = t.library._note_text('a.txt')
        t.assertEqual(ret, 'notes')

    @patch(f'{SRC}._marked_note', autospec=True)
    @patch(f'{SRC}._undecoded_note', autospec=True)
    @patch.object(Library, '_undecoded_sources', autospec=True)
    def test__undecoded_notes(
        t, undecoded_sources: Mock, undecoded_note: Mock, marked_note: Mock
    ) -> None:
        with t.subTest('no line without such a source'):
            undecoded_sources.return_value = []

            ret = t.library._undecoded_notes

            t.assertEqual(ret, [])

        with t.subTest('one line of each fault with its first source'):
            t.library.__dict__.pop('_undecoded_notes', None)
            undecoded_sources.side_effect = lambda _, fault: {
                'bytes': ['a.txt', 'b.txt'], 'mark': ['c.txt']
            }[fault]  # fmt: skip

            ret = t.library._undecoded_notes

            t.assertEqual(
                ret, [undecoded_note.return_value, marked_note.return_value]
            )
            undecoded_note.assert_called_once_with(2, 'a.txt')
            marked_note.assert_called_once_with(1, 'c.txt')

    def test__undecoded_sources(t) -> None:
        t.library._readme_sources = {
            'shows/y': ['c.txt'],
            'shows/x': ['a.txt', 'b.txt', 'd.txt', 'f.txt'],
            'shows/z': ['e.txt'],
        }
        t.library._release_notes = {
            'a.txt': library._ReleaseNote('a'),
            'b.txt': library._ReleaseNote('b', 'bytes'),
            'c.txt': library._ReleaseNote('c', 'bytes'),
            'd.txt': library._ReleaseNote('d', 'mark'),
            'e.txt': library._ReleaseNote('e'),
            'f.txt': library._ReleaseNote('f', 'bytes'),
        }
        for fault, expected in (
            ('bytes', ['b.txt', 'c.txt']), ('mark', ['d.txt'])
        ):  # fmt: skip
            with t.subTest(fault=fault):
                ret = t.library._undecoded_sources(fault)

                t.assertEqual(ret, expected)

    @patch.object(Library, '_release_note', autospec=True)
    def test__release_notes(t, release_note: Mock) -> None:
        t.library._readme_sources = {'y': ['c.txt'], 'x': ['a.txt', 'b.txt']}
        release_note.side_effect = lambda _, path: f'<{path}>'

        ret = t.library._release_notes

        t.assertEqual(
            ret, {'a.txt': '<a.txt>', 'b.txt': '<b.txt>', 'c.txt': '<c.txt>'}
        )
        t.assertEqual(
            release_note.mock_calls,
            [
                call(t.library, 'a.txt'),
                call(t.library, 'b.txt'),
                call(t.library, 'c.txt'),
            ],
        )

    def test__release_note(t) -> None:
        t.library._note_codec = Mock(spec=[], return_value='cp1252')
        t.library._sizes = {'a.txt': 4}
        for name, data, expected in (
            ('a text that decodes', None, ('text', '')),
            ('a byte that does not decode', b'\xe9\x81',
             ('\xe9\ufffd', 'bytes')),
            ('a byte after a UTF-8 mark', b'\xef\xbb\xbfa\xff',
             ('\ufeffa\ufffd', 'mark')),
            ('a byte after a UTF-16 mark', b'\xff\xfea\x00b',
             ('a\ufffd', 'mark')),
        ):  # fmt: skip
            with t.subTest(name):
                t.read_text.reset_mock()
                t.read_text.side_effect = (
                    UnicodeDecodeError('utf-8', data, 0, 1, 'fault')
                    if data
                    else ['text']
                )

                ret = t.library._release_note('a.txt')

                t.assertEqual(ret, expected)
                t.read_text.assert_called_once_with(
                    'a.txt', size=4, encoding='cp1252', errors='strict'
                )

        with t.subTest('no text copy'):
            t.read_text.side_effect = FileNotFoundError(2, 'none', 'a.txt')

            with t.assertRaises(ValueError) as caught:
                t.library._release_note('a.txt')

            t.assertEqual(
                str(caught.exception),
                'no file a.txt, or no text copy of it: copy the file from the '
                'drive to that path below the folder of --texts, or scan the '
                'drive again when it does not hold the file',
            )

    def test__note_codec(t) -> None:
        t.library._rules = {
            'a.txt': rule(readme=True),
            'b.txt': rule(readme=True, encoding='cp437'),
            'c.txt': rule(readme=True, encoding='cp1252'),
        }
        for path, codec in (
            ('a.txt', 'utf-8'), ('b.txt', 'cp437'), ('c.txt', 'cp1252')
        ):  # fmt: skip
            with t.subTest(path=path):
                ret = t.library._note_codec(path)

                t.assertEqual(ret, codec)

    def test__key_videos(t) -> None:
        one, two, three, four, five, six = (
            'F/W.S01E02.a.mkv',
            'F/X\t.S01E02.mkv',
            'F/X.S01E03.mkv',
            'F/W.S01E02.b.mkv',
            'F/Y.S01E02.mkv',
            'F/V 1x02 S01E05.mkv',
        )
        shows = {
            one: rule(show='w'), two: rule(show='x'), three: rule(show='y')
        }  # fmt: skip
        films = {
            one: rule(movie='w'), two: rule(movie='x'), three: rule(movie='y')
        }  # fmt: skip
        pack = rule(other='other/pack')

        for title, rules in (('show', shows), ('film', films)):
            with t.subTest('raises ValueError on two titles', title=title):
                t.library._rules = rules

                with t.assertRaises(ValueError) as caught:
                    t.library._key_videos(
                        'F/Subs/Z\t.S01E02/a.srt', 'Z\t.S01E02', list(rules)
                    )

                t.assertEqual(
                    str(caught.exception),
                    'cannot choose a show for the subtitle: '
                    'F/Subs/Z\\t.S01E02/a.srt; F/W.S01E02.a.mkv, '
                    'F/X\\t.S01E02.mkv; give it a rule with the show or the '
                    'movie of its video above each rule that fits it',
                )

        for name, key in (
            ('the episode of a show', 'Z\t.S01E02'),
            ('the episode of the video without a show', 'Z\t.S01E03'),
            ('no episode', 'Z\t'),
        ):
            with t.subTest('raises ValueError on no named video', name=name):
                t.library._rules = shows | {three: pack}

                with t.assertRaises(ValueError) as caught:
                    t.library._key_videos(
                        f'F/Subs/{key}/a.srt', key, list(shows)
                    )

                t.assertEqual(
                    str(caught.exception),
                    'cannot choose a video for the subtitle: '
                    f'F/Subs/{key}/a.srt; F/W.S01E02.a.mkv, F/X\t.S01E02.mkv, '
                    'F/X.S01E03.mkv; give it a rule with the show or the '
                    'movie of its video, if its folder names an episode, or '
                    "with action = 'keep' or 'remove', above each rule that "
                    'fits it'.replace('\t', '\\t'),
                )

        for name, key, rules, expected in (
            ('one video of the episode', 'Z.S01E03', {}, [three]),
            ('two videos of one show', 'Z.S01E02',
             {two: rule(show='w')}, [one, two]),
            ('the key of a show beside a video without a show',
             'X\t.S01E02', {one: pack}, [two]),
            ('the key of a video without a show beside two shows', 'W.S01E02',
             {one: pack, five: rule(show='z')}, [one]),
            ('the key of a video without a show and of a show', 'W.S01E02',
             {one: pack, two: pack, four: rule(show='w')}, [four]),
            ('no video of the episode', 'Z.S01E04', {}, [one, two, three]),
            ('no named video beside an extra', 'Z.S01E03',
             {two: rule(show='y', extra=True)}, [three]),
            ('a key without an episode', 'Z', {}, [one, two, three]),
            ('the key of a video without a show, without an episode', 'W',
             {one: pack}, [one, two, three]),
            ('the key of a video of another episode', 'V 1x02',
             {six: pack}, [six]),
        ):  # fmt: skip
            with t.subTest('returns the videos', name=name):
                t.library._rules = shows | rules

                ret = t.library._key_videos(
                    f'F/Subs/{key}/a.srt', key, list(shows | rules)
                )

                t.assertEqual(ret, expected)

    @patch.object(Library, '_plain_copy', autospec=True)
    @patch.object(Library, '_key_copies', autospec=True)
    def test__key_copy(t, key_copies: Mock, plain_copy: Mock) -> None:
        one, two, three, other = (
            'F/X\t.one.a.mkv',
            'F/X\t.two.a.mkv',
            'F/X\t.three.a.mkv',
            'F/X\t.two.Bonus.mkv',
        )
        path = 'F/Subs/X\t/a.srt'
        t.library._rules = {
            one: rule(show='x', label='one'),
            two: rule(show='x', label='two'),
            three: rule(show='x', label='two'),
        }
        t.library._placements = dict.fromkeys(
            (one, two, three), placement('episode')
        )
        t.library._video_parts = {}
        t.library._copy_cases = {}
        t.library._settled_cases = frozenset()

        for name, key, copies, own, plain, expected in (
            ('returns no copy of 1 video', 'X\t', [one], None, '', ''),
            ('returns the copy with the label of the rule', 'X\t.one',
             [one, two], rule(label='two'), one, two),
            ('returns the plain copy without a label', 'X\t', [one, two],
             rule(show='x'), two, two),
            ('returns the copy that the key names beside the plain copy',
             'X\t.two', [one, two], None, one, two),
        ):  # fmt: skip
            with t.subTest(name):
                t.library._rules[path] = own
                key_copies.return_value = copies
                plain_copy.return_value = plain

                ret = t.library._key_copy(path, key, [one, two, three, other])

                t.assertEqual(ret, expected)

        with t.subTest('returns the plain copy without a rule'):
            t.library._rules[path] = None
            key_copies.return_value = [one, two]
            plain_copy.reset_mock()
            plain_copy.return_value = one

            ret = t.library._key_copy(path, 'X\t', [one, two, three])

            t.assertEqual(ret, one)
            plain_copy.assert_called_once_with(
                t.library, rule(show='x'), [one, two]
            )

        with t.subTest('raises ValueError beside a settled plain copy'):
            t.library._rules[path] = None
            t.library._copy_cases = {one: 'settled', two: 'settled'}
            t.library._settled_cases = frozenset({'settled'})
            key_copies.return_value = [one, two]
            plain_copy.return_value = one

            with t.assertRaises(ValueError):
                t.library._key_copy(path, 'X\t', [one, two])

        with t.subTest('returns the settled copy that the key names'):
            t.library._rules[path] = None
            t.library._copy_cases = {one: 'settled', two: 'settled'}
            t.library._settled_cases = frozenset({'settled'})
            key_copies.return_value = [one, two]
            plain_copy.return_value = two

            ret = t.library._key_copy(path, 'X\t.one', [one, two])

            t.assertEqual(ret, one)

        for name, key, copies, own, plain in (
            ('no label and no plain copy', 'X\t', [one, two], None, ''),
            ('a key that names no copy', 'Z', [one, two], None, one),
            ('a label of no copy', 'X\t', [one, two], rule(label='four'), one),
            ('a label of 2 copies', 'X\t', [one, two, three],
             rule(label='two'), one),
        ):  # fmt: skip
            with t.subTest('raises ValueError', name=name):
                t.library._rules[path] = own
                t.library._copy_cases = {}
                t.library._settled_cases = frozenset()
                key_copies.return_value = copies
                plain_copy.return_value = plain

                with t.assertRaises(ValueError) as caught:
                    t.library._key_copy(path, key, copies)

                t.assertEqual(
                    str(caught.exception),
                    'cannot choose a copy for the subtitle: '
                    'F/Subs/X\\t/a.srt; '
                    f'{", ".join(copies)}; give the subtitle alone a rule '
                    'with the label or the part of its copy, or with action '
                    "= 'keep' or 'remove', above each rule that fits it, or "
                    'give the case of the copies an outcome'.replace(
                        '\t', '\\t'
                    ),
                )

        with t.subTest('raises ValueError for a part of no copy'):
            t.library._rules[one] = rule(movie='x', part=1)
            t.library._rules[two] = rule(movie='x', part=2)
            t.library._rules[path] = rule(movie='x', part=3)
            key_copies.return_value = [one, two]

            with t.assertRaises(ValueError) as caught:
                t.library._key_copy(path, 'X\t', [one, two])

            t.assertEqual(
                str(caught.exception),
                'cannot choose a copy for the subtitle: F/Subs/X\\t/a.srt; '
                'F/X\\t.one.a.mkv, F/X\\t.two.a.mkv; give the subtitle '
                'alone a rule with the label or the part of its copy, or with '
                "action = 'keep' or 'remove', above each rule that fits it",
            )

        with t.subTest('returns the copy with the part of the rule'):
            t.library._rules[one] = rule(movie='x', part=1)
            t.library._rules[two] = rule(movie='x', part=2)
            t.library._rules[path] = rule(movie='x', part=2)
            key_copies.return_value = [one, two]

            ret = t.library._key_copy(path, 'X\t', [one, two])

            t.assertEqual(ret, two)

        with t.subTest('returns the held part of the rule'):
            t.library._rules[one] = rule(show='x', part=2)
            t.library._rules[three] = rule(action='keep')
            t.library._rules[path] = rule(show='x', part=1)
            t.library._video_parts = {one: 2, three: 1}
            key_copies.return_value = [one, three]

            ret = t.library._key_copy(path, 'X\t.one', [one])

            t.assertEqual(ret, three)

    def test__video_parts(t) -> None:
        copies = [
            Mock(spec=['source', 'part'], source=source, part=part)
            for source, part in (('one.mkv', 1), ('two.mkv', None))
        ]
        t.library._media = {'x': Mock(spec=['copies'], copies=copies)}

        ret = t.library._video_parts

        t.assertEqual(ret, {'one.mkv': 1, 'two.mkv': None})

    def test__named_copies(t) -> None:
        one, held = 'in/X.S01E01.CD2.mkv', 'shows/x/x.s01e01.cd1.mkv'
        t.library._placements = {
            one: placement('episode'), held: placement('keep')
        }  # fmt: skip
        for name, copies, key, expected in (
            ('the copy that the key names', [one, 'in/X.mkv'], 'X.S01E01',
             [one]),
            ('each copy beside a held part', [one, held], 'X.S01E01',
             [one, held]),
            ('the copy of a key with a part', [one, held], 'X.S01E01.CD2',
             [one]),
        ):  # fmt: skip
            with t.subTest(name):
                t.library._placements['in/X.mkv'] = placement('episode')

                ret = t.library._named_copies(copies, key)

                t.assertEqual(ret, expected)

    @patch.object(Library, '_code_sharers', autospec=True)
    def test__held_parts(t, code_sharers: Mock) -> None:
        t.library._copies = {
            name: Mock(spec=['kept', 'part'], kept=kept, part=part)
            for name, kept, part in (
                ('new', False, 2), ('held', True, 1), ('whole', True, None)
            )
        }  # fmt: skip
        code_sharers.return_value = ['new', 'held', 'whole']

        ret = t.library._held_parts(['new', 'film'])

        t.assertEqual(ret, ['held'])
        code_sharers.assert_called_once_with(
            t.library, t.library._copies['new']
        )

    @patch.object(Library, '_held_parts', autospec=True, return_value=[])
    def test__key_copies(t, held_parts: Mock) -> None:
        one, two, three = 'F/X.S01E02.a.mkv', 'F/X.S01E02.b.mkv', 'F/X.mkv'
        videos = [one, two, three]
        ruled = dict.fromkeys(videos, 'copies-x.s01e02')
        t.library._ruled_ids = frozenset({'copies-x.s01e02'})
        t.library._settled_cases = frozenset({'settled'})

        for name, key, kind, title, cases, expected in (
            ('ruled copies of the episode', 'X.S01E02', 'episode',
             {'show': 'x'}, ruled, [one, two]),
            ('copies of a settled case', 'X.S01E02', 'episode',
             {'show': 'x'}, dict.fromkeys(videos, 'settled'), [one, two]),
            ('no copies of an open case', 'X.S01E02', 'episode',
             {'show': 'x'}, dict.fromkeys(videos, 'open'), []),
            ('no copies of a show without an episode', 'X', 'episode',
             {'show': 'x'}, ruled, []),
            ('videos of a film with the episode', 'X.S01E02', 'movie',
             {'movie': 'x'}, {}, [one, two]),
            ('each video of a film without an episode', 'X', 'movie',
             {'movie': 'x'}, {}, videos),
        ):  # fmt: skip
            with t.subTest('returns', name=name):
                t.library._placements = dict.fromkeys(videos, placement(kind))
                t.library._rules = dict.fromkeys(videos, rule(**title))
                t.library._copy_cases = cases

                ret = t.library._key_copies(key, videos)

                t.assertEqual(ret, expected)

        with t.subTest('returns the parts of the episode'):
            t.library._placements = dict.fromkeys(
                videos, placement('episode', part=1)
            )
            t.library._rules = dict.fromkeys(videos, rule(show='x'))
            t.library._copy_cases = {}

            ret = t.library._key_copies('X.S01E02', videos)

            t.assertEqual(ret, [one, two])

        with t.subTest('adds the held parts of the episode'):
            held_parts.return_value = ['held']

            ret = t.library._key_copies('X.S01E02', [one, three])

            t.assertEqual(ret, [one, 'held'])
            held_parts.assert_called_with(t.library, [one])
            held_parts.return_value = []

        with t.subTest('returns no copies of 1 video of the episode'):
            ret = t.library._key_copies('X.S01E02', [one, three])
            t.assertEqual(ret, [])

        with t.subTest('returns no videos of 2 films'):
            t.library._placements = dict.fromkeys(videos, placement('movie'))
            t.library._rules = {
                one: rule(movie='x'),
                two: rule(movie='y'),
                three: rule(movie='x'),
            }

            ret = t.library._key_copies('X', videos)

            t.assertEqual(ret, [])

    @patch.object(Library, '_found_video', autospec=True)
    def test__picture_videos(t, found_video: Mock) -> None:
        found_video.side_effect = lambda _, path, stem: {
            'f/a-poster.jpg': (f'f/{stem}.mkv', []),
            'f/b-fanart.jpg': ('', ['m/b.mkv']),
            'f/c-thumb.jpg': (f'f/{stem}.mkv', []),
        }[path]
        folder = rule(match=re.compile('^f/'), movie='m.2001')
        alone = rule(match=re.compile('-thumb[.]jpg$'), movie='m.2001')
        t.library._placements = {
            'f/a.mkv': placement('movie'),
            'f/a-poster.jpg': placement('artwork', image_owner='f/a'),
            'f/b-fanart.jpg': placement('artwork', image_owner='f/b'),
            'f/c-thumb.jpg': placement('artwork', image_owner='f/c'),
            'f/.actors/A_B.jpg': placement('artwork', in_actors=True),
            's/poster.jpg': placement('artwork'),
        }
        t.library._rules = {
            'f/a.mkv': folder,
            'f/a-poster.jpg': folder,
            'f/b-fanart.jpg': folder,
            'f/c-thumb.jpg': alone,
            'f/.actors/A_B.jpg': folder,
            's/poster.jpg': rule(show='x'),
        }

        ret = t.library._picture_videos

        t.assertEqual(ret, {'f/a-poster.jpg': 'f/a.mkv'})
        t.assertEqual(
            found_video.mock_calls,
            [
                call(t.library, 'f/a-poster.jpg', 'a'),
                call(t.library, 'f/b-fanart.jpg', 'b'),
                call(t.library, 'f/c-thumb.jpg', 'c'),
            ],
        )

    @patch.object(Library, '_rule_videos', autospec=True)
    @patch.object(Library, '_rule_video', autospec=True)
    @patch(f'{SRC}.matching_video', autospec=True)
    def test__found_video(
        t, matching_video: Mock, rule_video: Mock, rule_videos: Mock
    ) -> None:
        t.library._rules = {'F/b.nfo': None}
        t.library._video_folders = frozenset({'G'})

        for name, match in (
            ('returns the video of its folder that matches', 'F/a.mkv'),
            ('returns no candidate when no video of its folder matches', ''),
        ):
            with t.subTest(name):
                matching_video.reset_mock()
                matching_video.return_value = match
                t.library._videos = ['F/a.mkv', 'G/b.mkv']

                ret = t.library._found_video('F/b.nfo', 'b')

                t.assertEqual(ret, (match, []))
                matching_video.assert_called_once_with(
                    ['F/a.mkv'], 'b', '', False, False
                )

        for name, video, expected in (
            ('returns the video of its rule', 'm/a.mkv', ('m/a.mkv', [])),
            ('returns the candidates of its rule', '', ('', ['m/a', 'm/b'])),
        ):
            with t.subTest(name):
                rule_video.reset_mock()
                rule_video.return_value = video
                rule_videos.return_value = ['m/b', 'm/a']
                t.library._videos = ['G/b.mkv']

                ret = t.library._found_video('F/b.nfo', 'b')

                t.assertEqual(ret, expected)
                rule_video.assert_called_once_with(
                    t.library, 'F/b.nfo', placed=True
                )

    def test__video_of(t) -> None:
        with t.subTest('raises ValueError when no video matches'):
            t.library._placements = {'S/Show.mkv': placement('episode')}
            t.library._rules = {'S/Other\t.srt': None}

            with t.assertRaises(ValueError) as caught:
                t.library._video_of('S/Other\t.srt')

            t.assertEqual(
                str(caught.exception),
                'subtitle without a video: S/Other\\t.srt; '
                'no video matches it',
            )

        with t.subTest('names a .nfo file without a video'):
            t.library._placements = {'S/Show.mkv': placement('episode')}
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'S/Other\t.nfo': None}

            with t.assertRaises(ValueError) as caught:
                t.library._video_of('S/Other\t.nfo')

            t.assertEqual(
                str(caught.exception),
                '.nfo file without a video: S/Other\\t.nfo'
                "; give it a rule with action = 'keep' "
                '(it stays at its path) or '
                "'remove' (it moves under _removed/) "
                'above each rule that fits it',
            )

        with t.subTest('takes the only video above a Subtitles folder'):
            t.library._placements = {'F/Film.mp4': placement('movie')}
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'F/Subtitles/2_English.srt': None}

            ret = t.library._video_of('F/Subtitles/2_English.srt')

            t.assertEqual(ret, 'F/Film.mp4')

        with t.subTest('takes the video that a folder in Subtitles names'):
            t.library._placements = {
                'F/Show.S01E01.mkv': placement('episode'),
                'F/Show.S01E02.mkv': placement('episode'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'F/Subtitles/Show.S01E02/2_English.srt': None}

            ret = t.library._video_of('F/Subtitles/Show.S01E02/2_English.srt')

            t.assertEqual(ret, 'F/Show.S01E02.mkv')

        with t.subTest('takes a video above the subtitle folder of its rule'):
            t.library._placements = {
                'F/Show.S01E01.mkv': placement('episode'),
                'F/Show.S01E02.mkv': placement('episode'),
                'F/Pack/Pack.S01E02.English.srt': placement('subtitle'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'F/Show.S01E01.mkv': rule(show='show'),
                'F/Show.S01E02.mkv': rule(show='show'),
                'F/Pack/Pack.S01E02.English.srt': rule(
                    show='show', subtitle_folder=True
                ),
            }

            ret = t.library._video_of('F/Pack/Pack.S01E02.English.srt')

            t.assertEqual(ret, 'F/Show.S01E02.mkv')

        with t.subTest('pairs no episode in a Subs folder without the rule'):
            t.library._placements = {
                'F/Show.S01E01.mkv': placement('episode'),
                'F/Show.S01E02.mkv': placement('episode'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'F/Subs/Pack.S01E02.English.srt': None}

            with t.assertRaises(ValueError) as caught:
                t.library._video_of('F/Subs/Pack.S01E02.English.srt')

            t.assertEqual(
                str(caught.exception),
                'subtitle without a video: F/Subs/Pack.S01E02.English.srt; '
                'no video matches it',
            )

        with t.subTest('pairs no other episode above a rule folder'):
            t.library._placements = {
                'F/Show.S01E01.mkv': placement('episode'),
                'F/Pack/Pack.S01E02.English.srt': placement('subtitle'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'F/Show.S01E01.mkv': rule(show='show'),
                'F/Pack/Pack.S01E02.English.srt': rule(
                    show='show', subtitle_folder=True
                ),
            }

            with t.assertRaises(ValueError) as caught:
                t.library._video_of('F/Pack/Pack.S01E02.English.srt')

            t.assertEqual(
                str(caught.exception),
                'subtitle without a video: F/Pack/Pack.S01E02.English.srt; '
                'no video matches it',
            )

        with t.subTest('pairs no video of another show above a rule folder'):
            t.library._placements = {
                'F/Other.S01E02.mkv': placement('episode'),
                'F/Pack/Pack.S01E02.English.srt': placement('subtitle'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'F/Other.S01E02.mkv': rule(show='other'),
                'F/Pack/Pack.S01E02.English.srt': rule(
                    show='show', subtitle_folder=True
                ),
            }

            with t.assertRaises(ValueError) as caught:
                t.library._video_of('F/Pack/Pack.S01E02.English.srt')

            t.assertEqual(
                str(caught.exception),
                'subtitle without a video: F/Pack/Pack.S01E02.English.srt; '
                'no video matches it',
            )

        with t.subTest('pairs by its key code a video of its own show'):
            t.library._copies = {}
            t.library._placements = {
                'F/Show.W.S01E02.x.mkv': placement('episode'),
                'F/Show.X.S01E02.x.mkv': placement('episode'),
                'F/Subs/Show.X.S01E02/2_English.srt': placement('subtitle'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'F/Show.W.S01E02.x.mkv': rule(show='w'),
                'F/Show.X.S01E02.x.mkv': rule(show='x'),
                'F/Subs/Show.X.S01E02/2_English.srt': rule(show='x'),
            }

            ret = t.library._video_of('F/Subs/Show.X.S01E02/2_English.srt')

            t.assertEqual(ret, 'F/Show.X.S01E02.x.mkv')

        with t.subTest('pairs by its key code no video of another show'):
            t.library._placements = {
                'F/Show.W.S01E02.x.mkv': placement('episode'),
                'F/Subs/Show.X.S01E02/2_English.srt': placement('subtitle'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'F/Show.W.S01E02.x.mkv': rule(show='w'),
                'F/Subs/Show.X.S01E02/2_English.srt': rule(show='x'),
            }

            with t.assertRaises(ValueError) as caught:
                t.library._video_of('F/Subs/Show.X.S01E02/2_English.srt')

            t.assertEqual(
                str(caught.exception),
                'subtitle without a video: '
                'F/Subs/Show.X.S01E02/2_English.srt; no video matches it',
            )

        with t.subTest('pairs by its key code a video of its own film'):
            t.library._placements = {
                'F/Film.W.S01E02.x.mkv': placement('movie'),
                'F/Film.X.S01E02.x.mkv': placement('movie'),
                'F/Subs/Film.X.S01E02/2_English.srt': placement('subtitle'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'F/Film.W.S01E02.x.mkv': rule(movie='w'),
                'F/Film.X.S01E02.x.mkv': rule(movie='x'),
                'F/Subs/Film.X.S01E02/2_English.srt': rule(movie='x'),
            }

            ret = t.library._video_of('F/Subs/Film.X.S01E02/2_English.srt')

            t.assertEqual(ret, 'F/Film.X.S01E02.x.mkv')

        with t.subTest('names a subtitle whose key code fits two shows'):
            t.library._placements = {
                'F/Show.W.S01E02.x.mkv': placement('episode'),
                'F/Show.X.S01E02.x.mkv': placement('episode'),
                'F/Subs/Show.X.S01E02/2_English.srt': placement('subtitle'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'F/Show.W.S01E02.x.mkv': rule(show='w'),
                'F/Show.X.S01E02.x.mkv': rule(show='x'),
                'F/Subs/Show.X.S01E02/2_English.srt': None,
            }

            with t.assertRaisesRegex(ValueError, '^cannot choose a show for'):
                t.library._video_of('F/Subs/Show.X.S01E02/2_English.srt')

        with t.subTest('stops at no .nfo file whose key code fits two shows'):
            t.library._placements = {
                'F/Show.W.S01E02.x.mkv': placement('episode'),
                'F/Show.X.S01E02.x.mkv': placement('episode'),
                'F/Subs/Show.X.S01E02/x.nfo': placement('nfo'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'F/Show.W.S01E02.x.mkv': rule(show='w'),
                'F/Show.X.S01E02.x.mkv': rule(show='x'),
                'F/Subs/Show.X.S01E02/x.nfo': None,
            }

            ret = t.library._video_of('F/Subs/Show.X.S01E02/x.nfo')

            t.assertEqual(ret, 'F/Show.W.S01E02.x.mkv')

        with t.subTest('takes the video of the key beside another show'):
            t.library._placements = {
                'F/Show.W.S01E02.x.mkv': placement('episode'),
                'F/Show.X.S01E02.x.mkv': placement('episode'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'F/Show.W.S01E02.x.mkv': rule(show='w'),
                'F/Show.X.S01E02.x.mkv': rule(show='x'),
                'F/Subs/Show.X.S01E02.x/2_English.srt': None,
            }

            ret = t.library._video_of('F/Subs/Show.X.S01E02.x/2_English.srt')

            t.assertEqual(ret, 'F/Show.X.S01E02.x.mkv')

        extra = 'F/Show.X.S01E02.Bonus.mkv'
        episode = 'F/Show.X.S01E02.named.episode.mkv'
        path = 'F/Subs/Show.X.S01E02.named/2_English.srt'
        t.library._copy_cases = {}
        t.library._ruled_ids = frozenset()
        for name, own in (('no show', None), ('the show', rule(show='x'))):
            with t.subTest('takes the video of the key, no extra', own=name):
                t.library._placements = {
                    extra: placement('extra'),
                    episode: placement('episode'),
                    path: placement('subtitle'),
                }
                t.library.__dict__.pop('_videos', None)
                t.library._rules = {
                    extra: rule(show='x', extra=True),
                    episode: rule(show='x'),
                    path: own,
                }

                ret = t.library._video_of(path)

                t.assertEqual(ret, episode)

        with t.subTest('takes a video of another show that its key names'):
            t.library._placements = {
                'F/Show.W.S01E02.x.mkv': placement('episode'),
                'F/Subs/Show.W.S01E02.x/2_English.srt': placement('subtitle'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'F/Show.W.S01E02.x.mkv': rule(show='w'),
                'F/Subs/Show.W.S01E02.x/2_English.srt': rule(show='x'),
            }

            ret = t.library._video_of('F/Subs/Show.W.S01E02.x/2_English.srt')

            t.assertEqual(ret, 'F/Show.W.S01E02.x.mkv')

        with t.subTest('pairs no video of another film above a rule folder'):
            t.library._placements = {
                'F/Film.mkv': placement('movie'),
                'F/Same.mkv': placement('movie'),
                'F/Pack/Film.English.srt': placement('subtitle'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'F/Film.mkv': rule(movie='other'),
                'F/Same.mkv': rule(movie='film'),
                'F/Pack/Film.English.srt': rule(
                    movie='film', subtitle_folder=True
                ),
            }

            with t.assertRaises(ValueError) as caught:
                t.library._video_of('F/Pack/Film.English.srt')

            t.assertEqual(
                str(caught.exception),
                'subtitle without a video: F/Pack/Film.English.srt; '
                'no video matches it',
            )

        with t.subTest('pairs no video above a rule folder without a title'):
            t.library._placements = {
                'F/Show.S01E02.mkv': placement('episode'),
                'F/Pack/Pack.S01E02.English.srt': placement('subtitle'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'F/Show.S01E02.mkv': rule(other='other'),
                'F/Pack/Pack.S01E02.English.srt': rule(subtitle_folder=True),
            }

            with t.assertRaises(ValueError) as caught:
                t.library._video_of('F/Pack/Pack.S01E02.English.srt')

            t.assertEqual(
                str(caught.exception),
                'subtitle without a video: F/Pack/Pack.S01E02.English.srt; '
                'no video matches it',
            )

        with t.subTest('pairs no video without a rule above a rule folder'):
            t.library._placements = {
                'F/Show.S01E02.mkv': placement('episode'),
                'F/Pack/Pack.S01E02.English.srt': placement('subtitle'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'F/Show.S01E02.mkv': None,
                'F/Pack/Pack.S01E02.English.srt': rule(
                    show='show', subtitle_folder=True
                ),
            }

            with t.assertRaises(ValueError) as caught:
                t.library._video_of('F/Pack/Pack.S01E02.English.srt')

            t.assertEqual(
                str(caught.exception),
                'subtitle without a video: F/Pack/Pack.S01E02.English.srt; '
                'no video matches it',
            )

        with t.subTest('takes no video above a rule folder for a .nfo file'):
            t.library._placements = {
                'F/Film.mkv': placement('movie'),
                'F/Pack/Film.nfo': placement('nfo'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'F/Pack/Film.nfo': rule(subtitle_folder=True)}

            with t.assertRaises(ValueError) as caught:
                t.library._video_of('F/Pack/Film.nfo')

            t.assertEqual(
                str(caught.exception),
                '.nfo file without a video: F/Pack/Film.nfo'
                "; give it a rule with action = 'keep' "
                '(it stays at its path) or '
                "'remove' (it moves under _removed/) "
                'above each rule that fits it',
            )

        with t.subTest('takes the video of a Subs key folder with the rule'):
            t.library._placements = {
                'F/Show.S01E01.mkv': placement('episode'),
                'F/Show.S01E02.mkv': placement('episode'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'F/Subs/Show.S01E02/2_English.srt': rule(subtitle_folder=True),
            }

            ret = t.library._video_of('F/Subs/Show.S01E02/2_English.srt')

            t.assertEqual(ret, 'F/Show.S01E02.mkv')

        with t.subTest('takes a kept video for a folder without a video'):
            t.library._placements = {'movies/m/m.mkv': placement('keep')}
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'S/Subs/2_English.srt': rule(movie='m')}
            t.library._video_folders = frozenset(('S',))
            t.library._film_media = film_media(
                {'movies/m': {'movies/m/m.mkv': 'movies/m/m.mkv'}}
            )

            ret = t.library._video_of('S/Subs/2_English.srt')

            t.assertEqual(ret, 'movies/m/m.mkv')

        with t.subTest('takes a video of its own folder before a kept video'):
            t.library._placements = {'F/Film.mp4': placement('movie')}
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'F/Subs/2_English.srt': rule(movie='m')}
            t.library._kept_videos = {'movies/m': ['movies/m/m.mkv']}

            ret = t.library._video_of('F/Subs/2_English.srt')

            t.assertEqual(ret, 'F/Film.mp4')

        with t.subTest('raises ValueError for an unmatched own video'):
            t.library._placements = {'S/Show.mkv': placement('episode')}
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'S/Other.srt': rule(movie='m')}
            t.library._kept_videos = {'movies/m': ['movies/m/m.mkv']}

            with t.assertRaises(ValueError) as caught:
                t.library._video_of('S/Other.srt')

            t.assertEqual(
                str(caught.exception),
                'subtitle without a video: S/Other.srt; no video matches it',
            )

        with t.subTest('counts a placed video without a listed video'):
            t.library._placements = {'S/p.mkv': placement('movie')}
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'L/a.srt': rule(movie='p')}
            t.library._video_folders = frozenset(('S',))
            t.library._film_media = film_media(
                {'movies/p': {'S/p.mkv': 'movies/p/p.mkv'}}
            )

            ret = t.library._video_of('L/a.srt')

            t.assertEqual(ret, 'S/p.mkv')

        with t.subTest('counts only a kept video beside a listed video'):
            t.library._placements = {'S/p.mkv': placement('movie')}
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'L/a.srt': rule(movie='p')}
            t.library._video_folders = frozenset(('L',))
            t.library._film_media = film_media(
                {'movies/p': {'S/p.mkv': 'movies/p/p.mkv'}}
            )

            with t.assertRaises(ValueError) as caught:
                t.library._video_of('L/a.srt')

            t.assertEqual(
                str(caught.exception),
                'subtitle without a video: L/a.srt; no video matches it',
            )

        with t.subTest('names the videos that a rule with a label fits'):
            t.library._placements = {
                'S/p\t.en.mkv': placement('movie'),
                'S/p.en.mp4': placement('movie'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'L/b.srt': rule(movie='p', label='en')}
            t.library._video_folders = frozenset(('S',))
            t.library._film_media = film_media(
                {
                    'movies/p': {
                        'S/p.en.mp4': 'movies/p/p.en.mp4',
                        'S/p\t.en.mkv': 'movies/p/p.en.mkv',
                    }
                }
            )

            with t.assertRaises(ValueError) as caught:
                t.library._video_of('L/b.srt')

            t.assertEqual(
                str(caught.exception),
                'subtitle without a video: L/b.srt; videos that match it: '
                'S/p\\t.en.mkv, S/p.en.mp4',
            )

    def test__rule_videos(t) -> None:
        for placed, expected in (
            (True, ['staging/one.mp4', 'movies/one/one.mkv']),
            (False, ['movies/one/one.mkv']),
        ):
            with t.subTest('returns the videos of the film', placed=placed):
                t.library._rules = {'a.srt': rule(movie='one')}
                t.library._film_media = film_media(
                    {
                        'movies/one': {
                            'staging/one.mp4': 'movies/one/one.mp4',
                            'movies/one/one.mkv': 'movies/one/one.mkv',
                        }
                    }
                )

                ret = t.library._rule_videos('a.srt', placed)

                t.assertEqual(ret, expected)

        with t.subTest('returns no video for a rule of the extras'):
            t.library._rules = {'a.srt': rule(movie='one', extra=True)}

            ret = t.library._rule_videos('a.srt', True)

            t.assertEqual(ret, [])

        with t.subTest('returns only the videos with the label of the rule'):
            t.library._rules = {'a.srt': rule(movie='one', label='en')}
            t.library._film_media = film_media(
                {
                    'movies/one': {
                        'staging/en.mkv': 'movies/one/one.en.mkv',
                        'staging/plain.mkv': 'movies/one/one.mkv',
                    }
                }
            )

            ret = t.library._rule_videos('a.srt', True)

            t.assertEqual(ret, ['staging/en.mkv'])

        with t.subTest('returns only the video with the part of the rule'):
            t.library._rules = {'a.srt': rule(movie='one', part=2)}
            t.library._film_media = film_media(
                {
                    'movies/one': {
                        'staging/1.avi': 'movies/one/one.cd1.avi',
                        'staging/2.avi': 'movies/one/one.cd2.avi',
                    }
                }
            )

            ret = t.library._rule_videos('a.srt', True)

            t.assertEqual(ret, ['staging/2.avi'])

        with t.subTest('leaves out the extras of the film'):
            t.library._rules = {'a.srt': rule(movie='one')}
            t.library._film_media = film_media(
                {
                    'movies/one': {
                        'staging/one.mkv': 'movies/one/one.mkv',
                        'staging/x.mkv': 'movies/one/extras/x.mkv',
                        'movies/one/extras/b/Y.mkv': (
                            'movies/one/extras/b/Y.mkv'
                        ),
                    },
                }
            )

            ret = t.library._rule_videos('a.srt', True)

            t.assertEqual(ret, ['staging/one.mkv'])

        with t.subTest('returns the kept videos of the episode of the show'):
            t.library._rules = {'d.srt': rule(show='x')}
            t.library._placements = {
                'd.srt': placement('subtitle', season=1, episode=2),
            }
            show_media = Mock(spec=['kept_episode'])
            show_media.kept_episode.return_value = ['shows/x/a.mkv']
            t.library._media = {'x': show_media}

            ret = t.library._rule_videos('d.srt', False)

            t.assertEqual(ret, ['shows/x/a.mkv'])
            show_media.kept_episode.assert_called_once_with((1, 2))

        for name, kept, placed, expected in (
            ('returns the placed video of the episode', [], True, ['s/b.mkv']),
            ('returns no placed video without placed', [], False, []),
            ('prefers the kept videos', ['a.mkv'], True, ['a.mkv']),
        ):
            with t.subTest(name):
                show_media = Mock(spec=['kept_episode', 'placed_episode'])
                show_media.kept_episode.return_value = kept
                show_media.placed_episode.return_value = ['s/b.mkv']
                t.library._media = {'x': show_media}
                t.library._rules['s/b.mkv'] = rule(show='x')

                ret = t.library._rule_videos('d.srt', placed)

                t.assertEqual(ret, expected)

        for name, path, label, video_label, expected in (
            ('the label of the rule', 'd.srt', 'en', 'en', ['s/b.mkv']),
            ('a label beside a plain rule', 'd.srt', '', 'en', ['s/b.mkv']),
            ('no label for a subtitle with one', 'd.srt', 'en', '', []),
            ('no label for a .nfo file with one', 'd.nfo', 'en', '', []),
        ):
            with t.subTest('a placed video with ' + name):
                show_media = Mock(spec=['kept_episode', 'placed_episode'])
                show_media.kept_episode.return_value = []
                show_media.placed_episode.return_value = ['s/b.mkv']
                t.library._media = {'x': show_media}
                t.library._placements = {
                    'd.srt': placement('subtitle', season=1, episode=2),
                    'd.nfo': placement('nfo', season=1, episode=2),
                }
                t.library._rules = {
                    path: rule(show='x', label=label),
                    's/b.mkv': rule(show='x', label=video_label),
                }

                ret = t.library._rule_videos(path, True)

                t.assertEqual(ret, expected)

        first, second = (1, 1), (1, 2)
        parts = {
            'k/1.mkv': staged('k/1.mkv', 'x', [second], part=1, kept=True),
            's/2.mkv': staged('s/2.mkv', 'x', [second], part=2),
            's/3.mkv': staged('s/3.mkv', 'x', [first, second], part=3),
        }
        for part, placed, expected in (
            (1, False, ['k/1.mkv']),
            (2, True, ['s/2.mkv']),
            (2, False, []),
            (3, True, []),
        ):
            with t.subTest('the part of the rule', part=part, placed=placed):
                media = Mock(
                    spec=['by_code', 'kept_episode', 'placed_episode'],
                    by_code=staged_media(parts)['x'].by_code,
                )
                media.kept_episode.return_value = ['k/1.mkv']
                media.placed_episode.return_value = []
                t.library._media = {'x': media}
                t.library._rules = {'d.srt': rule(show='x', part=part)}

                ret = t.library._rule_videos('d.srt', placed)

                t.assertEqual(ret, expected)

        with t.subTest('returns no video for a show without staged media'):
            t.library._media = {}
            t.library._rules = {'e.srt': rule(show='w')}
            t.library._placements = {
                'e.srt': placement('subtitle', season=1, episode=2),
            }

            ret = t.library._rule_videos('e.srt', False)

            t.assertEqual(ret, [])

        with t.subTest('returns no video for a file without an episode'):
            t.library._rules = {'b.srt': rule(show='x')}
            t.library._placements = {
                'b.srt': placement('subtitle'),
                'shows/x/clip.mkv': placement('keep'),
            }
            t.library._kept_videos = {'shows/x': ['shows/x/clip.mkv']}

            ret = t.library._rule_videos('b.srt', False)

            t.assertEqual(ret, [])

        with t.subTest('returns no video without a rule'):
            t.library._rules = {'c.srt': None}
            ret = t.library._rule_videos('c.srt', False)
            t.assertEqual(ret, [])

        with t.subTest('returns the film videos of a rule with a show'):
            t.library._rules = {'a.srt': rule(movie='one', show='x')}
            t.library._film_media = film_media(
                {'movies/one': {'movies/one/one.mkv': 'movies/one/one.mkv'}}
            )
            t.library._kept_videos = {'shows/x': ['shows/x/x.s01e01.mkv']}
            t.library._placements = {
                'a.srt': placement('subtitle', season=1, episode=1),
                'movies/one/one.mkv': placement('keep'),
                'shows/x/x.s01e01.mkv': placement('keep', season=1, episode=1),
            }

            ret = t.library._rule_videos('a.srt', False)

            t.assertEqual(ret, ['movies/one/one.mkv'])

        with t.subTest('returns no video for a film folder without a video'):
            t.library._rules = {'a.srt': rule(movie='two')}
            t.library._film_media = film_media(
                {'movies/one': {'movies/one/one.mkv': 'movies/one/one.mkv'}}
            )

            ret = t.library._rule_videos('a.srt', True)

            t.assertEqual(ret, [])

    @patch.object(Library, '_plain_copy', autospec=True)
    @patch.object(Library, '_rule_videos', autospec=True)
    def test__rule_video(t, rule_videos: Mock, plain_copy: Mock) -> None:
        film_rule = rule(movie='one')

        with t.subTest('default parameters'):
            t.library._rules = {'a.srt': film_rule}
            rule_videos.return_value = []

            ret = t.library._rule_video('a.srt')

            t.assertEqual(ret, '')
            rule_videos.assert_called_once_with(t.library, 'a.srt', False)

        with t.subTest('takes the only video'):
            rule_videos.reset_mock()
            t.library._rules = {'a.srt': film_rule}
            rule_videos.return_value = ['one.mkv']

            ret = t.library._rule_video('a.srt', placed=True)

            t.assertEqual(ret, 'one.mkv')
            rule_videos.assert_called_once_with(t.library, 'a.srt', True)

        with t.subTest('takes the plain copy of two videos'):
            rule_videos.reset_mock()
            plain_copy.reset_mock()
            t.library._rules = {'a.srt': film_rule}
            rule_videos.return_value = ['one.mkv', 'two.mkv']
            plain_copy.return_value = 'plain.mkv'

            ret = t.library._rule_video('a.srt')

            t.assertEqual(ret, 'plain.mkv')
            plain_copy.assert_called_once_with(
                t.library, film_rule, ['one.mkv', 'two.mkv']
            )

        for name, file_rule in (
            (
                'finds none of two videos under a rule with a label',
                rule(movie='one', label='en'),
            ),
            ('finds none of two videos without a rule', None),
        ):
            with t.subTest(name):
                rule_videos.reset_mock()
                plain_copy.reset_mock()
                rule_videos.return_value = ['one.mkv', 'two.mkv']
                plain_copy.return_value = 'plain.mkv'
                t.library._rules = {'a.srt': file_rule}

                ret = t.library._rule_video('a.srt')

                t.assertEqual(ret, '')

    @patch(f'{SRC}.Film', autospec=True)
    def test__plain_copy(t, film_class: Mock) -> None:
        film_class.of.return_value = film_class.return_value
        film_class.side_effect = lambda plain, label: Mock(
            spec=['stem'], stem=f'{plain}.{label}'.removesuffix('.')
        )
        film_class.return_value.label_of.side_effect = {
            'one': '',
            'one.extended': 'extended',
            'one.3d.hsbs': '3d.hsbs',
            'one.cut': 'cut',
        }.get

        with t.subTest('takes the plain copy of a film'):
            film = rule(movie='one')
            t.library._video_targets = {
                'movies/one/one.mkv': 'movies/one/one.mkv',
                'staging/one.mkv': 'movies/one/one.extended.mkv',
            }

            ret = t.library._plain_copy(
                film, ['staging/one.mkv', 'movies/one/one.mkv']
            )

            t.assertEqual(ret, 'movies/one/one.mkv')
            t.assertEqual(film_class.of.mock_calls, [call(film), call(film)])
            t.assertEqual(
                film_class.return_value.label_of.mock_calls,
                [call('one.extended'), call('one')],
            )

        with t.subTest('finds none of two labelled copies of a film'):
            t.library._video_targets = {
                'staging/a.mkv': 'movies/one/one.extended.mkv',
                'staging/b.mkv': 'movies/one/one.3d.hsbs.mkv',
            }

            ret = t.library._plain_copy(
                rule(movie='one'), ['staging/a.mkv', 'staging/b.mkv']
            )

            t.assertEqual(ret, '')

        with t.subTest('finds none beside a label of a subtitle tag'):
            t.library._video_targets = {
                'movies/one/one.mkv': 'movies/one/one.mkv',
                'staging/one.mkv': 'movies/one/one.cut.mkv',
            }

            ret = t.library._plain_copy(
                rule(movie='one'), ['movies/one/one.mkv', 'staging/one.mkv']
            )

            t.assertEqual(ret, '')

        with t.subTest('takes the plain kept copy of an episode'):
            t.library._rules = {
                'shows/x/x.s01e01.mkv': rule(),
                'shows/x/x.s01e01.extended.mkv': rule(label='extended'),
            }
            t.library._video_targets = {
                path: path for path in t.library._rules
            }

            ret = t.library._plain_copy(
                rule(show='x'),
                ['shows/x/x.s01e01.extended.mkv', 'shows/x/x.s01e01.mkv'],
            )

            t.assertEqual(ret, 'shows/x/x.s01e01.mkv')

        with t.subTest('finds none for a name label that the rule leaves out'):
            t.library._rules = {
                'shows/x/x.s01e01.3d.hsbs.mkv': rule(),
                'shows/x/x.s01e01.extended.mkv': rule(label='extended'),
            }
            t.library._video_targets = {
                path: path for path in t.library._rules
            }

            ret = t.library._plain_copy(
                rule(show='x'),
                [
                    'shows/x/x.s01e01.extended.mkv',
                    'shows/x/x.s01e01.3d.hsbs.mkv',
                ],
            )

            t.assertEqual(ret, '')

        with t.subTest('takes the plain copy beside a 3D copy with a title'):
            t.library._rules = {
                'shows/x/x.s01e01.title.mkv': rule(),
                'shows/x/x.s01e01.title.3d.hsbs.mkv': rule(label='3d.hsbs'),
            }
            t.library._video_targets = {
                path: path for path in t.library._rules
            }

            ret = t.library._plain_copy(
                rule(show='x'),
                [
                    'shows/x/x.s01e01.title.3d.hsbs.mkv',
                    'shows/x/x.s01e01.title.mkv',
                ],
            )

            t.assertEqual(ret, 'shows/x/x.s01e01.title.mkv')

        with t.subTest('finds none beside a label after the episode code'):
            t.library._rules = {
                'shows/x/x.s01e01.title.mkv': rule(),
                'shows/x/x.s01e01.extended.title.mkv': rule(label='extended'),
            }
            t.library._video_targets = {
                path: path for path in t.library._rules
            }

            ret = t.library._plain_copy(
                rule(show='x'),
                [
                    'shows/x/x.s01e01.extended.title.mkv',
                    'shows/x/x.s01e01.title.mkv',
                ],
            )

            t.assertEqual(ret, '')

        with t.subTest('finds none beside a stem of another film'):
            t.library._video_targets = {
                'movies/one/one.mkv': 'movies/one/one.mkv',
                'staging/two.mkv': 'movies/one/two.mkv',
            }

            ret = t.library._plain_copy(
                rule(movie='one'), ['movies/one/one.mkv', 'staging/two.mkv']
            )

            t.assertEqual(ret, '')

        with t.subTest('finds none beside a film stem without the dot'):
            t.library._video_targets = {
                'movies/one/one.mkv': 'movies/one/one.mkv',
                'staging/one.mkv': 'movies/one/oneextended.mkv',
            }

            ret = t.library._plain_copy(
                rule(movie='one'), ['movies/one/one.mkv', 'staging/one.mkv']
            )

            t.assertEqual(ret, '')

        with t.subTest('finds none beside a 3D label with a lead word'):
            t.library._rules = {
                'shows/x/x.s01e01.title.mkv': rule(),
                'shows/x/x.s01e01.ja.title.3d.hsbs.mkv': rule(
                    label='ja.3d.hsbs'
                ),
            }
            t.library._video_targets = {
                path: path for path in t.library._rules
            }

            ret = t.library._plain_copy(
                rule(show='x'),
                [
                    'shows/x/x.s01e01.ja.title.3d.hsbs.mkv',
                    'shows/x/x.s01e01.title.mkv',
                ],
            )

            t.assertEqual(ret, '')

        with t.subTest('finds none beside an episode label of a subtitle tag'):
            t.library._rules = {
                'shows/x/x.s01e01.mkv': rule(),
                'shows/x/x.s01e01.cut.mkv': rule(label='cut'),
            }
            t.library._video_targets = {
                path: path for path in t.library._rules
            }

            ret = t.library._plain_copy(
                rule(show='x'),
                ['shows/x/x.s01e01.cut.mkv', 'shows/x/x.s01e01.mkv'],
            )

            t.assertEqual(ret, '')

        with t.subTest('finds none of two plain kept copies of an episode'):
            t.library._rules = {
                'shows/x/x.s01e01.mkv': rule(),
                'shows/x/x.s01e01.b.mkv': rule(),
            }
            t.library._video_targets = {
                path: path for path in t.library._rules
            }

            ret = t.library._plain_copy(
                rule(show='x'),
                ['shows/x/x.s01e01.b.mkv', 'shows/x/x.s01e01.mkv'],
            )

            t.assertEqual(ret, '')

    def test__episode_code(t) -> None:
        t.library._placements = {'a.srt': subtitle('en', season=2, episode=1)}
        ret = t.library._episode_code('a.srt')
        t.assertEqual(ret, (2, 1))

    def test__video_folders(t) -> None:
        t.library._listed_videos = frozenset(('a/b/c', 'a/d', 'e'))

        ret = t.library._video_folders

        t.assertEqual(ret, frozenset(('a/b', 'a', '')))

    def test__kept_videos(t) -> None:
        t.library._placements = {
            'shows/x/s02/x.s02e01.mkv': placement('keep'),
            'movies/m/m.mkv': placement('keep'),
            'movies/m/INFO.yaml': placement('keep', extension='yaml'),
            'shows/x/s01/x.s01e01.mkv': placement('keep'),
            'New/n.mkv': placement('movie'),
        }

        ret = t.library._kept_videos

        t.assertEqual(
            ret,
            {
                'shows/x': [
                    'shows/x/s02/x.s02e01.mkv',
                    'shows/x/s01/x.s01e01.mkv',
                ],
                'movies/m': ['movies/m/m.mkv'],
            },
        )

    def test__targets_nomedia(t) -> None:
        t.library._video_targets = {'e/.nomedia': 'e/.nomedia'}
        t.library._subtitles = t.library._nfo_targets = {}
        t.library._thumb_targets = t.library._actor_namesake_targets = {}
        t.library._kept_follows = {'a.jpg': 'b.jpg'}
        t.library._left_nomedia = Mock(
            spec=[], return_value={'e/.nomedia': '<left>'}
        )

        ret = t.library._targets

        t.assertEqual(ret, {'e/.nomedia': '<left>', 'a.jpg': 'b.jpg'})
        t.library._left_nomedia.assert_called_once_with(
            {'e/.nomedia': 'e/.nomedia', 'a.jpg': 'b.jpg'}
        )

    def test__left_nomedia(t) -> None:
        t.library._bare_nomedia = frozenset(
            {'shows/x/.nomedia', 'shows/x/a/.nomedia', 'shows/x/a/b/.nomedia'}
        )
        t.library._removed_path = Mock(spec=[], side_effect='<{}>'.format)
        t.library._readme_sources = {}
        still = {path: path for path in t.library._bare_nomedia}
        for label, target, expected in (
            (
                'takes out each file of a folder that empties',
                'shows/y/s01/y.mkv',
                ['shows/x/.nomedia', 'shows/x/a/.nomedia',
                 'shows/x/a/b/.nomedia'],
            ),
            (
                'leaves the file of a folder that holds a file below it',
                'shows/x/s01/x.mkv',
                ['shows/x/a/.nomedia', 'shows/x/a/b/.nomedia'],
            ),
            (
                'leaves the file of a folder of another letter case',
                'Shows/X/A/x.mkv',
                ['shows/x/a/b/.nomedia'],
            ),
            ('leaves each file', 'shows/x/a/b/x.mkv', []),
        ):  # fmt: skip
            with t.subTest(label):
                ret = t.library._left_nomedia(still | {'New/x.mkv': target})
                t.assertEqual(ret, {path: f'<{path}>' for path in expected})

        with t.subTest('leaves the file beside a file with a delete row'):
            ret = t.library._left_nomedia(still | {'shows/x/a/x.mkv': ''})
            t.assertEqual(
                ret, {'shows/x/a/b/.nomedia': '<shows/x/a/b/.nomedia>'}
            )

        with t.subTest('leaves the file beside a new README.md'):
            t.library._readme_sources = {'shows/x/a': ['New/notes.txt']}
            ret = t.library._left_nomedia(still)
            t.assertEqual(
                ret, {'shows/x/a/b/.nomedia': '<shows/x/a/b/.nomedia>'}
            )

    def test__bare_nomedia(t) -> None:
        t.library._kept_paths = frozenset(
            {'shows/x/.nomedia', 'shows/y/.nomedia', 'shows/x/a.nomedia'}
        )
        t.library._rules = {
            'shows/x/.nomedia': None,
            'shows/y/.nomedia': rule(action='keep'),
            'shows/x/a.nomedia': rule(action='keep'),
        }

        ret = t.library._bare_nomedia

        t.assertEqual(ret, frozenset({'shows/x/.nomedia'}))

    def test__nomedia(t) -> None:
        t.library._placements = {
            'a.mkv': placement('extra'),
            'b.mkv': placement('extra'),
            'c.mkv': placement('episode'),
            'd.mkv': placement('extra'),
            'e.mkv': placement('episode'),
            'f.mkv': placement('extra'),
        }
        folders = {
            'shows/x/extras/x.clip.mkv': 'shows/x',
            'shows/x/extras/x.trailer.mkv': 'shows/x',
            'shows/z/extras/z.clip.mkv': 'shows/z',
            'movies/c/f1/extras/more/Clip.mkv': 'movies/c/f1',
        }
        t.library._tree = Mock(spec=['place'])
        t.library._tree.place.side_effect = lambda path: Mock(
            spec=['folder'], folder=folders[path]
        )
        t.library._targets = {
            'a.mkv': 'shows/x/extras/x.clip.mkv',
            'b.mkv': 'shows/x/extras/x.trailer.mkv',
            'c.mkv': 'shows/y/y.s01e01.mkv',
            'd.mkv': 'shows/z/extras/z.clip.mkv',
            'e.mkv': 'shows/x/s01.film.one/x.s00e900.film.one.mkv',
            'f.mkv': 'movies/c/f1/extras/more/Clip.mkv',
            'shows/z/extras/.nomedia': 'shows/z/extras/.nomedia',
        }

        ret = t.library._nomedia

        t.assertEqual(
            ret,
            {'movies/c/f1/extras/.nomedia': '', 'shows/x/extras/.nomedia': ''},
        )

    @patch.object(Library, '_placements', new_callable=PropertyMock)
    def test__videos(t, placements: PropertyMock) -> None:
        placements.return_value = {
            's/b.mkv': placement('episode'),
            's/a.mkv': placement('movie'),
            's/c.mkv': placement('extra'),
            's/d.mkv': placement('other'),
            's/a-thumb.jpg': placement('thumb', extension='jpg'),
            's/e.mkv': placement('keep'),
        }

        first = t.library._videos
        ret = t.library._videos

        t.assertEqual(ret, ['s/a.mkv', 's/b.mkv', 's/c.mkv', 's/d.mkv'])
        t.assertIs(ret, first)
        placements.assert_called_once_with()

    def test__ruling(t) -> None:
        with t.subTest('returns the catalog ruling of an id'):
            t.catalog.rulings = {'case': sentinel.ruling}
            ret = t.library._ruling('case')
            t.assertIs(ret, sentinel.ruling)

        with t.subTest('returns the labels case of a folder'):
            ret = t.library._ruling('labels-film')
            t.assertEqual(
                (ret.id, ret.options),
                (
                    'labels-film',
                    (
                        'a: keep one file, and move the others to _removed.',
                        (
                            'b: open each file and give it its own region '
                            'or role in the catalog.'
                        ),
                    ),
                ),
            )

        with t.subTest('returns the subtitles case of a folder'):
            ret = t.library._ruling('subtitles-film')
            t.assertEqual(
                (ret.id, ret.options[0], ret.recommendation),
                (
                    'subtitles-film',
                    (
                        'a: keep all files. Each new file takes the next '
                        'number of its group, after the language tag. '
                        'Number 1 is the name without a number.'
                    ),
                    (
                        'a, because it keeps every file and names none of '
                        'them by a guess.'
                    ),
                ),
            )

        with t.subTest('returns the copies case of an episode'):
            ret = t.library._ruling('copies-x.s01e01')
            t.assertEqual(
                ret,
                library.Ruling(
                    id='copies-x.s01e01',
                    case=(
                        'This episode has more than one video file. Files '
                        'that the show folder already holds count too. '
                        'Kodi lists each file as a row of its own with the '
                        'same episode number. Until a rule settles the case, '
                        'the plan rows keep all files, and a copy without a '
                        'label can take a provisional label, such as copy1.'
                    ),
                    options=(
                        (
                            'a: keep one file, and move the others to '
                            '_removed by a remove rule.'
                        ),
                        (
                            'b: keep all files. Give the rule of each file '
                            'a label, apart from 1 file that may stand '
                            'plain beside the others, and rule this case '
                            'in the catalog. tidy writes the 3D label of '
                            'an old name by itself. The words of a label '
                            'stand after the title, and the 3D part of '
                            'the label ends the file name. If the files '
                            'are the parts of 1 episode, give each rule the '
                            'key part in place of a label, and no case opens.'
                        ),
                    ),
                    recommendation='b, because it keeps every file.',
                ),
            )

        with t.subTest('returns the language case of the subtitles'):
            ret = t.library._ruling('subtitle-language')
            t.assertEqual(
                (ret.id, ret.case, ret.options[0], ret.recommendation),
                (
                    'subtitle-language',
                    (
                        'These subtitle names state no language, and the '
                        'catalog gives none. Until a rule settles the case, '
                        'the plan rows hold option a.'
                    ),
                    'a: tag them und (undetermined) for now.',
                    'b, because Kodi shows und as an unknown language.',
                ),
            )

        with t.subTest('returns the tool case of an id without a part'):
            ret = t.library._ruling('stream-unreadable')
            t.assertEqual(
                (ret.id, ret.case, ret.recommendation),
                (
                    'stream-unreadable',
                    (
                        'mediainfo read no container from these videos, so '
                        'they may hold no readable stream. Until a rule '
                        'settles the case, the plan rows hold option a.'
                    ),
                    (
                        'b, because a file without a readable stream does '
                        'not play.'
                    ),
                ),
            )


class EmptiedFoldersTests(TestCase):
    """Unit tests for video_library.library.emptied_folders."""

    def test_emptied_folders(t) -> None:
        with t.subTest('leaves out each folder of a new path'):
            ret = library.emptied_folders(
                ['New', 'shows', 'shows/x', 'a'], ['shows/x/a.mkv', '']
            )
            t.assertEqual(ret, {'New', 'a'})

        with t.subTest('leaves out each folder under _removed'):
            ret = library.emptied_folders(
                ['New', '_removed', '_removed/y', 'x_removed'], []
            )
            t.assertEqual(ret, {'New', 'x_removed'})


class FoldersOfTests(TestCase):
    """Unit tests for video_library.library.folders_of."""

    def test_folders_of(t) -> None:
        for path, expected in (
            ('a/b/c.mkv', ['a', 'a/b']),
            ('c.mkv', []),
        ):
            with t.subTest(path):
                ret = library.folders_of(path)
                t.assertEqual(ret, expected)


class LeavesFolderTests(TestCase):
    """Unit tests for video_library.library.leaves_folder."""

    @patch.object(library, 'resolves_inside', autospec=True)
    def test_leaves_folder(t, resolves_inside: Mock) -> None:
        folder = MagicMock(spec=Path)
        entry = folder.__truediv__.return_value
        for name, inside, expected in (
            ('returns False for an entry that resolves inside', True, False),
            ('returns True for each other entry', False, True),
        ):
            with t.subTest(name):
                resolves_inside.return_value = inside

                ret = library.leaves_folder(folder, 'a/f')

                t.assertIs(ret, expected)
                folder.__truediv__.assert_called_with('a/f')
                resolves_inside.assert_called_with(folder, 'a/f')

        folder.name = 'preview'
        folder.parent.resolve.return_value = Path('/plan')
        entry.lstat.side_effect = OSError(ENOENT, 'no entry')
        inside = Path('/plan/preview/a/f')
        for name, resolved, expected in (
            ('returns False for no entry inside', inside, False),
            ('returns True for no entry outside', Path('/outside/f'), True),
            ('returns True for no entry behind a link loop',
             RuntimeError('link loop'), True),
        ):  # fmt: skip
            with t.subTest(name):
                entry.resolve.reset_mock()
                entry.resolve.side_effect = [resolved]

                ret = library.leaves_folder(folder, 'a/f')

                t.assertIs(ret, expected)
                entry.resolve.assert_called_once_with(strict=False)

        with t.subTest('returns True for a link loop'):
            entry.lstat.side_effect = OSError(ELOOP, 'link loop')
            entry.resolve.side_effect = [inside]

            ret = library.leaves_folder(folder, 'a/f')

            t.assertIs(ret, True)


class ResolvesInsideTests(TestCase):
    """Unit tests for video_library.library.resolves_inside."""

    def test_resolves_inside(t) -> None:
        folder = MagicMock(spec=Path)
        folder.name = 'preview'
        folder.parent.resolve.return_value = Path('/plan')
        folder.resolve.return_value = Path('/plan/preview')
        resolved = folder.__truediv__.return_value.resolve
        for name, target, expected in (
            ('takes a path that resolves inside', '/plan/preview/b/f', True),
            ('refuses a path that resolves outside', '/plan/f', False),
            ('refuses a sibling that starts with the folder name',
             '/plan/preview2/f', False),
        ):  # fmt: skip
            with t.subTest(name):
                resolved.return_value = Path(target)

                ret = library.resolves_inside(folder, 'a/f')

                t.assertIs(ret, expected)
                folder.__truediv__.assert_called_with('a/f')
                resolved.assert_called_with(strict=True)

        with t.subTest('refuses a path when the folder is a link'):
            folder.resolve.return_value = Path('/beside')
            resolved.return_value = Path('/beside/a/f')

            ret = library.resolves_inside(folder, 'a/f')

            t.assertIs(ret, False)

        for error in (RuntimeError('error'), OSError(EIO, 'error')):
            with t.subTest('refuses an unresolved path', error=error):
                resolved.side_effect = error

                ret = library.resolves_inside(folder, 'a/f')

                t.assertIs(ret, False)


class RemovedFilesTests(TestCase):
    """Unit tests for video_library.library.removed_files."""

    def test_removed_files(t) -> None:
        files = [
            Mock(spec=['path'], path=name)
            for name in ('New/a.mkv', '_removed', '_removed/shows/x/INFO.yaml',
                         '_removed/A.nfo', 'x/_removed/b.nfo')
        ]  # fmt: skip

        ret = library.removed_files(files)

        t.assertEqual(
            ret,
            frozenset(
                {'_removed', '_removed/shows/x/info.yaml', '_removed/a.nfo'}
            ),
        )


class SetsSubtitleKeyTests(TestCase):
    """Unit tests for video_library.library._sets_subtitle_key."""

    def test__sets_subtitle_key(t) -> None:
        for name, path_rule, expected in (
            ('returns False without a rule', None, False),
            ('returns False for a rule without a subtitle key',
             rule(movie='m', label='en'), False),
            ('returns True for a language', rule(language='en'), True),
            ('returns True for a region', rule(region='latam'), True),
            ('returns True for an empty role', rule(role=''), True),
            ('returns True for tagless', rule(tagless=True), True),
        ):  # fmt: skip
            with t.subTest(name):
                ret = library._sets_subtitle_key(path_rule)
                t.assertIs(ret, expected)


class LabelledTests(TestCase):
    """Unit tests for video_library.library._labelled."""

    @patch(f'{SRC}.Film', autospec=True)
    def test__labelled(t, film_class: Mock) -> None:
        with t.subTest('takes the stem of the copy of a film'):
            film_class.return_value.stem = 'film stem'

            ret = library._labelled(rule(movie='m.2001'), 'm.2001', 'en')

            t.assertEqual(ret, 'film stem')
            film_class.assert_called_once_with('m.2001', 'en')

        with t.subTest('puts the label after the stem of an episode'):
            ret = library._labelled(rule(show='x'), 'x.s01e01', 'en')
            t.assertEqual(ret, 'x.s01e01.en')

        with t.subTest('keeps the stem of an episode without a label'):
            ret = library._labelled(rule(show='x'), 'x.s01e01', '')
            t.assertEqual(ret, 'x.s01e01')


class ArtworkTargetTests(TestCase):
    """Unit tests for video_library.library._artwork_target."""

    @patch(f'{SRC}.Film', autospec=True)
    def test__artwork_target(t, film_class: Mock) -> None:
        film_class.of.return_value = film_class.return_value
        film_class.return_value.actor_path.return_value = 'actor path'
        film_class.return_value.picture_path.return_value = 'picture path'

        with t.subTest('takes the actor path of the film'):
            film = rule(movie='m.2001')

            ret = library._artwork_target('f/.actors/A_B.jpg', film, 'jpg')

            t.assertEqual(ret, 'actor path')
            film_class.of.assert_called_once_with(film)
            film_class.return_value.actor_path.assert_called_once_with(
                'A_B.jpg'
            )

        with t.subTest('places an actor image of a show in its folder'):
            show = rule(show='x')
            ret = library._artwork_target('s/.actors/A_B.jpg', show, 'jpg')
            t.assertEqual(ret, 'shows/x/.actors/A_B.jpg')

        with t.subTest('takes the picture path of the film'):
            film_class.reset_mock()
            film = rule(movie='m.2001', label='en')
            ret = library._artwork_target('l/m-clearlogo.png', film, 'png')
            t.assertEqual(ret, 'picture path')
            t.assertEqual(
                film_class.mock_calls,
                [
                    call.of(film),
                    call().picture_path('l/m-clearlogo.png', 'png'),
                ],
            )


class LabelledBesideTests(TestCase):
    """Unit tests for video_library.library._labelled_beside."""

    def test_names_the_two_copies_and_the_label(t) -> None:
        plain, labelled = film_copies(['f', 'f.b\t'])

        ret = library._labelled_beside(labelled, plain)

        t.assertEqual(ret, "'f.b\\t.old' with the label 'b\\t' beside f.old")


class FilmLabelTests(TestCase):
    """Unit tests for video_library.library._film_label."""

    def test_reads_the_words_after_the_film(t) -> None:
        for case, folder, stem, expected in (
            ('the plain copy', 'movies/f.one', 'f.one', ''),
            ('a label', 'movies/f.one', 'f.one.ja.en', 'ja.en'),
            ('an order tag', 'movies/c/010.0.f', 'f.ja', 'ja'),
            ('a title of one word twice', 'movies/f.f', 'f.f', ''),
            ('a shorter name', 'movies/f.one', 'f', None),
            ('a longer word', 'movies/f.one', 'f.ones', None),
        ):
            with t.subTest(case):
                [copy] = film_copies([stem], folder)

                ret = library._film_label(copy)

                t.assertEqual(ret, expected)


class RestTests(TestCase):
    """Unit tests for video_library.library._rest."""

    def test_returns_the_end_of_the_longer_stem(t) -> None:
        first, second = film_copies(['f.ja', 'f.japanese.b'])
        ret = library._rest(first, second)
        t.assertEqual(ret, 'panese.b')


class HoldsLabelTests(TestCase):
    """Unit tests for video_library.library._holds_label."""

    def test__holds_label(t) -> None:
        for name, path, label, expected in (
            ('returns True for the label after the code',
             'shows/x/x.s01e01.en.pilot.mkv', 'en', True),
            ('returns True for the label after a two-episode code',
             'shows/x/x.s01e01e02.en.two.parts.mkv', 'en', True),
            ('returns True for the label without a title',
             'shows/x/x.s01e01.en.mkv', 'en', True),
            ('returns True for a label that is a stream tag',
             'shows/x/x.s01e01.web.pilot.mkv', 'web', True),
            ('returns True for the 3D part at the end',
             'shows/x/x.s01e01.pilot.3d.hsbs.mkv', '3d.hsbs', True),
            ('returns True for the lead after the code and the 3D part last',
             'shows/x/x.s01e01.ja.pilot.3d.hsbs.mkv', 'ja.3d.hsbs', True),
            ('returns False for the 3D part without the lead',
             'shows/x/x.s01e01.pilot.3d.hsbs.mkv', 'ja.3d.hsbs', False),
            ('returns False without the label',
             'shows/x/x.s01e01.pilot.mkv', 'en', False),
            ('returns True for the label after the title',
             'shows/x/x.s01e01.pilot.ja.mkv', 'ja', True),
            ('returns True for the lead and the 3D part after the title',
             'shows/x/x.s01e01.pilot.ja.3d.hsbs.mkv', 'ja.3d.hsbs', True),
            ('returns False for the label after an upper-case code',
             'shows/x/x.S01E01.pilot.en.mkv', 'en', False),
            ('returns False for a longer word',
             'shows/x/x.s01e01.english.pilot.mkv', 'en', False),
            ('returns False for an upper-case code',
             'shows/x/x.S01E01.en.pilot.mkv', 'en', False),
        ):  # fmt: skip
            with t.subTest(name):
                ret = library._holds_label(path, label)
                t.assertIs(ret, expected)


class CopyOrderTests(TestCase):
    """Unit tests for video_library.library._copy_order."""

    def test_order(t) -> None:
        paths = ['a.mkv', 'z/a.copy2.mkv', 'b.copy10.mkv', 'b.copy2.mkv']

        ret = sorted(paths, key=library._copy_order)

        t.assertEqual(
            ret, ['b.copy2.mkv', 'z/a.copy2.mkv', 'b.copy10.mkv', 'a.mkv']
        )


class Split3dTests(TestCase):
    """Unit tests for video_library.library._split_3d."""

    def test__split_3d(t) -> None:
        for label, expected in (
            ('3d.hsbs', ('', '3d.hsbs')),
            ('ja.3d.hsbs', ('ja', '3d.hsbs')),
            ('ja.en.3d.htab', ('ja.en', '3d.htab')),
            ('hsbs.3d', ('hsbs.3d', '')),
            ('3d', ('3d', '')),
            ('3d.en', ('3d.en', '')),
            ('ja.3d.tab', ('ja', '3d.tab')),
            ('3d.hsbs.extended', ('3d.hsbs.extended', '')),
            ('', ('', '')),
        ):
            with t.subTest(repr(label)):
                ret = library._split_3d(label)
                t.assertEqual(ret, expected)


class Count3dPartsTests(TestCase):
    """Unit tests for video_library.library.count_3d_parts."""

    def test_count_3d_parts(t) -> None:
        for name, words, expected in (
            ('no 3D part', 'x.s01e01.pilot.mkv', 0),
            ('the new order', 'x.s01e01.pilot.3d.hsbs.mkv', 1),
            ('the old order', 'x.s01e01.hsbs.3d.pilot.mkv', 1),
            ('a title word 3d', 'x.s01e01.the.3d.pilot.3d.hsbs.mkv', 1),
            ('a word outside the list', 'x.s01e01.3d.en.mkv', 0),
            ('a layout word on each side', 'x.s01e01.sbs.3d.hsbs.mkv', 1),
            ('both orders', 'x.s01e01.hsbs.3d.pilot.3d.hsbs.mkv', 2),
            ('the new order twice', 'x.s01e01.3d.sbs.pilot.3d.tab.mkv', 2),
        ):
            with t.subTest(name):
                ret = count_3d_parts(words)
                t.assertEqual(ret, expected)


class Parts3dTests(TestCase):
    """Unit tests for video_library.library._parts_3d."""

    def test__parts_3d(t) -> None:
        for name, words, expected in (
            ('no 3D part', 'x.the.3d.pilot.mkv', []),
            ('the new order', 'x.pilot.3d.hsbs.mkv', ['3d.hsbs']),
            ('the old order', 'x.htab.3d.pilot.mkv', ['3d.htab']),
            ('a layout word on each side', 'x.sbs.3d.tab', ['3d.tab']),
            ('2 parts', 'x.hsbs.3d.pilot.3d.tab', ['3d.hsbs', '3d.tab']),
        ):
            with t.subTest(name):
                ret = library._parts_3d(words)
                t.assertEqual(ret, expected)


class Label3dTests(TestCase):
    """Unit tests for video_library.library.label_3d."""

    def test_label_3d(t) -> None:
        for name, file_name, expected in (
            ('a library name', 'x.s01e01.pilot.3d.hsbs.mkv', '3d.hsbs'),
            ('the old order', 'x.s01e01.pilot.htab.3d.mkv', '3d.htab'),
            ('a release name', 'X S01E01 (3D-SBS) [1080p]-GRP.mkv', '3d.sbs'),
            ('a title with a 3D part', 'x.sbs.3d.day.3d.tab.mkv', '3d.tab'),
            ('an over-under word', 'x.s01e01.pilot.ou.3d.mkv', '3d.tab'),
            ('a half over-under word', 'X.S01E01.3D.HOU.mkv', '3d.htab'),
            ('a half form with a hyphen', 'X.S01E01.3D.H-SBS.mkv', '3d.hsbs'),
            ('a half form in the old order', 'X.H-OU.3D.mkv', '3d.htab'),
            ('a half form with a dot', 'X.S01E01.3D.Half.TAB.mkv', '3d.htab'),
            ('a half form alone', 'X.S01E01.Half-SBS.1080p.mkv', '3d.hsbs'),
            ('a half form apart', 'X.S01E01.3D.BluRay.HSBS.mkv', '3d.hsbs'),
            ('a 3D part before a half form', 'X.3D.SBS.HTAB.mkv', '3d.sbs'),
            ('3D joined to a layout', 'X.S01E01.3DSBS.1080p.mkv', '3d.sbs'),
            ('3D joined to a half form', 'X.S01E01.3DHSBS.mkv', '3d.hsbs'),
            ('3D joined to a half word', 'X.S01E01.3DHalf-OU.mkv', '3d.htab'),
            ('3D joined to another word', 'X.S01E01.3DTabs.mkv', ''),
            ('a joined half form alone', 'X.S01E01.HalfTAB.mkv', '3d.htab'),
            ('2 half words apart from 3D', 'X.3D.1080p.H_OU.mkv', '3d.htab'),
            ('2 half words without 3D', 'Half.Tab.Tale.1080p.mkv', ''),
            ('the words h ou without 3D', 'X.S01E01.H-OU.mkv', ''),
            ('no layout word', 'X.S01E01.3D.1080p-GRP.mkv', ''),
            ('a layout word apart', 'X.S01E01.3D.1080p.SBS.mkv', ''),
            ('no 3D word', 'x.s01e01.pilot.mkv', ''),
            ('a full layout word alone', 'x.s01e01.pilot.tab.mkv', ''),
        ):
            with t.subTest(name):
                ret = label_3d(file_name)
                t.assertEqual(ret, expected)


class MatchingVideoTests(TestCase):
    """Unit tests for video_library.library.matching_video."""

    def test_matching_video(t) -> None:
        videos = ['F/Show.S01E1.mkv', 'F/Show.S01E10.mkv', 'F/Other.mkv']
        for stem, key, in_subs, expected in (
            ('Show.S01E10.en', '', False, 'F/Show.S01E10.mkv'),
            ('Show.S01E10', '', False, 'F/Show.S01E10.mkv'),
            ('Show.S01E100.en', '', False, ''),
            ('Show.S01E10-SDH', '', False, 'F/Show.S01E10.mkv'),
            ('Show.S01E10_ENG', '', False, 'F/Show.S01E10.mkv'),
            ('Show.S01E10-Grp', '', False, ''),
            ('Show.S01E10_XYZ', '', False, ''),
            ('2_English', 'Other', True, 'F/Other.mkv'),
            ('2_English', 'Show.S01E10.x265-G', True, 'F/Show.S01E10.mkv'),
            ('2_English', 'Show.S02E05', True, ''),
            ('2_English', 'English', True, ''),
            ('2_English', '', True, ''),
        ):
            with t.subTest(f'{stem} {key}'):
                ret = library.matching_video(videos, stem, key, in_subs, False)
                t.assertEqual(ret, expected)

        with t.subTest('takes the only video of a Subs folder'):
            ret = library.matching_video(
                ['F/Film.mkv'], '2_Eng', '', True, False
            )
            t.assertEqual(ret, 'F/Film.mkv')

        with t.subTest('takes the only video for a language name alone'):
            ret = library.matching_video(
                ['F/Film.mkv'], 'English-SDH', '', False, False
            )
            t.assertEqual(ret, 'F/Film.mkv')

        with t.subTest('takes the only video for a language and a role'):
            ret = library.matching_video(
                ['F/Film.mkv'], 'English-FORCED', '', False, False
            )
            t.assertEqual(ret, 'F/Film.mkv')

        with t.subTest('takes the video of the episode that the stem names'):
            ret = library.matching_video(
                videos, 'Pack.S01E10.English', '', True, True
            )
            t.assertEqual(ret, 'F/Show.S01E10.mkv')

        with t.subTest('finds no episode without by_episode'):
            ret = library.matching_video(
                videos, 'Pack.S01E10.English', '', True, False
            )
            t.assertEqual(ret, '')

        with t.subTest('finds none by_episode for another episode'):
            ret = library.matching_video(
                videos, 'Pack.S02E05.English', '', True, True
            )
            t.assertEqual(ret, '')

        with t.subTest('finds none beside the only video for another stem'):
            ret = library.matching_video(
                ['F/Film.mkv'], 'Other', '', False, False
            )
            t.assertEqual(ret, '')

        with t.subTest('finds none of several videos for a language name'):
            ret = library.matching_video(videos, 'English', '', False, False)
            t.assertEqual(ret, '')


class StartsWithKeyTests(TestCase):
    """Unit tests for video_library.library._starts_with_key."""

    def test_accepts_the_end_of_a_word(t) -> None:
        for tail in ('', '.GRP', '-GRP', '_GRP', ' GRP', '[GRP]'):
            with t.subTest(tail=tail):
                ret = library._starts_with_key(f'Film.2001{tail}', 'Film.2001')
                t.assertIs(ret, True)

    def test_ignores_the_letter_case(t) -> None:
        for stem, key in (
            ('Film.2001.GRP', 'fILM.2001'),
            ('Stra\xdfe.2001-GRP', 'STRASSE.2001'),
        ):
            with t.subTest(stem=stem):
                ret = library._starts_with_key(stem, key)
                t.assertIs(ret, True)

    def test_refuses_the_inside_of_a_word(t) -> None:
        for tail in ('0', 'a', '\xe9'):
            with t.subTest(tail=tail):
                ret = library._starts_with_key(f'Film.2001{tail}', 'Film.2001')
                t.assertIs(ret, False)

    def test_refuses_another_stem(t) -> None:
        for stem in ('Other.2001', 'Film', 'Directors.Film.2001'):
            with t.subTest(stem=stem):
                ret = library._starts_with_key(stem, 'Film.2001')
                t.assertIs(ret, False)


class StartsWithStemTests(TestCase):
    """Unit tests for video_library.library.starts_with_stem."""

    def test_accepts_the_stem_alone(t) -> None:
        ret = library.starts_with_stem('Film.2001', 'Film.2001')
        t.assertIs(ret, True)

    def test_accepts_a_dot_after_the_stem(t) -> None:
        ret = library.starts_with_stem('Film.2001.en', 'Film.2001')
        t.assertIs(ret, True)

    @patch(f'{SRC}.subtitle_tags', autospec=True)
    def test_accepts_tags_after_the_stem(t, subtitle_tags: Mock) -> None:
        subtitle_tags.return_value = {'role': 'sdh'}

        ret = library.starts_with_stem('Film.2001-SDH', 'Film.2001')

        t.assertIs(ret, True)
        subtitle_tags.assert_called_once_with('-SDH')

    @patch(f'{SRC}.subtitle_tags', autospec=True)
    def test_refuses_other_text_after_the_stem(t, subtitle_tags: Mock) -> None:
        subtitle_tags.return_value = {}

        ret = library.starts_with_stem('Film.2001_XYZ', 'Film.2001')

        t.assertIs(ret, False)
        subtitle_tags.assert_called_once_with('_XYZ')

    def test_refuses_another_stem(t) -> None:
        ret = library.starts_with_stem('Other', 'Film.2001')
        t.assertIs(ret, False)


class CleanTextTests(TestCase):
    """Unit tests for video_library.library._clean_text."""

    @patch(
        f'{SRC}.escaped', autospec=True, side_effect=lambda line: f'<{line}>'
    )
    def test__clean_text(t, escaped: Mock) -> None:
        ret = library._clean_text('a\x1b\tb \t\r\nc\x00\u2028e\rd\n')
        t.assertEqual(ret, '<a\x1b\tb>\n<c\x00\u2028e>\n<d>\n')

    @patch(f'{SRC}.escaped', autospec=True, side_effect=str)
    def test_runs_of_spaces(t, escaped: Mock) -> None:
        run = '   '
        ret = library._clean_text(f'a{run}b{run}\t\n{run}c{run}')
        t.assertEqual(ret, f'a{run}b\n{run}c\n')

    @patch(f'{SRC}.escaped', autospec=True, side_effect=str)
    def test_trailing_spaces(t, escaped: Mock) -> None:
        for name, text, expected in (
            ('keeps a no-break space', 'a\xa0 \n', 'a\xa0\n'),
            ('drops a first and a last line of spaces', ' \na\n \n', 'a\n'),
        ):
            with t.subTest(name):
                ret = library._clean_text(text)
                t.assertEqual(ret, expected)


class KodiRootsTests(TestCase):
    """Unit tests for video_library.library._kodi_roots."""

    def test__kodi_roots(t) -> None:
        film = {'movie': 'f', 'collection': 'x', 'order': '010.0'}
        film_roots = ('movie', 'episodedetails')
        for fields, path, expected in (
            (film, 'f/f.nfo', film_roots),
            ({'movie': 'm'}, 'm/m.nfo', film_roots),
            ({'movie': 'm'}, 'm/tvshow.nfo', film_roots),
            ({'collection': 'x', 'extra': True}, 'x/e.nfo', film_roots),
            ({'show': 'x'}, 's/e.nfo', ('episodedetails',)),
            ({'show': 'x'}, 's/Season 1/TVShow.NFO', ('tvshow',)),
            ({'other': 'o'}, 'o/o.nfo', ()),
        ):
            with t.subTest(fields=fields, path=path):
                ret = library._kodi_roots(rule(**fields), path)

                t.assertEqual(ret, expected)


class ScriptNoteTests(TestCase):
    """Unit tests for video_library.library._script_note."""

    def test__script_note(t) -> None:
        for count, subtitles in ((1, '1 subtitle'), (2, '2 subtitles')):
            with t.subTest(count=count):
                ret = library._script_note(count)

                t.assertEqual(
                    ret,
                    f'note: plan gives .ass to {subtitles} with an ASS '
                    'script under another extension',
                )


class KeptScriptNoteTests(TestCase):
    """Unit tests for video_library.library._kept_script_note."""

    def test__kept_script_note(t) -> None:
        for count, subtitles in ((1, '1 subtitle'), (2, '2 subtitles')):
            with t.subTest(count=count):
                ret = library._kept_script_note(count)

                t.assertEqual(
                    ret,
                    f'note: plan keeps the extension of {subtitles} with an '
                    'ASS script: with .ass, 2 files take one name',
                )


class UnreadNoteTests(TestCase):
    """Unit tests for video_library.library._unread_note."""

    def test__unread_note(t) -> None:
        for count, subtitles in ((1, '1 subtitle'), (2, '2 subtitles')):
            with t.subTest(count=count):
                ret = library._unread_note(count)

                t.assertEqual(
                    ret,
                    f'note: plan cannot read the start of {subtitles}: an '
                    'ASS script there keeps its extension',
                )


class UndecodedNoteTests(TestCase):
    """Unit tests for video_library.library._undecoded_note."""

    def test__undecoded_note(t) -> None:
        for count, readmes in (
            (1, '1 README.md file'), (2, '2 README.md files')
        ):  # fmt: skip
            with t.subTest(count=count):
                ret = library._undecoded_note(count, 'New/a\t.nfo')

                t.assertEqual(
                    ret,
                    f'note: the source of {readmes} holds bytes that do not '
                    "decode, such as New/a\\t.nfo: set encoding = 'cp437' or "
                    "'cp1252' in the readme rule of the source",
                )


class MarkedNoteTests(TestCase):
    """Unit tests for video_library.library._marked_note."""

    def test__marked_note(t) -> None:
        for count, readmes in (
            (1, '1 README.md file'), (2, '2 README.md files')
        ):  # fmt: skip
            with t.subTest(count=count):
                ret = library._marked_note(count, 'New/a\t.nfo')

                t.assertEqual(
                    ret,
                    f'note: the source of {readmes} holds text after its byte '
                    'order mark that does not decode, such as New/a\\t.nfo',
                )


class LateNoteTests(TestCase):
    """Unit tests for video_library.library._late_note."""

    def test_count(t) -> None:
        for count, files in (
            (1, '1 late file joins a kept video'),
            (3, '3 late files join kept videos'),
        ):
            with t.subTest(count=count):
                ret = library._late_note(count, 'a\u2800.srt', 'v\u2800.mkv')

                t.assertEqual(
                    ret,
                    f'note: {files}, such as a\\u2800.srt with the video '
                    'v\\u2800.mkv; plan.tsv holds the full list',
                )


class SettledNoteTests(TestCase):
    """Unit tests for video_library.library._settled_note."""

    def test_count(t) -> None:
        for count, episodes in (
            (1, '1 episode, because each of its copies keeps its name'),
            (2, '2 episodes, because each of their copies keeps its name'),
        ):
            with t.subTest(count=count):
                ret = library._settled_note(count, 'copies-x.s01e01')

                t.assertEqual(
                    ret,
                    f'note: plan opens no copies case for {episodes}, such as '
                    'copies-x.s01e01: to get such a case, give 1 of the '
                    'copies a rule with another label, or write a [[ruling]] '
                    'table with that id and without an outcome into the '
                    'catalog',
                )


class WebTextNoteTests(TestCase):
    """Unit tests for video_library.library._web_text_note."""

    def test_count(t) -> None:
        for count, files in (
            (1, '1 text file with a web address in its name'),
            (2, '2 text files with a web address in their names'),
        ):
            with t.subTest(count=count):
                ret = library._web_text_note(count, 'in/www.a\u2800.txt')

                t.assertEqual(
                    ret,
                    f'note: plan removes {files}, such as '
                    'in/www.a\\u2800.txt; plan.tsv holds the full list',
                )


class LossyNoteTests(TestCase):
    """Unit tests for video_library.library._lossy_note."""

    def test_note(t) -> None:
        titles = {'^a\u200b': 'A\u200b', '^b': 'B\\', '^c': 'C', '^d': 'D'}

        ret = library._lossy_note(titles)

        t.assertEqual(
            ret,
            'note: the titles of 4 rules lose a letter, a digit or a symbol '
            "in their names: 'A\\u200b' of the rule '^a\\u200b', "
            "'B\\\\' of the rule '^b', 'C' of the rule '^c' and 1 more: "
            'to set the words by hand, change the key title of each such rule '
            'in catalog.toml',
        )


class StartsAssScriptTests(TestCase):
    """Unit tests for video_library.library._starts_ass_script."""

    def test__starts_ass_script(t) -> None:
        for name, text, expected in (
            ('the section name', '[Script Info]\nTitle: a', True),
            ('a byte order mark', '\ufeff[Script Info]\n', True),
            ('2 empty lines', '\n\n[Script Info]\n', True),
            ('a mark and CR LF', '\ufeff\r\n[Script Info]\r\n', True),
            ('spaces at the ends', ' [Script Info] \t\n', True),
            ('U+FFFD in a later line', '[Script Info]\n\ufffd\n', True),
            ('U+FFFD in the line', '[Script Info]\ufffd\n', False),
            ('lower case', '[script info]\n', False),
            ('a later line', '1\n[Script Info]\n', False),
            ('a longer line', '[Script Info] a\n', False),
            ('no line', '\n', False),
        ):
            with t.subTest(name):
                ret = library._starts_ass_script(text)

                t.assertIs(ret, expected)


class RootlessNoteTests(TestCase):
    """Unit tests for video_library.library._rootless_note."""

    def test__rootless_note(t) -> None:
        for count, empty, files in (
            (1, 0, '1 .nfo file'),
            (2, 1, '2 .nfo files'),
            (3, 3, '3 .nfo files'),
        ):
            with t.subTest(count=count, empty=empty):
                ret = library._rootless_note(count, empty)

                t.assertEqual(
                    ret,
                    f'note: plan removes {files} without an XML root element '
                    f'({empty} empty): a damaged file looks the same; see the '
                    'remove rows',
                )


class LostClauseTests(TestCase):
    """Unit tests for video_library.library._lost_clause."""

    def test_names_each_key(t) -> None:
        keys = [('shows/x', f's01e0{number}') for number in range(1, 5)]

        ret = library._lost_clause([*keys, ('shows/y', 's\t01')])

        t.assertEqual(
            ret,
            'plan drops the entry or the CRC32 value of s01e01 of '
            'shows/x/INFO.yaml, s01e02 of shows/x/INFO.yaml, s01e03 of '
            "shows/x/INFO.yaml, s01e04 of shows/x/INFO.yaml, 's\\t01' of "
            'shows/y/INFO.yaml, which no placed video takes',
        )


class OldKeysTests(TestCase):
    """Unit tests for video_library.library._old_keys."""

    def test_limits_the_keys(t) -> None:
        plain = [('shows/x', 's01')] * 19
        first = ', '.join(['s01 of shows/x/INFO.yaml'] * 19)
        for name, keys, expected in (
            ('quotes a key with other signs',
             [('shows/x\ty', 'a, b\n')],
             "'a, b\\n' of shows/x\\ty/INFO.yaml"),
            ('cuts a long key',
             [('shows/x', 'x' * 301)],
             f'{"x" * 300}... of shows/x/INFO.yaml'),
            ('names 20 keys',
             [*plain, ('shows/y', 's02')],
             f'{first}, s02 of shows/y/INFO.yaml'),
            ('counts the other keys',
             [*plain, ('shows/y', 's02'), *plain],
             f'{first}, s02 of shows/y/INFO.yaml and 19 more'),
        ):  # fmt: skip
            with t.subTest(name):
                ret = library._old_keys(keys)

                t.assertEqual(ret, expected)


class ImageTargetTests(TestCase):
    """Unit tests for video_library.library._image_target."""

    def test_path(t) -> None:
        for path, new, expected in (
            ('x/a-Thumb.jpg', 'x/a-thumb.jpg', 'x/a-Thumb.jpg'),
            ('x/Fanart1.JPG', 'x/fanart1.jpg', 'x/Fanart1.JPG'),
            ('x/fanart1.jpg', 'x/fanart1.jpg', 'x/fanart1.jpg'),
            ('in/a-Thumb.jpg', 'x/a-thumb.jpg', 'x/a-thumb.jpg'),
            ('x/A-thumb.jpg', 'x/a-thumb.jpg', 'x/a-thumb.jpg'),
            ('x/Poster.jpg', 'x/poster.jpg', 'x/poster.jpg'),
        ):
            with t.subTest(path, new=new):
                ret = library._image_target(path, new)
                t.assertEqual(ret, expected)


class ImageWaysTests(TestCase):
    """Unit tests for video_library.library._image_ways."""

    def test_text(t) -> None:
        way = (
            "; give each of these files but 1 a rule with action = 'remove' "
            'above each rule that fits it'
        )
        for new, expected in (
            ('x/poster.jpg', way),
            ('x/.actors/A.TBN', way),
            ('x/README.md', ''),
            ('x/one.mkv', ''),
        ):
            with t.subTest(new):
                rows = [Row('move', old, new, '') for old in ('a', 'b')]

                ret = library._image_ways(rows)

                t.assertEqual(ret, expected)

        with t.subTest('a move that changes only the case'):
            rows = [
                Row('move', 'a', 'x/poster.jpg', ''),
                Row('move', 'x/Poster.jpg', 'x/poster.jpg', ''),
            ]

            ret = library._image_ways(rows)

            t.assertEqual(ret, '')

        with t.subTest('an image that stays'):
            rows = [
                Row('move', 'a', 'x/poster.jpg', ''),
                Row('keep', 'x/poster.jpg', 'x/poster.jpg', ''),
            ]

            ret = library._image_ways(rows)

            t.assertEqual(ret, way)


class UnplannedStopTests(TestCase):
    """Unit tests for video_library.library._unplanned_stop."""

    def test_text(t) -> None:
        action = '; give each an action rule above each rule that fits it'
        cause = (
            'README.md that does not follow its film, because its rule has no '
            'collection, or because its folder is a sub folder of a single '
            'film: '
        )
        ways = (
            "; give each a rule with action = 'remove', or a rule with the "
            'movie of its film and readme = true, above each rule that fits it'
        )
        for name, files, expected in (
            ('other files', {'a\t': False, 'b': False},
             f'unplanned files: a\\t, b{action}'),
            ('README.md files', {'c\t': True, 'd': True},
             f'{cause}c\\t, d{ways}'),
            ('both', {'c': True, 'a': False},
             f'unplanned files: a{action}; {cause}c{ways}'),
        ):  # fmt: skip
            with t.subTest(name):
                placements = {
                    path: placement('unplanned', left_readme=left)
                    for path, left in files.items()
                }

                ret = library._unplanned_stop(placements)

                t.assertEqual(ret, expected)


class RefusedClauseTests(TestCase):
    """Unit tests for video_library.library._refused_clause."""

    def test_names_the_keys_and_the_copies(t) -> None:
        refused = {
            ('shows/x', 's01\te01'): ['shows/x/b\t.mkv', 'shows/x/a.mkv'],
            ('shows/y', 's01-s02'): ['shows/x/a.mkv'],
        }

        ret = library._refused_clause(refused)

        t.assertEqual(
            ret,
            "no value of 's01\\te01' of shows/x/INFO.yaml, s01-s02 of "
            'shows/y/INFO.yaml goes to shows/x/a.mkv, shows/x/b\\t.mkv: each '
            'of them shares an old key with another video or takes another '
            'number from its rule',
        )


class FirstNamesTests(TestCase):
    """Unit tests for video_library.library._first_names."""

    def test_counts_the_names_after_the_third(t) -> None:
        for names, expected in (
            (['a\t'], 'a\\t'),
            (['a', 'b', 'c'], 'a, b, c'),
            (['a', 'b', 'c', 'd'], 'a, b, c and 1 more'),
        ):
            with t.subTest(count=len(names)):
                ret = library._first_names(names)

                t.assertEqual(ret, expected)


class ValuelessNoteTests(TestCase):
    """Unit tests for video_library.library._valueless_note."""

    def test__valueless_note(t) -> None:
        for count, videos in ((1, '1 video'), (2, '2 videos')):
            with t.subTest(count=count):
                ret = library._valueless_note(count)

                t.assertEqual(
                    ret,
                    'note: plan writes an INFO.yaml entry without a value '
                    f'for {videos}',
                )


class StemsCollideTests(TestCase):
    """Unit tests for video_library.library.stems_collide."""

    @patch(f'{SRC}._labelled_beside_plain', autospec=True)
    @patch(f'{SRC}.lies_in_extras', autospec=True)
    def test_refuses_a_new_pair_that_kodi_mixes(
        t, lies_in_extras: Mock, labelled_beside_plain: Mock
    ) -> None:
        for case, stems, new, in_extras, labelled, expected in (
            ('a new first stem', ('a', 'a.b'), ['a'], False, False, True),
            ('a new longer stem', ('a', 'a.b'), ['a.b'], False, False, True),
            ('a joined word', ('a', 'ab'), ['a'], False, False, True),
            ('two old stems', ('a', 'a.b'), ['c'], False, False, False),
            ('one stem', ('a', 'a'), ['a'], False, False, False),
            ('another stem', ('a', 'b'), ['a'], False, False, False),
            ('the shorter stem second', ('a.b', 'a'), ['a'], False, False,
             False),
            ('a pair in extras', ('a', 'a.b'), ['a'], True, False, False),
            ('a labelled copy', ('a', 'a.b'), ['a'], False, True, False),
        ):  # fmt: skip
            with t.subTest(case):
                lies_in_extras.return_value = in_extras
                labelled_beside_plain.return_value = labelled

                ret = stems_collide('x', *stems, new, {'c'})

                t.assertIs(ret, expected)
        lies_in_extras.assert_called_with('x', {'c'})
        labelled_beside_plain.assert_called_with('x', 'a', 'a.b')


class LabelledBesidePlainTests(TestCase):
    """Unit tests for video_library.library._labelled_beside_plain."""

    clean_title: MagicMock
    _stands_beside_plain: MagicMock

    def setUp(t) -> None:
        for target in ('clean_title', '_stands_beside_plain'):
            patcher = patch(f'{SRC}.{target}', autospec=True)
            setattr(t, target, patcher.start())
            t.addCleanup(patcher.stop)

    def test_passes_a_3d_copy_that_kodi_reads_as_the_plain_film(t) -> None:
        t._stands_beside_plain.return_value = True
        t.clean_title.return_value = ('plain', '2001')

        ret = library._labelled_beside_plain(
            'movies/film', 'plain', 'plain.hsbs.3d'
        )

        t.assertIs(ret, True)
        t._stands_beside_plain.assert_called_once_with('.hsbs.3d')
        t.assertEqual(
            t.clean_title.mock_calls,
            [call('plain'), call('plain.hsbs.3d')],
        )

    def test_refuses_a_3d_copy_that_kodi_reads_as_another_film(t) -> None:
        t._stands_beside_plain.return_value = True
        for name, readings in (
            ('another title', [('plain', ''), ('plain hsbs', '')]),
            ('another year', [('plain', '2001'), ('plain', '2003')]),
        ):
            with t.subTest(name):
                t.clean_title.side_effect = readings

                ret = library._labelled_beside_plain(
                    'movies/film', 'plain', 'plain.hsbs.3d'
                )

                t.assertIs(ret, False)

    def test_takes_the_film_rule_directly_in_shows(t) -> None:
        t._stands_beside_plain.return_value = True
        t.clean_title.side_effect = [('plain', ''), ('plain hsbs', '')]

        ret = library._labelled_beside_plain('shows', 'plain', 'plain.hsbs.3d')

        t.assertIs(ret, False)

    def test_passes_an_edition_copy_of_the_plain_film(t) -> None:
        t._stands_beside_plain.return_value = True
        t.clean_title.return_value = ('plain', '2001')

        ret = library._labelled_beside_plain(
            'movies/film', 'plain', 'plain.extended'
        )

        t.assertIs(ret, True)
        t._stands_beside_plain.assert_called_once_with('.extended')
        t.assertEqual(
            t.clean_title.mock_calls,
            [call('plain'), call('plain.extended')],
        )

    def test_refuses_a_label_whose_first_word_is_a_tag(t) -> None:
        t._stands_beside_plain.return_value = False
        t.clean_title.return_value = ('plain', '2001')

        ret = library._labelled_beside_plain(
            'movies/film', 'plain', 'plain.ja'
        )

        t.assertIs(ret, False)
        t._stands_beside_plain.assert_called_once_with('.ja')

    def test_passes_a_label_that_stands_beside_plain_in_shows(t) -> None:
        t._stands_beside_plain.return_value = True
        t.clean_title.side_effect = [('plain', ''), ('plain extended', '')]

        ret = library._labelled_beside_plain(
            'shows/show', 'plain', 'plain.extended'
        )

        t.assertIs(ret, True)
        t._stands_beside_plain.assert_called_once_with('.extended')

    def test_refuses_a_label_that_fails_the_test_in_shows(t) -> None:
        t._stands_beside_plain.return_value = False

        ret = library._labelled_beside_plain(
            'shows/show/s01', 'plain', 'plain.ja'
        )

        t.assertIs(ret, False)
        t._stands_beside_plain.assert_called_once_with('.ja')


class StandsBesidePlainTests(TestCase):
    """Unit tests for video_library.library._stands_beside_plain."""

    is_3d_label: MagicMock

    def setUp(t) -> None:
        patcher = patch(f'{SRC}.is_3d_label', autospec=True)
        t.is_3d_label = patcher.start()
        t.addCleanup(patcher.stop)
        t.is_3d_label.return_value = False

    def test_passes_a_label_whose_first_word_is_not_a_tag(t) -> None:
        for label in ('.extended', '.1080p', '.100'):
            with t.subTest(label):
                t.is_3d_label.reset_mock()

                ret = library._stands_beside_plain(label)

                t.assertIs(ret, True)
                t.is_3d_label.assert_called_once_with(label)

    def test_passes_a_3d_label(t) -> None:
        t.is_3d_label.return_value = True

        ret = library._stands_beside_plain('.a.3d_label')

        t.assertIs(ret, True)
        t.is_3d_label.assert_called_once_with('.a.3d_label')

    def test_refuses_a_label_whose_first_word_is_a_tag(t) -> None:
        for label in ('.ja', '.dc', '.cut', '.2', '.99'):
            with t.subTest(label):
                t.is_3d_label.reset_mock()

                ret = library._stands_beside_plain(label)

                t.assertIs(ret, False)
                t.is_3d_label.assert_called_once_with(label)

    def test_refuses_a_stem_end_without_a_label(t) -> None:
        for end in ('', '.', '.extended.', 'x.3d', '..extended'):
            with t.subTest(repr(end)):
                t.is_3d_label.reset_mock()

                ret = library._stands_beside_plain(end)

                t.assertIs(ret, False)
                t.is_3d_label.assert_called_once_with(end)

    def test_refuses_a_first_word_of_one_character(t) -> None:
        for label in ('.a', '.b', '.e', '.1', '.a.extended'):
            with t.subTest(label):
                t.is_3d_label.reset_mock()

                ret = library._stands_beside_plain(label)

                t.assertIs(ret, False)
                t.is_3d_label.assert_called_once_with(label)


class Is3dLabelTests(TestCase):
    """Unit tests for video_library.library.is_3d_label."""

    def test_passes_a_3d_label_in_the_old_order(t) -> None:
        for label in (
            '.sbs.3d',
            '.tab.3d',
            '.hsbs.3d',
            '.htab.3d',
            '.ja.hsbs.3d',
            '.ou.3d',
            '.hou.3d',
        ):
            with t.subTest(label):
                ret = is_3d_label(label)
                t.assertIs(ret, True)

    def test_passes_a_label_that_ends_in_the_3d_part(t) -> None:
        for label in (
            '.3d.hsbs',
            '.ja.3d.hsbs',
            '.3d.htab',
            '.3d.sbs',
            '.3d.tab',
        ):
            with t.subTest(label):
                ret = is_3d_label(label)
                t.assertIs(ret, True)

    def test_refuses_a_label_that_does_not_end_in_a_3d_part(t) -> None:
        for label in (
            '',
            '.extended',
            '.ja',
            '.3d.hsbs.extended',
            '.3d.hsbs.tab',
            'x.hsbs.3d',
            '.3d.en',
            '.3d.ou',
            '.3d.hou',
            '.ja.3d.en',
            '.3d',
            '.en.3d',
            '.ja.3d',
            '.extended.3d',
        ):
            with t.subTest(repr(label)):
                ret = is_3d_label(label)
                t.assertIs(ret, False)

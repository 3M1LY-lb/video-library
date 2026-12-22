import re
from collections import defaultdict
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
    stands_beside_plain,
)

SRC = 'video_library.library'
PLACEMENT_FACTS = [
    'kind', 'season', 'episode', 'episode_count', 'title', 'extra_name',
    'extension', 'language', 'role', 'region', 'track', 'facts', 'crc32',
    'number', 'show_artwork_path', 'replaced_language',
    'follows_video', 'image_owner', 'image_tail',
    'title_holds_label',
    'title_holds_code',
    'film_folder',
    'other_path',
    'in_actors',
]  # fmt: skip


def placement(kind: str, **facts: object) -> Mock:
    """Return a placement double of one kind."""
    values = {
        'season': None, 'episode': None, 'extension': 'mkv',
        'role': '', 'region': '', 'track': 0, 'number': 0,
        'title_holds_label': False, 'title_holds_code': False,
        'film_folder': '', 'in_actors': False,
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


def staged(
    source: str, show: str, codes: list[object], **fields: object
) -> Mock:
    """Return a staged copy double of one show with its episode codes."""
    values = {'label': '', 'kept': False} | fields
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

    @patch.object(Library, '_source', autospec=True)
    def test__shared_problems(t, source: Mock) -> None:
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
            follower: 'c/one.nfo by its video',
            created: 'the new file',
            alone: 'd/one.mkv by rule three',
        }
        t.library._new_path_rows = {
            'x/poster.jpg': [moved, kept, placed],
            'w/one.nfo': [follower, created],
            'y/one.mkv': [alone],
        }
        source.side_effect = lambda _, row: sources[row]

        ret = t.library._shared_problems

        t.assertEqual(
            ret,
            [
                (
                    'new path used 2 times: w/one.nfo; c/one.nfo by its video '
                    'and the new file'
                ),
                (
                    'new path used 3 times: x/poster.jpg; a/one.jpg by rule '
                    'two and b/one.jpg by rule one and x/poster.jpg kept'
                ),
            ],
        )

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
        t.library._rules = {
            'late/one.nfo': rule(match=re.compile('^late/')),
            'late/one-thumb.jpg': rule(match=re.compile('^late/')),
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
            {'shows/x/kept.mkv', 'shows/x/renamed.mkv'}
        )
        t.library._targets = {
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
        t.library._info_files = {'shows/x/INFO.yaml': 'info'}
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
        t.library._targets = {'c.mkv': 'shows/x/c.mkv', 'd.mkv': 'd.mkv'}
        t.library._carried_suspects = frozenset({'d.mkv', 'c.mkv'})

        ret = t.library.cleared_suspects

        t.assertEqual(ret, [('c.mkv', 'shows/x/c.mkv'), ('d.mkv', 'd.mkv')])

    def test__carried_suspects(t) -> None:
        t.library._old_entries = {
            'a.mkv': {'damaged': 'suspect'},
            'b.mkv': {'damaged': 'suspect'},
            'c.mkv': {'damaged': 'suspect'},
            'd.mkv': {'damaged': 'truncated'},
        }
        t.damage.reasons = {'c.mkv': 'truncated'}
        t.crc32.results = {
            'a.mkv': 'ok',
            'b.mkv': 'mismatch',
            'c.mkv': 'ok',
            'd.mkv': 'ok',
        }

        ret = t.library._carried_suspects

        t.assertEqual(ret, frozenset({'a.mkv'}))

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
                'x/c.pdf', 'x/d.mkv', 'x/e.pdf', 'm/C.pdf', 'x/f.pdf',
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
            placement_class.side_effect = made

            with t.assertRaises(ValueError) as caught:
                t.library._placements

            t.assertEqual(
                str(caught.exception),
                'unplanned files: x/a.pdf, x/b.pdf, x/e.pdf, x/f.pdf; give '
                'each an action rule above each rule that fits it',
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
            made = [placement('movie'), placement('unplanned')]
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

    @patch.object(Library, '_nfo_text', autospec=True)
    def test__movie_nfos(t, nfo_text: Mock) -> None:
        film_rule = rule(movie='f', collection='x', order='010.0')
        rules = {
            'f/f.nfo': film_rule,
            'f/F.NFO': film_rule,
            'f/r.nfo': film_rule,
            'f/f.mkv': film_rule,
            'f/action.nfo': rule(
                action='remove', movie='f', collection='x', order='010.0'
            ),
            'f/readme.nfo': rule(
                readme=True, movie='f', collection='x', order='010.0'
            ),
            's/e.nfo': rule(show='x'),
            's/m.nfo': rule(show='x'),
            's/tvshow.nfo': rule(show='x'),
            'm/m.nfo': rule(movie='m'),
            'n/n.nfo': None,
            '_removed/f/f.nfo': film_rule,
            'f/e.nfo': film_rule,
        }
        t.listing.files = [Mock(spec=['path'], path=name) for name in rules]
        t.catalog.rule.side_effect = rules.get
        roots = (
            'movie',
            'movie',
            'tvshow',
            'episodedetails',
            'movie',
            'tvshow',
            'movie',
            'episodedetails',
        )
        texts = [
            Mock(spec=['values'], values=Mock(spec=['root'], root=root))
            for root in roots
        ]
        nfo_text.side_effect = texts

        ret = t.library._movie_nfos

        t.assertEqual(
            ret,
            {
                'f/f.nfo': texts[0].values,
                'f/F.NFO': texts[1].values,
                's/e.nfo': texts[3].values,
                's/tvshow.nfo': texts[5].values,
                'm/m.nfo': texts[6].values,
                'f/e.nfo': texts[7].values,
            },
        )
        t.assertEqual(
            nfo_text.mock_calls,
            [
                call(t.library, 'f/f.nfo'),
                call(t.library, 'f/F.NFO'),
                call(t.library, 'f/r.nfo'),
                call(t.library, 's/e.nfo'),
                call(t.library, 's/m.nfo'),
                call(t.library, 's/tvshow.nfo'),
                call(t.library, 'm/m.nfo'),
                call(t.library, 'f/e.nfo'),
            ],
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
        t.library._reflow_notes = ['reflow note']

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
                'reflow note',
            ],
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
        film_class.side_effect = lambda film: Mock(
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
        t.assertEqual(film_class.mock_calls, [call(film) for film in films])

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
            for name, pattern in (('x', '^x/'), ('saga', '^staging/'))
        }
        t.library._listed_movie_folders = {'saga', 'film.2001'}

        ret = t.library._collection_problems

        t.assertEqual(
            ret,
            [
                (
                    "collection in the rule '^staging/' names a folder of "
                    "movies/ with a video: 'saga'; give the collection "
                    'another name'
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
            }
            t.library._rules = {
                'a.mkv': rule(show='x', regular_seasons=1),
                'b.mkv': rule(show='x', regular_seasons=1),
                'c.mkv': rule(movie='m.2001', show='x'),
            }

            ret = t.library._show_members

            t.assertEqual(ret, {'x': [episode, extra]})

        with t.subTest('raises ValueError for a rule without the number'):
            t.library.__dict__.pop('_show_members', None)
            t.library._placements = {'b.mkv': placement('extra')}
            t.library._rules = {'b.mkv': rule(show='x', extra=True)}

            with t.assertRaises(ValueError) as caught:
                t.library._show_members

            t.assertEqual(
                str(caught.exception), 'show rule without regular_seasons: x'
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
                    'a.mkv': placement(
                        'episode', episode=episode_number, episode_count=count
                    )
                }
                t.library._rules = {
                    'a.mkv': rule(
                        show='x', regular_seasons=1, episode_digits=2
                    )
                }

                with t.assertRaises(ValueError) as caught:
                    t.library._show_members

                t.assertEqual(
                    str(caught.exception),
                    'episode number 100 needs more than 2 digits for x in the '
                    "rule '^': a.mkv",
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

    @patch(f'{SRC}.is_3d_label', autospec=True)
    @patch(f'{SRC}.episodes', autospec=True)
    def test__targets(t, episodes: Mock, is_3d_label: Mock) -> None:
        t.library._actor_namesake_targets = {}
        t.library._kept_follows = {}
        is_3d_label.return_value = False

        with t.subTest('places each kind of file'):
            episodes.return_value = ('', [(1, 1, 0)])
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
                    'n.mkv': placement('episode', **numbers)
                }
                t.library._rules = {
                    'n.mkv': rule(match=re.compile('^n'), show='x')
                }
                t.library._subtitles = {}
                t.library._nfo_targets = {}
                t.library._thumb_targets = {}

                with t.assertRaises(ValueError) as caught:
                    t.library._targets

                t.assertEqual(
                    str(caught.exception),
                    "episode without a number: n.mkv; rule '^n'; give it a "
                    'copy of that rule that matches it alone and sets season '
                    "and episode, or a rule with action = 'keep' or "
                    "'remove', above each rule that fits it",
                )

        with t.subTest('raises ValueError for an episode without a season'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            t.library._placements = {'n.mkv': placement('episode', episode=5)}
            t.library._rules = {
                'n.mkv': rule(match=re.compile('^n'), show='x')
            }

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                "episode 5 without a season: n.mkv; rule '^n'; give it a "
                'copy of that rule that matches it alone and sets season, '
                "or a rule with action = 'keep' or 'remove', above each "
                'rule that fits it',
            )

        with t.subTest('gives a copy its provisional label'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            is_3d_label.reset_mock()
            show.reset_mock()
            copy = placement('episode', season=1, episode=1)
            t.library._placements = {'c/e.mkv': copy}
            t.library._rules = {'c/e.mkv': rule(show='x')}
            t.library._provisional_labels = {'c/e.mkv': 'copy1'}

            ret = t.library._targets

            t.assertEqual(ret, {'c/e.mkv': 'shows/x/x.s01e01.mkv'})
            show.path.assert_called_once_with(copy, 'copy1', '')
            is_3d_label.assert_called_once_with('.copy1')

        with t.subTest('raises ValueError for the first copy without a label'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            t.library._placements = {
                'kept.mkv': placement('keep', season=1, episode=1),
                'placed.mkv': placement('episode', season=1, episode=1),
            }
            t.library._rules = {
                'kept.mkv': rule(action='keep'),
                'placed.mkv': rule(show='x'),
            }
            t.library._unlabelled_copies = frozenset({
                'placed.mkv', 'kept.mkv',
            })  # fmt: skip

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception), 'copy without a label: kept.mkv'
            )

        with t.subTest('raises ValueError for a kept copy without its label'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            t.library._placements = {
                'kept.mkv': placement('keep', season=1, episode=1),
            }
            t.library._rules = {'kept.mkv': rule(action='keep', label='en')}
            t.library._unlabelled_copies = frozenset()
            t.library._mislabelled_copies = frozenset({'kept.mkv'})

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                "kept copy without its label: kept.mkv; keep rule label 'en'",
            )

        with t.subTest('raises ValueError for a copy with a kept label'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            t.library._placements = {
                'placed.mkv': placement('episode', season=1, episode=1),
            }
            t.library._rules = {'placed.mkv': rule(show='x', label='en')}
            t.library._unlabelled_copies = frozenset()
            t.library._mislabelled_copies = frozenset()
            t.library._reused_labels = frozenset({'placed.mkv'})
            placed_copy = staged('placed.mkv', 'x', ['s01e01'], label='en')
            t.library._copies = {'placed.mkv': placed_copy}
            holders_media = Mock(spec=['kept_holders'])
            holders_media.kept_holders.return_value = ['kept.mkv']
            t.library._media = {'x': holders_media}

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                'copy with the label of a kept copy: placed.mkv; '
                'kept copy kept.mkv',
            )

        with t.subTest('raises ValueError for a name with a sub-episode'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            episodes.reset_mock()
            episodes.return_value = ('', [(1, 1, 3)])
            show = Mock(spec=['path'])
            show.path.return_value = 'shows/x/x.s01e01.3d.mkv'
            t.library._shows = {'x': show}
            t.library._subtitles = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            t.library._placements = {
                'e.mkv': placement('episode', season=1, episode=1),
            }
            t.library._rules = {
                'e.mkv': rule(match=re.compile('^e'), show='x'),
            }
            t.library._reused_labels = frozenset()

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                'episode name that Kodi reads as a sub-episode in the rule '
                "'^e': x.s01e01.3d.mkv",
            )
            episodes.assert_called_once_with('shows/x/x.s01e01.3d.mkv')

        with t.subTest('passes the lead and the 3D part to the show'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            is_3d_label.reset_mock()
            episodes.return_value = ('', [(1, 1, 0)])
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
            is_3d_label.return_value = True

            ret = t.library._targets

            t.assertEqual(
                ret, {'e.mkv': 'shows/x/x.s01e01.ja.pilot.3d.hsbs.mkv'}
            )
            show.path.assert_called_once_with(titled, 'ja', '3d.hsbs')
            is_3d_label.assert_called_once_with('.ja.3d.hsbs')

        with t.subTest('raises ValueError for a name with the rule label'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            is_3d_label.reset_mock()
            show = Mock(spec=['path'])
            show.path.return_value = 'shows/x/x.s01e01.en.pilot.en.mkv'
            t.library._shows = {'x': show}
            t.library._subtitles = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            named = placement(
                'episode', season=1, episode=1, title_holds_label=True
            )
            t.library._placements = {'S/X.S01E01.En.Pilot.mkv': named}
            t.library._rules = {
                'S/X.S01E01.En.Pilot.mkv': rule(show='x', label='en'),
            }
            t.library._reused_labels = frozenset()
            is_3d_label.return_value = False

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                'episode name that holds the label of its rule: '
                'S/X.S01E01.En.Pilot.mkv: set the key title in the rule',
            )
            is_3d_label.assert_called_once_with('.en')

        with t.subTest('raises ValueError for a title with an episode code'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            is_3d_label.reset_mock()
            show = Mock(spec=['path'])
            show.path.return_value = 'shows/x/x.s01e01.e03.pilot.mkv'
            t.library._shows = {'x': show}
            t.library._subtitles = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            named = placement(
                'episode', season=1, episode=1, title_holds_code=True
            )
            t.library._placements = {'S/X.S01E01E03.Pilot.mkv': named}
            t.library._rules = {'S/X.S01E01E03.Pilot.mkv': rule(show='x')}
            t.library._reused_labels = frozenset()
            is_3d_label.return_value = False

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                'episode title that holds an episode code: '
                'S/X.S01E01E03.Pilot.mkv: set the key title in the rule',
            )

        with t.subTest('raises the label stop first for a name with both'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            is_3d_label.reset_mock()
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
            is_3d_label.return_value = False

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
            is_3d_label.reset_mock()
            episodes.return_value = ('', [(1, 1, 0)])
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
            is_3d_label.return_value = False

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
            episodes.return_value = ('', [(1, 1, 0)])
            show = Mock(spec=['path'])
            show.path.return_value = 'shows/x/x.s01e01.ja.3d.hsbs.mkv'
            t.library._shows = {'x': show}
            t.library._subtitles = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            untitled = placement('episode', season=1, episode=1, title='')
            t.library._placements = {'e.mkv': untitled}
            t.library._rules = {'e.mkv': rule(show='x', label='ja.3d.hsbs')}
            t.library._reused_labels = frozenset()

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                '3D copy of an episode without a title: e.mkv',
            )

        with t.subTest('raises ValueError for a 3D part in a title'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            is_3d_label.reset_mock()
            episodes.return_value = ('', [(1, 1, 0)])
            show = Mock(spec=['path'])
            show.path.return_value = 'shows/x/x.s01e01.ja.3d.hsbs.mkv'
            t.library._shows = {'x': show}
            t.library._subtitles = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            titled = placement(
                'episode', season=1, episode=1, title='hsbs.3d.pilot'
            )
            t.library._placements = {'e.mkv': titled}
            t.library._rules = {'e.mkv': rule(show='x', label='3d.hsbs')}
            t.library._reused_labels = frozenset()
            is_3d_label.return_value = True

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                '3D copy of an episode with a 3D part in its title: e.mkv: '
                'set the key title in the rule',
            )
            is_3d_label.assert_called_once_with('.3d.hsbs')

        with t.subTest('raises ValueError for the old order and a 3D title'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            is_3d_label.reset_mock()
            episodes.return_value = ('', [(1, 1, 0)])
            show = Mock(spec=['path'])
            show.path.return_value = 'shows/x/x.s01e01.hsbs.3d.pilot.mkv'
            t.library._shows = {'x': show}
            t.library._subtitles = {}
            t.library._nfo_targets = {}
            t.library._thumb_targets = {}
            titled = placement(
                'episode', season=1, episode=1, title='hsbs.3d.pilot'
            )
            t.library._placements = {'e.mkv': titled}
            t.library._rules = {'e.mkv': rule(show='x', label='hsbs.3d')}
            t.library._reused_labels = frozenset()
            is_3d_label.return_value = True

            with t.assertRaises(ValueError) as caught:
                t.library._targets

            t.assertEqual(
                str(caught.exception),
                '3D copy of an episode with a 3D part in its title: e.mkv: '
                'set the key title in the rule',
            )
            is_3d_label.assert_called_once_with('.hsbs.3d')

        with t.subTest('places a 3D episode with 3d in its title'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            is_3d_label.reset_mock()
            episodes.return_value = ('', [(1, 1, 0)])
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
            is_3d_label.return_value = True

            ret = t.library._targets

            t.assertEqual(ret, {'e.mkv': new})
            show.path.assert_called_once_with(titled, '', '3d.hsbs')
            is_3d_label.assert_called_once_with('.3d.hsbs')

        with t.subTest('places a 2D episode with 3d in its title'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            is_3d_label.reset_mock()
            episodes.return_value = ('', [(1, 1, 0)])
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
            is_3d_label.return_value = False

            ret = t.library._targets

            t.assertEqual(ret, {'e.mkv': 'shows/x/x.s01e01.ja.3d.pilot.mkv'})
            show.path.assert_called_once_with(titled, 'ja', '')
            is_3d_label.assert_called_once_with('.ja')

        with t.subTest('places an extra with a sub-episode name'):
            t.library.__dict__.pop('_targets', None)
            t.library.__dict__.pop('_video_targets', None)
            episodes.reset_mock()
            episodes.return_value = ('', [(1, 1, 3)])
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
    def test__target(
        t, extra_path: Mock, kept_target: Mock, film_class: Mock
    ) -> None:
        t.library._rules = {
            'x/c.mkv': rule(collection='coll', extra=True),
            'shows/x/s01/x.kept.mkv': rule(action='keep'),
            'x/f1.mkv': rule(movie='f1'),
        }
        t.library._mislabelled_copies = frozenset()
        t.library._reused_labels = frozenset()
        t.library._unlabelled_copies = frozenset()

        with t.subTest('places an extra of a collection'):
            extra_path.return_value = 'movies/coll/extras/coll.c.mkv'
            extra = placement('extra')

            ret = t.library._target('x/c.mkv', extra)

            t.assertEqual(ret, 'movies/coll/extras/coll.c.mkv')
            t.assertEqual(extra_path.mock_calls, [call('movies/coll', extra)])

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
            film = t.library._rules['x/f1.mkv']
            film_class.return_value.path.return_value = 'film path'

            ret = t.library._target('x/f1.mkv', placement('movie'))

            t.assertEqual(ret, 'film path')
            t.assertEqual(
                film_class.mock_calls, [call(film), call().path('mkv')]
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

    def test__provisional_labels(t) -> None:
        t.library._open_copies = {
            'c.mkv': 'copies-x.s01e01',
            'b.mkv': 'copies-x.s01e01',
            'a.mkv': 'copies-x.s01e01',
            'd.mkv': 'copies-x.s01e02',
        }
        t.library._rules = {
            'a.mkv': rule(show='x'),
            'b.mkv': rule(show='x', label='ja'),
            'c.mkv': rule(show='x'),
            'd.mkv': rule(show='x'),
        }

        ret = t.library._provisional_labels

        t.assertEqual(
            ret, {'a.mkv': 'copy1', 'c.mkv': 'copy2', 'd.mkv': 'copy1'}
        )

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
        t.library._nfo_videos = {
            'f/f.nfo': 'f/f.mkv',
            'h/f.hd.nfo': 'h/f.mkv',
            'late/k.nfo': 'movies/x/010.0.k/k.mkv',
        }
        t.library._video_targets = {
            'f/f.mkv': 'movies/x/010.0.f/f.mkv',
            'h/f.mkv': 'movies/x/010.0.f/f.hd.mkv',
            'movies/x/010.0.k/k.mkv': 'movies/x/010.0.k/k.mkv',
        }

        ret = t.library._nfo_targets

        t.assertEqual(
            ret,
            {
                'f/f.nfo': 'movies/x/010.0.f/f.nfo',
                'h/f.hd.nfo': 'movies/x/010.0.f/f.hd.nfo',
                'late/k.nfo': 'movies/x/010.0.k/k.nfo',
            },
        )

    def test__thumb_targets(t) -> None:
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

        with t.subTest('stops an image at its new path, case ignored'):
            t.library.__dict__.pop('_thumb_targets', None)
            t.library._thumb_videos = {
                'm/f.jpg': 'm/f.mkv',
                'm/f.Art.jpg': 'm/f.mkv',
                'm/f-thumb.jpg': 'm/f.mkv',
            }
            t.library._video_targets = {'m/f.mkv': 'm/f.mkv'}
            t.library._placements = {
                'm/f.jpg': placement('image', extension='jpg', image_tail=''),
                'm/f.Art.jpg': placement(
                    'image', extension='jpg', image_tail='.art'
                ),
                'm/f-thumb.jpg': placement(
                    'thumb', extension='jpg', image_tail='-thumb'
                ),
            }

            with t.assertRaises(ValueError) as caught:
                t.library._thumb_targets

            t.assertEqual(
                str(caught.exception),
                'unplanned files: m/f.jpg, m/f.Art.jpg; give each an action '
                'rule above each rule that fits it',
            )

    @patch.object(Library, '_rule_video', autospec=True)
    def test__thumb_videos(t, rule_video: Mock) -> None:
        t.library._videos_by_stem = {
            's/a': ['s/a.mkv'],
            's/b': ['s/b.mp4'],
            's/e': ['s/e.mkv', 's/e.mp4'],
        }
        t.library._listed_videos = frozenset({'s/a', 's/b', 's/c', 's/e'})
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
                's/c.jpg': placement('image', image_owner='s/c'),
            }

            with t.assertRaises(ValueError) as caught:
                t.library._thumb_videos

            t.assertEqual(
                str(caught.exception),
                'image without a video: s/c.jpg; '
                'give it an action rule above each rule that fits it',
            )

        with t.subTest('raises ValueError for an image of two videos'):
            t.library.__dict__.pop('_thumb_videos', None)
            t.library._placements = {
                's/e.jpg': placement('image', image_owner='s/e'),
            }

            with t.assertRaises(ValueError) as caught:
                t.library._thumb_videos

            t.assertEqual(
                str(caught.exception),
                'cannot choose a copy for the image: s/e.jpg; '
                's/e.mkv, s/e.mp4',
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
                's/e.mkv, s/e.mp4',
            )

        with t.subTest('takes the kept video of a late thumb'):
            t.library.__dict__.pop('_thumb_videos', None)
            t.library._placements = {
                'late/d-thumb.jpg': placement('thumb', image_owner='late/d'),
            }

            ret = t.library._thumb_videos

            t.assertEqual(ret, {'late/d-thumb.jpg': 'shows/x/x.s01e01.mkv'})
            rule_video.assert_called_once_with(t.library, 'late/d-thumb.jpg')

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
        for owner, expected in (
            ('s/a', ['s/a.mkv']),
            ('s/b', []),
            ('s/e', ['s/e.mkv', 's/e.mp4']),
            ('late/c', ['shows/x/x.s01e01.mkv']),
        ):
            with t.subTest(owner=owner):
                ret = t.library._episode_videos(owner, f'{owner}.nfo')

                t.assertEqual(ret, expected)

        with t.subTest('a late file of an episode without a kept video'):
            rule_video.return_value = ''

            ret = t.library._episode_videos('late/d', 'late/d.nfo')

            t.assertEqual(ret, [])

        t.assertEqual(
            rule_video.mock_calls,
            [call(t.library, 'late/c.nfo'), call(t.library, 'late/d.nfo')],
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

        ret = t.library._followed_videos

        t.assertEqual(
            ret, {'s/a.en.srt': 's/a.mkv', 's/a-thumb.jpg': 's/a.mkv'}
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
                t.library._open_copies = copies
                t.streams.row.return_value = stream

                ret = t.library._cases_of

                t.assertEqual(
                    ret, {'v.mkv': expected, 'v-thumb.jpg': expected}
                )

        with t.subTest('a thumb of a video without a case has no case'):
            t.library.__dict__.pop('_cases_of', None)
            t.library._open_copies = {}
            t.streams.row.return_value = None

            ret = t.library._cases_of

            t.assertEqual(ret, {})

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
                t.library._open_copies = {}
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
            lambda: film, {'e/e.nfo': rule(show='x')}
        )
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
                        's/f.mkv': 'movies/x/010.0.f/f.mkv',
                        'movies/x/010.0.f/k.mkv': 'movies/x/010.0.f/k.mkv',
                    },
                }
            )

            with t.assertRaises(ValueError) as caught:
                t.library._nfo_video('s/Movie.nfo')

            t.assertEqual(
                str(caught.exception),
                'cannot choose a copy for the .nfo file: s/Movie.nfo; '
                'movies/x/010.0.f/k.mkv, s/f.mkv',
            )

        with t.subTest('raises ValueError for a film folder without a video'):
            t.library._film_media = film_media(
                {
                    'movies/x/020.0.g': {'s/g.mkv': 'movies/x/020.0.g/g.mkv'},
                }
            )

            with t.assertRaises(ValueError) as caught:
                t.library._nfo_video('s/Movie.nfo')

            t.assertEqual(
                str(caught.exception),
                '.nfo file without a video: s/Movie.nfo'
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
            episode_videos.assert_called_once_with(t.library, 'e/e', 'e/e.nfo')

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
                call('F/Film.2001.en.srt', sentinel.rule_f, 'Film.2001.1080p'),
                call('G/Subs/2_English.srt', sentinel.rule_g, 'Show.S01E01'),
            ],
        )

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
        t.library._open_copies = {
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

    def test__copy_cases(t) -> None:
        # A narrow copy comes before (f) and after (e) a wide copy of its
        # case. The kept copy j is wide, and its case stays narrow.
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
        }
        t.library._copies = {
            path: staged(
                path,
                show,
                codes,
                kept=path in {'j.mkv', 'k.mkv'},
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
            },
        )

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

    @patch(f'{SRC}.InfoTitle', autospec=True)
    def test__info_titles(t, info_title: Mock) -> None:
        t.library._info_folders = frozenset(('movies/g.2001', 'shows/x'))
        t.library._info_videos = {'movies/g.2001': [sentinel.video]}
        t.library._old_infos = {'shows/x': sentinel.old_info}
        t.library._folder_old_ids = {'shows/x': [1001]}
        info_title.return_value = sentinel.info_title

        ret = t.library._info_titles

        t.assertEqual(
            ret,
            {
                'movies/g.2001': sentinel.info_title,
                'shows/x': sentinel.info_title,
            },
        )
        t.assertCountEqual(
            info_title.mock_calls,
            [
                call(
                    'movies/g.2001',
                    [sentinel.video],
                    {'shows/x': sentinel.old_info},
                    [],
                ),
                call('shows/x', [], {'shows/x': sentinel.old_info}, [1001]),
            ],
        )

    @patch.object(Library, '_videos', new_callable=PropertyMock)
    def test__info_videos(t, videos: PropertyMock) -> None:
        videos.return_value = [
            'in/a.mkv',
            'in/b.mkv',
            'in/c.mkv',
            'shows/x/d.mkv',
            'in/e.mkv',
        ]
        t.library._rules = {
            'in/a.mkv': sentinel.rule_a,
            'in/b.mkv': None,
            'in/c.mkv': sentinel.rule_c,
            'shows/x/d.mkv': sentinel.rule_d,
            'in/e.mkv': sentinel.rule_e,
        }
        t.library._new_folders = [
            'movies/g.2001',
            'movies/g.2001',
            '',
            'shows/x',
            'movies/g.2001',
        ]
        folders = {
            'in/a.mkv': 'in',
            'in/e.mkv': 'in',
            'shows/x/d.mkv': 'shows/x',
        }
        t.library._tree = Mock(spec=['place'])
        t.library._tree.place.side_effect = lambda path: Mock(
            spec=['folder'], folder=folders[path]
        )

        ret = t.library._info_videos

        t.assertEqual(
            ret,
            {
                'movies/g.2001': [
                    library.InfoVideo('in/a.mkv', sentinel.rule_a, 'in'),
                    library.InfoVideo('in/e.mkv', sentinel.rule_e, 'in'),
                ],
                'shows/x': [
                    library.InfoVideo(
                        'shows/x/d.mkv', sentinel.rule_d, 'shows/x'
                    ),
                ],
            },
        )

    def test__folder_old_ids(t) -> None:
        t.library._id_folders = {
            'shows/y': {'shows/y', 'shows/z'},
            'shows/x': {'shows/x', 'shows/z'},
        }
        t.library._old_infos = {
            'shows/x': Mock(spec=['tmdb'], tmdb=1001),
            'shows/y': Mock(spec=['tmdb'], tmdb=1002),
        }

        ret = t.library._folder_old_ids

        t.assertEqual(
            ret,
            {'shows/x': [1001], 'shows/y': [1002], 'shows/z': [1001, 1002]},
        )

    def test__info_shows(t) -> None:
        with t.subTest('gives the show of each folder'):
            t.library._info_titles = {
                'shows/y': Mock(spec=['show'], show='y'),
                'shows/x': Mock(spec=['show'], show='x'),
            }

            ret = t.library._info_shows

            t.assertEqual(ret, {'shows/x': 'x', 'shows/y': 'y'})

        with t.subTest('raises the stop of the first folder by name'):
            t.library.__dict__.pop('_info_shows', None)
            titles = {
                folder: Mock(spec=['show'])
                for folder in ('shows/x', 'movies/m.2001')
            }
            for folder, title in titles.items():
                type(title).show = PropertyMock(side_effect=ValueError(folder))
            t.library._info_titles = titles

            with t.assertRaises(ValueError) as caught:
                t.library._info_shows

            t.assertEqual(str(caught.exception), 'movies/m.2001')

    @patch.object(Library, '_fails_crc32', autospec=True, return_value=False)
    @patch.object(Library, '_dropped_videos', autospec=True, return_value=[])
    @patch.object(Library, '_kept_crc32', new_callable=PropertyMock)
    @patch.object(Library, '_info_shows', new_callable=PropertyMock)
    @patch(f'{SRC}.InfoFile', autospec=True)
    def test__new_infos(
        t,
        info_file_class: Mock,
        info_shows: PropertyMock,
        kept_crc32: PropertyMock,
        dropped_videos: Mock,
        fails_crc32: Mock,
    ) -> None:
        info_file = info_file_class.return_value
        t.library._leaving_entry_files = []
        t.library._new_namesakes = []
        t.library._placements = {
            'e.mkv': placement(
                'episode', season=1, episode=2, episode_count=2, crc32=''
            ),
            'm.mkv': placement('movie', crc32='0000ABCD'),
            'x.mkv': placement('extra', crc32=''),
        }
        t.library._rules = {
            'e.mkv': rule(show='x'),
            'm.mkv': rule(movie='m.2001', show='x'),
            'x.mkv': rule(show='x', extra=True),
        }
        show = Mock(spec=['width'])
        show.width.return_value = 3
        t.library._shows = {'x': show}
        t.library._targets = {
            'e.mkv': 'shows/x/x.s01e02e03.mkv',
            'm.mkv': 'movies/m.2001/m.2001.mkv',
            'x.mkv': 'shows/x/extras/x.clip.mkv',
        }
        t.library._attributes = {
            'e.mkv': sentinel.e, 'm.mkv': sentinel.m, 'x.mkv': sentinel.x,
        }  # fmt: skip
        t.library._kept_entries = {'shows/x': sentinel.kept}
        t.library._carried_entries = {'shows/x': sentinel.kept}
        t.library._carried = {}
        t.library._left_without_entry = frozenset()
        t.library._kept_videos = {}
        kept_crc32.return_value = {'shows/x': sentinel.kept_crc32}
        t.library._kept_dates = {'shows/x': {'k.mkv': '1999-01-01'}}
        t.library._kept_files = {'shows/x': sentinel.kept_files}
        t.library._copy_cases = {}
        t.library._unkeyed = frozenset()
        t.library._moved = frozenset()
        t.crc32.results = {'m.mkv': 'ok'}
        info_shows.return_value = defaultdict(str, {'movies/m.2001': 'x'})
        t.library._info_titles = defaultdict(
            lambda: Mock(
                spec=['collection', 'order', 'tmdb'],
                collection='',
                order='',
                tmdb=None,
            )
        )
        t.library._info_titles['shows/x'].tmdb = 1001
        t.library._id_folders = {}
        t.library._old_video_infos = {}

        with t.subTest('writes the info file of each folder'):
            ret = t.library._new_infos

            t.assertEqual(
                ret,
                {
                    'movies/m.2001/INFO.yaml': info_file,
                    'shows/x/INFO.yaml': info_file,
                },
            )
            t.assertEqual(
                info_file_class.mock_calls,
                [
                    call(
                        [
                            library.InfoItem(
                                'm.2001.mkv',
                                None,
                                sentinel.m,
                                '0000ABCD',
                                True,
                            )
                        ],
                        library_folder='movies/m.2001',
                        show='x',
                        verified_on='2001-02-03',
                        kept_entries={},
                        kept_crc32={},
                        kept_verified_on={},
                        kept_files=[],
                        collection='',
                        order='',
                        tmdb=None,
                    ),
                    call(
                        [
                            library.InfoItem(
                                'x.clip.mkv',
                                None,
                                sentinel.x,
                                '',
                                False,
                                'extras',
                            ),
                            library.InfoItem(
                                'x.s01e02e03.mkv',
                                (1, 2),
                                sentinel.e,
                                '',
                                False,
                                count=2,
                                width=3,
                            ),
                        ],
                        library_folder='shows/x',
                        show='',
                        verified_on='2001-02-03',
                        kept_entries=sentinel.kept,
                        kept_crc32=sentinel.kept_crc32,
                        kept_verified_on={'k.mkv': '1999-01-01'},
                        kept_files=sentinel.kept_files,
                        collection='',
                        order='',
                        tmdb=1001,
                    ),
                ],
            )
            show.width.assert_called_once_with('shows/x')

        with t.subTest('builds the files once for two reads'):
            info_file_class.reset_mock()
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            t.library.__dict__.pop('_new_infos', None)

            first = t.library._new_infos
            ret = t.library._new_infos

            t.assertIs(ret, first)
            t.assertEqual(info_file_class.call_count, 2)

        with t.subTest('raises the title stops before the kept values'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            t.library.__dict__.pop('_new_infos', None)
            info_shows.side_effect = ValueError('x')
            kept_crc32.side_effect = ValueError('kept crc32')

            with t.assertRaises(ValueError) as caught:
                t.library._new_infos

            t.assertEqual(str(caught.exception), 'x')

        with t.subTest('keeps both files of a shared target in order'):
            info_file_class.reset_mock()
            info_shows.reset_mock(side_effect=True)
            kept_crc32.reset_mock(side_effect=True)
            t.library.__dict__.pop('_new_infos', None)
            t.library._placements = {
                'a.mkv': placement('movie', crc32=''),
                'b.mkv': placement('movie', crc32=''),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'a.mkv': rule(movie='m.2001'),
                'b.mkv': rule(movie='m.2001'),
            }
            t.library._targets = {
                'a.mkv': 'movies/m.2001/m.2001.mkv',
                'b.mkv': 'movies/m.2001/m.2001.mkv',
            }
            t.library._attributes = {
                'a.mkv': {'video': 'B'},
                'b.mkv': {'video': 'A'},
            }
            t.library._kept_entries = {}

            ret = t.library._new_infos

            t.assertEqual(ret, {'movies/m.2001/INFO.yaml': info_file})
            items = info_file_class.call_args.args[0]
            t.assertEqual(
                [item.attributes for item in items],
                [{'video': 'B'}, {'video': 'A'}],
            )

        with t.subTest('raises ValueError for kept entries without a file'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            t.library.__dict__.pop('_new_infos', None)
            t.library._kept_entries = {'shows/y': {'a.mkv': 'a', 'b.mkv': 'b'}}
            t.library._carried_entries = {'shows/y': {'b.mkv': 'b'}}
            t.library._kept_videos = {}

            with t.assertRaises(ValueError) as caught:
                t.library._new_infos

            t.assertEqual(
                str(caught.exception),
                'kept entries without a new file: shows/y/INFO.yaml'
                '; no new INFO.yaml there',
            )

        with t.subTest('writes no file for kept entries that all leave'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            t.library.__dict__.pop('_new_infos', None)
            t.library._carried_entries = {'shows/y': {}}

            ret = t.library._new_infos

            t.assertEqual(ret, {'movies/m.2001/INFO.yaml': info_file})

        with t.subTest('raises ValueError for kept values without a file'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            t.library.__dict__.pop('_new_infos', None)
            t.library._carried_entries = {'shows/y': {}}
            kept_crc32.return_value = {'shows/y': {'u.mkv': '0000000A'}}

            with t.assertRaises(ValueError) as caught:
                t.library._new_infos

            t.assertEqual(
                str(caught.exception),
                'kept entries without a new file: shows/y/INFO.yaml'
                '; no new INFO.yaml there',
            )

        with t.subTest('writes a file for a kept video whose entries leave'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            info_file_class.reset_mock()
            t.library.__dict__.pop('_new_infos', None)
            t.library._kept_videos = {'shows/y': ['shows/y/b.mkv']}
            t.library._kept_files = {'shows/y': sentinel.files}
            kept_crc32.return_value = {'shows/y': sentinel.crc32}
            t.library._kept_dates = {'shows/y': sentinel.date}

            ret = t.library._new_infos

            t.assertEqual(
                ret,
                {
                    'movies/m.2001/INFO.yaml': info_file,
                    'shows/y/INFO.yaml': info_file,
                },
            )

        with t.subTest('writes a file for the entries of a kept video'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            info_file_class.reset_mock()
            t.library.__dict__.pop('_new_infos', None)
            t.library._carried_entries = {'shows/y': {'b.mkv': 'b'}}
            t.library._kept_videos = {'shows/y': ['shows/y/b.mkv']}
            t.library._kept_files = {'shows/y': sentinel.files}
            kept_crc32.return_value = {'shows/y': sentinel.crc32}
            t.library._kept_dates = {'shows/y': sentinel.date}

            ret = t.library._new_infos

            t.assertEqual(
                ret,
                {
                    'movies/m.2001/INFO.yaml': info_file,
                    'shows/y/INFO.yaml': info_file,
                },
            )
            info_file_class.assert_called_with(
                [],
                library_folder='shows/y',
                show='',
                verified_on='2001-02-03',
                kept_entries={'b.mkv': 'b'},
                kept_crc32=sentinel.crc32,
                kept_verified_on=sentinel.date,
                kept_files=sentinel.files,
                collection='',
                order='',
                tmdb=None,
            )

        with t.subTest('writes a file for a kept video that a video leaves'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            t.library.__dict__.pop('_new_infos', None)
            t.library._carried_entries = t.library._kept_entries
            t.library._left_without_entry = frozenset({'shows/y'})

            ret = t.library._new_infos

            t.assertEqual(
                ret,
                {
                    'movies/m.2001/INFO.yaml': info_file,
                    'shows/y/INFO.yaml': info_file,
                },
            )

        with t.subTest('raises ValueError when a kept video loses no entry'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            t.library.__dict__.pop('_new_infos', None)
            t.library._carried_entries = t.library._kept_entries
            t.library._left_without_entry = frozenset()

            with t.assertRaises(ValueError) as caught:
                t.library._new_infos

            t.assertEqual(
                str(caught.exception),
                'kept entries without a new file: shows/y/INFO.yaml'
                '; no new INFO.yaml there',
            )

        with t.subTest('leaves out a video outside the Kodi libraries'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            t.library.__dict__.pop('_new_infos', None)
            t.library._placements = {'o.mp4': placement('other')}
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'o.mp4': rule(other='other/pack')}
            t.library._targets = {'o.mp4': 'other/pack/o.mp4'}
            t.library._attributes = {'o.mp4': sentinel.o}
            t.library._kept_entries = {}

            ret = t.library._new_infos

            t.assertEqual(ret, {})

        with t.subTest('computes no item for a video with a carried entry'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            info_file_class.reset_mock()
            t.library.__dict__.pop('_new_infos', None)
            t.library._placements = {'m.mkv': placement('movie', crc32='')}
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'m.mkv': rule(movie='m.2001', show='x')}
            t.library._targets = {'m.mkv': 'movies/m.2001/m.2001.en.mkv'}
            t.library._carried = {'m.mkv': 'm.2001.en.mkv'}
            t.library._kept_entries = {'movies/m.2001': sentinel.kept}
            t.library._carried_entries = {'movies/m.2001': sentinel.carried}

            ret = t.library._new_infos

            t.assertEqual(ret, {'movies/m.2001/INFO.yaml': info_file})
            info_file_class.assert_called_once_with(
                [],
                library_folder='movies/m.2001',
                show='x',
                verified_on='2001-02-03',
                kept_entries=sentinel.carried,
                kept_crc32={},
                kept_verified_on={},
                kept_files=[],
                collection='',
                order='',
                tmdb=None,
            )

        with t.subTest('marks the item of a copy'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            t.library.__dict__.pop('_new_infos', None)
            t.library._placements = {
                'c.mkv': placement(
                    'episode', season=1, episode=1, episode_count=1, crc32=''
                ),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'c.mkv': rule(show='x')}
            t.library._targets = {'c.mkv': 'shows/x/x.s01e01.copy1.mkv'}
            t.library._attributes = {'c.mkv': sentinel.c}
            t.library._kept_entries = {}
            t.library._copy_cases = {'c.mkv': 'copies-x.s01e01'}

            ret = t.library._new_infos

            t.assertEqual(ret, {'shows/x/INFO.yaml': info_file})
            items = info_file_class.call_args.args[0]
            t.assertEqual(
                items,
                [
                    library.InfoItem(
                        'x.s01e01.copy1.mkv',
                        (1, 1),
                        sentinel.c,
                        '',
                        False,
                        count=1,
                        copy=True,
                        width=3,
                    )
                ],
            )

        with t.subTest('marks the item of an episode in a film folder'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            t.library.__dict__.pop('_new_infos', None)
            t.library._placements = {
                'f.mkv': placement(
                    'episode',
                    season=0,
                    episode=900,
                    episode_count=1,
                    crc32='',
                    film_folder='s01.film.one',
                ),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'f.mkv': rule(show='x')}
            t.library._targets = {
                'f.mkv': 'shows/x/s01.film.one/x.s00e900.mkv'
            }
            t.library._attributes = {'f.mkv': sentinel.f}
            t.library._kept_entries = {}
            t.library._copy_cases = {}

            ret = t.library._new_infos

            t.assertEqual(ret, {'shows/x/INFO.yaml': info_file})
            items = info_file_class.call_args.args[0]
            t.assertEqual(
                items,
                [
                    library.InfoItem(
                        'x.s00e900.mkv',
                        (0, 900),
                        sentinel.f,
                        '',
                        False,
                        's01.film.one',
                        count=1,
                        in_film_folder=True,
                        width=3,
                    )
                ],
            )

        with t.subTest('marks the item of a video in its folder under no key'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            t.library.__dict__.pop('_new_infos', None)
            t.library._placements = {
                'shows/x/c.mkv': placement(
                    'episode', season=1, episode=1, episode_count=1, crc32=''
                ),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'shows/x/c.mkv': rule(show='x')}
            t.library._targets = {'shows/x/c.mkv': 'shows/x/x.s01e01.en.mkv'}
            t.library._attributes = {'shows/x/c.mkv': sentinel.c}
            t.library._copy_cases = {'shows/x/c.mkv': 'copies-x.s01e01'}
            t.library._unkeyed = frozenset({'shows/x/c.mkv'})

            ret = t.library._new_infos

            t.assertEqual(ret, {'shows/x/INFO.yaml': info_file})
            items = info_file_class.call_args.args[0]
            t.assertEqual(
                items,
                [
                    library.InfoItem(
                        'x.s01e01.en.mkv',
                        (1, 1),
                        sentinel.c,
                        '',
                        False,
                        count=1,
                        copy=True,
                        unkeyed=True,
                        width=3,
                    )
                ],
            )

        with t.subTest('marks the item of a video that the plan moves'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            info_file_class.reset_mock()
            t.library.__dict__.pop('_new_infos', None)
            t.library._placements = {
                'shows/x/r.mkv': placement(
                    'episode', season=1, episode=2, episode_count=1, crc32=''
                ),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'shows/x/r.mkv': rule(show='x')}
            t.library._targets = {'shows/x/r.mkv': 'shows/x/x.s01e02.mkv'}
            t.library._attributes = {'shows/x/r.mkv': sentinel.r}
            t.library._copy_cases = {}
            t.library._unkeyed = frozenset()
            t.library._moved = frozenset({'shows/x/r.mkv'})

            ret = t.library._new_infos

            t.assertEqual(ret, {'shows/x/INFO.yaml': info_file})
            items = info_file_class.call_args.args[0]
            t.assertEqual(
                items,
                [
                    library.InfoItem(
                        'x.s01e02.mkv',
                        (1, 2),
                        sentinel.r,
                        '',
                        False,
                        count=1,
                        moved=True,
                        width=3,
                    )
                ],
            )

        with t.subTest('writes the INFO.yaml of a film in a collection'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            t.catalog.collections = dict.fromkeys(['saga'])
            t.library.__dict__.pop('_tree', None)
            info_file_class.reset_mock()
            t.library.__dict__.pop('_new_infos', None)
            t.library._placements = {'c.mkv': placement('movie', crc32='')}
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'c.mkv': rule(movie='m.2001', collection='saga', order='020.0')
            }
            t.library._targets = {
                'c.mkv': 'movies/saga/020.0.m.2001/m.2001.mkv'
            }
            title = t.library._info_titles['movies/saga/020.0.m.2001']
            title.collection = 'saga'
            title.order = '020.0'
            t.library._attributes = {'c.mkv': sentinel.c}
            t.library._kept_entries = {}
            t.library._copy_cases = {}
            t.library._unkeyed = frozenset()

            ret = t.library._new_infos

            t.assertEqual(
                ret, {'movies/saga/020.0.m.2001/INFO.yaml': info_file}
            )
            info_file_class.assert_called_once_with(
                [library.InfoItem('m.2001.mkv', None, sentinel.c, '', False)],
                library_folder='movies/saga/020.0.m.2001',
                show='',
                verified_on='2001-02-03',
                kept_entries={},
                kept_crc32={},
                kept_verified_on={},
                kept_files=[],
                collection='saga',
                order='020.0',
                tmdb=None,
            )

        with t.subTest('raises ValueError for kept videos that lose entries'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            t.library._moved = frozenset()
            t.library.__dict__.pop('_new_infos', None)
            t.library._placements = {
                'e.mkv': placement(
                    'episode', season=1, episode=1, episode_count=1, crc32=''
                ),
                'm.mkv': placement('movie', crc32=''),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'e.mkv': rule(show='x'),
                'm.mkv': rule(movie='m.2001'),
            }
            t.library._targets = {
                'e.mkv': 'shows/x/x.s01e01.mkv',
                'm.mkv': 'movies/m.2001/m.2001.mkv',
            }
            t.library._attributes = {'e.mkv': sentinel.e, 'm.mkv': sentinel.m}
            t.library._carried = {}
            t.library._kept_entries = {}
            t.library._copy_cases = {}
            t.library._unkeyed = frozenset()
            dropped_videos.reset_mock()
            dropped_videos.side_effect = lambda library, folder: {
                'movies/m.2001': ['movies/m.2001/m.mkv'],
                'shows/x': ['shows/x/b.mkv', 'shows/x/a\tb.mkv'],
            }[folder]  # fmt: skip

            with t.assertRaises(ValueError) as caught:
                t.library._new_infos

            t.assertEqual(
                str(caught.exception),
                'kept videos without kept entries: movies/m.2001/m.mkv, '
                'shows/x/a\\tb.mkv, shows/x/b.mkv'
                '; kept_entries leaves out an entry of each',
            )
            t.assertEqual(
                dropped_videos.mock_calls,
                [call(t.library, 'movies/m.2001'), call(t.library, 'shows/x')],
            )

        with t.subTest('raises ValueError for kept videos without a new file'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            t.library.__dict__.pop('_new_infos', None)
            t.library._kept_videos = {
                'shows/x': ['shows/x/x.mkv'],
                'shows/y': ['shows/y/y.mkv'],
                'shows/z': ['shows/z/a.mkv', 'shows/z/b.mkv'],
            }
            dropped_videos.reset_mock()
            dropped_videos.side_effect = lambda library, folder: {
                'movies/m.2001': [],
                'shows/x': [],
                'shows/y': [],
                'shows/z': ['shows/z/b\tc.mkv', 'shows/z/a.mkv'],
            }[folder]  # fmt: skip

            with t.assertRaises(ValueError) as caught:
                t.library._new_infos

            t.assertEqual(
                str(caught.exception),
                'kept videos that lose their entries: shows/z/a.mkv, '
                'shows/z/b\\tc.mkv; keep the old INFO.yaml',
            )
            t.assertEqual(
                dropped_videos.mock_calls,
                [
                    call(t.library, 'movies/m.2001'),
                    call(t.library, 'shows/x'),
                    call(t.library, 'shows/y'),
                    call(t.library, 'shows/z'),
                ],
            )

        with t.subTest('raises ValueError for kept entries of leaving files'):
            t.library.__dict__.pop('_new_infos', None)
            t.library._leaving_entry_files = [
                'shows/y/a\tb.mkv',
                'shows/y/b.mkv',
            ]

            with t.assertRaises(ValueError) as caught:
                t.library._new_infos

            t.assertEqual(
                str(caught.exception),
                'kept entries of files that leave their folder: '
                'shows/y/a\\tb.mkv, shows/y/b.mkv',
            )

        with t.subTest('raises ValueError for new videos of one name'):
            t.library.__dict__.pop('_new_infos', None)
            t.library._leaving_entry_files = []
            t.library._new_namesakes = [
                ('shows/y\tz/INFO.yaml', ['a\tb.mkv', 'b.mkv'])
            ]

            with t.assertRaises(ValueError) as caught:
                t.library._new_infos

            t.assertEqual(
                str(caught.exception),
                'files of one name in shows/y\\tz/INFO.yaml: a\\tb.mkv, b.mkv',
            )

        with t.subTest('raises ValueError on an old id without a new file'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            vars(t.library).pop('_new_infos', None)
            t.library._new_namesakes = []
            dropped_videos.return_value = []
            dropped_videos.side_effect = None
            t.library._id_folders = {'movies/o\tld': {'movies/o\tld'}}
            t.library._old_infos = {
                'movies/o\tld': Mock(spec=['tmdb'], tmdb=7)
            }

            with t.assertRaises(ValueError) as caught:
                t.library._new_infos

            t.assertEqual(
                str(caught.exception),
                'TMDb id 7 of movies/o\\tld/INFO.yaml reaches no new '
                'INFO.yaml; '
                'keep the old file',
            )

        with t.subTest('raises ValueError for kept entries of a new folder'):
            vars(t.library).pop('_new_infos', None)
            t.library._kept_entries = {'shows/y\tz': {'a.mkv': 'a'}}
            t.library._carried_entries = {'shows/y\tz': {'a.mkv': 'a'}}

            with t.assertRaises(ValueError) as caught:
                t.library._new_infos

            t.assertEqual(
                str(caught.exception),
                'kept entries without a new file: shows/y\\tz/INFO.yaml; '
                'no new INFO.yaml there',
            )

    def test__unkeyed(t) -> None:
        t.library._placements = {
            path: placement('episode')
            for path in (
                'shows/x/unkeyed.mkv', 'shows/x/keyed.mkv',
                'shows/x/moved.mkv', 'shows/y/no-info.mkv',
                'staging/staged.mkv',
            )
        }  # fmt: skip
        t.library._targets = {
            'shows/x/unkeyed.mkv': 'shows/x/x.s01e01.en.mkv',
            'shows/x/keyed.mkv': 'shows/x/x.s01e02.en.mkv',
            'shows/x/moved.mkv': 'shows/z/z.s01e01.mkv',
            'shows/y/no-info.mkv': 'shows/y/y.s01e01.mkv',
            'staging/staged.mkv': 'shows/x/x.s01e03.mkv',
        }
        t.library._kept_infos = {
            'shows/x': Mock(spec=['entries'], entries={'keyed.mkv': ''}),
        }

        ret = t.library._unkeyed

        t.assertEqual(ret, frozenset({'shows/x/unkeyed.mkv'}))

    @patch.object(Library, '_owns', autospec=True, return_value=True)
    def test__carried(t, owns: Mock) -> None:
        t.library._kept_entries = {
            'movies/m': {'m.mkv': sentinel.m},
            'shows/x': {'x.s01e01.mkv': sentinel.x},
        }
        t.library._reflowed = {}

        with t.subTest('returns the new path of the owner of a kept key'):
            t.library._renamed = {
                'movies/m/m.mkv': 'movies/saga/m.mkv',
                'shows/x/s01/x.s01e01.mkv': 'shows/x/x.s01e01.title.mkv',
            }

            ret = t.library._carried

            t.assertEqual(ret, t.library._renamed)

        with t.subTest('leaves out a video without a kept key'):
            t.library.__dict__.pop('_carried', None)
            t.library._renamed = {
                'movies/m/other.mkv': 'movies/m/other.en.mkv'
            }

            ret = t.library._carried

            t.assertEqual(ret, {})

        with t.subTest('leaves out a video of a folder without kept entries'):
            t.library.__dict__.pop('_carried', None)
            t.library._renamed = {
                'shows/y/y.s01e01.mkv': 'shows/y/y.s01e01.a.mkv'
            }

            ret = t.library._carried

            t.assertEqual(ret, {})

        with t.subTest('leaves out a video that does not own its kept key'):
            t.library.__dict__.pop('_carried', None)
            owns.reset_mock()
            owns.return_value = False
            t.library._renamed = {
                'shows/x/extras/x.s01e01.mkv': 'shows/y/y.s01e01.mkv'
            }

            ret = t.library._carried

            t.assertEqual(ret, {})
            owns.assert_called_once_with(
                t.library, 'shows/x/extras/x.s01e01.mkv'
            )

        with t.subTest('returns the new path of a kept video of a kept key'):
            t.library.__dict__.pop('_carried', None)
            owns.reset_mock()
            owns.return_value = True
            t.library._renamed = {}
            t.library._reflowed = {
                'shows/x/s01/x.s01e01.mkv': 'shows/x/s01/x.s01e001.mkv',
                'shows/x/s01/x.s01e01.en.srt': 'shows/x/s01/x.s01e001.en.srt',
            }

            ret = t.library._carried

            t.assertEqual(
                ret, {'shows/x/s01/x.s01e01.mkv': 'shows/x/s01/x.s01e001.mkv'}
            )

    @patch(f'{SRC}.key_owner', autospec=True)
    def test__owns(t, key_owner: Mock) -> None:
        t.library._placements = sentinel.placements
        for name, owner, expected in (
            ('returns True for the owner of its file name',
             'shows/x/s01/x.s01e01.mkv', True),
            ('returns False for a namesake of the owner',
             'shows/x/x.s01e01.mkv', False),
        ):  # fmt: skip
            with t.subTest(name):
                key_owner.reset_mock()
                key_owner.return_value = owner

                ret = t.library._owns('shows/x/s01/x.s01e01.mkv')

                t.assertIs(ret, expected)
                key_owner.assert_called_with(
                    sentinel.placements, 'shows/x', 'x.s01e01.mkv'
                )

    @patch(f'{SRC}.key_owner', autospec=True)
    def test__left_without_entry(t, key_owner: Mock) -> None:
        t.library._kept_entries = {'shows/x': {'x.s01e02.mkv': sentinel.x}}
        t.library._carried = {'shows/x/x.s01e02.mkv': 'shows/y/y.s01e02.mkv'}
        t.library._placements = sentinel.placements
        t.library._kept_paths = frozenset()
        key_owner.return_value = 'shows/x/x.s01e02.mkv'
        for name, path, expected in (
            ('returns the folder of a video that leaves its kept entry',
             'shows/x/extras/x.s01e02.mkv', frozenset({'shows/x'})),
            ('leaves out a video that carries its kept entry',
             'shows/x/x.s01e02.mkv', frozenset()),
            ('leaves out a video without a kept key',
             'shows/x/x.s01e03.mkv', frozenset()),
        ):  # fmt: skip
            with t.subTest(name):
                t.library.__dict__.pop('_left_without_entry', None)
                key_owner.reset_mock()
                t.library._renamed = {path: 'shows/y/y.s01e09.mkv'}

                ret = t.library._left_without_entry

                t.assertEqual(ret, expected)

        for name, kept, expected in (
            ('returns the folder of an ownerless key with a kept namesake',
             ['shows/x/featurettes/x.s01e02.mkv'], frozenset({'shows/x'})),
            ('leaves out an ownerless key without a kept namesake',
             ['shows/x/x.s01e01.mkv', 'shows/y/x.s01e02.mkv'], frozenset()),
        ):  # fmt: skip
            with t.subTest(name):
                t.library.__dict__.pop('_left_without_entry', None)
                key_owner.reset_mock()
                key_owner.return_value = ''
                t.library._renamed = {
                    'shows/x/extras/x.s01e02.mkv': 'shows/y/y.s01e09.mkv',
                }
                t.library._kept_paths = frozenset(kept)

                ret = t.library._left_without_entry

                t.assertEqual(ret, expected)
                key_owner.assert_called_once_with(
                    sentinel.placements, 'shows/x', 'x.s01e02.mkv'
                )

    @patch.object(Library, '_owns', autospec=True, return_value=False)
    def test__leaving_entry_files(t, owns: Mock) -> None:
        t.library._kept_entries = {'shows/x': {'x.s01e02.mkv': sentinel.x}}

        with t.subTest('returns a file with a kept key that leaves'):
            t.library._targets = {
                'shows/x/s01/x.s01e02.mkv': '',
                'shows/x/x.s01e02.mkv': '_removed/shows/x/x.s01e02.mkv',
                'shows/x/x.s01e03.mkv': '',
                'shows/y/x.s01e02.mkv': '',
            }

            ret = t.library._leaving_entry_files

            t.assertEqual(
                ret, ['shows/x/s01/x.s01e02.mkv', 'shows/x/x.s01e02.mkv']
            )

        with t.subTest('leaves out a key that a staying owner holds'):
            t.library.__dict__.pop('_leaving_entry_files', None)
            t.library._targets = {
                'shows/x/extras/x.s01e02.mkv': '',
                'shows/x/x.s01e02.mkv': 'shows/x/x.s01e02.mkv',
            }

            ret = t.library._leaving_entry_files

            t.assertEqual(ret, [])

        with t.subTest('returns an owner that leaves while a namesake stays'):
            t.library.__dict__.pop('_leaving_entry_files', None)
            owns.reset_mock()
            owns.return_value = True
            t.library._targets = {
                'shows/x/extras/x.s01e02.mkv': 'shows/x/extras/x.s01e02.mkv',
                'shows/x/x.s01e02.mkv': '',
            }

            ret = t.library._leaving_entry_files

            t.assertEqual(ret, ['shows/x/x.s01e02.mkv'])
            owns.assert_called_once_with(t.library, 'shows/x/x.s01e02.mkv')

        with t.subTest('leaves out a file that moves to another folder'):
            t.library.__dict__.pop('_leaving_entry_files', None)
            t.library._targets = {
                'shows/x/x.s01e02.mkv': 'shows/z/z.s01e02.mkv'
            }

            ret = t.library._leaving_entry_files

            t.assertEqual(ret, [])

    def test__new_namesakes(t) -> None:
        t.library._placements = {
            'a.mkv': placement('episode'),
            'b.mkv': placement('extra'),
            'c.mkv': placement('extra'),
            'd.mkv': placement('extra'),
            'e.mkv': placement('episode'),
        }
        with t.subTest('returns the videos of one new name in one folder'):
            t.library._targets = {
                'a.mkv': 'shows/x/x.s01e01.mkv',
                'b.mkv': 'shows/x/extras/x.s01e01.mkv',
                'c.mkv': 'shows/x/extras/X.S01E01.mkv',
                'd.mkv': 'shows/y/extras/x.s01e01.mkv',
                'e.mkv': 'other/x.s01e01.mkv',
            }

            ret = t.library._new_namesakes

            t.assertEqual(ret, [('shows/x/INFO.yaml', ['a.mkv', 'b.mkv'])])

        with t.subTest('returns a carried video'):
            t.library.__dict__.pop('_new_namesakes', None)
            t.library._carried = {'a.mkv': 'shows/x/x.s01e01.mkv'}

            ret = t.library._new_namesakes

            t.assertEqual(ret, [('shows/x/INFO.yaml', ['a.mkv', 'b.mkv'])])

    def test__moved(t) -> None:
        with t.subTest('returns a video that the plan moves in its folder'):
            t.library._placements = {
                'movies/m/m.mkv': placement('movie'),
                'shows/x/old/x.s01e01.mkv': placement('episode'),
                'shows/x/x.s01e02.mkv': placement('episode'),
            }
            t.library._targets = {
                'movies/m/m.mkv': 'movies/m/m.en.mkv',
                'shows/x/old/x.s01e01.mkv': 'shows/x/x.s01e01.mkv',
                'shows/x/x.s01e02.mkv': 'shows/x/s01/x.s01e02.mkv',
            }

            ret = t.library._moved

            t.assertEqual(
                ret,
                frozenset(
                    {
                        'movies/m/m.mkv',
                        'shows/x/old/x.s01e01.mkv',
                        'shows/x/x.s01e02.mkv',
                    }
                ),
            )

        with t.subTest('leaves out a video that keeps its path'):
            t.library.__dict__.pop('_moved', None)
            t.library._placements = {'movies/m/same.mkv': placement('movie')}
            t.library.__dict__.pop('_videos', None)
            t.library._targets = {'movies/m/same.mkv': 'movies/m/same.mkv'}

            ret = t.library._moved

            t.assertEqual(ret, frozenset())

        with t.subTest('leaves out a video that leaves its library folder'):
            t.library.__dict__.pop('_moved', None)
            t.library._placements = {'movies/m/away.mkv': placement('movie')}
            t.library.__dict__.pop('_videos', None)
            t.library._targets = {'movies/m/away.mkv': 'movies/n/n.mkv'}

            ret = t.library._moved

            t.assertEqual(ret, frozenset())

        with t.subTest('leaves out a video outside the libraries'):
            t.library.__dict__.pop('_moved', None)
            t.library._placements = {'staging/clip.mkv': placement('other')}
            t.library.__dict__.pop('_videos', None)
            t.library._targets = {
                'staging/clip.mkv': 'other/pack/pack.clip.mkv'
            }

            ret = t.library._moved

            t.assertEqual(ret, frozenset())

        with t.subTest('leaves out a file that is not a video'):
            t.library.__dict__.pop('_moved', None)
            t.library._placements = {'movies/m/m.srt': subtitle('en')}
            t.library.__dict__.pop('_videos', None)
            t.library._targets = {'movies/m/m.srt': 'movies/m/m.en.srt'}

            ret = t.library._moved

            t.assertEqual(ret, frozenset())

        with t.subTest('returns a video that moves in a film folder'):
            t.catalog.collections = dict.fromkeys(['x'])
            t.library.__dict__.pop('_tree', None)
            t.library.__dict__.pop('_moved', None)
            t.library._placements = {
                'movies/x/010.0.f/f.mkv': placement('movie')
            }
            t.library.__dict__.pop('_videos', None)
            t.library._targets = {
                'movies/x/010.0.f/f.mkv': 'movies/x/010.0.f/f.en.mkv'
            }

            ret = t.library._moved

            t.assertEqual(ret, frozenset({'movies/x/010.0.f/f.mkv'}))

    def test__retargeted(t) -> None:
        t.library._renamed = {'shows/x/x.s01e9.mkv': 'shows/x/x.s01e009.mkv'}
        t.library._reflowed = {'shows/x/x.s01e8.mkv': 'shows/x/x.s01e008.mkv'}

        ret = t.library._retargeted

        t.assertEqual(
            list(ret.items()),
            [
                ('shows/x/x.s01e9.mkv', 'shows/x/x.s01e009.mkv'),
                ('shows/x/x.s01e8.mkv', 'shows/x/x.s01e008.mkv'),
            ],
        )

    def test__renamed(t) -> None:
        with t.subTest('returns the new path of a video in its folder'):
            t.library._placements = {
                'movies/m/m.mkv': placement('movie'),
                'shows/x/s01/x.s01e01.mkv': placement('episode'),
            }
            t.library._targets = {
                'movies/m/m.mkv': 'movies/m/m.en.mkv',
                'shows/x/s01/x.s01e01.mkv': 'shows/x/s01/x.s01e01.title.mkv',
            }
            t.library._moved = frozenset(t.library._targets)

            ret = t.library._renamed

            t.assertEqual(ret, t.library._targets)

        with t.subTest('leaves out a video that keeps its file name'):
            t.library.__dict__.pop('_renamed', None)
            t.library._placements = {
                'movies/m/same.mkv': placement('movie'),
                'shows/x/x.s01e02.mkv': placement('episode'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._targets = {
                'movies/m/same.mkv': 'movies/m/same.mkv',
                'shows/x/x.s01e02.mkv': 'shows/x/s01/x.s01e02.mkv',
            }
            t.library._moved = frozenset({'shows/x/x.s01e02.mkv'})

            ret = t.library._renamed

            t.assertEqual(ret, {})

        with t.subTest('returns the new path of a video in another folder'):
            t.library.__dict__.pop('_renamed', None)
            t.library._placements = {
                'movies/m/away.mkv': placement('movie'),
                'shows/x/x.s01e03.mkv': placement('episode'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._targets = {
                'movies/m/away.mkv': 'movies/n/away.mkv',
                'shows/x/x.s01e03.mkv': 'shows/y/y.s01e03.mkv',
            }
            t.library._moved = frozenset()

            ret = t.library._renamed

            t.assertEqual(ret, t.library._targets)

        with t.subTest('leaves out a video that leaves the library folders'):
            t.library.__dict__.pop('_renamed', None)
            t.library._placements = {
                'movies/m/gone.mkv': placement('movie'),
                'other/s.mkv': placement('other'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._targets = {
                'movies/m/gone.mkv': '_removed/movies/m/gone.mkv',
                'other/s.mkv': 'other/pack/s.mkv',
            }

            ret = t.library._renamed

            t.assertEqual(ret, {})

    def test__kept_entries(t) -> None:
        entries = {
            's02e01-s02e02': sentinel.kept, 's01e01-s01e02': sentinel.old,
        }  # fmt: skip
        t.library._kept_infos = {
            'shows/x': Mock(spec=['entries'], entries=entries),
        }

        with t.subTest('returns the kept entries of each folder'):
            t.library._rules = {
                'shows/x/INFO.yaml': rule(
                    action='remove', kept_entries=['s02e01-s02e02']
                ),
                'shows/x/x.s01e01.mkv': rule(action='remove'),
            }

            ret = t.library._kept_entries

            t.assertEqual(ret, {'shows/x': {'s02e01-s02e02': sentinel.kept}})

        with t.subTest('raises ValueError for a key that the file lacks'):
            t.library.__dict__.pop('_kept_entries', None)
            t.library._rules = {
                'shows/x/INFO.yaml': rule(
                    action='remove', kept_entries=['s03e01-s03e02']
                ),
            }

            with t.assertRaises(ValueError) as caught:
                t.library._kept_entries

            t.assertEqual(
                str(caught.exception),
                'no entry s03e01-s03e02 in shows/x/INFO.yaml',
            )

    @patch(f'{SRC}.InfoText', autospec=True)
    def test__kept_infos(t, info_text_class: Mock) -> None:
        t.library._rules = {
            'shows/x/INFO.yaml': rule(action='remove', kept_entries=['a']),
            'shows/x/x.s01e01.mkv': rule(action='remove'),
            'shows/y/INFO.yaml': None,
        }
        t.read_text.return_value = sentinel.text

        ret = t.library._kept_infos

        t.assertEqual(ret, {'shows/x': info_text_class.return_value})
        t.read_text.assert_called_once_with('shows/x/INFO.yaml', 1_048_576)
        info_text_class.assert_called_once_with(
            sentinel.text, 'shows/x/INFO.yaml'
        )

    @patch(f'{SRC}._has_entry', autospec=True)
    def test__dropped_videos(t, has_entry: Mock) -> None:
        # The double of _has_entry finds the name of an item among the keys,
        # and the key 'range' covers each item.
        has_entry.side_effect = lambda keys, item: (
            item.name in keys or 'range' in keys
        )
        t.library._kept_videos = {
            'shows/x': [
                'shows/x/lost.mkv', 'shows/x/kept.mkv', 'shows/x/bare.mkv',
            ],
        }  # fmt: skip
        t.library._kept_files = {
            'shows/x': [
                library.InfoItem(f'item of {path}', None, {}, '', False)
                for path in t.library._kept_videos['shows/x']
            ],
        }
        old_info = Mock(spec=['entries'])

        with t.subTest('returns the kept videos that no kept entry covers'):
            t.library._placements = {'shows/x/INFO.yaml': placement('remove')}
            old_info.entries = dict.fromkeys(
                ['item of shows/x/lost.mkv', 'item of shows/x/kept.mkv'], ''
            )
            t.library._old_infos = {'shows/x': old_info}
            t.library._kept_entries = {
                'shows/x': {'item of shows/x/kept.mkv': ''}
            }

            ret = t.library._dropped_videos('shows/x')

            t.assertEqual(ret, ['shows/x/lost.mkv'])

        with t.subTest('returns each covered video without kept entries'):
            has_entry.reset_mock()
            t.library._placements = {'shows/x/INFO.yaml': placement('remove')}
            old_info.entries = dict.fromkeys(
                ['item of shows/x/lost.mkv', 'item of shows/x/kept.mkv'], ''
            )
            t.library._old_infos = {'shows/x': old_info}
            t.library._kept_entries = {}

            ret = t.library._dropped_videos('shows/x')

            t.assertEqual(ret, ['shows/x/lost.mkv', 'shows/x/kept.mkv'])

        with t.subTest('returns each video under a key of _has_entry'):
            has_entry.reset_mock()
            t.library._placements = {'shows/x/INFO.yaml': placement('remove')}
            old_info.entries = {'range': ''}
            t.library._old_infos = {'shows/x': old_info}
            t.library._kept_entries = {}

            ret = t.library._dropped_videos('shows/x')

            t.assertEqual(
                ret,
                ['shows/x/lost.mkv', 'shows/x/kept.mkv', 'shows/x/bare.mkv'],
            )

        with t.subTest('returns each kept video whose own key is left out'):
            has_entry.reset_mock()
            t.library._placements = {'shows/x/INFO.yaml': placement('remove')}
            t.library._old_infos = {'shows/x': old_info}
            old_info.entries = dict.fromkeys(
                [
                    'item of shows/x/lost.mkv',
                    'item of shows/x/kept.mkv',
                    'range',
                ],
                '',
            )
            t.library._kept_entries = {'shows/x': {'range': ''}}

            ret = t.library._dropped_videos('shows/x')

            t.assertEqual(ret, ['shows/x/lost.mkv', 'shows/x/kept.mkv'])

        for name, folder, placements in (
            ('reads no old file in a folder without kept videos', 'shows/y',
             {'shows/y/INFO.yaml': placement('remove')}),
            ('reads no old file that the plan keeps', 'shows/x',
             {'shows/x/INFO.yaml': placement('keep')}),
            ('reads no old file in a folder without one', 'shows/x', {}),
        ):  # fmt: skip
            with t.subTest(name):
                t.read_text.reset_mock()
                t.library._placements = placements

                ret = t.library._dropped_videos(folder)

                t.assertEqual(ret, [])
                t.read_text.assert_not_called()

    @patch.object(Library, '_owns', autospec=True)
    def test__id_folders(t, owns: Mock) -> None:
        owns.side_effect = lambda library, path: path != 'shows/x/x.s01e02.mkv'
        old_infos = {
            'movies/f1.2001': Mock(spec=['tmdb'], tmdb=7),
            'shows/x': Mock(spec=['tmdb'], tmdb=8),
            'shows/y': Mock(spec=['tmdb'], tmdb=None),
        }
        moves = {
            'movies/f1.2001/f1.2001.mkv': ('movies/f1.2001', 'movies/f1'),
            'shows/x/x.s01e01.mkv': ('shows/x', 'shows/z'),
            'shows/x/x.s01e02.mkv': ('shows/x', 'shows/w'),
            'shows/y/y.s01e01.mkv': ('shows/y', 'shows/v'),
        }
        news = frozenset({'movies/f1', 'shows/z', 'shows/w', 'shows/v'})

        with t.subTest('carries each id with a video of a folder that goes'):
            t.library._old_infos = old_infos
            t.library._retargeted_folders = moves
            t.library._info_folders = news
            t.library._kept_videos = {}
            t.library._collection_folders = frozenset()

            ret = t.library._id_folders

            t.assertEqual(
                ret,
                {
                    'movies/f1.2001': {'movies/f1.2001', 'movies/f1'},
                    'shows/x': {'shows/x', 'shows/z'},
                },
            )

        with t.subTest('keeps each id in a folder that gets a new file'):
            vars(t.library).pop('_id_folders', None)
            t.library._old_infos = old_infos
            t.library._retargeted_folders = moves
            t.library._info_folders = frozenset(
                {'movies/f1.2001', 'movies/f1', 'shows/z'}
            )
            t.library._kept_videos = {}
            t.library._collection_folders = frozenset()

            ret = t.library._id_folders

            t.assertEqual(
                ret,
                {
                    'movies/f1.2001': {'movies/f1.2001'},
                    'shows/x': {'shows/x', 'shows/z'},
                },
            )

        with t.subTest('keeps each id in a folder that keeps a video'):
            vars(t.library).pop('_id_folders', None)
            t.library._old_infos = old_infos
            t.library._retargeted_folders = moves
            t.library._info_folders = news
            t.library._kept_videos = {'shows/x': ['shows/x/x.s01e03.mkv']}
            t.library._collection_folders = frozenset()

            ret = t.library._id_folders

            t.assertEqual(
                ret,
                {
                    'movies/f1.2001': {'movies/f1.2001', 'movies/f1'},
                    'shows/x': {'shows/x'},
                },
            )

        with t.subTest('carries no id to a collection folder'):
            vars(t.library).pop('_id_folders', None)
            t.library._old_infos = old_infos
            t.library._retargeted_folders = {
                'movies/f1.2001/extras/b.mkv': ('movies/f1.2001', 'movies/c'),
            }
            t.library._info_folders = frozenset({'movies/c'})
            t.library._kept_videos = {}
            t.library._collection_folders = frozenset({'movies/c'})

            ret = t.library._id_folders

            t.assertEqual(
                ret,
                {'movies/f1.2001': {'movies/f1.2001'}, 'shows/x': {'shows/x'}},
            )

        with t.subTest('raises ValueError on one old id for two new files'):
            vars(t.library).pop('_id_folders', None)
            t.library._old_infos = {'shows/x\ty': Mock(spec=['tmdb'], tmdb=8)}
            t.library._retargeted_folders = {
                'shows/x\ty/x.s01e01.mkv': ('shows/x\ty', 'shows/z'),
                'shows/x\ty/x.s01e03.mkv': ('shows/x\ty', 'shows/w\tv'),
            }
            t.library._info_folders = frozenset({'shows/z', 'shows/w\tv'})
            t.library._kept_videos = {}
            t.library._collection_folders = frozenset()

            with t.assertRaises(ValueError) as caught:
                t.library._id_folders

            t.assertEqual(
                str(caught.exception),
                'TMDb id 8 of shows/x\\ty/INFO.yaml reaches 2 new files: '
                'shows/w\\tv/INFO.yaml, shows/z/INFO.yaml; take the tmdb '
                'line out of the old file and its copy, and give each rule '
                'its tmdb',
            )

        with t.subTest('raises ValueError on an id of a collection folder'):
            vars(t.library).pop('_id_folders', None)
            t.library._old_infos = {'movies/c\td': Mock(spec=['tmdb'], tmdb=7)}
            t.library._retargeted_folders = {}
            t.library._info_folders = frozenset()
            t.library._kept_videos = {}
            t.library._collection_folders = frozenset({'movies/c\td'})

            with t.assertRaises(ValueError) as caught:
                t.library._id_folders

            t.assertEqual(
                str(caught.exception),
                'TMDb id 7 of movies/c\\td/INFO.yaml: a collection folder '
                'holds no id; take the tmdb line out of the old file and its '
                'copy',
            )

    @patch(f'{SRC}.InfoText', autospec=True)
    def test__old_infos(t, info_text_class: Mock) -> None:
        t.library._kept_infos = {'shows/k': sentinel.kept}
        t.library._placements = {
            'shows/x/INFO.yaml': placement('remove'),
            'shows/k/INFO.yaml': placement('remove'),
            'shows/y/INFO.yaml': placement('keep'),
            'shows/w/INFO.yaml': placement('remove'),
        }
        t.read_text.return_value = sentinel.text

        with t.subTest('reads the old file of each folder that it names'):
            t.library._read_folders = frozenset(
                {'shows/x', 'shows/k', 'shows/y', 'shows/z'}
            )

            ret = t.library._old_infos

            t.assertEqual(
                ret,
                {
                    'shows/k': sentinel.kept,
                    'shows/x': info_text_class.return_value,
                },
            )
            t.read_text.assert_called_once_with('shows/x/INFO.yaml', 1_048_576)
            info_text_class.assert_called_once_with(
                sentinel.text, 'shows/x/INFO.yaml'
            )

        with t.subTest('reads no file with a keep row or kept entries'):
            vars(t.library).pop('_old_infos', None)
            t.read_text.reset_mock()
            info_text_class.reset_mock()
            t.library._read_folders = frozenset(
                {'shows/w', 'shows/y', 'shows/k'}
            )

            ret = t.library._old_infos

            t.assertEqual(
                ret,
                {
                    'shows/k': sentinel.kept,
                    'shows/w': info_text_class.return_value,
                },
            )
            t.read_text.assert_called_once_with('shows/w/INFO.yaml', 1_048_576)
            info_text_class.assert_called_once_with(
                sentinel.text, 'shows/w/INFO.yaml'
            )

    @patch(f'{SRC}.InfoText', autospec=True)
    def test__old_info(t, info_text_class: Mock) -> None:
        with t.subTest('reads the copy with the limit'):
            t.read_text.return_value = sentinel.text

            ret = t.library._old_info('shows/x/INFO.yaml')

            t.assertEqual(ret, info_text_class.return_value)
            t.read_text.assert_called_once_with('shows/x/INFO.yaml', 1_048_576)
            info_text_class.assert_called_once_with(
                sentinel.text, 'shows/x/INFO.yaml'
            )

        with t.subTest('stops at a copy over the limit'):
            t.read_text.side_effect = library.LimitError('text copy over')

            with t.assertRaises(ValueError) as caught:
                t.library._old_info('shows/x/INFO.yaml')

            t.assertEqual(
                str(caught.exception),
                'old INFO.yaml over 1048576 bytes: shows/x/INFO.yaml; shorten '
                'the old file and its copy under the limit',
            )

        with t.subTest('keeps the text of another read error'):
            t.read_text.side_effect = ValueError('path leaves the copies: x')

            with t.assertRaises(ValueError) as caught:
                t.library._old_info('shows/x/INFO.yaml')

            t.assertEqual(str(caught.exception), 'path leaves the copies: x')

    def test__read_folders(t) -> None:
        t.library._info_folders = frozenset({'shows/x', 'shows/k'})
        t.library._left_folders = ['shows/w', 'shows/w']
        t.library._kept_videos = {'shows/v': ['shows/v/v.s01e01.mkv']}

        ret = t.library._read_folders

        t.assertEqual(
            ret, frozenset({'shows/x', 'shows/k', 'shows/w', 'shows/v'})
        )

    def test__new_folders(t) -> None:
        t.library._targets = {
            'a.mkv': 'shows/x/x.s01e01.mkv',
            'b.mkv': 'movies/f1/f1.mkv',
            'c.mkv': '_removed/staging/c.mkv',
        }
        t.library._placements = {
            'a.mkv': placement('movie'),
            'b.mkv': placement('movie'),
            'c.mkv': placement('movie'),
        }

        ret = t.library._new_folders

        t.assertEqual(ret, ['shows/x', 'movies/f1', ''])

    def test__left_folders(t) -> None:
        t.library._retargeted_folders = {
            'shows/x/x.s01e01.mkv': ('shows/x', 'shows/y'),
            'shows/z/z.s01e01.mkv': ('shows/z', 'shows/z'),
            'movies/f1.2001/f1.2001.en.srt': ('movies/f1.2001', 'movies/f1'),
        }

        ret = t.library._left_folders

        t.assertEqual(ret, ['shows/x', 'movies/f1.2001'])

    def test__retargeted_folders(t) -> None:
        t.library._renamed = {
            'shows/x/x.s01e01.mkv': 'shows/y/y.s01e01.mkv',
        }
        t.library._reflowed = {
            'movies/f1.2001/f1.2001.en.srt': 'movies/f1/f1.en.srt',
        }

        ret = t.library._retargeted_folders

        t.assertEqual(
            ret,
            {
                'shows/x/x.s01e01.mkv': ('shows/x', 'shows/y'),
                'movies/f1.2001/f1.2001.en.srt': (
                    'movies/f1.2001',
                    'movies/f1',
                ),
            },
        )

    def test__collection_folders(t) -> None:
        t.library._tree = Mock(
            spec=['collections'], collections=frozenset({'c', 'd'})
        )

        ret = t.library._collection_folders

        t.assertEqual(ret, frozenset({'movies/c', 'movies/d'}))

    def test__info_folders(t) -> None:
        t.library._new_folders = ['shows/x', '', 'shows/x', 'movies/f1']
        t.library._kept_entries = {'shows/k': {}, 'shows/e': {}}
        t.library._kept_videos = {
            'shows/k': ['shows/k/k.s01e01.mkv'],
            'shows/v': ['shows/v/v.s01e01.mkv'],
        }

        ret = t.library._info_folders

        t.assertEqual(ret, frozenset({'shows/x', 'movies/f1', 'shows/k'}))

    def test__kept_item(t) -> None:
        t.library._placements = {
            'shows/x/x.s01e02e03.mkv': placement(
                'keep', season=1, episode=2, episode_count=2
            ),
            'shows/x/s01/x.s01e04.mkv': placement(
                'keep', season=1, episode=4, episode_count=1
            ),
            'shows/x/extras/x.s01e05.clip.mkv': placement(
                'keep', season=1, episode=5, episode_count=1
            ),
            'movies/m.2001/m.2001.mkv': placement('keep', episode_count=1),
        }
        for path, expected in (
            ('shows/x/x.s01e02e03.mkv',
             library.InfoItem('x.s01e02e03.mkv', (1, 2), {}, '', False,
                              count=2)),
            ('shows/x/s01/x.s01e04.mkv',
             library.InfoItem('x.s01e04.mkv', (1, 4), {}, '', False, 's01')),
            ('shows/x/extras/x.s01e05.clip.mkv',
             library.InfoItem('x.s01e05.clip.mkv', None, {}, '', False,
                              'extras')),
            ('movies/m.2001/m.2001.mkv',
             library.InfoItem('m.2001.mkv', None, {}, '', False)),
        ):  # fmt: skip
            with t.subTest(path):
                ret = t.library._kept_item(path)
                t.assertEqual(ret, expected)

    @patch(f'{SRC}.rekeyed', autospec=True)
    def test__carried_entries(t, rekeyed: Mock) -> None:
        rekeyed.side_effect = lambda entry, key: f'{entry} as {key}'

        with t.subTest('raises ValueError for a kept name of the new folder'):
            t.library._kept_entries = {
                'movies/m': {'m.mkv': 'carried'},
                'movies/n': {'n.mkv': 'kept'},
            }
            t.library._carried = {'movies/m/m.mkv': 'movies/n/n.mkv'}

            with t.assertRaises(ValueError) as caught:
                t.library._carried_entries

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: n.mkv; '
                'folder movies/n: key n.mkv',
            )

        with t.subTest('raises ValueError for a kept name that moves on'):
            t.library._carried = {
                'movies/n/n.mkv': 'movies/o/o.mkv',
                'movies/m/m.mkv': 'movies/n/n.mkv',
            }

            with t.assertRaises(ValueError) as caught:
                t.library._carried_entries

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: n.mkv; '
                'folder movies/n: key n.mkv',
            )

        with t.subTest('raises ValueError for two entries of one new name'):
            t.library._kept_entries = {
                'movies/m': {'m.mkv': 'first carried'},
                'movies/n': {'n.mkv': 'second carried'},
            }
            t.library._carried = {
                'movies/m/m.mkv': 'movies/o/o.mkv',
                'movies/n/n.mkv': 'movies/o/o.mkv',
            }

            with t.assertRaises(ValueError) as caught:
                t.library._carried_entries

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: o.mkv; '
                'folder movies/o: key o.mkv',
            )

        with t.subTest('raises ValueError for kept names of two new folders'):
            t.library._kept_entries = {
                'movies/m': {'m.mkv': 'carried'},
                'movies/n': {'n.mkv': 'kept', 'r.mkv': 'kept'},
                'movies/p': {'p.mkv': 'carried'},
                'movies/q': {'q.mkv': 'kept'},
                'movies/r': {'r.mkv': 'carried'},
            }
            t.library._carried = {
                'movies/p/p.mkv': 'movies/q/q.mkv',
                'movies/m/m.mkv': 'movies/n/n.mkv',
                'movies/r/r.mkv': 'movies/n/r.mkv',
            }

            with t.assertRaises(ValueError) as caught:
                t.library._carried_entries

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: q.mkv, n.mkv, r.mkv; '
                'folder movies/n: key n.mkv, r.mkv; '
                'folder movies/q: key q.mkv',
            )

        with t.subTest('names the library folder of a season folder'):
            t.library._kept_entries = {
                'shows/y': {'y.mkv': 'carried'},
                'shows/x': {'x.s01e01.mkv': 'kept'},
            }
            t.library._carried = {'shows/y/y.mkv': 'shows/x/s01/x.s01e01.mkv'}

            with t.assertRaises(ValueError) as caught:
                t.library._carried_entries

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: x.s01e01.mkv; '
                'folder shows/x: key x.s01e01.mkv',
            )

        t.library.__dict__.pop('_carried_entries', None)
        t.library._kept_entries = {
            'movies/m': {'m.mkv': 'carried', 'kept.mkv': 'kept'},
            'shows/x': {'s01e01-s01e02': 'range', 'x.s01e03.mkv': 'episode'},
        }
        t.library._carried = {
            'movies/m/m.mkv': 'movies/m/m.en.mkv',
            'shows/x/s01/x.s01e03.mkv': 'shows/y/s01/y.s01e03.title.mkv',
        }

        ret = t.library._carried_entries

        t.assertEqual(
            ret,
            {
                'movies/m': {
                    'm.mkv': 'carried as m.en.mkv',
                    'kept.mkv': 'kept',
                },
                'shows/x': {'s01e01-s01e02': 'range'},
                'shows/y': {
                    'y.s01e03.title.mkv': 'episode as y.s01e03.title.mkv',
                },
            },
        )
        t.assertEqual(t.library._kept_entries['movies/m']['m.mkv'], 'carried')

    def test__kept_crc32(t) -> None:
        values = {'x.s01e01.mkv': '0000000A', 'kept.mkv': '0000000D'}
        t.library._old_crc32 = {'shows/x': dict(values)}
        t.library._moved_crc32 = {}
        t.library._renamed = {}
        t.library._reflowed = {}

        ret = t.library._kept_crc32

        t.assertEqual(ret, {'shows/x': values})

        with t.subTest('adds the value of a moved video under its new name'):
            t.library.__dict__.pop('_kept_crc32', None)
            t.library._moved_crc32 = {
                'shows/x': {'x.s02e01.title.mkv': ('0000000B', sentinel.date)},
                'shows/y': {'y.s01e01.mkv': ('0000000E', sentinel.date)},
            }

            ret = t.library._kept_crc32

            t.assertEqual(
                ret,
                {
                    'shows/x': {
                        'x.s01e01.mkv': '0000000A',
                        'kept.mkv': '0000000D',
                        'x.s02e01.title.mkv': '0000000B',
                    },
                    'shows/y': {'y.s01e01.mkv': '0000000E'},
                },
            )
            t.assertEqual(t.library._old_crc32, {'shows/x': values})

        with t.subTest('raises ValueError for a kept name of the new folder'):
            t.library.__dict__.pop('_kept_crc32', None)
            t.library._renamed = {'shows/y/y.mkv': 'shows/x/x.s01e01.mkv'}

            with t.assertRaises(ValueError) as caught:
                t.library._kept_crc32

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: x.s01e01.mkv; '
                'folder shows/x: crc32 x.s01e01.mkv',
            )

        with t.subTest('raises ValueError for kept names of two folders'):
            t.library.__dict__.pop('_kept_crc32', None)
            t.library._old_crc32 = {
                'movies/m': {'m.mkv': '0000000F'},
                'shows/x': {
                    'x.s01e01.mkv': '0000000A',
                    'x.s01e02.mkv': '0000000B',
                },
            }
            t.library._renamed = {
                'shows/y/y.mkv': 'shows/x/x.s01e01.mkv',
                'movies/n/n.mkv': 'movies/m/m.mkv',
                'shows/z/z.mkv': 'shows/x/x.s01e02.mkv',
            }

            with t.assertRaises(ValueError) as caught:
                t.library._kept_crc32

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: x.s01e01.mkv, m.mkv, '
                'x.s01e02.mkv; folder movies/m: crc32 m.mkv; '
                'folder shows/x: crc32 x.s01e01.mkv, x.s01e02.mkv',
            )

        with t.subTest('names the library folder of a season folder'):
            t.library.__dict__.pop('_kept_crc32', None)
            t.library._old_crc32 = {'shows/y': {'y.s01e02.mkv': '0000000C'}}
            t.library._renamed = {
                'shows/y/Show.Y.S01E02.mkv': 'shows/y/s01/y.s01e02.mkv'
            }

            with t.assertRaises(ValueError) as caught:
                t.library._kept_crc32

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: y.s01e02.mkv; '
                'folder shows/y: crc32 y.s01e02.mkv',
            )

        with t.subTest('raises ValueError for a renamed kept video'):
            t.library.__dict__.pop('_kept_crc32', None)
            t.library._old_crc32 = {'shows/x': {'x.s01e001.mkv': '0000000C'}}
            t.library._renamed = {}
            t.library._reflowed = {
                'shows/x/s01/x.s01e01.mkv': 'shows/x/s01/x.s01e001.mkv'
            }

            with t.assertRaises(ValueError) as caught:
                t.library._kept_crc32

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: x.s01e001.mkv; '
                'folder shows/x: crc32 x.s01e001.mkv',
            )

    @patch.object(Library, '_owns', autospec=True, return_value=False)
    def test__old_crc32(t, owns: Mock) -> None:
        with t.subTest('drops the value of each file that the plan drops'):
            crc32 = {
                'x.s01e01.mkv': '0000000A',
                'x.s02e01.mkv': '0000000B',
                'x.clip.mkv': '0000000C',
                'kept.mkv': '0000000D',
            }
            t.library._kept_infos = {
                'shows/x': Mock(spec=['crc32'], crc32=crc32)
            }
            t.library._placements = {
                'shows/x/x.s02e01.mkv': placement('remove'),
                'shows/x/extras/x.clip.mkv': placement('remove'),
                'shows/y/x.s01e01.mkv': placement('remove'),
                'shows/xy/x.s01e01.mkv': placement('remove'),
                'shows/x/kept.mkv': placement('keep'),
            }
            t.library._kept_paths = frozenset({'shows/x/kept.mkv'})
            t.library._reflowed = {}

            ret = t.library._old_crc32

            t.assertEqual(
                ret,
                {
                    'shows/x': {
                        'x.s01e01.mkv': '0000000A',
                        'kept.mkv': '0000000D',
                    },
                },
            )

        for name, owner, expected in (
            ('keeps the value of a kept file when a namesake leaves',
             False, {'x.s01e02.mkv': '0000000E'}),
            ('drops the value of a namesake that owns the file name',
             True, {}),
        ):  # fmt: skip
            with t.subTest(name):
                t.library.__dict__.pop('_old_crc32', None)
                crc32 = {'x.s01e02.mkv': '0000000E'}
                t.library._kept_infos = {
                    'shows/x': Mock(spec=['crc32'], crc32=crc32)
                }
                t.library._placements = {
                    'shows/x/x.s01e02.mkv': placement('keep'),
                    'shows/x/extras/x.s01e02.mkv': placement('remove'),
                }
                t.library._kept_paths = frozenset({'shows/x/x.s01e02.mkv'})
                t.library._reflowed = {}
                owns.reset_mock()
                owns.return_value = owner

                ret = t.library._old_crc32

                t.assertEqual(ret, {'shows/x': expected})
                owns.assert_called_once_with(
                    t.library, 'shows/x/extras/x.s01e02.mkv'
                )

        with t.subTest('drops the value of a renamed kept video'):
            t.library.__dict__.pop('_old_crc32', None)
            crc32 = {'x.s01e99.d.mkv': '0000000E'}
            t.library._kept_infos = {
                'shows/x': Mock(spec=['crc32'], crc32=crc32)
            }
            t.library._placements = {
                'shows/x/s01/x.s01e99.d.mkv': placement('keep'),
            }
            t.library._kept_paths = frozenset({'shows/x/s01/x.s01e99.d.mkv'})
            t.library._reflowed = {
                'shows/x/s01/x.s01e99.d.mkv': 'shows/x/s01/x.s01e099.d.mkv'
            }
            owns.reset_mock()
            owns.return_value = True

            ret = t.library._old_crc32

            t.assertEqual(ret, {'shows/x': {}})
            owns.assert_called_once_with(
                t.library, 'shows/x/s01/x.s01e99.d.mkv'
            )

    @patch.object(
        Library,
        '_old_date',
        autospec=True,
        return_value='2001-01-01',
    )
    @patch.object(Library, '_owns', autospec=True, return_value=True)
    def test__moved_crc32(t, owns: Mock, old_date: Mock) -> None:
        t.library._kept_infos = {
            'movies/m': Mock(
                spec=['crc32', 'verified_on'],
                crc32={'m.mkv': '0000000A'},
                verified_on='2001-02-03',
            ),
            'shows/x': Mock(
                spec=['crc32', 'verified_on'],
                crc32={'x.s01e01.mkv': '0000000B'},
                verified_on='2002-03-04',
            ),
        }
        t.library._reflowed = {}

        with t.subTest('returns the old value and date in the new folder'):
            t.library._renamed = {
                'movies/m/m.mkv': 'movies/m/m.en.mkv',
                'shows/x/s01/x.s01e01.mkv': 'shows/y/s01/y.s01e01.mkv',
            }

            ret = t.library._moved_crc32

            t.assertEqual(
                ret,
                {
                    'movies/m': {'m.en.mkv': ('0000000A', '2001-01-01')},
                    'shows/y': {'y.s01e01.mkv': ('0000000B', '2001-01-01')},
                },
            )
            t.assertCountEqual(
                old_date.mock_calls,
                [
                    call(
                        t.library,
                        'movies/m/m.mkv',
                        t.library._kept_infos['movies/m'],
                    ),
                    call(
                        t.library,
                        'shows/x/s01/x.s01e01.mkv',
                        t.library._kept_infos['shows/x'],
                    ),
                ],
            )

        with t.subTest('leaves out a video whose old name has no value'):
            t.library.__dict__.pop('_moved_crc32', None)
            t.library._renamed = {
                'movies/m/other.mkv': 'movies/m/other.en.mkv'
            }

            ret = t.library._moved_crc32

            t.assertEqual(ret, {})

        with t.subTest('leaves out a video of a folder without an old file'):
            t.library.__dict__.pop('_moved_crc32', None)
            t.library._renamed = {
                'shows/y/y.s01e01.mkv': 'shows/y/y.s01e01.a.mkv'
            }

            ret = t.library._moved_crc32

            t.assertEqual(ret, {})

        with t.subTest('leaves out a video that does not own its old name'):
            t.library.__dict__.pop('_moved_crc32', None)
            owns.side_effect = lambda _, path: path == 'movies/m/m.mkv'
            t.library._renamed = {
                'movies/m/m.mkv': 'movies/m/m.en.mkv',
                'shows/x/a/x.s01e01.mkv': 'shows/x/a/x.s01e01.a.mkv',
            }

            ret = t.library._moved_crc32

            t.assertEqual(
                ret, {'movies/m': {'m.en.mkv': ('0000000A', '2001-01-01')}}
            )

        with t.subTest('moves the value of a renamed kept video'):
            t.library.__dict__.pop('_moved_crc32', None)
            owns.reset_mock()
            owns.side_effect = None
            t.library._renamed = {}
            t.library._reflowed = {
                'shows/x/s01/x.s01e01.mkv': 'shows/x/s01/x.s01e001.mkv'
            }

            ret = t.library._moved_crc32

            t.assertEqual(
                ret,
                {'shows/x': {'x.s01e001.mkv': ('0000000B', '2001-01-01')}},
            )
            owns.assert_called_once_with(t.library, 'shows/x/s01/x.s01e01.mkv')

    @patch.object(
        Library,
        '_old_date',
        autospec=True,
        return_value='2001-01-01',
    )
    def test__kept_dates(t, old_date: Mock) -> None:
        t.library._kept_infos = {
            'shows/x': Mock(spec=['verified_on'], verified_on='2001-02-03'),
        }
        t.library._old_crc32 = {'shows/x': {'x.s01e01.mkv': '0000000A'}}

        with t.subTest('checks the date of each old file with a value'):
            t.library._moved_crc32 = {}

            ret = t.library._kept_dates

            t.assertEqual(ret, {'shows/x': {'x.s01e01.mkv': '2001-01-01'}})
            old_date.assert_called_once_with(
                t.library,
                'shows/x/INFO.yaml',
                t.library._kept_infos['shows/x'],
            )

        with t.subTest('gives each moved value its own date'):
            old_date.reset_mock()
            t.library.__dict__.pop('_kept_dates', None)
            t.library._moved_crc32 = {
                'shows/x': {'x.s01e02.mkv': ('0000000B', '2002-03-04')},
                'shows/y': {'y.s01e01.mkv': ('0000000C', '2002-03-04')},
            }

            ret = t.library._kept_dates

            t.assertEqual(
                ret,
                {
                    'shows/x': {
                        'x.s01e01.mkv': '2001-01-01',
                        'x.s01e02.mkv': '2002-03-04',
                    },
                    'shows/y': {'y.s01e01.mkv': '2002-03-04'},
                },
            )

        with t.subTest('leaves out the date of an old file without a value'):
            old_date.reset_mock()
            t.library.__dict__.pop('_kept_dates', None)
            t.library._old_crc32 = {'shows/x': {}}
            t.library._moved_crc32 = {
                'shows/x': {'x.s01e03.mkv': ('0000000D', '2002-03-04')},
            }

            ret = t.library._kept_dates

            t.assertEqual(ret, {'shows/x': {'x.s01e03.mkv': '2002-03-04'}})

        with t.subTest('returns no date for an old file whose values leave'):
            t.library.__dict__.pop('_kept_dates', None)
            t.library._old_crc32 = {'shows/x': {}}
            t.library._moved_crc32 = {}

            ret = t.library._kept_dates

            t.assertEqual(ret, {})

    @patch.object(Library, '_kept_item', autospec=True)
    def test__kept_files(t, kept_item: Mock) -> None:
        kept_item.side_effect = lambda library, path: f'item of {path}'
        t.library._kept_videos = {
            'movies/m': ['movies/m/m.mkv'],
            'shows/x': ['shows/x/a.mkv', 'shows/x/b.mkv'],
        }

        ret = t.library._kept_files

        t.assertEqual(
            ret,
            {
                'movies/m': ['item of movies/m/m.mkv'],
                'shows/x': ['item of shows/x/a.mkv', 'item of shows/x/b.mkv'],
            },
        )

    def test__attributes(t) -> None:
        facts = {
            'source': 'WEB',
            'edition': '',
            'group': 'GRP',
            'claims': {},
        }
        t.library._placements = {
            'a.mkv': placement('episode', facts=facts),
            'b.mkv': placement('movie', facts=facts),
        }
        t.library._rules = {'a.mkv': None, 'b.mkv': None}
        t.library._damage_of = {'b.mkv': 'truncated'}
        t.damage.reasons = {'b.mkv': 'truncated'}
        stream = Mock(
            spec=[
                'container', 'resolution', 'video', 'hdr', 'audio',
                'languages',
            ],
            container='MKV',
            resolution='1080p',
            video='AVC',
            hdr='',
            audio='AAC 2.0',
            languages='en',
        )  # fmt: skip
        t.streams.row.side_effect = {'a.mkv': stream, 'b.mkv': None}.get
        old = {
            'resolution': 'old', 'source': 'old', 'video': 'old',
            'hdr': 'old', 'audio': 'old', 'languages': 'old',
            'edition': 'old', 'group': 'old', 'damaged': 'old',
        }  # fmt: skip

        with t.subTest('takes the values of the inputs and the names'):
            t.library._old_entries = {}

            ret = t.library._attributes

            t.assertEqual(
                ret,
                {
                    'a.mkv': {
                        'resolution': '1080p',
                        'source': 'WEB',
                        'video': 'AVC',
                        'hdr': '',
                        'audio': 'AAC 2.0',
                        'languages': 'en',
                        'edition': '',
                        'group': 'GRP',
                        'damaged': '',
                    },
                    'b.mkv': {
                        'resolution': '',
                        'source': 'WEB',
                        'video': '',
                        'hdr': '',
                        'audio': '',
                        'languages': '',
                        'edition': '',
                        'group': 'GRP',
                        'damaged': 'truncated',
                    },
                },
            )

        with t.subTest('carries each old value that no input sets'):
            vars(t.library).pop('_attributes')
            t.library._old_entries = {'a.mkv': old, 'b.mkv': old}

            ret = t.library._attributes

            t.assertEqual(
                ret,
                {
                    'a.mkv': {
                        'resolution': '1080p', 'source': 'old',
                        'video': 'AVC', 'hdr': '', 'audio': 'AAC 2.0',
                        'languages': 'en', 'edition': 'old',
                        'group': 'old', 'damaged': 'old',
                    },
                    'b.mkv': old | {'damaged': 'truncated'},
                },
            )  # fmt: skip

        with t.subTest(
            'takes a rule key over the old value, also an empty one'
        ):
            vars(t.library).pop('_attributes')
            t.library._old_entries = {'a.mkv': old, 'b.mkv': old}
            t.library._placements['a.mkv'] = placement(
                'episode', facts=facts | {'source': ''}
            )
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'a.mkv': rule(source='', group='GRP'),
                'b.mkv': None,
            }

            ret = t.library._attributes

            t.assertEqual(
                ret['a.mkv'],
                {
                    'resolution': '1080p', 'source': '', 'video': 'AVC',
                    'hdr': '', 'audio': 'AAC 2.0', 'languages': 'en',
                    'edition': 'old', 'group': 'GRP', 'damaged': 'old',
                },
            )  # fmt: skip

        with t.subTest('clears a carried suspect value that passes'):
            vars(t.library).pop('_attributes')
            t.library._placements = {
                'a.mkv': placement('episode', facts=facts),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'a.mkv': None}
            t.library._old_entries = {'a.mkv': old | {'damaged': 'suspect'}}
            t.library._carried_suspects = frozenset({'a.mkv'})
            stream.container = ''
            t.damage.reasons = {}

            ret = t.library._attributes

            t.assertEqual(ret, {'a.mkv': old | {'damaged': ''}})

        with t.subTest('an unreadable row and a cleared record give way'):
            vars(t.library).pop('_attributes')
            t.library._placements = {
                'a.mkv': placement('episode', facts=facts),
                'b.mkv': placement('movie', facts=facts),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._old_entries = {'a.mkv': old, 'b.mkv': old}
            t.library._rules = {'a.mkv': None, 'b.mkv': None}
            stream.container = ''
            t.damage.reasons = {'a.mkv': 'suspect'}
            t.library._damage_of = {}

            ret = t.library._attributes

            t.assertEqual(
                ret,
                {'a.mkv': old | {'damaged': ''}, 'b.mkv': old},
            )

    @patch(f'{SRC}.entry_key', autospec=True, return_value=None)
    @patch.object(Library, '_old_item', autospec=True)
    @patch.object(Library, '_owns', autospec=True)
    def test__old_key(t, owns: Mock, old_item: Mock, entry_key: Mock) -> None:
        info = Mock(
            spec=['attributes'],
            attributes={'a.mkv': {'group': 'x'}, 's01-s02': {'group': 'y'}},
        )
        t.library._tree = Mock(spec=['place'])
        t.library._tree.place.return_value = Mock(
            spec=['folder'], folder='shows/x'
        )
        t.library._kept_entries = {}

        with t.subTest('takes the name that the video owns'):
            owns.return_value = True

            ret = t.library._old_key('shows/x/a.mkv', info)

            t.assertEqual(ret, 'a.mkv')
            owns.assert_called_once_with(t.library, 'shows/x/a.mkv')

        with t.subTest('takes no name that it does not own'):
            owns.return_value = False

            ret = t.library._old_key('shows/x/a.mkv', info)

            t.assertIsNone(ret)

        with t.subTest('takes no name without its key'):
            owns.return_value = True

            ret = t.library._old_key('shows/x/b.mkv', info)

            t.assertIsNone(ret)

        with t.subTest('takes another key form of the video'):
            entry_key.return_value = 's01-s02'

            ret = t.library._old_key('shows/x/b.mkv', info)

            t.assertEqual(ret, 's01-s02')
            old_item.assert_called_with(t.library, 'shows/x/b.mkv')
            entry_key.assert_called_with(
                info.attributes, old_item.return_value
            )

        with t.subTest('takes no key that the folder keeps'):
            owns.return_value = False
            entry_key.return_value = 's01-s02'
            t.library._kept_entries = {'shows/x': {'s01-s02': '  s01-s02:'}}

            ret = t.library._old_key('shows/x/b.mkv', info)

            t.assertIsNone(ret)

    def test__old_item(t) -> None:
        t.library._placements = {
            'shows/x/x.s01e02e03.mkv': Mock(spec=['kind'], kind='episode'),
            'shows/x/x.pilot.mkv': Mock(spec=['kind'], kind='episode'),
            'shows/x/s/x.s01e04.mkv': Mock(spec=['kind'], kind='extra'),
        }
        t.library._copy_cases = {'shows/x/x.s01e02e03.mkv': 'x'}
        t.library._tree = Mock(spec=['place'])
        t.library._tree.place.return_value = Mock(spec=['sub'], sub='s')

        with t.subTest('takes the code and the count of the old name'):
            ret = t.library._old_item('shows/x/x.s01e02e03.mkv')

            t.assertEqual(
                ret,
                library.InfoItem(
                    'x.s01e02e03.mkv', (1, 2), {}, '', False, 's', 2, copy=True
                ),
            )
            t.library._tree.place.assert_called_with('shows/x/x.s01e02e03.mkv')

        with t.subTest('takes no code for an old name without one'):
            ret = t.library._old_item('shows/x/x.pilot.mkv')

            t.assertEqual(
                ret, library.InfoItem('x.pilot.mkv', None, {}, '', False, 's')
            )

        with t.subTest('takes no code for a file of another kind'):
            ret = t.library._old_item('shows/x/s/x.s01e04.mkv')

            t.assertEqual(
                ret, library.InfoItem('x.s01e04.mkv', None, {}, '', False, 's')
            )

    @patch.object(
        Library,
        '_old_key',
        autospec=True,
        side_effect=lambda _, path, info: (
            path.rpartition('/')[2]
            if path.rpartition('/')[2] in info.attributes
            else None
        ),
    )
    @patch(f'{SRC}.escaped', autospec=True, side_effect='<{}>'.format)
    @patch.object(
        Library,
        '_given_by',
        autospec=True,
        side_effect=lambda _, path: (
            {'audio': 'streams'} if path == 'shows/x/g.mkv' else {}
        ),
    )
    def test__old_entries(
        t, given_by: Mock, escaped: Mock, old_key: Mock
    ) -> None:
        with t.subTest('takes the entry of the old name of each video'):
            info = Mock(
                spec=['attributes'],
                attributes={'a.mkv': {'group': 'GRP'}, 'c.mkv': {}},
            )
            t.library._old_video_infos = {
                'shows/x/a.mkv': info,
                'shows/x/b.mkv': info,
            }

            ret = t.library._old_entries

            t.assertEqual(ret, {'shows/x/a.mkv': {'group': 'GRP'}})

        with t.subTest('stops at an old key that no new entry holds'):
            vars(t.library).pop('_old_entries')
            odd = {'a.mkv': {'group': 'GRP', 'x': 'x', 'y': 'y'}}
            t.library._old_video_infos = {
                'shows/x/a.mkv': Mock(spec=['attributes'], attributes=odd),
            }
            t.library._tree = Mock(spec=['place'])
            t.library._tree.place.return_value = Mock(
                spec=['folder'], folder='shows/x'
            )

            with t.assertRaises(ValueError) as caught:
                t.library._old_entries

            t.assertEqual(
                str(caught.exception),
                'key <x> and 1 more of <a.mkv> in <shows/x/INFO.yaml>: a new '
                'INFO.yaml cannot hold it; take the line out of the old file '
                'and its copy',
            )

        with t.subTest('cuts the first key of the stop'):
            vars(t.library).pop('_old_entries', None)
            odd = {'a.mkv': {'z' * 400: 'x'}}
            t.library._old_video_infos = {
                'shows/x/a.mkv': Mock(spec=['attributes'], attributes=odd),
            }
            t.library._tree = Mock(spec=['place'])
            t.library._tree.place.return_value = Mock(
                spec=['folder'], folder='shows/x'
            )

            with t.assertRaises(ValueError) as caught:
                t.library._old_entries

            t.assertEqual(
                str(caught.exception),
                f'key <{"z" * 300}> of <a.mkv> in <shows/x/INFO.yaml>: a new '
                'INFO.yaml cannot hold it; take the line out of the old file '
                'and its copy',
            )

        with t.subTest('stops at an old value over the value limit'):
            vars(t.library).pop('_old_entries', None)
            odd = {'a.mkv': {'group': 'GRP', 'audio': 'x' * 301}}
            t.library._old_video_infos = {
                'shows/x/a.mkv': Mock(spec=['attributes'], attributes=odd),
            }

            with t.assertRaises(ValueError) as caught:
                t.library._old_entries

            t.assertEqual(
                str(caught.exception),
                '<audio> of <a.mkv> in <shows/x/INFO.yaml> over 300 '
                'characters: shorten the line in the old file and its copy',
            )

        with t.subTest('takes a long old value of a given name'):
            vars(t.library).pop('_old_entries', None)
            given = {'g.mkv': {'group': 'GRP', 'audio': 'x' * 301}}
            t.library._old_video_infos = {
                'shows/x/g.mkv': Mock(spec=['attributes'], attributes=given),
            }

            ret = t.library._old_entries

            t.assertEqual(ret, {'shows/x/g.mkv': given['g.mkv']})

        with t.subTest('names the key of the old entry in the stop'):
            vars(t.library).pop('_old_entries', None)
            old_key.side_effect = None
            old_key.return_value = 's01e01-s01e02'
            odd = {'s01e01-s01e02': {'x': 'x'}}
            t.library._old_video_infos = {
                'shows/x/x.s01e01.mkv': Mock(
                    spec=['attributes'], attributes=odd
                ),
            }

            with t.assertRaises(ValueError) as caught:
                t.library._old_entries

            t.assertEqual(
                str(caught.exception),
                'key <x> of <s01e01-s01e02> in <shows/x/INFO.yaml>: a new '
                'INFO.yaml cannot hold it; take the line out of the old file '
                'and its copy',
            )

        with t.subTest('cuts the key of the old entry in the stop'):
            vars(t.library).pop('_old_entries', None)
            old_key.return_value = 's' * 400
            odd = {'s' * 400: {'x': 'x'}}
            t.library._old_video_infos = {
                'shows/x/x.s01e01.mkv': Mock(
                    spec=['attributes'], attributes=odd
                ),
            }

            with t.assertRaises(ValueError) as caught:
                t.library._old_entries

            t.assertEqual(
                str(caught.exception),
                f'key <x> of <{"s" * 300}> in <shows/x/INFO.yaml>: a new '
                'INFO.yaml cannot hold it; take the line out of the old file '
                'and its copy',
            )

    def test__old_video_infos(t) -> None:
        folders = {
            'shows/x/a.mkv': 'shows/x',
            'shows/k/b.mkv': 'shows/k',
            'shows/k/e.mkv': 'shows/k',
            'shows/y/c.mkv': 'shows/y',
            'New/d.mkv': '',
        }
        t.library._placements = {
            path: placement('episode') for path in folders
        }
        t.library._tree = Mock(spec=['place'])
        t.library._tree.place.side_effect = lambda path: Mock(
            spec=['folder'], folder=folders[path]
        )
        t.library._old_infos = {'shows/x': sentinel.x, 'shows/k': sentinel.k}
        t.library._carried = {'shows/k/e.mkv': 'shows/k/e.x.mkv'}
        t.library._shared_keys = {}

        with t.subTest('takes the old file of each uncarried video'):
            ret = t.library._old_video_infos
            t.assertEqual(
                ret,
                {'shows/x/a.mkv': sentinel.x, 'shows/k/b.mkv': sentinel.k},
            )

        with t.subTest('stops at an old key of more than one video'):
            t.library._shared_keys = {
                'shows/x/k.mkv': ['shows/x/b/k.mkv', 'shows/x/a/k.mkv'],
            }
            t.library.__dict__.pop('_old_video_infos', None)

            with t.assertRaises(ValueError) as caught:
                t.library._old_video_infos

            t.assertEqual(
                str(caught.exception),
                'old key k.mkv of shows/x/INFO.yaml names more than one '
                'file: shows/x/a/k.mkv, shows/x/b/k.mkv',
            )

    @patch(f'{SRC}.key_owner', autospec=True)
    def test__shared_keys(t, key_owner: Mock) -> None:
        paths = ['shows/x/a/k.mkv', 'shows/x/b/k.mkv', 'shows/y/k.mkv']
        t.library._placements = {path: placement('episode') for path in paths}
        t.library._tree = Mock(spec=['place'])
        t.library._tree.place.side_effect = lambda path: Mock(
            spec=['folder'], folder=path[:7]
        )
        t.library._old_keys = {'shows/x': frozenset({'k.mkv'})}

        with t.subTest('takes the files of a key without an owner'):
            key_owner.return_value = ''

            ret = t.library._shared_keys

            t.assertEqual(
                ret, {'shows/x/k.mkv': ['shows/x/a/k.mkv', 'shows/x/b/k.mkv']}
            )
            key_owner.assert_called_with(
                t.library._placements, 'shows/x', 'k.mkv'
            )

        with t.subTest('takes no key with an owner'):
            key_owner.return_value = 'shows/x/a/k.mkv'
            t.library.__dict__.pop('_shared_keys', None)

            ret = t.library._shared_keys

            t.assertEqual(ret, {})

    def test__old_keys(t) -> None:
        info = Mock(
            spec=['entries', 'crc32'],
            entries={'a.mkv': '  a.mkv:'},
            crc32={'b.mkv': '0000000B'},
        )
        kept = Mock(
            spec=['entries', 'crc32'],
            entries={'c.mkv': '  c.mkv:', 'd.mkv': '  d.mkv:'},
            crc32={'c.mkv': '0000000C'},
        )
        t.library._old_infos = {'shows/x': info, 'shows/k': kept}
        t.library._kept_entries = {'shows/k': {'d.mkv': '  d.mkv:'}}

        ret = t.library._old_keys

        t.assertEqual(
            ret,
            {
                'shows/x': frozenset({'a.mkv', 'b.mkv'}),
                'shows/k': frozenset({'c.mkv'}),
            },
        )

    @patch.object(
        Library,
        '_new_infos',
        new={'shows/x/INFO.yaml': Mock(spec=['text'], text='text')},
    )
    def test__info_files(t) -> None:
        ret = t.library._info_files
        t.assertEqual(ret, {'shows/x/INFO.yaml': 'text'})

    @patch.object(
        Library,
        '_new_infos',
        new={
            'shows/x/INFO.yaml': Mock(
                spec=['crc32_dates'],
                crc32_dates=('1999-01-01', {'2001-02-03': 1}),
            ),
            'shows/y/INFO.yaml': Mock(spec=['crc32_dates'], crc32_dates=None),
        },
    )
    def test_crc32_dates(t) -> None:
        ret = t.library.crc32_dates
        t.assertEqual(
            ret, [('shows/x/INFO.yaml', '1999-01-01', {'2001-02-03': 1})]
        )

    def test__fails_crc32(t) -> None:
        t.library._carried_crc32 = {'a.mkv': ('0000000A', '')}
        for name, value, results, expected in (
            ('fails a value that the test fails',
             '0000000A', {'a.mkv': 'mismatch'}, True),
            ('fails a tested value other than the old value',
             '0000000B', {'a.mkv': 'ok'}, True),
            ('passes a tested old value', '0000000A', {'a.mkv': 'ok'}, False),
            ('passes an untested value', '0000000B', {}, False),
            ('passes a test without a value of the names',
             '', {'a.mkv': 'ok'}, False),
            ('fails a failed test without a value of the names',
             '', {'a.mkv': 'mismatch'}, True),
        ):  # fmt: skip
            with t.subTest(name):
                t.library._placements = {
                    'a.mkv': placement('episode', crc32=value),
                }
                t.crc32.results = results

                ret = t.library._fails_crc32('a.mkv')

                t.assertEqual(ret, expected)

        with t.subTest('passes a tested value without an old value'):
            t.library._carried_crc32 = {}
            t.library._placements = {
                'a.mkv': placement('episode', crc32='0000000B'),
            }
            t.crc32.results = {'a.mkv': 'ok'}

            ret = t.library._fails_crc32('a.mkv')

            t.assertFalse(ret)

        with t.subTest('fails a failed test without an old value'):
            t.library._carried_crc32 = {}
            t.library._placements = {
                'a.mkv': placement('episode', crc32='0000000B'),
            }
            t.crc32.results = {'a.mkv': 'mismatch'}

            ret = t.library._fails_crc32('a.mkv')

            t.assertTrue(ret)

        with t.subTest('passes a failed test without a value of any source'):
            t.library._carried_crc32 = {}
            t.library._placements = {'a.mkv': placement('episode', crc32='')}
            t.crc32.results = {'a.mkv': 'mismatch'}

            ret = t.library._fails_crc32('a.mkv')

            t.assertFalse(ret)

    def test__carries_crc32(t) -> None:
        t.library._carried_crc32 = {'a.mkv': ('0000000A', '')}
        for name, value, results, expected in (
            ('takes no old pair for a passed name without a value',
             '', {'a.mkv': 'ok'}, False),
            ('carries the old pair for a failed name without a value',
             '', {'a.mkv': 'mismatch'}, True),
            ('carries the old pair for an untested name without a value',
             '', {}, True),
            ('carries the old pair over an untested name value',
             '0000000B', {}, True),
            ('takes no old pair over a tested name value',
             '0000000B', {'a.mkv': 'mismatch'}, False),
        ):  # fmt: skip
            with t.subTest(name):
                t.library._placements = {
                    'a.mkv': placement('episode', crc32=value)
                }
                t.crc32.results = results

                ret = t.library._carries_crc32('a.mkv')

                t.assertEqual(ret, expected)

        with t.subTest('takes no old pair without one'):
            t.library._carried_crc32 = {}

            ret = t.library._carries_crc32('a.mkv')

            t.assertFalse(ret)

    def test__crc32_of(t) -> None:
        t.library._placements = {
            'a.mkv': placement('episode', crc32='0000000B'),
        }
        t.library._carried_crc32 = {'a.mkv': ('0000000A', '2000-01-01')}

        with t.subTest('takes the name value that the CRC32 test passes'):
            t.crc32.results = {'a.mkv': 'ok'}

            ret = t.library._crc32_of('a.mkv')

            t.assertEqual(ret, ('0000000B', True, ''))

        with t.subTest('takes the name value that the CRC32 test fails'):
            t.crc32.results = {'a.mkv': 'mismatch'}

            ret = t.library._crc32_of('a.mkv')

            t.assertEqual(ret, ('0000000B', False, ''))

        with t.subTest('takes the old pair over an untested name value'):
            t.crc32.results = {}

            ret = t.library._crc32_of('a.mkv')

            t.assertEqual(ret, ('0000000A', False, '2000-01-01'))

        with t.subTest('dates the old value by a passed test of the name'):
            t.library._placements = {'a.mkv': placement('episode', crc32='')}
            t.crc32.results = {'a.mkv': 'ok'}

            ret = t.library._crc32_of('a.mkv')

            t.assertEqual(ret, ('0000000A', True, ''))

        with t.subTest('takes the old pair beside a failed test of the name'):
            t.crc32.results = {'a.mkv': 'mismatch'}

            ret = t.library._crc32_of('a.mkv')

            t.assertEqual(ret, ('0000000A', False, '2000-01-01'))

        with t.subTest('takes the name value without an old value'):
            t.library._placements = {
                'a.mkv': placement('episode', crc32='0000000B'),
            }
            t.library._carried_crc32 = {}
            t.crc32.results = {}

            ret = t.library._crc32_of('a.mkv')

            t.assertEqual(ret, ('0000000B', False, ''))

    @patch.object(
        Library,
        '_old_date',
        autospec=True,
        side_effect=lambda _, path, info: info.verified_on,
    )
    @patch.object(Library, '_owns', autospec=True)
    def test__carried_crc32(t, owns: Mock, old_date: Mock) -> None:
        owns.side_effect = lambda _, path: path != 'shows/x/c.mkv'
        info = Mock(
            spec=['crc32', 'verified_on'],
            crc32={'a.mkv': '0000000A', 'c.mkv': '0000000C'},
            verified_on='2000-01-01',
        )
        t.library._old_video_infos = {
            'shows/x/a.mkv': info,
            'shows/x/b.mkv': info,
            'shows/x/c.mkv': info,
        }

        ret = t.library._carried_crc32

        t.assertEqual(ret, {'shows/x/a.mkv': ('0000000A', '2000-01-01')})

    def test__given_by(t) -> None:
        t.library._rules = {'shows/x/a.mkv': Mock(spec=['group'], group='')}
        t.library._streams = Mock(spec=['row'])
        row = Mock(spec=['container'], container='Matroska')

        with t.subTest('returns rule for each rule key'):
            t.library._damage = Mock(spec=['reasons'], reasons={})
            t.library._streams.row.return_value = None

            ret = t.library._given_by('shows/x/a.mkv')

            t.assertEqual(ret, {'group': 'rule'})
            t.library._streams.row.assert_called_once_with('shows/x/a.mkv')

        with t.subTest('returns damage for a damage record'):
            t.library._damage = Mock(
                spec=['reasons'], reasons={'shows/x/a.mkv': 'x'}
            )
            t.library._streams.row.return_value = None

            ret = t.library._given_by('shows/x/a.mkv')

            t.assertEqual(ret, {'group': 'rule', 'damaged': 'damage'})

        with t.subTest('returns streams for a readable row'):
            t.library._damage = Mock(spec=['reasons'], reasons={})
            t.library._streams.row.return_value = row

            ret = t.library._given_by('shows/x/a.mkv')

            t.assertEqual(
                ret,
                {
                    'group': 'rule',
                    'audio': 'streams',
                    'hdr': 'streams',
                    'languages': 'streams',
                    'resolution': 'streams',
                    'video': 'streams',
                },
            )

        with t.subTest('returns no stream name for a row without a container'):
            t.library._damage = Mock(spec=['reasons'], reasons={})
            t.library._streams.row.return_value = Mock(
                spec=['container'], container=''
            )

            ret = t.library._given_by('shows/x/a.mkv')

            t.assertEqual(ret, {'group': 'rule'})

        with t.subTest('returns rule over a damage record and a readable row'):
            t.library._rules = {
                'shows/x/a.mkv': Mock(
                    spec=['damaged', 'audio'], damaged='', audio=''
                ),
            }
            t.library._damage = Mock(
                spec=['reasons'], reasons={'shows/x/a.mkv': 'x'}
            )
            t.library._streams.row.return_value = row

            ret = t.library._given_by('shows/x/a.mkv')

            t.assertEqual(
                ret,
                {
                    'damaged': 'rule',
                    'audio': 'rule',
                    'hdr': 'streams',
                    'languages': 'streams',
                    'resolution': 'streams',
                    'video': 'streams',
                },
            )

        with t.subTest('returns no name for a path without a rule'):
            t.library._rules = {'shows/x/a.mkv': None}
            t.library._damage = Mock(spec=['reasons'], reasons={})
            t.library._streams.row.return_value = None

            ret = t.library._given_by('shows/x/a.mkv')

            t.assertEqual(ret, {})

    def test__old_date(t) -> None:
        t.library._tree = Mock(spec=['place'])
        t.library._tree.place.return_value = Mock(
            spec=['folder'], folder='shows/x'
        )
        t.library._run_date = library.date(2001, 1, 2)
        for name, text in (
            ('returns the date of the old file', '2001-01-01'),
            ('returns the date of this run', '2001-01-02'),
            ('returns no date for an old file without one', ''),
        ):
            with t.subTest(name):
                info = Mock(spec=['verified_on'], verified_on=text)

                ret = t.library._old_date('shows/x/a.mkv', info)

                t.assertEqual(ret, text)

        with t.subTest('stops at a date outside the calendar'):
            info = Mock(spec=['verified_on'], verified_on='2001-13-01')

            with t.assertRaises(ValueError) as caught:
                t.library._old_date('shows/x/a.mkv', info)

            t.assertEqual(
                str(caught.exception),
                'crc32_verified 2001-13-01 of shows/x/INFO.yaml: no date of '
                'the calendar; correct the line in the old file and its copy',
            )
            t.library._tree.place.assert_called_with('shows/x/a.mkv')

        with t.subTest('stops at a date after the date of this run'):
            info = Mock(spec=['verified_on'], verified_on='2001-01-03')

            with t.assertRaises(ValueError) as caught:
                t.library._old_date('shows/x/a.mkv', info)

            t.assertEqual(
                str(caught.exception),
                'crc32_verified 2001-01-03 of shows/x/INFO.yaml: after the '
                'date of this run; correct the line in the old file and its '
                'copy',
            )
            t.library._tree.place.assert_called_with('shows/x/a.mkv')

    def test__run_date(t) -> None:
        t.library._verified_on = '2001-01-02'
        ret = t.library._run_date
        t.assertEqual(ret, library.date(2001, 1, 2))

    def test__damage_of(t) -> None:
        t.damage.reasons = {
            'a.mkv': 'truncated',
            'b.mkv': 'suspect',
            'c.mkv': 'suspect',
        }
        t.crc32.results = {'a.mkv': 'ok', 'b.mkv': 'ok'}

        ret = t.library._damage_of

        t.assertEqual(ret, {'a.mkv': 'truncated', 'c.mkv': 'suspect'})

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
        t.read_text.side_effect = {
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

    def test__readme(t) -> None:
        t.read_text.side_effect = {'a.txt': 'One', 'b.txt': 'Two'}.get
        ret = t.library._readme(['a.txt', 'b.txt'])
        t.assertEqual(ret, '# a.txt\n\nOne\n\n# b.txt\n\nTwo\n')

    def test__video_of(t) -> None:
        with t.subTest('raises ValueError when no video matches'):
            t.library._placements = {'S/Show.mkv': placement('episode')}
            t.library._rules = {'S/Other.srt': None}

            with t.assertRaises(ValueError) as caught:
                t.library._video_of('S/Other.srt')

            t.assertEqual(
                str(caught.exception),
                'subtitle without a video: S/Other.srt; no video matches it',
            )

        with t.subTest('names a .nfo file without a video'):
            t.library._placements = {'S/Show.mkv': placement('episode')}
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'S/Other.nfo': None}

            with t.assertRaises(ValueError) as caught:
                t.library._video_of('S/Other.nfo')

            t.assertEqual(
                str(caught.exception),
                '.nfo file without a video: S/Other.nfo'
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
            t.library._placements = {
                'F/Show.W.S01E02.x.mkv': placement('episode'),
                'F/Show.X.S01E02.x.mkv': placement('episode'),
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
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {
                'F/Film.W.S01E02.x.mkv': rule(movie='w'),
                'F/Film.X.S01E02.x.mkv': rule(movie='x'),
                'F/Subs/Film.X.S01E02/2_English.srt': rule(movie='x'),
            }

            ret = t.library._video_of('F/Subs/Film.X.S01E02/2_English.srt')

            t.assertEqual(ret, 'F/Film.X.S01E02.x.mkv')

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
                'S/p.en.mkv': placement('movie'),
                'S/p.en.mp4': placement('movie'),
            }
            t.library.__dict__.pop('_videos', None)
            t.library._rules = {'L/b.srt': rule(movie='p', label='en')}
            t.library._video_folders = frozenset(('S',))
            t.library._film_media = film_media(
                {
                    'movies/p': {
                        'S/p.en.mp4': 'movies/p/p.en.mp4',
                        'S/p.en.mkv': 'movies/p/p.en.mkv',
                    }
                }
            )

            with t.assertRaises(ValueError) as caught:
                t.library._video_of('L/b.srt')

            t.assertEqual(
                str(caught.exception),
                'subtitle without a video: L/b.srt; videos that match it: '
                'S/p.en.mkv, S/p.en.mp4',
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

        with t.subTest('returns the videos of the extras folder of the film'):
            t.library._rules = {'a.srt': rule(movie='one')}
            t.library._film_media = film_media(
                {
                    'movies/one': {
                        'staging/one.mkv': 'movies/one/one.mkv',
                        'staging/x.mkv': 'movies/one/extras/x.mkv',
                    },
                }
            )

            ret = t.library._rule_videos('a.srt', True)

            t.assertEqual(ret, ['staging/one.mkv', 'staging/x.mkv'])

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

    def test__planned(t) -> None:
        t.library._tree = Mock(spec=['with_targets'])
        t.library._video_targets = {'in/f1.mkv': 'movies/f1/f1.mkv'}

        t.library._planned
        ret = t.library._planned

        t.assertIs(ret, t.library._tree.with_targets.return_value)
        t.library._tree.with_targets.assert_called_once_with(
            {'in/f1.mkv': 'movies/f1/f1.mkv'}
        )

    @patch(f'{SRC}.Film', autospec=True)
    def test__plain_copy(t, film_class: Mock) -> None:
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
            t.assertEqual(
                film_class.mock_calls,
                [
                    call(film),
                    call().label_of('one.extended'),
                    call(film),
                    call().label_of('one'),
                ],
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

    def test__nomedia(t) -> None:
        t.library._placements = {
            'a.mkv': placement('extra'),
            'b.mkv': placement('extra'),
            'c.mkv': placement('episode'),
            'd.mkv': placement('extra'),
            'e.mkv': placement('episode'),
        }
        t.library._targets = {
            'a.mkv': 'shows/x/extras/x.clip.mkv',
            'b.mkv': 'shows/x/extras/x.trailer.mkv',
            'c.mkv': 'shows/y/y.s01e01.mkv',
            'd.mkv': 'shows/z/extras/z.clip.mkv',
            'e.mkv': 'shows/x/s01.film.one/x.s00e900.film.one.mkv',
        }
        t.library._kept_paths = frozenset({'shows/z/extras/.nomedia'})

        ret = t.library._nomedia

        t.assertEqual(ret, {'shows/x/extras/.nomedia': ''})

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
                        'same episode number.'
                    ),
                    options=(
                        (
                            'a: keep one file, and move the others to '
                            '_removed by a remove rule.'
                        ),
                        (
                            'b: keep all files. Give the rule of each file '
                            'a label, and rule this case in the catalog. '
                            'The words of a label stand after the title, '
                            'and the 3D part of the label ends the file '
                            'name.'
                        ),
                    ),
                    recommendation=(
                        'a, because Kodi has no versions of an episode.'
                    ),
                ),
            )

        with t.subTest('returns the tool case of an id without a part'):
            ret = t.library._ruling('stream-unreadable')
            t.assertEqual(
                (ret.id, ret.recommendation),
                (
                    'stream-unreadable',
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


class ResolvesInsideTests(TestCase):
    """Unit tests for video_library.library.resolves_inside."""

    def test_resolves_inside(t) -> None:
        folder = MagicMock(spec=Path)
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

    def test__labelled(t) -> None:
        with t.subTest('puts the label after the stem'):
            ret = library._labelled('m.2001', 'en')
            t.assertEqual(ret, 'm.2001.en')

        with t.subTest('keeps the stem without a label'):
            ret = library._labelled('m.2001', '')
            t.assertEqual(ret, 'm.2001')


class ArtworkTargetTests(TestCase):
    """Unit tests for video_library.library._artwork_target."""

    @patch(f'{SRC}.Film', autospec=True)
    def test__artwork_target(t, film_class: Mock) -> None:
        film_class.return_value.folder = 'film folder'
        film_class.return_value.picture_path.return_value = 'picture path'

        with t.subTest('places an actor image in the .actors folder'):
            film = rule(movie='m.2001')
            ret = library._artwork_target('f/.actors/A_B.jpg', film, 'jpg')
            t.assertEqual(ret, 'film folder/.actors/A_B.jpg')
            t.assertEqual(film_class.mock_calls, [call(film)])

        with t.subTest('takes the picture path of the film'):
            film_class.reset_mock()
            film = rule(movie='m.2001', label='en')
            ret = library._artwork_target('l/m-clearlogo.png', film, 'png')
            t.assertEqual(ret, 'picture path')
            t.assertEqual(
                film_class.mock_calls,
                [call(film), call().picture_path('l/m-clearlogo.png', 'png')],
            )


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


class MatchingVideoTests(TestCase):
    """Unit tests for video_library.library._matching_video."""

    def test__matching_video(t) -> None:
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
                ret = library._matching_video(
                    videos, stem, key, in_subs, False
                )
                t.assertEqual(ret, expected)

        with t.subTest('takes the only video of a Subs folder'):
            ret = library._matching_video(
                ['F/Film.mkv'], '2_Eng', '', True, False
            )
            t.assertEqual(ret, 'F/Film.mkv')

        with t.subTest('takes the only video for a language name alone'):
            ret = library._matching_video(
                ['F/Film.mkv'], 'English-SDH', '', False, False
            )
            t.assertEqual(ret, 'F/Film.mkv')

        with t.subTest('takes the only video for a language and a role'):
            ret = library._matching_video(
                ['F/Film.mkv'], 'English-FORCED', '', False, False
            )
            t.assertEqual(ret, 'F/Film.mkv')

        with t.subTest('takes the video of the episode that the stem names'):
            ret = library._matching_video(
                videos, 'Pack.S01E10.English', '', True, True
            )
            t.assertEqual(ret, 'F/Show.S01E10.mkv')

        with t.subTest('finds no episode without by_episode'):
            ret = library._matching_video(
                videos, 'Pack.S01E10.English', '', True, False
            )
            t.assertEqual(ret, '')

        with t.subTest('finds none by_episode for another episode'):
            ret = library._matching_video(
                videos, 'Pack.S02E05.English', '', True, True
            )
            t.assertEqual(ret, '')

        with t.subTest('finds none beside the only video for another stem'):
            ret = library._matching_video(
                ['F/Film.mkv'], 'Other', '', False, False
            )
            t.assertEqual(ret, '')

        with t.subTest('finds none of several videos for a language name'):
            ret = library._matching_video(videos, 'English', '', False, False)
            t.assertEqual(ret, '')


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


class KodiRootsTests(TestCase):
    """Unit tests for video_library.library._kodi_roots."""

    def test__kodi_roots(t) -> None:
        film = {'movie': 'f', 'collection': 'x', 'order': '010.0'}
        film_roots = ('movie', 'episodedetails')
        for fields, path, expected in (
            (film, 'f/f.nfo', film_roots),
            ({'movie': 'm'}, 'm/m.nfo', film_roots),
            ({'movie': 'm'}, 'm/tvshow.nfo', film_roots),
            ({'show': 'x'}, 's/e.nfo', ('episodedetails',)),
            ({'show': 'x'}, 's/Season 1/TVShow.NFO', ('tvshow',)),
            ({'other': 'o'}, 'o/o.nfo', ()),
        ):
            with t.subTest(fields=fields, path=path):
                ret = library._kodi_roots(rule(**fields), path)

                t.assertEqual(ret, expected)


class StandsBesidePlainTests(TestCase):
    """Unit tests for video_library.library.stands_beside_plain."""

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

                ret = stands_beside_plain(label)

                t.assertIs(ret, True)
                t.is_3d_label.assert_called_once_with(label)

    def test_passes_a_3d_label(t) -> None:
        t.is_3d_label.return_value = True

        ret = stands_beside_plain('.a.3d_label')

        t.assertIs(ret, True)
        t.is_3d_label.assert_called_once_with('.a.3d_label')

    def test_refuses_a_label_whose_first_word_is_a_tag(t) -> None:
        for label in ('.ja', '.dc', '.cut', '.2', '.99'):
            with t.subTest(label):
                t.is_3d_label.reset_mock()

                ret = stands_beside_plain(label)

                t.assertIs(ret, False)
                t.is_3d_label.assert_called_once_with(label)

    def test_refuses_a_stem_end_without_a_label(t) -> None:
        for end in ('', '.', '.extended.', 'x.3d', '..extended'):
            with t.subTest(repr(end)):
                t.is_3d_label.reset_mock()

                ret = stands_beside_plain(end)

                t.assertIs(ret, False)
                t.is_3d_label.assert_called_once_with(end)

    def test_refuses_a_first_word_of_one_character(t) -> None:
        for label in ('.a', '.b', '.e', '.1', '.a.extended'):
            with t.subTest(label):
                t.is_3d_label.reset_mock()

                ret = stands_beside_plain(label)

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


class HasEntryTests(TestCase):
    """Unit tests for video_library.library._has_entry."""

    covers: Mock
    entry_key: Mock

    def setUp(t) -> None:
        for target in ('covers', 'entry_key'):
            patcher = patch(f'{SRC}.{target}', autospec=True)
            setattr(t, target, patcher.start())
            t.addCleanup(patcher.stop)
        t.keys = {'key': ''}

    def test_covered_file(t) -> None:
        t.covers.return_value = True

        ret = library._has_entry(t.keys, sentinel.item)

        t.assertIs(ret, True)
        t.covers.assert_called_once_with(t.keys, sentinel.item)

    def test_episode_code_key(t) -> None:
        t.covers.return_value = False
        t.entry_key.return_value = 's01e02'

        ret = library._has_entry(t.keys, sentinel.item)

        t.assertIs(ret, True)
        t.entry_key.assert_called_once_with(t.keys, sentinel.item)

    def test_file_without_an_entry(t) -> None:
        t.covers.return_value = False
        t.entry_key.return_value = None

        ret = library._has_entry(t.keys, sentinel.item)

        t.assertIs(ret, False)


class CoveredErrorTests(TestCase):
    """Unit tests for video_library.library._covered_error."""

    def test_names_the_keys_of_each_folder(t) -> None:
        ret = library._covered_error(
            ['b.mkv', 'a.mkv', 'c.mkv'],
            {'shows/y': {'c.mkv', 'b.mkv'}, 'movies/m': {'a.mkv'}},
            'crc32',
        )

        t.assertEqual(
            str(ret),
            'kept entries cover new files: b.mkv, a.mkv, c.mkv; '
            'folder movies/m: crc32 a.mkv; '
            'folder shows/y: crc32 b.mkv, c.mkv',
        )

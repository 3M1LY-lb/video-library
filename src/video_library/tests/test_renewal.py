import re
from collections import defaultdict
from unittest import TestCase
from unittest.mock import Mock, PropertyMock, call, patch, sentinel

from video_library import renewal
from video_library.renewal import InfoRenewal

SRC = 'video_library.renewal'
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


def rule(**fields: object) -> renewal.Rule:
    """Return a catalog rule with the given fields."""
    return renewal.Rule(**({'match': re.compile('^')} | fields))


def crc32_facts(
    value: str = '', verified: bool = False, carried: bool = False
) -> Mock:
    """Return a double of the CRC32 facts of one video that no test of
    this run fails (`Carryover.video_crc32`)."""
    return Mock(
        spec=['value', 'verified', 'verified_on', 'carried', 'failed'],
        value=value,
        verified=verified,
        verified_on='',
        carried=carried,
        failed=False,
    )


class InfoRenewalTests(TestCase):
    """Unit tests for video_library.renewal.InfoRenewal."""

    def setUp(t) -> None:
        t.listing = Mock(spec=['files', 'folders'], files=[], folders=[])
        t.streams = Mock(spec=['row'])
        t.damage = Mock(spec=['reasons'], reasons={})
        t.renewal = InfoRenewal(
            carryover=sentinel.carryover,
            placements={},
            tree=renewal.LibraryTree(t.listing, collections=frozenset()),
            rules={},
            targets={},
            videos=[],
            shows={},
            sharers=frozenset(),
            streams=t.streams,
            damage=t.damage,
            verified_on='2001-02-03',
            overruled=sentinel.overruled,
        )

    def test_cleared_suspects(t) -> None:
        t.renewal._carryover = Mock(spec=renewal.Carryover)
        t.renewal._targets = {'c.mkv': 'shows/x/c.mkv', 'd.mkv': 'd.mkv'}
        t.renewal._carryover.suspects = frozenset({'d.mkv', 'c.mkv'})

        ret = t.renewal.cleared_suspects

        t.assertEqual(ret, [('c.mkv', 'shows/x/c.mkv'), ('d.mkv', 'd.mkv')])

    @patch(f'{SRC}.InfoTitle', autospec=True)
    def test__info_titles(t, info_title: Mock) -> None:
        t.renewal._carryover = Mock(spec=renewal.Carryover)
        t.renewal._carryover.info_folders = frozenset(
            ('movies/g.2001', 'shows/x')
        )
        t.renewal._info_videos = {'movies/g.2001': [sentinel.video]}
        t.renewal._carryover.old_infos = {'shows/x': sentinel.old_info}
        t.renewal._carryover.old_ids = {'shows/x': [1001]}
        t.renewal._carryover.held_titles = frozenset({'shows/x'})
        info_title.return_value = sentinel.info_title

        ret = t.renewal._info_titles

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
                    old_held=False,
                ),
                call(
                    'shows/x',
                    [],
                    {'shows/x': sentinel.old_info},
                    [1001],
                    old_held=True,
                ),
            ],
        )

    def test__info_videos(t) -> None:
        t.renewal._carryover = Mock(spec=renewal.Carryover)
        t.renewal._videos = [
            'in/a.mkv',
            'in/b.mkv',
            'in/c.mkv',
            'shows/x/d.mkv',
            'in/e.mkv',
        ]
        t.renewal._rules = {
            'in/a.mkv': sentinel.rule_a,
            'in/b.mkv': None,
            'in/c.mkv': sentinel.rule_c,
            'shows/x/d.mkv': sentinel.rule_d,
            'in/e.mkv': sentinel.rule_e,
        }
        t.renewal._carryover.new_folders = [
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
        t.renewal._tree = Mock(spec=['place'])
        t.renewal._tree.place.side_effect = lambda path: Mock(
            spec=['folder'], folder=folders[path]
        )

        ret = t.renewal._info_videos

        t.assertEqual(
            ret,
            {
                'movies/g.2001': [
                    renewal.InfoVideo('in/a.mkv', sentinel.rule_a, 'in'),
                    renewal.InfoVideo('in/e.mkv', sentinel.rule_e, 'in'),
                ],
                'shows/x': [
                    renewal.InfoVideo(
                        'shows/x/d.mkv', sentinel.rule_d, 'shows/x'
                    ),
                ],
            },
        )

    def test__info_shows(t) -> None:
        with t.subTest('gives the show of each folder'):
            t.renewal._info_titles = {
                'shows/y': Mock(spec=['show'], show='y'),
                'shows/x': Mock(spec=['show'], show='x'),
            }

            ret = t.renewal._info_shows

            t.assertEqual(ret, {'shows/x': 'x', 'shows/y': 'y'})

        with t.subTest('raises the stop of the first folder by name'):
            t.renewal.__dict__.pop('_info_shows', None)
            titles = {
                folder: Mock(spec=['show'])
                for folder in ('shows/x', 'movies/m.2001')
            }
            for folder, title in titles.items():
                type(title).show = PropertyMock(side_effect=ValueError(folder))
            t.renewal._info_titles = titles

            with t.assertRaises(ValueError) as caught:
                t.renewal._info_shows

            t.assertEqual(str(caught.exception), 'movies/m.2001')

    @patch.object(InfoRenewal, '_info_shows', new_callable=PropertyMock)
    @patch(f'{SRC}.InfoFile', autospec=True)
    def test__new_infos(
        t,
        info_file_class: Mock,
        info_shows: PropertyMock,
    ) -> None:
        t.renewal._carryover = Mock(spec=renewal.Carryover)
        kept_crc32 = PropertyMock()
        type(t.renewal._carryover).kept_crc32 = kept_crc32
        t.renewal._carryover.video_crc32 = defaultdict(
            crc32_facts, {'m.mkv': crc32_facts('0000ABCD', True, carried=True)}
        )
        info_file = info_file_class.return_value
        t.renewal._carryover.leaving_files = []
        t.renewal._new_namesakes = []
        t.renewal._placements = {
            'e.mkv': placement(
                'episode', season=1, episode=2, episode_count=2
            ),
            'm.mkv': placement('movie'),
            'x.mkv': placement('extra'),
        }
        t.renewal._videos = ['e.mkv', 'm.mkv', 'x.mkv']
        t.renewal._rules = {
            'e.mkv': rule(show='x'),
            'm.mkv': rule(movie='m.2001', show='x'),
            'x.mkv': rule(show='x', extra=True),
        }
        show = Mock(spec=['width'])
        show.width.return_value = 3
        t.renewal._shows = {'x': show}
        t.renewal._targets = {
            'e.mkv': 'shows/x/x.s01e02e03.mkv',
            'm.mkv': 'movies/m.2001/m.2001.mkv',
            'x.mkv': 'shows/x/extras/x.clip.mkv',
        }
        t.renewal._attributes = {
            'e.mkv': sentinel.e, 'm.mkv': sentinel.m, 'x.mkv': sentinel.x,
        }  # fmt: skip
        t.renewal._carryover.kept_folders = frozenset()
        t.renewal._carryover.carried_entries = {'shows/x': sentinel.kept}
        t.renewal._carryover.carried = {}
        kept_crc32.return_value = {'shows/x': sentinel.kept_crc32}
        t.renewal._carryover.dates = {'shows/x': {'k.mkv': '1999-01-01'}}
        t.renewal._carryover.kept_files = {'shows/x': sentinel.kept_files}
        t.renewal._sharers = frozenset()
        t.renewal._carryover.unkeyed = frozenset()
        t.renewal._carryover.episode_counts = {}
        t.renewal._moved = frozenset()
        info_shows.return_value = defaultdict(str, {'movies/m.2001': 'x'})
        t.renewal._info_titles = defaultdict(
            lambda: Mock(
                spec=['collection', 'order', 'tmdb', 'held_titles'],
                collection='',
                order='',
                tmdb=None,
                held_titles=False,
            )
        )
        t.renewal._info_titles['shows/x'].tmdb = 1001
        t.renewal._info_titles['shows/x'].held_titles = True

        with t.subTest('writes the info file of each folder'):
            ret = t.renewal._new_infos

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
                            renewal.InfoItem(
                                'm.2001.mkv',
                                None,
                                sentinel.m,
                                '0000ABCD',
                                True,
                                crc32_carried=True,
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
                        held_titles=False,
                    ),
                    call(
                        [
                            renewal.InfoItem(
                                'x.clip.mkv',
                                None,
                                sentinel.x,
                                '',
                                False,
                                'extras',
                            ),
                            renewal.InfoItem(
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
                        held_titles=True,
                    ),
                ],
            )
            show.width.assert_called_once_with('shows/x')

        with t.subTest('builds the files once for two reads'):
            info_file_class.reset_mock()
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            t.renewal.__dict__.pop('_new_infos', None)

            first = t.renewal._new_infos
            ret = t.renewal._new_infos

            t.assertIs(ret, first)
            t.assertEqual(info_file_class.call_count, 2)

        with t.subTest('raises the title stops before the kept values'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            t.renewal.__dict__.pop('_new_infos', None)
            info_shows.side_effect = ValueError('x')
            kept_crc32.side_effect = ValueError('kept crc32')

            with t.assertRaises(ValueError) as caught:
                t.renewal._new_infos

            t.assertEqual(str(caught.exception), 'x')

        with t.subTest('keeps both files of a shared target in order'):
            info_file_class.reset_mock()
            info_shows.reset_mock(side_effect=True)
            kept_crc32.reset_mock(side_effect=True)
            t.renewal.__dict__.pop('_new_infos', None)
            t.renewal._placements = {
                'a.mkv': placement('movie'),
                'b.mkv': placement('movie'),
            }
            t.renewal._videos = ['a.mkv', 'b.mkv']
            t.renewal._rules = {
                'a.mkv': rule(movie='m.2001'),
                'b.mkv': rule(movie='m.2001'),
            }
            t.renewal._targets = {
                'a.mkv': 'movies/m.2001/m.2001.mkv',
                'b.mkv': 'movies/m.2001/m.2001.mkv',
            }
            t.renewal._attributes = {
                'a.mkv': {'video': 'B'},
                'b.mkv': {'video': 'A'},
            }

            ret = t.renewal._new_infos

            t.assertEqual(ret, {'movies/m.2001/INFO.yaml': info_file})
            items = info_file_class.call_args.args[0]
            t.assertEqual(
                [item.attributes for item in items],
                [{'video': 'B'}, {'video': 'A'}],
            )

        with t.subTest('writes a file for each kept folder'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            info_file_class.reset_mock()
            t.renewal.__dict__.pop('_new_infos', None)
            t.renewal._carryover.kept_folders = frozenset({'shows/y'})
            t.renewal._carryover.kept_files = {'shows/y': sentinel.files}
            kept_crc32.return_value = {'shows/y': sentinel.crc32}
            t.renewal._carryover.dates = {'shows/y': sentinel.date}

            ret = t.renewal._new_infos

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
            t.renewal.__dict__.pop('_new_infos', None)
            t.renewal._carryover.kept_folders = frozenset({'shows/y'})
            t.renewal._carryover.carried_entries = {'shows/y': {'b.mkv': 'b'}}
            t.renewal._carryover.kept_files = {'shows/y': sentinel.files}
            kept_crc32.return_value = {'shows/y': sentinel.crc32}
            t.renewal._carryover.dates = {'shows/y': sentinel.date}

            ret = t.renewal._new_infos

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
                held_titles=False,
            )

        with t.subTest('leaves out a video outside the Kodi libraries'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            t.renewal.__dict__.pop('_new_infos', None)
            t.renewal._placements = {'o.mp4': placement('other')}
            t.renewal._videos = ['o.mp4']
            t.renewal._rules = {'o.mp4': rule(other='other/pack')}
            t.renewal._targets = {'o.mp4': 'other/pack/o.mp4'}
            t.renewal._attributes = {'o.mp4': sentinel.o}
            t.renewal._carryover.kept_folders = frozenset()

            ret = t.renewal._new_infos

            t.assertEqual(ret, {})

        with t.subTest('computes no item for a video with a carried entry'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            info_file_class.reset_mock()
            t.renewal.__dict__.pop('_new_infos', None)
            t.renewal._placements = {'m.mkv': placement('movie')}
            t.renewal._videos = ['m.mkv']
            t.renewal._rules = {'m.mkv': rule(movie='m.2001', show='x')}
            t.renewal._targets = {'m.mkv': 'movies/m.2001/m.2001.en.mkv'}
            t.renewal._carryover.carried = {'m.mkv': 'm.2001.en.mkv'}
            t.renewal._carryover.carried_entries = {
                'movies/m.2001': sentinel.carried
            }

            ret = t.renewal._new_infos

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
                held_titles=False,
            )

        with t.subTest('marks the item of a copy'):
            info_shows.reset_mock()
            kept_crc32.reset_mock()
            t.renewal.__dict__.pop('_new_infos', None)
            t.renewal._placements = {
                'c.mkv': placement(
                    'episode', season=1, episode=1, episode_count=1
                ),
            }
            t.renewal._videos = ['c.mkv']
            t.renewal._rules = {'c.mkv': rule(show='x')}
            t.renewal._targets = {'c.mkv': 'shows/x/x.s01e01.copy1.mkv'}
            t.renewal._attributes = {'c.mkv': sentinel.c}
            t.renewal._sharers = frozenset({'c.mkv'})

            ret = t.renewal._new_infos

            t.assertEqual(ret, {'shows/x/INFO.yaml': info_file})
            items = info_file_class.call_args.args[0]
            t.assertEqual(
                items,
                [
                    renewal.InfoItem(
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
            t.renewal.__dict__.pop('_new_infos', None)
            t.renewal._placements = {
                'f.mkv': placement(
                    'episode',
                    season=0,
                    episode=900,
                    episode_count=1,
                    film_folder='s01.film.one',
                ),
            }
            t.renewal._videos = ['f.mkv']
            t.renewal._rules = {'f.mkv': rule(show='x')}
            t.renewal._targets = {
                'f.mkv': 'shows/x/s01.film.one/x.s00e900.mkv'
            }
            t.renewal._attributes = {'f.mkv': sentinel.f}
            t.renewal._sharers = frozenset()

            ret = t.renewal._new_infos

            t.assertEqual(ret, {'shows/x/INFO.yaml': info_file})
            items = info_file_class.call_args.args[0]
            t.assertEqual(
                items,
                [
                    renewal.InfoItem(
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
            t.renewal.__dict__.pop('_new_infos', None)
            t.renewal._placements = {
                'shows/x/c.mkv': placement(
                    'episode', season=1, episode=1, episode_count=1
                ),
            }
            t.renewal._videos = ['shows/x/c.mkv']
            t.renewal._rules = {'shows/x/c.mkv': rule(show='x')}
            t.renewal._targets = {'shows/x/c.mkv': 'shows/x/x.s01e01.en.mkv'}
            t.renewal._attributes = {'shows/x/c.mkv': sentinel.c}
            t.renewal._sharers = frozenset({'shows/x/c.mkv'})
            t.renewal._carryover.unkeyed = frozenset({'shows/x/c.mkv'})

            ret = t.renewal._new_infos

            t.assertEqual(ret, {'shows/x/INFO.yaml': info_file})
            items = info_file_class.call_args.args[0]
            t.assertEqual(
                items,
                [
                    renewal.InfoItem(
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
            t.renewal.__dict__.pop('_new_infos', None)
            t.renewal._placements = {
                'shows/x/r.mkv': placement(
                    'episode', season=1, episode=2, episode_count=1
                ),
            }
            t.renewal._videos = ['shows/x/r.mkv']
            t.renewal._rules = {'shows/x/r.mkv': rule(show='x')}
            t.renewal._targets = {'shows/x/r.mkv': 'shows/x/x.s01e02.mkv'}
            t.renewal._attributes = {'shows/x/r.mkv': sentinel.r}
            t.renewal._sharers = frozenset()
            t.renewal._carryover.unkeyed = frozenset()
            t.renewal._moved = frozenset({'shows/x/r.mkv'})

            ret = t.renewal._new_infos

            t.assertEqual(ret, {'shows/x/INFO.yaml': info_file})
            items = info_file_class.call_args.args[0]
            t.assertEqual(
                items,
                [
                    renewal.InfoItem(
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
            t.renewal._tree = renewal.LibraryTree(
                t.listing, collections=frozenset({'saga'})
            )
            info_file_class.reset_mock()
            t.renewal.__dict__.pop('_new_infos', None)
            t.renewal._placements = {'c.mkv': placement('movie')}
            t.renewal._videos = ['c.mkv']
            t.renewal._rules = {
                'c.mkv': rule(movie='m.2001', collection='saga', order='020.0')
            }
            t.renewal._targets = {
                'c.mkv': 'movies/saga/020.0.m.2001/m.2001.mkv'
            }
            title = t.renewal._info_titles['movies/saga/020.0.m.2001']
            title.collection = 'saga'
            title.order = '020.0'
            t.renewal._attributes = {'c.mkv': sentinel.c}
            t.renewal._sharers = frozenset()
            t.renewal._carryover.unkeyed = frozenset()

            ret = t.renewal._new_infos

            t.assertEqual(
                ret, {'movies/saga/020.0.m.2001/INFO.yaml': info_file}
            )
            info_file_class.assert_called_once_with(
                [renewal.InfoItem('m.2001.mkv', None, sentinel.c, '', False)],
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
                held_titles=False,
            )

        with t.subTest('raises ValueError for kept entries of leaving files'):
            t.renewal.__dict__.pop('_new_infos', None)
            t.renewal._carryover.leaving_files = [
                'shows/y/a\tb.mkv',
                'shows/y/b.mkv',
            ]

            with t.assertRaises(ValueError) as caught:
                t.renewal._new_infos

            t.assertEqual(
                str(caught.exception),
                'kept entries of files that leave their folder: '
                "'shows/y/a\\tb.mkv', shows/y/b.mkv",
            )

        with t.subTest('counts the leaving files past 200 characters'):
            t.renewal.__dict__.pop('_new_infos', None)
            t.renewal._carryover.leaving_files = ['a' * 150, 'b' * 60, 'c']

            with t.assertRaises(ValueError) as caught:
                t.renewal._new_infos

            t.assertEqual(
                str(caught.exception),
                'kept entries of files that leave their folder: '
                f'{"a" * 150} and 2 more',
            )

        with t.subTest('raises ValueError for new videos of one name'):
            t.renewal.__dict__.pop('_new_infos', None)
            t.renewal._carryover.leaving_files = []
            t.renewal._new_namesakes = [
                ('shows/y\tz/INFO.yaml', ['a\tb.mkv', 'b.mkv'])
            ]

            with t.assertRaises(ValueError) as caught:
                t.renewal._new_infos

            t.assertEqual(
                str(caught.exception),
                "files of one name in 'shows/y\\tz/INFO.yaml': 'a\\tb.mkv', "
                'b.mkv',
            )

        with t.subTest('counts the new videos past 200 characters'):
            t.renewal.__dict__.pop('_new_infos', None)
            t.renewal._new_namesakes = [('i', ['a' * 150, 'b' * 60, 'c'])]

            with t.assertRaises(ValueError) as caught:
                t.renewal._new_infos

            t.assertEqual(
                str(caught.exception),
                f'files of one name in i: {"a" * 150} and 2 more',
            )

        with t.subTest('copies the CRC32 facts of each video'):
            info_file_class.reset_mock()
            info_shows.reset_mock(side_effect=True)
            kept_crc32.reset_mock(side_effect=True)
            t.renewal.__dict__.pop('_new_infos', None)
            t.renewal._videos = [
                'a.mkv',
                'b.mkv',
                'c.mkv',
                'd.mkv',
                'e.mkv',
                'f.mkv',
            ]
            facts = {
                'a.mkv': ('0000000A', False, '', False, False),
                'b.mkv': ('0000000B', True, '', False, False),
                'c.mkv': ('0000000C', False, '', False, True),
                'd.mkv': ('0000000D', True, '', False, True),
                'e.mkv': ('0000000E', False, '2000-01-05', True, False),
                'f.mkv': ('0000000F', False, '2000-01-06', True, True),
            }
            t.renewal._new_namesakes = []
            t.renewal._carryover.leaving_files = []
            t.renewal._carryover.carried = {}
            t.renewal._placements = {
                path: placement(
                    'episode', season=1, episode=number, episode_count=1
                )
                for number, path in enumerate(facts, 1)
            }
            t.renewal._rules = dict.fromkeys(facts, rule(show='x'))
            t.renewal._targets = {
                path: f'shows/x/x.s01e0{number}.mkv'
                for number, path in enumerate(facts, 1)
            }
            t.renewal._attributes = dict.fromkeys(facts, sentinel.attributes)
            t.renewal._sharers = frozenset()
            t.renewal._carryover.unkeyed = frozenset()
            t.renewal._moved = frozenset()
            t.renewal._carryover.kept_folders = frozenset()
            fields = ['value', 'verified', 'verified_on', 'carried', 'failed']
            t.renewal._carryover.video_crc32 = {
                path: Mock(spec=fields, **dict(zip(fields, row, strict=True)))
                for path, row in facts.items()
            }

            ret = t.renewal._new_infos

            t.assertEqual(ret, {'shows/x/INFO.yaml': info_file})
            items = info_file_class.call_args.args[0]
            t.assertEqual(
                [
                    (
                        item.crc32,
                        item.verified,
                        item.crc32_verified,
                        item.crc32_carried,
                        item.crc32_failed,
                    )
                    for item in items
                ],
                list(facts.values()),
            )

        with (
            t.subTest('raises the kept-folder stops after the item stops'),
            patch.object(
                type(t.renewal._carryover),
                'kept_folders',
                new_callable=PropertyMock,
                create=True,
                side_effect=ValueError('kept folders'),
            ),
        ):
            info_file_class.reset_mock()
            info_shows.reset_mock(side_effect=True)
            show.width.reset_mock()
            t.renewal.__dict__.pop('_new_infos', None)
            t.renewal._videos = ['e.mkv']
            t.renewal._new_namesakes = []
            t.renewal._carryover.leaving_files = []
            t.renewal._carryover.carried = {}
            t.renewal._placements = {
                'e.mkv': placement(
                    'episode', season=1, episode=2, episode_count=1
                ),
            }
            t.renewal._rules = {'e.mkv': rule(show='x')}
            t.renewal._targets = {'e.mkv': 'shows/x/x.s01e02.mkv'}
            t.renewal._attributes = {'e.mkv': sentinel.e}
            t.renewal._sharers = frozenset()
            t.renewal._carryover.unkeyed = frozenset()
            t.renewal._moved = frozenset()
            t.renewal._carryover.video_crc32 = defaultdict(crc32_facts)
            info_shows.side_effect = ValueError('x')

            with t.assertRaises(ValueError) as caught:
                t.renewal._new_infos

            t.assertEqual(str(caught.exception), 'kept folders')
            show.width.assert_called_once_with('shows/x')

    def test__new_namesakes(t) -> None:
        t.renewal._videos = ['a.mkv', 'b.mkv', 'c.mkv', 'd.mkv', 'e.mkv']
        with t.subTest('returns the videos of one new name in one folder'):
            t.renewal._targets = {
                'a.mkv': 'shows/x/x.s01e01.mkv',
                'b.mkv': 'shows/x/extras/x.s01e01.mkv',
                'c.mkv': 'shows/x/extras/X.S01E01.mkv',
                'd.mkv': 'shows/y/extras/x.s01e01.mkv',
                'e.mkv': 'other/x.s01e01.mkv',
            }

            ret = t.renewal._new_namesakes

            t.assertEqual(ret, [('shows/x/INFO.yaml', ['a.mkv', 'b.mkv'])])

    def test__kept_namesakes(t) -> None:
        info = 'shows/x/INFO.yaml'
        t.renewal._videos = ['in/a.mkv']
        t.renewal._kept_names = {('shows/x', 'a.mkv'): ['shows/x/a.mkv']}
        for name, kind, target, keys, expected in (
            ('returns an extra with the key of a kept video',
             'extra', 'shows/x/extras/a.mkv', {'a.mkv'},
             [(info, 'in/a.mkv', 'shows/x/a.mkv')]),
            ('leaves out an extra under the key of its folder',
             'extra', 'shows/x/extras/a.mkv', {'extras'}, []),
            ('leaves out an episode',
             'episode', 'shows/x/s01/a.mkv', {'a.mkv'}, []),
            ('leaves out a video at the path of the kept video',
             'movie', 'shows/x/a.mkv', {'a.mkv'}, []),
            ('leaves out a video of another name',
             'extra', 'shows/x/extras/b.mkv', {'b.mkv'}, []),
            ('leaves out a video outside the libraries',
             'extra', 'other/a.mkv', set(), []),
        ):  # fmt: skip
            with t.subTest(name):
                t.renewal.__dict__.pop('_kept_namesakes', None)
                t.renewal._placements = {'in/a.mkv': placement(kind)}
                t.renewal._targets = {
                    'in/a.mkv': target,
                    'shows/x/a.mkv': 'shows/x/a.mkv',
                }
                t.renewal._new_infos = {info: Mock(spec=['keys'], keys=keys)}

                ret = t.renewal._kept_namesakes

                t.assertEqual(ret, expected)

    def test__new_name(t) -> None:
        for name, target, expected in (
            ('a path in a library', 'shows/x/s01/a.mkv', ('shows/x', 'a.mkv')),
            ('a path outside the libraries', 'other/a.mkv', ('', 'a.mkv')),
        ):
            with t.subTest(name):
                t.renewal._targets = {'in/b.mkv': target}
                ret = t.renewal._new_name('in/b.mkv')
                t.assertEqual(ret, expected)

    def test__kept_names(t) -> None:
        t.renewal._placements = {
            'shows/x/a1.mkv': placement('keep'),
            'shows/x/a.nfo': placement('keep', extension='nfo'),
            'shows/x/b.mkv': placement('extra'),
            'other/c.mkv': placement('keep'),
        }
        t.renewal._targets = {
            'shows/x/a1.mkv': 'shows/x/a01.mkv',
            'shows/x/a.nfo': 'shows/x/a.nfo',
            'shows/x/b.mkv': 'shows/x/extras/b.mkv',
            'other/c.mkv': 'other/c.mkv',
        }

        ret = t.renewal._kept_names

        t.assertEqual(ret, {('shows/x', 'a01.mkv'): ['shows/x/a1.mkv']})

    def test__moved(t) -> None:
        with t.subTest('returns a video that the plan moves in its folder'):
            t.renewal._videos = [
                'movies/m/m.mkv',
                'shows/x/old/x.s01e01.mkv',
                'shows/x/x.s01e02.mkv',
            ]
            t.renewal._targets = {
                'movies/m/m.mkv': 'movies/m/m.en.mkv',
                'shows/x/old/x.s01e01.mkv': 'shows/x/x.s01e01.mkv',
                'shows/x/x.s01e02.mkv': 'shows/x/s01/x.s01e02.mkv',
            }

            ret = t.renewal._moved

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
            t.renewal.__dict__.pop('_moved', None)
            t.renewal._videos = ['movies/m/same.mkv']
            t.renewal._targets = {'movies/m/same.mkv': 'movies/m/same.mkv'}

            ret = t.renewal._moved

            t.assertEqual(ret, frozenset())

        with t.subTest('leaves out a video that leaves its library folder'):
            t.renewal.__dict__.pop('_moved', None)
            t.renewal._videos = ['movies/m/away.mkv']
            t.renewal._targets = {'movies/m/away.mkv': 'movies/n/n.mkv'}

            ret = t.renewal._moved

            t.assertEqual(ret, frozenset())

        with t.subTest('leaves out a video outside the libraries'):
            t.renewal.__dict__.pop('_moved', None)
            t.renewal._videos = ['staging/clip.mkv']
            t.renewal._targets = {
                'staging/clip.mkv': 'other/pack/pack.clip.mkv'
            }

            ret = t.renewal._moved

            t.assertEqual(ret, frozenset())

        with t.subTest('leaves out a file that is not a video'):
            t.renewal.__dict__.pop('_moved', None)
            t.renewal._videos = []
            t.renewal._targets = {'movies/m/m.srt': 'movies/m/m.en.srt'}

            ret = t.renewal._moved

            t.assertEqual(ret, frozenset())

        with t.subTest('returns a video that moves in a film folder'):
            t.renewal._tree = renewal.LibraryTree(
                t.listing, collections=frozenset({'x'})
            )
            t.renewal.__dict__.pop('_moved', None)
            t.renewal._videos = ['movies/x/010.0.f/f.mkv']
            t.renewal._targets = {
                'movies/x/010.0.f/f.mkv': 'movies/x/010.0.f/f.en.mkv'
            }

            ret = t.renewal._moved

            t.assertEqual(ret, frozenset({'movies/x/010.0.f/f.mkv'}))

    def test__attributes(t) -> None:
        t.renewal._carryover = Mock(spec=renewal.Carryover)
        streamed = dict.fromkeys(
            ('resolution', 'video', 'hdr', 'audio', 'languages'), 'streams'
        )
        given_by = t.renewal._carryover.given_by
        given_by.side_effect = {
            'a.mkv': streamed,
            'b.mkv': {'damaged': 'damage'},
        }.get
        t.renewal._carryover.suspects = frozenset()
        facts = {
            'source': 'WEB',
            'edition': '',
            'group': 'GRP',
            'claims': {},
        }
        t.renewal._placements = {
            'a.mkv': placement('episode', facts=facts),
            'b.mkv': placement('movie', facts=facts),
        }
        t.renewal._videos = ['a.mkv', 'b.mkv']
        t.renewal._damage_of = {'b.mkv': 'truncated'}
        stream = Mock(
            spec=[
                'resolution', 'video', 'hdr', 'audio',
                'languages',
            ],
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
            t.renewal._carryover.old_entries = {}

            ret = t.renewal._attributes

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
            vars(t.renewal).pop('_attributes')
            t.renewal._carryover.old_entries = {'a.mkv': old, 'b.mkv': old}

            ret = t.renewal._attributes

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
            vars(t.renewal).pop('_attributes')
            t.renewal._carryover.old_entries = {'a.mkv': old, 'b.mkv': old}
            t.renewal._placements['a.mkv'] = placement(
                'episode', facts=facts | {'source': ''}
            )
            t.renewal._videos = ['a.mkv', 'b.mkv']
            given_by.side_effect = {
                'a.mkv': streamed | {'source': 'rule', 'group': 'rule'},
                'b.mkv': {'damaged': 'damage'},
            }.get

            ret = t.renewal._attributes

            t.assertEqual(
                ret['a.mkv'],
                {
                    'resolution': '1080p', 'source': '', 'video': 'AVC',
                    'hdr': '', 'audio': 'AAC 2.0', 'languages': 'en',
                    'edition': 'old', 'group': 'GRP', 'damaged': 'old',
                },
            )  # fmt: skip

        with t.subTest('clears a carried suspect value that passes'):
            vars(t.renewal).pop('_attributes')
            t.renewal._placements = {
                'a.mkv': placement('episode', facts=facts),
            }
            t.renewal._videos = ['a.mkv']
            t.renewal._carryover.old_entries = {
                'a.mkv': old | {'damaged': 'suspect'}
            }
            t.renewal._carryover.suspects = frozenset({'a.mkv'})
            given_by.side_effect = {'a.mkv': {}}.get

            ret = t.renewal._attributes

            t.assertEqual(ret, {'a.mkv': old | {'damaged': ''}})

        with t.subTest('an unreadable row and a cleared record give way'):
            vars(t.renewal).pop('_attributes')
            t.renewal._placements = {
                'a.mkv': placement('episode', facts=facts),
                'b.mkv': placement('movie', facts=facts),
            }
            t.renewal._videos = ['a.mkv', 'b.mkv']
            t.renewal._carryover.old_entries = {'a.mkv': old, 'b.mkv': old}
            given_by.side_effect = {
                'a.mkv': {'damaged': 'damage'},
                'b.mkv': {},
            }.get
            t.renewal._damage_of = {}

            ret = t.renewal._attributes

            t.assertEqual(
                ret,
                {'a.mkv': old | {'damaged': ''}, 'b.mkv': old},
            )

    @patch.object(
        InfoRenewal,
        '_new_infos',
        new={'shows/x/INFO.yaml': Mock(spec=['text'], text='text')},
    )
    def test__info_texts(t) -> None:
        ret = t.renewal._info_texts
        t.assertEqual(ret, {'shows/x/INFO.yaml': 'text'})

    @patch.object(InfoRenewal, '_info_texts', new_callable=PropertyMock)
    def test__info_files(t, info_texts: PropertyMock) -> None:
        with t.subTest('returns the text of each new file'):
            info_texts.return_value = {'shows/x/INFO.yaml': 'text'}
            t.renewal._kept_namesakes = []

            ret = t.renewal.info_files

            t.assertEqual(ret, {'shows/x/INFO.yaml': 'text'})

        for kind, key in (('extra', 'name'), ('movie', 'label')):
            with t.subTest('raises ValueError for a kept namesake', kind=kind):
                t.renewal.__dict__.pop('info_files', None)
                t.renewal._placements = {'a\tb.mkv': placement(kind)}
                t.renewal._kept_namesakes = [
                    ('shows/y\tz/INFO.yaml', 'a\tb.mkv', 'shows/y\tz/c.mkv')
                ]

                with t.assertRaises(ValueError) as caught:
                    t.renewal.info_files

                t.assertEqual(
                    str(caught.exception),
                    "files of one name in 'shows/y\\tz/INFO.yaml': "
                    "'a\\tb.mkv', "
                    "'shows/y\\tz/c.mkv'; the plan keeps the second file; "
                    'give '
                    f'the first a rule with the key {key}',
                )

        with t.subTest('raises the stop of a text first'):
            t.renewal.__dict__.pop('info_files', None)
            stop = ValueError('stop of a text')
            info_texts.side_effect = stop
            t.renewal._kept_namesakes = [
                ('shows/x/INFO.yaml', 'a.mkv', 'shows/x/b.mkv')
            ]

            with t.assertRaises(ValueError) as caught:
                t.renewal.info_files

            t.assertIs(caught.exception, stop)

    @patch.object(
        InfoRenewal,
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
        ret = t.renewal.crc32_dates
        t.assertEqual(
            ret, [('shows/x/INFO.yaml', '1999-01-01', {'2001-02-03': 1})]
        )

    @patch.object(renewal, 'range_key', autospec=True, return_value='the line')
    def test__info_item(t, range_key: Mock) -> None:
        placed = placement('episode', season=1, episode=2, episode_count=1)
        t.renewal._placements = {'more.mkv': placed, 'equal.mkv': placed}
        t.renewal._rules = dict.fromkeys(t.renewal._placements, rule(show='x'))
        t.renewal._shows = {'x': Mock(spec=['width'])}
        t.renewal._shows['x'].width.return_value = 3
        t.renewal._tree = Mock(spec=['place'])
        t.renewal._tree.place.return_value = Mock(spec=['sub'], sub='')
        t.renewal._attributes = {
            path: {'group': 'GRP'} for path in t.renewal._placements
        }
        t.renewal._sharers = frozenset()
        t.renewal._moved = frozenset()
        t.renewal._carryover = Mock(spec=renewal.Carryover)
        t.renewal._carryover.video_crc32 = defaultdict(crc32_facts)
        t.renewal._carryover.unkeyed = frozenset()
        t.renewal._carryover.episode_counts = {'more.mkv': 3}
        for path, expected in (
            ('more.mkv', {'group': 'GRP', 'episodes': 'the line'}),
            ('equal.mkv', {'group': 'GRP'}),
        ):
            with t.subTest(path):
                ret = t.renewal._info_item(path, 'shows/x/x.s01e002.mkv')

                t.assertEqual(ret.attributes, expected)

        range_key.assert_called_once_with((1, 2), (1, 4), (3, 3))

    @patch(f'{SRC}.InfoRenewal._episode_range', autospec=True)
    def test__kept_entries(t, _episode_range: Mock) -> None:
        old, held = '  a:\n    group: OLD', '  a:\n    episodes: held'
        t.renewal._tree = Mock(spec=['place'])
        t.renewal._tree.place.side_effect = lambda path: Mock(
            spec=['folder'], folder=path.rpartition('/')[0]
        )
        for label, path, key, entry, line, expected in (
            ('a line under the old key', 'x/a.mkv', 'a.mkv', old, 'range',
             f'{old}\n    episodes: range'),
            ('a line under the new key', 'y/a.mkv', 'b.mkv', old, 'range',
             f'{old}\n    episodes: range'),
            ('no line for a name of each episode', 'x/a.mkv', 'a.mkv', old,
             '', old),
            ('the line of the entry', 'x/a.mkv', 'a.mkv', held, 'range', held),
        ):  # fmt: skip
            with t.subTest(label):
                _episode_range.return_value = line
                t.renewal._carryover = Mock(
                    spec=['carried', 'carried_entries'],
                    carried={path: 'x/b.mkv', 'x/c.mkv': 'z/c.mkv'},
                    carried_entries={'x': {key: entry, 'd.mkv': 'd'}},
                )

                ret = t.renewal._kept_entries('x')

                t.assertEqual(ret, {key: expected, 'd.mkv': 'd'})
                _episode_range.assert_called_with(t.renewal, path, 'x/b.mkv')

        with t.subTest('a folder without a kept entry'):
            t.renewal._carryover = Mock(
                spec=['carried', 'carried_entries'],
                carried={},
                carried_entries={},
            )

            ret = t.renewal._kept_entries('y')

            t.assertEqual(ret, {})

    @patch(f'{SRC}.range_key', autospec=True)
    def test__episode_range(t, range_key: Mock) -> None:
        show = Mock(spec=['width'])
        show.width.return_value = 3
        t.renewal._shows = {'x': show}
        t.renewal._rules = {'a.mkv': Mock(spec=['show'], show='x')}
        t.renewal._placements = {
            'a.mkv': Mock(spec=['season', 'episode'], season=1, episode=4)
        }
        t.renewal._carryover = Mock(
            spec=['episode_counts'], episode_counts={'a.mkv': 2}
        )

        with t.subTest('a name that states fewer episodes'):
            ret = t.renewal._episode_range('a.mkv', 'shows/x/s1/b.mkv')

            t.assertEqual(ret, range_key.return_value)
            range_key.assert_called_once_with((1, 4), (1, 5), (3, 3))
            show.width.assert_called_once_with('shows/x/s1')

        with t.subTest('a name that states each episode'):
            ret = t.renewal._episode_range('c.mkv', 'shows/x/s1/c.mkv')

            t.assertEqual(ret, '')

    @patch.object(
        InfoRenewal,
        '_new_infos',
        new={
            f'shows/{name}/INFO.yaml': Mock(
                spec=['valueless_count'], valueless_count=count
            )
            for name, count in (('x', 2), ('y', 0), ('z', 1))
        },
    )
    def test_valueless_count(t) -> None:
        ret = t.renewal.valueless_count
        t.assertEqual(ret, 3)

    def test__damage_of(t) -> None:
        t.damage.reasons = {
            'a.mkv': 'truncated',
            'b.mkv': 'suspect',
            'c.mkv': 'suspect',
        }
        t.renewal._overruled = {
            'a.mkv': False,
            'b.mkv': True,
            'c.mkv': False,
        }.get

        ret = t.renewal._damage_of

        t.assertEqual(ret, {'a.mkv': 'truncated', 'c.mkv': 'suspect'})

import re
from unittest import TestCase
from unittest.mock import Mock, PropertyMock, call, patch

from video_library.placement import (
    Media,
    Placement,
    Rule,
    Show,
    StagedCopy,
    _episode_numbers,
    _words,
    episode_codes,
    episode_folder,
    extra_path,
    follows_code,
    is_text_subtitle,
    other_target,
    subtitle_tags,
)

PLACEMENT_FACTS = [
    'kind', 'season', 'episode', 'episode_count', 'title', 'extra_name',
    'held_path',
    'film_folder',
    'part',
]  # fmt: skip


def rule(**fields: object) -> Rule:
    """Return a catalog rule with the given fields."""
    return Rule(**({'match': re.compile('^')} | fields))


class PlacementTests(TestCase):
    """Unit tests for video_library.placement.Placement."""

    def setUp(t) -> None:
        t.placement = Placement(
            'Show/Show.S01E02.1080p.mkv',
            rule(show='x'),
            # Default: video_stem='',
            # Default: movie_nfo=False,
            # Default: listed_videos=frozenset(),
            # Default: ass_script=False,
            # Default: new_video_stem='',
        )

    def test_kind(t) -> None:
        for path, fields, expected in (
            ('Junk/a.mkv', {'action': 'delete'}, 'delete'),
            ('Junk/a.mkv', {'action': 'remove'}, 'remove'),
            ('Keep/k.mkv', {'action': 'keep'}, 'keep'),
            ('late/show.s01e02-thumb.jpg', {'show': 'x'}, 'thumb'),
            (
                'late/show.s01e02-www.x.example-thumb.jpg',
                {'show': 'x'},
                'remove',
            ),
            ('Keep/k.en.srt', {'action': 'keep'}, 'keep'),
            ('Keep/k-poster.jpg', {'action': 'keep', 'movie': 'k'}, 'keep'),
            ('Keep/INFO.yaml', {'action': 'keep'}, 'keep'),
            ('Show/notes.txt', {'show': 'x', 'readme': True}, 'readme'),
            ('.0a1b.parts', None, 'remove'),
            ('Film/release.nfo', None, 'remove'),
            ('s/folder.jpg', {'movie': 'm'}, 'unplanned'),
            ('Film/release.sfv', None, 'remove'),
            ('Pack/pack_meta.xml', None, 'remove'),
            ('Film/www.x.example.txt', None, 'remove'),
            ('Film/www.Site.MX.jpg', None, 'remove'),
            ('Film/Added From www.x.example.txt', None, 'remove'),
            ('Film/a_www.x.example.txt', None, 'remove'),
            ('Film/x.www.x.example.txt', None, 'remove'),
            ('Film/awww.x.example.txt', None, 'unplanned'),
            ('Film/xsite.txt', None, 'unplanned'),
            ('Film/\u00e9www.x.example.txt', None, 'unplanned'),
            ('Film/\u0436www.x.example.txt', None, 'unplanned'),
            ('Film/\u0661www.x.example.txt', None, 'unplanned'),
            ('Film/Subs/2_English.srt', None, 'subtitle'),
            ('Film/Film.idx', None, 'subtitle'),
            ('Film/Film.smi', None, 'subtitle'),
            ('Film/Film-poster.jpg', {'movie': 'film.2001'}, 'artwork'),
            ('Film/.actors/Some_Name.jpg', {'movie': 'film.2001'}, 'artwork'),
            ('Show/poster.jpg', {'show': 'x'}, 'artwork'),
            ('Show/S1/Season01-Poster.JPG', {'show': 'x'}, 'artwork'),
            ('Show/cover.jpg', {'show': 'x'}, 'unplanned'),
            ('Show/.actors/Some_Name.jpg', {'show': 'x'}, 'artwork'),
            ('Show/S1/.actors/Some_Name.png', {'show': 'x'}, 'artwork'),
            ('Pack/a.mp4', {'other': 'other/pack'}, 'other'),
            ('Pack/Book One.pdf', {'other': 'other/pack'}, 'file'),
            ('Pack/Sample.pdf', {'other': 'other/pack'}, 'unplanned'),
            ('Pack/www.x.example.txt', {'other': 'other/pack'}, 'remove'),
            ('Pack/a.en.srt', {'other': 'other/pack'}, 'subtitle'),
            (
                'Pack/NOTES.txt',
                {'readme': True, 'other': 'other/pack'},
                'readme',
            ),
            (
                'late/show.s01e02-thumb.jpg',
                {'show': 'x', 'other': 'o'},
                'thumb',
            ),
            ('Show/Clip.mkv', {'show': 'x', 'extra': True}, 'extra'),
            (
                'shows/x/extras/poster.jpg',
                {'show': 'x', 'extra': True, 'rest': 'remove'},
                'extra_file',
            ),
            (
                'movies/c/f1/extras/A.pdf',
                {'collection': 'c', 'extra': True},
                'extra_file',
            ),
            (
                'shows/x/extras/a-thumb.jpg',
                {'show': 'x', 'extra': True},
                'extra_file',
            ),
            (
                'shows/x/extras/.nomedia',
                {'show': 'x', 'extra': True},
                'extra_file',
            ),
            ('shows/x/extras/a.srt', {'show': 'x', 'extra': True}, 'subtitle'),
            ('shows/x/extras/a.mkv', {'show': 'x', 'extra': True}, 'extra'),
            ('shows/x/extras/a.sfv', {'show': 'x', 'extra': True}, 'remove'),
            (
                'shows/x/extras/www.a.txt',
                {'show': 'x', 'extra': True},
                'remove',
            ),
            (
                'shows/x/extras/INFO.yaml',
                {'show': 'x', 'extra': True, 'rest': 'remove'},
                'unplanned',
            ),
            (
                'shows/x/extras/Info.YAML',
                {'show': 'x', 'extra': True},
                'unplanned',
            ),
            ('shows/x/extras/a.pdf', {'show': 'x'}, 'unplanned'),
            ('shows/x/a.pdf', {'show': 'x', 'extra': True}, 'unplanned'),
            ('extras/a.pdf', {'show': 'x', 'extra': True}, 'unplanned'),
            ('New/empty.show.mkv', {'show': ''}, 'unplanned'),
            ('New/extra.mkv', {'extra': True}, 'unplanned'),
            ('New/film.extra.mkv', {'movie': 'm', 'extra': True}, 'extra'),
            (
                'movies/m/extras/a-poster.jpg',
                {'movie': 'm', 'extra': True},
                'extra_file',
            ),
            (
                'movies/m/extras/more/a.pdf',
                {'movie': 'm', 'extra': True},
                'extra_file',
            ),
            ('New/c.extra.mkv', {'collection': 'c', 'extra': True}, 'extra'),
            ('Film/Film.mkv', {'movie': 'film.2001'}, 'movie'),
            ('New/x.txt', {'movie': 'm', 'rest': 'remove'}, 'remove'),
            ('New/x.en.vtt', {'movie': 'm', 'rest': 'remove'}, 'remove'),
            ('New/x.mkv', {'movie': 'm', 'rest': 'remove'}, 'movie'),
            ('New/x.en.srt', {'movie': 'm', 'rest': 'remove'}, 'subtitle'),
            ('New/y.mkv', {'rest': 'remove'}, 'unplanned'),
            ('New/INFO.yaml', {'movie': 'm', 'rest': 'remove'}, 'unplanned'),
            ('New/info.yaml', {'movie': 'm', 'rest': 'remove'}, 'unplanned'),
            ('New/Info.YAML', {'movie': 'm', 'rest': 'remove'}, 'unplanned'),
            ('Show/Show.S01E01.mkv', {'show': 'x'}, 'episode'),
            ('Show/Show.S01E01.m4v', {'show': 'x'}, 'episode'),
            ('Show/Show.S01E01.wmv', {'show': 'x'}, 'episode'),
            ('Show/Show.S01E01.ts', {'show': 'x'}, 'episode'),
            ('Film/Film.flv', {'movie': 'film.2001'}, 'movie'),
            ('shows/x/extras/.nomedia', None, 'keep'),
            ('Show/Show.S01E01.mkv', None, 'unplanned'),
            ('Film/cover.jpg', {'movie': 'film.2001'}, 'unplanned'),
            ('New/x/extras/.nomedia', None, 'unplanned'),
            ('shows/y/.nomedia', {'show': 'y'}, 'unplanned'),
        ):
            with t.subTest(path):
                t.placement._path = path
                t.placement._rule = rule(**fields) if fields else None

                ret = t.placement.kind

                t.assertEqual(ret, expected)

        with t.subTest('returns image for a follower under other'):
            t.placement._path = 'Pack/a.jpg'
            t.placement._rule = rule(other='other/pack')
            t.placement._listed_videos = frozenset({'Pack/a'})

            ret = t.placement.kind

            t.assertEqual(ret, 'image')

        for path, expected in (
            ('shows/x/extras/a-thumb.jpg', 'thumb'),
            ('shows/x/extras/a.art.jpg', 'image'),
        ):
            with t.subTest('returns the kind of a follower', path=path):
                t.placement._path = path
                t.placement._rule = rule(show='x', extra=True)
                t.placement._listed_videos = frozenset({'shows/x/extras/a'})

                ret = t.placement.kind

                t.assertEqual(ret, expected)

        for path, fields, expected in (
            ('New/a-thumb.jpg', {}, 'image'),
            ('New/a-poster.jpg', {}, 'image'),
            ('New/a-poster.jpg', {'show': 'x'}, 'image'),
            ('New/www.x.example-thumb.jpg', {}, 'image'),
            ('movies/m/extras/a-thumb.jpg', {}, 'image'),
            ('New/b-poster.jpg', {}, 'unplanned'),
            ('New/poster.jpg', {'show': 'x'}, 'unplanned'),
            ('New/.actors/Some_Name.jpg', {}, 'artwork'),
        ):
            with t.subTest('places no film artwork', path=path, fields=fields):
                t.placement._path = path
                t.placement._rule = rule(movie='m', extra=True, **fields)
                t.placement._listed_videos = frozenset(
                    {'New/a', 'New/www.x.example', 'movies/m/extras/a'}
                )

                ret = t.placement.kind

                t.assertEqual(ret, expected)

        for fields in ({'show': 'x'}, {'collection': 'c'}):
            with t.subTest('leaves out a poster of an extra', fields=fields):
                t.placement._path = 'New/a-poster.jpg'
                t.placement._rule = rule(extra=True, **fields)
                t.placement._listed_videos = frozenset({'New/a'})

                ret = t.placement.kind

                t.assertEqual(ret, 'unplanned')

        with t.subTest('returns nfo for a movie .nfo file'):
            t.placement._path = 'Film/film.one.nfo'
            t.placement._rule = rule(
                movie='film.one', collection='x', order='010.0'
            )
            t.placement._movie_nfo = True

            ret = t.placement.kind

            t.assertEqual(ret, 'nfo')

        for path, fields, expected in (
            ('Show/Season 1/TVShow.NFO', {'show': 'x'}, 'tvshow'),
            ('Film/tvshow.nfo', {'movie': 'f'}, 'nfo'),
            ('shows/x/extras/TVShow.NFO', {'show': 'x', 'extra': True},
             'extra_file'),
            ('shows/x/extras/a.nfo', {'show': 'x', 'extra': True}, 'nfo'),
            ('shows/x/extras/tvshow.nfo', {'show': 'x'}, 'tvshow'),
            ('New/extras/tvshow.nfo', {'show': 'x', 'extra': True}, 'tvshow'),
        ):  # fmt: skip
            with t.subTest('returns the kind of a Kodi .nfo file', path=path):
                t.placement._path = path
                t.placement._rule = rule(**fields)
                t.placement._movie_nfo = True

                ret = t.placement.kind

                t.assertEqual(ret, expected)

        with t.subTest('returns the kind of the README.md of a folder'):
            t.placement._path = 'shows/x/README.md'
            t.placement._rule = rule(show='y', rest='remove')
            t.placement._movie_nfo = False

            ret = t.placement.kind

            t.assertEqual(ret, 'folder_readme')

        for fields in ({}, {'movie': 'f'}):
            with t.subTest(
                'returns the kind of the README.md of a collection',
                fields=fields,
            ):
                t.placement._path = 'movies/c/README.md'
                t.placement._rule = rule(
                    collection='c', rest='remove', **fields
                )

                ret = t.placement.kind

                t.assertEqual(ret, 'collection_readme')

        with t.subTest('returns the action of a rule of a movie .nfo file'):
            t.placement._path = 'Film/film.one.nfo'
            t.placement._rule = rule(action='remove')
            t.placement._movie_nfo = True

            ret = t.placement.kind

            t.assertEqual(ret, 'remove')

        for path, fields, expected in (
            (
                'x/film.one-www.x.example-poster.jpg',
                {'movie': 'f.2001'},
                'artwork',
            ),
            (
                'x/film.one-www.x.example-poster.jpg',
                {'action': 'remove'},
                'remove',
            ),
            ('x/film.one-www.x.example-thumb.jpg', {'show': 'x'}, 'thumb'),
            (
                'x/film.one-www.x.example-sample.jpg',
                {'movie': 'f.2001'},
                'remove',
            ),
            ('x/.actors/www.site-poster.jpg', {'movie': 'f.2001'}, 'remove'),
        ):
            with t.subTest(f'{path} {fields} beside its video'):
                t.placement._path = path
                t.placement._rule = rule(**fields)
                t.placement._movie_nfo = False
                t.placement._listed_videos = frozenset(
                    {'x/film.one-www.x.example', 'x/.actors/www.site'}
                )

                ret = t.placement.kind

                t.assertEqual(ret, expected)

        for path, fields, expected in (
            ('x/f.one.jpg', {'movie': 'f.2001'}, 'image'),
            ('x/f.one_art.jpg', {'show': 'x'}, 'image'),
            ('x/f.one-www.x.example.jpg', {'movie': 'f.2001'}, 'remove'),
            ('x/f.one-thumb.jpg', {'show': 'x'}, 'thumb'),
            ('x/f.one-poster.jpg', {'movie': 'f.2001'}, 'artwork'),
            ('x/f.one-poster.jpg', {'show': 'x'}, 'unplanned'),
            ('x/f.jpg', {'movie': 'f.2001'}, 'unplanned'),
            ('x/f.one.extras/a.jpg', {'movie': 'f.2001'}, 'unplanned'),
            ('x/f.one-Thumb.jpg', {'show': 'x'}, 'thumb'),
            ('x/f.one-Thumb.jpg', {'movie': 'f'}, 'unplanned'),
            ('x/f.one-fanart1.jpg', {'show': 'x'}, 'image'),
            ('x/f.one-fanart1.jpg', {'movie': 'f'}, 'image'),
            ('late/f.two-fanart1.jpg', {'movie': 'f'}, 'artwork'),
            ('late/f.two-poster1.jpg', {'movie': 'f'}, 'unplanned'),
            ('late/Fanart12.jpg', {'show': 'x'}, 'artwork'),
            ('x/.actors/A.tbn', {'show': 'x'}, 'artwork'),
            ('x/.actors/A.TBN', {'movie': 'f'}, 'artwork'),
            ('x/.actors/www.a.tbn', {'movie': 'f'}, 'remove'),
            ('x/poster.tbn', {'show': 'x'}, 'unplanned'),
        ):
            with t.subTest(f'{path} {fields} beside the video f.one'):
                t.placement._path = path
                t.placement._rule = rule(**fields)
                t.placement._movie_nfo = False
                t.placement._listed_videos = frozenset({'x/f.one'})

                ret = t.placement.kind

                t.assertEqual(ret, expected)

        with t.subTest('an image with www. after a dot beside its video'):
            t.placement._path = 'x/f1.www.2001.jpg'
            t.placement._rule = rule(movie='f1.2001')
            t.placement._movie_nfo = False
            t.placement._listed_videos = frozenset({'x/f1.www.2001'})

            ret = t.placement.kind

            t.assertEqual(ret, 'remove')

    def test_season(t) -> None:
        for path, fields, expected in (
            ('Show/Show.S01E02.1080p.mkv', {}, 1),
            ('Show/Show.S01E02.1080p.mkv', {'season': 0}, 0),
            ('Show/Show Season 3 - 02.mkv',
             {'pattern': re.compile(r'Season (?P<season>\d+)')}, 3),
            ('Show/Show - 02.mkv', {}, None),
        ):  # fmt: skip
            with t.subTest(path):
                t.placement._path = path
                t.placement._rule = rule(show='x', **fields)

                ret = t.placement.season

                t.assertEqual(ret, expected)

    def test_episode(t) -> None:
        for path, fields, expected in (
            ('Show/Show.S01E02.1080p.mkv', {}, 2),
            ('Show/Show.S01E02.1080p.mkv', {'episode': 9}, 9),
            ('Show/Show - 3 [ABCDEF12].mkv', {'episode_offset': 4}, 7),
            ('Show/Show Short 5 of 7.mp4',
             {'pattern': re.compile(r'Short (?P<episode>\d+) of')}, 5),
            ('Show/Show Special.mkv', {}, None),
        ):  # fmt: skip
            with t.subTest(path):
                t.placement._path = path
                t.placement._rule = rule(show='x', **fields)

                ret = t.placement.episode

                t.assertEqual(ret, expected)

    def test_episode_count(t) -> None:
        for path, fields, expected in (
            ('Show/Show.S01E01E02.mkv', None, 2),
            ('Show/Show.S01E03.mkv', {}, 1),
            ('Show/Show.S01E04E05.mkv', {'episode_count': 1}, 1),
            ('Show/Show.S01E06.mkv', {'episode_count': 2}, 2),
            ('Show/Show.S01E07E08.mkv', {'episode_offset': 4}, 1),
            ('Show/Show.S01E08E09.mkv', {'action': 'keep'}, 2),
            ('Show/Show.S01E10E11.mkv', {'action': 'remove'}, 2),
        ):
            with t.subTest(path):
                t.placement._path = path
                t.placement._rule = (
                    None if fields is None else rule(show='x', **fields)
                )

                ret = t.placement.episode_count

                t.assertEqual(ret, expected)

    def test_old_codes(t) -> None:
        for name, path, fields, expected in (
            ('a code of 2 episodes', 'Show/Show.S01E02E03.mkv', None,
             [(1, 2), (1, 3)]),
            ('a number after the code', 'Show/Show.S01E02-720.mkv', None,
             [(1, 2)]),
            ('another code form', 'Show/Show.1x02.mkv', {}, [(1, 2)]),
            ('rule keys that renumber', 'Show/Show.S01E04.mkv',
             {'season': 2, 'episode': 7, 'episode_offset': 10,
              'episode_count': 2},
             [(1, 4)]),
            ('a pattern beside a code', 'Show/Show.S01E07.014.mkv',
             {'pattern': re.compile(r'\.(?P<episode>\d{3})$')}, [(1, 7)]),
            ('a pattern without a code', 'Show/Show.106.mkv',
             {'pattern': re.compile(r'\.(?P<season>\d)(?P<episode>\d\d)$')},
             [(1, 6)]),
            ('a number and the season of the rule', 'Show/Show - 05.mkv',
             {'season': 3}, [(3, 5)]),
            ('a number without a season', 'Show/Show - 05.mkv', None, []),
            ('a name without a number', 'Show/Show.pilot.mkv',
             {'season': 1, 'episode': 1}, []),
        ):  # fmt: skip
            with t.subTest(name):
                t.placement._path = path
                t.placement._rule = (
                    None if fields is None else rule(show='x', **fields)
                )

                ret = t.placement.old_codes

                t.assertEqual(ret, expected)

    def test_ruled_codes(t) -> None:
        for name, path, fields, expected in (
            ('a code without a rule', 'Show/Show.S01E02E03.mkv', None,
             [(1, 2), (1, 3)]),
            ('rule keys that renumber', 'Show/Show.S01E04.mkv',
             {'season': 2, 'episode': 7, 'episode_offset': 10,
              'episode_count': 2},
             [(2, 7), (2, 8)]),
            ('a pattern beside a code', 'Show/Show.S01E07.014.mkv',
             {'pattern': re.compile(r'\.(?P<episode>\d{3})$')}, [(1, 14)]),
            ('a name without a number', 'Show/Show.pilot.mkv',
             {'season': 1, 'episode': 1}, [(1, 1)]),
            ('a number without a season', 'Show/Show - 05.mkv', None, []),
            ('a season without a number', 'Show/Show.pilot.mkv',
             {'season': 1}, []),
        ):  # fmt: skip
            with t.subTest(name):
                t.placement._path = path
                t.placement._rule = (
                    None if fields is None else rule(show='x', **fields)
                )

                ret = t.placement.ruled_codes

                t.assertEqual(ret, expected)

    def test_title(t) -> None:
        for path, fields, expected in (
            ('Show/Show.S01E02.Two.Words.1080p.mkv', {}, 'two.words'),
            ('Show/Show Short 5 of 7 - Some Name.mp4',
             {'pattern': re.compile(r'of \d+ - (?P<title>.+)')},
             'some.name'),
            ('Show/Show.S01E03.Old.Words.1080p.mkv',
             {'title': 'Rule Title'}, 'rule.title'),
            ('Show/Show Short 6 of 7 - Pattern Name.mp4',
             {'pattern': re.compile(r'of \d+ - (?P<title>.+)'),
              'title': 'Rule Title'},
             'rule.title'),
            ('Show/Show.S01E04.Cleared.Words.1080p.mkv', {'title': ''}, ''),
        ):  # fmt: skip
            with t.subTest(path):
                t.placement._path = path
                t.placement._rule = rule(show='x', **fields)

                ret = t.placement.title

                t.assertEqual(ret, expected)

    def test_title_from_name(t) -> None:
        for path, fields, expected in (
            ('Show/Show.S01E02.Two.Words.mkv', {}, True),
            ('Show/Show.S01E03.Old.mkv', {'title': 'Rule Title'}, False),
            ('Show/Show.S01E04.Cleared.mkv', {'title': ''}, False),
            ('Show/Show Short 5 of 7 - Some Name.mp4',
             {'pattern': re.compile(r'of \d+ - (?P<title>.+)')}, False),
        ):  # fmt: skip
            with t.subTest(path):
                t.placement._path = path
                t.placement._rule = rule(show='x', **fields)

                ret = t.placement._title_from_name

                t.assertEqual(ret, expected)

    def test_title_holds_label(t) -> None:
        for path, fields, expected in (
            ('Show/Show.S01E01.En.Pilot.mkv', {'label': 'en'}, True),
            ('Show/Show.S01E01.Pilot.En.mkv', {'label': 'en'}, True),
            ('Show/Show.S01E01.En.mkv', {'label': 'en'}, True),
            ('Show/Show.S01E01.Extended.Pilot.mkv', {'label': 'extended'},
             True),
            ('Show/Show.S01E01.Pilot.En.mkv', {'label': 'en.long.cut'}, True),
            ('Show/Show.S01E01.Pilot.En.Long.mkv', {'label': 'en.long.cut'},
             True),
            ('Show/Show.S01E01.En.Pilot.mkv', {'label': 'en.long.cut'}, False),
            ('Show/Show.S01E01.Pilot.Cut.mkv', {'label': 'en.long.cut'},
             False),
            ('Show/Show.S01E01.Pilot.Open.mkv', {'label': 'en.long.cut'},
             False),
            ('Show/Show.S01E01.English.Pilot.mkv', {'label': 'en'}, False),
            ('Show/Show.S01E01.1080p.WEB-DL.mkv', {'label': '1080p'}, False),
            ('Show/Show.S01E01.En.Pilot.mkv',
             {'label': 'en', 'title': 'Pilot'}, False),
            ('Show/Show.S01E01.En.Pilot.mkv', {}, False),
        ):  # fmt: skip
            with t.subTest(path, **fields):
                t.placement._path = path
                t.placement._rule = rule(show='x', **fields)

                ret = t.placement.title_holds_label

                t.assertEqual(ret, expected)

    def test_label_reads_as_part(t) -> None:
        for label, expected in (
            ('cd1', True),
            ('cda', True),
            ('cd3', True),
            ('part2', True),
            ('part.3', True),
            ('part.b', True),
            ('disc.a', True),
            ('disk2', True),
            ('pt1', True),
            ('dvd.1080p', True),
            ('extended.dvd.b.cut', True),
            ('', False),
            ('pt', False),
            ('extended', False),
            ('3d.hsbs', False),
            ('pt.br', False),
            ('ptbr', False),
            ('pt.dubbed', False),
            ('dvd.commentary', False),
            ('dvd.directors.cut', False),
            ('concept.art', False),
            ('pt.3d.hsbs', False),
            ('dvd.3d.hsbs', False),
        ):
            with t.subTest(label=label):
                t.placement._rule = rule(movie='m', label=label)
                ret = t.placement.label_reads_as_part
                t.assertIs(ret, expected)

    def test_title_holds_part(t) -> None:
        for path, fields, expected in (
            ('Show/Show.S01E01.Tale.CD1.mkv', {'part': 1}, True),
            ('Show/Show.S01E01.CD1.mkv', {'part': 1}, True),
            ('Show/Show.S01E01.Part.2.Tale.mkv', {'part': 1}, True),
            ('Show/Show.S01E01.Tale.mkv', {'part': 1}, False),
            ('Show/Show.S01E01.Tale.CD1.mkv', {'part': 1, 'title': 'Tale'},
             False),
            ('Show/Show.S01E01.Tale.CD1.mkv', {}, False),
        ):  # fmt: skip
            with t.subTest(path, **fields):
                t.placement._path = path
                t.placement._rule = rule(show='x', **fields)

                ret = t.placement.title_holds_part

                t.assertIs(ret, expected)

    def test_title_holds_code(t) -> None:
        for path, fields, expected in (
            ('Show/Show.S01E01E03.Pilot.mkv', {}, True),
            ('Show/Show.S01E1E2.Pilot.mkv', {}, True),
            ('Show/Show.S01E01E03E04.Pilot.mkv', {}, True),
            ('Show/Show.S01E01E03.Some.Title.1080p.WEB-DL.x264-GRP.mkv', {},
             True),
            ('Show/Show.S01E01.S01E02.Pilot.mkv', {}, True),
            ('Show/Show.S01E01.Pilot.S02E01.More.mkv', {}, True),
            ('Show/Show.S01E01.E2.mkv', {}, True),
            ('Show/Show.S01E01E02.Pilot.mkv', {}, False),
            ('Show/Show.S00E01E02E03.Pilot.mkv', {}, False),
            ('Show/Show.S01E01.Ep2.Pilot.mkv', {}, False),
            ('Show/Show.S01E01.The2e3.mkv', {}, False),
            ('Show/Show.S01E01.S01E02x.mkv', {}, False),
            ('Show/Show.S01E01.2e3.mkv', {}, False),
            ('Show/Show.S01E01.E03-Title.mkv', {}, False),
            ('Show/Show.S01E01.Pilot-S01E02.More.mkv', {}, False),
            ('Show/Show.S01E01E03.Pilot.mkv',
             {'pattern': re.compile(r'Show\.S01E01E03\.(?P<title>.+)')},
             False),
            ('Show/Show.S01E01E03.Pilot.mkv', {'title': 'Pilot'}, False),
        ):  # fmt: skip
            with t.subTest(path, **fields):
                t.placement._path = path
                t.placement._rule = rule(show='x', **fields)

                ret = t.placement.title_holds_code

                t.assertEqual(ret, expected)

    def test__code_text(t) -> None:
        for path, expected in (
            ('Show/Show.S01E01E03.Pilot.mkv', 's0e03.pilot'),
            ('Show/Show.S01E01.Pilot.mkv', 'pilot'),
            ('Show/Show.S01E01.2e3.mkv', '2e3'),
        ):
            with t.subTest(path):
                t.placement._path = path
                t.placement._rule = rule(show='x')

                ret = t.placement._code_text

                t.assertEqual(ret, expected)

    def test_extra_name(t) -> None:
        for path, fields, expected in (
            ('Show/Show - Clean Opening 1 (Ver.2) [ABCDEF12].mkv',
             {'pattern': re.compile(r'Show - (?P<name>.+?) \[')},
             'clean.opening.1.ver.2'),
            ('Show/Show - Opening 1.mkv',
             {'pattern': re.compile(r'Show - (?P<name>.+)'), 'pad': 2},
             'opening.01'),
            ('Show/Plain Clip.mkv', {}, 'plain.clip'),
            ('Show/Show - Opening 2.mkv',
             {'pattern': re.compile(r'Show - (?P<name>.+)'),
              'name': 'Rule Name'},
             'rule.name'),
            ('Show/Stem Clip.mkv', {'name': 'Rule Name'}, 'rule.name'),
            ('Show/Padded Clip.mkv', {'name': 'Rule Name 3', 'pad': 2},
             'rule.name.03'),
        ):  # fmt: skip
            with t.subTest(path):
                t.placement._path = path
                t.placement._rule = rule(show='x', extra=True, **fields)

                ret = t.placement.extra_name

                t.assertEqual(ret, expected)

        for path, fields in (
            ('Show/\u0416.mkv', {}),
            ('Show/Clip.mkv', {'name': '---'}),
            ('Show/Clip \u0416.mkv',
             {'pattern': re.compile(r'Clip (?P<name>.+)'), 'pad': 2}),
            ('Show/\x1b.mkv', {}),
        ):  # fmt: skip
            with t.subTest('raises ValueError for an empty name', path=path):
                t.placement._path = path
                t.placement._rule = rule(show='x', extra=True, **fields)

                with t.assertRaises(ValueError) as caught:
                    t.placement.extra_name

                shown = path.replace('\x1b', r'\x1b')
                t.assertEqual(
                    str(caught.exception),
                    f"new name without a stem in the rule '^': {shown}; "
                    'rename the file by hand, or give it a rule with the key '
                    'name above each rule that fits it',
                )

    def test_held_path(t) -> None:
        for name, fields, expected in (
            ('is the old path without a name key', {}, 'x/extras/A b.mkv'),
            ('is empty with a name', {'name': 'a'}, ''),
            ('is empty with a pattern', {'pattern': re.compile('b')}, ''),
            ('is empty with a pad', {'pad': 2}, ''),
        ):
            with t.subTest(name):
                t.placement._path = 'x/extras/A b.mkv'
                t.placement._rule = rule(show='x', extra=True, **fields)

                ret = t.placement.held_path

                t.assertEqual(ret, expected)

        with t.subTest('is the old path of a file that is no video'):
            t.placement._path = 'x/extras/A b.pdf'
            t.placement._rule = rule(show='x', extra=True, name='a', pad=2)

            ret = t.placement.held_path

            t.assertEqual(ret, 'x/extras/A b.pdf')

    def test_extra_inner(t) -> None:
        for path, expected in (
            ('shows/X/extras/Book One.PDF', 'book.one.pdf'),
            ('shows/X/extras/Vol. 1/A b.pdf', 'vol.1/a.b.pdf'),
            ('movies/C/F 1/extras/A b.pdf', 'a.b.pdf'),
            ('movies/F 1/extras/More/A b.pdf', 'more/a.b.pdf'),
            ('shows/X/extras/.nomedia', '.nomedia'),
            ('shows/X/extras/.NoMedia', '.nomedia'),
            ('shows/X/extras/.DS_Store', '.DS_Store'),
            ('shows/X/extras/More/.My Notes', 'more/.My Notes'),
            ('shows/X/extras/More/.My Notes.txt', 'more/my.notes.txt'),
            ('shows/X/extras/READ ME', 'read.me'),
        ):
            with t.subTest(path):
                t.placement._path = path

                ret = t.placement.extra_inner

                t.assertEqual(ret, expected)

        extension = 'name with an extension outside a-z and 0-9'
        for path, fault, shown in (
            ('X/extras/\u0416.pdf', 'name without a stem', '\u0416.pdf'),
            ('X/extras/\x1b.pdf', 'name without a stem', r'\x1b.pdf'),
            ('X/extras/.a$', 'name without a stem', '.a$'),
            ('X/extras/.ACTORS', 'name without a stem', '.ACTORS'),
            ('X/extras/...', 'name without a stem', '...'),
            ('X/extras/---', 'name without a stem', '---'),
            ('X/extras/___/a.pdf', 'folder without a name', '___/a.pdf'),
            ('X/extras/Vol. 1 notes', extension, 'Vol. 1 notes'),
            ('X/extras/Vol.1 notes', extension, 'Vol.1 notes'),
            ('X/extras/a.$$$', extension, 'a.$$$'),
            ('X/extras/a.\x1b', extension, r'a.\x1b'),
        ):
            with t.subTest('raises ValueError for a bad name', path=path):
                t.placement._path = f'shows/{path}'

                with t.assertRaises(ValueError) as caught:
                    t.placement.extra_inner

                t.assertEqual(
                    str(caught.exception),
                    f"new {fault} in the rule '^': shows/X/extras/{shown}; "
                    'give it an action rule above each rule that fits it',
                )

        with t.subTest('escapes the pattern of the rule'):
            t.placement._path = 'shows/X/extras/---'
            t.placement._rule = rule(match=re.compile('^(?!\u2800)'))

            with t.assertRaises(ValueError) as caught:
                t.placement.extra_inner

            t.assertEqual(
                str(caught.exception),
                r"new name without a stem in the rule '^(?!\u2800)': "
                'shows/X/extras/---; give it an action rule above each rule '
                'that fits it',
            )

    def test__name_language(t) -> None:
        for path, expected in (
            ('Show/Show.S01E01.es.srt', 'es'),
            ('Film/Subs/3_English.srt', 'en'),
            ('Film/Subs/2_Eng.srt', 'en'),
            ('Film/Subs/\u0662_English.srt', ''),
            ('Show/Show.S01E01-Grp.srt', ''),
            ('Film/Subtitles/English.srt', 'en'),
            ('Film/English-SDH.srt', 'en'),
            ('Film/Subtitles/Eng SDH.srt', 'en'),
            ('Film/FRENCH-sdh.srt', 'fr'),
            ('Film/English_SDH.srt', ''),
            ('Film/English-FORCED.srt', 'en'),
            ('Film/Subs/English.sdh.srt', 'en'),
            ('Film/subtitles/Film.2001/2_Eng.singalong.sdh.srt', 'en'),
            ('Film/Subs/2_English-SDH.srt', ''),
            ('Film/Subs/WEB.sdh.srt', ''),
            ('Film/English.sdh.srt', ''),
        ):
            with t.subTest(path):
                t.placement._path = path
                t.placement._rule = rule(show='x')

                ret = t.placement._name_language

                t.assertEqual(ret, expected)

        for path, expected in (
            ('Film/Film.2001.WEB.SDH.srt', ''),
            ('Film/Film.2001.WEB-SDH.srt', ''),
            ('Film/Film.2001.it.2.sdh.srt', ''),
            ('Film/Film.2001.eng.sdh.srt', 'en'),
            ('Film/Film.2001.pt.brazil.srt', 'pt'),
            ('Film/Film.2001.pt.brazil.sdh.srt', 'pt'),
            ('Film/Film.2001_ENG.srt', 'en'),
        ):
            with t.subTest(path, video_stem='Film.2001'):
                t.placement._path = path
                t.placement._video_stem = 'Film.2001'
                t.placement._rule = rule(show='x')

                ret = t.placement._name_language

                t.assertEqual(ret, expected)

    def test_language(t) -> None:
        for path, fields, expected in (
            ('Show/Show.S01E01.srt', {'language': 'en'}, 'en'),
        ):
            with t.subTest(path):
                t.placement._path = path
                t.placement._rule = rule(show='x', **fields)

                ret = t.placement.language

                t.assertEqual(ret, expected)

        for path, fields, expected in (
            ('Film/Film.2001.English.Forced.srt', {}, 'en'),
            ('Film/Film.2001.it.forced.srt', {'language': 'ja'}, 'ja'),
        ):
            with t.subTest(path, video_stem='Film.2001'):
                t.placement._path = path
                t.placement._video_stem = 'Film.2001'
                t.placement._rule = rule(show='x', **fields)

                ret = t.placement.language

                t.assertEqual(ret, expected)

    def test_replaced_language(t) -> None:
        for path, fields, expected in (
            ('Film/Film.2001.en.forced.srt', {'language': 'de'}, 'en'),
            ('Film/Film.2001.English.srt', {'language': 'de'}, 'en'),
            ('Film/Film.2001.de.srt', {'language': 'de'}, ''),
            (
                'Film/Film.2001.en.srt',
                {'language': 'de', 'tagless': True},
                '',
            ),
            ('Film/Film.2001.srt', {'language': 'de'}, ''),
            ('Film/Film.2001.en.srt', {}, ''),
        ):
            with t.subTest(path, **fields):
                t.placement._path = path
                t.placement._video_stem = 'Film.2001'
                t.placement._rule = rule(show='x', **fields)

                ret = t.placement.replaced_language

                t.assertEqual(ret, expected)

    def test__name_role(t) -> None:
        for path, expected in (
            ('Film/English.srt', ''),
            ('Film/English-SDH.srt', 'sdh'),
            ('Film/Subtitles/Eng SDH.srt', 'sdh'),
            ('Film/FRENCH-sdh.srt', 'sdh'),
            ('Film/English-FORCED.srt', 'forced'),
            ('Film/Subtitles/English Forced.srt', ''),
            ('Film/English_SDH.srt', ''),
            ('Film/Film.en.sdh.srt', ''),
            ('Film/English-singalong.srt', ''),
            ('Film/English-\u017fdh.srt', ''),
            ('Film/Subs/English.SDH.srt', 'sdh'),
            ('Film/Subs/English.forced.srt', 'forced'),
            ('Film/Subs/English.singalong.srt', 'singalong'),
            ('Film/subtitles/Film.2001/2_Eng.singalong.sdh.srt',
             'singalong.sdh'),
            ('Film/Subs/English.commentary.srt', 'commentary'),
            ('Film/Subs/2_English-SDH.srt', ''),
            ('Film/Subs/sdh.English.srt', ''),
            ('Film/Subs/WEB.sdh.srt', ''),
            ('Film/English.sdh.srt', ''),
        ):  # fmt: skip
            with t.subTest(path):
                t.placement._path = path
                ret = t.placement._name_role
                t.assertEqual(ret, expected)

    def test_role(t) -> None:
        for path, fields, expected in (
            ('Film/English.srt', {}, ''),
            ('Film/English-SDH.srt', {}, 'sdh'),
            ('Film/Subtitles/Eng SDH.srt', None, 'sdh'),
            ('Film/English-FORCED.srt', {}, 'forced'),
            ('Film/Forced/English.srt', {'role': 'forced'}, 'forced'),
            ('Film/Plain/English-SDH.srt', {'role': ''}, ''),
        ):
            with t.subTest(path):
                t.placement._path = path
                t.placement._rule = (
                    None if fields is None else rule(show='x', **fields)
                )

                ret = t.placement.role

                t.assertEqual(ret, expected)

        for path, fields, expected in (
            ('Film/Film.2001.en.forced.srt', None, 'forced'),
            ('Film/Film.2001.EN.SDH.srt', {}, 'sdh'),
            ('Film/Plain/Film.2001.en.forced.srt', {'role': ''}, ''),
        ):
            with t.subTest(path, video_stem='Film.2001'):
                t.placement._path = path
                t.placement._video_stem = 'Film.2001'
                t.placement._rule = (
                    None if fields is None else rule(show='x', **fields)
                )

                ret = t.placement.role

                t.assertEqual(ret, expected)

    def test_region(t) -> None:
        with t.subTest('returns the region that the rule gives'):
            t.placement._rule = rule(show='x', region='latam')
            ret = t.placement.region
            t.assertEqual(ret, 'latam')

        with t.subTest('returns an empty text without a rule'):
            t.placement._rule = None
            ret = t.placement.region
            t.assertEqual(ret, '')

        for path, fields, expected in (
            ('Film/Film.2001.es.latam.srt', None, 'latam'),
            ('Film/Film.2001.pt.brazil.srt', {}, 'brazil'),
            ('Spain/Film.2001.es.latam.srt', {'region': 'spain'}, 'spain'),
        ):
            with t.subTest(path, video_stem='Film.2001'):
                t.placement._path = path
                t.placement._video_stem = 'Film.2001'
                t.placement._rule = (
                    None if fields is None else rule(show='x', **fields)
                )

                ret = t.placement.region

                t.assertEqual(ret, expected)

    def test_number(t) -> None:
        for path, expected in (
            ('Film/Film.2001.en.12.srt', 12),
            ('Film/Film.2001.en.srt', 0),
        ):
            with t.subTest(path, video_stem='Film.2001'):
                t.placement._path = path
                t.placement._video_stem = 'Film.2001'

                ret = t.placement.number

                t.assertEqual(ret, expected)

    def test_track(t) -> None:
        for path, expected in (
            ('Film/Subs/9_English.srt', 9),
            ('Film/Subs/10_English.srt', 10),
            ('Film/English.srt', 0),
            ('Film/2001.Film.en.srt', 0),
        ):
            with t.subTest(path):
                t.placement._path = path
                ret = t.placement.track
                t.assertEqual(ret, expected)

    def test_facts(t) -> None:
        for path, fields, expected in (
            (
                (
                    'Show.S01.1080p.AMZN.WEBRip.DDP5.1.x264-GRP/'
                    'Show.S01E01.1080p.WEB.h264-GRP.mkv'
                ),
                {},
                {
                    'source': 'WEB',
                    'edition': '',
                    'group': 'GRP',
                    'claims': {
                        'resolution': '1080p',
                        'video': 'AVC',
                        'audio': 'E-AC-3',
                        'channels': '5.1',
                    },
                },
            ),
            (
                'Film 2001 (1080p BluRay x265 NAME)/Film (2001).mkv',
                {'group': 'NAME', 'edition': 'Cut'},
                {
                    'source': 'BluRay',
                    'edition': 'Cut',
                    'group': 'NAME',
                    'claims': {'resolution': '1080p', 'video': 'HEVC'},
                },
            ),
            (
                'Film.2001.1080p.BluRay.x264-GRP.mkv',
                {'group': ''},
                {
                    'source': 'BluRay',
                    'edition': '',
                    'group': '',
                    'claims': {'resolution': '1080p', 'video': 'AVC'},
                },
            ),
            (
                'Film.2001.1080p.WEB-DL.x264-GRP.mkv',
                {'source': 'Rule Source'},
                {
                    'source': 'Rule Source',
                    'edition': '',
                    'group': 'GRP',
                    'claims': {'resolution': '1080p', 'video': 'AVC'},
                },
            ),
            (
                'Film.2001.1080p.WEBRip.x264-GRP.mkv',
                {'source': ''},
                {
                    'source': '',
                    'edition': '',
                    'group': 'GRP',
                    'claims': {'resolution': '1080p', 'video': 'AVC'},
                },
            ),
            (
                'Film.2001.REMASTERED.1080p.BluRay.x264-GRP.mkv',
                {'edition': ''},
                {
                    'source': 'BluRay',
                    'edition': '',
                    'group': 'GRP',
                    'claims': {'resolution': '1080p', 'video': 'AVC'},
                },
            ),
            (
                'Film.2001.IMAX.1080p.WEBRip.x264-GRP.mkv',
                {},
                {
                    'source': 'WEBRip',
                    'edition': 'IMAX',
                    'group': 'GRP',
                    'claims': {'resolution': '1080p', 'video': 'AVC'},
                },
            ),
            (
                'Film.2001.1080p.WEB.x264-GRP.mkv',
                None,
                {
                    'source': 'WEB',
                    'edition': '',
                    'group': 'GRP',
                    'claims': {'resolution': '1080p', 'video': 'AVC'},
                },
            ),
        ):
            with t.subTest(path):
                t.placement._path = path
                t.placement._rule = (
                    None if fields is None else rule(movie='x', **fields)
                )

                ret = t.placement.facts

                t.assertEqual(ret, expected)

    def test_crc32(t) -> None:
        t.placement._path = 'Show/[Grp] Show - 01 [abcdef12].mkv'
        ret = t.placement.crc32
        t.assertEqual(ret, 'ABCDEF12')

    def test_extension(t) -> None:
        t.placement._path = 'Show/Show.S01E02.MKV'
        ret = t.placement.extension
        t.assertEqual(ret, 'mkv')

    def test_subtitle_extension(t) -> None:
        for ass_script, extension in ((False, 'srt'), (True, 'ass')):
            with t.subTest(ass_script=ass_script):
                t.placement._path = 'Show/Show.S01E02.SRT'
                t.placement._ass_script = ass_script

                ret = t.placement.subtitle_extension

                t.assertEqual(ret, extension)

    def test_regular_seasons(t) -> None:
        with t.subTest('returns the number that the rule gives'):
            t.placement._rule = rule(show='x', regular_seasons=7)
            ret = t.placement.regular_seasons
            t.assertEqual(ret, 7)

        with t.subTest('returns None without a rule'):
            t.placement._rule = None
            ret = t.placement.regular_seasons
            t.assertIsNone(ret)

    def test_episode_digits(t) -> None:
        with t.subTest('returns the count that the rule gives'):
            t.placement._rule = rule(show='x', episode_digits=3)
            ret = t.placement.episode_digits
            t.assertEqual(ret, 3)

        with t.subTest('returns None without a rule'):
            t.placement._rule = None
            ret = t.placement.episode_digits
            t.assertIsNone(ret)

    def test_rule_match(t) -> None:
        with t.subTest('returns the text of the match of the rule'):
            t.placement._rule = rule(match=re.compile('^rule/'))
            ret = t.placement.rule_match
            t.assertEqual(ret, '^rule/')

        with t.subTest('returns an empty text without a rule'):
            t.placement._rule = None
            ret = t.placement.rule_match
            t.assertEqual(ret, '')

    def test_part(t) -> None:
        with t.subTest('returns the part of the rule'):
            t.placement._rule = rule(part=2)
            ret = t.placement.part
            t.assertEqual(ret, 2)

        with t.subTest('returns None without a rule'):
            t.placement._rule = None
            ret = t.placement.part
            t.assertIsNone(ret)

    def test_film_folder(t) -> None:
        with t.subTest('returns the film_folder of the rule'):
            t.placement._rule = rule(film_folder='s01.film.one')
            ret = t.placement.film_folder
            t.assertEqual(ret, 's01.film.one')

        with t.subTest('returns an empty text without a rule'):
            t.placement._rule = None
            ret = t.placement.film_folder
            t.assertEqual(ret, '')

    def test__stem(t) -> None:
        with t.subTest('returns the name without its extension'):
            t.placement._path = 'Show/Clip.One.mkv'
            ret = t.placement._stem
            t.assertEqual(ret, 'Clip.One')

        with t.subTest('returns the whole name without an extension'):
            t.placement._path = 'Show/Clip One'
            ret = t.placement._stem
            t.assertEqual(ret, 'Clip One')

    @patch('video_library.placement.subtitle_tags', autospec=True)
    def test__tags(t, subtitle_tags_mock: Mock) -> None:
        for path, tail in (
            ('Film/Film.2001-SDH.srt', '-SDH'),
            ('late/Film.en.forced.srt', '.en.forced'),
            ('late/Film.en.srt', ''),
        ):
            with t.subTest(path):
                subtitle_tags_mock.reset_mock()
                t.placement._path = path
                t.placement._video_stem = 'Film.2001'

                ret = t.placement._tags

                t.assertIs(ret, subtitle_tags_mock.return_value)
                subtitle_tags_mock.assert_called_once_with(tail)

    def test__stem_tail(t) -> None:
        with t.subTest('default parameters'):
            t.placement._path = 'Film/Film.2001.en.forced.srt'
            ret = t.placement._stem_tail
            t.assertEqual(ret, '')

        for path, video_stem, expected in (
            ('Film/Film.2001.en.forced.srt', 'Film.2001', '.en.forced'),
            ('Film/The.Word.To.Spain.srt', 'The.Word.To.Spain', ''),
            ('Film/film.2001.en.forced.srt', 'Film.2001', ''),
            ('Film/Subs/3_English.srt', 'Film.2001', ''),
        ):
            with t.subTest(path, video_stem=video_stem):
                t.placement._path = path
                t.placement._video_stem = video_stem

                ret = t.placement._stem_tail

                t.assertEqual(ret, expected)

    def test__late_tail(t) -> None:
        with t.subTest('default parameters'):
            t.placement._path = 'late/Film.en.forced.srt'
            ret = t.placement._late_tail
            t.assertEqual(ret, '')

        for label, stem, video_stem, expected in (
            ('another stem', 'Film.en.forced', 'Film.2001', '.en.forced'),
            ('the video stem', 'Film.en.forced', 'Film', ''),
            ('no end tags', 'Film.en', 'Film.2001', ''),
            ('a role of the title', 'No.Forced.en', 'no.forced.2001', ''),
            ('a language of the title', 'German.sdh', 'x.german', ''),
        ):
            with t.subTest(label):
                t.placement._path = f'late/{stem}.srt'
                t.placement._video_stem = video_stem

                ret = t.placement._late_tail

                t.assertEqual(ret, expected)

        with t.subTest('a language of the new title'):
            t.placement._path = 'late/Learn.German.Forced.srt'
            t.placement._video_stem = 'old.stem'
            t.placement._new_video_stem = 'learn.german.2001'

            ret = t.placement._late_tail

            t.assertEqual(ret, '')

    def test__end_tags(t) -> None:
        for stem, expected in (
            ('x.en.forced', '.en.forced'),
            ('x.English-SDH', '.English-SDH'),
            ('2_English.sdh', '_English.sdh'),
            ('x.es.latam', '.es.latam'),
            ('x.es.latam.2.sdh', '.es.latam.2.sdh'),
            ('x.en.2.forced', '.en.2.forced'),
            ('x.sdh.en', '.sdh.en'),
            ('x-sdh.en', '-sdh.en'),
            ('x.singalong.sdh.en', '.singalong.sdh.en'),
            ('x.sdh.es.latam.2', '.sdh.es.latam.2'),
            # 250 characters, near the longest name of a file system.
            ('.en' * 81 + '.forced', '.en.forced'),
            ('x.en', ''),
            ('x.forced', ''),
            ('x.en.2', ''),
            ('x.it.forced', ''),
            ('x.forced.sdh.en', ''),
            ('x-forced.sdh.en', ''),
            ('x.sdh.en.forced', ''),
            ('x.en.forced.sdh', ''),
            ('x.en.forced.y', ''),
            ('x.en.forced\n', ''),
        ):  # fmt: skip
            with t.subTest(stem):
                t.placement._path = f'late/{stem}.srt'
                ret = t.placement._end_tags
                t.assertEqual(ret, expected)

    def test__video_words(t) -> None:
        with t.subTest('default parameters'):
            ret = t.placement._video_words
            t.assertEqual(ret, set())

        with t.subTest('both stems'):
            t.placement._video_stem = 'old.stem'
            t.placement._new_video_stem = 'new.stem'

            ret = t.placement._video_words

            t.assertEqual(ret, {'old', 'new', 'stem'})

    def test__video_artwork(t) -> None:
        name = 'film.one-www.x.example'
        video = f'x/{name}'
        t.placement._listed_videos = frozenset(
            {
                video,
                'x/film.two.2002-site.example.extended',
                'x/.actors/www.site',
            }
        )
        for path, expected in (
            (f'{video}-poster.jpg', True),
            (f'{video}-fanart.png', True),
            (f'{video}-fanart1.png', True),
            ('x/www.x.example-poster.jpg', False),
            (f'{video}-sample.jpg', False),
            (f'{video}.jpg', False),
            ('x/film.two.2002-site.example-poster.jpg', False),
            (f'{video}.extended-poster.jpg', False),
            (f'x/.actors/{name}-poster.jpg', False),
            ('x/.actors/www.site-poster.jpg', False),
            (f'y/{name}-poster.jpg', False),
            (f'{video}-poster.txt', False),
            (f'x/{name.upper()}-poster.jpg', False),
        ):
            with t.subTest(path):
                t.placement._path = path

                ret = t.placement._video_artwork

                t.assertIs(ret, expected)

    def test_artwork_owner(t) -> None:
        for path, expected in (
            (
                'x/film.one-www.x.example-poster.jpg',
                'x/film.one-www.x.example',
            ),
            ('x/film.one-www.x.example.JPG', 'x/film.one-www.x.example'),
            ('x/f-fanart12.jpg', 'x/f'),
            ('x/f-THUMB.jpg', 'x/f'),
            ('x/f-Poster.jpg', 'x/f-Poster'),
        ):
            with t.subTest(path):
                t.placement._path = path

                ret = t.placement._artwork_owner

                t.assertEqual(ret, expected)

    def test__episode_thumb(t) -> None:
        t.placement._listed_videos = frozenset({'x/show.s01e01-www.x.example'})
        for path, fields, expected in (
            ('x/show.s01e01-www.x.example-thumb.jpg', {'show': 'x'}, True),
            ('x/show.s01e01-www.x.example-Thumb.jpg', {'show': 'x'}, True),
            (
                'x/show.s01e01-www.x.example-thumb.jpg',
                {'movie': 'f.2001'},
                False,
            ),
            ('x/show.s01e01-www.x.example-thumb.jpg', None, False),
            ('x/show.s01e01-www.x.example-poster.jpg', {'show': 'x'}, False),
            ('x/show.s01e02-thumb.jpg', {'show': 'x'}, False),
        ):
            with t.subTest(path, fields=fields):
                t.placement._path = path
                t.placement._rule = rule(**fields) if fields else None

                ret = t.placement._episode_thumb

                t.assertIs(ret, expected)

    def test__show_thumb(t) -> None:
        t.placement._listed_videos = frozenset({'x/Tom-Thumb'})
        for path, fields, expected in (
            ('x/a-thumb.jpg', {'show': 'x'}, True),
            ('x/a-THUMB.PNG', {'show': 'x'}, True),
            ('x/Tom-Thumb.jpg', {'show': 'x'}, False),
            ('x/a-thumb.jpg', {'movie': 'f'}, False),
            ('x/a-thumb.jpg', None, False),
            ('x/a-thumb.txt', {'show': 'x'}, False),
            ('x/.actors/a-thumb.jpg', {'show': 'x'}, False),
            ('x/a_thumb.jpg', {'show': 'x'}, False),
        ):
            with t.subTest(path, fields=fields):
                t.placement._path = path
                t.placement._rule = rule(**fields) if fields else None

                ret = t.placement._show_thumb

                t.assertIs(ret, expected)

    def test__image(t) -> None:
        for path, expected in (
            ('x/a.jpg', True),
            ('x/.actors/a.PNG', True),
            ('x/.actors/a.tbn', True),
            ('x/a.tbn', False),
            ('x/.actors/a.txt', False),
        ):
            with t.subTest(path):
                t.placement._path = path

                ret = t.placement._image

                t.assertIs(ret, expected)

    def test__further_fanart(t) -> None:
        for path, expected in (
            ('x/fanart1.jpg', True),
            ('x/f-Fanart12.jpg', True),
            ('x/fanart.jpg', False),
            ('x/poster1.jpg', False),
            ('x/fanart1.old.jpg', False),
        ):
            with t.subTest(path):
                t.placement._path = path

                ret = t.placement._further_fanart

                t.assertIs(ret, expected)

    def test__film_artwork(t) -> None:
        for path, fields, expected in (
            ('x/f-poster.jpg', {'movie': 'f'}, True),
            ('x/f-fanart1.jpg', {'movie': 'f'}, True),
            ('x/f-fanart1.jpg', {'movie': 'f', 'show': 'x'}, False),
            ('x/f-fanart1.jpg', {'show': 'x'}, False),
            ('x/f-fanart1.jpg', None, False),
            ('x/f-poster1.jpg', {'movie': 'f'}, False),
        ):
            with t.subTest(path, fields=fields):
                t.placement._path = path
                t.placement._rule = rule(**fields) if fields else None

                ret = t.placement._film_artwork

                t.assertIs(ret, expected)

    def test__show_nfo(t) -> None:
        for path, fields, expected in (
            ('Show/Season 1/TVShow.NFO', {'show': 'x'}, True),
            ('Show/show.nfo', {'show': 'x'}, False),
            ('Film/tvshow.nfo', {'movie': 'f'}, False),
        ):
            with t.subTest(path=path, fields=fields):
                t.placement._path = path
                t.placement._rule = rule(**fields)

                ret = t.placement._show_nfo

                t.assertEqual(ret, expected)

    def test__folder_readme(t) -> None:
        film = {'movie': 'f', 'collection': 'c', 'order': '010.0'}
        t.placement._listed_videos = frozenset({'movies/c/f/f'})
        for path, fields, expected in (
            ('shows/x/README.md', {'show': 'y'}, True),
            ('shows/x/s01/README.md', {'show': 'y'}, False),
            ('shows/x/readme.md', {'show': 'y'}, False),
            ('shows/x/README.md', {'movie': 'f'}, False),
            ('shows/x/README.md', {'other': 'o'}, False),
            ('New/x/README.md', {'show': 'y'}, False),
            ('movies/x/README.md', {'movie': 'f'}, True),
            ('movies/x/extras/README.md', {'movie': 'f'}, False),
            ('movies/x/README.md', {'show': 'y'}, False),
            ('movies/x/README.md', film, True),
            ('movies/c/f/README.md', film, True),
            ('movies/c/f/README.md', {'movie': 'f'}, False),
            ('movies/c/f/README.md', {'show': 'y'}, False),
        ):
            with t.subTest(path=path, fields=fields):
                t.placement._path = path
                t.placement._rule = rule(**fields)

                ret = t.placement._folder_readme

                t.assertEqual(ret, expected)

        with t.subTest('without a rule'):
            t.placement._path = 'shows/x/README.md'
            t.placement._rule = None

            ret = t.placement._folder_readme

            t.assertEqual(ret, False)

    @patch.object(Placement, '_film_readme', new_callable=PropertyMock)
    def test_left_readme(t, film_readme: Mock) -> None:
        for in_film, fields, expected in (
            (True, {'movie': 'f'}, True),
            (True, {'movie': 'f', 'collection': 'c'}, False),
            (True, {'show': 'x'}, False),
            (True, None, False),
            (False, {'movie': 'f'}, False),
        ):
            with t.subTest(in_film=in_film, fields=fields):
                film_readme.return_value = in_film
                t.placement._rule = rule(**fields) if fields else None

                ret = t.placement.left_readme

                t.assertIs(ret, expected)

    def test__film_readme(t) -> None:
        t.placement._listed_videos = frozenset(
            {
                'movies/c/f/f',
                'movies/c/parts/cd1/f',
                'movies/c/extras/c.a',
                'movies/x/x',
                'movies/x/sub/x',
            }
        )
        for name, path, expected in (
            ('a film folder', 'movies/c/f/README.md', True),
            ('a video in a sub folder', 'movies/c/parts/README.md', True),
            ('a folder without a video', 'movies/c/notes/README.md', False),
            ('the collection folder', 'movies/c/README.md', False),
            ('the extras of the collection', 'movies/c/extras/README.md',
             False),
            ('a folder of a single film', 'movies/x/sub/README.md', False),
            ('a folder below the film', 'movies/c/f/more/README.md', False),
            ('another letter case', 'movies/c/f/readme.md', False),
            ('outside movies/', 'shows/c/f/README.md', False),
        ):  # fmt: skip
            with t.subTest(name):
                t.placement._path = path

                ret = t.placement._film_readme

                t.assertIs(ret, expected)

    def test__collection_readme(t) -> None:
        film = {'movie': 'f', 'collection': 'c'}
        t.placement._listed_videos = frozenset(
            {'movies/old/f/f', 'movies/x/x'}
        )
        for name, path, fields, expected in (
            ('the collection of the rule', 'movies/c/README.md', film, True),
            ('an old collection', 'movies/old/README.md', film, True),
            ('a film folder', 'movies/x/README.md', film, False),
            ('an old collection, a rule without a film',
             'movies/old/README.md', {'collection': 'c'}, True),
            ('a film folder, a rule without a film', 'movies/x/README.md',
             {'collection': 'c'}, False),
            ('a rule without a collection', 'movies/old/README.md',
             {'movie': 'f'}, False),
            ('a film folder of the collection', 'movies/c/f/README.md', film,
             False),
            ('extras', 'movies/c/extras/README.md', film, False),
            ('another letter case', 'movies/c/readme.md', film, False),
            ('no library folder', 'movies/README.md', film, False),
            ('outside movies/', 'shows/c/README.md', film, False),
        ):  # fmt: skip
            with t.subTest(name):
                t.placement._path = path
                t.placement._rule = rule(**fields)

                ret = t.placement._collection_readme

                t.assertEqual(ret, expected)

        with t.subTest('without a rule'):
            t.placement._path = 'movies/c/README.md'
            t.placement._rule = None

            ret = t.placement._collection_readme

            t.assertEqual(ret, False)

    @patch('video_library.placement.single_film_folders', autospec=True)
    @patch('video_library.placement.collections_of', autospec=True)
    def test__in_collection(
        t, collections_of: Mock, single_film_folders: Mock
    ) -> None:
        t.placement._path = 'movies/c/README.md'
        t.placement._listed_videos = frozenset({'movies/c/f/f'})
        for name, collections, film_folders, expected in (
            ('a video in a film folder', {'c'}, {'movies/d'}, True),
            ('a video in the folder too', {'c'}, {'movies/c'}, False),
            ('no video in a film folder', {'d'}, {'movies/d'}, False),
        ):
            with t.subTest(name):
                collections_of.return_value = frozenset(collections)
                single_film_folders.return_value = film_folders

                ret = t.placement._in_collection

                t.assertEqual(ret, expected)

        with t.subTest('reads the listed videos'):
            videos = t.placement._listed_videos
            collections_of.assert_called_with(videos)
            single_film_folders.assert_called_with(videos)

    def test__late_thumb(t) -> None:
        t.placement._listed_videos = frozenset({'x/show.s01e01-www.x.example'})
        for path, fields, expected in (
            ('late/show.s01e02-thumb.jpg', {'show': 'x'}, True),
            ('late/show.s01e02-THUMB.jpg', {'show': 'x'}, True),
            ('x/show.s01e02-thumb.png', {'show': 'x'}, True),
            ('x/show.s01e01-www.x.example-thumb.jpg', {'show': 'x'}, False),
            ('late/show.s01e02-thumb.jpg', {'movie': 'f.2001'}, False),
            ('late/show.s01e02-thumb.jpg', None, False),
            ('late/show.s01e02-poster.jpg', {'show': 'x'}, False),
            ('late/show.s01e02-thumb.txt', {'show': 'x'}, False),
            ('late/.actors/show.s01e02-thumb.jpg', {'show': 'x'}, False),
            ('late/season01-thumb.jpg', {'show': 'x'}, False),
        ):
            with t.subTest(path, fields=fields):
                t.placement._path = path
                t.placement._rule = rule(**fields) if fields else None

                ret = t.placement._late_thumb

                t.assertIs(ret, expected)

    def test_follows_video(t) -> None:
        t.placement._listed_videos = frozenset({'x/f.one'})
        for path, fields, expected in (
            ('x/f.one.jpg', {'movie': 'f.2001'}, True),
            ('x/f.one_art.png', {'show': 'x'}, True),
            ('x/f.one.JPG', {'other': 'o'}, True),
            ('x/f.one.jpg', None, False),
            ('x/f.one.txt', {'movie': 'f.2001'}, False),
            ('x/f.one-poster.jpg', {'show': 'x'}, False),
            ('x/f.one_art-poster.jpg', {'show': 'x'}, False),
            ('x/f.one-poster.jpg', {'movie': 'f'}, False),
            ('x/f.one-poster.jpg', {'movie': 'f', 'extra': True}, True),
            ('x/f.two-poster.jpg', {'movie': 'f', 'extra': True}, False),
            ('x/f.onex.jpg', {'movie': 'f.2001'}, False),
            ('y/f.one.jpg', {'movie': 'f.2001'}, False),
            ('x/f.one.extras/cover.jpg', {'movie': 'f.2001'}, False),
            ('x/f.one_Cover.PNG', {'movie': 'f.2001'}, True),
            ('x/f.one__art.jpg', {'movie': 'f.2001'}, False),
            ('x/f.one-Poster.jpg', {'movie': 'f.2001'}, False),
            ('x/f.one_thumb.jpg', {'movie': 'f.2001'}, False),
            ('x/f.one.grp.Poster.jpg', {'movie': 'f.2001'}, False),
            ('x/f.one.cd2.jpg', {'movie': 'f.2001'}, False),
            ('x/f.one.en.jpg', {'movie': 'f.2001'}, False),
            ('x/f.one.a b.jpg', {'movie': 'f.2001'}, False),
            ('x/f.one.é.jpg', {'movie': 'f.2001'}, False),
        ):
            with t.subTest(path, fields=fields):
                t.placement._path = path
                t.placement._rule = rule(**fields) if fields else None

                ret = t.placement.follows_video

                t.assertIs(ret, expected)

    def test_image_owner(t) -> None:
        t.placement._listed_videos = frozenset({'x/f', 'x/f.3d'})
        for path, expected in (
            ('x/f.jpg', 'x/f'),
            ('x/f_art.jpg', 'x/f'),
            ('x/f-art.jpg', 'x/f'),
            ('x/f.art.jpg', 'x/f'),
            ('x/f.3d.jpg', 'x/f.3d'),
            ('x/f.3d_a_b.jpg', 'x/f.3d'),
            ('x/f-thumb.jpg', 'x/f'),
            ('x/fa.jpg', 'x/fa'),
            ('late/g-thumb.jpg', 'late/g'),
            ('late/g-Thumb.jpg', 'late/g'),
            ('late/g-fanart1.jpg', 'late/g'),
            ('x/f.old-fanart1.jpg', 'x/f'),
            ('x/f.3d.extras/cover.jpg', 'x/f.3d'),
            ('x/f.s01e02-thumb.jpg', 'x/f.s01e02'),
        ):
            with t.subTest(path):
                t.placement._path = path

                ret = t.placement.image_owner

                t.assertEqual(ret, expected)

    def test__path_stem(t) -> None:
        for path, expected in (
            ('x/f.jpg', 'x/f'),
            ('x/f.a.JPG', 'x/f.a'),
        ):
            with t.subTest(path):
                t.placement._path = path

                ret = t.placement._path_stem

                t.assertEqual(ret, expected)

    def test__image_owners(t) -> None:
        t.placement._listed_videos = frozenset({'x/f', 'x/f.3d', 'x/f.a'})
        for path, expected in (
            ('x/f.3d_art.jpg', ['x/f', 'x/f.3d']),
            ('x/f.jpg', ['x/f']),
            ('x/f.a/cover.jpg', ['x/f']),
            ('x/fa.jpg', []),
        ):
            with t.subTest(path):
                t.placement._path = path

                ret = t.placement._image_owners

                t.assertEqual(ret, expected)

    def test__raw_tail(t) -> None:
        t.placement._listed_videos = frozenset({'x/f'})
        for path, expected in (
            ('x/f.jpg', ''),
            ('x/f_Art-B.jpg', '_art-b'),
        ):
            with t.subTest(path):
                t.placement._path = path

                ret = t.placement._raw_tail

                t.assertEqual(ret, expected)

    def test__tagged_tail(t) -> None:
        t.placement._listed_videos = frozenset({'x/f'})
        for path, expected in (
            ('x/f.art.jpg', False),
            ('x/f_a_b.jpg', False),
            ('x/f.jpg', False),
            ('x/f_en.jpg', True),
            ('x/f.art.Forced.jpg', True),
            ('x/f-latam.jpg', True),
            ('x/f.2.jpg', True),
            ('x/f_copy1.jpg', True),
            ('x/f_copy0.jpg', False),
            ('x/f.cd2.jpg', True),
            ('x/f-Part2.jpg', True),
            ('x/f.parta.jpg', True),
            ('x/f.sample.jpg', True),
            ('x/f_thumb.jpg', True),
            ('x/f.art.Poster.jpg', True),
        ):
            with t.subTest(path):
                t.placement._path = path

                ret = t.placement._tagged_tail

                t.assertIs(ret, expected)

    def test__tail_words(t) -> None:
        t.placement._listed_videos = frozenset({'x/f'})
        for path, expected in (
            ('x/f.jpg', []),
            ('x/f.a_b-c.jpg', ['a', 'b', 'c']),
        ):
            with t.subTest(path):
                t.placement._path = path

                ret = t.placement._tail_words

                t.assertEqual(ret, expected)

    def test_image_tail(t) -> None:
        t.placement._listed_videos = frozenset({'x/f'})
        for path, expected in (
            ('x/f.jpg', ''),
            ('x/f_art.jpg', '.art'),
            ('x/f_a_b.jpg', '.a.b'),
            ('x/f-art.jpg', '-art'),
            ('x/f.art.jpg', '.art'),
            ('x/f-thumb.jpg', '-thumb'),
            ('late/g-thumb.jpg', '-thumb'),
            ('x/f-Thumb.jpg', '-thumb'),
            ('late/g-fanart1.jpg', '-fanart1'),
            ('x/f_Cover.jpg', '.cover'),
            ('x/f.s01e02-thumb.jpg', '-thumb'),
        ):
            with t.subTest(path):
                t.placement._path = path

                ret = t.placement.image_tail

                t.assertEqual(ret, expected)

    def test_show_artwork_path(t) -> None:
        for path, expected in (
            ('s/poster.jpg', 'poster.jpg'),
            ('s/Season 1/FANART.PNG', 'fanart.png'),
            ('s/folder.jpg', 'folder.jpg'),
            ('s/Fanart1.JPG', 'fanart1.jpg'),
            ('s/season1-fanart12.jpg', 'season01-fanart12.jpg'),
            ('s/poster1.jpg', ''),
            ('s/Season1-Poster.JPG', 'season01-poster.jpg'),
            ('s/season12-banner.png', 'season12-banner.png'),
            ('s/season100-thumb.jpg', 'season100-thumb.jpg'),
            ('s/season00-landscape.jpg', 'season-specials-landscape.jpg'),
            ('s/Season-All-Poster.jpg', 'season-all-poster.jpg'),
            (
                's/season-specials-clearlogo.png',
                'season-specials-clearlogo.png',
            ),
            ('s/season01-folder.jpg', ''),
            ('s/season-all-folder.jpg', ''),
            ('s/season-specials-folder.jpg', ''),
            ('s/season-01-poster.jpg', ''),
            ('s/cover.jpg', ''),
            ('s/poster.extra.jpg', ''),
            ('s/x.s01e01-thumb.jpg', ''),
            ('s/.actors/poster.jpg', ''),
        ):
            with t.subTest(path):
                t.placement._path = path

                ret = t.placement.show_artwork_path

                t.assertEqual(ret, expected)

    @patch.object(Placement, 'other_path', new_callable=PropertyMock)
    def test__other_file(t, other_path: Mock) -> None:
        pack = rule(other='other/pack')
        for case, old, catalog_rule, new, expected in (
            ('places a file at a new path', 'Pack/Book.pdf', pack,
             'other/pack/book.pdf', True),
            ('places a word that starts with sample', 'Pack/Samples.pdf',
             pack, 'other/pack/samples.pdf', True),
            ('skips a file without a rule', 'Pack/Book.pdf', None,
             'other/pack/book.pdf', False),
            ('skips a rule without other', 'Pack/Book.pdf', rule(show='x'),
             'other/pack/book.pdf', False),
            ('skips a name that other_target refuses', 'Pack/.hidden', pack,
             '', False),
            ('skips a part outside NAME', 'Pack/x.ds_store', pack,
             'other/pack/x.ds_store', False),
            ('skips a name that ends in a dot', 'Pack/README', pack,
             'other/pack/readme.', False),
            ('skips an empty part', 'Pack/Book.pdf', pack,
             'other/pack//book.pdf', False),
            ('skips a name part sample', 'Pack/Sample Notes.pdf', pack,
             'other/pack/sample.notes.pdf', False),
            ('skips a folder sample', 'Pack/Sample/x.pdf', pack,
             'other/pack/sample/x.pdf', False),
            ('skips the old path', 'other/pack/book.pdf', pack,
             'other/pack/book.pdf', False),
            ('skips the old path in another case', 'other/pack/Book.pdf',
             pack, 'other/pack/book.pdf', False),
            ('skips a new path in movies/', 'Pack/Disc.iso', pack,
             'movies/pack/disc.iso', False),
            ('skips a new path in shows/', 'Pack/Book.pdf', pack,
             'shows/pack/book.pdf', False),
        ):  # fmt: skip
            with t.subTest(case):
                t.placement._path = old
                t.placement._rule = catalog_rule
                other_path.return_value = new

                ret = t.placement._other_file

                t.assertIs(ret, expected)

    @patch.object(Placement, 'other_path', new_callable=PropertyMock)
    def test__other_parts(t, other_path: Mock) -> None:
        other_path.return_value = 'other/pack/week.2/book.pdf'

        ret = t.placement._other_parts

        t.assertEqual(ret, ['other', 'pack', 'week.2', 'book.pdf'])

    @patch('video_library.placement.other_target', autospec=True)
    def test_other_path(t, target: Mock) -> None:
        with t.subTest('gives the path of other_target'):
            ret = t.placement.other_path

            t.assertIs(ret, target.return_value)
            t.assertEqual(
                target.mock_calls,
                [call('Show/Show.S01E02.1080p.mkv', t.placement._rule, 'mkv')],
            )

        with t.subTest('gives an empty text when other_target raises'):
            target.side_effect = ValueError('new name without a stem')

            ret = t.placement.other_path

            t.assertEqual(ret, '')

    def test__library_nomedia(t) -> None:
        for path, expected in (
            ('shows/x/extras/.nomedia', True),
            ('movies/film.2001/.nomedia', True),
            ('shows/.nomedia', False),
            ('New/x/extras/.nomedia', False),
            ('shows/x/extras/x.clip.mkv', False),
        ):
            with t.subTest(path):
                t.placement._path = path
                ret = t.placement._library_nomedia
                t.assertIs(ret, expected)

    @patch('video_library.placement.read_path', autospec=True)
    def test__library_path(t, read_path: Mock) -> None:
        t.placement._path = 'shows/x/extras/.nomedia'

        ret = t.placement._library_path

        t.assertIs(ret, read_path.return_value)
        t.assertEqual(read_path.mock_calls, [call('shows/x/extras/.nomedia')])


class OtherTargetTests(TestCase):
    """Unit tests for video_library.placement.other_target."""

    def test_other_target(t) -> None:
        with t.subTest('returns the new path'):
            pack_rule = rule(match=re.compile('^Pack/'), other='other/pack')
            ret = other_target('Pack/Clip.mp4', pack_rule, 'mp4')
            t.assertEqual(ret, 'other/pack/clip.mp4')

        with t.subTest('returns the whole path after a match of no text'):
            pack_rule = rule(match=re.compile('^'), other='other/pack')
            ret = other_target('Pack/Clip.mp4', pack_rule, 'mp4')
            t.assertEqual(ret, 'other/pack/pack/clip.mp4')

        for case, path, match, expected in (
            (
                'the match finds nothing in the path',
                'Pack/Clip.txt',
                '^Pack/(?=[^/]*[.]mp4$)',
                (
                    "no match of the rule '^Pack/(?=[^/]*[.]mp4$)': "
                    'Pack/Clip.txt'
                ),
            ),
            (
                'the match takes the whole path',
                'Pack/Clip.mp4',
                r'^Pack/Clip\.mp4$',
                (
                    'new name without a stem in the rule '
                    r"'^Pack/Clip\\.mp4$': Pack/Clip.mp4"
                ),
            ),
            (
                'the match ends before the extension',
                'Pack/Clip.mp4',
                '^Pack/Clip',
                (
                    "new name without a stem in the rule '^Pack/Clip': "
                    'Pack/Clip.mp4'
                ),
            ),
            (
                'the match ends inside the file name',
                'Pack/Clip.mp4',
                r'^Pack/Clip\.',
                (
                    'match ends inside the file name in the rule '
                    r"'^Pack/Clip\\.': Pack/Clip.mp4; end the match at a /"
                ),
            ),
            (
                'the match ends inside a file name with a control character',
                'Pack/\x1bClip.mp4',
                '^Pack/\x1bCl\u2800?',
                (
                    'match ends inside the file name in the rule '
                    r"'^Pack/\x1bCl\u2800?': Pack/\x1bClip.mp4; "
                    'end the match at a /'
                ),
            ),
            (
                'the stem has no letter or digit',
                'Pack/---.mp4',
                '^Pack/',
                "new name without a stem in the rule '^Pack/': Pack/---.mp4",
            ),
            (
                'a folder has no letter or digit',
                'Pack/___/Clip.mp4',
                '^Pack/',
                (
                    "new folder without a name in the rule '^Pack/': "
                    'Pack/___/Clip.mp4'
                ),
            ),
            (
                'the match ends before a slash',
                'Pack/Clip.mp4',
                '^Pack',
                (
                    "new folder without a name in the rule '^Pack': "
                    'Pack/Clip.mp4'
                ),
            ),
            (
                'the match ends inside a folder name',
                'New/Pack\x1b/Clip.mp4',
                '^New/Pa\u2800?',
                (
                    'match ends inside a folder name in the rule '
                    r"'^New/Pa\u2800?': New/Pack\x1b/Clip.mp4; "
                    'end the match at a /'
                ),
            ),
        ):
            with t.subTest(f'raises ValueError when {case}'):
                pack_rule = rule(match=re.compile(match), other='other/pack')

                with t.assertRaises(ValueError) as caught:
                    other_target(path, pack_rule, 'mp4')

                t.assertEqual(str(caught.exception), expected)


class ShowTests(TestCase):
    """Unit tests for video_library.placement.Show."""

    def setUp(t) -> None:
        t.show = Show('show.one', [], Mock(spec=Media))

    def test__regular_seasons(t) -> None:
        with t.subTest('returns the number that every rule gives'):
            t.show._placements = [
                Mock(spec=['regular_seasons'], regular_seasons=count)
                for count in (7, 7)
            ]

            ret = t.show._regular_seasons

            t.assertEqual(ret, 7)

        with t.subTest('raises ValueError when rules give other numbers'):
            t.show.__dict__.pop('_regular_seasons', None)
            t.show._placements = [
                Mock(
                    spec=['regular_seasons', 'rule_match'],
                    regular_seasons=count,
                    rule_match=pattern,
                )
                for count, pattern in ((7, '^b/'), (2, '^a/'))
            ]

            with t.assertRaises(ValueError) as caught:
                t.show._regular_seasons

            t.assertEqual(
                str(caught.exception),
                'show rules with different regular_seasons: show.one; '
                "rules '^a/' and '^b/'",
            )

    def test__match_list(t) -> None:
        t.show._rule_matches = ['^a/', '^b/', '^c\\.d/']

        ret = t.show._match_list

        t.assertEqual(ret, "'^a/' and '^b/' and '^c\\.d/'")

    def test__rule_matches(t) -> None:
        t.show._placements = [
            Mock(spec=['rule_match'], rule_match=pattern)
            for pattern in ('^c/', '^a/', '^b/', '^a/')
        ]

        ret = t.show._rule_matches

        t.assertEqual(ret, ['^a/', '^b/', '^c/'])

    def test_width(t) -> None:
        t.show._episode_digits = None
        numbers = {
            'shows/show.one/s01': [1, 99],
            'shows/show.one/s00': [5, 120],
            'shows/show.one/s02': [],
        }
        t.show._media.numbers.side_effect = numbers.get
        for folder, expected in (
            ('shows/show.one/s01', 2),
            ('shows/show.one/s00', 3),
            ('shows/show.one/s02', 2),
        ):
            with t.subTest(folder):
                ret = t.show.width(folder)
                t.assertEqual(ret, expected)

        with t.subTest('gives the count that the rules of the show give'):
            t.show._episode_digits = 4

            ret = t.show.width('shows/show.one/s01')

            t.assertEqual(ret, 4)

    def test__episode_digits(t) -> None:
        for case, counts, expected in (
            ('returns the count that every rule gives', [3, 3], 3),
            ('returns None when no rule gives a count', [None, None], None),
            ('returns None without a rule', [], None),
        ):
            with t.subTest(case):
                t.show.__dict__.pop('_episode_digits', None)
                t.show._placements = [
                    Mock(spec=['episode_digits'], episode_digits=count)
                    for count in counts
                ]

                ret = t.show._episode_digits

                t.assertEqual(ret, expected)

        for counts in ([3, None], [3, 4]):
            with t.subTest(
                'raises ValueError when rules give other counts', counts=counts
            ):
                t.show.__dict__.pop('_episode_digits', None)
                t.show._placements = [
                    Mock(
                        spec=['episode_digits', 'rule_match'],
                        episode_digits=count,
                        rule_match=pattern,
                    )
                    for count, pattern in zip(
                        counts, ('^b/', '^a/'), strict=True
                    )
                ]

                with t.assertRaises(ValueError) as caught:
                    t.show._episode_digits

                t.assertEqual(
                    str(caught.exception),
                    'show rules with different episode_digits: show.one; '
                    "rules '^a/' and '^b/'",
                )

    def test_path(t) -> None:
        for kind, season, episode, title, name, regular, expected in (
            ('episode', 1, 5, 'some.title', '', 2,
             'shows/show.one/s01/show.one.s01e05.some.title.mkv'),
            ('episode', 1, 5, '', '', 1,
             'shows/show.one/show.one.s01e05.mkv'),
            ('episode', 13, 5, '', '', 13,
             'shows/show.one/s13/show.one.s13e05.mkv'),
            ('episode', 0, 1, '', '', 2,
             'shows/show.one/s00/show.one.s00e01.mkv'),
            ('episode', 0, 1, 'pilot', '', 1,
             'shows/show.one/show.one.s00e01.pilot.mkv'),
            ('extra', None, None, '', 'clean.opening', 2,
             'shows/show.one/extras/show.one.clean.opening.mkv'),
            ('extra', None, None, '', 'show.one.clip', 2,
             'shows/show.one/extras/show.one.clip.mkv'),
            ('extra', None, None, '', 'show.one', 2,
             'shows/show.one/extras/show.one.show.one.mkv'),
        ):  # fmt: skip
            with t.subTest(expected):
                t.show._regular_seasons = regular
                t.show._media.numbers.return_value = []
                placement = Mock(
                    spec=[*PLACEMENT_FACTS, 'extension'],
                    kind=kind,
                    season=season,
                    episode=episode,
                    episode_count=1,
                    title=title,
                    extra_name=name,
                    held_path='',
                    extension='mkv',
                    film_folder='',
                    part=None,
                )
                ret = t.show.path(placement, '', '')
                t.assertEqual(ret, expected)

        with t.subTest('writes each code at the width of its folder'):
            t.show._regular_seasons = 1
            t.show._media.numbers.return_value = [100]
            placement = Mock(
                spec=[*PLACEMENT_FACTS, 'extension'],
                kind='episode',
                season=1,
                episode=5,
                episode_count=2,
                title='',
                extra_name='',
                held_path='',
                extension='mkv',
                film_folder='',
                part=None,
            )

            ret = t.show.path(placement, '', '')

            t.assertEqual(ret, 'shows/show.one/show.one.s01e005e006.mkv')

        for case, kind, title, expected in (
            ('puts the label after the title', 'episode', 'pilot',
             'shows/show.one/show.one.s01e05.pilot.ja.mkv'),
            ('puts the label last without a title', 'episode', '',
             'shows/show.one/show.one.s01e05.ja.mkv'),
            ('gives an extra no label', 'extra', '',
             'shows/show.one/extras/show.one.clip.mkv'),
        ):  # fmt: skip
            with t.subTest(case):
                t.show._regular_seasons = 1
                t.show._media.numbers.return_value = []
                placement = Mock(
                    spec=[*PLACEMENT_FACTS, 'extension'],
                    kind=kind,
                    season=1,
                    episode=5,
                    episode_count=1,
                    title=title,
                    extra_name='clip',
                    held_path='',
                    extension='mkv',
                    film_folder='',
                    part=None,
                )

                ret = t.show.path(placement, 'ja', '')

                t.assertEqual(ret, expected)

        for title, expected in (
            ('pilot', 'shows/show.one/show.one.s01e05.pilot.cd2.mkv'),
            ('', 'shows/show.one/show.one.s01e05.cd2.mkv'),
        ):
            with t.subTest('puts the part after the title', title=title):
                t.show._regular_seasons = 1
                t.show._media.numbers.return_value = []
                placement = Mock(
                    spec=[*PLACEMENT_FACTS, 'extension'],
                    kind='episode',
                    season=1,
                    episode=5,
                    episode_count=1,
                    title=title,
                    extension='mkv',
                    film_folder='',
                    part=2,
                )

                ret = t.show.path(placement, '', '')

                t.assertEqual(ret, expected)

        for case, label, expected in (
            ('puts the 3D part after the title', '',
             'shows/show.one/show.one.s01e05.pilot.3d.hsbs.mkv'),
            ('puts the lead after the title and the 3D part last', 'ja',
             'shows/show.one/show.one.s01e05.pilot.ja.3d.hsbs.mkv'),
        ):  # fmt: skip
            with t.subTest(case):
                t.show._regular_seasons = 1
                t.show._media.numbers.return_value = []
                placement = Mock(
                    spec=[*PLACEMENT_FACTS, 'extension'],
                    kind='episode',
                    season=1,
                    episode=5,
                    episode_count=1,
                    title='pilot',
                    extra_name='',
                    held_path='',
                    extension='mkv',
                    film_folder='',
                    part=None,
                )

                ret = t.show.path(placement, label, '3d.hsbs')

                t.assertEqual(ret, expected)

        with t.subTest('writes an episode of a film folder into it'):
            t.show._regular_seasons = 2
            t.show._media.numbers.return_value = [900]
            placement = Mock(
                spec=[*PLACEMENT_FACTS, 'extension'],
                kind='episode',
                season=0,
                episode=900,
                episode_count=1,
                title='film.one',
                extra_name='',
                held_path='',
                extension='mkv',
                film_folder='s01.film.one',
                part=None,
            )

            ret = t.show.path(placement, '', '')

            t.assertEqual(
                ret,
                'shows/show.one/s01.film.one/show.one.s00e900.film.one.mkv',
            )

    @patch('video_library.placement.episode_folder', autospec=True)
    def test__folder_of(t, episode_folder: Mock) -> None:
        t.show._regular_seasons = 2
        placement = Mock(spec=['season', 'film_folder'])

        ret = t.show._folder_of(placement)

        t.assertIs(ret, episode_folder.return_value)
        episode_folder.assert_called_once_with('show.one', placement, 2)

    @patch.object(Show, 'width', autospec=True, return_value=3)
    def test__code(t, width: Mock) -> None:
        t.show._regular_seasons = 2
        placement = Mock(
            spec=['season', 'film_folder'], season=1, film_folder=''
        )

        ret = t.show._code(placement, [5, 1234])

        t.assertEqual(ret, 's01e005e1234')
        t.assertEqual(width.mock_calls, [call(t.show, 'shows/show.one/s01')])

    def test_codes(t) -> None:
        for case, numbers, expected in (
            ('returns the code of each episode of a file', [],
             ['s01e05', 's01e06']),
            ('writes each code at the width of its folder',
             [100], ['s01e005', 's01e006']),
        ):  # fmt: skip
            with t.subTest(case):
                t.show._regular_seasons = 1
                t.show._media.numbers.return_value = numbers
                placement = Mock(
                    spec=['season', 'episode', 'episode_count', 'film_folder'],
                    season=1,
                    episode=5,
                    episode_count=2,
                    film_folder='',
                )

                ret = t.show.codes(placement)

                t.assertEqual(ret, expected)

    @patch.object(Show, 'width', autospec=True, return_value=3)
    def test_kept_path(t, width: Mock) -> None:
        t.show._media.touched = frozenset({'shows/show.one/s01'})
        for path, expected in (
            ('shows/show.one/s01/show.one.s01e99.d.mkv',
             'shows/show.one/s01/show.one.s01e099.d.mkv'),
            ('shows/show.one/s01/show.one.s01e03e04.c.mkv',
             'shows/show.one/s01/show.one.s01e003e004.c.mkv'),
            ('shows/show.one/s01/show.one.s01e99.d-thumb.jpg',
             'shows/show.one/s01/show.one.s01e099.d-thumb.jpg'),
            ('shows/show.one/s01/show.one.s01e5.d.en.srt',
             'shows/show.one/s01/show.one.s01e005.d.en.srt'),
            ('shows/show.one/s01/show.one.s01e1234.f.mkv',
             'shows/show.one/s01/show.one.s01e1234.f.mkv'),
            ('shows/show.one/s01/show.one.s01.notes.txt',
             'shows/show.one/s01/show.one.s01.notes.txt'),
            ('shows/show.one/s02/show.one.s02e01.e.mkv',
             'shows/show.one/s02/show.one.s02e01.e.mkv'),
            ('shows/show.one/s01/showXone.s01e99.d.mkv',
             'shows/show.one/s01/showXone.s01e99.d.mkv'),
            ('shows/show.one/s01/other.show.one.s01e99.d.mkv',
             'shows/show.one/s01/other.show.one.s01e99.d.mkv'),
        ):  # fmt: skip
            with t.subTest(path):
                ret = t.show.kept_path(path)
                t.assertEqual(ret, expected)

        with t.subTest('reads the width of the folder of the file'):
            width.reset_mock()

            ret = t.show.kept_path('shows/show.one/s01/show.one.s01e99.d.mkv')

            t.assertEqual(ret, 'shows/show.one/s01/show.one.s01e099.d.mkv')
            t.assertEqual(
                width.mock_calls, [call(t.show, 'shows/show.one/s01')]
            )

        for digits, path, expected in (
            (2, 'shows/show.one/s01/show.one.s01e099.d.mkv',
             'shows/show.one/s01/show.one.s01e99.d.mkv'),
            (2, 'shows/show.one/s01/show.one.s01e003e004.c.mkv',
             'shows/show.one/s01/show.one.s01e03e04.c.mkv'),
            (2, 'shows/show.one/s01/show.one.s01e0005.d-thumb.jpg',
             'shows/show.one/s01/show.one.s01e05.d-thumb.jpg'),
            (3, 'shows/show.one/s01/show.one.s01e0009.f.mkv',
             'shows/show.one/s01/show.one.s01e009.f.mkv'),
            (2, 'shows/show.one/s01/show.one.s01e000.g.mkv',
             'shows/show.one/s01/show.one.s01e00.g.mkv'),
        ):  # fmt: skip
            with t.subTest(f'{digits} digits: {path}'):
                width.reset_mock()
                width.return_value = digits

                ret = t.show.kept_path(path)

                t.assertEqual(ret, expected)

    def test_last_episode(t) -> None:
        numbers = {
            'shows/show.one/s01': [1, 100, 99],
            'shows/show.one/s02': [120],
        }
        t.show._media.numbers.side_effect = numbers.get

        ret = t.show.last_episode('shows/show.one/s01')

        t.assertEqual(ret, 100)


class MediaTests(TestCase):
    """Unit tests for video_library.placement.Media."""

    def setUp(t) -> None:
        t.media = Media([])

    def test_numbers(t) -> None:
        t.media._numbers = {'shows/show.one/s01': [1, 3]}

        for folder, expected in (
            ('shows/show.one/s01', [1, 3]),
            ('shows/show.one/s02', []),
        ):
            with t.subTest(folder):
                ret = t.media.numbers(folder)
                t.assertEqual(ret, expected)

    def test__numbers(t) -> None:
        t.media._staged = [
            Mock(
                spec=['folder', 'placement'],
                folder=f'shows/show.one/{folder}',
                placement=Mock(
                    spec=PLACEMENT_FACTS, episode=episode, episode_count=count
                ),
            )
            for folder, episode, count in (
                ('s01', 1, 1),
                ('s02', 99, 2),
                ('s01', 3, 1),
                ('s01', None, 1),
                ('s01.film.one', 900, 1),
                ('s00', 5, 1),
                ('s03', 0, 1),
                ('s00', 208, 1),
                ('s00', None, 1),
                ('s04', 0, 1),
            )
        ]

        ret = t.media._numbers

        t.assertEqual(
            ret,
            {
                'shows/show.one/s01': [1, 3],
                'shows/show.one/s02': [99, 100],
                'shows/show.one/s01.film.one': [900],
                'shows/show.one/s00': [5, 208],
                'shows/show.one/s03': [0],
                'shows/show.one/s04': [0],
            },
        )

    def test_touched(t) -> None:
        t.media._staged = [
            Mock(
                spec=['folder', 'kept'],
                folder=f'shows/show.one/{folder}',
                kept=kept,
            )
            for folder, kept in (
                ('s01', False),
                ('s01', False),
                ('s03', False),
                ('s02', True),
            )
        ]

        ret = t.media.touched

        t.assertEqual(
            ret, frozenset({'shows/show.one/s01', 'shows/show.one/s03'})
        )

    def test_copies(t) -> None:
        t.media._staged = [
            Mock(
                spec=['source', 'show', 'kept', 'placement'],
                source=source,
                show='show.one',
                kept=kept,
                placement=Mock(
                    spec=PLACEMENT_FACTS, season=season, episode=episode
                ),
            )
            for source, kept, season, episode in (
                ('a.mkv', False, 1, 1),
                ('b.mkv', False, 1, None),
                ('shows/show.one/c.mkv', True, None, 1),
                ('shows/show.one/e00.mkv', True, 1, 0),
                ('shows/show.one/extras/e02.mkv', True, 1, 2),
                ('shows/show.one/extras/clips/e03.mkv', True, 1, 3),
                ('shows/show.one/extras.old/e04.mkv', True, 1, 4),
                ('shows/show.one/extras/e05.mkv', False, 1, 5),
            )
        ]

        ret = t.media.copies

        t.assertEqual(ret, [t.media._staged[index] for index in (0, 3, 6, 7)])

    def test_videos(t) -> None:
        t.media._staged = [
            Mock(spec=['new'], new='b.mkv'),
            Mock(spec=['new'], new='a.mkv'),
        ]

        ret = t.media.videos

        t.assertEqual(ret, [t.media._staged[1], t.media._staged[0]])

    def test_by_code(t) -> None:
        t.media.copies = [
            Mock(spec=['codes'], codes=codes)
            for codes in ([(1, 1)], [(1, 1), (1, 2)], [(2, 1)])
        ]

        ret = t.media.by_code

        first, pair, second = t.media.copies
        t.assertEqual(
            ret, {(1, 1): [first, pair], (1, 2): [pair], (2, 1): [second]}
        )

    def test_kept_holders(t) -> None:
        t.media.by_code = {
            (1, 1): [
                Mock(
                    spec=['source', 'kept', 'label', 'labelled'],
                    source=source,
                    kept=kept,
                    label=label,
                    labelled=labelled,
                )
                for source, kept, label, labelled in (
                    ('b.en.mkv', True, 'en', True),
                    ('a.en.mkv', True, 'en', True),
                    ('c.mkv', True, 'en', False),
                    ('d.ja.mkv', True, 'ja', True),
                    ('e.en.mkv', False, 'en', True),
                )
            ],
        }

        for code, expected in (
            ((1, 1), ['b.en.mkv', 'a.en.mkv']),
            ((1, 2), []),
        ):
            with t.subTest(code=code):
                ret = t.media.kept_holders(code, 'en')
                t.assertEqual(ret, expected)

    def test_mislabelled(t) -> None:
        t.media.copies = [
            Mock(
                spec=['source', 'kept', 'label', 'labelled'],
                source=source,
                kept=kept,
                label=label,
                labelled=labelled,
            )
            for source, kept, label, labelled in (
                ('shows/x/x.s01e01.en.pilot.mkv', True, 'en', True),
                ('shows/x/x.s01e02.pilot.mkv', True, 'en', False),
                ('shows/x/s02/x.s02e01.pilot.mkv', True, 'en', False),
                ('shows/x/x.s01e03.pilot.mkv', True, '', False),
                ('x.s01e04.mkv', False, 'en', False),
            )
        ]

        ret = t.media.mislabelled

        t.assertEqual(
            ret,
            frozenset({
                'shows/x/x.s01e02.pilot.mkv', 'shows/x/s02/x.s02e01.pilot.mkv',
            }),
        )  # fmt: skip

    def test_kept_episode(t) -> None:
        t.media._kept_episodes = {(1, 2): ['shows/x/a.mkv', 'shows/x/f.mkv']}

        with t.subTest('returns the kept copies of the code'):
            ret = t.media.kept_episode((1, 2))
            t.assertEqual(ret, ['shows/x/a.mkv', 'shows/x/f.mkv'])

        with t.subTest('returns no copy for a code without a kept copy'):
            ret = t.media.kept_episode((1, 3))
            t.assertEqual(ret, [])

    def test_placed_episode(t) -> None:
        kept, one, two, pair = (
            Mock(
                spec=['source', 'kept', 'codes'],
                source=source,
                kept=source == 'kept.mkv',
                codes=codes,
            )
            for source, codes in (
                ('kept.mkv', [(1, 1)]),
                ('one.mkv', [(1, 1)]),
                ('two.mkv', [(1, 1)]),
                ('pair.mkv', [(1, 2), (1, 3)]),
            )
        )
        for name, code, copies, expected in (
            ('the placed video', (1, 1), [one], ['one.mkv']),
            ('a kept and a placed video', (1, 1), [kept, one], []),
            ('2 placed videos', (1, 1), [one, two], []),
            ('the first episode of a video', (1, 2), [pair], ['pair.mkv']),
            ('the second episode of a video', (1, 3), [pair], []),
            ('an episode without a video', (1, 4), None, []),
        ):
            with t.subTest(name):
                t.media.by_code = {code: copies} if copies else {}

                ret = t.media.placed_episode(code)

                t.assertEqual(ret, expected)

    def test__kept_episodes(t) -> None:
        t.media.copies = [
            Mock(
                spec=['source', 'kept', 'codes'],
                source=source,
                kept=kept,
                codes=codes,
            )
            for source, kept, codes in (
                ('shows/x/a.mkv', True, [(1, 2)]),
                ('shows/x/c.mkv', True, [(1, 3)]),
                ('shows/x/d.mkv', True, [(1, 1), (1, 2)]),
                ('e.mkv', False, [(1, 2)]),
                ('shows/x/f.mkv', True, [(1, 2), (1, 3)]),
            )
        ]

        ret = t.media._kept_episodes

        t.assertEqual(
            ret,
            {
                (1, 2): ['shows/x/a.mkv', 'shows/x/f.mkv'],
                (1, 3): ['shows/x/c.mkv'],
                (1, 1): ['shows/x/d.mkv'],
            },
        )


class StagedCopyTests(TestCase):
    """Unit tests for video_library.placement.StagedCopy."""

    def test_kept(t) -> None:
        for kind, expected in (('keep', True), ('episode', False)):
            with t.subTest(kind):
                copy = StagedCopy(
                    source='a.mkv',
                    show='show.one',
                    folder='shows/show.one/s01',
                    label='',
                    labelled=False,
                    placement=Mock(spec=['kind'], kind=kind),
                )

                ret = copy.kept

                t.assertIs(ret, expected)

    @patch('video_library.placement.episode_codes', autospec=True)
    def test_codes(t, episode_codes: Mock) -> None:
        copy = StagedCopy(
            source='a.mkv',
            show='show.one',
            folder='shows/show.one/s01',
            label='',
            labelled=False,
            placement=Mock(spec=[]),
        )

        ret = copy.codes

        t.assertIs(ret, episode_codes.return_value)
        episode_codes.assert_called_once_with(copy.placement)

    def test_part(t) -> None:
        for label, kind, source, expected in (
            ('the part of the rule', 'episode', 'in/f.s01e01.cd2.mkv', 3),
            ('the part of a kept name', 'keep', 'x.d/x.s01e01.cd2.mkv', 2),
            ('none in a kept name', 'keep', 'x.cd1.d/x.s01e01.mkv', None),
        ):
            with t.subTest(label):
                copy = StagedCopy(
                    source=source,
                    show='x',
                    folder='shows/x',
                    label='',
                    labelled=False,
                    placement=Mock(spec=['kind', 'part'], kind=kind, part=3),
                )

                ret = copy.part

                t.assertEqual(ret, expected)

    def test_new(t) -> None:
        copy = StagedCopy(
            source='a.mkv',
            show='show.one',
            folder='shows/show.one/s01',
            label='',
            labelled=False,
            placement=Mock(spec=[]),
        )

        ret = copy.new

        t.assertEqual(ret, '')


class EpisodeFolderTests(TestCase):
    """Unit tests for video_library.placement.episode_folder."""

    def test_episode_folder(t) -> None:
        for regular, film_folder, expected in (
            (2, '', 'shows/show.one/s01'),
            (1, '', 'shows/show.one'),
            (2, 's01.film.one', 'shows/show.one/s01.film.one'),
        ):
            with t.subTest(expected):
                placement = Mock(
                    spec=['season', 'film_folder'],
                    season=1,
                    film_folder=film_folder,
                )

                ret = episode_folder('show.one', placement, regular)

                t.assertEqual(ret, expected)


class EpisodeCodesTests(TestCase):
    """Unit tests for video_library.placement.episode_codes."""

    def test_episode_codes(t) -> None:
        placement = Mock(
            spec=['season', 'episode', 'episode_count'],
            season=1,
            episode=99,
            episode_count=2,
        )

        ret = episode_codes(placement)

        t.assertEqual(ret, [(1, 99), (1, 100)])


class ExtraPathTests(TestCase):
    """Unit tests for video_library.placement.extra_path."""

    def test_names_the_extra_after_its_folder(t) -> None:
        for held in (
            'movies/coll.two/extras/Clip One.mkv',
            'movies/coll/extras.two/Clip One.mkv',
        ):
            with t.subTest(held):
                placement = Mock(
                    spec=['kind', 'extra_name', 'extension', 'held_path'],
                    kind='extra',
                    extra_name='clip.one',
                    extension='mkv',
                    held_path=held,
                )

                ret = extra_path('movies/coll', placement)

                t.assertEqual(ret, 'movies/coll/extras/coll.clip.one.mkv')

    def test_takes_the_folder_name_once(t) -> None:
        placement = Mock(
            spec=['kind', 'extra_name', 'extension', 'held_path'],
            kind='extra',
            extra_name='coll.clip.one',
            extension='mkv',
            held_path='',
        )

        ret = extra_path('movies/coll', placement)

        t.assertEqual(ret, 'movies/coll/extras/coll.clip.one.mkv')

    def test_keeps_the_path_of_a_held_extra(t) -> None:
        placement = Mock(
            spec=['kind', 'extra_name', 'extension', 'held_path'],
            kind='extra',
            extra_name='clip.one',
            extension='mkv',
            held_path='movies/coll/extras/more/Clip One.mkv',
        )

        ret = extra_path('movies/coll', placement)

        t.assertEqual(ret, 'movies/coll/extras/more/Clip One.mkv')

    def test_moves_a_file_that_is_no_video_along(t) -> None:
        placement = Mock(
            spec=['kind', 'held_path', 'extra_inner'],
            kind='extra_file',
            held_path='movies/Coll/extras/More/Book.pdf',
            extra_inner='more/book.pdf',
        )

        ret = extra_path('movies/coll', placement)

        t.assertEqual(ret, 'movies/coll/extras/more/book.pdf')


class FollowsCodeTests(TestCase):
    """Unit tests for video_library.placement.follows_code."""

    def test_empty_words_follow_each_code(t) -> None:
        for stem in ('x.s01e01', 'x.s01e01.pilot', 'x.s01e01e02.two.parts'):
            with t.subTest(stem):
                ret = follows_code(stem, '')
                t.assertIs(ret, True)

    def test_a_lead_follows_the_code(t) -> None:
        for stem, words in (
            ('x.s01e01.ja', 'ja'),
            ('x.s01e01.ja.pilot', 'ja'),
            ('x.s01e01e02.ja.en.two.parts', 'ja.en'),
        ):
            with t.subTest(stem):
                ret = follows_code(stem, words)
                t.assertIs(ret, True)

    def test_a_lead_elsewhere_does_not_follow_the_code(t) -> None:
        for stem in (
            'x.s01e01.pilot.ja',
            'x.s01e01.japan.pilot',
            'x.S01E01.ja.pilot',
        ):
            with t.subTest(stem):
                ret = follows_code(stem, 'ja')
                t.assertIs(ret, False)


class EpisodeNumbersTests(TestCase):
    """Unit tests for video_library.placement._episode_numbers."""

    def test_counts_from_the_first_episode(t) -> None:
        placement = Mock(
            spec=['episode', 'episode_count'], episode=99, episode_count=2
        )

        ret = _episode_numbers(placement)

        t.assertEqual(ret, range(99, 101))


class SubtitleTagsTests(TestCase):
    """Unit tests for video_library.placement.subtitle_tags."""

    def test_reads_the_tags_of_the_first_matching_form(t) -> None:
        for tail, expected in (
            ('.en', {'language': 'en'}),
            ('.EN.SDH', {'language': 'en', 'role': 'sdh'}),
            ('.English.Forced',
             {'language': 'english', 'role': 'forced'}),
            ('.eng.forced',
             {'language': 'eng', 'role': 'forced'}),
            ('.es.latam.2.forced',
             {'language': 'es', 'region': 'latam', 'number': '2',
              'role': 'forced'}),
            ('.pt.brazil',
             {'code': 'pt', 'region': 'brazil'}),
            ('.it.2.forced',
             {'code': 'it', 'number': '2', 'role': 'forced'}),
            ('.Chi.Simplified',
             {'code': 'chi', 'region': 'simplified'}),
            ('.2', {'number': '2'}),
            ('-SDH', {'role': 'sdh'}),
            ('-Forced', {'role': 'forced'}),
            ('.SDH', {'role': 'sdh'}),
            ('.forced', {'role': 'forced'}),
            ('.singalong', {'role': 'singalong'}),
            ('.singalong.sdh', {'role': 'singalong.sdh'}),
            ('.commentary', {'role': 'commentary'}),
            ('.English-SDH',
             {'language': 'english', 'role': 'sdh'}),
            ('.en.latam-forced',
             {'language': 'en', 'region': 'latam', 'role': 'forced'}),
            ('.it-forced',
             {'code': 'it', 'role': 'forced'}),
            ('_ENG', {'language': 'eng'}),
            ('_ENG-SDH',
             {'language': 'eng', 'role': 'sdh'}),
            ('.en.singalong',
             {'language': 'en', 'role': 'singalong'}),
            ('.en.commentary',
             {'language': 'en', 'role': 'commentary'}),
            ('.en.2.singalong',
             {'language': 'en', 'number': '2', 'role': 'singalong'}),
            ('.it.singalong',
             {'code': 'it', 'role': 'singalong'}),
            ('.en.singalong.sdh',
             {'language': 'en', 'role': 'singalong.sdh'}),
            ('.en.2.singalong.sdh',
             {'language': 'en', 'number': '2', 'role': 'singalong.sdh'}),
            ('.it.singalong.sdh',
             {'code': 'it', 'role': 'singalong.sdh'}),
            ('.sdh.en', {'role': 'sdh', 'language': 'en'}),
            ('-SDH_ENG', {'role': 'sdh', 'language': 'eng'}),
            ('.singalong.sdh.en',
             {'role': 'singalong.sdh', 'language': 'en'}),
            ('.forced.es.latam.2',
             {'role': 'forced', 'language': 'es', 'region': 'latam',
              'number': '2'}),
        ):  # fmt: skip
            with t.subTest(tail):
                ret = subtitle_tags(tail)
                t.assertEqual(ret, expected)

    def test_reads_no_tags_when_no_form_matches(t) -> None:
        for tail in (
            '.port.brazil',
            '',
            '.it',
            '.it.2',
            '.sdh.forced',
            '.forced.sdh.en',
            '.sdh.en.forced',
            '.sdh.2.en',
            '.sdh.it',
            # 250 characters, near the longest name of a file system.
            '.forced' * 35 + '.2.en',
            '.sdh.2',
            '.en.sdh.2',
            '.en-singalong',
            '.en-commentary',
            '-singalong',
            '.en.singalongxsdh',
            '.en.sdh.singalong',
            '.Extended.en.forced',
            '.en.100',
            '.en.\u017fdh',
            '.1\u0662',
            '_SDH',
            '-ENG',
            '_XYZ',
            '-Grp',
            '.sdh-forced',
        ):  # fmt: skip
            with t.subTest(tail):
                ret = subtitle_tags(tail)
                t.assertEqual(ret, {})


class WordsTests(TestCase):
    """Unit tests for video_library.placement._words."""

    def test_splits_at_each_separator(t) -> None:
        ret = _words('.No_FORCED-Tale 2.')
        t.assertEqual(ret, {'no', 'forced', 'tale', '2'})

    def test_folds_the_forms_of_a_letter(t) -> None:
        for label, text, expected in (
            ('long s', 'Engli\u017fh', 'english'),
            ('full-width letter', '\uff25nglish', 'english'),
            ('sharp s', 'Ru\u00dfian', 'russian'),
        ):
            with t.subTest(label):
                ret = _words(text)
                t.assertEqual(ret, {expected})


class IsTextSubtitleTests(TestCase):
    """Unit tests for video_library.placement.is_text_subtitle."""

    def test_reads_the_extension(t) -> None:
        for path, expected in (
            ('shows/x/x.en.srt', True),
            ('shows/x/x.SUB', True),
            ('shows/x/x.smi', True),
            ('shows/x/x.ass', False),
            ('shows/x.srt/x.mkv', False),
            ('shows/x/srt.nfo', False),
        ):
            with t.subTest(path):
                ret = is_text_subtitle(path)

                t.assertIs(ret, expected)

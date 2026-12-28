from errno import EIO, ENAMETOOLONG
from os import X_OK
from pathlib import Path, PurePosixPath
from unittest import TestCase
from unittest.mock import (
    MagicMock,
    Mock,
    PropertyMock,
    call,
    mock_open,
    patch,
    sentinel,
)

from video_library.check import (
    InfoItem,
    PlanCheck,
    PlanRows,
    Row,
    _info_item,
    _is_regular_episode,
    _movie_problems,
    _names_by_folder,
    _order_tag,
    _PreviewFolder,
    _read_info,
    _read_movie,
    _reading_line,
    _reading_problems,
    _show_names,
    _videos_by_folder,
    _widths_by_folder,
    resolve_preview,
)

SRC = 'video_library.check'
VALID = [
    Row('move', 'S/Show.S01E01.mkv', 'shows/show.one/show.one.s01e01.mkv', ''),
    Row('move', 'S/Show.S01E01.srt', 'shows/show.one/show.one.s01e01.en.srt',
        ''),
    Row('move', 'S/Show.S01E10.mkv',
        'shows/show.one/show.one.s01e10.a.title.mkv', 'case'),
    Row('move', 'S/Clip 1.mkv', 'shows/show.one/extras/show.one.clip.01.mkv',
        ''),
    Row('move', 'F/Film.mkv', 'movies/film.title.2001/film.title.2001.mkv',
        ''),
    Row('move', 'F/.actors/Some_Name.jpg',
        'movies/film.title.2001/.actors/Some_Name.jpg', ''),
    Row('remove', 'F/Release Notes.nfo', '_removed/F/Release Notes.nfo', ''),
    Row('delete', 'D/bad.mkv', '', ''),
    Row('create', '', 'shows/show.one/INFO.yaml', ''),
    Row('create', '', 'shows/show.one/extras/.nomedia', ''),
    Row('rmdir', 'F/.actors', '', ''),
    Row('rmdir', 'D', '', ''),
    Row('rmdir', 'F', '', ''),
    Row('rmdir', 'S', '', ''),
    Row('keep', 'movies/kept.2000/INFO.yaml', 'movies/kept.2000/INFO.yaml',
        ''),
    Row('keep', 'movies/kept.2000/Kept.srt', 'movies/kept.2000/Kept.srt', ''),
    Row('keep', 'movies/kept.2000/kept.2000.extended.mkv',
        'movies/kept.2000/kept.2000.extended.mkv', ''),
    Row('keep', 'movies/kept.2000/kept.mkv', 'movies/kept.2000/kept.mkv', ''),
]  # fmt: skip
FILES = [
    row.old
    for row in VALID
        if row.action in ('move', 'remove', 'delete', 'keep')
]  # fmt: skip
FOLDERS = ['S', 'F', 'F/.actors', 'D', 'movies', 'movies/kept.2000']


class PlanCheckTests(TestCase):
    """Unit tests for video_library.check.PlanCheck."""

    def setUp(t) -> None:
        t.listing = Mock(spec=['files', 'folders'], folders=FOLDERS)
        t.listing.files = [Mock(spec=['path'], path=path) for path in FILES]
        t.preview = MagicMock(spec=Path)
        t.preview.__truediv__.return_value.is_file.return_value = False
        t.plan_check = PlanCheck(t.listing, [], t.preview)

    def test_problems(t) -> None:
        with t.subTest('finds none in a valid plan'):
            t.plan_check._rows = VALID
            t.plan_check._created_folder = Mock(
                spec=['missing_paths'], missing_paths=[]
            )

            ret = t.plan_check.problems

            t.assertEqual(ret, [])

        with t.subTest('finds a new path with a name past 255 bytes'):
            t.plan_check._long_name_sizes = {'a/b.mkv': 256}

            ret = t.plan_check.problems

            t.assertEqual(
                ret,
                [
                    (
                        'new path holds a name of 256 bytes: a/b.mkv; a name '
                        'of at most 255 bytes'
                    )
                ],
            )

        with t.subTest('finds a preview path that leaves the preview folder'):
            t.plan_check._long_name_sizes = {}
            t.plan_check._preview_folder = Mock(
                spec=['leaving_paths'], leaving_paths=['a/INFO.yaml']
            )

            ret = t.plan_check.problems

            t.assertEqual(
                ret, ['preview path leaves the preview folder: a/INFO.yaml']
            )

        with t.subTest('finds a create row without its file'):
            t.plan_check._preview_folder = Mock(
                spec=['leaving_paths'], leaving_paths=[]
            )
            t.plan_check._created_folder = Mock(
                spec=['missing_paths'], missing_paths=['a/INFO.yaml']
            )

            ret = t.plan_check.problems

            t.assertEqual(
                ret,
                [
                    (
                        'create row without its file in the preview folder '
                        'of the plan: a/INFO.yaml; put the file there, or '
                        'run plan again with the listing and the catalog of '
                        'this plan'
                    )
                ],
            )

        with t.subTest('finds an INFO.yaml in both preview folders'):
            t.plan_check._created_folder = Mock(
                spec=['missing_paths'], missing_paths=[]
            )
            t.plan_check._second_folder = Mock(
                spec=['files', 'leaving_paths'],
                files=['a/INFO.yaml'],
                leaving_paths=[],
            )
            t.plan_check._planned_infos = {
                'a/INFO.yaml': Mock(
                    spec=['episode_lines', 'repeated_keys'],
                    episode_lines={},
                    repeated_keys={},
                )
            }

            ret = t.plan_check.problems

            t.assertEqual(
                ret, ['INFO.yaml in both preview folders: a/INFO.yaml']
            )

        with t.subTest('finds a --preview path that leaves its folder'):
            t.plan_check._second_folder = Mock(
                spec=['files', 'leaving_paths'],
                files=[],
                leaving_paths=['a/INFO.yaml'],
            )

            ret = t.plan_check.problems

            t.assertEqual(
                ret, ['--preview path leaves its folder: a/INFO.yaml']
            )

        for path in (
            'shows/show.one/show.one.s01e01e02.title.mkv',
            'shows/show.two/show.two.s01e001e002.title.mkv',
            'shows/show.one/show.one.s01e01e02e03.title.mkv',
        ):
            with t.subTest('finds none in a multi-episode name', path=path):
                t.plan_check.__dict__.pop('_preview_folder', None)
                t.plan_check.__dict__.pop('_second_folder', None)
                rows = list(VALID)
                rows[0] = Row('move', 'S/Show.S01E01.mkv', path, '')
                subtitle = path.replace('.mkv', '.en.srt')
                rows[1] = Row('move', 'S/Show.S01E01.srt', subtitle, '')
                t.plan_check._rows = rows
                t.plan_check.__dict__.pop('_new_names', None)
                t.plan_check.__dict__.pop('_video_stems', None)
                t.plan_check.__dict__.pop('_present_stems', None)

                ret = t.plan_check.problems

                t.assertEqual(ret, [])

        for path in (
            'movies/film.title.2001/film.title.2001.sbs.3d.mp4',
            'movies/film.title.2001/film.title.2001.hsbs.3d.mp4',
            'movies/film.title.2001/film.title.2001.3d.hsbs.mp4',
            'movies/film.title.2001/film.title.2001.extended.mp4',
            'shows/show.one/show.one.s01e01.htab.3d.mkv',
        ):
            with t.subTest(
                'finds none in a plain copy beside a labelled copy', path=path
            ):
                rows = list(VALID)
                rows[6] = Row('move', 'F/Release Notes.nfo', path, '')
                t.plan_check._rows = rows
                t.plan_check.__dict__.pop('_new_names', None)
                t.plan_check.__dict__.pop('_video_stems', None)
                t.plan_check.__dict__.pop('_present_stems', None)
                t.plan_check.__dict__.pop('_emptied_folders', None)

                ret = t.plan_check.problems

                t.assertEqual(ret, [])

        with t.subTest('finds none in a subtitle of a kept video'):
            rows = list(VALID)
            subtitle = 'movies/kept.2000/kept.2000.extended.en.srt'
            rows[1] = Row('move', 'S/Show.S01E01.srt', subtitle, '')
            t.plan_check._rows = rows
            t.plan_check.__dict__.pop('_new_names', None)
            t.plan_check.__dict__.pop('_video_stems', None)
            t.plan_check.__dict__.pop('_present_stems', None)
            t.plan_check.__dict__.pop('_emptied_folders', None)

            ret = t.plan_check.problems

            t.assertEqual(ret, [])

        with t.subTest('finds none in two labelled copies of a movie'):
            rows = list(VALID)
            stem = 'movies/film.title.2001/film.title.2001'
            rows[4] = Row('move', 'F/Film.mkv', f'{stem}.en.mkv', '')
            rows[6] = Row('move', 'F/Release Notes.nfo', f'{stem}.ja.mp4', '')
            t.plan_check._rows = rows
            t.plan_check.__dict__.pop('_new_names', None)
            t.plan_check.__dict__.pop('_video_stems', None)
            t.plan_check.__dict__.pop('_present_stems', None)
            t.plan_check.__dict__.pop('_emptied_folders', None)

            ret = t.plan_check.problems

            t.assertEqual(ret, [])

        with t.subTest('finds none in two labelled copies of an episode'):
            rows = list(VALID)
            stem = 'shows/show.one/show.one.s01e01'
            rows[0] = Row(
                'move', 'S/Show.S01E01.mkv', f'{stem}.en.pilot.mkv', ''
            )
            rows[1] = Row(
                'move', 'S/Show.S01E01.srt', f'{stem}.en.pilot.en.srt', ''
            )
            rows[3] = Row('move', 'S/Clip 1.mkv', f'{stem}.ja.pilot.mkv', '')
            t.plan_check._rows = rows
            t.plan_check.__dict__.pop('_new_names', None)
            t.plan_check.__dict__.pop('_video_stems', None)
            t.plan_check.__dict__.pop('_present_stems', None)
            t.plan_check.__dict__.pop('_emptied_folders', None)

            ret = t.plan_check.problems

            t.assertEqual(ret, [])

        stem = 'movies/film.title.2001/film.title.2001'
        for first, second in (
            ('mkv', 'mp4'),
            ('mkv', 'ja.mp4'),
            ('cd1.mkv', 'cd2.mkv'),
        ):
            with t.subTest(
                'finds none in the stems of open rows', second=second
            ):
                rows = list(VALID)
                rows[4] = Row('move', 'F/Film.mkv', f'{stem}.{first}', 'case')
                rows[6] = Row(
                    'move', 'F/Release Notes.nfo', f'{stem}.{second}', 'case'
                )
                t.plan_check._rows = rows
                t.plan_check.__dict__.pop('_new_names', None)
                t.plan_check.__dict__.pop('_video_stems', None)
                t.plan_check.__dict__.pop('_present_stems', None)
                t.plan_check.__dict__.pop('_emptied_folders', None)

                ret = t.plan_check.problems

                t.assertEqual(ret, [])

        for change, expected in (
            (
                {2: Row('move', 'S/Show.S01E10.mkv',
                        'shows/show.one/show.one.s01e10.a.title.mkv', 'Case')},
                ["row has a bad ruling 'Case': S/Show.S01E10.mkv"],
            ),
            (
                {0: Row('move', 'S/Show.S01E01.mkv',
                        f'shows/show.one/show.one.s01e{"9" * 5000}.mkv', '')},
                [('number of over 255 digits in a path of the row: move '
                  '"S/Show.S01E01.mkv"; correct the path in plan.tsv, or '
                  'write the plan again')],
            ),
            (
                {8: Row('create', '',
                        f'shows/show.one/show.one.s{"9" * 5000}e01.mkv', '')},
                [('number of over 255 digits in a path of the row: create '
                  f'"shows/show.one/show.one.s{"9" * 175}"...; correct the '
                  'path in plan.tsv, or write the plan again')],
            ),
            (
                {1: Row('move', 'S/Show.S01E01.mkv', 'x/y.mkv', '')},
                [
                    'file appears 2 times: S/Show.S01E01.mkv',
                    'file appears 0 times: S/Show.S01E01.srt',
                ],
            ),
            (
                {4: Row('move', 'F/Film.mkv',
                        'shows/show.one/show.one.s01e01.mkv', '')},
                [('new path used 2 times: '
                  'shows/show.one/show.one.s01e01.mkv; rows of F/Film.mkv '
                  'and S/Show.S01E01.mkv')],
            ),
            (
                {6: Row('move', 'F/Release Notes.nfo',
                        'movies/film.title.2001/Release Notes.nfo', '')},
                [('name breaks the rules: '
                  'movies/film.title.2001/Release Notes.nfo; '
                  'Release Notes.nfo: use words of a-z and 0-9, with a dot '
                  'or a dash between two words')],
            ),
            (
                {6: Row('move', 'F/Release Notes.nfo',
                        'movies/film.title.2001/Some Folder/Some Name.nfo',
                        '')},
                [('name breaks the rules: '
                  'movies/film.title.2001/Some Folder/Some Name.nfo; '
                  'Some Folder: use words of a-z and 0-9, with a dot or a '
                  'dash between two words')],
            ),
            (
                {3: Row('move', 'S/Clip 1.mkv',
                        'shows/show.one/extras/show.one.sample.mkv', '')},
                [('sample in path: '
                  'shows/show.one/extras/show.one.sample.mkv')],
            ),
            (
                {3: Row('move', 'S/Clip 1.mkv',
                        'shows/show.one/show.one.extra.mkv', '')},
                ['not an episode name: shows/show.one/show.one.extra.mkv'],
            ),
            (
                {3: Row('move', 'S/Clip 1.mkv',
                        'shows/show.one/show.one.extra.m4v', '')},
                ['not an episode name: shows/show.one/show.one.extra.m4v'],
            ),
            (
                {3: Row('move', 'S/Clip 1.mkv',
                        'shows/show.one/show.one.extra.wmv', '')},
                ['not an episode name: shows/show.one/show.one.extra.wmv'],
            ),
            (
                {3: Row('move', 'S/Clip 1.mkv',
                        'shows/show.one/show.one.extra.flv', '')},
                ['not an episode name: shows/show.one/show.one.extra.flv'],
            ),
            (
                {3: Row('move', 'S/Clip 1.mkv',
                        'shows/show.one/show.one.extra.ts', '')},
                ['not an episode name: shows/show.one/show.one.extra.ts'],
            ),
            (
                {3: Row('move', 'S/Clip 1.mkv',
                        'shows/show.one/show.one.s01e01.ja.part.2.mkv', '')},
                [('stem show.one.s01e01 is a prefix of '
                  'show.one.s01e01.ja.part.2 in shows/show.one')],
            ),
            (
                {3: Row('move', 'S/Clip 1.mkv',
                        'shows/show.one/show.one.s01e10.a.title.cut.m4v',
                        '')},
                [('stem show.one.s01e10.a.title is a prefix of '
                  'show.one.s01e10.a.title.cut in shows/show.one')],
            ),
            (
                {3: Row('move', 'S/Clip 1.mkv',
                        'shows/show.one/show.one.s01e01.ja.windows.media.wmv',
                        '')},
                [('stem show.one.s01e01 is a prefix of '
                  'show.one.s01e01.ja.windows.media in shows/show.one')],
            ),
            (
                {3: Row('move', 'S/Clip 1.mkv',
                        'shows/show.one/show.one.s01e01.ja.flash.video.flv',
                        '')},
                [('stem show.one.s01e01 is a prefix of '
                  'show.one.s01e01.ja.flash.video in shows/show.one')],
            ),
            (
                {0: Row('move', 'S/Show.S01E01.mkv',
                        'shows/show.one/show.one.s01e01.en.mkv', ''),
                 1: Row('move', 'S/Show.S01E01.srt',
                        'shows/show.one/show.one.s01e01.en.en.srt', ''),
                 3: Row('move', 'S/Clip 1.mkv',
                        'shows/show.one/show.one.s01e01.eng.mkv', '')},
                [('stem show.one.s01e01.en is a prefix of '
                  'show.one.s01e01.eng in shows/show.one')],
            ),
            (
                {1: Row('move', 'S/Show.S01E01.srt',
                        'shows/show.one/show.one.s01e01.sdh.srt', '')},
                [('not a subtitle name: '
                  'shows/show.one/show.one.s01e01.sdh.srt')],
            ),
            (
                {2: Row('move', 'S/Show.S01E10.mkv',
                        'shows/show.one/show.one.s01e10.the.s02e03.mkv',
                        '')},
                [('Kodi reads S01E10, S02E03 from '
                  'shows/show.one/show.one.s01e10.the.s02e03.mkv')],
            ),
            (
                {2: Row('move', 'S/Show.S01E10.mkv',
                        'shows/show.one/show.one.s01e10e11.the.s02e03.mkv',
                        '')},
                [('Kodi reads S01E10, S01E11, S02E03 from '
                  'shows/show.one/show.one.s01e10e11.the.s02e03.mkv')],
            ),
            (
                {3: Row('move', 'S/Clip 1.mkv',
                        'shows/show.one/show.one.s01e02.2.mkv', '')},
                [('Kodi reads S01E02.2 from '
                  'shows/show.one/show.one.s01e02.2.mkv')],
            ),
            (
                {3: Row('move', 'S/Clip 1.mkv',
                        'shows/show.one/show.one.s01e02.4k.mkv', '')},
                [('Kodi reads S01E02.4 from '
                  'shows/show.one/show.one.s01e02.4k.mkv')],
            ),
            (
                {3: Row('move', 'S/Clip 1.mkv',
                        'shows/show.one/show.one.s01e02.s01e03.mkv', '')},
                [('Kodi reads S01E02, S01E03 from '
                  'shows/show.one/show.one.s01e02.s01e03.mkv')],
            ),
            (
                {4: Row('move', 'F/Film.mkv',
                        'movies/film.dc.cut.2001/film.dc.cut.2001.mkv', '')},
                [("Kodi reads 'film' 2001 from "
                  'movies/film.dc.cut.2001/film.dc.cut.2001.mkv')],
            ),
            (
                {4: Row('move', 'F/Film.mkv',
                        'movies/film.title/film.title.hsbs.3d.mkv', '')},
                [("Kodi reads 'film title hsbs' from "
                  'movies/film.title/film.title.hsbs.3d.mkv')],
            ),
            (
                {10: Row('rmdir', 'F', '', ''),
                 12: Row('rmdir', 'F/.actors', '', '')},
                ['folder F is removed before a row inside it'],
            ),
            (
                {12: Row('rmdir', 'D', '', '')},
                ['folder appears 0 times as rmdir: F',
                 'folder appears 2 times as rmdir: D'],
            ),
            (
                {7: Row('delete', 'D/bad.mkv', 'x/bad.mkv', '')},
                [('bad row: delete D/bad.mkv x/bad.mkv; delete takes an old '
                  'path and no new path')],
            ),
            (
                {8: Row('copy', '', 'shows/show.one/INFO.yaml', '')},
                [('bad row: copy shows/show.one/INFO.yaml; the action is '
                  'one of move, remove, delete, rmdir, create, keep')],
            ),
            (
                {2: Row('move', 'S/Show.S01E10.mkv',
                        'shows/show.one/extras/Show.One.Clip.01.mkv', '')},
                [('new paths differ only in case: '
                  'shows/show.one/extras/Show.One.Clip.01.mkv and '
                  'shows/show.one/extras/show.one.clip.01.mkv'),
                 ('name breaks the rules: '
                  'shows/show.one/extras/Show.One.Clip.01.mkv; '
                  'Show.One.Clip.01.mkv: use words of a-z and 0-9, with a '
                  'dot or a dash between two words')],
            ),
            (
                {0: Row('move', 'S/Show.S01E01.mkv', 's/show.s01e01.mkv', ''),
                 1: Row('move', 'S/Show.S01E01.srt', 's/show.s01e01.en.srt',
                        '')},
                [('old and new paths differ only in case: '
                  'S/Show.S01E01.mkv and s/show.s01e01.mkv')],
            ),
            (
                {0: Row('move', 'S/Show.S01E01.mkv', 'f/film.mkv', ''),
                 1: Row('move', 'S/Show.S01E01.srt', 'f/film.en.srt', '')},
                [('new path f/film.mkv meets the old path of a later row: '
                  'F/Film.mkv')],
            ),
            (
                {14: Row('keep', 'movies/kept.2000/INFO.yaml',
                         'movies/kept.2000/notes.yaml', '')},
                [('bad row: keep movies/kept.2000/INFO.yaml '
                  'movies/kept.2000/notes.yaml; keep takes one path as its '
                  'old and its new path')],
            ),
            (
                {14: Row('keep', '', '', '')},
                [('bad row: keep; keep takes one path as its old and its '
                  'new path'),
                 'file appears 0 times: movies/kept.2000/INFO.yaml',
                 ('row for an unlisted file: ; not a file in --listing: '
                  'run plan')],
            ),
            (
                {6: Row('move', 'F/Release Notes.nfo',
                        'movies/kept.2000/INFO.yaml', '')},
                [('new path used 2 times: movies/kept.2000/INFO.yaml; rows '
                  'of F/Release Notes.nfo and movies/kept.2000/INFO.yaml')],
            ),
            (
                {6: Row('move', 'F/Release Notes.nfo',
                        'movies/kept.2000/info.yaml', '')},
                [('new paths differ only in case: movies/kept.2000/INFO.yaml '
                  'and movies/kept.2000/info.yaml')],
            ),
            (
                {4: Row('move', 'F/Film.mkv', 'movies/kept.2000/kept.2000.mkv',
                        '')},
                ['stem kept is a prefix of kept.2000 in movies/kept.2000'],
            ),
            (
                {6: Row('move', 'F/Release Notes.nfo',
                        'movies/film.title.2001/film.title.2001.mp4', '')},
                [('stem film.title.2001 names 2 videos in '
                  'movies/film.title.2001: film.title.2001.mkv, '
                  'film.title.2001.mp4')],
            ),
            (
                {6: Row('move', 'F/Release Notes.nfo',
                        'movies/film.title.2001/film.title.2001.ja.mp4', '')},
                [('stem film.title.2001 is a prefix of film.title.2001.ja in '
                  'movies/film.title.2001')],
            ),
            (
                {6: Row('move', 'F/Release Notes.nfo',
                        'movies/film.title.2001/film.title.2001.cut.mp4', '')},
                [('stem film.title.2001 is a prefix of film.title.2001.cut in '
                  'movies/film.title.2001')],
            ),
            (
                {6: Row('move', 'F/Release Notes.nfo',
                        'movies/film.title.2001/film.title.2001x.3d.mp4', '')},
                [('stem film.title.2001 is a prefix of '
                  'film.title.2001x.3d in movies/film.title.2001')],
            ),
            (
                {4: Row('move', 'F/Film.mkv',
                        'movies/film.one/film.one.mkv', ''),
                 6: Row('move', 'F/Release Notes.nfo',
                        'movies/film.one/film.one.hsbs.3d.mkv', '')},
                [("Kodi reads 'film one hsbs' from "
                  'movies/film.one/film.one.hsbs.3d.mkv'),
                 ('stem film.one is a prefix of film.one.hsbs.3d in '
                  'movies/film.one')],
            ),
            (
                {4: Row('move', 'F/Film.mkv',
                        'movies/film.title.2001/film.title.2001.cd1.mkv', ''),
                 6: Row('move', 'F/Release Notes.nfo',
                        'movies/film.title.2001/film.title.2001.cd3.mkv', '')},
                [('parts of a film without part 2 in movies/film.title.2001: '
                  'film.title.2001.cd1.mkv, film.title.2001.cd3.mkv; number '
                  'the parts from 1 without a gap by the key part of their '
                  'rules')],
            ),
            (
                {4: Row('move', 'F/Film.mkv',
                        'movies/film.title.2001/film.title.2001.cd1.mkv', '')},
                [('only 1 part of a film in movies/film.title.2001: '
                  'film.title.2001.cd1.mkv; add its other parts, take the key '
                  'part out of its rule, or give the film another '
                  'name')],
            ),
            (
                {4: Row('move', 'F/Film.mkv',
                        'movies/film.title.2001/film.title.2001.mkv', 'case'),
                 6: Row('move', 'F/Release Notes.nfo',
                        'movies/film.title.2001/film.title.2001.mkv', 'case')},
                [('new path used 2 times: '
                  'movies/film.title.2001/film.title.2001.mkv; rows of '
                  'F/Film.mkv and F/Release Notes.nfo')],
            ),
            (
                {4: Row('move', 'F/Film.mkv',
                        'movies/film.title.2001/film.title.2001.mkv', 'case'),
                 6: Row('move', 'F/Release Notes.nfo',
                        'movies/film.title.2001/film.title.2001.MKV', 'case')},
                [('new paths differ only in case: '
                  'movies/film.title.2001/film.title.2001.MKV and '
                  'movies/film.title.2001/film.title.2001.mkv'),
                 ('name breaks the rules: '
                  'movies/film.title.2001/film.title.2001.MKV; '
                  'film.title.2001.MKV: use words of a-z and 0-9, with a dot '
                  'or a dash between two words')],
            ),
            (
                {2: Row('move', 'S/Show.S01E10.mkv',
                        'shows/show.one/show.one.s01e100.a.title.mkv',
                        '')},
                [('episode numbers of 2 and 3 digits in shows/show.one: '
                  'show.one.s01e01.mkv, show.one.s01e100.a.title.mkv')],
            ),
        ):  # fmt: skip
            with t.subTest(expected[0]):
                rows = list(VALID)
                for index, row in change.items():
                    rows[index] = row
                t.plan_check._rows = rows
                t.plan_check.__dict__.pop('_new_names', None)
                t.plan_check.__dict__.pop('_video_stems', None)
                t.plan_check.__dict__.pop('_present_stems', None)
                t.plan_check.__dict__.pop('_emptied_folders', None)

                ret = t.plan_check.problems

                t.assertEqual(ret, expected)

        folder = 'movies/film.title.2001'
        for change, expected in (
            (
                {4: 'film.title.2001.dc', 7: 'film.title.hsbs.3d'},
                [
                    (
                        "Kodi reads 'film title hsbs' from "
                        f'{folder}/film.title.hsbs.3d.mkv'
                    )
                ],
            ),
            (
                {4: 'film.title.hsbs.3d'},
                [
                    (
                        "Kodi reads 'film title hsbs' from "
                        f'{folder}/film.title.hsbs.3d.mkv'
                    )
                ],
            ),
            (
                {4: 'film.title'},
                [f"Kodi reads 'film title' from {folder}/film.title.mkv"],
            ),
            (
                {4: 'film.title.2002'},
                [
                    (
                        "Kodi reads 'film title' 2002 from "
                        f'{folder}/film.title.2002.mkv'
                    )
                ],
            ),
            ({4: 'film.title.extended.2001'}, []),
            ({4: 'film.title.dc.2001'}, []),
            ({4: 'film.title.2001-dc'}, []),
            ({4: 'film.title-2001'}, []),
        ):
            with t.subTest('tests a folder with a year word', change=change):
                rows = list(VALID)
                for index, stem in change.items():
                    new = f'{folder}/{stem}.mkv'
                    rows[index] = Row('move', rows[index].old, new, '')
                t.plan_check._rows = rows
                t.plan_check.__dict__.pop('_new_names', None)
                t.plan_check.__dict__.pop('_video_stems', None)
                t.plan_check.__dict__.pop('_present_stems', None)
                t.plan_check.__dict__.pop('_emptied_folders', None)

                ret = t.plan_check.problems

                t.assertEqual(ret, expected)

        with t.subTest('finds a planned INFO.yaml without a kept entry'):
            t.plan_check._kept_keys = {'shows/a/INFO.yaml': ['a.kept.mkv']}
            t.plan_check._planned_infos = {
                'shows/a/INFO.yaml': Mock(
                    spec=['entries', 'episode_lines', 'repeated_keys'],
                    episode_lines={},
                    entries={},
                    repeated_keys={},
                ),
            }

            ret = t.plan_check.problems

            t.assertEqual(
                ret,
                [
                    (
                        'planned INFO.yaml without a kept entry: '
                        'a.kept.mkv in shows/a/INFO.yaml'
                    )
                ],
            )

        with t.subTest('finds a repeated key of a planned INFO.yaml'):
            t.plan_check._kept_keys = {}
            t.plan_check._planned_infos = {
                'shows/a/INFO.yaml': Mock(
                    spec=['episode_lines', 'repeated_keys'],
                    episode_lines={},
                    repeated_keys={'a.mkv': 2},
                ),
            }

            ret = t.plan_check.problems

            t.assertEqual(
                ret, ['INFO.yaml key used 2 times: a.mkv in shows/a/INFO.yaml']
            )

    def test__rows(t) -> None:
        with t.subTest('reads each line with four fields'):
            t.plan_check._lines = ['move\ta b\tc\t', 'rmdir\td\t\t']
            ret = t.plan_check._rows
            t.assertEqual(
                ret, [Row('move', 'a b', 'c', ''), Row('rmdir', 'd', '', '')]
            )

        with t.subTest('leaves out a line with another field count'):
            t.plan_check._lines = ['move\ta\tb', '', 'move\ta b\tc\t']
            t.plan_check.__dict__.pop('_rows', None)
            ret = t.plan_check._rows
            t.assertEqual(ret, [Row('move', 'a b', 'c', '')])

    def test__row_problems(t) -> None:
        for row, expected in (
            (
                Row('move', 'a/b', '', ''),
                'bad row: move a/b; move takes an old and a new path',
            ),
            (
                Row('remove', '', 'c/d', ''),
                'bad row: remove c/d; remove takes an old and a new path',
            ),
            (
                Row('rmdir', '', '', ''),
                'bad row: rmdir; rmdir takes an old path and no new path',
            ),
            (
                Row('create', '', '', ''),
                'bad row: create; create takes a new path and no old path',
            ),
        ):
            with t.subTest(row.action):
                t.plan_check._rows = [row]

                ret = t.plan_check._row_problems

                t.assertEqual(ret, [expected])

    def test__ruling_problems(t) -> None:
        with t.subTest('accepts an empty ruling and a ruling of the form'):
            t.plan_check._rows = [
                Row('move', 'a.mkv', 'b.mkv', ''),
                Row('create', '', 'c/INFO.yaml', 'copies-x.s01e01'),
            ]

            ret = t.plan_check._ruling_problems

            t.assertEqual(ret, [])

        with t.subTest('refuses a ruling of another form'):
            t.plan_check._rows = [
                Row('move', 'a.mkv', 'b.mkv', 'Case'),
                Row('create', '', 'c/INFO.yaml', 'a\x1bcase'),
                Row('rmdir', 'd', '', 'a case'),
            ]

            ret = t.plan_check._ruling_problems

            t.assertEqual(
                ret,
                [
                    "row has a bad ruling 'Case': a.mkv",
                    "row has a bad ruling 'a\\x1bcase': c/INFO.yaml",
                    "row has a bad ruling 'a case': d",
                ],
            )

    @patch(f'{SRC}.path_problem', autospec=True)
    def test__path_problems(t, path_problem: Mock) -> None:
        path_problem.side_effect = {
            'a/../b': 'refused: a/../b',
            'd/./e': 'refused: d/./e',
        }.get
        t.plan_check._rows = [
            Row('move', 'a.mkv', 'a/../b', ''),
            Row('delete', 'c.mkv', '', ''),
            Row('keep', 'd/./e', 'd/./e', ''),
        ]

        ret = t.plan_check._path_problems

        t.assertEqual(ret, ['refused: a/../b', 'refused: d/./e'])
        t.assertEqual(
            path_problem.mock_calls,
            [
                call('a.mkv'),
                call('a/../b'),
                call('c.mkv'),
                call(''),
                call('d/./e'),
            ],
        )

    def test__long_number_problems(t) -> None:
        way_out = 'correct the path in plan.tsv, or write the plan again'
        for name, row, expected in (
            ('passes 255 digits', Row('move', 'a', '9' * 255, ''), []),
            ('finds it in a new path', Row('move', 'a', '9' * 256, ''),
             [f'move "a"; {way_out}']),
            ('finds it in an old path', Row('delete', '9' * 256, '', ''),
             [f'delete "{"9" * 200}"...; {way_out}']),
            ('finds digits outside ASCII',
             Row('move', 'a', '\u0663' * 256, ''), [f'move "a"; {way_out}']),
            ('names a row 1 time', Row('keep', *['9' * 256] * 2, ''),
             [f'keep "{"9" * 200}"...; {way_out}']),
        ):  # fmt: skip
            with t.subTest(name):
                t.plan_check._rows = [row]

                ret = t.plan_check._long_number_problems

                line = 'number of over 255 digits in a path of the row: '
                t.assertEqual(ret, [f'{line}{end}' for end in expected])

    def test__long_name_problems(t) -> None:
        t.plan_check._long_name_sizes = {'a/b.mkv': 256, 'c.nfo': 300}

        ret = t.plan_check._long_name_problems

        t.assertEqual(
            ret,
            [
                (
                    'new path holds a name of 256 bytes: a/b.mkv; a name of '
                    'at most 255 bytes'
                ),
                (
                    'new path holds a name of 300 bytes: c.nfo; a name of at '
                    'most 255 bytes'
                ),
            ],
        )

    @patch(f'{SRC}.name_size', autospec=True)
    @patch(f'{SRC}.long_names', autospec=True)
    def test__long_name_sizes(t, long_names: Mock, name_size: Mock) -> None:
        long_names.side_effect = lambda path: {
            'a/b.mkv': ['b.mkv'],
            'c/d/e.nfo': ['c', 'e.nfo'],
        }.get(path, [])
        name_size.side_effect = {'b.mkv': 260, 'c': 256, 'e.nfo': 300}.get
        t.plan_check._rows = [
            Row('move', 'a.mkv', 'a/b.mkv', ''),
            Row('create', '', 'c/d/e.nfo', ''),
            Row('move', 'f.mkv', 'g/f.mkv', ''),
            Row('delete', 'h.mkv', '', ''),
        ]

        ret = t.plan_check._long_name_sizes

        t.assertEqual(ret, {'a/b.mkv': 260, 'c/d/e.nfo': 300})
        t.assertEqual(
            long_names.mock_calls,
            [call('a/b.mkv'), call('c/d/e.nfo'), call('g/f.mkv'), call('')],
        )
        t.assertEqual(
            name_size.mock_calls, [call('b.mkv'), call('c'), call('e.nfo')]
        )

    def test__line_problems(t) -> None:
        t.plan_check._lines = [
            'move\ta\tb',
            '',
            'move\ta\tb\t',
            'x\ty\tz\tw\tv',
        ]

        ret = t.plan_check._line_problems

        t.assertEqual(
            ret,
            [
                'bad line 1: 3 fields',
                'bad line 2: 1 field',
                'bad line 4: 5 fields',
            ],
        )

    def test__file_problems(t) -> None:
        t.listing.files = [
            Mock(spec=['path'], path=name)
            for name in ('New/a.mkv', '_removed/b.nfo')
        ]
        t.plan_check._removed_files = {'_removed/b.nfo': ['_removed/b.nfo']}
        rows = [Row('move', 'New/a.mkv', 'shows/a.mkv', '')]

        with t.subTest('does not need a row for a file under _removed'):
            t.plan_check._rows = rows
            ret = t.plan_check._file_problems
            t.assertEqual(ret, [])

        with t.subTest('refuses a row for a listed file under _removed'):
            t.plan_check._rows = [
                *rows,
                Row('remove', '_removed/b.nfo', '_removed/_removed/b.nfo', ''),
            ]

            ret = t.plan_check._file_problems

            t.assertEqual(
                ret, ['row for a listed file under _removed: _removed/b.nfo']
            )

        with t.subTest('refuses a new path of a listed file under _removed'):
            t.plan_check._rows = [
                Row('remove', 'New/a.mkv', '_removed/B.nfo', ''),
            ]

            ret = t.plan_check._file_problems

            t.assertEqual(
                ret,
                [
                    (
                        'new path meets a listed file under _removed: '
                        '_removed/B.nfo; _removed/b.nfo'
                    ),
                ],
            )

        with t.subTest('counts a keep row as the row of its file'):
            t.plan_check._rows = [Row('keep', 'New/a.mkv', 'New/a.mkv', '')]
            ret = t.plan_check._file_problems
            t.assertEqual(ret, [])

        with t.subTest('refuses a keep row for a listed file under _removed'):
            t.plan_check._rows = [
                *rows,
                Row('keep', '_removed/b.nfo', '_removed/b.nfo', ''),
            ]

            ret = t.plan_check._file_problems

            t.assertEqual(
                ret,
                [
                    'row for a listed file under _removed: _removed/b.nfo',
                    (
                        'new path meets a listed file under _removed: '
                        '_removed/b.nfo; _removed/b.nfo'
                    ),
                ],
            )

        with t.subTest('refuses a keep row for an unlisted file'):
            t.plan_check._rows = [*rows, Row('keep', 'c.mkv', 'c.mkv', '')]
            ret = t.plan_check._file_problems
            t.assertEqual(
                ret,
                [
                    (
                        'row for an unlisted file: c.mkv; not a file in '
                        '--listing: run plan'
                    )
                ],
            )

        with t.subTest('refuses a keep row for a listed folder'):
            t.plan_check._rows = [*rows, Row('keep', 'movies', 'movies', '')]

            ret = t.plan_check._file_problems

            t.assertEqual(
                ret,
                [
                    (
                        'row for an unlisted file: movies; not a file in '
                        '--listing: run plan'
                    )
                ],
            )

        with t.subTest('names the listed spelling of the new path'):
            t.plan_check._removed_files = {
                '_removed/d.nfo': ['_removed/D.nfo', '_removed/d.nfo'],
            }
            t.plan_check._rows = [
                Row('remove', 'New/a.mkv', '_removed/d.nfo', ''),
            ]

            ret = t.plan_check._file_problems

            t.assertEqual(
                ret,
                [
                    (
                        'new path meets a listed file under _removed: '
                        '_removed/d.nfo; _removed/d.nfo'
                    ),
                ],
            )

        with t.subTest('names the first listed spelling in sorted order'):
            t.plan_check._removed_files = {
                '_removed/d.nfo': ['_removed/D.nfo', '_removed/d.nfo'],
            }
            t.plan_check._rows = [
                Row('remove', 'New/a.mkv', '_removed/d.NFO', ''),
            ]

            ret = t.plan_check._file_problems

            t.assertEqual(
                ret,
                [
                    (
                        'new path meets a listed file under _removed: '
                        '_removed/d.NFO; _removed/D.nfo'
                    ),
                ],
            )

    def test__shared_problems(t) -> None:
        t.plan_check._rows = [
            Row('create', '', 'folder/INFO.yaml', ''),
            Row('move', 'old/notes.yaml', 'folder/INFO.yaml', ''),
            Row('move', 'old/a.mkv', 'folder/a.mkv', ''),
        ]

        ret = t.plan_check._shared_problems

        t.assertEqual(
            ret,
            [
                (
                    'new path used 2 times: folder/INFO.yaml; rows of create '
                    'and old/notes.yaml'
                )
            ],
        )

    def test__new_path_olds(t) -> None:
        t.plan_check._rows = [
            Row('create', '', 'new/INFO.yaml', ''),
            Row('move', 'old/notes.yaml', 'new/INFO.yaml', ''),
            Row('move', 'old/a.mkv', 'new/a.mkv', ''),
            Row('rmdir', 'old', '', ''),
        ]

        ret = t.plan_check._new_path_olds

        t.assertEqual(
            ret,
            {
                'new/INFO.yaml': ['create', 'old/notes.yaml'],
                'new/a.mkv': ['old/a.mkv'],
            },
        )

    def test__case_problems(t) -> None:
        with t.subTest('accepts kept paths that differ only in case'):
            t.plan_check._rows = [
                Row('keep', 'movies/x.2001/x.2001.EN.srt',
                    'movies/x.2001/x.2001.EN.srt', ''),
                Row('keep', 'movies/x.2001/x.2001.en.srt',
                    'movies/x.2001/x.2001.en.srt', ''),
            ]  # fmt: skip

            ret = t.plan_check._case_problems

            t.assertEqual(ret, [])

        with t.subTest('refuses a move row onto its own path'):
            t.plan_check._rows = [
                Row('move', 'shows/x/in.place.mkv', 'shows/x/in.place.mkv',
                    ''),
            ]  # fmt: skip

            ret = t.plan_check._case_problems

            t.assertEqual(
                ret,
                [
                    (
                        'move row onto its own path: shows/x/in.place.mkv: '
                        'give the file a keep rule'
                    ),
                ],
            )

        with t.subTest('refuses a move row that changes only the case'):
            t.plan_check._rows = [
                Row('move', 'shows/x/Case.Only.mkv', 'shows/x/case.only.mkv',
                    ''),
            ]  # fmt: skip

            ret = t.plan_check._case_problems

            t.assertEqual(
                ret,
                [
                    (
                        'old and new paths differ only in case: '
                        'shows/x/Case.Only.mkv and shows/x/case.only.mkv'
                    ),
                ],
            )

    def test__delete_problems(t) -> None:
        delete = Row('delete', 'shows/x/A.mkv', '', '')
        move = Row('move', 'New/a.mkv', 'shows/x/a.mkv', '')

        with t.subTest('refuses a new path of an earlier delete row'):
            t.plan_check._rows = [delete, move]

            ret = t.plan_check._delete_problems

            t.assertEqual(
                ret,
                [
                    (
                        'new path shows/x/a.mkv meets the old path of a '
                        'delete row: shows/x/A.mkv'
                    ),
                ],
            )

        with t.subTest('leaves a later delete row to the case check'):
            t.plan_check._rows = [move, delete]
            ret = t.plan_check._delete_problems
            t.assertEqual(ret, [])

    def test__removed_files(t) -> None:
        t.listing.files = [
            Mock(spec=['path'], path=path)
            for path in ('_removed/b.nfo', 'New/a.mkv', '_removed/B.nfo')
        ]

        ret = t.plan_check._removed_files

        t.assertEqual(
            ret, {'_removed/b.nfo': ['_removed/B.nfo', '_removed/b.nfo']}
        )

    def test__image_problems(t) -> None:
        with t.subTest('refuses a new image beside a kept image'):
            t.plan_check._kept_images = {'shows/x/poster': ['shows/x/P.png']}
            t.plan_check._rows = [
                Row('move', 'New/a.jpg', 'shows/x/Poster.JPG', ''),
                Row('move', 'New/b.jpg', 'shows/x/fanart.jpg', ''),
                Row('move', 'New/c.srt', 'shows/x/poster.srt', ''),
            ]

            ret = t.plan_check._image_problems

            t.assertEqual(
                ret,
                [
                    (
                        'new image beside a kept image of the same stem: '
                        'shows/x/Poster.JPG and shows/x/P.png; give 1 of the '
                        "2 a rule with action = 'remove'"
                    )
                ],
            )

        with t.subTest('leaves a kept image at the same path'):
            t.plan_check._kept_images = {'shows/x/a': ['shows/x/A.jpg']}
            t.plan_check._rows = [
                Row('move', 'New/a.jpg', 'shows/x/a.jpg', '')
            ]

            ret = t.plan_check._image_problems

            t.assertEqual(ret, [])

        with t.subTest('leaves a row with an open ruling'):
            t.plan_check._kept_images = {'shows/x/a': ['shows/x/a.png']}
            t.plan_check._rows = [
                Row('move', 'New/a.jpg', 'shows/x/a.jpg', 'case')
            ]

            ret = t.plan_check._image_problems

            t.assertEqual(ret, [])

    def test__kept_images(t) -> None:
        t.plan_check._rows = [
            Row('keep', 'shows/x/Poster.PNG', 'shows/x/Poster.PNG', ''),
            Row('keep', 'shows/x/poster.jpg', 'shows/x/poster.jpg', ''),
            Row('keep', 'shows/x/x.s01e01.mkv', 'shows/x/x.s01e01.mkv', ''),
            Row('move', 'New/b.jpg', 'shows/x/fanart.jpg', ''),
        ]

        ret = t.plan_check._kept_images

        t.assertEqual(
            ret,
            {'shows/x/poster': ['shows/x/Poster.PNG', 'shows/x/poster.jpg']},
        )

    def test__film_nfo_problems(t) -> None:
        t.plan_check._kept_movie_nfos = {'movies/f': 'movies/f/movie.nfo'}

        with t.subTest('refuses a new .nfo file beside a kept movie.nfo'):
            t.plan_check._rows = [
                Row('move', 'New/a.nfo', 'movies/F/f.nfo', ''),
                Row('move', 'New/b.nfo', 'movies/g/g.nfo', ''),
                Row('move', 'New/a.srt', 'movies/f/f.en.srt', ''),
            ]

            ret = t.plan_check._film_nfo_problems

            t.assertEqual(
                ret,
                [
                    (
                        'new .nfo file beside a kept movie.nfo: '
                        'movies/F/f.nfo and movies/f/movie.nfo; give 1 of '
                        "the 2 a rule with action = 'remove'"
                    )
                ],
            )

        with t.subTest('leaves a new file at the path of the kept file'):
            t.plan_check._rows = [
                Row('move', 'New/a.nfo', 'movies/f/Movie.nfo', '')
            ]

            ret = t.plan_check._film_nfo_problems

            t.assertEqual(ret, [])

        with t.subTest('leaves a row with an open ruling'):
            t.plan_check._rows = [
                Row('move', 'New/a.nfo', 'movies/f/f.nfo', 'case')
            ]

            ret = t.plan_check._film_nfo_problems

            t.assertEqual(ret, [])

    def test__kept_movie_nfos(t) -> None:
        t.plan_check._all_collection_names = {'c'}
        t.plan_check._rows = [
            Row('keep', path, path, '')
            for path in (
                'movies/F/Movie.nfo',
                'movies/f/f.nfo',
                'movies/f/extras/movie.nfo',
                'movies/c/010.0.g/movie.nfo',
                'movies/c/010.0.g/extras/movie.nfo',
                'shows/x/movie.nfo',
            )
        ]

        ret = t.plan_check._kept_movie_nfos

        t.assertEqual(
            ret,
            {
                'movies/f': 'movies/F/Movie.nfo',
                'movies/c/010.0.g': 'movies/c/010.0.g/movie.nfo',
            },
        )

    def test__show_film_problems(t) -> None:
        folder = 'shows/x/s01.f'
        episode = 'x.s01e02.mkv'
        line = (
            'film folder shows/x/s01.f holds a regular episode and a '
            '.nomedia file: x.s01e02.mkv and .nomedia; place the episode in '
            "its season folder, or give .nomedia a rule with action = 'remove'"
        )
        for case, files, expected in (
            ('a new episode', {episode: True, '.nomedia': False}, [line]),
            ('a new .nomedia', {episode: False, '.nomedia': True}, [line]),
            ('2 kept files', {episode: False, '.nomedia': False}, []),
            ('no .nomedia', {episode: True}, []),
            ('the film', {'x.s00e900.f.mkv': True, '.nomedia': True}, []),
        ):
            with t.subTest(case):
                t.plan_check._show_film_files = {folder: files}
                ret = t.plan_check._show_film_problems
                t.assertEqual(ret, expected)

    def test__show_film_files(t) -> None:
        t.plan_check._rows = [
            Row('keep', 'shows/x/s01.f/.nomedia', 'shows/x/s01.f/.nomedia',
                ''),
            Row('keep', 'shows/x/s01/.nomedia', 'shows/x/s01/.nomedia', ''),
            Row('keep', 'movies/x/s01.f/a.mkv', 'movies/x/s01.f/a.mkv', ''),
            Row('move', 'New/a.mkv', 'shows/x/s01.f/x.s01e02.mkv', ''),
            Row('move', 'New/b.mkv', 'shows/x/s01.2.g/x.s00e901.mkv', ''),
            Row('move', 'New/c.mkv', 'shows/x/s01.f/x.s01e03.mkv', 'case'),
        ]  # fmt: skip

        ret = t.plan_check._show_film_files

        t.assertEqual(
            ret,
            {
                'shows/x/s01.f': {'.nomedia': False, 'x.s01e02.mkv': True},
                'shows/x/s01.2.g': {'x.s00e901.mkv': True},
            },
        )

    def test__folder_problems(t) -> None:
        t.listing.folders = ['New', 'shows']
        rows = [
            Row('move', 'New/a.mkv', 'shows/a.mkv', ''),
            Row('rmdir', 'New', '', ''),
        ]
        t.plan_check._emptied_folders = {'New'}

        with t.subTest('accepts a folder that the plan does not empty'):
            t.plan_check._rows = rows
            ret = t.plan_check._folder_problems
            t.assertEqual(ret, [])

        with t.subTest('refuses an rmdir row of such a folder'):
            t.plan_check._rows = [*rows, Row('rmdir', 'shows', '', '')]

            ret = t.plan_check._folder_problems

            t.assertEqual(
                ret,
                [
                    (
                        'rmdir row for a folder that the plan does not empty: '
                        'shows'
                    ),
                ],
            )

        with t.subTest('refuses an rmdir row of an unlisted folder, once'):
            t.plan_check._rows = [
                *rows,
                Row('rmdir', 'zz', '', ''),
                Row('rmdir', 'aa', '', ''),
                Row('rmdir', 'zz', '', ''),
            ]

            ret = t.plan_check._folder_problems

            t.assertEqual(
                ret,
                [
                    (
                        'rmdir row for an unlisted folder: aa; not a folder '
                        'in --listing: run plan'
                    ),
                    (
                        'rmdir row for an unlisted folder: zz; not a folder '
                        'in --listing: run plan'
                    ),
                ],
            )

        with t.subTest('refuses an rmdir row of a listed file'):
            t.plan_check._rows = [*rows, Row('rmdir', 'D/bad.mkv', '', '')]

            ret = t.plan_check._folder_problems

            t.assertEqual(
                ret,
                [
                    (
                        'rmdir row for an unlisted folder: D/bad.mkv; not a '
                        'folder in --listing: run plan'
                    )
                ],
            )

    def test_names_the_option_of_the_listing(t) -> None:
        plan_check = PlanCheck(t.listing, [], t.preview, option='--batch')
        with t.subTest('names --batch in a row of an unlisted file'):
            plan_check._rows = [Row('move', 'zz.mkv', 'shows/zz.mkv', '')]

            ret = plan_check._file_problems

            t.assertIn(
                'row for an unlisted file: zz.mkv; not a file in --batch: '
                'run plan',
                ret,
            )

        with t.subTest('names --batch in an rmdir row of an unlisted folder'):
            plan_check._rows = [Row('rmdir', 'zz', '', '')]

            ret = plan_check._folder_problems

            t.assertIn(
                'rmdir row for an unlisted folder: zz; not a folder in '
                '--batch: run plan',
                ret,
            )

    @patch(f'{SRC}.emptied_folders', autospec=True)
    def test__emptied_folders(t, emptied_folders: Mock) -> None:
        t.listing.folders = sentinel.folders
        t.plan_check._rows = [
            Row('move', 'New/a.mkv', 'shows/x/a.mkv', ''),
            Row('rmdir', 'New', '', ''),
            Row('keep', 'shows/y/b.mkv', 'shows/y/b.mkv', ''),
        ]

        ret = t.plan_check._emptied_folders

        t.assertEqual(ret, emptied_folders.return_value)
        emptied_folders.assert_called_once_with(
            sentinel.folders, ['shows/x/a.mkv', '', 'shows/y/b.mkv']
        )

    def test__sample_problems(t) -> None:
        with t.subTest('finds sample in a path outside _removed'):
            t.plan_check._rows = [
                Row('move', 'S/Clip 1.mkv',
                    'shows/show.one/extras/show.one.sample.mkv', ''),
                Row('remove', 'S/Sample/clip.mkv', 'other/Sample/clip.mkv',
                    ''),
            ]  # fmt: skip

            ret = t.plan_check._sample_problems

            t.assertEqual(
                ret,
                [
                    (
                        'sample in path: '
                        'shows/show.one/extras/show.one.sample.mkv'
                    ),
                    'sample in path: other/Sample/clip.mkv',
                ],
            )

        with t.subTest('accepts sample in a path under _removed'):
            t.plan_check._rows = [
                Row('remove', 'S/Sample/clip.mkv',
                    '_removed/S/Sample/clip.mkv', ''),
            ]  # fmt: skip

            ret = t.plan_check._sample_problems

            t.assertEqual(ret, [])

        with t.subTest('accepts sample in a kept path'):
            t.plan_check._rows = [
                Row('keep', 'movies/x.2001/sample.jpg',
                    'movies/x.2001/sample.jpg', ''),
            ]  # fmt: skip

            ret = t.plan_check._sample_problems

            t.assertEqual(ret, [])

    def test__new_stems(t) -> None:
        t.plan_check._rows = [
            Row('move', 'first.mkv', 'folder/first.mkv', ''),
            Row('move', 'first.srt', 'folder/first.en.srt', ''),
            Row('keep', 'folder/kept.mkv', 'folder/kept.mkv', ''),
            Row('move', 'open.mkv', 'folder/open.mkv', 'case'),
        ]

        ret = t.plan_check._new_stems

        t.assertEqual(ret, {'folder': ['first']})

    def test__video_stems(t) -> None:
        t.plan_check._rows = [
            Row('move', 'first.mkv', 'folder/first.mkv', ''),
            Row('move', 'second.mp4', 'folder/second.title.mp4', ''),
            Row('move', 'first.srt', 'folder/first.en.srt', ''),
            Row('move', 'third.mkv', 'other/third.mkv', ''),
            Row('remove', 'removed.mkv', '_removed/removed.mkv', ''),
            Row('keep', 'folder/kept.mkv', 'folder/kept.mkv', ''),
        ]

        ret = t.plan_check._video_stems

        t.assertEqual(
            ret,
            {'folder': ['first', 'second.title', 'kept'], 'other': ['third']},
        )

    def test__present_paths(t) -> None:
        t.plan_check._rows = [
            Row('move', 'a.mkv', 'folder/a.mkv', 'case'),
            Row('remove', 'b.mkv', '_removed/b.mkv', ''),
            Row('keep', 'folder/c.mkv', 'folder/c.mkv', ''),
        ]
        t.plan_check._standing = Mock(
            spec=['paths'], paths=['folder/a.mkv', 'folder/d.mkv']
        )

        ret = t.plan_check._present_paths

        t.assertEqual(ret, ['folder/a.mkv', 'folder/c.mkv', 'folder/d.mkv'])

    def test__present_stems(t) -> None:
        t.plan_check._rows = [
            Row('move', 'first.mkv', 'folder/first.mkv', ''),
            Row('move', 'second.mp4', 'folder/second.title.mp4', ''),
            Row('move', 'first.srt', 'folder/first.en.srt', ''),
            Row('move', 'third.mkv', 'other/third.mkv', ''),
            Row('remove', 'removed.mkv', '_removed/removed.mkv', ''),
            Row('keep', 'folder/kept.mkv', 'folder/kept.mkv', ''),
        ]
        t.plan_check._standing = Mock(
            spec=['paths'], paths=['other/fourth.mkv', 'other/fourth.srt']
        )

        ret = t.plan_check._present_stems

        t.assertEqual(
            ret,
            {
                'folder': ['first', 'second.title', 'kept'],
                'other': ['third', 'fourth'],
            },
        )

    @patch(f'{SRC}.stems_collide', autospec=True)
    @patch.object(PlanCheck, '_listed_collections', new_callable=PropertyMock)
    @patch.object(PlanCheck, '_new_stems', new_callable=PropertyMock)
    def test__prefix_problems(
        t,
        new_stems: PropertyMock,
        listed_collections: PropertyMock,
        stems_collide: Mock,
    ) -> None:
        t.plan_check._collections = {'movies/c'}
        listed_collections.return_value = {'movies/d'}
        new_stems.return_value = {'movies/f': ['f.2']}
        t.plan_check._present_stems = {
            'movies/f': ['f', 'f.2'],
            'movies/kept': ['kept', 'kept.2'],
        }
        stems_collide.side_effect = lambda _, first, second, *names: (
            (first, second) == ('f', 'f.2')
        )

        ret = t.plan_check._prefix_problems

        t.assertEqual(ret, ['stem f is a prefix of f.2 in movies/f'])
        t.assertEqual(
            stems_collide.mock_calls,
            [
                call('movies/f', first, second, ['f.2'], {'c', 'd'})
                for first in ('f', 'f.2')
                for second in ('f', 'f.2')
            ],
        )

    @patch.object(PlanCheck, '_listed_collections', new_callable=PropertyMock)
    @patch.object(PlanCheck, '_new_stems', new_callable=PropertyMock)
    @patch.object(PlanCheck, '_video_names', new_callable=PropertyMock)
    def test__equal_stem_problems(
        t,
        video_names: PropertyMock,
        new_stems: PropertyMock,
        listed_collections: PropertyMock,
    ) -> None:
        t.plan_check._collections = {'movies/c'}
        listed_collections.return_value = {'movies/d'}
        # A list in reverse order stands in for the set of names, so that
        # the order of the names shows the sort.
        video_names.return_value = {
            'movies/film.2001': [
                'film.2001.mp4',
                'film.2001.mkv',
                'film.2001.en.mkv',
            ],
            'movies/kept.2000': ['kept.2000.mp4', 'kept.2000.mkv'],
        }

        with t.subTest('refuses a stem of two videos where one is new'):
            new_stems.return_value = {
                'movies/film.2001': ['film.2001', 'film.2001.en'],
            }

            ret = t.plan_check._equal_stem_problems

            t.assertEqual(
                ret,
                [
                    (
                        'stem film.2001 names 2 videos in movies/film.2001: '
                        'film.2001.mkv, film.2001.mp4'
                    )
                ],
            )

        with t.subTest('accepts a stem of two kept videos'):
            new_stems.return_value = {'movies/film.2001': ['film.2001.en']}

            ret = t.plan_check._equal_stem_problems

            t.assertEqual(ret, [])

        for folder in (
            'shows/x/extras',
            'shows/x/extras/more',
            'movies/x.2001/extras',
            'movies/c/extras',
            'movies/c/f.2001/extras',
            'movies/d/f.2001/extras',
        ):
            with t.subTest('accepts a pair in extras', folder=folder):
                video_names.return_value = {folder: {'x.mkv', 'x.mp4'}}
                new_stems.return_value = {folder: ['x', 'x']}

                ret = t.plan_check._equal_stem_problems

                t.assertEqual(ret, [])

        for folder in (
            'shows/x',
            'shows/extras',
            'movies/x.2001',
            'movies/extras',
            'movies/x.2001/f.2001/extras',
            'extras',
        ):
            with t.subTest('refuses a pair elsewhere', folder=folder):
                video_names.return_value = {folder: {'x.mkv', 'x.mp4'}}
                new_stems.return_value = {folder: ['x', 'x']}

                ret = t.plan_check._equal_stem_problems

                t.assertEqual(
                    ret, [f'stem x names 2 videos in {folder}: x.mkv, x.mp4']
                )

    @patch.object(PlanCheck, '_video_names', new_callable=PropertyMock)
    def test__stem_names(t, video_names: PropertyMock) -> None:
        # A list in reverse order stands in for the set of names, so that
        # the order of the names shows the sort.
        video_names.return_value = {
            'movies/film.2001': [
                'film.2001.mp4',
                'film.2001.mkv',
                'film.2001.en.mkv',
            ],
            'movies/kept.2000': ['kept.2000.mkv'],
        }

        ret = t.plan_check._stem_names

        t.assertEqual(
            ret,
            {
                'movies/film.2001': {
                    'film.2001': ['film.2001.mkv', 'film.2001.mp4'],
                    'film.2001.en': ['film.2001.en.mkv'],
                },
                'movies/kept.2000': {'kept.2000': ['kept.2000.mkv']},
            },
        )

    @patch(f'{SRC}._names_by_folder', autospec=True)
    def test__video_names(t, names_by_folder: Mock) -> None:
        t.plan_check._rows = [
            Row('move', 'a.mkv', 'folder/a.mkv', ''),
            Row('remove', 'b.mkv', '_removed/b.mkv', ''),
            Row('keep', 'folder/c.mkv', 'folder/c.mkv', ''),
        ]
        t.plan_check._standing = Mock(spec=['paths'], paths=['folder/d.mkv'])

        ret = t.plan_check._video_names

        t.assertIs(ret, names_by_folder.return_value)
        names_by_folder.assert_called_once_with(
            ['folder/a.mkv', 'folder/c.mkv', 'folder/d.mkv']
        )

    @patch.object(PlanCheck, '_collection_movies', new_callable=PropertyMock)
    @patch(f'{SRC}.stacks', autospec=True)
    def test__stack_problems(
        t, stacks: Mock, collection_movies: PropertyMock
    ) -> None:
        with t.subTest('refuses a stack that holds a new name'):
            stacks.return_value = [['film.2001.ca.mkv', 'film.2001.da.mkv']]
            collection_movies.return_value = {}
            t.plan_check._rows = [
                Row('keep', 'movies/film.2001/film.2001.ca.mkv',
                    'movies/film.2001/film.2001.ca.mkv', ''),
                Row('move', 'F/Film.mkv', 'movies/film.2001/film.2001.da.mkv',
                    ''),
            ]  # fmt: skip

            ret = t.plan_check._stack_problems

            t.assertEqual(
                ret,
                [
                    (
                        'Kodi stacks film.2001.ca.mkv and film.2001.da.mkv in '
                        'movies/film.2001'
                    ),
                ],
            )
            stacks.assert_called_once_with(
                {'film.2001.ca.mkv', 'film.2001.da.mkv'}
            )

        with t.subTest('accepts a stack of kept names beside a new name'):
            t.plan_check.__dict__.pop('_new_names', None)
            stacks.reset_mock()
            stacks.return_value = [['film.2001.ca.mkv', 'film.2001.da.mkv']]
            collection_movies.return_value = {}
            t.plan_check._rows = [
                Row('keep', 'movies/film.2001/film.2001.ca.mkv',
                    'movies/film.2001/film.2001.ca.mkv', ''),
                Row('keep', 'movies/film.2001/film.2001.da.mkv',
                    'movies/film.2001/film.2001.da.mkv', ''),
                Row('move', 'F/Film.mkv', 'movies/film.2001/film.2001.en.mkv',
                    ''),
            ]  # fmt: skip

            ret = t.plan_check._stack_problems

            t.assertEqual(ret, [])

        with t.subTest('accepts a stack in a folder without a new name'):
            t.plan_check.__dict__.pop('_new_names', None)
            stacks.reset_mock()
            stacks.return_value = [['kept.2000.ca.mkv', 'kept.2000.da.mkv']]
            collection_movies.return_value = {}
            t.plan_check._rows = [
                Row('keep', 'movies/kept.2000/kept.2000.ca.mkv',
                    'movies/kept.2000/kept.2000.ca.mkv', ''),
                Row('keep', 'movies/kept.2000/kept.2000.da.mkv',
                    'movies/kept.2000/kept.2000.da.mkv', ''),
            ]  # fmt: skip

            ret = t.plan_check._stack_problems

            t.assertEqual(ret, [])

        with t.subTest('walks the movie and collection film folders only'):
            stacks.reset_mock()
            stacks.return_value = []
            collection_movies.return_value = {
                'movies/x/010.0.film.one.2001': 'film.one.2001'
            }
            t.plan_check._rows = [
                Row('move', 'F/a.mkv',
                    'movies/film.2001/extras/film.2001.clip.mkv', ''),
                Row('move', 'S/a.mkv', 'shows/x/x.s01e01.mkv', ''),
                Row('move', 'O/a.mkv', 'other/x/a.mkv', ''),
                Row('move', 'M/a.mkv', 'movies/a.mkv', ''),
                Row('move', 'M/b.mkv', 'movies/b//b.mkv', ''),
                Row('move', 'F/b.mkv', 'movies/film.2001/film.2001.mkv', ''),
                Row('move', 'C/a.mkv',
                    'movies/x/010.0.film.one.2001/film.one.2001.mkv', ''),
            ]  # fmt: skip

            ret = t.plan_check._stack_problems

            t.assertEqual(ret, [])
            t.assertEqual(
                stacks.call_args_list,
                [call({'film.2001.mkv'}), call({'film.one.2001.mkv'})],
            )

        with t.subTest('refuses a stack in a collection film folder'):
            t.plan_check.__dict__.pop('_new_names', None)
            stacks.reset_mock()
            stacks.return_value = [
                ['film.one.2001.a.mkv', 'film.one.2001.b.mkv']
            ]
            collection_movies.return_value = {
                'movies/x/010.0.film.one.2001': 'film.one.2001'
            }
            t.plan_check._rows = [
                Row('move', 'C/a.mkv',
                    'movies/x/010.0.film.one.2001/film.one.2001.a.mkv', ''),
                Row('move', 'C/b.mkv',
                    'movies/x/010.0.film.one.2001/film.one.2001.b.mkv', ''),
            ]  # fmt: skip

            ret = t.plan_check._stack_problems

            t.assertEqual(
                ret,
                [
                    (
                        'Kodi stacks film.one.2001.a.mkv and '
                        'film.one.2001.b.mkv in movies/x/010.0.film.one.2001'
                    ),
                ],
            )
            stacks.assert_called_once_with(
                {'film.one.2001.a.mkv', 'film.one.2001.b.mkv'}
            )

        with t.subTest('leaves a stack of parts to the test of the parts'):
            t.plan_check.__dict__.pop('_new_names', None)
            stacks.reset_mock()
            stacks.return_value = [['film.2001.cd1.mkv', 'film.2001.cd2.mkv']]
            collection_movies.return_value = {}
            t.plan_check._rows = [
                Row('move', 'F/1.mkv', 'movies/film.2001/film.2001.cd1.mkv',
                    ''),
                Row('move', 'F/2.mkv', 'movies/film.2001/film.2001.cd2.mkv',
                    ''),
            ]  # fmt: skip

            ret = t.plan_check._stack_problems

            t.assertEqual(ret, [])

        with t.subTest('shows a folder in quotes when it needs them'):
            t.plan_check.__dict__.pop('_new_names', None)
            stacks.return_value = [['film.x.a.mkv', 'film.x.b.mkv']]
            collection_movies.return_value = {}
            t.plan_check._rows = [
                Row('move', 'F/a.mkv', 'movies/film x/film.x.a.mkv', ''),
                Row('move', 'F/b.mkv', 'movies/film x/film.x.b.mkv', ''),
            ]

            ret = t.plan_check._stack_problems

            t.assertEqual(
                ret,
                [
                    (
                        'Kodi stacks film.x.a.mkv and film.x.b.mkv in '
                        "'movies/film x'"
                    ),
                ],
            )

    @patch.object(PlanCheck, '_part_sets', new_callable=PropertyMock)
    def test__part_problems(t, part_sets: PropertyMock) -> None:
        part_sets.return_value = [
            Mock(spec=['problem'], problem=problem)
            for problem in ('fault', '', 'fault', 'other fault')
        ]

        ret = t.plan_check._part_problems

        t.assertEqual(ret, ['fault', 'other fault'])

    @patch.object(PlanCheck, '_shown_name', autospec=True)
    @patch.object(PlanCheck, '_part_names', new_callable=PropertyMock)
    @patch(f'{SRC}.PartSet', autospec=True)
    def test__part_sets(
        t, part_set: Mock, part_names: PropertyMock, shown_name: Mock
    ) -> None:
        part_names.return_value = [
            ('an episode', 'shows/x', {'x.s01e01.cd1.avi'}),
            ('a film', 'movies/kept', {'kept.cd1.avi'}),
        ]
        t.plan_check._rows = [
            Row('move', 'in/1.avi', 'shows/x/x.s01e01.cd1.avi', ''),
            Row('keep', 'movies/kept/kept.cd1.avi', 'movies/kept/kept.cd1.avi',
                ''),
        ]  # fmt: skip

        ret = t.plan_check._part_sets

        t.assertEqual(ret, [part_set.return_value])
        folder, names, form, noun = part_set.call_args.args
        t.assertEqual(
            (folder, names, noun),
            ('shows/x', {'x.s01e01.cd1.avi'}, 'an episode'),
        )

        # The second cycle calls the form that the first cycle passes.
        shown = form('name')

        t.assertIs(shown, shown_name.return_value)
        shown_name.assert_called_once_with(t.plan_check, 'shows/x', 'name')

    @patch.object(PlanCheck, '_episode_names', new_callable=PropertyMock)
    @patch.object(PlanCheck, '_film_names', new_callable=PropertyMock)
    def test__part_names(
        t, film_names: PropertyMock, episode_names: PropertyMock
    ) -> None:
        film_names.return_value = {'movies/f': {'f.mkv'}}
        episode_names.return_value = [('shows/x', {'x.s01e01.mkv'})]

        ret = t.plan_check._part_names

        t.assertEqual(
            ret,
            [
                ('a film', 'movies/f', {'f.mkv'}),
                ('an episode', 'shows/x', {'x.s01e01.mkv'}),
            ],
        )

    @patch.object(PlanCheck, '_in_extras', autospec=True)
    @patch.object(PlanCheck, '_video_names', new_callable=PropertyMock)
    def test__episode_names(
        t, video_names: PropertyMock, in_extras: Mock
    ) -> None:
        in_extras.side_effect = lambda _, folder: folder.endswith('extras')
        video_names.return_value = {
            'movies/f': {'f.s01e01.mkv'},
            'shows/x/s01': {'x.s01e01.cd1.mkv', 'x.s01e01e02.mkv', 'x.mkv'},
            'shows/x/extras': {'x.s01e01.clip.mkv'},
            'shows/y': {'y.s01e01.mkv'},
        }

        ret = t.plan_check._episode_names

        t.assertCountEqual(
            ret,
            [
                ('shows/x/s01', {'x.s01e01.cd1.mkv', 'x.s01e01e02.mkv'}),
                ('shows/x/s01', {'x.s01e01e02.mkv'}),
                ('shows/y', {'y.s01e01.mkv'}),
            ],
        )

    @patch(f'{SRC}._names_by_folder', autospec=True)
    def test__new_names(t, names_by_folder: Mock) -> None:
        t.plan_check._rows = [
            Row('move', 'a.mkv', 'folder/a.mkv', ''),
            Row('remove', 'b.mkv', '_removed/b.mkv', ''),
            Row('keep', 'folder/c.mkv', 'folder/c.mkv', ''),
            Row('move', 'd.mkv', 'folder/d.mkv', 'case'),
        ]

        ret = t.plan_check._new_names

        t.assertIs(ret, names_by_folder.return_value)
        names_by_folder.assert_called_once_with(['folder/a.mkv'])

    def test__subtitle_problems(t) -> None:
        stems = {'movies/film.2001': ['film.2001']}

        for name in (
            'film.2001.en.srt',
            'film.2001.und.srt',
            'film.2001.en.sdh.srt',
            'film.2001.en.singalong.srt',
            'film.2001.en.singalong.sdh.srt',
            'film.2001.en.commentary.srt',
            'film.2001.en.2.srt',
            'film.2001.en.10.srt',
            'film.2001.srt',
            'film.2001.2.idx',
            'film.2001.en.smi',
        ):
            with t.subTest('accepts a name of the convention', name=name):
                t.plan_check._present_stems = stems
                t.plan_check._rows = [
                    Row('move', 'F/Film.srt', f'movies/film.2001/{name}', ''),
                ]

                ret = t.plan_check._subtitle_problems

                t.assertEqual(ret, [])

        for name in (
            'film.2001.sdh.srt',
            'film.2001.en.sdh.2.srt',
            'film.2001.en.2.lyrics.srt',
            'film.2001.en.sdh.singalong.srt',
            'film.2001.en.singalongxsdh.srt',
            'film.2001.en.1.srt',
            'film.2001.en.02.srt',
            'film.2001.en.100.srt',
            'film.2001.en.2001.srt',
            'film.2001.en.1\u0662.srt',
            'film.2001.en.mexico.srt',
            'film.2001.en.latam.spain.srt',
            'film.2001.english.srt',
            'film.2001en.srt',
            'other.en.srt',
            'other.en.smi',
        ):
            with t.subTest('refuses a name off the convention', name=name):
                t.plan_check._present_stems = stems
                t.plan_check._rows = [
                    Row('move', 'F/Film.srt', f'movies/film.2001/{name}', ''),
                ]

                ret = t.plan_check._subtitle_problems

                t.assertEqual(
                    ret, [f'not a subtitle name: movies/film.2001/{name}']
                )

        for tags, label_tags in (
            ('.en.2.sdh', '.en.sdh'),
            ('.en.2.forced', '.en.forced'),
            ('.en.2.singalong', '.en.singalong'),
            ('.en.2.singalong.sdh', '.en.singalong.sdh'),
            ('.es.latam.2', '.es.latam'),
            ('.es.latam.2.forced', '.es.latam.forced'),
        ):
            with t.subTest('refuses a number beside a label', tags=tags):
                t.plan_check._present_stems = stems
                t.plan_check._rows = [
                    Row('move', 'F/Film.srt',
                        f'movies/film.2001/film.2001{tags}.srt', ''),
                ]  # fmt: skip

                ret = t.plan_check._subtitle_problems

                t.assertEqual(
                    ret,
                    [
                        (
                            'number beside a label: movies/film.2001/'
                            f'film.2001{tags}.srt; the label takes its '
                            f'place: film.2001{label_tags}.srt'
                        ),
                    ],
                )

        with t.subTest('accepts a number beside a label in a held-back row'):
            t.plan_check._present_stems = stems
            t.plan_check._rows = [
                Row('move', 'F/Film.srt',
                    'movies/film.2001/film.2001.en.2.sdh.srt', 'case'),
            ]  # fmt: skip

            ret = t.plan_check._subtitle_problems

            t.assertEqual(ret, [])

        with t.subTest('accepts a number after a longer video stem'):
            t.plan_check._present_stems = {
                'movies/film.2001': ['film.2001', 'film.2001.es.latam'],
            }
            t.plan_check._rows = [
                Row('move', 'F/Film.srt',
                    'movies/film.2001/film.2001.es.latam.2.srt', ''),
            ]  # fmt: skip

            ret = t.plan_check._subtitle_problems

            t.assertEqual(ret, [])

        with t.subTest('refuses a subtitle without a video in its folder'):
            t.plan_check._present_stems = stems
            t.plan_check._rows = [
                Row('move', 'F/Film.srt',
                    'movies/other.2002/film.2001.en.srt', ''),
            ]  # fmt: skip

            ret = t.plan_check._subtitle_problems

            t.assertEqual(
                ret,
                ['not a subtitle name: movies/other.2002/film.2001.en.srt'],
            )

        with t.subTest('reads the stem of each video in its folder'):
            t.plan_check._present_stems = {
                'shows/show': ['show.s01e01', 'show.s01e02'],
            }
            t.plan_check._rows = [
                Row('move', 'S/2.srt', 'shows/show/show.s01e02.en.srt', ''),
            ]

            ret = t.plan_check._subtitle_problems

            t.assertEqual(ret, [])

        with t.subTest('leaves out a file that is not a subtitle'):
            t.plan_check._present_stems = stems
            t.plan_check._rows = [
                Row('move', 'F/Poster.jpg',
                    'movies/film.2001/film.2001-poster.jpg', ''),
            ]  # fmt: skip

            ret = t.plan_check._subtitle_problems

            t.assertEqual(ret, [])

        with t.subTest('leaves out a subtitle under _removed'):
            t.plan_check._present_stems = stems
            t.plan_check._rows = [
                Row('remove', 'F/Film.srt', '_removed/F/Film.srt', ''),
            ]

            ret = t.plan_check._subtitle_problems

            t.assertEqual(ret, [])

    @patch.object(PlanCheck, '_collection_extras', new_callable=PropertyMock)
    @patch(f'{SRC}._reading_problems', autospec=True)
    @patch(f'{SRC}._movie_problems', autospec=True)
    @patch(f'{SRC}._episode_problems', autospec=True)
    @patch.object(PlanCheck, '_collection_movies', new_callable=PropertyMock)
    @patch.object(PlanRows, 'library_paths', new_callable=PropertyMock)
    def test__kodi_problems(
        t,
        library_paths: PropertyMock,
        collection_movies: PropertyMock,
        episode_problems: Mock,
        movie_problems: Mock,
        reading_problems: Mock,
        collection_extras: PropertyMock,
    ) -> None:
        collection_extras.return_value = {'movies/x/extras'}
        collection_movies.return_value = {
            'movies/x/010.0.film.one.2001': 'film.one.2001',
        }
        episode_problems.return_value = ['episode']
        movie_problems.return_value = ['movie']
        reading_problems.return_value = ['film']

        with t.subTest('replays an episode'):
            library_paths.return_value = ['shows/show.one/show.one.s01e01.mkv']

            ret = t.plan_check._kodi_problems

            t.assertEqual(ret, ['episode'])
            t.assertEqual(
                episode_problems.mock_calls,
                [call('shows/show.one/show.one.s01e01.mkv')],
            )

        with t.subTest('replays an episode of a folder named extras'):
            episode_problems.reset_mock()
            library_paths.return_value = [
                'shows/extras/s01/extras.pilot.mkv',
                'shows/x/s01/extras/x.pilot.mkv',
            ]

            ret = t.plan_check._kodi_problems

            t.assertEqual(ret, ['episode', 'episode'])
            t.assertEqual(
                episode_problems.mock_calls,
                [
                    call('shows/extras/s01/extras.pilot.mkv'),
                    call('shows/x/s01/extras/x.pilot.mkv'),
                ],
            )

        with t.subTest('replays a movie'):
            movie_problems.reset_mock()
            library_paths.return_value = ['movies/film.2001/film.2001.mkv']

            ret = t.plan_check._kodi_problems

            t.assertEqual(ret, ['movie'])
            t.assertEqual(
                movie_problems.mock_calls,
                [call('movies/film.2001/film.2001.mkv')],
            )

        with t.subTest('replays a film of a collection'):
            reading_problems.reset_mock()
            library_paths.return_value = [
                'movies/x/010.0.film.one.2001/film.one.2001.mkv'
            ]

            ret = t.plan_check._kodi_problems

            t.assertEqual(ret, ['film'])
            t.assertEqual(
                reading_problems.mock_calls,
                [
                    call(
                        'movies/x/010.0.film.one.2001/film.one.2001.mkv',
                        'film.one.2001',
                    )
                ],
            )

        with t.subTest('replays an extra of a film'):
            movie_problems.reset_mock()
            library_paths.return_value = ['movies/film.2001/extras/c.mkv']

            ret = t.plan_check._kodi_problems

            t.assertEqual(ret, ['movie'])
            t.assertEqual(
                movie_problems.mock_calls,
                [call('movies/film.2001/extras/c.mkv')],
            )

        with t.subTest('skips an extra of a collection'):
            library_paths.return_value = ['movies/x/extras/x.c.mkv']

            ret = t.plan_check._kodi_problems

            t.assertEqual(ret, [])

        with t.subTest('skips a show extra, a text file and another folder'):
            episode_problems.reset_mock()
            movie_problems.reset_mock()
            reading_problems.reset_mock()
            library_paths.return_value = [
                'shows/show.one/extras/clip.mkv',
                'movies/x/010.0.film.one.2001/INFO.yaml',
                'x/pack/clip.mkv',
            ]

            ret = t.plan_check._kodi_problems

            t.assertEqual(ret, [])
            t.assertEqual(
                episode_problems.mock_calls
                + movie_problems.mock_calls
                + reading_problems.mock_calls,
                [],
            )

        with t.subTest('skips a video under extras of a collection film'):
            reading_problems.reset_mock()
            library_paths.return_value = [
                'movies/x/010.0.film.one.2001/extras/clip.mkv',
                'movies/x/010.0.film.one.2001/extras/deep/clip.mkv',
            ]

            ret = t.plan_check._kodi_problems

            t.assertEqual(ret, [])
            reading_problems.assert_not_called()

    @patch(f'{SRC}.clean_title', autospec=True, return_value=('show', ''))
    @patch(f'{SRC}.FolderName', autospec=True)
    @patch.object(
        PlanCheck, '_new_shows', {'show.y', 'show.b', 'show.a', 'x' * 256}
    )
    def test__show_name_problems(
        t, folder_name: Mock, clean_title: Mock
    ) -> None:
        folder_name.side_effect = lambda name: Mock(
            spec=['misread_title'],
            misread_title='' if name == 'show.y' else 'show',
        )

        ret = t.plan_check._show_name_problems

        t.assertEqual(
            ret,
            [
                "Kodi reads 'show' from shows/show.a",
                "Kodi reads 'show' from shows/show.b",
            ],
        )
        t.assertEqual(clean_title.mock_calls, [call('show.a'), call('show.b')])

    @patch.object(
        PlanCheck, '_standing_paths', ['shows/show.library/INFO.yaml']
    )
    @patch.object(PlanRows, 'library_paths', new_callable=PropertyMock)
    def test__new_shows(t, library_paths: PropertyMock) -> None:
        t.listing.files = [Mock(spec=['path'], path='shows/show.listed/x.mkv')]
        library_paths.return_value = [
            f'shows/{name}/INFO.yaml'
            for name in ('show.library', 'show.listed', 'show.new')
        ]

        ret = t.plan_check._new_shows

        t.assertEqual(ret, {'show.new'})

    def test__movie_info_paths(t) -> None:
        with t.subTest('keeps a create row of an INFO.yaml in movies/'):
            t.plan_check._rows = [
                Row('create', '', 'movies/saga/INFO.yaml', ''),
            ]

            ret = t.plan_check._movie_info_paths

            t.assertEqual(ret, ['movies/saga/INFO.yaml'])

        with t.subTest('leaves out a row of another action'):
            t.plan_check.__dict__.pop('_movie_info_paths', None)
            t.plan_check._rows = [
                Row('move', 'F/INFO.yaml', 'movies/film/INFO.yaml', ''),
            ]

            ret = t.plan_check._movie_info_paths

            t.assertEqual(ret, [])

        with t.subTest('leaves out another file or a folder outside movies/'):
            t.plan_check.__dict__.pop('_movie_info_paths', None)
            t.plan_check._rows = [
                Row('create', '', 'movies/saga/README.md', ''),
                Row('create', '', 'shows/show.one/INFO.yaml', ''),
            ]

            ret = t.plan_check._movie_info_paths

            t.assertEqual(ret, [])

        with t.subTest('leaves out an INFO.yaml below a folder of movies/'):
            t.plan_check.__dict__.pop('_movie_info_paths', None)
            t.plan_check._rows = [
                Row('create', '', 'movies/saga/film.2001/INFO.yaml', ''),
            ]

            ret = t.plan_check._movie_info_paths

            t.assertEqual(ret, [])

        with t.subTest('leaves out a path that fails the path tests'):
            t.plan_check.__dict__.pop('_movie_info_paths', None)
            t.plan_check._rows = [
                Row('create', '', 'movies/../INFO.yaml', ''),
                Row('create', '', 'movies/a\x1b/INFO.yaml', ''),
            ]

            ret = t.plan_check._movie_info_paths

            t.assertEqual(ret, [])

    @patch(f'{SRC}._PreviewFolder', autospec=True)
    @patch.object(PlanCheck, '_created_file_paths', new_callable=PropertyMock)
    def test__created_folder(
        t, created_file_paths: PropertyMock, preview_folder: Mock
    ) -> None:
        ret = t.plan_check._created_folder

        t.assertEqual(ret, preview_folder.return_value)
        preview_folder.assert_called_once_with(
            t.preview, created_file_paths.return_value
        )

    def test__created_file_paths(t) -> None:
        t.plan_check._created_paths = {
            'passes/INFO.yaml',
            'and.passes/.nomedia',
            '',
            '../bad/INFO.yaml',
            'long/README.md',
            'leaving/INFO.yaml',
        }
        t.plan_check._long_name_sizes = {'long/README.md': 256}
        t.plan_check._preview_folder = Mock(
            spec=['leaving_paths'], leaving_paths=['leaving/INFO.yaml']
        )

        ret = t.plan_check._created_file_paths

        t.assertEqual(ret, ['and.passes/.nomedia', 'passes/INFO.yaml'])

    @patch.object(PlanCheck, '_preview_folder', new_callable=PropertyMock)
    def test__planned_infos(t, preview_folder: PropertyMock) -> None:
        preview_folder.return_value = Mock(spec=_PreviewFolder)

        ret = t.plan_check._planned_infos

        t.assertEqual(ret, preview_folder.return_value.read_texts.return_value)
        preview_folder.return_value.read_texts.assert_called_once_with()

    @patch(f'{SRC}._PreviewFolder', autospec=True)
    @patch.object(PlanCheck, '_planned_info_paths', new_callable=PropertyMock)
    def test__preview_folder(
        t, planned_info_paths: PropertyMock, preview_folder: Mock
    ) -> None:
        ret = t.plan_check._preview_folder

        t.assertEqual(ret, preview_folder.return_value)
        preview_folder.assert_called_once_with(
            t.preview, planned_info_paths.return_value
        )

    @patch.object(PlanCheck, '_preview_folder', new_callable=PropertyMock)
    def test__preview_path_problems(t, preview_folder: PropertyMock) -> None:
        preview_folder.return_value = Mock(
            spec=['leaving_paths'], leaving_paths=['a/INFO.yaml']
        )

        ret = t.plan_check._preview_path_problems

        t.assertEqual(
            ret, ['preview path leaves the preview folder: a/INFO.yaml']
        )

    @patch.object(PlanCheck, '_placed_videos', new_callable=PropertyMock)
    @patch.object(PlanCheck, '_movie_info_paths', new_callable=PropertyMock)
    def test__planned_info_paths(
        t, movie_info_paths: PropertyMock, placed_videos: PropertyMock
    ) -> None:
        movie_info_paths.return_value = ['movies/saga/INFO.yaml']
        placed_videos.return_value = {
            'movies/saga': ['movies/saga/saga.two.mkv'],
            'shows/a': ['shows/a/a.s01e01.mkv'],
        }
        t.plan_check._kept_keys = {
            'shows/a/INFO.yaml': ['a.kept.mkv'],
            'shows/k/INFO.yaml': ['k.kept.mkv'],
        }
        t.plan_check._created_info_paths = [
            'shows/a/INFO.yaml',
            'shows/c/INFO.yaml',
        ]

        ret = t.plan_check._planned_info_paths

        t.assertEqual(
            ret,
            [
                'movies/saga/INFO.yaml',
                'shows/a/INFO.yaml',
                'shows/k/INFO.yaml',
                'shows/c/INFO.yaml',
            ],
        )

    def test__created_info_paths(t) -> None:
        with t.subTest('keeps a create row of an INFO.yaml'):
            t.plan_check._rows = [
                Row('create', '', 'shows/a/INFO.yaml', ''),
                Row('create', '', 'movies/saga/INFO.yaml', ''),
            ]

            ret = t.plan_check._created_info_paths

            t.assertEqual(ret, ['shows/a/INFO.yaml', 'movies/saga/INFO.yaml'])

        with t.subTest('leaves out a row of another action'):
            t.plan_check.__dict__.pop('_created_info_paths', None)
            t.plan_check._rows = [
                Row('keep', 'shows/b/INFO.yaml', 'shows/b/INFO.yaml', ''),
            ]

            ret = t.plan_check._created_info_paths

            t.assertEqual(ret, [])

        with t.subTest('leaves out another file'):
            t.plan_check.__dict__.pop('_created_info_paths', None)
            t.plan_check._rows = [
                Row('create', '', 'shows/c/c.INFO.yaml', ''),
            ]

            ret = t.plan_check._created_info_paths

            t.assertEqual(ret, [])

        with t.subTest('leaves out a path that fails the path tests'):
            t.plan_check.__dict__.pop('_created_info_paths', None)
            t.plan_check._rows = [
                Row('create', '', 'shows/../INFO.yaml', ''),
            ]

            ret = t.plan_check._created_info_paths

            t.assertEqual(ret, [])

    def test__placed_videos(t) -> None:
        with t.subTest('keeps a moved video by its library folder'):
            t.plan_check._rows = [
                Row('move', 'S/a.mkv', 'shows/a/a.s01e01.mkv', ''),
                Row('move', 'S/b.mkv', 'shows/a/s01/a.s01e02.mkv', ''),
                Row('move', 'F/f.mkv', 'movies/f.2001/f.2001.mkv', ''),
            ]

            ret = t.plan_check._placed_videos

            t.assertEqual(
                ret,
                {
                    'shows/a': [
                        'shows/a/a.s01e01.mkv',
                        'shows/a/s01/a.s01e02.mkv',
                    ],
                    'movies/f.2001': ['movies/f.2001/f.2001.mkv'],
                },
            )

        for label, row in (
            (
                'leaves out a keep row',
                Row('keep', 'shows/a/a.mkv', 'shows/a/a.mkv', ''),
            ),
            (
                'leaves out a path under _removed',
                Row('move', 'S/c.mkv', '_removed/S/c.mkv', ''),
            ),
            (
                'leaves out a file that is not a video',
                Row('move', 'S/a.srt', 'shows/a/a.s01e01.en.srt', ''),
            ),
            (
                'leaves out a path outside a library folder',
                Row('move', 'S/d.mkv', 'shows/d.mkv', ''),
            ),
            (
                'leaves out a path that fails the path tests',
                Row('move', 'S/e.mkv', 'shows/a/../e.mkv', ''),
            ),
        ):
            with t.subTest(label):
                t.plan_check.__dict__.pop('_placed_videos', None)
                t.plan_check._rows = [row]

                ret = t.plan_check._placed_videos

                t.assertEqual(ret, {})

        with t.subTest('keeps each path of _paths_in_place after the moves'):
            t.plan_check.__dict__.pop('_placed_videos', None)
            t.plan_check._rows = [
                Row('move', 'S/a.mkv', 'shows/a/a.s01e01.mkv', ''),
            ]
            t.plan_check._paths_in_place = [
                'shows/b/b.s01e01.mkv',
                'shows/a/a.s01e02.mkv',
            ]

            ret = t.plan_check._placed_videos

            t.assertEqual(
                ret,
                {
                    'shows/a': [
                        'shows/a/a.s01e01.mkv',
                        'shows/a/a.s01e02.mkv',
                    ],
                    'shows/b': ['shows/b/b.s01e01.mkv'],
                },
            )

    @patch.object(PlanRows, 'kept', new_callable=PropertyMock)
    def test__paths_in_place(t, kept_paths: PropertyMock) -> None:
        rules = {
            path: Mock(spec=['action', 'other'], action=action, other=other)
            for path, action, other in (
                ('shows/a/placed.mkv', '', ''),
                ('shows/a/kept.mkv', 'keep', ''),
                ('shows/a/../bad-path.mkv', '', ''),
                ('shows/kit/talk.mkv', '', 'shows/kit'),
                ('other/kit/talk.mkv', '', 'other/kit'),
            )
        }
        t.plan_check._catalog = Mock(spec=['rule'])
        t.plan_check._catalog.rule.side_effect = rules.get
        for label, paths, expected in (
            (
                'keeps each path whose rule holds no action',
                [
                    'shows/a/placed.mkv',
                    'shows/a/kept.mkv',
                    'shows/a/without-rule.mkv',
                    'shows/a/../bad-path.mkv',
                ],
                ['shows/a/placed.mkv'],
            ),
            (
                'keeps a path in a Kodi library under a rule with other',
                ['shows/kit/talk.mkv'],
                ['shows/kit/talk.mkv'],
            ),
            (
                'leaves out a path outside a Kodi library',
                ['other/kit/talk.mkv'],
                [],
            ),
        ):
            with t.subTest(label):
                t.plan_check.__dict__.pop('_paths_in_place', None)
                kept_paths.return_value = paths

                ret = t.plan_check._paths_in_place

                t.assertEqual(ret, expected)

        with t.subTest('holds none without a catalog'):
            t.plan_check.__dict__.pop('_paths_in_place', None)
            t.plan_check._catalog = None

            ret = t.plan_check._paths_in_place

            t.assertEqual(ret, [])

    @patch.object(PlanCheck, '_carried', autospec=True)
    def test__kept_keys(t, carried: Mock) -> None:
        rules = {
            path: Mock(spec=['kept_entries'], kept_entries=kept)
            for path, kept in (
                ('shows/a/INFO.yaml', ['a.kept.mkv', 'a.carried.mkv']),
                ('shows/b/INFO.yaml', []),
                ('shows/c/INFO.yaml', ['c.kept.mkv']),
                ('other/d/INFO.yaml', ['d.kept.mkv']),
                ('shows/e/../INFO.yaml', ['e.kept.mkv']),
                ('shows/f/README.md', ['f.kept.mkv']),
            )
        }
        t.plan_check._catalog = Mock(spec=['rule'])
        t.plan_check._catalog.rule.side_effect = rules.get
        t.plan_check._created_paths = {
            'shows/a/INFO.yaml',
            'shows/b/INFO.yaml',
            'other/d/INFO.yaml',
            'shows/e/../INFO.yaml',
            'shows/f/README.md',
            'shows/g/INFO.yaml',
        }
        carried.side_effect = lambda plan_check, path, key: 'carried' in key

        with t.subTest('keeps the kept keys without a carried key'):
            t.plan_check._rows = [
                Row('remove', 'shows/a/INFO.yaml', '_removed/a', ''),
            ]

            ret = t.plan_check._kept_keys

            t.assertEqual(ret, {'shows/a/INFO.yaml': ['a.kept.mkv']})
            t.assertEqual(
                carried.mock_calls,
                [
                    call(t.plan_check, 'shows/a/INFO.yaml', 'a.kept.mkv'),
                    call(t.plan_check, 'shows/a/INFO.yaml', 'a.carried.mkv'),
                ],
            )

        for label, row, expected in (
            (
                'keeps the kept keys of a deleted file',
                Row('delete', 'shows/a/INFO.yaml', '', ''),
                {'shows/a/INFO.yaml': ['a.kept.mkv']},
            ),
            (
                'leaves out a file of another action',
                Row('keep', 'shows/a/INFO.yaml', 'shows/a/INFO.yaml', ''),
                {},
            ),
            (
                'leaves out a file whose rule keeps no entry',
                Row('delete', 'shows/b/INFO.yaml', '', ''),
                {},
            ),
            (
                'leaves out a file that no create row writes again',
                Row('delete', 'shows/c/INFO.yaml', '', ''),
                {},
            ),
            (
                'leaves out a file outside a Kodi library',
                Row('delete', 'other/d/INFO.yaml', '', ''),
                {},
            ),
            (
                'leaves out a path that fails the path tests',
                Row('delete', 'shows/e/../INFO.yaml', '', ''),
                {},
            ),
            (
                'leaves out a file other than INFO.yaml',
                Row('delete', 'shows/f/README.md', '', ''),
                {},
            ),
            (
                'leaves out a file without a rule',
                Row('delete', 'shows/g/INFO.yaml', '', ''),
                {},
            ),
        ):
            with t.subTest(label):
                carried.reset_mock()
                t.plan_check.__dict__.pop('_kept_keys', None)
                t.plan_check._rows = [row]

                ret = t.plan_check._kept_keys

                t.assertEqual(ret, expected)

        with t.subTest('holds none without a catalog'):
            t.plan_check.__dict__.pop('_kept_keys', None)
            t.plan_check._catalog = None

            ret = t.plan_check._kept_keys

            t.assertEqual(ret, {})

    @patch(f'{SRC}.key_owner', autospec=True)
    def test__carried(t, key_owner: Mock) -> None:
        t.plan_check._old_paths = sentinel.old_paths
        t.plan_check._moved_paths = ['shows/a/extras/a.clip.mkv']
        for label, owner, expected in (
            ('finds a key whose owner a move row takes',
             'shows/a/extras/a.clip.mkv', True),
            ('leaves a key whose owner stays', 'shows/a/a.clip.mkv', False),
            ('leaves a key without an owner', '', False),
        ):  # fmt: skip
            with t.subTest(label):
                key_owner.reset_mock()
                key_owner.return_value = owner

                ret = t.plan_check._carried('shows/a/INFO.yaml', 'a.clip.mkv')

                t.assertIs(ret, expected)
                key_owner.assert_called_with(
                    sentinel.old_paths, 'shows/a', 'a.clip.mkv'
                )

    def test__carried_paths(t) -> None:
        t.plan_check._kept_owners = {'a.mkv', 'kept.mkv'}
        t.plan_check._rows = [
            Row('move', 'a.mkv', 'carried.mkv', ''),
            Row('move', 'b.mkv', 'moved.mkv', ''),
            Row('keep', 'kept.mkv', 'kept.mkv', ''),
        ]

        ret = t.plan_check._carried_paths

        t.assertEqual(ret, {'carried.mkv'})

    @patch(f'{SRC}.PlanCheck._rule_keys', new_callable=PropertyMock)
    @patch(f'{SRC}.key_owner', autospec=True)
    def test__kept_owners(
        t, key_owner: Mock, _rule_keys: PropertyMock
    ) -> None:
        _rule_keys.return_value = {
            'shows/a/INFO.yaml': ['a.mkv', 's01/b.mkv'],
            'shows/a/s01/INFO.yaml': ['c.mkv'],
        }
        t.plan_check._old_paths = sentinel.old_paths
        t.plan_check._old_video_folders = {'shows/a'}

        ret = t.plan_check._kept_owners

        t.assertEqual(ret, {key_owner.return_value})
        key_owner.assert_called_once_with(
            sentinel.old_paths, 'shows/a', 'a.mkv'
        )

    def test__old_video_folders(t) -> None:
        video, film = 'shows/a/s01/a.mkv', 'movies/c/f1/f1.mkv'
        t.plan_check._old_paths = {video, 'shows/a/s01/INFO.yaml', film}

        ret = t.plan_check._old_video_folders

        t.assertEqual(ret, {'shows/a', 'movies/c/f1'})

    def test__old_paths(t) -> None:
        t.plan_check._rows = [
            Row('keep', 'shows/b/b.mkv', 'shows/b/b.mkv', ''),
            Row('create', '', 'shows/b/INFO.yaml', ''),
        ]

        ret = t.plan_check._old_paths

        t.assertEqual(ret, frozenset({'shows/b/b.mkv'}))

    def test__moved_paths(t) -> None:
        t.plan_check._rows = [
            Row('move', 'S/a.mkv', 'shows/a/a.s01e01.mkv', ''),
            Row('keep', 'shows/b/b.mkv', 'shows/b/b.mkv', ''),
            Row('remove', 'S/c.mkv', '_removed/S/c.mkv', ''),
        ]

        ret = t.plan_check._moved_paths

        t.assertEqual(ret, ['S/a.mkv'])

    def test__created_paths(t) -> None:
        t.plan_check._rows = [
            Row('create', '', 'shows/a/INFO.yaml', ''),
            Row('remove', 'shows/b/INFO.yaml', '_removed/b', ''),
        ]

        ret = t.plan_check._created_paths

        t.assertEqual(ret, {'shows/a/INFO.yaml'})

    @patch(f'{SRC}._info_item', autospec=True)
    @patch(f'{SRC}.covers', autospec=True)
    @patch.object(PlanCheck, '_cover_infos', new_callable=PropertyMock)
    @patch.object(PlanCheck, '_placed_videos', new_callable=PropertyMock)
    def test__cover_problems(
        t,
        placed_videos: PropertyMock,
        cover_infos: PropertyMock,
        covers: Mock,
        info_item: Mock,
    ) -> None:
        entries = {'a.s01e01.mkv': 'entry'}
        cover_infos.return_value = {
            'shows/a/INFO.yaml': Mock(spec=['entries'], entries=entries),
        }
        info_item.side_effect = lambda path, folder: f'{folder}: {path}'
        covers.side_effect = lambda keys, item: item.endswith('e01.mkv')

        with t.subTest('refuses a video that no key covers'):
            placed_videos.return_value = {
                'shows/a': ['shows/a/a.s01e01.mkv', 'shows/a/a.s01e02.mkv'],
            }

            ret = t.plan_check._cover_problems

            t.assertEqual(
                ret, ['video without an INFO.yaml entry: shows/a/a.s01e02.mkv']
            )
            t.assertEqual(
                covers.mock_calls,
                [
                    call(entries, 'shows/a: shows/a/a.s01e01.mkv'),
                    call(entries, 'shows/a: shows/a/a.s01e02.mkv'),
                ],
            )

        with t.subTest('leaves out a folder without a planned INFO.yaml'):
            covers.reset_mock()
            placed_videos.return_value = {'shows/b': ['shows/b/b.s01e01.mkv']}

            ret = t.plan_check._cover_problems

            t.assertEqual(ret, [])
            t.assertEqual(covers.mock_calls, [])

    @patch.object(PlanCheck, '_cover_infos', new_callable=PropertyMock)
    def test__repeated_key_problems(t, cover_infos: PropertyMock) -> None:
        cover_infos.return_value = {
            'shows/a/INFO.yaml': Mock(
                spec=['repeated_keys'], repeated_keys={'a.mkv': 2, 'b.mkv': 3}
            ),
            'shows/b/INFO.yaml': Mock(
                spec=['repeated_keys'], repeated_keys={}
            ),
        }

        ret = t.plan_check._repeated_key_problems

        t.assertEqual(
            ret,
            [
                'INFO.yaml key used 2 times: a.mkv in shows/a/INFO.yaml',
                'INFO.yaml key used 3 times: b.mkv in shows/a/INFO.yaml',
            ],
        )

    @patch(f'{SRC}.PlanCheck._cover_infos', new_callable=PropertyMock)
    @patch(
        f'{SRC}.episodes_stop',
        autospec=True,
        side_effect=lambda value, codes, key, path: (
            value and f'{value} {codes} {key} {path}'
        ),
    )
    def test__episode_line_problems(
        t, episodes_stop: Mock, _cover_infos: PropertyMock
    ) -> None:
        lines = {
            'x.s01e01e02.mkv': 'v',
            'x.s01e03.mkv': '',
            's01': 'w',
            'kept.mkv': 'k',
            'carried.mkv': 'c',
            'placed.mkv': 'p',
        }
        carried = 'shows/x/s01/carried.mkv'
        t.plan_check._carried_paths = {carried, 'shows/y/placed.mkv'}
        t.plan_check._placed_videos = {
            'shows/x': [carried, 'shows/x/placed.mkv']
        }
        t.plan_check._kept_keys = {'shows/x/INFO.yaml': ['kept.mkv']}
        _cover_infos.return_value = {
            'shows/x/INFO.yaml': Mock(
                spec=['episode_lines'], episode_lines=lines
            )
        }

        ret = t.plan_check._episode_line_problems

        t.assertEqual(
            ret,
            [
                'v [(1, 1), (1, 2)] x.s01e01e02.mkv shows/x/INFO.yaml',
                'w [] s01 shows/x/INFO.yaml',
                'p [] placed.mkv shows/x/INFO.yaml',
            ],
        )

    @patch.object(PlanCheck, '_cover_infos', new_callable=PropertyMock)
    def test__film_line_problems(t, cover_infos: PropertyMock) -> None:
        held = Mock(spec=['held_titles'], held_titles=True)
        plain = Mock(spec=['held_titles'], held_titles=False)
        cover_infos.return_value = {
            'movies/f1.2001/INFO.yaml': held,
            'movies/f2.2001/INFO.yaml': plain,
            'shows/x/INFO.yaml': held,
        }

        ret = t.plan_check._film_line_problems

        t.assertEqual(
            ret,
            [
                (
                    'held_titles in the INFO.yaml of a film folder: '
                    'movies/f1.2001/INFO.yaml; take the line out of the '
                    'planned file'
                )
            ],
        )

    @patch.object(PlanCheck, '_cover_infos', new_callable=PropertyMock)
    def test__kept_key_problems(t, cover_infos: PropertyMock) -> None:
        cover_infos.return_value = {
            'shows/a/INFO.yaml': Mock(
                spec=['entries'], entries={'a.held.mkv': 'entry'}
            ),
        }

        with t.subTest('refuses a kept key that the planned file lacks'):
            t.plan_check._kept_keys = {
                'shows/a/INFO.yaml': ['a.held.mkv', 'a.lost.mkv'],
            }

            ret = t.plan_check._kept_key_problems

            t.assertEqual(
                ret,
                [
                    (
                        'planned INFO.yaml without a kept entry: '
                        'a.lost.mkv in shows/a/INFO.yaml'
                    )
                ],
            )

        with t.subTest('leaves out a path without a planned INFO.yaml'):
            t.plan_check._kept_keys = {'shows/b/INFO.yaml': ['b.lost.mkv']}

            ret = t.plan_check._kept_key_problems

            t.assertEqual(ret, [])

    @patch.object(PlanCheck, '_unkeyed_episodes', new_callable=PropertyMock)
    def test__copy_problems(t, unkeyed_episodes: PropertyMock) -> None:
        line = 'video without its own INFO.yaml key: '

        with t.subTest('refuses each video of a shared episode code'):
            unkeyed_episodes.return_value = {
                ('shows/a', (1, 1), 1): [
                    'shows/a/a.s01e01.mkv',
                    'shows/a/a.s01e01.hand.mkv',
                ],
            }

            ret = t.plan_check._copy_problems

            t.assertEqual(
                ret,
                [
                    f'{line}shows/a/a.s01e01.mkv',
                    f'{line}shows/a/a.s01e01.hand.mkv',
                ],
            )

        with t.subTest('passes one video of an episode code'):
            unkeyed_episodes.return_value = {
                ('shows/a', (1, 1), 1): ['shows/a/a.s01e01.mkv'],
                ('shows/a', (1, 1), 2): ['shows/a/a.s01e01e02.mkv'],
            }

            ret = t.plan_check._copy_problems

            t.assertEqual(ret, [])

    @patch(f'{SRC}._info_item', autospec=True)
    @patch(f'{SRC}.covers', autospec=True)
    @patch.object(PlanCheck, '_kept_videos', new_callable=PropertyMock)
    @patch.object(PlanCheck, '_placed_videos', new_callable=PropertyMock)
    def test__unkeyed_episodes(
        t,
        placed_videos: PropertyMock,
        kept_videos: PropertyMock,
        covers: Mock,
        info_item: Mock,
    ) -> None:
        entries = {'a.s01e02.mkv': 'entry', 's01e01-s01e03': 'entry'}
        info = Mock(spec=['entries'], entries=entries)
        t.plan_check._planned_infos = {
            'shows/a/INFO.yaml': info,
            'shows/b/INFO.yaml': info,
        }
        items = {
            'shows/a/a.s01e01.mkv': InfoItem(
                'a.s01e01.mkv', (1, 1), {}, '', False
            ),
            'shows/a/a.s01e02.mkv': InfoItem(
                'a.s01e02.mkv', (1, 2), {}, '', False
            ),
            'shows/a/a.s01e01e02.mkv': InfoItem(
                'a.s01e01e02.mkv', (1, 1), {}, '', False, count=2
            ),
            'shows/a/a.s01e03.mkv': InfoItem(
                'a.s01e03.mkv', (1, 3), {}, '', False
            ),
            'shows/a/extras/a.s01e01.mkv': InfoItem(
                'a.s01e01.mkv', None, {}, '', False, 'extras'
            ),
            'shows/a/a.s01e01.en.mkv': InfoItem(
                'a.s01e01.en.mkv', (1, 1), {}, '', False
            ),
            'shows/a/a.s01e02.en.mkv': InfoItem(
                'a.s01e02.en.mkv', (1, 2), {}, '', False
            ),
            'shows/a/a.s01e02.ja.mkv': InfoItem(
                'a.s01e02.ja.mkv', (1, 2), {}, '', False
            ),
            'shows/b/b.s01e01.mkv': InfoItem(
                'b.s01e01.mkv', (1, 1), {}, '', False
            ),
        }
        info_item.side_effect = lambda path, folder: items[path]
        covers.side_effect = lambda keys, item: (
            keys is entries and item.name != 'a.s01e03.mkv'
        )

        with t.subTest('groups the covered videos without a file name key'):
            placed_videos.return_value = {
                'shows/a': [
                    'shows/a/a.s01e01.mkv',
                    'shows/a/a.s01e02.mkv',
                    'shows/a/a.s01e01e02.mkv',
                    'shows/a/a.s01e03.mkv',
                    'shows/a/extras/a.s01e01.mkv',
                ],
                'shows/b': ['shows/b/b.s01e01.mkv'],
            }
            kept_videos.return_value = {
                'shows/a': ['shows/a/a.s01e01.en.mkv'],
                'shows/c': ['shows/c/c.s01e01.mkv'],
            }

            ret = t.plan_check._unkeyed_episodes

            t.assertEqual(
                ret,
                {
                    ('shows/a', (1, 1), 1): [
                        'shows/a/a.s01e01.mkv',
                        'shows/a/a.s01e01.en.mkv',
                    ],
                    ('shows/a', (1, 1), 2): ['shows/a/a.s01e01e02.mkv'],
                    ('shows/b', (1, 1), 1): ['shows/b/b.s01e01.mkv'],
                },
            )
            t.assertEqual(
                info_item.mock_calls,
                [
                    call('shows/a/a.s01e01.mkv', 'shows/a'),
                    call('shows/a/a.s01e02.mkv', 'shows/a'),
                    call('shows/a/a.s01e01e02.mkv', 'shows/a'),
                    call('shows/a/a.s01e03.mkv', 'shows/a'),
                    call('shows/a/extras/a.s01e01.mkv', 'shows/a'),
                    call('shows/a/a.s01e01.en.mkv', 'shows/a'),
                    call('shows/b/b.s01e01.mkv', 'shows/b'),
                ],
            )

        with t.subTest('leaves out a folder without a planned INFO.yaml'):
            info_item.reset_mock()
            placed_videos.return_value = {'shows/c': ['shows/c/c.s01e01.mkv']}
            kept_videos.return_value = {}

            ret = t.plan_check._unkeyed_episodes

            t.assertEqual(ret, {})
            t.assertEqual(info_item.mock_calls, [])

        with t.subTest('leaves out a group without a placed video'):
            placed_videos.return_value = {
                'shows/a': ['shows/a/a.s01e01.mkv', 'shows/a/a.s01e02.mkv'],
            }
            kept_videos.return_value = {
                'shows/a': [
                    'shows/a/a.s01e02.en.mkv',
                    'shows/a/a.s01e02.ja.mkv',
                ],
            }

            ret = t.plan_check._unkeyed_episodes

            t.assertEqual(
                ret, {('shows/a', (1, 1), 1): ['shows/a/a.s01e01.mkv']}
            )

    @patch.object(PlanRows, 'kept', new_callable=PropertyMock)
    def test__kept_videos(t, kept_paths: PropertyMock) -> None:
        kept_paths.return_value = [
            'shows/a/a.s01e01.mkv',
            'shows/a/a.s01e01.en.srt',
            'shows/a/extras/a.mkv',
            'shows/a.mkv',
            'shows/b/b.s01e01.mkv',
        ]

        ret = t.plan_check._kept_videos

        t.assertEqual(
            ret,
            {
                'shows/a': ['shows/a/a.s01e01.mkv', 'shows/a/extras/a.mkv'],
                'shows/b': ['shows/b/b.s01e01.mkv'],
            },
        )

        with t.subTest('leaves out each path of _paths_in_place'):
            t.plan_check.__dict__.pop('_kept_videos')
            t.plan_check._paths_in_place = [
                'shows/a/a.s01e01.mkv',
                'shows/b/b.s01e01.mkv',
            ]

            ret = t.plan_check._kept_videos

            t.assertEqual(ret, {'shows/a': ['shows/a/extras/a.mkv']})

    @patch.object(PlanCheck, '_order_tags', new_callable=PropertyMock)
    def test__collection_movies(t, order_tags: PropertyMock) -> None:
        order_tags.return_value = {
            'movies/x/010.0.film.one.2001': '010.0',
            'movies/x/2a.film.two': '2a',
            'x/film.three': '',
            'movies/x/film.four': None,
            'movies/x/None.film.five': None,
        }

        ret = t.plan_check._collection_movies

        t.assertEqual(
            ret,
            {
                'movies/x/010.0.film.one.2001': 'film.one.2001',
                'movies/x/2a.film.two': 'film.two',
                'x/film.three': 'film.three',
                'movies/x/film.four': 'film.four',
                'movies/x/None.film.five': 'None.film.five',
            },
        )

    @patch.object(PlanCheck, '_width_way_out', autospec=True)
    @patch.object(PlanCheck, '_new_folders', new_callable=PropertyMock)
    @patch.object(PlanCheck, '_episode_widths', new_callable=PropertyMock)
    def test__width_problems(
        t,
        episode_widths: PropertyMock,
        new_folders: PropertyMock,
        width_way_out: Mock,
    ) -> None:
        width_way_out.return_value = '; way out'
        t.plan_check._standing = Mock(
            spec=['paths'],
            paths=['shows/show.one/s01/show.one.s01e01.kept.mkv'],
        )

        with t.subTest('refuses two widths in a folder with a new episode'):
            episode_widths.return_value = {
                'shows/show.one/s01': {
                    2: 'show.one.s01e01.kept.mkv',
                    3: 'show.one.s01e002.new.mkv',
                },
            }
            new_folders.return_value = {'shows/show.one/s01'}

            ret = t.plan_check._width_problems

            t.assertEqual(
                ret,
                [
                    (
                        'episode numbers of 2 and 3 digits in '
                        'shows/show.one/s01: '
                        '"show.one.s01e01.kept.mkv", show.one.s01e002.new.mkv'
                        '; way out'
                    )
                ],
            )
            width_way_out.assert_called_once_with(
                t.plan_check,
                'shows/show.one/s01',
                {
                    2: 'show.one.s01e01.kept.mkv',
                    3: 'show.one.s01e002.new.mkv',
                },
            )

        with t.subTest('accepts one width in a folder with a new episode'):
            episode_widths.return_value = {
                'shows/show.one/s01': {2: 'show.one.s01e01.kept.mkv'},
            }
            new_folders.return_value = {'shows/show.one/s01'}

            ret = t.plan_check._width_problems

            t.assertEqual(ret, [])

        with t.subTest('accepts two widths in a folder without a new episode'):
            episode_widths.return_value = {
                'shows/show.one/s01': {
                    2: 'show.one.s01e01.kept.mkv',
                    3: 'show.one.s01e002.kept.mkv',
                },
                'shows/show.one/s02': {2: 'show.one.s02e01.new.mkv'},
            }
            new_folders.return_value = {'shows/show.one/s02'}

            ret = t.plan_check._width_problems

            t.assertEqual(ret, [])

    def test__width_way_out(t) -> None:
        folder = 'shows/show.one/s01'
        names = {2: 'show.one.s01e01.mkv', 3: 'show.one.s01e002.mkv'}

        with t.subTest('returns no text without a library video'):
            ret = t.plan_check._width_way_out(folder, names)
            t.assertEqual(ret, '')

        for name, listed, rules in (
            ('names the rules of a folder with an INFO.yaml', True,
             ('INFO.yaml a remove rule with kept_entries, each video outside '
              'extras/ with a capital letter in its name or without an entry '
              'a rule with the show that also fits its subtitles, .nfo files '
              'and images, and each other file a keep rule')),
            ('names the rule of a folder without an INFO.yaml', False,
             ('each file of shows/show.one outside extras/ a rule with the '
              'show, not a keep rule')),
        ):  # fmt: skip
            with t.subTest(name):
                t.plan_check._standing = Mock(
                    spec=['paths', 'holds'],
                    paths=['shows/show.one/s01/show.one.s01e01.mkv'],
                )
                t.plan_check._standing.holds.return_value = listed

                ret = t.plan_check._width_way_out(folder, names)

                t.assertEqual(
                    ret,
                    (
                        '; --library holds videos of 2 digits: list all files '
                        'of shows/show.one and the new videos in 1 listing, '
                        f'give {rules}, and run plan again'
                    ),
                )
                t.plan_check._standing.holds.assert_called_once_with(
                    'shows/show.one/INFO.yaml'
                )

        for old, new in (
            ('shows/show.one/s01/Show.One.S01E01.mkv', '_removed/a.mkv'),
            ('staging/a.mkv', 'shows/show.one/s01/show.one.s01e01.mkv'),
        ):
            with t.subTest('names the row with an open ruling', old=old):
                t.plan_check._standing = Mock(
                    spec=['paths'],
                    paths=['shows/show.one/s01/show.one.s01e01.mkv'],
                )
                t.plan_check._rows = [
                    Row('move', 'staging/b.mkv', 'shows/show.one/b.mkv', 'b'),
                    Row('move', old, new, 'case'),
                ]

                ret = t.plan_check._width_way_out(folder, names)

                t.assertEqual(
                    ret,
                    (
                        f'; the row of "{old}" has an open ruling: answer it '
                        'in the catalog, and run plan again'
                    ),
                )

    @patch(f'{SRC}._widths_by_folder', autospec=True)
    def test__episode_widths(t, widths_by_folder: Mock) -> None:
        t.plan_check._rows = [
            Row('move', 'a.mkv', 'shows/show.one/show.one.s01e01.mkv', ''),
            Row('remove', 'b.mkv', '_removed/b.mkv', ''),
            Row(
                'move',
                'shows/show.one/s01/show.one.s01e03.mkv',
                'shows/show.one/show.one.s01e003.mkv',
                'case',
            ),
            Row('move', 'c.mkv', 'shows/show.one/show.one.s01e04.mkv', 'case'),
            Row(
                'keep',
                'shows/show.one/show.one.s01e002.mkv',
                'shows/show.one/show.one.s01e002.mkv',
                '',
            ),
        ]
        t.plan_check._standing = Mock(
            spec=['paths'], paths=['shows/show.one/show.one.s01e05.mkv']
        )

        ret = t.plan_check._episode_widths

        t.assertIs(ret, widths_by_folder.return_value)
        widths_by_folder.assert_called_once_with(
            [
                'shows/show.one/show.one.s01e01.mkv',
                'shows/show.one/s01/show.one.s01e03.mkv',
                'c.mkv',
                'shows/show.one/show.one.s01e002.mkv',
                'shows/show.one/show.one.s01e05.mkv',
            ]
        )

    def test__shown_name(t) -> None:
        long = f'x.s01e01.{"a" * 200}.mkv'
        t.plan_check._standing = Mock(
            spec=['paths'],
            paths=['shows/x/x.s01e01; a "b".mkv', f'shows/x/{long}'],
        )
        for name, expected in (
            ('x.s01e01; a "b".mkv', '"x.s01e01; a \\"b\\".mkv"'),
            ('x.s01e01; a "b"', '"x.s01e01; a \\"b\\""'),
            (long, f'"x.s01e01.{"a" * 191}"...'),
            ('x.s01e02.mkv', 'x.s01e02.mkv'),
        ):
            with t.subTest(name):
                ret = t.plan_check._shown_name('shows/x', name)
                t.assertEqual(ret, expected)

    def test__standing_names(t) -> None:
        t.plan_check._standing = Mock(
            spec=['paths'], paths=['shows/x/x.s01e01.mkv']
        )

        ret = t.plan_check._standing_names

        t.assertEqual(ret, {'shows/x/x.s01e01.mkv', 'shows/x/x.s01e01'})

    def test__library_notes(t) -> None:
        with t.subTest('returns none without a library'):
            ret = t.plan_check._library_notes
            t.assertEqual(ret, [])

        for name, videos, paths, expected in (
            ('counts the videos', ['a.mkv', 'b.mkv'], ['a.mkv', 'a.srt'],
             'note: --library: 2 videos read, 1 counted beside the plan'),
            ('names a count of none', ['a.mkv'], [],
             'note: --library: 1 video read, 0 counted beside the plan'),
        ):  # fmt: skip
            with t.subTest(name):
                t.plan_check._standing = Mock(
                    spec=['videos', 'paths'], videos=videos, paths=paths
                )

                ret = t.plan_check._library_notes

                t.assertEqual(ret, [expected])

    def test__library_case_problems(t) -> None:
        with t.subTest('returns none without a library'):
            ret = t.plan_check._library_case_problems
            t.assertEqual(ret, [])

        with t.subTest('names both folders and the way out'):
            t.plan_check._standing = Mock(
                spec=['case_pairs'], case_pairs=[('shows/X', 'shows/x')]
            )

            ret = t.plan_check._library_case_problems

            t.assertEqual(
                ret,
                [
                    (
                        'library folder differs only in case: "shows/X" and '
                        'shows/x; rename the library folder to shows/x, and '
                        'make a new save file'
                    )
                ],
            )

    def test__standing_paths(t) -> None:
        with t.subTest('returns none without a library'):
            ret = t.plan_check._standing_paths
            t.assertEqual(ret, [])

        with t.subTest('returns the paths of the standing files'):
            t.plan_check._standing = Mock(spec=['paths'], paths=['a.mkv'])
            ret = t.plan_check._standing_paths
            t.assertEqual(ret, ['a.mkv'])

    @patch(f'{SRC}._widths_by_folder', autospec=True)
    def test__new_folders(t, widths_by_folder: Mock) -> None:
        widths_by_folder.return_value = {
            'shows/show.one': {2: 'show.one.s01e01.mkv'},
        }
        t.plan_check._rows = [
            Row('move', 'a.mkv', 'shows/show.one/show.one.s01e01.mkv', ''),
            Row('remove', 'b.mkv', '_removed/b.mkv', ''),
            Row('move', 'c.mkv', 'shows/show.one/show.one.s01e03.mkv', 'case'),
            Row(
                'keep',
                'shows/show.one/show.one.s01e002.mkv',
                'shows/show.one/show.one.s01e002.mkv',
                '',
            ),
        ]

        ret = t.plan_check._new_folders

        t.assertEqual(ret, {'shows/show.one'})
        widths_by_folder.assert_called_once_with(
            ['shows/show.one/show.one.s01e01.mkv']
        )

    @patch.object(PlanCheck, '_video_stems', new_callable=PropertyMock)
    @patch.object(PlanCheck, '_order_tags', new_callable=PropertyMock)
    @patch.object(PlanCheck, '_mixed_collections', new_callable=PropertyMock)
    def test__order_problems(
        t,
        mixed_collections: PropertyMock,
        order_tags: PropertyMock,
        video_stems: PropertyMock,
    ) -> None:
        mixed_collections.return_value = []
        with t.subTest('refuses an order tag of a wrong form'):
            order_tags.return_value = {
                'movies/saga/2a.film.2001': '2a',
                'movies/saga/film.2001': '',
                'movies/saga/030.5.film.2001': '030.5',
            }

            ret = t.plan_check._order_problems

            t.assertEqual(
                ret,
                [
                    (
                        'order tag of a wrong form: '
                        'movies/saga/2a.film.2001; give the film an order '
                        'tag of 3 digits, a dot and 1 digit, such as 090.0'
                    ),
                ],
            )

        with t.subTest('refuses a film folder that no video fits'):
            t.plan_check.__dict__.pop('_numbered_collections', None)
            order_tags.return_value = {
                'movies/saga/020.0.film.2002': None,
                'movies/saga/030.5.film.2003': '030.5',
                'movies/plain/film.2001': None,
            }
            video_stems.return_value = {
                'movies/saga/020.0.film.2002': ['clip'],
                'movies/plain/film.2001': ['clip'],
            }

            ret = t.plan_check._order_problems

            t.assertEqual(
                ret,
                [
                    (
                        'no video fits the folder name: '
                        'movies/saga/020.0.film.2002; give the video or the '
                        'folder another name, so that the folder name is an '
                        'order tag and the name of the video'
                    ),
                    (
                        'no video fits the folder name: '
                        'movies/plain/film.2001; give the video of the film '
                        'the folder name, or give the folder the name of the '
                        'video, alone or after an order tag of 3 digits, a '
                        'dot and 1 digit, such as 090.0'
                    ),
                ],
            )

        with t.subTest('refuses a film folder without a video'):
            t.plan_check.__dict__.pop('_numbered_collections', None)
            order_tags.return_value = {
                'movies/saga/020.0.film.2002': None,
                'movies/saga/030.5.film.2003': '030.5',
            }
            video_stems.return_value = {
                'movies/saga/030.5.film.2003': ['film.2003'],
            }

            ret = t.plan_check._order_problems

            t.assertEqual(
                ret,
                [
                    (
                        'no video in the film folder: '
                        'movies/saga/020.0.film.2002; move a video of the '
                        'film that fits the folder name into the folder, or '
                        'remove the folder'
                    ),
                ],
            )

        for folder, tag, expected in (
            (
                'movies/x/the.film.2001',
                'the',
                (
                    'no video fits the folder name: '
                    'movies/x/the.film.2001; give the video of the '
                    'film the folder name, or give the folder the name of '
                    'the video, alone or after an order tag of 3 '
                    'digits, a dot and 1 digit, such as 090.0'
                ),
            ),
            (
                'movies/x/2a.film.2001',
                '2a',
                (
                    'no video fits the folder name: '
                    'movies/x/2a.film.2001; give the video of the '
                    'film the folder name, or give the folder the name of '
                    'the video, alone or after an order tag of 3 '
                    'digits, a dot and 1 digit, such as 090.0'
                ),
            ),
            (
                'movies/x/10.film.one.2001',
                '10',
                (
                    'no video fits the folder name: '
                    'movies/x/10.film.one.2001; give the video of the '
                    'film the folder name, or give the folder the name of '
                    'the video, alone or after an order tag of 3 '
                    'digits, a dot and 1 digit, such as 090.0'
                ),
            ),
        ):
            with t.subTest(
                'refuses a video name of a collection without orders',
                folder=folder,
            ):
                t.plan_check.__dict__.pop('_numbered_collections', None)
                order_tags.return_value = {
                    folder: tag,
                    'movies/x/film.2002': '',
                }

                ret = t.plan_check._order_problems

                t.assertEqual(ret, [expected])

        with t.subTest('refuses an order tag of two films of a collection'):
            t.plan_check.__dict__.pop('_numbered_collections', None)
            order_tags.return_value = {
                'movies/saga/020.0.one.2001': '020.0',
                'movies/saga/020.0.two.2002': '020.0',
                'movies/saga/020.5.three.2003': '020.5',
                'movies/other/020.0.four.2004': '020.0',
            }

            ret = t.plan_check._order_problems

            t.assertEqual(
                ret,
                [
                    (
                        'order tag 020.0 names 2 films in movies/saga: '
                        'movies/saga/020.0.one.2001, '
                        'movies/saga/020.0.two.2002'
                    )
                ],
            )

        with t.subTest('passes films without an order tag'):
            t.plan_check.__dict__.pop('_numbered_collections', None)
            order_tags.return_value = {'saga/a.2001': '', 'saga/b.2002': ''}

            ret = t.plan_check._order_problems

            t.assertEqual(ret, [])

        with t.subTest('refuses a collection with and without order tags'):
            t.plan_check.__dict__.pop('_numbered_collections', None)
            order_tags.return_value = {}
            mixed_collections.return_value = ['movies/saga']

            ret = t.plan_check._order_problems

            t.assertEqual(
                ret,
                [
                    (
                        'films with and without an order tag in movies/saga; '
                        'give each film an order, or none'
                    )
                ],
            )

    @patch.object(PlanCheck, '_tagged_films', new_callable=PropertyMock)
    def test__numbered_collections(t, tagged_films: PropertyMock) -> None:
        tagged_films.return_value = {
            ('movies/a', '010.0'): ['movies/a/010.0.film.one'],
            ('movies/a', '020.0'): ['movies/a/020.0.film.two'],
            ('movies/b', '010.0'): ['movies/b/010.0.film.one'],
        }

        ret = t.plan_check._numbered_collections

        t.assertEqual(ret, {'movies/a', 'movies/b'})

    @patch.object(PlanCheck, '_order_tags', new_callable=PropertyMock)
    def test__tagged_films(t, order_tags: PropertyMock) -> None:
        order_tags.return_value = {
            'col/010.0.a': '010.0',
            'col/plain': None,
            'col/bad': '1a',
            'col/010.0.b': '010.0',
            'other/020.0.c': '020.0',
        }

        ret = t.plan_check._tagged_films

        t.assertEqual(
            ret,
            {
                ('col', '010.0'): ['col/010.0.a', 'col/010.0.b'],
                ('other', '020.0'): ['other/020.0.c'],
            },
        )

    @patch.object(PlanCheck, '_order_tags', new_callable=PropertyMock)
    def test__mixed_collections(t, order_tags: PropertyMock) -> None:
        order_tags.return_value = {
            'movies/a/010.0.film.one': '010.0',
            'movies/a/film.two': '',
            'movies/b/010.0.film.one': '010.0',
            'movies/b/2a.film.two': '2a',
            'movies/c/film.one': '',
            'movies/c/film.two': None,
            'movies/d/010.0.film.one': '010.0',
            'movies/d/film.two': None,
            'movies/e/2a.film.one': '2a',
            'movies/e/film.two': '',
            'movies/f/the.film.one': 'the',
            'movies/f/film.two': '',
            'movies/g/10.film.one': '10',
            'movies/g/film.two': '',
        }

        ret = t.plan_check._mixed_collections

        t.assertEqual(ret, ['movies/a'])

    @patch.object(PlanCheck, '_order_tags', new_callable=PropertyMock)
    def test__tagless_collections(t, order_tags: PropertyMock) -> None:
        order_tags.return_value = {
            'movies/a/film.one': '',
            'movies/b/010.0.film.one': '010.0',
            'movies/c/film.one': None,
        }

        ret = t.plan_check._tagless_collections

        t.assertEqual(ret, {'movies/a'})

    @patch.object(PlanCheck, '_video_stems', new_callable=PropertyMock)
    @patch.object(PlanCheck, '_kept_film_folders', new_callable=PropertyMock)
    @patch.object(PlanCheck, '_collection_folders', new_callable=PropertyMock)
    def test__order_tags(
        t,
        collection_folders: PropertyMock,
        kept_film_folders: PropertyMock,
        video_stems: PropertyMock,
    ) -> None:
        collection_folders.return_value = [
            'movies/saga/020.0.film.2001',
            'movies/saga/x',
        ]
        kept_film_folders.return_value = [
            'movies/saga/010.0.film.one',
            'movies/saga/020.0.film.2001',
        ]
        video_stems.return_value = {
            'movies/saga/020.0.film.2001': ['film.2001.en', 'film.2001.ja'],
            'movies/saga/010.0.film.one': ['film.one'],
        }

        ret = t.plan_check._order_tags

        t.assertEqual(
            ret,
            {
                'movies/saga/020.0.film.2001': '020.0',
                'movies/saga/x': None,
                'movies/saga/010.0.film.one': '010.0',
            },
        )

    @patch.object(PlanRows, 'library_rows', new_callable=PropertyMock)
    def test__collection_folders(t, library_rows: PropertyMock) -> None:
        library_rows.return_value = [
            Row('create', '', 'movies/saga/020.0.film.2001/INFO.yaml', ''),
            Row('create', '', 'saga/020.0.film.2001/INFO.yaml', ''),
            Row('create', '', 'movies//020.0.film.2001/INFO.yaml', ''),
            Row('create', '', 'movies/film.2001/INFO.yaml', ''),
            Row('create', '', 'shows/x/INFO.yaml', ''),
            Row(
                'create',
                '',
                'movies/saga/020.0.film.2001/extras/INFO.yaml',
                '',
            ),
            Row('create', '', 'saga/INFO.yaml', ''),
            Row('create', '', 'clips/020.0.foo/.nomedia', ''),
            Row('move', 'a/INFO.yaml', 'clips/020.0.foo/INFO.yaml', ''),
        ]

        ret = t.plan_check._collection_folders

        t.assertEqual(ret, ['movies/saga/020.0.film.2001'])

    @patch.object(PlanCheck, '_collections', new_callable=PropertyMock)
    @patch.object(PlanRows, 'kept', new_callable=PropertyMock)
    def test__kept_film_folders(
        t, kept_paths: PropertyMock, collections: PropertyMock
    ) -> None:
        collections.return_value = {'movies/x'}
        kept_paths.return_value = [
            'movies/x/020.0.film.two/film.two.mkv',
            'movies/x/010.0.film.one/film.one.mkv',
            'movies/x/010.0.film.one/INFO.yaml',
            'movies/x/020.0.film.two/extras/clip.mkv',
            'movies/x/030.0.film.three/sub/clip.mkv',
            'movies/x/040.0.film.five//clip.mkv',
            'movies/w/010.0.film.four/film.four.mkv',
            'movies/x/a.mkv',
            'movies/x/extras/clip.mkv',
            'other/pack/INFO.yaml',
            'movies/film.one/film.one.mkv',
            'movies/film.one/extras/clip.mkv',
        ]

        ret = t.plan_check._kept_film_folders

        t.assertEqual(
            ret, ['movies/x/010.0.film.one', 'movies/x/020.0.film.two']
        )

    @patch.object(PlanCheck, '_collections', new_callable=PropertyMock)
    def test__collection_names(t, collections: PropertyMock) -> None:
        collections.return_value = {'movies/x', 'movies/y'}
        ret = t.plan_check._collection_names
        t.assertEqual(ret, {'x', 'y'})

    @patch.object(PlanCheck, '_nomedia_extras', new_callable=PropertyMock)
    @patch.object(PlanCheck, '_listed_collections', new_callable=PropertyMock)
    @patch.object(PlanCheck, '_collections', new_callable=PropertyMock)
    def test__collection_extras(
        t,
        collections: PropertyMock,
        listed_collections: PropertyMock,
        nomedia_extras: PropertyMock,
    ) -> None:
        collections.return_value = {'movies/x'}
        listed_collections.return_value = {'movies/y'}
        nomedia_extras.return_value = {'movies/z/extras'}

        ret = t.plan_check._collection_extras

        t.assertEqual(
            ret, {'movies/x/extras', 'movies/y/extras', 'movies/z/extras'}
        )

    @patch.object(PlanCheck, '_single_film_folders', new_callable=PropertyMock)
    @patch.object(PlanRows, 'kept', new_callable=PropertyMock)
    @patch.object(PlanRows, 'library_paths', new_callable=PropertyMock)
    def test__nomedia_extras(
        t,
        library_paths: PropertyMock,
        kept_paths: PropertyMock,
        single_film_folders: PropertyMock,
    ) -> None:
        library_paths.return_value = [
            'movies/x/extras/.nomedia',
            'movies/x/extras/x.trailer.mkv',
            'movies/w/010.0.f/extras/.nomedia',
            'movies/c/extras/sub/.nomedia',
            'shows/y/extras/.nomedia',
        ]
        kept_paths.return_value = [
            'movies/z/extras/.nomedia',
            'movies/v/.nomedia',
            'movies/f.2001/extras/.nomedia',
            'movies//extras/.nomedia',
        ]
        single_film_folders.return_value = {'movies/f.2001'}

        ret = t.plan_check._nomedia_extras

        t.assertEqual(ret, {'movies/x/extras', 'movies/z/extras'})

    @patch.object(PlanRows, 'kept', new_callable=PropertyMock)
    @patch.object(PlanRows, 'library_paths', new_callable=PropertyMock)
    def test__single_film_folders(
        t, library_paths: PropertyMock, kept_paths: PropertyMock
    ) -> None:
        library_paths.return_value = [
            'movies/f.2001/f.2001.mkv',
            'movies/x/g.2002/g.2002.mkv',
            'shows/s/s.s01e01.mkv',
        ]
        kept_paths.return_value = [
            'movies/h.2003/h.2003.mkv',
            'movies/x/INFO.yaml',
            'movies/x/extras/x.trailer.mkv',
            'movies/v.2004//v.2004.mkv',
        ]

        ret = t.plan_check._single_film_folders

        t.assertEqual(ret, {'movies/f.2001', 'movies/h.2003'})

    @patch.object(
        PlanCheck, '_listed_video_folders', new_callable=PropertyMock
    )
    def test__listed_collections(
        t, listed_video_folders: PropertyMock
    ) -> None:
        listed_video_folders.return_value = {
            'movies/x/film.2001': ['movies/x/film.2001/film.2001.mkv'],
            'movies/film.2003': ['movies/film.2003/film.2003.mkv'],
            'movies/film.2003/clips': ['movies/film.2003/clips/c.mkv'],
            'shows/s': ['shows/s/s01/s.s01e01.mkv'],
        }

        ret = t.plan_check._listed_collections

        t.assertEqual(ret, {'movies/x'})

        with t.subTest('reads a film folder with an empty name'):
            listed_video_folders.return_value = {
                'movies/z/': ['movies/z//z.mkv'],
            }

            ret = t.plan_check._listed_collections

            t.assertEqual(ret, {'movies/z'})

    def test__listed_video_folders(t) -> None:
        t.plan_check._listing = Mock(
            spec=['files'],
            files=[
                Mock(spec=['path'], path=path)
                for path in (
                    'movies/x/film.2001/film.2001.mkv',
                    'movies/y/film.2002/INFO.yaml',
                    'movies/x/extras/x.c.mkv',
                )
            ],
        )

        ret = t.plan_check._listed_video_folders

        t.assertEqual(
            ret, {'movies/x/film.2001': ['movies/x/film.2001/film.2001.mkv']}
        )

    @patch.object(PlanCheck, '_collection_folders', new_callable=PropertyMock)
    def test__collections(t, collection_folders: PropertyMock) -> None:
        collection_folders.return_value = [
            'movies/x/010.0.film.one',
            'movies/x/020.0.film.two',
            'movies/y/010.0.film.three',
        ]

        ret = t.plan_check._collections

        t.assertEqual(ret, {'movies/x', 'movies/y'})

    def test_holds_no_note_beside_a_long_number(t) -> None:
        name = '9' * 256
        t.plan_check._rows = [
            Row('move', 'a', f'movies/{name}/{name}.mkv', '')
        ]
        t.preview.is_dir.return_value = False

        ret = t.plan_check.notes

        t.assertEqual(ret, [])

    @patch.object(PlanCheck, '_second_info_folders', new_callable=PropertyMock)
    @patch.object(
        PlanCheck, '_folders_without_info', new_callable=PropertyMock
    )
    @patch.object(PlanCheck, '_placed_videos', new_callable=PropertyMock)
    def test_notes(
        t,
        placed_videos: PropertyMock,
        folders_without_info: PropertyMock,
        second_info_folders: PropertyMock,
    ) -> None:
        placed_videos.return_value = {'shows/a': ['shows/a/a.s01e01.mkv']}
        folders_without_info.return_value = ['movies/b', 'shows/a']
        second_info_folders.return_value = []

        with t.subTest('notes a plan without a preview folder'):
            t.preview.is_dir.return_value = False

            ret = t.plan_check.notes

            t.assertEqual(
                ret, ['note: no preview folder: INFO.yaml cover not tested']
            )

        with t.subTest('names each folder without a planned INFO.yaml'):
            t.preview.is_dir.return_value = True

            ret = t.plan_check.notes

            t.assertEqual(
                ret, ['note: no planned INFO.yaml: movies/b, shows/a']
            )

        with t.subTest('no note when each folder has its INFO.yaml'):
            folders_without_info.return_value = []

            ret = t.plan_check.notes

            t.assertEqual(ret, [])

        with t.subTest('no note for a plan that places no video'):
            placed_videos.return_value = {}
            t.preview.is_dir.return_value = False

            ret = t.plan_check.notes

            t.assertEqual(ret, [])

        with t.subTest('names each folder of an INFO.yaml from --preview'):
            placed_videos.return_value = {'shows/c': ['shows/c/c.s01e01.mkv']}
            t.preview.is_dir.return_value = True
            folders_without_info.return_value = []
            second_info_folders.return_value = ['movies/b', 'shows/c']

            ret = t.plan_check.notes

            t.assertEqual(
                ret, ['note: INFO.yaml from --preview: movies/b, shows/c']
            )

        with t.subTest('notes the folders without a planned INFO.yaml first'):
            folders_without_info.return_value = ['shows/a']

            ret = t.plan_check.notes

            t.assertEqual(
                ret,
                [
                    'note: no planned INFO.yaml: shows/a',
                    'note: INFO.yaml from --preview: movies/b, shows/c',
                ],
            )

        with t.subTest('notes each folder without a preview of its own'):
            t.preview.is_dir.return_value = False
            t.plan_check._second_preview = sentinel.second

            ret = t.plan_check.notes

            t.assertEqual(
                ret,
                [
                    'note: no planned INFO.yaml: shows/a',
                    'note: INFO.yaml from --preview: movies/b, shows/c',
                ],
            )

        with t.subTest('notes the kept videos without a catalog last'):
            placed_videos.return_value = {}
            t.preview.is_dir.return_value = True
            t.plan_check._second_preview = None
            folders_without_info.return_value = ['shows/a']
            second_info_folders.return_value = []
            t.plan_check._catalog = None
            t.plan_check._kept_videos = {'shows/b': ['shows/b/b.mkv']}

            ret = t.plan_check.notes

            t.assertEqual(
                ret,
                [
                    'note: no planned INFO.yaml: shows/a',
                    (
                        'note: no catalog: INFO.yaml entry of kept videos not '
                        'tested'
                    ),
                ],
            )

    @patch.object(PlanCheck, '_second_info_folders', new_callable=PropertyMock)
    @patch.object(
        PlanCheck, '_folders_without_info', new_callable=PropertyMock
    )
    @patch.object(PlanCheck, '_placed_videos', new_callable=PropertyMock)
    def test__cover_notes(
        t,
        placed_videos: PropertyMock,
        folders_without_info: PropertyMock,
        second_info_folders: PropertyMock,
    ) -> None:
        placed_videos.return_value = {'shows/a': ['shows/a/a.s01e01.mkv']}

        for label, is_dir, without_info, second_info, expected in (
            (
                'notes a plan without a preview folder',
                False, [], [],
                ['note: no preview folder: INFO.yaml cover not tested'],
            ),
            (
                'names each folder without a planned INFO.yaml',
                True, ['movies/b', 'shows/a'], [],
                ['note: no planned INFO.yaml: movies/b, shows/a'],
            ),
            (
                'names each folder of an INFO.yaml from --preview',
                True, [], ['shows/a'],
                ['note: INFO.yaml from --preview: shows/a'],
            ),
            ('no note when each folder has its INFO.yaml', True, [], [], []),
        ):  # fmt: skip
            with t.subTest(label):
                t.preview.is_dir.return_value = is_dir
                folders_without_info.return_value = without_info
                second_info_folders.return_value = second_info

                ret = t.plan_check._cover_notes

                t.assertEqual(ret, expected)

        with t.subTest('no note without a placed video or a kept key'):
            placed_videos.return_value = {}
            t.plan_check._kept_keys = {}
            t.preview.is_dir.return_value = False
            folders_without_info.return_value = []
            second_info_folders.return_value = []

            ret = t.plan_check._cover_notes

            t.assertEqual(ret, [])

        with t.subTest('notes a kept key without a preview folder'):
            placed_videos.return_value = {}
            t.plan_check._kept_keys = {'shows/a/INFO.yaml': ['a.kept.mkv']}
            t.preview.is_dir.return_value = False
            folders_without_info.return_value = ['shows/a']
            second_info_folders.return_value = []

            ret = t.plan_check._cover_notes

            t.assertEqual(
                ret, ['note: no preview folder: INFO.yaml cover not tested']
            )

        with t.subTest('no preview note with a second preview folder'):
            placed_videos.return_value = {'shows/a': ['shows/a/a.s01e01.mkv']}
            t.preview.is_dir.return_value = False
            folders_without_info.return_value = []
            second_info_folders.return_value = []
            t.plan_check._second_preview = sentinel.second

            ret = t.plan_check._cover_notes

            t.assertEqual(ret, [])

    def test__catalog_notes(t) -> None:
        kept = {'shows/a': ['shows/a/a.mkv']}
        for label, catalog, kept_videos, expected in (
            (
                'notes the kept videos without a catalog',
                None,
                kept,
                [
                    'note: no catalog: INFO.yaml entry of kept videos not tested'
                ],
            ),
            ('no note with a catalog', sentinel.catalog, kept, []),
            ('no note without a kept video', None, {}, []),
        ):
            with t.subTest(label):
                t.plan_check._catalog = catalog
                t.plan_check._kept_videos = kept_videos

                ret = t.plan_check._catalog_notes

                t.assertEqual(ret, expected)

    @patch.object(PlanCheck, '_kept_key_folders', new_callable=PropertyMock)
    @patch.object(PlanCheck, '_cover_infos', new_callable=PropertyMock)
    @patch.object(PlanCheck, '_placed_videos', new_callable=PropertyMock)
    @patch.object(PlanCheck, '_preview_folder', new_callable=PropertyMock)
    def test__folders_without_info(
        t,
        preview_folder: PropertyMock,
        placed_videos: PropertyMock,
        cover_infos: PropertyMock,
        kept_key_folders: PropertyMock,
    ) -> None:
        placed_videos.return_value = {
            'shows/c': ['shows/c/c.s01e01.mkv'],
            'movies/b': ['movies/b/b.mkv'],
        }
        cover_infos.return_value = {'shows/a/INFO.yaml': sentinel.info}

        for label, kept, leaving, expected in (
            ('names each folder without its INFO.yaml once, sorted',
             {'shows/c', 'shows/k'}, [], ['movies/b', 'shows/c', 'shows/k']),
            ('leaves out a folder whose INFO.yaml the check reads',
             {'shows/a'}, [], ['movies/b', 'shows/c']),
            ('leaves out a placed folder whose INFO.yaml leaves the preview',
             set(), ['shows/c/INFO.yaml'], ['movies/b']),
            ('leaves out a kept folder whose INFO.yaml leaves the preview',
             {'shows/k'}, ['shows/k/INFO.yaml'], ['movies/b', 'shows/c']),
        ):  # fmt: skip
            with t.subTest(label):
                t.plan_check.__dict__.pop('_folders_without_info', None)
                kept_key_folders.return_value = kept
                preview_folder.return_value = Mock(
                    spec=_PreviewFolder, leaving_paths=leaving
                )

                ret = t.plan_check._folders_without_info

                t.assertEqual(ret, expected)

    def test__kept_key_folders(t) -> None:
        t.plan_check._kept_keys = {
            'shows/a/INFO.yaml': ['a.kept.mkv'],
            'movies/b/INFO.yaml': [],
        }

        ret = t.plan_check._kept_key_folders

        t.assertEqual(ret, {'shows/a', 'movies/b'})

    def test__cover_infos(t) -> None:
        t.plan_check._planned_infos = {'shows/a/INFO.yaml': sentinel.own}
        t.plan_check._second_infos = {'shows/b/INFO.yaml': sentinel.second}

        ret = t.plan_check._cover_infos

        t.assertEqual(
            ret,
            {
                'shows/a/INFO.yaml': sentinel.own,
                'shows/b/INFO.yaml': sentinel.second,
            },
        )

    @patch.object(PlanCheck, '_planned_infos', new_callable=PropertyMock)
    @patch.object(PlanCheck, '_second_folder', new_callable=PropertyMock)
    def test__second_infos(
        t, second_folder: PropertyMock, planned_infos: PropertyMock
    ) -> None:
        second_folder.return_value = Mock(spec=_PreviewFolder)

        with t.subTest('reads each file that the own folder does not hold'):
            second_folder.return_value.files = ['shows/other/INFO.yaml']

            ret = t.plan_check._second_infos

            t.assertEqual(
                ret, second_folder.return_value.read_texts.return_value
            )
            second_folder.return_value.read_texts.assert_called_once_with(
                skipped=planned_infos.return_value
            )

        with t.subTest('reads no own text without a second file'):
            t.plan_check.__dict__.pop('_second_infos', None)
            planned_infos.reset_mock()
            second_folder.return_value.files = []

            ret = t.plan_check._second_infos

            t.assertEqual(ret, {})
            planned_infos.assert_not_called()

    @patch(f'{SRC}._PreviewFolder', autospec=True)
    @patch.object(PlanCheck, '_second_info_paths', new_callable=PropertyMock)
    def test__second_folder(
        t, second_info_paths: PropertyMock, preview_folder: Mock
    ) -> None:
        t.plan_check._second_preview = sentinel.second

        ret = t.plan_check._second_folder

        t.assertEqual(ret, preview_folder.return_value)
        preview_folder.assert_called_once_with(
            sentinel.second, second_info_paths.return_value
        )

    @patch.object(PlanCheck, '_placed_videos', new_callable=PropertyMock)
    def test__second_info_paths(t, placed_videos: PropertyMock) -> None:
        placed_videos.return_value = {
            'shows/a': ['shows/a/a.s01e01.mkv'],
            'movies/b': ['movies/b/b.mkv'],
        }

        with t.subTest('names none without a second preview folder'):
            ret = t.plan_check._second_info_paths
            t.assertEqual(ret, [])

        with t.subTest('names the INFO.yaml of each folder of a video'):
            t.plan_check._second_preview = sentinel.second
            t.plan_check._kept_keys = {}

            ret = t.plan_check._second_info_paths

            t.assertEqual(ret, ['shows/a/INFO.yaml', 'movies/b/INFO.yaml'])

        with t.subTest('adds each path of a kept key, each once'):
            t.plan_check._second_preview = sentinel.second
            t.plan_check._kept_keys = {
                'shows/a/INFO.yaml': ['a.kept.mkv'],
                'shows/c/INFO.yaml': ['c.kept.mkv'],
            }

            ret = t.plan_check._second_info_paths

            t.assertEqual(
                ret,
                [
                    'shows/a/INFO.yaml',
                    'movies/b/INFO.yaml',
                    'shows/c/INFO.yaml',
                ],
            )

    @patch.object(PlanCheck, '_second_folder', new_callable=PropertyMock)
    def test__both_preview_problems(t, second_folder: PropertyMock) -> None:
        second_folder.return_value = Mock(
            spec=['files'], files=['shows/a/INFO.yaml', 'shows/b/INFO.yaml']
        )
        t.plan_check._planned_infos = {'shows/a/INFO.yaml': sentinel.info}

        ret = t.plan_check._both_preview_problems

        t.assertEqual(
            ret, ['INFO.yaml in both preview folders: shows/a/INFO.yaml']
        )

    def test__second_info_folders(t) -> None:
        t.plan_check._second_infos = {
            'shows/c/INFO.yaml': sentinel.c,
            'movies/b/INFO.yaml': sentinel.b,
        }

        ret = t.plan_check._second_info_folders

        t.assertEqual(ret, ['movies/b', 'shows/c'])

    @patch.object(PlanCheck, '_second_folder', new_callable=PropertyMock)
    def test__second_path_problems(t, second_folder: PropertyMock) -> None:
        second_folder.return_value = Mock(
            spec=['leaving_paths'], leaving_paths=['a/INFO.yaml']
        )

        ret = t.plan_check._second_path_problems

        t.assertEqual(ret, ['--preview path leaves its folder: a/INFO.yaml'])

    @patch.object(PlanRows, 'library_paths', new_callable=PropertyMock)
    def test__two_3d_problems(t, library_paths: PropertyMock) -> None:
        library_paths.return_value = [
            'shows/x/x.s01e01.hsbs.3d.pilot.3d.hsbs.mkv',
            'shows/x/x.s01e01.pilot.3d.hsbs.mkv',
            'shows/3d.x/x.s01e01.pilot.3d.hsbs.mkv',
            'shows/x/x.s01e01.hsbs.3d.pilot.3d.hsbs.en.srt',
            'movies/film.2001/film.2001.hsbs.3d.mkv',
            'shows/x/x.s01e01.hsbs.3d.hsbs.3d.pilot.mkv',
            'shows/x/x.s01e01.the.3d.pilot.3d.hsbs.mkv',
        ]

        ret = t.plan_check._two_3d_problems

        t.assertEqual(
            ret,
            [
                (
                    'two 3D parts in the name: '
                    'shows/x/x.s01e01.hsbs.3d.pilot.3d.hsbs.mkv'
                ),
                (
                    'two 3D parts in the name: '
                    'shows/x/x.s01e01.hsbs.3d.hsbs.3d.pilot.mkv'
                ),
            ],
        )


class PreviewFolderTests(TestCase):
    """Unit tests for video_library.check._PreviewFolder."""

    def setUp(t) -> None:
        t.folder = MagicMock(spec=Path)
        t.preview_folder = _PreviewFolder(
            t.folder, ['shows/held/INFO.yaml', 'shows/missing/INFO.yaml']
        )

    @patch(f'{SRC}.leaves_folder', autospec=True)
    def test_leaving_paths(t, leaves_folder: Mock) -> None:
        t.preview_folder._paths = [
            'shows/inside/INFO.yaml',
            'shows/outside/INFO.yaml',
        ]
        leaves_folder.side_effect = [False, True]

        ret = t.preview_folder.leaving_paths

        t.assertEqual(ret, ['shows/outside/INFO.yaml'])
        t.assertEqual(
            leaves_folder.call_args_list,
            [
                call(t.folder, 'shows/inside/INFO.yaml'),
                call(t.folder, 'shows/outside/INFO.yaml'),
            ],
        )

    @patch(f'{SRC}.resolves_inside', autospec=True)
    @patch.object(_PreviewFolder, '_holds_file', autospec=True)
    def test_missing_paths(t, holds_file: Mock, resolves_inside: Mock) -> None:
        t.preview_folder._paths = ['held.md', 'missing.md', 'outside.md']
        holds_file.side_effect = [True, False, True]
        resolves_inside.side_effect = [True, False]

        ret = t.preview_folder.missing_paths

        t.assertEqual(ret, ['missing.md', 'outside.md'])
        t.assertEqual(
            resolves_inside.call_args_list,
            [call(t.folder, 'held.md'), call(t.folder, 'outside.md')],
        )

    def test_files(t) -> None:
        held = Mock(spec=['is_file'])
        missing = Mock(spec=['is_file'])
        held.is_file.return_value = True
        missing.is_file.return_value = False
        t.folder.__truediv__.side_effect = {
            'shows/held/INFO.yaml': held,
            'shows/missing/INFO.yaml': missing,
        }.__getitem__

        with t.subTest('names each path that the folder holds as a file'):
            t.preview_folder.leaving_paths = []
            ret = t.preview_folder.files
            t.assertEqual(ret, ['shows/held/INFO.yaml'])

        with t.subTest('leaves out a path that leaves the folder'):
            t.preview_folder.__dict__.pop('files', None)
            held.reset_mock()
            t.preview_folder.leaving_paths = ['shows/held/INFO.yaml']

            ret = t.preview_folder.files

            t.assertEqual(ret, [])
            held.is_file.assert_not_called()

    @patch(f'{SRC}.InfoText', autospec=True)
    def test_read_texts(t, info_text: Mock) -> None:
        held = Mock(spec=['open'])
        skipped = Mock(spec=['open'])
        t.folder.__truediv__.side_effect = {
            'shows/held/INFO.yaml': held,
            'shows/skipped/INFO.yaml': skipped,
        }.__getitem__
        t.preview_folder.files = [
            'shows/held/INFO.yaml',
            'shows/skipped/INFO.yaml',
        ]
        held.open = mock_open(read_data=b'held text')
        skipped.open = mock_open(read_data=b'skipped text')

        with t.subTest('default parameters'):
            ret = t.preview_folder.read_texts()

            t.assertEqual(
                ret,
                {
                    'shows/held/INFO.yaml': info_text.return_value,
                    'shows/skipped/INFO.yaml': info_text.return_value,
                },
            )
            t.assertEqual(
                info_text.call_args_list,
                [
                    call('held text', 'shows/held/INFO.yaml'),
                    call('skipped text', 'shows/skipped/INFO.yaml'),
                ],
            )
            held.open.assert_called_once_with('rb')

        with t.subTest('leaves out a skipped path unread'):
            info_text.reset_mock()
            skipped.reset_mock()

            ret = t.preview_folder.read_texts(
                skipped={'shows/skipped/INFO.yaml'}
            )

            t.assertEqual(
                ret, {'shows/held/INFO.yaml': info_text.return_value}
            )
            t.assertEqual(skipped.mock_calls, [])

        with t.subTest('raises ValueError for a file not in UTF-8'):
            held.reset_mock()
            info_text.reset_mock()
            held.open = mock_open(read_data=b'\xff')

            with t.assertRaises(ValueError) as caught:
                t.preview_folder.read_texts()

            t.assertEqual(
                str(caught.exception),
                'cannot read shows/held/INFO.yaml: not UTF-8',
            )

    @patch(f'{SRC}.escaped', autospec=True)
    def test__holds_file(t, escaped: Mock) -> None:
        file = Mock(spec=['is_file'])
        t.folder.__truediv__.return_value = file
        escaped.return_value = '<escaped>'

        with t.subTest('returns whether the folder holds a file at the path'):
            file.is_file.return_value = False

            ret = t.preview_folder._holds_file('shows/held/INFO.yaml')

            t.assertIs(ret, False)
            t.folder.__truediv__.assert_called_once_with(
                'shows/held/INFO.yaml'
            )

        with t.subTest('raises a stop for a folder that it cannot enter'):
            file.reset_mock()
            escaped.reset_mock()
            file.is_file.side_effect = PermissionError(13, 'Permission denied')

            with t.assertRaises(ValueError) as caught:
                t.preview_folder._holds_file('shows/held/INFO.yaml')

            t.assertEqual(
                str(caught.exception),
                'cannot read <escaped>: permission denied; '
                'let the tool enter each folder of the path',
            )
            escaped.assert_called_once_with('shows/held/INFO.yaml')

        with t.subTest('returns False for a path that is too long'):
            file.is_file.side_effect = OSError(ENAMETOOLONG, 'too long')

            ret = t.preview_folder._holds_file('shows/held/INFO.yaml')

            t.assertIs(ret, False)

        with t.subTest('raises each other error of the system'):
            file.is_file.side_effect = OSError(EIO, 'input error')

            with t.assertRaises(OSError) as raised:
                t.preview_folder._holds_file('shows/held/INFO.yaml')

            t.assertEqual(raised.exception.errno, EIO)


class NamesByFolderTests(TestCase):
    """Unit tests for video_library.check._names_by_folder."""

    def test_groups_by_folder(t) -> None:
        paths = [
            'movies/film.2001/film.2001.mkv',
            'movies/film.2001/film.2001.mp4',
            'movies/film.2001/film.2001.mkv',
            'movies/kept.2000/kept.2000.mkv',
        ]

        ret = _names_by_folder(paths)

        t.assertEqual(
            ret,
            {
                'movies/film.2001': {'film.2001.mkv', 'film.2001.mp4'},
                'movies/kept.2000': {'kept.2000.mkv'},
            },
        )

    def test_leaves_out_other_files(t) -> None:
        ret = _names_by_folder(['folder/film.en.srt', 'folder/INFO.yaml'])
        t.assertEqual(ret, {})


class IsRegularEpisodeTests(TestCase):
    """Unit tests for video_library.check._is_regular_episode."""

    def test_reads_the_season(t) -> None:
        for name, expected in (
            ('x.s01e02.two.mkv', True),
            ('X.S10E02.MKV', True),
            ('x.s00e900.film.mkv', False),
            ('x.s01e02.two.en.srt', False),
            ('film.mkv', False),
        ):
            with t.subTest(name):
                ret = _is_regular_episode(name)
                t.assertIs(ret, expected)


class ShowNamesTests(TestCase):
    """Unit tests for video_library.check._show_names."""

    def test_names(t) -> None:
        ret = _show_names(
            [
                'shows/a/s01/a.s01e01.mkv',
                'shows/a/INFO.yaml',
                'shows/b/INFO.yaml',
                'shows/loose.mkv',
                'movies/c/c.mkv',
                '_removed/shows/d/d.mkv',
            ]
        )

        t.assertEqual(ret, {'a', 'b'})


class MovieProblemsTests(TestCase):
    """Unit tests for video_library.check._movie_problems."""

    reading_problems: MagicMock

    def setUp(t) -> None:
        patcher = patch(f'{SRC}._reading_problems', autospec=True)
        t.reading_problems = patcher.start()
        t.addCleanup(patcher.stop)

    def test_reads_a_film_folder(t) -> None:
        t.reading_problems.return_value = ['film']
        for path in (
            'movies/film.one/film.one.mkv',
            'movies/film.one/extras/making.of.mp4',
        ):
            with t.subTest(path):
                t.reading_problems.reset_mock()

                ret = _movie_problems(path)

                t.assertEqual(ret, ['film'])
                t.assertEqual(
                    t.reading_problems.mock_calls, [call(path, 'film.one')]
                )

    def test_finds_a_video_below_a_movie_folder(t) -> None:
        ret = _movie_problems('movies/film.one/clips/film.one.mkv')
        t.assertEqual(
            ret,
            [
                (
                    'video below a movie folder: '
                    'movies/film.one/clips/film.one.mkv'
                ),
            ],
        )

        with t.subTest('finds a video below a folder with an empty name'):
            ret = _movie_problems('movies/film.one//film.one.mkv')
            t.assertEqual(
                ret,
                ['video below a movie folder: movies/film.one//film.one.mkv'],
            )


class ReadingProblemsTests(TestCase):
    """Unit tests for video_library.check._reading_problems."""

    clean_title: MagicMock

    def setUp(t) -> None:
        patcher = patch(f'{SRC}.clean_title', autospec=True)
        t.clean_title = patcher.start()
        t.addCleanup(patcher.stop)

    def test_finds_none_in_the_planned_reading(t) -> None:
        t.clean_title.return_value = ('film one', '2001')

        ret = _reading_problems(
            'movies/x/010.0.film.one.2001/film.one.2001.mkv', 'film.one.2001'
        )

        t.assertEqual(ret, [])

    def test_finds_none_without_a_year_word(t) -> None:
        with t.subTest('a film folder of a collection'):
            t.clean_title.return_value = ('film one', '')

            ret = _reading_problems(
                'movies/x/010.0.film.one/film.one.mkv', 'film.one'
            )

            t.assertEqual(ret, [])

        with t.subTest('a word of four digits that is no year word'):
            t.clean_title.return_value = ('film 1234', '')

            ret = _reading_problems(
                'movies/film.1234/film.1234.mkv', 'film.1234'
            )

            t.assertEqual(ret, [])

    def test_finds_another_reading(t) -> None:
        t.clean_title.return_value = ('film', '2002')

        ret = _reading_problems(
            'movies/x/020.0.film.two.2002/film.two.2002.mkv', 'film.two.2002'
        )

        t.assertEqual(
            ret,
            [
                (
                    "Kodi reads 'film' 2002 from "
                    'movies/x/020.0.film.two.2002/film.two.2002.mkv'
                ),
            ],
        )
        t.assertEqual(t.clean_title.mock_calls, [call('film.two.2002.mkv')])


class ReadingLineTests(TestCase):
    """Unit tests for video_library.check._reading_line."""

    def test_names_the_title_and_the_year(t) -> None:
        ret = _reading_line('movies/film.one/film.one.mkv', ('film', '2001'))
        t.assertEqual(
            ret, "Kodi reads 'film' 2001 from movies/film.one/film.one.mkv"
        )

    def test_leaves_out_an_empty_year(t) -> None:
        ret = _reading_line('movies/film.one/film.one.mkv', ('film one', ''))
        t.assertEqual(
            ret, "Kodi reads 'film one' from movies/film.one/film.one.mkv"
        )


class InfoItemTests(TestCase):
    """Unit tests for video_library.check._info_item."""

    def test_reads_the_episode_code_of_the_name(t) -> None:
        ret = _info_item('shows/a/s01/a.s01e02e03.title.mkv', 'shows/a')
        t.assertEqual(
            ret,
            InfoItem('a.s01e02e03.title.mkv', (1, 2), {}, '', False, 's01', 2),
        )

    def test_holds_no_code_under_extras(t) -> None:
        ret = _info_item('shows/a/extras/a.s01e02.clip.mkv', 'shows/a')
        t.assertEqual(
            ret, InfoItem('a.s01e02.clip.mkv', None, {}, '', False, 'extras')
        )

    def test_holds_no_code_without_an_episode_code(t) -> None:
        ret = _info_item('movies/f.2001/f.2001.mkv', 'movies/f.2001')
        t.assertEqual(ret, InfoItem('f.2001.mkv', None, {}, '', False, ''))

    def test_holds_no_code_of_digits_outside_ascii(t) -> None:
        name = 'a.s01e0\u0663.mkv'
        ret = _info_item(f'shows/a/{name}', 'shows/a')
        t.assertEqual(ret, InfoItem(name, None, {}, '', False, ''))

    def test_reads_the_path_below_a_film_folder_of_a_collection(t) -> None:
        folder = 'movies/c/f.2001'

        with t.subTest('holds no sub-folder for the film video'):
            ret = _info_item(f'{folder}/f.2001.mkv', folder)
            t.assertEqual(ret, InfoItem('f.2001.mkv', None, {}, '', False, ''))

        with t.subTest('holds no code under extras'):
            ret = _info_item(f'{folder}/extras/f.2001.s01e02.a.mkv', folder)
            t.assertEqual(
                ret,
                InfoItem('f.2001.s01e02.a.mkv', None, {}, '', False, 'extras'),
            )


class WidthsByFolderTests(TestCase):
    """Unit tests for video_library.check._widths_by_folder."""

    def test_groups_by_folder(t) -> None:
        # The paths are out of order, so that the order of the folders and
        # of the widths shows the sort. The name with the highest number of
        # width 3 in s01 is neither the first nor the last such name there.
        paths = [
            'shows/show.one/s02/show.one.s02e003.next.mkv',
            'shows/show.one/s01/show.one.s01e003.third.mkv',
            'shows/show.one/s01/show.one.s01e100.last.mp4',
            'shows/show.one/s01/show.one.s01e002.new.mkv',
            'shows/show.one/s01/show.one.s01e01.kept.mkv',
            'shows/show.two/show.two.s01e01e02.mkv',
        ]

        ret = _widths_by_folder(paths)

        t.assertEqual(
            ret,
            {
                'shows/show.one/s01': {
                    2: 'show.one.s01e01.kept.mkv',
                    3: 'show.one.s01e100.last.mp4',
                },
                'shows/show.one/s02': {3: 'show.one.s02e003.next.mkv'},
                'shows/show.two': {2: 'show.two.s01e01e02.mkv'},
            },
        )
        t.assertEqual(
            list(ret),
            ['shows/show.one/s01', 'shows/show.one/s02', 'shows/show.two'],
        )
        t.assertEqual(list(ret['shows/show.one/s01']), [2, 3])

    def test_leaves_out_other_files(t) -> None:
        paths = [
            'shows/show.one/extras/show.one.s01e001.clip.mkv',
            'shows/show.one/s01/show.one.s01e001.en.srt',
            'shows/show.one/s01/show.one.s01e001.jpg',
            'shows/show.one/s01/show.one.s01e001.txt',
            'shows/show.one/s01/show.one.pilot.mkv',
            'movies/film.s01e001.2001/film.s01e001.2001.mkv',
            # The next 2 names meet the pattern of their show name: '' for
            # a path outside the roots, and x for movies/x.
            'clips/x/.s01e001.mkv',
            'movies/x/x.s01e001.mkv',
        ]

        ret = _widths_by_folder(paths)

        t.assertEqual(ret, {})

    def test_reads_a_folder_named_extras_by_its_place(t) -> None:
        for case, paths, expected in (
            (
                'reads a show folder named extras',
                [
                    'shows/extras/s01/extras.s01e01.mkv',
                    'shows/extras/s01/extras.s01e002.mkv',
                ],
                {
                    'shows/extras/s01': {
                        2: 'extras.s01e01.mkv',
                        3: 'extras.s01e002.mkv',
                    }
                },
            ),
            (
                'reads an extras folder below a season',
                ['shows/x/s01/extras/x.s01e01.mkv'],
                {'shows/x/s01/extras': {2: 'x.s01e01.mkv'}},
            ),
        ):
            with t.subTest(case):
                ret = _widths_by_folder(paths)
                t.assertEqual(ret, expected)

    def test_reads_the_code_after_the_show_name(t) -> None:
        for case, path, folder, widths in (
            ('reads the code after a show name that holds a code',
             'shows/c.s1e1/s01/c.s1e1.s01e001.t.mkv', 'shows/c.s1e1/s01',
             {3: 'c.s1e1.s01e001.t.mkv'}),
            ('ignores the case of the name',
             'shows/b/B.S01E100.mkv', 'shows/b', {3: 'B.S01E100.mkv'}),
            ('ignores the case of the extension',
             'shows/a/a.s01e01.t.MKV', 'shows/a', {2: 'a.s01e01.t.MKV'}),
            ('reads each number of a code',
             'shows/x/s01/x.s01e99e100.mkv', 'shows/x/s01',
             {2: 'x.s01e99e100.mkv', 3: 'x.s01e99e100.mkv'}),
        ):  # fmt: skip
            with t.subTest(case):
                ret = _widths_by_folder([path])

                t.assertEqual(ret, {folder: widths})

        with t.subTest('reads the code in ASCII only'):
            ret = _widths_by_folder(['shows/a/a.\u017f01e001.mkv'])

            t.assertEqual(ret, {})


class VideosByFolderTests(TestCase):
    """Unit tests for video_library.check._videos_by_folder."""

    def test__videos_by_folder(t) -> None:
        for title, paths, expected in (
            (
                'keys a video by its film folder',
                ['movies/film.2001/film.2001.mkv'],
                {'movies/film.2001': ['movies/film.2001/film.2001.mkv']},
            ),
            (
                'keys a video under extras/ by its film folder',
                ['movies/film.2001/extras/clip.mkv'],
                {'movies/film.2001': ['movies/film.2001/extras/clip.mkv']},
            ),
            (
                'keys a video by the film folder of its collection',
                ['movies/x/010.0.film.one/film.one.mkv'],
                {
                    'movies/x/010.0.film.one': [
                        'movies/x/010.0.film.one/film.one.mkv'
                    ]
                },
            ),
            (
                'keys a video under extras/ of a collection film',
                ['movies/x/010.0.film.one/extras/clip.mkv'],
                {
                    'movies/x/010.0.film.one': [
                        'movies/x/010.0.film.one/extras/clip.mkv'
                    ]
                },
            ),
            (
                'keys a video in a sub-folder of a film by the sub-folder',
                ['movies/film.2001/sub/clip.mkv'],
                {'movies/film.2001/sub': ['movies/film.2001/sub/clip.mkv']},
            ),
            (
                'keys an episode by its show folder',
                ['shows/show/s01/show.s01e01.mkv'],
                {'shows/show': ['shows/show/s01/show.s01e01.mkv']},
            ),
            (
                'groups the videos of one folder',
                [
                    'movies/film.2001/film.2001.mkv',
                    'movies/film.2001/extras/clip.mkv',
                ],
                {
                    'movies/film.2001': [
                        'movies/film.2001/film.2001.mkv',
                        'movies/film.2001/extras/clip.mkv',
                    ]
                },
            ),
            (
                'leaves out a file that is not a video',
                ['movies/film.2001/INFO.yaml'],
                {},
            ),
            (
                'leaves out a video outside a library folder',
                ['staging/a.mkv'],
                {},
            ),
            (
                'keys a video outside the roots by its first 2 parts',
                ['other/x/sub/a.mkv'],
                {'other/x': ['other/x/sub/a.mkv']},
            ),
        ):
            with t.subTest(title):
                ret = _videos_by_folder(paths)

                t.assertEqual(ret, expected)


class OrderTagTests(TestCase):
    """Unit tests for video_library.check._order_tag."""

    @patch(f'{SRC}._read_movie', autospec=True, return_value='x')
    def test__order_tag(t, read_movie: Mock) -> None:
        for folder, stems in (
            ('movies/saga/020.0.film.2001', ['film.2001']),
            ('movies/saga/020.0.9.film.one.1999', ['9.film.one.1999']),
            ('movies/saga/020.0.film.2001', ['other.2001', 'film.2001']),
        ):
            with t.subTest(
                'returns the part before a whole stem',
                folder=folder,
                stems=stems,
            ):
                ret = _order_tag(folder, stems)
                t.assertEqual(ret, '020.0')

        with t.subTest('returns the part before a stem without its label'):
            ret = _order_tag('movies/saga/030.5.film.2001', ['film.2001.ja'])
            t.assertEqual(ret, '030.5')

        with t.subTest('returns the part before a label of several words'):
            ret = _order_tag(
                'movies/saga/030.5.film.2001', ['film.2001.3d.hsbs']
            )
            t.assertEqual(ret, '030.5')

        for folder, stems in (
            ('saga/film.2001', ['film.2001']),
            ('movies/saga/film.2001', ['film.2001.ja']),
            ('movies/saga/a.a', ['a.a']),
            ('movies/saga/foo.bar', ['bar', 'foo.bar']),
        ):
            with t.subTest(
                'returns no tag for a folder name that is the movie',
                folder=folder,
                stems=stems,
            ):
                ret = _order_tag(folder, stems)
                t.assertEqual(ret, '')

        for folder, movie, expected in (
            ('movies/saga/film.one.2001', 'film.one.2001', ''),
            ('movies/saga/010.0.film.one.2001', 'film.one.2001', '010.0'),
            ('movies/saga/film.one.2001', 'film.one.2002', None),
        ):
            with t.subTest(
                'reads the movie as Kodi reads the stem',
                folder=folder,
                movie=movie,
            ):
                read_movie.reset_mock()
                read_movie.return_value = movie

                ret = _order_tag(folder, ['cut'])

                t.assertEqual(ret, expected)
                read_movie.assert_called_once_with('cut')

        read_movie.return_value = 'x'
        for folder, stems in (
            ('movies/saga/030.5.', ['.2001']),
            ('movies/saga/020.0.film.2001', ['clip']),
            ('movies/saga/020.0.film.2001', []),
        ):
            with t.subTest(
                'returns None when no stem fits', folder=folder, stems=stems
            ):
                ret = _order_tag(folder, stems)
                t.assertIsNone(ret)


class ReadMovieTests(TestCase):
    """Unit tests for video_library.check._read_movie."""

    @patch(f'{SRC}.clean_title', autospec=True)
    def test__read_movie(t, clean_title: Mock) -> None:
        for reading, expected in (
            (('film one', '2001'), 'film.one.2001'),
            (('film one', ''), 'film.one'),
        ):
            with t.subTest(reading=reading):
                clean_title.reset_mock()
                clean_title.return_value = reading

                ret = _read_movie('cut')

                t.assertEqual(ret, expected)
                clean_title.assert_called_once_with('cut')


class ReadInfoTests(TestCase):
    """Unit tests for video_library.check._read_info."""

    @patch(f'{SRC}.InfoText', autospec=True)
    def test_reads_a_file(t, info_text: Mock) -> None:
        for name, data, text in (
            ('a short file', b'text', 'text'),
            ('a file of 1048576 bytes', b'x' * 1048576, 'x' * 1048576),
            ('a file with a CR LF and a CR', b'a\r\nb\rc\n', 'a\r\nb\rc\n'),
        ):  # fmt: skip
            with t.subTest('returns the text of the file', file=name):
                info_text.reset_mock()
                file = Mock(spec=Path)
                file.open = mock_open(read_data=data)

                ret = _read_info(file, 'a/INFO.yaml')

                t.assertIs(ret, info_text.return_value)
                info_text.assert_called_once_with(text, 'a/INFO.yaml')
                ret.refuse_wide_numbers.assert_called_once_with(
                    'the planned file'
                )
                file.open.assert_called_once_with('rb')
                file.open.return_value.read.assert_called_once_with(1048577)

    @patch(f'{SRC}.escaped', autospec=True)
    def test_refuses_a_file_over_the_limit(t, escaped: Mock) -> None:
        escaped.return_value = '<escaped>'
        file = Mock(spec=Path)
        file.open = mock_open(read_data=b'x' * 1048577)

        with t.assertRaises(ValueError) as caught:
            _read_info(file, 'a/INFO.yaml')

        t.assertEqual(
            str(caught.exception),
            'cannot read <escaped>: over 1048576 bytes; '
            'shorten the file under the limit',
        )
        escaped.assert_called_once_with('a/INFO.yaml')

    @patch(f'{SRC}.escaped', autospec=True)
    def test_refuses_a_file_not_in_utf_8(t, escaped: Mock) -> None:
        escaped.return_value = '<escaped>'
        file = Mock(spec=Path)
        file.open = mock_open(read_data=b'\xff')

        with t.assertRaises(ValueError) as caught:
            _read_info(file, 'a/INFO.yaml')

        t.assertEqual(
            str(caught.exception), 'cannot read <escaped>: not UTF-8'
        )
        escaped.assert_called_once_with('a/INFO.yaml')

    @patch(f'{SRC}.escaped', autospec=True)
    def test_refuses_a_file_that_the_tool_cannot_read(
        t, escaped: Mock
    ) -> None:
        escaped.return_value = '<escaped>'
        file = Mock(spec=Path)
        file.open.side_effect = PermissionError(13, 'Permission denied')

        with t.assertRaises(ValueError) as caught:
            _read_info(file, 'a/INFO.yaml')

        t.assertEqual(
            str(caught.exception),
            'cannot read <escaped>: permission denied; '
            'let the tool read the file',
        )
        escaped.assert_called_once_with('a/INFO.yaml')


class ResolvePreviewTests(TestCase):
    """Unit tests for video_library.check.resolve_preview."""

    def setUp(t) -> None:
        patcher = patch(f'{SRC}.access', autospec=True, return_value=True)
        t.access = patcher.start()
        t.addCleanup(patcher.stop)
        t.path = MagicMock(spec=Path)
        t.path.__str__.return_value = 'other'
        t.path.is_symlink.return_value = False
        t.path.is_dir.return_value = True
        t.path.exists.return_value = True
        t.path.resolve.return_value = PurePosixPath('/plans/other')
        t.own = Mock(spec=Path)
        t.own.resolve.return_value = PurePosixPath('/plans/own/preview')

    def test_returns_the_resolved_folder(t) -> None:
        ret = resolve_preview(t.path, t.own)
        t.assertEqual(ret, PurePosixPath('/plans/other'))

    def test_refuses_a_link(t) -> None:
        t.path.is_symlink.return_value = True
        t.path.is_dir.return_value = False

        with t.assertRaises(ValueError) as caught:
            resolve_preview(t.path, t.own)

        t.assertEqual(str(caught.exception), 'preview folder is a link: other')
        t.path.resolve.assert_not_called()

    def test_refuses_a_missing_folder(t) -> None:
        t.path.exists.return_value = False
        t.path.is_dir.return_value = False

        with t.assertRaises(ValueError) as caught:
            resolve_preview(t.path, t.own)

        t.assertEqual(str(caught.exception), 'preview folder not found: other')

    def test_refuses_a_file(t) -> None:
        t.path.is_dir.return_value = False

        with t.assertRaises(ValueError) as caught:
            resolve_preview(t.path, t.own)

        t.assertEqual(
            str(caught.exception), 'preview folder is not a folder: other'
        )

    def test_refuses_a_folder_that_it_cannot_enter(t) -> None:
        t.access.return_value = False

        with t.assertRaises(ValueError) as caught:
            resolve_preview(t.path, t.own)

        t.assertEqual(
            str(caught.exception), 'preview folder cannot be entered: other'
        )
        t.access.assert_called_once_with(t.path, X_OK)

    def test_refuses_an_overlap(t) -> None:
        for name, resolved in (
            ('equal', '/plans/own/preview'),
            ('inside', '/plans/own/preview/shows'),
            ('around', '/plans/own'),
        ):
            with t.subTest(name):
                t.path.resolve.return_value = PurePosixPath(resolved)

                with t.assertRaises(ValueError) as caught:
                    resolve_preview(t.path, t.own)

                t.assertEqual(
                    str(caught.exception),
                    'preview folder overlaps the preview of the plan: other',
                )

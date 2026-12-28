"""Integration tests for the extras of a library folder that
video_library.tidy plans, with video_library.cli.main: plan and check read
the files of tidy."""

from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, NamedTuple
from unittest import TestCase

from tests.integration.test_extras import info_of
from tests.integration.test_tidy import (
    film_document,
    info_run,
    seasons_document,
    values,
)


class Title(NamedTuple):
    """The new folder of a title, the name of its video below that folder,
    and its cache entry."""

    folder: str
    video: str
    document: dict[str, Any]

    @property
    def name(self) -> str:
        """The name of the new folder."""
        return self.folder.rpartition('/')[2]


SHOW = Title(
    'shows/show.x', 's01/show.x.s01e02.second.mkv', seasons_document()
)
FILM = Title('movies/film.x.2001', 'film.x.2001.mkv', film_document())
# The files of `extras/`, each with its name in a folder that gets a new
# name, where `{x}` stands for the name of the new folder.
EXTRAS = {
    'extras/.DS_Store': 'extras/.DS_Store',
    'extras/.notes': 'extras/.notes',
    'extras/Making Of.en.srt': 'extras/{x}.making.of.en.srt',
    'extras/Making Of.mkv': 'extras/{x}.making.of.mkv',
    'extras/Photo 1.jpg': 'extras/photo.1.jpg',
    'extras/more/.My Notes.txt': 'extras/more/my.notes.txt',
    'extras/more/Book One.pdf': 'extras/more/book.one.pdf',
    'extras/more/Deep 1.mkv': 'extras/{x}.deep.1.mkv',
    'extras/notes.txt': 'extras/notes.txt',
    'extras/poster.jpg': 'extras/poster.jpg',
    'extras/y.s01e01.clip.mkv': 'extras/{x}.y.s01e01.clip.mkv',
}


def old_info(title: Title) -> str:
    """Return the text of an INFO.yaml with 1 entry for the videos directly
    in `extras/`, an entry for the video of its sub folder and for the
    video of `title`, and a CRC32 value for each video."""
    video = title.video.rpartition('/')[2]
    clips = [
        path.rpartition('/')[2] for path in EXTRAS if path.endswith('.mkv')
    ]
    return info_of(['extras', 'Deep 1.mkv', video], [*clips, video])


def rows_below(rows: list[list[str]], folder: str) -> list[list[str]]:
    """Return the action, the old path, and the new path of each row of a
    file below `folder`."""
    return sorted(
        row[:3]
        for row in rows
            if row[1].startswith(f'{folder}/')
            and row[0] != 'rmdir'
    )  # fmt: skip


def ruled(printed: str) -> list[tuple[str, str]]:
    """Return the path and the case of each `ruling` record of `printed`."""
    records = [
        dict(field.split('=', 1) for field in line.split('\t')[1:])
        for line in printed.splitlines()
            if line.startswith('ruling\t')
    ]  # fmt: skip
    return sorted((record['path'], record['case']) for record in records)


def removed(text: str) -> str:
    """Return the catalog `text` with the option `remove` of each ruling
    `held-extra`."""
    return text.replace(
        'action = "keep"\nruling = "held-extra',
        'action = "remove"\nruling = "held-extra',
    )


def question_of(folder: str, held: list[str], lone: list[str]) -> str:
    """Return the question of the files `held` and `lone` of `extras/` of
    `folder`: a new name can place a file of `held`, and a file of `lone`
    gets only the move out of the folder."""
    ways = (
        (
            held,
            (
                'cannot move along into the new folder: give the file, or its '
                'sub folder when that name is at fault, another name (a '
                'subtitle or an .nfo file takes the stem of a video beside '
                'it), or move the file out of the show or film folder; '
            ),
        ),
        (
            lone,
            (
                'has no video of its own: move it out of the show or film '
                'folder; '
            ),
        ),
    )
    parts = [
        f'{", ".join(f"{folder}/extras/{name}" for name in names)} {way}'
        for names, way in ways
            if names
    ]  # fmt: skip
    return (
        f"question: {''.join(parts)}then run 'inspect scan' and 'tidy' again\n"
    )


class TidyExtrasTests(TestCase):
    """Integration tests for the rule of the extras that
    video_library.tidy.Tidy and video_library.tidy.FilmTidy write."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def test_folder_that_keeps_its_name(t) -> None:
        for title in (SHOW, FILM):
            with t.subTest(folder=title.folder):
                folder = title.folder
                names = ['INFO.yaml', title.video, *EXTRAS]
                info = old_info(title)

                codes, printed, rows, new = info_run(
                    t.base / title.name,
                    [f'{folder}/{name}' for name in names],
                    info,
                    title.document,
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(ruled(printed), [])
                t.assertEqual(
                    rows_below(rows, f'{folder}/extras'),
                    [
                        ['keep', f'{folder}/{name}', f'{folder}/{name}']
                        for name in EXTRAS
                    ],
                )
                t.assertEqual(values(new), values(info))

    def test_folder_that_gets_a_new_name(t) -> None:
        for title, folder in (
            (SHOW, 'shows/Show X (2001)'),
            (FILM, 'movies/Film X (2001)'),
        ):
            with t.subTest(folder=folder):
                names = ['INFO.yaml', title.video, *EXTRAS]
                info = old_info(title)

                codes, printed, rows, new = info_run(
                    t.base / title.name,
                    [f'{folder}/{name}' for name in names],
                    info,
                    title.document,
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(ruled(printed), [])
                t.assertEqual(
                    rows_below(rows, f'{folder}/extras'),
                    [
                        [
                            'move',
                            f'{folder}/{name}',
                            f'{title.folder}/{moved.format(x=title.name)}',
                        ]
                        for name, moved in EXTRAS.items()
                    ],
                )
                t.assertEqual(values(new), values(info))

    def test_letter_case(t) -> None:
        for label, title, folder, videos in (
            ('a show folder', SHOW, 'shows/Show.X', [SHOW.video]),
            ('a show folder of extras alone', SHOW, 'shows/Show.X', []),
            (
                'a show video',
                SHOW,
                SHOW.folder,
                ['s01/Show.X.S01E02.Second.mkv'],
            ),
            ('a film folder', FILM, 'movies/Film.X.2001', [FILM.video]),
            ('a film video', FILM, FILM.folder, ['Film.X.2001.mkv']),
        ):
            with t.subTest(label):
                clutter = f'{folder}/extras/x.sfv'
                nfo = f'{folder}/extras/Making Of.nfo'
                lone = f'{folder}/extras/other.nfo'
                kept = [
                    f'{folder}/{name}'
                    for name in ['INFO.yaml', *videos, *EXTRAS]
                ]
                unnamed = [
                    f'{folder}/extras/{name}'
                    for name in (
                        'Disc 1/Intro.mkv',
                        'Disc 1/s01e02.mkv',
                        'Disc 2/Intro.mkv',
                        'Disc 2/s01e02.mkv',
                        'other.srt',
                    )
                ]

                codes, printed, rows, new = info_run(
                    t.base / label,
                    [*kept, *unnamed, nfo, lone, clutter],
                    old_info(title),
                    title.document,
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                # The rule of the extras holds in a folder of the new name.
                t.assertEqual(
                    ruled(printed),
                    [
                        (path, 'held-extra')
                        for path in (
                            sorted([*unnamed, lone])
                            if folder == title.folder
                            else [lone]
                        )
                    ],
                )
                t.assertCountEqual(
                    rows_below(rows, folder),
                    [
                        *(
                            ['keep', path, path]
                            for path in [*kept, *unnamed, nfo, lone]
                        ),
                        ['remove', clutter, f'_removed/{clutter}'],
                    ],
                )
                t.assertEqual(new, '')

    def test_rename_before_the_plan(t) -> None:
        for title, folder, video, wrong, right in (
            (
                SHOW,
                SHOW.folder,
                's01/Show.X.S01E02.Second.mkv',
                f'{SHOW.folder}/s01/Show.X.S01E02.Second.mkv',
                SHOW.video,
            ),
            (
                FILM,
                FILM.folder,
                'Film.X.2001.mkv',
                f'{FILM.folder}/Film.X.2001.mkv',
                FILM.video,
            ),
            (
                SHOW,
                'shows/Show.X',
                'extras/a.mkv',
                'shows/Show.X',
                'extras/a.mkv',
            ),
        ):
            for step, below, name, asked, passed in (
                ('asks for the rename', folder, video, True, [0]),
                ('plans the folder after the rename', title.folder, right,
                 False, [0, 0, 0]),
            ):  # fmt: skip
                with t.subTest(step, wrong=wrong):
                    codes, printed, _, _ = info_run(
                        t.base / f'{wrong} {step}'.replace('/', ' '),
                        [
                            f'{below}/{file}'
                            for file in dict.fromkeys(
                                ['INFO.yaml', name, 'extras/a.mkv', 'x.sfv']
                            )
                        ],
                        info_of(
                            sorted({name.rpartition('/')[2], 'a.mkv'}), []
                        ),
                        title.document,
                    )

                    question = f'question: the name of {wrong} differs'
                    t.assertEqual(question in printed, asked, printed)
                    t.assertEqual(codes, passed, printed)

    def test_files_that_plan_moves_out(t) -> None:
        for title in (SHOW, FILM):
            with t.subTest(folder=title.folder):
                folder = title.folder
                clutter = f'{folder}/extras/x.sfv'
                nfo = f'{folder}/extras/Making Of.nfo'
                names = ['INFO.yaml', title.video, 'extras/Making Of.mkv']

                codes, printed, rows, _ = info_run(
                    t.base / title.name,
                    [*(f'{folder}/{name}' for name in names), clutter, nfo],
                    old_info(title),
                    title.document,
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(ruled(printed), [])
                t.assertIn(
                    ['remove', clutter, f'_removed/{clutter}', ''], rows
                )
                t.assertIn(['keep', nfo, nfo, ''], rows)

    def test_files_without_a_name_of_their_own(t) -> None:
        twins = [
            'extras/Commentary/s01e01.mkv',
            'extras/Commentary/s01e02.mkv',
            'extras/Deleted/s01e01.mkv',
            'extras/Deleted/s01e02.mkv',
            'extras/Disc 1/Intro.en.srt',
            'extras/Disc 1/Intro.mkv',
            'extras/Disc 2/Intro.mkv',
            'extras/other.nfo',
            'extras/other.srt',
        ]
        for title in (SHOW, FILM):
            folder = title.folder
            for option, edit in (('keep', None), ('remove', removed)):
                with t.subTest(folder=folder, option=option):
                    held = [f'{folder}/{name}' for name in twins]
                    base = t.base / f'{folder} {option}'.replace('/', ' ')

                    codes, printed, rows, _ = info_run(
                        base,
                        [
                            f'{folder}/INFO.yaml',
                            f'{folder}/{title.video}',
                            *held,
                        ],
                        info_of([title.video.rpartition('/')[2]], []),
                        title.document,
                        edit,
                    )

                    t.assertEqual(codes, [0, 0, 0], printed)
                    t.assertEqual(
                        ruled(printed), [(path, 'held-extra') for path in held]
                    )
                    t.assertEqual(
                        printed.count('\trecommendation=keep\n'), len(held)
                    )
                    t.assertIn(
                        '\noptions = ["keep", "remove"]\n'
                        'recommendation = "keep"\n',
                        (base / 'tidy/catalog.toml').read_text(),
                    )
                    twin = '' if option == 'keep' else '_removed/'
                    t.assertEqual(
                        [row for row in rows_below(rows, folder)
                         if row[1] in held],
                        [[option, path, f'{twin}{path}'] for path in held],
                    )  # fmt: skip

    def test_question_of_a_folder_that_gets_a_new_name(t) -> None:
        for (title, folder), (label, (extras, held, lone)) in product(
            (
                (SHOW, 'shows/Show X (2001)'),
                (FILM, 'movies/Film X (2001)'),
            ),
            # The files of `extras/`, then those that the question names: the
            # files that a new name can place, and the lone files.
            {
                '2 videos of 1 file name': (
                    [
                        'Disc 1/Intro.en.srt',
                        'Disc 1/Intro.mkv',
                        'Disc 2/Intro.mkv',
                    ],
                    [
                        'Disc 1/Intro.mkv',
                        'Disc 2/Intro.mkv',
                        'Disc 1/Intro.en.srt',
                    ],
                    [],
                ),
                '2 videos of 1 new name': (
                    ['Trip.mkv', 'more/{x} Trip.mkv'],
                    ['Trip.mkv', 'more/{x} Trip.mkv'],
                    [],
                ),
                'a video without a letter and its followers': (
                    ['$-thumb.jpg', '$.en.srt', '$.jpg', '$.mkv', '$.nfo'],
                    ['$.mkv', '$-thumb.jpg', '$.en.srt', '$.jpg', '$.nfo'],
                    [],
                ),
                '2 books of 1 new name and a subtitle without its video': (
                    ['Book One.pdf', 'Book.One.pdf', 'a.srt', 'b.srt'],
                    ['Book One.pdf', 'Book.One.pdf'],
                    ['a.srt', 'b.srt'],
                ),
                '2 images of 1 new name': (
                    ['Clip.JPG', 'Clip.jpg', 'Clip.mkv'],
                    ['Clip.JPG', 'Clip.jpg'],
                    [],
                ),
                '2 dot files of 1 name': (
                    ['.Notes', '.notes'],
                    ['.Notes', '.notes'],
                    [],
                ),
                'a sign in a dot file': (['.a$'], ['.a$'], []),
                'a sub folder without a letter': (
                    ['$/a.pdf'],
                    ['$/a.pdf'],
                    [],
                ),
                'a space in an extension': (
                    ['Vol. 1 notes'],
                    ['Vol. 1 notes'],
                    [],
                ),
                'a sign in an extension': (['a.$$$'], ['a.$$$'], []),
                'the word sample': (
                    ['a.sample.en.srt', 'a.sample.mkv'],
                    ['a.sample.mkv', 'a.sample.en.srt'],
                    [],
                ),
                'a new word sample': (['A Sample.mkv'], ['A Sample.mkv'], []),
                'a dot file sample': (['.sample'], ['.sample'], []),
                'a sample book': (['c.sample/d.pdf'], ['c.sample/d.pdf'], []),
                'an INFO.yaml': (['INFO.yaml'], ['INFO.yaml'], []),
                'a subtitle without its video': (
                    ['other.srt'],
                    [],
                    ['other.srt'],
                ),
                '2 subtitles of 1 name': (
                    ['a.en.SRT', 'a.en.srt', 'a.mkv'],
                    ['a.en.SRT', 'a.en.srt'],
                    [],
                ),
                '2 .nfo files of 1 name': (
                    ['a.NFO', 'a.mkv', 'a.nfo'],
                    ['a.NFO', 'a.nfo'],
                    [],
                ),
                'an .nfo file without its video': (
                    ['a.mkv', 'b.nfo'],
                    [],
                    ['b.nfo'],
                ),
                'a hidden character': (
                    ['\u200b.mkv'],
                    [r'\u200b.mkv'],
                    [],
                ),
            }.items(),
        ):
            with t.subTest(label, folder=folder):
                base = t.base / f'{title.name} {label}'

                codes, printed, _, _ = info_run(
                    base,
                    [
                        f'{folder}/INFO.yaml',
                        f'{folder}/{title.video}',
                        *(
                            f'{folder}/extras/{name.format(x=title.name)}'
                            for name in extras
                        ),
                    ],
                    info_of([title.video.rpartition('/')[2]], []),
                    title.document,
                )

                t.assertEqual(codes, [0], printed)
                t.assertEqual(
                    printed,
                    question_of(folder, held, lone).format(x=title.name),
                )
                t.assertEqual(
                    [path.name for path in (base / 'tidy').iterdir()],
                    ['listing.tsv'],
                )

    def test_question_of_a_tvshow_nfo_in_a_film_folder(t) -> None:
        folder = 'movies/Film X (2001)'

        codes, printed, _, _ = info_run(
            t.base / 'film',
            [
                f'{folder}/INFO.yaml',
                f'{folder}/{FILM.video}',
                f'{folder}/extras/tvshow.nfo',
            ],
            info_of([FILM.video], []),
            FILM.document,
        )

        t.assertEqual(codes, [0], printed)
        t.assertEqual(printed, question_of(folder, [], ['tvshow.nfo']))

    def test_subtitles_of_1_name_in_a_folder_that_keeps_its_name(t) -> None:
        for title in (SHOW, FILM):
            with t.subTest(folder=title.folder):
                extras = [
                    f'{title.folder}/extras/{name}'
                    for name in ('a.en.SRT', 'a.en.srt', 'a.mkv')
                ]

                codes, printed, rows, _ = info_run(
                    t.base / title.name,
                    [
                        f'{title.folder}/INFO.yaml',
                        f'{title.folder}/{title.video}',
                        *extras,
                    ],
                    info_of([title.video.rpartition('/')[2]], []),
                    title.document,
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(ruled(printed), [])
                t.assertEqual(
                    rows_below(rows, f'{title.folder}/extras'),
                    [['keep', path, path] for path in extras],
                )

    def test_nfo_file_with_a_subtitle_name_in_a_film_folder(t) -> None:
        for folder, name in product(
            ('movies/Film X (2001)', FILM.folder),
            ('English.nfo', 'Subs/a.nfo', 'a.en.nfo'),
        ):
            with t.subTest(folder=folder, name=name):
                nfo = f'{folder}/extras/{name}'
                new = f'{FILM.folder}/extras/{FILM.name}.a.nfo'

                codes, printed, rows, _ = info_run(
                    t.base / f'{folder} {name}'.replace('/', ' '),
                    [
                        f'{folder}/INFO.yaml',
                        f'{folder}/{FILM.video}',
                        f'{folder}/extras/a.mkv',
                        nfo,
                    ],
                    info_of([FILM.video], []),
                    FILM.document,
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(ruled(printed), [])
                t.assertEqual(
                    [row[2] for row in rows if row[1] == nfo],
                    [nfo if folder == FILM.folder else new],
                )

    def test_tvshow_nfo_in_a_show_folder(t) -> None:
        for folder, action in (
            ('shows/Show X (2001)', 'move'),
            (SHOW.folder, 'keep'),
        ):
            with t.subTest(folder=folder):
                nfo = f'{folder}/extras/tvshow.nfo'

                codes, printed, rows, _ = info_run(
                    t.base / folder.replace('/', ' '),
                    [
                        f'{folder}/INFO.yaml',
                        f'{folder}/{SHOW.video}',
                        f'{folder}/extras/a.mkv',
                        nfo,
                    ],
                    info_of([SHOW.video.rpartition('/')[2]], []),
                    SHOW.document,
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(ruled(printed), [])
                t.assertEqual(
                    [row[:3] for row in rows if row[1] == nfo],
                    [[action, nfo, f'{SHOW.folder}/extras/tvshow.nfo']],
                )

    def test_show_folder_of_extras_alone(t) -> None:
        folder = 'shows/Show X (2001)'
        held = [
            f'{folder}/extras/Disc {number}/Intro.mkv' for number in (1, 2)
        ]

        codes, printed, _, _ = info_run(
            t.base / 'extras alone',
            [f'{folder}/INFO.yaml', *held],
            info_of(['a.mkv'], []),
            SHOW.document,
        )

        t.assertEqual(codes[0], 0, printed)
        t.assertNotIn('question:', printed)
        t.assertEqual(ruled(printed), [(path, 'held-extra') for path in held])

    def test_stems_that_meet(t) -> None:
        for title, folder in (
            (SHOW, 'shows/Show X (2001)'),
            (FILM, 'movies/Film X (2001)'),
        ):
            for label, extras in (
                (
                    'a stem that starts another stem',
                    {
                        'Trailer 2.en.srt': 'trailer.2.en.srt',
                        'Trailer 2.mkv': 'trailer.2.mkv',
                        'Trailer.mkv': 'trailer.mkv',
                    },
                ),
                (
                    'a stem of 2 videos',
                    {
                        'a.en.srt': 'a.en.srt',
                        'a.mkv': 'a.mkv',
                        'a.mp4': 'a.mp4',
                    },
                ),
            ):
                new = f'{title.folder}/extras/{title.name}'
                with t.subTest(label, folder=folder):
                    codes, printed, rows, _ = info_run(
                        t.base / f'{title.name} {label}',
                        [
                            f'{folder}/INFO.yaml',
                            f'{folder}/{title.video}',
                            *(f'{folder}/extras/{name}' for name in extras),
                        ],
                        info_of([title.video.rpartition('/')[2]], []),
                        title.document,
                    )

                    t.assertEqual(codes, [0, 0, 0], printed)
                    t.assertEqual(ruled(printed), [])
                    t.assertEqual(
                        rows_below(rows, f'{folder}/extras'),
                        [
                            [
                                'move',
                                f'{folder}/extras/{name}',
                                f'{new}.{moved}',
                            ]
                            for name, moved in extras.items()
                        ],
                    )

    def test_word_sample_in_a_folder_that_keeps_its_name(t) -> None:
        for title in (SHOW, FILM):
            with t.subTest(folder=title.folder):
                video = title.video.rpartition('/')[2]
                info = info_of(['a.sample.mkv', video], ['a.sample.mkv'])
                extras = [
                    f'{title.folder}/extras/{name}'
                    for name in (
                        '.sample',
                        'a.sample.en.srt',
                        'a.sample.mkv',
                        'c.sample/d.pdf',
                    )
                ]

                codes, printed, rows, new = info_run(
                    t.base / title.name,
                    [
                        f'{title.folder}/INFO.yaml',
                        f'{title.folder}/{title.video}',
                        *extras,
                    ],
                    info,
                    title.document,
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(ruled(printed), [])
                t.assertEqual(
                    rows_below(rows, f'{title.folder}/extras'),
                    [['keep', path, path] for path in extras],
                )
                t.assertEqual(values(new), values(info))

    def test_files_that_keep_a_ruling(t) -> None:
        for title, cases in (
            (
                SHOW,
                {
                    'Extras/a.mkv': 'no-code',
                    'extras/INFO.yaml': 'held-extra',
                    'extras/Sample/a.mkv': 'sample',
                    'extras/other.srt': 'held-extra',
                    's01/extras/a.mkv': 'no-code',
                },
            ),
            (
                FILM,
                {
                    'Extras/a.mkv': 'extra',
                    'extras/INFO.yaml': 'held-extra',
                    'extras/Sample/a.mkv': 'sample',
                    'extras/other.srt': 'held-extra',
                    's01/extras/a.mkv': 'extra',
                },
            ),
        ):
            with t.subTest(folder=title.folder):
                folder = title.folder
                names = [
                    'INFO.yaml', title.video, 'extras/Making Of.mkv', *cases,
                ]  # fmt: skip

                codes, printed, rows, _ = info_run(
                    t.base / title.name,
                    [f'{folder}/{name}' for name in names],
                    info_of([title.video.rpartition('/')[2]], []),
                    title.document,
                )

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(
                    ruled(printed),
                    [(f'{folder}/{name}', cases[name]) for name in cases],
                )
                clip = f'{folder}/extras/Making Of.mkv'
                t.assertIn(['keep', clip, clip, ''], rows)

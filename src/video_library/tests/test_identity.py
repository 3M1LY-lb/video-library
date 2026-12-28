import re
import tomllib
from inspect import Parameter, signature
from pathlib import Path
from unittest import TestCase
from unittest.mock import ANY, Mock, PropertyMock, call, patch, sentinel

from video_library import identity

SRC = 'video_library.identity'
NO_ENTRY = 'question: no cache entry: lookup take --answer <file> or --id <id>'
FILM = identity._Kind('movie', 'movies', 'movie')
SERIES = identity._Kind('tv', 'shows', 'show')
LABEL = {'label': 'x'}


class IdentityTests(TestCase):
    """Unit tests for video_library.identity.Identity."""

    def setUp(t) -> None:
        t.tree = Mock(spec=identity.LibraryTree)
        t.cache = Mock(spec=identity.Cache)
        t.cache.pinned = []
        t.identity = identity.Identity(
            Path('in/F1.2001-GRP'),
            t.tree,
            'lib.json',
            t.cache,
            {},
            None,
            [],
            Path.cwd(),
            replace=False,
        )

    def test_replace_is_keyword_only(t) -> None:
        parameter = signature(identity.Identity).parameters['replace']

        t.assertIs(parameter.kind, Parameter.KEYWORD_ONLY)

    def test_records(t) -> None:
        t.identity._parts = ([['folder']], [['question: q']])
        t.identity.questions = [['question: q', 'path=p']]

        ret = t.identity.records

        t.assertEqual(ret, [['folder'], ['question: q', 'path=p']])

    @patch.object(
        identity.Identity, '_found_records', new_callable=PropertyMock
    )
    def test__parts(t, found_records: PropertyMock) -> None:
        t.identity._found_questions = [['question: q']]
        t.identity._folder_record = ['folder']
        t.identity._skip_records = [['skip: link: s']]
        t.identity._walk_questions = [['question: w']]
        with t.subTest('returns the records and the questions'):
            found_records.return_value = [['folder'], ['none']]

            ret = t.identity._parts

            t.assertEqual(ret, ([['folder'], ['none']], [['question: q']]))

        with t.subTest('returns a stop as a question'):
            vars(t.identity).pop('_parts', None)
            found_records.side_effect = ValueError('no word: give a word')

            ret = t.identity._parts

            t.assertEqual(
                ret,
                (
                    [['folder'], ['skip: link: s']],
                    [
                        ['question: w'],
                        [
                            (
                                'question: the name or the cache stops: '
                                'fix what the stop names'
                            ),
                            'stop=no word: give a word',
                        ],
                    ],
                ),
            )

    def test__found_records(t) -> None:
        t.identity._folder_record = ['folder']
        t.identity._skip_records = [['skip']]
        t.identity._holdings = Mock(spec=identity.Holdings, records=[['none']])
        t.identity._node_records = [['node']]
        t.identity._answer = identity._Answer([['film']], None, '')
        t.identity._new_records = [['new']]

        ret = t.identity._found_records

        t.assertEqual(
            ret, [['folder'], ['skip'], ['none'], ['node'], ['film'], ['new']]
        )

    def test__folder_record(t) -> None:
        t.identity._title = 'F1'
        t.identity._year = 2001
        t.identity._videos = ['F1.mkv']
        for label, stop, expected in (
            (
                'counts the videos of the walk',
                '',
                [
                    'folder',
                    'path=in/F1.2001-GRP',
                    'title=F1',
                    'year=2001',
                    'videos=1',
                ],
            ),
            (
                'leaves out the count after a stop',
                'no folder',
                ['folder', 'path=in/F1.2001-GRP', 'title=F1', 'year=2001'],
            ),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_folder_record', None)
                t.identity._walk = identity._Walk([], [], stop)

                ret = t.identity._folder_record

                t.assertEqual(ret, expected)

    def test__title(t) -> None:
        t.identity._kept_names = ['F1 S05', 'F1']
        for label, held, expected in (
            ('takes a title of the entry', ['F1 S05', 'F1'], 'F1 S05'),
            ('takes the title that Kodi reads', [], 'F1'),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_title', None)
                t.identity._held_titles = held

                ret = t.identity._title

                t.assertEqual(ret, expected)

    def test__ends_title(t) -> None:
        season = ['S1 S05', 'S1']
        for label, kind, text, texts, expected in (
            ('a year', FILM, '2001', [], True),
            ('a film without a year', FILM, '', [], False),
            ('a season word', SERIES, '', season, True),
            ('a series without a season word', SERIES, '', ['S1'], False),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_ends_title', None)
                t.identity._kind = kind
                t.identity._name_read = ('F1', text)
                t.identity._show_texts = texts

                ret = t.identity._ends_title

                t.assertIs(ret, expected)

    @patch(f'{SRC}.ReleaseName', autospec=True)
    @patch(f'{SRC}.kept_title', autospec=True, return_value='F1')
    def test__kept_names(t, kept_title: Mock, release_name: Mock) -> None:
        release_name.return_value.show_names = ['F1 S05', 'F1']
        t.identity._name_read = ('F1 Pal', '2001')
        for label, kind, expected in (
            ('the title of a film', FILM, ['F1']),
            ('the names of a series', SERIES, ['F1 S05', 'F1']),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_kept_names', None)
                t.identity._kind = kind

                ret = t.identity._kept_names

                t.assertEqual(ret, expected)
        kept_title.assert_called_with('F1 Pal')
        release_name.assert_called_once_with('F1')

    @patch(f'{SRC}.ReleaseName', autospec=True)
    @patch(f'{SRC}.spaced', autospec=True)
    def test__show_texts(t, spaced: Mock, release_name: Mock) -> None:
        t.identity._name_read = ('S1.Pal.S05', '2001')

        ret = t.identity._show_texts

        t.assertIs(ret, release_name.return_value.show_names)
        release_name.assert_called_once_with(spaced.return_value)
        spaced.assert_called_once_with('S1.Pal.S05')

    def test__names(t) -> None:
        t.identity._kept_names = ['F1']
        t.identity._show_texts = ['F1 Pal S05', 'F1 Pal 3D HSBS']
        names = ['F1 Pal S05', 'F1 Pal']
        for label, kind, cut, expected in (
            ('the whole title of a film', FILM, 'F1', ['F1 Pal']),
            ('the whole titles of a series', SERIES, 'F1', names),
            ('the kept title without a cut word', SERIES, '', ['F1']),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_names', None)
                t.identity._kind = kind
                t.identity._title_read = identity.TitleRead('F1 Pal', cut)

                ret = t.identity._names

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.read_title', autospec=True)
    def test__title_read(t, read_title: Mock) -> None:
        t.identity._name_read = ('F1 Pal', '2001')
        t.identity._show_texts = ['S1 Pal S05', 'S1 Pal']
        for label, kind, text in (
            ('the text of a film', FILM, 'F1 Pal'),
            ('the text of a series before its season', SERIES, 'S1 Pal'),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_title_read', None)
                t.identity._kind = kind

                ret = t.identity._title_read

                t.assertIs(ret, read_title.return_value)
                read_title.assert_called_with(text)

    def test__held_titles(t) -> None:
        t.identity._names = ['S1 Pal', 'S1 S05']
        t.identity._kept_names = ['S1', 'S']
        entry = Mock(spec=identity.Entry, names={'s1.s05', 's1'})
        for label, held, expected in (
            ('gives each title of the entry', entry, ['S1 S05', 'S1']),
            ('is empty without an entry', None, []),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_held_titles', None)
                t.identity._answer = identity._Answer([], held, '')

                ret = t.identity._held_titles

                t.assertEqual(ret, expected)

        with (
            t.subTest('is empty after a stop of the cache'),
            patch.object(
                identity.Identity, '_answer', new_callable=PropertyMock
            ) as answer,
        ):
            vars(t.identity).pop('_held_titles', None)
            answer.side_effect = ValueError('bad pin file')

            ret = t.identity._held_titles

            t.assertEqual(ret, [])

    def test__name_read(t) -> None:
        ret = t.identity._name_read

        t.assertEqual(ret, ('F1', '2001'))

    def test__year(t) -> None:
        for text, expected in (('2001', 2001), ('', None)):
            with t.subTest(text=text):
                vars(t.identity).pop('_year', None)
                t.identity._name_read = ('F1', text)

                ret = t.identity._year

                t.assertEqual(ret, expected)

    def test__walk(t) -> None:
        scan = Mock(spec=['lines', 'skipped'])
        t.identity._scan = scan
        t.identity.folder = Mock(spec=Path)
        t.identity.folder.is_symlink.return_value = False
        t.identity._parent_link = ''
        with t.subTest('returns the files and the skip lines'):
            scan.lines = ['f\t2\tF1.mkv', 'd\t0\tsub', 'f\t1\tsub/n.txt']
            scan.skipped = ['skip: link: x']

            ret = t.identity._walk

            t.assertEqual(
                ret,
                identity._Walk(
                    ['F1.mkv', 'sub/n.txt'], ['skip: link: x'], '', (2, 1)
                ),
            )

        with t.subTest('returns the stop of the walk'):
            vars(t.identity).pop('_walk', None)
            type(scan).lines = PropertyMock(side_effect=OSError('no folder'))

            ret = t.identity._walk

            t.assertEqual(ret, identity._Walk([], [], 'no folder'))

        with t.subTest('stops at a link before the walk'):
            vars(t.identity).pop('_walk', None)
            lines = PropertyMock(return_value=[])
            type(scan).lines = lines
            t.identity.folder.is_symlink.return_value = True

            ret = t.identity._walk

            t.assertEqual(ret, identity._Walk([], [], 'the arrival is a link'))
            lines.assert_not_called()

        with t.subTest('stops at a link above the arrival before the walk'):
            vars(t.identity).pop('_walk', None)
            t.identity.folder.is_symlink.return_value = False
            t.identity._parent_link = 'in'

            ret = t.identity._walk

            t.assertEqual(
                ret,
                identity._Walk([], [], 'a folder above the arrival is a link'),
            )
            lines.assert_not_called()

        with t.subTest('returns the stop of the link test'):
            vars(t.identity).pop('_walk', None)
            t.identity._parent_link = ''
            t.identity.folder.is_symlink.side_effect = OSError('no access')

            ret = t.identity._walk

            t.assertEqual(ret, identity._Walk([], [], 'no access'))

    @patch(f'{SRC}.Path.is_symlink', autospec=True)
    def test__parent_link(t, is_symlink: Mock) -> None:
        t.identity.root = Path('/d')
        t.identity._below = ('in', 'L', 'F1')
        for label, links, expected in (
            ('returns the first folder above the arrival that is a link', {Path('/d/in'), Path('/d/in/L')}, 'in'),
            ('leaves out the arrival itself', {Path('/d/in/L/F1')}, ''),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.identity).pop('_parent_link', None)
                is_symlink.side_effect = links.__contains__

                ret = t.identity._parent_link

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.DriveScan', autospec=True)
    def test__scan(t, drive_scan: Mock) -> None:
        ret = t.identity._scan

        t.assertIs(ret, drive_scan.return_value)
        drive_scan.assert_called_once_with('in/F1.2001-GRP')

    def test__videos(t) -> None:
        t.identity._walk = identity._Walk(
            ['a.MKV', 'n.txt', 's/b.mp4'], [], ''
        )

        ret = t.identity._videos

        t.assertEqual(ret, ['a.MKV', 's/b.mp4'])

    def test__skip_records(t) -> None:
        t.identity._walk = identity._Walk([], ['skip: link: x'], '')

        ret = t.identity._skip_records

        t.assertEqual(ret, [['skip: link: x']])

    @patch(f'{SRC}.Holdings', autospec=True)
    def test__holdings(t, holdings: Mock) -> None:
        t.identity._title = 'F1'
        t.identity._year = 2001
        t.identity._kind = FILM

        ret = t.identity._holdings

        t.assertIs(ret, holdings.return_value)
        holdings.assert_called_once_with(
            t.tree, 'movies', 'F1', 2001, 'lib.json'
        )

    def test__kind(t) -> None:
        for kind, expected in (
            (None, ('movie', 'movies', 'movie')),
            ('series', ('tv', 'shows', 'show')),
        ):
            with t.subTest(kind=kind):
                vars(t.identity).pop('_kind', None)
                t.identity._raw_kind = kind

                ret = t.identity._kind

                t.assertEqual(ret, expected)

    def test__node_records(t) -> None:
        folder = Mock(spec=identity.Folder, records=[['node'], ['copy']])
        t.identity.held = [folder]
        for kind, expected in ((FILM, [['node'], ['copy']]), (SERIES, [])):
            with t.subTest(kind=kind.key):
                vars(t.identity).pop('_node_records', None)
                t.identity._kind = kind

                ret = t.identity._node_records

                t.assertEqual(ret, expected)

    def test__held(t) -> None:
        match = Mock(spec=identity.Folder)
        cached = Mock(spec=identity.Folder)
        own = Mock(spec=identity.Folder)
        t.identity._holdings = Mock(spec=identity.Holdings, matches=[match])
        t.identity.film_folder = 'movies/f1.2001'
        for label, entry_matches, folders, expected in (
            ('returns the matches', [], {}, [match]),
            ('adds the matches of the cache entry', [cached], {}, [match, cached]),
            ('adds the film folder', [], {'movies/f1.2001': own}, [match, own]),
            ('adds a folder once', [match], {'movies/f1.2001': match}, [match]),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.identity).pop('held', None)
                t.identity._entry_matches = entry_matches
                t.tree.folders = folders

                ret = t.identity.held

                t.assertEqual(ret, expected)

    def test__film_folder(t) -> None:
        rule = identity.Rule(re.compile('F1'), movie='f1.2001')
        for label, ruled, kind, expected in (
            ('returns the folder of the film', rule, FILM, 'movies/f1.2001'),
            ('returns no folder without a rule', None, FILM, ''),
            ('returns no folder of a series', rule, SERIES, ''),
        ):
            with t.subTest(label):
                vars(t.identity).pop('film_folder', None)
                t.identity._rule = ruled
                t.identity._kind = kind

                ret = t.identity.film_folder

                t.assertEqual(ret, expected)

    def test__rule(t) -> None:
        rule = identity.Rule(re.compile('F1'), movie='f1.2001')
        for label, ruled, expected in (
            ('returns the rule', rule, rule),
            ('returns no rule after a refusal', 'bad label', None),
            ('returns no rule without its facts', None, None),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_rule', None)
                t.identity._ruled = ruled

                ret = t.identity._rule

                t.assertIs(ret, expected)

    def test__refusal(t) -> None:
        rule = identity.Rule(re.compile('F1'), movie='f1.2001')
        for label, ruled, expected in (
            ('returns the refusal', 'bad label', 'bad label'),
            ('returns no refusal of a rule', rule, ''),
            ('returns no refusal without the facts of a rule', None, ''),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_refusal', None)
                t.identity._ruled = ruled

                ret = t.identity._refusal

                t.assertEqual(ret, expected)

    def test__ruled(t) -> None:
        for label, form, stop, name_questions in (
            ('returns no rule without a name form', '', '', []),
            ('returns no rule after a stop of the walk', 'f1.2001', 'no folder', []),
            ('returns no rule of a name that is not UTF-8', 'f1.2001', '', [['question: n']]),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.identity).pop('_ruled', None)
                t.identity._name_form = form
                t.identity._walk = identity._Walk([], [], stop)
                t.identity._name_questions = name_questions

                ret = t.identity._ruled

                t.assertIsNone(ret)

        with t.subTest('returns no rule with a question of a show folder'):
            vars(t.identity).pop('_ruled', None)
            t.identity._name_questions = []
            t.identity._show_questions = [['question: s']]
            t.identity._table = '[[rule]]\nmatch = "F1"\nshow = "s1"\n'

            ret = t.identity._ruled

            t.assertIsNone(ret)

        with t.subTest('returns no rule with a question of an article'):
            vars(t.identity).pop('_ruled', None)
            t.identity._show_questions = []
            t.identity._article_questions = [['question: a']]

            ret = t.identity._ruled

            t.assertIsNone(ret)

        with t.subTest('returns the rule that the catalog reads'):
            vars(t.identity).pop('_ruled', None)
            t.identity._article_questions = []
            t.identity._name_form = 'f1.2001'
            t.identity._walk = identity._Walk([], [], '')
            t.identity._name_questions = []
            t.identity._table = (
                '[[rule]]\nmatch = "F1"\nmovie = "f1.2001"\ntmdb = 1001\n'
            )

            ret = t.identity._ruled

            t.assertEqual((ret.movie, ret.tmdb), ('f1.2001', 1001))

        with t.subTest('returns the refusal of the catalog'):
            vars(t.identity).pop('_ruled', None)
            t.identity._table = '[[rule]]\nmatch = "F1"\ncolour = "x"\n'

            ret = t.identity._ruled

            t.assertEqual(ret, "unknown rule key: 'colour'")

        with t.subTest('passes the value of a flag to the catalog'):
            for name in ('_ruled', '_table', '_table_keys'):
                vars(t.identity).pop(name, None)
            entry = Mock(spec=identity.Entry, id=1001)
            t.identity._answer = identity._Answer([], entry, '')
            t.identity._kind = FILM
            t.identity._match = '(?:^|/)F1/'
            t.identity._keys = {'label': 'Bad Label'}

            ret = t.identity._ruled

            t.assertRegex(ret, "^bad label: 'Bad Label'")

        with t.subTest('reads the rule at the place below the root'):
            vars(t.identity).pop('_ruled', None)
            t.identity.place = 'in/F1.2001-GRP'
            t.identity._table = (
                '[[rule]]\nmatch = "^in/F1[.]"\nmovie = "f1.2001"\n'
                'tmdb = 1001\n'
            )

            ret = t.identity._ruled

            t.assertEqual(ret.movie, 'f1.2001')

        with t.subTest('returns no rule of a folder outside the root'):
            vars(t.identity).pop('_ruled', None)
            t.identity.place = ''
            t.identity._table = (
                '[[rule]]\nmatch = "F1"\nmovie = "f1.2001"\ntmdb = 1001\n'
            )

            ret = t.identity._ruled

            t.assertIsNone(ret)

    @patch.object(identity.Identity, '_lookup', autospec=True)
    def test__kept_answer(t, lookup: Mock) -> None:
        entry = Mock(spec=identity.Entry, year=2002, id=1001)
        hit = identity._Answer([['film']], entry, '')
        dated = identity._Answer([['miss: d']], None, NO_ENTRY)
        undated = identity._Answer([['miss: u']], None, NO_ENTRY)
        two = identity._Answer(
            [['candidate'], ['candidate']],
            None,
            'question: 2 cache entries: --id <id>',
        )
        later = identity._Answer(
            [['film']],
            entry,
            'question: the name gives 2001 and the cache gives 2002: --id 1001',
        )
        for label, year, answers, expected, years in (
            ('returns a hit', 2001, [hit], hit, [2001]),
            ('returns candidates', 2001, [two], two, [2001]),
            ('returns a miss without a year', None, [dated], dated, [None]),
            ('asks of another year', 2001, [dated, hit], later, [2001, None]),
            ('returns candidates of any year', 2001, [dated, two], two, [2001, None]),
            ('returns the miss of the year', 2001, [dated, undated], dated, [2001, None]),
            ('returns the miss beside a show of the year', 2002, [dated, hit], dated, [2002, None]),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.identity).pop('_kept_answer', None)
                lookup.reset_mock()
                t.identity._year = year
                t.identity._kept_names = ['F1']
                lookup.side_effect = answers

                ret = t.identity._kept_answer

                t.assertEqual(ret, expected)
                t.assertEqual(
                    lookup.mock_calls,
                    [call(t.identity, ['F1'], y) for y in years],
                )

    @patch.object(identity.Identity, '_answer_of', autospec=True)
    @patch.object(identity.Identity, '_cut_question', autospec=True)
    def test__answer(t, cut_question: Mock, answer_of: Mock) -> None:
        entry = Mock(spec=identity.Entry)
        hit = identity._Answer([['film']], entry, '')
        miss = identity._Answer([['miss: w']], None, NO_ENTRY)
        kept_miss = identity._Answer([['miss: k']], None, NO_ENTRY)
        two = identity._Answer([['candidate']], None, 'question: 2')
        asks = identity._Answer([['miss: w']], None, cut_question.return_value)
        t.identity._keys = {}
        t.identity._names = ['F1 Pal']
        for label, whole, ends, kept, expected in (
            ('a hit of the whole title', hit, True, two, hit),
            ('candidates of the whole title', two, True, hit, two),
            ('a hit of the kept title', miss, True, hit, asks),
            ('a hit without a year', miss, False, hit, hit),
            ('a question of the kept title', miss, True, two, two),
            ('2 misses', miss, True, kept_miss, kept_miss),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_answer', None)
                t.identity._kept_names = ['F1']
                t.identity._whole_answer = whole
                t.identity._kept_answer = kept
                t.identity._ends_title = ends

                ret = t.identity._answer

                t.assertEqual(ret, expected)
        cut_question.assert_called_once_with(t.identity, entry)

        with t.subTest('a name without a cut word'):
            vars(t.identity).pop('_answer', None)
            t.identity._kept_names = ['F1 Pal']
            t.identity._whole_answer = hit

            ret = t.identity._answer

            t.assertIs(ret, kept_miss)

        with t.subTest('reads the entry of --id'):
            vars(t.identity).pop('_answer', None)
            t.identity._keys = {'tmdb': 1001}

            ret = t.identity._answer

            t.assertIs(ret, answer_of.return_value)
            answer_of.assert_called_once_with(t.identity, 1001, [])

    @patch.object(identity.Identity, '_lookup', autospec=True)
    def test__whole_answer(t, lookup: Mock) -> None:
        later, bare = (
            Mock(spec=identity.Entry, year=year, id=1001)
            for year in (2005, None)
        )
        hit = identity._Answer([['film']], later, '')
        undated = identity._Answer([['film']], bare, '')
        miss = identity._Answer([['miss: w']], None, NO_ENTRY)
        asks = undated._replace(
            question='question: the name gives 2001 and the cache gives none: '
            '--id 1001'
        )
        t.identity._names = ['F1 Pal']
        for label, year, answers, expected in (
            ('a hit', 2001, [hit], hit),
            ('a miss without a year', None, [miss], miss),
            ('a title without a year', 2001, [miss, undated], asks),
            ('a title of another year', 2001, [miss, hit], miss),
            ('2 misses', 2001, [miss, miss], miss),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_whole_answer', None)
                lookup.reset_mock()
                lookup.side_effect = answers
                t.identity._year = year

                ret = t.identity._whole_answer

                t.assertEqual(ret, expected)
                t.assertEqual(
                    lookup.mock_calls,
                    [
                        call(t.identity, ['F1 Pal'], asked)
                        for asked in (year, None)[: len(answers)]
                    ],
                )

    def test__cut_question(t) -> None:
        entry = Mock(spec=identity.Entry, id=1002, title='F1', year=2001)
        t.identity._names = ['F1 Pal S05', 'F1 Pal']
        for year, words in ((2001, "'f1 pal' of 2001"), (None, "'f1 pal'")):
            with t.subTest(year=year):
                t.identity._year = year

                ret = t.identity._cut_question(entry)

                t.assertEqual(
                    ret,
                    'question: Kodi cuts words of the arrival name, and the '
                    f"cache holds no {words}, but 'F1' of 2001: --id 1002 for "
                    'that title (for another title, its id), or lookup take '
                    '--answer <file> for '
                    "'f1 pal'",
                )

    def test__whole_title(t) -> None:
        t.identity._names = ['F1 Pal S05', 'F1 Pal']

        ret = t.identity._whole_title

        t.assertEqual(ret, 'f1 pal')

    def test__of_year(t) -> None:
        for year, expected in ((2001, ' of 2001'), (None, '')):
            with t.subTest(year=year):
                t.identity._year = year

                ret = t.identity._of_year

                t.assertEqual(ret, expected)

    @patch.object(identity.Identity, '_answer_of', autospec=True)
    @patch(f'{SRC}.show_id', autospec=True, return_value=1002)
    def test__lookup(t, show_id: Mock, answer_of: Mock) -> None:
        t.identity._kind = FILM
        with t.subTest('returns the entry after the pins of the title'):
            t.cache.pinned = ['pin\tkind=movie\tname=f0\tid=1000']

            def pinned(kind: str, name: str, year: int | None) -> int:
                t.cache.pinned.append('pin\tkind=movie\tname=f1\tid=1001')
                return 1001

            t.cache.find.side_effect = pinned

            ret = t.identity._lookup(['F1'], 2001)

            t.assertIs(ret, answer_of.return_value)
            t.cache.find.assert_called_once_with('movie', 'F1', 2001)
            answer_of.assert_called_once_with(
                t.identity, 1001, ['pin\tkind=movie\tname=f1\tid=1001']
            )

        with t.subTest('finds a series by each of its names'):
            t.identity._kind = SERIES
            t.cache.pinned = []
            answer_of.reset_mock()

            ret = t.identity._lookup(['S1 S05', 'S1'], 1999)

            t.assertIs(ret, answer_of.return_value)
            show_id.assert_called_once_with(
                t.cache, [('S1 S05', 1999), ('S1', 1999)]
            )
            t.identity._kind = FILM
            answer_of.assert_called_once_with(t.identity, 1002, [])

        for label, lines, question in (
            (
                'returns the candidates',
                ['candidate\tid=1\ttitle=f1', 'candidate\tid=2\ttitle=f1'],
                'question: 2 cache entries: --id <id>',
            ),
            (
                'returns a miss',
                ["miss: movie 'F1'; hand over the website answer"],
                NO_ENTRY,
            ),
        ):
            with t.subTest(label):
                t.cache.find.side_effect = identity.Miss(*lines)

                ret = t.identity._lookup(['F1'], None)

                t.assertEqual(
                    ret,
                    identity._Answer(
                        [line.split('\t') for line in lines], None, question
                    ),
                )

    def test__answer_of(t) -> None:
        t.identity._kind = FILM
        entry = Mock(
            spec=identity.Entry,
            lines=[
                'film\tid=1001\ttitle=f1\tfetched=2026-12-12T00:00:00Z',
                'skip\tid=1001',
            ],
        )
        t.cache.entry.return_value = entry

        ret = t.identity._answer_of(1001, ['pin\tkind=movie'])

        t.assertEqual(
            ret,
            identity._Answer(
                [
                    ['pin', 'kind=movie'],
                    [
                        'film',
                        'id=1001',
                        'title=f1',
                        'fetched=2026-12-12T00:00:00Z',
                    ],
                    ['skip', 'id=1001'],
                ],
                entry,
                '',
            ),
        )
        t.cache.entry.assert_called_once_with('movie', 1001)

    def test__year_question(t) -> None:
        t.identity._year = 2001
        for stated, expected in (
            (
                2002,
                (
                    'question: the name gives 2001 and the cache gives 2002: '
                    '--id 1001'
                ),
            ),
            (
                None,
                (
                    'question: the name gives 2001 and the cache gives none: '
                    '--id 1001'
                ),
            ),
        ):
            with t.subTest(stated=stated):
                entry = Mock(spec=identity.Entry, year=stated, id=1001)

                ret = t.identity._year_question(entry)

                t.assertEqual(ret, expected)

    def test__name_form(t) -> None:
        entry = Mock(spec=identity.Entry, title='f1', year=2002)
        t.identity._answer = identity._Answer([], entry, '')
        t.identity._kind = FILM
        t.identity._year = 2001
        t.identity._film_name = 'f1.2002'
        for label, hand_name, expected in (
            ('a film takes the name of its title', '', 'f1.2002'),
            ('a film takes the name by hand', 'hand.2002', 'hand.2002'),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_name_form', None)
                t.identity._hand_name = hand_name

                ret = t.identity._name_form

                t.assertEqual(ret, expected)

        with t.subTest('a show takes the name of its title'):
            vars(t.identity).pop('_name_form', None)
            t.identity._kind = SERIES
            t.identity._show_title = Mock(spec=['name'])
            t.identity._show_title.name = 's1'
            t.identity._show_hand_name = ''

            ret = t.identity._name_form

            t.assertEqual(ret, 's1')

        with t.subTest('a show takes the name by hand'):
            vars(t.identity).pop('_name_form', None)
            t.identity._show_hand_name = 'hand'

            ret = t.identity._name_form

            t.assertEqual(ret, 'hand')

        with t.subTest('no cache entry'):
            vars(t.identity).pop('_name_form', None)
            t.identity._answer = identity._Answer([], None, NO_ENTRY)

            ret = t.identity._name_form

            t.assertEqual(ret, '')

    @patch(f'{SRC}.FilmTitle', autospec=True)
    def test__film_name(t, film_title: Mock) -> None:
        entry = Mock(spec=identity.Entry, title='f1', year=2002)
        t.identity._answer = identity._Answer([], entry, '')
        t.identity._year = 2001

        ret = t.identity._film_name

        t.assertEqual(ret, film_title.return_value.name)
        film_title.assert_called_once_with('f1', 2002, 2001)

    def test__hand_name(t) -> None:
        t.identity._film_name = 'f1.3d.2001'
        for label, names, expected in (
            ('the first name by hand', ['', 'a.2001', 'b.2001'], 'a.2001'),
            ('a name of another year', ['', 'hand.2002'], ''),
            ('no name by hand', ['', ''], ''),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_hand_name', None)
                t.identity._held_names = {
                    f'movies/{index}': name for index, name in enumerate(names)
                }

                ret = t.identity._hand_name

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.film_videos', autospec=True, return_value=['v'])
    @patch(f'{SRC}.FilmFolder', autospec=True)
    def test__held_names(t, film_folder: Mock, film_videos: Mock) -> None:
        entry = Mock(spec=identity.Entry)
        t.identity._answer = identity._Answer([], entry, '')
        t.identity._listed_paths = ['movies/a']
        held = 'movies/c/010.0.held'
        t.identity._side_folders = {
            held: 'held', 'movies/other': 'other', 'movies/unclear': 'unclear'
        }  # fmt: skip
        t.identity._film_folders = {
            held: True, 'movies/other': False, 'movies/unclear': None
        }  # fmt: skip
        hand_name = film_folder.return_value.hand_name

        ret = t.identity._held_names

        t.assertEqual(ret, {held: hand_name.return_value})
        film_folder.assert_called_once_with('held', t.cache)
        hand_name.assert_called_once_with(entry, ['v'])
        film_videos.assert_called_once_with(held, ['movies/a'])

    @patch(f'{SRC}.Identity._folder_hand_name', autospec=True)
    @patch(
        f'{SRC}.FolderName',
        autospec=True,
        side_effect=lambda name: Mock(
            spec=['year'], year=2001 if name.endswith('2001') else None
        ),
    )
    def test__show_hand_name(
        t, folder_name: Mock, folder_hand_name: Mock
    ) -> None:
        folder_hand_name.side_effect = lambda _, name: (
            name if name.startswith('hand') else ''
        )
        hand = {'s1': True, 'hand': True, 'hand.b': True}
        dated = {'hand.2001': True}
        for label, folders, stated, year, expected in (
            ('the first folder with a name by hand', hand, 2001, None, 'hand'),
            ('no folder with a name by hand', {'s1': True}, 2001, None, ''),
            ('a folder of another show', {'hand': False}, 2001, None, ''),
            ('a folder in doubt', {'hand': None}, 2001, None, ''),
            ('a year word at a cache year', dated, 2001, 2011, 'hand.2001'),
            ('the year of the arrival name', dated, None, 2001, 'hand.2001'),
            ('another year than the arrival name', dated, None, 2011, ''),
            ('no year in the arrival name', dated, None, None, ''),
            ('no year word', {'hand': True}, None, 2011, 'hand'),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_show_hand_name', None)
                entry = Mock(spec=identity.Entry, year=stated)
                t.identity._answer = identity._Answer([], entry, '')
                t.identity._show_folders = folders
                t.identity._year = year

                ret = t.identity._show_hand_name

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.film_videos', autospec=True, return_value=['v'])
    @patch(f'{SRC}.ShowFolder', autospec=True)
    def test__folder_hand_name(
        t, show_folder: Mock, film_videos: Mock
    ) -> None:
        entry = Mock(spec=identity.Entry)
        t.identity._answer = identity._Answer([], entry, '')
        t.identity._listed_paths = ['shows/a']
        t.identity._library_shows = ['s1', 's2']
        hand_name = show_folder.return_value.hand_name

        ret = t.identity._folder_hand_name('s1')

        t.assertIs(ret, hand_name.return_value)
        show_folder.assert_called_once_with('s1', t.cache)
        hand_name.assert_called_once_with(entry, ['s2'], ['v'])
        film_videos.assert_called_once_with('shows/s1', ['shows/a'])

    def test__shows_beside(t) -> None:
        t.identity._library_shows = ['s1', 's2', 's3']

        ret = t.identity._shows_beside('s2')

        t.assertEqual(ret, ['s1', 's3'])

    @patch(f'{SRC}.ShowTitle', autospec=True)
    def test__show_title(t, show_title: Mock) -> None:
        entry = Mock(spec=identity.Entry, title='s1', year=2002)
        t.identity._answer = identity._Answer([], entry, '')
        t.identity._year = 2001
        t.identity._other_shows = ['s1.2011']

        ret = t.identity._show_title

        t.assertIs(ret, show_title.return_value)
        show_title.assert_called_once_with('s1', 2002, 2001, ['s1.2011'])

    def test__other_shows(t) -> None:
        t.identity._show_folders = {'own': True, 'other': False, 'plain': None}

        ret = t.identity._other_shows

        t.assertEqual(ret, ['other'])

    @patch(
        f'{SRC}.FolderName',
        autospec=True,
        side_effect=lambda name: Mock(
            spec=['forms'], forms={name, name.partition('-')[0]}
        ),
    )
    @patch(f'{SRC}.ShowFolder', autospec=True)
    def test__title_folders(t, show_folder: Mock, folder_name: Mock) -> None:
        entry = Mock(spec=identity.Entry)
        for label, kind, found, expected in (
            ('is empty for a film', FILM, entry, {}),
            ('is empty without a cache entry', SERIES, None, {}),
            (
                'holds each folder with a name of the show',
                SERIES,
                entry,
                {'s1': True, 's1-dated': False, 'title-1999': False},
            ),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_show_folders', None)
                vars(t.identity).pop('_title_folders', None)
                vars(t.identity).pop('_undated_years', None)
                show_folder.side_effect = lambda name, _: Mock(
                    spec=['holds'],
                    holds=Mock(spec=[], return_value=name == 's1'),
                )
                t.identity._year = 2001
                t.identity._kind = kind
                t.identity._answer = identity._Answer([], found, '')
                t.identity._library_shows = [
                    's1',
                    's1-dated',
                    's2',
                    'title-1999',
                ]
                t.identity._known_names = {'s1', 'title-1999'}
                t.identity._pin_names = []

                ret = t.identity._title_folders

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.FolderName', autospec=True)
    def test__show_folders(t, folder_name: Mock) -> None:
        years = {'s1': None, 's1.2001': 2001, 's1.2011': 2011, 's2.2011': 2011}
        folder_name.side_effect = lambda name: Mock(
            spec=['year'], year=years[name]
        )
        t.identity._title_folders = {
            's1': True,
            's1.2001': True,
            's1.2011': True,
            's2.2011': None,
        }
        for label, stated, year, expected in (
            ('takes the folder of the arrival year', None, 2001, False),
            ('keeps each folder at another year', None, 2002, True),
            ('keeps each folder without a year', None, None, True),
            ('keeps each folder with a cache year', 1999, 2001, True),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_show_folders', None)
                vars(t.identity).pop('_undated_years', None)
                entry = Mock(spec=identity.Entry, year=stated)
                t.identity._answer = identity._Answer([], entry, '')
                t.identity._year = year

                ret = t.identity._show_folders

                t.assertEqual(
                    ret,
                    {
                        's1': True,
                        's1.2001': True,
                        's1.2011': expected,
                        's2.2011': None,
                    },
                )

    def test__library_shows(t) -> None:
        t.tree.sub_folders = {
            'movies': [Mock(spec=['path'], path='movies/f1')],
            'shows': [Mock(spec=['path'], path='shows/S 1')],
        }

        ret = t.identity._library_shows

        t.assertEqual(ret, ['S 1'])

    @patch(f'{SRC}.FolderName', autospec=True)
    @patch(f'{SRC}.slug', autospec=True)
    def test__has_name(t, slug: Mock, folder_name: Mock) -> None:
        t.identity._known_names = {'s1', 's2'}
        t.identity._pin_names = ['2001']
        for label, forms, whole, expected in (
            ('finds a name in another form', {'s1'}, 's1.2001', True),
            ('finds a pin of the whole name', {''}, '2001', True),
            ('finds no other name', {'s3'}, 's3.2001', False),
        ):
            with t.subTest(label):
                folder_name.return_value.forms = forms
                slug.return_value = whole

                ret = t.identity._has_name('S1 (2001)')

                t.assertIs(ret, expected)

        folder_name.assert_called_with('S1 (2001)')
        slug.assert_called_with('S1 (2001)')

    @patch(f'{SRC}.joined', autospec=True, return_value='pinx')
    def test__known_names(t, joined: Mock) -> None:
        entry = Mock(spec=identity.Entry, joined_names={'title', 'original'})
        t.identity._answer = identity._Answer([], entry, '')
        t.identity._pin_names = ['pin.x']

        ret = t.identity._known_names

        t.assertEqual(ret, {'title', 'original', 'pinx'})
        joined.assert_called_once_with('pin.x')

    def test__dated_names(t) -> None:
        t.identity._known_names = {'f1', 'pinx'}
        for label, year, expected in (
            ('puts the year behind each name', 1895, {'f11895', 'pinx1895'}),
            ('gives no name for an entry without a year', None, set()),
        ):
            with t.subTest(label):
                entry = Mock(spec=['year'], year=year)
                t.identity._answer = identity._Answer([], entry, '')
                vars(t.identity).pop('_dated_names', None)

                ret = t.identity._dated_names

                t.assertEqual(ret, expected)

    def test__pin_names(t) -> None:
        t.identity._kind = SERIES
        entry = Mock(spec=identity.Entry, id=1001)
        t.identity._answer = identity._Answer([], entry, '')

        ret = t.identity._pin_names

        t.assertIs(ret, t.cache.pin_names.return_value)
        t.cache.pin_names.assert_called_once_with('tv', 1001)

    def test__table(t) -> None:
        with t.subTest('returns the table of the keys'):
            t.identity._table_keys = {
                'match': '(?:^|/)F1/',
                'movie': 'f1.2001',
                'tmdb': 1001,
            }

            ret = t.identity._table

            t.assertEqual(
                ret,
                '[[rule]]\nmatch = "(?:^|/)F1/"\nmovie = "f1.2001"\n'
                'tmdb = 1001\n',
            )

        for label, name in (
            ('a quote', 'a"b'),
            ('a backslash', 'a\\b'),
            ('a table in a name', 'a"\n[[rule]]\nb'),
            ('a carriage return and a tab', 'a\r\tb'),
            ('an escape and a delete', 'a\x1b\x7fb'),
            ('a next line and a line separator', 'a\x85\u2028b'),
            ('controls of text direction', 'a\u202e\u2066b'),
            ('a zero width space and a tag', 'a\u200b\U000e0041b'),
            ('a letter outside the first plane', 'a\U0001d538b'),
            ('a comment sign and signs of a pattern', 'a#b.*(c)'),
        ):
            with t.subTest(f'reads back {label}'):
                vars(t.identity).pop('_table', None)
                keys = {
                    'match': f'(?:^|/){re.escape(name)}/',
                    'movie': 'f1.2001',
                    'tmdb': 1001,
                }
                t.identity._table_keys = keys

                ret = t.identity._table

                lines = ret.splitlines()
                t.assertTrue(all(map(str.isprintable, lines)))
                t.assertEqual(len(lines), len(keys) + 1)
                t.assertEqual(tomllib.loads(ret)['rule'], [keys])
                rule = identity.Catalog(ret).rule(f'{name}/')
                t.assertEqual(rule.match.pattern, keys['match'])

    def test__table_keys(t) -> None:
        t.identity._match = '(?:^|/)F1/'
        t.identity._title_keys = {'movie': 'f1.2001', 'tmdb': 1001}
        t.identity._keys = {'label': 'x'}

        ret = t.identity._table_keys

        t.assertEqual(
            list(ret.items()),
            [
                ('match', '(?:^|/)F1/'),
                ('movie', 'f1.2001'),
                ('tmdb', 1001),
                ('label', 'x'),
            ],
        )

    def test__match(t) -> None:
        t.identity.place = 'in/F1.2001-GRP'

        ret = t.identity._match

        t.assertEqual(ret, '^in/F1\\.2001\\-GRP/')

    @patch(f'{SRC}.show_keys', autospec=True)
    def test__title_keys(t, show_keys: Mock) -> None:
        entry = Mock(spec=identity.Entry, id=1001)
        t.identity._answer = identity._Answer([], entry, '')
        t.identity._name_form = 'x.2001'
        with t.subTest('returns the name and the id of a film'):
            t.identity._kind = FILM

            ret = t.identity._title_keys

            t.assertEqual(
                list(ret.items()), [('movie', 'x.2001'), ('tmdb', 1001)]
            )
            show_keys.assert_not_called()

        with t.subTest('returns the show keys of a show'):
            show_keys.reset_mock()
            vars(t.identity).pop('_title_keys', None)
            t.identity._kind = SERIES

            ret = t.identity._title_keys

            t.assertIs(ret, show_keys.return_value)
            show_keys.assert_called_once_with('x.2001', entry)

    @patch(f'{SRC}.Holdings', autospec=True)
    def test__entry_matches(t, holdings: Mock) -> None:
        t.identity._kind = FILM
        entry = Mock(spec=identity.Entry, title='f1 x', year=2001)
        t.identity._answer = identity._Answer([], entry, '')
        t.identity._named_films = ['named']
        t.identity._name_form = 'f1.x.2001'
        holdings.return_value.matches = ['match']
        for label, kind, side, expected in (
            ('adds the named films', FILM, 'movies', ['match', 'named']),
            ('returns the matches of a show', SERIES, 'shows', ['match']),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_entry_matches', None)
                holdings.reset_mock()
                t.identity._kind = kind

                ret = t.identity._entry_matches

                t.assertEqual(ret, expected)
                holdings.assert_called_once_with(
                    t.tree, side, 'f1 x', 2001, 'lib.json'
                )

        with t.subTest('returns no folder without a name form'):
            vars(t.identity).pop('_entry_matches', None)
            holdings.reset_mock()
            t.identity._name_form = ''

            ret = t.identity._entry_matches

            t.assertEqual(ret, [])
            holdings.assert_not_called()

    def test__named_films(t) -> None:
        t.identity._film_folders = {
            'own': True,
            'unclear': None,
            'other': False,
        }
        t.tree.titles = [
            Mock(spec=['path'], path=path)
            for path in ('own', 'unclear', 'other', 'unnamed')
        ]

        ret = t.identity._named_films

        t.assertEqual(ret, t.tree.titles[:2])

    @patch(f'{SRC}.FilmFolder', autospec=True)
    @patch.object(identity.Identity, '_has_dated_name', autospec=True)
    @patch.object(identity.Identity, '_has_name', autospec=True)
    def test__film_folders(
        t, has_name: Mock, has_dated_name: Mock, film_folder: Mock
    ) -> None:
        t.identity._kind = FILM
        entry = Mock(spec=identity.Entry)
        t.identity._answer = identity._Answer([], entry, '')
        has_name.side_effect = lambda _, name: name == 'f1'
        has_dated_name.side_effect = lambda _, name: name == 'f1 (1895)'
        t.tree.titles = [
            Mock(
                spec=['path', 'place', 'untagged'],
                path=f'{side}/{name}',
                place=Mock(spec=['side'], side=side),
                untagged=name,
            )
            for side, name in (
                ('movies', 'f1'),
                ('movies', 'f1 (1895)'),
                ('movies', 'f2'),
                ('shows', 'f1'),
            )
        ]

        ret = t.identity._film_folders

        holds = film_folder.return_value.holds
        t.assertEqual(
            ret,
            {
                'movies/f1': holds.return_value,
                'movies/f1 (1895)': holds.return_value,
            },
        )
        t.assertEqual(
            film_folder.call_args_list,
            [call('f1', t.cache), call('f1 (1895)', t.cache)],
        )
        t.assertEqual(holds.call_args_list, [call(entry), call(entry)])

    @patch(f'{SRC}.FolderName', autospec=True)
    def test__has_dated_name(t, folder_name: Mock) -> None:
        t.identity._dated_names = {'f11895', 'pinx1895'}
        for label, forms, expected in (
            ('finds a name with the year', {'x', 'pinx1895'}, True),
            ('finds no name of another year', {'f11896'}, False),
            ('finds no name without the year', {'f1'}, False),
        ):
            with t.subTest(label):
                folder_name.return_value.forms = forms

                ret = t.identity._has_dated_name('F1 (1895)')

                t.assertIs(ret, expected)
                folder_name.assert_called_with('F1 (1895)')

    def test__new_records(t) -> None:
        for label, path, free, expected in (
            ('returns no record without a new path', '', True, []),
            (
                'returns a free path',
                'movies/f1.2001/f1.2001.mkv',
                True,
                [['new', 'path=movies/f1.2001/f1.2001.mkv', 'free=yes']],
            ),
            (
                'returns a taken path',
                'movies/f1.2001/f1.2001.mkv',
                False,
                [['new', 'path=movies/f1.2001/f1.2001.mkv', 'free=no']],
            ),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_new_records', None)
                t.identity.new_path = path
                t.identity._free = free

                ret = t.identity._new_records

                t.assertEqual(ret, expected)

    @patch.object(identity.Identity, '_new_path', new_callable=PropertyMock)
    def test_new_path(t, new_path: PropertyMock) -> None:
        with t.subTest('returns the new path'):
            new_path.return_value = 'movies/f1/f1.mkv'

            ret = t.identity.new_path

            t.assertEqual(ret, 'movies/f1/f1.mkv')

        with t.subTest('returns no path after a stop'):
            vars(t.identity).pop('new_path', None)
            new_path.side_effect = ValueError('bad entry')

            ret = t.identity.new_path

            t.assertEqual(ret, '')

    def test__new_path(t) -> None:
        film = identity.Rule(re.compile('F1'), movie='f1.2001')
        show = identity.Rule(re.compile('G'), show='g.2001')
        for label, kind, rule, videos, expected in (
            ('returns the path of the film', FILM, film, ['v'], 'movies/f1.2001/f1.2001.mkv'),
            ('returns the folder of the show', SERIES, show, ['v', 'w'], 'shows/g.2001'),
            ('returns no path without a rule', FILM, None, ['v'], ''),
            ('returns no path of a film without 1 video', FILM, film, ['v', 'w'], ''),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.identity).pop('_new_path', None)
                t.identity._kind = kind
                t.identity._rule = rule
                t.identity._videos = videos
                t.identity._extension = 'mkv'

                ret = t.identity._new_path

                t.assertEqual(ret, expected)

    def test__extension(t) -> None:
        t.identity._videos = ['sub/F1.MKV']

        ret = t.identity._extension

        t.assertEqual(ret, 'mkv')

    @patch(f'{SRC}._stem', autospec=True, return_value='movies/f1/f1')
    def test__free(t, stem: Mock) -> None:
        t.identity.new_path = 'movies/f1/f1.mkv'
        for taken, expected in (({'movies/f1/f1'}, False), (set(), True)):
            with t.subTest(taken=taken):
                vars(t.identity).pop('_free', None)
                t.identity._taken_paths = taken

                ret = t.identity._free

                t.assertEqual(ret, expected)
                stem.assert_called_with('movies/f1/f1.mkv')

        with t.subTest('compares the path of a series'):
            vars(t.identity).pop('_free', None)
            stem.reset_mock()
            t.identity._kind = SERIES
            t.identity.new_path = 'shows/x.ts'
            t.identity._taken_paths = {'shows/x.ts'}

            ret = t.identity._free

            t.assertFalse(ret)
            stem.assert_not_called()

    @patch(f'{SRC}._stem', autospec=True, side_effect=lambda path: f's:{path}')
    def test__taken_paths(t, stem: Mock) -> None:
        with t.subTest('returns the stem of each video of the film folder'):
            t.identity._kind = FILM
            t.identity._film_videos = [
                'movies/f1/f1.mkv',
                'movies/f1/f1.x.avi',
            ]

            ret = t.identity._taken_paths

            t.assertEqual(ret, {'s:movies/f1/f1.mkv', 's:movies/f1/f1.x.avi'})

        with t.subTest('returns each folder for a series'):
            vars(t.identity).pop('_taken_paths', None)
            t.identity._kind = SERIES
            t.tree.folders = {'shows/g': sentinel.folder}

            ret = t.identity._taken_paths

            t.assertEqual(ret, {'shows/g'})

    def test__film_videos(t) -> None:
        t.identity.film_folder = 'movies/f1'
        t.tree.listed_files = {
            'movies/f1': [
                Mock(spec=['path'], path='movies/f1/f1.mkv'),
                Mock(spec=['path'], path='movies/f1/f1.en.srt'),
                Mock(spec=['path'], path='movies/f1/f1.x.avi'),
            ],
            'movies/f1/extras': [
                Mock(spec=['path'], path='movies/f1/extras/e.mkv')
            ],
        }

        ret = t.identity._film_videos

        t.assertEqual(ret, ['movies/f1/f1.mkv', 'movies/f1/f1.x.avi'])

    def test__found_questions(t) -> None:
        name = [['question: m']]
        other = [['question: o'], ['question: p']]
        long_name = [
            [
                (
                    'question: a name of the new path passes 255 bytes: '
                    'write the rule by hand'
                )
            ]
        ]
        both = [*long_name, *other]
        for label, opened, misread, expected in (
            ('asks for a name by hand', [], 'question: m', name),
            ('asks each other question first', other, 'question: m', other),
            ('asks 1 time for a rule by hand', long_name, 'question: m', name),
            ('keeps the question of a long name', long_name, '', long_name),
            ('keeps a long name beside another', both, 'question: m', both),
            ('asks nothing', [], '', []),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_found_questions', None)
                t.identity._open_questions = opened
                t.identity._hand_question = [misread] if misread else []

                ret = t.identity._found_questions

                t.assertEqual(ret, expected)

    def test__open_questions(t) -> None:
        names = (
            'walk',
            'name',
            'place',
            'side',
            'video',
            'held',
            'namesake',
            'answer',
            'show',
            'article',
            'rule',
            'label',
            'pin',
            'path',
            'fit',
            'clash',
        )
        for name in names:
            setattr(t.identity, f'_{name}_questions', [[f'question: {name}']])

        ret = t.identity._open_questions

        t.assertEqual(ret, [[f'question: {name}'] for name in names])

    def test__walk_questions(t) -> None:
        t.identity._parent_link = 'in'
        for stop, expected in (
            (
                'no folder',
                [
                    [
                        (
                            'question: the walk of the folder stops: give an '
                            'arrival folder'
                        ),
                        'stop=no folder',
                    ]
                ],
            ),
            (
                'a folder above the arrival is a link',
                [
                    [
                        (
                            'question: a folder above the arrival is a link: '
                            'give the real path'
                        ),
                        'path=in',
                    ]
                ],
            ),
            ('', []),
        ):
            with t.subTest(stop=stop):
                vars(t.identity).pop('_walk_questions', None)
                t.identity._walk = identity._Walk([], [], stop)

                ret = t.identity._walk_questions

                t.assertEqual(ret, expected)

    def test__name_questions(t) -> None:
        question = [
            ['question: the folder name is not UTF-8: rename the folder']
        ]
        for label, place, expected in (
            ('asks for a name in UTF-8', 'in/F1\udc80', question),
            ('asks for a name above the folder in UTF-8', 'in\udc80/F1', question),
            ('asks nothing of a name in UTF-8', 'in/F1é', []),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.identity).pop('_name_questions', None)
                t.identity.place = place

                ret = t.identity._name_questions

                t.assertEqual(ret, expected)

    def test__place(t) -> None:
        for label, below, expected in (
            ('joins the parts below the root', ('in', 'F1'), 'in/F1'),
            ('returns an empty text outside the root', (), ''),
            ('returns an empty text for a .. part', ('in', '..', 'F1'), ''),
        ):
            with t.subTest(label):
                vars(t.identity).pop('place', None)
                t.identity._below = below

                ret = t.identity.place

                t.assertEqual(ret, expected)

    def test__below(t) -> None:
        t.identity.root = Path('/d')
        for label, folder, expected in (
            ('returns the parts below the root', Path('/d/in/F1'), ('in', 'F1')),
            ('keeps a .. part', Path('/d/in/../F1'), ('in', '..', 'F1')),
            ('returns none at the root', Path('/d'), ()),
            ('returns none outside the root', Path('/e/in/F1'), ()),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.identity).pop('_below', None)
                t.identity.folder = folder

                ret = t.identity._below

                t.assertEqual(ret, expected)

    def test__place_questions(t) -> None:
        t.identity.root = Path('/d')
        for label, place, expected in (
            (
                'asks to move an arrival outside the root',
                '',
                [
                    [
                        'question: the arrival is not below the root: give a path below it without ..',
                        'root=/d',
                    ]
                ],
            ),
            ('asks nothing of an arrival below the root', 'in/F1', []),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.identity).pop('_place_questions', None)
                t.identity.place = place

                ret = t.identity._place_questions

                t.assertEqual(ret, expected)

    def test__side_questions(t) -> None:
        for label, sides, expected in (
            (
                'asks to move an arrival below a side',
                ['movies', 'shows'],
                [
                    [
                        (
                            'question: the arrival lies below movies/: move it '
                            'out of the library folders'
                        )
                    ]
                ],
            ),
            ('asks nothing of an arrival outside the sides', [], []),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_side_questions', None)
                t.identity._sides_above = sides

                ret = t.identity._side_questions

                t.assertEqual(ret, expected)

    def test__sides_above(t) -> None:
        for label, below, expected in (
            ('returns the sides above the arrival', ('movies', 'x', 'shows', 'F1'), ['movies', 'shows']),
            ('returns no side of the arrival itself', ('in', 'movies'), []),
            ('returns the side of an arrival at the top of the root', ('movies',), ['movies']),
            ('returns the removed folder above the arrival', ('_removed', 'F1'), ['_removed']),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.identity).pop('_sides_above', None)
                t.identity._below = below

                ret = t.identity._sides_above

                t.assertEqual(ret, expected)

    def test__video_questions(t) -> None:
        for label, kind, stop, videos, expected in (
            ('asks nothing of 1 video', FILM, '', ['v'], []),
            (
                'asks for a video',
                FILM,
                '',
                [],
                [
                    [
                        (
                            'question: no video in the folder: give a folder '
                            'with 1 video'
                        )
                    ]
                ],
            ),
            (
                'asks for 1 video of several',
                FILM,
                '',
                ['v', 'w'],
                [
                    [
                        (
                            'question: 2 videos in the folder: give a folder '
                            'with 1 video, or --type series for a season '
                            'folder'
                        )
                    ]
                ],
            ),
            (
                'names both ways for 1 video without a code',
                FILM,
                '',
                ['d/v.s01e01.mkv', 'w'],
                [
                    [
                        (
                            'question: 2 videos in the folder: give a folder '
                            'with 1 video, or --type series for a season '
                            'folder'
                        )
                    ]
                ],
            ),
            (
                'names only the series for videos with a code',
                FILM,
                '',
                ['d/v.s01e01.mkv', 'd/v.s01e02.mkv'],
                [['question: 2 videos in the folder: --type series']],
            ),
            ('asks nothing of a series', SERIES, '', [], []),
            ('asks nothing after a stop', FILM, 'no folder', [], []),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_video_questions', None)
                t.identity._kind = kind
                t.identity._walk = identity._Walk([], [], stop)
                t.identity._videos = videos

                ret = t.identity._video_questions

                t.assertEqual(ret, expected)

    def test__held_questions(t) -> None:
        t.identity._count_questions = [['question: c']]
        t.identity._folder_questions = [['question: f']]
        t.identity._type_questions = [['question: t']]
        t.identity._holder_questions = [['question: h']]

        ret = t.identity._held_questions

        t.assertEqual(
            ret,
            [
                ['question: c'],
                ['question: f'],
                ['question: t'],
                ['question: h'],
            ],
        )

    @patch.object(
        identity.Identity,
        '_holder_question',
        autospec=True,
        side_effect=lambda _, folder: folder.question,
    )
    def test__holder_questions(t, holder_question: Mock) -> None:
        spec = ['path', 'key', 'question']
        folder = Mock(
            spec=spec, path='movies/f1.2001', key=('f1', 2001), question='q'
        )
        settled = Mock(
            spec=spec, path='movies/f1', key=('f1', None), question=''
        )
        t.identity.held = [folder, settled]
        asked = [['q', 'path=movies/f1.2001', 'holds=f1 2001']]
        for label, kind, expected in (
            ('asks about each folder with a question', FILM, asked),
            ('asks nothing of a series', SERIES, []),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_holder_questions', None)
                t.identity._kind = kind

                ret = t.identity._holder_questions

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.FilmFolder', autospec=True)
    def test__misread_folders(t, film_folder: Mock) -> None:
        entry = Mock(spec=identity.Entry)
        t.identity._answer = identity._Answer([], entry, '')
        path = 'movies/c/010.0.F1'
        t.identity._side_folders = {path: 'F1'}
        library_name = film_folder.return_value.library_name
        cut = 'f1.3d.2001'
        for label, joined, held_name, name, expected in (
            ('a cut library name', '', '', cut, [path]),
            ('a library name that Kodi reads whole', '', '', 'f1.2001', []),
            ('a name by hand of another year', '', 'f1.2002', cut, []),
            ('beside the name by hand of the copy', 'f1.2001', '', cut, []),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_misread_folders', None)
                t.identity._hand_name = joined
                t.identity._held_names = {path: held_name}
                library_name.return_value = name

                ret = t.identity._misread_folders

                t.assertEqual(ret, expected)
        film_folder.assert_called_with('F1', t.cache)
        library_name.assert_called_with(entry)

    @patch.object(identity.Identity, '_film_question', autospec=True)
    def test__holder_question(t, film_question: Mock) -> None:
        label_question = (
            'question: the library holds the title: --label <word>'
        )
        folder = Mock(spec=['path'], path='movies/f1')
        path = 'movies/f1'
        first = 'question: f'
        for label, question, keys, replaced, expected in (
            ('asks for a label', '', {}, '', label_question),
            ('asks nothing with a label', '', {'label': 'x'}, '', ''),
            ('asks nothing at the replaced folder', '', {}, path, ''),
            ('asks for another step first', first, {}, '', first),
            ('asks for it with a label', first, {'label': 'x'}, '', first),
            ('asks before it replaces the folder', first, {}, path, first),
        ):
            with t.subTest(label):
                film_question.return_value = question
                t.identity._keys = keys
                t.identity._replaced_folder = replaced

                ret = t.identity._holder_question(folder)

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.FilmFolder', autospec=True)
    @patch.object(identity.Identity, '_name_question', autospec=True)
    def test__film_question(t, name_question: Mock, film_folder: Mock) -> None:
        entry = Mock(spec=identity.Entry, id=1001)
        t.identity._answer = identity._Answer([], entry, '')
        folder = Mock(
            spec=['path', 'untagged'], path='movies/F1', untagged='F1'
        )
        film = film_folder.return_value
        film.pin_name = 'F1'
        another = (
            'question: another film holds the folder of this name: run tidy '
            'on the folder, and answer its question or apply its plan, then '
            'run identify again'
        )
        pin = (
            'question: the cache does not tell the film of the folder: lookup '
            'pin --kind film --name f1{} --id 1001 for this film (for another '
            'film, its id), then --id 1001'
        )
        named = name_question.return_value
        t.cache.is_pinned.side_effect = [False, True]
        tidy = (
            'question: the library holds the film, and Kodi does not read its '
            'library name whole: run tidy on the folder and answer its '
            'question, then run identify again'
        )
        with t.subTest('asks for tidy, also at the rule'):
            t.identity._name_form = 'f1'
            t.identity.film_folder = 'movies/F1'
            t.identity._misread_folders = ['movies/F1']

            ret = t.identity._film_question(folder)

            t.assertEqual(ret, tidy)

        t.identity._misread_folders = []
        rule = 'movies/F1'
        for label, form, rule_folder, holds, misread, expected in (
            ('asks nothing without a name form', '', '', True, '', ''),
            ('asks nothing at the rule', 'f1', rule, True, '', ''),
            ('asks nothing about another film', 'f2', '', False, '', ''),
            ('asks at the name of the rule', 'f1', rule, False, '', another),
            ('asks beside the rule', 'f1', '', False, '', another),
            ('asks for a whole name first', 'f1', rule, False, 'm', ''),
            ('asks for a pin', 'f1', rule, None, '', pin.format('')),
            ('replaces a pin', 'f1', '', None, '', pin.format(' --replace')),
            ('asks about the name', 'f1', '', True, '', named),
        ):
            with t.subTest(label):
                t.identity._name_form = form
                t.identity.film_folder = rule_folder
                t.identity._misread_question = misread
                film.holds.return_value = holds

                ret = t.identity._film_question(folder)

                t.assertEqual(ret, expected)

        film_folder.assert_called_with('F1', t.cache)
        film.holds.assert_called_with(entry)
        name_question.assert_called_once_with(t.identity, folder, film)
        t.cache.is_pinned.assert_called_with('movie', 'F1')

    @patch(f'{SRC}.film_videos', autospec=True)
    @patch.object(identity.Identity, '_name_taken', autospec=True)
    def test__name_question(t, name_taken: Mock, film_videos: Mock) -> None:
        t.identity._listed_paths = ['movies/a']
        head = 'question: the library holds the film at another name: '
        collection = 'question: the library holds the film in a collection: '
        tidy = f'{head}run tidy on it first'
        merge = f'{head}merge its 2 folders by hand'
        rename = f'{head}rename its folder by hand to f1.2001'
        flags = (
            f'{collection}give the --custom-collection of its path, and the '
            '--order where its name has one'
        )
        words = (
            f'{collection}rename the collection folder by hand to dotted '
            'words of a-z and 0-9'
        )
        name = 'f1.2001'
        t.identity._name_form = name
        t.identity._hand_name = ''
        # The copy joins the folder of the rule, or a folder has the name.
        rule = 'rule'
        beside = 'beside'
        for label, untagged, top, other, keys, year, videos, expected in (
            ('asks for tidy', 'F1', '', '', {}, 2001, 1, tidy),
            ('asks nothing at the name', name, '', '', {}, 2001, 1, ''),
            ('merges at the rule', 'F1', '', rule, {}, 1, 1, merge),
            ('joins the rule by label', 'F1', '', rule, LABEL, 1, 1, ''),
            ('merges 2 folders', 'F1', '', beside, {}, 1, 1, merge),
            ('merges with a label', 'F1', '', beside, LABEL, 1, 1, merge),
            ('merges in a collection', 'F1', 'c', beside, {}, 1, 1, merge),
            ('names the flags', name, 'c', '', LABEL, 2001, 1, flags),
            ('names the collection', name, 'C', '', {}, 2001, 1, words),
            ('renames in a collection', 'F1', 'c', '', {}, 2001, 1, rename),
            ('renames a folder of 2 videos', 'F1', '', '', {}, 1, 2, rename),
            ('renames without a year', 'F1', '', '', {}, None, 1, rename),
            ('renames another year', 'F1', '', '', {}, 2002, 1, rename),
            ('renames the letter case', 'F1.2001', '', '', {}, 1, 1, rename),
        ):
            with t.subTest(label):
                entry = Mock(spec=identity.Entry, year=year)
                t.identity._answer = identity._Answer([], entry, '')
                t.identity._keys = keys
                t.identity._joins = other == rule
                name_taken.return_value = other == beside
                film_videos.return_value = ['v'] * videos
                folder = Mock(
                    spec=['path', 'place', 'untagged'],
                    path='movies/F1',
                    place=Mock(
                        spec=['in_film', 'top'], in_film=bool(top), top=top
                    ),
                    untagged=untagged,
                )
                film = Mock(
                    spec=[
                        'hand_name', 'has_year_word', 'library_name', 'year'
                    ],
                    year=2001,
                )  # fmt: skip
                film.hand_name.return_value = ''
                film.library_name.return_value = name
                film.has_year_word.return_value = False

                ret = t.identity._name_question(folder, film)

                t.assertEqual(ret, expected)
                film.library_name.assert_called_once_with(entry)

        name_taken.assert_called_with(t.identity, folder, name)
        film_videos.assert_called_with('movies/F1', ['movies/a'])

    @patch.object(identity.Identity, '_name_taken', autospec=True)
    def test__name_question_of_a_year(t, name_taken: Mock) -> None:
        name_taken.return_value = False
        entry = Mock(spec=identity.Entry, year=None)
        t.identity._answer = identity._Answer([], entry, '')
        t.identity._name_form = 'f1.2002'
        t.identity._hand_name = ''
        t.identity._listed_paths = []
        head = 'question: the library holds the film at another name: '
        give = f'{head}give the arrival name the year of the folder'
        leave = f'{head}leave the year out of the arrival name'
        for label, name, year, top, joins, keys, expected in (
            ('gives the year', 'f1.2001', 2001, '', False, LABEL, give),
            ('leaves the year out', 'f1', None, '', False, {}, leave),
            ('reads the title', 'f.2049', 2049, '', False, {}, leave),
            ('comes before a flag', 'f1.2001', 2001, 'c', False, {}, give),
            ('takes a label at the rule', 'f1.2001', 2001, '', True, {}, ''),
        ):
            with t.subTest(label):
                t.identity._keys = keys
                t.identity._joins = joins
                place = Mock(
                    spec=['in_film', 'top'], in_film=bool(top), top=top
                )
                folder = Mock(
                    spec=['path', 'place', 'untagged'],
                    place=place,
                    untagged=name,
                )
                film = Mock(
                    spec=[
                        'hand_name', 'has_year_word', 'library_name', 'year'
                    ],
                    year=year,
                )  # fmt: skip
                film.hand_name.return_value = ''
                film.library_name.return_value = name
                film.has_year_word.return_value = name == 'f.2049'

                ret = t.identity._name_question(folder, film)

                t.assertEqual(ret, expected)

        with t.subTest('renames by hand where tidy reads the year word'):
            entry.year = 2049
            t.identity._listed_paths = []
            t.identity._joins = False
            folder.path = 'movies/f.2049'
            folder.untagged = 'f.2049'
            film.year = 2049
            film.library_name.return_value = 'f.2049.2049'
            film.has_year_word.return_value = True

            ret = t.identity._name_question(folder, film)

            t.assertEqual(
                ret, f'{head}rename its folder by hand to f.2049.2049'
            )

    @patch(f'{SRC}.film_videos', autospec=True)
    @patch.object(
        identity.Identity, '_name_taken', autospec=True, return_value=False
    )
    def test__name_question_of_a_name_by_hand(
        t, _name_taken: Mock, film_videos: Mock
    ) -> None:
        t.identity._listed_paths = ['movies/a']
        t.identity._keys = {}
        entry = Mock(spec=identity.Entry, year=2001)
        t.identity._answer = identity._Answer([], entry, '')
        hand = 'f1.2001'
        part = '3d.tab.f1.2001'
        cut = 'f1.3d.2001'
        old = 'F1 (2001)'
        head = 'question: the library holds the film at another name: '
        merge = f'{head}merge its 2 folders by hand'
        rename = f'{head}rename its folder by hand to '
        flags = (
            'question: the library holds the film in a collection: give the '
            '--custom-collection of its path, and the --order where its name '
            'has one'
        )
        for label, untagged, hand_name, joined, top, name, expected in (
            ('names the flags', hand, hand, hand, 'c', part, flags),
            ('merges the library name', part, '', hand, '', part, merge),
            ('merges an old name', old, '', hand, '', cut, merge),
            ('merges beside a collection', cut, '', hand, 'c', cut, merge),
            (
                'renames to the library name',
                old,
                '',
                '',
                'c',
                part,
                rename + part,
            ),
        ):
            with t.subTest(label):
                t.identity._hand_name = joined
                t.identity._name_form = joined or name
                t.identity._joins = bool(joined) and not top
                folder = Mock(
                    spec=['path', 'place', 'untagged'],
                    path='movies/F1',
                    place=Mock(
                        spec=['in_film', 'top'], in_film=bool(top), top=top
                    ),
                    untagged=untagged,
                )
                film = Mock(
                    spec=[
                        'hand_name', 'has_year_word', 'library_name', 'year'
                    ],
                    year=2001,
                )  # fmt: skip
                film.hand_name.return_value = hand_name
                film.has_year_word.return_value = False
                film.library_name.return_value = name

                ret = t.identity._name_question(folder, film)

                t.assertEqual(ret, expected)
                film.hand_name.assert_called_once_with(
                    entry, film_videos.return_value
                )
        film_videos.assert_called_with('movies/F1', ['movies/a'])

    def test__joins(t) -> None:
        t.tree.folders = {'movies/f1': None}
        for label, path, joins in (
            ('finds the folder of the rule', 'movies/f1', True),
            ('finds no folder', 'movies/f2', False),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_joins', None)
                t.identity.film_folder = path

                ret = t.identity._joins

                t.assertIs(ret, joins)

    def test__name_taken(t) -> None:
        spec = ['path', 'untagged']
        folder = Mock(spec=spec, path='movies/c/1.0.F1.2001')
        folder.untagged = 'F1.2001'
        for label, untagged, taken in (
            ('finds the name beside the folder', 'f1.2001', True),
            ('finds the slug of a name', 'F1 (2001)', True),
            ('tells another name', 'f1', False),
        ):
            with t.subTest(label):
                other = Mock(spec=spec, path='movies/c/a', untagged=untagged)
                t.tree.sub_folders = {'movies/c': [folder, other]}

                ret = t.identity._name_taken(folder, 'f1.2001')

                t.assertIs(ret, taken)

    def test__count_questions(t) -> None:
        count = [
            [
                'question: the film folder holds 2 videos: --label <word>',
                'path=movies/f1.2001',
            ]
        ]
        for label, replaced, copies, expected in (
            ('asks the count of 2 copies', 'movies/f1.2001', 2, count),
            ('asks nothing of 1 copy', 'movies/f1.2001', 1, []),
            ('asks nothing without a replaced folder', '', 2, []),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_count_questions', None)
                t.identity._replaced_folder = replaced
                t.identity._copy_count = copies

                ret = t.identity._count_questions

                t.assertEqual(ret, expected)

    def test__folder_questions(t) -> None:
        t.identity._replaced_folder = 'movies/f1.2001'
        t.identity._inner_folders = ['a', 'extras/f2.2002']

        ret = t.identity._folder_questions

        t.assertEqual(
            ret,
            [
                [
                    (
                        'question: the film folder holds another folder: '
                        '--label <word>'
                    ),
                    'path=movies/f1.2001/a',
                ],
                [
                    (
                        'question: the film folder holds another folder: '
                        '--label <word>'
                    ),
                    'path=movies/f1.2001/extras/f2.2002',
                ],
            ],
        )

    @patch(f'{SRC}._top_folder', autospec=True)
    def test__inner_folders(t, top_folder: Mock) -> None:
        top_folder.side_effect = ['f2.2002', 'extras', 'a', 'f2.2002']
        t.identity._inner_paths = ['p1', 'p2', 'p3', 'p4']

        ret = t.identity._inner_folders

        t.assertEqual(ret, ['a', 'f2.2002'])
        t.assertEqual(
            top_folder.mock_calls,
            [call('p1'), call('p2'), call('p3'), call('p4')],
        )

    def test__inner_paths(t) -> None:
        t.tree.listed_files = {
            'movies/f1.2001': [],
            'movies/f1.2001/extras': [],
            'movies/f1.2001/a/b': [],
            'movies/f1.20010': [],
            'movies/f2.2002': [],
        }
        for label, replaced, expected in (
            ('gives the folders below the film folder', 'movies/f1.2001', ['extras', 'a/b']),
            ('gives no folder without a replaced folder', '', []),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.identity).pop('_inner_paths', None)
                t.identity._replaced_folder = replaced

                ret = t.identity._inner_paths

                t.assertEqual(ret, expected)

    @patch(f'{SRC}._known_type', autospec=True)
    def test__type_questions(t, known_type: Mock) -> None:
        known_type.side_effect = [True, False]
        t.identity._replaced_files = [
            'movies/f1.2001/f1.2001.mkv',
            'movies/f1.2001/f2.2002.iso',
        ]

        ret = t.identity._type_questions

        t.assertEqual(
            ret,
            [
                [
                    (
                        'question: the film folder holds a file of an '
                        'unknown type: --label <word>'
                    ),
                    'path=movies/f1.2001/f2.2002.iso',
                ]
            ],
        )
        t.assertEqual(
            known_type.mock_calls,
            [
                call('movies/f1.2001/f1.2001.mkv'),
                call('movies/f1.2001/f2.2002.iso'),
            ],
        )

    def test__replaced_files(t) -> None:
        root = Mock(spec=['path'], path='x.mkv')
        top = Mock(spec=['path'], path='movies/f1.2001/f1.2001.mkv')
        extra = Mock(spec=['path'], path='movies/f1.2001/extras/e.mkv')
        nested = Mock(spec=['path'], path='movies/f1.2001/extras/a/a.mkv')
        t.tree.listed_files = {
            '': [root],
            'movies/f1.2001': [top],
            'movies/f1.2001/extras': [extra],
            'movies/f1.2001/extras/a': [nested],
        }
        for label, replaced, expected in (
            ('gives the files of the film folder and of extras', 'movies/f1.2001', [top.path, extra.path]),
            ('gives no file without a replaced folder', '', []),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.identity).pop('_replaced_files', None)
                t.identity._replaced_folder = replaced

                ret = t.identity._replaced_files

                t.assertEqual(ret, expected)

    def test__replaced_folder(t) -> None:
        t.identity.film_folder = 'movies/f1.2001'
        for label, replace, free, expected in (
            ('gives the film folder of a taken path', True, False, 'movies/f1.2001'),
            ('gives no folder of a free path', True, True, ''),
            ('gives no folder without --replace', False, False, ''),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.identity).pop('_replaced_folder', None)
                t.identity._replace = replace
                t.identity._free = free

                ret = t.identity._replaced_folder

                t.assertEqual(ret, expected)

    def test__copy_count(t) -> None:
        t.identity._replaced_folder = 'movies/f1.2001'
        t.tree.folders = {
            'movies/f1.2001': Mock(spec=identity.Folder, copy_count=3)
        }

        ret = t.identity._copy_count

        t.assertEqual(ret, 3)

    def test__namesake_questions(t) -> None:
        below = Mock(spec=identity.Folder, path='shows/g/s00.m5')
        t.identity._namesakes = [(below, 'a namesake below a show')]
        for kind, expected in (
            (
                None,
                [
                    [
                        'question: a namesake below a show: --type film or --type series',
                        'path=shows/g/s00.m5',
                    ]
                ],
            ),
            ('film', []),
        ):
            with t.subTest(kind=kind):
                vars(t.identity).pop('_namesake_questions', None)
                t.identity._raw_kind = kind

                ret = t.identity._namesake_questions

                t.assertEqual(ret, expected)

    def test__namesakes(t) -> None:
        below = Mock(spec=identity.Folder, kind='unknown')
        show = Mock(spec=identity.Folder, kind='show')
        film = Mock(spec=identity.Folder, kind='film')
        t.identity._holdings = Mock(
            spec=identity.Holdings,
            candidates=[
                (below, 'below-show'),
                (show, 'other-side'),
                (film, 'other-year'),
                (film, 'other-side'),
            ],
        )

        ret = t.identity._namesakes

        t.assertEqual(
            ret,
            [
                (below, 'a namesake below a show'),
                (show, 'a show of this title'),
            ],
        )

    def test__answer_questions(t) -> None:
        for label, question, namesakes, expected in (
            ('returns the question of the answer', 'question: a', [], [['question: a']]),
            ('returns no question of a hit', '', [], []),
            ('leaves no entry to a namesake question', NO_ENTRY, [['question: n']], []),
            ('keeps another question beside a namesake', 'question: a', [['question: n']], [['question: a']]),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.identity).pop('_answer_questions', None)
                t.identity._answer = identity._Answer([], None, question)
                t.identity._namesake_questions = namesakes

                ret = t.identity._answer_questions

                t.assertEqual(ret, expected)

    @patch.object(
        identity.Identity,
        '_held_show_question',
        autospec=True,
        side_effect=lambda _, name: (
            [] if name == 's1' else [f'question: held {name}']
        ),
    )
    @patch.object(
        identity.Identity,
        '_unclear_question',
        autospec=True,
        side_effect=lambda _, name: f'question: unclear {name}',
    )
    def test__show_questions(
        t, unclear_question: Mock, held_show_question: Mock
    ) -> None:
        t.identity._name_form = 's1'
        t.identity._other_year_shows = []
        for label, folders, unclear, expected in (
            ('asks nothing for a folder that fits', {'s1': True}, [], []),
            ('asks nothing for another show', {'s1.2011': False}, [], []),
            (
                'asks about a folder of the show',
                {'s1.2001': True},
                [],
                [['question: held s1.2001']],
            ),
            (
                'asks for a rule by hand at the name of another show',
                {'S1': False},
                [],
                [
                    [
                        (
                            'question: another show holds the folder of this '
                            'name: write the rule by hand'
                        ),
                        'path=shows/S1',
                    ]
                ],
            ),
            (
                'asks only about a folder that is not clear',
                {'s1': None, 's1.2001': True},
                ['s1'],
                [['question: unclear s1', 'path=shows/s1']],
            ),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_show_questions', None)
                t.identity._show_folders = folders
                t.identity._unclear_shows = unclear
                t.identity._other_shows = [
                    name for name, holds in folders.items() if holds is False
                ]

                ret = t.identity._show_questions

                t.assertEqual(ret, expected)

        with t.subTest('asks about a show of another year'):
            vars(t.identity).pop('_show_questions', None)
            t.identity._show_folders = {'s1.2011': False}
            t.identity._other_shows = ['s1.2011']
            t.identity._unclear_shows = []
            t.identity._other_year_shows = ['s1.2011']
            entry = Mock(spec=identity.Entry, id=1001, year=2001)
            t.identity._answer = identity._Answer([], entry, '')

            ret = t.identity._show_questions

            t.assertEqual(
                ret,
                [
                    [
                        (
                            'question: the library holds a show of this title '
                            'and another year: lookup pin --kind tv --name '
                            's1.2011 --id 1001 for the same show (for another '
                            'show, its id), then --id 1001'
                        ),
                        'path=shows/s1.2011',
                    ]
                ],
            )

        with t.subTest('asks nothing without a name form'):
            vars(t.identity).pop('_show_questions', None)
            t.identity._name_form = ''
            t.identity._show_folders = {'s1.2001': True, 's1': None}
            t.identity._unclear_shows = ['s1']
            t.identity._other_shows = []

            ret = t.identity._show_questions

            t.assertEqual(ret, [])

    @patch(f'{SRC}.Identity._other_name_question', autospec=True)
    @patch(f'{SRC}.Identity._show_name_question', autospec=True)
    @patch(f'{SRC}.Identity._needs_merge', new_callable=PropertyMock)
    def test__held_show_question(
        t,
        _needs_merge: PropertyMock,
        show_name_question: Mock,
        other_name_question: Mock,
    ) -> None:
        t.identity._name_form = 's1'
        other_name_question.return_value = 'question: o'
        other = ['question: o', 'path=shows/s1.2001']
        for label, needs_merge, name, asked, expected in (
            ('a name by hand first', False, 's1.2001', ['q'], ['q']),
            ('it also at the name of the rule', False, 's1', ['q'], ['q']),
            ('another name than the rule', False, 's1.2001', [], other),
            ('nothing at the name of the rule', False, 's1', [], []),
            ('the merge first', True, 's1.2001', ['q'], other),
            ('nothing beside the merge', True, 's1', ['q'], []),
        ):
            with t.subTest(label):
                _needs_merge.return_value = needs_merge
                show_name_question.return_value = asked

                ret = t.identity._held_show_question(name)

                t.assertEqual(ret, expected)

        show_name_question.assert_called_with(t.identity, 's1')
        other_name_question.assert_called_with(t.identity, 's1.2001')

    @patch(f'{SRC}.film_videos', autospec=True, return_value=['v'])
    @patch(f'{SRC}.ShowFolder', autospec=True)
    def test__show_name_question(
        t, show_folder: Mock, film_videos: Mock
    ) -> None:
        entry = Mock(spec=identity.Entry)
        t.identity._answer = identity._Answer([], entry, '')
        t.identity._listed_paths = ['shows/a']
        t.identity._library_shows = ['s1', 's2']
        name_question = show_folder.return_value.name_question

        ret = t.identity._show_name_question('s1')

        t.assertIs(ret, name_question.return_value)
        show_folder.assert_called_once_with('s1', t.cache)
        name_question.assert_called_once_with(entry, ['s2'], ['v'])
        film_videos.assert_called_once_with('shows/s1', ['shows/a'])

    def test__needs_merge(t) -> None:
        for label, years, tells, expected in (
            ('1 folder', [2001], False, False),
            ('2 folders', [2001, None], False, True),
            ('2 folders that a year tells apart', [2001, 2011], True, False),
        ):
            with t.subTest(label):
                t.identity._own_years = years
                t.identity._year_tells = tells

                ret = t.identity._needs_merge

                t.assertIs(ret, expected)

    @patch(f'{SRC}.Identity._folder_hand_name', autospec=True)
    @patch(f'{SRC}.ShowFolder', autospec=True)
    def test__other_name_question(
        t, show_folder: Mock, folder_hand_name: Mock
    ) -> None:
        entry = Mock(spec=identity.Entry)
        t.identity._answer = identity._Answer([], entry, '')
        t.identity._library_shows = ['folder', 's2']
        folder_hand_name.return_value = ''
        for label, years, tells, year, library_name, way in (
            (
                'names tidy for a folder that tidy renames',
                [2001],
                False,
                2001,
                's1',
                'run tidy on it first',
            ),
            (
                'names a rename for a change of the letter case',
                [None],
                False,
                None,
                'FOLDER',
                'rename its folder by hand to FOLDER',
            ),
            (
                'names tidy before the year of the folder',
                [2001, 2011],
                True,
                2001,
                's1.2001',
                'run tidy on it first',
            ),
            (
                'names the merge of 2 folders',
                [2001, None],
                False,
                2001,
                's1',
                'merge its 2 folders by hand',
            ),
            (
                'names the year of a folder that keeps its name',
                [2001, 2011],
                True,
                2001,
                'folder',
                'give the arrival name the year of the folder',
            ),
            (
                'names no year for a folder without 1',
                [None],
                False,
                None,
                'folder',
                'leave the year out of the arrival name',
            ),
        ):
            with t.subTest(label):
                t.identity._own_years = years
                t.identity._year_tells = tells
                show_folder.return_value.year = year
                show_folder.return_value.library_name.return_value = (
                    library_name
                )

                ret = t.identity._other_name_question('folder')

                t.assertEqual(
                    ret,
                    'question: the library holds the show at another name: '
                    f'{way}',
                )

        with t.subTest('gives tidy the other folders'):
            show_folder.reset_mock()
            t.identity._own_years = [2001]

            ret = t.identity._other_name_question('folder')

            t.assertTrue(ret.startswith('question: '), ret)
            show_folder.assert_called_once_with('folder', t.cache)
            show_folder.return_value.library_name.assert_called_once_with(
                entry, ['s2']
            )

        with t.subTest('names the year of a folder with a name by hand'):
            folder_hand_name.return_value = 'folder'
            show_folder.return_value.library_name.return_value = 's1'

            ret = t.identity._other_name_question('folder')

            t.assertEqual(
                ret,
                'question: the library holds the show at another name: leave '
                'the year out of the arrival name',
            )
            folder_hand_name.assert_called_with(t.identity, 'folder')

    def test__year_tells(t) -> None:
        for label, show_year, years, tells in (
            ('tells 2 folders with a year each', None, [2001, 2011], True),
            (
                'does not tell a folder without a year',
                None,
                [2001, None],
                False,
            ),
            ('does not tell 2 folders of 1 year', None, [2001, 2001], False),
            ('does not tell with a known year', 2001, [2001, 2011], False),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_year_tells', None)
                entry = Mock(spec=identity.Entry, year=show_year)
                t.identity._answer = identity._Answer([], entry, '')
                t.identity._own_years = years

                ret = t.identity._year_tells

                t.assertIs(ret, tells)

    @patch(f'{SRC}.FolderName', autospec=True)
    def test__own_years(t, folder_name: Mock) -> None:
        folder_name.return_value.year = 2001
        t.identity._show_folders = {'own': True, 'other': False, 'plain': None}

        ret = t.identity._own_years

        t.assertEqual(ret, [2001])
        folder_name.assert_called_once_with('own')

    @patch(f'{SRC}.ShowFolder', autospec=True)
    @patch(f'{SRC}.FolderName', autospec=True)
    def test__unclear_question(
        t, folder_name: Mock, show_folder: Mock
    ) -> None:
        entry = Mock(spec=identity.Entry, id=1001, names={'s1'})
        t.identity._answer = identity._Answer([], entry, '')
        pin = (
            'question: the cache does not tell the show of a folder of this '
            'name: lookup pin --kind tv --name {} --id 1001 for this show '
            '(for another show, its id), then --id 1001'
        )
        year_word = 'question: the year word'
        whole = pin.format('s.1999')
        again = pin.format('s1 --replace')
        for label, words, pinned, question, expected in (
            ('asks for a pin of a title', 's1', False, '', pin.format('s1')),
            ('asks for a pin of the name', 's', False, '', whole),
            ('replaces a held pin', 's1', True, '', again),
            ('asks for the year word', 's1', False, year_word, year_word),
        ):
            with t.subTest(label):
                show_folder.reset_mock()
                t.cache.is_pinned.return_value = pinned
                show_folder.return_value.question = question
                folder_name.return_value.words = words

                ret = t.identity._unclear_question('S (1999)')

                t.assertEqual(ret, expected)
                show_folder.assert_called_once_with('S (1999)', t.cache)

        t.cache.is_pinned.assert_called_with('tv', 's1')

    @patch(f'{SRC}.FolderName', autospec=True)
    @patch(f'{SRC}.ShowFolder', autospec=True)
    def test__other_year_shows(
        t, show_folder: Mock, folder_name: Mock
    ) -> None:
        folder_name.return_value = Mock(spec=['year'], year=2011)
        entry = Mock(spec=identity.Entry)
        show_folder.side_effect = lambda name, _: Mock(
            spec=['has_unknown_year'],
            has_unknown_year=Mock(spec=[], return_value=name == 's1.2011'),
        )
        t.identity._other_shows = ['s1.2011', 's2']
        pin = [['pin', 'kind=tv']]
        for label, year, keys, records, expected in (
            ('names the folder', None, {}, [['title']], ['s1.2011']),
            ('tells another arrival year', 2001, {}, [], []),
            ('names it with an id', None, {'tmdb': 1001}, [], ['s1.2011']),
            ('names it with a pin', None, {}, pin, ['s1.2011']),
            ('names it at its year', 2011, {'tmdb': 1}, pin, ['s1.2011']),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_other_year_shows', None)
                t.identity._year = year
                t.identity._keys = keys
                t.identity._answer = identity._Answer(records, entry, '')

                ret = t.identity._other_year_shows

                t.assertEqual(ret, expected)

    def test__unclear_shows(t) -> None:
        t.identity._show_folders = {'own': True, 'other': False, 'plain': None}

        ret = t.identity._unclear_shows

        t.assertEqual(ret, ['plain'])

    @patch(f'{SRC}.ShowFolder', autospec=True)
    @patch(f'{SRC}.FilmFolder', autospec=True)
    def test__article_questions(
        t, film_folder: Mock, show_folder: Mock
    ) -> None:
        for held in (film_folder, show_folder):
            held.side_effect = lambda name, _: Mock(
                spec=['differs_by_article'],
                differs_by_article=Mock(spec=[], return_value=name == 'x1'),
            )
        entry = Mock(spec=identity.Entry, id=1001)
        t.identity._answer = identity._Answer([], entry, '')
        t.identity._side_folders = {'side/1.0.x1': 'x1', 'side/x2': 'x2'}
        head = (
            'question: only an article tells a folder from this title: '
            'lookup pin --kind'
        )
        tail = (
            '--name x1 --id 1001 for the same title (for another title, its '
            'id), then --id 1001'
        )
        film = [[f'{head} film {tail}', 'path=side/1.0.x1']]
        show = [[f'{head} tv {tail}', 'path=side/1.0.x1']]
        for label, kind, form, held, expected in (
            ('asks for a pin of a film', FILM, 'the.x1', {}, film),
            ('asks for a pin of a show', SERIES, 'the.x1', {}, show),
            ('skips another title', SERIES, 'the.x1', {'a': False}, show),
            ('asks nothing of a held title', FILM, 'x', {'a': True}, []),
            ('asks nothing beside an unclear folder', SERIES, 'x', {'a': None}, []),
            ('asks nothing without a name form', FILM, '', {}, []),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.identity).pop('_article_questions', None)
                t.identity._kind = kind
                t.identity._name_form = form
                t.identity._film_folders = held if kind == FILM else {}
                t.identity._title_folders = held if kind == SERIES else {}

                ret = t.identity._article_questions

                t.assertEqual(ret, expected)

        with t.subTest('reads no folder without a cache entry'):
            vars(t.identity).pop('_article_questions', None)
            vars(t.identity).pop('_film_folders', None)
            vars(t.identity).pop('_name_form', None)
            t.identity._kind = FILM
            t.identity._answer = identity._Answer([], None, '')

            ret = t.identity._article_questions

            t.assertEqual(ret, [])

    def test__side_folders(t) -> None:
        t.identity._library_shows = ['s1']
        t.tree.titles = [
            Mock(
                spec=['path', 'place', 'untagged'],
                path=f'{side}/1.0.f1',
                place=Mock(spec=['side'], side=side),
                untagged='f1',
            )
            for side in ('movies', 'shows')
        ]
        for label, kind, expected in (
            ('names the film folders', FILM, {'movies/1.0.f1': 'f1'}),
            ('names the show folders', SERIES, {'shows/s1': 's1'}),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_side_folders', None)
                t.identity._kind = kind

                ret = t.identity._side_folders

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.LibraryName', autospec=True)
    def test__has_rule_name(t, library_name: Mock) -> None:
        entry = Mock(spec=identity.Entry)
        t.identity._answer = identity._Answer([], entry, '')
        t.identity.film_folder = 'movies/c/1.f1'
        is_of_other = library_name.return_value.is_of_other
        film = Mock(spec=['other_film'])
        rule = 'movies/c/1.f1'
        for label, form, path, other, is_pinned, expected in (
            ('the name', 'f1', 'movies/f1', None, False, True),
            ('an order in the title', '1.f1', rule, film, False, True),
            ('a pin of the rest', '1.f1', rule, None, True, True),
            ('its own film', '1.f1', rule, None, False, False),
            ('another folder', '1.f1', 'movies/c/2.f1', film, True, False),
        ):
            with t.subTest(label):
                t.identity._name_form = form
                film.other_film.return_value = other
                is_of_other.return_value = is_pinned
                folder = Mock(
                    spec=['path', 'untagged'], path=path, untagged='F1'
                )

                ret = t.identity._has_rule_name(folder, film)

                t.assertIs(ret, expected)
        film.other_film.assert_called_with(entry)
        library_name.assert_called_with('F1', 'movie', t.cache)
        is_of_other.assert_called_with(entry)

    def test__pin_questions(t) -> None:
        t.identity._new_folder = 'new/f1.2001'
        entry = Mock(spec=identity.Entry)
        t.identity._answer = identity._Answer([], entry, '')
        t.identity._library_name = Mock(spec=['pin'])
        t.identity._library_name.pin.return_value = 'p'
        question = (
            'question: a pin gives this name to another title: p for the '
            'arriving title, then run identify again'
        )
        for label, is_other, expected in (
            ('asks for a pin', True, [[question, 'path=new/f1.2001']]),
            ('asks nothing without such a pin', False, []),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_pin_questions', None)
                t.identity._is_name_of_other = is_other

                ret = t.identity._pin_questions

                t.assertEqual(ret, expected)
        t.identity._library_name.pin.assert_called_once_with(entry)

    @patch(f'{SRC}.LibraryName', autospec=True)
    def test__library_name(t, library_name: Mock) -> None:
        t.identity._kind = FILM
        t.identity._name_form = 'f1.2001'

        ret = t.identity._library_name

        t.assertIs(ret, library_name.return_value)
        library_name.assert_called_once_with('f1.2001', 'movie', t.cache)

    def test__is_name_of_other(t) -> None:
        entry = Mock(spec=identity.Entry)
        t.identity._answer = identity._Answer([], entry, '')
        t.identity._library_name = Mock(spec=['is_of_other'])
        is_of_other = t.identity._library_name.is_of_other
        for label, folder, is_other, expected in (
            ('a pin to another title', 'movies/f1', True, True),
            ('no such pin', 'movies/f1', False, False),
            ('a held folder', '', True, False),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_is_name_of_other', None)
                t.identity._new_folder = folder
                is_of_other.return_value = is_other

                ret = t.identity._is_name_of_other

                t.assertIs(ret, expected)
        is_of_other.assert_called_with(entry)

    def test__new_folder(t) -> None:
        rule = Mock(spec=identity.Rule)
        t.identity._new_path = 'shows/s1'
        for label, given, film_folder, is_held, expected in (
            ('takes the film folder', rule, 'movies/f1', False, 'movies/f1'),
            ('takes the show folder', rule, '', False, 'shows/s1'),
            ('is empty at a held name', rule, 'movies/f1', True, ''),
            ('is empty without a rule', None, '', False, ''),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_new_folder', None)
                t.identity._rule = given
                t.identity.film_folder = film_folder
                t.identity._is_name_held = is_held

                ret = t.identity._new_folder

                t.assertEqual(ret, expected)

    def test__is_name_held(t) -> None:
        for label, form, name, expected in (
            ('finds a folder of the name', 'f1.2001', 'F1 (2001)', True),
            ('finds a folder of its pin', 'f1', 'f1.2001', True),
            ('passes a folder of another year', 'f1.2001', 'f1.2002', False),
            ('passes a folder without a year', 'f1.2001', 'f1', False),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_is_name_held', None)
                t.identity._name_form = form
                t.identity._side_folders = {'side/x': 'x', 'side/f1': name}

                ret = t.identity._is_name_held

                t.assertIs(ret, expected)

    def test__rule_questions(t) -> None:
        entry = Mock(spec=identity.Entry)
        for label, found, form, refusal, expected in (
            (
                'asks for a rule by hand',
                entry, '', '',
                [
                    [('question: no letter or digit in the cache title: write '
                    'the rule by hand')]
                ],
            ),
            (
                'asks to change a refused flag',
                entry, 'f1', "bad label: 'X'",
                [
                    [
                        'question: the catalog refuses the rule: change the flag',
                        "refusal=bad label: 'X'",
                    ]
                ],
            ),
            ('asks nothing of a rule', entry, 'f1', '', []),
            ('asks nothing without an entry', None, '', '', []),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.identity).pop('_rule_questions', None)
                t.identity._answer = identity._Answer([], found, '')
                t.identity._name_form = form
                t.identity._refusal = refusal

                ret = t.identity._rule_questions

                t.assertEqual(ret, expected)

    def test__label_questions(t) -> None:
        asked = [
            [
                (
                    'question: check refuses a new path with the word sample: '
                    'give another --label'
                )
            ]
        ]
        for label, keys, expected in (
            ('the word', {'label': 'sample'}, asked),
            ('the word beside others', {'label': 'ja.sample'}, asked),
            ('another label', {'label': 'samples'}, []),
            ('no label', {}, []),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_label_questions', None)
                t.identity._keys = keys

                ret = t.identity._label_questions

                t.assertEqual(ret, expected)

    def test__hand_question(t) -> None:
        entry = Mock(spec=identity.Entry, id=7)
        t.identity._show_title = Mock(spec=['question'])
        t.identity._show_title.question.return_value = ['question: s']
        show, none = ['question: s'], []
        for label, kind, found, misread, hand, expected in (
            ('a film', FILM, entry, 'question: m', '', ['question: m']),
            ('a film that Kodi reads whole', FILM, entry, '', '', none),
            ('a show', SERIES, entry, '', '', show),
            ('a show with a name by hand', SERIES, entry, '', 'hand', none),
            ('no cache entry', SERIES, None, '', '', none),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_hand_question', None)
                t.identity._kind = kind
                t.identity._answer = identity._Answer([], found, '')
                t.identity._misread_question = misread
                t.identity._show_hand_name = hand

                ret = t.identity._hand_question

                t.assertEqual(ret, expected)

        t.identity._show_title.question.assert_called_once_with(7)

    @patch(f'{SRC}.misread_question', autospec=True)
    def test__misread_question(t, misread_question: Mock) -> None:
        entry = Mock(spec=identity.Entry)
        t.identity._name_form = 'f1.3d.2001'
        asked = misread_question.return_value
        held = ['movies/F1']
        for label, kind, found, keys, misread, expected in (
            ('a film', FILM, entry, {}, [], asked),
            ('a film with a label', FILM, entry, LABEL, [], asked),
            ('a show', SERIES, entry, {}, [], ''),
            ('no cache entry', FILM, None, {}, [], ''),
            ('a held folder needs a name first', FILM, entry, {}, held, ''),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_misread_question', None)
                t.identity._answer = identity._Answer([], found, '')
                t.identity._kind = kind
                t.identity._keys = keys
                t.identity._misread_folders = misread

                ret = t.identity._misread_question

                t.assertIs(ret, expected)
        t.assertEqual(
            misread_question.mock_calls,
            [call(entry, 'f1.3d.2001', ''), call(entry, 'f1.3d.2001', 'x')],
        )

    def test__path_questions(t) -> None:
        path = 'movies/f1/f1.mkv'
        taken = [
            ['question: the new path is taken: --label <word>', f'path={path}']
        ]
        for label, kind, long_names, new_path, free, held, expected in (
            (
                'asks for a rule by hand of a long name',
                FILM, ['x' * 256], path, True, [],
                [
                    [('question: a name of the new path passes 255 bytes: '
                    'write the rule by hand')]
                ],
            ),
            ('asks for a label of a taken path', FILM, [], path, False, [], taken),
            ('leaves a taken path to the held question', FILM, [], path, False, [['question: h']], []),
            ('asks nothing of a held show', SERIES, [], 'shows/g.2001', False, [], []),
            ('asks nothing of a free path', FILM, [], path, True, [], []),
            ('asks nothing without a new path', FILM, [], '', False, [], []),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.identity).pop('_path_questions', None)
                t.identity._kind = kind
                t.identity._long_names = long_names
                t.identity.new_path = new_path
                t.identity._free = free
                t.identity._held_questions = held

                ret = t.identity._path_questions

                t.assertEqual(ret, expected)

        with t.subTest('asks nothing of a taken path with --replace'):
            vars(t.identity).pop('_path_questions', None)
            t.identity._kind = FILM
            t.identity._long_names = []
            t.identity.new_path = path
            t.identity._free = False
            t.identity._held_questions = []
            t.identity._replace = True

            ret = t.identity._path_questions

            t.assertEqual(ret, [])

    @patch(f'{SRC}.long_names', autospec=True)
    def test__long_names(t, long_names: Mock) -> None:
        t.identity.new_path = 'movies/f1/f1.mkv'

        ret = t.identity._long_names

        t.assertIs(ret, long_names.return_value)
        long_names.assert_called_once_with('movies/f1/f1.mkv')

    def test__fit_questions(t) -> None:
        for label, fits, expected in (
            (
                'asks to rename the arrival',
                ['movies/f1/', 'movies/f1/f1.mkv'],
                [
                    [
                        (
                            'question: the match fits a path outside the '
                            'arrival: rename the arrival folder'
                        ),
                        'fits=2',
                        'path=movies/f1/',
                    ]
                ],
            ),
            ('asks nothing without a fit', [], []),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_fit_questions', None)
                t.identity._fits = fits

                ret = t.identity._fit_questions

                t.assertEqual(ret, expected)

    def test__fits(t) -> None:
        t.identity._pattern = re.compile('(?:^|/)f1\\.2001/')
        for label, paths, expected in (
            ('fits a folder of the library', ['movies/f1.2001/', 'movies/h.1999/'], ['movies/f1.2001/']),
            ('fits a file of the library', ['movies/c/f1.2001/x.mkv'], ['movies/c/f1.2001/x.mkv']),
            ('fits another arrival', ['/d/in/f1.2001/'], ['/d/in/f1.2001/']),
            (
                'fits a folder above another arrival',
                ['/d/f1.2001/in/f2/'],
                ['/d/f1.2001/in/f2/'],
            ),
            (
                'fits a folder inside another arrival',
                ['/d/in/f2/f1.2001/a.srt'],
                ['/d/in/f2/f1.2001/a.srt'],
            ),
            ('fits no other name', ['movies/xf1.2001/', 'movies/f1.20011/'], []),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.identity).pop('_fits', None)
                t.identity._outside_paths = paths

                ret = t.identity._fits

                t.assertEqual(ret, expected)

    def test__pattern(t) -> None:
        t.identity._match = '(?:^|/)F1/'

        ret = t.identity._pattern

        t.assertEqual(ret, re.compile('(?:^|/)F1/'))

    def test__outside_paths(t) -> None:
        t.identity._listed_paths = [
            'movies/f1.2001/',
            'movies/f1.2001/f1.2001.mkv',
            'in/F1/',
            'in/F1/F1.mkv',
            'in/F1/gone.srt',
            'in/F10/F10.mkv',
        ]
        peer = Mock(spec=identity.Identity)
        peer.paths = ['in/F1/F2/', 'in/F1/F2/a.srt']
        t.identity._peers = [peer]
        t.identity._own_paths = {'in/F1/', 'in/F1/F1.mkv'}

        ret = t.identity._outside_paths

        t.assertEqual(
            ret,
            [
                'movies/f1.2001/',
                'movies/f1.2001/f1.2001.mkv',
                'in/F1/gone.srt',
                'in/F10/F10.mkv',
                'in/F1/F2/',
                'in/F1/F2/a.srt',
            ],
        )

    def test__listed_paths(t) -> None:
        t.tree.folders = {'movies/f1.2001': sentinel.folder}
        listed = Mock(spec=['path'], path='movies/f1.2001/f1.2001.mkv')
        t.tree.listed_files = {'movies/f1.2001': [listed]}

        ret = t.identity._listed_paths

        t.assertEqual(ret, ['movies/f1.2001/', 'movies/f1.2001/f1.2001.mkv'])

    def test__own_paths(t) -> None:
        t.identity._own_files = ['in/F1/F1.mkv', 'in/F1/Subs/a.srt']

        ret = t.identity._own_paths

        t.assertEqual(
            ret,
            {
                'in/F1/F1.mkv',
                'in/F1/Subs/a.srt',
                'in/',
                'in/F1/',
                'in/F1/Subs/',
            },
        )

    def test__own_files(t) -> None:
        t.tree.listed_files = {
            'in/F1': [
                identity.ListedFile('in/F1/F1.mkv', 1),
                identity.ListedFile('in/F1/gone.srt', 1),
                identity.ListedFile('in/F1/F2.mkv', 2),
            ]
        }
        t.identity._walked = {
            identity.ListedFile('in/F1/F1.mkv', 1),
            identity.ListedFile('in/F1/F2.mkv', 3),
        }

        ret = t.identity._own_files

        t.assertEqual(ret, ['in/F1/F1.mkv'])

    def test__walked(t) -> None:
        t.identity._walk = identity._Walk(
            ['F1.mkv', 'Subs/a.srt'], [], '', (2, 1)
        )
        t.identity.place = 'in/F1'

        ret = t.identity._walked

        t.assertEqual(
            ret,
            {
                identity.ListedFile('in/F1/F1.mkv', 2),
                identity.ListedFile('in/F1/Subs/a.srt', 1),
            },
        )

    def test__peers(t) -> None:
        peer = Mock(spec=identity.Identity)
        t.identity._call = [peer, t.identity]

        ret = t.identity._peers

        t.assertEqual(ret, [peer])

    def test_paths(t) -> None:
        t.identity._walk = identity._Walk(['F1.mkv', 'Subs/a.srt'], [], '')
        for label, place, expected in (
            ('returns the paths below the root', 'in/F1', ['in/F1/', 'in/F1/F1.mkv', 'in/F1/Subs/a.srt']),
            ('returns no path outside the root', '', []),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.identity).pop('paths', None)
                t.identity.place = place

                ret = t.identity.paths

                t.assertEqual(ret, expected)

    def test__clash_questions(t) -> None:
        path = 'movies/f1/f1.mkv'
        for label, new_path, peer_paths, expected in (
            (
                'asks for a label of a shared path',
                path,
                ['', path],
                [
                    [
                        'question: another arrival gets the path: identify 1 folder with --label <word>',
                        'path=movies/f1/f1.mkv',
                    ]
                ],
            ),
            ('asks nothing of a path of its own', path, ['movies/f2'], []),
            ('asks nothing without a new path', '', [''], []),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_clash_questions', None)
                t.identity.new_path = new_path
                t.identity._peer_paths = peer_paths

                ret = t.identity._clash_questions

                t.assertEqual(ret, expected)

    def test__peer_paths(t) -> None:
        peer = Mock(spec=['new_path'], new_path='movies/f1/f1.mkv')
        t.identity._peers = [peer]

        ret = t.identity._peer_paths

        t.assertEqual(ret, ['movies/f1/f1.mkv'])

    def test_questions(t) -> None:
        t.identity._parts = ([['folder']], [['question: q']])

        ret = t.identity.questions

        t.assertEqual(ret, [['question: q']])

    def test_table(t) -> None:
        t.identity._table = 'show\n'
        question = [['question: q']]
        for label, questions, tables, expected in (
            ('returns the show rule of 0 videos', [], [], 'show\n'),
            ('returns 1 video rule first', [], ['a\n'], 'a\n\nshow\n'),
            (
                'returns 2 video rules first',
                [],
                ['a\n', 'b\n'],
                'a\n\nb\n\nshow\n',
            ),
            ('returns no table with a question', question, ['a\n'], ''),
        ):
            with t.subTest(label):
                vars(t.identity).pop('table', None)
                t.identity.questions = questions
                t.identity._episode_tables = tables

                ret = t.identity.table

                t.assertEqual(ret, expected)

    @patch.object(identity.Identity, '_episode_keys', autospec=True)
    @patch(f'{SRC}.rule_table', autospec=True, side_effect=['a', 'b'])
    def test__episode_tables(t, rule_table: Mock, _episode_keys: Mock) -> None:
        t.identity._episode_videos = ['a.mkv', 'b.mkv']
        _episode_keys.side_effect = ['keys a', 'keys b']

        ret = t.identity._episode_tables

        t.assertEqual(ret, ['a', 'b'])
        t.assertEqual(
            rule_table.mock_calls,
            [call('a.mkv', 'keys a', ''), call('b.mkv', 'keys b', '')],
        )
        t.assertEqual(
            _episode_keys.mock_calls,
            [call(t.identity, 'a.mkv'), call(t.identity, 'b.mkv')],
        )

    @patch.object(identity.Identity, '_label', autospec=True)
    @patch.object(identity.Identity, '_video_title', autospec=True)
    def test__episode_keys(t, _video_title: Mock, _label: Mock) -> None:
        rules = Mock(spec=identity.EpisodeRules)
        t.identity._episode_rules = rules
        title = _video_title.return_value

        ret = t.identity._episode_keys('a.mkv')

        t.assertEqual(ret, rules.keys.return_value)
        _video_title.assert_called_once_with(t.identity, 'a.mkv')
        _label.assert_called_once_with(t.identity, 'a.mkv', title)
        rules.keys.assert_called_once_with('a.mkv', title, _label.return_value)

    def test__label(t) -> None:
        rules = Mock(spec=identity.EpisodeRules)
        t.identity._episode_rules = rules
        for name, flag, is_3d, label, expected in (
            ('no label', '', False, '', ''),
            ('the label of the name', '', False, '3d.tab', '3d.tab'),
            ('the flag', 'x', False, '', 'x'),
            ('both labels', 'x', False, '3d.tab', 'x.3d.tab'),
            ('a name that holds both', 'x', False, 'x.3d.tab', 'x.3d.tab'),
            ('a 3D flag', '3d.sbs', True, '3d.tab', '3d.sbs'),
        ):
            with t.subTest(name):
                t.identity._label_flag = flag
                t.identity._has_3d_flag = is_3d
                rules.label.return_value = label

                ret = t.identity._label('a.mkv', 'A')

                t.assertEqual(ret, expected)
                rules.label.assert_called_with('a.mkv', 'A')

    def test__has_3d_flag(t) -> None:
        for flag, expected in (
            ('', False),
            ('x3d', False),
            ('x.3d.tab', True),
        ):
            with t.subTest(flag):
                vars(t.identity).pop('_has_3d_flag', None)
                t.identity._label_flag = flag

                ret = t.identity._has_3d_flag

                t.assertIs(ret, expected)

    def test__label_flag(t) -> None:
        for name, keys, expected in (
            ('no flag', {}, ''),
            ('a flag', {'label': 'x'}, 'x'),
        ):
            with t.subTest(name):
                vars(t.identity).pop('_label_flag', None)
                t.identity._keys = keys

                ret = t.identity._label_flag

                t.assertEqual(ret, expected)

    @patch.object(identity.Identity, '_placement', autospec=True)
    @patch.object(identity.Identity, '_is_refused', autospec=True)
    def test__video_title(t, _is_refused: Mock, _placement: Mock) -> None:
        rules = Mock(spec=identity.EpisodeRules)
        t.identity._episode_rules = rules
        for label, title, has_code, refused, expected in (
            ('a title', 'A', False, False, 'A'),
            ('an empty title', '', False, False, ''),
            ('a title that plan refuses', 'A', False, True, None),
            ('an episode that the cache lacks', None, False, False, None),
            ('a second episode code in the name', 'A', True, False, None),
        ):
            with t.subTest(label):
                rules.title.return_value = title
                _placement.return_value = Mock(
                    spec=['title_holds_code'], title_holds_code=has_code
                )
                _is_refused.return_value = refused

                ret = t.identity._video_title('a.mkv')

                t.assertEqual(ret, expected)
        rules.title.assert_called_with('a.mkv')
        _placement.assert_called_with(t.identity, 'a.mkv')
        _is_refused.assert_called_with(t.identity, 'a.mkv', 'A')

    @patch(f'{SRC}.slug', autospec=True, return_value='a')
    @patch(f'{SRC}.holds_sample', autospec=True)
    def test__is_refused(t, holds_sample: Mock, slug: Mock) -> None:
        rules = Mock(spec=identity.EpisodeRules)
        t.identity._episode_rules = rules
        for label, flag, case, title_case, is_part, is_sample, expected in (
            ('a title that fits', False, '', 'c', False, False, False),
            ('a refused 3D label', False, 'c', '', False, False, True),
            ('a sub-episode', False, '', '', True, False, True),
            ('a title with the word sample', False, '', '', False, True, True),
            ('a 3D flag', True, 'c', '', False, False, False),
            ('a 3D flag and its title', True, '', 'c', False, False, True),
        ):
            with t.subTest(label):
                t.identity._has_3d_flag = flag
                rules.label_case.return_value = case
                rules.title_case.return_value = title_case
                rules.is_sub_episode.return_value = is_part
                holds_sample.return_value = is_sample

                ret = t.identity._is_refused('a.mkv', 'A')

                t.assertIs(ret, expected)
        rules.label_case.assert_called_with('a.mkv', 'A')
        rules.is_sub_episode.assert_called_with('a.mkv', 'A')
        slug.assert_called_with('A')
        holds_sample.assert_called_with('a')
        rules.title_case.assert_called_with('A')

    @patch(f'{SRC}.key_lines', autospec=True)
    @patch(f'{SRC}.EpisodeRules', autospec=True)
    def test__episode_rules(t, EpisodeRules: Mock, key_lines: Mock) -> None:
        t.identity._answer = Mock(spec=['entry'])
        t.identity._rule = Mock(spec=['show'], show='show.x')
        t.identity._title_keys = {'show': 'show.x'}
        t.identity._episode_videos = ['a.mkv']
        rules = EpisodeRules.return_value

        ret = t.identity._episode_rules

        t.assertEqual(ret, rules)
        EpisodeRules.assert_called_once_with(
            t.identity._answer.entry,
            show='show.x',
            show_keys=key_lines.return_value,
            videos=['a.mkv'],
            placement=t.identity._placement,
            codes=t.identity._codes,
            new_title=ANY,
        )
        key_lines.assert_called_once_with({'show': 'show.x'})

        # The title of the new name is a call of the object itself.
        title = EpisodeRules.call_args.kwargs['new_title']('a.mkv')

        t.assertEqual(title, rules.title.return_value)
        rules.title.assert_called_once_with('a.mkv')

    @patch.object(identity.Identity, '_codes', autospec=True)
    @patch.object(identity.Identity, '_has_sample_name', autospec=True)
    @patch(f'{SRC}.film_videos', autospec=True)
    def test__episode_videos(
        t, film_videos: Mock, _has_sample_name: Mock, _codes: Mock
    ) -> None:
        t.identity.place = 'in/a'
        t.identity.paths = ['in/a/', 'in/a/v.mkv']
        film_videos.return_value = ['v.mkv', 'sample.mkv', 'no.code.mkv']
        _has_sample_name.side_effect = lambda _, path: path == 'sample.mkv'
        _codes.side_effect = lambda _, path: {'no.code.mkv': []}.get(
            path, [(1, 1)]
        )
        for label, kind, expected in (
            ('a show', SERIES, ['v.mkv']),
            ('a film', FILM, []),
        ):
            with t.subTest(label):
                vars(t.identity).pop('_episode_videos', None)
                t.identity._kind = kind

                ret = t.identity._episode_videos

                t.assertEqual(ret, expected)
        film_videos.assert_called_once_with('in/a', ['in/a/', 'in/a/v.mkv'])

    @patch.object(identity.Identity, '_placement', autospec=True)
    def test__codes(t, _placement: Mock) -> None:
        _placement.return_value = Mock(spec=['old_codes'], old_codes=[(1, 1)])

        ret = t.identity._codes('a.mkv')

        t.assertEqual(ret, [(1, 1)])
        _placement.assert_called_once_with(t.identity, 'a.mkv')

    @patch.object(identity.Identity, '_placement', autospec=True)
    @patch(f'{SRC}.holds_sample', autospec=True)
    @patch(f'{SRC}.untitled', autospec=True)
    def test__has_sample_name(
        t, untitled: Mock, holds_sample: Mock, _placement: Mock
    ) -> None:
        holds_sample.side_effect = 'a.sample'.__eq__
        for label, words, title, expected in (
            ('the word in the file name', 'a.sample', 'b', True),
            ('the word in the title', 'b', 'a.sample', True),
            ('no such word', 'b', 'b', False),
        ):
            with t.subTest(label):
                untitled.reset_mock()
                untitled.return_value = words
                _placement.return_value = Mock(spec=['title'], title=title)

                ret = t.identity._has_sample_name('a.mkv')

                t.assertIs(ret, expected)
                untitled.assert_called_once_with('a.mkv', ())
        _placement.assert_called_with(t.identity, 'a.mkv')

    @patch(f'{SRC}.Placement', autospec=True)
    def test__placement(t, Placement: Mock) -> None:
        t.identity._rule = sentinel.rule

        ret = t.identity._placement('a.mkv')

        t.assertEqual(ret, Placement.return_value)
        Placement.assert_called_once_with('a.mkv', sentinel.rule)

    def test_title_note(t) -> None:
        note = [
            (
                'note: a video keeps the words of its old name, because the cache '
                'lacks the title of its episode, or plan or check refuses that '
                'title or its 3D label: write '
                'the key title in its rule by hand, and the key label for '
                'a 3D video'
            ),
            'videos=2',
            'path=a.mkv',
        ]
        for label, table, videos, expected in (
            ('2 videos', '[[rule]]', ['a.mkv', 'b.mkv'], note),
            ('no video', '[[rule]]', [], []),
            ('an open question', '', ['a.mkv'], []),
        ):
            with t.subTest(label):
                vars(t.identity).pop('title_note', None)
                t.identity.table = table
                t.identity._untitled_videos = videos

                ret = t.identity.title_note

                t.assertEqual(ret, expected)

    @patch.object(identity.Identity, '_video_title', autospec=True)
    def test__untitled_videos(t, _video_title: Mock) -> None:
        t.identity._episode_videos = ['a.mkv', 'b.mkv', 'c.mkv']
        _video_title.side_effect = ['A', None, '']

        ret = t.identity._untitled_videos

        t.assertEqual(ret, ['b.mkv'])

    def test_long_note(t) -> None:
        note = [
            (
                'note: the new name of a video passes 255 bytes, which check '
                'refuses: write a shorter key title in its rule by hand'
            ),
            'videos=2',
            'path=a.mkv',
        ]
        for label, table, videos, expected in (
            ('2 videos', '[[rule]]', ['a.mkv', 'b.mkv'], note),
            ('no video', '[[rule]]', [], []),
            ('an open question', '', ['a.mkv'], []),
        ):
            with t.subTest(label):
                vars(t.identity).pop('long_note', None)
                t.identity.table = table
                t.identity._long_videos = videos

                ret = t.identity.long_note

                t.assertEqual(ret, expected)

    @patch.object(identity.Identity, '_video_path', autospec=True)
    def test__long_videos(t, _video_path: Mock) -> None:
        t.identity._episode_videos = ['a.mkv', 'b.mkv']
        _video_path.side_effect = ['a' * 255, 'b' * 256]

        ret = t.identity._long_videos

        t.assertEqual(ret, ['b.mkv'])

    @patch(f'{SRC}.Placement', autospec=True)
    @patch.object(identity.Identity, '_label', autospec=True)
    @patch.object(identity.Identity, '_video_title', autospec=True)
    def test__video_path(
        t, _video_title: Mock, _label: Mock, Placement: Mock
    ) -> None:
        t.identity._rule = Mock(spec=['_replace'])
        t.identity._show = Mock(spec=identity.Show)
        title, label = _video_title.return_value, _label.return_value
        rule = Mock(spec=['label'])
        t.identity._rule._replace.return_value = rule

        ret = t.identity._video_path('a.mkv')

        t.assertEqual(ret, t.identity._show.path.return_value)
        _video_title.assert_called_once_with(t.identity, 'a.mkv')
        _label.assert_called_once_with(t.identity, 'a.mkv', title)
        t.identity._rule._replace.assert_called_once_with(
            title=title, label=label
        )
        Placement.assert_called_once_with('a.mkv', rule)
        t.identity._show.path.assert_called_once_with(
            Placement.return_value, rule.label, ''
        )

    @patch(f'{SRC}.Media', autospec=True)
    @patch(f'{SRC}.Show', autospec=True)
    def test__show(t, Show: Mock, Media: Mock) -> None:
        t.identity._rule = Mock(spec=['show'], show='show.x')
        copies = [
            Mock(spec=['placement'], placement=sentinel.a),
            Mock(spec=['placement'], placement=sentinel.b),
        ]
        t.identity._staged_copies = copies

        ret = t.identity._show

        t.assertEqual(ret, Show.return_value)
        Show.assert_called_once_with(
            'show.x', [sentinel.a, sentinel.b], Media.return_value
        )
        Media.assert_called_once_with(copies)

    @patch.object(identity.Identity, '_staged_copy', autospec=True)
    def test__staged_copies(t, _staged_copy: Mock) -> None:
        t.identity._episode_videos = ['a.mkv', 'b.mkv']
        _staged_copy.side_effect = lambda _, path: f'copy of {path}'

        ret = t.identity._staged_copies

        t.assertEqual(ret, ['copy of a.mkv', 'copy of b.mkv'])

    @patch(f'{SRC}.episode_folder', autospec=True)
    @patch.object(identity.Identity, '_placement', autospec=True)
    def test__staged_copy(t, _placement: Mock, episode_folder: Mock) -> None:
        t.identity._rule = Mock(spec=['show'], show='show.x')
        placement = Mock(spec=['regular_seasons'], regular_seasons=2)
        _placement.return_value = placement

        ret = t.identity._staged_copy('a.mkv')

        t.assertEqual(
            ret,
            identity.StagedCopy(
                source='a.mkv',
                show='show.x',
                folder=episode_folder.return_value,
                label='',
                labelled=False,
                placement=placement,
            ),
        )
        _placement.assert_called_once_with(t.identity, 'a.mkv')
        episode_folder.assert_called_once_with('show.x', placement, 2)

    @patch(f'{SRC}.Identity._drops_undated_words', new_callable=PropertyMock)
    def test_cut_note(t, _drops_undated_words: PropertyMock) -> None:
        t.identity._names = ['F1 Pal']
        t.identity._answer = Mock(
            spec=['entry'],
            entry=Mock(spec=['title', 'year'], title='F1', year=2001),
        )
        text = (
            'note: the arrival name f1.pal holds more words than the title of '
            "the film 'F1' of 2001, which identify takes for it: for another "
            'film, look up that film and hand over the answer with '
            "'lookup take', then pin the whole name with 'lookup pin --kind "
            "film --name f1.pal --id <id>', then run identify again"
        )
        for label, table, drops, expected in (
            ('a film of the cut title', '[[rule]]', True, text),
            ('a film of the whole title', '[[rule]]', False, ''),
            ('an open question', '', True, ''),
        ):
            with t.subTest(label):
                vars(t.identity).pop('cut_note', None)
                t.identity.table = table
                _drops_undated_words.return_value = drops

                ret = t.identity.cut_note

                t.assertEqual(ret, expected)

    def test__drops_undated_words(t) -> None:
        miss, hit = (
            identity._Answer([], None, question) for question in (NO_ENTRY, '')
        )
        film, series = (identity.KINDS[kind] for kind in ('film', 'series'))
        for label, kind, year, keys, kept, whole, expected in (
            ('a cut word', film, None, {}, 'F1', miss, True),
            ('a series', series, None, {}, 'F1', miss, False),
            ('a year', film, 2001, {}, 'F1', miss, False),
            ('an id', film, None, {'tmdb': 1}, 'F1', miss, False),
            ('no cut word', film, None, {}, 'F1 Pal', miss, False),
            ('a film of the whole title', film, None, {}, 'F1', hit, False),
        ):
            with t.subTest(label):
                t.identity._names = ['F1 Pal']
                t.identity._kept_names = [kept]
                t.identity._kind = kind
                t.identity._year = year
                t.identity._keys = keys
                t.identity._whole_answer = whole

                ret = t.identity._drops_undated_words

                t.assertIs(ret, expected)

    @patch(f'{SRC}.hand_note', autospec=True)
    def test_hand_note(t, hand_note: Mock) -> None:
        t.identity._answer = Mock(spec=['entry'])
        t.identity._answer.entry = Mock(spec=['title'], title='Show X')
        note = hand_note.return_value
        for label, table, kind, name, expected in (
            ('a name by hand', '[[rule]]', SERIES, 'show.y', note),
            ('the library name', '[[rule]]', SERIES, '', ''),
            ('a film', '[[rule]]', FILM, 'show.y', ''),
            ('an open question', '', SERIES, 'show.y', ''),
        ):
            with t.subTest(label):
                t.identity.table = table
                t.identity._kind = kind
                t.identity._show_hand_name = name

                ret = t.identity.hand_note

                t.assertEqual(ret, expected)

        hand_note.assert_called_once_with('show.y', 'Show X')

    @patch(f'{SRC}.symbol_note', autospec=True)
    def test_symbol_note(t, symbol_note: Mock) -> None:
        t.identity._answer = Mock(spec=['entry'])
        t.identity._answer.entry = Mock(spec=['title'], title='<title>')
        with t.subTest('is empty with a question'):
            t.identity.table = ''

            ret = t.identity.symbol_note

            t.assertEqual(ret, '')

        for label, kind, key in (
            ('gives the note of a film', FILM, 'movie of the rule'),
            ('gives the note of a show', SERIES, 'show of the rule'),
        ):
            with t.subTest(label):
                vars(t.identity).pop('symbol_note', None)
                symbol_note.reset_mock()
                t.identity.table = '[[rule]]\n'
                t.identity._kind = kind

                ret = t.identity.symbol_note

                t.assertEqual(ret, symbol_note.return_value)
                symbol_note.assert_called_once_with('<title>', key)

    def test_replaced(t) -> None:
        t.identity._replaced_folder = 'movies/f1.2001'
        for label, questions, expected in (
            ('gives the folder without a question', [], 'movies/f1.2001'),
            ('gives no folder with a question', [['question: q']], ''),
        ):
            with t.subTest(label):
                vars(t.identity).pop('replaced', None)
                t.identity.questions = questions

                ret = t.identity.replaced

                t.assertEqual(ret, expected)


class IdentitiesTests(TestCase):
    """Unit tests for video_library.identity.identities."""

    @patch(f'{SRC}.known_root', autospec=True)
    @patch(f'{SRC}.Identity', autospec=True)
    @patch(f'{SRC}.LibraryTree', autospec=True)
    def test_identities(
        t, library_tree: Mock, identity_class: Mock, known_root: Mock
    ) -> None:
        save_file = Mock(spec=identity.SaveFile)
        save_file.name = 'lib.json'
        save_file.root = '/d'
        folders = [Path('in/a'), Path('in/b')]

        ret = identity.identities(
            save_file,
            folders,
            sentinel.cache,
            {'label': 'x'},
            'film',
            sentinel.root,
            replace=True,
        )

        t.assertEqual(ret, [identity_class.return_value] * 2)
        library_tree.assert_called_once_with(save_file)
        known_root.assert_called_once_with('/d', sentinel.root)
        t.assertEqual(
            identity_class.mock_calls,
            [
                call(
                    folder,
                    library_tree.return_value,
                    'lib.json',
                    sentinel.cache,
                    {'label': 'x'},
                    'film',
                    ret,
                    known_root.return_value,
                    replace=True,
                )
                for folder in folders
            ],
        )
        t.assertIs(identity_class.call_args.args[6], ret)

    def test_replace_is_keyword_only(t) -> None:
        parameter = signature(identity.identities).parameters['replace']

        t.assertIs(parameter.kind, Parameter.KEYWORD_ONLY)


class KnownRootTests(TestCase):
    """Unit tests for video_library.identity.known_root."""

    def test_known_root(t) -> None:
        for label, saved, given, expected in (
            ('returns the root of the save file', '/d', None, Path('/d')),
            ('returns --root without a root of the save file', None, Path('/d'), Path('/d')),
            ('makes --root absolute', None, Path('d'), Path.cwd() / 'd'),
            ('returns --root equal to the root of the save file', '/d', Path('/d/'), Path('/d')),
            ('drops a .. part of the root of the save file', '/d/x/../e', None, Path('/d/e')),
            ('drops a .. part of --root', None, Path('/d/x/..'), Path('/d')),
        ):  # fmt: skip
            with t.subTest(label):
                ret = identity.known_root(saved, given)

                t.assertEqual(ret, expected)

        # A raise binds no return value, so the raises take a loop of their
        # own.
        for label, saved, given, expected in (
            ('raises without a root', None, None, 'no root in the save file; give --root <folder>'),
            ('raises at 2 roots that differ', '/d', Path('/e'), '--root is not the root of the save file; leave out --root'),
            ('raises at a relative root of the save file', 'lib', None, 'the root of the save file is not absolute; run inspect scan'),
            ('raises at an empty root of the save file', '', Path('/d'), 'the root of the save file is not absolute; run inspect scan'),
        ):  # fmt: skip
            with t.subTest(label):
                with t.assertRaises(ValueError) as caught:
                    identity.known_root(saved, given)

                t.assertEqual(str(caught.exception), expected)


class FieldsTests(TestCase):
    """Unit tests for video_library.identity._fields."""

    def test__fields(t) -> None:
        ret = identity._fields(['film\tid=1', 'miss: m'])

        t.assertEqual(ret, [['film', 'id=1'], ['miss: m']])


class MissQuestionTests(TestCase):
    """Unit tests for video_library.identity._miss_question."""

    def test__miss_question(t) -> None:
        for label, lines, expected in (
            ('asks for an entry', ["miss: movie 'f1'"], NO_ENTRY),
            (
                'asks for an id',
                ['candidate\tid=1', 'candidate\tid=2', 'candidate\tid=3'],
                'question: 3 cache entries: --id <id>',
            ),
        ):
            with t.subTest(label):
                ret = identity._miss_question(lines)

                t.assertEqual(ret, expected)


class StemTests(TestCase):
    """Unit tests for video_library.identity._stem."""

    def test__stem(t) -> None:
        for label, path, expected in (
            ('drops the extension of a video', 'movies/f1/f1.2001.avi', 'movies/f1/f1.2001'),
            ('keeps the path of a folder', 'shows/k.2004', 'shows/k.2004'),
            ('keeps the path of another file', 'movies/f1/f1.2001.nfo', 'movies/f1/f1.2001.nfo'),
        ):  # fmt: skip
            with t.subTest(label):
                ret = identity._stem(path)

                t.assertEqual(ret, expected)


class TopFolderTests(TestCase):
    """Unit tests for video_library.identity._top_folder."""

    def test__top_folder(t) -> None:
        for label, path, expected in (
            ('gives a folder of the film folder', 'a', 'a'),
            ('gives the top of a deeper folder', 'a/b', 'a'),
            ('gives the extras folder', 'extras', 'extras'),
            ('gives a folder of extras', 'extras/a/b', 'extras/a'),
        ):
            with t.subTest(label):
                ret = identity._top_folder(path)

                t.assertEqual(ret, expected)


class KnownTypeTests(TestCase):
    """Unit tests for video_library.identity._known_type."""

    def test__known_type(t) -> None:
        for path, expected in (
            ('f1/f1.MKV', True),
            ('f1/f1.en.srt', True),
            ('f1/f1-poster.jpg', True),
            ('f1/f1.png', True),
            ('f1/f1.nfo', True),
            ('f1/INFO.yaml', True),
            ('f1/f1.iso', False),
            ('f1/f1.mov', False),
            ('f1/f1.txt', False),
            ('f1/info.yaml', False),
            ('f1/.nfo', False),
            ('f1/nfo', False),
        ):
            with t.subTest(path):
                ret = identity._known_type(path)

                t.assertEqual(ret, expected)


class KeyTextTests(TestCase):
    """Unit tests for video_library.identity._key_text."""

    def test__key_text(t) -> None:
        for key, expected in ((('f1', 2001), 'f1 2001'), (('f1', None), 'f1')):
            with t.subTest(key=key):
                folder = Mock(spec=identity.Folder, key=key)

                ret = identity._key_text(folder)

                t.assertEqual(ret, expected)

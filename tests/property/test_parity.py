"""The parity property of the carry of old INFO.yaml values, on the drawn
inputs of `parity_inputs` (`tests.property.parity`), and the tests of the
harness."""

import re
import sys
from pathlib import Path
from subprocess import CalledProcessError, check_output
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, Mock, call, patch

from hypothesis import example, given

from tests.property.parity import (
    ROOT,
    _check_main,
    git_environment,
    parity,
    reference_library,
)
from tests.property.strategies import (
    VERIFIED_ON,
    Episode,
    Neighbour,
    Show,
    parity_inputs,
)

# The output of a stop of `plan` on `kept_entries`: the stop that the
# reference also prints, then the way out, which only the candidate prints.
WAY_OUT = re.compile(
    rb'(?P<stop>plan stopped: (?:kept videos without kept entries: [^;\n]+; '
    rb'kept_entries leaves out an entry of each|no entry [^;\n]+))'
    rb'; (?:give ".+" the rule below|in the rule of "|the file holds )'
    rb'.*(?:\n(?:\[\[rule\]\]|(?:match|action|kept_entries) = .+))*\n'
)
# The output of the stop of `plan` at a late test date: the stop that the
# reference also prints, then the new scan, which only the candidate prints.
NEW_SCAN = re.compile(
    rb'(?P<stop>plan stopped: crc32_verified [^;\n]+: after the date of this '
    rb'run; correct the line in the old file and its copy)'
    rb', then scan the drive again\n'
)
# A kept video, and a moved video with an old CRC32 value whose test date
# is the date of the run.
RUN_DATE = Show(
    name='jk',
    group='ZZ',
    kept=(Episode(1, 'kk'),),
    arrivals=(),
    moved=(Episode(2, 'kk', True),),
    verified=VERIFIED_ON,
)
# RUN_DATE with a test date after the date of the run.
LATE_DATE = RUN_DATE._replace(faults=frozenset({'late date'}))
# A moved video whose rule sets another group than its old entry.
GROUP_BY_RULE = RUN_DATE._replace(
    moved=(Episode(2, 'kk', group='QQ'),), verified='', rule_group='RR'
)
# 2 kept videos, the second with an old CRC32 value, an arrival, and both
# faults of FAULTS, so that 2 stops meet in 1 run of `plan`.
BOTH_FAULTS = Show(
    name='jk',
    group='ZZ',
    kept=(Episode(1, 'kk'), Episode(3, 'kk', True)),
    arrivals=(Episode(2, 'jj'),),
    verified=VERIFIED_ON,
    faults=frozenset({'late date', 'left out'}),
)
# A neighbour that keeps the entries of its videos, so that the kept
# values of 2 old files meet in 1 new INFO.yaml under 2 test dates.
MERGED_DATES = Show(
    name='jk',
    group='ZZ',
    kept=(Episode(1, 'kk', True),),
    arrivals=(),
    verified='2000-01-01',
    neighbour=Neighbour(
        'qq', (Episode(3, 'jj', True, 'HH'),), '2000-06-15', kept=True
    ),
)
# A kept video with a CRC32 row that passes, and a moved video whose old
# entry holds `damaged: suspect` and that has no CRC32 row of this run.
CARRIED_SUSPECT = RUN_DATE._replace(
    kept=(Episode(1, 'kk', True, result='ok'),),
    moved=(Episode(2, 'kk', suspect=True),),
)
# A moved video whose CRC32 row of this run fails its old CRC32 value.
FAILED_ROW = RUN_DATE._replace(
    moved=(Episode(2, 'kk', True, result='mismatch'),)
)
# A neighbour that keeps the entry of the video that stays in its folder,
# which no new INFO.yaml takes, and a kept video whose entry the fault
# `left out` drops: kept entries without a new file, then a dropped kept
# video.
HELD_NEIGHBOUR = Show(
    name='jk',
    group='ZZ',
    kept=(Episode(1, 'kk'), Episode(3, 'kk')),
    arrivals=(Episode(2, 'jj'),),
    neighbour=Neighbour(
        'qq', (), stays=(Episode(5, 'kk', group='HH'),), kept=True
    ),
    faults=frozenset({'left out'}),
)
# A departure, and a neighbour without a new video, whose old INFO.yaml
# files keep the entries of their kept videos: 2 folders of kept entries
# without a new file.
TWO_HELD_FOLDERS = HELD_NEIGHBOUR._replace(
    kept=(Episode(1, 'kk'),),
    arrivals=(),
    departures=(Episode(4, 'jj'),),
    faults=frozenset(),
)
# The 2 kept videos of 1 range key, which the fault `left out` drops.
DROPPED_RANGE = Show(
    name='jk',
    group='ZZ',
    kept=(Episode(1, 'kk'), Episode(3, 'kk')),
    arrivals=(Episode(2, 'jj'),),
    old_keys='range',
    faults=frozenset({'left out'}),
)
# A neighbour whose old INFO.yaml holds a TMDb id and the entries of the 2
# videos that stay in its folder, without kept entries: an id that
# reaches no new INFO.yaml, then 2 kept videos that lose their entries.
LOST_ID = Show(
    name='jk',
    group='ZZ',
    kept=(Episode(1, 'kk'),),
    arrivals=(Episode(2, 'jj'),),
    neighbour=Neighbour(
        'qq',
        (),
        stays=(Episode(5, 'kk', group='HH'), Episode(6, 'kk', group='HH')),
        tmdb=1001,
    ),
)
# LOST_ID with a kept video whose entry the fault `left out` drops: a
# dropped kept video, then the id.
DROPPED_AND_LOST = LOST_ID._replace(
    kept=(Episode(1, 'kk'), Episode(3, 'kk')),
    faults=frozenset({'left out'}),
)
# A departure, and the TMDb ids of the old INFO.yaml files of the show and
# of its neighbour, which reach no new INFO.yaml: 2 lost ids.
TWO_LOST_IDS = LOST_ID._replace(
    arrivals=(),
    departures=(Episode(4, 'jj'),),
    tmdb=1002,
    faults=frozenset({'left out'}),
)
# LOST_ID without the TMDb id: 2 kept videos of the neighbour that lose
# their entries without a new INFO.yaml.
TWO_WITHOUT_FILE = LOST_ID._replace(
    neighbour=Neighbour(
        'qq',
        (),
        stays=(Episode(5, 'kk', group='HH'), Episode(6, 'kk', group='HH')),
    ),
)
# Pins the stop of a dropped kept video before the 2 TMDb ids of 1 file.
DROPPED_AND_TWO_IDS = LOST_ID._replace(
    kept=(Episode(1, 'kk'), Episode(3, 'kk')),
    tmdb=1002,
    neighbour=Neighbour('qq', (Episode(7, 'jj', group='HH'),), tmdb=1001),
    faults=frozenset({'left out'}),
)
# Pins the sort of the kept videos of 2 folders that lose their entries.
TWO_FOLDERS_WITHOUT_FILE = TWO_LOST_IDS._replace(
    tmdb=None, neighbour=TWO_WITHOUT_FILE.neighbour
)
# Pins the date of a passed row of a neighbour video with an old CRC32.
NEIGHBOUR_ROW = Show(
    name='jk',
    group='ZZ',
    kept=(Episode(1, 'kk'),),
    arrivals=(),
    neighbour=Neighbour(
        'qq', (Episode(3, 'jj', True, 'HH', 'ok'),), '2000-06-15'
    ),
)
# Pins the carried CRC32 flag: 2 moved videos, 1 untested and 1 passed.
CARRIED_AND_PASSED = Show(
    name='jk',
    group='ZZ',
    kept=(Episode(3, 'jj'),),
    arrivals=(),
    moved=(Episode(1, 'jj', True), Episode(2, 'jj', True, result='ok')),
)
# Pins the damage reason in the new entry of an arrival with a damage row.
DAMAGED_ARRIVAL = Show(
    name='jk',
    group='ZZ',
    kept=(Episode(1, 'kk'),),
    arrivals=(Episode(2, 'jj', damage='bad'),),
)
# A kept video that a rule moves under `_removed/`: a kept entry of a file
# that leaves the library.
LEAVING_FILE = Show(
    name='jk',
    group='ZZ',
    kept=(Episode(1, 'kk'),),
    arrivals=(Episode(2, 'jj'),),
    removed=True,
)
# LEAVING_FILE with an old CRC32 date after the date of the run: the stop
# of the leaving file comes first.
LEAVING_AND_LATE_DATE = LEAVING_FILE._replace(
    kept=(Episode(1, 'kk'), Episode(3, 'kk', True)),
    verified=VERIFIED_ON,
    faults=frozenset({'late date'}),
)
# A commit hash of 40 hex digits.
COMMIT = 'a' * 40
# The source of a module with a class Film.
PLACEMENT = 'class Film:\n    pass\n'
# The source of a module with a class Library that reads Film.
LIBRARY = 'from .placement import Film\nclass Library:\n    film = Film\n'


def git(repository: Path, *words: str) -> str:
    """Return the output of a git command in a repository of a test, which
    reads no configuration of the user."""
    options = (
        '-c', 'user.name=x', '-c', 'user.email=x@localhost',
        '-c', 'commit.gpgsign=false',
    )  # fmt: skip
    return check_output(
        ['git', *options, *words],
        cwd=repository,
        env=git_environment()
        | {'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_CONFIG_NOSYSTEM': '1'},
        text=True,
    ).strip()


class PlanParityTests(TestCase):
    """Property tests for video_library.cli.main, command `plan`: the
    candidate Library answers as the reference Library."""

    @given(parity_inputs())
    @example(RUN_DATE)
    @example(LATE_DATE)
    @example(GROUP_BY_RULE)
    @example(BOTH_FAULTS)
    @example(MERGED_DATES)
    @example(CARRIED_SUSPECT)
    @example(FAILED_ROW)
    @example(HELD_NEIGHBOUR)
    @example(TWO_HELD_FOLDERS)
    @example(DROPPED_RANGE)
    @example(LOST_ID)
    @example(DROPPED_AND_LOST)
    @example(TWO_LOST_IDS)
    @example(TWO_WITHOUT_FILE)
    @example(TWO_FOLDERS_WITHOUT_FILE)
    @example(DROPPED_AND_TWO_IDS)
    @example(NEIGHBOUR_ROW)
    @example(CARRIED_AND_PASSED)
    @example(DAMAGED_ARRIVAL)
    @example(LEAVING_FILE)
    @example(LEAVING_AND_LATE_DATE)
    def test_plan(t, show: Show) -> None:
        """With the candidate, `plan` gives the exit code, the printed
        lines, and each file of the plan folder that it gives with the
        reference: its table and each new INFO.yaml, byte for byte, or the
        same stop apart from `WAY_OUT` or `NEW_SCAN`."""
        ret = parity(show)
        printed = ret.candidate['stdout']
        stop = WAY_OUT.fullmatch(printed) or NEW_SCAN.fullmatch(printed)
        known = {'stdout': stop['stop'] + b'\n'} if stop else {}
        t.assertEqual(ret.candidate | known, ret.reference)


class ParityTests(TestCase):
    """Tests for tests.property.parity.parity."""

    @patch('tests.property.parity.reference_library', autospec=True)
    def test_parity(t, reference: MagicMock) -> None:
        reference.return_value = Mock(
            spec=[], side_effect=ValueError('the reference stops')
        )

        ret = parity(RUN_DATE)

        t.assertEqual(
            (ret.reference['code'], ret.reference['stdout']),
            (b'1', b'plan stopped: the reference stops\n'),
        )
        t.assertEqual(ret.candidate['code'], b'0')


class ReferenceLibraryTests(TestCase):
    """Tests for tests.property.parity.reference_library."""

    def test_reference_library(t) -> None:
        with t.subTest('the class Library of library.py at REFERENCE'):
            ret = reference_library()
            t.assertEqual(
                (ret.__name__, ret.__module__),
                ('Library', 'video_library.library_reference'),
            )
        # A folder below the repository, without a git folder of its own.
        with t.subTest('stops below another repository'):
            with (
                patch('tests.property.parity.ROOT', ROOT / 'tests'),
                patch('tests.property.parity.REFERENCE', 'HEAD'),
                t.assertRaises(CalledProcessError) as caught,
            ):
                reference_library.__wrapped__()
            t.assertIn('not a git repository', caught.exception.stderr)
        with t.subTest(
            'reads the blobs of a commit of main, without replace refs'
        ):
            live = sys.modules['video_library.placement']
            with (
                patch('tests.property.parity.REFERENCE', COMMIT),
                patch('tests.property.parity.run', autospec=True) as run,
                patch(
                    'tests.property.parity.git_environment', autospec=True
                ) as environment,
                patch(
                    'tests.property.parity._check_main', autospec=True
                ) as check,
                patch.dict('sys.modules'),
            ):
                check.side_effect = run.assert_not_called
                run.side_effect = [
                    Mock(spec=['stdout'], stdout=PLACEMENT),
                    Mock(spec=['stdout'], stdout=LIBRARY),
                ]

                ret = reference_library.__wrapped__()

                t.assertIs(sys.modules['video_library.placement'], live)
                loaded = sys.modules['video_library.library_reference']
                t.assertIs(loaded.Library, ret)
                check.assert_called_once_with()
            t.assertEqual(ret.__name__, 'Library')
            t.assertEqual(
                ret.film.__module__, 'video_library.placement_reference'
            )
            t.assertEqual(
                run.mock_calls,
                [
                    call(
                        [
                            'git',
                            '--no-replace-objects',
                            'show',
                            f'{COMMIT}:src/video_library/{name}.py',
                        ],
                        cwd=ROOT,
                        env=environment.return_value,
                        check=True,
                        capture_output=True,
                        text=True,
                    )
                    for name in ('placement', 'library')
                ],
            )
        with t.subTest('raises ValueError when REFERENCE is no commit hash'):
            with (
                patch('tests.property.parity.REFERENCE', 'HEAD~1'),
                patch('tests.property.parity.run', autospec=True) as run,
                patch('tests.property.parity.git_environment', autospec=True),
                patch.dict('sys.modules'),
                t.assertRaises(ValueError) as caught,
            ):
                reference_library.__wrapped__()
            t.assertEqual(
                str(caught.exception),
                "REFERENCE is not HEAD or a commit hash: 'HEAD~1'",
            )
            run.assert_not_called()

    def test_refuses_a_reference_outside_main(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        repository = Path(folder.name)
        package = repository / 'src' / 'video_library'
        package.mkdir(parents=True)
        (package / 'placement.py').write_text(PLACEMENT)
        (package / 'library.py').write_text(LIBRARY)
        git(repository, 'init', '--quiet', '--initial-branch=main')
        git(repository, 'add', 'src')
        git(repository, 'commit', '--quiet', '--message=base')
        base = git(repository, 'rev-parse', 'HEAD')
        git(repository, 'switch', '--quiet', '--create', 'other')
        git(
            repository, 'commit', '--quiet', '--allow-empty', '--message=other'
        )
        other = git(repository, 'rev-parse', 'HEAD')

        with t.subTest('loads a commit of main'):
            with (
                patch('tests.property.parity.ROOT', repository),
                patch('tests.property.parity.REFERENCE', base),
                patch.dict('sys.modules'),
            ):
                ret = reference_library.__wrapped__()
            t.assertEqual(ret.__module__, 'video_library.library_reference')

        for label, reference in (
            ('a commit of another branch', other),
            ('a commit that the repository does not hold', COMMIT),
        ):
            with t.subTest(label):
                with (
                    patch('tests.property.parity.ROOT', repository),
                    patch('tests.property.parity.REFERENCE', reference),
                    patch.dict('sys.modules'),
                    t.assertRaises(ValueError) as caught,
                ):
                    reference_library.__wrapped__()
                t.assertEqual(
                    str(caught.exception),
                    f'REFERENCE is no commit of main: {reference}; set it to '
                    'the base commit of the branch, and create or update '
                    'the local branch main',
                )


class CheckMainTests(TestCase):
    """Tests for tests.property.parity._check_main."""

    @patch('tests.property.parity.REFERENCE', COMMIT)
    @patch('tests.property.parity.git_environment', autospec=True)
    @patch('tests.property.parity.run', autospec=True)
    def test__check_main(t, run: MagicMock, environment: MagicMock) -> None:
        with t.subTest('passes a commit of main'):
            run.return_value = Mock(spec=['returncode'], returncode=0)

            ret = _check_main()

            t.assertIsNone(ret)
            run.assert_called_once_with(
                [
                    'git',
                    '--no-replace-objects',
                    'merge-base',
                    '--is-ancestor',
                    COMMIT,
                    'refs/heads/main',
                ],
                cwd=ROOT,
                env=environment.return_value,
                check=False,
                capture_output=True,
            )

        for label, code in (
            ('refuses a commit outside main', 1),
            ('refuses a commit that git does not find', 128),
        ):
            with t.subTest(label):
                run.return_value = Mock(spec=['returncode'], returncode=code)

                with t.assertRaises(ValueError) as caught:
                    _check_main()

                t.assertEqual(
                    str(caught.exception),
                    f'REFERENCE is no commit of main: {COMMIT}; set it to '
                    'the base commit of the branch, and create or update '
                    'the local branch main',
                )


class GitEnvironmentTests(TestCase):
    """Tests for tests.property.parity.git_environment."""

    @patch('tests.property.parity.ROOT', Path('/top/repository'))
    @patch.dict(
        'tests.property.parity.environ',
        {
            'GIT_DIR': 'git-dir',
            'GIT_CEILING_DIRECTORIES': 'ceiling',
            'LC_ALL': 'locale',
            'HOME': 'home',
        },
        clear=True,
    )
    def test_git_environment(t) -> None:
        ret = git_environment()
        t.assertEqual(
            ret,
            {'HOME': 'home', 'GIT_CEILING_DIRECTORIES': '/top', 'LC_ALL': 'C'},
        )

from errno import EMFILE, ENOENT, ENOMEM, EPERM
from itertools import chain, repeat
from json import dumps
from os import O_CLOEXEC, O_NOCTTY, O_NONBLOCK, O_RDONLY
from select import POLLIN
from signal import SIGKILL
from stat import S_IFDIR, S_IFLNK, S_IFREG
from string import punctuation
from subprocess import DEVNULL, PIPE, TimeoutExpired
from unittest import TestCase
from unittest.mock import DEFAULT, MagicMock, Mock, call, patch, sentinel

from video_library.stream_reader import (
    Cause,
    ReaderStop,
    Reading,
    StreamCells,
    StreamReader,
    _Answer,
    _Failed,
    _join_new_keyring,
    _key_filter,
    _Report,
    _Run,
)

SRC = 'video_library.stream_reader'
SANDBOX = (
    '/usr/bin/bwrap',
    '--unshare-user', '--unshare-all', '--disable-userns',
    '--cap-drop', 'ALL',
    '--uid', '65534', '--gid', '65534', '--hostname', 'reader',
    '--die-with-parent', '--new-session',
    '--clearenv', '--setenv', 'LC_ALL', 'C.UTF-8',
    '--ro-bind', '/usr/lib', '/usr/lib',
    '--ro-bind', '/usr/lib64', '/usr/lib64',
    '--ro-bind', '/usr/bin/prlimit', '/usr/bin/prlimit',
    '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
)  # fmt: skip
LIMITS = (
    '/usr/bin/prlimit',
    '--as=2147483648', '--cpu=120', '--fsize=0', '--core=1',
)  # fmt: skip


def status(mode: int = S_IFREG | 0o755, user: int = 0) -> Mock:
    """Return the state of a file with `mode` that `user` owns."""
    return Mock(spec=['st_mode', 'st_uid'], st_mode=mode, st_uid=user)


class StreamReaderTests(TestCase):
    """Unit tests for video_library.stream_reader.StreamReader."""

    def setUp(t) -> None:
        patcher = patch(f'{SRC}.os', autospec=True)
        t.os = patcher.start()
        t.addCleanup(patcher.stop)
        t.os.open.return_value = sentinel.program
        t.os.geteuid.return_value = 1000
        patcher = patch(f'{SRC}._join_new_keyring', autospec=True)
        t.join_new_keyring = patcher.start()
        t.addCleanup(patcher.stop)
        t.reader = StreamReader('/opt/mediainfo')

    def test___enter__(t) -> None:
        for user in (0, 1000):
            with t.subTest('opens the program 1 time', user=user):
                t.os.open.reset_mock()
                t.os.fstat.return_value = status(user=user)

                ret = t.reader.__enter__()

                t.assertIs(ret, t.reader)
                t.os.open.assert_called_once_with(
                    '/opt/mediainfo',
                    O_RDONLY | O_NONBLOCK | O_NOCTTY | O_CLOEXEC,
                )
                t.os.fstat.assert_called_with(sentinel.program)

        for label, state, stop in (
            (
                'a folder',
                status(S_IFDIR | 0o755),
                (
                    'the reader program is not a regular file; give --reader '
                    '</absolute/path/of/mediainfo>: /opt/mediainfo'
                ),
            ),
            (
                'a file of another user',
                status(user=1001),
                (
                    'the reader program belongs to another user; give '
                    '--reader with a program of root or of your account: '
                    '/opt/mediainfo'
                ),
            ),
            (
                'a file that the group can write',
                status(S_IFREG | 0o775),
                (
                    'users other than its owner can write the reader program; '
                    'remove that right with chmod go-w: /opt/mediainfo'
                ),
            ),
            (
                'a file that others can write',
                status(S_IFREG | 0o757),
                (
                    'users other than its owner can write the reader program; '
                    'remove that right with chmod go-w: /opt/mediainfo'
                ),
            ),
        ):
            with t.subTest('refuses and closes', label=label):
                t.os.close.reset_mock()
                t.os.fstat.return_value = state

                with t.assertRaises(ReaderStop) as caught:
                    t.reader.__enter__()

                t.assertEqual(str(caught.exception), stop)
                t.os.close.assert_called_once_with(sentinel.program)

        with t.subTest('names the error of the open'):
            t.os.open.side_effect = OSError(ENOENT, 'No such file')

            with t.assertRaises(ReaderStop) as caught:
                t.reader.__enter__()

            t.assertEqual(
                str(caught.exception),
                'cannot open the reader program; install the package '
                'mediainfo, or give --reader </absolute/path/of/mediainfo>: '
                'No such file: /opt/mediainfo',
            )

        with t.subTest('refuses a relative path, and escapes and cuts it'):
            reader = StreamReader('\x1b' + 'x' * 300)

            with t.assertRaises(ReaderStop) as caught:
                reader.__enter__()

            t.assertEqual(
                str(caught.exception),
                'the reader program is not an absolute path; give --reader '
                f"</absolute/path/of/mediainfo>: '\\x1b{'x' * 199}'...",
            )

        with t.subTest('opens no program without a new keyring'):
            t.os.open.reset_mock()
            stop = ReaderStop(sentinel.stop)
            t.join_new_keyring.side_effect = stop

            with t.assertRaises(ReaderStop) as caught:
                t.reader.__enter__()

            t.assertIs(caught.exception, stop)
            t.os.open.assert_not_called()

    def test___exit__(t) -> None:
        t.reader._program = sentinel.program
        t.reader.__exit__(None, None, None)
        t.os.close.assert_called_once_with(sentinel.program)

    @patch(f'{SRC}._Run', autospec=True)
    def test_test(t, run: Mock) -> None:
        t.reader._program = 7
        answer = run.return_value.answer
        with t.subTest('starts the program in the sandbox'):
            answer.return_value = _Answer(
                0, b'MediaInfo Command line, \nMediaInfoLib - v24.01\n'
            )

            t.reader.test()

            t.assertEqual(t.reader.version, '24.01')
            run.assert_called_once_with(
                [
                    *SANDBOX,
                    *('--ro-bind-fd', '7', '/reader'),
                    *('--remount-ro', '/', '--chdir', '/'),
                    *LIMITS,
                    *('/reader', '--Version'),
                ],
                (7,),
                seconds=10,
                size=4096,
                stderr=PIPE,
            )

        with t.subTest('starts the program again'):
            # The version decides, not the exit code.
            answer.return_value = _Answer(255, b'MediaInfoLib - v18.03')

            t.reader.test()

            t.assertEqual(run.call_count, 2)
            t.assertEqual(t.reader.version, '18.03')

        old = (
            'the reader program is older than MediaInfoLib 18.03; install a '
            'later mediainfo: '
        )
        none = (
            'the reader program gives no version of MediaInfoLib; give '
            '--reader </absolute/path/of/mediainfo>: '
        )
        for label, result, stop in (
            (
                'an old version',
                _Answer(0, b'MediaInfoLib - v17.12'),
                f'{old}17.12',
            ),
            (
                'a very old version',
                _Answer(0, b'MediaInfoLib - v0.7.99'),
                f'{old}0.7.99',
            ),
            (
                'no version and no error output',
                _Answer(0, b'hello'),
                f'{none}/opt/mediainfo',
            ),
            (
                'no version and an error output',
                _Answer(127, b'', b'reader: no \x1b\xff library\n'),
                f"{none}'reader: no \\x1b\\udcff library'",
            ),
            (
                'a long error output',
                _Answer(1, b'', b'x' * 201),
                f"{none}'{'x' * 200}'...",
            ),
            (
                'an error output of the sandbox program',
                _Answer(1, b'', b'bwrap: Unknown option --ro-bind-fd\n'),
                (
                    'the sandbox does not start; install a bubblewrap with '
                    'the options --ro-bind-fd and --disable-userns, and '
                    "permit user name spaces for it: 'bwrap: Unknown option "
                    "--ro-bind-fd'"
                ),
            ),
            (
                'no answer',
                _Failed(Cause.NO_ANSWER),
                (
                    'the reader program gives no version within 10 seconds; '
                    'run the command again, or give --reader '
                    '</absolute/path/of/mediainfo>: /opt/mediainfo'
                ),
            ),
            (
                'too much output',
                _Failed(Cause.LONG_OUTPUT),
                (
                    'the reader program gives more than 4 KiB for its '
                    'version; give --reader </absolute/path/of/mediainfo>: '
                    '/opt/mediainfo'
                ),
            ),
        ):
            with t.subTest('stops', label=label):
                answer.side_effect = [result]

                with t.assertRaises(ReaderStop) as caught:
                    t.reader.test()

                t.assertEqual(str(caught.exception), stop)

    def test_version(t) -> None:
        for output, version in (
            (b'MediaInfoLib - v18.03', '18.03'),
            (b'MediaInfoLib - v25.04.1\x1b[31m', '25.04.1'),
            (b'hello', ''),
        ):
            with t.subTest(version=version):
                t.reader._version_answer = _Answer(0, output)
                ret = t.reader.version
                t.assertEqual(ret, version)

    @patch(f'{SRC}._Run', autospec=True)
    def test_read(t, run: Mock) -> None:
        t.reader._program = 7
        answer = run.return_value.answer
        cells = StreamCells('Matroska', '', '', '', '', '', '')
        for extension in ('mkv', 'MKV'):
            with t.subTest('gives the cells', extension=extension):
                run.reset_mock()
                output = output_of([{**GENERAL, 'Format': 'Matroska'}])
                answer.return_value = _Answer(0, output)

                ret = t.reader.read(9, extension, 20)

                t.assertEqual(ret, Reading(cells=cells))
                run.assert_called_once_with(
                    [
                        *SANDBOX,
                        *('--ro-bind-fd', '7', '/reader'),
                        *('--ro-bind-fd', '9', '/video.mkv'),
                        *('--remount-ro', '/', '--chdir', '/'),
                        *LIMITS,
                        *('/reader', '--Output=JSON', '/video.mkv'),
                    ],
                    (7, 9),
                    seconds=120,
                    size=4194304,
                )

        for label, result, cause in (
            ('the run fails', _Failed(Cause.NO_ANSWER), Cause.NO_ANSWER),
            ('an exit code', _Answer(1, output), Cause.ENDED),
            ('no report', _Answer(0, b'{}'), Cause.NOT_A_REPORT),
        ):
            with t.subTest('gives the cause', label=label):
                answer.side_effect = [result]

                ret = t.reader.read(9, 'mkv', 20)

                t.assertEqual(ret, Reading(cause=cause))

        for extension, shown in (
            ('txt', 'txt'),
            ('mkv /etc', "'mkv /etc'"),
            ('', "''"),
        ):
            with t.subTest('refuses', extension=extension):
                run.reset_mock()

                with t.assertRaises(ValueError) as caught:
                    t.reader.read(9, extension, 20)

                t.assertEqual(
                    str(caught.exception),
                    f'not the extension of a video: {shown}',
                )
                run.assert_not_called()


class JoinNewKeyringTests(TestCase):
    """Unit tests for video_library.stream_reader._join_new_keyring."""

    def setUp(t) -> None:
        for target in ('CDLL', 'calcsize', 'get_errno', 'os.uname'):
            patcher = patch(f'{SRC}.{target}', autospec=True)
            setattr(t, target.rpartition('.')[2], patcher.start())
            t.addCleanup(patcher.stop)
        calls = {
            ('x86_64', 64): Mock(spec=['keyctl'], keyctl=1),
            ('aarch64', 64): Mock(spec=['keyctl'], keyctl=2),
        }
        patcher = patch(f'{SRC}.KEY_CALLS', calls)
        patcher.start()
        t.addCleanup(patcher.stop)
        t.uname.return_value = Mock(spec=['machine'], machine='x86_64')
        t.calcsize.return_value = 8
        t.CDLL.return_value = Mock(spec=['syscall'])
        t.syscall = t.CDLL.return_value.syscall
        t.syscall.return_value = 77

    def test_calls_keyctl_by_the_number_of_the_processor(t) -> None:
        for machine, number in (('x86_64', 1), ('aarch64', 2)):
            with t.subTest(machine):
                t.uname.return_value.machine = machine

                _join_new_keyring()

                called, operation, name = t.syscall.call_args.args
                t.assertEqual((called.value, operation.value), (number, 1))
                t.assertIsNone(name)

    def test_stops_on_another_processor(t) -> None:
        for machine, size, detail in (
            ('riscv64', 8, 'riscv64, 64 bits'),
            ('x86_64', 4, 'x86_64, 32 bits'),
            (f'a b{"x" * 38}', 8, f"'a b{'x' * 37}'..., 64 bits"),
        ):
            with t.subTest(detail):
                t.uname.return_value.machine = machine
                t.calcsize.return_value = size

                with t.assertRaises(ReaderStop) as caught:
                    _join_new_keyring()

                t.assertEqual(
                    str(caught.exception),
                    'no video was read: the tool knows the call for a new '
                    'session keyring only on x86_64 and aarch64 with 64 bits; '
                    f'run the command on such a machine: {detail}',
                )
                t.syscall.assert_not_called()

    def test_stops_when_the_call_fails(t) -> None:
        t.syscall.return_value = -1
        t.get_errno.return_value = EPERM

        with t.assertRaises(ReaderStop) as caught:
            _join_new_keyring()

        t.assertEqual(
            str(caught.exception),
            'no video was read: the kernel gives no new session keyring; run '
            'the command where the call keyctl is permitted: Operation not '
            'permitted',
        )
        t.CDLL.assert_called_once_with(None, use_errno=True)


class CauseTests(TestCase):
    """Unit tests for video_library.stream_reader.Cause."""

    def test_texts(t) -> None:
        ret = [str(cause) for cause in Cause]

        t.assertEqual(
            ret,
            [
                'no answer after 120 seconds',
                'more than 4 MiB of output',
                'the reader or its sandbox ended with an error',
                'output that is not a report on 1 video',
                'a report on another file',
                'a report with another file size',
                'more than 64 audio tracks',
                'more than 8 KiB of stream facts',
            ],
        )


class StreamCellsTests(TestCase):
    """Unit tests for video_library.stream_reader.StreamCells."""

    def test_in_form(t) -> None:
        cells = StreamCells(
            'Matroska', 'HEVC', '3840', '2160', '10', 'SMPTE ST 2086',
            'en-US:MLP FBA:8:Atmos | :AAC::',
        )  # fmt: skip
        for label, changes in (
            ('each fact', {}),
            ('no audio track', {'audio': ''}),
            ('no fact', dict.fromkeys(StreamCells._fields, '')),
            ('no size', {'width': '', 'height': ''}),
            ('64 tracks', {'audio': ' | '.join(['en:AAC:2:'] * 64)}),
        ):
            with t.subTest(label):
                ret = cells._replace(**changes).in_form
                t.assertIs(ret, True)
        for label, changes in (
            ('no container beside a track', {'container': ''}),
            ('another character', {'container': 'Matro:ska'}),
            ('a control character', {'hdr_format': '\r'}),
            ('a space at an end', {'video_format': 'HEVC '}),
            ('81 characters', {'container': 'M' * 81}),
            ('a width without a height', {'height': ''}),
            ('a width of 6 digits', {'width': '384000'}),
            ('a digit that is not ASCII', {'height': '\u0662160'}),
            ('a bit depth of 3 digits', {'bit_depth': '100'}),
            ('a track of 3 parts', {'audio': 'en:AAC:2'}),
            ('a track with a title', {'audio': 'en:AAC:2:Title'}),
            ('a track of 5 parts', {'audio': 'en:AAC:2:Atmos:x'}),
            ('4 digits of channels', {'audio': 'en:AAC:1234:'}),
            ('another language', {'audio': 'e_n:AAC:2:'}),
            ('an empty track', {'audio': 'en:AAC:2: | '}),
            ('65 tracks', {'audio': ' | '.join(['en:AAC:2:'] * 65)}),
            (
                'more than 8 KiB',
                {
                    'audio': ' | '.join(
                        [f'{"e" * 35}:{"A" * 80}:123:Atmos'] * 64
                    )
                },
            ),
        ):
            with t.subTest(label):
                ret = cells._replace(**changes).in_form
                t.assertIs(ret, False)


class RunTests(TestCase):
    """Unit tests for video_library.stream_reader._Run."""

    def setUp(t) -> None:
        for target in ('os', 'Popen', 'poll', 'monotonic'):
            patcher = patch(f'{SRC}.{target}', autospec=True)
            setattr(t, target, patcher.start())
            t.addCleanup(patcher.stop)
        patcher = patch(f'{SRC}._key_filter', autospec=True)
        t.open_key_filter = patcher.start()
        t.addCleanup(patcher.stop)
        t.key_filter = MagicMock(spec=['__enter__', '__exit__'])
        t.key_filter.__enter__.return_value = 8
        t.open_key_filter.return_value = t.key_filter
        t.os.lstat.return_value = status()
        t.process = t.Popen.return_value
        t.process.pid = 77
        t.process.stdout = Mock(spec=['fileno', 'close'])
        t.process.stdout.fileno.return_value = 5
        t.process.stderr = None
        t.process.wait.return_value = 0
        t.poll.return_value = Mock(spec=['register', 'unregister', 'poll'])
        t.poll.return_value.poll.return_value = [(5, POLLIN)]
        t.monotonic.return_value = 100.0
        t.sandbox_run = _Run(['bwrap', 'reader'], (3, 4), seconds=120, size=6)

    def test_answer(t) -> None:
        t.os.read.side_effect = [b'abc', b'def', b'']

        ret = t.sandbox_run.answer()

        t.assertEqual(ret, (0, b'abcdef', b''))
        t.Popen.assert_called_once_with(
            ['bwrap', '--seccomp', '8', 'reader'],
            env={},
            stdin=DEVNULL,
            stdout=PIPE,
            stderr=DEVNULL,
            cwd='/',
            start_new_session=True,
            pass_fds=(3, 4, 8),
            bufsize=0,
        )
        t.process.wait.assert_called_once_with(120.0)
        t.process.stdout.close.assert_called_once_with()
        t.os.killpg.assert_not_called()

    def test_answer_with_errors(t) -> None:
        t.process.stderr = Mock(spec=['fileno', 'close'])
        t.process.stderr.fileno.return_value = 6
        t.poll.return_value.poll.return_value = [(5, POLLIN), (6, POLLIN)]
        t.os.read.side_effect = [b'out', b'err', b'', b'']
        run = _Run(['bwrap'], (3,), seconds=10, size=6, stderr=PIPE)

        ret = run.answer()

        t.assertEqual(ret, (0, b'out', b'err'))
        t.assertEqual(t.Popen.call_args.kwargs['stderr'], PIPE)
        t.process.stderr.close.assert_called_once_with()

    def test_answer_kills_at_a_limit(t) -> None:
        for label, chunks, times, wait, cause in (
            (
                'too much output',
                [b'abc', b'defg', b'more', b''],
                [100.0],
                [0],
                Cause.LONG_OUTPUT,
            ),
            (
                'no end of the output, also when more of it is ready',
                [b'a', b'b', b''],
                [100.0, 100.0, 220.0],
                [0],
                Cause.NO_ANSWER,
            ),
            (
                'an end of the output before the end of the reader',
                [b'', b''],
                [100.0],
                [TimeoutExpired('bwrap', 120), 0],
                Cause.NO_ANSWER,
            ),
        ):
            with t.subTest(label):
                t.os.killpg.reset_mock()
                t.process.stdout.close.reset_mock()
                t.monotonic.side_effect = chain(times, repeat(times[-1]))
                t.os.read.side_effect = chunks
                t.process.wait.side_effect = wait

                with t.assertRaises(_Failed) as caught:
                    t.sandbox_run.answer()

                t.assertIs(caught.exception.cause, cause)
                t.os.killpg.assert_called_once_with(77, SIGKILL)
                # The kill drops the rest of the output.
                t.assertEqual(list(t.os.read.side_effect), [])
                t.process.stdout.close.assert_called_once_with()

    def test_answer_kills_at_an_interrupt(t) -> None:
        for label, kill in (
            ('during the run', None),
            ('after the end of the sandbox program', ProcessLookupError),
        ):
            with t.subTest(label):
                t.os.killpg.reset_mock()
                t.os.killpg.side_effect = kill
                t.os.read.side_effect = [KeyboardInterrupt, b'']

                with t.assertRaises(KeyboardInterrupt):
                    t.sandbox_run.answer()

                t.os.killpg.assert_called_once_with(77, SIGKILL)

    def test_answer_stops_when_the_reader_outlives_the_kill(t) -> None:
        for label, times, wait in (
            ('no end of the output', [0.0, 120.0, 120.0, 130.0], [0]),
            (
                'no end of the sandbox program',
                [0.0, 120.0, 120.0],
                [TimeoutExpired('bwrap', 10)],
            ),
        ):
            with t.subTest(label):
                t.process.stdout.close.reset_mock()
                t.monotonic.side_effect = chain(times, repeat(times[-1]))
                t.os.read.side_effect = [b'']
                t.process.wait.side_effect = wait

                with t.assertRaises(ReaderStop) as caught:
                    t.sandbox_run.answer()

                t.assertEqual(
                    str(caught.exception),
                    'a reader still runs 10 seconds after its kill; restart '
                    'the mount of the drive or the machine, then run the '
                    'command again',
                )
                t.process.stdout.close.assert_called_once_with()

    def test_answer_checks_the_sandbox_program(t) -> None:
        unsafe = (
            'the sandbox program is not a regular file of root that only '
            'root can write and that has no setuid bit; install the package '
            'bubblewrap of the system again: /usr/bin/bwrap'
        )
        for label, state in (
            ('a link', status(S_IFLNK | 0o777)),
            ('a file of another user', status(user=1000)),
            ('a file that the group can write', status(S_IFREG | 0o775)),
            ('a file that others can write', status(S_IFREG | 0o757)),
            ('a file with a setuid bit', status(S_IFREG | 0o4755)),
        ):
            with t.subTest(label):
                t.os.lstat.return_value = state

                with t.assertRaises(ReaderStop) as caught:
                    t.sandbox_run.answer()

                t.assertEqual(str(caught.exception), unsafe)
                t.os.lstat.assert_called_with('/usr/bin/bwrap')
                t.Popen.assert_not_called()

        with t.subTest('no file'):
            t.os.lstat.side_effect = OSError(ENOENT, 'No such file')

            with t.assertRaises(ReaderStop) as caught:
                t.sandbox_run.answer()

            t.assertEqual(
                str(caught.exception),
                'no sandbox program; install the package bubblewrap: '
                '/usr/bin/bwrap',
            )

    def test_answer_names_the_error_of_the_start(t) -> None:
        t.Popen.side_effect = OSError(ENOMEM, 'Cannot allocate memory')

        with t.assertRaises(ReaderStop) as caught:
            t.sandbox_run.answer()

        t.assertEqual(
            str(caught.exception),
            'cannot start the sandbox program; close other programs, then '
            'run the command again: Cannot allocate memory',
        )

    def test__process_names_the_error_of_the_key_filter(t) -> None:
        t.open_key_filter.side_effect = OSError(EMFILE, 'Too many open files')

        with t.assertRaises(ReaderStop) as caught:
            t.sandbox_run._process

        t.assertEqual(
            str(caught.exception),
            'cannot start the sandbox program; close other programs, then '
            'run the command again: Too many open files',
        )
        t.Popen.assert_not_called()

    def test__process_closes_the_key_filter_after_the_start(t) -> None:
        def start(*_: object, **__: object) -> object:
            """Start while the key filter is open."""
            t.key_filter.__exit__.assert_not_called()
            return DEFAULT

        t.Popen.side_effect = start

        ret = t.sandbox_run._process

        t.assertIs(ret, t.process)
        t.key_filter.__exit__.assert_called_once_with(None, None, None)

    def test__process_closes_the_key_filter_after_a_failed_start(t) -> None:
        t.Popen.side_effect = OSError(ENOMEM, 'Cannot allocate memory')

        with t.assertRaises(ReaderStop):
            t.sandbox_run._process

        t.key_filter.__exit__.assert_called_once()


class KeyFilterTests(TestCase):
    """Unit tests for video_library.stream_reader._key_filter."""

    def setUp(t) -> None:
        for target in ('os', '_key_calls'):
            patcher = patch(f'{SRC}.{target}', autospec=True)
            setattr(t, target, patcher.start())
            t.addCleanup(patcher.stop)
        t._key_calls.return_value = Mock(spec=['filter'], filter=b'program')
        t.os.pipe.return_value = (8, 9)

    def test_gives_a_pipe_that_holds_the_program(t) -> None:
        with _key_filter() as ret:
            t.assertEqual(ret, 8)
            t.assertEqual(
                t.os.mock_calls,
                [call.pipe(), call.write(9, b'program'), call.close(9)],
            )

        t.assertEqual(t.os.close.mock_calls, [call(9), call(8)])

    def test_closes_both_ends_after_an_error(t) -> None:
        with t.subTest('in the block'):
            with t.assertRaises(OSError), _key_filter():
                raise OSError(ENOMEM, 'Cannot allocate memory')

            t.assertEqual(t.os.close.mock_calls, [call(9), call(8)])

        t.os.close.reset_mock()
        with t.subTest('in the write'):
            t.os.write.side_effect = OSError(ENOMEM, 'Cannot allocate memory')

            with t.assertRaises(OSError), _key_filter():
                t.fail('the block ran')

            t.assertEqual(t.os.close.mock_calls, [call(9), call(8)])


GENERAL = {'@type': 'General', 'FileSize': '20'}
NAMED = {**GENERAL, 'Format': 'Matroska'}
# Each sign of ASCII that a format name does not hold, and 1 character of
# each other kind.
OUTSIDE = (
    ''.join(sorted(set(punctuation) - set('.,+/()_-')))
    + '\t\n\x1b\u00e9\u200b\u202e\ud800'
)


def output_of(tracks: object, name: object = '/video.mkv') -> bytes:
    """Return the output of the reader with `tracks` for the file `name`."""
    return dumps({'media': {'@ref': name, 'track': tracks}}).encode()


class ReportTests(TestCase):
    """Unit tests for video_library.stream_reader._Report."""

    def setUp(t) -> None:
        t.report = _Report(b'', '/video.mkv', 20)

    def test__tracks(t) -> None:
        with t.subTest('gives the tracks of a report on the video'):
            t.report.__dict__.pop('_tracks', None)
            t.report._output = output_of([GENERAL, {'@type': 'Video'}])

            ret = t.report._tracks

            t.assertEqual(ret, [GENERAL, {'@type': 'Video'}])

        for label, output, cause in (
            ('no text', b'\xff', Cause.NOT_A_REPORT),
            ('no output', b'', Cause.NOT_A_REPORT),
            ('2 objects', b'{} {}', Cause.NOT_A_REPORT),
            ('a deep list', b'[' * 200_000, Cause.NOT_A_REPORT),
            ('a long number', b'1' * 5000, Cause.NOT_A_REPORT),
            ('no object', b'[]', Cause.NOT_A_REPORT),
            ('no media', b'{"media": null}', Cause.NOT_A_REPORT),
            (
                'a name of another file',
                output_of([GENERAL], '/video.mp4'),
                Cause.OTHER_FILE,
            ),
            ('no name', output_of([GENERAL], None), Cause.OTHER_FILE),
            ('no list of tracks', output_of(GENERAL), Cause.NOT_A_REPORT),
            (
                'a track that is no object',
                output_of([GENERAL, 'Video']),
                Cause.NOT_A_REPORT,
            ),
            ('no general track', output_of([]), Cause.NOT_A_REPORT),
            (
                '2 general tracks',
                output_of([GENERAL, GENERAL]),
                Cause.NOT_A_REPORT,
            ),
        ):
            with t.subTest('fails', label=label):
                t.report.__dict__.pop('_tracks', None)
                t.report._output = output

                with t.assertRaises(_Failed) as caught:
                    t.report._tracks

                t.assertIs(caught.exception.cause, cause)

        for size in (None, 20, '21', '020', ' 20', '20\n', '\u0662\u0660'):
            with t.subTest('fails', size=size):
                t.report.__dict__.pop('_tracks', None)
                t.report._output = output_of([{**GENERAL, 'FileSize': size}])

                with t.assertRaises(_Failed) as caught:
                    t.report._tracks

                t.assertIs(caught.exception.cause, Cause.OTHER_SIZE)

    def test_cells(t) -> None:
        with t.subTest('gives each fact of the video'):
            t.report._tracks = [
                {**GENERAL, 'Format': 'Matroska'},
                {
                    '@type': 'Video',
                    'Format': 'HEVC',
                    'Width': '3840',
                    'Height': '2160',
                    'BitDepth': '10',
                    'HDR_Format': 'Dolby Vision / SMPTE ST 2086',
                },
                {'@type': 'Video', 'Format': 'JPEG'},
                {
                    '@type': 'Audio',
                    'Language': 'en-US',
                    'Format': 'E-AC-3',
                    'Channels': '6',
                    'Title': 'Surround with ATMOS',
                },
                {
                    '@type': 'Audio',
                    'Format': 'AAC LC',
                    'Channels': '2',
                    'Title': 'Stereo',
                },
                {'@type': 'Text', 'Format': 'UTF-8'},
            ]

            ret = t.report.cells

            t.assertEqual(
                ret,
                StreamCells(
                    container='Matroska',
                    video_format='HEVC',
                    width='3840',
                    height='2160',
                    bit_depth='10',
                    hdr_format='Dolby Vision / SMPTE ST 2086',
                    audio='en-US:E-AC-3:6:Atmos | :AAC LC:2:',
                ),
            )

        with t.subTest('leaves each cell empty without a fact'):
            t.report._tracks = [GENERAL]
            ret = t.report.cells
            t.assertEqual(ret, StreamCells('', '', '', '', '', '', ''))

        for label, width, height, cells in (
            ('no height', '1920', None, ('', '')),
            ('no width', None, '1080', ('', '')),
            ('6 digits', '192000', '1080', ('', '')),
            ('a line end', '1920', '1080\n', ('', '')),
            ('digits of another script', '\u0661\u0662', '1080', ('', '')),
            ('a number', 1920, 1080, ('', '')),
            ('5 digits', '19200', '10800', ('19200', '10800')),
        ):
            with t.subTest('width and height', label=label):
                t.report._tracks = [
                    NAMED,
                    {'@type': 'Video', 'Width': width, 'Height': height},
                ]

                ret = t.report.cells

                t.assertEqual((ret.width, ret.height), cells)

        for value, cell in (('8', '8'), ('100', ''), ('1O', ''), (10, '')):
            with t.subTest('bit depth', value=value):
                t.report._tracks = [
                    NAMED,
                    {'@type': 'Video', 'BitDepth': value},
                ]

                ret = t.report.cells

                t.assertEqual(ret.bit_depth, cell)

        for value, cell in (
            ('Aa9 .,+/()_-', 'Aa9 .,+/()_-'),
            (f'A{OUTSIDE}B', f'A{"_" * len(OUTSIDE)}B'),
            ('x' * 81, 'x' * 80),
            ('x' * 79 + ' x', 'x' * 79),
            ('  ', ''),
            (['Matroska'], ''),
        ):
            with t.subTest('a format', value=value):
                t.report._tracks = [
                    NAMED,
                    {'@type': 'Video', 'Format': value, 'HDR_Format': value},
                    {'@type': 'Audio', 'Format': value},
                ]

                ret = t.report.cells

                t.assertEqual(
                    (ret.video_format, ret.hdr_format, ret.audio),
                    (cell, cell, f':{cell}::'),
                )

        for name, value, audio in (
            ('Language', 'x' * 35, f'{"x" * 35}:::'),
            ('Language', 'x' * 36, ':::'),
            ('Language', 'en_US', ':::'),
            ('Language', ['en'], ':::'),
            ('Channels', '128', '::128:'),
            ('Channels', '1280', ':::'),
            ('Channels', '8 / 6', ':::'),
            ('Title', 'With Dolby atmos', ':::Atmos'),
            ('Title', 'At\tmos', ':::'),
            ('Title', ['Atmos'], ':::'),
        ):
            with t.subTest('an audio track', name=name, value=value):
                t.report._tracks = [NAMED, {'@type': 'Audio', name: value}]
                ret = t.report.cells
                t.assertEqual(ret.audio, audio)

    def test_cells_container(t) -> None:
        for value, cell in (
            (f'Aa9{OUTSIDE}B', f'Aa9{"_" * len(OUTSIDE)}B'),
            ('x' * 81, 'x' * 80),
            ('', ''),
        ):
            with t.subTest('gives the name', value=value):
                t.report._tracks = [{**GENERAL, 'Format': value}]
                ret = t.report.cells
                t.assertEqual(ret.container, cell)
        for label, name, others in (
            ('a list', {'Format': ['Matroska']}, []),
            ('no value', {'Format': None}, []),
            ('spaces', {'Format': '  '}, []),
            ('80 spaces before the name', {'Format': ' ' * 80 + 'AVI'}, []),
            ('no name beside a video track', {}, [{'@type': 'Video'}]),
            (
                'an empty name beside an audio track',
                {'Format': ''},
                [{'@type': 'Audio'}],
            ),
        ):
            with t.subTest('fails', label=label):
                t.report._tracks = [{**GENERAL, **name}, *others]

                with t.assertRaises(_Failed) as caught:
                    t.report.cells

                t.assertIs(caught.exception.cause, Cause.NOT_A_REPORT)

    def test_cells_has_a_limit(t) -> None:
        short = {'@type': 'Audio', 'Format': 'AAC'}
        long = {'@type': 'Audio', 'Format': 'x' * 80, 'Language': 'x' * 35}
        with t.subTest('gives 64 audio tracks'):
            t.report._tracks = [NAMED, *[short] * 64]
            ret = t.report.cells
            t.assertEqual(ret.audio, ' | '.join([':AAC::'] * 64))
        # 64 long tracks and their separators hold 7741 characters, the 3
        # formats 240, and the 6 tabs of a row 6.
        others = [
            {**GENERAL, 'Format': 'x' * 80},
            {'@type': 'Video', 'Format': 'x' * 80, 'HDR_Format': 'x' * 80},
        ]
        with t.subTest('gives long cells below 8 KiB'):
            t.report._tracks = [*others, *[long] * 64]
            ret = t.report.cells
            t.assertEqual(len('\t'.join(ret)), 7987)
        with t.subTest('fails with cells above 8 KiB'):
            t.report._tracks = [*others, *[{**long, 'Title': 'Atmos'}] * 64]
            with t.assertRaises(_Failed) as caught:
                t.report.cells
            t.assertIs(caught.exception.cause, Cause.LONG_CELLS)
        with t.subTest('fails with 65 audio tracks'):
            t.report._tracks = [NAMED, *[short] * 65]
            with t.assertRaises(_Failed) as caught:
                t.report.cells
            t.assertIs(caught.exception.cause, Cause.MANY_TRACKS)

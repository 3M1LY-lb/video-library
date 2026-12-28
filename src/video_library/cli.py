"""The command line: `video-library plan`, `check`, the drive commands,
`inspect`, `lookup` and `skill`."""

import sys
from argparse import (
    Action,
    ArgumentError,
    ArgumentParser,
    ArgumentTypeError,
    Namespace,
)
from collections import Counter
from collections.abc import Iterator
from contextlib import ExitStack
from datetime import (
    UTC,
    date,
    datetime,
)
from pathlib import Path
from re import error as PatternError
from shlex import join
from typing import NoReturn

from .addition import Addition, AdditionInputs, Arrival
from .apply import DriveRun, RunStopped, counted
from .batch import SaveFile
from .controls import escaped
from .drive import DriveRefusal
from .files import TextCopies, table_lines
from .identity import KINDS, Identity, identities
from .journal import JournalError
from .lib import (
    check_plan,
    copy_texts,
    drive_run,
    holdings,
    import_listing,
    node_records,
    plan_addition,
    read_guide,
    scan_crc32,
    scan_root,
    scan_streams,
    write_plan,
)
from .library import Library
from .records import (
    print_fields,
    print_record,
)
from .tidy import PLAN_FILES, FilmTidy, Tidy
from .tmdb import (
    Cache,
    Miss,
)

PLAN_INPUTS = ('listing', 'streams', 'damage', 'crc32', 'texts', 'catalog')
DRIVE_INPUTS = ('listing', 'plan', 'root', 'journal')
SCOPED = frozenset(('preflight', 'apply'))
REAL = frozenset(('apply', 'undo', 'delete'))
CHECKED = frozenset(('preflight', 'apply', 'delete'))
STOPS = (RunStopped, DriveRefusal, JournalError, OSError)
PLAN_STOPS = (ValueError, OSError, PatternError)
CHECK_STOPS = (ValueError, OSError)
DRIVE_COMMANDS = {
    'preflight': 'check a drive before a real run',
    'apply': 'apply the plan to a drive: a dry run unless --real',
    'verify': 'confirm the done rows of the journal on the drive',
    'undo': (
        'reverse the done rows of the journal: a dry run unless --real; '
        'the dry run tests the paths on the drive, not a write'
    ),
    'delete': 'delete the delete rows: a dry run unless --real',
}
CATALOG_HELP = (
    'The catalog that the plan read. The cover test then also tests the '
    'INFO.yaml entry of a video that a keep row leaves in its place when '
    'its rule places it in a Kodi library.'
)
ADD_CATALOG_HELP = (
    'A catalog in the form of plan. Its rules stand below the rules of the '
    'library folders and above the rules of the arrivals.'
)
STANDING_HELP = (
    'A save file of the library. The check then also counts the videos that '
    'the plan leaves in a library folder with a new path.'
)
PREVIEW_HELP = (
    'The preview folder of another plan part. The cover test reads it only '
    'for a folder that gets a video by a move row and has no INFO.yaml in '
    'the own preview folder. A plan with a create row does not need this '
    'option.'
)
BATCH_HELP = (
    'The save file of a batch, in place of --listing: the command reads the '
    'listed paths from it.'
)

TEXTS_HELP = (
    'The folder of the text copies, as plan reads it. Without it, each '
    'INFO.yaml record has state=absent: the command reads no drive.'
)
SKIP_HELP = 'The count of records to skip: the skip of a more record.'
CACHE_HELP = (
    'The cache folder of the TMDb facts, instead of the default folder '
    '~/.cache/video-library/tmdb. The cache holds the titles of a library, '
    'so it stays outside each repo.'
)
STREAMS_HELP = (
    'write the streams table of plan: read each listed video with mediainfo '
    'in a sandbox'
)
CRC32_HELP = (
    'write the CRC32 table of plan: test each listed video whose name holds a '
    'CRC32 value'
)
CRC32_OUT_HELP = 'The CRC32 table, outside the root.'
SCOPE_HELP = (
    'A listed folder that limits the run to the videos below it. Give it '
    'more than once for more folders.'
)
COPY_HELP = (
    'copy the listed text files that plan reads from a drive into a new '
    'folder for --texts'
)
COPY_OUT_HELP = 'The new folder of the copies, outside the root.'
COPY_ROOT_HELP = (
    'The root folder of the listed paths, for --listing or a save file '
    'without one.'
)
READER_HELP = 'The absolute path of mediainfo.'
ROOT_HELP = 'the root folder of the listed paths for a save file without one'
_INTERRUPTED = (
    'inspect stopped: an interrupt from the keyboard; run the same command '
    'again to go on'
)
_NO_HOME = 'no home folder; give --cache <folder>'
LOOKUP_KINDS = {'show': 'tv', 'film': 'movie'}
PIN_KINDS = {'tv': 'tv', 'film': 'movie'}
FLAG_KEYS = ('tmdb', 'label', 'collection', 'order')
LIBRARY_HELP = 'The save file of the library.'
ID_HELP = 'The TMDb id of the title, in place of a find by its name.'
LABEL_HELP = 'The label of another version of a film that the library holds.'
COLLECTION_HELP = 'The collection folder of the film.'
ORDER_HELP = 'The order of the film in its collection, such as 010.0.'
TYPE_HELP = 'The kind of the title; a film without this flag.'
TIDY_HELP = (
    'write the listing, the catalog, and the inputs of plan without a row '
    'that tidy 1 show folder or 1 film folder of the library, and print the '
    'plan command unless it asks a question or the plan of the catalog '
    'stops; exit 0 when it writes the files, also with a question or an '
    'open ruling, and 1 on a stop'
)
TIDY_OUT_HELP = (
    'The new folder of listing.tsv, catalog.toml, and the inputs of plan '
    'without a row.'
)
TIDY_TEXTS_HELP = (
    'The folder of the text copies, as plan reads it. The command reads only '
    'the INFO.yaml of the show there, and follows its choice of the titles.'
)
TITLES_HELP = (
    'The episode titles of the show: held keeps the titles of its file '
    'names, and database takes the titles of the cache. The plan records '
    'the choice in the INFO.yaml of the show.'
)
CODES_HELP = (
    'The episode codes in the name of a video of 2 or more episodes: held '
    'keeps the codes of a library name and gives each other video its first '
    'code, first gives each video its first code, and all keeps each code. '
    'Default: held.'
)
TIDY_NOTE = (
    f'note: {PLAN_FILES["streams"]}, {PLAN_FILES["damage"]} and '
    f'{PLAN_FILES["crc32"]} hold no row: a video without an entry in the '
    'old INFO.yaml gets no stream keys, no damage mark and no CRC32 value'
)


def main(argv: list[str] | None = None) -> int:
    """Run one command and return its exit code.

    Parameters
    ----------
    argv
        The command-line arguments after the program name. None reads
        them from `sys.argv`.

    Returns
    -------
    int
        0 on success, 1 when a check finds a problem or a command stops.
    """
    arguments = _parser().parse_args(argv)
    if arguments.command == 'plan':
        return _plan(arguments)
    if arguments.command == 'check':
        return _check(arguments)
    if arguments.command == 'inspect':
        return _inspect(arguments)
    if arguments.command == 'lookup':
        return _lookup(arguments)
    if arguments.command == 'identify':
        return _identify(arguments)
    if arguments.command == 'add':
        return _add(arguments)
    if arguments.command == 'tidy':
        return _tidy(arguments)
    if arguments.command == 'skill':
        print(read_guide())
        return 0
    return _drive(arguments)


def _parser() -> ArgumentParser:
    """Return the parser of the two commands."""
    parser = _CommandParser(prog='video-library')
    commands = parser.add_subparsers(dest='command', required=True)
    plan = commands.add_parser('plan', help='write a rename plan')
    _add_listing(plan)
    for name in PLAN_INPUTS:
        if name != 'listing':
            plan.add_argument(f'--{name}', type=Path, required=True)
    plan.add_argument('--verified-on', type=_date, required=True)
    plan.add_argument('--out', type=Path, required=True)
    check = commands.add_parser('check', help='check a plan table')
    _add_listing(check)
    check.add_argument('--plan', type=Path, required=True)
    check.add_argument(
        '--preview', type=Path, action=_SingleUse, help=PREVIEW_HELP
    )
    check.add_argument('--catalog', type=Path, help=CATALOG_HELP)
    check.add_argument(
        '--library', type=_batch, action=_SingleUse, help=STANDING_HELP
    )
    for name, text in DRIVE_COMMANDS.items():
        command = commands.add_parser(name, help=text)
        for option in DRIVE_INPUTS:
            command.add_argument(f'--{option}', type=Path, required=True)
        if name in SCOPED:
            command.add_argument('--scope', type=_scope)
        if name in REAL:
            command.add_argument('--real', action='store_true')
        if name in CHECKED:
            command.add_argument(
                '--preview', type=Path, action=_SingleUse, help=PREVIEW_HELP
            )
            command.add_argument('--catalog', type=Path, help=CATALOG_HELP)
            command.add_argument(
                '--library', type=_batch, action=_SingleUse, help=STANDING_HELP
            )
    inspect = commands.add_parser(
        'inspect',
        help='make or read the save file of a batch, or read a listing',
    )
    actions = inspect.add_subparsers(dest='action', required=True)
    listed = actions.add_parser(
        'import', help='make the save file of a batch from a listing'
    )
    listed.add_argument('--listing', type=Path, required=True)
    listed.add_argument('--batch', type=Path, required=True)
    scanned = actions.add_parser(
        'scan', help='make the save file of a batch from a walk of a folder'
    )
    scanned.add_argument('--root', type=Path, required=True)
    scanned.add_argument('--batch', type=Path, required=True)
    status = actions.add_parser(
        'status', help='print the state of the save file of a batch'
    )
    status.add_argument('--batch', type=_batch, required=True)
    node = actions.add_parser(
        'node', help='print the records of a listed folder and below it'
    )
    _add_listing(node)
    node.add_argument('--path', required=True)
    node.add_argument('--texts', type=Path, help=TEXTS_HELP)
    node.add_argument('--skip', type=_skip, default=0, help=SKIP_HELP)
    has = actions.add_parser(
        'has', help='find the folders of a show or a film by its name'
    )
    _add_listing(has)
    title = has.add_mutually_exclusive_group(required=True)
    title.add_argument('--show')
    title.add_argument('--film')
    has.add_argument('--year', type=int)
    streams = actions.add_parser('streams', help=STREAMS_HELP)
    streams.add_argument('--batch', type=_batch, required=True)
    streams.add_argument('--out', type=Path, required=True)
    _add_scope(streams)
    streams.add_argument('--root', type=Path, help=ROOT_HELP)
    streams.add_argument(
        '--reader', default='/usr/bin/mediainfo', help=READER_HELP
    )
    crc32 = actions.add_parser('crc32', help=CRC32_HELP)
    _add_listing(crc32)
    crc32.add_argument('--out', type=Path, required=True, help=CRC32_OUT_HELP)
    _add_scope(crc32)
    crc32.add_argument('--root', type=Path, help=COPY_ROOT_HELP)
    texts = actions.add_parser('texts', help=COPY_HELP)
    _add_listing(texts)
    texts.add_argument('--out', type=Path, required=True, help=COPY_OUT_HELP)
    texts.add_argument('--root', type=Path, help=COPY_ROOT_HELP)
    lookup = commands.add_parser(
        'lookup', help='store or print the TMDb facts of a show or a film'
    )
    asks = lookup.add_subparsers(dest='action', required=True)
    take = asks.add_parser(
        'take', help='store a website answer of TMDb facts in the cache'
    )
    take.add_argument('--answer', type=Path, required=True)
    take.add_argument('--cache', type=Path, help=CACHE_HELP)
    take.add_argument(
        '--replace',
        action='store_true',
        help='store the answer in place of the entry of another title',
    )
    for name in LOOKUP_KINDS:
        read = asks.add_parser(
            name, help=f'print the TMDb facts of a {name} from the cache'
        )
        title = read.add_mutually_exclusive_group(required=True)
        title.add_argument('--id', type=int)
        title.add_argument('--name')
        read.add_argument('--year', type=int)
        if name == 'show':
            read.add_argument('--season', type=int)
        read.add_argument('--cache', type=Path, help=CACHE_HELP)
    pin = asks.add_parser(
        'pin', help='pin a name of a show or a film to its TMDb id'
    )
    pin.add_argument('--kind', choices=PIN_KINDS, required=True)
    pin.add_argument('--name', required=True)
    target = pin.add_mutually_exclusive_group(required=True)
    target.add_argument('--id', type=int)
    target.add_argument(
        '--remove', action='store_true', help='remove the pin of the name'
    )
    pin.add_argument(
        '--replace',
        action='store_true',
        help='pin the id in place of another id of the name',
    )
    pin.add_argument('--cache', type=Path, help=CACHE_HELP)
    prune = asks.add_parser(
        'prune', help='print or remove each entry past its date'
    )
    prune.add_argument(
        '--real', action='store_true', help='remove the files of the entries'
    )
    prune.add_argument('--cache', type=Path, help=CACHE_HELP)
    identify = commands.add_parser(
        'identify',
        help='identify arrival folders by the save file and the TMDb cache',
    )
    _add_arrivals(identify)
    add = commands.add_parser(
        'add', help='plan the addition of arrival folders to a library'
    )
    add.add_argument(
        '--plan',
        '--dryrun',
        action='store_true',
        required=True,
        help='write and print the plan; change no file of the library',
    )
    add.add_argument('--out', type=Path, required=True, help='the plan folder')
    add.add_argument(
        '--streams',
        type=Path,
        help='the stream table of the arrival files, in the form of plan',
    )
    add.add_argument(
        '--damage',
        type=Path,
        help='the damage record of the arrival files, in the form of plan',
    )
    add.add_argument(
        '--crc32',
        type=Path,
        help='the CRC32 table of the arrival files, in the form of plan',
    )
    add.add_argument(
        '--verified-on',
        type=_date,
        help='the date of the CRC32 test, which --crc32 needs',
    )
    add.add_argument('--catalog', type=Path, help=ADD_CATALOG_HELP)
    _add_arrivals(add)
    tidy = commands.add_parser('tidy', help=TIDY_HELP)
    tidy.add_argument(
        'folder', help='the show or film folder, such as shows/x or movies/x'
    )
    tidy.add_argument('--batch', type=_batch, required=True, help=LIBRARY_HELP)
    tidy.add_argument('--cache', type=Path, help=CACHE_HELP)
    tidy.add_argument('--texts', type=Path, help=TIDY_TEXTS_HELP)
    tidy.add_argument(
        '--titles', choices=('held', 'database'), help=TITLES_HELP
    )
    tidy.add_argument(
        '--codes', choices=('held', 'first', 'all'), help=CODES_HELP
    )
    tidy.add_argument('--out', type=Path, required=True, help=TIDY_OUT_HELP)
    commands.add_parser('skill', help='print the guide for an agent')
    return parser


class _CommandParser(ArgumentParser):
    """A parser that prints its usage error in the escape form.

    `add_subparsers` gives each command the class of its parent parser.
    """

    def error(self, message: str) -> NoReturn:
        """Print the usage and `message` in its escape form, and exit
        with 2."""
        super().error(escaped(message))


class _SingleUse(Action):
    """An option that a command line gives at most 1 time."""

    def __call__(
        self,
        parser: ArgumentParser,
        namespace: Namespace,
        values: Path | SaveFile,
        option_string: str | None = None,
    ) -> None:
        """Store the value of the option.

        Raises
        ------
        ArgumentError
            The command line gives the option again.
        """
        if getattr(namespace, self.dest) is not None:
            raise ArgumentError(
                self, 'given more than once; give the option 1 time'
            )
        setattr(namespace, self.dest, values)


def _add_listing(command: ArgumentParser) -> None:
    """Add the options `--listing` and `--batch`, of which a call gives
    one."""
    listed = command.add_mutually_exclusive_group(required=True)
    listed.add_argument('--listing', type=Path)
    listed.add_argument(
        '--batch',
        type=_batch,
        dest='listing',
        metavar='BATCH',
        help=BATCH_HELP,
    )


def _add_scope(command: ArgumentParser) -> None:
    """Add the option `--path`, which limits a run to listed folders."""
    command.add_argument(
        '--path',
        action='append',
        default=[],
        dest='folders',
        help=SCOPE_HELP,
    )


def _add_arrivals(command: ArgumentParser) -> None:
    """Add the arrival folders, the save file, the cache, the root, and the
    rule flags of 1 folder to `command`."""
    command.add_argument('folders', nargs='+', type=Path, metavar='folder')
    command.add_argument(
        '--batch', type=_batch, required=True, help=LIBRARY_HELP
    )
    command.add_argument('--cache', type=Path, help=CACHE_HELP)
    command.add_argument('--root', type=Path, help=ROOT_HELP)
    command.add_argument('--id', type=int, dest='tmdb', help=ID_HELP)
    command.add_argument('--label', type=_value, help=LABEL_HELP)
    command.add_argument(
        '--replace',
        action='store_true',
        help=(
            'Take the place of the film folder that holds the title; the plan '
            'moves that folder to _removed/.'
        ),
    )
    command.add_argument(
        '--custom-collection',
        dest='collection',
        type=_value,
        help=COLLECTION_HELP,
    )
    command.add_argument('--order', type=_value, help=ORDER_HELP)
    command.add_argument('--type', choices=KINDS, dest='kind', help=TYPE_HELP)


def _batch(text: str) -> SaveFile:
    """Return the save file at the path `text`."""
    return SaveFile(Path(text))


def _scope(text: str) -> str:
    """Return a scope folder without a trailing slash.

    Raises
    ------
    ArgumentTypeError
        The scope is empty.
    """
    folder = text.rstrip('/')
    if not folder:
        raise ArgumentTypeError('scope is empty')
    return folder


def _skip(text: str) -> int:
    """Return the count of records that `inspect node` skips.

    Raises
    ------
    ArgumentTypeError
        The text is no count of 0 or more.
    """
    if not (text.isascii() and text.isdigit()):
        raise ArgumentTypeError(f'skip is no count of 0 or more: {text!r}')
    return int(text)


def _value(text: str) -> str:
    """Return a flag value that is not empty.

    Raises
    ------
    ArgumentTypeError
        The value is empty.
    """
    if not text:
        raise ArgumentTypeError('the value is empty')
    return text


def _date(text: str) -> str:
    """Return a date of the calendar in the form `2001-02-03`.

    Raises
    ------
    ArgumentTypeError
        The text is no date of the calendar in that form.
    """
    try:
        form = date.fromisoformat(text).isoformat()
    except ValueError:
        form = None
    if form != text:
        raise ArgumentTypeError(
            'no date of the calendar in the form 2001-02-03: '
            f'{escaped(repr(text))}; give the date of the CRC32 test in '
            'that form'
        )
    return text


def _plan(arguments: Namespace) -> int:
    """Write the plan and print its counts, or report a stop without a
    traceback."""
    inputs = {name: getattr(arguments, name) for name in PLAN_INPUTS}
    try:
        library = write_plan(
            **inputs, verified_on=arguments.verified_on, out=arguments.out
        )
    except PLAN_STOPS as stop:
        _print_stop(stop)
        return 1
    _print_plan(library, arguments.out)
    return 0


def _print_stop(stop: Exception) -> None:
    """Print the text of the stop of a plan, then each note of it on a
    line of its own: a line for the catalog, or the plan folder that
    stays."""
    _print(f'plan stopped: {stop}')
    for line in getattr(stop, '__notes__', ()):
        _print(line)


def _print_plan(library: Library, out: Path) -> None:
    """Print the plan folder `out`, the count of the rows and of each
    action, the count of the actor namesakes and of the rulings, and the
    notes of `library`."""
    counts = Counter(row.action for row in library.rows)
    _print(f'plan written to {out}')
    _print(f'rows: {len(library.rows)}')
    for action, count in counts.items():
        _print(f'{action}: {count}')
    if library.actor_namesakes:
        _print(f'actor namesakes: {len(library.actor_namesakes)}')
    _print(f'rulings: {len(library.rulings)}')
    for note in library.notes:
        _print(note)


def _print(line: str) -> None:
    """Print one line as it comes, in the form that `escaped` gives."""
    print(escaped(line), flush=True)


def _check(arguments: Namespace) -> int:
    """Check the plan table and print each note and each problem, or
    report a stop without a traceback."""
    try:
        check = check_plan(
            arguments.listing,
            arguments.plan,
            arguments.preview,
            arguments.catalog,
            arguments.library,
        )
        notes = check.notes
        problems = check.problems
    except CHECK_STOPS as stop:
        _print(f'check stopped: {stop}')
        return 1
    for line in [*notes, *problems]:
        _print(line)
    if problems:
        found = counted(len(problems), 'problem')
        _print(f'check failed: {found}')
        return 1
    rows = table_lines(arguments.plan)
    checked = counted(len(rows), 'row')
    _print(f'check passed: {checked}')
    return 0


def _inspect(arguments: Namespace) -> int:
    """Run one inspect action and print its lines, or report a stop without
    a traceback."""
    if arguments.action == 'node':
        return _node(arguments)
    if arguments.action == 'has':
        return _has(arguments)
    if arguments.action == 'streams':
        return _streams(arguments)
    if arguments.action == 'crc32':
        return _crc32(arguments)
    if arguments.action == 'texts':
        return _texts(arguments)
    try:
        lines = _inspect_lines(arguments)
    except CHECK_STOPS as stop:
        _print(f'inspect stopped: {stop}')
        return 1
    for line in lines:
        _print(line)
    return 0


def _node(arguments: Namespace) -> int:
    """Print the records of `inspect node`, or report a stop without a
    traceback."""
    try:
        records = node_records(
            arguments.listing, arguments.texts, arguments.path, arguments.skip
        )
    except CHECK_STOPS as stop:
        _print(f'inspect stopped: {stop}')
        return 1
    for fields in records:
        print_fields(fields)
    return 0


def _has(arguments: Namespace) -> int:
    """Print the records of `inspect has`, or report a stop without a
    traceback."""
    try:
        held = holdings(
            arguments.listing, arguments.show, arguments.film, arguments.year
        )
        records = held.records
    except CHECK_STOPS as stop:
        _print(f'inspect stopped: {stop}')
        return 1
    for fields in records:
        print_fields(fields)
    return 0 if held.found else 1


def _streams(arguments: Namespace) -> int:
    """Write the streams table and print each line of the run as it comes,
    or report a stop without a traceback."""
    try:
        scan_streams(
            arguments.batch,
            arguments.root,
            arguments.out,
            arguments.folders,
            arguments.reader,
            _print,
        )
    except KeyboardInterrupt:
        _print(_INTERRUPTED)
        return 1
    except CHECK_STOPS as stop:
        _print(f'inspect stopped: {stop}')
        return 1
    return 0


def _crc32(arguments: Namespace) -> int:
    """Write the CRC32 table and print each line of the run as it comes, then
    the options of `plan` for the table, or report a stop without a
    traceback. Return 1 when a video got no row."""
    try:
        missing = scan_crc32(
            arguments.listing,
            arguments.root,
            arguments.out,
            arguments.folders,
            _print,
        )
    except KeyboardInterrupt:
        _print(_INTERRUPTED)
        return 1
    except CHECK_STOPS as stop:
        _print(f'inspect stopped: {stop}')
        return 1
    _print(_plan_options(arguments.out))
    return 1 if missing else 0


def _plan_options(out: Path) -> str:
    """Return the line of the options of `plan` for the CRC32 table `out`,
    each with its value as 1 word quoted for a shell: the table, and the date
    of the run in the local time zone. A note replaces a line that a shell
    can split."""
    today = date.today().isoformat()
    options = join([f'--crc32={out}', f'--verified-on={today}'])
    if _splits(options):
        return (
            'note: --out holds a backslash or a hidden character: inspect '
            'crc32 prints no options of plan'
        )
    return f'options of plan: {options}'


def _splits(line: str) -> bool:
    """Return whether a shell can split a quoted word of `line`, or a hidden
    character of it does not print: a shell can read a backslash inside
    single quotes as an escape."""
    return '\\' in line or escaped(line) != line


def _texts(arguments: Namespace) -> int:
    """Copy the text files and print each line of the run as it comes, or
    report a stop without a traceback. Return 1 when a file got no copy."""
    try:
        refused = copy_texts(
            arguments.listing, arguments.root, arguments.out, _print
        )
    except KeyboardInterrupt:
        _print(
            'inspect stopped: an interrupt from the keyboard; run the command '
            'again, with another --out when the folder exists'
        )
        return 1
    except (*CHECK_STOPS, DriveRefusal) as stop:
        _print(f'inspect stopped: {stop}')
        return 1
    return 1 if refused else 0


def _inspect_lines(arguments: Namespace) -> list[str]:
    """Run one inspect action and return the lines that it prints."""
    if arguments.action == 'status':
        return arguments.batch.status
    if arguments.action == 'scan':
        save_file, skipped = scan_root(arguments.root, arguments.batch)
        skips = [f'skipped: {len(skipped)}', *skipped]
    else:
        save_file = import_listing(arguments.listing, arguments.batch)
        skips = []
    return [
        f'save file written to {arguments.batch}',
        f'files: {len(save_file.files)}',
        f'folders: {len(save_file.folders)}',
        *skips,
    ]


def _lookup(arguments: Namespace) -> int:
    """Run one lookup action and print its lines, or report a stop without
    a traceback. Write each `skipped:` line of the cache to the standard
    error."""
    try:
        cache = _cache(arguments.cache)
    except CHECK_STOPS as stop:
        _print(f'lookup stopped: {stop}')
        return 1
    try:
        lines = _lookup_lines(cache, arguments)
    except Miss as miss:
        for line in miss.lines:
            print_record(line)
        return 1
    except CHECK_STOPS as stop:
        _print(f'lookup stopped: {stop}')
        return 1
    finally:
        _print_skipped(cache)
    for line in lines:
        print_record(line)
    return 0


def _cache(folder: Path | None) -> Cache:
    """Return the cache in `folder`, or the default cache without one.

    Raises
    ------
    ValueError
        The home folder of the default cache is unknown.
    """
    now = datetime.now(UTC)
    if folder is None:
        try:
            return Cache.default(now)
        except RuntimeError:
            raise ValueError(_NO_HOME) from None
    return Cache(folder, now)


def _lookup_lines(cache: Cache, arguments: Namespace) -> list[str]:
    """Run one lookup action on `cache` and return the lines that it
    prints."""
    if arguments.action in LOOKUP_KINDS:
        return _read(cache, arguments)
    if arguments.action == 'prune':
        return cache.prune(arguments.real)
    if arguments.action == 'pin':
        return _pin(cache, arguments)
    return cache.take(arguments.answer, arguments.replace)


def _read(cache: Cache, arguments: Namespace) -> list[str]:
    """Return the records of the title that a read action names, after
    the `pin` record of a name that a pin answers."""
    kind = LOOKUP_KINDS[arguments.action]
    ident = arguments.id
    if arguments.name is not None:
        ident = cache.find(kind, arguments.name, arguments.year)
    lines = cache.read(kind, ident, getattr(arguments, 'season', None))
    return [*cache.pinned, *lines]


def _pin(cache: Cache, arguments: Namespace) -> list[str]:
    """Return the record of the pin that a pin action sets or removes."""
    kind = PIN_KINDS[arguments.kind]
    if arguments.remove:
        return cache.unpin(kind, arguments.name)
    return cache.pin(kind, arguments.name, arguments.id, arguments.replace)


def _identify(arguments: Namespace) -> int:
    """Print the records, the questions and the notes of each arrival
    folder, then the rule table of each folder without a question, or report
    a stop without a traceback. Write each `skipped:` line of the cache to
    the standard error."""
    identified = _identified(arguments, 'identify')
    if identified is None:
        return 1
    cache, found = identified
    for identity in found:
        for fields in identity.records:
            print_fields(fields)
        if identity.cut_note:
            _print(identity.cut_note)
        if identity.hand_note:
            _print(identity.hand_note)
        if identity.symbol_note:
            _print(identity.symbol_note)
        if identity.title_note:
            print_fields(identity.title_note)
        if identity.long_note:
            print_fields(identity.long_note)
    tables = [identity.table for identity in found if identity.table]
    for table in tables:
        _print('')
        for line in table.splitlines():
            _print(line)
    _print_skipped(cache)
    return 1 if any(identity.questions for identity in found) else 0


def _identified(
    arguments: Namespace, command: str
) -> tuple[Cache, list[Identity]] | None:
    """Return the cache and the identity of each arrival folder of
    `arguments`, or print the stop of `command` and return None."""
    keys = {
        key: getattr(arguments, key)
        for key in FLAG_KEYS
            if getattr(arguments, key) is not None
    }  # fmt: skip
    if len(arguments.folders) > 1 and (
        keys or arguments.kind or arguments.replace
    ):
        _print(
            f'{command} stopped: a flag needs 1 folder; edit the rule table '
            'for several'
        )
        return None
    try:
        cache = _cache(arguments.cache)
        found = identities(
            arguments.batch,
            arguments.folders,
            cache,
            keys,
            arguments.kind,
            arguments.root,
            replace=arguments.replace,
        )
    except CHECK_STOPS as stop:
        _print(f'{command} stopped: {stop}')
        return None
    return cache, found


def _print_skipped(cache: Cache) -> None:
    """Write each `skipped:` line of `cache` once to the standard error,
    in the form that `escaped` gives."""
    for line in dict.fromkeys(cache.skipped):
        sys.stderr.write(f'{escaped(line)}\n')


def _add(arguments: Namespace) -> int:
    """Print the records and the questions of each arrival folder; without
    a question, write the plan of the addition and print it. Write each
    `skipped:` line of the cache to the standard error."""
    identified = _identified(arguments, 'add')
    if identified is None:
        return 1
    cache, found = identified
    arrivals = [Arrival(identity, found) for identity in found]
    for arrival in arrivals:
        for fields in arrival.records:
            print_fields(fields)
    _print_skipped(cache)
    asking = [arrival for arrival in arrivals if arrival.questions]
    if not asking:
        return _add_plan(arguments, found)
    noun = 'arrival' if len(asking) == 1 else 'arrivals'
    _print(
        f'add stopped: {len(asking)} {noun} with a question; no plan written'
    )
    return 1


def _add_plan(arguments: Namespace, found: list[Identity]) -> int:
    """Write the plan of the addition of the arrivals `found` and print it,
    or report a stop without a traceback. Each identity of `found` holds
    the root folder of the call. The note of each arrival without a placed
    video, the note of the removed text files with a web address in their
    names, and the symbol note of each identity follow the plan. A call
    without a streams file prints a note. The lines of `_next_commands` come
    last. A note replaces them when a line holds a backslash or a hidden
    character (`_splits`)."""
    try:
        inputs = AdditionInputs(
            streams=arguments.streams,
            damage=arguments.damage,
            crc32=arguments.crc32,
            catalog=arguments.catalog,
            verified_on=arguments.verified_on,
        )
        addition = Addition(arguments.batch, found, found[0].root, inputs)
        library = plan_addition(addition, arguments.out)
        for line in addition.skipped:
            _print(line)
        _print_plan(library, arguments.out)
    except PLAN_STOPS as stop:
        _print_stop(stop)
        return 1
    for fields in addition.unplaced_notes(library.rows):
        print_fields(fields)
    if library.web_text_note:
        _print(library.web_text_note)
    for identity in found:
        if identity.symbol_note:
            _print(identity.symbol_note)
    if arguments.streams is None:
        _print(
            'note: no --streams file: the plan holds no stream facts; make '
            'the table with inspect streams --path <listed arrival>, and '
            '--root <folder> for an import, then run add again with '
            '--streams <file> and a new --out'
        )
    commands = _next_commands(arguments.out, found[0].root)
    if any(map(_splits, commands)):
        _print(
            'note: --out or the root holds a backslash or a hidden '
            'character: add prints no next command'
        )
    else:
        for line in commands:
            _print(line)
    return 0


def _next_commands(out: Path, root: Path) -> list[str]:
    """Return the `check`, `preflight`, and dry `apply` command lines of
    the plan in the folder `out` on the root folder `root`. Each option
    and its value form 1 word quoted for a shell, so that a path that
    starts with `-` stays a value, and `<journal>` holds the value of
    `--journal`."""
    files = [
        f'--listing={out / "listing.tsv"}',
        f'--plan={out / "plan.tsv"}',
    ]
    catalog = f'--catalog={out / "catalog.toml"}'
    drive = [*files, f'--root={root}', '--journal=<journal>', catalog]
    options = {
        'check': [*files, catalog],
        'preflight': drive,
        'apply': drive,
    }
    return [
        join(['video-library', command, *words])
        for command, words in options.items()
    ]


def _tidy(arguments: Namespace) -> int:
    """Write the files of the tidy of 1 library folder, or report a stop
    without a traceback. Print the `plan` command only when the plan of
    the catalog does not stop, because that `plan` stops with the same
    text. Write each `skipped:` line of the cache to the standard error."""
    try:
        cache = _cache(arguments.cache)
        tidy = _folder_tidy(arguments, cache)
        tidy.write(arguments.out)
        _print_skipped(cache)
        if tidy.question:
            _print_question(tidy.question)
            return 0
        for fields in tidy.records:
            print_fields(fields)
        _print(f'files: {tidy.counts["file"]}')
        _print(f'rulings: {tidy.counts["ruling"]}')
        _print(f'case-only names: {tidy.case_only_count}')
        _print(f'renamed: {tidy.renamed_count}')
        if tidy.note:
            _print(tidy.note)
        if tidy.entries_note:
            _print(tidy.entries_note)
        for note in (
            *tidy.title_notes,
            *tidy.long_name_notes,
            *tidy.symbol_notes,
            *tidy.layout_notes,
            *tidy.whole_title_notes,
            *tidy.code_notes,
            *tidy.actor_notes,
            *tidy.image_notes,
        ):
            _print(note)
        for note in tidy.part_notes:
            _print_question(note)
        _print(TIDY_NOTE)
        if not tidy.note:
            _print(_plan_command(arguments.out))
    except CHECK_STOPS as stop:
        _print(f'tidy stopped: {stop}')
        return 1
    return 0


def _folder_tidy(arguments: Namespace, cache: Cache) -> Tidy | FilmTidy:
    """Return the tidy of the folder of `arguments` with the TMDb cache
    `cache`.

    Raises
    ------
    ValueError
        `--titles` or `--codes` stands beside a film folder.
    """
    folder, batch = arguments.folder, arguments.batch
    titles, codes = arguments.titles, arguments.codes
    if folder.partition('/')[0] != 'movies':
        texts = arguments.texts
        read_text = None if texts is None else TextCopies(texts).read
        return Tidy(
            folder,
            batch,
            cache,
            read_text=read_text,
            titles=titles,
            codes=codes or 'held',
        )
    for word, choice in (('title', titles), ('code', codes)):
        if choice:
            raise ValueError(
                f'--{word}s is for a show, and a film has no episode {word}: '
                f'run tidy on {escaped(folder)} again without --{word}s'
            )
    return FilmTidy(folder, batch, cache)


def _print_question(line: str) -> None:
    """Print the question or the note `line` of a tidy: its text, then its
    fields after tabs, each in the form that `escaped` gives."""
    print('\t'.join(map(escaped, line.split('\t'))), flush=True)


def _plan_command(out: Path) -> str:
    """Return the `plan` command line of the files of a tidy in the folder
    `out`, each option with its value as 1 word quoted for a shell, so that
    a path that starts with `-` stays a value: the placeholder `<texts>`
    for `--texts`, the date of the run in the local time zone for
    `--verified-on`, and the new plan folder `plan` in `out`."""
    files = [f'--{option}={out / name}' for option, name in PLAN_FILES.items()]
    today = date.today().isoformat()
    return join(
        ['video-library', 'plan', *files, '--texts=<texts>']
        + [f'--verified-on={today}', f'--out={out / "plan"}']
    )


def _drive(arguments: Namespace) -> int:
    """Run one drive command, and report a stop without a traceback."""
    try:
        return _drive_command(arguments)
    except STOPS as stop:
        _print(f'run stopped: {stop}')
        return 1


def _drive_command(arguments: Namespace) -> int:
    """Check the plan of one drive command, and run the command."""
    command = arguments.command
    if command in CHECKED:
        try:
            check = check_plan(
                arguments.listing,
                arguments.plan,
                arguments.preview,
                arguments.catalog,
                arguments.library,
            )
            notes = check.notes
            problems = check.problems
        except ValueError as stop:
            _print(f'check stopped: {stop}')
            return 1
        for note in notes:
            _print(note)
        if problems:
            return _report(problems, 'check', '')
    inputs = [getattr(arguments, name) for name in DRIVE_INPUTS]
    scope = getattr(arguments, 'scope', None) or ''
    with ExitStack() as stack:
        # The clause below takes a ValueError of the start, not of the run.
        try:
            run = stack.enter_context(drive_run(*inputs, scope=scope))
        except ValueError as stop:
            _print(f'run stopped: {stop}')
            return 1
        return _run_command(run, arguments, scope)


def _run_command(run: DriveRun, arguments: Namespace, scope: str) -> int:
    """Run one drive command on `run`, whose scope is `scope`, and print
    its lines and its summary."""
    command = arguments.command
    real = getattr(arguments, 'real', False)
    if scope and not run.step_count:
        _print(f'scope selects no row: {scope}')
        return 1
    if command == 'preflight':
        return _report(
            run.failures, 'preflight', counted(run.step_count, 'step')
        )
    if command == 'verify':
        return _verify(run)
    if command == 'delete':
        return _delete(run, real)
    if real and command == 'apply':
        return _apply(run, arguments.journal)
    count = _print_steps(getattr(run, command)(real=real))
    if not real:
        _print(f'dry run: {counted(count, "step")}, nothing changed')
        return 0
    _print(f'{command} done: {counted(count, "step")}')
    return 0


def _apply(run: DriveRun, journal: Path) -> int:
    """Take the steps of a real run, and verify the done rows after it. A
    stop names `undo` with the `journal` of the run, as 1 option word quoted
    for a shell, unless the journal is not the file of the run any more."""
    failures = run.failures
    if failures:
        for failure in failures:
            _print(failure)
        found = counted(len(failures), 'problem')
        _print(f'run not started: {found}')
        return 1
    try:
        count = _print_steps(run.apply(real=True))
    except STOPS as stop:
        _print(f'run stopped: {stop}')
        if run.journal_unchanged:
            _print(
                'to reverse the steps in the journal, run undo with '
                + join([f'--journal={journal}'])
            )
        _verify(run)
        return 1
    _print(f'run done: {counted(count, "step")}')
    return _verify(run)


def _delete(run: DriveRun, real: bool) -> int:
    """List the delete rows, and delete their files in a real run."""
    deletions = run.deletions
    for line in deletions:
        _print(line)
    failures = run.delete_failures
    if failures:
        found = counted(len(failures), 'problem')
        _print(f'delete not started: {found}')
        return 1
    _print('delete has no undo.')
    if not real:
        listed = counted(len(deletions), 'file')
        _print(f'dry run: {listed}, nothing changed')
        return 0
    count = _print_steps(run.delete())
    _print(f'delete done: {counted(count, "file")}')
    return 0


def _print_steps(lines: Iterator[str]) -> int:
    """Print each line of a run as it comes, and return their count."""
    count = 0
    for count, line in enumerate(lines, start=1):
        _print(line)
    return count


def _verify(run: DriveRun) -> int:
    """Print each verify problem, or the count of the verified rows."""
    problems = run.verify_problems
    for problem in problems:
        _print(problem)
    if problems:
        found = counted(len(problems), 'problem')
        _print(f'verify failed: {found}')
        return 1
    _print(f'verify passed: {counted(run.done_count, "row")}')
    return 0


def _report(problems: list[str], name: str, summary: str) -> int:
    """Print each problem and the summary of one check."""
    for problem in problems:
        _print(problem)
    if problems:
        found = counted(len(problems), 'problem')
        _print(f'{name} failed: {found}')
        return 1
    _print(f'{name} passed' + (f': {summary}' if summary else ''))
    return 0

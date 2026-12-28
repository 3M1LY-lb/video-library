"""The functions of the tool: write a plan, and check a plan."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from importlib.resources import files
from os.path import lexists, realpath
from pathlib import Path

from .addition import Addition
from .apply import DriveRun
from .batch import ListingFile, SaveFile
from .catalog import Catalog
from .check import PlanCheck, resolve_preview
from .controls import escaped
from .crc32_scan import Crc32Scan
from .drive import Drive
from .files import PlanFolder, TextCopies, catalog_text, table_lines
from .health import Crc32Table, DamageRecord
from .identity import known_root
from .library import Library
from .listing import DriveListing, Listing
from .paths import read_path
from .plan_rows import PlanRows, table_rows
from .reading import DriveScan, RootFolder
from .records import page
from .report import (
    disagreements_text,
    plan_table,
    plan_text,
    rows_of,
    rulings_text,
)
from .standing import Standing
from .stream_scan import StreamScan
from .streams import CRC32_WRITERS, StreamTable, trusted_lines
from .text_copy import TextCopy
from .tree import (
    Holdings,
    LibraryTree,
)
from .video_scope import VideoScope
from .wholefile import SHOWN_PATH, shown


def write_plan(
    listing: Path | SaveFile,
    streams: Path,
    damage: Path,
    crc32: Path,
    texts: Path,
    catalog: Path,
    verified_on: str,
    out: Path,
) -> Library:
    """Write the plan files and the preview tree for one drive.

    Parameters
    ----------
    listing
        The drive listing: kind, size and path per line. A save file
        gives the listed paths of its batch in its place.
    streams
        The stream table of the video files, which only the account of the
        run owns and can write.
    damage
        The damage record.
    crc32
        The table of the CRC32 test results, which only the account of the
        run owns and can write.
    texts
        The folder of copies of the small text files of the drive.
    catalog
        The catalog of rules and rulings.
    verified_on
        The date of the CRC32 test.
    out
        The plan folder.

    Returns
    -------
    Library
        The planned library.
    """
    library = Library(
        _listed(listing),
        Catalog(catalog_text(catalog)),
        StreamTable(trusted_lines(streams)),
        DamageRecord(table_lines(damage)),
        Crc32Table(trusted_lines(crc32, stop=CRC32_WRITERS), crc32),
        TextCopies(texts).read,
        verified_on,
    )
    _write_plan(library, out, {})
    return library


def _listed(listing: Path | SaveFile) -> DriveListing:
    """Return the listed paths of a save file, or of the listing at a
    path."""
    if isinstance(listing, SaveFile):
        return listing
    return Listing(table_lines(listing))


def _write_plan(
    library: Library, out: Path, inputs: dict[str, str], new: bool = False
) -> None:
    """Write the plan files of `library`, the text of each input file of
    `inputs` by its name, and the preview tree into the plan folder
    `out`, which must not exist yet when `new` is true."""
    PlanFolder(out).write(
        {
            'plan.tsv': plan_table(library.rows),
            'PLAN.txt': plan_text(library.rows),
            'RULINGS.txt': rulings_text(library.rulings, library.ruled),
            'DISAGREEMENTS.txt': disagreements_text(
                library.disagreements,
                library.overrides,
                library.cleared_suspects,
                library.crc32_dates,
            ),
            **inputs,
        },
        preview=library.created,
        new=new,
    )


def plan_addition(addition: Addition, out: Path) -> Library:
    """Write the plan of an addition, with the listing and the catalog that
    make it, into a plan folder.

    Parameters
    ----------
    addition
        The addition of the arrival folders.
    out
        The plan folder.

    Returns
    -------
    Library
        The planned library.

    Raises
    ------
    OSError
        A walk, a read, the make of the plan folder, or the write fails.
        A failed write removes its files, and then the plan folder when it
        is empty. A note of the error names a folder that stays.
    ValueError
        `out` exists, lies in the root, or holds it, or a walk, a read, a
        listing line, the catalog or the plan refuses.
    """
    _check_new_folder(out, addition.root, 'plan folder')
    listing = Listing(addition.listing)
    # A line that a joined name forges stops here, before any use.
    _ = listing.rows
    library = Library(
        listing,
        Catalog(addition.catalog),
        addition.streams,
        addition.damage,
        addition.crc32,
        addition.read_text,
        addition.verified_on,
    )
    addition.check_rows(library.rows)
    inputs = {
        'listing.tsv': ''.join(f'{line}\n' for line in addition.listing),
        'catalog.toml': addition.catalog,
    }
    _write_plan(library, out, inputs, new=True)
    return library


def _check_new_folder(out: Path, root: Path, noun: str) -> None:
    """Refuse an `--out` that exists, lies in the root folder `root`, also
    by another name, or holds it. `noun` names the folder in the way out."""
    folder, real_root = Path(realpath(out)), Path(realpath(root))
    if folder.is_relative_to(real_root) or real_root.is_relative_to(folder):
        raise ValueError(
            f'--out lies in the root or holds it: {escaped(str(out))}; give '
            f'a {noun} outside the root'
        )
    with RootFolder(str(real_root)) as opened:
        if opened.holds(folder):
            raise ValueError(
                '--out lies in the root by another name: '
                f'{shown(str(out), SHOWN_PATH)}; give a {noun} outside '
                'the library'
            )
    if lexists(out):
        raise ValueError(
            f'--out exists: {escaped(str(out))}; give a new folder'
        )


def check_plan(
    listing: Path | SaveFile,
    plan: Path,
    preview: Path | None = None,
    catalog: Path | None = None,
    library: SaveFile | None = None,
) -> PlanCheck:
    """Return the check of the plan table against its listing.

    Parameters
    ----------
    listing
        The drive listing that the plan covers, or the save file of its
        batch.
    plan
        The plan table, `plan.tsv`, beside its `preview` folder.
    preview
        The preview folder of another plan, which the `INFO.yaml` cover
        test reads after the own `preview` folder. None reads the own
        folder alone.
    catalog
        The catalog that the plan read. The `INFO.yaml` cover test then
        also tests a video that a keep row leaves in its place when its
        rule places it in a Kodi library, and the check tests the kept
        entries of each `INFO.yaml` that the plan writes again. None
        leaves out each kept video and each kept entry.
    library
        The save file of the library. Its videos that the plan leaves in
        its folders then count for the width test, the tests of video stems
        and stacks, and the subtitle names. None counts the videos of the
        plan alone.

    Returns
    -------
    PlanCheck
        The check. Its problems refuse the plan, and its notes do not.

    Raises
    ------
    IsADirectoryError
        `plan` is a folder.
    OSError
        A table or the catalog cannot be read.
    ValueError
        The listing reader refuses the listing, `SaveFile` refuses the save
        file, a table or the catalog is not UTF-8, `Catalog` refuses the TOML
        text or a table of the catalog, `resolve_preview` refuses `preview`, or
        the save file of `library` cannot be read, is not valid, or lists
        no file below `shows/` or `movies/`.
    """
    if plan.is_dir():
        raise IsADirectoryError(
            f'plan table is a folder: use {plan / "plan.tsv"}'
        )
    own_preview = plan.parent / 'preview'
    second = None if preview is None else resolve_preview(preview, own_preview)
    rules: Catalog | None = None
    if catalog is not None:
        rules = Catalog(catalog_text(catalog))
        # `Catalog.parse` reads each table, so that a fault stops the check
        # of each plan, also of a plan without a keep row.
        rules.parse()
    drive = _listed(listing)
    option = '--batch' if isinstance(listing, SaveFile) else '--listing'
    lines = table_lines(plan)
    standing = None
    if library is not None:
        _read_library(library)
        standing = Standing(library, PlanRows(table_rows(lines)))
    return PlanCheck(
        drive, lines, own_preview, second, rules, option, standing
    )


def _read_library(library: SaveFile) -> None:
    """Read the save file of `--library`, so that a stop names the option.

    Raises
    ------
    ValueError
        The save file cannot be read, `SaveFile` refuses it, or it lists
        no file below `shows/` or `movies/`.
    """
    try:
        files = library.files
    except (OSError, ValueError) as error:
        raise ValueError(f'--library: {error}') from error
    if not any(read_path(listed.path.casefold()).top for listed in files):
        raise ValueError(
            f'--library: no file below shows/ or movies/: {library.name}; '
            'make the save file from the folder that holds shows/ and movies/'
        )


def import_listing(listing: Path, batch: Path) -> SaveFile:
    """Write a new save file of a listing.

    Parameters
    ----------
    listing
        The drive listing: kind, size and path per line.
    batch
        The save file of the batch, which does not exist yet.

    Returns
    -------
    SaveFile
        The save file, which holds the listed paths.

    Raises
    ------
    FileExistsError
        The save file exists.
    OSError
        The listing cannot be read, or the write fails.
    ValueError
        The listing reader refuses the listing, or an entry of the
        listing fails a check of the load of a save file.
    """
    save_file = SaveFile(batch)
    save_file.make(ListingFile(listing))
    return save_file


def scan_root(root: Path, batch: Path) -> tuple[SaveFile, list[str]]:
    """Write a new save file of a walk of a root folder.

    Parameters
    ----------
    root
        The root folder of the walk.
    batch
        The save file of the batch, which does not exist yet.

    Returns
    -------
    tuple
        The save file, which holds the listed paths, and the line of each
        entry that the walk leaves out.

    Raises
    ------
    FileExistsError
        The save file exists.
    OSError
        A call of the system fails on the root folder or below it, or the
        write fails.
    ValueError
        The save path is a symbolic link. The absolute path of the root
        folder holds a character that does not print. A name is not UTF-8
        or holds a control character, U+FFFE, or U+FFFF.
    """
    scan = DriveScan(str(root))
    save_file = SaveFile(batch)
    save_file.make(scan)
    return save_file, scan.skipped


def scan_streams(
    batch: SaveFile,
    root: Path | None,
    out: Path,
    folders: list[str],
    program: str,
    say: Callable[[str], None],
) -> None:
    """Write the streams table of the listed videos. The call gives this
    process a new, empty session keyring.

    Parameters
    ----------
    batch
        The save file, which lists the videos.
    root
        The root folder of the listed paths, for a save file without one.
    out
        The streams table, outside the root.
    folders
        The listed folders that hold the videos in scope, or none for each
        listed video.
    program
        The absolute path of `mediainfo`.
    say
        The function that prints 1 line.

    Raises
    ------
    OSError
        The root folder does not open, or a write fails.
    ValueError
        No root is known, an argument, the save file or the reader stops
        the run, or a video in scope has no row at the end.
    """
    known = known_root(batch.root, root)
    StreamScan(batch, known, out, folders, program, say).run()


def scan_crc32(
    listing: Path | SaveFile,
    root: Path | None,
    out: Path,
    folders: list[str],
    say: Callable[[str], None],
) -> int:
    """Write the CRC32 table of the listed videos whose names hold a CRC32
    value.

    Parameters
    ----------
    listing
        The drive listing, or a save file in its place.
    root
        The root folder of the listed paths, for a listing or a save file
        without one.
    out
        The CRC32 table, outside the root.
    folders
        The listed folders that hold the videos in scope, or none for each
        listed video.
    say
        The function that prints 1 line.

    Returns
    -------
    int
        The count of the videos in scope without a row.

    Raises
    ------
    OSError
        The listing cannot be read, the root folder does not open, or a
        write fails.
    ValueError
        No root is known, or an argument, the listing, the present table or
        3 failed reads in a row stop the run.
    """
    saved = isinstance(listing, SaveFile)
    known = known_root(listing.root if saved else None, root)
    scope = VideoScope(
        _listed(listing), 'save file' if saved else 'listing', folders
    )
    return Crc32Scan(scope, known, out, say).run()


def copy_texts(
    listing: Path | SaveFile,
    root: Path | None,
    out: Path,
    say: Callable[[str], None],
) -> int:
    """Copy the listed text files of a drive that `plan` can read into a new
    folder.

    Parameters
    ----------
    listing
        The drive listing, or a save file in its place.
    root
        The root folder of the listed paths, for a listing or a save file
        without one.
    out
        The new folder, outside the root.
    say
        The function that prints 1 line.

    Returns
    -------
    int
        The count of the text files that got no copy.

    Raises
    ------
    DriveRefusal
        The root folder does not open.
    OSError
        The listing cannot be read, or the new folder cannot be made.
    ValueError
        No root is known, `out` exists or lies in the root, the listing has
        a fault, or the disk does not have the space for the copies or gives
        no count of its free bytes. Another account owns the new folder or
        can use it, or the folder holds an entry. A write fails, or an
        interrupt from the keyboard comes during the copies.
    """
    saved = listing.root if isinstance(listing, SaveFile) else None
    known = known_root(saved, root)
    with Drive(known) as drive:
        listed = _listed(listing)
        # The work on a long listing comes before the tests of `out`.
        _ = listed.files
        text_copy = TextCopy(listed, drive, out, say)
        text_copy.check_space()
        _check_new_folder(out, known, 'folder')
        return text_copy.run()


@contextmanager
def drive_run(
    listing: Path, plan: Path, root: Path, journal: Path, scope: str = ''
) -> Iterator[DriveRun]:
    """Give a run of an approved plan against a drive root, for the length
    of a `with` block.

    Parameters
    ----------
    listing
        The drive listing, for the size of each old file.
    plan
        The plan table, `plan.tsv`, beside its `preview` folder.
    root
        The listed folder of the drive.
    journal
        The journal file, outside the drive.
    scope
        A new folder that limits the run, or '' for a full run.

    Yields
    ------
    DriveRun
        The run, which has taken no step yet.

    Raises
    ------
    DriveRefusal
        The root does not open.
    OSError
        The listing or the plan table cannot be read.
    RunStopped
        `DriveRun.check_start` refuses the run.
    ValueError
        The listing reader or the plan reader refuses its table.
    """
    files = Listing(table_lines(listing)).files
    rows = rows_of(table_lines(plan))
    with Drive(root) as drive:
        run = DriveRun(
            drive,
            rows,
            {listed.path: listed.size for listed in files},
            plan.parent / 'preview',
            journal,
            scope=scope,
        )
        run.check_start()
        yield run


def read_guide() -> str:
    """Return the guide for an agent that `video-library skill` prints.

    Returns
    -------
    str
        The text of the package file `SKILL.md` after its frontmatter,
        with no blank line at either end.
    """
    guide = files('video_library').joinpath('SKILL.md')
    text = guide.read_text(encoding='utf-8')
    return text.partition('\n---\n')[2].strip()


def node_records(
    listing: Path | SaveFile, texts: Path | None, path: str, skip: int
) -> list[list[str]]:
    """Return 1 part of the records of `inspect node` on a listed folder.

    Parameters
    ----------
    listing
        The drive listing, or a save file in its place.
    texts
        The folder of the text copies, or None.
    path
        The path of the folder, such as `shows/x`.
    skip
        The count of records before the part.

    Returns
    -------
    list[list[str]]
        The fields of each record of the part (`page`).

    Raises
    ------
    ValueError
        `path` is a side folder, the listing holds no folder at `path`, or
        the listing has a fault.
    """
    if path.removesuffix('/') in ('shows', 'movies'):
        raise ValueError(f'side folder {path}: give a folder below it')
    try:
        folder = _library_tree(listing, texts).node(path)
    except KeyError:
        raise ValueError(f'no listed folder {path}') from None
    return page(folder.records, skip)


def _library_tree(listing: Path | SaveFile, texts: Path | None) -> LibraryTree:
    """Return the library tree of the listed paths, with the reader of the
    text copies in `texts`, or without one."""
    reader = None if texts is None else TextCopies(texts).read
    return LibraryTree(_listed(listing), reader)


def holdings(
    listing: Path | SaveFile,
    show: str | None,
    film: str | None,
    year: int | None,
) -> Holdings:
    """Return the folders of the listed library with the name of a show or
    of a film.

    Parameters
    ----------
    listing
        The drive listing, or a save file in its place.
    show
        The name of a show, or None for a film.
    film
        The name of a film, or None for a show.
    year
        The year of the title, or None.

    Returns
    -------
    Holdings
        The matches and the candidates, with the file name of `listing` as
        their scope.

    Raises
    ------
    ValueError
        The listing has a fault.
    """
    library_tree = _library_tree(listing, None)
    if show is not None:
        return Holdings(library_tree, 'shows', show, year, listing.name)
    return Holdings(library_tree, 'movies', film, year, listing.name)

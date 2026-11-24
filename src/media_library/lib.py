"""The functions of the tool: write a plan, and check a plan."""

from pathlib import Path

from media_library.catalog import Catalog
from media_library.check import PlanCheck
from media_library.files import PlanFolder, TextCopies
from media_library.health import Crc32Table, DamageRecord
from media_library.library import Library
from media_library.listing import Listing
from media_library.report import (
    disagreements_text,
    plan_table,
    plan_text,
    rulings_text,
)
from media_library.streams import StreamTable


def write_plan(
    listing: Path,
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
        The drive listing: kind, size and path per line.
    streams
        The stream table of the video files.
    damage
        The damage record.
    crc32
        The CRC32 test results.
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
        Listing(listing.read_text(encoding='utf-8')),
        Catalog(catalog.read_text(encoding='utf-8')),
        StreamTable(streams.read_text(encoding='utf-8')),
        DamageRecord(damage.read_text(encoding='utf-8')),
        Crc32Table(crc32.read_text(encoding='utf-8')),
        TextCopies(texts).read,
        verified_on,
    )
    PlanFolder(out).write(
        {
            'plan.tsv': plan_table(library.rows),
            'PLAN.txt': plan_text(library.rows),
            'RULINGS.txt': rulings_text(library.rulings, library.ruled),
            'DISAGREEMENTS.txt': disagreements_text(
                library.disagreements, library.overrides
            ),
        },
        preview=library.created,
    )
    return library


def check_plan(listing: Path, plan: Path) -> list[str]:
    """Return each invariant that the plan table breaks.

    Parameters
    ----------
    listing
        The drive listing that the plan covers.
    plan
        The plan table, `plan.tsv`.

    Returns
    -------
    list
        One line of text per broken invariant.
    """
    drive = Listing(listing.read_text(encoding='utf-8'))
    return PlanCheck(drive, plan.read_text(encoding='utf-8')).problems

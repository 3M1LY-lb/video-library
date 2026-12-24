"""The listed size of each INFO.yaml copy in the inputs of a test."""

import json
from pathlib import Path
from typing import Any

from video_library import lib


def list_copies(listing: Path, texts: Path) -> None:
    """Write the size of each INFO.yaml copy below `texts` into its entry of
    `listing`, a table or a save file."""
    text = listing.read_text()
    if text.startswith('{'):
        document = json.loads(text)
        for file in document['files']:
            file['size'] = _copy_size(texts, file['path'], file['size'])
        listing.write_text(json.dumps(document))
        return
    lines = [line.split('\t') for line in text.split('\n')]
    for fields in lines:
        if len(fields) == 3 and fields[0] == 'f':
            fields[1] = str(_copy_size(texts, fields[2], fields[1]))
    listing.write_text('\n'.join('\t'.join(fields) for fields in lines))


def write_plan(**inputs: Any) -> lib.Library:
    """Call `video_library.lib.write_plan` on `inputs`, with the size of
    each INFO.yaml copy in a listing table (`list_copies`)."""
    if isinstance(inputs['listing'], Path):
        list_copies(inputs['listing'], inputs['texts'])
    return lib.write_plan(**inputs)


def _copy_size(texts: Path, path: str, size: object) -> object:
    """Return the size of the copy of the INFO.yaml at `path`, or `size` for
    another file and for a file without a copy."""
    copy = texts / path
    if not path.endswith('/INFO.yaml') or not copy.is_file():
        return size
    return copy.stat().st_size

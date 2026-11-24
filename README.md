# media-library

media-library turns the listing of a media drive into a rename plan that a
person reviews before anything on the drive changes. A later tool applies
an approved plan. This tool reads its inputs and writes plan files only.

## Commands

The tool needs Python 3.12 or newer. It does not need a third-party
package. Run it from the checkout with `python3 -I`, so that no file in the
current folder can take the place of a module:

```bash
python3 -I bin/media-library plan \
  --listing <listing.tsv> \
  --streams <streams.tsv> \
  --damage <damage.tsv> \
  --crc32 <crc32.tsv> \
  --texts <folder of text copies> \
  --catalog <catalog.toml> \
  --verified-on <date of the CRC32 test> \
  --out <plan folder>

python3 -I bin/media-library check \
  --listing <listing.tsv> \
  --plan <plan folder>/plan.tsv
```

`plan` writes the same files on each run with the same inputs. `check`
exits with 1 and prints one line per broken invariant, or exits with 0.

## Inputs

- The listing holds one line per file or folder: the kind (`f` or `d`), the
  size in bytes, and the path relative to the listed folder.
- The stream table holds one `mediainfo` row per video, with a header line.
- The damage record holds the path, the size, the match kind and the
  evidence of each damaged file.
- The CRC32 table holds `path`, `size`, `expected`, `actual` and `result`.
- The text copies are the small text files of the drive, at their old
  paths. A file named as release notes in the catalog becomes a
  `README.md`.
- The catalog is a TOML file. Each `[[rule]]` table matches old paths with
  a regular expression, and the first matching rule decides a file. Each
  `[[ruling]]` table holds one case that the plan cannot settle alone. The
  keys of a rule are the fields of `media_library.catalog.Rule`.

## Plan files

- `plan.tsv`: one row per listed file, per new file and per old folder.
  The columns are the action (`move`, `remove`, `delete`, `create` or
  `rmdir`), the old path, the new path, and the id of an open ruling.
- `PLAN.txt`: the same plan grouped by new folder, for review.
- `RULINGS.txt`: each open case, its options, the recommendation, and the
  old paths that it holds back.
- `DISAGREEMENTS.txt`: each fact that an old name claims and the stream
  data contradicts.
- `preview/`: each `INFO.yaml`, `README.md` and `.nomedia` file that the
  apply step creates.

## Tests

```bash
python3 -I -m unittest discover -s src -t src
PYTHONPATH=src python3 -m unittest discover -s tests -t .
```

The first command runs the unit tests beside the code. The second runs the
integration tests and the command-line tests under `tests/`.

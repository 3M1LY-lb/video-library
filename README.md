# video-library

video-library turns the listing of a media drive into a rename plan that a
person reviews before anything on the drive changes. Its drive commands
then check, apply, verify and undo an approved plan.

## Commands

The tool needs Python 3.12 or newer. It does not need a third-party
package. Run it from the checkout with `python3 -I`, so that no file in the
current folder can take the place of a module:

```bash
python3 -I bin/video-library plan \
  --listing <listing.tsv> \
  --streams <streams.tsv> \
  --damage <damage.tsv> \
  --crc32 <crc32.tsv> \
  --texts <folder of text copies> \
  --catalog <catalog.toml> \
  --verified-on <date of the CRC32 test> \
  --out <plan folder>

python3 -I bin/video-library check \
  --listing <listing.tsv> \
  --plan <plan folder>/plan.tsv
```

`plan` writes the same files on each run with the same inputs. When an
input stops it, `plan` prints the reason after `plan stopped:` and exits
with 1. `check` exits with 1 and prints one line per broken invariant, or
exits with 0. Each command prints a control character (C0, DEL, C1, a
bidi control, or a line or paragraph separator) of a path or a journal
line in its escape form, such as `\x1b` for ESC.
`check` splits each new path at its dots and slashes, and refuses the
path when one part is `sample`, with case ignored, because Kodi skips
that file. It does not refuse `sample` in a path that starts with
`_removed/`, because Kodi does not scan that folder.
`check` also refuses a new path that meets the old path of a delete row,
with case ignored. A file that another row replaces moves out to
`_removed/` with a `remove` row, because `apply` does not take the delete
rows.
`check` refuses an old or new path that is absolute, has a `.`, `..` or
empty part, or holds a control character.
`check` refuses a subtitle name that is not, in order, the stem of a
video in its new folder, the subtitle tags (see Inputs), and the
extension.

## Apply an approved plan

Each drive command takes the same four options. The journal file must lie
outside the drive, and one journal serves every run against one drive:

```bash
python3 -I bin/video-library <command> \
  --listing <listing.tsv> \
  --plan <plan folder>/plan.tsv \
  --root <drive root> \
  --journal <journal.tsv>
```

- `preflight` checks the root, the journal and each step of the run: the
  old paths and their sizes, the new paths and the new folders, the
  preview files and the device. It reports every failure and changes
  nothing.
- `apply` runs the plan check first. Without `--real` it lists the steps
  and changes nothing. With `--real` it runs the preflight and the probe,
  renames the files, creates the new files from `preview/`, and removes
  each emptied old folder. Then it verifies the done rows.
- `--scope <new folder>` limits `preflight` and `apply` to the rows of one
  new folder. A scoped run removes no folder.
- `verify` confirms each done row of the journal on the drive, and counts
  the rows that it checked.
- `undo` reverses the done rows of the journal, newest first. Without
  `--real` it lists the reversals and changes nothing.
- `delete` lists each delete row with its size on the drive, or with the
  reason that the row fails the check. With `--real` it deletes the files
  only when every row passes the check. A delete has no undo. A row that
  the journal shows done stays done, also when another file takes its
  path later. The folders that the deletes empty stay until `apply --real`
  runs again, and that run takes only the folder steps that remain.

### The probe

Before its first change, a real `apply` or `undo` makes two scratch files
of its own under the root. It renames one onto the other with the rename
that the run uses, which must refuse to replace a file, and then it
removes both. When that rename replaces the file or fails, the run stops
and changes nothing. The probe decides whether a run can start on a
filesystem, not the filesystem type. A dry run does not probe.

### The journal

Each journal line holds a state, an action, an old path and a new path,
separated by tabs. A step gets a `start` line before it and a `done` line
after it. A reversal gets an `undo` line before it and an `undone` line
after it. Each new folder that `apply` makes gets lines of its own, with
the action `mkdir`.

After a stop, run the same command again. It first writes each `done` or
`undone` line that the stop left out, when the drive shows the step
complete. Then it takes the steps that remain. A create writes its file
under a scratch name and renames it into place, and a rerun removes the
scratch file of a create that stopped during its write.

A command stops before it changes anything when a journal line is torn or
malformed, when a line matches no row of the plan, or when the journal
lies on the drive. The message names the line.

### Stops and refusals

A run stops at the first step that it must not take. It prints the steps
that it took and the reason, and exits with 1. A stopped `apply` then
verifies the done rows. A step whose result is already on the drive counts
as done.

A rename never replaces a file: the kernel refuses an existing target in
the same call as the rename. The tool refuses a row with an open ruling, a
path that leaves the root, an unknown action, a new folder that is a file,
a new folder that differs from an old folder only in case, and a new folder
that the plan removes. A new folder with the same spelling as an old
folder that the plan does not remove is that old folder, so a plan can
move files into a subfolder of the folder that holds them. A plan can
also replace a file: one row moves the old file out, and a later row moves
its new copy into the same path. Preflight accepts that path only while an
earlier step of the same run still has to empty it, so a scoped run of the
new folder alone refuses it. A rerun and verify accept the path. Each
command counts the old file as moved out when its path is empty, or when
the journal shows that the later row started and that its undo is not
done. A move never copies a file. Apply and undo remove only the files and
folders that a run made, and only `delete` removes a listed file. The tool
changes no mode and no owner.

### What undo cannot reverse

- A delete.
- A created file whose content no longer equals its preview file. Undo
  keeps the file and reports it.
- A new folder that holds a file that the run did not put there. Undo
  keeps the folder and reports it.
- A step that the journal does not record, such as a row that was done on
  the drive before the run.

## Inputs

- The listing holds one line per file or folder: the kind (`f` or `d`), the
  size in bytes, and the path relative to the listed folder. A line feed
  ends each line, and no other character ends a line. A listed file
  or folder under `_removed/` gets no row and stays. `check` refuses a row
  whose old path is a listed file under `_removed/`, or whose new path
  equals one with case ignored. A file that moves to `_removed/` takes a
  number before its extension when a listed file holds its path there,
  such as `INFO.2.yaml`. A batch that replaces a file for the second time
  lists `_removed/` too, or preflight refuses the taken path.
- Each command that reads the listing stops at a listed path that is
  absolute, has a `.`, `..` or empty part, or holds a control character.
- The stream table holds one `mediainfo` row per video, with a header line.
  A line feed ends each line, and no other character ends a line.
- The damage record holds the path, the size, the match kind and the
  evidence of each damaged file.
- The CRC32 table holds `path`, `size`, `expected`, `actual` and `result`.
- The text copies are the small text files of the drive, at their old
  paths. A file named as release notes in the catalog becomes a
  `README.md`.
- The catalog is a TOML file. Each `[[rule]]` table matches old paths with
  a regular expression, and the first matching rule decides a file. Each
  `[[ruling]]` table holds one case that the plan cannot settle alone. The
  keys of a rule are the fields of `video_library.catalog.Rule`.
- A rule that places the episodes or the extras of a show sets
  `regular_seasons`: the number of regular seasons that TMDb lists for the
  series, without season 0. With two or more, each episode goes to a
  season folder such as `s01/`, and each special goes to `s00/`, also when
  the drive holds one season only. With one, the episodes and the specials
  stay in the show folder. `plan` stops when such a rule has no number.
- A file name states two episodes when its second episode number is one
  more than the first, such as `S01E01E02` or `s01e01-002`. The new name
  of such a file holds both codes: `<show>.s01e01e02.<title>.<ext>`. Its
  `INFO.yaml` entry covers both episodes. A rule can set `episode_count`,
  the number of episodes of the file, in place of the number that the
  name states.
- A subtitle takes the name
  `<video stem>.<language>[.<region>][.<n>][.<role>].<ext>`, such as
  `film.2001.es.latam.2.forced.srt`. The language code comes from the old
  name, or else from the rule key `language`. A subtitle without either
  takes `und` and opens the case `subtitle-language`. `check` accepts
  only a language code of 2 or 3 lowercase letters that is not a role
  word, and only a number from 2 to 99. A rule can set `region` to
  `spain`, `latam`, `portugal`, `brazil`, `simplified` or `traditional`,
  and `role` to `forced` or `sdh`. An old name that holds only a language
  name and the SDH mark, such as `English SDH.srt`, gives the role `sdh`.
  A rule with `tagless = true` takes no language, no region and no role,
  even when the old name carries them, and it gives the name
  `<video stem>[.<n>].<ext>`.
- An old subtitle name that starts with the old stem of its video, in the
  same case, can hold tags of the convention after that stem. The tags
  take one of three forms. The first form is a language code or name that
  the tool knows, such as `en`, `eng` or `English`, then an optional
  region, number and role. The second form is a code of 2 or 3 letters
  that is not a role word, then the same tags with a region or a role
  among them. The third form is a number alone. A number tag is 2 to 99.
  The new name keeps the language, the region and the role of the tags,
  and the number tag sets the place of the subtitle in its group. The
  tool reads the region, number and role tags only after the video stem,
  and not from the end of a whole name, because a film title can end in
  words that look like tags.
- A language tag replaces the last word of the old name and the rule
  language. A rule region replaces the region tag. A rule role, also
  `''`, replaces the role tag and the SDH mark.
- The subtitles of one video with the same language, region, role and
  extension sort by the number that leads the old name, such as
  `9_English.srt`, then by the number tag, then by old path. An old name
  without a leading number sorts first. The first subtitle keeps the name
  without a number, and the next ones take `.2`, `.3` and so on. Such a
  group of two or more opens the case `subtitles-<folder>`, unless its
  language is `und`.
- A rule of an old `INFO.yaml` that a new file replaces can set
  `kept_entries`: the keys of the entries that the new file keeps as they
  stand, for the files that the batch does not replace. The new file also
  keeps the CRC32 values of the old file for the files that the listing
  does not hold, and it writes `crc32_verified` only when every value that
  it lists passed the test on one date. A new range key covers no kept
  file. `plan` reads the old file from the text copies, at its old path.
  A kept folder entry stands for each new file in that folder that has
  the attributes of the entry. Each other new file there gets its own
  key, and the tool writes no second folder key.
  `plan` stops when the old file has no entry of such a key, when its
  folder gets no new `INFO.yaml`, when a kept entry covers a file that the
  batch places, or when the old file holds a line that the tool does not
  write. For such a line, the message names the old file and the line
  number. A line that holds a control character is such a line, because
  the tool writes each control character in its escape form.

## Plan files

- `plan.tsv`: one row per listed file outside `_removed/`, per new file and
  per listed folder outside `_removed/` that holds no new path.
  The columns are the action (`move`, `remove`, `delete`, `create` or
  `rmdir`), the old path, the new path, and the id of an open ruling.
- `PLAN.txt`: the same plan grouped by new folder, for review.
- `RULINGS.txt`: each open case, its options, the recommendation, and the
  old paths that it holds back.
- `DISAGREEMENTS.txt`: each fact that an old name claims and the stream
  data contradicts.
- `preview/`: each `INFO.yaml`, `README.md` and `.nomedia` file that the
  apply step creates. In `INFO.yaml`, a folder key such as `extras` covers
  each file of that folder that has no key of its own.

A control character (C0, DEL, C1, a bidi control, or a line or paragraph
separator) of a release note or a stream value takes its escape form in
the plan files, such as `\x1b` for ESC. A line end of the release notes
stays, and a tab becomes `\t`.

## Tests

```bash
python3 -I -m unittest discover -s src -t src
PYTHONPATH=src python3 -m unittest discover -s tests -t .
```

The first command runs the unit tests beside the code. The second runs the
integration tests and the command-line tests under `tests/`.

## Pixi environment

The repo defines a [pixi](https://pixi.sh) environment for development. It
holds Python 3.12, the oldest version that the tool supports, with ruff and
coverage, and it installs the tool in editable mode. The tool and its tests
do not need pixi. Each task runs one gate:

```bash
pixi run unit          # the first test command above
pixi run integration   # the second test command above
pixi run lint          # ruff check
pixi run format-check  # ruff format --check
pixi run coverage      # both suites under coverage
pixi run matrix        # the five tasks in this order
```

`matrix` stops at the first task that fails. `coverage` fails when the
total, rounded to two decimals, falls below `fail_under` in
`pyproject.toml`. The total leaves out the code that the command-line tests
run in a child process.

The environment also holds the command `video-library`. The command starts
Python without `-I`, so a module on `PYTHONPATH` can take the place of a
module of the tool or of the standard library. Run the drive commands with
`python3 -I bin/video-library`.

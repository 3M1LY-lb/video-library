# Oracle cases of `plan`, `check` and the drive commands

The oracle pins the outputs of `plan`, `check`, `apply`, `verify`, `undo`
and `delete`, byte for byte, on small cases. A refactor of these commands
runs it to show that each step changes no output.

## A case of `plan` and `check`

Each folder under `cases/` is one case. It holds:

- `fact.txt`: one line that names the fact that the case pins.
- The inputs of `plan`: `listing.tsv`, `streams.tsv`, `damage.tsv`,
  `crc32.tsv`, `catalog.toml`, and a `texts/` folder when the case has
  text files. The runner gives an empty `texts/` folder to a case without
  one.
- `plan.tsv` in place of the inputs of `plan`, when the case runs `check`
  alone on a plan of its own, such as a hand row. Such a case also holds
  `listing.tsv`, and `catalog.toml` when `check` reads a catalog.
- `library.json`, when `check` reads a save file of the library.
- `expected/`: the outputs of the case.

The runner copies the case into a new work folder. It runs `plan`, and
then `check` on the `plan.tsv` that `plan` writes. A case with a
`plan.tsv` of its own runs `check` only. The runner calls the command line
in the test process, so that the coverage tool measures each case. The
files of `expected/` are:

- `plan.exit`, `plan.stdout`, `plan.stderr`: the exit code of `plan` and
  each output stream that is not empty.
- `out/`: each file that `plan` writes.
- `check.exit`, `check.stdout`, `check.stderr`: the same for `check`.

In each output, the word `<work>` stands for the path of the work folder.

## A case of a drive command

Each folder `drive-cases/<command>/<case>/` is one case of the drive
command `<command>`. It holds:

- `fact.txt`: one line that names the fact that the case pins.
- `listing.tsv`, `plan.tsv` and `preview/`: the approved plan.
- `drive.tsv`: the drive before the run, one line per path.
- `journal.tsv`: the journal before the run, when an earlier run wrote
  one.
- `expected/`: the outputs of the case.

A line of `drive.tsv` holds four fields, separated by tabs: the kind (`d`
for a folder, `f` for a file, `l` for a link), the size in bytes, the path,
and the content of a file or the target of a link as a JSON string. A folder
has the size 0 and no content. The runner makes the drive from the kind, the
path and the content. It refuses a path or a target that is absolute or that
holds a `..` part.

The runner makes the drive in a new work folder and runs the command on it.
It runs `apply`, `undo` and `delete` two times, each time in a new work
folder: without `--real` for `expected/dry/`, and with `--real` for
`expected/real/`. The one run of `verify` gives `expected/run/`. The files
of each run are:

- `<command>.exit`, `<command>.stdout`, `<command>.stderr`: the exit code
  and each output stream that is not empty.
- `journal.tsv`: the journal after the run, when one exists.
- `drive.tsv`: the drive after the run.

## Fact codes

A line of `fact.txt` can open with the code of a film fact:

| Code | Fact |
| --- | --- |
| F1 | the folder of a film path: a film, a collection, or extras |
| F2 | the name of a film folder, as `plan` writes it and `check` reads it |
| F3 | the title and the year of a film |
| F4 | the order tag of a film in a collection |
| F5 | the label of a film copy: an edition or a 3D copy |
| F6 | the pictures of a film |
| F7 | the role of a film `.nfo` file |
| F8 | the film keys of `INFO.yaml` |

## Run and record

`test_oracle.py` runs each case in one sub-test. A sub-test that fails
names its case and each file that differs. The second test command of the
project README runs it.

To record the expected outputs again, run this command from the
repository root. Without a case folder, it records each case.

```sh
PYTHONPATH=src python3 -m tests.oracle.runner [<case folder> ...]
```

## A new expectation

A commit rewrites a file under `expected/` only when its message states
the change of behaviour that the new file shows. The review reads each
such diff line by line.

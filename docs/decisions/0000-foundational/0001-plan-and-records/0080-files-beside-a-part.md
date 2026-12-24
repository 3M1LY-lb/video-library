# Count the files beside a plan part from recorded inputs

Date: 2026-12-24
Status: Accepted

## Context

`check` judges a plan against its listing (0003). A part of a batch lists
only its own old files, because each listed file needs a row. So `check` did
not see the videos that the library folder of a new file already holds. It
passed `x.s01e002` beside a library `x.s01e01`, and it refused the subtitle
of a library video. `check` reads recorded facts and never the drive (0007),
and the scope of a run limits its steps, not its check (0049).

## Decision

`check` takes the files beside a plan part from a recorded input that the person
names, and never from the drive. `--library` names a save file of the library. A
library file that the plan leaves in its place counts as a kept file for the
digit counts, the subtitle names, the video stems, and the stacks: a file
without a row, a file whose row has an open ruling, and a file at the new path
of such a row. It counts only in the library folders that get a new path, and it
gets no row and no step. Folder names compare with case folded (0018), and a
library folder that differs from a folder of the plan only in case refuses the
plan. The subtitle test and the stem tests compare file names with their letter
case, also without the option: this is a limit. For the digit counts, the stems,
and the stacks, `check` refuses a folder only when a new path that is no open
case is part of the conflict.

## Options considered

### A. Recorded inputs (chosen)

- `check` stays free of the drive, and it judges a part that is only
  planned. [pro]
- The same inputs give the same answer before and after a run. [pro]
- A person must give the option. Without it, the false pass stays. [con]
- A record can be stale. [con]

### B. A list of the target folders on the drive in `preflight` and `apply`

- It needs no new option, and it has no stale record. [pro]
- The refusal comes after the review of the plan. [con]
- The check of a drive command then differs from `check`, against 0003. [con]

### C. 1 plan for the batch, with `--scope` or open cases

- It needs no code. [pro]
- `--scope` takes 1 new folder, and an open case fails a full run. [con]
- The plan still does not see the library folder. [con]

### D. `keep` rows for the library files

- It needs no code. [pro]
- Each file needs a row and a listing line, and the `INFO.yaml` of the folder
  needs a rule. [con]

## Rationale

The fault is in the inputs of the check, not in its rules, so the check gets 1
more input and keeps its rules. A save file already holds the listed paths of
a library, and 1 reader tests each of its paths. The list on the drive gives
the fresher facts, but it answers too late, and it cannot judge a part before
an earlier part runs.

## Consequences

- `preflight`, `apply`, and `delete` do not take the option yet: a later
  change adds it. Until then, their pass does not cover the library videos, so a
  person runs `check --library` first.
- A save file can be older than the library. `check` then judges the recorded
  files, so a person makes a new save file after a change.
- A save file of another folder counts nothing. So `check` prints the count of
  the library videos, and it stops at a save file without a library path (0055).
- `plan` does not read the library. It can write a name that `check --library`
  refuses, and the line of the digit counts then names the way out (0012).
- A later input, such as the table of an earlier part, adds files to the same
  list, and the tests stay as they are.
- The tests of a film collection do not count the library files.
- Evidence: 46c49499, be1b8dc6, 2e48b42c, 0f976daa, f3cad814, 5539b2e1,
  f676dd43, 862d9815, 5aaa480c.

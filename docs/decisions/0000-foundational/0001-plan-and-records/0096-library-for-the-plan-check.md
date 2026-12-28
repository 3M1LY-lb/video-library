# Give the library save file to the plan check of preflight, apply, and delete

Date: 2026-12-28
Status: Accepted

## Context

`check --library` counts the videos that a library folder already holds
(0080). `preflight`, `apply`, and `delete` run the same plan check first
(0003), but they do not take the save file. So they pass a plan that
`check --library` refuses, and a real run can leave videos of 2 code widths
in 1 folder.

## Decision

`preflight`, `apply`, and `delete` take `--library` and give the save file to
the plan check, as `check` does. A run without the option does not change.
`verify` and `undo` do not check the plan, so they do not take it. This
record changes the first item of "Consequences" of 0080. The rest of 0080
holds, and its option B, a list of the target folders on the drive, stays
declined.

## Options considered

### The option on each command that checks the plan (chosen)

- The check of a drive command gives the same answer as `check` with the
  same inputs, as 0003 asks. [pro]
- A run and its second start can take 1 save file. [pro]
- A person must give the option to each command. [con]

### The option on `check` alone

- It needs no change. [pro]
- A person who skips `check --library` gets a false pass. [con]

### A note when a target folder is on the drive

- It also helps a person who does not know the option. [pro]
- The plan check then reads the drive, against 0007 and 0080. [con]

## Rationale

`preflight`, `apply`, and `delete` check the plan again so that no refused
plan reaches the drive. That holds only when the second check gets each
input of the first.

## Consequences

- A run without the option still does not cover the library videos.
- The save file can be older than the library, as for `check` (0080).
- The option can also clear a refusal, as for `check`. A listed library file
  counts as present for the name of a show folder, a subtitle name, a number
  beside a label, and the parts and stacks of a film or an episode.
- The check does not compare the save file with the drive, so a real run
  trusts the save file.
- Evidence: b0b182fd, 55f029f1, 6459a1df, 774fc36f, c97a50db, 8822773d.

# Write a plan that a person approves before any change

Date: 2026-11-24
Status: Accepted

## Context

One batch renames, moves, and removes many files on a media drive. One
wrong rule changes hundreds of names in one run. The player of the
library then shows wrong entries, and the fault shows only after a scan.

## Decision

`plan` changes no file. It writes a plan folder: a table with one row
per file (`plan.tsv`) and review files for a person (README "Plan
files"). The owner reads the plan and approves it.
Only the drive commands change the drive, and only by a plan table.

## Options considered

### A plan that a person approves (chosen)

- The owner sees each new name before the drive changes. [pro]
- The plan is a set of files, so the owner can keep it and compare it
  with a later plan. [pro]
- Each batch needs a review by a person before its run. [con]

The sources record no other option.

## Rationale

The README states the purpose of the tool in its first sentence: the
tool turns the listing of a drive into a rename plan that a person
reviews before anything on the drive changes. A review of a file costs
less than a repair of a drive (inferred from the code and the README).

## Consequences

- The plan files must be complete and readable by a person (README
  "Plan files"). An independent check guards the table (0003).
- A hand edit of `plan.tsv` after the approval still runs when it
  passes the check. Only a digest of the approved plan can bind the
  reviewed plan to the plan that runs.
- Evidence: bf104b67, da45507c; README "Commands", "Plan files".

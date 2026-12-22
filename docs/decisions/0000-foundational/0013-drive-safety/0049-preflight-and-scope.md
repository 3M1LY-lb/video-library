# Test the drive before a real run, and let `--scope` limit it to 1 folder

Date: 2026-11-24
Status: Accepted

## Context

A plan rests on recorded facts (0007), and the drive can change after
the record. A real run that meets a missing old file or a taken new
path stops part-way, with some steps done.

## Decision

`preflight` runs the plan check, then tests the root, the journal, and
each step of the run against the drive: the old paths and their sizes,
the new paths and folders, the preview files, and the device. It reports
every failure and changes nothing. A real `apply` runs the same tests
first and does not start at a failure. `--scope <new folder>` limits
`preflight` and `apply` to the rows of 1 new folder.

## Options considered

### A full test of the drive before the first change (chosen)

- 1 report names each failure of the run before any file moves. [pro]
- A scoped run takes the rows of 1 new folder of a large plan. [pro]
- The drive can still change between the test and the run. [con]

The sources record no other option.

## Rationale

A run that stops part-way leaves the drive between 2 states, so the
tool finds each failure that it can before the first change
(inferred from the code and the README).

## Consequences

- Without `--real`, `apply` lists the steps and does not run the
  preflight.
- A scoped run removes no folder, and a scope that selects no row stops.
- The plan check still covers the whole plan in a scoped run.
- Evidence: 77d2e051, 4ebf8165; README "Apply an approved plan".

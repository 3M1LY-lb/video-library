# Make each drive command a dry run unless `--real`

Date: 2026-11-24
Status: Accepted

## Context

One approved plan moves, creates, and removes many files on the drive.
A wrong step can lose a file. The user must see each step, and each
problem of the drive, before a command changes the drive.

## Decision

`apply`, `undo`, and `delete` list their steps and change nothing unless
the user adds `--real`. The dry run of `undo` tests each path against a
model of the drive in memory, in the order of the real run.

## Options considered

### A dry run by default (chosen)

- A command without the flag changes nothing on the drive. [pro]
- A clean dry run means that no read test of the real run fails. [pro]
- A dry run does not test a write, such as a rename that the
  filesystem refuses. [con]

The sources record no other option.

## Rationale

The first dry run of `undo` tested no path on the drive. Its exit code 0
showed only that the journal matched the plan, and a reader took it as a
test of the drive. So the dry run of `undo` now runs the read tests of
the real run, prints one line per problem, and exits with 1 at a problem.

## Consequences

- Each new command that changes the drive takes the same flag, and a
  dry run that tests what the real run reads.
- A dry run does not probe the filesystem, and it does not test a change
  of the drive after it.
- Changed on 2026-12-01: the dry run of `undo` tests the drive paths.
- Evidence: 4ebf8165, 77d2e051, aef534b1; README "Apply an approved
  plan".

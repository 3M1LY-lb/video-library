# Record each step in a journal off the drive

Date: 2026-11-24
Status: Accepted

## Context

A run can stop part-way, such as at an error of the operating system.
The drive then holds some steps of the plan and not others. The next
command must know which steps ran, to resume the run or to reverse it.

## Decision

Each drive command records each step in a journal file outside the
drive, before and after the step. A rerun completes the lines that a
stop left out, then takes the steps that remain. `undo` reverses the
done rows, newest first. A command stops at a journal on the drive, and
at a line that is torn, malformed, or matches no row of the plan.

## Options considered

### A journal off the drive (chosen)

- A rerun resumes a stopped run, and `undo` reverses it. [pro]
- 1 journal per plan records each step of each run of that plan. [pro]
- The user keeps the file: `undo` does not reverse a step that the
  journal does not record. [con]

The sources record no other option.

## Rationale

The journal must survive the run that it records, and the drive is the
object of that run (inferred from the code and the README).

## Consequences

- Each stop line of the journal names the line and the journal file, so
  a user who keeps one journal per plan finds the line.
- A step that a person did by hand, outside a run, has no undo.
- Evidence: 4ebf8165, 752eba6f; README "The journal", "What undo cannot
  reverse".

# Run the read tests of a real `apply` in its dry run

Date: 2026-12-24
Status: Accepted

## Context

A dry `apply` listed the steps and did not run the preflight (0049). Its
exit code 0 did not show that the real run starts: a file of another size,
an open ruling, or a taken new path showed only in the real run or in
`preflight`.

## Decision

A dry `apply` runs the preflight tests and the read tests of each step,
reports each refused row, and exits with 1. It writes nothing. It reads the
journal, reports a line that matches no row as a problem, and goes on to
report the other rows. A real run still stops at such a line (0017).

The closing `verify` stays outside the dry run. The probe file and each other
write stay outside too, because each is a write. This record supersedes a part
of 0049, the consequence that a dry `apply` does not run the preflight.

## Options considered

### Run each read test of a step, without the closing `verify` (chosen)

- 1 dry run names each refused row before any file moves. [pro]
- A step test sees the drive as the earlier steps leave it, through a model
  of the drive in memory. [pro]
- A dry run with a scope does not report a placed file that is gone outside
  the scope. The closing `verify` of the real run reports it. [con]

### List the steps only

- The dry run needs no model of the drive. [pro]
- A clean dry run says nothing about the real run. [con]

### Run the closing `verify` too

- A dry run with a scope also finds a placed file that is gone outside the
  scope. [pro]
- `verify` reads the end state, and a dry run has no end state on the drive.
  [con]

## Rationale

A person reads the exit code of a dry run as the answer to 1 question: does
the real run start and take each step. The read tests answer it without a
write.

## Consequences

- A clean dry run holds for the state of the drive at its time.
- `preflight` stays as the test without the list of the steps.
- Evidence: de649f68, 4ce52f00, a4945856; issues 11 and 109;
  README "Apply an approved plan".

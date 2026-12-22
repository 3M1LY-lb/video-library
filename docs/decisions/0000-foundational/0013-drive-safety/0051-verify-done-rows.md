# Confirm each done row on the drive with `verify`

Date: 2026-11-24
Status: Accepted

## Context

The journal records that a step ran (0017). It does not show that the
drive still holds the result of the step, such as after a stop, or
after a file moved outside a run.

## Decision

`verify` tests each done row of the journal on the drive: the new path
exists, its size equals the size of the listing or of the preview file,
and the old file has left its old path. It prints each problem, or the
count of the rows that it checked. A real `apply` runs the same test
after the run, and also after a stop. A `keep` row has no journal line,
so `verify` does not check or count it.

## Options considered

### A test of each done row on the drive (chosen)

- The test reads the drive and changes nothing. [pro]
- The test compares the path and the size, not the content. [con]

The sources record no other option.

## Rationale

A journal line shows that the tool took a step, and only a read of the
drive shows that the result holds
(inferred from the code and the README).

## Consequences

- After a stopped `apply`, the output shows the state of each done row.
- `verify` does not take `--scope`, `--preview`, or `--catalog`.
- Evidence: 4ebf8165, 77d2e051; README "Apply an approved plan".

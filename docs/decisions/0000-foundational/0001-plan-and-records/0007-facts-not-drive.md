# Plan from recorded facts, never from the drive

Date: 2026-11-24
Status: Accepted

## Context

`plan` needs the facts of each file, such as its size and its streams.
At first, stand-alone scripts read the drive and wrote tables. The
scripts had no tests and held their paths in constants, and a
person repaired their tables by hand.

## Decision

`plan` and `check` read recorded facts and never the drive. Since
2026-12-08, 1 save file per batch holds the facts and the state of the
batch. `inspect import` fills it from a listing, and since 2026-12-13
`inspect scan` fills it from a walk of the drive.

## Options considered

### Recorded facts in a format that the tool owns (chosen)

- The tool tests its own reads, in place of scripts without tests. [pro]
- The facts go stale when the drive changes after the read. [con]

### A script per batch

- A quick start for one batch. [pro]
- No tests, paths in constants, and tables repaired by hand. [con]

## Rationale

The owner asked for one structured data file that stores the state,
reads back into memory, and takes updates, in place of scripts that
write tables.

## Consequences

- The load of the save file is the border of trust: it refuses each
  untrusted entry, such as a path that leaves the root (d4de26d6).
- The save file holds facts only, and each judgement stays outside it.
- Changed on 2026-12-08 (the save file) and 2026-12-13 (`inspect scan`).
- `preflight` still tests each old path and size on the drive.
- Evidence: a94449c9, d4de26d6, 056d4e4f; README "Commands", "Inputs".

# Compare drive paths with case ignored

Date: 2026-11-24
Status: Accepted

## Context

The library drive can use a filesystem that ignores case, such as
exFAT. There, `Old` and `old` name one folder. A plan that compares
paths as exact text can plan a new folder that already exists, or a
move whose new path meets its own source.

## Decision

`plan`, `check`, and the drive commands compare drive paths with case
folded. The tool refuses a move whose two paths differ only in case, a
new folder that differs from an old folder only in case, and a new path
that meets, with case ignored, a listed file under `_removed/` or the
old path of an earlier delete row.

## Options considered

### Fold case in each path comparison (chosen)

- A plan that passes `check` runs the same on a drive that ignores case
  and on one that does not. [pro]
- A rename that changes only the case of a name cannot run as one
  move. [con]

The sources record no other option.

## Rationale

On a filesystem that ignores case, a new folder `old` exists when the
old folder `Old` exists, and a move from `a.mkv` to `A.mkv` meets its
own source. The tool compares paths as the strictest drive does, so that
one plan holds on each drive (inferred from the code and the README).

## Consequences

- Each new path rule compares paths with case folded.
- Evidence: e0c5b36d, 5a92aa39; README "Stops and refusals".

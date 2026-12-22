# Let a library file stay in place, and let a late file join it

Date: 2026-11-25
Status: Accepted

## Context

A batch can bring a late subtitle or `.nfo` file for a video that the
library holds already. The late file needs the stem of that video, and
the video must not move.

## Decision

A catalog rule with the action `keep` gives each file that it matches a
`keep` row: the file stays, and `apply`, `undo`, and `delete` run no
step for it. A late file takes the stem of its kept video. With
`kept_entries`, the entries of the old `INFO.yaml` carry over into the
new one, and an entry follows its video into a new folder.

## Options considered

### A keep row (chosen)

- A late file joins its video, and the drive does not change for the
  video. [pro]
- A keep rule must stand before each rule that can match a file of the
  library folder, because the first matching rule decides. [con]

The sources record no other option.

## Rationale

`check` still counts a kept file in the subtitle and prefix tests, so a
keep row guards the names around it. A keep row has no journal line, so
`undo` has nothing to reverse for it.

## Consequences

- Beside a plain copy and labelled copies (0029), a late file without a
  label joins the plain copy.
- A video that its rule places at its own path gets a `keep` row.
- A kept file of a folder that changes width gets a `move` row (0025).
- Evidence: 0c22733d, 2749bc3e, 314d3df8; README "Inputs".

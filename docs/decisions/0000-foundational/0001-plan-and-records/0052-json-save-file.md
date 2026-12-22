# Keep a batch in 1 JSON save file with its facts and its state

Date: 2026-12-08
Status: Accepted

## Context

Before the save file, the listed paths of a batch existed only in the
listing, which has no place for the change time and the facts of a
path. 0007 records the choice of a save file; this ADR records its form.

## Decision

The save file is 1 JSON document per batch. It names its format and its
version, and holds the state of the batch and 1 entry per path with the
facts of that path. The load refuses another format or version. The
tool writes a new save file to a temporary file in its folder and then
renames it with a rename that refuses an existing target, with mode 600.

## Options considered

### 1 JSON document per batch (chosen)

- 1 file holds each path, its change time, its facts, and the state. [pro]
- A change of the form needs a new version of the file. [con]

The sources record no other option.

## Rationale

The save file gives each path a place for its change time and its
facts (d4de26d6). The standard library reads and writes JSON, and the
tool uses no third-party package (0041)
(inferred from the code and the README).

## Consequences

- A stop of the write leaves no save file or a whole new one, and
  `inspect import` stops at a save file that exists.
- Mode 600 lets only the user who owns the file read its titles.
- The load caps the size of the file (0022).
- Changed on 2026-12-13: `inspect scan` writes it from a walk (0007).
- Evidence: d4de26d6, 60f62c6e; README "Commands".

# Rename only by a call that refuses to replace a file

Date: 2026-11-24
Status: Accepted

## Context

A plain rename replaces a file at its target, and no journal can restore
that file. A test of the target before the rename leaves a gap, and a
filesystem can ignore the flag that forbids a replace.

## Decision

Each rename of a run uses `RENAME_NOREPLACE`, so the kernel refuses an
existing target in the same call. Before its first change, a real `apply`
or `undo` renames one scratch file onto another under the root. When
that rename replaces the file or fails, the run stops.

## Options considered

### A no-replace rename and a probe of the root (chosen)

- The test of the target and the rename are one step. [pro]
- The rename needs the Linux call `renameat2`. [con]

### Test the filesystem type

- The test writes nothing on the drive. [pro]
- A type name does not prove that the call refuses a replace. [con]

## Rationale

A replaced file is lost, because no journal and no `undo` can restore
it (inferred from the code and the README). The probe tests what the
rename does on the filesystem, not the name of the filesystem type.

## Consequences

- A dry run does not probe, so only a real run finds such a filesystem.
- The rename refuses a NUL, because the call ends a path at a NUL.
- Evidence: ca3e13e8, f3971dd3; README "The probe", "Stops and refusals".

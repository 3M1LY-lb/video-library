# Move a leaving file to `_removed/`

Date: 2026-11-24
Status: Accepted

## Context

A batch can replace a library file: a new copy takes the path of the old
one. The owner can want the old file back, and a later batch can replace
the same path again. `undo` can reverse a move, but not a delete.

## Decision

`plan` moves each file that leaves the library to its own path under
`_removed/` at the root, with a `remove` row. The tool never overwrites
or deletes a file under `_removed/`. When a listed file there holds the
path, the moved-out file gets the first free number before its
extension, such as `x.2.mkv`. Only `delete` removes a listed file.

## Options considered

### Move the file out to `_removed/` (chosen)

- The file stays on the drive, and `undo` moves it back. [pro]
- Each earlier copy stays, also after a second replacement. [pro]
- Each moved-out file keeps its space on the drive. [con]

The sources record no other option.

## Rationale

A `remove` row is a move, so `undo` reverses it (inferred from the code
and the README). A delete, which `undo` cannot reverse, has its own
command, and it deletes only when every row passes its check. Before the
numbering, a second batch that replaced a file again met the `_removed/`
path that an earlier batch had filled, and the run refused it.

## Consequences

- `check` refuses a row that names a listed file under `_removed/` as its
  old path, or, with case ignored, as its new path.
- A done delete counts as deleted, so a second `delete --real` does not
  delete a file that a later step put at that path.
- Evidence: a5ad4325, 93209ba8, 2a6771c8, b2681cfe; README "Stops and refusals",
  "What undo cannot reverse".

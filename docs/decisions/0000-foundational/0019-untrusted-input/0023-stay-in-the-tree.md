# Open by folder descriptor, follow no link, and stay on 1 device

Date: 2026-12-08
Status: Accepted

## Context

The tool reads and writes folders that another process can change
during a run. A symbolic link in a path can lead a read or a write out
of the root. A test of a path, then a use of it by name, leaves a window
in which a writer swaps a folder for a link.

## Decision

The scan of the root and the read of a listed file open each folder by
a descriptor of its parent, follow no link, and refuse an entry on
another device than the root. The write of the save file creates,
renames, and flushes by a descriptor of its folder. The cache sets the
mode of a new folder by a descriptor that refuses a link. `identify`
anchors its rule at the arrival path below the root.

## Options considered

### Descriptors, no link, 1 device (chosen)

- A swap of a path part cannot redirect a later step. [pro]
- The scan skips each link and each entry on another device with a
  `skip:` line, and the save file holds no row for them. [con]

### Test the resolved path, then use the path

- Each command keeps plain path calls. [pro]
- The test narrows the window and does not close it. [con]

## Rationale

A test of the resolved path narrows the window, and only a walk that
does not follow links closes it (783dd125, d52a7482).

## Consequences

- The scan writes the absolute root into the save file, and `identify`
  asks a question for an arrival that is not below that root.
- Evidence: 783dd125, d52a7482, 056d4e4f, 937d7789; README "Commands".
- The reads of the tables, the catalog, and the text copies refuse a
  link since 213e4012 and 33917c84.

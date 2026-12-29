# Read a preview file 1 time per step, with no link followed

Date: 2026-12-28
Status: Accepted

## Context

A drive command reads the preview file of each new file: `preflight` tests
it, `apply` copies it, `undo` compares the new file with it, and `verify`
takes its size. Each step of a real run uses the folders that the run holds
open (0094). No decision said by which folders a command reads a preview file,
or how many reads 1 step makes.

## Decision

Read a preview file below the open plan folder with no link followed, and let
the tests and the change of 1 step use the content of 1 read.

## Options considered

### Read 1 time through the open folders (chosen)

- The tests and the new file have the same content. [pro]
- 1 object holds the path of the file, its refusal, and its content. [pro]
- A run refuses a link inside the `preview` folder, also a harmless one. [con]

### Test the resolved path, then read by path

- A link inside the `preview` folder passes. [pro]
- A link can stay in the `preview` folder. [con]

### Keep each preview file in memory for the whole run

- A run reads each file 1 time. [pro]
- The memory grows with the plan, up to 32 MiB for each new file. [con]

## Rationale

A test holds only for the content that it reads, so the step uses that
content. `plan` writes regular files and real folders, so a link in the
`preview` folder never comes from the tool.

## Consequences

- A plan folder that is a link stays allowed. The rule starts below it.
- A run refuses a folder of the `preview` folder on another device, or
  without read permission.
- The test of all rows refuses a preview file that does not open. Each drive
  command also stops at such a file of a journal step before a change.
- The test of all rows before the first change makes a read of its own. A
  preview file that changes after that test gives its new content to its step.
- A change of a preview file after the read of its step has no effect on the
  step.
- `verify` reads the content of a preview file to take its size. It stops at
  a preview file without read permission or at another entry than a regular
  file, and then lists no other row, as it does for a missing file.
- `check` keeps its own path tests, and accepts a link inside the `preview`
  folder.
- Evidence: 1d405a52, 1613e4e1, b8d820e4, 15dcd664, 1f4a7d31, a6d7ca33,
  09093a8e, e2658320, 110b87d5; issue 355; README "Commands".

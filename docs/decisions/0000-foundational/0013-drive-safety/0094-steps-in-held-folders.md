# Take each step of a real run in the folders that the run holds open

Date: 2026-12-28
Status: Accepted

## Context

Each read of a drive run walks from the open root and follows no link
(0023). A real run writes a journal line before each change of the drive and
1 after it (0017). No decision said by which folder a step makes its change,
or where the test of the step stands beside its journal lines.

## Decision

Take each step of a real run in the folders that the run holds open, and
repeat the test of the step there after its journal line.

## Options considered

### Hold the folders of the step open (chosen)

- The test and the change use the same folder. [pro]
- 1 object holds the order of a step: test, line, walk, test, change, flush,
  line. [pro]
- A step takes more calls of the system than a change by path. [con]

### Test the step a second time by path

- The change needs no open folder. [pro]
- The test and the change each walk on their own. [con]

### Give `Drive` the methods that change the drive

- The descriptor of the root stays in 1 class, without a second class. [pro]
- The reads of a dry run and the changes of a real run then share an object,
  and nothing keeps a dry run from a change. [con]

## Rationale

The test and the change of a step belong to 1 folder, and an open folder is
the same folder for both. The object that changes the drive exists only in a
real run.

## Consequences

- A held folder also works on a share: it takes a rename, a new folder, and a
  removal by its descriptor. The measure comes from 1 share and 1 computer.
- Each step walks 1 more time and flushes its folders, so a run makes more
  system calls for each journal line.
- A run flushes each held folder before the second line of each step that it
  takes. A filesystem that refuses the flush of a folder cannot take a real
  run.
- A change of the drive between that test and the step stays untested. The
  rename still refuses a taken name (0016).
- The rule covers each step: moves, folders, new files, and deletes. Only 1
  module changes the drive, and a test guards it.
- Evidence: 30eba422, d136e520, 0eb1dbe1, 748e68c5, bda22d1f,
  01e3d9e2, ea8f05da, 61be740c, d9de6034, 7817e79f, d1449c6d, d27ffc32;
  issue 355; README "Stops and refusals".

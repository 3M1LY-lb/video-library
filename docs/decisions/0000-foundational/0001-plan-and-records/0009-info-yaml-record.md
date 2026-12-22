# Keep 1 INFO.yaml record per library folder

Date: 2026-11-24
Status: Accepted

## Context

A rename drops the old name of a file, and the drive keeps no result of
the CRC32 test. A later batch needs these facts to judge a file, and a
library folder can move as a whole.

## Decision

`plan` writes 1 `INFO.yaml` file in each library folder that it changes.
The file holds an entry for each video, the CRC32 values and the date of their
test, and the TMDb id of the folder. A new file carries over the entries
that a rule keeps, for the files that the batch does not replace.

## Options considered

### 1 record file in each library folder (chosen)

- The record moves with its folder, and a person reads it without the
  tool. [pro]
- Each rename or move of a video must carry its entry, or `plan`
  stops. [con]

The sources record no other option.

## Rationale

The sources state no reason for 1 file per folder or for YAML. The record
stays beside the videos that it describes, so a copy of the folder holds
its facts. This reason is inferred from the code and the README.

## Consequences

- `plan` stops when a kept video loses its entry, and when a kept entry
  covers a new file.
- The tool writes a narrow form of YAML in its own code, and its reader
  stops at a line that the tool does not write (0021).
- The record grows by key: the TMDb id joined on 2026-12-12.
- Evidence: dd6ebc72, 0c22733d, 5791f85b; README "Library records".

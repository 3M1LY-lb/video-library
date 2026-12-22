# Test the claims of an old name against the stream data and CRC32 values

Date: 2026-11-24
Status: Accepted

## Context

An old file name states facts, such as a resolution, a codec, an audio
language, or a CRC32 value. Some of these statements are wrong, and the
name reader can also misread a correct name. A wrong value then goes
into the `INFO.yaml` record of the library without a note.

## Decision

The tool treats each fact that an old name states as a claim. `plan`
compares each claim with the stream data of the file, and lists each
contradiction in `DISAGREEMENTS.txt`. A CRC32 value in a name counts
only when the CRC32 table confirms it, and a passed CRC32 test also
overrules a suspect mark of the damage record.

## Options considered

### A name as a claim that the tool tests (chosen)

- A wrong name does not become a wrong record. [pro]
- The owner sees each contradiction in one plan file. [pro]
- `plan` needs the stream data and the CRC32 results of each batch.
  [con]

The sources record no other option.

## Rationale

The stream data and the CRC32 test measure the file itself, so they
outrank the name (inferred from the code and the README).

## Consequences

- The name reader stays a source of claims, not of facts. A rule of the
  catalog (0005) sets a value that the reader gets wrong.
- The batch must supply a stream table and a CRC32 table (README
  "Inputs").
- Evidence: 34430583, c5edb34d, 0fe6f1c0; README "Plan files".

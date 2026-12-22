# Number a file by the episodes that the database lists

Date: 2026-11-28
Status: Accepted

## Context

A source file can hold two episodes, one after the other. The tool wrote
one episode code per file. With the first code only, the player lists
the second episode as missing.

## Decision

The episode list of the database (TMDb) sets the numbers of a file. A
file of 2 listed episodes takes both codes, such as `x.s01e01e02.a.mkv`.
The catalog key `episode_count` wins over the source name. In
`INFO.yaml`, such a file counts as each of its episodes.

## Options considered

### The database sets the numbers (chosen)

- The player lists each listed episode, and none as missing. [pro]
- A planner checks the database for each file of two episodes. [con]

The sources record no other option.

## Rationale

The owner ruled that a file that the database lists as one episode takes
one number. The player reads each `eNN` that follows the first code, and
`check` confirms the name through its replay of the player (0004).

## Consequences

- `episode_count = 1` gives 1 number to a file whose name holds a range.
- Evidence: 16fdf255, e06761fe, 5d02f5d7; README "Inputs".

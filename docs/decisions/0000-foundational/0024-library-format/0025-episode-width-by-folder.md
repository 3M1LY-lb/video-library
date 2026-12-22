# Give episode numbers one width per folder

Date: 2026-11-30
Status: Accepted

## Context

The first rule gave 3 digits to each episode number of a run when one
number of that run reached 100. Two runs for one show thus wrote two
widths, such as a kept `x.s01e01` beside a new `x.s01e002`.

## Decision

`check` refuses a folder whose episode videos use two widths. `plan`
gives each folder of episode videos 3 digits when a number of the folder
is 100 or more, and 2 digits otherwise, and renames its kept videos to
that width. The show rule key `episode_digits` overrides the width.

## Options considered

### One width per folder (chosen)

- A film of a show at number 900 widens only its own folder. [pro]
- A folder that grows past 99 renames its kept files. [con]

### One width per show

- Each episode name of a show has one width. [pro]
- One number of 100 or more widens each season of the show. [con]

### One width per run

- `plan` does not read the kept names of the library. [pro]
- Two runs for one show write two widths. [con]

## Rationale

A width per run let the library drift. A width per show widened each
season for a film at 900 (0027). The owner ruled the folder as the unit.

## Consequences

- Accepted on 2026-11-30 with the show as the unit; on 2026-12-09 the
  folder became the unit, and later kept files took the new width.
- Evidence: 9c8e2857, e65a6ece, 046b7fa1, 6ff5d585; README "Inputs".

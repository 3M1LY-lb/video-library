# Hold back the rows of an open case until the owner rules

Date: 2026-11-24
Status: Accepted

## Context

Some choices need a person, such as which copy of an episode to keep.
Such a case touches a few rows of a batch of hundreds.

## Decision

`plan` opens a case for each such choice, marks its rows with the case
id, and lists the options in `RULINGS.txt`. `preflight` and `apply`
refuse a row with an open ruling, and the other rows run. The owner
rules in the catalog (0005), and the next `plan` settles the rows.

## Options considered

### Hold the rows of the case (chosen)

- The rest of the plan runs, and one ruling settles a whole case. [pro]
- A held row has a provisional name that some checks skip. [con]

### The tool chooses

- The plan runs at once, without a ruling step. [pro]
- A file leaves the library on a blind choice, without a review. [con]

### A stop of the plan

- No row runs before the owner decides. [pro]
- One open question blocks the whole batch, each other folder too. [con]
- The owner writes one rule per stop. [con]

## Rationale

The owner ruled that the tool asks each time. A hold asks and does not
block the rest of the batch. A choice by the tool removes a file without
a review, and a stop leaves the owner to fix each stop by hand.

## Consequences

- `apply` never writes a provisional name to the drive.
- Evidence: b4e38c56, 00f353cd; README "Plan files".

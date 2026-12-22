# Refuse control characters and path escapes in each input

Date: 2026-11-27
Status: Accepted

## Context

A name on a drive can hold any character, a line feed and a tab
included. The tool reads tables where a line feed ends a row and a tab
ends a field. A value with a line break can add rows, or end a held row
before its ruling field, so that `apply` runs the row before its ruling.
The plan that the owner reads is then not the plan that runs.

## Decision

Each reader of a table reads bytes and ends a line at a line feed only,
so a carriage return stays in its line. The listing and `check` refuse
an absolute path, a `.`, `..`, or empty part, and a control character.
A ruling id has 1 fixed form. `plan` stops at a control character in a
field of `plan.tsv`. The rename refuses a NUL.

## Options considered

### Refuse each bad value where it enters (chosen)

- A crafted value stops the tool before it writes a plan. [pro]
- A real name with a control character stops the plan. [con]

### A README note only

- The tool reads each name as before. [pro]
- The user must check each listing by hand before each plan. [con]

## Rationale

A row that a line break forges can pass `check`, and `apply` then runs
a held row. A split at each Unicode line break, or a read that turns a
carriage return into a line feed, opens the same gap, so 1 line reader
serves each table.

## Consequences

- Each new input that reaches a name or a path needs the same refusal.
- Evidence: cf23e146, ad1a79c7, 8c0537b8, 92c24f89; README "Plan
  files", "Inputs".

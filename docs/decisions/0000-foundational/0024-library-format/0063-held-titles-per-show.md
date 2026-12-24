# Record in the `INFO.yaml` of a show that it keeps its held titles

Date: 2026-12-23
Status: Accepted

## Context

A held file name can hold another episode title than the database. The owner
sometimes wants the held titles of 1 show, such as when the titles of the
database make a name too long. Without a record, each later plan of the show
asks for the same renames again.

## Decision

The owner can choose per show that it keeps its held titles. The `INFO.yaml`
of the show records the choice as the line `held_titles: true`, after the
line `tmdb`. The catalog key `held_titles` sets or drops the line, and `plan`
carries it from the old `INFO.yaml` of the show to the new one.

## Options considered

### A line in the `INFO.yaml` of the show (chosen)

- The record moves with the folder (0009). [pro]
- 1 line holds the choice for all episodes. [pro]
- An older version of the tool stops at the line. [con]

### A `title` key per video in each catalog

- It needs no new line. [pro]
- The owner writes the same rules again for each plan. [con]

### A file outside the library

- The form of `INFO.yaml` does not change. [pro]
- The choice does not move with the folder. [con]

## Rationale

The choice is a fact of the folder, as the TMDb id is, and the record grows
by key (0009). `true` is the only value, so each meaning has 1 form: no line
means that the owner did not make the choice.

## Consequences

- The value of a rule wins, else the line of the old file counts.
- The line is a choice for a show. `plan` and `check` refuse it in a film
  folder.
- This record decides the line, not its use: a later record decides which
  command reads the line for a name, and how.
- Evidence: 26036e4a, 1573e875, 6b5cf616, 1363bf25, 2838fc3a.

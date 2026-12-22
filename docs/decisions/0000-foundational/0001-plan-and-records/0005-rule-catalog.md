# Declare the intent of a batch in 1 TOML catalog of rules and rulings

Date: 2026-11-24
Status: Accepted

## Context

A new name needs facts that no old name holds: the folder name of a
show, the count of regular seasons, the title of a film, a label that
sets two copies apart, or the choice to remove a file. These facts are
judgements of the owner, not facts of the drive.

## Decision

The intent of a batch is one catalog, a TOML file. A `[[rule]]` table
matches old paths with a regular expression and states the target, and
the first matching rule decides a file. A `[[ruling]]` table records
the outcome of one open case (0006). `plan` reads the catalog and stops
at each faulty table, with a line that names the rule.

## Options considered

### One TOML catalog of rules and rulings (chosen)

- Each judgement of a batch sits in one file. [pro]
- `plan` and the check (0003) judge one intent. [pro]
- The reader must test each key, value type, and id. [con]

The sources record no other option.

## Rationale

The catalog and its rulings stay out of the save file (0007), because
they carry a judgement, and the save file holds facts. TOML fits
because Python reads it with its standard library, and the tool does
not need a third-party package (inferred from the code and the README).

## Consequences

- The reader treats the catalog as untrusted input. A ruling id has one
  fixed form, so that no line break in an id can end a row of
  `plan.tsv` (ad1a79c7).
- A value of a wrong type stops `plan` with a line that names the rule.
- `check` must take the catalog that `plan` read (`--catalog`).
- Evidence: 9f629387, ad1a79c7; README "Inputs".

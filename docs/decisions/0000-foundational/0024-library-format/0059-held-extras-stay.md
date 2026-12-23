# Keep a held extra in `extras/` under its own name

Date: 2026-12-22
Status: Accepted

## Context

Record 0034 puts a new extra into `extras/`. It does not say what a plan
does with the extras that a library folder holds already. A rule with
`extra = true` renamed each held extra whose name was not in the library
form, flattened a sub folder, and stopped at 2 names of 1 form.

## Decision

An extra stays in `extras/`. Under a rule with `extra = true`, a held file
keeps its path while its library folder keeps its name, unless the rule
names the extra. When the library folder gets a new name, the whole
`extras/` folder moves along: the videos take the library form, and each
other file keeps its place below `extras/`. A file that follows an extra
stays or moves with it. The rule holds for a show, a film, and a
collection.

## Options considered

### The rule places the extra at its own path (chosen)

- A held name, a sub folder, and 2 names of 1 form stay. [pro]
- The new `INFO.yaml` gets an entry from the old values, so the rule does
  not need `kept_entries`. [pro]
- A held name can stay out of the library form. [con]

### `plan` carries the entries of a kept extra by itself

- A `keep` rule alone holds the extras. [pro]
- A folder with a new name still needs a ruling for each extra. [con]
- An entry key that also covers a placed video still stops the plan. [con]

### The rule gives each extra the library form

- Each name has 1 form. [pro]
- The plan renames files that the owner named by hand. [con]

## Rationale

The player does not scan `extras/` (0034), so the name of an extra serves
only the owner. A rename gives no value and can join 2 names.

## Consequences

- An extra of a film reaches its place by a rule, as an extra of a show
  does.
- `plan` still carries no kept entry by itself. The stops for a video that
  a `keep` rule holds stay.
- Evidence: 007d506a, d0135dd8, 0149cb15, f6fa7556, 080c115a, 0675b54f,
  786d170e, 616258c5, fc4dbbaf, 1d88d460, 6d8e628b, 972cc5c0, d3eeb12e,
  67db127a, 61e9275c.

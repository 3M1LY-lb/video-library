# Let `tidy` place each held extra by a rule, without a ruling

Date: 2026-12-23
Status: Accepted

## Context

An extra stays in `extras/` under a rule with `extra = true` (0059). `tidy`
did not write that rule. It gave each held extra the action `remove` and a
ruling, so the first plan of an untouched catalog emptied `extras/`.

## Decision

`tidy` writes 1 rule with `extra = true` for the folder `extras/` of a show
or a film, above the rule of the title folder. A file that the rule places
gets no ruling. When the old `INFO.yaml` stays, each extra gets a `keep` rule
instead. A file that would stop `plan` under the rule gets a ruling that
recommends `keep`.

## Options considered

### 1 rule for the folder (chosen)

- The extras stay, or move along with the folder, without a hand step. [pro]
- The new `INFO.yaml` gets the old values without `kept_entries`. [pro]
- `tidy` must know which files stop `plan` under the rule. [con]

### A `keep` rule for each extra

- No extra changes its name. [pro]
- `plan` stops on each entry of a kept video, and `tidy` reads no
  `INFO.yaml` to name its key. [con]
- An extra stays behind when its folder gets a new name. [con]

### A ruling for each extra

- The owner sees each file before it stays. [pro]
- A folder with many extras needs as many decisions, all with 1 answer.
  [con]

## Rationale

The place of an extra is certain (0034, 0059), so a ruling asks a question
that has an answer.

## Consequences

- `tidy` still reads no text. `plan` can stop at a Kodi `.nfo` file in
  `extras/` without its video. In a folder that gets a new name, it also
  stops at 2 subtitles or 2 `.nfo` files whose names differ only in letter
  case.
- In a folder that gets a new name, a file with a ruling stays in the old
  folder, so the folder splits. After an apply, a move by hand joins the 2
  folders.
- A folder `Extras/` in another letter case, and an `extras/` in a season
  folder, keep their rulings.
- Evidence: ecea7ffe, 40411058, 8c560c77, 4cc3ffa2, 1d68740a, b8800d41,
  108e9346, d81a2910.

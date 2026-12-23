# Put extras in `extras/` with a `.nomedia` file and an entry each

Date: 2026-11-24
Status: Accepted

## Context

The player scans each folder of a library source for videos. An extra
of a show or a film, such as a clip, is no episode and no film of the
database.

## Decision

An extra goes into the `extras/` folder of its show, its film, or its
collection, such as `shows/x/extras/x.clip.mp4`. `plan` creates an empty
`.nomedia` file in each extras folder that gets a new extra and holds
none. Each extra video gets an `INFO.yaml` entry, as an episode does.

## Options considered

### An `extras/` folder that the player skips (chosen)

- The player does not scan the extras, so they stay out of the episode
  and film lists. [pro]
- The player does not show the extras. [con]

The sources record no other option.

## Rationale

An extra matches no episode and no film of the database, so a scan by
the player would put it into a wrong list (inferred from the code and
the README). The owner ruled that an extra gets an `INFO.yaml` entry,
as an episode does.

## Consequences

- `check` does not test an extra name against the name reading of the
  player.
- A catalog rule with `collection` and `extra = true` places an extra of
  a film collection.
- A listed `.nomedia` that no rule matches gets a `keep` row while
  another file stays in its folder, and a `remove` row when the plan
  empties the folder, so that the plan can remove the folder.
- Evidence: a5ad4325, 1572d5fb; README "Plan files", "Inputs".

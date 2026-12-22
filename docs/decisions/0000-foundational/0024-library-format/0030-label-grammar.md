# Put the label after the title: edition, language, then 3D last

Date: 2026-12-01
Status: Accepted

## Context

A copy label names an edition, an audio language, or a 3D layout. The
tool put an episode label between its code and its title, a film label
after its title, and a 3D label as `.<layout>.3d`.

## Decision

The label of each copy follows the title, for a film and for an episode,
in the order edition or version, language, then the 3D part
`.3d.<layout>`, such as `x.s01e02.pilot.extended.en.3d.hsbs.mkv`. The
words of the rule key `label` stand in the order that the rule gives.

## Options considered

### After the title, with `.3d.<layout>` last (chosen)

- A name reads as "title (extended)", in 1 order for both kinds. [pro]
- The player cuts `3d` from a title, but no layout word. [pro]
- A 3D name in the old order needs a rename plan. [con]

### A label after the episode code

- The label sits beside the code that it qualifies. [pro]
- The player reads `s01e02.3d` as part 3 of episode 2. [con]

### `.<layout>.3d`

- The first 3D names of the library keep their form. [pro]
- Without a year, the player reads the layout word into the title. [con]

## Rationale

The owner ruled both orders: a title reads as "title (extended)", and
the layout is a property of the 3D format.

## Consequences

- Changed on 2026-12-06: `en.3d` and a bare `3d` are no 3D labels.
- `plan` and `check` still accept the old order of the 3D label.
- Evidence: 5185f942, 54e6e615; README "Two copies of an episode".

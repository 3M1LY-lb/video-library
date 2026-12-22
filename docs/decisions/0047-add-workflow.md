# Add new films by scan, identify, and add

Date: 2026-12-13
Status: Proposed

## Context

A planner wrote the drive listing by hand, called 3 lookup commands per
arrival, and wrote its rule by hand. 1 film took about 15 to 20 steps.
That count is an estimate, not a measure.

## Decision

`inspect scan` saves the library from a walk of the drive. `identify`
reads each arrival against the save file and the TMDb cache in 1 call,
and prints its questions or its rule. `add --plan` writes a plan folder
and changes no library file. A later `add` call moves or copies a film.

## Options considered

### Scan, identify, and add (chosen)

- 3 to 5 steps per film in place of 15 to 20, by estimate. [pro]
- Each command answers for several arrivals in 1 call. [pro]
- No command moves a film by the new route yet. [con]

The sources record no other option.

## Rationale

The owner set this direction on 2026-12-13, to cut the cost of each
addition of a film. The first 2 commands use the classes of the library
tree (0044) without a change. That reuse is the aim of the refactor
(inferred from the code and the README), not a measured saving.

## Consequences

- The workflow reorders the refactor route of 0046.
- `add --plan` plans films only. A series goes through `plan`.
- A rule of `identify` fits only its own arrival below the root of the
  save file, and a question stops the add before it reads the library.
- `inspect scan` opens no file, follows no link, and stays on 1 device.
- Built so far: `inspect scan` (056d4e4f), `identify` (a9a5786f,
  937d7789), and `add --plan` (c0588d9b, b5cf313a); README "`add --plan`".

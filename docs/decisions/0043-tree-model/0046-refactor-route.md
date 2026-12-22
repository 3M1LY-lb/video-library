# Refactor in steps of 1 PR with no output change, re-cut by measured cost

Date: 2026-12-12
Status: Accepted

## Context

Feature builds go on during the tree refactor (0044). A step that
breaks `main` or changes an output stops them.

## Decision

Each step is 1 PR that keeps `main` working and changes no output
(0045). After each merged step, the project cuts the rest of the route
again from its measured cost and gain.

## Options considered

### Steps with no output change, re-cut after each step (chosen)

- `main` works after each step, and builds land between steps. [pro]
- Each step pays the fixed cost of 1 PR. [con]

### The plan side only, each step just ahead of the build that needs it

- It changes the least code before a build needs the tree. [pro]
- `check` and films stay outside the model, against 0044. [con]

### A stop after the step that stages the copies of a show

- The stop leaves no code without a reader. [pro]
- The insert of a new film or show into the tree does not come. [con]

## Rationale

The first route forecast about 15 retired derivations for 1 step, and
the step retired 1: most derivations of `plan` read a target or a rule,
not a listed path. A re-cut after each step caught that premise early
(inferred from the code and the README).

## Consequences

- 7 steps merged, from 4c4a4794 to 3030ae53.
- An output change on purpose is stated, pinned by cases, and reversible.
- 2026-12-13: the owner set a new direction (0047); the rest waits.

# Count 2 actor images of 1 name and 1 size as 1 picture

Date: 2026-12-01
Status: Accepted

## Context

The files of 1 library folder share 1 `.actors/` folder, with 1 image per
actor name. 2 copies of a film can bring an image of 1 actor for 1 path.

## Decision

Of 2 actor images with 1 name and 1 listed size, `plan` keeps the kept
file, else the first old path, moves the other to `_removed/`, and counts
it as an actor namesake.

## Options considered

### Equal name and equal size count as 1 picture (chosen)

- The owner writes no rule for a namesake of equal size. [pro]
- Equal size is evidence, not proof, of equal content. [con]

### A blind choice

- Small code, and no input beyond the listing. [pro]
- An image of other content leaves without a review. [con]

### A hash read of each file

- The hash proves equal content. [pro]
- The owner runs a full read of the drive before the plan. [con]

## Rationale

The owner ruled that equal name and equal size count as 1 picture for
actor images only; a hash proof holds for each other kind of file. A rule
key per film repeats in each film rule and needs a test of agreement.

## Consequences

- The other image stays in `_removed/`, so the owner can get it back.
- Evidence: 068ac62b; README "Inputs".

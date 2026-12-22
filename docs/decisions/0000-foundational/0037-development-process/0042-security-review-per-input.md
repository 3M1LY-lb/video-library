# Review the security of each new input path before it merges

Date: 2026-11-27
Status: Accepted

## Context

Each input of the tool reaches the names and paths that it writes,
moves, or deletes on a drive: a listing, a stream table, a catalog key,
a save file, a folder walk. One odd value in an input can become a row
of a plan that acts on a file outside the intent of the owner.

## Decision

A change that adds an input, or a new way to read one, gets a static
security review before it merges. Each finding becomes a fix in that
change or a tracked task. A change that adds network access gets the
review of its design before the build.

## Options considered

### A security review per new input path (chosen)

- A review looks for the value that the author of the change did not
  expect, which a test of the intended values does not reach. [pro]
- A finding lands as a fix while the change is fresh. [pro]
- Each new input costs 1 more step before the merge. [con]

The sources record no other option.

## Rationale

The threats are general to a tool that turns text into file operations.
A line break or a control character in a name can split 1 row into
several. A value with escape sequences can reach written files and the
screen. A gap between a check of a path and a write to it can lose a
file that appears in between. A pattern that fits more than its own
folder can act on other files. Each new input opens such a route again
(inferred from the code and the README).

## Consequences

- The README states the stops and refusals of each input, so a user
  knows what the tool refuses.
- Evidence of fixes after such reviews: cf23e146, 92c24f89, dacdb271, 937d7789.

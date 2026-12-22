# Ship a guide for an agent in the package, and print it with `skill`

Date: 2026-12-09
Status: Accepted

## Context

An agent can run the commands of the tool. It reads a guide before its
first command: what each command does, the inputs and the catalog keys,
the run in order, and the next step after each stop. A guide that lags
behind the command line gives the agent a wrong command or option.

## Decision

The package holds the guide as `SKILL.md`, and `video-library skill`
prints it without its frontmatter. A change of a command, an option, or
a catalog key changes the guide in the same change. The integration
tests name each command, option, or catalog key that the guide lacks,
parse each example command of the guide, and cap the printed guide at
400 lines and 20480 bytes.

## Options considered

### A guide in the package, with tests (chosen)

- The installed tool prints the guide of its own version. [pro]
- The tests find each command, option, or key that the guide lacks.
  [pro]
- Each change of the command line also changes the guide. [con]

The sources record no other option.

## Rationale

Without the `skill` command, no command prints the guide for an agent
(3bd0e729). The guide ships with the code, so an agent reads the guide
of the version that it runs (inferred from the code and the README).

## Consequences

- `skill` prints with a plain print, because the escaping print of the
  other commands replaces each line feed (3bd0e729).
- The README and the guide both describe each command, so a change of a
  command changes both.
- Evidence: 3bd0e729, 941569e6, d0db2358; README "Commands".

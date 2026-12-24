# Cap the printed guide at 480 lines and 24576 bytes

Date: 2026-12-24
Status: Accepted

## Context

An integration test caps the guide that `skill` prints at 400 lines and
20480 bytes (0048). The guide holds 396 lines and 20479 bytes. Each new
command, option, and stop needs its sentence in the guide. At this cap, each
change that adds a sentence must cut the text of another command, so the
guide loses stops and ways out.

## Decision

The cap of the printed guide is 480 lines and 24576 bytes (24 KiB). This
record changes the 2 caps of 0048. The rest of 0048 holds.

## Options considered

### Raise the cap (chosen)

- A new command, option, or stop gets its sentence, and the text of the
  other commands stays. [pro]
- The guide still has a cap, so each change weighs its guide text. [pro]
- An agent reads up to 4096 bytes more before its first command. [con]

### Keep the cap, and cut text at each change

- The guide stays as short as before. [pro]
- The guide loses content that an agent needs after a stop. [con]
- Each change of the command line becomes a rewrite of other text. [con]

### Print the guide per command, with a short common part

- An agent reads only the text that it needs. [pro]
- It is a new feature with its own tests. [con]
- An agent that needs the whole run reads as much as before. [con]

## Rationale

The guide exists to give an agent the next step after each stop (0048). A
cap that removes those steps works against the guide. The higher cap costs a
longer read, and it needs no change of the command line.

## Consequences

- A change can add its sentence to the guide without a cut elsewhere, until
  the guide reaches the new cap.
- The guide per command stays open for a later decision.
- Evidence: README "Commands"; the size test in
  `tests/integration/test_guide.py`.

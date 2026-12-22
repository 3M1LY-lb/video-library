# Make each stop line name its object, both sides, and a way out

Date: 2026-12-06
Status: Accepted

## Context

A refusal or a stop line is often the only help that a reader has. Many
such lines of `plan`, `check`, `preflight`, and `apply` named only a
cause or printed Python text. Each such line cost a search of the code.

## Decision

A line passes when a reader with only the line, `plan.tsv`, and the
catalog can act without a search. The line names its object and both
sides of a conflict, and it states the cause in the words of the inputs.
It names a way out, or its cause makes the way out plain.

## Options considered

### Object, both sides, and a way out (chosen)

- The reader acts on the line alone. [pro]
- The present text stays a prefix, and the new part follows a semicolon. [pro]
- The lines grow longer, and each new stop needs a text of its own.
  [con]

### The cause only

- The lines stay short, and the present text does not change. [pro]
- The reader looks up the rule or the row in the code. [con]

## Rationale

The owner asked for lines that state what resolves a conflict. Where no
single way out serves every case, as in a failed probe of the drive, the
line states what a run needs.

## Consequences

- Each new stop or refusal line follows the same standard.
- Evidence: a61f4b19, eb003fc0, a81adc84.

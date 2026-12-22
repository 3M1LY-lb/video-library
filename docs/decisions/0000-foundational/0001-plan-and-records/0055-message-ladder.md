# Choose a note, a question, or a stop by the effect on the result

Date: 2026-12-22
Status: Accepted

## Context

A command can meet a fact that the plan does not expect. It can then
print a note, ask a question, hold a row, or stop. Each case had a
decision of its own, so no rule answered a new case.

## Decision

The effect on the result chooses the message:

- A fact that changes nothing gives a `note:` line, and the run goes on.
- A choice of the owner gives a `question:` line or a held row: the tool
  does not make the choice. A held row lets the other rows of the plan
  run (0006).
- A result that would be wrong gives a stop with a way out, and nothing
  runs.

## Options considered

### 1 ladder of 3 steps (chosen)

- 1 rule answers each new case. [pro]
- A question always means a choice that the tool cannot make. [pro]
- The author of each new message must first name its effect. [con]

### Each case decided alone

- Each message fits its own case. [pro]
- 2 like cases can get 2 different answers. [con]

### A stop for each doubt

- No doubtful row runs. [pro]
- 1 small doubt blocks a whole batch. [con]

## Rationale

Only a wrong result justifies a stop of the plan. A question costs the
attention of the owner, so the tool asks only what it cannot decide.

## Consequences

- The held rows of 0006 belong to the middle step of the ladder.
- Each stop names a way out (0012), and bad input gives a stop (0020).

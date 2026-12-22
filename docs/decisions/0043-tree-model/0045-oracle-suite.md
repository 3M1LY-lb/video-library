# Pin the output of `plan` and `check` byte for byte before the refactor

Date: 2026-12-11
Status: Accepted

## Context

The tree refactor (0044) moves `plan` and `check` onto new classes. The
unit suites test private names, so the refactor rewrites them, and a
rewritten test cannot show that the output stays the same.

## Decision

An oracle suite under `tests/oracle/` holds small cases, 87 at the
start, each with its inputs and the expected outputs of `plan` and
`check`. 1 test compares each output file byte for byte. A commit
changes an expected file only when its message states the change.

## Options considered

### An oracle suite at the command-line boundary (chosen)

- It tests outputs, which no change of a private name touches. [pro]
- It runs in the test process, so coverage measures each case. [pro]
- It reports about half of deliberate breaks, so it alone is no proof. [con]

### The present suites alone

- It does not need a new suite. [pro]
- The unit suites churn with each private name that moves. [con]

## Rationale

The outputs of the 2 commands are what the refactor must not change.
The measured strength of the suite stays near half of the deliberate
breaks, so blind cases do not close the gap. Each later step breaks 2
to 3 lines of a function before it moves it, and adds a case for each
break that no case reports.

## Consequences

- The suite grows with each step of the refactor.
- A known defect stays pinned as it is until its fix, so a case can
  hold a wrong output on purpose.
- Evidence: 0728cc98; README "Tests".

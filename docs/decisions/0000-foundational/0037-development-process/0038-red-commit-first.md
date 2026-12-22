# Land each cycle as a failing test commit, then the commit that passes

Date: 2026-11-24
Status: Accepted

## Context

A test that comes after the code can pass for a wrong reason. The
history then does not show that the test ever caught the fault that it
names.

## Decision

Each test-first cycle lands as 2 commits. The first adds the new tests
and a stub, under a `test(RED):` header. At that commit only its own new
tests fail, and lint and format pass. The next commit makes them pass.

## Options considered

### A red commit before each green commit (chosen)

- The history shows that each new test fails without the change. [pro]
- The failure at the red commit names the cause of the failure. [pro]
- Each cycle costs 1 more commit, and the gate fails at it. [con]

The sources record no other option.

## Rationale

A test that never failed shows nothing about the code that it tests
(inferred from the code and the README). The red commit records the
failure before the change, and the next commit records the change that
ends it. A failure by a stub or by an assertion counts as red. A failure
by a typo or an import error does not, so each PR states the tests that
fail at each red commit and why.

## Consequences

- The gate passes at each commit apart from a commit with a `(RED)`
  header, so a check of each commit leaves out the red commits.
- A test that passes on arrival, because the code exists, needs another
  proof: a break of the covered statement must make it fail.
- Evidence: bc27e428, 68af7453; README "Tests".

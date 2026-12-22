# Hold the statement coverage at 100% over both suites

Date: 2026-11-25
Status: Accepted

## Context

The coverage gate measures the statements that both test suites run.
The first floor was the measured total, rounded down: 98%. Under such a
floor, a new statement without a test passes while the margin holds.

## Decision

`fail_under` in `pyproject.toml` is 100, and the gate compares the total
at 2 decimals. A statement leaves the total by a test or by its removal,
never by an exclusion mark.

## Options considered

### A floor of 100% (chosen)

- Each statement that a change adds needs a test that runs it. [pro]
- A contributor writes a test for each rare branch, or removes it. [con]

### The measured total, rounded down

- It needs no test work at once. [pro]
- A new statement without a test passes while the margin holds. [con]

## Rationale

The rise to 100% covered or removed each statement that the old floor
let pass. That work removed unreachable cases and found a defect: a
rare letter after an episode number made `check` stop with a traceback.
A floor below 100% hides the next such statement inside the margin
(inferred from the code and the README).

## Consequences

- The gate measures statements, not branches, so 100% does not show an
  untested branch.
- The total leaves out code that a command-line test runs in a child.
- A refactor keeps old and new code covered until the old code retires.
- Changed on 2026-11-27: the floor rose from 98% to 100%.
- Evidence: d2cebf7e (98%), 54db6db3 (100%); README "Pixi environment".

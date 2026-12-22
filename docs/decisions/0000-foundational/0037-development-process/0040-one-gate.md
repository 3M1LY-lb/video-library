# Run 1 gate, `pixi run matrix`

Date: 2026-11-25
Status: Accepted

## Context

A change is green only when 6 checks pass: 3 test suites, lint, a
format check, and coverage. A contributor needs 1 command that answers
for all 6, on the oldest Python that the tool supports.

## Decision

The pixi task `matrix` runs the 6 checks as 1 gate, and each check also
runs alone as its own task (`pyproject.toml`, README "Pixi
environment"). The pixi environment holds Python 3.12 and the
development tools. The tool and its tests do not need pixi.

## Options considered

### 1 gate task over 6 single tasks (chosen)

- 1 command answers whether a change is green. [pro]
- A later CI job needs only that command. [pro]
- `matrix` runs the unit and integration suites twice: alone, and
  under coverage. [con]

The sources record no other option.

## Rationale

The gate and its tasks live in 1 file with the project, so each
contributor runs the same checks with the same tool versions. Python
3.12 is the oldest version that `requires-python` allows, so a pass
holds for each supported version above it as well. The tool stays free
of pixi, so a user runs it with a plain `python3`.

## Consequences

- Each PR states that the gate passes at each commit apart from the red
  commits (0038).
- A rule for the gate, such as the coverage floor (0039), lives in
  `pyproject.toml` beside the task.
- Evidence: 4f1a89a0, d2cebf7e; README "Pixi environment".

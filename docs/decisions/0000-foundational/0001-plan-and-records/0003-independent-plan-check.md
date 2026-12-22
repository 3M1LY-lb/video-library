# Check each plan apart from `plan`, also before each drive run

Date: 2026-11-24
Status: Accepted

## Context

A person adds a row by hand for a file that `plan` cannot place, and a
script can add rows. A test inside `plan` sees only its own rows.

## Decision

A separate command, `check`, tests each row of a plan table against the
listing and against fixed invariants: safe paths, one row per new path,
names that Kodi reads as intended (0004), and an open ruling on each
held row (0006). It reads plan files and the listing, never the drive.
`apply` and `delete` run the same check first and stop at its refusal.

## Options considered

### A check apart from the planner (chosen)

- It tests a hand row as it tests a row of `plan`. [pro]
- No drive run starts from an unchecked plan. [pro]
- Each new refusal also stops the run of a waiting plan. [con]
- Without the preview of a plan part, it skips a test. [con]

The sources record no other option.

## Rationale

A planner can write rows by hand, so the tool cannot trust a row
because `plan` wrote it. A check that read only the listing and the
table passed a hand row without an `INFO.yaml` entry.

## Consequences

- Since 2026-12-01, `preflight` also runs the check. Before, a plan part
  passed `preflight` and then failed the dry run of `apply`.
- `--preview` gives the check the preview of another plan part.
- Since 2026-12-02, `--catalog` gives the check the catalog that `plan`
  read: it then also tests kept files, and stops at a faulty catalog.
- `check` shares some helpers with `plan`, such as the test of a 3D
  label, so a fault in a shared helper reaches both.
- Evidence: 4813dc39, 9739f32d; README "Commands", "Apply an approved plan".

# Show each hidden character in its escape form

Date: 2026-11-27
Status: Accepted

## Context

The owner approves a plan from its review files and its output lines.
A name or a stream value can hold an
escape sequence, a bidi control, or a character that shows as nothing.
The reader then sees text that differs from the plan.

## Decision

Each output line and each review file shows each hidden character in
its escape form, such as `\x1b` or `\u200b`. Each file that the tool
reads back keeps the real text: `plan.tsv` holds the real name. An
`INFO.yaml` escapes control characters only, and its reader refuses a
raw one.

## Options considered

### Escape the shown text (chosen)

- No review file or output line acts on a terminal or hides text. [pro]
- The plan still names the real file on the drive. [pro]
- The escape form is not unique: the text `\x1b` shows as ESC. [con]

### Refuse each name or value with such a character

- The review files do not need an escape form. [pro]
- A stream value comes from inside the video file, and the owner cannot
  rename it (inferred from the code and the README). [con]

## Rationale

A replacement in the shown text alone keeps each byte that the tool
reads back.

## Consequences

- Each output line passes through 1 escape function.
- An `INFO.yaml` that an earlier version wrote with a raw control
  character stops `plan` for its folder until a person edits it.
- Evidence: a3a9b034, 644200b2, f95b71fa, 09b85052; README "Plan files".

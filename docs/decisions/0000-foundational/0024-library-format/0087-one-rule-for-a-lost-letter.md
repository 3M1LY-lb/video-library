# Let 1 rule decide whether a name loses a letter

Date: 2026-12-27
Status: Accepted

## Context

A name keeps only the letters that have an ASCII form (0084). 2 rules decided
whether a title loses a letter: 1 in `names.py` for the note, and 1 in
`tidy.py`. They gave different answers: for the digit U+0663, `tidy` counted a
loss, and the note did not name it. `plan` gave no note at all. A letter whose
NFKD form is a capital ASCII letter, such as U+2102, went from the name.

## Decision

`names.py` alone decides whether a name loses a letter or a digit. `tidy`,
`identify`, `add`, and `plan` each print the note from that 1 rule. The note
stops nothing.

A letter whose NFKD form is a capital ASCII letter stays in lower case, so
U+2102 gives `c`. A symbol whose NFKD form holds capital ASCII letters can
still lose them without a note: U+2122 goes, and U+2116 leaves `o`. The README
names this limit.

This record supersedes 0084 in part. These sentences of 0084 do not hold:

- "A modifier letter, such as U+02BC, stands for an apostrophe, so it gives
  no note." Not each modifier letter does: U+1D2C stays as `a`.
- "Each other letter without an ASCII form still goes without a break." A
  letter whose NFKD form starts with a space breaks the word: U+FC5E.
- "The note of 0058 on a lost symbol now names such a letter, and also a sign
  `*` directly beside a letter, which stands for left-out letters." The note
  also names a digit, such as U+0663, but not each letter.
- "The note names each other letter without an ASCII form, and the run goes
  on." The run goes on, but a letter for an apostrophe gives no note: U+02BC.

## Options considered

### 1 rule in `names.py` for each command (chosen)

- Each command gives the same answer for the same title. [pro]
- The rule stands beside the code that makes the name. [pro]
- A held name without such a capital letter form gets a new name. [con]

### A second rule in `tidy.py`

- No answer of `tidy` changes. [pro]
- 2 rules for 1 question can give 2 answers, as for U+0663. [con]

### A stop in `plan` at a lost letter

- No letter goes without an answer of the owner. [pro]
- 1 title stops the plan of a whole batch, which 0084 rejects. [con]

## Rationale

The code that drops a letter knows best what it drops, so the answer belongs
there. A lost letter changes the name but not the result of the run. For that
reason 0084 and a ruling of the project owner chose the note and not a stop.

## Consequences

- A title with a letter such as U+2102 takes another name than before, and
  `tidy` proposes the new name for a held name.
- A new command that makes a name takes its note from `names.py`.
- Evidence: 5ccb3b7a, 1fb87fe7, 3c3a5f6d.

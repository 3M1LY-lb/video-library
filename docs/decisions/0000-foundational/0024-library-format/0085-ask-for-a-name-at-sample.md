# Ask for a name by hand for a film with the word `sample`

Date: 2026-12-27
Status: Accepted

## Context

Kodi skips a video with the word `sample` in its name. A film such as
`Tale Sample` of 2001 takes the name `tale.sample.2001` from its title, so
Kodi never shows it, and `check` refuses the plan. No name with that word
works. `tidy`, `identify`, and `add` gave no way out: they wrote the refused
name, and `tidy` also put it back in place of a name by hand.

## Decision

A film whose title holds the word `sample` gets the question of 0076: the
owner gives the film a name by hand, with a pin, and `tidy` keeps that name.
The question says that Kodi reads nothing from the name, because of the word.
A name by hand with the word `sample` gets the question again.

This record supersedes 0076 in part. These sentences of its consequences no
longer hold for the title of a film:

- "1 reading of a name, by the replay of 0004, gives the question and tests
  the name by hand." The word `sample` gives the question without the
  replay.
- "The question covers only a name that the replay cuts." It also covers a
  name with the word `sample`.
- "`check` can refuse a title for another reason, such as a word that it takes
  for a sample." That word now gives the question before the plan.

## Options considered

### The question of 0076 (chosen)

- The owner has 1 way to name a film that Kodi does not read. [pro]
- The owner chooses the words, and the folder name records them. [pro]
- Each such film needs a rule by hand and a pin 1 time. [con]

### A name without the word, by rule

- The owner does nothing. [pro]
- The tool changes a title without a word of the owner. [con]

### The refusal of `check` as the only signal

- The tool does not change. [pro]
- The refusal comes after the plan and names no way out. [con]

## Rationale

A cut name and a skipped video are the same fault for the owner: Kodi does not
find the film by the name of its title. The same question answers both, so a
second way would only add a rule to learn. As in 0076, no rule can tell which
words replace the word, so a person chooses them.

## Consequences

- A film that already stands at a name with the word gets the question too.
- The title of a show with the word gets no question yet.
- A `--label` with the word gets no question either.
- Evidence: 70b63cd9, b85b9241.

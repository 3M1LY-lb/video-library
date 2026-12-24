# Keep an outside value out of the words of the tool

Date: 2026-12-24
Status: Accepted

## Context

A line of the tool puts a path, a title, or a typed text into a sentence.
0021 gives each hidden character its escape form, but that form is not
unique: the text `\x1b` and the character ESC show in the same way. A name
in a sentence also needs a clear start and a clear end. The owner and the
agent decide by these lines, so each value needs 1 form.

## Decision

A `question:` or `note:` line holds only words of the tool, slugs, and
numbers in its first field, and each outside value follows as a `key=value`
field after a tab. Each other line shows an outside value in the sentence:
a name of plain characters as it is, and any other value in single quote
signs. A text that a person types in the catalog always stands in quote
signs. In both forms a backslash doubles and a hidden character takes its
escape form, so 2 different values never look the same for that reason. A
labelled line of a review file shows its value without quote signs, by the
same escape rule. A test over the source refuses a new value in the first
field, in each module that it does not list as waiting.

The modules and the review files take the form one at a time. The stops in
the words of `catalog.py` and the stops of `health.py` follow it, apart from
the reason that Python gives for a bad regular expression or for bad TOML.
The test lists the modules that wait.

## Options considered

### Fields in questions and notes, quote signs in other sentences (chosen)

- The first field of a question is fixed text, so a reader knows the whole
  question before the first value. [pro]
- A stop keeps its object in its sentence, as 0012 states. [pro]
- A plain name shows as it is, so most lines keep their look. [pro]
- The tool has 2 forms, and an author must choose by the kind of line. [con]

### Quote signs in each line

- The tool has 1 form. [pro]
- A text from outside stays inside the sentence that asks for an action.
  [con]
- It leaves the README form of a `question:` line, where a field after a tab
  holds data. [con]

### Fields in each line

- An agent reads each value in the same way. [pro]
- Each stop changes, and its sentence no longer names its object. [con]

## Rationale

A question and a note go to an agent first, and a field is easy to read by
a program. A stop goes to a person, who needs the object in the sentence.
Both forms share 1 escape rule, so a value that moves between them keeps its
meaning.

## Consequences

- The form closes the open point of 0021: a typed `\x1b` shows as `\\x1b`.
  No part of 0021 changes.
- A quoted value reads back as a Python literal.
- A stop that prints inside a field doubles its backslashes again. 1 read of
  the field gives back the exact stop.
- The test reads the source, so it cannot tell a path from a number, and it
  does not follow a value through a name. The review of each change covers
  the rest.
- Evidence: 96a65b27, 6c1afbb4, 5b91d90e, 19960bbc, 905bc106, b8a86b2a,
  85b143ed, 5b79d7ca.

# Name the parts of a film by a rule key

Date: 2026-12-27
Status: Accepted

## Context

An old release can hold one film in 2 or more files. Kodi joins such files
into one entry when their names differ only in a part word, such as `cd1` and
`cd2`. The catalog had no form for such a film. One rule gave each file one
name, and `check` refused a label for each part, because it refuses each stack
of a film folder. So no plan could place the film.

`check` reads the listing and the plan, and it trusts no result of `plan`. It
does not see which stack the catalog intends.

## Decision

A film rule takes the key `part`, a whole number from 1 to 9. The file takes
the name `<movie>.cd<part>.<ext>`, and each file that follows a video takes the
name of its part.

`check` accepts the parts 1 to n of one film in a film folder, with one
extension, without a gap and without another video, with n of 2 or more. It
refuses each other set of parts and each other stack. `plan` applies the same
test.

No label writes the name of a part. `plan` stops at a film label that holds a
part word with a number, or with a letter `a` to `d` that ends a word. The `3`
of a 3D part, as in `pt.3d.hsbs`, is no such number. The catalog stops at a rule
with `part` and `label`, and at a rule with `part` and `extra = true`.

No held name changes, because no plan passes before this decision for parts
that Kodi joins. A plan could pass with 1 file under a label such as `cd1`, or
with parts of 2 extensions, which Kodi does not join. Such a file keeps its name
until a plan places a video in its folder, and the test then covers it.

## Options considered

### A rule key, and the name form as the mark for `check` (chosen)

- The catalog states the intent, and Kodi joins the files. [pro]
- `check` reads the intent from the names alone. [pro]
- A film in parts takes no label, so it has no labelled copy. [con]

### A label `cd1` that `check` accepts

- The catalog needs no new key. [pro]
- A label names a copy, and a part is no copy: one key gets 2 meanings. [con]
- A wrong label gives a stack that nobody intends. [con]

### One joined file, made by hand before the plan

- The tool does not change. [pro]
- The tool cannot make the file, and the new file loses the recorded CRC32
  values of the release. [con]

## Rationale

The form `cd<n>` is a short part word that Kodi stacks, and old releases use
it. A number of 1 digit keeps the name order equal to the part order, and
9 parts cover each known film. The test stands in `plan` and in `check`,
because a plan table can come from another hand.

Kodi also reads a part letter at the start of a longer word, as in `pt.br`, and
the `3` of a 3D part, as in `pt.3d.hsbs`. A label often holds a language, an
edition, or a 3D part. So the test of a label passes such a label, and `check`
still refuses each real stack.

## Consequences

- `check` does not know the count of the parts: it passes a film without its
  last part when 2 or more parts stay.
- Parts of 2 extensions have no form as parts, because Kodi joins files of one
  extension only. The files need a conversion outside the tool, or one label
  each.
- A new label for a film cannot hold a part word with a number, such as
  `dvd.1080p`.
- `tidy`, `identify`, and `add` do not write the key, and an episode in parts
  has no form.
- Evidence: cb0a495a, 28cac35d, 8ecf9376, 2bc1c457, 06123150.

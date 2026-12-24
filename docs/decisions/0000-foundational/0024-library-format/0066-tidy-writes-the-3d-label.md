# Let `tidy` write the 3D label, and let an open copies case show option b

Date: 2026-12-23
Status: Accepted

## Context

`tidy` replaces the words of an old name with the title of the cache, so a
3D video lost its label. An open copies case then named 2 copies `copy1` and
`copy2`, and recommended to keep 1 of them, while the plan held both.

## Decision

`tidy` writes the 3D label of a held name into the catalog, in the order of
0030. It reads each form that `check` accepts as a 3D label, in either
order, and the half forms of release names. A word of the title is no word
of a label, also where the old name holds the title in other words. A video
whose name holds the word `3d` without such a form keeps its name, and `tidy`
asks for the label. An open copies case shows the names
that option b, keep all files, gives: a copy that may stand plain keeps its
plain name (0029). The case recommends option b. The owner still rules each
case (0006).

## Options considered

### `tidy` writes the label into the catalog (chosen)

- The owner sees the label in the catalog, and can change it. [pro]
- The names stay the same after the ruling. [pro]
- `tidy` must know which labels stop `plan`. [con]

### `plan` reads the label from the old name

- A catalog written by hand gets the label too. [pro]
- A new name then depends on more than the catalog. [con]

### `copy<n>` for each copy until the ruling

- The provisional names mark the open case. [pro]
- A held pair with correct names gets 2 renames. [con]

## Rationale

A held name states the 3D layout, and the lookup cache does not. Option b
loses no file, so it is the safe default of a case that nobody has ruled.

## Consequences

- An edition label of a held name still goes: `tidy` reads only a 3D label,
  with the words before it in the library name of an episode.
- A held pair with correct names opens the case again at each `tidy`.
- `tidy` never drops a 3D label without a message. A 3D copy of an episode
  whose label `plan` or `check` refuses, or `tidy` cannot read, keeps its
  name, and a ruling gives the way out. A 3D film of that kind gets a
  question.
- A ruling ends when the video takes the name of its rule: `tidy` reads the
  title and the label by hand from that library name. The question of a film
  with a 3D part in its title ends in the same way: `tidy` reads the name of
  the film from its folder.
- A file goes with a held 3D copy only by its stem, by its episode code, or
  as a file of the only video of its folder. A subtitle that names no video
  alone gets a question.
- A name without the word `3d`, such as `SBS` alone, still loses the layout
  without a message.
- Evidence: 0fa458e4, 9e0a40c0, bd0833d5, 55eff1d7,
  66bc4626, 9c02f0d1.

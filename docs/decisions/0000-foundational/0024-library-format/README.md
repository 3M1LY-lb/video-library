# 0024 Library format

The tool writes names that Kodi 21 reads as intended. These decisions
set the form of episode numbers, folders, copy labels, subtitles,
collections, extras, and the Kodi files beside a video, and the object
that gives each name.

| Number | Title |
| ------ | ----- |
| 0025 | [Give episode numbers one width per folder](0025-episode-width-by-folder.md) |
| 0026 | [Number a file by the episodes that the database lists](0026-numbers-follow-the-database.md), superseded in part by 0083 |
| 0027 | [Place a film of a show in a folder of the show, numbered from 900](0027-film-of-a-show.md) |
| 0028 | [Give a folder a year only to tell 2 equal names apart](0028-year-only-when-needed.md), superseded by 0053 |
| 0029 | [Keep two copies of a title; the listed copy keeps the plain name](0029-labelled-copies.md), superseded in part by 0072 and 0091 |
| 0030 | [Put the label after the title: edition, language, then 3D last](0030-label-grammar.md) |
| 0031 | [Name each subtitle by language, region, and role](0031-subtitle-grammar.md) |
| 0032 | [Group the films of a set in a collection folder](0032-film-collections.md) |
| 0033 | [Move each Kodi .nfo and artwork file with its video](0033-kodi-files-follow-video.md) |
| 0034 | [Put extras in `extras/` with a `.nomedia` file and an entry each](0034-extras-folder.md) |
| 0035 | [Let a library file stay in place, and let a late file join it](0035-keep-in-place.md) |
| 0036 | [Count 2 actor images of 1 name and 1 size as 1 picture](0036-actor-images.md) |
| 0053 | [Give each film folder name the year of the film](0053-film-year-always.md) |
| 0054 | [Give a show folder a year only when the library holds 2 shows of 1 name](0054-show-year-for-namesakes.md), superseded in part by 0089 |
| 0057 | [Give each name of a film and of a show 1 builder](0057-one-name-object-per-title.md) |
| 0058 | [Break a word at a symbol, and note a title that loses one](0058-break-a-word-at-a-symbol.md), changed in part by 0084 |
| 0059 | [Keep a held extra in `extras/` under its own name](0059-held-extras-stay.md) |
| 0060 | [Give a video of 2 episodes the title that they share](0060-title-of-a-whole-video.md), superseded in part by 0093 |
| 0061 | [Let `tidy` place each held extra by a rule, without a ruling](0061-tidy-places-held-extras.md) |
| 0062 | [Keep a placeholder title out of the name](0062-no-placeholder-title.md), superseded in part by 0093 |
| 0063 | [Record in the `INFO.yaml` of a show that it keeps its held titles](0063-held-titles-per-show.md) |
| 0066 | [Let `tidy` write the 3D label, and let an open copies case show option b](0066-tidy-writes-the-3d-label.md), superseded in part by 0091 |
| 0067 | [Let the title of the database win, except in a show that keeps its held titles](0067-database-title-wins.md), superseded in part by 0093 |
| 0070 | [Find a held folder by each name of its title, and drop none for a year](0070-find-each-held-folder.md) |
| 0072 | [Accept 2 videos of `extras/` whose stems meet](0072-stems-that-meet-in-extras.md) |
| 0076 | [Keep a film name by hand when Kodi does not read the name of the title whole](0076-film-name-by-hand.md), superseded in part by 0077 and 0085 |
| 0077 | [Give a folder name to 1 title only](0077-one-title-per-name.md) |
| 0078 | [Read the words that Kodi cuts before the year](0078-read-cut-words.md) |
| 0082 | [Record the episodes that the name of a video does not state](0082-episodes-on-record.md), superseded in part by 0083 |
| 0083 | [Give a video of several episodes its first code by default](0083-first-code-by-default.md) |
| 0084 | [Spell 8 letters in ASCII, and note each letter that a name loses](0084-spell-letters-in-ascii.md), superseded in part by 0087 |
| 0085 | [Ask for a name by hand for a film with the word `sample`](0085-ask-for-a-name-at-sample.md), superseded in part by 0089 |
| 0087 | [Let 1 rule decide whether a name loses a letter](0087-one-rule-for-a-lost-letter.md) |
| 0088 | [Name the parts of a film by a rule key](0088-name-the-parts-of-a-film.md), superseded in part by 0095 |
| 0089 | [Ask for a name by hand for a show that Kodi does not read whole](0089-show-name-by-hand.md) |
| 0091 | [Keep the labels of a held pair, and open no case for it](0091-keep-the-labels-of-a-pair.md) |
| 0093 | [Give an arrival of a show the titles of the database](0093-database-titles-of-an-arrival.md) |
| 0095 | [Name the parts of an episode by the rule key of a film part](0095-name-the-parts-of-an-episode.md) |

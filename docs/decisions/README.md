# Architecture decisions

This folder holds a retrospective record of the decisions that shaped
the tool, written from the commit history, the README, and the design
notes of the project.
Each ADR is 1 file: Context, Decision, Options considered with `[pro]` and
`[con]` bullets, Rationale, and Consequences. To add one, take the next free
4-digit number, write the file in the folder of its group, and add its row
to this table and to the README of the group. The table lists each
decision, grouped as the folders are.

| Number | Title | Status | Date |
| ------ | ----- | ------ | ---- |
| [0000](0000-foundational/) | **Foundational decisions** | | |
| [0001](0000-foundational/0001-plan-and-records/) | **Plan and records** | | |
| [0002](0000-foundational/0001-plan-and-records/0002-plan-for-review.md) | Write a plan that a person approves before any change | Accepted | 2026-11-24 |
| [0003](0000-foundational/0001-plan-and-records/0003-independent-plan-check.md) | Check each plan apart from `plan`, also before each drive run | Accepted | 2026-11-24 |
| [0004](0000-foundational/0001-plan-and-records/0004-kodi-name-replay.md) | Replay the name reading of Kodi 21 in code | Accepted | 2026-11-24 |
| [0005](0000-foundational/0001-plan-and-records/0005-rule-catalog.md) | Declare the intent of a batch in 1 TOML catalog of rules and rulings | Accepted | 2026-11-24 |
| [0006](0000-foundational/0001-plan-and-records/0006-hold-rows-for-a-ruling.md) | Hold back the rows of an open case until the owner rules | Accepted | 2026-11-24 |
| [0007](0000-foundational/0001-plan-and-records/0007-facts-not-drive.md) | Plan from recorded facts, never from the drive | Accepted | 2026-11-24 |
| [0008](0000-foundational/0001-plan-and-records/0008-names-are-claims.md) | Test the claims of an old name against the stream data and CRC32 values | Accepted | 2026-11-24 |
| [0009](0000-foundational/0001-plan-and-records/0009-info-yaml-record.md) | Keep 1 INFO.yaml record per library folder | Accepted | 2026-11-24 |
| [0010](0000-foundational/0001-plan-and-records/0010-demand-driven-library.md) | Build `Library` as a demand-driven object | Accepted | 2026-11-24 |
| [0011](0000-foundational/0001-plan-and-records/0011-lookup-cache-no-network.md) | Keep TMDb facts in a local cache, with no network code | Accepted | 2026-12-11 |
| [0012](0000-foundational/0001-plan-and-records/0012-stop-lines-name-a-way-out.md) | Make each stop line name its object, both sides, and a way out | Accepted | 2026-12-06 |
| [0048](0000-foundational/0001-plan-and-records/0048-guide-in-the-package.md) | Ship a guide for an agent in the package, and print it with `skill` | Accepted, changed in part by 0073 | 2026-12-09 |
| [0052](0000-foundational/0001-plan-and-records/0052-json-save-file.md) | Keep a batch in 1 JSON save file with its facts and its state | Accepted | 2026-12-08 |
| [0055](0000-foundational/0001-plan-and-records/0055-message-ladder.md) | Choose a note, a question, or a stop by the effect on the result | Accepted | 2026-12-22 |
| [0073](0000-foundational/0001-plan-and-records/0073-guide-cap.md) | Cap the printed guide at 480 lines and 24576 bytes | Accepted | 2026-12-24 |
| [0080](0000-foundational/0001-plan-and-records/0080-files-beside-a-part.md) | Count the files beside a plan part from recorded inputs | Accepted, changed in part by 0096 | 2026-12-24 |
| [0096](0000-foundational/0001-plan-and-records/0096-library-for-the-plan-check.md) | Give the library save file to the plan check of preflight, apply, and delete | Accepted | 2026-12-28 |
| [0013](0000-foundational/0013-drive-safety/) | **Drive safety** | | |
| [0014](0000-foundational/0013-drive-safety/0014-dry-run-by-default.md) | Make each drive command a dry run unless `--real` | Accepted | 2026-11-24 |
| [0015](0000-foundational/0013-drive-safety/0015-removed-not-deleted.md) | Move a leaving file to `_removed/` | Accepted | 2026-11-24 |
| [0016](0000-foundational/0013-drive-safety/0016-no-replace-rename.md) | Rename only by a call that refuses to replace a file | Accepted | 2026-11-24 |
| [0017](0000-foundational/0013-drive-safety/0017-journal-off-drive.md) | Record each step in a journal off the drive | Accepted | 2026-11-24 |
| [0018](0000-foundational/0013-drive-safety/0018-case-blind-paths.md) | Compare drive paths with case ignored | Accepted | 2026-11-24 |
| [0049](0000-foundational/0013-drive-safety/0049-preflight-and-scope.md) | Test the drive before a real run, and let `--scope` limit it to 1 folder | Accepted, superseded in part by 0075 | 2026-11-24 |
| [0050](0000-foundational/0013-drive-safety/0050-linux-only.md) | Run on Linux only, for the rename that refuses to replace a file | Accepted | 2026-11-24 |
| [0051](0000-foundational/0013-drive-safety/0051-verify-done-rows.md) | Confirm each done row on the drive with `verify` | Accepted | 2026-11-24 |
| [0075](0000-foundational/0013-drive-safety/0075-dry-apply-runs-the-tests.md) | Run the read tests of a real `apply` in its dry run | Accepted | 2026-12-24 |
| [0094](0000-foundational/0013-drive-safety/0094-steps-in-held-folders.md) | Take each step of a real run in the folders that the run holds open | Accepted | 2026-12-28 |
| [0097](0000-foundational/0013-drive-safety/0097-one-read-of-a-preview-file.md) | Read a preview file 1 time per step, with no link followed | Accepted | 2026-12-28 |
| [0019](0000-foundational/0019-untrusted-input/) | **Untrusted input** | | |
| [0020](0000-foundational/0019-untrusted-input/0020-refuse-bad-input.md) | Refuse control characters and path escapes in each input | Accepted | 2026-11-27 |
| [0021](0000-foundational/0019-untrusted-input/0021-escape-in-review-files.md) | Show each hidden character in its escape form | Accepted, superseded in part by 0086 | 2026-11-27 |
| [0022](0000-foundational/0019-untrusted-input/0022-bounded-reads.md) | Cap the size, depth, and count of each read | Accepted | 2026-12-08 |
| [0023](0000-foundational/0019-untrusted-input/0023-stay-in-the-tree.md) | Open by folder descriptor, follow no link, and stay on 1 device | Accepted | 2026-12-08 |
| [0064](0000-foundational/0019-untrusted-input/0064-stream-reader-in-a-sandbox.md) | Start the stream reader in a sandbox, by a fixed path | Accepted, changed in part by 0074 | 2026-12-23 |
| [0068](0000-foundational/0019-untrusted-input/0068-change-only-the-made-folder.md) | Change only the plan folder that the run made | Accepted | 2026-12-23 |
| [0069](0000-foundational/0019-untrusted-input/0069-value-out-of-the-words.md) | Keep an outside value out of the words of the tool | Accepted | 2026-12-24 |
| [0074](0000-foundational/0019-untrusted-input/0074-no-key-calls-in-the-reader.md) | Refuse the 3 key calls of the kernel in the stream reader | Accepted | 2026-12-24 |
| [0086](0000-foundational/0019-untrusted-input/0086-escape-each-input-text.md) | Escape each output line that holds a text of an input | Accepted | 2026-12-27 |
| [0092](0000-foundational/0019-untrusted-input/0092-crc32-table-by-a-command.md) | Make the CRC32 table by a command of its own | Accepted | 2026-12-28 |
| [0024](0000-foundational/0024-library-format/) | **Library format** | | |
| [0025](0000-foundational/0024-library-format/0025-episode-width-by-folder.md) | Give episode numbers one width per folder | Accepted | 2026-11-30 |
| [0026](0000-foundational/0024-library-format/0026-numbers-follow-the-database.md) | Number a file by the episodes that the database lists | Accepted, superseded in part by 0083 | 2026-11-28 |
| [0027](0000-foundational/0024-library-format/0027-film-of-a-show.md) | Place a film of a show in a folder of the show, numbered from 900 | Accepted | 2026-12-09 |
| [0028](0000-foundational/0024-library-format/0028-year-only-when-needed.md) | Give a folder a year only to tell 2 equal names apart | Superseded by 0053 | 2026-12-01 |
| [0029](0000-foundational/0024-library-format/0029-labelled-copies.md) | Keep two copies of a title; the listed copy keeps the plain name | Accepted, superseded in part by 0072 and 0091 | 2026-11-29 |
| [0030](0000-foundational/0024-library-format/0030-label-grammar.md) | Put the label after the title: edition, language, then 3D last | Accepted | 2026-12-01 |
| [0031](0000-foundational/0024-library-format/0031-subtitle-grammar.md) | Name each subtitle by language, region, and role | Accepted | 2026-11-28 |
| [0032](0000-foundational/0024-library-format/0032-film-collections.md) | Group the films of a set in a collection folder | Accepted | 2026-11-30 |
| [0033](0000-foundational/0024-library-format/0033-kodi-files-follow-video.md) | Move each Kodi .nfo and artwork file with its video | Accepted | 2026-11-30 |
| [0034](0000-foundational/0024-library-format/0034-extras-folder.md) | Put extras in `extras/` with a `.nomedia` file and an entry each | Accepted | 2026-11-24 |
| [0035](0000-foundational/0024-library-format/0035-keep-in-place.md) | Let a library file stay in place, and let a late file join it | Accepted | 2026-11-25 |
| [0036](0000-foundational/0024-library-format/0036-actor-images.md) | Count 2 actor images of 1 name and 1 size as 1 picture | Accepted | 2026-12-01 |
| [0053](0000-foundational/0024-library-format/0053-film-year-always.md) | Give each film folder name the year of the film | Accepted | 2026-12-22 |
| [0054](0000-foundational/0024-library-format/0054-show-year-for-namesakes.md) | Give a show folder a year only when the library holds 2 shows of 1 name | Accepted, superseded in part by 0089 | 2026-12-22 |
| [0057](0000-foundational/0024-library-format/0057-one-name-object-per-title.md) | Give each name of a film and of a show 1 builder | Accepted | 2026-12-22 |
| [0058](0000-foundational/0024-library-format/0058-break-a-word-at-a-symbol.md) | Break a word at a symbol, and note a title that loses one | Accepted, changed in part by 0084 | 2026-12-22 |
| [0059](0000-foundational/0024-library-format/0059-held-extras-stay.md) | Keep a held extra in `extras/` under its own name | Accepted | 2026-12-22 |
| [0060](0000-foundational/0024-library-format/0060-title-of-a-whole-video.md) | Give a video of 2 episodes the title that they share | Accepted, superseded in part by 0093 | 2026-12-22 |
| [0061](0000-foundational/0024-library-format/0061-tidy-places-held-extras.md) | Let `tidy` place each held extra by a rule, without a ruling | Accepted | 2026-12-23 |
| [0062](0000-foundational/0024-library-format/0062-no-placeholder-title.md) | Keep a placeholder title out of the name | Accepted, superseded in part by 0093 | 2026-12-23 |
| [0063](0000-foundational/0024-library-format/0063-held-titles-per-show.md) | Record in the `INFO.yaml` of a show that it keeps its held titles | Accepted | 2026-12-23 |
| [0066](0000-foundational/0024-library-format/0066-tidy-writes-the-3d-label.md) | Let `tidy` write the 3D label, and let an open copies case show option b | Accepted, superseded in part by 0091 | 2026-12-23 |
| [0067](0000-foundational/0024-library-format/0067-database-title-wins.md) | Let the title of the database win, except in a show that keeps its held titles | Accepted, superseded in part by 0093 | 2026-12-23 |
| [0070](0000-foundational/0024-library-format/0070-find-each-held-folder.md) | Find a held folder by each name of its title, and drop none for a year | Accepted | 2026-12-23 |
| [0072](0000-foundational/0024-library-format/0072-stems-that-meet-in-extras.md) | Accept 2 videos of `extras/` whose stems meet | Accepted | 2026-12-23 |
| [0076](0000-foundational/0024-library-format/0076-film-name-by-hand.md) | Keep a film name by hand when Kodi does not read the name of the title whole | Accepted, superseded in part by 0077 and 0085 | 2026-12-24 |
| [0077](0000-foundational/0024-library-format/0077-one-title-per-name.md) | Give a folder name to 1 title only | Accepted | 2026-12-24 |
| [0078](0000-foundational/0024-library-format/0078-read-cut-words.md) | Read the words that Kodi cuts before the year | Accepted | 2026-12-24 |
| [0082](0000-foundational/0024-library-format/0082-episodes-on-record.md) | Record the episodes that the name of a video does not state | Accepted, superseded in part by 0083 | 2026-12-24 |
| [0083](0000-foundational/0024-library-format/0083-first-code-by-default.md) | Give a video of several episodes its first code by default | Accepted | 2026-12-27 |
| [0084](0000-foundational/0024-library-format/0084-spell-letters-in-ascii.md) | Spell 8 letters in ASCII, and note each letter that a name loses | Accepted, superseded in part by 0087 | 2026-12-27 |
| [0085](0000-foundational/0024-library-format/0085-ask-for-a-name-at-sample.md) | Ask for a name by hand for a film with the word `sample` | Accepted, superseded in part by 0089 | 2026-12-27 |
| [0087](0000-foundational/0024-library-format/0087-one-rule-for-a-lost-letter.md) | Let 1 rule decide whether a name loses a letter | Accepted | 2026-12-27 |
| [0088](0000-foundational/0024-library-format/0088-name-the-parts-of-a-film.md) | Name the parts of a film by a rule key | Accepted, superseded in part by 0095 | 2026-12-27 |
| [0089](0000-foundational/0024-library-format/0089-show-name-by-hand.md) | Ask for a name by hand for a show that Kodi does not read whole | Accepted | 2026-12-28 |
| [0091](0000-foundational/0024-library-format/0091-keep-the-labels-of-a-pair.md) | Keep the labels of a held pair, and open no case for it | Accepted | 2026-12-28 |
| [0093](0000-foundational/0024-library-format/0093-database-titles-of-an-arrival.md) | Give an arrival of a show the titles of the database | Accepted | 2026-12-28 |
| [0095](0000-foundational/0024-library-format/0095-name-the-parts-of-an-episode.md) | Name the parts of an episode by the rule key of a film part | Accepted | 2026-12-28 |
| [0037](0000-foundational/0037-development-process/) | **Development process** | | |
| [0038](0000-foundational/0037-development-process/0038-red-commit-first.md) | Land each cycle as a failing test commit, then the commit that passes | Accepted | 2026-11-24 |
| [0039](0000-foundational/0037-development-process/0039-full-coverage.md) | Hold the statement coverage at 100% over both suites | Accepted | 2026-11-25 |
| [0040](0000-foundational/0037-development-process/0040-one-gate.md) | Run 1 gate, `pixi run matrix` | Accepted | 2026-11-25 |
| [0041](0000-foundational/0037-development-process/0041-stdlib-only.md) | Use no third-party package at run time, and run as `python3 -I` | Accepted, changed in part by 0064 | 2026-11-24 |
| [0042](0000-foundational/0037-development-process/0042-security-review-per-input.md) | Review the security of each new input path before it merges | Accepted | 2026-11-27 |
| [0043](0043-tree-model/) | **Tree model** | | |
| [0044](0043-tree-model/0044-library-tree.md) | Model the library as 1 tree that each reader asks for a fact | Proposed | 2026-12-12 |
| [0045](0043-tree-model/0045-oracle-suite.md) | Pin the output of `plan` and `check` byte for byte before the refactor | Accepted | 2026-12-11 |
| [0046](0043-tree-model/0046-refactor-route.md) | Refactor in steps of 1 PR with no output change, re-cut by measured cost | Accepted | 2026-12-12 |
| [0047](0047-add-workflow.md) | Add new films by scan, identify, and add | Proposed | 2026-12-13 |
| [0056](0056-one-adapter-per-write-layer.md) | Write through 1 adapter per layer: the drive, the files, the formats | Proposed | 2026-12-22 |
| [0090](0090-inputs-of-the-add.md) | Give `add` the inputs of `plan`, and bound its catalog | Accepted | 2026-12-28 |

## Terms

The ADRs use these terms in the sense of the README of the project.

- The owner: the person who reviews and approves each plan.
- Listing: a table of the files of a drive (`listing.tsv`).
- Save file: the JSON file of 1 batch, with its facts and its state.
- Case: a choice that `plan` leaves to the owner, and whose rows it holds.
- Ruling: the answer of the owner to a case, in the catalog.
- Arrival: a folder of new files below the root of the save file.
- Drive command: `preflight`, `apply`, `verify`, `undo`, or `delete`.
- Plan part: a plan of part of a batch; `check --preview` reads its preview.

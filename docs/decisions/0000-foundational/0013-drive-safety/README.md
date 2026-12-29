# 0013 Drive safety

No drive run loses a file by accident. These decisions set the dry
run, the move to `_removed/`, the rename that refuses to replace a file, the
journal, the comparison of paths, the test of the drive before a run, the check
after a run, and the platform.

| Number | Title |
| ------ | ----- |
| 0014 | [Make each drive command a dry run unless `--real`](0014-dry-run-by-default.md) |
| 0015 | [Move a leaving file to `_removed/`](0015-removed-not-deleted.md) |
| 0016 | [Rename only by a call that refuses to replace a file](0016-no-replace-rename.md) |
| 0017 | [Record each step in a journal off the drive](0017-journal-off-drive.md) |
| 0018 | [Compare drive paths with case ignored](0018-case-blind-paths.md) |
| 0049 | [Test the drive before a real run, and let `--scope` limit it to 1 folder](0049-preflight-and-scope.md), superseded in part by 0075 |
| 0050 | [Run on Linux only, for the rename that refuses to replace a file](0050-linux-only.md) |
| 0051 | [Confirm each done row on the drive with `verify`](0051-verify-done-rows.md) |
| 0075 | [Run the read tests of a real `apply` in its dry run](0075-dry-apply-runs-the-tests.md) |
| 0094 | [Take each step of a real run in the folders that the run holds open](0094-steps-in-held-folders.md) |
| 0097 | [Read a preview file 1 time per step, with no link followed](0097-one-read-of-a-preview-file.md) |

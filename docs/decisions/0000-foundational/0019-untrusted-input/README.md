# 0019 Untrusted input

The tool treats each input as untrusted, because each input reaches
the names and paths that the tool writes on the drive. These
decisions refuse, escape, or cap what an input carries, and keep each
run inside its root.

| Number | Title |
| ------ | ----- |
| 0020 | [Refuse control characters and path escapes in each input](0020-refuse-bad-input.md) |
| 0021 | [Show each hidden character in its escape form](0021-escape-in-review-files.md), superseded in part by 0086 |
| 0022 | [Cap the size, depth, and count of each read](0022-bounded-reads.md) |
| 0023 | [Open by folder descriptor, follow no link, and stay on 1 device](0023-stay-in-the-tree.md) |
| 0064 | [Start the stream reader in a sandbox, by a fixed path](0064-stream-reader-in-a-sandbox.md), changed in part by 0074 |
| 0068 | [Change only the plan folder that the run made](0068-change-only-the-made-folder.md) |
| 0069 | [Keep an outside value out of the words of the tool](0069-value-out-of-the-words.md) |
| 0074 | [Refuse the 3 key calls of the kernel in the stream reader](0074-no-key-calls-in-the-reader.md) |
| 0086 | [Escape each output line that holds a text of an input](0086-escape-each-input-text.md) |
| 0092 | [Make the CRC32 table by a command of its own](0092-crc32-table-by-a-command.md) |

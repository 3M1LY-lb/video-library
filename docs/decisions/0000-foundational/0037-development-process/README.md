# 0037 Development process

Each change lands test-first and passes 1 gate. These decisions set
the red commit, the coverage floor, the gate, the packages at run
time, and the security review of each new input path.

| Number | Title |
| ------ | ----- |
| 0038 | [Land each cycle as a failing test commit, then the commit that passes](0038-red-commit-first.md) |
| 0039 | [Hold the statement coverage at 100% over both suites](0039-full-coverage.md) |
| 0040 | [Run 1 gate, `pixi run matrix`](0040-one-gate.md) |
| 0041 | [Use no third-party package at run time, and run as `python3 -I`](0041-stdlib-only.md), changed in part by 0064 |
| 0042 | [Review the security of each new input path before it merges](0042-security-review-per-input.md) |

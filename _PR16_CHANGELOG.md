<!-- ship-request: {"bump": "patch", "reason": "fixes Codex reviews that could not read the repository"} -->
## Unreleased (ungerik/codex-review-approvals)

### Fixed

- **Allow read-only Codex reviews to run commands in repositories with `.claude`, `.codex` or `.mcp.json`.** Marking such repositories as untrusted previously caused Codex to ask for approval before every command, including `git diff`, and reject each one automatically because nobody can answer. Codex reviews now run with `approval_policy="never"`, while keeping the read-only sandbox and untrusted setting so repository MCP servers still do not start.
- **Do not count a Codex answer if it could not read the repository.** Codex previously exited with status 0 even when every command was rejected or blocked by its sandbox, so a "Review blocked" reply counted as a finished review. The skills now inspect Codex's JSON event stream and reject an answer when none of its commands could run (or when it ran no command and the change was not passed in the prompt). When Codex writes documentation and cannot run commands, the skills move on to the next model in `documentation.models`. (Sandbox detection for Linux `bwrap` was tested only with a simulated Codex.)
- **Include Codex's own error message when a run fails.** Failure reasons now include the error reported in Codex's event stream alongside the end of its error output.

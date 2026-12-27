<!-- ship-request: {"bump": "patch", "reason": "fixes a wrong refusal to use Antigravity as documentation writer"} -->
## Unreleased (fix/exempt-codex-marketplace)

### Fixed

- **Allow Antigravity to write documentation in repositories with `.agents/plugins/marketplace.json`.** A regular `.agents/plugins/marketplace.json` plugin listing (such as for Codex) no longer counts as runnable repository configuration, while links, folders with that name, real plugin folders beside it and other configuration files still skip Antigravity.

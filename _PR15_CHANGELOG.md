<!-- ship-request: {"bump": "minor", "reason": "adds support for Grok Build"} -->
## Unreleased (ungerik/grok-build-support)

### Added

- **Use `prep-pr`, `document-pr` and `merge-pr` in Grok Build (formerly Cursor).** Install the `ship-request` plugin in the terminal with `grok plugin marketplace add ungerik/skills` and `grok plugin install ship-request --trust` (or reuse an existing Claude Code plugin installation). For the Grok Build app and older versions of Cursor, use `skills.sh` or the GitHub CLI with `cursor` as the agent. See [Install](README.md#install) and [Install the review skills](docs/review-skills.md).
- **Detect Grok Build automatically for checks, reviews and setup.** `--doctor`, `--config`, `--install` and normal runs recognize Grok Build and older `cursor-agent` setups, find verified review skills across Grok Build, Cursor, shared and Claude Code folders, choose Claude Code for automatic adversarial reviews, and keep Grok Build's API key and session variables out of external reviewers and documentation writers.

### Changed

- **Prefer a loaded review skill over an unloaded plugin.** When more than one verified copy of a review skill is installed, the skills now choose a copy that is loaded in the current session before falling back to an unloaded plugin.

### Fixed

- **Ignore hashes when comparing installed plugin versions.** Digits inside a hash in a plugin's folder path no longer count as a version number when selecting the newest installed copy.

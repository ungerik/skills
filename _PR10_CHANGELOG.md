<!-- ship-request: {"bump": "minor", "reason": "renames the plugin and the settings file and changes what the installation wizard does"} -->
## Unreleased (chore/skill-distribution-readiness)

### Added

- **Read what is sent where.** The new [privacy page](PRIVACY.md) lists which services get your code and when, how to turn each one off, and what stays on your computer.
- **Recognize the plugin by its icon** in plugin lists that show one.

### Changed

- **The plugin is now called `ship-request` instead of `pr-workflow`.** The skills `/prep-pr`, `/document-pr` and `/merge-pr` keep their names. If you installed the plugin before:
  - **Claude Code** moves your setting to the new name when it updates the marketplace. Then run `/reload-plugins`, or `claude plugin install ship-request@ungerik` in a terminal.
  - **Codex:** run `codex plugin add ship-request@ungerik`, then `codex plugin remove pr-workflow@ungerik`.
  - **Antigravity:** run `agy plugin uninstall pr-workflow`, then `agy plugin install https://github.com/ungerik/skills`. (Not tested.)
- **The settings file is now called `.ship-request.json` instead of `.pr-workflow.json`.** The old name is no longer read. If you have such a file in your home folder or a repository, rename it; in a repository, the change has to be on the target branch. The schema moved to [`schema/ship-request.schema.json`](schema/ship-request.schema.json).
- **Install the review skills of other authors yourself.** `--install` no longer downloads gstack or Matt Pocock's skills. It names what is missing and links to the [commands for your agent](docs/review-skills.md). Everything already installed keeps working.

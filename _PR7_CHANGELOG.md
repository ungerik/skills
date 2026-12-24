<!-- pr-workflow: {"bump": "minor", "reason": "makes the skills installable as a plugin"} -->
## Unreleased (ungerik/plugin-packaging)

### Added

- **Install all three skills as the `pr-workflow` plugin.** Instead of cloning the repository and copying folders by hand, install `prep-pr`, `document-pr` and `merge-pr` as a plugin in Claude Code, Codex or Antigravity, or install them with `skills.sh` or the GitHub CLI. Codex updates the plugin automatically on startup; Claude Code updates automatically once you [turn on auto-update](README.md#automatic-updates-in-claude-code) or when you run its update command; Antigravity, `skills.sh` and the GitHub CLI update by command. See [Install](README.md#install). If you copied the skill folders before, delete those copies first so the skills do not appear twice. (Automatic updates in Claude Code and `npx skills update` were not tested.)
- **Published under the [MIT license](LICENSE).** The repository and all three skills now carry the MIT license.

### Changed

- **Skip personal skill copies in the installation wizard when running from a plugin.** If the skills are already in a plugin folder of your harness (`~/.claude/plugins`, `~/.codex/plugins` or `~/.gemini/config/plugins`), `--install` says so and no longer offers personal copies for that harness, avoiding duplicate skills.

<!-- ship-request: {"bump": "minor", "reason": "adds Antigravity skills.json registration, discovery, and --doctor ACP diagnostics"} -->
## Unreleased (ungerik/antigravity-skills-json)

### Added

- **Expose Antigravity plugin skills to ACP clients (such as T3 Code) via `~/.gemini/config/skills.json`.** Because `agy acp` does not load plugins from `~/.gemini/config/plugins/`, `--install` and `install antigravity` now safely merge `~/.gemini/config/plugins/ship-request/skills` into `~/.gemini/config/skills.json` without touching existing `entries`, `inherits` or filtered entries, and refuse to create duplicates over existing copies. Pass `--remove` before uninstalling the plugin or switching to prefixed copies. See [Antigravity in ACP clients](README.md#antigravity-in-acp-clients).
- **Detect unexposed Antigravity plugins in `--doctor`.** `--doctor` remains read-only and reports under **Pull request skills** when an installed `ship-request` plugin in `~/.gemini/config/plugins/` is not exposed via `~/.gemini/config/skills.json` (or `~/.gemini/config/skills/`), or when `~/.gemini/config/skills.json` is unreadable, with the command to fix it.
- **Recognize `skills.json` in Antigravity skill discovery and status.** Discovery, naming, custom prefix detection and `install status` now read `~/.gemini/config/skills.json` (including `entries`, `inherits`, `include_only` and `exclude`), skip Antigravity plugins disabled in `~/.gemini/config/config.json`, and deduplicate resolved paths.

### Fixed

- Recognize Antigravity plugin names from `~/.gemini/config/plugins/<plugin>/skills/` correctly instead of taking `skills` as the plugin name.

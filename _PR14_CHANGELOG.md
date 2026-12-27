<!-- ship-request: {"bump": "minor", "reason": "adds names with a custom prefix"} -->
## Unreleased (feat/custom-skill-prefixes)

### Added

- **Install the skills under names with your own prefix**, such as `/erik-prep-pr`, `/erik-document-pr` and `/erik-merge-pr`. Run `/prep-pr --install --prefix erik` in an agent or `install copy --folder <folder> --prefix erik` from a clone; omit the name after `--prefix` to reuse your existing prefix or start with `ship-request`. Because plugin names are fixed, prefixed skills are installed as copies instead of the plugin. See [Names with your own prefix](README.md#names-with-your-own-prefix).
- **Keep the skills working together under any name.** The three skills find each other next to the running skill and in the agent's skill and plugin folders, even with different prefixes or a mix of copies and a plugin. Help, version output, configuration hints and next-step commands use the installed names automatically.
- **Check the pull request skills in `--doctor`.** A new **Pull request skills** section lists `prep-pr`, `document-pr` and `merge-pr`, their installed names, and whether each is ready, installed but not loaded, or not found.

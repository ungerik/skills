<!-- ship-request: {"bump": "minor", "reason": "Adds release notices to all four skills"} -->
## Unreleased (ungerik/update-notice)

### Added

- **See when a newer release is available.** All four skills show [how to update](README.md#install) once per run, including with `--doctor`. They never install updates themselves.
- If the PR changelog already has the proposed version, the skills keep the entry and pick the next free number without asking for routine confirmation.

### Fixed

- The [Antigravity instructions](docs/review-skills.md) now create the skills folder before linking Matt Pocock's review skill.

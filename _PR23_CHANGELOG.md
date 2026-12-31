<!-- ship-request: {"bump": "patch", "reason": "Keep merge authorization and avoid unnecessary version prompts"} -->
## Unreleased (ungerik/keep-merge-authorization)

### Changed

- Merge commands now choose routine patch and minor versions automatically and explain the choice. Set `mergePr.confirmVersion` to `true` to confirm routine increments. The skills still ask about first releases, automatic major increases, exact versions from PR notes and conflicting version sources.

### Fixed

- `merge-pr` now remembers your merge request through fixes, review limits and CI waits. If you say “fix the issues”, it tests the fixes and continues without asking you to approve the merge again. It reports incomplete reviews and still waits for required checks and approvals. The same applies once `prep-and-merge-pr` enters its merge phase.

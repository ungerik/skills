<!-- ship-request: {"bump": "patch", "reason": "Preserve the user's merge decision after fixes and waits"} -->
## Unreleased (ungerik/keep-merge-authorization)

### Fixed

- `merge-pr` now remembers your merge request through fixes, review limits and CI waits. If you say “fix the issues”, it tests the fixes and continues without asking you to approve the merge again. It reports incomplete reviews and still waits for required checks and approvals. The same applies once `prep-and-merge-pr` enters its merge phase.

<!-- ship-request: {"bump": "minor", "reason": "adds the prep-and-merge-pr skill"} -->
## Unreleased (feat/prep-merge-pr-skill)

### Added

- **Prepare, publish and merge a pull request in one run with `prep-and-merge-pr`.** Run `/prep-and-merge-pr` (or `$prep-and-merge-pr` in Codex) on your branch to run the preparation steps and then the merge steps without a second call. It works on the current branch, takes no PR number, accepts the flags of both `prep-pr` and `merge-pr` except `--draft` and `--watch`, ignores `prepPr.draft` and `prepPr.watch`, and asks merge, version, tag and release questions at the start where it can. See the [command reference](docs/commands.md#prep-and-merge-pr) and [workflow guide](docs/how-to.md#publish-and-merge-in-one-run).
- **Merge only when preparation finishes cleanly.** After publishing, `prep-and-merge-pr` continues to the merge part only if every required check passed, at least one code review succeeded with no unreviewed code after it, no finding that must be fixed is open, nobody requested changes, and no comment or question waits for an answer. Otherwise the PR stays open, the report names what is in the way, and it does not offer to merge anyway: fix the problem and repeat `/prep-and-merge-pr`, or run `/merge-pr` separately.
- **Resume safely after a prepared release.** Repeating `/prep-and-merge-pr` on the same branch continues from where an earlier run stopped. If a release commit is already prepared and nothing is new, it goes straight to the merge part. If anything changed since, it stops before making changes, explains what is new, and offers to take the release back with a new commit (after you confirm the diff) before preparing again.

### Changed

- **Include `prep-and-merge-pr` in installation, custom prefixes and diagnostics.** The `ship-request` plugin, `--install`, `--doctor` and `--config` now cover all four skills. Prefixed skill names are limited to 64 characters. The existing skills (`prep-pr`, `document-pr` and `merge-pr`) continue to behave as before.

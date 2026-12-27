<!-- ship-request: {"bump": "minor", "reason": "adds the setting reviews.maxRounds and the flag --review-rounds"} -->
## Unreleased (feat/configure-review-loop-count)

### Added

- **Limit how many review rounds run before asking** with [`reviews.maxRounds`](docs/settings.md#reviewers) in `.ship-request.json` or [`--review-rounds <count>`](docs/commands.md#prep-pr-and-merge-pr) for one run of `/prep-pr` or `/merge-pr`. The first review counts as round 1 (including Claude Code's `--fix` pass), and each review of fixes adds one; retries of failed reviewers stay in the same round. Setting it to `0` turns the limit off.

### Changed

- **Reviews now pause and ask after 10 rounds by default.** Previously only the time budget (`reviews.timeLimitMinutes`, 240 minutes) limited the review loop, and there was no round limit. Now, after findings of the 10th round are fixed and checked, any unreviewed code changes, open required findings or failed review make the agent ask whether to continue for another 10 rounds, publish or merge with those points listed in the PR, or stop (asking before pushing to an existing PR). Unattended runs that need more than 10 rounds now wait for an answer; set `reviews.maxRounds` to `0` (or pass `--review-rounds 0`) to restore unlimited rounds.

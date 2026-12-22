# Stacked pull requests

PR #124 builds on #123. Its branch therefore also contains `_PR123_CHANGELOG.md`, but it owns only `_PR124_CHANGELOG.md`.

1. #123 must be merged first, as its own decision. Before that, note the last commit of its branch.
2. If the branch of #123 is deleted, GitHub points #124 at the target of #123 by itself. Check that, and change it if needed.
3. The squash gave the changes of #123 a new commit. Move only the commits of #124: `git rebase --onto <target> <last commit of #123>`.
4. Compare the diff of #124 before and after (`git range-diff`). It must contain only its own changes.
5. Continue with `/merge-pr 124`. Its version is counted from the new state of the target.

If the boundary between the two PRs cannot be found, ask. The last commit of a merged PR is `headCommit` in `prw github pr --pr 123`, also after its branch was deleted. If it is not known locally, fetch it with `git fetch origin refs/pull/123/head`.

The notes file of #123 disappears through its own release commit, never by hand. Reviews of #124 always compare with the branch of #123, not with the default branch.

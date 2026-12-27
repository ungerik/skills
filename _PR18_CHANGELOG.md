<!-- ship-request: {"bump": "minor", "reason": "adds the setting mergePr.message and asks fewer merge questions"} -->
## Unreleased (ungerik/squash-merge-message)

### Added

- **Choose who writes a squash commit message with [`mergePr.message`](docs/settings.md#the-message-of-a-squash-commit).** With `"notes"` (the default), `merge-pr` and `prep-and-merge-pr` write the PR title with its number, this PR's release notes (or a short summary if there are none), and `Co-authored-by` lines for other people who wrote commits, excluding the PR author, bots and known AI tools. In T3 Code this uses `gh` without asking, because T3 Code's merge tool cannot set a commit message. Set `"github"` to leave the message to GitHub's repository setting instead. Merge commits, rebases and required merge queues always keep GitHub's message.

### Changed

- **Ask only about consequential merge settings.** `merge-pr` and `prep-and-merge-pr` now ask only about `mergePr.tag` and `mergePr.release` until the repository's `.ship-request.json` decides them, and about `mergePr.targetRace` until the repository file, `~/.ship-request.json` or a flag decides it. `method`, `message`, `deleteBranch`, `versionPerPr` and `confirmVersion` are used without asking (including values from `~/.ship-request.json`), and one line in the summary names the method, who writes the message and what happens to the branch. The version number is still confirmed by default. When upgrading, values already saved in `~/.ship-request.json` for `method`, `deleteBranch`, `versionPerPr` or `confirmVersion` take effect without confirmation, and squash merges use the `"notes"` message by default.
- **Respect branch-level merge method restrictions.** When GitHub forbids the configured merge method through repository settings, branch rulesets or required linear history, `merge-pr` and `prep-and-merge-pr` use the only allowed method automatically, or ask if several are allowed or if the method came from a flag or the repository file.

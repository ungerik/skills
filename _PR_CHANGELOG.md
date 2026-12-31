<!-- ship-request: {"bump": "minor", "reason": "Adds ordered merges, stack support and batch releases"} -->
## Unreleased (ungerik/parallel-pr-releases)

### Added

- **Prepare PRs while they wait.** Give `merge-pr` several PRs in merge order or use `--after` in separate worktrees. Local preparation can resolve conflicts and run checks before a prerequisite lands. Each merge still checks the final branch and CI. Use `--after-release` to wait for publication.
- **Work with stacked PRs.** Use `prep-pr --stack-on 123` to request a stack. Existing stacks are detected automatically. Ordering independent PRs keeps their GitHub bases unchanged.
- **Release several changes together.** Use `merge-pr --defer-release` to keep numbered notes, `--quick-release` to deploy for testing, or `--full-release` to publish a reviewed batch. Use `document-pr --batch` to edit the combined notes before publication.

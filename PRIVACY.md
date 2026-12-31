# Privacy

The skills run on your computer, inside your AI coding agent. They have no
server, no account and no usage tracking. The author of the skills receives no
data from you.

To do their work, they use programs that you installed and logged in to. These
programs send data to the services below, under your account and the terms of
each service. How long a service keeps the data is up to that service and your
settings there.

## What is sent where

| Service | What it gets | When |
| --- | --- | --- |
| GitHub | `gh` asks for the latest release of `ungerik/skills` using its usual login. The skills add no details about you, your project or your installed version. | Once when checking dependencies in a normal run, `--doctor` or `--dry-run`. The installer skips this request. So do local checks with `--no-github` and runs where `GH_HOST` names another host. |
| GitHub | Your commits, tags, PR titles and descriptions, comments and releases. The skills also read PRs, reviews, CI results and repository settings. | Whenever you publish, update, merge or inspect a PR. |
| The provider of the agent that runs the skill | What the agent reads: code, changes, test output, PR text and reviews. The review skills of gstack and Matt Pocock run in the same agent. | Always. |
| Google and OpenAI, or the providers you choose | Your change and the files that the writer reads to describe it. | When another model [writes documentation](docs/settings.md#documentation-and-preparation). On by default. |
| The provider set up in Claude Code | Your change and the files that the reviewer reads. | For Claude Code's own review, on by default, and its optional security review. |
| The provider of Codex or Claude Code | The same. | For the second look at risky changes, on by default. |
| CodeRabbit | All committed changes of the branch. | Only if you turn it on. |
| Greptile | All committed changes of the branch. | Only if you turn it on. |
| GitHub Copilot | The PR. | If you turn on review requests, or if your repository requests them. |

`/prep-pr --doctor` shows which reviewers and writers are active.
`/prep-pr --dry-run` previews a run without starting any of them.

## Turn it off

- **Documentation writers:** set `documentation.models` to `[]`. The agent that
  runs the skill then writes everything.
- **Claude Code's review:** set `reviews.claudeCodeReview.enabled` to `false`.
- **The second look:** set `reviews.adversarial.enabled` to `"never"`.

CodeRabbit, Greptile, the security review and requests to Copilot are off until
you turn them on. See the [settings](docs/settings.md).

## Secrets

The skills never ask for, read, copy or store passwords or login tokens. You log
in to each program yourself.

If a changed file looks like it contains a secret, CodeRabbit and Greptile get
nothing until you agree. This check finds most secrets, but
[not every one](docs/settings.md#coderabbit-and-greptile). It does not hold back
files from the other services in the table.

## What stays on your computer

- **Check results** in the Git folder of your repository, in
  `ship-request/validation.json`: which commands ran, their results, and hashes
  of the files they depend on. They let a later run skip unchanged checks.
  Results older than 14 days are ignored, and removed when the next one is
  stored. You can delete the file at any time.
- **Ordered merges** use local Git refs under `refs/ship-request/` for PR
  dependencies and prepared commits. Linked worktrees share these refs and
  local check results for saved candidates. Never push these refs.
- **Settings** in `.ship-request.json`, in your home folder or the repository. The
  skills write them only after you agree.
- **Temporary files** for reviewers and writers, which are deleted afterwards.

## Questions

Open an [issue](https://github.com/ungerik/skills/issues). Issues are public, so
leave out anything confidential. Changes to this page are in its
[history](https://github.com/ungerik/skills/commits/main/PRIVACY.md).

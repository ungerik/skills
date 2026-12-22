# T3 Code

You are inside T3 Code if its tools exist, such as `pull_request_create` or `link_pull_request`. Tools can be loaded late: try the name once before you call it absent. Then use these tools for PRs and checks, so that the PR is visible in the thread. Elsewhere, use `gh`.

**If a T3 Code tool exists but cannot do what is needed,** do not work around it with `gh` or the GitHub API. Ask, name what is missing, and use the command line only after the user agrees. The agreement counts for this run and this purpose. Reading information that the tools do not offer needs no question, so `prw github …` is always fine.

| Task | T3 Code tool | Otherwise |
| --- | --- | --- |
| Create the PR | `pull_request_create`. It pushes the branch and returns an existing open PR. | `gh pr create` |
| Show it in the thread | `link_pull_request`, as the next call after creating or taking over a PR and after **every push** to one, unless the tool above did it. For each PR of a stack. | |
| Link an issue being worked on | `link_issue` | |
| Read state, checks and threads | `pull_request_read` | `gh pr view`, `gh pr checks`, `gh api` |
| Change title and description, mark as ready | `pull_request_update` | `gh pr edit`, `gh pr ready` |
| Reply to and resolve a thread | `pull_request_respond` | `gh api graphql` |
| Read logs, repeat a check | `ci_logs`, `ci_rerun` | `gh run view --log-failed`, `gh run rerun` |
| Wait | `watch_pull_request`, then end the turn. T3 Code wakes the thread. | `gh pr checks --watch`, limited by the timeout |
| Merge | `pull_request_merge` with `expectedHeadSha` and the method, never with `auto` | `gh pr merge` |
| Request Copilot, turn off auto-merge, use a merge queue | No tool for it: ask before using the command line | `gh pr edit`, `gh api graphql` |

- **Waiting is driven by events.** No loops, `sleep`, repeated reading or scheduled wake-ups. Handle existing comments before watching, because only new events wake the thread. After waking up, read the current state again. The watch stays active across wake-ups and pushes. Do not register it twice. A wake-up is not a decision to merge.
- `prepare-pr --watch` watches with `until: "checks"`, `merge-pr` with `until: "merged"`.
- **Call `unwatch_pull_request`** before asking a question that blocks the work, and when handing back, stopping or finishing. After the answer, watch again if there is still something to wait for.
- As a subagent, do not watch. Report the PR's link, latest commit and state of checks to the parent.
- Never settle, archive or start threads.

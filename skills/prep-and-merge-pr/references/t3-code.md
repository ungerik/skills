# T3 Code

You are inside T3 Code if its tools exist, such as `pull_request_create` or `link_pull_request`. Tools can be loaded late: try the name once before you call it absent. Then use these tools for PRs and checks, so that the PR is visible in the thread. Elsewhere, use `gh`.

**If a T3 Code tool exists but cannot do what is needed,** do not work around it with `gh` or the GitHub API. Ask, name what is missing, and use the command line only after the user agrees. The agreement counts for this run and this purpose. Use `prw github …` to fill in information the tools do not offer, such as protection rules or workflow timing. These reads need no question.

**One case is already decided:** `pull_request_merge` cannot set the message of a squash commit. With `mergePr.message: "notes"`, the default, the user wants that message, so `merge-pr` uses `gh pr merge` for this one step without asking.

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
| Merge with GitHub's message | `pull_request_merge` with `expectedHeadSha` and the method, never with `auto` | `gh pr merge` |
| Squash with the title and release notes as message | No field for the message: `gh pr merge`, without asking. Then `pull_request_read`. | `gh pr merge` |
| Request Copilot, turn off auto-merge, use a merge queue | No tool for it: ask before using the command line | `gh pr edit`, `gh api graphql` |

- **Waiting is driven by events.** No loops, `sleep`, repeated reading or scheduled wake-ups. Handle existing comments before watching, because only new events wake the thread. After waking up, read the current state again. The watch stays active across wake-ups and pushes. Do not register it twice. A wake-up is not a decision to merge.
- `prep-pr --watch` watches with `until: "checks"`, `merge-pr` with `until: "merged"`.
- **Call `unwatch_pull_request`** before asking a question that blocks the work, and when handing back, stopping or finishing. After the answer, watch again if there is still something to wait for.
- As a subagent, do not watch. Report the PR's link, latest commit and state of checks to the parent.
- Never settle, archive or start threads.

## Keep progress in this thread

- On resume, use `list_thread_pull_requests` if available to recover links, stack order and watches. Match repository and number. Confirm live state with `pull_request_read` including `checks` and `threads`. Follow cursors for missing discussions. A missing or changed `headSha`, placeholders or `checks.incomplete` need resolving before relying on the result.
- Use `checkRuns` for names, links, required status and action requests. For failures use `ci_logs` with the check name and a short tail. If a retry is justified, use `ci_rerun` for that check once and verify the new attempt. Use read-only Actions metadata for step timing or separate runs the PR tools do not expose.
- Before a PR wait, finish independent work and report the head, blockers, run links, remaining timeout and next action. On wake compare the head and base again. Resume an existing watch without registering it again. Required checks can finish while optional checks, a trial or an approval are still outstanding.
- A PR watch cannot confirm a separate trial, release or deployment. For these runs, arrange a completion notification before ending the turn. Where available and permitted, start a bounded background wait for that Actions run and register its task ID with `t3_background_wait`. Check that it matched. Keep the Actions run ID and attempt for verification. A background task ID belongs to the harness and cannot identify the GitHub run.
- If both waits are needed, set up the separate notification first, then watch the open PR and end the turn. On either event, verify both results before advancing. After merge, track deployment on the merge commit separately. If no notification is available, report the pending run link and commit, what remains to verify and how to resume. Never promise an automatic update without a wake source.

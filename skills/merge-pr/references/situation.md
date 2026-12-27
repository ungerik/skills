# Situation, relevance and other writers

## Look first

```sh
git fetch --prune --tags origin
prw github find                                   # PRs of the current branch
prw github pr --pr <number>                       # one PR with checks, reviews and Copilot
prw situation --skill <skill> --base <target> [--pr <number>] -- <flags of the call>
```

If `incomplete` in the PR output is not empty, read the missing part yourself before relying on it. If `git fetch` cannot update tags because a local tag differs, show the difference and do not force it.

Uncommitted files that belong to this work are committed by `prep-pr`. Ask about files that look unrelated and about everything in `possibleSecrets`. Never commit, stash or discard those silently. Name file and line, never the secret itself.

An entry with `commit` was added by a commit of this branch and removed by a later one. **A push publishes every commit, so deleting the secret in a new commit does not help.** Before the first push, rewrite the branch without it after the user agrees, and check `possibleSecrets` again. If the commit is already on GitHub, say that the secret counts as published and has to be replaced where it was issued. A new commit or a rewritten branch does not change that.

## Is the work still needed?

Check this before the first change, and again when an interrupted run continues. `document-pr` only checks whether its PR is merged or closed. Look for:

- the PR or an equivalent change is already merged, or the PR was closed
- the problem no longer exists on the target branch
- another open or recently merged PR solves the same problem, or is further along
- the target branch changed what this work relies on: moved or removed files, a changed API, a new architecture or rule. A rebase without conflicts does not prove that the change still fits.
- the linked issue was closed as solved elsewhere or as not wanted

Search by linked issues, touched files, names of changed functions and words in the title (`gh pr list --search`, `git log <merge base>..<target> -- <files>`). Read the relevant PRs before drawing a conclusion.

- **Good evidence:** show it with links and ask: continue as planned, adapt the work (with a short proposal), or stop.
- **Weak evidence:** mention it and continue.
- **`project.assumeRelevant` is true:** skip only this question. Still report the finding.

Never close PRs or issues, delete branches, or settle or archive a thread because of this. Only recommend it.

## Summary when resuming

When a run continues earlier work, start with a summary that can be read in 15 seconds:

> **What this is:** serves Markdown files with the right content type, so browsers display them.
> **Where it stands:** PR #123, up to date with `main`, CI green, two Copilot comments open.
> **What is left:** handle the two comments, then merge.
> **Next:** I will check both comments now.

## Other active writers

There are no locks, so watch for others on the same branch.

- **At the start:** `prw situation` shows an unfinished rebase or merge (`unfinished`), `indexLocked`, `otherWorktrees` and the commit on GitHub (`remote`). In T3 Code, also look for other active threads on this branch. Then remember the state:

  ```sh
  prw writers snapshot                                     # prints the name of a temporary file
  ```

- **Before each edit phase, commit and push:**

  ```sh
  prw writers compare --since <file> [--mine <file you changed> …]
  ```

  After your own edits, commits and pushes, take a new snapshot and delete the old file.

If `changes` says that the latest commit on GitHub could not be read, try again first. If `unchanged` is false, stop writing, show what changed, and ask whether to continue with the new state or wait. Never overwrite, revert or stash changes of others.

**Cleaning up:** remove only what this run created: its temporary worktrees, clones and files, and processes it started, by their recorded process ID. Never stop a process by name or port.

## Merging by itself

Never turn on GitHub's auto-merge, and never use `--auto`, `--admin` or the `auto` option of a tool. Only `merge-pr` merges, also as part of `prep-and-merge-pr`, after all its questions are answered.

Read `mergesByItself` from `prw github pr` **when finding the PR, before every push, before waiting, and before handing back**, even if nothing was pushed. If `autoMerge` or `inQueue` is true:

| Whose PR | Action |
| --- | --- |
| Yours (`yours` is true) | Turn it off, read back that it worked, and say who had turned it on. In T3 Code, ask first, and do not push or wait until it is off. A queue entry made by this `merge-pr` run stays. |
| Someone else's | Do not push or wait. Ask whether to turn it off. |

```sh
gh api graphql -f id=<id of the PR> -f query='mutation($id:ID!){disablePullRequestAutoMerge(input:{pullRequestId:$id}){pullRequest{autoMergeRequest{enabledAt}}}}'
gh api graphql -f id=<id of the PR> -f query='mutation($id:ID!){dequeuePullRequest(input:{id:$id}){mergeQueueEntry{id}}}'
```

If it cannot be turned off, do not push, and say that the PR can merge by itself.

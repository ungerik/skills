---
name: prep-pr
description: Bring the work on the current branch up to date, test, review and fix it, and publish it as a GitHub pull request with release notes. Use only when the user asks to prepare, open, publish or update a pull request, or calls prep-pr. It never merges, tags or releases, which another skill does.
argument-hint: "[--quick | --deep] [--parallel [N] | --sequential] [--base <branch> | --stack-on <PR>] [--watch] [--no-fix] [--security] [--coderabbit] [--greptile] [--copilot] [--help]"
license: MIT
---

# prep-pr

**First, before anything else:** if one of the arguments is `--help`, read `usage.txt` in this skill's folder, print its content unchanged in a code block, and end. Otherwise, if one of the arguments is `--skill-version`, read `scripts/prw_lib/data/VERSION` in this skill's folder, print `prep-pr <version>`, and end. In either case, ignore all other arguments, run no command, check nothing, ask nothing, and add no text before or after it.

Otherwise, `prw` stands for `python3 <this skill's folder>/scripts/prw.py`. It prints JSON, never writes to GitHub, and explains its options with `prw <command> --help`. Read a file in `references/` when its step comes, not before.

1. Check the arguments: `prw args --skill prep-pr --harness claude|codex|antigravity|grok -- <arguments>`. Show an `error` as it is, and stop.
   `names` in the answer says what the installed skills are called here, because a copy can have a prefix, such as `erik-merge-pr`. Use these names in everything the user sees, including commands to run next. `null` means that this skill was not found: say so when you name it. The names in these instructions and in `prw` commands stay as they are.
2. If `mode` is `install`, follow [references/installation.md](references/installation.md). If it is `config`, `doctor` or `dry-run`, follow "Modes that change nothing" in [references/settings.md](references/settings.md). Then end.

## Rules

- User and repository instructions win over the defaults here. If they require asking before a commit or a push, ask.
- Never merge, tag, release, turn on auto-merge, or change `VERSION`, other files with the version, or the changelog.
- Never add names of models or harnesses to commits, titles or descriptions.
- Never commit, stash, overwrite or discard work of others or unrelated changes. Never force a push past commits you have not seen.
- Run independent read-only reviews concurrently by default. Only one agent edits, after all readers have stopped.
- Ask when a wrong guess would cost something. Batch questions. Each must be understandable without the conversation, and each option says what it causes. If nobody can answer, state the exact question and stop at a safe point.
- Report honestly. Something skipped, timed out or broken is never reported as passed.
- GitHub only. On another host, say so and stop.

**Progress messages:** always say what starts and finishes in each larger step, important decisions, skipped or failed reviews with the reason, what is being waited for, blockers, and the final result. If the setting `verbose` is true, add one short line for each smaller action, skip and decision, with reason and evidence, such as "Skipped gofmt: it already ran with the same options, and the Go files have not changed since." Never show internal reasoning, values of environment variables, tokens, or complete tool output, and do not repeat a waiting message without news.

## 1. Look at the situation

Read [references/settings.md](references/settings.md), [references/dependencies.md](references/dependencies.md) and [references/situation.md](references/situation.md). In T3 Code, also [references/t3-code.md](references/t3-code.md).

Fetch. Find the PR of this branch. Its target is the target branch, unless `--base` names another one. For `--stack-on` or an existing PR, follow [references/stacked.md](references/stacked.md) before choosing the target. Use the open parent only for the comparison, rebase and PR base. Read settings, dependencies, command trust and permissions with `--base <ultimate-target>`. Use the same trusted target for checks. Inspect the situation and changed range relative to the pinned parent separately.

| Situation | Action |
| --- | --- |
| `branchWarning` in the settings | Tell the user prominently that the target branch's settings file is used for this run, not the one in this branch. |
| Uncommitted changes that belong to this work | Commit them. |
| Uncommitted changes that look unrelated, or possible secrets | Ask. |
| `onDefaultBranch` | Propose a new branch named after the change, and move the work there after the user agrees. Do not remove local commits from the default branch without asking. |
| `--base` differs from the target of the open PR | Ask before the rebase: change the PR's target on GitHub to it (`gh pr edit <number> --base <branch>`, then read it back), or keep the PR's target for this run. Never rebase onto one branch while the PR points to another: a merge would then bring the other branch's commits along. |
| `unfinished` | Show it, and ask whether to continue or abort it. |
| The PR of this branch is already merged | Say so. New work needs a new branch. |
| Nothing to publish | Say so and stop. |
| The PR would merge by itself | See "Merging by itself" in [references/situation.md](references/situation.md). |
| Something from an interrupted run | See [references/recovery.md](references/recovery.md), and start with the summary. |
| Version or changelog missing | Ask, see [references/versions.md](references/versions.md). |

Check whether the work is still needed. Then `prw writers snapshot`. Plan the first useful push and independent work with [references/ci.md](references/ci.md).

With `--quick`, the differences are under "Quick mode" below.

## 2. Rebase onto the target

This comes before any check or review, so that they run on what will be merged. Skip it if `prepPr.rebase` is false.

Resolve clear conflicts, and compare the change before and after with `git range-diff`. If either side's intention could be lost, ask. The setting is the user's permission to rewrite their own branch. Still ask first if `commitsByOthers` is not empty or the PR already has approvals, because rewriting can invalidate them.

Look at what the target changed since, even if Git reports no conflict. If it replaced something this change uses, propose an adaptation.

## 3. Check the branch name

Compare the name with the change before the first push. Replace a placeholder or outdated name with the prefix (`project.branchPrefix`, else from the user's rules or recent branches) and two to four words, such as `ungerik/serve-markdown-document`.

| State of the branch | Action |
| --- | --- |
| Not pushed | Rename it. |
| Pushed, no PR | Push the new name, verify it, then delete the old remote branch if nobody changed it. |
| Has an open PR | Ask. GitHub cannot change a PR's branch, so a new name means a new PR. |

## 4. Check, review and fix

1. Run the checks and look at coverage: [references/checks.md](references/checks.md).
2. Use `prw schedule` for the review and fix loop, including targeted rechecks. Follow [references/reviews.md](references/reviews.md). If no code review succeeded, ask before publishing.
3. Bring documentation, notes, title and description to the final state, and store the version step in the notes file: [references/documentation.md](references/documentation.md), stage `prepare`. Its section "Who writes" decides whether you write or another model does.
4. If documentation changed, run only checks that concern documentation. The code reviews do not start again.
5. Look at the complete diff once more: unrelated files, leftover debugging, accidental changes. Commit. Then read `possibleSecrets` of `prw situation` again. It also covers every single commit, because a push publishes them all ([references/situation.md](references/situation.md)).

## 5. Publish

1. Check again whether the branch already has a PR, so that a retry never creates a second one.
2. `prw writers compare`, and check whether the PR would merge by itself.
3. For a new PR in T3 Code, combine the push and creation with `pull_request_create` when a normal push is safe. Otherwise push now. Use a normal push whenever possible. After a rebase, use `git push --force-with-lease=refs/heads/<branch>:<last seen commit>`. If it is refused, look again. Never force past it.
4. Create the PR if still needed, or update the existing one. Keep its draft status and visibility. `prepPr.draft` counts only for new PRs.
5. Only if the notes still need their PR number, rename them immediately, commit, repeat the pre-push safeguards and push.
6. Read back that GitHub shows the expected commit, and publish the final description.
7. Request a Copilot review if that is turned on, and wait for it: [references/copilot.md](references/copilot.md).
8. Handle all Copilot comments. If that changed code, run the affected checks and review the fixes as in the loop. Then update notes and description.

In T3 Code, link the PR after every push. Complete explicit stack registration and verify membership as in [references/stacked.md](references/stacked.md).

## 6. Finish

Check once more whether the PR would merge by itself. Report the PR's link, latest commit, what was checked and reviewed, what was skipped and why, who wrote the documentation and which preferred models could not, open points, the suggested version step, and `branchWarning` again if there was one. Delete temporary files of this run.

Include a brief CI snapshot for the final commit as in [references/ci.md](references/ci.md). Without `prepPr.watch`, stop here and do not wait for CI. With it, continue until CI has finished and all feedback that arrived has been handled:

- Fix failures caused by this PR, push, and wait again. If a code fix is out of review rounds or time, follow [After either limit](references/reviews.md#after-either-limit) before pushing. Repeat a check once if the infrastructure clearly failed.
- Handle Copilot comments. Fix verified comments from people too, but only draft the replies.
- Stop at `project.ciTimeoutMinutes`, or when a decision is needed.

## Quick mode

`--quick` is for emergencies: the PR should exist as soon as possible. It never changes who can see the repository or the PR. A later normal `prep-pr` on the same PR does the rest.

| Step | In quick mode |
| --- | --- |
| Other writers, merging by itself, secrets, unrelated changes, no duplicate PR, branch name, rebase | As always. |
| Whether the work is still needed | Only PRs of this branch and linked issues. Ask if there is clear evidence. |
| Checks | Formatting, build of the affected parts, targeted tests, steps with `inQuickMode`, and **every check that is required** by the user's or the repository's instructions. In parallel where possible. |
| Review | Use the [review queue](references/reviews.md). Read the complete diff once yourself for serious bugs. Finish all reads before fixes. Respect `--no-fix`. |
| Other reviewers, coverage, documentation audit | Skipped, unless requested in this call, such as `--quick --security` or `--quick --coderabbit`. Saved settings and scheduling flags alone add no reviewers. |
| Notes, version step, title, description | Always at level `essential`. Draft in memory alongside independent checks and write after readers and checks finish. |
| Missing version or changelog | Ask, as always. |
| Copilot | Handle existing reviews after publishing. If requesting is turned on, request and wait, as always. |

If a check fails or a required one cannot run, say so and ask whether to publish anyway, as a draft or not. The description says at the top that this was a quick PR, and lists what has not been checked.

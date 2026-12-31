---
name: merge-pr
description: Merge one or more GitHub pull requests in order, deploy merged changes for testing or publish a batch release. Prepare locally while waiting for prerequisites, check CI, verify each merge and handle versioning and publication in the approved order. Use only when the user explicitly asks to merge, land, deploy for testing or release, or calls merge-pr. Never use it for "prepare a PR" or "open a PR", which another skill does.
argument-hint: "[<number>|<url> ...] [--defer-release | --quick-release | --full-release] [--after <PR|thread>] [--after-release <PR|thread>] [--force] [--method squash|merge|rebase] [--tag ask|always|never] [--release ask|always|never] [--help]"
license: MIT
---

# merge-pr

**First, before anything else:** if one of the arguments is `--help`, read `usage.txt` in this skill's folder, print its content unchanged in a code block, and end. Otherwise, if one of the arguments is `--skill-version`, read `scripts/prw_lib/data/VERSION` in this skill's folder, print `merge-pr <version>`, and end. In either case, ignore all other arguments, run no command, check nothing, ask nothing, and add no text before or after it.

Otherwise, `prw` stands for `python3 <this skill's folder>/scripts/prw.py`. It prints JSON, never writes to GitHub, and explains its options with `prw <command> --help`. Read a file in `references/` when its step comes, not before.

1. Check the arguments: `prw args --skill merge-pr --harness claude|codex|antigravity|grok -- <arguments>`. Show an `error` as it is, and stop.
   `names` in the answer says what the installed skills are called here, because a copy can have a prefix, such as `erik-merge-pr`. Use these names in everything the user sees, including commands to run next. `null` means that this skill was not found: say so when you name it. The names in these instructions and in `prw` commands stay as they are.
2. If `mode` is `install`, follow [references/installation.md](references/installation.md). If it is `config`, `doctor` or `dry-run`, follow "Modes that change nothing" in [references/settings.md](references/settings.md). Then end.

## Rules

- User and repository instructions win over the defaults here. If they require asking before a commit, push or tag, ask.
- Never turn on auto-merge. Never use `--admin`, `--auto` or the `auto` option of a tool. Never bypass a protection.
- Never commit to the target branch directly. Never move a tag.
- Never add names of models or harnesses to commits, titles, descriptions, tags or releases.
- Never commit, stash, overwrite or discard work of others. Never force a push past commits you have not seen.
- Only one agent edits at a time.
- Ask when a wrong guess would cost something. Batch questions. Each must be understandable without the conversation, and each option says what it causes. If nobody can answer, state the exact question and stop at a safe point.
- Report honestly. Something skipped, timed out or broken is never reported as passed.
- GitHub only. On another host, say so and stop.

**Progress messages:** always say what starts and finishes in each larger step, important decisions, skipped or failed reviews with the reason, what is being waited for, blockers, and the final result. If the setting `verbose` is true, add one short line for each smaller action, skip and decision, with reason and evidence. Never show internal reasoning, values of environment variables, tokens, or complete tool output, and do not repeat a waiting message without news.

## Select the operation

**Calling `merge-pr` authorizes each requested merge. Do not ask again whether to merge.** If the repository leaves that decision to the user, the call is their decision. It stands through fixes, review limits, waits for prerequisites or CI and resumes unless the user changes it. An answer like "fix the issues" means fix them, check them and continue to merge. Ask only about unresolved choices or blockers. Required checks, approvals and separate permissions for tags and releases still apply.

A prerequisite or stack parent is authorized only if the user also requested its merge. For example, `merge-pr 123 124 --after 120` authorizes both 123 and 124 in order, never 120.

- If `prw args` returns `merges`, follow [ordered calls](references/integration.md) for those argument lists. An empty list (`releaseOnly`) skips PR lookup and merging of features entirely. Never infer a current-branch PR in this case.
- After those calls succeed, follow [publication](references/publication.md) once for `--quick-release` or `--full-release`, retaining the outer arguments for that decision. Then end. With no final action, report the verified merges and end.
- Otherwise follow the single-PR steps below. `--defer-release` sets `mergePr.deferRelease` for this run. Preserve the requested bump or exact version in numbered notes and skip version, tag and publication decisions for that PR.

## 1. Find the PR and read its state

Read [references/settings.md](references/settings.md), [references/dependencies.md](references/dependencies.md) and [references/situation.md](references/situation.md). In T3 Code, also [references/t3-code.md](references/t3-code.md).

Fetch. The PR is the given one, else the only open one of the current branch (`prw github find`). A URL must belong to the repository of this folder: `prw args` refuses another one, because all later commands use only the number. Read the PR with `prw github pr` and remember its `headCommit`: the final report lists every file that differs from it. Resolve [stack membership](references/stacked.md) and the ultimate target before loading any policy. Read `prw github protection --branch <ultimate-target>`. Use `--base <ultimate-target>` for settings, dependencies, checks and permissions. Inspect the child range against the pinned parent separately. `gh` missing or not logged in: stop. Reviewers are needed only for step 4.

**Before edits or version selection, including on resume**, check [release activity](references/ci.md). For an early tag or publication in progress, follow [tagged PR recovery](references/recovery.md#an-early-tag) first. Skip steps 2–5 (version selection through push) for a confirmed tagged PR. Otherwise plan CI, trial builds, release and deployment.

**Before any edits or version decision**, for an open PR inspect [stack membership](references/stacked.md) and run `prw integration plan --pr <number>` and `prw integration show --pr <number>`. For `--after`, `--after-release`, recorded prerequisites, a saved candidate or open parents, first check the worktree and author permissions below, then follow [local preparation and waiting](references/integration.md). Pass open stack parents as additional prerequisites. Resume here only after they land and the actual target and PR are verified. Re-read protection, settings and release activity. Never merge an unrequested parent. Use the stack-specific merge write for an existing native stack.

| Situation | Action |
| --- | --- |
| Already merged | Go to step 8 and complete what is missing. |
| Closed, or no unique PR found | Say so and stop. |
| Draft | Ask whether to mark it ready. |
| Based on another open PR | The parent must be merged first, as its own decision: [references/stacked.md](references/stacked.md). |
| Uncommitted changes in the folder where it works | Ask whether they belong to the PR. Otherwise propose a temporary worktree, or stop. Never commit, stash or discard them silently. |
| No notes file | First check `prw release find --pr <number> --base <target>` and [references/recovery.md](references/recovery.md). Only if no release was prepared and the project needs notes, write and show this PR's numbered notes from the diff, as described in "Who writes" in [references/documentation.md](references/documentation.md). |
| `reviews.anySign` is false | Warn, see below. |
| The PR would merge by itself | See "Merging by itself" in [references/situation.md](references/situation.md). |
| Something from an earlier run | See [references/recovery.md](references/recovery.md), and start with the summary. |
| `branchWarning` in the settings | Tell the user prominently that the target branch's settings file is used for this run, not the one in the PR. |

Check whether the work is still needed. Then `prw writers snapshot`.

**This skill does not review the PR as a whole.** It looks for signs of an earlier review in `reviews`, `copilot` and the description. If there are none, warn together with the questions and again in the final report. This does not block the merge:

> ⚠️ No review has run on PR #123.

Also warn if code changed after `lastReviewedCommit`, other than through a rebase or the release commit.

**Where it works:** in the current folder if the PR's branch is checked out there. Otherwise ask before creating a temporary worktree for this work, and remove it at the end. If the user declines, name the folder or branch in which to run it. Never switch the current branch. A throwaway worktree only for running a check, removed right afterwards, needs no question.

**PRs from forks** (`fork` is true): do not run their code on this machine without asking, and rely on CI. Never use `--own-pr`. If `canPushToFork` is false, the release commit cannot be added: report that and stop.

## 2. Ask everything at once

For deferred merges ask only about merge decisions and the request to store in the notes. Skip version, release and tag questions and any Go tag planning. For other merges collect, before changing anything: `prw settings questions` ([references/settings.md](references/settings.md)), a missing version source or changelog, and the number from `prw version --github --pr <number>` ([references/versions.md](references/versions.md)). For Go repositories, also run `prw go tags --version <tag>`: its problems and questions belong here. If `skippedVersions` is nonempty and `confirm` is false with no open version questions, report the next free number and skip the version question. Ask the remaining questions in one batch, for example:

> **PR #123 "Serve Markdown documents" can be prepared for merging.** It adds a feature. No review has run on it.
>
> 1. **Version:** it is v1.2.3 now. Use **v1.3.0** (recommended, because it adds a feature), v1.2.4, or another?
> 2. **Tag v1.3.0 after merging?** Once · not this time · always, and save · never, and save
> 3. **Publish a GitHub release?** The same choices.
> 4. **GitHub cannot prevent another PR from landing just before this one.** Accept that risk and verify the result before tagging (recommended), or stop until GitHub can prevent it? For this time · always in this repository, and save · always in all my repositories, and save.
>
> Without a question: one squash commit with the title and release notes as its message, and GitHub deletes the branch.

Agree on the order. Normally merge and verify before tagging. If the project needs the tag earlier, ask explicitly about tagging the tested PR commit, using a merge commit and any publication before merge. Explain the effects of the tag, including builds, automatic release or deployment. Follow [early tagging](references/ci.md#when-the-project-needs-a-tag-before-merge). Saved tag settings alone do not authorize a change of order.

Clear up contradictions here. A release without a tag needs an existing matching tag, else ask whether to allow the tag or skip the release. If versions come only from tags, a declined tag needs one more decision ([references/versions.md](references/versions.md)).

**Say in one line what happens without a question:** the merge method, who writes the message, and what happens to the branch. Do not ask about these: `mergePr.method`, `message`, `deleteBranch`, `versionPerPr` and `confirmVersion` always have a value. With a required merge queue, say instead that the queue decides the method and the message.

**If the method is not allowed** (without a required merge queue): a method must be in `repositorySettings.methods` and in `methods` of `prw github protection`. If the configured one is not, use the only allowed one and say so in this line. Ask if several are allowed, or if the method came from a flag or the repository file (`sources`). If none is allowed, name the rules that contradict each other and stop. If `unreadable` is not empty, say that a rule of the branch could still forbid the method.

## 3. Bring the PR up to date

- If the target moved, look at how the new commits interact with this change, **even when Git reports no conflict**.
- Rebase. Resolve clear conflicts, and ask when two intentions compete. Ask first if `commitsByOthers` is not empty.
- Run the affected checks: [references/checks.md](references/checks.md).
- Investigate failed CI. Fix failures caused by the PR. Repeat a job once if the infrastructure clearly failed, and report it.
- Handle all Copilot comments: [references/copilot.md](references/copilot.md). Fix verified comments from people. Their discussions stay open until they are settled, and replies are posted only after the user agrees.
- With fixes turned off, change no code: list what would need a fix, and ask.

## 4. Review your own changes

Did this skill change code in a way that matters: a conflict resolved by hand, a fix for CI or for a comment? Commit the intended changes and use `prw schedule --skill merge-pr --round <number>` for **only these changes** with [references/reviews.md](references/reviews.md): one fresh reviewer, the adversarial review if they touch a risk or `--adversarial` was given, and the security review if `--security` was given. Count the rounds up over the whole run. Add `--recheck` only when reviewing fixes of review findings, so that `--adversarial` and `--security` do not repeat for them. Leave it out for a newly resolved conflict or a new fix for CI or a comment. The rules of the review loop apply.

A rebase without conflicts, formatting, documentation and the release commit need no review. If the review rounds or time run out, follow [After either limit](references/reviews.md#after-either-limit). If the review itself fails, follow [When a reviewer fails](references/reviews.md#when-a-reviewer-fails). Report any unreviewed fixes and continue once blockers are resolved.

## 5. Prepare the release commit

With `mergePr.deferRelease`, retain this PR's valid numbered notes and bump for a future batch. Commit missing notes and approved settings. Require `prw batch check --pr <number> --commit HEAD` before pushing and on the live tested head before merging. Skip the release commit, version, tag, publication and release-only builds. Continue all normal push, CI, merge, verification and deployment checks. Use the retained notes for a squash message. Stop on contradictory explicit publication requests or an existing release commit.

Otherwise commit settings the user chose to save in their own commit first. If you created or renamed the notes for a manually opened PR, commit the numbered file before consuming it so a retry can recognize its deletion. Skip preparation when resuming a valid release commit. If the project uses neither versions nor a changelog and no file needs changing, skip the empty commit.

```sh
prw release prepare --pr 123 --version v1.3.0 --date <today> --base <target> --own-pr     # without --version: notes go under Unreleased
```

Leave out `--own-pr` unless the PR is the user's and in this repository. The program writes the number into the version file and the files that repeat it, moves this PR's notes into the changelog in its own style, and deletes this PR's notes file and no other. Then run `project.prepareCommand` as the last edit, and look at `git diff`. If `prepareCommand.trusted` in the answer is false, the PR changed what this command runs: show the command and `trustReason`, and ask first.

Make one separate commit of exactly these files. The title is the PR's title with the version, such as `v1.3.0: Serve Markdown documents`, unless the repository's history shows another style. Check it with `prw release check --pr 123 [--manifest <file> …]`: files in `unexpected` can come only from `prepareCommand`.

Then `prw writers compare`, check whether the PR would merge by itself, push, and link the PR in T3 Code. Verify the remote head and start any authorized independent trial now, alongside CI ([references/ci.md](references/ci.md)). Update title and description with the version. If more than factual fields (version, commits, check results) need updating, follow "Who writes" in [references/documentation.md](references/documentation.md) at stage `release` with `--commit HEAD`, so no local files change after the push.

**Name every file this run changed.** List them after each push, and at the latest before the merge, because afterwards the comparison is no longer possible:

```sh
prw release changes --pr 123 --since <headCommit from step 1> --base <target>
```

It compares with the original PR and leaves out what came from the target branch. `hadConflicts` names files with conflicts that were solved. Keep the last list for the final report. If this run continues an earlier one, use the commit that run started from. If nobody knows it, use `parent` from `prw release find`, and say that earlier changes are not listed.

## 6. Wait for CI

Wait for the checks of exactly the pushed commit (`checks.commit`). Checks that have not appeared yet count as pending, not as passed: compare with `requiredChecks` and with the checks of the previous commit. Wait for every check that runs. `--force` can skip optional waits only when tagging does not precede the merge. In a repository without CI, local checks take their place, and the report says so.

Report progress and any separate trial using [references/ci.md](references/ci.md). Honor required trial results separately. When waiting for PR events in T3 Code, follow [references/t3-code.md](references/t3-code.md) and end the turn. Elsewhere, use `gh pr checks <number> --watch` until `project.ciTimeoutMinutes`. After a timeout, report the state. The same command continues from there.

If `pushDismissesApprovals` removed approvals, say who needs to approve again, and wait or stop.

## 7. Merge

`race` in `prw github protection` says whether another merge can slip in:

| `race` | What to do |
| --- | --- |
| `queue` | Use the required merge queue, see below. |
| `protected` | GitHub refuses an outdated PR. Merge normally. |
| `gap` | `mergePr.targetRace` or the user's answer decides: merge, or stop. If `unreadable` is not empty, say that the rules could not be read. |

1. Fetch again. Check the PR's commit, the target, CI, approvals, discussions, draft status and merging by itself. Check again for early tags or publication. For a tagged PR, verify [the recorded head, target and tag](references/recovery.md#an-early-tag) and the build before merging. Stop on any drift.
2. **If the target moved before tagging,** return to step 3: look at the interaction, rebase, run the affected checks, and create the release commit anew instead of adding a second one. If the version changed, follow the confirmation rules in [references/versions.md](references/versions.md). If the target keeps moving faster than CI, say so and ask.
3. **Only for an approved early tag**, follow [the tagging and build instructions](references/ci.md#when-the-project-needs-a-tag-before-merge) and the project rules in step 9 (tag and release). Skip completed work. Repeat the readiness check after the build and any required publication. Use only a merge commit.
4. Recheck prerequisites and stack membership. For a native stack follow [the stack merge procedure](references/stacked.md) instead of the ordinary write below. Otherwise merge with the method and the expected commit. `mergePr.message` decides who writes the message, so **never ask about the message or about using `gh` for it**:

   | Merge | Message | In T3 Code | Elsewhere |
   | --- | --- | --- | --- |
   | Squash, `"notes"` (default) | Yours, see below | `gh`, because `pull_request_merge` cannot set a message. If it has a field for the message, use it instead. | `gh` |
   | Squash, `"github"` | GitHub's | `pull_request_merge` | `gh` without `--subject` and `--body-file` |
   | Merge commit or rebase | GitHub's | `pull_request_merge` | `gh` with `--merge` or `--rebase` instead of `--squash`, without `--subject` and `--body-file` |

   ```sh
   gh pr merge 123 --squash --match-head-commit <sha> --subject "$(cat <title file>)" --body-file <message file>
   ```

   **Your message** describes the whole change to a reader of the history. Read the PR again with `prw github pr`, because its title can have changed:

   - **Title:** `squashMessage.title`. It is the PR's title with its number, such as `v1.3.0: Serve Markdown documents (#123)`. Write it to a temporary file with your file tool, never into the command. Somebody else can have written it, and the shell would run what stands between backticks or in `$(…)`.
   - **Text:** this PR's release notes without the version heading: `prw release text --version v1.3.0 --commit <sha>`. Without a version or without a changelog, take them from the notes file before the release commit (`git show <release commit>^:_PR123_CHANGELOG.md`), without its heading and invisible line. If there are no notes, or they only say that the change is internal, write a few lines about what changed and why. Leave out check results, review reports, lists of commits and hidden comments.
   - **Co-authors:** the lines in `squashMessage.coAuthors` at the end, after one empty line. They name the other people who wrote commits, whom GitHub would leave out otherwise. Remove a line that names a model or harness. If `incomplete` contains `co-authors`, read the remaining authors from the commits.

5. Read back that GitHub reports the PR as merged, and get the actual commit (`mergeCommit`). In T3 Code, use `pull_request_read`, so that the thread shows the merge.

A failed required check, an unexpected commit on the PR, or a refused merge stops the run with an explanation.

**With a required merge queue:** add the PR only after all questions are answered and all required checks have passed. In T3 Code, ask first, because there is no tool for it. **Never use `gh pr merge` here:** if required checks are not finished, it turns on auto-merge.

```sh
gh api graphql -f id=<id of the PR> -f sha=<expected commit> -f query='mutation($id:ID!,$sha:GitObjectID!){enqueuePullRequest(input:{pullRequestId:$id,expectedHeadOid:$sha}){mergeQueueEntry{position state}}}'
```

If this call is not available, stop and let the user add the PR on GitHub. The queue decides the method and ignores a commit message, so title and description must be final before. `mergePr.message` has no effect there: name in the report what GitHub writes (`repositorySettings.defaultMessage`), and that only the repository setting on GitHub changes it. Read back that the PR is in the queue and that auto-merge is off. Do not push while it is queued. If the queue removes the PR, find out why and return to step 3.

## 8. Check the result

```sh
git fetch --tags origin
prw release verify --pr 123 --commit <merged commit> --tested <last PR commit that CI tested> --version v1.3.0 --github --base <target> [--manifest <each updated mirror> …]
```

For a deferred merge omit `--version` and verify the retained notes with the same deferral flags. For an early tag, add `--pre-merge-tag <exact tag> --tag-base <saved target SHA>` and use full commit IDs. Check the original tag and both merge parents. Never retag the merge.

After a merge queue that combined several PRs, the queue's successful checks take the place of comparing the files.

If `ok` is false, **tag and release nothing, even with `"always"`**. Report what differs. If already tagged, preserve the tag, report any publication and stop. Otherwise when the same command runs again, show the difference and the CI result of the target branch, and tag only after the user confirms.

## 9. Tag and release

Tag and release are separate decisions: `"ask"`, `"always"` or `"never"`. Without a version there is neither.

- Normally tag the verified merge. For an approved early tag, use the tested PR commit and preserve that tag after merge. Go repositories need one tag per module: [references/go-modules.md](references/go-modules.md).
- The release text is this version's notes: `prw release text --version v1.3.0 --commit <tagged commit>`, or the notes themselves if there is no changelog.
- Use the original `tag` from `prw version`, which can differ from the version file by its `v`. On resume use the recorded tag, never recalculate it.
- Follow [the tag build](references/ci.md#from-tag-to-downloads). Verify automatic releases and reuse matching results. For an authorized manual release, use `gh release create v1.3.0 [<verified files> …] --verify-tag --title "$(cat <title file>)" --notes-file <file>`, with the title from a file as in step 7. Omit the files only for releases without downloads. Add `--latest=false` if `latest` was false. Without `--verify-tag`, GitHub creates a missing tag by itself. Mark a pre-release with `--prerelease`.
- Read back every tag's target and the release text.

**If the repository has its own script** (`project.tagCommand`, or one its instructions name), use it instead. If the PR changed that script, show the change and ask first. Run its dry run first if it has one. Use a temporary clone at the approved commit. Stop if the script would tag another commit or publish before the files are ready. If one script does both and the user wants only the tag or only the release, ask rather than running it.

## 10. Finish

Check any requested or project-required deployment using [references/ci.md](references/ci.md). Give separate results and links for publication and deployment, including anything pending.

Report the merged commit, version, tags, release link, **every file this run changed** (the list from step 5, complete, each with a short reason, such as "version", "release notes", "conflict solved" or "fix for CI"), what was skipped, any warning about missing reviews, and `branchWarning` again if there was one. In T3 Code, stop watching the PR. Delete the remote branch according to `mergePr.deleteBranch`. With `"auto"`, GitHub does it if the repository says so. Never delete a local branch that is checked out. Mention local branches or worktrees that are now outdated. Delete temporary files, clones and worktrees of this run.

## Force mode

An early tag requires all checks to pass even with `--force`. Otherwise `--force` means: do not wait for optional things that are still running. It does not mean: merge at any price.

| | With `--force` |
| --- | --- |
| Optional checks and reviews that have not finished (`required` is false) | Do not wait. List them in the report. |
| Failed checks or failed GitHub reviews | Show them and ask. |
| A local reviewer could not finish | Follow [When a reviewer fails](references/reviews.md#when-a-reviewer-fails) as usual. |
| Required checks and approvals, and other rules of the repository | Always wait. GitHub would refuse the merge anyway. |
| Merge queue | Still used if required, after all questions. |
| Known problems, open questions, version confirmation, unexpected changes | As always. |
| Tag and release | If checks were still running, only after they passed or the user confirms, even with `"always"`. |

Without protection rules, every check is optional, and `--force` skips waiting for all unfinished CI. Say this before merging. If a required check takes long, explain that `--force` cannot help, and who could change the rule.

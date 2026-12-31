---
name: prep-and-merge-pr
description: Prepare the work on the current branch as a GitHub pull request and merge it in the same run - test, review, fix and publish it, then give it its version number, wait for CI, merge, and handle optional tags and releases. It merges only if the preparation finished without errors. Use only when the user explicitly asks to both prepare and merge in one go, or calls prep-and-merge-pr. Never use it when the user asks for only one of the two, such as "open a PR" or "merge PR 123", which other skills do.
argument-hint: "[--quick | --deep] [--base <branch> | --stack-on <PR>] [--bump major|minor|patch] [--no-fix] [--security] [--after <PR|thread>] [--after-release <PR|thread>] [--defer-release | --quick-release | --full-release] [--force] [--method squash|merge|rebase] [--tag ask|always|never] [--release ask|always|never] [--help]"
license: MIT
---

# prep-and-merge-pr

**First, before anything else:** if one of the arguments is `--help`, read `usage.txt` in this skill's folder, print its content unchanged in a code block, and end. Otherwise, if one of the arguments is `--skill-version`, read `scripts/prw_lib/data/VERSION` in this skill's folder, print `prep-and-merge-pr <version>`, and end. In either case, ignore all other arguments, run no command, check nothing, ask nothing, and add no text before or after it.

Otherwise, `prw` stands for `python3 <this skill's folder>/scripts/prw.py`. It prints JSON, never writes to GitHub, and explains its options with `prw <command> --help`. Read a file in `references/` when its step comes, not before.

1. Check the arguments: `prw args --skill prep-and-merge-pr --harness claude|codex|antigravity|grok -- <arguments>`. Show an `error` as it is, and stop.
   `names` in the answer says what the installed skills are called here, because a copy can have a prefix, such as `erik-merge-pr`. Use these names in everything the user sees, including commands to run next. `null` means that this skill was not found: say so when you name it. The names in these instructions and in `prw` commands stay as they are.
2. If `mode` is `install`, follow [references/installation.md](references/installation.md). If it is `config`, `doctor` or `dry-run`, follow "Modes that change nothing" in [references/settings.md](references/settings.md). A dry run covers both parts, each with its own name and flags, and the condition between them. Then end.

## How the two parts fit together

This skill runs all of `prep-pr` and then all of `merge-pr`. Their instructions are in this folder, so neither has to be installed:

| Part | Instructions | `--skill` in every `prw` call | Flags after `--` |
| --- | --- | --- | --- |
| 1. Prepare | [references/prep-pr.md](references/prep-pr.md) | `prep-pr` | `arguments.prep-pr` from `prw args` |
| 2. Merge | [references/merge-pr.md](references/merge-pr.md) | `merge-pr` | `arguments.merge-pr` from `prw args` |

- "This skill" in the instructions and references means the part that is running. The rules of part 1 apply until part 2 starts: until then, never merge, tag, release or change the version.
- The user's call authorizes the merge **only if [the condition between the parts](#between-the-parts) is met**. Authorization for tags and releases comes from settings, flags and answers, as in part 2.
- Both parts are one run. Count review rounds and review time across both, request a Copilot review at most once, in part 1, and write one final report.

## Before part 1

For an existing PR or `--stack-on`, resolve [stack membership](references/stacked.md) before recovery and preliminary questions. Use the ultimate target for policy, protection and merge questions. Keep the parent as the child’s PR base until it lands.

**Continue an earlier run where it stopped.** Find the PR of this branch and check it before any edit, with [references/recovery.md](references/recovery.md) and "Before the first push" in [references/ci.md](references/ci.md). The first row that fits counts:

| Situation | Action |
| --- | --- |
| The PR is merged | Uncommitted changes, or commits that are not in the PR: say so and stop, because new work needs a new branch. Otherwise go to part 2, which completes what is missing. |
| It is in a merge queue because of an earlier run, or a tag or publication for it has started | Go to part 2. Never rebase or edit here. If `--base` names another branch than the PR's target, say so and stop. |
| `prw release find --pr <number> --base <target>` finds a commit, and it was not taken back since: the changelog still has the lines that this commit added, or the PR has no notes file | See [After a release commit](#after-a-release-commit). |
| Anything else | Start with part 1. |

### After a release commit

The release commit has moved the notes into the changelog and set the version. If `needsConfirmation` is true, first ask whether it belongs to this PR. If not, leave it alone and start with part 1.

**Go straight to part 2** if all of this is true. Part 2 then uses this release and its `version`, as [references/recovery.md](references/recovery.md) says.

- The release commit is the latest commit, here and on GitHub. Nothing is uncommitted, and there is no notes file of this PR.
- Its diff contains only the version number, this version's changelog entry, the deleted notes file and what `project.prepareCommand` writes.
- The description names the reviewed commit in its invisible line `<!-- ship-request:reviewed <commit> -->`, and only documentation, release notes and the release commit changed after it. A rebase without conflicts does not count as a change.
- This call asks for nothing new: no review that the description does not list as done, no full run after one with `--quick`, no other target with `--base`, and no `--bump` or `--version` that leads to another version.
- [The condition between the parts](#between-the-parts) is met. The description says what failed or stayed open in the earlier run.

**Otherwise stop before any change and ask.** Say what is new, and that part 1 cannot run while the release is prepared. Offer to take the release back and then start with part 1, or to stop here. Part 2 prepares the release again later.

Take it back with a new commit. Never remove or rewrite the release commit, because other changes can be in it or build on it:

- Restore this PR's notes file from the commit before the release commit, and carry over later edits of its changelog lines. If it did not exist there, build it from these lines, without the version heading.
- Remove these lines from the changelog, and the version heading if nothing else is under it. Entries of other PRs stay, even under the same version number.
- Set the version number back to that of the target branch, everywhere the release commit changed it. Change nothing else.
- Show the user the diff, including the notes file, and commit after they agree. Local changes that belong to the PR get their own commit.

### Questions at the start

**Ask now,** together with the questions of step 1 of part 1, so that the rest can run through:

- the questions of step 2 of `merge-pr.md` that can be answered now: the merge settings that `prw settings questions` still lists, the order of merge, tag and release, and any unresolved version questions. With a release mode, skip feature version and publication questions and use `--set mergePr.deferRelease=true` in place of the mode for preliminary questions until the PR number exists. Defer version selection until the actual target is ready for ordered or stacked merges. Otherwise calculate the version with `prw version --github --change <kind>` unless resuming a prepared release. Report the number and reason without asking when `confirm` is false and `questions` is empty. These `prw` calls belong to part 2, so give them `--skill merge-pr`, its arguments, and always `--base <target>`: its arguments do not contain `--base`, and without a PR the program would use the default branch. Without a PR, read the merge methods that the repository allows with `gh repo view --json squashMergeAllowed,mergeCommitAllowed,rebaseMergeAllowed`, so that a method that is not allowed is noticed now.
- If `prepPr.rebase` is false: whether part 2 may rebase if the target moves or the PR is behind it, because step 3 of `merge-pr.md` does that whatever this setting says. If not, stop there instead of rebasing.
- If the PR is a draft: whether to mark it ready before merging.
- If the target is the branch of another open PR, that one has to be merged first. Prepare the child, then follow the stack wait in part 2. Never merge the parent implicitly.

Save answers about `mergePr` settings only in part 2, as its step 5 says. Save those about a missing version source or changelog in part 1, because it needs them.

## Part 1: prepare

Follow [references/prep-pr.md](references/prep-pr.md) from its step 1 to its step 6, with these differences:

- Open a new PR as ready for review, even if `prepPr.draft` is on, because a draft cannot be merged. Ignore `prepPr.watch`.
- In step 6, skip the CI snapshot and the final report. Do not wait for CI: part 2 adds a commit, and CI has to test that one. Say in one line that the PR is published, with its link, and continue.
- `--quick` works as described there. What it skips on purpose does not prevent the merge, but there is no later run to make up for it. Say so before starting, and list it in the final report.

## Between the parts

Go on to part 2 only if **all** of this is true. Check it, and do not go by memory:

- The PR is open, and GitHub shows the expected commit. If it is a draft, the user agreed to mark it as ready.
- Every check that part 1 required has passed on the final state. None failed, timed out or could not run, not even if it fails on the target branch too, or if the user agreed to publish anyway. That was permission to publish, not to merge.
- At least one review that counts as a code review succeeded ([references/reviews.md](references/reviews.md)), no code changed after the last review of it, and no finding that must be fixed is open. A single reviewer that was missing or failed does not prevent the merge, but the report names it.
- No Copilot comment is unanswered, and nobody requested changes or waits for an answer.
- `prw writers compare` shows nothing unexpected, and no question is open.

If the PR is a draft, mark it as ready only now that all of this is true, and read it back. If that fails, do not merge.

**If anything of this is not true, do not merge.** Do not lower a requirement, and do not offer to merge anyway. Leave the PR open, and report its link, everything that is in the way, what would fix it, and how to continue: this skill again after the fix, or `merge-pr <number>` if the user wants to merge regardless. In T3 Code, stop watching the PR. If part 1 stopped before publishing, say that there is no PR yet.

## Part 2: merge

Prepend the prepared PR number to `arguments.merge-pr` and run `prw args --skill merge-pr -- <number> <arguments.merge-pr>`. Follow [references/merge-pr.md](references/merge-pr.md) from selection of the operation through its final report. A quick or full release runs only after this PR's verified merge. Apply these differences to the feature PR:

- In step 1, read the PR, the protection and the settings anew, because this part has other flags and the PR now exists. Do not repeat the check whether the work is still needed, unless the target moved. Take a new `prw writers snapshot`.
- In step 2, ask only what is still open or has changed. Unless publication is deferred or this run came straight here with a prepared release, calculate the version again with `--pr <number>`. Explain any change and follow [the version rules](references/versions.md#the-next-version). A changed number alone needs no question. Resolve new conflicts and never repeat a confirmation already given for the same number.
- In step 4, continue the count of review rounds from part 1.
- In step 5, `headCommit` for the list of changed files is the commit that part 1 published. If part 1 did not run, follow what `merge-pr.md` says about continuing an earlier run.

Fix failures caused by this PR, test again and review the fixes within the remaining limits. For [incomplete merge reviews](references/reviews.md#incomplete-merge-reviews), report the gap and continue once blockers are resolved. If a merge fix remains unreviewed when this part is interrupted, resume the authorized merge with `merge-pr <number>`. Preserve the original merge flags and decisions. Leave the PR open if a blocker remains. After the merge, a problem stops only tags, releases and what follows them.

## Final report

One report for both parts: whether the PR was merged, with its link, and otherwise what prevented it. Then what step 10 of `merge-pr.md` lists, and from step 6 of `prep-pr.md` what was checked and reviewed, what was skipped and why, who wrote the documentation, and open points. Never report a merge that you have not read back from GitHub.

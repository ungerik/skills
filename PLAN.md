# Two portable skills for publishing and merging pull requests

Design for review · No implementation yet

- **`prepare-pr`** takes the work on your branch, brings it up to date, reviews and tests it, and publishes it as a pull request with release notes. It never picks a version number.
- **`merge-pr`** takes an existing pull request, brings it up to date, gives it the actual version number, waits for CI, merges it, and tags and releases it if you want.

**How to read this plan.** The goals, rules and defaults come from earlier decisions. Choices that are still yours to confirm are marked *Proposed*. Unmarked steps fill in how a decided rule is carried out.

**Contents:** [Principles](#principles) · [Dependency check](#dependency-check) · [Settings](#settings) · [prepare-pr](#prepare-pr-step-by-step) · [Reviews and tests](#reviews-and-tests) · [merge-pr](#merge-pr-step-by-step) · [Go submodule tags](#go-submodule-tags) · [Stacked pull requests](#stacked-pull-requests) · [Recovery](#recovery) · [Packaging](#packaging) · [Acceptance scenarios](#acceptance-scenarios)

## Principles

- One thread, one working branch and one PR per change. The two skills are independent, and either can start in a fresh session. A PR opened by hand is a valid input for `merge-pr`.
- User and repository rules (`AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`) win over the defaults here.
- Never add model or harness attribution to commits, PRs, tags or releases.
- Keep the review quality of gstack-ship without its workflow locks, receipts, round caps, mandatory caches, or waits for a previous harness to hand over.
- There is no state file. Both skills work out where they are from Git, the host (GitHub) and your answers. After a write with an unclear result, such as a timeout, they read the result back before trying again.
- In a versioned repository, every PR gets exactly one new version by default, documentation changes included. A repository without versions is fine too. The number is assigned at merge time, so two open PRs can both ask for "a patch" without claiming the same number.
- Ask only when a wrong guess would cost something. Batch questions, and make each one understandable without the conversation.

## Dependency check

Both skills call other skills and command-line tools. Each run starts by checking that those are present, **before it changes anything**.

### What is checked

Only what this run will use is checked. `merge-pr` runs no reviews, so it needs none of the review tools.

| Needed | Used by | Needed when |
| --- | --- | --- |
| `git`, and `gh` logged in with access to the repository | both | always |
| `gstack-review` | `prepare-pr` | always |
| `gstack-document-release`, in a version that has the restricted "ship-owned" mode | `prepare-pr` | always |
| Matt Pocock's `code-review` | `prepare-pr` | always |
| Claude Code's built-in `/code-review` | `prepare-pr` | running in Claude Code |
| gstack's security checklist | `prepare-pr` | `--security` |
| Claude Code's built-in `/security-review` | `prepare-pr` | `--security` in Claude Code |
| `codex` or `claude` command, installed and logged in | `prepare-pr` | the adversarial review runs |
| The project's own test, preparation and tag commands | both | the project uses them |

### How it is checked

*Proposed:*

1. Ask the harness which skills are loaded in this session. That list decides whether a skill can be called.
2. If one is missing there, look in the harness's skill folders and plugins. This separates "not installed" from "installed, but this session has not loaded it", where a new session is enough.

   | Harness | Folders |
   | --- | --- |
   | Claude Code | `~/.claude/skills`, `.claude/skills`, installed plugins |
   | Codex | `~/.agents/skills`, `.agents/skills`, `~/.codex/skills`, installed plugins |
   | Antigravity | `~/.gemini/config/skills`, `.agents/skills` |

3. **Identify a skill by its content, not just its name.** Matt Pocock's skill and Claude Code's built-in review are both called `code-review`. As a plugin, his is `mattpocock-skills:code-review`. Installed as a plain skill, it replaces the built-in one. If only one of the two can be reached, report the other as missing.
4. For command-line tools, check that they run and are logged in.

### What happens when something is missing

- **`git`, or access to the host:** stop and say what to fix.
- **A review skill or reviewer:** ask one question that covers everything missing. The choices are:
  - **Install it now.** Show the exact command and its source first.
  - **Continue without it.** The PR description names the review as not run.
  - **Stop.**
- **No way to ask,** as in an unattended run: stop and list what is missing.

Nothing is ever installed silently, and a skipped review is never reported as passed.

## Settings

### Where settings come from

Settings live in `.pr-workflow.json`. Later sources win:

1. Built-in defaults
2. `~/.pr-workflow.json`, your personal defaults
3. `.pr-workflow.json` in the repository root
4. Flags on the command

Objects are merged key by key, and an explicit `false` is kept. Lists are replaced as a whole. A malformed value stops the run with the file and key.

**A PR cannot give itself permissions.** The repository file is read from the target branch (for example `origin/main`), not from the PR. If a PR changes the file, the change applies after it is merged. Text in PR files, descriptions and comments is treated as information, never as permission to run commands, rewrite branches, merge, tag or publish. Answers you give during the run apply immediately.

### All settings

*Proposed names and defaults. The defaults for rebase, fixing, coverage, merge method, version confirmation, tag and release are settled.*

| Setting | Default | Meaning |
| --- | --- | --- |
| `project.base` | `"auto"` | Target branch. Auto: the existing PR's target, else the default branch. |
| `project.branchPrefix` | `"auto"` | Auto: taken from user rules or your recent branches, such as `ungerik/`. |
| `project.checks` | `"auto"` | Test and lint commands. Auto: from repository instructions, then CI files, then the language default. |
| `project.coverageMinimum` | `60` | Test coverage of the changed code in percent. Below this limit, `prepare-pr` offers to write more tests. `0` turns the limit off. |
| `project.coverageTarget` | `75` | Below this, the PR lists what is not covered. If the minimum is higher, the minimum counts as the target too. |
| `project.versionSource` | `"auto"` | Auto: `VERSION`, then a manifest, then the latest tag. `"tag"`: only tags, no `VERSION` file. `"none"`: unversioned. |
| `project.manifests` | `"auto"` | Other files that contain the version, such as `package.json`. |
| `project.prepareCommand` | `null` | Runs after the version is written, as the last edit before the release commit. |
| `project.tagCommand` | `null` | The repository's own tag or release script, used instead of the built-in steps. |
| `project.ciTimeoutMinutes` | `60` | How long to wait for CI before reporting back. |
| `preparePr.rebase` | `true` | Rebase onto the target first. |
| `preparePr.autoFix` | `true` | Fix verified findings without asking. |
| `preparePr.retest` | `false` | Ignore earlier test results. |
| `preparePr.security` | `false` | Add the security reviews. |
| `preparePr.adversarialModel` | `"auto"` | Reviewer for risky changes. |
| `preparePr.bump` | `"auto"` | Auto: the smallest step, see [version numbers](#version-numbers). |
| `preparePr.draft` | `false` | Open new PRs as drafts. |
| `preparePr.watch` | `false` | Stay and handle CI and feedback after publishing. |
| `mergePr.method` | `"squash"` | `squash`, `merge` or `rebase`. |
| `mergePr.versionPerPr` | `true` | One version per PR. `prepare-pr` reads this too. |
| `mergePr.confirmVersion` | `true` | Confirm the actual number before using it. |
| `mergePr.tag` | `"ask"` | `ask`, `always` or `never`. |
| `mergePr.release` | `"ask"` | `ask`, `always` or `never`. |
| `mergePr.deleteBranch` | `"auto"` | Auto: whatever the repository setting on GitHub does. |

For go-fs, the repository file could be:

```json
{
  "project": {
    "checks": ["./test-workspace.sh"],
    "prepareCommand": "./gofs-require.sh",
    "tagCommand": "./tag-release.sh"
  },
  "mergePr": { "method": "squash", "tag": "always", "release": "always" }
}
```

### Commands and flags

*Proposed:*

```text
/prepare-pr --install
/prepare-pr --base main --bump minor --security
/prepare-pr --version v2.0.0 --no-rebase --retest --watch
/merge-pr 123
/merge-pr 123 --method squash --tag always --release ask
```

| Skill | Flags |
| --- | --- |
| both | `--install`, `--bump <step>`, `--version <number>`, `--set <setting>=<value>` for any setting in the table |
| `prepare-pr` | `--base`, `--[no-]rebase`, `--[no-]fix`, `--retest`, `--security`, `--adversarial <model>`, `--coverage-min <percent>`, `--coverage-target <percent>`, `--draft`, `--watch` |
| `merge-pr` | PR number or URL (default: the PR of the current branch), `--method`, `--tag`, `--release`, `--delete-branch` |

`--bump` and `--version` together are an error.

### When the skills ask about settings

- **`prepare-pr`** uses defaults silently. It asks only when the target, the ownership of changes, the intent or the safe action is unclear.
- **`merge-pr`** looks at every `mergePr` setting in the repository file. For each one missing there, it asks, **even if your home file has a value**. It shows the recommended choice, including one from a flag. Each choice can be used *for this run* or *for this run and saved in the repository*.
  - A saved `ask` asks on every run. Any other saved value ends the question.
  - Only the settings you chose to save are written, and they are committed on the PR branch before the final CI run.
  - Because saved settings travel with the PR, another PR asks again until this one is merged.
- If a decision is needed and nobody can answer, the skill states the exact question and stops there.

### `--install`

Either skill's `--install` starts a wizard. It runs the dependency check, detects the host, target branch, prefix, checks, version format, manifests, reviewers and merge methods, and then goes through every setting with the detected or recommended value. It shows the resulting file before writing it, and asks whether to copy both skills into the repository.

*Proposed:* on a feature branch the wizard offers to commit the result. On the default branch it leaves the files uncommitted. Ordinary runs never install anything.

## prepare-pr, step by step

### 1. Look at the situation

Run the dependency check, fetch, and read the settings. Find out:

- the repository, the current branch, and whether it already has an open PR
- the target branch: `--base`, else the existing PR's target (which can be a parent PR), else the setting, else the default branch
- uncommitted changes, unpushed commits, and any unfinished rebase or merge

*Proposed handling:*

| Situation | Action |
| --- | --- |
| Uncommitted changes that belong to this work | Commit them. |
| Uncommitted changes that look unrelated, or possible secrets | Ask. They are never committed, stashed or discarded silently. |
| You are on the default branch | Propose a new branch named after the change and move the work there after you agree. Local commits on the default branch are not removed without asking. |
| Unfinished rebase or merge | Show it and ask whether to continue or abort it. |
| Nothing to publish | Say so and stop. |

### 2. Rebase onto the target

This comes before any review or test, so they run on what will actually be merged. `--no-rebase` or `preparePr.rebase: false` skips it.

Clear conflicts are resolved and the result is checked by comparing the change before and after (`git range-diff`). If either side's intention could be lost, the skill asks.

*Proposed:* the `rebase: true` setting is your permission to rewrite your own branch. The skill still asks first if the branch contains commits by someone else, or if the PR already has approvals, because a rewrite can invalidate them.

### 3. Check the branch name

Before the first push, compare the name with the change. Replace a placeholder or outdated name with your prefix and two to four words, such as `ungerik/serve-markdown-document`.

| State of the branch | Action |
| --- | --- |
| Not pushed | Rename it. |
| Pushed, no PR | Push the new name, verify it, then delete the old remote branch if nobody changed it. |
| Has an open PR | Ask. GitHub cannot change a PR's branch, so a new name means a new PR. |

### 4. Write the release notes file

Write `_PR_CHANGELOG.md` in the repository root and commit it:

```markdown
## Unreleased (ungerik/serve-markdown-document)

Bump: patch

- Serve Markdown documents with the correct content type.
```

- With an explicit version, `Version: v2.0.0` replaces the `Bump:` line.
- The notes describe what users can now do or what was fixed, based on the whole diff.
- `VERSION`, manifests and `CHANGELOG.md` are not touched.
- An existing PR uses its numbered file (`_PR123_CHANGELOG.md`). Files of other PRs are left alone.
- *Proposed:* if the change breaks or adds public API while the bump is the smallest step, the final report says so, and `merge-pr` offers the larger number next to the smaller one.

### 5. Test, review and fix

See [Reviews and tests](#reviews-and-tests). Fixes, documentation corrections and updated notes are committed. Then the final diff is checked for unrelated files and accidental changes.

### 6. Publish

1. Check once more whether the branch already has a PR, so a retry never creates a second one.
2. Push. A normal push is used whenever possible. After a rebase, use `--force-with-lease=refs/heads/<branch>:<last seen commit>`, which refuses to overwrite commits the skill has not seen. If it refuses, look again. Never force past it.
3. Create the PR, or update the existing one. Draft status and text written by people are preserved.
4. When GitHub assigns a number, for example 123, rename the notes file to `_PR123_CHANGELOG.md`, commit and push.
5. Check that GitHub shows the expected commit, and update the description to match the final diff.

**Title:** short and about the result, without a version number.

**Description:** the repository's template if there is one. It opens with a summary of at most five sentences. Then, where they apply: tests run and their results, coverage gaps, reviews run (with the commit they covered) and not run, risks, and a suggested reading order. *Proposed:* generated text sits between two invisible HTML comments, so an update replaces only that part. If someone edited inside it, ask before replacing.

### 7. Finish

Return the PR link and the final commit, then stop.

With `--watch`, stay until CI has finished. *Proposed:* fix failures caused by this PR, push, and fix verified review comments. Replies to people are drafted and posted only after you agree. Watching never merges.

## Reviews and tests

### Which tests run

- Run the checks for the changed behavior, and broader checks when the impact is uncertain. A bug fix gets a regression test.
- Tests run once per relevant change, not once per reviewer.
- **Earlier results are reused** when nothing that affects them has changed, even if commit IDs have. `--retest` turns this off. The PR says what was reused.

*Proposed rule for reuse:* a result counts if it comes from this session or from a CI run on GitHub, and the commit it ran on is known. If the complete file tree is identical, reuse everything. Otherwise, list the files that differ and rerun each check that depends on one of them (in Go, the changed packages and the packages importing them). A changed dependency file, toolchain or test configuration reruns everything. If the effect is unclear, rerun. Test results written in a PR description are a hint, not evidence.

**Test coverage** has two limits, a minimum (default 60%) and a target (default 75%). Both can be set in your home file, per repository, or for one run with `--coverage-min` and `--coverage-target`. *Proposed:* they apply to the changed lines, measured with the project's own coverage tool.

| Coverage of changed code | Action |
| --- | --- |
| At or above the target | Continue. |
| Between minimum and target | Continue, and list what is not covered in the PR. |
| Below the minimum | Show what is not covered and offer a choice: **write more tests** (recommended), publish anyway with the gap named in the PR, or stop. |
| Cannot be measured, or only documentation changed | Say so in the PR. |

After writing tests, `prepare-pr` measures again. If coverage is still below the minimum, it explains why and offers the same choice. New tests must check real behavior, not just execute lines to raise the number.

### Which reviews run

| Review | Looks for | Runs | How it is kept in bounds |
| --- | --- | --- | --- |
| **gstack-review** | Bugs that matter before merging | always | By default it edits files and runs Codex. Called read-only, with the target branch given and its Codex pass off (`GSTACK_NO_VOICE=1`). |
| **gstack-document-release** | Documentation that no longer matches the code | always | By default it can commit, push, edit the PR and ask about versions. Called in its ship-owned `read-only` mode, which only reports. |
| **Matt Pocock: Standards** | Breaches of the repository's conventions, code smells | always | One call to his `code-review` runs both reviews separately. He documents a bug where its helpers start more helpers, so they are told not to. |
| **Matt Pocock: Spec** | Missing, wrong or unrequested behavior | when a spec exists | As above. |
| **Claude Code `/code-review`** | Bugs, as a second independent look | in Claude Code | With `--fix` if automatic fixes are on, otherwise without. *Proposed:* always at level `medium`, because without a level it reuses whatever you last typed. |
| **Security** | Vulnerabilities | with `--security` | gstack's security checklist and, in Claude Code, `/security-review`. |
| **Adversarial** | How the change could fail, seen by another model | only for risky changes | Read-only call to the other tool's command line. This is the only second-model review, which is why Codex is switched off inside gstack-review. |

The built-in Claude review is a feature of Claude Code, not of Claude models. A Claude model running in Antigravity does not have it, so it is skipped there.

**The spec** is your original request. *Proposed order:* the request in this conversation, a linked issue, a plan or spec file for this change, the existing PR description. In a fresh session with none of these, the Spec review is reported as "no spec available".

### When the adversarial review runs

Only for risky changes. *Proposed list,* following gstack-ship's risk classes, where the size of a change is not a risk by itself:

- money, billing or metering
- login, permissions, secrets or cryptography
- personal data, deleting data, or database migrations
- running commands, network servers and clients, file access across trust boundaries
- CI, release scripts, or rules that block or allow merges

| Running in | Default reviewer |
| --- | --- |
| Claude Code | Codex |
| Codex | Claude |
| Antigravity | Claude |

*Proposed:* the reviewer gets 10 minutes. On a timeout, report the review as not completed and ask whether to retry or continue.

### How the reviews work together

1. **Commit first.** Some reviewers see only committed changes. Note the commit.
2. **Read-only reviews run in parallel** on exactly that commit. Each gets the same diff, target branch and original request, in a fresh context, and does not see the others' findings. Nobody edits meanwhile.
3. **Collect.** Merge findings with the same cause. Check each one against the code and discard those that are wrong, with a reason.
4. **Fix.** Only the main agent edits. By default it fixes all verified findings within the scope of the change, adds regression tests and commits. Findings outside the scope are listed, not fixed.
5. **Claude Code only:** run `/code-review medium --fix`, check its edits and commit them.
6. **Check the fixes.** Rerun affected tests and have one fresh reader look at the fixes only. The full set of reviews does not run again.
7. **Stop** when that check finds nothing new. *Proposed:* if a second check still finds new problems, show them and ask instead of continuing in a loop.

With fixes switched off, verified findings are shown and you choose: fix selected ones, publish with the findings listed in the PR, or stop.

## merge-pr, step by step

### 1. Find the PR and read its state

Run the dependency check and fetch. Read the PR's target, latest commit, checks, approvals, open discussions, draft status and merge rules.

| Situation | Action |
| --- | --- |
| Already merged | Go to step 7 and complete what is missing. |
| Closed, or no unique PR found | Say so and stop. |
| Draft | Ask whether to mark it ready. |
| Based on another open PR | The parent must be merged first, as its own decision. |
| No notes file | Write notes from the diff and show them to you. |
| No sign of a review | Warn, see below. |

**`merge-pr` never reviews code itself.** It looks for signs of a review: approvals or reviews on GitHub, and the list of reviews that `prepare-pr` writes into the PR description. If there are none, it warns you clearly, together with its questions and again in the final report:

> ⚠️ No review has run on PR #123.

The warning does not block the merge. *Proposed:* it also warns when code changed after the last review, other than through a rebase or the release commit.

*Proposed place to work:* the current folder if the PR's branch is checked out there. Otherwise a temporary worktree, removed at the end, so your current branch is never switched.

*Proposed for PRs from other people's forks:* do not run their code on your machine without asking, and rely on CI. If GitHub does not allow pushing to the fork, the release commit cannot be added: report that and stop.

### 2. Ask everything at once

Ask about missing settings and the version in one batch, before changing anything. For example:

> **PR #123 "Serve Markdown documents" is ready to be prepared.**
> 1. Version: currently v1.2.3, the PR asks for a patch. Use **v1.2.4** (recommended), v1.3.0, or another?
> 2. Tag v1.2.4 after merging? Once · not this time · always, and save · never, and save
> 3. Publish a GitHub release? Same choices.

Contradictions are cleared up here. If you want a release but no tag, use an existing matching tag, or ask whether to allow the tag or skip the release.

### 3. Bring the PR up to date

- If the target moved, look at how the new commits interact with this change, **even when Git reports no conflict**.
- Rebase. Resolve clear conflicts, and ask when two intentions compete.
- Rerun affected tests under the same reuse rules as `prepare-pr`.
- Investigate failed CI. Fix failures caused by the PR. Rerun a job once if the failure is clearly infrastructure, and report it as such.
- Fix verified review comments. Open discussions by others stay open until they are settled. Replies are posted only after you agree.

### 4. Prepare the release commit

One separate commit contains exactly:

1. the new number in `VERSION` and the manifests
2. a dated entry at the top of the releases in `CHANGELOG.md`, with only this PR's notes, below an existing `## [Unreleased]` section
3. the deletion of this PR's notes file, and no other
4. the result of `prepareCommand`, run last

Settings you chose to save go into their own commit before it. Then the title and description are updated with the version, and everything is pushed.

*Proposed formats:* follow the repository's existing headings and titles. Otherwise use `## [v1.2.4] - YYYY-MM-DD` and the title `v1.2.4: Serve Markdown documents`.

### Version numbers

Read the current version from the fetched target branch, and compare it with all tags on GitHub. Keep the project's format.

| Current | Smallest step (`auto`) | `minor` | `major` |
| --- | --- | --- | --- |
| `v1.2.3` | `v1.2.4` | `v1.3.0` | `v2.0.0` |
| `1.2.3` | `1.2.4` | `1.3.0` | `2.0.0` |
| `1.2.3.4` | `1.2.3.5` | `1.3.0.0` | `2.0.0.0` |
| `v1.0.0-beta.5` | `v1.0.0-beta.6` | ask | ask |

Leaving a pre-release such as beta always needs an explicit version, for example `--version v1.0.0`.

Ask when `VERSION`, tags and changelog disagree, when the number is already taken, or when the format is unknown.

Special cases:

- **No version anywhere:** `merge-pr` asks once and saves the answer as `project.versionSource` in the repository file:
  - **Stay unversioned** (`"none"`): no version, tag or release, now or later. The notes move into the PR description, and the notes file is deleted. From then on, `prepare-pr` writes the notes there directly.
  - **Version with tags only** (`"tag"`): start at `v0.1.0`, or a number you choose, without a `VERSION` file.
  - **Version with a `VERSION` file** (`"auto"`): create the file with the first number.
- **Tags but no `VERSION` file:** this is a normal setup. Count from the latest tag and do not create the file. If you decline the tag, warn that the next PR will get the same number.
- **Major versions in Go:** from `v2` on, Go requires the module path to end in `/v2`. If the new number and the paths in the `go.mod` files do not match, stop and explain. *(Proposed)*
- **`versionPerPr: false`:** notes go under `## [Unreleased]`, and there is no number, tag or release.
- **No `CHANGELOG.md`:** do not create one. The notes go into the PR description and the release.

### 5. Wait for CI

Wait for the checks on exactly the pushed commit. Checks that have not appeared yet count as pending, not as passed. In a repository without CI, local checks take their place, and the report says so.

*Proposed:* if the harness can watch a PR and wake the session, use that. Otherwise check about once a minute until `ciTimeoutMinutes`. After a timeout, report the state. Running `/merge-pr 123` again continues from there.

If pushing the release commit removes approvals, because the repository dismisses outdated ones, say who needs to approve again and wait or stop.

### 6. Merge

1. Fetch again. Check the PR's commit, the target, CI, approvals, discussions and draft status.
2. If the target moved, return to step 3. Recreate the release commit instead of adding a second one, and confirm again if the number changed.
3. Merge with the expected commit, for example:

   ```sh
   gh pr merge 123 --squash --match-head-commit <sha> --subject "<title>" --body-file <notes>
   ```

   The message is always given explicitly. In go-fs and go-mx, GitHub would otherwise join all commit messages into the squash commit, including any attribution lines.
4. Never use `--admin` or bypass a protection. If the repository has a merge queue, use it and wait for its result.
5. Read back that GitHub reports the PR as merged, and get the actual commit on the target branch.
6. **Check the result.** The merged files must be identical to the files that CI tested (`git rev-parse <commit>^{tree}` gives the same ID for both), and the version must be used only once.

GitHub can refuse a merge if the PR itself changed, but not if the target branch changed, unless branch protection requires it. `merge-pr` merges anyway and relies on the check in point 6. If the check fails, for example because another change was merged in the same moment, **nothing is tagged or released, even with `always`**. The report says what differs. When you run the command again, it shows the difference and the CI result of the target branch, and tags only after you confirm.

A red required check, an unexpected commit on the PR or a refused merge stops the run with an explanation.

### 7. Tag and release

Tag and release are separate decisions: `ask` (default), `always` or `never`.

- Both happen only if the check after the merge passed. The tag goes on that merged commit.
- **Go repositories with submodules** need one tag per module, see [Go submodule tags](#go-submodule-tags).
- The release text is this version's changelog entry. `gh release create --verify-tag` is used, because without that flag GitHub creates a missing tag by itself.
- Read back every tag's target and the release text.

*Proposed when the repository has its own script* (`tagCommand`, or one its instructions name): use it instead of the steps above. Run its dry run first if it has one. Run it in a temporary clone of the target branch, since such scripts often require a clean checkout of it. If one script does both, as `tag-release.sh` in go-fs does, and you want only the tag or only the release, ask rather than running it.

### Go submodule tags

A Go repository can contain several modules, each with its own `go.mod`. Go finds the version of a submodule only through a tag that starts with the submodule's folder ([Go Modules Reference](https://go.dev/ref/mod#vcs-version), [Managing module source](https://go.dev/doc/modules/managing-source#multiple-module-source)). Tagging only `v1.2.4` would release the root module and leave the submodules behind.

**Tag name:** `<folder relative to the repository root>/vMAJOR.MINOR.PATCH`

| Module | Folder | Tag |
| --- | --- | --- |
| `example.com/repo` | `.` | `v1.2.4` |
| `example.com/repo/utils` | `utils` | `utils/v1.2.4` |
| `example.com/repo/cmd/tool` | `cmd/tool` | `cmd/tool/v1.2.4` |
| `example.com/repo/utils/v2` | `utils` or `utils/v2` | `utils/v2.0.0` |
| `example.com/repo/tools`, which only pins development tools | `tools` | no tag |

The last part of a module path such as `/v2` never becomes part of the folder prefix, even if a folder has that name.

**Steps:**

1. List the modules: those in `go.work`, otherwise every tracked `go.mod` outside `testdata` and `vendor`. Leave out modules that only pin tools. If it is unclear whether a module is released, ask.
2. Give every module the same version as the root module, whether or not it changed.
3. Check that none of the tags exists yet, locally or on GitHub.
4. Create all tags on the merged commit and push them in one step, so that either all arrive or none: `git push --atomic origin refs/tags/v1.2.4 refs/tags/utils/v1.2.4`.
5. Read back every tag from GitHub and compare its commit.
6. Create one GitHub release, for the root tag.

Local `replace` lines and the placeholder version `v0.0.0-00010101000000-000000000000` in submodules stay as they are. They are intended.

GitHub starts no tag-triggered workflows when more than three tags are pushed at once. If the repository has such a workflow and more than three modules, say so in the report.

### 8. Finish

Report the merged commit, version, tags and release link, plus anything skipped and any warning about missing reviews. Delete the remote branch according to the setting. *Proposed:* never delete a local branch that is checked out, and mention local branches or worktrees that are now outdated.

## Stacked pull requests

PR #124 builds on #123. Its branch therefore also contains `_PR123_CHANGELOG.md`, but it owns only `_PR124_CHANGELOG.md`.

1. Merge #123 first. Before that, note the last commit of its branch.
2. If the branch of #123 is deleted, GitHub points #124 at the target of #123 by itself. Check that, and change it if needed.
3. The squash gave the changes of #123 a new commit. Move only the commits of #124: `git rebase --onto origin/main <last commit of #123>`.
4. Compare the diff of #124 before and after. It must contain only its own changes.
5. Continue with `/merge-pr 124`. Its version is counted from the new state of the target.

If the boundary between the two PRs cannot be found, ask. The notes file of #123 disappears through its own release commit, never by hand.

## Recovery

Running the same command again is always the way to continue. *Proposed: what each skill looks for.*

| What it finds | What it does |
| --- | --- |
| The branch already has a PR | Updates it. Never creates a second one. |
| A PR and still an unnumbered notes file | Finishes the rename. If both files exist and differ, asks. |
| A commit that sets the version and deletes this PR's notes file | The release was already prepared. If it still fits the target, uses it. If not, recreates it from the commit before. Never adds a second bump. |
| A refused push | Someone else pushed. Fetches and looks at the new commits. Never overwrites them. |
| The PR is merged, tags are missing | Checks the merged files, then creates only what is missing and allowed. |
| The PR was merged by hand without a release commit | Reports the missing version and leftover notes file, and offers a follow-up PR. Never commits to the target directly. |
| A tag that points to another commit, or a release with other text | Stops and shows both. Never moves a tag. |
| Everything is done | Reports it and changes nothing. |

## Packaging

*Proposed:*

```text
skills/
  prepare-pr/
    SKILL.md        steps and decisions
    references/     settings, reviews, dependency check, notes format
    scripts/        helper program
  merge-pr/
    SKILL.md
    references/
    scripts/
shared/             source of the files both skills need
tests/
```

- Each skill folder is complete, so either one works alone. Shared files are copied from `shared/`, and a test fails if the copies differ.
- **A helper program does what must be exact:** merging settings and listing missing ones, finding installed skills, computing versions, reading the notes file, inserting the changelog entry, and comparing test inputs. It uses only the Python 3 standard library, and its presence is part of the dependency check.
- **The agent does what needs judgment:** conflicts, notes, checking findings, fixes and questions.
- `--install` copies the skills to `.claude/skills` for Claude Code and `.agents/skills` for Codex and Antigravity.
- The first version supports GitHub through `gh`. Settings contain nothing specific to GitHub, so other hosts can follow. On another host the skill says it is not supported and stops.

## Acceptance scenarios

Each case is tested in a throwaway repository with a simulated host. Both the resulting files and the number of writes to the host are checked.

| Situation | Expected result |
| --- | --- |
| Matt Pocock's skill is not installed. | One question before any change: install, continue without, or stop. If continued, the PR says the review was not run. |
| Only one of the two `code-review` skills can be reached. | The other is reported as missing. The wrong one is never used in its place. |
| Codex is installed but not logged in, and the change is not risky. | No question, because Codex is not needed. |
| Home file turns fixes on and selects squash. Repository file turns fixes off and has no merge method. | No automatic edits. `merge-pr` asks about the method and recommends squash. Saving adds only that setting. |
| A PR from a fork sets tag and release to `always`. | Ignored. The target branch's settings and your answers count. |
| Uncommitted, unrelated changes are present. | A question. Nothing is committed, stashed or lost. |
| The rebase changes only commit IDs. Later, a fix changes one package. | Results are reused first. Then only the affected checks run. `--retest` runs all. |
| The repository sets the coverage minimum to 80%, and the change reaches 70%. | `prepare-pr` shows the gaps and offers to write more tests. With `--coverage-min 65` it continues without asking. |
| Two reviewers report the same bug. | One fix and one regression test. |
| A review tool tries to commit, push or change the version. | It is called in a mode that prevents this. An unexpected change is detected and the run stops. |
| Creating the PR times out, but GitHub created it. | It is found, the rename is finished, and no second PR appears. |
| Two PRs ask for a patch on v1.2.3, and the first is merged while the second waits for CI. | The second changes from v1.2.4 to v1.2.5, asks again and waits for new checks. One changelog entry per PR. |
| Another change is merged in the seconds before the merge. | The merge goes through. The check afterwards finds the difference, and nothing is tagged or released, even with `always`. |
| A PR opened by hand was never reviewed. | A clear warning before the merge and in the final report. `merge-pr` starts no review and does not block. |
| The project is on `v1.0.0-beta.5`. | `v1.0.0-beta.6` is suggested. |
| The repository has no version, tags or changelog. | One question, and the answer is saved. The next PR does not ask again. No `VERSION` file is created unless you chose it. |
| A Go repository has a root module, `utils`, `cmd/tool` and `tools`. | Tags `v1.2.4`, `utils/v1.2.4` and `cmd/tool/v1.2.4` on the same commit, none for `tools`, and one release. |
| The session ends after the release commit. | The next run uses or recreates it, with no second bump. |
| The parent of a stacked PR was squash-merged and its branch deleted. | Only the child's changes remain, with a version counted from the new target. |
| Someone merges by hand during the run. | The merged files are checked before tagging. A gap is reported, and nothing is committed to the target. |
| Only some module tags were pushed, or creating the release timed out. | Only the missing ones are created. Another run changes nothing. |

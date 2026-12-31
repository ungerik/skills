# How to publish, document and merge a GitHub pull request

Start in a clone of the GitHub repository with the [skills installed](../README.md#install).
Use Git, Python 3.9 or later and an authenticated GitHub CLI. Enter the examples
in your agent, one command at a time. In Codex replace `/` at the start with
`$`. If you installed with a [prefix](../README.md#names-with-your-own-prefix),
use your names, such as `/erik-prep-pr`. Substitute your PR number for `123`.

## Publish a draft or update a PR

1. Open the branch containing your change. Check the planned target, commits,
   checks, reviewers and [documentation writers](settings.md#documentation-and-preparation)
   before sending code to any AI provider.

   ```text
   /prep-pr --draft --dry-run
   ```

2. Check which uncommitted files belong to the change. Preparation can commit
   them, rebase or rename the branch, and fix findings. To publish a new draft
   and stay for continuous integration (CI) and feedback, run

   ```text
   /prep-pr --draft --watch
   ```

3. Open the returned PR link. Verify the target, latest commit, draft status
   and any skipped reviews. In a project with release notes, look for the
   numbered notes file. To publish later edits, run `/prep-pr` again on
   the same branch. An existing PR keeps its draft or ready status.

With the default settings, omit `--draft` to open a new PR ready for review.
If you saved `prepPr.draft=true`, use `/prep-pr --set prepPr.draft=false`
to open a ready PR this time.

To decide on fixes yourself, add `--no-fix`. That still allows publication.
Use `--dry-run` for a preview.

## Know what is still running

Use `/prep-pr --dry-run`, `/merge-pr 123 --dry-run` or
`/prep-and-merge-pr --dry-run` to see which push or PR event starts CI, what
can run alongside it and which work must wait.
The skills can estimate a workflow's duration from recent successful runs.
They keep required checks before the push and avoid pushing an intermediate
commit just to start CI.

For example, [the PR checks and a separately authorized trial build](workflows.md#ci-and-trial-builds) can
run together on the release commit. If the checks take 12 minutes and the
trial takes 20, allow roughly 20 minutes for both. A publication that needs
the trial to pass adds its own time. Deployment from the merge commit can
still be pending after the release appears.

When reporting progress, the skills name the blocking check or build step
and link to the run when available. Estimates use the median of at least
three successful first attempts of the same workflow and event. A queued
job, a retry or a run taking longer than usual may have no estimate.
See [how the skills read Actions progress](../shared/references/ci.md).

In T3 Code, `/prep-pr --watch`, `/merge-pr` and the merge part of
`/prep-and-merge-pr` use PR events to resume. For `/prep-pr`, you can also
enable watching with [`prepPr.watch`](settings.md#documentation-and-preparation).
When watching is off, preparation reports the current state and returns.
A separate release or deployment needs its own completion notification.
If none is available, the report tells you which run to check. Repeat
the original command to verify the result and continue.

## Update documentation without committing

1. Open the PR branch and preview the work.

   ```text
   /document-pr 123 --dry-run
   ```

2. To update the release notes and GitHub title and description only, run

   ```text
   /document-pr 123 --level essential
   ```

   Use `--level full` instead to update affected guides, examples and reference
   material too. Before there is a PR, omit the number to work locally.

3. In a terminal, inspect the edits. Open any new files listed by Git separately.

   ```sh
   git status --short
   git diff HEAD
   ```

   Check GitHub separately. The title and description can change immediately,
   but describe only pushed work. When ready, run `/prep-pr` to include
   the local edits and refresh the description.

Writing uses the first available model in
[`documentation.models`](settings.md#documentation-and-preparation) (which
sends the change to its AI provider) and falls back to the current model.
If another branch is checked out, the writer runs in a temporary copy of the
PR's commit, so your working tree stays untouched and file changes come back
as a proposal. Run the skill in the PR's checkout to get those edits locally.

## Merge and tag without publishing a GitHub release

1. Use a versioned project that allows squash merges and assigns a version
   to each PR ([`mergePr.versionPerPr`](settings.md#merging) must be `true` and
   `mergePr.deferRelease` must be `false`).
   Check the PR number, approval state and proposed version in the preview.

   ```text
   /merge-pr 123 --method squash --tag always --release never --dry-run
   ```

   **Stop if the preview shows no proposed version.** With per-PR versions
   disabled, `--tag always` can merge the PR without creating a tag.
   If tagging publishes automatically, resolve that conflict first.
   `--release never` cannot turn off a GitHub workflow.

2. Read the review history. Merging can warn about a missing review and
   proceed. For a full review, run `/prep-pr` on the PR branch first.

3. **The following command authorizes a merge and a tag.** Run it only when
   you want both. Answer the version and repository questions. Choose
   one-run answers to leave the repository defaults alone.

   ```text
   /merge-pr 123 --method squash --tag always --release never
   ```

4. Verify that GitHub shows the PR as merged. Match the tag's commit to
   the merged commit in the report. Check the changed-file list for the
   version, changelog and any fixes. In a Go workspace, expect [one tag per
   released module](../shared/references/go-modules.md).

## Publish and merge in one run

1. Check out the branch with your work and preview the run.

   ```text
   /prep-and-merge-pr --dry-run
   ```

2. **The following command authorizes a merge.** Answer the questions about
   version, tag and release at the start, if your settings leave them open.

   ```text
   /prep-and-merge-pr
   ```

3. Read the report. It says whether the PR was merged. If a check failed, no
   code review succeeded or a finding is open, the PR stays open. Fix what the
   report names and repeat the command.

## Resume an interrupted run

Repeat the original command with the same options. For `/merge-pr`, give the
PR number even if the branch has been deleted. `/prep-and-merge-pr` takes no
PR number: repeat it on the same branch, or switch to `/merge-pr 123`. Check
the opening summary against GitHub before confirming further work.

| What happened | What to check |
| --- | --- |
| Publishing timed out | Look for the existing PR and its number. The retry can finish renaming the notes. If both files differ, compare them before choosing which to keep. |
| A tag already started the build | [Resume the same release](release-notes.md#when-the-tag-starts-a-build). Check the recorded commits and existing downloads. A change to either commit stops the merge. |
| CI timed out before tagging | Check the latest pushed commit. A retry can reuse a valid release commit (if anything changed since, `/prep-and-merge-pr` offers to take the release back before preparing again). If the target moved, expect fresh checks and possibly a new version. |
| GitHub queued the PR | Leave the branch unchanged while the queue runs. |
| The merge succeeded but tagging stopped | Inspect the reported file differences and target CI. Confirm the result before resuming a blocked release. Leave a tag pointing at another commit in place. |

## Troubleshooting

- **A reviewer is missing.** Run `/prep-pr --doctor`. Start a fresh session
  for an installed but unloaded skill. Use `/prep-pr --install` for missing
  tools, and [install missing review skills](review-skills.md) yourself. If no code review succeeds, preparation asks how to proceed.
- **The skills do not appear in Antigravity ACP clients (such as T3 Code).**
  `agy acp` does not load plugins from `~/.gemini/config/plugins/`. Register
  the plugin's `skills/` folder in `~/.gemini/config/skills.json` as shown in
  [Antigravity in ACP clients](../README.md#antigravity-in-acp-clients), then
  start a new session. Run `/prep-pr --doctor` to verify.
- **A Codex review could not read the repository.** Codex reads files through
  commands, so if none of its commands could run, its answer does not count as
  a review. One possible cause is that the calling agent runs inside a sandbox
  of its own, which keeps Codex's sandbox from starting (seen on macOS). Run
  the review again outside that sandbox.
- **The review round limit was reached.** During preparation, choose whether
  to continue reviews, publish with open points listed or stop. During a merge,
  the agent reports unreviewed fixes and proceeds once blockers are resolved.
  To change the limit, use
  `--review-rounds COUNT` or save [`reviews.maxRounds`](settings.md#reviewers).
  Zero removes it.
- **A documentation writer was skipped.** Run `/prep-pr --doctor` to see
  whether a tool is missing, not logged in, out of usage, or blocked by
  repository configuration such as `.agents/hooks.json` or `.gemini/config.json`
  (including in nested repositories). Codex is also skipped if none of its
  commands could run. Change the order or
  set `[]` in [`documentation.models`](settings.md#documentation-and-preparation).
- **A new setting seems ignored.** Run `/prep-pr --config` and check its
  source. Preview a proposed value with [a one-run override](settings.md#precedence-and-scope).
- **A required check is pending.** Wait for that check on the latest commit.
  [Force mode](commands.md#merge-pr) cannot bypass it.
- **The tag is the only version record.** If you decline tagging, choose a
  file to hold the version or merge without a version for this PR.

See the [command reference](commands.md), [release notes lifecycle](release-notes.md)
and [additional recovery cases](../shared/references/recovery.md).

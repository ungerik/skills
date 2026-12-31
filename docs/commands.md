# Pull request commands

Enter these commands in your coding agent. Claude Code, Antigravity and
Grok Build use `/`. In Codex, replace the leading slash with `$`, as in `$prep-pr --help`.
If you installed with a [prefix](../README.md#names-with-your-own-prefix), use
your names, such as `/erik-prep-pr`.

| Command | Which change it uses | What a normal run can change |
| --- | --- | --- |
| [`/prep-pr`](../skills/prep-pr/usage.txt) | Current branch. Takes no PR number. | Rebase, rename, fix, commit and push the branch. Open or update a GitHub PR. Leave merging and version assignment for later. |
| [`/document-pr`](../skills/document-pr/usage.txt) | Given PR, otherwise the branch's PR if one exists. | Leave local documentation and notes uncommitted. Update an existing PR's title and description on GitHub to match the pushed changes. |
| [`/merge-pr`](../skills/merge-pr/usage.txt) | PRs in order, defaulting to the current branch’s only open PR. For release modes see [below](#ordered-merges-and-releases). | Update and push the branch, prepare the release commit, wait for checks, merge and verify the result. Optionally tag, publish a release and delete the remote branch. |
| [`/prep-and-merge-pr`](../skills/prep-and-merge-pr/usage.txt) | Current branch. Takes no PR number. | Everything that `/prep-pr` and `/merge-pr` can change. Merges only if the preparation finished without errors. |

Identify each PR by a positive number such as `123`, `#123`, or a GitHub PR URL
for the repository you have open. A closed, unmerged PR stops the
run. For a merged PR, `merge-pr` checks the result and resumes unfinished work.

By default, merge commands report the [calculated version](release-notes.md#choosing-the-number)
and proceed without asking for routine increments. To confirm them, set
`mergePr.confirmVersion` to `true`.

If a proposed version already appears in the PR changelog, the skills keep that
entry and pick the next free number without asking. For example, a minor bump
from `0.13.0` skips an existing `0.14.0` and proposes `0.15.0`. Preparation
stores the bump in the PR notes. The merge checks again before assigning the
number. An exact version request still has to be free. [Other confirmation
rules](settings.md) still apply.

## Modes and overrides

Choose one mode per call. Without a mode the skill performs the work.

| Mode | Result |
| --- | --- |
| `--help` | Print the bundled usage text (including the skill's version) and stop. Takes precedence over every other argument, even invalid ones. |
| `--skill-version` | Print the skill's version and stop. Takes precedence over every other argument except `--help`. |
| `--doctor` | Report tools, logins, reviewer and [documentation writer](settings.md#documentation-and-preparation) availability, the names and status of these four skills, settings and GitHub access. |
| `--config` | Show effective settings, sources, detected checks and reviewer skills. |
| `--dry-run` | Fetch and inspect the change. Preview writes, checks, reviewers, [documentation writers](settings.md#documentation-and-preparation) and questions. Leave the working tree, check records and GitHub unchanged. Run no project commands, reviewers or documentation writers. |
| `--install` | Start the interactive wizard. Confirm installations, settings and copies before applying them. You [install missing review skills](review-skills.md) yourself. |

During a normal run, `--doctor` or `--dry-run`, each skill checks GitHub for a newer
release of `ship-request`. If it finds one, it shows [how to update](../README.md#install)
once and continues. If the check fails, the skill continues silently.
The installer skips the check. So do runs where `GH_HOST` names a host other
than `github.com`.

`--prefix [name]` works only with `--install`. It copies the skills under names
such as `/erik-prep-pr`. Without a name, it suggests the one already used, else
`ship-request`. See
[names with your own prefix](../README.md#names-with-your-own-prefix).

All four skills accept `--verbose` for more progress detail (off by default)
and `--set path=value` for a [one-run setting](settings.md). `--set`, `--after` and
`--after-release` can repeat. Options with a value accept a space or `=`.
Boolean flags take no value. Giving both forms of a switch, such as `--fix --no-fix`, is an error.

Try these calls independently. Each ends before publication.

```text
/prep-pr --config --set project.coverageMinimum=80
/document-pr --level=essential --dry-run
/merge-pr 123 --dry-run --method squash
```

## prep-pr

| Flag | Built-in default | Effect |
| --- | --- | --- |
| `--stack-on PR` | Off | Create a dependent PR on this open parent. Existing stack membership is detected automatically. Conflicts with `--base`. |
| `--base BRANCH` | Existing PR target, else repository default | Choose the target. An existing PR with a different target requires a decision before rebasing. |
| `--rebase`, `--no-rebase` | On | Rebase before checks and review. Prior approvals or other authors' commits can require confirmation. |
| `--draft` | Off | Open a new PR as a draft. Existing PRs keep their status. |
| `--watch` | Off | Stay for continuous integration (CI) and feedback after publishing. |
| `--parallel [N]` | Auto, up to 4 | Request concurrent read-only reviews. Optionally set a positive limit. One runs serially. |
| `--sequential` | Off | Run one reader at a time. Conflicts with `--parallel`. |
| `--deep` | Off | Add relevant gstack specialists. Works with either schedule. Conflicts with `--quick`. |
| `--quick` | Off | Publish early with required checks, formatting, affected builds, targeted tests, a focused review and essential documentation. The PR lists skipped work. |
| `--coderabbit`, `--no-coderabbit` | Off | Add a review by [CodeRabbit](settings.md#coderabbit-and-greptile). Uses only reviews included in your plan. |
| `--greptile`, `--no-greptile` | Off | Add a review by [Greptile](settings.md#coderabbit-and-greptile). Each completed review can cost credits. |

Quick mode skips the full documentation audit, coverage and additional
reviewers unless requested for this call. Copilot handling still applies.
Scheduling flags alone add no reviewers. Quick mode ignores saved depth and rejects
explicit deep or all reviews. To request just one extra checklist, use
`/prep-pr --quick --set 'reviews.gstackReview.specialists=["performance"]'`.
Named review flags take precedence over `--set` in
either order. See [review settings](settings.md#reviewers).
Run ordinary `/prep-pr` on the same branch to complete the remaining work.

## document-pr

Use `/document-pr --batch` without a PR number to collect pending notes for
a [batch release](#ordered-merges-and-releases). This leaves a draft for review.

`--level full` (default) checks and updates affected documentation as well as
release notes, title and description. `--level essential` limits edits to
the last three and reports obviously outdated documentation. Neither level
commits, pushes, opens a PR or runs reviewers. A final numbered changelog
entry requires the user to give both the version and the date explicitly.
All four skills use the first available model in
[`documentation.models`](settings.md#documentation-and-preparation) to write
these texts (sending the change to its AI provider) and fall back to the
current model.

## prep-pr and merge-pr

These flags work on both skills and on `prep-and-merge-pr`. Preparation
reviews the branch. Merging reviews only substantial code changes made
during the merge run, such as manual conflict resolutions and CI fixes.

| Flag | Built-in default | Effect |
| --- | --- | --- |
| `--bump STEP` | From the change | Choose `major`, `minor`, `patch` or `micro` (fourth component only). Mutually exclusive with `--version`. |
| `--version NUMBER` | Calculated | Request an exact version, such as `v1.4.2`. Preparation records the request in the notes. Merging checks availability and assigns the number. |
| `--fix`, `--no-fix` | On | Allow or withhold automatic fixes for verified findings. With fixes off, checks use their read-only form. Documentation, publishing and merge actions still apply. |
| `--retest` | Off | Ignore recorded check results. |
| `--security` | Off | Enable the configured security reviews. For merge fixes, Claude’s whole-branch review is reported as unavailable. The gstack specialist can review the patch. |
| `--adversarial REVIEWER` | Risky changes only | Request a review looking for failure cases. Choose `auto`, `codex` or `claude`. |
| `--copilot` | Off | Request a GitHub Copilot review. Existing feedback gets handled even without this flag. |
| `--review-rounds COUNT` | 10 | Maximum review rounds per run. The first review counts as one, and so does each review of the fixes. Zero removes the limit. |
| `--review-time MINUTES` | 240 | Whole minutes for review, fixes and rechecks, excluding waits for people or CI. Zero removes the overall limit. |
| `--coverage-min PERCENT` | 60 | Offer more tests below this percentage of changed code. Zero disables the offer. |
| `--coverage-target PERCENT` | 75 | List gaps below this percentage. Both coverage flags take integers from 0 to 100. The effective target is at least the minimum. |
| `--assume-relevant` | Off | Report evidence that the work is obsolete and skip the question about continuing it. |

**Reviewers and [documentation writers](settings.md#documentation-and-preparation)
send code to their AI providers.** Check [review](settings.md#reviewers) and
[documentation](settings.md#documentation-and-preparation) settings before
publishing. All three skills can reply to and resolve Copilot-only threads.
They draft replies for discussions involving other people and ask before posting.

## merge-pr

Calling `/merge-pr` authorizes each requested merge. For example,
`/merge-pr 123 124 --after 120` waits for 120, then merges 123 and 124
in order without asking again. It reports any fixes left unreviewed at
the [review limits](workflows.md#review-and-fix-loop) and checks that
each PR is ready to merge. Each PR has its own review limits, including
work done while waiting for prerequisites.

| Flag | Built-in default | Effect |
| --- | --- | --- |
| `--after PR` | None | Prepare locally while waiting for the named PR to merge. |
| `--after-release PR` | None | Also require verified publication of that change. |
| `--defer-release` | Off | Keep numbered notes for a later release. |
| `--quick-release` | Off | Deploy merged changes for testing once. |
| `--full-release` | Off | Collect all pending notes and publish one reviewed release. |
| `--method METHOD` | `squash` | Choose `squash`, `merge` or `rebase` where allowed. A required queue controls the method. |
| `--tag WHEN` | `ask` | Normally tag the verified merge. [Tagging before merge](release-notes.md#when-the-tag-starts-a-build) requires explicit approval and `--method merge`. Choose `ask`, `always` or `never`. |
| `--release WHEN` | `ask` | Publish a GitHub release. Same choices as tagging. Requires a matching tag. |
| `--delete-branch`, `--no-delete-branch` | GitHub repository policy | Request deletion or retention of the remote PR branch after merge. |
| `--force` | Off | Skip waiting for unfinished optional checks and reviews. Ask about failed checks or failed GitHub reviews. Local reviewer failures follow the [usual review rules](workflows.md#review-and-fix-loop). Required checks, approvals and queues still apply. |

With no required checks, `--force` can skip waiting for all pending CI.
If checks were still running, tagging and release wait for success or your
confirmation, even with `always`. A failed verification of the merged files
stops further publication. An early tag waits for all checks even with `--force`.

## prep-and-merge-pr

Accepts all flags of [prep-pr](#prep-pr) and [merge-pr](#merge-pr), except
`--draft` and `--watch`, which would prevent or delay the merge. It ignores
`prepPr.draft` and `prepPr.watch`, so a new PR always opens as ready for
review. The limits for review rounds and review time cover the whole run.
With `--no-rebase`, it asks at the start whether the merge part may still
rebase if the target moved.

It merges only if all of this is true after the preparation:

- the PR is not a draft, or you agreed at the start to mark it as ready
- every required check passed
- at least one code review succeeded, no code changed after the last review,
  and nothing that must be fixed is open
- nobody requested changes, and no comment or question waits for an answer

Otherwise the PR stays open and the report says what is in the way. Agreeing to
publish in spite of a failed check does not count as agreement to merge. To
merge anyway, run `/merge-pr`. With `--quick`, the skipped work does not prevent
the merge, and no later run makes up for it.

See [how to publish, document and merge](how-to.md) and
[why the version can change](release-notes.md).

## Ordered merges and releases

```text
/merge-pr 124 --after 123 --after 120
/merge-pr 125 --after-release 124
/prep-pr --stack-on 123
/merge-pr 109 111 115 --after 108 --defer-release
/merge-pr 110 106 --quick-release
/document-pr --batch
/merge-pr --full-release
```

Each ordering flag accepts a PR number, a same-repository GitHub PR URL,
or a T3 thread ID or link with a single matching PR. All requirements must
hold even with `--force`. A closed, unmerged dependency stops the run.
Only the PRs you ask to merge are authorized. Use `--dry-run` to preview.

A [speculative rebase](../shared/references/integration.md) builds the
combined changes in detached worktrees. Preparations and dependency links
are local to one clone and shared by its linked worktrees. Repeat the command
to resume. The actual merged target determines the final version and checks.
The remote PR stays independent. A [stack](../shared/references/stacked.md)
instead targets the parent branch for review. Each parent needs its own
merge authorization. Both forms work with `prep-and-merge-pr`.

Use `/merge-pr 109 111 115` to merge in that order under the existing
release policy. External dependencies apply to the first PR. Each later PR
waits for the preceding one. A blocked PR stops the sequence. Separate threads
can also run `/merge-pr 111 --after 109` and `/merge-pr 115 --after 111`.
Both forms use the same local records and detect cycles. Orders survive
interruption. To replace one, explicitly ask the agent to cancel the saved
prerequisites for the affected PR, then give the new order. `--after-release`
requires verified publication, including the requested PR and required
artifacts. A testing deployment alone cannot satisfy it.

Choose at most one release mode.

- `--defer-release` leaves each PR’s numbered notes and version request
  on the target. It skips permanent versions, tags and publication.
  Set `mergePr.deferRelease` to true to make this the repository default.
  With only `versionPerPr: false`, each PR still updates the shared changelog.
- `--quick-release` defers publication and verifies a testing deployment
  of the exact target revision after the last merge. Required checks still
  run. Configure `project.quickDeploy` for a separate testing workflow.
  The `--quick` review option remains independent.
- `--full-release` defers the listed PRs and then prepares one release PR
  for **all** pending numbered notes, including earlier batches. It checks
  exact version requests against the highest requested bump. Normal review,
  CI, tagging and publication rules apply. A supplied `--version` or `--bump` here
  applies to the release PR. For other modes an exact version requires a single PR.

With no PR numbers, `/merge-pr --quick-release` and `/merge-pr --full-release`
operate on already merged changes. They leave the current feature PR alone.
`/merge-pr --defer-release` still merges the current branch’s PR.
`prep-and-merge-pr` always prepares its own PR first and runs a requested
deployment or release only after verifying that merge.

To review consolidated notes separately, run `/document-pr --batch` on a
clean release branch at the fetched target. It replaces the numbered files
in that checkout with one uncommitted `_PR_CHANGELOG.md`. Review and edit
the draft, leaving it unstaged. Run `/merge-pr --full-release` there to
validate and reuse the draft. Without a draft, the full release includes
this collection step automatically.

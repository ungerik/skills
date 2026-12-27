# Pull request commands

Enter these commands in your coding agent. Claude Code, Antigravity and
Grok Build use `/`. In Codex, replace the leading slash with `$`, as in `$prep-pr --help`.
If you installed with a [prefix](../README.md#names-with-your-own-prefix), use
your names, such as `/erik-prep-pr`.

| Command | Which change it uses | What a normal run can change |
| --- | --- | --- |
| [`/prep-pr`](../skills/prep-pr/usage.txt) | Current branch. Takes no PR number. | Rebase, rename, fix, commit and push the branch. Open or update a GitHub PR. Leave merging and version assignment for later. |
| [`/document-pr`](../skills/document-pr/usage.txt) | Given PR, otherwise the branch's PR if one exists. | Leave local documentation and notes uncommitted. Update an existing PR's title and description on GitHub to match the pushed changes. |
| [`/merge-pr`](../skills/merge-pr/usage.txt) | Given PR, otherwise the only open PR of the current branch. | Update and push the branch, prepare the release commit, wait for checks, merge and verify the result. Optionally tag, publish a release and delete the remote branch. |
| [`/prep-and-merge-pr`](../skills/prep-and-merge-pr/usage.txt) | Current branch. Takes no PR number. | Everything that `/prep-pr` and `/merge-pr` can change. Merges only if the preparation finished without errors. |

For a given PR, supply one positive number such as `123`, `#123`, or a GitHub
PR URL for the repository you have open. A closed, unmerged PR stops the
run. For a merged PR, `merge-pr` checks the result and resumes unfinished work.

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
and `--set path=value` for a [one-run setting](settings.md). Only `--set`
can repeat. Options with a value accept a space or `=`. Boolean flags take
no value. Giving both forms of a switch, such as `--fix --no-fix`, is an error.

Try these calls independently. Each ends before publication.

```text
/prep-pr --config --set project.coverageMinimum=80
/document-pr --level=essential --dry-run
/merge-pr 123 --dry-run --method squash
```

## prep-pr

| Flag | Built-in default | Effect |
| --- | --- | --- |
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
| `--review-rounds COUNT` | 10 | Review rounds before asking how to go on. The first review counts as one, and so does each review of the fixes. Zero removes the limit. |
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

| Flag | Built-in default | Effect |
| --- | --- | --- |
| `--method METHOD` | `squash` | Choose `squash`, `merge` or `rebase` where allowed. A required queue controls the method. |
| `--tag WHEN` | `ask` | Normally tag the verified merge. [Tagging before merge](release-notes.md#when-the-tag-starts-a-build) requires explicit approval and `--method merge`. Choose `ask`, `always` or `never`. |
| `--release WHEN` | `ask` | Publish a GitHub release. Same choices as tagging. Requires a matching tag. |
| `--delete-branch`, `--no-delete-branch` | GitHub repository policy | Request deletion or retention of the remote PR branch after merge. |
| `--force` | Off | Skip waiting for unfinished optional checks and reviews. Report failures and ask about them. Required checks, approvals and queues still apply. |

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

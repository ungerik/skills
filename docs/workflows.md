# How the pull request skills work

Pick the task you want to follow. Each skill runs independently. `prep-pr` stops with an open PR, and merging takes a separate request, unless you ask for both with `prep-and-merge-pr`.

| Start here | Follow the work inside the skill |
| --- | --- |
| [prep-pr](#prep-pr) | [Project checks](#project-checks) → [Reviewer selection](#who-reviews-the-change) → [Review and fix loop](#review-and-fix-loop) → [Documentation](#document-pr) → [Copilot feedback](#copilot-feedback) |
| [document-pr](#document-pr) | Inspect the diff, choose a writer, check the draft and update the PR. No code reviewers run. |
| [merge-pr](#merge-pr) | [Project checks](#project-checks) → [Copilot feedback](#copilot-feedback) → [Review of fixes](#review-and-fix-loop) → [Release notes and version](release-notes.md) → [CI and trial builds](#ci-and-trial-builds) → Merge and verification |
| [prep-and-merge-pr](#prep-and-merge-pr) | [prep-pr](#prep-pr) → Condition for merging → [merge-pr](#merge-pr) |

Read each flowchart **down the left side**. Follow a dashed arrow when the condition on the right applies. Arrows running back up the left edge show what repeats. In the merge diagram, solid arrows split into two release orders. Follow the agreed column until the paths rejoin. Open any diagram to zoom in.

## Before the work starts

Each skill ships with its own instructions, shared references and a Python helper called `prw`. The agent runs the workflow. The helper inspects GitHub, plans work and can make local edits. The agent handles GitHub writes.

- **Choose a mode.** `--help` prints usage (with the skill's version) immediately, and `--skill-version` prints the skill's version immediately. Invalid arguments stop the run. [Configuration, diagnostics, preview and installation](commands.md#modes-and-overrides) each exit before the normal workflow. Only the [installation wizard](../shared/references/installation.md) installs anything.
- **Check the project.** Read [settings](settings.md#precedence-and-scope) from the target branch. Warn about proposed changes to those settings. Check the [tools and skills needed for this run](../shared/references/dependencies.md). All of them need Git. Only documentation can continue locally without GitHub access.
- **Protect concurrent work.** Snapshot the checkout and remote commit, compare before edits, commits and pushes, then refresh the snapshot. Unexpected changes pause writes. Check [auto-merge and queue status](../shared/references/situation.md#merging-by-itself) before pushing, waiting or handing back. A merge queue entered by this run stays in place.
- **Recover after interruption.** Repeat the same command. The agent checks what Git and GitHub already recorded before retrying. See [recovery cases](../shared/references/recovery.md) for missing notes, interrupted reviews, refused pushes and partially published releases.

## prep-pr

[![Preparation flow from finding the target through rebase, checks, reviews, documentation and publishing. Report CI on the final commit. Copilot fixes and optional CI monitoring can send changes back for another push.](workflows/prep-pr.svg)](workflows/prep-pr.svg)

**What changes the route?** [Quick mode](commands.md#prep-pr) still checks the entire diff once for serious bugs. Only explicitly requested extra reviewers join that pass. A later normal run finishes the remaining work on the same PR. With `--no-fix`, checks use their read-only form and findings wait for a decision. Documentation and publication can still proceed.

**Inside this flow** · [Checks](#project-checks) · [Who reviews](#who-reviews-the-change) · [Fixes and rechecks](#review-and-fix-loop) · [Writing](#document-pr) · [Copilot](#copilot-feedback) · [Full instructions](../skills/prep-pr/SKILL.md)

## document-pr

[![Documentation flow from local or remote diff to a checked draft. Unavailable writers fall through to the next model. A writer that changes branches or commits stops the run. File edits remain uncommitted.](workflows/document-pr.svg)](workflows/document-pr.svg)

### Where the writing rules run

The other skills include a copy of the [documentation rules](../shared/references/documentation.md). They work even if you have never installed `document-pr`.

| Caller | What the writer does | What the caller does next |
| --- | --- | --- |
| `document-pr` | Drafts documentation, notes and PR text. On another checkout, a temporary copy of the PR commit produces a proposed patch. | Leaves file edits uncommitted. Updates an existing PR to describe only pushed work. A numbered changelog entry requires an explicit version and date. |
| `prep-pr` | The audit reader reports gaps. After fixes, the writer prepares the final docs, notes and PR text. | Stores the requested version step, publishes, then numbers the notes file once GitHub assigns a PR number. |
| `merge-pr` | Writes missing notes when needed. For substantive PR text changes after the final push, the writer uses a temporary copy of that commit. | Assigns the version, moves notes into the changelog where configured and updates factual fields such as the version and commit. |
| `prep-and-merge-pr` | Runs the writer as in `prep-pr` during preparation, and as in `merge-pr` during merging. | Publishes, then prepares the release commit and updates the PR text for the version. |

The current model writes directly if it appears anywhere in [the configured list](settings.md#documentation-and-preparation) or the list is empty. Otherwise the agent tries each writer in order. **Reviewers and writers can send the change to their providers.** Use `--doctor` to see which are available.

## merge-pr

[![Run checks and trials together. Normally merge and verify before tagging. An approved early tag starts the build on the tested PR commit and requires a merge commit. Verify downloads and deployment separately.](workflows/merge-pr.svg)](workflows/merge-pr.svg)

### What can send a merge back or stop it?

| Situation | What happens next |
| --- | --- |
| [Stacked PR](../shared/references/stacked.md) | Merge the parent separately. Check the new target and replay only the child’s changes. If the boundary is unclear, ask. |
| No prior review, or changes since review | Warn and report it. Run `prep-pr` first if you want a complete review. Merging reviews only its own substantial fixes. |
| Version conflict before tagging | Check the target, tags, changelog and merged PR titles. Recalculate an automatic number. An unavailable exact number needs a new choice. [Version rules](../shared/references/versions.md) |
| Target can change immediately before merge | Use the required queue or branch protection where available. Otherwise follow the configured choice or ask whether to proceed and verify. A refused merge stops the run. |
| Optional checks still running with `--force` | Required checks and approvals still apply. Wait for success or confirmation before tagging or releasing, even if configured to do so automatically. |
| The project needs a tag before merge | Get explicit approval and wait for all checks. Tag the tested PR commit, check the build and any required publication, then use a merge commit. Squash, rebase and queues cannot be used for this route. |
| A tag already exists on the PR | [Resume the same version](../shared/references/recovery.md#an-early-tag). Stop if the PR head, target or tag changed. |
| A tag starts a build | Normally tag the verified merge. [Check the files](release-notes.md#when-the-tag-starts-a-build) before attaching them to a manual release or verify the downloads on an automated release. |
| Merged files differ from the tested files | Stop further publication. Preserve any early tag and report what is public. For an untagged PR, show the difference and target CI before asking whether to tag. A manual merge missing its release commit may need a follow-up PR. |
| Project uses a tag script or several Go modules | Check changed scripts before running them in a temporary clone. For [Go modules](../shared/references/go-modules.md), push missing tags together for all released modules, skip tools-only modules and publish one root release. |

**Inside this flow** · [Checks](#project-checks) · [Feedback](#copilot-feedback) · [Patch review](#review-and-fix-loop) · [Release notes](release-notes.md) · [Full instructions](../skills/merge-pr/SKILL.md)

## prep-and-merge-pr

This runs [prep-pr](#prep-pr) and then [merge-pr](#merge-pr) on the current branch. At the start, it confirms the version and asks about tag and release unless the repository's settings file decides them.

| After the preparation | What happens next |
| --- | --- |
| Every required check passed, at least one code review succeeded with no unreviewed code after it, nobody requested changes, and nothing that must be fixed or answered is open | Add the release commit, wait for its CI, merge and verify. |
| Anything else, even if you agreed to publish anyway | Leave the PR open and report what is in the way. Fix it and repeat the command, or run `merge-pr` to merge regardless. |
| CI fails after the release commit | As in `merge-pr`: fix what the PR caused, test again and review the fix. If the [review is incomplete](#review-and-fix-loop), report the gap and continue once blockers are resolved. Stop before the merge if a blocker remains. |

[Conditions and flags](commands.md#prep-and-merge-pr) · [Full instructions](../skills/prep-and-merge-pr/SKILL.md)

## CI and trial builds

[![Example timeline. PR checks take 12 minutes and an authorized trial build takes 20 minutes. Running them together takes 20 minutes. The trial needs its own completion notification.](workflows/ci.svg)](workflows/ci.svg)

**How long is left?** The skills use the median duration of at least three recent successful first attempts of the same workflow and event. They report the active step and flag uncertain waits. Only the actual results count toward readiness.

**What wakes the thread?** [T3 Code](../shared/references/t3-code.md) watches the open PR. A separate trial, release or deployment needs its own completion event. If none is available, the report links the pending run and explains how to resume. After merging, check any required deployment against the commit it actually deploys.

[CI timing and release order](../shared/references/ci.md) · [Back to prep-pr](#prep-pr) · [Back to merge-pr](#merge-pr)

## Project checks

[![Plan the push around CI triggers, run independent checks together and reuse valid results. A fix repeats affected tests. Additional tests or profiles trigger a new coverage measurement.](workflows/checks.svg)](workflows/checks.svg)

[Check rules](../shared/references/checks.md) · [Configure commands and dependencies](settings.md#custom-checks) · [Back to prep-pr](#prep-pr) · [Back to merge-pr](#merge-pr)

## Who reviews the change?

[![The left column shows standard reviews by gstack, Matt Pocock’s Standards and Spec readers and the documentation auditor. The right shows risk-based and optional reviews. Claude Code runs separately as a writer by default and joins the read-only queue when its fixes are disabled.](workflows/reviewers.svg)](workflows/reviewers.svg)

### Which tools actually run?

- **Installed skills.** The agent checks the name, contents and origin of gstack’s `review` and Matt Pocock’s `code-review`. It uses only Matt’s Standards and Spec instructions, each in a separate context. The parent starts the workers itself. It never calls `gstack-ship`, `gstack-document-release`, `catch-up` or Matt’s `pr`.
- **Specialists.** The parent gives each reader a verified gstack checklist for security, data migration, API contracts, design, performance, state machines, testing, maintainability or simplification. The cross-cutting reader runs last when selected. See [selection and exclusions](settings.md#reviewers).
- **Claude Code.** Its built-in `code-review` and `security-review` run directly inside Claude Code. Other agents use the `prw review` adapter. [Adversarial review](../shared/references/reviews.md#the-adversarial-review) uses a second agent for risks such as concurrency, data loss, public APIs and release logic.
- **External services.** [CodeRabbit and Greptile](settings.md#coderabbit-and-greptile) use their command-line tools. Both are off by default. Suspicious or oversized files require approval before sending. Partial results can supply findings but cannot count as a completed review. GitHub Copilot has its [own feedback loop](#copilot-feedback).

## Review and fix loop

[![Readers run against pinned commits. The parent refills free slots, waits for all readers to exit, verifies findings and fixes them. Fresh readers check only the changes since the previous review.](workflows/reviews.svg)](workflows/reviews.svg)

**What counts before publishing?** A successful whole-change review by gstack, Standards, Spec, Claude Code, the adversarial reviewer, CodeRabbit or Greptile counts. The focused read in quick mode also counts. Specialists, the audit, security-only reviews, Copilot and patch rechecks cannot establish whole-PR coverage. If no qualifying review succeeds, the agent asks before publishing.

**What repeats?** For fixes, a fresh reader reviews only the new patch. New risks can trigger another adversarial review. Initial security and adversarial requests do not automatically repeat. On a merge patch, `--security` can use the gstack specialist. Claude’s security review compares the whole branch, so the agent reports it as unavailable for that patch.

**When does it stop?** The loop succeeds when a code review or recheck succeeds in the last round, no required fixes remain, checks pass and no code changed after review. The agent asks if a fixed problem returns or a round makes no progress. It keeps successful peer results when another reader fails and reports missing coverage.

**What if reviews reach a limit?** The defaults are 10 [rounds](settings.md#reviewers) or 240 minutes of reviews, fixes and checks, excluding waits for people or CI. You can change or disable either limit. During preparation, the agent asks whether to extend the limit, publish with gaps listed or stop. During a merge, even if the limit expires or a recheck fails, the agent verifies findings already received and reports unreviewed fixes. It stops for unresolved serious findings and continues without another merge prompt once blockers are resolved. Required fixes, CI and approvals still apply.

[Queue and stopping rules](../shared/references/reviews.md) · [Scheduler](../shared/prw_lib/scheduling.py) · [Back to prep-pr](#prep-pr) · [Back to merge-pr](#merge-pr)

## Copilot feedback

[![Check for an existing review before requesting one. Verify each point, push fixes before replying and resolve only answered Copilot-only threads. Discussions involving people stay open.](workflows/feedback.svg)](workflows/feedback.svg)

With requests off, the agent still handles feedback already on the PR. A pending review from someone else does not normally hold up preparation without `--watch`. In [T3 Code](../shared/references/t3-code.md), GitHub events wake the thread. The agent reads the current state again before continuing.

[Copilot rules](../shared/references/copilot.md) · [Back to prep-pr](#prep-pr) · [Back to merge-pr](#merge-pr) · [README](../README.md)

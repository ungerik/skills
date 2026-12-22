# Two portable skills for publishing and merging pull requests

Design for review · No implementation yet

## Settled decisions

**`create-pr` publishes a reviewed change with release notes and a version intent.** It returns the PR URL and final head commit. **`merge-pr` prepares the actual release against the latest base and merges an existing PR.** Either skill can start in a fresh session. A PR opened by hand is a valid input.

Keep one thread, one working branch and one PR per change. Respect user and repository rules. Never add model or harness attribution. Keep gstack-ship’s review quality without workflow locks, receipts, review-round caps, mandatory caches or waits for a previous harness to return. Recover from Git, live host state, available evidence and the user's decisions. After an uncertain write, read back the result before retrying.

Every PR gets one new version by default, including documentation changes. The split between the skills lets two branches request a patch without both claiming the same number.

### Configuration and trust

Look for `.pr-workflow.json` at the repository root, then in the user's home directory. Recursively merge objects with precedence **explicit invocation > repository > home > built-ins**. Preserve explicit `false`. Keep settings independent of the hosting service. Resolve permissions separately. A PR cannot authorize itself to run privileged commands, rewrite a branch, merge, tag or publish through its files, comments or description. Use trusted base settings and explicitly approved local choices.

Either skill's `--install` starts an interactive wizard. Detect the host, base, branch prefix, project checks, version format, manifests, available reviewers and supported merge methods. Offer every setting with its detected value or recommended default, show the proposed changes and ask whether to install both skills into the repository. Ordinary runs never install anything.

- **Creating** uses defaults silently. Ask when the target, ownership, intent or safe action is genuinely unclear.
- **Merging** checks presence of every `mergePr` leaf in the trusted repository file *before* applying fallbacks. For each missing key, ask even if home supplies a value. Show the effective recommendation, including explicit flags, and offer every choice for this run alone or for this run plus saving it to the repository. Batch related questions. A stored `ask` prompts each run. A saved concrete choice skips that setup question. Confirming a particular version is a separate decision.
- Save only selected keys, preserving unrelated settings. Commit changes on the PR branch before final CI. Never copy the entire merged configuration into the repository. If a decision is needed and interaction is unavailable, report the exact question and pause.

### Publishing with create-pr

1. **Discover safely, then rebase first.** Fetch refs and identify the source repository and branch, open PR, actual target and remote head. Prefer the existing PR's base, including a stack parent. Check for local work and unfinished Git operations. Protect unrelated edits. Unless disabled, rebase onto the fetched target before reviews, version planning or testing. Resolve clear conflicts and verify the result. Ask when either side's intent could be lost.
2. **Check the name against the diff.** Before first push, replace placeholders or stale names with two to four kebab-case words under the user's prefix, such as `ungerik/serve-markdown-document`. For an already pushed branch without a PR, verify the new remote ref before deleting the unchanged old one. Ask before replacing an open PR whose head cannot be renamed. Use an ordinary push whenever possible. Only after an authorized rebase use `--force-with-lease=refs/heads/<branch>:<observed-sha>`. A failed lease requires fresh inspection.
3. **Record this PR's intent.** Commit root `_PR_CHANGELOG.md` with a branch-specific Unreleased heading, requested bump or explicit version, and user-facing notes. For an existing PR use its numbered file directly. Leave inherited and sibling files alone. Do not bump VERSION, manifests or the shared changelog.
4. **Verify and review** using the policy below. Commit the verified fixes, documentation and updated notes. Inspect the final diff for unrelated files and accidental changes.
5. **Publish once.** Recheck the host by source repository and branch before creating. Update an existing PR in place, preserving draft status and human edits. As soon as a new PR gets number 123, rename its file to `_PR123_CHANGELOG.md`, commit and push. Verify the host head and update the description for the final diff. Return immediately after publication unless `--watch` requests CI and feedback monitoring. Watching never authorizes a merge.

Use the repository template and a concise, outcome-focused title. Open the body with a summary of at most five sentences. Include relevant test evidence, coverage gaps, risks and useful reading order. Omit irrelevant sections. Refresh generated text without overwriting human changes. Ask before replacing ambiguous text.

### Verification and independent review

Reuse earlier passing evidence when the relevant source, dependencies, configuration, environment and check inputs are unchanged, even after a SHA change. Explain what was reused. Run targeted checks for changed behavior and add regression tests for fixes. Run broader checks when impact is uncertain. `--retest` requests fresh checks. Run the suite once per relevant input change, never once per reviewer. Coverage minimum is 60%, target 75%. Report missing measurement and uncovered behavior explicitly.

| Review | When and how |
| --- | --- |
| gstack-review | Required code review on the stable diff. |
| gstack-document-release | Required documentation audit. Limit its scope to documentation accuracy and proposed edits. No independent versioning, commits, pushes or publishing. |
| Matt Pocock Standards | Separate review against repository conventions and maintainability expectations. |
| Matt Pocock Spec | Separate review against the request, behavior and acceptance criteria. |
| Native Claude review | Claude models only. Run `/code-review --fix` with automatic fixes enabled, otherwise `/code-review`. Skip on other models. |
| Security | With `--security`, run the gstack security specialist and, only on Claude, native security review. |
| Adversarial | Use gstack-ship risk criteria, including sensitive data, permissions, migrations and broad behavioral changes. Default reviewer for Claude is Codex, for Codex is Claude and for Antigravity is Claude. Allow a model override. |

Give independent read-only reviewers the same stable diff and original request. Keep one writer. Serialize Claude's fixing command after read-only passes and inspect its edits. Group findings by root cause, verify against current code and automatically fix all verified in-scope issues by default. With fixes disabled, present findings for decision. Retest affected behavior and revisit only changed risks. Stop repeating checks when no new evidence appears. Surface unresolved issues or unavailable required reviewers for a decision. Never claim an omitted review passed.

### Releasing with merge-pr

1. **Find the PR and fetch both sides.** Read current state, target, head, checks, approvals, discussions and merge restrictions. Confirm the intended PR if ambiguous. If already merged, go straight to reconciliation. For a manually opened PR without notes, derive proposed notes and intent from its diff and ask about uncertainty.
2. **Bring the change up to date.** Merge stack parents first under separate authorization. When the base advances, inspect interactions even if Git reports no conflict. Rebase, resolve clear conflicts, ask about competing intent and reverify affected behavior. Investigate CI failures and review feedback, fix verified in-scope issues, and distinguish flaky infrastructure from regressions. Respect required approvals and unresolved discussions.
3. **Resolve settings and version.** Ask the repository questions above. Read the latest base VERSION, release history and relevant tags. Detect `v1.2.3`, `1.2.3` or `1.2.3.4`, preserving the project's format. Compare numeric components. Show the current version, intended bump, candidate and applicable tags. Confirm the actual number by default. Ask about conflicting sources, an occupied explicit version or an unknown scheme.
4. **Prepare one dedicated release commit.** Update VERSION and matching project manifests, insert a dated CHANGELOG.md entry using only this PR's notes and remove its temporary file. Preserve unrelated entries. Refresh the title and body with the confirmed version and evidence. Push all changes, including any selected settings, before relying on final checks.
5. **Merge the verified head.** Re-fetch head and base, verify final CI, approvals, discussions, draft status and host protections. Require the reviewed head SHA in the merge request. Use host protections or a merge queue to enforce base freshness. If the base moves, reassess interactions and regenerate preparation from the new base. Reconfirm a changed number and verify the new head again. Stop on an unexpected head, red required checks or an unguarded race. Never bypass protections. Default to squash. Verify the host reports merged and obtain the actual merged SHA on the target.
6. **Tag and release independently.** Each policy accepts `ask` (default), `always` or `never`. Resolve contradictions before merging. Tag the verified merged commit. For Go, use `vMAJOR.MINOR.PATCH` and tag all released modules in lockstep, for example `v1.2.4` and `utils/v1.2.4`. Exclude tools-only modules. Preserve local replaces and placeholder requirements. Publish the release from this version's changelog entry. Verify remote tag targets and release contents. Return the merged SHA, version, tag results and release URL when applicable.

**Stack example.** PR #124 targets #123 and inherits `_PR123_CHANGELOG.md`. It owns only `_PR124_CHANGELOG.md`. Record the parent tip before squash. After #123 merges, verify the new target and retarget #124 if needed. Replay only child commits onto the updated base using the old parent boundary. Check the resulting child diff against the original. If the boundary cannot be established, ask. Never replay the parent's release or delete its notes by hand.

## Proposed details for review

The command spelling, settings schema, fallback conventions and recovery mechanics below are proposals. The behaviors above are settled.

### Example invocations

```text
/create-pr --install
/create-pr --base main --bump minor --security
/create-pr --version v2.0.0 --no-rebase --retest --watch
/merge-pr 123
/merge-pr 123 --method squash --tag always --release ask
```

Omit the PR number to use the unique PR for the current branch. Accept a URL for an explicit target. Make every setting overridable by invocation. Reject conflicting bump and explicit version requests. Package each skill with its own instructions and portable helpers so either works alone. Map host operations to available APIs or CLIs and report missing capabilities precisely.

### Suggested built-ins

```json
{
  "project": {
    "base": "auto",
    "branchPrefix": "auto",
    "checks": "auto",
    "coverageMinimum": 60,
    "coverageTarget": 75,
    "versionFormat": "auto",
    "manifests": "auto"
  },
  "createPr": {
    "rebase": true,
    "autoFix": true,
    "retest": false,
    "security": false,
    "adversarialModel": "auto",
    "bump": "patch",
    "watch": false
  },
  "mergePr": {
    "method": "squash",
    "versionPerPr": true,
    "confirmVersion": true,
    "tag": "ask",
    "release": "ask"
  }
}
```

Replace arrays as a unit. Flag malformed values with the file and key. For a missing method, offer squash, merge commit or rebase where supported, each once or saved. For tagging, offer tag once, skip once, always tag and save, or never tag and save. Offer equivalent release choices. If releases require a tag and tagging is disabled, use an existing matching tag or ask whether to authorize tagging or skip publication. Never let a release API silently create a forbidden tag.

Proposed temporary file for a patch release:

```markdown
## Unreleased (ungerik/serve-markdown-document)

Bump: patch

- Serve Markdown documents with the correct content type.
```

Use `Version: v2.0.0` instead of the bump for an explicit request. Increment the last component by default for four-part versions. Follow existing changelog conventions, falling back to `## [v1.2.4] - YYYY-MM-DD`. If versioning is explicitly disabled, agree on the notes destination and any release implications before removing the file.

### Recovery and acceptance scenarios

Exercise these cases in disposable repositories with controllable host responses. Check both the resulting tree and the number of remote writes.

| Situation | Expected result |
| --- | --- |
| Home enables auto-fix and selects squash. Repository disables auto-fix and omits method. | No automatic edits. Ask about method with squash recommended. Saving method adds only that key. Stored `ask` prompts next time. |
| A fork sets tag and release to always. | Ignore the attempted permission change. Use trusted policy and user decisions. |
| Rebase changes only commit IDs. A later fix changes one package. | Reuse valid evidence first, then rerun affected checks. Forced retesting bypasses reuse. |
| Two reviewers report the same bug. | One verified fix and one regression test. A missing required review remains visible. |
| Publication times out after the host creates a draft. | Rediscover the draft, finish the rename and push once. Preserve human edits. If both note files exist and disagree, ask. |
| Two docs PRs request patch from v1.2.3. The first lands during the second's CI. | The second replaces its v1.2.4 preparation with v1.2.5, confirms again and waits for fresh checks. Only one entry per PR survives. |
| A session ends after the release commit or a lease fails. | Inspect commit history, deleted notes, base and remote head. Reuse matching preparation or reconstruct from its parent. Never bump the prepared version again or overwrite a collaborator's push. |
| A parent was squash-merged and its branch deleted. | Recover the old tip from host history or Git. Verify only child changes remain and compute the child version from the new base. |
| A maintainer merged manually during the run. | Verify the actual merged tree before tagging. If preparation is missing, report the gap and ask about a follow-up change. Never silently commit to main. |
| Only some module tags were pushed, or release creation timed out. | Compare remote targets and release by tag. Create only missing authorized artifacts. Stop on a mismatched target or conflicting release. A completed retry makes no writes. |

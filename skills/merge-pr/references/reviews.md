# Reviews

## The reviewers

| Reviewer | When | How to call it |
| --- | --- | --- |
| **gstack's review** (`reviews.gstackReview`) | normally | In a new subagent, call the skill named by `prw dependencies` read-only: "Report only. Do not edit, commit or push. Compare with `<target>`." Set `GSTACK_NO_VOICE=1` (its second-model pass is our adversarial review) and `GSTACK_SESSION_KIND=spawned` (no questions) for its commands. Level `deep` adds `--deep`, each of `specialists` adds `--<specialist>`. |
| **Standards** and **Spec** (`reviews.standards`, `reviews.spec`) | normally; Spec only if a spec exists | In a new subagent, call Matt Pocock's skill once for both, with the target branch as the fixed point and the spec. If only one is enabled, ask for only that one. Add: "Do not call this skill again and do not start further agents beyond the two reviewers." |
| **Claude Code `/code-review`** (`reviews.claudeCodeReview`) | normally, from every harness | See below. |
| **Security** (`reviews.security`) | with `--security` | gstack's review with `--security`, and Claude Code's `/security-review`. |
| **Adversarial** (`reviews.adversarial`) | `"risk"`: if the change touches a risk below. `"always"`, `"never"` | See below. |

**The spec** is the user's original request. Use the first that exists: the request in this conversation, a linked issue, a plan or spec file for this change, the existing PR description. Without any, report the Spec review as "no spec available".

`model` and `effort` of a reviewer: pass them if the harness can start a subagent with them. If a value is not supported, report it and use the default. Stop waiting for a reviewer after its `timeoutMinutes`.

### Claude Code

**Inside Claude Code,** call the loaded skill `code-review`, without a plugin prefix, with `<level> --fix <target>...HEAD`. For security, call `security-review`, and name the target if it is not the default branch. Leave out `--fix` if `claudeCodeReviewFixes` is false.

**From another harness:**

```sh
prw review code-review --base <target> [--read-only] -- <flags of the call>
prw review security-review --base <target> -- <flags of the call>
```

Run it in the background if the harness limits the time of a command. The program always gives level and range, removes login, address and proxy of the calling harness, checks that it is the official review, and compares the files before and after. It sends the code to the provider configured in Claude Code. Never pass it a token or key.

- Never choose the level `max` or the cloud review `ultra` yourself. `max` only if the setting says so, `ultra` never.
- `/security-review` always compares with `origin/HEAD`. If the PR has another target, check that its report covers the right files.
- `ran` is false: the review did not happen, for the shown `reason`. This is not "no findings".
- `problem` is set: do not use the result. Show the change and ask.
- `ignoredConfiguration` is not empty: the repository has a `.claude` or `.codex` folder or a `.mcp.json`, which can start programs on this machine, also scripts that the PR changes. The reviewer therefore ran without the repository's settings, skills and MCP servers. If the PR itself changes these files, name them to the user. They deserve a look of their own.
- `deniedTools` is normal: the review may not run project commands. The checks do that afterwards.

### The adversarial review

It runs if the change touches one of these. The size of a change alone is not a risk.

- money, billing or metering
- login, permissions, secrets or cryptography
- personal data, deleting data, or database migrations
- running commands, network servers and clients, or file access across trust boundaries
- concurrency: locks, parallel work, shared state, timing
- public APIs and backward compatibility
- file formats, protocols and serialization
- state machines and multi-step workflows
- deleting, moving or overwriting files
- communication between processes
- CI, versioning, release scripts, or rules that block or allow merges

```sh
prw review adversarial --harness <harness> --base <target> --request <file with the original request> \
  --risk "login: auth/session.go" --risk "…" -- <flags of the call>
```

From Claude Code, Codex reviews. From Codex and Antigravity, Claude does. The program reads the setting `reviewer` and the flag `--adversarial`. `usable`, `problem` and `ignoredConfiguration` mean the same as above.

**When merging**, keep `--base` on the real PR target for settings. Pass `--skill merge-pr --patch <temporary file>` to the adversarial reviewer. Give each other reviewer the same isolated changes. Capture fixes with `git diff <before-fix>` including staged and unstaged changes, plus new files. For manual conflict resolutions, save the resolved hunks with their original sides during the rebase and check them against the final diff. Exclude unrelated PR changes. If a reviewer cannot limit itself to that scope, report it as unavailable for this pass. Never substitute the entire PR.

## Independent contexts

Every reviewer starts with a fresh context. Give it the exact commit, the target branch, the original request and the repository's instructions. Do not give it the conversation, your reasoning, or findings of other reviewers.

Reviewers never commit, push, comment on GitHub or change versions. For a subagent, take `prw writers snapshot` before and `prw writers compare` after each read-only review. If something changed, do not use the result, show the change and ask.

## The review and fix loop

1. **Commit** the current state and run the fast checks. All reviewers look at this commit.
2. **Review in parallel** with all read-only reviewers. The documentation audit ([documentation.md](documentation.md), stage `audit`) runs along. Nobody edits meanwhile.
3. **Collect.** Merge findings with the same cause. Check each against the code: can it really happen? Discard wrong ones with a reason.
4. **Fix.** One writer fixes all verified findings within the scope of the change and adds regression tests. List findings outside the scope, do not fix them. Findings about documentation wait for the stage `prepare`, because `documentation.models` decides who writes ([documentation.md](documentation.md)).
5. **Claude Code's `/code-review --fix`** runs next, alone, because it edits. Check each of its edits like a finding: keep, correct or undo. Commit. With fixes turned off, it runs without `--fix` in step 2 with the others.
6. **Check** with the affected tests.
7. **Review the fixes.** One fresh reviewer looks at everything that changed since the last reviewed commit, including its effect on the rest. If the fixes touch a new risk, the adversarial review looks at them too. The complete set of reviewers does not run again.
8. **Repeat from step 3** if there are new verified findings.
9. **Converged** when the last review found nothing that must be fixed, all affected checks pass, and no edit followed.

There is **no maximum number of rounds, and the number of findings does not matter**. New real findings are progress, even if a round finds as many as the one before, or more. Keep a short list of all findings with their state, so that you notice returning ones. Ask instead of continuing only when:

- a fixed finding comes back, or a fix undoes an earlier one
- a round ends without any fix, dismissal or new evidence, although findings are still open
- reviewers contradict each other, or the intention is unclear
- the time limit is reached

### Time limit

`reviews.timeLimitMinutes` limits the elapsed time of reviewing, fixing and checking. `0` means no limit. Note the start time (`date +%s`). Reviewers running in parallel count once. Waiting for the user or for CI does not count.

When the time is up: start no new reviewer, finish or undo the edit in progress, run the fast checks, commit, and write down open findings and reviews that did not finish. Then ask: continue for the same time again, publish with the open points listed, or stop. A later run gets a new time limit.

### When a reviewer fails

A review that **found problems** worked: handle them. A review that **did not work** (not installed, not logged in, crashed, no usable answer, timed out) says nothing about the code. Try once more if the cause looks temporary. Then continue with the others, and name the review, the reason and the fix in the report and the PR description.

### No review at all

gstack's review, Standards, Spec, Claude Code's `/code-review` and the adversarial review count as code reviews. The security reviews, the documentation audit and Copilot do not. In quick mode, the agent's own focused review counts.

If not a single code review has succeeded, no matter whether the reviewers were missing, failed, timed out or were turned off in the settings, `prepare-pr` stops before publishing and asks:

- **Let me do a focused review** of the complete diff myself (recommended if the others cannot be repaired quickly).
- **Repair and try again,** with the command for it, such as `--install` or a login.
- **Publish without a review.** The PR says so at the top.
- **Stop.**

Never continue silently without a review.

### Without automatic fixes

`fixesAllowed` is false with `--no-fix` or `reviews.autoFix: false`. It wins over everything else: the `--fix` of `/code-review`, the documentation audit and quick mode. Reviewers and the audit only report, and checks run with `--check-only`. Show the verified findings and let the user choose: fix selected ones, publish with the findings listed in the PR, or stop.

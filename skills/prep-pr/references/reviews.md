# Reviews

## Run the queue

The parent in this thread runs one queue across all providers. Use the harness's native isolated workers, subject to the user's permissions. The helper selects jobs and calculates free slots. Only the parent starts workers. No additional thread, lock or receipt.

1. Commit and finish checks first. Take one `prw writers snapshot` for the whole round. Choose the first available spec from the original request, linked issue, plan or existing PR description. Use `--no-spec` if none exists. Read the diff and relevant sources for [risks](#the-adversarial-review) and [specialist domains](#specialist-domains).
2. Call the helper below. Pass `--risk` for any risk, repeat `--domain NAME` for every relevant domain, and add `--consequential` for consequential changes across domains. Use `--recheck` only for fixes. With `--skill merge-pr` the scope is always limited to its own changes. Both need the [number of the round](#round-limit).
3. Start all jobs in `start` together. On each exit, immediately call again with the same selection arguments, the original `--candidate`, updated time and **every** running and finished job. Start the new `start` list without waiting for a batch. Keep results and worker handles in memory. A job absent from the status arguments is pending. Never duplicate a live or successful job.
4. Keep timed-out workers in `--running` until cancellation and exit of all their children are confirmed. If termination is uncertain, stop and report before any write, retry or cleanup. On interruption, drift, attempted writes or budget expiry stop dispatch and drain or cancel every worker. If the candidate changed, discard affected results, show the change and ask.
5. Before each refill and after the last exit check for unexpected changes. Use `prw writers compare --since <snapshot>` before allowing writes. Verify all handles are closed, `readersStopped` is true and the candidate still matches. Never overlap readers with fixes, mutable tests, generation, documentation writes, Git writes, metadata updates or Copilot requests and replies.

```sh
prw schedule --skill <skill> --harness <harness> --base <target> --capacity <total slots> \
  [--provider-limit claude=2] [--risk] [--domain security] [--elapsed <seconds>] [--recheck] [--round <number>] -- <flags of the call>
# Example refill after Standards finishes while gstack is still reading
prw schedule --skill prep-pr --harness codex --base main --capacity 2 \
  --candidate <baseSHA...headSHA> --running gstackReview --done standards --elapsed 43 -- <same flags>
```

- **Capacity.** Give the total safe slots, including running jobs. Use one if concurrency or independent contexts are unavailable. In a dry run omit unknown capacity and label it unknown. Preview only, without taking a snapshot or dispatching anything. Lower capacity under pressure. Repeat `--provider-limit NAME=N` for provider quotas, including zero during a rate limit. If no work fits and nobody is running, explain the constraint and wait for capacity or mark unavailable jobs failed.
- **Nested work.** Disable sub-dispatch and recursion. Otherwise reserve the full known concurrent count with `--workers JOB=N`, including the parent worker. Split jobs that cannot fit. Use `--opaque JOB` for unobservable internal workers. These run alone and the limit covers only visible workers. Claude's built-in reviews default to opaque. Override with a worker count only when enforceable. Never launch known unbounded dispatchers.
- **Results.** Repeat `--done JOB` for usable results and `--failed JOB` for failed or unavailable jobs, including each key from `prw dependencies` → `missing` on every call. Quote names containing spaces. The scheduler ignores dependencies outside this round and omits unavailable writers. Handle `missing` checklists as incomplete coverage and follow `action` (ask or stop) if present. If the user chooses to continue after a question, acknowledge the missing jobs with `--failed`. A queued job is never proof a review ran. Only a successful code review counts, including the later Claude writer if successful.
- **Brief.** Give each reader a fresh context even in sequence. Include only the pinned commit range from `candidate`, source paths, spec and its source, repository instructions, scope and task. Enforce read-only permissions or use isolated snapshots of that commit. If unsafe even alone, report unavailable. Prohibit edits, Git writes, GitHub actions and further delegation. Keep the conversation, rationale and peer results private. Ask for file, line, trigger, consequence and evidence.
- **Progress.** With `--verbose` explain selection, caps, starts, waits, completions, retries and fallback reasons. Report fallback from explicit parallel execution even without verbose mode. Optionally summarize per-reviewer calls, durations, completed reviews, confirmed unique defects, false positives and available cost locally. Keep only in-memory totals, never prompts or secrets. Never use statistics to gate work or suppress a reviewer.

## Job instructions

Pass the configured model and effort if supported. Otherwise explain the fallback. Timeout starts at dispatch and is the smaller of `timeoutSeconds` and `remainingSeconds`, ignoring nulls. Pass the original `--candidate` and remaining whole seconds with `--remaining` to each `prw review` reader. Omit the latter for unlimited time.

| Job | Task |
| --- | --- |
| `gstackReview` | Use the verified gstack core review read-only with `GSTACK_NO_VOICE=1` and `GSTACK_SESSION_KIND=spawned`. Omit Army, depth and specialist flags. |
| `standards`, `spec` | Give separate workers only the relevant instructions of Matt Pocock's verified skill. Check repository conventions or the request respectively. Never invoke its dispatcher or let workers restart the skill. |
| `audit` | [Documentation](documentation.md), stage `audit`, without peer results. |
| `focused` | The current agent reads the whole diff once for serious bugs in quick mode. Count its slot. |
| `recheck` | One fresh reader checks the isolated changes and their wider effects. |
| `code-review`, `security-review`, `adversarial`, `coderabbit`, `greptile` | Use the corresponding adapter below. Always use `--read-only` for the queued code review. |
| Each specialist | Give one worker its verified `checklist` path. Apply only the checklist, ignoring upstream dispatch and size thresholds. |

### Specialist domains

Depth and scheduling are independent. Standard keeps the normal reviewers. Deep adds relevant domains even for tiny changes. All selects every checklist. `specialists` adds named jobs and `excludeSpecialists` removes them. An explicit `--security` takes precedence over exclusion if that component is enabled. Missing assets are reported individually. Never substitute a generic pass.

- `security` for permissions, trust boundaries or sensitive data, even a one-line login change
- `data-migration` for schema, backfills and rollback
- `api-contract` for public interfaces and compatibility
- `design` for UI and accessibility
- `performance` for hot paths, repeated I/O and scaling
- `state-machines` for transitions, retries or invalid states
- `testing` for new behavior or missing regression cases
- `maintainability` for coupling and hard-to-change code
- `simplification` for duplication or unnecessary complexity

The helper schedules `cross-cutting` last for deep, all or consequential multi-domain work. Only this reviewer receives findings from the jobs in `shareResultsFrom`, with sources and coverage gaps, to look for interactions such as rollout order. The parent dispatches checklists on every harness. Gstack's `--army` (alias `--deep`) dispatcher can be absent on Codex and Antigravity.

### Claude Code

**Inside Claude Code,** call the loaded skill `code-review`, without a plugin prefix, with `<level> --fix <target>...HEAD` for the writer or `<level> <candidate>` for a reader. For security, call `security-review`, and name the target if it is not the default branch. Leave out `--fix` if `claudeCodeReviewFixes` is false.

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

From Claude Code, Codex reviews. From Codex, Antigravity and Grok Build, Claude does. The program reads the setting `reviewer` and the flag `--adversarial`. `ran`, `reason`, `usable`, `problem` and `ignoredConfiguration` mean the same as above. `ran` is also false if Codex answered without being able to read the repository.

### CodeRabbit and Greptile

Two review services with their own command line tools. `prw` calls them directly, so none of their skills is needed.

```sh
prw review coderabbit --base <target> --candidate <candidate> -- <flags of the call>
prw review greptile --base <target> --candidate <candidate> -- <flags of the call>
```

The queue only contains them if they are turned on, with `--coderabbit`, `--greptile` or in the settings. Pass on the flags of the call: the program refuses a service that is turned off for this call. They can take 30 minutes. They send the committed changes to CodeRabbit or Greptile, so settle everything in `possibleSecrets` of `prw situation` before. `ran`, `reason`, `usable` and `problem` mean the same as above.

- **Once per run,** in the initial round. CodeRabbit allows only a few reviews per hour, and each Greptile review can cost credits. Rechecks of fixes never contain them. Only the parent starts them: tell every other reader not to, even if the repository's instructions mention them.
- **Never spend more than that.** Do not pass `--use-credits`, do not choose a higher Greptile tier yourself, and do not try a failed Greptile review again without asking, not even once. If no included CodeRabbit review is left, do not wait for one: report `reason` and continue.
- `result` is a list of findings. Check each against the code, as always. `verified: false` means that CodeRabbit itself could not confirm it. Greptile's `summary` can contain further points.
- `incomplete` is set: the findings count, but the service did not look at everything, for example because Greptile held back a file that looks like a secret, or because neither service reads binary files. Name the reason in the report, and pass the job to the queue with `--failed`, because it does not count as a complete code review. Never send such a file with `--include` yourself.
- `reason` says that files look like they contain a secret: nothing was sent. The program searches the whole old and new version of each changed file, but only knows typical file names, common forms of keys, passwords in addresses, and long values with letters and digits after a name like `API_KEY`. So it finds most secrets, not every one, such as a short password or one with spaces, and can also stop at harmless text. A file above 20 MB is not searched and also needs the agreement of the user. Name the files to the user, never the secret, and ask. Only if the user agrees to send them, repeat the call with `--secrets-approved <code>`, as `reason` says. The code only counts for this service and these versions of these files. So ask for each service, and name it in the question.
- `problem` says that the target or head changed: the review ran, and can have cost credits, but does not count. Its findings can still be right, so check them. Do not pay for a second review without asking.
- `changedConfiguration` is not empty: the PR changes CodeRabbit's settings, which were in effect for this review. Name the files to the user.
- CodeRabbit follows the committed `.coderabbit.yaml`, but does not know the rules in `AGENTS.md`. So a finding can contradict them. The repository's rules win.
- Report `credits` and `tier` of a Greptile review.
- If the repository's instructions also ask for a CodeRabbit or Greptile review, this one is it. Do not run a second one.

**When merging or rechecking fixes**, keep `--base` on the real PR target for settings. Pass the current skill and `--patch <temporary file>` to the adversarial reviewer. The scheduler marks Claude's built-in security review unavailable for merge patches because it compares the entire branch. The enabled gstack security specialist can still review the patch. Give each other reviewer the same isolated changes. Capture fixes with `git diff <before-fix>` including staged and unstaged changes, plus new files. For manual conflict resolutions, save the resolved hunks with their original sides during the rebase and check them against the final diff. Exclude unrelated PR changes. If a reviewer cannot limit itself to that scope, report it as unavailable for this pass. Never substitute the entire PR.

## The review and fix loop

1. **Commit** and run fast checks. Inspect, commit and recheck any intended changes before freezing the candidate.
2. **Review** with [the queue](#run-the-queue). Wait for all readers including synthesis to exit.
3. **Verify** each trigger and consequence against the candidate. Group by verified cause, retain all sources, separate advice from defects and record reasons for dismissals. Report gaps.
4. **Fix** confirmed in-scope defects once with one writer, add regression tests and commit. List other findings. Respect [fix settings](#without-automatic-fixes). Documentation findings wait for the [documentation writer](documentation.md).
5. **Claude Code** runs alone with `--fix` only if `claudeFix` was selected, once in the initial round. Use the resulting commit and remaining time. Omit `--candidate` for this writer because a pinned review is always read-only. Inspect each edit, keep, correct or undo it and commit.
6. **Check** affected tests and commit any further intended changes.
7. **Recheck** changed code with the same queue, `--recheck` and the next `--round`, limited to the delta since the last reviewed commit. Pass `--risk` for newly introduced risks. The initial `--adversarial` and `--security` requests do not repeat automatically. If out of rounds or time, follow [After either limit](#after-either-limit). If a recheck [fails](#when-a-reviewer-fails) even after permitted retries, `prep-pr` reports the gap and asks how to proceed. In `merge-pr`, follow [Incomplete merge reviews](#incomplete-merge-reviews).
8. **Repeat from step 3 (verification)** for new findings.
9. **Converged** when a code review or recheck succeeded in the last round, nothing that must be fixed remains open, all affected checks pass, and no edit followed.

**The number of findings does not matter.** New real findings are progress, even if a round finds as many as the one before, or more. Keep a short list of all findings with their state, so that you notice returning ones. Ask instead of continuing only when:

- a fixed finding comes back, or a fix undoes an earlier one
- a round ends without any fix, dismissal or new evidence, although findings are still open
- reviewers contradict each other, or the intention is unclear

### Round limit

`reviews.maxRounds` limits the review rounds of a run. `0` means no limit. The first review is round 1, including Claude Code's pass with `--fix`. Each later review is one more, also after Copilot comments, CI fixes or conflicts that you resolved. In `merge-pr`, the first review of its own changes is round 1. In `prep-and-merge-pr`, its merge part continues the count of the preparation. Refills and retries of failed reviewers belong to the same round.

Pass the number as `--round` on every queue call with `--recheck`, and on every call in `merge-pr`. `remainingRounds` is 0 in the last allowed round and `null` without a limit. Beyond the limit the queue starts nothing. `readersStopped` is then false because nothing was reviewed, not because a reader is still active.

Verify and fix the findings of the last allowed round, run the affected checks and commit. If the loop has [converged](#the-review-and-fix-loop), continue as usual. Otherwise follow [After either limit](#after-either-limit), including for later fixes to CI, conflicts or comments.

### Time limit

`reviews.timeLimitMinutes` limits the elapsed time of reviewing, fixing and checking. `0` means no limit. Note the start time (`date +%s`). Reviewers running in parallel count once. Waiting for the user or for CI does not count.

Pass cumulative counted seconds as `--elapsed` on every queue call, including later rounds. At expiry stop dispatch, cancel and confirm exit of readers, mark unstarted jobs failed, finish or undo the edit in progress, run the fast checks and commit. Then follow [After either limit](#after-either-limit).

### After either limit

Start no more reviewers and do not review the changes yourself instead. Report unreviewed changes, unfinished reviews and open findings to the user. Include them in the PR description when publishing or updating it and in the final report. Both parts of `prep-and-merge-pr` share the limits. Follow the rule for the part currently running.

- **`prep-pr`** asks whether to extend the exhausted limit by the same amount, publish with the gaps listed, or stop. If the user extends the limit, restart only that counter (round 1 or zero elapsed seconds). Ask before pushing to an existing PR. Permission to publish leaves the conditions for entering the merge part unchanged.
- **`merge-pr`** follows [Incomplete merge reviews](#incomplete-merge-reviews).

A new run starts at round 1 with a fresh time limit.

### Incomplete merge reviews

Verify all findings already returned, even if time ran out. If a required fix remains and [fixes are turned off](#without-automatic-fixes), ask which fixes to make before editing. Resolve required fixes and run the affected checks. If a potentially serious finding cannot be verified, stop and explain the blocker. Ask only about decisions needed to resolve it.

Report any review gaps in the PR and final report. Never describe an incomplete review as successful. Unreviewed fixes alone require no further permission to push or merge. Continue the merge workflow for the requested PR. Wait for CI and required approvals as usual.

### When a reviewer fails

A review that **found problems** worked: handle them. A review that **did not work** (not installed, not logged in, crashed, no usable answer, timed out) says nothing about the code. Keep valid peer results. Retry a temporary failure once after confirmed exit if time remains, except for [CodeRabbit and Greptile](#coderabbit-and-greptile), leaving that job pending until the retry. Then continue with the others, and name the review, the reason and the fix in the report and the PR description. If no reviewer of a change made by `merge-pr` succeeds, including its first review, follow [Incomplete merge reviews](#incomplete-merge-reviews), unless `action` in the queue's answer says to ask or stop.

### No review at all

gstack's review, Standards, Spec, Claude Code's `/code-review`, the adversarial review, CodeRabbit and Greptile count as code reviews, the last two only if `incomplete` is empty. Specialists, synthesis, security reviews, the documentation audit and Copilot cannot replace a code review. In quick mode, the agent's own focused review counts.

Keep the initial round's `codeReviewed` result across fixes. A successful whole-PR Claude writer review also qualifies. Patch rechecks, including adversarial checks of new risks, cannot establish or erase whole-PR coverage.

If no whole-PR code review has succeeded, whether reviewers were missing, failed, timed out or were turned off in the settings, `prep-pr` stops before publishing and asks:

- **Let me do a focused review** of the complete diff myself (recommended if the others cannot be repaired quickly).
- **Repair and try again,** with the command for it, such as `--install` or a login.
- **Publish without a review.** The PR says so at the top.
- **Stop.**

Never continue silently without a review.

### Without automatic fixes

`fixesAllowed` is false with `--no-fix` or `reviews.autoFix: false`. It wins over everything else: the `--fix` of `/code-review`, the documentation audit and quick mode. Reviewers and the audit only report, and checks run with `--check-only`. Show the verified findings and let the user choose: fix selected ones, publish with the findings listed in the PR, or stop.

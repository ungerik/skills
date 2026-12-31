# Prepare while waiting

Report any `cacheWarning` and rerun checks without reusable results. The returned worktree or ref change remains valid. An ordering constraint never authorizes merging another PR or changing a PR's base. Even with `--force`, wait for every prerequisite. An already published tag, pending publication, queued PR or auto-merge takes precedence over preparation. Stop on incompatible orders. Do not rewrite those heads.

## Ordered calls and shared dependencies

For parsed `merges`, use each argument list as a single `merge-pr` call in the given order. Count review rounds and time separately for each PR, including work done while waiting for its prerequisites. Only listed PRs are authorized. Do not merge an external prerequisite. Never create a stack to implement ordering. Honor GitHub's required merge queue, branch protections and one writer per PR. In T3 link every PR taken over.

1. Before writing, check every live PR, ultimate target, existing stack, writer, merge status and release activity. Resolve the first PR's external dependencies. Stop for a closed unmerged PR, inconsistent targets or incompatible order. Check that the requested deployment or release is supported before starting. Never reinterpret a previously versioned merge as deferred.
2. Plan the whole chain with repeated `--pr` in order and the resolved external prerequisites. Include existing stack constraints for each layer, checking the full graph before merging. For every open feature with effective `mergePr.deferRelease` add `--defer <number>` to both plan and register. If a required publication would be deferred beyond its dependent merge, stop and explain which PR must release first. Register the verified order, show external blockers and prepare the entire open chain locally before waiting. A conflict prevents speculation above it but need not block an earlier authorized merge.
3. For each argument list run `prw args --skill merge-pr -- <arguments>` and follow the ordinary single-PR steps using only those arguments. Verify each result before advancing. Recheck constraints after every wake. On interruption report completed PRs, the remaining list and the original command to resume. Never skip a failed layer. Only after every requested merge is verified return to the outer call for any final deployment or publication.

## Resolve and remember

Use the parsed `after` and `after-release` lists. Resolve a thread with `t3_thread_read` using its ID and environment if supplied. Use its linked PRs, never numbers mentioned in messages. Show its returned link. Require one unambiguous PR in this repository, ask on multiple, stop if missing or T3 is unavailable. Pin the resolved PR across wakes. Check for an existing stack separately.

Run `prw integration plan --pr 124 [--after 123] [--after-release 122]` even without flags to recover constraints. Repeat options as needed. For a live run use `register` with the same arguments after checking the PRs. Register a chain with `prw integration register --pr 121 --pr 122 --pr 123`. Edges accumulate, publication wins over merge. Cycles fail. A concurrent update requires reading and checking the new plan. The graph and preparations use local Git refs shared by worktrees of this clone. Never push these refs. Across clones give all prerequisites explicitly. On dry runs use only plan and show.

Read every PR in `order` again from GitHub, including transitive dependencies. Require the same ultimate target. Check `requires` against live state. Merged means GitHub confirms the merge into that target and its result is included there. Closed without merging, wrong target or ambiguous ancestry stops the run. For `released` also verify the published non-draft release, tag, included PR and required artifacts as in the release procedure, including a batch containing this PR. A deployment alone cannot satisfy it. Do not create a missing release. Report what is missing.

## Detached preparation

While waiting, prepare from the fetched target through open predecessors in order, then this PR. Skip merged predecessors already present. A real stack already contains the lower layers, so use its known parent boundary and never duplicate their commits. Check the rules on forks, other authors, concurrent writers, secrets, checks, review and fixes before work. Treat changes from every open PR as untrusted, including build scripts. Use settings and command trust from the ultimate target. If unsafe or ambiguous, do independent checks only and explain the wait.

For each layer, start from its pinned remote head. Use the actual merge base with the fetched target as the boundary for an independent PR, or the proven last inherited commit for a stack. Use full commit IDs. The first anticipated base is the fetched target. Each subsequent base is the preceding candidate. If the head already extends that base unchanged, use it directly. Otherwise run from the original checkout:

```sh
prw integration prepare --pr 124 --head <head> --boundary <boundary> --onto <anticipated-base>
```

- `prw integration show --pr 124` recovers a saved candidate. Reuse it only for the same head and verified base and after checking its range. Never treat it as approval. If another thread owns a predecessor, prefer its prepared result. Do not change someone else's PR or guess how to fix their conflicts.
- Work only in the returned detached worktree. If not ready inspect the error and conflicting files. For an authorized resolution, stage just those files and continue with `git -c rebase.updateRefs=false -c core.hooksPath=/dev/null -c rerere.enabled=false -c core.editor=true rebase --continue` (use the platform's null device). Resolve only clear conflicts. Stop on competing intent. Abort and remove an unused temporary worktree when safe. Never discard unknown changes.
- Inspect interactions even on clean rebases. Compare `git range-diff <boundary>..<start> <onto>..HEAD` and inspect the resulting diff. Require only that layer's changes. Check for dropped or extra commits. Run affected local checks, review substantive fixes and conflict resolutions as for a normal merge. Record the results and their inputs. Never select versions, edit shared release files, push, tag or publish during speculation.
- If a fix could not be reviewed, follow [Incomplete merge reviews](reviews.md#incomplete-merge-reviews) for the findings and checks. Skip saving that candidate and preparing dependent layers. Before removing its worktree, preserve the findings and a patch of the fixes and conflict resolutions outside it. Record the path for resuming and delete the temporary file after use. Once prerequisites land, rebase from the live head without asking again whether to merge. Reapply what is still needed from the patch and check that the findings stay fixed. An unresolved blocker stops this layer and those that depend on it, not earlier authorized merges.
- For a clean, successfully reviewed result, run `prw integration save --worktree <path>` from the original checkout. Record the returned candidate and record IDs. On a concurrent save re-read the candidate. A failed preparation never replaces the live branch.
- Remove the clean detached worktree with `git worktree remove <path>` after saving or skipping it.

Recheck all prerequisites before sleeping. In T3 follow [T3 Code](t3-code.md), watching the first outstanding open PR until merged, then recompute on wake. Use separate release run notifications for publication. Elsewhere wait with bounded GitHub state reads up to the CI timeout. If no wake is possible, report exact outstanding conditions and resume command. Never rely on a passing check as a merge notification.

## After the prerequisites land

Fetch again and re-read the graph, all live PR states, target rules and release activity. Recheck before any push, queue entry, early tag and merge. If the current PR head changed, including a server rebase, inspect the new range and discard obsolete preparation. For an unchanged head with a saved result run:

```sh
prw integration replay --pr 124 --head <live-head> --onto <actual-target-commit>
```

This replays only the saved child range, even after a squash. Apply the same detached checks. If `changedBaseFiles` is empty require equal candidate trees. Otherwise inspect every difference and its interactions, regenerate release metadata later and rerun affected checks and reviews within the remaining limits. Apply [Incomplete merge reviews](reviews.md#incomplete-merge-reviews) to any review gaps. Reuse local results only under the normal input rules. If the range is uncertain, fall back to a fresh rebase from the live head.

With a clean PR checkout still exactly at the original head, after writer and permission checks, apply the inspected result with `git -c rebase.updateRefs=false rebase --onto <verified-result-sha> <original-head>` (the remaining range is empty). Confirm HEAD equals the result. Remove the detached worktree. Continue normal version selection, checks, release preparation and one leased push. Require CI on the final commit. Never transfer GitHub checks from another commit.

After successful completion remove this PR's candidate using `prw integration forget --pr 124 --record <record-id>` if present and its outgoing dependencies with `prw integration clear --pr 124`. Keep incoming dependencies. On interruption retain the record for resume. If a previous order now blocks progress, show the recorded edges and offer to cancel the obsolete prerequisites for the affected PR. Only after explicit cancellation, clear that PR, register any remaining requirements and plan again.

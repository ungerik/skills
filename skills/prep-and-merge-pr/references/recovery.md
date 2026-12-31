# Recovery

Running the same command again is always the way to continue. After a timeout or an unclear answer from GitHub, look at the result before trying again.

## An early tag

Before the table, edits or version selection, check [release activity](ci.md#before-the-first-push) for this PR, even after a manual merge. If an early tag push was attempted or publication started, reconcile the thread record with GitHub first. Verify the repository, PR, target branch, approvals, remote tags and their peeled commits, including all released Go modules. Confirm that a merge commit is still allowed, no queue or auto-merge is in effect and the original publication choices still hold. Fetch the target and tags without forcing. Missing evidence, a missing or conflicting tag, or an unexpected release means stop and ask. Never infer authorization from a tag.

For an open PR with a confirmed early tag, use the saved values and the **current remote PR head**. Use full commit IDs. Include every updated mirror with `--manifest`.

```sh
prw release resume --pr 123 --base <target> --commit <current-head> --tested <saved-head> --version 1.3.0 --pre-merge-tag v1.3.0 --tag-base <saved-target-sha> --github
```

This checks local Git data against the supplied commits and checks for conflicting merged PR titles. If `ok` is false, stop. Otherwise skip version selection, rebase, edits, preparation and tag creation. Recheck CI, approvals and merge readiness. Continue the [tag build and release](ci.md#from-tag-to-downloads) from the recorded attempt, then merge with the expected head and a merge commit. Repeat the checks after any wait. Never select a second version, retry a side effect blindly or move a tag.

If already merged, use `release verify` with the same saved arguments and the actual merge SHA as `--commit`. Require the recorded target and tagged head as its two parents, plus matching files. Stop on any discrepancy. Verify existing downloads and deployment before doing missing work.

## Other interruptions

| What you find | What to do |
| --- | --- |
| The branch already has a PR | Update it. Never create a second one. |
| A PR and still an unnumbered notes file (`rename needed`) | Finish the rename. If both files exist and differ, ask. |
| A commit that sets the version and deletes this PR's notes file (`prw release find --pr <number>`) | The release was already prepared, unless a later commit took it back: its changelog lines are gone and the notes file exists again. Then ignore it and prepare a new one. Otherwise, if it still fits the target and the number is free, use it. If not, create it anew from the commit before. Never add a second version. |
| `needsConfirmation` is true | A possible earlier release changed the version or changelog without a committed notes deletion. Show the commit and ask whether it belongs to this PR before reusing or replacing it. Preserve subsequent commits and any human edits. |
| A refused push | Someone else pushed. Fetch and look at the new commits. Never overwrite them. |
| A fix was pushed, but the Copilot thread is still open | Reply with the existing commit and resolve it. No second fix. |
| A reply was posted, but the thread was not resolved | Resolve it. No second reply. |
| A Copilot review of the current commit is still pending | Wait for it if requesting is turned on, whoever requested it. Never request a second one. |
| Edits of an interrupted review round | Show them, check them like findings, and continue the loop. |
| No record of results, or a damaged one | Run the checks again. |
| The PR is in a merge queue because of an earlier `merge-pr` | Continue waiting. Do not push. |
| The PR is merged, tags are missing | Check the result, then create only what is missing and allowed. |
| The PR merged with deferred publication | Verify the tested tree and retained numbered notes with the original deferral setting. Leave them pending until a full release. Never add an individual version on resume. |
| The PR was merged by hand without a release commit | Report the missing version and leftover notes file, and offer a follow-up PR. Never commit to the target directly. |
| A tag that points to another commit, or a release with other text | Stop and show both. Never move a tag. |
| A trial, release or deployment started | Match the workflow, event, commit, ref and attempt as in [ci.md](ci.md). Verify what finished before continuing. |
| Everything is done | Report it and change nothing. |

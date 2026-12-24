# Recovery

Running the same command again is always the way to continue. After a timeout or an unclear answer from GitHub, look at the result before trying again.

**Before applying the table to an open PR in merge-pr**, check for [early publication](ci.md#before-the-first-push). If this PR was tagged, publication started or the project requires publication before merge, stop before any changes. Preserve the existing release commit and version even if the number now appears taken.

| What you find | What to do |
| --- | --- |
| The branch already has a PR | Update it. Never create a second one. |
| A PR and still an unnumbered notes file (`rename needed`) | Finish the rename. If both files exist and differ, ask. |
| A commit that sets the version and deletes this PR's notes file (`prw release find --pr <number>`) | The release was already prepared. If it still fits the target and the number is free, use it. If not, create it anew from the commit before. Never add a second version. |
| `needsConfirmation` is true | A possible earlier release changed the version or changelog without a committed notes deletion. Show the commit and ask whether it belongs to this PR before reusing or replacing it. Preserve subsequent commits and any human edits. |
| A refused push | Someone else pushed. Fetch and look at the new commits. Never overwrite them. |
| A fix was pushed, but the Copilot thread is still open | Reply with the existing commit and resolve it. No second fix. |
| A reply was posted, but the thread was not resolved | Resolve it. No second reply. |
| A Copilot review of the current commit is still pending | Wait for it if requesting is turned on, whoever requested it. Never request a second one. |
| Edits of an interrupted review round | Show them, check them like findings, and continue the loop. |
| No record of results, or a damaged one | Run the checks again. |
| The PR is in a merge queue because of an earlier `merge-pr` | Continue waiting. Do not push. |
| The PR is merged, tags are missing | Check the result, then create only what is missing and allowed. |
| The PR was merged by hand without a release commit | Report the missing version and leftover notes file, and offer a follow-up PR. Never commit to the target directly. |
| A tag that points to another commit, or a release with other text | Stop and show both. Never move a tag. |
| A trial, release or deployment started | Match the workflow, event, commit, ref and attempt as in [ci.md](ci.md). Verify what finished before continuing. |
| Everything is done | Report it and change nothing. |

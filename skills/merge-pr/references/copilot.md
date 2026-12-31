# GitHub Copilot reviews

- **Requesting** a review is optional and off by default. `prep-pr` requests one if `reviews.copilot.request` is on. `merge-pr` requests one only with `--copilot`, not because of the saved setting.
- **Handling** reviews that are already there is not optional. Always look, no matter who requested them, also for drafts, updates, repeated runs and with `--quick`.

`prw github pr --pr <number>` shows them in `copilot`. It uses GitHub's own mark, not the author's name. `currentCommit` is `finished`, `pending` or `none`. Read the `summary` of each review too, because it can contain points without a thread. If `incomplete` or `commentsComplete` says that something is missing, read the rest with `gh api graphql`.

## Requesting one

1. Only after the last push of publishing, including any notes rename.
2. `finished`: do not request. `pending`: do not request, no matter who or which rule requested it, but wait for it. `none`: request one. A repository rule alone proves nothing.
3. Request it. In T3 Code, see [t3-code.md](t3-code.md) first.

   ```sh
   gh pr edit <number> --add-reviewer "@copilot"
   gh api repos/{owner}/{repo}/pulls/<number>/requested_reviewers -f "reviewers[]=copilot-pull-request-reviewer[bot]"   # if the first is not supported
   ```

   Read back that it is pending or finished, because GitHub can ignore the request without an error.
4. **If requesting is on, wait for the review of the current commit,** also with `--quick` and without `--watch`. It usually takes less than a minute. After `reviews.copilot.timeoutMinutes`, report it as unfinished and continue. If requesting is off, mention a pending review by others, but do not wait for it without `--watch`.
5. **Never request again automatically** after fixes. That needs a new `--copilot` from the user, and point 2 still applies.

Without permission, access or remaining quota, report the reason and continue.

## Handling the comments

For each entry of `openThreads`, and each point in a summary:

1. **Check it** against the current code. Copilot can be wrong, outdated, or repeat a dismissed point.
2. **Decide:**

   | Result | Action |
   | --- | --- |
   | Real, in scope | Fix it, test it, commit and push. If out of review rounds or time, follow [After either limit](reviews.md#after-either-limit) before pushing. |
   | Already fixed | Find the commit that fixed it. |
   | Wrong, or intended | Write down the reason with evidence. |
   | Repeated | Refer to the earlier answer, after checking that it still holds. |
   | Outdated, because the code is gone | Say what replaced it. |
   | Real, but outside the scope | Ask: fix now, or leave it open. |
   | Unclear, or a matter of taste with consequences | Ask. |

3. **Push first, then answer.** Check that GitHub has the commit with the fix.
4. **Reply** in the thread, short: "Fixed in `4f2c1e9`: the handler now checks for an empty path. Test: `TestServeEmptyPath`." Or the reason why nothing changed. Answer points without a thread together in one comment. Follow the user's own rules for comments if there are any, for example an installed `leaving-pr-comments` skill.
5. **Resolve** the thread only after the reply was posted.

```sh
gh api graphql -f thread=<id> -F body=@<file> -f query='mutation($thread:ID!,$body:String!){addPullRequestReviewThreadReply(input:{pullRequestReviewThreadId:$thread,body:$body}){comment{url}}}'
gh api graphql -f thread=<id> -f query='mutation($thread:ID!){resolveReviewThread(input:{threadId:$thread}){thread{isResolved}}}'
```

Rules:

- Calling `prep-pr` or `merge-pr` authorizes replying to and resolving **Copilot's** threads on this PR, and nothing else. Threads of people, and Copilot threads with entries in `peopleTookPart`, stay open. Draft replies there, and post them only after the user agrees.
- Never mark something as fixed that was not fixed and tested.
- `answeredByYou` is true: your account already answered. Do not post twice. If the answer covers the point, only resolve the thread.
- If replying is not possible, do not resolve. If resolving is not possible, the reply stands and the report names the thread.
- With `--no-fix`: answer wrong and already fixed points. Real ones stay open and are listed for the user.
- Do not count Copilot's review as an approval that the repository requires.
- With `--quick`, publish first and handle existing comments directly afterwards.

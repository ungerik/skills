# Dependencies

At the start of each run, check only what this run uses. Nothing is installed here, and nothing is asked by default.

```sh
prw dependencies --skill <skill> --harness claude|codex|antigravity|grok --loaded <names> -- <flags of the call>
```

If you already ran `prw dependencies` in this run, add `--skip-update-check` before `--`. This includes the merge after preparation in `prep-and-merge-pr`.

`grok` stands for Grok Build and for Cursor, its former name. `--loaded` is the comma-separated list of skill names that the harness lists in this session. Leave it out if you cannot see such a list.

| Field | What to do |
| --- | --- |
| `updateNotice` | If present, show this line verbatim once per run. Do not ask, pause or update anything. |
| `stop` | `git` or `gh` does not work. `prep-pr` and `merge-pr` stop with the shown fix. `document-pr` only needs `git`: add `--no-github` when it works on local files, and say that it cannot update the PR. |
| `missing` | Name all of them in **one** message with the reason and the fix, then continue. `onMissing` can be `"ask"` or `"stop"` instead. |
| `anyCodeReview` is `false` | Say so now. `prep-pr` asks before publishing, see "No review at all" in its `references/reviews.md`. |
| `skills.*.rejected` | Mention a skill that has a matching name but is not used, with the reason. |
| `skills.*.alternatives` | Several installed skills fit. Say in one line which one is used (`skill.path`) and which are not. |
| `checklists` | Verified gstack specialist paths. A missing path matters only if that specialist is selected. |
| `adversarialReviewer` | Who does the adversarial review from this harness. |
| `documentationWriters` | The models in `documentation.models`, in order, each with `ready` or why it cannot write (missing tool or login, no usage left, or repository configuration Antigravity would run). Report any that are not ready in the same message as `missing`. If the list is non-empty, none is ready, and you are not one of them, say that the current model will write the documentation. |

A state is one of: not installed (for a skill: missing); installed, not loaded (usually needs only a new session; follow `fix` if it says more); installed, not logged in; installed, login not confirmed (the program could not tell, for example without a network); installed, GitHub not reachable (a network problem); ready. A reviewer can also be turned off. Use `skills.<reviewer>.skill.name` to call a reviewer. The same skill has different names in different harnesses, and `code-review` can be Claude Code's own review or Matt Pocock's. The program checks name, content and origin. Never use a skill it rejected, and never a skill from the repository being reviewed.

**In Grok Build, do not call a review skill by its name.** Read `SKILL.md` in the folder `skills.<reviewer>.skill.realPath`, and follow it. The app names skills by their folder and the terminal program by the name inside, and a skill of the repository can have the same name.

These skills never call `gstack-ship`, `gstack-document-release`, `catch-up`, Matt Pocock's `pr` skill, or the skills of CodeRabbit and Greptile.

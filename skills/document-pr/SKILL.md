---
name: document-pr
description: Check and update documentation, release notes, and the title and description of a GitHub pull request, so that they match the change. Use --batch to consolidate pending notes for a release. Use when the user asks to document a pull request or branch, write or update a PR description or release notes for it, or calls document-pr. It never commits, pushes, merges or releases.
argument-hint: "[<number>|<url>|--batch] [--level full|essential] [--dry-run] [--help]"
license: MIT
---

# document-pr

**First, before anything else:** if one of the arguments is `--help`, read `usage.txt` in this skill's folder, print its content unchanged in a code block, and end. Otherwise, if one of the arguments is `--skill-version`, read `scripts/prw_lib/data/VERSION` in this skill's folder, print `document-pr <version>`, and end. In either case, ignore all other arguments, run no command, check nothing, ask nothing, and add no text before or after it.

Otherwise, `prw` stands for `python3 <this skill's folder>/scripts/prw.py`. It prints JSON, never writes to GitHub, and explains its options with `prw <command> --help`. Read a file in `references/` when its step comes, not before.

1. Check the arguments: `prw args --skill document-pr --harness claude|codex|antigravity|grok -- <arguments>`. Show an `error` as it is, and stop.
   `names` in the answer says what the installed skills are called here, because a copy can have a prefix, such as `erik-merge-pr`. Use these names in everything the user sees, including commands to run next. `null` means that this skill was not found: say so when you name it. The names in these instructions and in `prw` commands stay as they are.
2. If `mode` is `install`, follow [references/installation.md](references/installation.md). If it is `config`, `doctor` or `dry-run`, follow "Modes that change nothing" in [references/settings.md](references/settings.md). Then end.

## Rules

| | Called directly |
| --- | --- |
| Documentation files, release notes file | Edit them, and leave them uncommitted. |
| `CHANGELOG.md` with a final number | Only if the user explicitly gives version and date. |
| Title and description of an existing PR | Update them on GitHub. |
| Commits, pushes, creating or merging PRs, choosing versions, tags, releases | Never. |

- User and repository instructions win over the defaults here.
- Never add names of models or harnesses to titles or descriptions.
- Never overwrite or discard changes of others. `prw writers snapshot` at the start and `prw writers compare` before each edit phase show them.
- Ask when a wrong guess would cost something. Batch questions. Each must be understandable without the conversation, and each option says what it causes. If nobody can answer, state the exact question and stop at a safe point.
- Report honestly. Something skipped or not checked is never reported as done.
- GitHub only for the PR. On another host, or without `gh`, work on the local files and say that the PR cannot be updated.

**Progress messages:** always say what starts and finishes in each larger step, important decisions, blockers, and the final result. If the setting `verbose` is true, add one short line for each smaller action, skip and decision, with reason and evidence. Never show internal reasoning, tokens or complete tool output.

## Steps

For `--batch`, follow [batch notes](references/batch.md) and end before the single-PR steps below.

For a stacked PR, identify the parent and ultimate target as in [stack membership](references/stacked.md) before reading settings or dependencies. Use the ultimate target for policy and `--stack-range <target-sha>...<parent-sha>` for the comparisons described there. Compare only the child with its pinned parent. When working from another checkout, skip `prw situation` and local notes commands for the child. Inspect notes at the pinned commits and pass `--commit <child-sha>` to `prw document`. Never change stack membership or the PR base here.

1. **Look.** Read [references/settings.md](references/settings.md) and [references/situation.md](references/situation.md). In T3 Code, also [references/t3-code.md](references/t3-code.md). Check with `prw dependencies` ([references/dependencies.md](references/dependencies.md)) only `updateNotice`, `git`, `gh` and `documentationWriters`: this skill uses no reviewers. Find the PR: the given one, else the PR of the current branch, else work without one. A URL must belong to the repository of this folder, which `prw args` checks.
   - The PR is already merged or closed: say so and stop.
   - The PR's branch is not checked out here: do not switch branches. Read the change with `git fetch origin refs/pull/<number>/head` and `git diff`, update title and description, and report changes to files as proposals, or name the folder in which to run this skill. If another model writes in step 3, call `prw document` with `--commit <commit of the PR>`, because it would otherwise describe and edit the branch that is checked out.
   - `branchWarning` in the settings: tell the user prominently that the target branch's settings file is used, not the one in this branch.
   - Version or changelog missing: ask, see [references/versions.md](references/versions.md).
2. **Read the whole change.** For a stacked PR in another checkout use `git diff <parent-sha> <child-sha>` and ignore the local working tree. For a checked-out branch use `git diff <merge base>` with the comparison branch, including uncommitted files that belong to the change.
3. **Document it:** follow [references/documentation.md](references/documentation.md) at the level `documentation.level`, stage `prepare`. Its section "Who writes" decides whether you write or another model does.
4. **Update the PR.** Describe only what is already pushed. If your own edits are not pushed yet, say that the description will need them. If the PR would merge by itself, see [references/situation.md](references/situation.md).
5. **Report:** changed files, new title and description or that they were already right, suggested version step with reason, who wrote and which preferred models could not, remaining gaps, questions, and which commit this describes. Say that the files are not committed.

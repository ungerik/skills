# Documentation, release notes, title and description

These rules are the whole of `document-pr`. `prep-pr`, `merge-pr` and `prep-and-merge-pr` contain a copy and follow it themselves, so `document-pr` does not have to be installed. For an independent look, they can give this file to a new subagent.

**Input from the parent:** target branch, commit, stage (`audit`, `prepare` or `release`), level, PR number if known, original request, linked issues, check and review results, bump or version, date, and the existing title and description.

**Result to the parent:** files changed or proposed changes, title, description, notes, suggested bump with reason, open documentation gaps, questions, and which commit it describes. The parent checks the result before using it.

In the stage `audit`, use the independent reader brief without peer results and only report. Edit nothing. `--no-fix` and `reviews.autoFix: false` are about findings of reviews: the audit's findings are then listed, not fixed. In the stages `prepare` and `release`, release notes, title, description and the documentation of this change are still written.

## Who writes

`documentation.models` lists the models that write documentation, the visible part of release notes, and the PR title and description, in order of preference. This applies in quick mode too (at level `essential`), and to later text corrections. The `audit` stage only reports, so it needs no other model; pass its findings in the brief for `prepare`.

1. **`documentation.models` is empty, or you are already one of the listed models:** write everything yourself, even if another model comes earlier in the list. Effort does not matter. Match yourself only if you know for certain which model you are (for example from your instructions); otherwise continue with step 2.
2. **Otherwise, do not write yourself.** Write a brief into a temporary file outside the repository: what changed and why, the original request, linked issues, audit findings, check and review results, the type of change, the name and existing text of the release notes file, and the existing title and description (noting what people wrote). Then run:

   ```sh
   prw document --skill <skill> --stage prepare|release --base <target> --brief <file> -- <flags of the call>
   ```

   Each model can take up to `documentation.timeoutMinutes`, tried in order. If your harness limits command duration, run it in the background with a timeout above the combined maximum. Do not edit files while it runs.

   Add `--commit <commit>` when the PR's branch is not checked out here, or when files must not change because the final commit is already pushed. The writer then runs in a temporary copy of that commit, leaving your checkout untouched, and returns its file changes in `proposal`.
3. **Only if `written` is false and `problem` is empty,** no listed model could write. Write with the current model.

| Field | What to do |
| --- | --- |
| `written`, `writer`, `result` | The writer's answer, with title, description, gaps and questions. **Check it like a finding:** read `git diff` of `changedFiles`, verify facts against the code, and undo any non-documentation edits. Send wrong or unclear text back with a new brief explaining what is wrong instead of rewriting it yourself. |
| `refused` | Commands or tools the writer was not allowed to use. Check whether anything is missing as a result. |
| `proposal` | Only with `--commit`: file changes as a patch. Never apply it to another branch. Show it, or list what it fixes as a documentation gap. |
| `skipped` | Models that could not write, with reasons. **Name them in the report to the user** alongside the model that wrote. |
| `changedFiles` when `written` is false and `problem` is empty | Files left unfinished by a stopped model. Check and complete them. |
| `problem` | The writer committed or switched branches. Show the change and ask. |

The caller always handles the rest: `prw notes`, renaming the notes file, inserting the version, PR number, commit and check results into finished text, committing, and updating GitHub. Never mention which model wrote them in commits, titles, descriptions, tags or releases.

## Documentation

With the level `essential`, write only the release notes, title and description, and list documentation that the change makes clearly wrong. With the level `full`:

1. **Find what changed for readers:** features, behavior, APIs, commands and flags, settings, environment variables, file formats, requirements, removed things.
2. **Find affected documents,** wherever they are: README, folders with docs, instructions for contributors and agents, examples, comments that produce public documentation, templates of generated files. Search for names, paths and old behavior, not only in files of the diff.
3. **Check them against the code:**
   - Facts: names, paths, defaults, counts, versions, outputs.
   - Commands and examples: run them if that is safe and cheap. Otherwise compare them with the code.
   - Links and anchors, inside the repository and to other sites where possible.
   - Diagrams: do the parts and arrows still exist?
   - Consistency: do two documents say different things?
   - Can a reader find it? Every document should be reachable from the README or an index.
4. **Look for gaps.** Not every change needs all four kinds: reference (what exactly does it do, what are its options?), how-to (how do I solve this task?), tutorial (how do I get started?), explanation (why does it work this way?).
5. **Change:**
   - Correct facts directly. Add missing entries to existing lists and tables. Write a short missing section if the change needs it and the facts are clear.
   - Ask before changing goals, positioning, design reasons or security promises, before removing sections, and before writing a larger new document.
   - Edit the source of generated documents and generate them again.
   - Correct a diagram if the change is unambiguous, otherwise list it.
   - Keep the style and language of the document. Do not rewrite what is still right.
6. **List remaining gaps** in the PR.

## Release notes

Before creating, editing or renaming any file, run `prw notes read --base <target> [--pr <number>]`. Leave every file in `inherited` alone. If the numbered file is yours, use it even when the target has unnumbered notes. If the name you need is inherited, ask how to disambiguate before writing. Pass the same target to `notes mark`.

Whether there is a notes file depends on the version source and the changelog (see [versions.md](versions.md)):

| Version | Changelog | Notes file | Where the notes end up |
| --- | --- | --- | --- |
| yes | yes | yes | A new version section in the changelog, and the release |
| yes | no | yes | PR description, and the release |
| no | yes | yes, without a bump | Under `## [Unreleased]` in the changelog |
| no | no | no | PR description |

**While the PR has no number,** the file is `_PR_CHANGELOG.md` in the repository root:

```markdown
<!-- ship-request: {"bump": "minor", "reason": "adds a public function"} -->
## Unreleased (ungerik/serve-markdown-document)

### Added

- Markdown files are now served with the right content type, so browsers display them.
```

Write the visible part yourself. Set the invisible first line with the program. It is the only place where the wanted version step is stored:

```sh
prw notes mark [--pr <number>] --bump minor --reason "adds a public function"     # or --exact v2.0.0
prw notes mark [--pr <number>]                                                     # removes it, for repositories without versions
prw notes read [--pr <number>]
```

- Base the notes on the complete diff, not on commit messages.
- Use the categories Added, Changed, Deprecated, Removed, Fixed and Security, and only those that apply. If the repository's changelog has its own style, follow it.
- Write for users: what they can do now, what works again, what they must change. Mark breaking changes clearly and say how to adapt. Leave out internal work without an effect for users. If nothing is left, write one honest line, such as "Internal changes only."

**When the PR has a number,** rename the file with `git mv _PR_CHANGELOG.md _PR123_CHANGELOG.md`. Later updates change this file. Keep text the user edited, and ask only if it contradicts the code. `prw notes read` reports `rename needed`, or `both, different`, which needs a question.

**With `mergePr.deferRelease`**, always keep a numbered file with a version request, even without a changelog. For the suggested step only, call `prw version --change <type>` without release mode flags and append `--set mergePr.deferRelease=false --set mergePr.versionPerPr=true` after the separator. Store only the step or an explicit exact request. Never assign a version here. If there is no version source agree on a step for the later batch.

**When merging without deferral,** `prw release prepare` moves the notes into the changelog and deletes this PR's notes file. Never change another entry or another PR's file.

## Version step

Suggest the step from the whole change: `breaking`, `feature`, `fix` or `internal`. The highest applicable one counts. `prw version --change <type>` translates it into a step for the repository's format. Store its `step`, also for a pre-release. If `skippedVersions` lists numbers already in the PR changelog, leave the entries and version files alone. Keep writing this PR’s notes and report the next free number without asking how to reconcile the files. The merge recalculates it.

## Title

Short, and says what is different afterwards. Without a version until `merge-pr` adds it.

## Description

Use the repository's template if there is one (`pull_request_template.md` in the root, `docs/` or `.github/`), and fill in all its parts. Otherwise use these parts, and leave out those that do not apply:

1. **Summary:** at most five sentences. What was wrong or missing, what is different now, and what the reader has to do, if anything.
2. **How it works:** only if the diff does not show it easily. A small diagram, example or outline can replace text.
3. **Before and after:** evidence that it works. For visible changes, screenshots. Otherwise output, or a test that failed before and passes now. Never invent evidence. Do not upload pictures with private data.
4. **Where to look:** a reading order for larger changes, and the places where a second opinion matters most.
5. **Risk:** what else the change can affect, whether it can simply be undone, and what cannot be undone, such as a migration or a published format.
6. **Checks and reviews:** what ran with which result and on which commit, what was reused, coverage gaps, reviews that did not run and why, changes that were not reviewed, open findings, failures that existed before. If at least one code review succeeded (a security review alone does not count), add the invisible line `<!-- ship-request:reviewed <commit> -->` with the reviewed commit. Without it, and without a review on GitHub, `merge-pr` warns that no review has run.
7. **Documentation gaps** that remain.
8. **Issues:** "Closes #45" only if the PR solves the issue completely. Otherwise "Related to #45" and what is missing.

Describe only what is pushed. Do not describe security problems that are not public yet in detail in a public PR: ask how to handle them. Never add names of models or harnesses to commits, titles, descriptions, tags or releases.

**Keep text written by people.** Generated text stands between two invisible lines, `<!-- ship-request:begin -->` and `<!-- ship-request:end -->`. An update replaces only what is between them. If someone changed something inside, keep it if it is still true, and ask if it contradicts the new state. Never remove text outside, checked boxes, or a title someone changed, without asking. In a PR without these lines, add the generated part below the existing text. Read the current description directly before every update.

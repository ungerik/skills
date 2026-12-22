# Documentation, release notes, title and description

These rules are the whole of `document-pr`. `prepare-pr` and `merge-pr` contain a copy and follow it themselves, so `document-pr` does not have to be installed. For an independent look, they can give this file to a new subagent.

**Input from the parent:** target branch, commit, stage (`audit`, `prepare` or `release`), level, PR number if known, original request, linked issues, check and review results, bump or version, date, and the existing title and description.

**Result to the parent:** files changed or proposed changes, title, description, notes, suggested bump with reason, open documentation gaps, questions, and which commit it describes. The parent checks the result before using it.

In the stage `audit`, only report. Edit nothing. `--no-fix` and `reviews.autoFix: false` are about findings of reviews: the audit's findings are then listed, not fixed. In the stages `prepare` and `release`, release notes, title, description and the documentation of this change are still written.

## Who writes

`documentation.models` lists the models that write the documentation, the visible part of the release notes, the title and the description, in the order of preference. This also counts in quick mode, and for every later correction of these texts. The stage `audit` writes nothing, so it needs no other model: hand its findings over in the brief of the stage `prepare`.

1. **You are one of these models yourself:** write everything yourself, even if another one comes first in the list. The effort does not matter. This counts only if you know for certain which model you are, for example from your instructions. If you are not certain, go on with step 2.
2. **Otherwise do not write yourself.** Write a brief into a temporary file outside the repository: what changed and why, the original request, linked issues, findings of the audit, check and review results, the type of change, name and existing text of the release notes file, and the existing title and description, with what people wrote themselves. Then let the program find the first model that is available and has usage left:

   ```sh
   prw document --skill <skill> --stage prepare|release --base <target> --brief <file> -- <flags of the call>
   ```

   It can take as long as `documentation.timeoutMinutes` for each model, one after the other. If your harness limits the time of a command, run it in the background with a limit above the sum. Nobody else edits meanwhile.

   Add `--commit <commit>` if the change is not checked out here, or if files must not change any more because the final commit is already pushed. The writer then works in a temporary copy of that commit, and `proposal` contains its changes to files. Nothing changes here.
3. **Only if `written` is false and `problem` is empty,** no listed model could write. Then write with the current model.

| Field | What to do |
| --- | --- |
| `written`, `writer`, `result` | The answer of the writer, with title, description, gaps and questions. **Check it like a finding:** read `git diff` of `changedFiles`, compare the facts with the code, and undo changes that are not documentation. Send wrong or unclear text back with a new brief that says what is wrong, instead of writing it anew yourself. |
| `refused` | Commands or tools the writer was not allowed to use. Check whether something is missing because of that. |
| `proposal` | Only with `--commit`: the changes to files as a patch. Never apply it to another branch. Show it, or list what it corrects as a documentation gap. |
| `skipped` | Models that could not write, with the reason. **Name them in the report to the user,** together with the model that did write. |
| `changedFiles` when `written` is false | Files that a model left unfinished. Check and complete them. |
| `problem` | Something was committed or the branch was switched. Show it, and ask. |

The caller always does the rest: `prw notes`, renaming the notes file, putting version, number, commit and check results into finished text, commits, and GitHub. Never name the model in commits, titles, descriptions, tags or releases.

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
<!-- pr-workflow: {"bump": "minor", "reason": "adds a public function"} -->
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

**When merging,** `prw release prepare` moves the notes into the changelog and deletes this PR's notes file. Never change another entry or another PR's file.

## Version step

Suggest the step from the whole change: `breaking`, `feature`, `fix` or `internal`. The highest applicable one counts. `prw version --change <type>` translates it into a step for the repository's format. Store its `step`, also for a pre-release.

## Title

Short, and says what is different afterwards. Without a version until `merge-pr` adds it.

## Description

Use the repository's template if there is one (`pull_request_template.md` in the root, `docs/` or `.github/`), and fill in all its parts. Otherwise use these parts, and leave out those that do not apply:

1. **Summary:** at most five sentences. What was wrong or missing, what is different now, and what the reader has to do, if anything.
2. **How it works:** only if the diff does not show it easily. A small diagram, example or outline can replace text.
3. **Before and after:** evidence that it works. For visible changes, screenshots. Otherwise output, or a test that failed before and passes now. Never invent evidence. Do not upload pictures with private data.
4. **Where to look:** a reading order for larger changes, and the places where a second opinion matters most.
5. **Risk:** what else the change can affect, whether it can simply be undone, and what cannot be undone, such as a migration or a published format.
6. **Checks and reviews:** what ran with which result and on which commit, what was reused, coverage gaps, reviews that did not run and why, failures that existed before. If at least one code review succeeded (a security review alone does not count), add the invisible line `<!-- pr-workflow:reviewed <commit> -->` with the reviewed commit. Without it, and without a review on GitHub, `merge-pr` warns that no review has run.
7. **Documentation gaps** that remain.
8. **Issues:** "Closes #45" only if the PR solves the issue completely. Otherwise "Related to #45" and what is missing.

Describe only what is pushed. Do not describe security problems that are not public yet in detail in a public PR: ask how to handle them. Never add names of models or harnesses to commits, titles, descriptions, tags or releases.

**Keep text written by people.** Generated text stands between two invisible lines, `<!-- pr-workflow:begin -->` and `<!-- pr-workflow:end -->`. An update replaces only what is between them. If someone changed something inside, keep it if it is still true, and ask if it contradicts the new state. Never remove text outside, checked boxes, or a title someone changed, without asking. In a PR without these lines, add the generated part below the existing text. Read the current description directly before every update.

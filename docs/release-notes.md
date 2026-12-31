# Why the version waits until merge

Two bug fixes start from `v1.2.3`. Both would become `v1.2.4` if you
numbered them today. Whichever lands second needs a different number.
The skills let each author describe their fix while the details are fresh
and calculate the number at merge time.

## One notes file per PR

Suppose GitHub assigns your fix PR #123. In a project with a version file
and changelog, its notes follow this path.

```text
Before publication      _PR_CHANGELOG.md       proposed patch + reason
                                |
GitHub assigns #123     _PR123_CHANGELOG.md    editable notes for this PR
                                |
Merge preparation       release commit on the PR branch
                          |-- update VERSION and matching manifests
                          |-- add this PR's entry to CHANGELOG.md
                          `-- remove _PR123_CHANGELOG.md
                                |
                        CI -> merge -> verify -> optional tag, build and release
Early tag by agreement  CI -> tag -> build -> merge and verify
                        Publish when authorized and downloads are ready.
```

The version request lives in a hidden Markdown comment. You can edit the
visible notes without losing that request. A PR built on top of #123 may
contain its parent's notes too. The child leaves those alone. Numbering costs
an extra commit and push after opening a PR, but it gives each PR a file
of its own and lets a retry recognize which notes were consumed.

With `--defer-release` or `mergePr.deferRelease: true`, each PR keeps its
numbered file and version request on the target, even without a changelog or
version file. Deferral takes precedence over `mergePr.versionPerPr`.
A [batch release](commands.md#ordered-merges-and-releases) collects these
files in a separate release PR. A testing deployment leaves them in place.

Without deferral the repository chooses versions and a changelog independently.

| Versions | Changelog | Where the notes go |
| --- | --- | --- |
| Yes | Yes | A numbered changelog entry and, if published, the release. |
| Yes | No | The PR description and optional release. The notes file still carries the version request. |
| No | Yes | The changelog's Unreleased section. No version request, tag or release. |
| No | No | The PR description alone. No temporary notes file. |

A versioned project can also [collect several PRs under Unreleased](settings.md#merging)
by setting `mergePr.versionPerPr` to `false`.

## Choosing the number

With automatic versioning, a breaking change raises the major number
(minor before 1.0), a feature raises the minor number, and a fix raises
the patch number. Internal changes raise the fourth number if present,
otherwise the patch. A numbered pre-release advances its suffix, so
`v1.3.0-beta.5` becomes `v1.3.0-beta.6`. Give an exact version to leave
the pre-release series.

By default the skill reports the number and continues. It asks about a
first release, an automatic major increase, an exact number from PR notes
or conflicting version sources. Set [`mergePr.confirmVersion`](settings.md#merging)
to `true` to confirm routine increments too.

The current version, root tags, changelog headings and recent merged PR
titles can all reveal a number already in use. If the other fix lands first
as `v1.2.4`, the next patch becomes `v1.2.5`. If that happens during CI before tagging,
the skill replaces the stale release commit, reports the new number and
checks the updated branch again. An explicit request for a taken number
fails. For a maintenance branch, you can request a free number higher than
that branch's current version but below the newest release.

## When the tag starts a build

By default, merge and verify first. Then push the approved tag and wait for
its build. If the workflow produces files only, the agent checks the expected
artifacts and attaches them to the authorized release. If automation publishes
the release, the agent checks its downloads without publishing again.

Some projects need the build or the published release before merging.
Explicitly approve tagging the tested PR commit and use a merge commit.
All checks must pass first. The tag and any downloads can remain public
even if merging fails. The agent records both commits, checks the tag build
and any required publication, then rechecks the PR. The merge must preserve
the recorded target and tagged PR as parents and match the tested files.
A changed PR or target stops the run. [Resume with the same tag and version](../shared/references/recovery.md#an-early-tag).

## Why settings come from the target branch

Imagine the same fix sets `mergePr.tag` to `"always"` in the repository settings.
If the branch could authorize its own release, reviewing the code would
also mean accepting a new publication policy. Instead, the target branch
supplies the policy. You can approve a proposed answer for this run.
The trade-off is that an edited settings file can look correct locally
while [the effective settings](settings.md#precedence-and-scope) still
show the old value.

## What a successful check proves

A local test result can survive a new commit when the command and relevant
inputs still match. The [check record](../shared/prw_lib/records.py) lives
under Git's directory at `ship-request/validation.json`. It keeps up to
200 results and ignores entries older than 14 days. Losing the record costs
another run. With a custom input list, omitting a file the test actually
reads can make an old result appear current.

Continuous integration (CI) checks the final PR commit, including the
release edits. In projects without CI, local checks take its place.
A squash merge creates a different commit ID, so verification
compares file trees. A merge queue that combined several PRs uses the
queue's checks for that comparison. The skill also checks the expected
version files, changelog entry and removal of this PR's notes where applicable.

A mismatch can leave a merged change without a tag or release. This is
deliberate. It leaves time to inspect the difference before publishing
a version that other projects might use. See [how to resume](how-to.md#resume-an-interrupted-run)
and the [tag and release flags](commands.md#merge-pr).

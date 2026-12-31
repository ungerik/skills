# Versions and changelog

## Missing version or changelog

A repository does not need a `VERSION` file or a `CHANGELOG.md`. If `missing` in `prw settings show` names one, ask once for each. The answers are independent and are saved in the repository file, also in quick mode. Offer only choices that fit, and recommend what the repository already does.

| Question | Choices | Save as |
| --- | --- | --- |
| **There is no `VERSION` file. Where should versions come from?** | Create `VERSION`, starting from the latest tag, else with `v0.1.0` or a number the user chooses | `project.versionSource='"VERSION"'` |
| | Use what exists: Git tags, or a file such as `package.json` | `'"tag"'` or `'"manifest:package.json"'` |
| | No versions | `'"none"'` |
| **There is no `CHANGELOG.md`. Where should release notes go?** | Create `CHANGELOG.md` | `project.changelog='"CHANGELOG.md"'` |
| | Use an existing file, such as `docs/HISTORY.md` | its path |
| | No changelog file, only PR descriptions and releases | `'"none"'` |

Create `VERSION` with the *current* number, never the next one. `CHANGELOG.md` is created with the first entry. Create no file the user did not choose.

**No version means no tag and no release.** Do not ask about them then.

## The next version

For an already tagged PR, merge-pr follows its recovery instructions and skips this command. Its own tag would make the original number look taken.

```sh
prw version --change breaking|feature|fix|internal [--pr <number>] [--github] --base <target> -- <flags of the call>
```

The program reads the target branch, all tags, the changelog and, with `--github`, the titles of merged PRs, because a number can be taken although its tag is missing. Flags win, then `--change` with `prepPr.bump`. Without `--change`, the step stored in the notes file counts. It handles formats with and without `v`, four numbers, versions below 1.0 and pre-releases.

- If `skippedVersions` lists numbers, the PR changelog already contains them. Keep those entries and report the next free number. When `confirm` is false and there are no questions, use it without asking about the number or the `confirmVersion` setting. Never change an exact request or a release already prepared or tagged this way.
- `questions` is not empty: ask them. Sources disagree, or there is no version yet.
- `confirm` is true: confirm the number. It is true for a `major` step, for an exact number from the notes file and for the first version, even with `mergePr.confirmVersion: false`. An exact number that the user gives with `--version` is then not confirmed again, even if it is a `major` step, unless it is the first version or `questions` is not empty. The next pre-release number is not confirmed either.
- `next` is the number as the version file writes it. **`tag` is the name for tags, the GitHub release and `prw go tags`.** They can differ: `1.2.4` in `package.json`, and `v1.2.4` as the tag.
- **Older release lines:** the number is counted from the highest one of the whole repository. For a fix on a branch such as `release-1.x`, the user gives the exact number (`--version v1.9.4`). It only has to be higher than the branch's own and free. `latest` is then false, so create the GitHub release with `--latest=false`.
- `manifests` lists further files that repeat the version. `prw release prepare` changes them.
- Pre-releases: `v1.0.0-beta.5` is followed by `v1.0.0-beta.6`. Leaving the pre-release needs `--version v1.0.0` from the user.
- `mergePr.deferRelease: true` takes precedence. Keep numbered notes with the requested bump on the target until the batch release. Skip per-PR version selection and publication.
- `mergePr.versionPerPr: false`: there is no number, tag or release for this PR. Its notes go under `## [Unreleased]`.

`prep-pr` only stores the step in the notes file. Only `merge-pr` assigns the number.

## Versions only from tags

If `source` is `"tag"`, the tag is the only record of the number. Without it, the next PR would get the same number again. So if the user declines the tag, or `mergePr.tag` is `"never"`, ask before preparing the release commit:

- **Allow the tag** for this PR (recommended).
- **Keep the number in a file** from now on: `VERSION`, or a file such as `package.json`. This also changes `project.versionSource`.
- **Merge this PR without a version.** Its notes go under `## [Unreleased]`, or into the PR description if there is no changelog, and the number stays free.

Never decide this silently. If the tag is held back after the merge because the check of the result failed, the number stays taken, and the report names the missing tag.

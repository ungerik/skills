# Consolidate pending notes

Use this procedure for `document-pr --batch` and for the notes phase of `merge-pr --full-release`. Read [settings](settings.md) and [documentation](documentation.md). Use the trusted target from project settings or the repository default. For a merge list use its verified ultimate target. Check for an existing release PR or publication first. Never collect the same changes twice.

1. Fetch the target and tags. Run `prw batch plan --base <target>`. Verify every listed PR was merged into this target and still awaits release. Include pending notes from earlier merges too. Show the pinned commit, PRs, highest requested step and any exact version. Flag conflicting requests. A dry run ends with this plan.
2. Use an authorized release branch at the pinned commit. Respect workspace rules. If it is unavailable, show the plan and explain where to prepare it. Never collect on the target or in a feature checkout with other work. Check `prw writers snapshot` and `prw writers compare` before editing.
3. On a clean branch run `prw batch collect --base <target>`. This replaces only the planned numbered files with `_PR_CHANGELOG.md` in the working tree. If a draft already exists, skip collection. Never overwrite edits. Require `prw batch check-draft --base <target>` to match the original commit, PR set and version request before using the draft.
4. Review the draft against each original file on the target. Combine repeated headings and remove duplication while keeping all user-visible changes, links, compatibility warnings and the version request. Keep the notes unstaged. Verify the draft again, inspect the diff including the untracked file and recheck the target. If anything drifted, preserve edits and reconcile before continuing.

For `document-pr --batch`, report the files, included PRs, requested step and outstanding questions. End here. Leave the changelog, version and GitHub alone. The user can later run `merge-pr --full-release` in this checkout.

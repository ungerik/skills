# Release merged changes

Work from the fetched trusted target. Use [settings](settings.md), [CI and deployment](ci.md) and [T3 Code](t3-code.md) when applicable. Never dispatch anything in a dry run. Verify existing deployments and publication before retrying. Never move a tag.

## Testing deployment with --quick-release

1. Pin the target commit. Check required tests, CI and integration results for that exact revision. Preserve normal quality requirements. Do not select quick PR review mode.
2. Read `project.quickDeploy`. With `none`, report unsupported. With `auto`, locate an existing testing deployment for the pinned commit. If none exists, identify a documented lightweight deployment path or stop and explain what is missing. For a named workflow verify its trusted definition, trigger, environment and outputs before dispatch. Reuse an existing matching run. Otherwise run only the authorized deployment for this revision, verifying the actual run SHA. Follow tool permission rules.
3. Build only artifacts required to test the deployment. Skip optional distributions, signing, permanent versions, tags, publication and downstream release updates. If inseparable, stop. Keep download links on the last verified publication. Verify the deployed revision and smoke checks, report the URL, commit, tests, skipped artifacts and pending work. Leave all notes for the full release.

## Full release with --full-release

1. Fetch tags and target. Recover a matching open or merged release PR before creating one. On resume follow [recovery](recovery.md) and finish only missing work, including verification and publication. Never duplicate a batch. For an already merged release PR verify its original inputs from its parent and merged diff.
2. For a new release follow [batch notes](batch.md), including checking and reusing a draft left by `document-pr --batch`. Compare any exact request or override with the highest requested step using [versions](versions.md). Resolve disagreements before committing. Stop if versions are disabled or publication is forbidden until resolved.
3. Parse `releaseArguments` with `prw args --skill prep-and-merge-pr -- <releaseArguments>` for the two sets of flags. These enable versioning just for this release PR. Follow [preparation](prep-pr.md) on the release branch with `--skill prep-pr`, then the ordinary single-PR merge steps with `--skill merge-pr` and the release PR number. Use the agreed bump or exact version. Keep the collected body and version request through numbering. Never include the feature PR list, ordering flags or release mode in these calls. Run normal checks and reviews. Require successful checks, at least one successful review and resolution of findings before merging.
4. Re-fetch before finalizing. Recheck the target, planned batch and release PR diff. If the target moved, rescan, reconcile and review any difference. Never delete new notes silently. Verify the final changelog against every input and ensure the history records exactly which PRs it includes.
5. Apply normal tag and release decisions, including special publication order where required. Verify merged content, tag, released notes, required artifacts and deployment. Report included PRs, version and links, and any outstanding publication. A declined publication leaves the full release incomplete.

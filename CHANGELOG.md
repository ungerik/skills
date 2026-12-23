# Changelog

## [0.3.0] - 2026-12-23

### Added

- **Choose how many reviewers run together.** Use `/prepare-pr --parallel 2` to limit reviews to two at a time or `--sequential` to run one at a time. Save your preference with [`reviews.execution` and `reviews.maxParallel`](docs/settings.md#reviewers).
- **Ask for specialist reviews** with `/prepare-pr --deep`. The skills select relevant checklists even for small changes and check for interactions after the independent reviews finish.

### Changed

- **Get independent reviews in parallel by default.** Up to four readers check the same commit when the host supports it. Fixes wait for readers to stop. After a fix, reviewers check the changed code without repeating the whole review.
- **Check saved specialist names when upgrading.** Unknown names in `reviews.gstackReview.specialists` now fail validation. The [supported names](shared/references/reviews.md#specialist-domains) are `security`, `data-migration`, `api-contract`, `design`, `performance`, `state-machines`, `testing`, `maintainability`, `simplification` and `cross-cutting`.

## [0.2.0] - 2026-12-22

### Added

- **Choose which models write documentation, release notes, and PR text** with `documentation.models` and `documentation.timeoutMinutes` in the [settings reference](docs/settings.md#documentation-and-preparation). By default, the skills try Gemini 4 Neon (`high` effort) in Antigravity, then Astra 6.3 in Codex, and fall back to the current model if earlier models are unavailable, out of usage, or blocked by repository configuration.
- **Check documentation writer readiness before running** with `--doctor` and `--dry-run`, including whether Antigravity has usage left and whether the repository (or a nested repository) contains configuration that rules it out.
- **Propose documentation edits for another branch without touching your checkout** when running `/document-pr <number>` from a different branch or updating release text after the final push in `/merge-pr`.

### Fixed

- **Stop timed-out reviewers and commands cleanly on Windows.** Stopping an AI reviewer or other command at its time limit previously ended with an error and left the program running. They are now ended together with everything they started. (Tested only with a simulated Windows.)
- **Stop programs left running by a Codex reviewer.** Programs that a Codex reviewer had started could go on running after the review ended; they are now ended when the review finishes.
- **Reject local branches or tags named like the target branch.** A local branch or tag with a name such as `origin/main` could take the place of the fetched target branch and provide the settings. The skills now stop and ask you to rename it.
- **Block `git --output` in Claude Code reviews.** Claude Code as a reviewer can no longer write files with the `--output` option of Git commands.

## [0.1.0] - 2026-12-22

### Added

- **Preview a draft pull request** with the [first-run tutorial](docs/first-preview.md). See which checks and reviewers would run before sharing your work.
- **Publish, document and merge a pull request** with the [workflow guide](docs/how-to.md), including how to resume after a timeout.
- **Look up flags and defaults** in the [command reference](docs/commands.md) and [settings reference](docs/settings.md). The [release notes guide](docs/release-notes.md) explains how two pending fixes get different version numbers.

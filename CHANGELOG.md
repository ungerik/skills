# Changelog

## [0.17.1] - 2026-12-31

### Changed

- Merge commands now choose routine patch and minor versions automatically and explain the choice. Set `mergePr.confirmVersion` to `true` to confirm routine increments. The skills still ask about first releases, automatic major increases, exact versions from PR notes and conflicting version sources.

### Fixed

- `merge-pr` now remembers your merge request through fixes, review limits and CI waits. If you say “fix the issues”, it tests the fixes and continues without asking you to approve the merge again. It reports incomplete reviews and still waits for required checks and approvals. The same applies once `prep-and-merge-pr` enters its merge phase.

## [0.17.0] - 2026-12-31

### Added

- **Prepare PRs while they wait.** Give `merge-pr` several PRs in merge order or use `--after` in separate worktrees. Local preparation can resolve conflicts and run checks before a prerequisite lands. Each merge still checks the final branch and CI. Use `--after-release` to wait for publication.
- **Work with stacked PRs.** Use `prep-pr --stack-on 123` to request a stack. Existing stacks are detected automatically. Ordering independent PRs keeps their GitHub bases unchanged.
- **Release several changes together.** Use `merge-pr --defer-release` to keep numbered notes, `--quick-release` to deploy for testing, or `--full-release` to publish a reviewed batch. Use `document-pr --batch` to edit the combined notes before publication.

## [0.16.0] - 2026-12-29

### Added

- **Expose Antigravity plugin skills to ACP clients (such as T3 Code) via `~/.gemini/config/skills.json`.** Because `agy acp` does not load plugins from `~/.gemini/config/plugins/`, `--install` and `install antigravity` now safely merge `~/.gemini/config/plugins/ship-request/skills` into `~/.gemini/config/skills.json` without touching existing `entries`, `inherits` or filtered entries, and refuse to create duplicates over existing copies. Pass `--remove` before uninstalling the plugin or switching to prefixed copies. See [Antigravity in ACP clients](README.md#antigravity-in-acp-clients).
- **Detect unexposed Antigravity plugins in `--doctor`.** `--doctor` remains read-only and reports under **Pull request skills** when an installed `ship-request` plugin in `~/.gemini/config/plugins/` is not exposed via `~/.gemini/config/skills.json` (or `~/.gemini/config/skills/`), or when `~/.gemini/config/skills.json` is unreadable, with the command to fix it.
- **Recognize `skills.json` in Antigravity skill discovery and status.** Discovery, naming, custom prefix detection and `install status` now read `~/.gemini/config/skills.json` (including `entries`, `inherits`, `include_only` and `exclude`), skip Antigravity plugins disabled in `~/.gemini/config/config.json`, and deduplicate resolved paths.

### Fixed

- Recognize Antigravity plugin names from `~/.gemini/config/plugins/<plugin>/skills/` correctly instead of taking `skills` as the plugin name.

## [0.15.1] - 2026-12-27

### Fixed

- **Allow Antigravity to write documentation in repositories with `.agents/plugins/marketplace.json`.** A regular `.agents/plugins/marketplace.json` plugin listing (such as for Codex) no longer counts as runnable repository configuration, while links, folders with that name, real plugin folders beside it and other configuration files still skip Antigravity.

## [0.15.0] - 2026-12-27

### Added

- **See when a newer release is available.** All four skills show [how to update](README.md#install) once per run, including with `--doctor`. They never install updates themselves.
- If the PR changelog already has the proposed version, the skills keep the entry and pick the next free number without asking for routine confirmation.

### Fixed

- The [Antigravity instructions](docs/review-skills.md) now create the skills folder before linking Matt Pocock's review skill.

## [0.14.0] - 2026-12-27

### Added

- **Choose who writes a squash commit message with [`mergePr.message`](docs/settings.md#the-message-of-a-squash-commit).** With `"notes"` (the default), `merge-pr` and `prep-and-merge-pr` write the PR title with its number, this PR's release notes (or a short summary if there are none), and `Co-authored-by` lines for other people who wrote commits, excluding the PR author, bots and known AI tools. In T3 Code this uses `gh` without asking, because T3 Code's merge tool cannot set a commit message. Set `"github"` to leave the message to GitHub's repository setting instead. Merge commits, rebases and required merge queues always keep GitHub's message.

### Changed

- **Ask only about consequential merge settings.** `merge-pr` and `prep-and-merge-pr` now ask only about `mergePr.tag` and `mergePr.release` until the repository's `.ship-request.json` decides them, and about `mergePr.targetRace` until the repository file, `~/.ship-request.json` or a flag decides it. `method`, `message`, `deleteBranch`, `versionPerPr` and `confirmVersion` are used without asking (including values from `~/.ship-request.json`), and one line in the summary names the method, who writes the message and what happens to the branch. The version number is still confirmed by default. When upgrading, values already saved in `~/.ship-request.json` for `method`, `deleteBranch`, `versionPerPr` or `confirmVersion` take effect without confirmation, and squash merges use the `"notes"` message by default.
- **Respect branch-level merge method restrictions.** When GitHub forbids the configured merge method through repository settings, branch rulesets or required linear history, `merge-pr` and `prep-and-merge-pr` use the only allowed method automatically, or ask if several are allowed or if the method came from a flag or the repository file.

## [0.13.0] - 2026-12-27

### Added

- **Prepare, publish and merge a pull request in one run with `prep-and-merge-pr`.** Run `/prep-and-merge-pr` (or `$prep-and-merge-pr` in Codex) on your branch to run the preparation steps and then the merge steps without a second call. It works on the current branch, takes no PR number, accepts the flags of both `prep-pr` and `merge-pr` except `--draft` and `--watch`, ignores `prepPr.draft` and `prepPr.watch`, and asks merge, version, tag and release questions at the start where it can. See the [command reference](docs/commands.md#prep-and-merge-pr) and [workflow guide](docs/how-to.md#publish-and-merge-in-one-run).
- **Merge only when preparation finishes cleanly.** After publishing, `prep-and-merge-pr` continues to the merge part only if every required check passed, at least one code review succeeded with no unreviewed code after it, no finding that must be fixed is open, nobody requested changes, and no comment or question waits for an answer. Otherwise the PR stays open, the report names what is in the way, and it does not offer to merge anyway: fix the problem and repeat `/prep-and-merge-pr`, or run `/merge-pr` separately.
- **Resume safely after a prepared release.** Repeating `/prep-and-merge-pr` on the same branch continues from where an earlier run stopped. If a release commit is already prepared and nothing is new, it goes straight to the merge part. If anything changed since, it stops before making changes, explains what is new, and offers to take the release back with a new commit (after you confirm the diff) before preparing again.

### Changed

- **Include `prep-and-merge-pr` in installation, custom prefixes and diagnostics.** The `ship-request` plugin, `--install`, `--doctor` and `--config` now cover all four skills. Prefixed skill names are limited to 64 characters. The existing skills (`prep-pr`, `document-pr` and `merge-pr`) continue to behave as before.

## [0.12.1] - 2026-12-27

### Fixed

- **Allow read-only Codex reviews to run commands in repositories with `.claude`, `.codex` or `.mcp.json`.** Marking such repositories as untrusted previously caused Codex to ask for approval before every command, including `git diff`, and reject each one automatically because nobody can answer. Codex reviews now run with `approval_policy="never"`, while keeping the read-only sandbox and untrusted setting so repository MCP servers still do not start.
- **Do not count a Codex answer if it could not read the repository.** Codex previously exited with status 0 even when every command was rejected or blocked by its sandbox, so a "Review blocked" reply counted as a finished review. The skills now inspect Codex's JSON event stream and reject an answer when none of its commands could run (or when it ran no command and the change was not passed in the prompt). When Codex writes documentation and cannot run commands, the skills move on to the next model in `documentation.models`. (Sandbox detection for Linux `bwrap` was tested only with a simulated Codex.)
- **Include Codex's own error message when a run fails.** Failure reasons now include the error reported in Codex's event stream alongside the end of its error output.

## [0.12.0] - 2026-12-27

### Added

- **Use `prep-pr`, `document-pr` and `merge-pr` in Grok Build (formerly Cursor).** Install the `ship-request` plugin in the terminal with `grok plugin marketplace add ungerik/skills` and `grok plugin install ship-request --trust` (or reuse an existing Claude Code plugin installation). For the Grok Build app and older versions of Cursor, use `skills.sh` or the GitHub CLI with `cursor` as the agent. See [Install](README.md#install) and [Install the review skills](docs/review-skills.md).
- **Detect Grok Build automatically for checks, reviews and setup.** `--doctor`, `--config`, `--install` and normal runs recognize Grok Build and older `cursor-agent` setups, find verified review skills across Grok Build, Cursor, shared and Claude Code folders, choose Claude Code for automatic adversarial reviews, and keep Grok Build's API key and session variables out of external reviewers and documentation writers.

### Changed

- **Prefer a loaded review skill over an unloaded plugin.** When more than one verified copy of a review skill is installed, the skills now choose a copy that is loaded in the current session before falling back to an unloaded plugin.

### Fixed

- **Ignore hashes when comparing installed plugin versions.** Digits inside a hash in a plugin's folder path no longer count as a version number when selecting the newest installed copy.

## [0.11.0] - 2026-12-27

### Added

- **Install the skills under names with your own prefix**, such as `/erik-prep-pr`, `/erik-document-pr` and `/erik-merge-pr`. Run `/prep-pr --install --prefix erik` in an agent or `install copy --folder <folder> --prefix erik` from a clone; omit the name after `--prefix` to reuse your existing prefix or start with `ship-request`. Because plugin names are fixed, prefixed skills are installed as copies instead of the plugin. See [Names with your own prefix](README.md#names-with-your-own-prefix).
- **Keep the skills working together under any name.** The three skills find each other next to the running skill and in the agent's skill and plugin folders, even with different prefixes or a mix of copies and a plugin. Help, version output, configuration hints and next-step commands use the installed names automatically.
- **Check the pull request skills in `--doctor`.** A new **Pull request skills** section lists `prep-pr`, `document-pr` and `merge-pr`, their installed names, and whether each is ready, installed but not loaded, or not found.

## [0.10.0] - 2026-12-27

### Added

- **Limit how many review rounds run before asking** with [`reviews.maxRounds`](docs/settings.md#reviewers) in `.ship-request.json` or [`--review-rounds <count>`](docs/commands.md#prep-pr-and-merge-pr) for one run of `/prep-pr` or `/merge-pr`. The first review counts as round 1 (including Claude Code's `--fix` pass), and each review of fixes adds one; retries of failed reviewers stay in the same round. Setting it to `0` turns the limit off.

### Changed

- **Reviews now pause and ask after 10 rounds by default.** Previously only the time budget (`reviews.timeLimitMinutes`, 240 minutes) limited the review loop, and there was no round limit. Now, after findings of the 10th round are fixed and checked, any unreviewed code changes, open required findings or failed review make the agent ask whether to continue for another 10 rounds, publish or merge with those points listed in the PR, or stop (asking before pushing to an existing PR). Unattended runs that need more than 10 rounds now wait for an answer; set `reviews.maxRounds` to `0` (or pass `--review-rounds 0`) to restore unlimited rounds.

## [0.9.0] - 2026-12-27

### Added

- **Check which version of a skill is installed** with `--skill-version` on `/prep-pr`, `/document-pr` and `/merge-pr`. It prints `<skill> <version>` and stops immediately without changing anything or colliding with `--version <number>`.
- **See the skill version in `--help`.** Each skill's usage output now starts with `<skill> <version>` and lists `--skill-version` among the common flags.

## [0.8.0] - 2026-12-25

### Added

- **Read what is sent where.** The new [privacy page](PRIVACY.md) lists which services get your code and when, how to turn each one off, and what stays on your computer.
- **Recognize the plugin by its icon** in plugin lists that show one.

### Changed

- **The plugin is now called `ship-request` instead of `pr-workflow`.** The skills `/prep-pr`, `/document-pr` and `/merge-pr` keep their names. If you installed the plugin before:
  - **Claude Code** moves your setting to the new name when it updates the marketplace. Then run `/reload-plugins`, or `claude plugin install ship-request@ungerik` in a terminal.
  - **Codex:** run `codex plugin add ship-request@ungerik`, then `codex plugin remove pr-workflow@ungerik`.
  - **Antigravity:** run `agy plugin uninstall pr-workflow`, then `agy plugin install https://github.com/ungerik/skills`. (Not tested.)
- **The settings file is now called `.ship-request.json` instead of `.pr-workflow.json`.** The old name is no longer read. If you have such a file in your home folder or a repository, rename it; in a repository, the change has to be on the target branch. The schema moved to [`schema/ship-request.schema.json`](schema/ship-request.schema.json).
- **Install the review skills of other authors yourself.** `--install` no longer downloads gstack or Matt Pocock's skills. It names what is missing and links to the [commands for your agent](docs/review-skills.md). Everything already installed keeps working.

## [0.7.0] - 2026-12-24

### Added

- **Plan pushes around GitHub Actions.** `prep-pr` and `merge-pr` check which events start CI, report the active job and step, and estimate remaining time from comparable successful runs. The [CI timeline](docs/workflows.md#ci-and-trial-builds) shows how an approved trial build can run alongside PR checks.
- **Resume work in T3 Code.** The skills link the PR, check its current commit when the thread wakes and track separate builds, releases and deployments independently.
- **Build downloads from a tag before merging.** With explicit approval, `merge-pr` can tag the tested PR commit, wait for the build and preserve that commit in the merge. On resume it checks the original tag and target before continuing. The [merge diagram](docs/workflows.md#merge-pr) shows this order alongside the default of merging and verifying first.

## [0.6.1] - 2026-12-24

### Added

- **See what each skill does before you run it.** The [README](README.md) shows how the three skills fit together. The [detailed diagrams](docs/workflows.md) show which reviewers run, how the skills check fixes and when they retry, ask for a decision or stop.

## [0.6.0] - 2026-12-24

### Added

- **Install all three skills as the `pr-workflow` plugin.** Instead of cloning the repository and copying folders by hand, install `prep-pr`, `document-pr` and `merge-pr` as a plugin in Claude Code, Codex or Antigravity, or install them with `skills.sh` or the GitHub CLI. Codex updates the plugin automatically on startup; Claude Code updates automatically once you [turn on auto-update](README.md#automatic-updates-in-claude-code) or when you run its update command; Antigravity, `skills.sh` and the GitHub CLI update by command. See [Install](README.md#install). If you copied the skill folders before, delete those copies first so the skills do not appear twice. (Automatic updates in Claude Code and `npx skills update` were not tested.)
- **Published under the [MIT license](LICENSE).** The repository and all three skills now carry the MIT license.

### Changed

- **Skip personal skill copies in the installation wizard when running from a plugin.** If the skills are already in a plugin folder of your harness (`~/.claude/plugins`, `~/.codex/plugins` or `~/.gemini/config/plugins`), `--install` says so and no longer offers personal copies for that harness, avoiding duplicate skills.

## [0.5.0] - 2026-12-24

### Changed

- **Breaking: call `/prep-pr` instead of `/prepare-pr`.** The skill has a shorter name and works as before. In Codex, it is `$prep-pr`. When you update, [install `prep-pr`](README.md#install) and delete the old folder `prepare-pr` from your skills folder. Otherwise the old version stays available under its old name.
- **Breaking: rename `preparePr` to `prepPr` in `.pr-workflow.json`.** Until you do, the skills stop with an error that names the new key. In a repository, the change has to be on the target branch, because the skills read their settings there. So make and merge that change without the skills. Everyone who shares the file has to update at the same time, because version 0.4.0 does not know the new key. The [settings](docs/settings.md) in this group are otherwise the same.

## [0.4.0] - 2026-12-23

### Added

- **Get reviews from CodeRabbit and Greptile** with `/prepare-pr --coderabbit` and `/prepare-pr --greptile`. Both are off by default. Turn them on for a repository or for all your projects in the [settings](docs/settings.md#coderabbit-and-greptile). You need their command line tools and a login, but not their GitHub apps or skills. (Greptile was only tested with a simulated tool.)
- **Avoid surprise costs.** CodeRabbit only uses reviews that are included in your plan. Each service runs once per preparation, and a failed Greptile review is not repeated without asking, because each completed one can cost credits.
- **Approve files that look like secrets before they are sent.** If a changed file has a name such as `.env` or contains something that looks like a key, neither service gets anything until you agree. This finds most secrets, but [not every one](shared/references/reviews.md#coderabbit-and-greptile).

### Fixed

- **Stop if the target branch or its settings cannot be read.** Git errors were taken for a missing branch or missing settings, so the skills could continue with other settings.
- **Stop a reviewer or documentation writer that is just starting.** If you cancelled at that moment, it could go on running.
- **Do not run a program named `git` from the repository.** If your `PATH` contained a folder of the repository, the skills' own Git commands could start a program that a pull request brought along.
- **Turn off Git's file system monitor while documentation is written.** It can be a script of the pull request, like the hooks that were already turned off.
- **Recognize names of secret files in capital letters**, such as `.ENV` or `ID_RSA`.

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

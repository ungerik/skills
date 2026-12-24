# Erik’s Agent Skills

This is Erik’s collection of reusable skills for AI coding agents. They work in Claude Code, Codex and Antigravity.

| Skill | What it does |
| --- | --- |
| [`prepare-pr`](skills/prepare-pr/SKILL.md) | Takes the work on your branch, brings it up to date, tests and reviews it, fixes what it finds, and publishes it as a pull request (PR) with release notes. It never merges. |
| [`document-pr`](skills/document-pr/SKILL.md) | Keeps documentation, release notes, and the PR's title and description correct. The other two skills include these steps, and it also works alone. |
| [`merge-pr`](skills/merge-pr/SKILL.md) | Takes an existing PR, brings it up to date, gives it its version number, waits for CI, merges it, checks the result, and tags and releases it if you want. At the end, it names every file it changed. |

They support GitHub only. You can install and run each skill on its own.

## Documentation

- [Preview your first draft PR](docs/first-preview.md) without publishing it or running reviewers.
- [Publish, document or merge a PR](docs/how-to.md) and resume an interrupted run.
- Look up [commands and flags](docs/commands.md) or [settings and custom checks](docs/settings.md).
- Learn [why the version waits until merge](docs/release-notes.md) and where each PR's notes go.
- See [what changed in each version](CHANGELOG.md).

[PLAN.md](PLAN.md) describes the full design.

## Install

You need Git, Python 3.9 or newer, and the [GitHub CLI](https://cli.github.com) `gh`, logged in with `gh auth login`.

Clone this repository, then copy the skills into the folder your agent reads:

```sh
git clone https://github.com/ungerik/skills
cd skills
mkdir -p ~/.claude/skills
cp -R skills/prepare-pr skills/document-pr skills/merge-pr ~/.claude/skills/
```

| Agent | For all your projects | For one repository |
| --- | --- | --- |
| Claude Code | `~/.claude/skills` | `.claude/skills` |
| Codex | `~/.agents/skills` | `.agents/skills` |
| Antigravity | `~/.gemini/config/skills` | `.agents/skills` |

To update, pull this repository, delete the three copied folders and copy them again.

Then start a new agent session in one of your repositories and run the wizard:

```text
/prepare-pr --install
```

It shows which tools, logins and review skills are missing, offers to install them, and helps you choose settings. It changes nothing without asking. `/prepare-pr --doctor` only looks, and changes nothing.

Independent read-only reviews run concurrently by default, up to four at a time
where supported. Fixes wait for all readers to stop. See [review settings](docs/settings.md#reviewers).

`prepare-pr` can use these reviewers. Missing ones are reported and skipped, but if no code review succeeds, it asks before publishing.

- [gstack](https://github.com/garrytan/gstack)'s `review`
- [Matt Pocock's](https://github.com/mattpocock/skills) `code-review`
- Claude Code's own `/code-review`
- a second look by Codex or Claude Code that tries to break risky changes
- optionally, security reviews, [CodeRabbit, Greptile](docs/settings.md#coderabbit-and-greptile) and GitHub Copilot

Documentation, release notes, and the PR's title and description are written by the first available model with remaining usage:

1. Gemini 4 Neon in Antigravity (`agy`)
2. Astra 6.3 in Codex
3. the model running the skill

If the skill is already running on one of the first two, that model writes directly. Change the list with `documentation.models`; see [Settings](#settings).

**Reviewers and documentation writers send your code to their AI providers.** `--doctor` shows which ones are active, and each can be turned off in the settings.

## Use

In Claude Code and Antigravity, start a skill with `/`. In Codex, use `$`, such as `$prepare-pr`.

```text
/prepare-pr                       test, review, fix and publish the current branch
/prepare-pr --deep --parallel 2   add relevant specialists, up to two readers at once
/prepare-pr --sequential          run the same normal readers one at a time
/prepare-pr --quick               publish as soon as possible, with only the essential checks
/document-pr                      edit docs and notes locally and update an existing PR's title and description
/merge-pr 123                     version, merge and check PR #123, then ask about tag and release
/merge-pr 123 --tag always --release never
```

These flags work with all three skills:

| Flag | Effect |
| --- | --- |
| `--help` | Print all flags with their defaults, and what a normal run can change. |
| `--dry-run` | Fetch Git data and preview the work without editing files, running reviewers or writing to GitHub. |
| `--config` | Show every setting, its value and where it comes from. |
| `--doctor` | Check tools, logins, skills, settings and access. |
| `--install` | Start the installation wizard. |
| `--verbose` | Explain progress in more detail. |
| `--set <setting>=<value>` | Set any setting for this run. |

## Settings

The skills work without a settings file. To change defaults, put a `.pr-workflow.json` in the repository, or in your home folder for all your projects. The repository's file wins over the one in your home folder, and flags win over both. For example:

```json
{
  "verbose": true,
  "project": { "coverageMinimum": 60, "coverageTarget": 75 },
  "mergePr": { "method": "squash", "tag": "ask", "release": "ask" }
}
```

To choose who writes documentation, list models in order of preference. Each entry names a `harness` (`antigravity`, `codex`, or `claude`), a `model` name used by that program (such as those `agy models` prints), and an optional `effort`. This is the default:

```json
{
  "documentation": {
    "models": [
      { "harness": "antigravity", "model": "gemini-4-neon", "effort": "high" },
      { "harness": "codex", "model": "gpt-6.3-astra" }
    ]
  }
}
```

An empty list makes the model running the skill always write. See [all documentation settings](docs/settings.md#documentation-and-preparation).

[`schema/pr-workflow.schema.json`](schema/pr-workflow.schema.json) lists all settings with their defaults.

A PR cannot give itself permissions. The skills read repository settings from the target branch and warn about changes proposed on the PR branch. On your own branch, they can reuse [saved answers about the version source and changelog](docs/settings.md#precedence-and-scope).

## Develop

| Folder | Content |
| --- | --- |
| `skills/` | The finished skills. In each, only `SKILL.md` is written by hand. |
| `docs/` | Guides and reference material for people using the skills. |
| `shared/` | Source of everything the skills share: instructions, flags and their help texts, and a small Python helper program that only reads from GitHub. |
| `schema/` | The settings and their defaults. |
| `tools/`, `tests/` | The build script and the tests. |

Every skill folder has its own copy of the shared files, so that it also works when copied alone. After a change in `shared/` or `schema/`, create the copies again and run the tests:

```sh
tools/build.py            # with --check, it only reports outdated copies
tests/run.py              # or, for example, tests/run.py tests/test_checks.py
```

Both need only Python and Git. The tests for Go projects also need Go.

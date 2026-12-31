# Erik’s Agent Skills

[![Tests](https://img.shields.io/github/actions/workflow/status/ungerik/skills/tests.yml?branch=main&label=tests)](https://github.com/ungerik/skills/actions/workflows/tests.yml?query=branch%3Amain)
[![Latest release](https://img.shields.io/github/v/release/ungerik/skills)](https://github.com/ungerik/skills/releases/latest)
[![License](https://img.shields.io/github/license/ungerik/skills)](LICENSE)

This is Erik’s collection of reusable skills for AI coding agents. They work in Claude Code, Codex, Antigravity and Grok Build (formerly Cursor).

Here’s a typical pull request (PR) workflow for a GitHub project with a version number and a changelog.

![prep-pr publishes a pull request and reports CI progress. Run merge-pr separately to check trials, handle optional tags before or after merging and verify any release and deployment. Or run prep-and-merge-pr to do both in one run, which merges only if the preparation finishes without errors. All of them include the documentation steps available through document-pr.](docs/ship-request.svg)

| Skill | What it does |
| --- | --- |
| [`prep-pr`](skills/prep-pr/SKILL.md) | Takes the work on your branch, brings it up to date, tests and reviews it, fixes what it finds, and publishes it as a PR with release notes. It never merges. |
| [`document-pr`](skills/document-pr/SKILL.md) | Keeps documentation, release notes, and the PR's title and description correct. Use `--batch` to combine pending notes without committing. |
| [`merge-pr`](skills/merge-pr/SKILL.md) | Merges one or more PRs in order, waits for CI and verifies each merge. Can deploy for testing or publish one release for several PRs. It can [tag before or after merging](docs/release-notes.md#when-the-tag-starts-a-build) and check release downloads. At the end, it names every file it changed. |
| [`prep-and-merge-pr`](skills/prep-and-merge-pr/SKILL.md) | Runs `prep-pr` and then `merge-pr` in one go, if the preparation finishes without errors. If a check fails, no review succeeds or a finding stays open, it leaves the PR open and says why. |

Use `/merge-pr 124 --after 123` to resolve conflicts and test locally while #123 is open. Both PRs keep their existing GitHub targets. For a dependent feature, `/prep-pr --stack-on 123` creates a real stack. See [ordered merges and releases](docs/commands.md#ordered-merges-and-releases).

They support GitHub only. You can install and run each skill on its own.

## Documentation

- [Follow the detailed workflow diagrams](docs/workflows.md) for each skill, including reviewer selection, fixes, [CI and trial builds](docs/workflows.md#ci-and-trial-builds), retries and recovery.
- [Preview your first draft PR](docs/first-preview.md) without publishing it or running reviewers.
- [Publish, document or merge a PR, or publish and merge in one run](docs/how-to.md) and resume an interrupted run.
- See [which third-party skills each command uses](#third-party-skills) and [how to install them](docs/review-skills.md).
- Look up [commands and flags](docs/commands.md) or [settings and custom checks](docs/settings.md).
- Learn [why the version waits until merge](docs/release-notes.md) and where each PR's notes go.
- See [what is sent where](PRIVACY.md) and [what changed in each version](CHANGELOG.md).

[PLAN.md](PLAN.md) describes the full design.

## Install

You need Git, Python 3.9 or newer, and the [GitHub CLI](https://cli.github.com) `gh`, logged in with `gh auth login`.

Install all four skills as the plugin `ship-request`:

| Agent | Install | Update |
| --- | --- | --- |
| Claude Code | `claude plugin install ship-request --marketplace ungerik/skills` | [Turn on automatic updates](#automatic-updates-in-claude-code) once, or run `claude plugin update ship-request@ungerik`. |
| Codex | `codex plugin marketplace add ungerik/skills`, then `codex plugin add ship-request@ungerik` | Automatic when Codex starts. |
| Antigravity | `agy plugin install https://github.com/ungerik/skills` (for ACP clients such as T3 Code, also [register `skills.json`](#antigravity-in-acp-clients)) | Run the same command again. |
| Grok Build in the terminal | `grok plugin marketplace add ungerik/skills`, then `grok plugin install ship-request --trust` | Automatic when a session starts, or run `grok plugin update ship-request`. |

Grok Build in the terminal also loads the plugins you installed in Claude Code. If `ship-request` is one of them, you don't need to install it again. For the Grok Build app and older versions of Cursor, use one of the installers below, with `cursor` as the agent.

Other agents, or single skills, work with either of these installers. Neither updates by itself:

| Installer | Install | Update |
| --- | --- | --- |
| [skills.sh](https://skills.sh) | `npx skills add ungerik/skills -g` | `npx skills update -g` |
| GitHub CLI | `gh skill install ungerik/skills --all --scope user --agent <agent>` | `gh skill update --all` |

Use only one way per agent, or the skills appear twice. If you copied the skill folders before, delete those copies first.

At the start of a run and with `--doctor`, each skill checks GitHub for a newer release of `ship-request`. If one is available, you see a link to the update instructions above. The skills never install updates themselves.

### Names with your own prefix

If another skill has the same name, or you want to recognize yours, give these skills a prefix, such as `/erik-prep-pr`. They still find each other, even with different prefixes.

The names in a plugin are fixed, so this needs copies instead of the plugin:

```sh
git clone https://github.com/ungerik/skills ungerik-skills
python3 ungerik-skills/skills/prep-pr/scripts/prw.py install copy --folder ~/.claude/skills --prefix erik
```

Without a name after `--prefix`, the prefix is the one already used, else `ship-request`. The folder is `~/.claude/skills` for Claude Code, `~/.agents/skills` for Codex and Grok Build, and `~/.gemini/config/skills` for Antigravity. If one of the installers above put the skills for Grok Build into `~/.cursor/skills`, use that folder, or they appear twice. If older copies, or copies without a prefix, are already in the folder, the command stops and lists them with their versions; check the list, then add `--replace`.

If you already installed the plugin, copy first and then remove the plugin (`claude plugin uninstall ship-request@ungerik`, `codex plugin remove ship-request@ungerik` or `agy plugin uninstall ship-request`; in Grok Build, `grok plugin --help` shows how), or the skills appear twice. In Antigravity, if you registered the plugin in `~/.gemini/config/skills.json`, also remove that entry before uninstalling (or from your clone with `python3 ungerik-skills/skills/prep-pr/scripts/prw.py install antigravity --remove`). Grok Build also reads the skills and, in the terminal, the plugins of Claude Code.

Copies do not update by themselves, and not from themselves: update from a current clone by running `git pull` and `install copy` again (with `--replace` after checking the list). That keeps the existing names, or changes them if you give another `--prefix`. To remove the prefix, use `--no-prefix --replace` instead of `--prefix erik`. `npx skills` and `gh skill` do not know about a prefix, and their next update can bring the names without a prefix back.

In an agent, `/prep-pr --install --prefix erik` runs the wizard step by step using the version of the skill that runs it.

### Antigravity in ACP clients

Antigravity's ACP server (`agy acp`, used by T3 Code and ACP editors) does not load plugins from `~/.gemini/config/plugins/` — it only loads standalone skills and `~/.gemini/config/skills.json`. After installing the plugin with `agy plugin install https://github.com/ungerik/skills`, register its `skills/` directory in `~/.gemini/config/skills.json` by running `/prep-pr --install` in the terminal CLI (`agy`) or:

```sh
python3 ~/.gemini/config/plugins/ship-request/skills/prep-pr/scripts/prw.py install antigravity
```

This merges the following entry into `~/.gemini/config/skills.json` without changing any existing `entries` or `inherits`:

```json
{
  "entries": [
    {
      "path": "~/.gemini/config/plugins/ship-request/skills"
    }
  ]
}
```

Start a new session for the skills to appear. Antigravity deduplicates by path in the terminal CLI, and `agy plugin install https://github.com/ungerik/skills` continues to update the skills in place. To remove the entry later, pass `--remove` to the command above **before** running `agy plugin uninstall ship-request` (or run `install antigravity --remove` from another copy/clone, or remove the entry from `~/.gemini/config/skills.json` directly).

### Automatic updates in Claude Code

Claude Code updates plugins from other authors only if you allow it. Run `/plugin`, open **Marketplaces**, select `ungerik` and turn on auto-update. Or set it in `~/.claude/settings.json`:

```json
{
  "extraKnownMarketplaces": {
    "ungerik": {
      "source": { "source": "github", "repo": "ungerik/skills" },
      "autoUpdate": true
    }
  }
}
```

### First run

Start a new agent session in one of your repositories and run the wizard:

```text
/prep-pr --install
```

It shows which tools, logins and review skills are missing and how to get them, and helps you choose settings. It changes nothing without asking. You [install the review skills](docs/review-skills.md) yourself, because they come from other authors. `/prep-pr --doctor` only looks, and changes nothing.

Independent read-only reviews run concurrently by default, up to four at a time
where supported. Fixes wait for all readers to stop. See [review settings](docs/settings.md#reviewers).

Documentation, release notes, and the PR's title and description are written by the first available model with remaining usage:

1. Gemini 4 Neon in Antigravity (`agy`)
2. Astra 6.3 in Codex
3. the model running the skill

If the skill is already running on one of the first two, that model writes directly. Change the list with `documentation.models`; see [Settings](#settings).

**Reviewers and documentation writers send your code to their AI providers.** See [Privacy](PRIVACY.md) for what is sent where and what stays on your computer.

## Third-party skills

`ship-request` recognizes two optional [review skills](docs/review-skills.md). By default, `prep-pr` reports and skips missing reviewers and asks before publishing if no code review succeeds. `document-pr` uses no reviewers. `prep-and-merge-pr` uses what `prep-pr` and `merge-pr` use.

| Skill or file | Used by | What it does |
| --- | --- | --- |
| [gstack](https://github.com/garrytan/gstack) `review` (also called `gstack-review`) | `prep-pr` | Reviews the whole change. |
| Optional [specialist checklists](shared/references/reviews.md#specialist-domains) in gstack’s `review` folder | `prep-pr`, `merge-pr --security` | `prep-pr` selects checklists by review depth, flags and settings. `merge-pr` uses only the security checklist, when enabled, for code it changed itself. |
| [Matt Pocock’s](https://github.com/mattpocock/skills) `code-review` | `prep-pr` | One reader checks repository conventions (Standards). A second checks the change against the request (Spec) when one is available. |

None of the four commands calls `gstack-ship`, `gstack-document-release`, `catch-up` or Matt Pocock’s `pr`. For [Copilot replies](shared/references/copilot.md#handling-the-comments), `prep-pr`, `merge-pr` and `prep-and-merge-pr` follow your own comment rules, which can refer to a skill such as `leaving-pr-comments`.

### Built-in reviews and services

- `prep-pr` can use Claude Code’s built-in `/code-review` and `/security-review`. The latter compares the whole branch, so it cannot review a merge patch.
- `prep-pr` and `merge-pr` can ask Codex or Claude Code for a second look at risky changes. Both handle GitHub Copilot feedback and can request a review.
- `prep-pr` calls [CodeRabbit and Greptile](docs/settings.md#coderabbit-and-greptile) through their command-line tools when enabled. Neither service needs its own skill.

### What `--doctor` checks

`--doctor` checks what the current command needs in this agent, with your settings and flags. It reports tools and logins, GitHub repository access, settings, installed PR skills and documentation writers. It runs no reviews.

- If either review skill is needed, **Skills of others** lists both. It checks names, contents and origin, and whether the skills are loaded if the agent supplies its session list. Only enabled reviewers count toward the result.
- For Claude Code, CodeRabbit and Greptile, it checks the relevant command-line tools and logins. It also checks whether a personal or project skill hides Claude’s built-in `/code-review`. Claude can show as ready even when its security review cannot cover a merge patch.
- In Antigravity, **Pull request skills** also checks whether an installed `ship-request` plugin in `~/.gemini/config/plugins/` is exposed to ACP clients via `~/.gemini/config/skills.json` (or `~/.gemini/config/skills/`) and flags unexposed plugins or an unreadable `skills.json` under `Needs attention`.
- It does not check Copilot access, personal comment rules or unrelated installed skills.

When a run needs gstack, `--doctor` lists all ten checklists and checks each file’s path, heading and body. A fresh installation can have a working core review and lack some files.

**Only selected checklists count toward `Needs attention`.** With default settings, `/prep-pr --doctor` requires none and `/merge-pr --doctor --security` requires only security. With `--deep`, the scheduler adds specialists based on the diff, which `--doctor` does not analyze.

To require all ten for this check, enable gstack and clear any exclusions for this call only. Look for ten `ready` rows under `Gstack specialist checklists`.

```text
/prep-pr --doctor --set reviews.gstackReview.enabled=true --set reviews.gstackReview.level=all --set reviews.gstackReview.excludeSpecialists=[]
```

## Use

In Claude Code, Antigravity and Grok Build, start a skill with `/`. In Codex, use `$`, such as `$prep-pr`. If another skill has the same name, use the plugin's name too: `ship-request:prep-pr`.

```text
/prep-pr                          test, review, fix and publish the current branch
/prep-pr --deep --parallel 2      add relevant specialists, up to two readers at once
/prep-pr --sequential             run the same normal readers one at a time
/prep-pr --quick                  publish as soon as possible, with only the essential checks
/document-pr                      edit docs and notes locally and update an existing PR's title and description
/merge-pr 123                     calculate the version, settle tag and release choices, merge and verify PR #123
/merge-pr 123 --tag always --release never
/prep-and-merge-pr                publish the current branch and merge it if nothing went wrong
```

These flags work with all four skills:

| Flag | Effect |
| --- | --- |
| `--help` | Print the skill's version, all flags with their defaults, and what a normal run can change. |
| `--skill-version` | Print the skill's version and end. |
| `--dry-run` | Fetch Git data and preview the work without editing files, running reviewers or writing to GitHub. |
| `--config` | Show every setting, its value and where it comes from. |
| `--doctor` | Check tools, logins, skills, settings and access. |
| `--install` | Start the installation wizard. |
| `--prefix [name]` | With `--install`: call the skills `<name>-prep-pr` and so on. Without a name, it suggests the one already used, else `ship-request`. |
| `--verbose` | Explain progress in more detail. |
| `--set <setting>=<value>` | Set any setting for this run. |

## Settings

The skills work without a settings file. To change defaults, put a `.ship-request.json` in the repository, or in your home folder for all your projects. The repository's file wins over the one in your home folder, and flags win over both. For example:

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

[`schema/ship-request.schema.json`](schema/ship-request.schema.json) lists all settings with their defaults.

A PR cannot give itself permissions. The skills read repository settings from the target branch and warn about changes proposed on the PR branch. On your own branch, they can reuse [saved answers about the version source and changelog](docs/settings.md#precedence-and-scope).

## Develop

| Folder | Content |
| --- | --- |
| `skills/` | The finished skills. In each, only `SKILL.md` is written by hand. |
| `docs/` | Guides and reference material for people using the skills. |
| `shared/` | Source of everything the skills share: instructions, flags and their help texts, and a small Python helper program that only reads from GitHub. |
| `schema/` | The settings and their defaults. |
| `.claude-plugin/`, `plugin.json` | What makes this repository installable as a plugin. Claude Code and Codex read the first, Codex and Antigravity the second. Grok Build accepts the same files. |
| `assets/` | The plugin's icon and GitHub's social preview image. `icon.svg` and `social-preview.svg` are the originals, the PNG files are made from them. |
| `tools/`, `tests/` | The build script and the tests. |

Every skill folder has its own copy of the shared files, and the combined workflows include the steps they use, so that each skill works when copied alone. After a change in `shared/`, `schema/`, or a skill entry point, create the copies again and run the tests:

```sh
tools/build.py            # with --check, it only reports outdated copies
tests/run.py              # or, for example, tests/run.py tests/test_checks.py
```

Both need only Python and Git. The tests for Go projects also need Go. GitHub runs both for every pull request.

Claude Code updates an installed plugin only when its version changes. `/merge-pr` and `/prep-and-merge-pr` raise it in `VERSION` and in both `plugin.json` files, and a test fails if they differ.

## License

[MIT](LICENSE)

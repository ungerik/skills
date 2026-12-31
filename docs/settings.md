# Pull request settings

Each skill reads the same [JSON schema](../schema/ship-request.schema.json).
All settings are optional. The tables give built-in defaults. Use
`/prep-pr --config` to see the value and source of each setting in your
project. In Codex use `$prep-pr --config`.

## Precedence and scope

Later sources take priority, in this order.

1. Built-in defaults
2. `~/.ship-request.json` in your home directory
3. `.ship-request.json` at the root of the PR's **target branch**
4. [Command flags](commands.md) and answers for this run

Objects combine key by key. Arrays replace the previous array. A settings
file with duplicate or unknown keys fails validation. If Git cannot
read the fetched target branch or its settings file, the skills stop instead of
using other settings. The optional top-level `$schema` string is for editors.
The top-level boolean `verbose` defaults to `false` and adds detail to progress
messages.

The skills warn about proposed settings on the current branch. For your own
branch before publication or your own PR in the same repository, they can
reuse two saved answers from it, `project.versionSource` and `project.changelog`.
Forks get no such exception. If a local branch or tag has the same name as the
fetched target branch (such as `origin/main`), the skills stop with an error
and ask you to rename it so it cannot take the place of the target branch's
settings.

To preview a one-run change, pass a dotted key to `--set`. Values are read
as JSON when possible, otherwise as text. `--no-fix` wins even if a later
override tries to enable automatic fixes.

```text
/prep-pr --config --set prepPr.draft=true --set reviews.onMissing=ask
```

To share those defaults, merge these keys into the repository file.

```json
{
  "prepPr": { "draft": true },
  "reviews": { "onMissing": "ask" }
}
```

## Project

All keys here belong under `project`.

| Key | Default | Accepted values and effect |
| --- | --- | --- |
| `base` | `"auto"` | Nonempty branch name. Automatic selection uses the existing PR's target or the repository default. |
| `branchPrefix` | `"auto"` | String such as `"team/"`. Automatic selection uses instructions or recent branches. |
| `assumeRelevant` | `false` | Boolean. Skip asking whether to proceed with apparently obsolete work. |
| `checks` | `"auto"` | Detect checks, replace them with a list, or combine them with [custom checks](#custom-checks). |
| `reuseResults` | `true` | Boolean. Reuse matching check results, including known failures. |
| `coverageMinimum` | `60` | Number from 0 to 100. Offer tests below this percentage of changed code. Zero turns off the minimum. |
| `coverageTarget` | `75` | Number from 0 to 100. Report gaps below the greater of this value and the minimum. |
| `ciTimeoutMinutes` | `60` | Number at least 1. Time to wait for CI before reporting back. |
| `versionSource` | `"auto"` | `auto` looks for `VERSION` and asks if absent. Choose `VERSION`, `tag`, `manifest:<path>` such as `manifest:package.json`, or `none`. |
| `changelog` | `"auto"` | `auto` looks for `CHANGELOG.md` and asks if absent. Choose a nonempty file path or `none`. |
| `manifests` | `"auto"` | Discover [known files](../shared/prw_lib/versions.py) repeating the current number, or supply an array of nonempty paths. Use `[]` for no additional files. |
| `quickDeploy` | `"auto"` | Verify an existing testing deployment or use the documented lightweight path. Set a workflow name for a separate deployment or `"none"` to disable. |
| `prepareCommand` | `null` | Command or null. Run as the last edit before the release commit. |
| `tagCommand` | `null` | Command or null. Run the repository's tag or release script in a temporary clone at the verified commit. [Early tagging](release-notes.md#when-the-tag-starts-a-build) requires a script that can target the tested PR commit. |

## Custom checks

A list replaces detection. An object accepts `auto` (boolean) and `steps`
(array). With a nonempty `steps` array, include `"auto": true` to keep
detection. Detection looks for Make targets, package scripts, CI commands
and Go checks. Identical commands in the same folder can collapse into one.

For example, this repository can check its generated copies alongside
detected checks with the following repository settings.

```json
{
  "project": {
    "checks": {
      "auto": true,
      "steps": [
        {
          "id": "skill-copies",
          "kind": "test",
          "run": ["python3", "tools/build.py", "--check"],
          "quick": true
        }
      ]
    }
  }
}
```

A command is a nonempty argument array of strings or a nonempty string.
The check runner splits strings into arguments with shell quoting rules.
It performs no shell expansion. File patterns start at the repository root.
`*` and `?` stay within one folder, while `**` crosses folders.

| Check field | Default | Meaning |
| --- | --- | --- |
| `id` | Required | Unique nonempty string for use in `after`. |
| `run` | Required | Command to run. |
| `kind` | `"custom"` | Default order is `generate`, `format`, `lint`, `typecheck`, `build`, `test`, `custom`. |
| `after` | `[]` | Array of IDs that must run first. Unknown IDs and cycles are errors. |
| `cwd` | `"."` | Nonempty working directory relative to the repository, within it. |
| `check` | `null` | Optional read-only command. If it fails and fixes are allowed, run `run` and check again after success. |
| `success` | `"exit-zero"` | `empty-output` also requires blank standard output from `check`, or from `run` when there is no `check`. |
| `inputs` | `"auto"` | All measured files or an array of glob patterns. Recognized dependency and tool configuration files count independently. |
| `writes` | `[]` | Array of output globs. Unexpected writes are reported and prevent reuse. |
| `env` | `[]` | Array of variable names matching `^[A-Za-z_][A-Za-z0-9_]*$`. These track dependencies without assigning values. |
| `external` | `[]` | Array of external dependency names, such as `["postgres"]`. Limits reuse of local results to the same session. |
| `quick` | `false` | Boolean. Include this check in quick mode. Formatting already qualifies. |
| `timeoutMinutes` | `15` | Positive number. Applies to each command invocation. |

## Documentation and preparation

Configured documentation writers send your change to their AI providers
(by default Google and OpenAI). Set `documentation.models` to `[]` to keep
writing on the current model.

| Key | Default | Accepted values and effect |
| --- | --- | --- |
| `documentation.level` | `"full"` | `full` includes the documentation audit. `essential` covers notes, title and description. |
| `documentation.models` | Gemini 4 Neon (`high` effort) in Antigravity, then Astra 6.3 in Codex | Ordered array of writer objects. Each requires `harness` (`antigravity`, `codex` or `claude`) and a nonempty `model` name, and accepts optional `effort` (string or `null` for the program's default). Empty array `[]` always uses the current model. |
| `documentation.timeoutMinutes` | `30` | Number at least 1. Time limit per model attempt. |
| `prepPr.rebase` | `true` | Boolean. Rebase before checking the branch. |
| `prepPr.bump` | `"auto"` | Choose by [change type](release-notes.md#choosing-the-number), use `smallest`, or choose `major`, `minor`, `patch` or `micro`. |
| `prepPr.draft` | `false` | Boolean. Create new PRs as drafts. Ignored by `prep-and-merge-pr`. |
| `prepPr.watch` | `false` | Boolean. Wait for CI and feedback after publishing. Ignored by `prep-and-merge-pr`. |

If the skill is already running on a listed model, that model writes
directly. Otherwise the skills try `documentation.models` in order and use
the first model that is available and has remaining usage, moving on if a
program is missing, not logged in, out of usage, fails, times out, gives no
answer or, for Codex, could not run any of its commands. Antigravity reports
remaining usage in advance; Codex and Claude
Code report it only when they refuse. Antigravity is skipped in any
repository containing configuration that it would run without asking, such as
`.agents/hooks.json` or `.gemini/config.json`, even if Git ignores the file or
it is inside a nested repository. Git hooks and Git's file system monitor
are disabled for every documentation writer.
If none can write, the current model writes. This applies
in quick mode too (at level `essential`), and the final report names who
wrote and which preferred models could not.

This example shows the default writer order:

```json
{
  "documentation": {
    "models": [
      { "harness": "antigravity", "model": "gemini-4-neon", "effort": "high" },
      { "harness": "codex", "model": "gpt-6.3-astra" }
    ],
    "timeoutMinutes": 30
  }
}
```

See the [documentation rules](../shared/references/documentation.md) for
how writers run and return proposals when another branch is checked out.

## Reviewers

Reviewers send code to their configured providers. The following keys
belong under `reviews`.

| Key | Default | Accepted values and effect |
| --- | --- | --- |
| `execution` | `"auto"` | Run independent readers concurrently when supported. `parallel` also reports any fallback. `sequential` runs one at a time. |
| `maxParallel` | `4` | Positive integer across providers and nested readers. Available capacity and provider limits may reduce it. |
| `autoFix` | `true` | Boolean. Fix verified findings automatically. Turning this off also disables Claude Code's fixes. |
| `maxRounds` | `10` | Nonnegative integer. Review rounds before asking how to go on. The first review is round 1, and each review of the fixes is one more. Findings of the last round are still fixed and checked. Zero removes the limit. |
| `timeLimitMinutes` | `240` | Nonnegative number. Overall review and fix budget. Zero removes the limit. |
| `onMissing` | `"continue"` | `continue`, `ask` or `stop` if a reviewer is missing. Preparation still asks before publishing if no code review succeeded. |
| `copilot.request` | `false` | Boolean. Request a review during preparation. Merging requires an explicit `--copilot` request. |
| `copilot.timeoutMinutes` | `15` | Number at least 1. Wait this long for a requested review. |

Each row below is an object under `reviews`. These six accept `model` and
`effort` (strings or null, both default to `null` for the agent's defaults),
`timeoutMinutes` (number at least 1) and `enabled` (boolean except for
`adversarial`). The table gives the remaining settings and their defaults.

| Object | Enabled | Minutes | Additional keys |
| --- | --- | --- | --- |
| `gstackReview` | `true` | 30 | `skill` defaults to `"auto"`. `level` is `standard` (default), `deep` for relevant specialists or `all` for every checklist. `specialists` adds and `excludeSpecialists` removes [named specialists](../shared/references/reviews.md#specialist-domains). Each list defaults to `[]`. |
| `standards` | `true` | 20 | `skill` defaults to `"auto"`. Checks coding standards. |
| `spec` | `true` | 20 | `skill` defaults to `"auto"`. Checks against the request or specification when available. |
| `claudeCodeReview` | `true` | 30 | `level` accepts `low`, `medium` (default), `high`, `xhigh`, `max`. Boolean `fix` defaults to `true`. |
| `security` | `false` | 30 | `gstackSpecialist` and `claudeSecurityReview` are booleans, both `true`. The schema accepts `skill` (default `"auto"`). The gstack specialist uses `gstackReview.skill`. |
| `adversarial` | `"risk"` | 10 | `enabled` accepts `risk`, `always`, `never`. `reviewer` accepts `auto` (default), `codex` or `claude`. Automatic selection uses Codex from Claude Code and Claude from Codex, Antigravity or Grok Build. |

For example, keep normal reviews, add an API check and allow two readers at once.

```json
{
  "reviews": {
    "execution": "auto",
    "maxParallel": 2,
    "gstackReview": { "specialists": ["api-contract"] }
  }
}
```

Exclusions win over inclusions. An explicit `--security` still requests the enabled
security components. Deep review can add the security checklist without invoking
Claude's security review. Disabling gstack core skips its depth and named
specialists. Security components have their own switches.

A `skill` value is a nonempty name or `auto`. Standards and Spec share Matt
Pocock's reviewer. The first explicit name in that order wins. See the
[review rules](../shared/references/reviews.md) for risk triggers and timeouts.

### CodeRabbit and Greptile

Both are off by default, and only `prep-pr` and the preparation part of
`prep-and-merge-pr` use them. Turn them on for one
call with `--coderabbit` or `--greptile`, for a repository in its
`.ship-request.json`, or for all your projects in the one in your home folder:

```json
{
  "reviews": {
    "coderabbit": {"enabled": true},
    "greptile": {"enabled": true, "tier": "base"}
  }
}
```

`--no-coderabbit` and `--no-greptile` turn them off for one call. In quick mode
only the flags count.

| Key under `reviews` | Default | Accepted values and effect |
| --- | --- | --- |
| `coderabbit.enabled` | `false` | Boolean. Review with CodeRabbit's command line tool. |
| `coderabbit.timeoutMinutes` | `30` | Number at least 1. |
| `greptile.enabled` | `false` | Boolean. Review with Greptile's command line tool. |
| `greptile.timeoutMinutes` | `30` | Number at least 1. |
| `greptile.tier` | `"account"` | `account` uses the tier set at Greptile. `base`, `plus`, `apex` and `auto` choose one. Higher tiers cost more credits. |

Each runs once per preparation, on all committed changes of the branch, and
sends them to that company. CodeRabbit follows the committed `.coderabbit.yaml`,
but not `AGENTS.md`.

Nothing is sent until you agree if a changed file has a name such as `.env`, or
if its old or new version contains something that looks like a key, an address
with a password, or a long value with letters and digits after a name like
`API_KEY`. The same applies to files above 20 MB, which are not searched. This
finds most secrets, but not every one. For example, it misses short passwords,
and less common kinds of keys without a name like `API_KEY` next to them.

- **CodeRabbit** needs `coderabbit` ([install](https://docs.coderabbit.ai/cli))
  and `coderabbit auth login`. The skill checks first that your plan has an
  included review left, and otherwise skips it. It never uses paid credits.
- **Greptile** needs `greptile` 4.1 or newer
  ([install](https://www.greptile.com/docs/code-review/greptile-cli)),
  `greptile login`, and a trial or paid plan with the repository enabled.
  Files that look like secrets or that git ignores are held back, and the
  report names them.

Neither needs its GitHub app or skills for this.

## Merging

All keys below belong under `mergePr`. The skill asks about three of them until
you save an answer, and uses the others without asking, also from your home file:

- **`tag` and `release`** publish something, so only the repository file of the
  target branch ends the question. A value in your home file or from a flag is a
  recommendation until then. They are skipped if this PR gets no version.
- **`targetRace`** can be answered once for all repositories in your home file,
  or for one run with `--set`. It is asked only where GitHub does not protect
  the target branch.

A saved `ask` in the repository file prompts each time unless you give a
concrete flag override, even if your home file has another value. By default
the version number is confirmed too, see `confirmVersion` below.

| Key | Default | Accepted values and effect |
| --- | --- | --- |
| `method` | `"squash"` | `squash`, `merge`, `rebase`. If GitHub's rules forbid it, the only allowed method is used, or the skill asks. |
| `message` | `"notes"` | Who writes the message of a squash commit. See below. |
| `deferRelease` | `false` | Keep each PR’s numbered notes and bump until a [batch release](commands.md#ordered-merges-and-releases). Takes precedence over `versionPerPr`. |
| `versionPerPr` | `true` | Boolean. With `false`, collect notes under Unreleased if a changelog exists and skip the version, tag and release. |
| `confirmVersion` | `true` | Boolean. Ask before assigning a number. If the PR changelog already contains the proposed number, the skill repeats the same increment until it finds a free number and skips the routine confirmation. Even when off, first versions, automatic major increases, exact numbers from notes and conflicting sources can require confirmation. |
| `tag` | `"ask"` | `ask`, `always`, `never` for creating a tag. |
| `release` | `"ask"` | `ask`, `always`, `never` for publishing a GitHub release. |
| `deleteBranch` | `"auto"` | `auto` follows GitHub's repository policy. `always` or `never` controls remote branch deletion by the skill. |
| `targetRace` | `"ask"` | `ask`, `merge` or `stop` when another PR could land between the last check and the merge. |

### The message of a squash commit

- **`notes`** writes the PR's title and number, then its release notes, or a
  short summary if there are none. Other people who wrote commits are added as
  `Co-authored-by`, but never AI tools. In T3 Code this uses `gh`, because T3
  Code's merge tool cannot set a message.
- **`github`** leaves the message to GitHub. By default it joins all commit
  messages of the branch. A repository administrator can
  [choose another format](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/configuring-commit-squashing-for-pull-requests).
  The format with the description copies all of it, including hidden comments
  and check results.

Merge commits and rebases keep GitHub's message. A required merge queue ignores
this setting and always uses the format chosen on GitHub.

See [how to run the skills](how-to.md) and the [command reference](commands.md).

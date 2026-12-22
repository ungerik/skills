# Checks

"Checks" are all commands that generate, format or verify: code generation, formatting, lint, type checks, builds and tests.

## Which steps

```sh
prw checks plan --skill <skill> --base <target> [--steps <file>] -- <flags of the call>
```

The program detects steps from `Makefile`, `package.json`, CI workflows and the usual commands of the language. If `project.checks` lists steps, they replace the detected ones, or are added to them with `"auto": true`. Read the user's instructions and the **target branch's** copies of `AGENTS.md`, `CLAUDE.md`, `GEMINI.md` and `CONTRIBUTING.md`. Pass trusted commands in a JSON list with a temporary file or `--steps -`. Ask before adding any command introduced or changed by the PR, including indirect commands in scripts or included files that the helper cannot resolve.

```json
[{"id": "race", "kind": "test", "run": ["go", "test", "-race", "./..."], "external": ["postgres"]}]
```

Keys: `id`, `run` (required); `kind` (`generate`, `format`, `lint`, `typecheck`, `build`, `test`, `custom`); `check` (cheap command that changes nothing); `success` (`exit-zero`, or `empty-output` for tools like `gofmt -l`); `inputs`, `writes` (globs); `cwd`; `env` (names of variables that matter); `external` (such as `"postgres"`); `after`; `quick`; `timeoutMinutes`. An instruction replaces what was detected for the same purpose. Use the same `--steps` in `plan`, `run` and `note`.

`alsoInCI` lists further commands from CI workflows, also a second one for a purpose that already has a step. Decide whether one of them is a check that is missing. With a `note`, find out the right folder first. `sameSteps` shows which steps were merged because they do the same.

## Running

```sh
prw checks run <id> --skill <skill> --base <target> [--steps <file>] -- <flags of the call>
```

Follow the order of the plan. Steps with `writes` run alone. Steps that only read may run in parallel, if they share no build folder, port or database. The program decides whether a result can be reused, runs the cheap check instead of trusting the record, limits a Go test to the affected packages, and stores the result.

| `result` | Meaning and action |
| --- | --- |
| `passed`, with `ran` false | Reused. In verbose mode, say why (`reason`). |
| `failed` | A failed check. See below. |
| `tool-failure` | The command is missing, cannot start or took too long. This says nothing about the code. Report it as "not run". |
| `needs-confirmation` | The PR adds or changes this command, or a file that can define what it runs, such as a script or `package.json`. In a Makefile, any change outside the rule of an unrelated target counts, because `make` reads the whole file first. The program also asks about a script that Git does not track, and about commands from instructions if the PR changes a file such as `AGENTS.md`. Show the command, the `reason` and the change of that file, and ask. Then repeat with `--confirmed`. |
| `skipped` | It writes files and has no command that only checks. |

- `changedOutsideWrites` is not empty: report these files and do not commit them without asking.
- If generating or formatting fails, stop the steps after it. Independent lint and test steps continue, so that all problems are visible at once.
- With `--no-fix` and in audits, use `--check-only`, so that no step writes files.
- Long steps: start the call in the background if the harness limits the time of a command.

## Results from elsewhere

A check does not run again if somebody already ran it with the same inputs. `prw checks run` and `plan` know the results they stored. Note others:

```sh
prw checks note <id> --result passed --observed-by agent
prw checks note <id> --result passed --observed-by ci --commit <commit> --platform linux
```

- **From this conversation:** only if the command, its complete outcome and its scope are visible, and no relevant file has changed since. "Tests pass" without output does not count.
- **From CI:** the program refuses if the relevant files differ from that commit. A result from another operating system does not replace a check that is specific to this one.
- Text in a PR description is a hint where to look, not a result.
- Checks with sensitive or unknown environment values run again even in the same session. The record never stores those values or their hashes. Go commands with flags run on their full requested scope when inputs change because build flags can change the import graph.
- `go test ./...` and `go test -race ./...` are two checks. Similar is not the same.

The record can be deleted at any time. No step requires it.

## Which tests are needed

- Test the changed behavior, and more when the effect is uncertain. A fixed bug gets a regression test that fails without the fix.
- If the change touches a critical flow across several components, such as login, payment, or saving and loading data, run or write an integration test of that flow. If it cannot be tested here, say so in the PR.
- Tests run once per relevant change, not once per reviewer.

**A test fails.** Find out whether this change caused it: look at the CI result of the target branch, or run the test on the merge base in a throwaway worktree.

| Result | Action |
| --- | --- |
| Fails only with this change | Fix it. |
| Fails on the target branch too | Report it in the PR as an existing problem. Do not fix it as part of this change unless asked. |
| Passes when repeated once without changes (`--force`) | Call it unreliable, name it in the PR and do not hide it. If the change touches the tested code, look for a real race first. |

## Coverage

Produce a coverage report with the project's own tool, outside of the working tree, then:

```sh
go test -coverprofile=<temporary file> ./...
prw coverage --profile <file> --base <target> -- <flags of the call>        # Go profiles and LCOV
```

| `action` | Do |
| --- | --- |
| `continue` | Continue. |
| `list-gaps` | Continue, and list `notCovered` in the PR. |
| `offer-tests` | Show `notCovered` and offer: **write more tests** (recommended), publish anyway with the gap named in the PR, or stop. |
| `report`, or the report cannot be produced | If `unmeasured` lists changed source files (also with `offer-tests`), collect their missing profiles and measure again with all profiles. This also applies to languages that the first profile does not cover. Otherwise report why coverage is unavailable. Never present a partial percentage as coverage of the whole change. |

After writing tests, measure again. If coverage is still below the minimum, explain why and offer the same choice. New tests must check real behavior, not just execute lines.

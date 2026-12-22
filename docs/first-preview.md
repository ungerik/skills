# Preview your first draft pull request

You’ll see what `prepare-pr` would publish from your current branch and
how to tell which settings came from your command. You can finish without
creating a PR, changing files or sending your change to reviewers or
documentation writers.

## What you’ll need

Use Git, Python 3.9 or newer, and the GitHub CLI signed in with
`gh auth login`. Follow the [installation instructions](../README.md#install)
to copy the skills into your agent’s folder. You can skip the wizard for
this preview.

Start a fresh agent session in a GitHub clone on a feature branch with a
change you want to publish and no open PR yet. Enter each command in the
agent’s chat. The examples use Claude Code and Antigravity syntax. In
Codex, start with `$prepare-pr` in place of `/prepare-pr`.

## 1. Check what the agent can use

```text
/prepare-pr --doctor
```

Look for your repository under **GitHub** and the target branch under
**Settings**. If the report says `installed, not logged in` for `gh`, run
`gh auth login` in a terminal and repeat the check. **Writers of
documentation, the first that works** shows which
[configured writers](settings.md#documentation-and-preparation) are ready.
If a reviewer is missing, you can still preview what would run.

## 2. Try two settings for one call

```text
/prepare-pr --config --draft --no-fix
```

Find these two rows in the output. Spacing depends on your configuration.

```text
reviews.autoFix                          false       flag --no-fix
preparePr.draft                          true        flag --draft
```

The last column tells you why the agent would open a draft and leave
review findings for you to decide on. The flags expire at the end of the
call, so you’ll repeat them in the preview.

## 3. Read the publication plan

```text
/prepare-pr --dry-run --draft --no-fix
```

The skill fetches Git data and shows the planned work. Check the target
branch and any conflicts first. Then look for the proposed commits,
checks, reviewers, [documentation writers](settings.md#documentation-and-preparation)
and writes to GitHub. You should see a draft planned
for your branch. If the skills can't determine the version source or
changelog, the preview lists the questions a real run would ask.

## What you built

You have a plan for a draft PR, including the checks, review providers
and documentation writers it would use. No PR was opened. When you want to publish, follow
[how to publish a draft](how-to.md#publish-a-draft-or-update-a-pr).
See the [command reference](commands.md) for other flags and
[settings](settings.md) to make a choice persistent.

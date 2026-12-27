# Install the review skills

`prep-pr` and `prep-and-merge-pr` can use review skills by two other authors
(and `merge-pr --security` can use gstack's security checklist). Both are
optional. Missing ones are reported and skipped. The skills never download
them for you, so run the commands for your agent in a terminal. Then start a
new agent session and check the result with `/prep-pr --doctor`.

To do without one, turn off `reviews.gstackReview`, or `reviews.standards` and
`reviews.spec`, in the [settings](settings.md#reviewers).

## gstack

[gstack](https://github.com/garrytan/gstack) provides the general code review.
Before you install it, note that it

- needs [Bun](https://bun.sh),
- links more skills than the review,
- adds hooks to `~/.claude/settings.json` by default.

`--prefix` gives its skills recognizable names, such as `gstack-review` instead
of `review`.

| Agent | Commands |
| --- | --- |
| Claude Code | `git clone --single-branch --depth 1 https://github.com/garrytan/gstack.git ~/.claude/skills/gstack`<br>`~/.claude/skills/gstack/setup --host claude --prefix` |
| Codex | `git clone --single-branch --depth 1 https://github.com/garrytan/gstack.git ~/gstack`<br>`~/gstack/setup --host codex --prefix` |
| Antigravity | `git clone --single-branch --depth 1 https://github.com/garrytan/gstack.git ~/gstack`<br>`~/gstack/setup --host agy --prefix` |
| Grok Build | `git clone --single-branch --depth 1 https://github.com/garrytan/gstack.git ~/gstack`<br>`~/gstack/setup --host cursor --prefix` |

Grok Build was called Cursor, and gstack still uses that name. It calls its
support for Antigravity and Cursor experimental.

**If you already have gstack,** do not clone it again. Run the `setup` in its
folder with `--add-include review` instead of `--prefix`. This adds the review
and keeps the names and skills you chose before. For example, for Codex:

```sh
~/.claude/skills/gstack/setup --host codex --add-include review
```

## Matt Pocock's skills

[Matt Pocock's skills](https://github.com/mattpocock/skills) provide the review
against coding standards and the specification. In Claude Code, Codex and
Grok Build in the terminal, this installs all skills of the plugin.

| Agent | Commands |
| --- | --- |
| Claude Code | `claude plugin install mattpocock-skills@claude-plugins-official` |
| Codex | `codex plugin marketplace add mattpocock/skills`<br>`codex plugin add mattpocock-skills@mattpocock` |
| Antigravity | `git clone --single-branch --depth 1 https://github.com/mattpocock/skills.git ~/mattpocock-skills`<br>`mkdir -p ~/.gemini/config/skills`<br>`ln -s ~/mattpocock-skills/skills/engineering/code-review ~/.gemini/config/skills/mattpocock-code-review` |
| Grok Build in the terminal | `grok plugin install mattpocock/skills --trust` |
| Grok Build app | `git clone --single-branch --depth 1 https://github.com/mattpocock/skills.git ~/mattpocock-skills`<br>`mkdir -p ~/.cursor/skills`<br>`ln -s ~/mattpocock-skills/skills/engineering/code-review ~/.cursor/skills/mattpocock-code-review` |

In Antigravity and the Grok Build app, keep the cloned folder where it is, because the skill is a link
to it.

## Grok Build and Claude Code

Grok Build also reads the skills in `~/.claude/skills`, and in the terminal the
plugins of Claude Code. If you installed the review skills there, you don't need
to install them again.

# Installation wizard (`--install`)

The same wizard in all three skills. It is the only place where anything is installed. Show and confirm every change. Skills by other authors are the exception: the user installs them.

1. **Look.** Run `prw doctor …` and `prw install status --skill <skill>`. Also find out the target branch, branch prefix, checks (`prw checks plan`), version source, changelog, manifests, allowed merge methods (`gh repo view --json squashMergeAllowed,mergeCommitAllowed,rebaseMergeAllowed`) and branch protection (`prw github protection --branch <target>`).
2. **Third-party skills.** `missingSkills` lists, for each harness on this machine, only what an enabled setting needs, with its source, the guide with the commands, and side effects. `existing` is a gstack folder that is already there. Show all of that, let the user follow the guide in a terminal, and wait, or continue without the skill. Do not download these skills or run their setup yourself. If `taken` is not empty, something else uses the name: show both, and let the user decide.
3. **Tools and logins.** For a missing tool, show its official installation instructions and offer to run them. The user does every login: name the command (`gh auth login`, `claude auth login`, `codex login`, `coderabbit auth login`, `greptile login`, or start `agy` and sign in) and wait. CodeRabbit and Greptile are only needed if their reviews are turned on. Their skills are not needed. Greptile also needs an account with a trial or paid plan, in which the repository is enabled (`greptile init`). Never ask for, read, copy or store a password or token.
4. **Settings.** Go through every setting, including `verbose`, in groups, with the detected or recommended value. Ask for each group whether it belongs in the repository or in the home file. Show the resulting files, then write them with `prw save`. Say that `documentation.models` sends the change to the configured models' AI providers (by default Google and OpenAI), and that an empty list (`[]`) uses only the current model. Say that Claude Code's reviews send the code to the provider configured in Claude Code, and that `reviews.claudeCodeReview.enabled: false` turns this off. Say that `reviews.coderabbit` and `reviews.greptile` are off by default, that they send the changes to these companies, and that Greptile reviews can cost credits.
5. **These three skills.** If this skill's folder is inside a plugin folder of the harness (`~/.claude/plugins`, `~/.codex/plugins` or `~/.gemini/config/plugins`), they are already installed there: say so, and do not offer personal copies for this harness, because the skills would appear twice. Otherwise, ask whether to copy them into the repository, for the user personally, or not at all. `ownSkills` shows the folders and their state.

   ```sh
   prw install copy --name prep-pr --folder ~/.claude/skills
   ```

   Claude Code reads `~/.claude/skills` or `.claude/skills`. Codex reads `~/.agents/skills` or `.agents/skills`. Antigravity reads `~/.gemini/config/skills` or `.agents/skills`. `--replace` replaces another version of the same skill, only after the user agreed. If the other two skills are not next to this one, show the user how to [install them](https://github.com/ungerik/skills#install).
6. **Verify.** Run `prw doctor …` again. If the harness loads skills only at the start of a session, say that a new session is needed, and what to run there. In Claude Code, the first line that this short call prints lists the loaded skills (`skills`). It sends one short request to the provider, so say so first:

   ```sh
   claude -p "Answer only: ok" --output-format stream-json --verbose --no-session-persistence --permission-mode plan
   ```

On a feature branch, offer to commit the files added to the repository. On the default branch, leave them uncommitted.

**Rules**

- A second run changes nothing that is already right.
- Never overwrite or remove existing files, folders, links, skill selections or settings.
- If `existing` names a gstack folder, point the user to the guide's command for an existing installation. It adds the missing review and keeps the names and the selection.
- Never link to temporary or cache folders of a harness.

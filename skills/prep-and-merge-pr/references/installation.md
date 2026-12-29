# Installation wizard (`--install`)

The same wizard in all four skills. It is the only place where anything is installed. Show and confirm every change. Skills by other authors are the exception: the user installs them.

1. **Look.** Run `prw doctor --skip-update-check …` and `prw install status --skill <skill>`. Also find out the target branch, branch prefix, checks (`prw checks plan`), version source, changelog, manifests, allowed merge methods (`gh repo view --json squashMergeAllowed,mergeCommitAllowed,rebaseMergeAllowed`) and branch protection (`prw github protection --branch <target>`).
2. **Third-party skills.** `missingSkills` lists, for each harness on this machine, only what an enabled setting needs, with its source, the guide with the commands, and side effects. `existing` is a gstack folder that is already there. Show all of that, let the user follow the guide in a terminal, and wait, or continue without the skill. Do not download these skills or run their setup yourself. If `taken` is not empty, something else uses the name: show both, and let the user decide.
3. **Tools and logins.** For a missing tool, show its official installation instructions and offer to run them. The user does every login: name the command (`gh auth login`, `claude auth login`, `codex login`, `coderabbit auth login`, `greptile login`, or start `agy` and sign in) and wait. CodeRabbit and Greptile are only needed if their reviews are turned on. Their skills are not needed. Greptile also needs an account with a trial or paid plan, in which the repository is enabled (`greptile init`). Never ask for, read, copy or store a password or token.
4. **Settings.** Go through every setting, including `verbose`, in groups, with the detected or recommended value. Ask for each group whether it belongs in the repository or in the home file. Show the resulting files, then write them with `prw save`. Say that `documentation.models` sends the change to the configured models' AI providers (by default Google and OpenAI), and that an empty list (`[]`) uses only the current model. Say that Claude Code's reviews send the code to the provider configured in Claude Code, and that `reviews.claudeCodeReview.enabled: false` turns this off. Say that `reviews.coderabbit` and `reviews.greptile` are off by default, that they send the changes to these companies, and that Greptile reviews can cost credits.
5. **These four skills.** If this skill's folder is inside a plugin folder of the harness (`~/.claude/plugins`, `~/.codex/plugins`, `~/.gemini/config/plugins`, `~/.grok/installed-plugins`, `~/.grok/plugins` or `~/.cursor/plugins`), they are already installed there: say so, and do not offer personal copies for this harness, because the skills would appear twice. The names in a plugin are fixed. If the user wants a prefix, copy first, then let the user remove the plugin, which contains the running program (for Antigravity, run `prw install antigravity --remove` before removing the plugin—or from the newly copied skill's `scripts/prw.py`—if the plugin was registered in `~/.gemini/config/skills.json`). Otherwise, ask whether to copy them into the repository, for the user personally, or not at all. `ownSkills` shows the folders, the names found there and their state.

   **Antigravity ACP (`skills.json`).** Check `antigravityPlugin` in `prw install status`. Antigravity's ACP server (`agy acp`, used by T3 Code and ACP editors) does not load plugins from `~/.gemini/config/plugins/`, only standalone skills and `~/.gemini/config/skills.json`.
   - If `antigravityPlugin.state` is `"plugin only"`:
     - If `antigravityPlugin.filteredEntry` is true, `~/.gemini/config/skills.json` already has a filtered entry for `antigravityPlugin.entryPath`; show `antigravityPlugin.unexposed` and let the user update `~/.gemini/config/skills.json` manually.
     - Else if `antigravityPlugin.otherCopies` is non-empty, show those existing copies and explain that registering the plugin would expose duplicate copies until those copies are removed.
     - Otherwise, explain that ACP clients need `antigravityPlugin.entryPath` (typically `~/.gemini/config/plugins/ship-request/skills`) in `~/.gemini/config/skills.json` and offer to register it. After the user agrees, run:

       ```sh
       prw install antigravity
       ```

       It merges the entry into `entries` without touching existing `entries` or `inherits`, and Antigravity deduplicates by path in the terminal CLI while keeping `agy plugin install` updates working. Tell the user to start a new session for ACP clients to pick up the skills.
   - If `antigravityPlugin.state` is `"registered"`, say that the plugin's skills are already registered in `~/.gemini/config/skills.json` and change nothing.
   - If `antigravityPlugin.state` is `"invalid skills.json"`, show `antigravityPlugin.error` and let the user fix the file before registering.
   - If `antigravityPlugin.state` is `"disabled"`, say that the plugin is disabled in `~/.gemini/config/config.json` (`agy plugin enable ship-request` turns it back on). If `antigravityPlugin.state` is `"not installed"`, `"in personal folder"`, or `"other copies"`, leave `~/.gemini/config/skills.json` alone (and for `"other copies"`, mention that ACP currently loads those copies instead of the plugin).

   ```sh
   prw install copy --folder ~/.claude/skills [--prefix <name>]
   ```

   **Names.** The skills can have a prefix, such as `/erik-prep-pr`, for example because another skill has the same name. They find each other under any name. Copies that are already there keep their names, unless the user asks for others.
   - With `--install --prefix`, `options.prefix` of `prw args` is the prefix: the one the user gave, else the one already used, else the suggestion `ship-request`. Show the resulting names and let the user confirm or change the prefix.
   - Without the flag, and only if there are no copies yet, ask: the names without a prefix (recommended), or with one. If the user wants a prefix but names none, suggest `proposedPrefix`.
   - `prw install copy --no-prefix` gives them the names without a prefix. It is not a flag of the skill.
   - If older copies, or copies with another name, are in the folder, the program lists everything that would be overwritten or removed, with versions. Show the whole list. After the user agreed to it, repeat the command with `--replace`, so that no skill appears twice. If a copy there is newer than its replacement, run the program of that copy instead. If `removed` lists the folder of this skill, continue with the program and the references in its new `target`.
   - If a link in another folder leads to a copy that would be removed, the program refuses. Install into the folder of the link first, or let the user remove the link.
   - A copy cannot update itself. Run the program of a newer version, such as a current clone, with the folder of the copies.
   - `npx skills` and `gh skill` do not know about a prefix. Their next update can bring the names without a prefix back.

   Claude Code reads `~/.claude/skills` or `.claude/skills`. Codex reads `~/.agents/skills` or `.agents/skills`. Antigravity reads `~/.gemini/config/skills` or `.agents/skills` (plus registries in `~/.gemini/config/skills.json` and `.agents/skills.json`). Grok Build, formerly Cursor, reads `~/.agents/skills` or `.agents/skills`, and also `~/.grok/skills`, `~/.cursor/skills`, the same two folders in the repository, and the folders of Claude Code: do not offer a second copy for it if one of them already has the skills. `ownSkills` does not show the folders of Grok and Cursor, so look there yourself. In the terminal, it also loads the plugins of Claude Code. The command copies all four skills, or one with `--name prep-pr`. `--replace` replaces another version of the same skill, only after the user agreed. If the other skills are not next to this one, show the user how to [install them](https://github.com/ungerik/skills#install).
6. **Verify.** Run `prw doctor --skip-update-check …` again. If the harness loads skills only at the start of a session, say that a new session is needed, and what to run there. In Claude Code, the first line that this short call prints lists the loaded skills (`skills`). It sends one short request to the provider, so say so first:

   ```sh
   claude -p "Answer only: ok" --output-format stream-json --verbose --no-session-persistence --permission-mode plan
   ```

On a feature branch, offer to commit the files added to the repository. On the default branch, leave them uncommitted.

**Rules**

- A second run changes nothing that is already right.
- Never overwrite or remove existing files, folders, links, skill selections or settings. The only exception are copies of these four skills, after the user agreed to `--replace`.
- If `existing` names a gstack folder, point the user to the guide's command for an existing installation. It adds the missing review and keeps the names and the selection.
- Never link to temporary or cache folders of a harness.

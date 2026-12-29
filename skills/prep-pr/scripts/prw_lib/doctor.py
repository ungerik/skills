"""--doctor: what works, what is missing, and how to fix it. Changes nothing."""
import json
import os
import re
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

from . import flags, naming, reviewers as reviewer_tools, scheduling, settings, skills
from .util import Problem, enclosing_repository, git_out, hide_secrets, run, run_outside

PROGRAMS = {"claude": "claude", "codex": "codex", "antigravity": "agy", "grok": "grok"}
OLD_PROGRAMS = {"grok": "cursor-agent"}  # from before Cursor became Grok Build
INSTALL_HELP = {
    "git": "https://git-scm.com/downloads", "gh": "https://cli.github.com", "claude": "https://code.claude.com/docs/en/setup",
    "codex": "https://developers.openai.com/codex/cli", "coderabbit": "https://docs.coderabbit.ai/cli",
    "greptile": "https://www.greptile.com/docs/code-review/greptile-cli",
    "agy": "https://antigravity.google/docs/getting-started/?tab=cli",
}
REVIEWER_TOOLS = ("claude", "codex", "coderabbit", "greptile")


def _first_line(result):
    lines = (result.out or result.err).strip().splitlines()
    return lines[0] if lines else ""


def tool(name, root=None):
    """not installed, installed but not logged in, or ready."""
    # In an empty folder, because a repository can contain configuration that makes some of these programs run commands.
    with tempfile.TemporaryDirectory(prefix="prw-") as folder:
        return _tool(name, folder, root or enclosing_repository(os.getcwd()))


def _tool(name, folder, root):
    # Git and the review services are looked for in the same places as when they are used.
    service = name in scheduling.SERVICES
    env = reviewer_tools.service_environment(root if service else None)[0] if name in REVIEWER_TOOLS or name in PROGRAMS.values() else None
    version = run_outside([name, "--version"], root, cwd=folder, timeout=30, env=env or os.environ) if service or name == "git" else run([name, "--version"], cwd=folder, timeout=30, env=env)
    if version.missing:
        return {"state": "not installed", "fix": f"Install it: {INSTALL_HELP.get(name, 'see its documentation')}"}
    row = {"state": "ready", "version": _first_line(version)}
    if name == "gh":
        login = run(["gh", "auth", "status", "--active"], cwd=folder, timeout=60)
        if not login.ok:
            network = re.search(r"(?i)error connecting|dial tcp|no such host|timeout", login.out + login.err)
            row.update(state="installed, GitHub not reachable" if network else "installed, not logged in",
                       fix="Check the network, a VPN or its DNS server." if network else "gh auth login")
    elif name == "claude":
        login = run(["claude", "auth", "status"], cwd=folder, timeout=60, env=env)
        try:
            data = json.loads(login.out)
        except ValueError:
            data = None
        data = data if isinstance(data, dict) else {}
        if not login.ok or data.get("loggedIn") is False:
            row.update(state="installed, not logged in", fix="claude auth login")
        else:
            row["login"] = " via ".join(str(data[key]) for key in ("authMethod", "apiProvider") if data.get(key)) or "unknown kind"
    elif name == "codex":
        login = run(["codex", "login", "status"], cwd=folder, timeout=60, env=env)
        if not login.ok:
            row.update(state="installed, not logged in", fix="codex login")
        else:
            row["login"] = _first_line(login).replace("Logged in using ", "")
    elif name == "coderabbit":
        login = run_outside(["coderabbit", "auth", "status", "--agent"], root, cwd=folder, timeout=60, env=env)
        answers = [message["authenticated"] for message in reviewer_tools.json_messages(login.out) if "authenticated" in message]
        known = answers[-1] if answers else None
        _login(row, known if known is False or (known is True and login.ok) else None, "coderabbit auth login")
    elif name == "greptile":
        found = re.search(r"(\d+)\.(\d+)", row["version"])
        if found and (int(found[1]), int(found[2])) < (4, 1):
            row.update(state="installed, but older than 4.1", fix=f"Update it: {INSTALL_HELP[name]}")
            return row
        # Without --json, whoami also succeeds without a login.
        login = run_outside(["greptile", "whoami", "--json"], root, cwd=folder, timeout=60, env=env)
        try:
            data = json.loads(login.out)
        except ValueError:
            data = None
        confirmed = login.ok and isinstance(data, dict) and isinstance(data.get("organizations"), list)
        _login(row, True if confirmed else False if "not signed in" in login.err.lower() else None, "greptile login")
    elif name == "agy":
        usage = run(["agy", "usage", "--json"], cwd=folder, timeout=60, env=env)
        if not usage.ok and re.search(r"(?i)sign in|log in", usage.out + usage.err):
            row.update(state="installed, not logged in", fix="Start agy and sign in.")
        else:
            row["limits"] = _limits(usage.out)
    return row


def _login(row, known, command):
    """`known` is None if the program could not tell, for example without a network."""
    if known is None:
        row.update(state="installed, login not confirmed", fix=f"Check the network, then the login: {command}")
    elif not known:
        row.update(state="installed, not logged in", fix=command)


def _limits(text):
    """What is left of Antigravity's usage limits. Empty if it does not say, so that only the real run can tell."""
    try:
        groups = json.loads(text)["command"]["data"]["groups"]
        return [{"id": str(bucket["id"]), "name": f"{group['name']}: {bucket['window']}", "percent": round(bucket["remaining_fraction"] * 100, 1),
                 "usedUp": bucket["remaining_fraction"] <= 0, "resets": bucket.get("reset_time")}
                for group in groups for bucket in group["buckets"] if "remaining_fraction" in bucket]
    except (ValueError, KeyError, TypeError):
        return []


def writer(item, row=None, root=None):
    """Whether a model of `documentation.models` can write now: ready, or the reason why not.

    Only Antigravity tells its remaining usage without a request. The others are found out when they refuse to write.
    """
    program = PROGRAMS[item["harness"]]
    row = row or tool(program)
    if row["state"] != "ready":
        return f"{program} {row['state']}. {row.get('fix', '')}".strip()
    found = reviewer_tools.repository_configuration(root, reviewer_tools.ANTIGRAVITY_CONFIGURATION, reviewer_tools.PLUGIN_LIST) if root and program == "agy" else []
    if found:
        return f"Antigravity would run configuration of this repository without asking: {', '.join(found)}."
    family = "gemini-" if item["model"].lower().startswith("gemini") else "3p-"
    for limit in row.get("limits", ()):
        if limit["id"].startswith(family) and limit["usedUp"]:
            return f"No usage left ({limit['name']} limit)" + (f" until {limit['resets']}." if limit["resets"] else ".")
    return "ready"


def needed(values, harness):
    """What the enabled settings need, so that nothing else is reported as missing."""
    reviews = values["reviews"]
    adversarial = reviews["adversarial"]
    other = scheduling.adversarial_provider(adversarial, harness)
    result = {
        "gstackReview": reviews["gstackReview"]["enabled"] or (reviews["security"]["enabled"] and reviews["security"]["gstackSpecialist"]),
        "mattpocockReview": reviews["standards"]["enabled"] or reviews["spec"]["enabled"],
        "claude": reviews["claudeCodeReview"]["enabled"] or (reviews["security"]["enabled"] and reviews["security"]["claudeSecurityReview"]),
        "codex": False, "coderabbit": reviews["coderabbit"]["enabled"], "greptile": reviews["greptile"]["enabled"],
        "adversarialReviewer": other if adversarial["enabled"] != "never" else None}
    if adversarial["enabled"] != "never":
        result[other] = True
    return result


def chosen_skills(values):
    reviews = values["reviews"]
    matt = next((reviews[name]["skill"] for name in ("standards", "spec") if reviews[name]["skill"] != "auto"), "auto")
    return {"gstackReview": reviews["gstackReview"]["skill"], "mattpocockReview": matt}


def update_notice():
    """Only compare published releases. A failed check never affects the run."""
    if (os.environ.get("GH_HOST") or "github.com").lower() != "github.com":  # gh treats an empty value as not set
        return None
    try:
        installed = flags.skill_version()
        with tempfile.TemporaryDirectory(prefix="prw-") as folder:
            result = run(["gh", "api", "--hostname", "github.com", "repos/ungerik/skills/releases/latest",
                          "--jq", ".tag_name"], cwd=folder, timeout=1, kill_on_timeout=True)
        latest = result.out.strip()
        if result.timed_out or not result.ok or not all(re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+", value) for value in (latest, installed)):
            return None
        if tuple(map(int, latest.split("."))) > tuple(map(int, installed.split("."))):
            return f"ship-request {latest} is available. You have {installed}. How to update: https://github.com/ungerik/skills#install"
    except (OSError, Problem, ValueError):
        return None
    return None


def dependencies(harness, values, root=None, loaded=None, github=True, invocation=None, check_updates=True):
    """The quick check at the start of a run: only what this run uses."""
    reviews = scheduling.effective_reviews(values, invocation)
    if invocation and "security" not in invocation["given"] and "security" in reviews["gstackReview"]["excludeSpecialists"]:
        reviews = settings.merge(reviews, {"security": {"gstackSpecialist": False}})
    values = {**values, "reviews": reviews}
    need = needed(values, harness)
    if invocation and invocation["options"].get("quick") and reviews["gstackReview"]["specialists"]:
        need["gstackReview"] = True
    found = skills.find(harness, root, chosen_skills(values), loaded) if need["gstackReview"] or need["mattpocockReview"] else {}
    names = ["git", *(["gh"] if github else []), *(name for name in REVIEWER_TOOLS if need[name])]
    models = values["documentation"]["models"]
    everything = list(dict.fromkeys([*names, *(PROGRAMS[item["harness"]] for item in models)]))
    with ThreadPoolExecutor(len(everything) + 1) as pool:
        notice = pool.submit(update_notice) if github and check_updates else None
        rows = dict(zip(everything, pool.map(lambda name: tool(name, root), everything)))
    tools = {name: rows[name] for name in names}
    writers = [{**item, "state": writer(item, rows[PROGRAMS[item["harness"]]], root)} for item in models]
    reviewers = {}

    def skill_state(key, wanted):
        if not wanted:
            return "turned off"
        row = found[key]
        return "ready" if row["state"] == "ready" else f"{row['state']}. {row.get('fix', '')}".strip()

    def tool_state(name, wanted):
        if not wanted:
            return "turned off"
        row = tools.get(name) or tool(name, root)
        return "ready" if row["state"] == "ready" else f"{name} {row['state']}. {row.get('fix', '')}".strip()

    reviewers["gstackReview"] = skill_state("gstackReview", reviews["gstackReview"]["enabled"])
    reviewers["standards"] = skill_state("mattpocockReview", reviews["standards"]["enabled"])
    reviewers["spec"] = skill_state("mattpocockReview", reviews["spec"]["enabled"])
    reviewers["claudeCodeReview"] = tool_state("claude", reviews["claudeCodeReview"]["enabled"])
    if reviews["claudeCodeReview"]["enabled"] and (replaced := skills.replaces_official_review(root)):
        reviewers["claudeCodeReview"] = f"not available. Another skill replaces it: {replaced[0]}"
    reviewers["adversarial"] = tool_state(need["adversarialReviewer"], bool(need["adversarialReviewer"]))
    if reviews["security"]["enabled"]:
        reviewers["security: gstack"] = skill_state("gstackReview", reviews["security"]["gstackSpecialist"])
        reviewers["security: Claude Code"] = tool_state("claude", reviews["security"]["claudeSecurityReview"])
    for name in scheduling.SERVICES:
        reviewers[name] = tool_state(name, reviews[name]["enabled"])
    checklists = {}
    if need["gstackReview"]:
        skill = found["gstackReview"]["skill"]
        checklists = skills.checklists(skill, scheduling.specialists(), root)
        if reviewers.get("security: gstack") == "ready" and not checklists["security"]:
            reviewers["security: gstack"] = "Missing security checklist. Check the gstack installation."
    code = ("gstackReview", "standards", "spec", "claudeCodeReview", "adversarial", *scheduling.SERVICES)
    if invocation and invocation["options"].get("quick"):
        reviewers["focused"] = "ready"
        code += ("focused",)
    missing = {name: state for name, state in reviewers.items() if state not in ("ready", "turned off")}
    return {"updateNotice": notice.result() if notice and tools["gh"]["state"] == "ready" else None,
            "tools": tools, "skills": found, "checklists": checklists, "reviewers": reviewers, "missing": missing, "documentationWriters": writers,
            "adversarialReviewer": need["adversarialReviewer"], "anyCodeReview": any(reviewers[name] == "ready" for name in code),
            "onMissing": reviews["onMissing"], "stop": [name for name in ("git", "gh") if name in tools and tools[name]["state"] != "ready"]}


def text(harness, overrides=(), base=None, loaded=None, invocation=None, check_updates=True):
    """The report as text, and whether everything needed works."""
    lines, bad = [], []

    def row(name, state, more="", fix=None, problem=False):
        lines.append(f"  {name.ljust(26)}{state}{'  ' + more if more else ''}")
        if fix:
            lines.append(f"  {''.ljust(26)}Fix: {fix}")
        if problem:
            bad.append(name)

    try:
        config = settings.for_repository(base, overrides)
        problem = None
    except Problem as error:
        config, problem = {"values": settings.defaults(), "root": skills.current_root(), "target": None, "branchWarning": None}, str(error)
    root = config["root"]
    checked = dependencies(harness, config["values"], root, loaded, invocation=invocation, check_updates=check_updates)

    if checked["updateNotice"]:
        lines += [checked["updateNotice"], ""]
    lines.append("Tools")
    row("python3", "ready", ".".join(map(str, sys.version_info[:3])))
    for name, item in checked["tools"].items():
        more = ", ".join(part for part in (item.get("version"), "login: " + item["login"] if item.get("login") else None) if part)
        row(name, item["state"], more, item.get("fix"), item["state"] != "ready")
    lines += ["", f"Reviewers in {harness}"]
    for name, state in checked["reviewers"].items():
        row(name, state, problem=state not in ("ready", "turned off"))
    if checked["checklists"]:
        lines += ["", "Gstack specialist checklists"]
        reviews = scheduling.effective_reviews(config["values"], invocation)
        selected, _, _ = scheduling.select(reviews, invocation or {"skill": "prep-pr", "options": {}, "given": []}, harness)
        for name, path in checked["checklists"].items():
            row(name, "ready" if path else "missing or unusable", path or "", problem=name in selected and not path)
    lines += ["", "Writers of documentation, the first that works"]
    writers = checked["documentationWriters"]
    nobody = bool(writers) and all(item["state"] != "ready" for item in writers)
    for item in writers:
        row(item["model"], item["state"], f"in {item['harness']}", problem=nobody)
    row("current model", "ready", "if no other can write")
    lines += ["", "Skills of others"]
    for item in checked["skills"].values():
        skill = item["skill"]
        row(item["title"], item["state"], f"{skill['name']} ({skill['origin']})" if skill else "", item.get("fix"))
        for other in item["rejected"]:
            row("", f"not used: {other['path']}", other["why"])
    lines += ["", "Pull request skills"]
    for name, called in naming.names(harness, root).items():
        # A harness can list a skill of a plugin without the plugin, but another plugin's skill is another skill.
        state = "not found" if not called else "ready" if loaded is None or called in loaded or (
            ":" in called and called.split(":")[-1] in loaded) else "installed, not loaded"
        row(name, state, f"called {called}" if called and called != name else "")
    if harness == "antigravity":
        acp = naming.antigravity_plugin_status()
        first = "prep-pr" if "prep-pr" in acp["skills"] else (acp["skills"][0] if acp["skills"] else "prep-pr")
        cmd = f"python3 {acp['entryPath']}/{first}/scripts/prw.py install antigravity" if acp["entryPath"] else None
        if acp["state"] == "registered":
            row("Antigravity ACP", "ready", "via ~/.gemini/config/skills.json")
        elif acp["state"] == "disabled" and acp.get("registeredInSkillsJson"):
            row("Antigravity ACP", "plugin disabled", "The plugin is disabled in ~/.gemini/config/config.json, but its entry is still in ~/.gemini/config/skills.json.",
                "Enable it with `agy plugin enable ship-request`, or remove its entry from ~/.gemini/config/skills.json.")
        elif acp["state"] == "other copies":
            row("Antigravity ACP", "other copies in skills.json", f"ACP loads copies from {', '.join(acp['otherCopies'])}, not {acp['entryPath']}.")
        elif acp["state"] == "invalid skills.json":
            fix = f"Fix {acp['skillsJson']}, then run --install or `{cmd}` to register {acp['entryPath']}."
            row("Antigravity ACP", "skills.json unreadable", acp["error"], fix, problem=True)
        elif acp["state"] == "plugin only":
            missing_list = ", ".join(acp["unexposed"])
            more = f"Plugin skills ({missing_list}) are only in ~/.gemini/config/plugins/; ACP clients (such as T3 Code) do not load plugins from there."
            if acp.get("filteredEntry"):
                fix = f"Update the {acp['entryPath']} entry in ~/.gemini/config/skills.json so it includes {missing_list}, then start a new session."
            elif acp.get("otherCopies"):
                fix = f"Remove the other copies ({', '.join(acp['otherCopies'])}), then run --install or `{cmd}` and start a new session."
            else:
                fix = f"Run --install (or `{cmd}`) to register {acp['entryPath']} in ~/.gemini/config/skills.json, then start a new session."
            row("Antigravity ACP", "not exposed to ACP", more, fix, problem=True)
    lines += ["", "Settings"]
    if problem:
        row(settings.FILE, "wrong", problem, "Correct the file.", True)
    else:
        row(settings.FILE, "ready", f"target branch: {config['target'] or 'none'}")
    if config["branchWarning"]:
        row("", "WARNING", config["branchWarning"])
    lines += ["", "GitHub"]
    if not root:
        row("repository", "none", "This folder is not in a Git repository.", problem=True)
    elif not (git_out("remote", "get-url", "origin", cwd=root) or ""):
        row("repository", "no remote named origin", problem=True)
    elif checked["tools"]["gh"]["state"] != "ready":
        row("repository", "not checked", "gh does not work.")
    else:
        view = run(["gh", "repo", "view", "--json", "nameWithOwner,viewerPermission,visibility"], cwd=root, timeout=60)
        if view.ok:
            data = json.loads(view.out)
            may = data["viewerPermission"] in ("ADMIN", "MAINTAIN", "WRITE")
            row(data["nameWithOwner"], "ready" if may else "no permission to push", f"{data['visibility'].lower()}, permission {data['viewerPermission']}", problem=not may)
        else:
            row("repository", "no access", hide_secrets(_first_line(view)), "Check the login and the remote.", True)
    lines += ["", "Everything that is needed works." if not bad else "Needs attention: " + ", ".join(bad)]
    return "\n".join(lines) + "\n", not bad


def harnesses():
    """Which harnesses are present on this machine."""
    def look(harness):
        with tempfile.TemporaryDirectory(prefix="prw-") as folder:  # not in the repository, as in `tool`
            for program in filter(None, (PROGRAMS[harness], OLD_PROGRAMS.get(harness))):
                version = run([program, "--version"], cwd=folder, timeout=15, env=reviewer_tools.clean_environment()[0])
                if not version.missing:
                    break
            else:
                program = PROGRAMS[harness]
        return {"program": program, "state": "not installed" if version.missing else "installed", "version": _first_line(version)}

    with ThreadPoolExecutor(len(PROGRAMS)) as pool:
        return dict(zip(PROGRAMS, pool.map(look, PROGRAMS)))


def detect_harness():
    """The harness that runs this program, as far as its environment tells."""
    if os.environ.get("CLAUDECODE"):
        return "claude"
    # Grok sets GROK_AGENT to 1 for the commands of its agent. With another value, the user chooses an agent for Grok.
    grok = os.environ.get("GROK_AGENT") == "1" or os.environ.get("CURSOR_AGENT")
    # In Grok, only a session of Codex counts, because the user can have set other variables of Codex, such as its key.
    codex = ("CODEX_THREAD_ID", "CODEX_SESSION_ID", "CODEX_SANDBOX") if grok else ("CODEX_",)
    if any(name.startswith(codex) and (value or not grok) for name, value in os.environ.items() if name not in ("CODEX_HOME",)):
        return "codex"
    # The terminal of Antigravity sets an alias, also for Grok.
    if any(name.startswith("ANTIGRAVITY_") for name, value in os.environ.items()
           if not (grok and (not value or name.endswith(("_API_KEY", "_CLI_ALIAS"))))):
        return "antigravity"
    if grok:
        return "grok"
    return None

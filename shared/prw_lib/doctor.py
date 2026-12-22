"""--doctor: what works, what is missing, and how to fix it. Changes nothing."""
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

from . import reviewers as reviewer_tools, settings, skills
from .util import Problem, git_out, hide_secrets, run

PROGRAMS = {"claude": "claude", "codex": "codex", "antigravity": "agy"}
INSTALL_HELP = {
    "git": "https://git-scm.com/downloads", "gh": "https://cli.github.com", "claude": "https://code.claude.com/docs/en/setup",
    "codex": "https://developers.openai.com/codex/cli",
}


def _first_line(result):
    lines = (result.out or result.err).strip().splitlines()
    return lines[0] if lines else ""


def tool(name):
    """not installed, installed but not logged in, or ready."""
    env = reviewer_tools.clean_environment()[0] if name in ("claude", "codex") else None
    version = run([name, "--version"], timeout=30, env=env)
    if version.missing:
        return {"state": "not installed", "fix": f"Install it: {INSTALL_HELP.get(name, 'see its documentation')}"}
    row = {"state": "ready", "version": _first_line(version)}
    if name == "gh":
        login = run(["gh", "auth", "status", "--active"], timeout=60)
        if not login.ok:
            network = re.search(r"(?i)error connecting|dial tcp|no such host|timeout", login.out + login.err)
            row.update(state="installed, GitHub not reachable" if network else "installed, not logged in",
                       fix="Check the network, a VPN or its DNS server." if network else "gh auth login")
    elif name == "claude":
        login = run(["claude", "auth", "status"], timeout=60, env=env)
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
        login = run(["codex", "login", "status"], timeout=60, env=env)
        if not login.ok:
            row.update(state="installed, not logged in", fix="codex login")
        else:
            row["login"] = _first_line(login).replace("Logged in using ", "")
    return row


def needed(values, harness):
    """What the enabled settings need, so that nothing else is reported as missing."""
    reviews = values["reviews"]
    adversarial = reviews["adversarial"]
    other = adversarial["reviewer"] if adversarial["reviewer"] != "auto" else "codex" if harness == "claude" else "claude"
    result = {
        "gstackReview": reviews["gstackReview"]["enabled"] or (reviews["security"]["enabled"] and reviews["security"]["gstackSpecialist"]),
        "mattpocockReview": reviews["standards"]["enabled"] or reviews["spec"]["enabled"],
        "claude": reviews["claudeCodeReview"]["enabled"] or (reviews["security"]["enabled"] and reviews["security"]["claudeSecurityReview"]),
        "codex": False, "adversarialReviewer": other if adversarial["enabled"] != "never" else None}
    if adversarial["enabled"] != "never":
        result[other] = True
    return result


def chosen_skills(values):
    reviews = values["reviews"]
    matt = next((reviews[name]["skill"] for name in ("standards", "spec") if reviews[name]["skill"] != "auto"), "auto")
    return {"gstackReview": reviews["gstackReview"]["skill"], "mattpocockReview": matt}


def dependencies(harness, values, root=None, loaded=None, github=True, invocation=None):
    """The quick check at the start of a run: only what this run uses."""
    if invocation:
        # A quick run opts into individual reviewers explicitly. A documentation
        # run never needs them, even if they are enabled for the project.
        quick = invocation["options"].get("quick")
        if invocation["skill"] == "document-pr" or quick:
            explicit = {item["path"] for item in invocation["overrides"]}
            values = settings.merge({}, values)
            for name in ("gstackReview", "standards", "spec", "claudeCodeReview", "security", "adversarial"):
                if not quick or f"reviews.{name}.enabled" not in explicit:
                    values["reviews"][name]["enabled"] = "never" if name == "adversarial" else False
    need = needed(values, harness)
    found = skills.find(harness, root, chosen_skills(values), loaded) if need["gstackReview"] or need["mattpocockReview"] else {}
    names = ["git", *(["gh"] if github else []), *(name for name in ("claude", "codex") if need[name])]
    with ThreadPoolExecutor(len(names)) as pool:
        tools = dict(zip(names, pool.map(tool, names)))
    reviewers, reviews = {}, values["reviews"]

    def skill_state(key, wanted):
        if not wanted:
            return "turned off"
        row = found[key]
        return "ready" if row["state"] == "ready" else f"{row['state']}. {row.get('fix', '')}".strip()

    def tool_state(name, wanted):
        if not wanted:
            return "turned off"
        row = tools.get(name) or tool(name)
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
    code = ("gstackReview", "standards", "spec", "claudeCodeReview", "adversarial")
    missing = {name: state for name, state in reviewers.items() if state not in ("ready", "turned off")}
    return {"tools": tools, "skills": found, "reviewers": reviewers, "missing": missing,
            "adversarialReviewer": need["adversarialReviewer"], "anyCodeReview": any(reviewers[name] == "ready" for name in code),
            "onMissing": reviews["onMissing"], "stop": [name for name in ("git", "gh") if name in tools and tools[name]["state"] != "ready"]}


def text(harness, overrides=(), base=None, loaded=None):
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
    checked = dependencies(harness, config["values"], root, loaded)

    lines.append("Tools")
    row("python3", "ready", ".".join(map(str, sys.version_info[:3])))
    for name, item in checked["tools"].items():
        more = ", ".join(part for part in (item.get("version"), "login: " + item["login"] if item.get("login") else None) if part)
        row(name, item["state"], more, item.get("fix"), item["state"] != "ready")
    lines += ["", f"Reviewers in {harness}"]
    for name, state in checked["reviewers"].items():
        row(name, state, problem=state not in ("ready", "turned off"))
    lines += ["", "Skills of others"]
    for item in checked["skills"].values():
        skill = item["skill"]
        row(item["title"], item["state"], f"{skill['name']} ({skill['origin']})" if skill else "", item.get("fix"))
        for other in item["rejected"]:
            row("", f"not used: {other['path']}", other["why"])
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
    def look(program):
        version = run([program, "--version"], timeout=15, env=reviewer_tools.clean_environment()[0])
        return {"program": program, "state": "not installed" if version.missing else "installed", "version": _first_line(version)}

    with ThreadPoolExecutor(len(PROGRAMS)) as pool:
        return dict(zip(PROGRAMS, pool.map(look, PROGRAMS.values())))


def detect_harness():
    """The harness that runs this program, as far as its environment tells."""
    if os.environ.get("CLAUDECODE"):
        return "claude"
    if any(name.startswith("CODEX_") for name in os.environ if name not in ("CODEX_HOME",)):
        return "codex"
    if any(name.startswith("ANTIGRAVITY_") for name in os.environ):
        return "antigravity"
    return None

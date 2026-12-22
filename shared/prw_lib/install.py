"""Facts and safe file operations for the installation wizard. The agent asks before each step."""
import filecmp
import os
import shutil

from . import doctor, skills
from .util import Problem, git_out

NAMES = ("prepare-pr", "document-pr", "merge-pr")
GSTACK = "https://github.com/garrytan/gstack"
MATT = "https://github.com/mattpocock/skills"


def own_folder():
    """The folder of the skill that contains this program."""
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _gstack_checkout():
    for folder in ("~/.claude/skills/gstack", "~/gstack"):
        path = os.path.expanduser(folder)
        if "garrytan/gstack" in (git_out("-C", path, "remote", "get-url", "origin") or "" if os.path.isdir(path) else ""):
            return path
    return None


def commands(reviewer, harness):
    """The exact commands from the table of sources."""
    if reviewer == "gstackReview":
        checkout = _gstack_checkout()
        host = {"claude": "claude", "codex": "codex", "antigravity": "agy"}[harness]
        steps, selection = [], ["--add-include", "review"]  # keeps the names and skills of an existing installation
        if not checkout:
            selection = ["--prefix"]
            checkout = os.path.expanduser("~/.claude/skills/gstack" if harness == "claude" else "~/gstack")
            steps.append(["git", "clone", "--single-branch", "--depth", "1", GSTACK + ".git", checkout])
        steps.append([os.path.join(checkout, "setup"), "--host", host, *selection])
        return {"source": GSTACK, "folder": checkout, "commands": steps, "sideEffects": [
            "It needs Bun.", "It links more skills than the review.", "By default it adds hooks to ~/.claude/settings.json."]}
    if harness == "claude":
        steps = [["claude", "plugin", "install", "mattpocock-skills@claude-plugins-official"]]
        return {"source": MATT, "folder": "~/.claude/plugins", "commands": steps, "sideEffects": ["It installs all skills of the plugin."]}
    if harness == "codex":
        steps = [["codex", "plugin", "marketplace", "add", "mattpocock/skills"], ["codex", "plugin", "add", "mattpocock-skills@mattpocock"]]
        return {"source": MATT, "folder": "~/.codex/plugins", "commands": steps, "sideEffects": ["It installs all skills of the plugin."]}
    clone, link = os.path.expanduser("~/mattpocock-skills"), os.path.expanduser("~/.gemini/config/skills/mattpocock-code-review")
    return {"source": MATT, "folder": clone, "commands": [
        ["git", "clone", "--single-branch", "--depth", "1", MATT + ".git", clone],
        ["ln", "-s", os.path.join(clone, "skills/engineering/code-review"), link]],
        "sideEffects": ["The cloned folder must stay where it is, because the skill is a link to it."]}


def missing(harness, values, root=None, loaded=None):
    """Third-party skills that an enabled setting needs and that are not there."""
    need, found = doctor.needed(values, harness), skills.find(harness, root, doctor.chosen_skills(values), loaded)
    return [{"skill": item["title"], "needs": name, **commands(name, harness), "taken": [
        other["path"] for other in item["rejected"] if other["place"] != "repository"]}
        for name, item in found.items() if need[name] and item["state"] == "missing"]


def _same(first, second):
    comparison = filecmp.dircmp(first, second, ignore=["__pycache__", ".DS_Store"])
    if comparison.left_only or comparison.right_only or comparison.funny_files:
        return False
    _, different, errors = filecmp.cmpfiles(first, second, comparison.common_files, shallow=False)
    return not different and not errors and all(
        _same(os.path.join(first, name), os.path.join(second, name)) for name in comparison.common_dirs)


def _state(source, target):
    if os.path.islink(target) or os.path.lexists(target) and not os.path.isdir(target):
        if os.path.exists(target) and os.path.realpath(target) == os.path.realpath(source):
            return "linked to this one"
        return "taken by something else"
    if not os.path.isdir(target):
        return "not installed"
    if _same(source, target):
        return "installed"
    try:
        with open(os.path.join(target, "SKILL.md"), encoding="utf-8") as file:
            name = skills.front_matter(file.read()).get("name")
        if name == os.path.basename(source) and os.path.isfile(os.path.join(target, "scripts", "prw.py")):
            return "another version"
    except OSError:
        pass
    return "taken by something else"


def targets(root=None):
    """Where the three skills can go: into the repository, or for the user."""
    home = os.path.expanduser("~")
    result = {"personal": {"claude": os.path.join(home, ".claude/skills"), "codex": os.path.join(home, ".agents/skills"),
                           "antigravity": os.path.join(home, ".gemini/config/skills")}}
    if root:
        result["repository"] = {"claude": os.path.join(root, ".claude/skills"), "codex": os.path.join(root, ".agents/skills"),
                                "antigravity": os.path.join(root, ".agents/skills")}
    return result


def status(root=None):
    source = os.path.dirname(own_folder())
    rows = []
    for place, folders in targets(root).items():
        for folder in sorted(set(folders.values())):
            for name in NAMES:
                full = os.path.join(source, name)
                rows.append({"place": place, "harnesses": sorted(harness for harness, path in folders.items() if path == folder),
                             "skill": name, "target": os.path.join(folder, name),
                             "state": _state(full, os.path.join(folder, name)) if os.path.isdir(full) else "source not found next to this skill"})
    return rows


def copy(name, folder, replace=False):
    """Copy one skill. Anything else with this name stays, and another version only goes after `replace`."""
    if name not in NAMES:
        raise Problem(f"Unknown skill {name}.")
    source, target = os.path.join(os.path.dirname(own_folder()), name), os.path.join(os.path.abspath(os.path.expanduser(folder)), name)
    if not os.path.isfile(os.path.join(source, "SKILL.md")):
        raise Problem(f"{name} is not next to this skill, so it cannot be copied from here.")
    state = _state(source, target)
    if state in ("installed", "linked to this one"):
        return {"skill": name, "target": target, "changed": False, "state": state}
    if state == "taken by something else":
        raise Problem(f"{target} contains something else. Nothing was changed.", target=target)
    if state == "another version" and not replace:
        raise Problem(f"{target} contains another version of {name}. Ask, then use --replace.", target=target)
    # Copy next to the target first, so that an interrupted copy never leaves half a skill.
    os.makedirs(os.path.dirname(target), exist_ok=True)
    temporary, old = f"{target}.new-{os.getpid()}", f"{target}.old-{os.getpid()}"
    try:
        shutil.copytree(source, temporary, ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
        if state == "another version":
            os.rename(target, old)
        os.rename(temporary, target)
    except BaseException:
        if os.path.isdir(old) and not os.path.isdir(target):
            os.rename(old, target)
        raise
    finally:
        shutil.rmtree(temporary, ignore_errors=True)
    shutil.rmtree(old, ignore_errors=True)
    return {"skill": name, "target": target, "changed": True, "state": "installed"}

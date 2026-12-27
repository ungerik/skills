"""Facts and safe file operations for the installation wizard. The agent asks before each step."""
import os
import shutil

from . import doctor, naming, skills
from .util import Problem, git_out

GSTACK = "https://github.com/garrytan/gstack"
MATT = "https://github.com/mattpocock/skills"
GUIDE = "https://github.com/ungerik/skills/blob/main/docs/review-skills.md"
RENAMED = {"SKILL.md": naming.rename_head, "usage.txt": naming.rename}  # files of a skill that say its name to the user


def _gstack_checkout():
    for folder in ("~/.claude/skills/gstack", "~/gstack"):
        path = os.path.expanduser(folder)
        if "garrytan/gstack" in (git_out("-C", path, "remote", "get-url", "origin") or "" if os.path.isdir(path) else ""):
            return path
    return None


def origin(reviewer, harness):
    """Where the user gets a skill. No commands: this program and the agent download no code of other authors."""
    if reviewer == "gstackReview":
        return {"source": GSTACK, "guide": GUIDE + "#gstack", "existing": _gstack_checkout(), "sideEffects": [
            "It needs Bun.", "It links more skills than the review.", "By default it adds hooks to ~/.claude/settings.json."]}
    effect = ("The cloned folder must stay where it is, because the skill is a link to it." if harness == "antigravity"
              else "It installs all skills of the plugin.")
    return {"source": MATT, "guide": GUIDE + "#matt-pococks-skills", "sideEffects": [effect]}


def missing(harness, values, root=None, loaded=None):
    """Third-party skills that an enabled setting needs and that are not there."""
    need, found = doctor.needed(values, harness), skills.find(harness, root, doctor.chosen_skills(values), loaded)
    return [{"skill": item["title"], "needs": name, **origin(name, harness), "taken": [
        other["path"] for other in item["rejected"] if other["place"] != "repository"]}
        for name, item in found.items() if need[name] and item["state"] == "missing"]


def _content(folder, prefix):
    """All files of a skill as they are in a copy with this prefix."""
    files = {}
    for path, folders, names in os.walk(folder):
        folders[:] = [name for name in folders if name != "__pycache__"]
        for name in names:
            if name != ".DS_Store":
                full = os.path.join(path, name)
                with open(full, "rb") as file:
                    files[os.path.relpath(full, folder)] = file.read()
    for name, rename in RENAMED.items():
        if name in files:
            files[name] = rename(files[name].decode("utf-8", "surrogateescape"), prefix).encode("utf-8", "surrogateescape")
    return files


def _same(source, target, prefix):
    try:
        return _content(source, prefix) == _content(target, prefix)
    except OSError:
        return False


def _state(source, target, prefix):
    copy = naming.identify(target)
    if os.path.islink(target) or os.path.lexists(target) and not os.path.isdir(target):
        linked = copy and copy["prefix"] == prefix and os.path.realpath(target) == os.path.realpath(source)
        return "linked to this one" if linked else "taken by something else"
    if not os.path.isdir(target):
        return "not installed"
    if not copy or copy["skill"] != naming.identify(source)["skill"]:
        return "taken by something else"
    return "installed" if copy["prefix"] == prefix and _same(source, target, prefix) else "another version"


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
    """Where the three skills are, under whatever name, and where they could go."""
    sources, prefix, rows = naming.beside(), naming.own_prefix(), []
    for place, folders in targets(root).items():
        for folder in sorted(set(folders.values())):
            for name, copies in naming.inside(folder).items():
                called = naming.with_prefix(name, prefix)
                for copy in copies or [{"name": called, "prefix": prefix, "path": os.path.join(folder, called)}]:
                    rows.append({"place": place, "harnesses": sorted(harness for harness, path in folders.items() if path == folder),
                                 "skill": name, "name": copy["name"], "target": copy["path"],
                                 "state": _state(sources[name][0]["path"], copy["path"], copy["prefix"]) if sources[name]
                                 else "source not found next to this skill"})
    return rows


def _kept_prefix(name, installed):
    """Without a choice, names stay: that of this skill in the folder, else that of the other two, else that of the running one."""
    for copies in (installed[name], [copy for found in installed.values() for copy in found]):
        prefixes = sorted({copy["prefix"] for copy in copies} - {""})
        if len(prefixes) > 1:
            raise Problem(f"The folder contains skills with the prefixes {', '.join(prefixes)}. Ask which one to keep, then use --prefix.")
        if copies:
            return prefixes[0] if prefixes else ""
    return naming.own_prefix()


def _plan(name, folder, replace, prefix):
    """What copying one skill means. Raises a problem if something is in the way."""
    sources, installed = naming.beside()[name], naming.inside(folder)
    if not sources:
        raise Problem(f"{name} is not next to this skill, so it cannot be copied from here.")
    if prefix is None:
        prefix = _kept_prefix(name, installed)
    called = naming.with_prefix(name, prefix)
    source, target = sources[0]["path"], os.path.join(folder, called)
    state = _state(source, target, prefix)
    others = [copy["path"] for copy in installed[name] if copy["path"] != target]
    if state == "taken by something else":
        raise Problem(f"{target} contains something else. Nothing was changed.", target=target)
    if not replace and state == "another version":
        raise Problem(f"{target} contains another version of {name}. Ask, then use --replace.", target=target)
    if not replace and others:
        raise Problem(f"{name} is already there under another name: {', '.join(others)}. Ask, then use --replace to have only {called}.",
                      target=target, others=others)
    return {"skill": name, "name": called, "prefix": prefix, "source": source, "target": target, "state": state, "others": others}


def _write(plan):
    source, target = plan["source"], plan["target"]
    # Copy next to the target first, so that an interrupted copy never leaves half a skill.
    os.makedirs(os.path.dirname(target), exist_ok=True)
    temporary, old = f"{target}.new-{os.getpid()}", f"{target}.old-{os.getpid()}"
    try:
        shutil.copytree(source, temporary, ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
        content = _content(source, plan["prefix"])
        for name in RENAMED:
            if name in content:
                with open(os.path.join(temporary, name), "wb") as file:
                    file.write(content[name])
        if plan["state"] == "another version":
            os.rename(target, old)
        os.rename(temporary, target)
    except BaseException:
        if os.path.isdir(old) and not os.path.isdir(target):
            os.rename(old, target)
        raise
    finally:
        shutil.rmtree(temporary, ignore_errors=True)
    shutil.rmtree(old, ignore_errors=True)


def copy(folder, name=None, replace=False, prefix=None):
    """Copy one skill or all three, with the names they have in the folder, or with another prefix ("" for none).

    Anything else with this name stays. Another version, or a copy under another name, only goes after `replace`.
    """
    if name and name not in naming.NAMES:
        raise Problem(f"Unknown skill {name}.")
    folder = os.path.abspath(os.path.expanduser(folder))
    prefix = naming.check_prefix(prefix) if prefix else prefix
    plans = [_plan(each, folder, replace, prefix) for each in ([name] if name else naming.NAMES)]
    for plan in plans:
        if plan["state"] in ("not installed", "another version"):
            _write(plan)
    # Only now, because the old copies can be the sources, and contain this program.
    for path in (path for plan in plans for path in plan["others"]):
        if os.path.islink(path):
            os.unlink(path)
        else:
            shutil.rmtree(path)
    return {"skills": [{"skill": plan["skill"], "name": plan["name"], "target": plan["target"], "removed": plan["others"],
                        "changed": bool(plan["others"]) or plan["state"] in ("not installed", "another version"),
                        "state": "linked to this one" if plan["state"] == "linked to this one" else "installed"} for plan in plans]}

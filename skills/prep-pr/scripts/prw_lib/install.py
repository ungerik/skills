"""Facts and safe file operations for the installation wizard. The agent asks before each step."""
import contextlib
import json
import os
import shutil

from . import doctor, naming, skills
from .skills import GUIDE
from .util import Problem, git_out, write_atomic

GSTACK = "https://github.com/garrytan/gstack"
MATT = "https://github.com/mattpocock/skills"
RENAMED = {"SKILL.md": naming.rename_head, "usage.txt": naming.rename}  # files of a skill that say its name to the user
IGNORED = ("__pycache__", ".DS_Store")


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
    link, plugin = "The cloned folder must stay where it is, because the skill is a link to it.", "It installs all skills of the plugin."
    effects = {"antigravity": [link], "grok": ["In the terminal: " + plugin, "For the app: " + link]}.get(harness, [plugin])
    return {"source": MATT, "guide": GUIDE + "#matt-pococks-skills", "sideEffects": effects}


def missing(harness, values, root=None, loaded=None):
    """Third-party skills that an enabled setting needs and that are not there."""
    need, found = doctor.needed(values, harness), skills.find(harness, root, doctor.chosen_skills(values), loaded)
    return [{"skill": item["title"], "needs": name, **origin(name, harness), "taken": [
        other["path"] for other in item["rejected"] if other["place"] != "repository"]}
        for name, item in found.items() if need[name] and item["state"] == "missing"]


def _content(folder, prefix=None):
    """All files of a skill, as they are, or as they would be in a copy with this prefix."""
    files = {}
    for path, folders, names in os.walk(folder):
        folders[:] = [name for name in folders if name not in IGNORED]
        for name in names:
            if name not in IGNORED:
                full = os.path.join(path, name)
                with open(full, "rb") as file:
                    files[os.path.relpath(full, folder)] = file.read()
    for name, rename in RENAMED.items():
        if name in files and prefix is not None:
            files[name] = rename(files[name].decode("utf-8", "surrogateescape"), prefix).encode("utf-8", "surrogateescape")
    return files


def _same(source, target, prefix):
    try:
        return _content(source, prefix) == _content(target)
    except OSError:
        return False


def _is_link(path):
    """Also for the junctions of Windows, which os.path.islink does not know."""
    place = os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))
    return os.path.islink(path) or os.path.normcase(os.path.realpath(path)) != os.path.normcase(place)


def _state(source, target, prefix):
    copy = naming.identify(target)
    if _is_link(target) or os.path.lexists(target) and not os.path.isdir(target):
        if not copy or copy["skill"] != naming.identify(source)["skill"]:
            return "taken by something else"
        this = copy["prefix"] == prefix and os.path.realpath(target) == os.path.realpath(source)
        return "linked to this one" if this else "linked to another copy"
    if not os.path.isdir(target):
        return "not installed"
    if not copy or copy["skill"] != naming.identify(source)["skill"]:
        return "taken by something else"
    return "installed" if copy["prefix"] == prefix and _same(source, target, prefix) else "another version"


def targets(root=None):
    """Where these skills can go: into the repository, or for the user."""
    home = os.path.expanduser("~")
    result = {"personal": {"claude": os.path.join(home, ".claude/skills"), "codex": os.path.join(home, ".agents/skills"),
                           "antigravity": os.path.join(home, ".gemini/config/skills"),
                           # Of the folders of Grok, the app and the terminal program both read this one.
                           "grok": os.path.join(home, ".agents/skills")}}
    if root:
        result["repository"] = {"claude": os.path.join(root, ".claude/skills"), "codex": os.path.join(root, ".agents/skills"),
                                "antigravity": os.path.join(root, ".agents/skills"), "grok": os.path.join(root, ".agents/skills")}
    return result


def status(root=None):
    """Where these skills are, under whatever name, and where they could go."""
    sources, rows, seen = naming.beside(), [], set()
    for place, folders in targets(root).items():
        for folder in sorted(set(folders.values())):
            installed = naming.inside(folder)
            for name, copies in installed.items():
                try:
                    prefix = _kept_prefix(name, installed)  # the name that `copy` would give it
                except Problem:  # several prefixes, so the user has to choose
                    prefix = naming.own_prefix()
                called = naming.with_prefix(name, prefix)
                for copy in copies or [{"name": called, "prefix": prefix, "path": os.path.join(folder, called)}]:
                    if copies:
                        seen.add(os.path.normcase(os.path.realpath(copy["path"])))
                    rows.append({"place": place, "harnesses": sorted(harness for harness, path in folders.items() if path == folder),
                                 "skill": name, "name": copy["name"], "target": copy["path"],
                                 "state": _state(sources[name][0]["path"], copy["path"], copy["prefix"]) if sources[name]
                                 else "source not found next to this skill"})
    config_path = os.path.expanduser(skills.ANTIGRAVITY_SKILLS_JSON)
    for copy in naming.in_skills_json(config_path):
        real = skills._real(copy["path"])
        if real not in seen:
            seen.add(real)
            name = copy["skill"]
            rows.append({"place": "skills.json", "harnesses": ["antigravity"], "skill": name, "name": copy["name"], "target": copy["path"],
                         "state": _state(sources[name][0]["path"], copy["path"], copy["prefix"]) if sources[name]
                         else "source not found next to this skill"})
    return rows


def register_antigravity_skills():
    """Register the Antigravity ship-request plugin's skills/ folder in ~/.gemini/config/skills.json."""
    config_path = os.path.expanduser(skills.ANTIGRAVITY_SKILLS_JSON)
    config_dir = os.path.dirname(config_path)
    if not os.path.isdir(config_dir):
        raise Problem("The ship-request plugin was not found in ~/.gemini/config/plugins/. "
                      "Install it first with: agy plugin install https://github.com/ungerik/skills")
    with _alone(config_dir):
        info = naming.antigravity_plugin_status()
        if info["state"] == "not installed":
            raise Problem("The ship-request plugin was not found in ~/.gemini/config/plugins/. "
                          "Install it first with: agy plugin install https://github.com/ungerik/skills")
        if info["state"] == "disabled":
            raise Problem("The ship-request plugin in ~/.gemini/config/plugins/ is disabled in ~/.gemini/config/config.json. "
                          "Enable it first with: agy plugin enable ship-request")
        entry_path, plugin_dir = info["entryPath"], info["pluginSkillsFolder"]
        data, error = skills.read_skills_json(config_path)
        if error:
            raise Problem(f"{config_path}: {error} Nothing was changed.", file=config_path)
        if info["state"] == "registered":
            return {"file": config_path, "path": entry_path, "changed": False, "state": "already registered"}
        if info.get("otherCopies"):
            copies = ", ".join(info["otherCopies"])
            raise Problem(f"Antigravity already loads ship-request skills from {copies}; registering {entry_path} would expose duplicate copies. "
                          "Remove those copies first if you want ACP to use the plugin. Nothing was changed.", otherCopies=info["otherCopies"])
        plugin_real = skills._real(plugin_dir)
        entries = list((data or {}).get("entries") or [])
        for item in entries:
            if isinstance(item, dict):
                resolved = skills._resolve_config_path(item.get("path"), config_dir)
                if resolved and skills._real(resolved) == plugin_real:
                    if item.get("include_only") is not None or item.get("exclude") is not None:
                        hidden = ", ".join(info["unexposed"]) or "some skills"
                        raise Problem(f"{config_path} already has an entry for {entry_path}, but its include_only or exclude filter hides {hidden}. "
                                      "Update that entry manually. Nothing was changed.", file=config_path)
                    return {"file": config_path, "path": entry_path, "changed": False, "state": "already registered"}
        updated = dict(data) if data is not None else {}
        entries.append({"path": entry_path})
        updated["entries"] = entries
        write_atomic(config_path, json.dumps(updated, indent=2, ensure_ascii=False) + "\n")
        return {"file": config_path, "path": entry_path, "changed": True, "state": "registered"}


def unregister_antigravity_skills():
    """Remove the Antigravity ship-request plugin's skills/ entry from ~/.gemini/config/skills.json."""
    config_path = os.path.expanduser(skills.ANTIGRAVITY_SKILLS_JSON)
    config_dir = os.path.dirname(config_path)
    if not os.path.lexists(config_path):
        return {"file": config_path, "removed": [], "changed": False, "state": "not registered"}
    with _alone(config_dir):
        data, error = skills.read_skills_json(config_path)
        if error:
            raise Problem(f"{config_path}: {error} Nothing was changed.", file=config_path)
        if data is None or "entries" not in data:
            return {"file": config_path, "removed": [], "changed": False, "state": "not registered"}
        targets_real = {skills._real(naming.antigravity_default_plugin_skills_dir())}
        info = naming.antigravity_plugin_status()
        if info["pluginSkillsFolder"]:
            targets_real.add(skills._real(info["pluginSkillsFolder"]))
        kept, removed = [], []
        for item in data["entries"]:
            resolved = skills._resolve_config_path(item.get("path"), config_dir) if isinstance(item, dict) else None
            if resolved and skills._real(resolved) in targets_real:
                removed.append(item.get("path"))
            else:
                kept.append(item)
        if not removed:
            return {"file": config_path, "removed": [], "changed": False, "state": "not registered"}
        updated = dict(data)
        updated["entries"] = kept
        write_atomic(config_path, json.dumps(updated, indent=2, ensure_ascii=False) + "\n")
        return {"file": config_path, "removed": removed, "changed": True, "state": "removed"}


def _kept_prefix(name, installed, wanted=False):
    """Without a choice, names stay: that of this skill in the folder, else that of the others, else that of the running one.

    If a prefix is `wanted`, names without one do not count, and there is a default.
    """
    for copies in (installed[name], [copy for found in installed.values() for copy in found]):
        prefixes = sorted({copy["prefix"] for copy in copies} - {""})
        if len(prefixes) > 1:
            raise Problem(f"The folder contains skills with the prefixes {', '.join(prefixes)}. Ask which one {name} should have, then use "
                          f"--name {name} --prefix. Without --name, all of them get the prefix. To update a skill under its present name, use only --name.")
        if prefixes:
            return prefixes[0]
        if copies and not wanted:
            return ""
    return naming.own_prefix() or (naming.PROPOSED_PREFIX if wanted else "")


def proposed_prefix(root=None):
    """For a user who wants a prefix but names none: the one already used, if it is clear which, else the default."""
    folders = {os.path.expanduser(folder) for places in skills.FOLDERS.values() for folder in places}
    folders.update(os.path.join(root, folder) for places in skills.PROJECT_FOLDERS.values() for folder in places if root)
    used = {copy["prefix"] for folder in folders for copies in naming.inside(folder).values() for copy in copies}
    configs = [(os.path.expanduser(skills.ANTIGRAVITY_SKILLS_JSON), None, None)]
    if root:
        configs.append((os.path.join(root, skills.ANTIGRAVITY_PROJECT_SKILLS_JSON), root, root))
    for config_path, base, within in configs:
        used.update(copy["prefix"] for copy in naming.in_skills_json(config_path, base, within=within))
    used.discard("")
    return naming.own_prefix() or (used.pop() if len(used) == 1 else naming.PROPOSED_PREFIX)


def _version(folder):
    try:
        with open(os.path.join(folder, "scripts/prw_lib/data/VERSION"), encoding="utf-8") as file:
            return file.read().strip()
    except (OSError, UnicodeError):
        return "of unknown version"


def _leads_through(link, path):
    """Whether a link leads to or into this folder or link, directly or through other links."""
    wanted, steps = os.lstat(path), []
    step = link
    while os.path.islink(step) and step not in steps:
        steps.append(step)
        step = os.path.normpath(os.path.join(os.path.realpath(os.path.dirname(step)), os.readlink(step)))
    for step in [*steps[1:], step, os.path.realpath(link)]:
        while True:
            # The same file, not the same text, because some file systems ignore capitals.
            if os.path.lexists(step) and os.path.samestat(os.lstat(step), wanted):
                return True
            if os.path.dirname(step) == step:
                break
            step = os.path.dirname(step)
    return False


def _links_to(path, root):
    """Links in the folders of the harnesses that would lead nowhere without this folder or link."""
    folder = os.path.dirname(path)
    project = os.path.dirname(os.path.dirname(folder))  # the repository or home folder with this folder, which can be another one than `root`
    folders = {folder, *(other for place in (*targets(root).values(), *targets(project).values()) for other in place.values())}
    folders.update(os.path.expanduser(other) for places in skills.FOLDERS.values() for other in places)
    folders.update(os.path.join(base, other) for base in (root, project) if base for places in skills.PROJECT_FOLDERS.values() for other in places)
    found = []
    for other in sorted(folders):
        for name in sorted(os.listdir(other)) if os.path.isdir(other) else ():
            link = os.path.join(other, name)
            if link != path and _is_link(link) and _leads_through(link, path):
                found.append(link)
    return found


def _plan(name, folder, prefix, root):
    """What copying one skill means. Raises a problem if something is in the way that `replace` does not cover."""
    sources, installed = naming.beside()[name], naming.inside(folder)
    if not sources:
        raise Problem(f"{name} is not next to this skill, so it cannot be copied from here.")
    if prefix is None or prefix is True:
        prefix = _kept_prefix(name, installed, wanted=bool(prefix))
        naming.check_name(name, prefix)
    called = naming.with_prefix(name, prefix)
    source, target = sources[0]["path"], os.path.join(folder, called)
    state = _state(source, target, prefix)
    if state == "taken by something else":
        raise Problem(f"{target} contains something else. Nothing was changed.", target=target)
    if state == "linked to another copy":
        real = os.path.realpath(target)
        raise Problem(f"{target} is a link to {real}. Nothing was changed. Install into {os.path.dirname(real)} instead, or remove the link first.", target=target)
    others = [copy["path"] for copy in installed[name] if copy["path"] != target]
    for path in others:
        links = [link for link in _links_to(path, root) if link not in others]
        if links:
            raise Problem(f"{path} cannot be removed, because a link leads to it: {', '.join(links)}. Nothing was changed. "
                          "First install into the folder of the link, or remove the link.", links=links)
    return {"skill": name, "name": called, "prefix": prefix, "source": source, "target": target, "others": others,
            "write": state in ("not installed", "another version"), "replaces": state == "another version", "linked": state == "linked to this one"}


def _write(plan):
    source, target = plan["source"], plan["target"]
    # Copy next to the target first, so that an interrupted copy never leaves half a skill.
    os.makedirs(os.path.dirname(target), exist_ok=True)
    temporary, old = f"{target}.new-{os.getpid()}", f"{target}.old-{os.getpid()}"
    try:
        shutil.copytree(source, temporary, ignore=shutil.ignore_patterns(*IGNORED))
        content = _content(source, plan["prefix"])
        for name in RENAMED:
            if name in content:
                with open(os.path.join(temporary, name), "wb") as file:
                    file.write(content[name])
        if plan["replaces"]:
            os.rename(target, old)
        os.rename(temporary, target)
    except BaseException:
        if os.path.isdir(old) and not os.path.isdir(target):
            os.rename(old, target)
        raise
    finally:
        shutil.rmtree(temporary, ignore_errors=True)
    shutil.rmtree(old, ignore_errors=True)


def _remove(plan):
    """Remove the copies under other names, but only while the new one is really there."""
    for path in plan["others"]:
        if not naming.identify(plan["target"]):
            raise Problem(f"{plan['target']} has disappeared. {path} was kept. Is another installation running?", target=plan["target"])
        if _is_link(path):
            os.unlink(path)
        else:
            shutil.rmtree(path)


@contextlib.contextmanager
def _alone(folder):
    """Two installations at the same time could remove each other's copies."""
    os.makedirs(folder, exist_ok=True)
    lock = os.path.join(folder, ".ship-request-install")
    try:
        os.mkdir(lock)
    except FileExistsError:
        raise Problem(f"Another installation into {folder} is running. If not, one was interrupted: check the folder, remove {lock} and try again.") from None
    try:
        yield
    finally:
        os.rmdir(lock)


def copy(folder, name=None, replace=False, prefix=None, root=None):
    """Copy one skill or all of them, with the names they have in the folder, or with another prefix: "" for none, True for the
    one already used or, if there is none, the suggested one.

    Anything else with this name stays. Another version, or a copy under another name, only goes after `replace`.
    """
    if name is not None and name not in naming.NAMES:
        raise Problem(f"Unknown skill {name!r}. Use {', '.join(naming.NAMES)}.")
    folder = os.path.abspath(os.path.expanduser(folder))
    prefix = naming.check_prefix(prefix) if isinstance(prefix, str) and prefix else prefix
    with _alone(folder):
        return _copy([_plan(each, folder, prefix, root) for each in ([name] if name else naming.NAMES)], replace)


def _copy(plans, replace):
    # Name everything that would go in one message, because the user agrees to all of it.
    gone = [f"{plan['target']} contains another version of {plan['skill']} ({_version(plan['target'])}) and would be overwritten with {_version(plan['source'])}"
            for plan in plans if plan["replaces"]]
    gone += [f"{path} ({_version(path)}) would be removed, because {plan['name']} ({_version(plan['source'])}) replaces it" for plan in plans for path in plan["others"]]
    if gone and not replace:
        raise Problem("; ".join(gone) + ". Nothing was changed. Ask, then use --replace.",
                      overwritten=[plan["target"] for plan in plans if plan["replaces"]], removed=[path for plan in plans for path in plan["others"]])
    for plan in plans:
        if plan["write"]:
            _write(plan)
    for plan in plans:  # only now, because the old copies can be the sources, and contain this program
        _remove(plan)
    return {"skills": [{"skill": plan["skill"], "name": plan["name"], "target": plan["target"], "removed": plan["others"],
                        "changed": plan["write"] or bool(plan["others"]), "state": "linked to this one" if plan["linked"] else "installed"} for plan in plans]}

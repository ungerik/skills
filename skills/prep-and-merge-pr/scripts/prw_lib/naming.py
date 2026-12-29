"""What these skills are called here. A copy can have a prefix, such as erik-prep-pr.

The name in a copy's SKILL.md is the only place that says so. Commands and settings use the names without a prefix.
"""
import os
import re

from . import skills
from .util import Problem

NAMES = ("prep-pr", "document-pr", "merge-pr", "prep-and-merge-pr")
PROPOSED_PREFIX = "ship-request"
# The shortest prefix that fits, because prep-and-merge-pr is not merge-pr with the prefix prep-and.
_NAME = re.compile(rf"(?<![\w-])((?:[a-z0-9]+-)*?)({'|'.join(NAMES)})(?![\w-])")
_HEAD = re.compile(r"\A---\r?\n.*?\r?\n---\r?\n\s*# [^\n]*\s+[^\n]*", re.S)  # front matter, title and first paragraph of SKILL.md
_LONGEST_NAME = 64  # what harnesses allow
_LONGEST_PREFIX = _LONGEST_NAME - max(map(len, NAMES)) - 1


def own_folder():
    """The folder of the skill that contains this program."""
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def check_prefix(text):
    prefix = text[:-1] if text.endswith("-") else text
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", prefix) or len(prefix) > _LONGEST_PREFIX:
        raise Problem(f"{text!r} cannot be a prefix. Use lowercase letters a-z, digits and single hyphens, at most {_LONGEST_PREFIX} characters.")
    for name in NAMES:
        check_name(name, prefix)
    return prefix


def check_name(name, prefix):
    """Also for the prefix of copies that are already there, because older versions allowed others."""
    called = with_prefix(name, prefix)
    if len(called) > _LONGEST_NAME:
        raise Problem(f"{prefix!r} cannot be a prefix, because {called} has more than {_LONGEST_NAME} characters. Choose a shorter one with --prefix.")
    if _NAME.fullmatch(called).group(2) != name:
        raise Problem(f"{prefix!r} cannot be a prefix, because {called} is the name of another of these skills. Choose another one with --prefix.")


def with_prefix(name, prefix):
    return f"{prefix}-{name}" if prefix else name


def rename(text, prefix):
    """Give these skills this prefix wherever a text names them, instead of the one they have there."""
    return _NAME.sub(lambda match: with_prefix(match.group(2), prefix), text)


def rename_head(text, prefix):
    """The same for SKILL.md, whose instructions after the first paragraph keep the names that the program knows."""
    return _HEAD.sub(lambda match: rename(match.group(0), prefix), text, count=1)


def identify(folder):
    """Which of these skills a folder contains, whatever it is called, or None."""
    if not os.path.isfile(os.path.join(folder, "scripts", "prw.py")):
        return None
    try:
        with open(os.path.join(folder, "SKILL.md"), encoding="utf-8", errors="replace") as file:
            match = _NAME.fullmatch(skills.front_matter(file.read()).get("name", ""))
    except OSError:
        return None
    return {"skill": match.group(2), "name": match.group(0), "prefix": match.group(1)[:-1], "path": folder} if match else None


def inside(folder):
    """The copies of each of these skills in a folder of skills. A folder with another name than its skill, such as a backup, is none."""
    found = {name: [] for name in NAMES}
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
        copy = identify(os.path.join(folder, name))
        if copy and copy["name"] == name:
            found[copy["skill"]].append(copy)
    return found


def own_prefix():
    return (identify(own_folder()) or {"prefix": ""})["prefix"]


def own_name(skill):
    """The name of the running skill, for messages to the user."""
    return with_prefix(skill, own_prefix())


def beside():
    """This copy and those next to it, for each skill the one with the same prefix first."""
    own, copies = identify(own_folder()), inside(os.path.dirname(own_folder()))
    if own and own["path"] not in [copy["path"] for copy in copies[own["skill"]]]:
        copies[own["skill"]].append(own)
    return {name: sorted(found, key=lambda copy: (copy["path"] != own_folder(), copy["prefix"] != own_prefix())) for name, found in copies.items()}


def _plugin(folder):
    """The name of the plugin that contains a folder, which is part of the names of its skills, or None."""
    for place in dict.fromkeys(place for harness in ("claude", "codex", "grok") for place in skills.PLUGINS[harness]):
        try:
            parts = os.path.relpath(folder, os.path.expanduser(place)).split(os.sep)
        except ValueError:  # on another drive of Windows
            continue
        if parts[0] != os.pardir and len(parts) > 2:
            return skills.plugin_name(place, parts)
    return None


def names(harness=None, root=None):
    """The name of each skill here, or None. Looks next to this skill, then where the harness finds its skills."""
    own = _plugin(own_folder())
    result = {name: (f"{own}:" if own else "") + copies[0]["name"] if copies else None for name, copies in beside().items()}
    if harness and None in result.values():
        found = {name: [] for name in NAMES}
        for path, place, plugin in skills._candidates(harness, root):
            copy = identify(path)
            if copy and copy["name"] == os.path.basename(path):  # as in `inside`
                full = f"{plugin}:{copy['name']}" if plugin and harness != "antigravity" else copy["name"]
                # The repository last, because a PR can change it. Of several plugin versions, the newest.
                order = ("repository", "plugin", "personal").index(place)
                found[copy["skill"]].append((order, skills._version_key(path) if plugin else [], full))
        for name, copies in found.items():
            if result[name] is None and copies:
                result[name] = max(copies)[2]
    return result


def antigravity_plugin_status():
    """Whether ship-request is installed as an Antigravity plugin and exposed to ACP clients via skills.json or personal folders."""
    home = os.path.expanduser("~")
    config_path = os.path.expanduser(skills.ANTIGRAVITY_SKILLS_JSON)
    config_dir = os.path.dirname(config_path)
    disabled = skills._antigravity_disabled_plugins()
    by_parent = {}
    for place in skills.PLUGINS["antigravity"]:
        cache = os.path.expanduser(place)
        for folder, folders, files in os.walk(cache):
            if folder == cache and disabled:
                folders[:] = sorted(name for name in folders if name not in ("node_modules", ".git") and name not in disabled)
            else:
                folders[:] = sorted(name for name in folders if name not in ("node_modules", ".git"))
            if "SKILL.md" in files:
                copy = identify(folder)
                if copy and copy["name"] == os.path.basename(folder):
                    by_parent.setdefault(os.path.dirname(folder), {})[copy["skill"]] = folder
                folders[:] = []
    if not by_parent:
        return {"state": "not installed", "skillsJson": config_path, "pluginSkillsFolder": None, "entryPath": None,
                "skills": [], "unexposed": []}
    default_dir = os.path.join(home, ".gemini", "config", "plugins", "ship-request", "skills")
    plugin_dir = default_dir if default_dir in by_parent else max(by_parent, key=lambda path: (len(by_parent[path]), path))
    plugin_skills = [name for name in NAMES if name in by_parent[plugin_dir]]
    try:
        rel = os.path.relpath(plugin_dir, home)
        entry_path = "~/" + rel.replace(os.sep, "/") if rel.split(os.sep)[0] != os.pardir and rel != os.curdir else plugin_dir.replace(os.sep, "/")
    except ValueError:
        entry_path = plugin_dir.replace(os.sep, "/")

    data, error = skills.read_skills_json(config_path)
    via_json = set()
    if error is None and data is not None:
        for folder in skills.skills_json_folders(config_path, config_dir):
            copy = identify(folder)
            if copy and copy["name"] == os.path.basename(folder):
                via_json.add(copy["skill"])
    via_personal = set()
    for folder in skills.FOLDERS["antigravity"]:
        for name, copies in inside(os.path.expanduser(folder)).items():
            if copies:
                via_personal.add(name)

    unexposed = [name for name in plugin_skills if name not in via_json and name not in via_personal]
    plugin_real = os.path.normcase(os.path.realpath(plugin_dir))
    has_entry = False
    if isinstance(data, dict) and isinstance(data.get("entries"), list):
        for item in data["entries"]:
            if isinstance(item, dict):
                resolved = skills._resolve_config_path(item.get("path"), config_dir)
                if resolved and os.path.normcase(os.path.realpath(resolved)) == plugin_real:
                    has_entry = True
                    break

    if not unexposed:
        state = "registered" if all(name in via_json for name in plugin_skills) else "in personal folder"
    elif error:
        state = "invalid skills.json"
    else:
        state = "plugin only"
    result = {"state": state, "skillsJson": config_path, "pluginSkillsFolder": plugin_dir, "entryPath": entry_path,
              "skills": plugin_skills, "unexposed": unexposed}
    if error:
        result["error"] = error
    if state == "plugin only" and has_entry:
        result["filteredEntry"] = True
    return result

"""What these three skills are called here. A copy can have a prefix, such as erik-prep-pr.

The name in a copy's SKILL.md is the only place that says so. Commands and settings use the names without a prefix.
"""
import os
import re

from . import skills
from .util import Problem

NAMES = ("prep-pr", "document-pr", "merge-pr")
PROPOSED_PREFIX = "ship-request"
_NAME = re.compile(rf"(?<![\w-])((?:[a-z0-9]+-)*)({'|'.join(NAMES)})(?![\w-])")
_HEAD = re.compile(r"\A---\r?\n.*?\r?\n---\r?\n\s*# [^\n]*\s+[^\n]*", re.S)  # front matter, title and first paragraph of SKILL.md
_LONGEST = 64 - max(map(len, NAMES)) - 1  # harnesses allow 64 characters for the whole name


def own_folder():
    """The folder of the skill that contains this program."""
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def check_prefix(text):
    prefix = text[:-1] if text.endswith("-") else text
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", prefix) or len(prefix) > _LONGEST:
        raise Problem(f"{text!r} cannot be a prefix. Use lowercase letters a-z, digits and single hyphens, at most {_LONGEST} characters.")
    return prefix


def with_prefix(name, prefix):
    return f"{prefix}-{name}" if prefix else name


def rename(text, prefix):
    """Give the three skills this prefix wherever a text names them, instead of the one they have there."""
    return _NAME.sub(lambda match: with_prefix(match.group(2), prefix), text)


def rename_head(text, prefix):
    """The same for SKILL.md, whose instructions after the first paragraph keep the names that the program knows."""
    return _HEAD.sub(lambda match: rename(match.group(0), prefix), text, count=1)


def identify(folder):
    """Which of the three skills a folder contains, whatever it is called, or None."""
    if not os.path.isfile(os.path.join(folder, "scripts", "prw.py")):
        return None
    try:
        with open(os.path.join(folder, "SKILL.md"), encoding="utf-8", errors="replace") as file:
            match = _NAME.fullmatch(skills.front_matter(file.read()).get("name", ""))
    except OSError:
        return None
    return {"skill": match.group(2), "name": match.group(0), "prefix": match.group(1)[:-1], "path": folder} if match else None


def inside(folder):
    """The copies of each of the three skills in a folder of skills. A folder with another name than its skill, such as a backup, is none."""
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


def suggested_prefix():
    """For a user who wants a prefix but names none: the one this skill already has, else the default."""
    return own_prefix() or PROPOSED_PREFIX


def beside():
    """This copy and those next to it, for each skill the one with the same prefix first."""
    own, copies = identify(own_folder()), inside(os.path.dirname(own_folder()))
    if own and own["path"] not in [copy["path"] for copy in copies[own["skill"]]]:
        copies[own["skill"]].append(own)
    return {name: sorted(found, key=lambda copy: (copy["path"] != own_folder(), copy["prefix"] != own_prefix())) for name, found in copies.items()}


def _plugin(folder):
    """The name of the plugin that contains a folder, which is part of the names of its skills, or None."""
    for harness in ("claude", "codex"):
        try:
            parts = os.path.relpath(folder, os.path.expanduser(skills.PLUGINS[harness])).split(os.sep)
        except ValueError:  # on another drive of Windows
            continue
        if parts[0] != os.pardir and len(parts) > 2:
            return parts[1]
    return None


def names(harness=None, root=None):
    """The name of each skill here, or None. Looks next to this skill, then where the harness finds its skills."""
    own = _plugin(own_folder())
    result = {name: (f"{own}:" if own else "") + copies[0]["name"] if copies else None for name, copies in beside().items()}
    if harness and None in result.values():
        found = {name: [] for name in NAMES}
        for path, place, plugin in skills._candidates(harness, root):
            copy = identify(path)
            if copy:
                full = f"{plugin}:{copy['name']}" if plugin and harness != "antigravity" else copy["name"]
                # The repository last, because a PR can change it. Of several plugin versions, the newest.
                order = ("repository", "plugin", "personal").index(place)
                found[copy["skill"]].append((order, skills._version_key(path) if plugin else [], full))
        for name, copies in found.items():
            if result[name] is None and copies:
                result[name] = max(copies)[2]
    return result

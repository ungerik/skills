"""Find the reviewer skills under their real names, and check that they are the expected ones."""
import json
import os
import re

from .util import belongs_to, git_out, repo_root, Problem

# "grok" is Grok Build, which was called Cursor until November 2026.
HARNESSES = ("claude", "codex", "antigravity", "grok")

FOLDERS = {
    "claude": ["~/.claude/skills"],
    "codex": ["~/.agents/skills", "~/.codex/skills"],
    "antigravity": ["~/.gemini/config/skills", "~/.gemini/antigravity-cli/skills"],
    # Grok also reads the skills of Claude Code and Cursor. Its app reads ~/.codex/skills too, but its terminal program does not.
    "grok": ["~/.grok/skills", "~/.agents/skills", "~/.claude/skills", "~/.cursor/skills"],
}
PROJECT_FOLDERS = {
    "claude": [".claude/skills"],
    "codex": [".agents/skills"],
    "antigravity": [".agents/skills"],
    "grok": [".grok/skills", ".agents/skills", ".claude/skills", ".cursor/skills"],
}
GUIDE = "https://github.com/ungerik/skills/blob/main/docs/review-skills.md"
PLUGINS = {
    "claude": ["~/.claude/plugins/cache"],
    "codex": ["~/.codex/plugins/cache"],
    "antigravity": ["~/.gemini/config/plugins"],
    # The first folder is for `grok plugin install`, the second for plugins that the user puts there, and the third belongs to the app,
    # which was Cursor. In the terminal, Grok also loads the plugins of Claude Code.
    "grok": ["~/.grok/installed-plugins", "~/.grok/plugins", "~/.cursor/plugins/cache", "~/.claude/plugins/cache"],
}

KNOWN = {
    "gstackReview": {
        "title": "gstack's review",
        "names": ("review", "gstack-review"),
        "content": (r"Pre-Landing (PR )?Review", r"(?i)gstack"),
        "remote": r"github\.com[:/]garrytan/gstack(\.git)?/?$",
        "plugin": r"/gstack/",
    },
    "mattpocockReview": {
        "title": "Matt Pocock's code-review",
        "names": ("code-review", "mattpocock-code-review"),
        "content": (r"\*\*Standards\*\*", r"\*\*Spec\*\*", r"(?i)two-axis|two axes"),
        "remote": r"github\.com[:/]mattpocock/skills(\.git)?/?$",
        "plugin": r"/plugins/cache/[^/]+/mattpocock-skills/",
    },
}


def front_matter(text):
    match = re.match(r"---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
    fields = {}
    if match:
        for line in match.group(1).splitlines():
            found = re.match(r"(name|description|version):\s*(.*)", line)
            if found:
                fields[found.group(1)] = found.group(2).strip().strip("\"'")
    return fields


def _candidates(harness, root):
    home = os.path.expanduser("~")
    for folder in FOLDERS[harness]:
        yield from _skill_folders(folder.replace("~", home, 1), "personal", None)
    if root:
        for folder in PROJECT_FOLDERS[harness]:
            yield from _skill_folders(os.path.join(root, folder), "repository", None)
    for place in PLUGINS[harness]:
        cache = place.replace("~", home, 1)
        for folder, folders, files in os.walk(cache):
            folders[:] = sorted(name for name in folders if name not in ("node_modules", ".git"))
            if "SKILL.md" in files:
                parts = os.path.relpath(folder, cache).split(os.sep)
                yield folder, "plugin", plugin_name(place, parts)
                folders[:] = []


def plugin_name(place, parts):
    """The name of the plugin with a skill, from one of the PLUGINS folders and the parts of the path below it."""
    if place.startswith("~/.grok/"):
        return _grok_plugin(os.path.expanduser(place), parts[0])
    return parts[1] if len(parts) > 2 else parts[0]


def _grok_plugin(cache, folder):
    """Grok names the folder of a plugin after its repository and a hash, such as skills-55833acd. Only the manifest has the plugin's name."""
    for manifest in ("plugin.json", ".grok-plugin/plugin.json", ".claude-plugin/plugin.json"):
        try:
            with open(os.path.join(cache, folder, manifest), encoding="utf-8") as file:
                name = json.load(file).get("name")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(name, str) and name:
            return name
    return re.sub(r"-[0-9a-f]{8}$", "", folder)


def _skill_folders(folder, place, plugin):
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return
    for name in names:
        path = os.path.join(folder, name)
        if os.path.isfile(os.path.join(path, "SKILL.md")):
            yield path, place, plugin


def _origin(path, real, rules, root):
    """Where the files really come from, or None if that is not a known source."""
    if root and belongs_to(root, real):
        return None  # the PR could have changed it
    # Grok's plugin folders do not name the marketplace, so a path there says nothing about where the files come from.
    # The folder itself, or one inside it, can be a link.
    grok = "/.grok/" in path + real or real.startswith(os.path.realpath(os.path.expanduser("~/.grok")) + os.sep)
    if re.search(rules["plugin"], real + "/") and "/plugins/" in real and not grok:
        return "plugin"
    remote = git_out("-C", real, "remote", "get-url", "origin")
    if remote and re.search(rules["remote"], remote):
        return "checkout of " + remote
    return None


def _version_key(path):
    """The version in the path of a plugin. Other digits, such as those of a hash, do not count."""
    versions = re.findall(r"/v?(\d+(?:\.\d+)+)(?=[-+/])", path.replace(os.sep, "/") + "/")
    return [int(part) for part in versions[-1].split(".")] if versions else []


def _loaded_rank(item, loaded):
    """2 if the harness lists the full name, 1 if only the folder, which another skill can also be called, and 0 if neither."""
    loaded = loaded or ()
    return 2 if item["name"] in loaded else 1 if item["folder"] in loaded else 0


def find(harness, root=None, chosen=None, loaded=None):
    """For each known reviewer: the skill to use, or why there is none.

    `chosen` maps a reviewer to an exact name from the settings. `loaded` is the harness's own list.
    """
    if harness not in HARNESSES:
        raise Problem(f"Unknown harness {harness}. Use {', '.join(HARNESSES)}.")
    chosen = chosen or {}
    found = {}
    for reviewer, rules in KNOWN.items():
        accepted, rejected = [], []
        wanted = chosen.get(reviewer, "auto")
        for path, place, plugin in _candidates(harness, root):
            try:
                with open(os.path.join(path, "SKILL.md"), encoding="utf-8", errors="replace") as file:
                    text = file.read()
            except OSError:
                continue
            real = os.path.realpath(os.path.join(path, "SKILL.md"))
            name = front_matter(text).get("name", os.path.basename(path))
            called = f"{plugin}:{name}" if plugin else name
            if wanted != "auto":
                if wanted not in (called, name, os.path.basename(path)):
                    continue
            elif name not in rules["names"] and os.path.basename(path) not in rules["names"]:
                continue
            item = {"name": called, "folder": os.path.basename(path), "path": path, "realPath": os.path.dirname(real), "place": place}
            if place == "repository" or (root and belongs_to(root, real)):
                rejected.append({**item, "why": "It belongs to the repository being reviewed, which the PR could have changed."})
            elif not all(re.search(pattern, text) for pattern in rules["content"]):
                rejected.append({**item, "why": f"Found another skill with this name: the content is not {rules['title']}."})
            else:
                origin = _origin(path, os.path.dirname(real), rules, root)
                if origin or wanted != "auto":
                    accepted.append({**item, "origin": origin or "confirmed by the settings"})
                else:
                    rejected.append({**item, "why": f"The content fits {rules['title']}, but its origin is unknown. Confirm it once in the settings."})
        # Prefer what is loaded, then the plugin, and of several plugin versions the newest.
        accepted.sort(key=lambda item: (_loaded_rank(item, loaded), item["place"] == "plugin", _version_key(item["path"]) if item["place"] == "plugin" else []), reverse=True)
        best = accepted[0] if accepted else None
        state = "missing"
        if best:
            state = "ready" if loaded is None or _loaded_rank(best, loaded) else "installed, not loaded"
        found[reviewer] = {"title": rules["title"], "state": state, "skill": best,
                           "alternatives": [item["path"] for item in accepted[1:]], "rejected": rejected}
        if state == "installed, not loaded":
            found[reviewer]["fix"] = "Start a new session, so that the harness loads the skill."
            if harness == "grok" and "/.claude/plugins/" in best["path"].replace(os.sep, "/"):
                found[reviewer]["fix"] += " The Grok Build app does not load plugins of Claude Code. For the app, install it as in the guide: " + GUIDE
        elif state == "missing":
            found[reviewer]["fix"] = "Run the skill with --install."
    return found


def replaces_official_review(root=None):
    """A personal or project skill named code-review hides Claude Code's own review."""
    folders = [os.path.expanduser("~/.claude/skills/code-review")]
    if root:
        folders.append(os.path.join(root, ".claude/skills/code-review"))
    return [folder for folder in folders if os.path.isfile(os.path.join(folder, "SKILL.md"))]


def current_root():
    try:
        return repo_root()
    except Problem:
        return None


def checklists(skill, names, root):
    """Look only in the verified review skill and its own gstack checkout."""
    if not skill:
        return dict.fromkeys(names)
    folder = skill["realPath"]
    locations = [folder]
    if skill["origin"].startswith("checkout of "):
        checkout = git_out("-C", folder, "rev-parse", "--show-toplevel")
        if checkout:
            locations.append(os.path.join(os.path.realpath(checkout), "review"))
    return {name: _find_checklist(locations, name, root) for name in names}


def _find_checklist(locations, name, root):
    files = [os.path.join("specialists", name + ".md")]
    if name == "design":
        files.append("design-checklist.md")
    for location in locations:
        for filename in files:
            path = os.path.join(location, filename)
            real = os.path.realpath(path)
            if real != path or (root and belongs_to(root, real)) or not os.path.isfile(real):
                continue
            try:
                with open(real, encoding="utf-8") as file:
                    text = re.sub(r"<!--.*?-->", "", file.read(), flags=re.S).strip()
            except (OSError, UnicodeError):
                continue
            heading, _, body = text.partition("\n")
            topic = "state machine" if name == "state-machines" else name.replace("-", " ")
            if heading.startswith("# ") and topic in heading.lower().replace("-", " ") and body.strip():
                return real
    return None

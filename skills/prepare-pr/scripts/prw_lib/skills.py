"""Find the reviewer skills under their real names, and check that they are the expected ones."""
import os
import re

from .util import git_out, repo_root, Problem

HARNESSES = ("claude", "codex", "antigravity")

FOLDERS = {
    "claude": ["~/.claude/skills"],
    "codex": ["~/.agents/skills", "~/.codex/skills"],
    "antigravity": ["~/.gemini/config/skills", "~/.gemini/antigravity-cli/skills"],
}
PROJECT_FOLDERS = {
    "claude": [".claude/skills"],
    "codex": [".agents/skills"],
    "antigravity": [".agents/skills"],
}
PLUGINS = {"claude": "~/.claude/plugins/cache", "codex": "~/.codex/plugins/cache", "antigravity": "~/.gemini/config/plugins"}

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
    cache = PLUGINS[harness].replace("~", home, 1)
    for folder, folders, files in os.walk(cache):
        folders[:] = sorted(name for name in folders if name not in ("node_modules", ".git"))
        if "SKILL.md" in files:
            parts = os.path.relpath(folder, cache).split(os.sep)
            yield folder, "plugin", parts[1] if len(parts) > 2 else parts[0]
            folders[:] = []


def _skill_folders(folder, place, plugin):
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return
    for name in names:
        path = os.path.join(folder, name)
        if os.path.isfile(os.path.join(path, "SKILL.md")):
            yield path, place, plugin


def _origin(real, rules, root):
    """Where the files really come from, or None if that is not a known source."""
    if root and (real + os.sep).startswith(os.path.realpath(root) + os.sep):
        return None  # the PR could have changed it
    if re.search(rules["plugin"], real + "/") and "/plugins/" in real:
        return "plugin"
    remote = git_out("-C", real, "remote", "get-url", "origin")
    if remote and re.search(rules["remote"], remote):
        return "checkout of " + remote
    return None


def _version_key(path):
    return [int(part) for part in re.findall(r"\d+", path)]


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
            if place == "repository" or (root and real.startswith(os.path.realpath(root) + os.sep)):
                rejected.append({**item, "why": "It belongs to the repository being reviewed, which the PR could have changed."})
            elif not all(re.search(pattern, text) for pattern in rules["content"]):
                rejected.append({**item, "why": f"Found another skill with this name: the content is not {rules['title']}."})
            else:
                origin = _origin(os.path.dirname(real), rules, root)
                if origin or wanted != "auto":
                    accepted.append({**item, "origin": origin or "confirmed by the settings"})
                else:
                    rejected.append({**item, "why": f"The content fits {rules['title']}, but its origin is unknown. Confirm it once in the settings."})
        # Prefer the plugin, and of several plugin versions the newest.
        accepted.sort(key=lambda item: (item["place"] == "plugin", _version_key(item["path"]) if item["place"] == "plugin" else []), reverse=True)
        best = accepted[0] if accepted else None
        state = "missing"
        if best:
            state = "ready" if loaded is None else (
                "ready" if any(name in loaded for name in (best["name"], best["folder"])) else "installed, not loaded")
        found[reviewer] = {"title": rules["title"], "state": state, "skill": best,
                           "alternatives": [item["path"] for item in accepted[1:]], "rejected": rejected}
        if state == "installed, not loaded":
            found[reviewer]["fix"] = "Start a new session, so that the harness loads the skill."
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
            if real != path or (root and real.startswith(os.path.realpath(root) + os.sep)) or not os.path.isfile(real):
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

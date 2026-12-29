"""Find the reviewer skills under their real names, and check that they are the expected ones."""
import json
import os
import re
import stat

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
ANTIGRAVITY_SKILLS_JSON = "~/.gemini/config/skills.json"
ANTIGRAVITY_PROJECT_SKILLS_JSON = ".agents/skills.json"
ANTIGRAVITY_CONFIG_JSON = "~/.gemini/config/config.json"
_MAX_SKILLS_JSON_BYTES = 1 << 20
_MAX_SKILLS_JSON_FILES = 64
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


def _real(path):
    return os.path.normcase(os.path.realpath(path))


def _antigravity_disabled_plugins():
    """Plugin directory names explicitly disabled in ~/.gemini/config/config.json."""
    try:
        with open(os.path.expanduser(ANTIGRAVITY_CONFIG_JSON), encoding="utf-8") as file:
            plugins = json.load(file).get("plugins")
    except (OSError, ValueError, AttributeError):
        return set()
    if not isinstance(plugins, dict):
        return set()
    return {name for name, item in plugins.items() if isinstance(item, dict) and item.get("enabled") is False}


def _usable_path(raw):
    """Whether the system can look up this value of a JSON file at all. A NUL or a lone surrogate raises ValueError, not OSError."""
    if not isinstance(raw, str) or not raw or "\x00" in raw:
        return False
    try:
        os.fsencode(raw)
    except UnicodeError:
        return False
    return True


def _resolve_config_path(raw, base):
    if not _usable_path(raw):
        return None
    if raw == "~" or raw.startswith("~/") or (os.sep != "/" and raw.startswith("~" + os.sep)):
        return os.path.normpath(os.path.expanduser(raw))
    if os.path.isabs(raw):
        return os.path.normpath(raw)
    return os.path.normpath(os.path.join(base, raw)) if base else None


def read_skills_json(config_path):
    """Read an Antigravity skills.json file. Returns (data, error); missing file is (None, None)."""
    if "\x00" in config_path:
        return None, "contains an invalid path character."
    if not os.path.lexists(config_path):
        return None, None
    try:
        if not stat.S_ISREG(os.stat(config_path).st_mode):
            return None, "is not a regular file."
        with open(config_path, "rb") as file:
            raw = file.read(_MAX_SKILLS_JSON_BYTES + 1)
    except OSError as error:
        return None, f"cannot be read ({error.strerror or error})."
    if len(raw) > _MAX_SKILLS_JSON_BYTES:
        return None, "is too large."
    try:
        data = json.loads(raw.decode("utf-8"))
    except UnicodeDecodeError as error:
        return None, f"is not valid UTF-8 ({error})."
    except (ValueError, RecursionError) as error:
        return None, f"is not valid JSON ({error})."
    if not isinstance(data, dict):
        return None, "must contain a JSON object."
    if "entries" in data and not isinstance(data["entries"], list):
        return None, "'entries' must be a JSON array."
    return data, None


def _matches_filter(folder, patterns):
    """Literal directory name or raw path suffix containing `/` (per Antigravity's skills.json spec)."""
    slash = folder.replace(os.sep, "/")
    base = os.path.basename(folder)
    for pattern in patterns:
        if not isinstance(pattern, str) or not pattern:
            continue
        if "/" in pattern:
            if slash.endswith(pattern):
                return True
        elif base == pattern:
            return True
    return False


def _entry_skill_folders(entry_dir, entry, within=None):
    include_only = entry.get("include_only")
    exclude = entry.get("exclude")
    if isinstance(include_only, list):
        candidates = []
        for item in include_only:
            if (not _usable_path(item) or item.startswith(("/", "\\"))
                    or os.path.isabs(item) or bool(os.path.splitdrive(item)[0]) or ".." in item.replace("\\", "/").split("/")):
                continue
            path = os.path.normpath(os.path.join(entry_dir, item))
            if within and not belongs_to(within, path):
                continue
            if os.path.isfile(os.path.join(path, "SKILL.md")):
                candidates.append(path)
    else:
        candidates = [path for path, _, _ in _skill_folders(entry_dir, None, None) if not within or belongs_to(within, path)]
    if isinstance(exclude, list):
        candidates = [path for path in candidates if not _matches_filter(path, exclude)]
    return candidates


def skills_json_folders(config_path, base=None, within=None):
    """Skill folders declared in an Antigravity skills.json file (entries and inherits)."""
    if base is None:
        base = os.path.dirname(config_path)
    cache, budget = {}, [_MAX_SKILLS_JSON_FILES]

    def walk(path, cur_base, active):
        """The folders, and the files above this one where a cycle ended the search, so that the folders are not all of them."""
        if "\x00" in path or (within and not belongs_to(within, path)):
            return [], set()
        real = _real(path)
        if real in active:
            return [], {real}
        key = (real, _real(cur_base) if cur_base else None)
        if key in cache:
            return list(cache[key]), set()
        if budget[0] <= 0:
            return [], set()
        budget[0] -= 1
        data, error = read_skills_json(path)
        if error or data is None:
            cache[key] = ()
            return [], set()
        next_active, cut = active | {real}, set()
        found = {}  # an ordered set, because files that inherit the same file repeatedly would double a list at each level
        if isinstance(data.get("inherits"), list):
            for item in data["inherits"]:
                if not isinstance(item, dict):
                    continue
                child = _resolve_config_path(item.get("path"), cur_base)
                if not child:
                    continue
                inherited, child_cut = walk(child, os.path.dirname(child), next_active)
                cut |= child_cut
                include_only = item.get("include_only")
                if isinstance(include_only, list):
                    inherited = [folder for folder in inherited if _matches_filter(folder, include_only)]
                exclude = item.get("exclude")
                if isinstance(exclude, list):
                    inherited = [folder for folder in inherited if not _matches_filter(folder, exclude)]
                found.update(dict.fromkeys(inherited))
        if isinstance(data.get("entries"), list):
            for entry in data["entries"]:
                if not isinstance(entry, dict):
                    continue
                entry_dir = _resolve_config_path(entry.get("path"), cur_base)
                if entry_dir and (not within or belongs_to(within, entry_dir)):
                    found.update(dict.fromkeys(_entry_skill_folders(entry_dir, entry, within)))
        cut.discard(real)
        if not cut:  # otherwise another way to this file can find more
            cache[key] = tuple(found)
        return list(found), cut

    return walk(config_path, base, frozenset())[0]


def antigravity_plugin_skill_folders(include_disabled=False):
    """Yield (folder, place, parts, disabled) for skills under Antigravity's plugins folder."""
    disabled = _antigravity_disabled_plugins()
    for place in PLUGINS["antigravity"]:
        cache = os.path.normpath(os.path.expanduser(place))
        for folder, folders, files in os.walk(cache):
            if folder == cache and disabled and not include_disabled:
                folders[:] = sorted(name for name in folders if name not in ("node_modules", ".git") and name not in disabled)
            else:
                folders[:] = sorted(name for name in folders if name not in ("node_modules", ".git"))
            if "SKILL.md" in files:
                parts = os.path.relpath(folder, cache).split(os.sep)
                yield folder, place, parts, parts[0] in disabled
                folders[:] = []


def _candidates(harness, root):
    home = os.path.expanduser("~")
    seen_personal = set()
    for folder in FOLDERS[harness]:
        for path, place, plugin in _skill_folders(folder.replace("~", home, 1), "personal", None):
            seen_personal.add(_real(path))
            yield path, place, plugin
    if harness == "antigravity":
        config = os.path.expanduser(ANTIGRAVITY_SKILLS_JSON)
        for path in skills_json_folders(config, os.path.dirname(config)):
            real = _real(path)
            if real not in seen_personal:
                seen_personal.add(real)
                yield path, "personal", None
    if root:
        seen_repo = set()
        for folder in PROJECT_FOLDERS[harness]:
            for path, place, plugin in _skill_folders(os.path.join(root, folder), "repository", None):
                seen_repo.add(_real(path))
                yield path, place, plugin
        if harness == "antigravity":
            project_config = os.path.join(root, ANTIGRAVITY_PROJECT_SKILLS_JSON)
            for path in skills_json_folders(project_config, root, within=root):
                real = _real(path)
                if real not in seen_repo:
                    seen_repo.add(real)
                    yield path, "repository", None
    if harness == "antigravity":
        for folder, place, parts, _ in antigravity_plugin_skill_folders(include_disabled=False):
            yield folder, "plugin", plugin_name(place, parts)
        return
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
    if place == "~/.gemini/config/plugins":
        return parts[0]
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
        unique, seen_real = [], set()
        for item in accepted:
            real = _real(item["realPath"])
            if real not in seen_real:
                seen_real.add(real)
                unique.append(item)
        unique_rejected, seen_rejected = [], set()
        for item in rejected:
            real = _real(item["realPath"])
            if real not in seen_rejected:
                seen_rejected.add(real)
                unique_rejected.append(item)
        best = unique[0] if unique else None
        state = "missing"
        if best:
            state = "ready" if loaded is None or _loaded_rank(best, loaded) else "installed, not loaded"
        found[reviewer] = {"title": rules["title"], "state": state, "skill": best,
                           "alternatives": [item["path"] for item in unique[1:]], "rejected": unique_rejected}
        if state == "installed, not loaded":
            found[reviewer]["fix"] = "Start a new session, so that the harness loads the skill."
            if harness == "grok" and "/.claude/plugins/" in best["path"].replace(os.sep, "/"):
                found[reviewer]["fix"] += " The Grok Build app does not load plugins of Claude Code. For the app, install it as in the guide: " + GUIDE
            elif harness == "antigravity" and best["place"] == "plugin":
                json_reals = {_real(folder) for folder in skills_json_folders(os.path.expanduser(ANTIGRAVITY_SKILLS_JSON))}
                if _real(best["realPath"]) not in json_reals:
                    found[reviewer]["fix"] += " Antigravity ACP clients (such as T3 Code) do not load plugins from ~/.gemini/config/plugins/; register the skill folder in ~/.gemini/config/skills.json or install it as in the guide: " + GUIDE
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

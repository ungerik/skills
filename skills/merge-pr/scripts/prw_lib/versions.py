"""Version numbers: where they are stored, which one comes next, and which are taken."""
import json
import os
import re

from .util import Problem, git, git_out, inside, markdown_headings, read_text, show_file

PATTERN = r"v?\d+\.\d+\.\d+(?:\.\d+)?(?:-[0-9A-Za-z]+(?:[.-][0-9A-Za-z]+)*)?"
STEPS = ("major", "minor", "patch", "micro")
CHANGES = ("breaking", "feature", "fix", "internal")
MANIFESTS = ("package.json", "package-lock.json", "pyproject.toml", "Cargo.toml", "build.zig.zon", "plugin.json",
             "marketplace.json", "composer.json", "manifest.json", "galaxy.yml", "Chart.yaml", "pubspec.yaml")


def _text_and_number(part):
    text, number = re.fullmatch(r"(.*?)(\d*)", part).groups()
    return text, int(number) if number else -1


class Version:
    def __init__(self, text):
        text = text.strip()
        match = re.fullmatch(r"(v?)(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?(?:-([0-9A-Za-z.-]+))?", text)
        if not match:
            raise Problem(f"Unknown version format: {text!r}. Expected 1.2.3, v1.2.3 or 1.2.3.4, optionally with a suffix such as -beta.5.")
        self.text, self.prefix = text, match.group(1)
        self.numbers = [int(part) for part in match.groups()[1:5] if part is not None]
        self.pre = match.group(6)

    @property
    def key(self):
        # A pre-release is lower than its release. Numeric parts are lower than text parts. Unlike in SemVer,
        # rc9 is lower than rc10, because `advance` counts like that.
        parts = tuple((0, int(part), "") if part.isdigit() else (1, *_text_and_number(part)) for part in self.pre.split(".")) if self.pre else ()
        return (*(self.numbers + [0])[:4], 0 if self.pre else 1, parts)

    @property
    def bare(self):
        return self.text[len(self.prefix):]

    def with_numbers(self, numbers, pre=None):
        return Version(self.prefix + ".".join(map(str, numbers)) + (f"-{pre}" if pre else ""))


def step_for(change, current):
    """The step that fits the type of change. Before 1.0, a breaking change raises the second number."""
    four, early = len(current.numbers) == 4, current.numbers[0] == 0
    return {"breaking": "minor" if early else "major", "feature": "minor", "fix": "patch",
            "internal": "micro" if four else "patch"}[change]


def step_between(old, new):
    """The step that leads from one number to a higher one."""
    pairs = zip((old.numbers + [0])[:4], (new.numbers + [0])[:4])
    return next((step for step, (before, after) in zip(STEPS, pairs) if before != after), None)


def in_style_of(version, text):
    """The number with or without `v`, as in the text it replaces."""
    match = re.fullmatch(PATTERN, text.strip())
    return ("v" if text.strip().startswith("v") else "") + Version(version).bare if match else version


def smallest_step(current):
    return "micro" if len(current.numbers) == 4 else "patch"


def advance(current, step):
    if current.pre:
        # A pre-release is followed by the next one, whatever the change.
        *front, last = re.split(r"(\d+)$", current.pre)[:2] if re.search(r"\d+$", current.pre) else (current.pre, "")
        if not last:
            raise Problem(f"{current.text} has no number at the end that could be raised. Give the exact version.")
        return current.with_numbers(current.numbers, front[0] + str(int(last) + 1))
    index = STEPS.index(step)
    if index >= len(current.numbers):
        raise Problem(f"{current.text} has no fourth number, so there is no step {step}.")
    numbers = [number if position < index else number + 1 if position == index else 0
               for position, number in enumerate(current.numbers)]
    return current.with_numbers(numbers)


# --- Files that contain a version ---

def _json_field(text, *path):
    """Locate a member of an already validated JSON object without reformatting it."""
    decoder = json.JSONDecoder()
    whitespace, separator = re.compile(r"\s*"), re.compile(r"\s*:\s*")
    pos = 0
    for name in path:
        pos = whitespace.match(text, pos).end()
        if text[pos] != "{":
            return None
        pos += 1
        while True:
            pos = whitespace.match(text, pos).end()
            if text[pos] == "}":
                return None
            key, pos = decoder.raw_decode(text, pos)
            pos = separator.match(text, pos).end()
            if key == name:
                break
            _, pos = decoder.raw_decode(text, pos)
            pos = whitespace.match(text, pos).end()
            if text[pos] != ",":
                return None
            pos += 1
    value, end = decoder.raw_decode(text, pos)
    return (pos + 1, end - 1) if isinstance(value, str) else None


def _field(path, text):
    """(start, end) of every place of the file's own version."""
    name = os.path.basename(path)
    if name.endswith(".json"):
        try:
            data = json.loads(text)
        except ValueError:
            return []
        if not isinstance(data, dict) or not isinstance(data.get("version"), str):
            return []
        own = [_json_field(text, "version")]
        if name == "package-lock.json":
            nested = _json_field(text, "packages", "", "version")
            if nested:
                own.append(nested)
        return own
    if name.endswith(".toml"):
        for section in re.finditer(r"^\[([^\]\n]+)\][^\n]*\n(.*?)(?=^\[|\Z)", text, re.M | re.S):
            if section.group(1).strip() in ("project", "package", "tool.poetry", "workspace.package"):
                match = re.search(r"^version\s*=\s*[\"']([^\"'\n]+)[\"']", section.group(2), re.M)
                if match:
                    return [(section.start(2) + match.start(1), section.start(2) + match.end(1))]
        return []
    if name.endswith((".yaml", ".yml")):  # indented versions belong to dependencies
        match = re.search(r"^version\s*:\s*[\"']?([^\"'\s,]+)", text, re.M)
        return [match.span(1)] if match else []
    match = re.search(r"^\s*\.?version\s*[:=]\s*[\"']?([^\"'\s,]+)", text, re.M)
    if match:
        return [match.span(1)]
    stripped = text.strip()
    if "\n" not in stripped and re.fullmatch(PATTERN, stripped):
        start = text.index(stripped)
        return [(start, start + len(stripped))]
    return []


def read_version(path, text):
    spots = _field(path, text) if text is not None else []
    return text[spots[0][0]:spots[0][1]] if spots else None


def replace_version(path, text, version):
    """The text with the new number. The file keeps its own style, with or without `v`."""
    spots = _field(path, text)
    if not spots:
        raise Problem(f"{path} contains no version that can be replaced.")
    keep_v = text[spots[0][0]:spots[0][1]].startswith("v")
    number = ("v" if keep_v else "") + Version(version).bare
    for start, end in sorted(spots, reverse=True):
        text = text[:start] + number + text[end:]
    return text


# --- Where versions come from ---

def source_file(source):
    if source == "VERSION":
        return "VERSION"
    return source.split(":", 1)[1] if source.startswith("manifest:") else None


def effective_source(root, ref, source):
    """`auto` is VERSION if it exists. Otherwise the user has to be asked once: None."""
    if source != "auto":
        return source
    text = show_file(root, ref, "VERSION") if ref else None
    if text is None and os.path.isfile(os.path.join(root, "VERSION")):
        text = "present"
    return "VERSION" if text is not None else None


def tag_versions(root, merged=None):
    """Root tags with a version, only those on the branch `merged` if given. Tags of submodules contain a slash and do not count."""
    names = git("tag", "--list", *(["--merged", merged] if merged else []), cwd=root).out.split()
    return [Version(name) for name in names if re.fullmatch(PATTERN, name)]


def heading_versions(text, max_level=3):
    found = [re.match(rf"\[?({PATTERN})(?![\w.])", title) for _, _, level, title in markdown_headings(text or "") if level <= max_level]
    return [Version(match.group(1)) for match in found if match]


def manifests(root, ref, current, setting="auto", source=None):
    """Further files that repeat the version."""
    if setting != "auto":
        return list(setting)
    found = []
    names = git("ls-tree", "-r", "--name-only", "-z", ref, cwd=root).out.split("\0") if ref else []
    for name in names:
        if os.path.basename(name) not in MANIFESTS or {"node_modules", "vendor", "testdata", "examples"} & set(name.split("/")):
            continue
        if name == source_file(source or ""):
            continue
        value = read_version(name, show_file(root, ref, name))
        if value and re.fullmatch(PATTERN, value) and Version(value).bare == Version(current).bare:
            found.append(name)
    return found


def survey(root, ref, source, changelog=None, titles=()):
    """The current version, and all numbers that are already in use."""
    path, current = source_file(source), None
    if path:
        text = show_file(root, ref, path) if ref else None
        if text is None and os.path.isfile(os.path.join(root, path)):
            text = read_text(os.path.join(root, path))
        found = text.strip() if text and path == "VERSION" else read_version(path, text)
        if not found:
            raise Problem(f"{path} contains no version on {ref}.")
        current = Version(found)
    tags = tag_versions(root)
    if source == "tag" and tags:
        # The latest one of this branch: a release branch goes on from its own number.
        current = max((ref and tag_versions(root, ref)) or tags, key=lambda item: item.key)
    headings = heading_versions(show_file(root, ref, changelog)) if changelog and changelog != "none" and ref else []
    titled = [Version(match.group(1)) for title in titles for match in [re.match(rf"\s*({PATTERN})\b", title)] if match]
    return {"current": current, "tags": tags, "headings": headings, "titles": titled}


def _tag_name(root, version, tags):
    """The version as a tag, in the style of the existing tags. Go needs the `v`."""
    prefix = max(tags, key=lambda item: item.key).prefix if tags else version.prefix or ("v" if os.path.isfile(os.path.join(root, "go.mod")) else "")
    return prefix + version.bare


def suggest(root, ref, source, changelog=None, titles=(), change=None, bump=None, version=None, smallest=False, tagged=True):
    """The next version, with everything that needs a question. `tagged` is false if releases get no tags."""
    found = survey(root, ref, source, changelog, titles)
    used = {"tags": found["tags"], "changelog": found["headings"], "titles of merged PRs": found["titles"]}
    everything = [item for group in used.values() for item in group]
    current, questions = found["current"], []
    if current is None and not everything:
        first = Version(version or "v0.1.0")
        return {"current": None, "next": first.text, "tag": _tag_name(root, first, []), "step": None, "confirm": True, "taken": False, "latest": True,
                "questions": [] if version else ["There is no version yet. Start with v0.1.0?"]}
    highest = max([item for item in [current, *everything] if item], key=lambda item: item.key)
    base = highest
    if current is not None:
        base = Version(current.prefix + highest.bare)
    # Release preparation inserts into the working copy. A PR can already have
    # entries there that are absent from the target and all published releases.
    branch_numbers = set()
    if changelog and changelog != "none":
        path = inside(root, changelog)
        if os.path.isfile(path):
            branch_numbers = {item.bare for item in heading_versions(read_text(path), max_level=6)}
    skipped = []
    if version:
        chosen = Version(version)
        if len(chosen.numbers) != len(base.numbers):
            raise Problem(f"{version} does not have the format of {base.text}.")
        chosen = Version(base.prefix + chosen.bare)
        own = current or base
        if chosen.key <= own.key:
            raise Problem(f"{version} is not higher than {own.text}, which already exists.")
        places = [name for name, group in used.items() if any(item.key == chosen.key for item in group)]
        if chosen.bare in branch_numbers and "changelog" not in places:
            places.append("PR changelog")
        if places:
            raise Problem(f"{version} is already used ({', '.join(places)}).")
        step = step_between(own, chosen)
        if chosen.key < highest.key:
            questions.append(f"{chosen.text} is lower than {highest.text}, which already exists. Is this a fix for an older release line? "
                             "Its GitHub release is then not marked as the latest.")
    else:
        if current is None or highest.key > current.key:
            places = [name for name, group in used.items() if any(item.key == highest.key for item in group)]
            older = f" For a fix of an older release line, give the exact number after {current.text} instead." if current else ""
            questions.append(f"The number {highest.text} is already used ({', '.join(places)}), but {source} says "
                             f"{current.text if current else 'nothing'}. The next number is counted from {base.text}. Is that right?{older}")
        else:
            for name in ("tags", "changelog") if tagged else ("changelog",):  # without new tags, the old ones always stay behind
                latest = max(used[name], key=lambda item: item.key, default=None)
                if latest and latest.key < current.key:
                    questions.append(f"{source} says {current.text}, but the latest number in {'the ' if name == 'changelog' else ''}{name} is "
                                     f"{latest.text}. The next number is counted from {current.text}. Is that right?")
        step = bump or (smallest_step(base) if smallest else step_for(change, base) if change else None)
        if step is None:
            raise Problem("Give the type of change, a step, or an exact version.")
        chosen = advance(base, step)
        while chosen.bare in branch_numbers:
            skipped.append(chosen.text)
            base = chosen
            chosen = advance(base, step)
    return {"current": current.text if current else None, "countedFrom": base.text if not version else None, "next": chosen.text, "skippedVersions": skipped,
            "tag": _tag_name(root, chosen, found["tags"]), "step": step, "preRelease": bool(chosen.pre), "latest": chosen.key > highest.key,
            # The next pre-release has the same three numbers, whatever the step.
            "confirm": (step == "major" and not base.pre and not version) or bool(questions), "questions": questions}


def is_shallow(root):
    return git_out("rev-parse", "--is-shallow-repository", cwd=root) == "true"

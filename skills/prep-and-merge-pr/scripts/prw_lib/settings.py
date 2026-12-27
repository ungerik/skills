"""Settings from defaults, home file, target branch and flags, with the source of each value."""
import copy
import json
import os
import re

from .util import (Problem, did_you_mean, git_out, hide_secrets, load_data, read_text, repo_root, show_file,
                   target_ref, write_atomic)

FILE = ".ship-request.json"
SAVED_ANSWERS = ("project.versionSource", "project.changelog")
# The only mergePr settings that merge-pr asks about. The others have a default that is safe to use silently.
# tag and release publish something, so only the repository file ends their question.
MERGE_QUESTIONS = ("tag", "release", "targetRace")


def schema():
    return load_data("ship-request.schema.json")


def _follow(node, root):
    while "$ref" in node:
        target = root
        for part in node["$ref"][2:].split("/"):
            target = target[part]
        node = target
    return node


_TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "null": lambda v: v is None,
}


def _describe(node, root):
    node = _follow(node, root)
    if "const" in node:
        return json.dumps(node["const"])
    if "enum" in node:
        return " or ".join(json.dumps(value) for value in node["enum"])
    if "anyOf" in node:
        return " or ".join(_describe(option, root) for option in node["anyOf"])
    kinds = node.get("type", "value")
    text = " or ".join(kinds) if isinstance(kinds, list) else kinds
    if node.get("description"):
        text += f" ({node['description']})"
    return text


def _join(path, key):
    return f"{path}.{key}" if path else key


def validate(value, node, root, path=""):
    """All errors as (path, message). Implements the parts of JSON Schema that the settings schema uses."""
    node = _follow(node, root)
    shown = json.dumps(hide_secrets(value), ensure_ascii=False)
    if "const" in node:
        return [] if value == node["const"] and type(value) is type(node["const"]) else [
            (path, f"must be {json.dumps(node['const'])}, not {shown}")]
    if "enum" in node:
        if value in node["enum"] and not isinstance(value, bool):
            return []
        hint = did_you_mean(value, node["enum"]) if isinstance(value, str) else ""
        return [(path, f"must be {_describe(node, root)}, not {shown}.{hint}")]
    if "anyOf" in node:
        attempts = [(option, validate(value, option, root, path)) for option in node["anyOf"]]
        if any(not errors for _, errors in attempts):
            return []
        # Report the errors of the variant with the matching type: they point at the real mistake.
        for option, errors in attempts:
            kind = _follow(option, root).get("type")
            if kind in ("object", "array") and _TYPES[kind](value):
                return errors
        return [(path, f"must be {_describe(node, root)}, not {shown}")]

    kinds = node.get("type")
    if kinds:
        kinds = kinds if isinstance(kinds, list) else [kinds]
        if not any(_TYPES[kind](value) for kind in kinds):
            return [(path, f"must be {_describe(node, root)}, not {shown}")]
    errors = []
    if isinstance(value, dict):
        properties = node.get("properties", {})
        for key in node.get("required", []):
            if key not in value:
                errors.append((path, f"needs the key {key!r}"))
        for key, item in value.items():
            if key in properties:
                errors += validate(item, properties[key], root, _join(path, key))
            elif node.get("additionalProperties") is False:
                errors.append((_join(path, key), "is not a known key." + did_you_mean(key, properties)))
    elif isinstance(value, list):
        if len(value) < node.get("minItems", 0):
            errors.append((path, "must not be empty"))
        for index, item in enumerate(value):
            if "items" in node:
                errors += validate(item, node["items"], root, f"{path}[{index}]")
    elif isinstance(value, str):
        if len(value) < node.get("minLength", 0):
            errors.append((path, "must not be empty"))
        if "pattern" in node and not re.search(node["pattern"], value):
            errors.append((path, f"must be {node.get('description', 'text matching ' + node['pattern'])} Not {shown}"))
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in node and value < node["minimum"]:
            errors.append((path, f"must be at least {node['minimum']}, not {shown}"))
        if "exclusiveMinimum" in node and value <= node["exclusiveMinimum"]:
            errors.append((path, f"must be more than {node['exclusiveMinimum']}, not {shown}"))
        if "maximum" in node and value > node["maximum"]:
            errors.append((path, f"must be at most {node['maximum']}, not {shown}"))
    return errors


def _no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"the key {key!r} appears twice")
        result[key] = value
    return result


def parse_file(text, name):
    """Parse and check one settings file. `name` is used in messages."""
    if text is None:
        return {}
    try:
        value = json.loads(text, object_pairs_hook=_no_duplicates)
    except ValueError as error:
        raise Problem(f"{name} is not valid JSON: {error}", file=name)
    rules = schema()
    errors = validate(value, rules, rules)
    if not errors and isinstance(value, dict):
        errors = _step_errors(value)
    if errors:
        lines = "; ".join(f"{path or 'the file'} {message}" for path, message in errors)
        raise Problem(f"{name}: {lines}", file=name, keys=[path for path, _ in errors])
    value.pop("$schema", None)
    return value


def _step_errors(value):
    checks = value.get("project", {}).get("checks")
    steps = checks.get("steps", []) if isinstance(checks, dict) else checks
    if not isinstance(steps, list):
        return []
    ids = [step["id"] for step in steps]
    return [("project.checks", f"uses the id {name!r} more than once")
            for name in sorted({name for name in ids if ids.count(name) > 1})]


def leaves(node=None, prefix="", root=None):
    """Every setting as (path, schema). An object without fixed keys of its own is one setting."""
    root = root or schema()
    for key, item in (node or root)["properties"].items():
        if key == "$schema":
            continue
        path = _join(prefix, key)
        if item.get("type") == "object" and "properties" in item:
            yield from leaves(item, path, root)
        else:
            yield path, item


def defaults():
    result = {}
    for path, item in leaves():
        put(result, path, copy.deepcopy(item["default"]))
    return result


_NOTHING = object()


def get(tree, path, default=None):
    for part in path.split("."):
        if not isinstance(tree, dict) or part not in tree:
            return default
        tree = tree[part]
    return tree


def put(tree, path, value):
    *parents, last = path.split(".")
    for part in parents:
        if not isinstance(tree.get(part), dict):
            tree[part] = {}
        tree = tree[part]
    tree[last] = value


def merge(base, extra):
    """Objects are merged key by key. Everything else, including lists, is replaced."""
    if not isinstance(base, dict) or not isinstance(extra, dict):
        return copy.deepcopy(extra)
    result = dict(base)
    for key, value in extra.items():
        result[key] = merge(result[key], value) if key in result else copy.deepcopy(value)
    return result


def _apply(values, sources, layer, name):
    merged = merge(values, layer)
    for path, _ in leaves():
        given = get(layer, path, _NOTHING)
        if given is _NOTHING:
            continue
        combined = isinstance(given, dict) and isinstance(get(values, path), dict)
        sources[path] = f"{sources[path]} + {name}" if combined else name
    return merged


def _override_tree(overrides):
    """Flags as one settings tree, checked like a file. Returns the tree and the flag of each path."""
    tree, names, rules = {}, {}, schema()
    known = {path for path, _ in leaves()}
    groups = {path.rsplit(".", count)[0] for path in known for count in range(1, path.count(".") + 1)}
    for item in overrides:
        path = item["path"]
        if path not in known and path not in groups and not path.startswith("project.checks."):
            raise Problem(f"{item['flag']}: {path} is not a known setting." + did_you_mean(path, known))
        if "raw" in item:
            try:
                value = json.loads(item["raw"])
            except ValueError:
                value = item["raw"]
        else:
            value = item["value"]
        single = {}
        put(single, path, value)
        errors = validate(single, rules, rules)
        if errors:
            raise Problem(f"{item['flag']}: " + "; ".join(f"{where} {message}" for where, message in errors))
        tree = merge(tree, single)
        for leaf in known:
            if leaf == path or leaf.startswith(path + ".") or path.startswith(leaf + "."):
                names[leaf] = f"flag {item['flag']}"
    if any(item["flag"] == "--no-fix" for item in overrides):
        put(tree, "reviews.autoFix", False)
        names["reviews.autoFix"] = "flag --no-fix"
    return tree, names


def home_path():
    return os.path.join(os.path.expanduser("~"), FILE)


def _home_layer():
    path = home_path()
    return parse_file(read_text(path), "~/" + FILE) if os.path.isfile(path) else {}


def _before_branch(root, target):
    """The settings file from which the branch started. What is still the same there only looks changed when the target moved on."""
    commit = git_out("merge-base", target, "HEAD", cwd=root) if target else None
    try:
        return parse_file(show_file(root, commit, FILE), FILE) if commit else {}
    except Problem:
        return {}


def load(root=None, target=None, overrides=(), own_pr=False):
    """The effective settings.

    The repository file is read from the target branch, so that a PR cannot give itself permissions.
    `own_pr` says that the PR is in the same repository and by the user. Only then are the saved
    answers about version and changelog taken from the branch.
    """
    values = defaults()
    sources = {path: "default" for path, _ in leaves()}
    values = _apply(values, sources, _home_layer(), "~/" + FILE)

    repository, branch, warning, accepted, proposals = {}, {}, None, {}, {}
    if root:
        name = f"{target}:{FILE}" if target else None
        repository = parse_file(show_file(root, target, FILE), name) if target else {}
        values = _apply(values, sources, repository, name)
        path = os.path.join(root, FILE)
        try:
            branch = parse_file(read_text(path), f"{FILE} in the branch") if os.path.isfile(path) else {}
        except Problem as problem:
            # The branch's file is not in effect, so its mistakes must not stop the run.
            branch, warning = None, f"{problem} It is not in effect, because settings come from the target branch."
        if branch is not None:
            start = _before_branch(root, target)
            for leaf, _ in leaves():
                ours, theirs = get(branch, leaf, _NOTHING), get(repository, leaf, _NOTHING)
                if ours is _NOTHING or ours == theirs or ours == get(start, leaf, _NOTHING):
                    continue
                if own_pr and leaf in SAVED_ANSWERS:
                    accepted[leaf] = ours
                    put(values, leaf, copy.deepcopy(ours))
                    sources[leaf] = f"{FILE} in the branch (saved answer)"
                else:
                    proposals[leaf] = ours
            if branch not in (repository, start):
                warning = (f"This branch changes {FILE}. The file of the target branch "
                           f"({target or 'which has none yet'}) was used for this run. "
                           "The branch's version takes effect after it is merged.")
                if accepted:
                    warning += " Only the saved answers for " + " and ".join(accepted) + " are used from the branch."

    tree, names = _override_tree(overrides)
    values = merge(values, tree)
    sources.update(names)
    return {
        "values": values, "sources": sources, "repository": repository, "target": target,
        "branchWarning": warning, "acceptedFromBranch": accepted, "proposalsFromBranch": hide_secrets(proposals),
        "coverageTargetInEffect": max(values["project"]["coverageMinimum"], values["project"]["coverageTarget"]),
        "fixesAllowed": values["reviews"]["autoFix"],
        "claudeCodeReviewFixes": values["reviews"]["autoFix"] and values["reviews"]["claudeCodeReview"]["fix"],
    }


def config_text(loaded, extra=(), merge_name="merge-pr"):
    rows = []
    for path, _ in leaves():
        source = loaded["sources"][path]
        if _merge_question_open(loaded, path):
            source += f" (missing in the repository: {merge_name} will ask)"
        value = json.dumps(hide_secrets(get(loaded["values"], path)), ensure_ascii=False)
        rows.append((path, value, source))
    first = max(len(row[0]) for row in rows) + 2
    second = min(max(len(row[1]) for row in rows), 24) + 2
    lines = [f"{path.ljust(first)}{value.ljust(second)}{'' if len(value) < second else '  '}{source}"
             for path, value, source in rows]
    if loaded["branchWarning"]:
        lines = ["WARNING: " + loaded["branchWarning"], ""] + lines
    return "\n".join([*lines, *extra]) + "\n"


def _merge_question_open(loaded, path):
    """Whether merge-pr asks about this setting because the repository file does not have it, and nothing else that counts decides it."""
    if path not in [f"mergePr.{key}" for key in MERGE_QUESTIONS] or get(loaded["repository"], path, _NOTHING) is not _NOTHING:
        return False
    # The home file or a flag can also decide what to do about another merge in the last seconds.
    return path != "mergePr.targetRace" or get(loaded["values"], path) == "ask"


def merge_questions(loaded, overrides=(), race=True, versioned=True):
    """The mergePr settings to ask about, see MERGE_QUESTIONS."""
    flags, _ = _override_tree(overrides)
    questions = []
    for key in MERGE_QUESTIONS:
        path = "mergePr." + key
        saved = get(loaded["repository"], path, _NOTHING)
        if key == "targetRace" and not race:
            continue
        if key in ("tag", "release") and not versioned:
            continue
        if saved is not _NOTHING:
            flag = get(flags, path, _NOTHING)
            if saved != "ask" or (flag is not _NOTHING and flag != "ask"):
                continue
            recommended, origin, reason = None, None, "The repository file says \"ask\"."
        elif not _merge_question_open(loaded, path):
            continue
        else:
            reason = "Missing in the repository file."
            recommended, origin = get(loaded["values"], path), loaded["sources"][path]
            proposal = loaded["proposalsFromBranch"].get(path, _NOTHING)
            if not origin.startswith("flag") and proposal is not _NOTHING:
                recommended, origin = proposal, f"{FILE} in the branch"
        node = next(item for leaf, item in leaves() if leaf == path)
        questions.append({
            "setting": path, "reason": reason, "recommended": recommended, "recommendedBy": origin,
            "choices": node.get("enum", [True, False]), "canBeSaved": saved is _NOTHING,
        })
    return questions


def save(path, assignments, name):
    """Write only the given settings. Everything else in the file stays as it is."""
    text = read_text(path) if os.path.isfile(path) else None
    parse_file(text, name)
    current = json.loads(text) if text is not None else {}
    before = copy.deepcopy(current)
    known = {leaf for leaf, _ in leaves()}
    for setting, value in assignments.items():
        if setting not in known:
            raise Problem(f"{setting} is not a known setting." + did_you_mean(setting, known))
        put(current, setting, value)
    if current == before and text is not None:
        return {"file": path, "changed": False, "saved": list(assignments)}
    indent = "  "
    if text:
        match = re.search(r"\n([ \t]+)\"", text)
        indent = match.group(1) if match else indent
    output = json.dumps(current, indent=indent, ensure_ascii=False) + "\n"
    parse_file(output, name)
    write_atomic(path, output)
    return {"file": path, "changed": True, "saved": list(assignments)}


def parse_assignments(items):
    result = {}
    for item in items:
        path, separator, raw = item.partition("=")
        if not separator:
            raise Problem(f"Expected <setting>=<value>, not {item!r}.")
        try:
            result[path] = json.loads(raw)
        except ValueError:
            result[path] = raw
    return result


def for_repository(base=None, overrides=(), own_pr=False, cwd=None):
    """Load settings for the current folder. Outside a repository, only home file and flags count."""
    try:
        root = repo_root(cwd)
    except Problem:
        root = None
    chosen = base or next((item.get("value") for item in reversed(list(overrides)) if item["path"] == "project.base"), None)
    target = target_ref(root, chosen) if root else None
    loaded = load(root, target, overrides, own_pr)
    configured = loaded["values"]["project"]["base"]
    if root and not chosen and configured != "auto":
        # The setting names another target branch, whose file then counts.
        other = target_ref(root, configured)
        if other != target:
            loaded = load(root, other, overrides, own_pr)
    loaded["root"] = root
    return loaded

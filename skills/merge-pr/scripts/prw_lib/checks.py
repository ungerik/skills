"""Detect, plan and run the project's checks, and decide which earlier results still count."""
import json
import os
import re

from . import golang, records
from .util import (Problem, command_has_secret, git, git_out, glob_regex, hide_secrets, matches_any, read_text, resolve,
                   run, show_file, split_command)

KINDS = ("generate", "format", "lint", "typecheck", "build", "test", "custom")
DEFAULTS = {"kind": "custom", "check": None, "success": "exit-zero", "inputs": "auto", "writes": [], "cwd": ".",
            "env": [], "external": [], "after": [], "quick": False, "timeoutMinutes": 15}
TARGETS = {  # names of Makefile targets and package.json scripts, by kind, best name first
    "generate": ["generate", "gen", "codegen"],
    "format": ["fmt", "format"],
    "lint": ["lint", "vet"],
    "typecheck": ["typecheck", "type-check", "tsc"],
    "build": ["build"],
    "test": ["test"],
}
# Programs that run tasks from a file of the repository, and the kind of that file.
RUNNERS = {"make": "make", "gmake": "make", "npm": "node", "pnpm": "node", "yarn": "node", "bun": "node"}
MAKE_FILES = re.compile(r"(^|/)(GNU|gnu)?[Mm]akefile[^/]*$|\.(mk|mak|make)$")
NODE_CONFIGURATION = re.compile(r"(^|/)(\.npmrc|\.yarnrc(\.yml)?|\.pnpmfile\.cjs|pnpm-workspace\.yaml|bunfig\.toml)$")
INSTRUCTIONS = ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "CONTRIBUTING.md")
# Programs that run a script, or another command, that is one of their arguments.
INTERPRETERS = re.compile(r"((ba|da|z|k|fi)?sh|python[\d.]*|node|deno|bun|npx|bunx|tsx|ts-node|ruby|perl|php|timeout|nice|xargs|source|\.)$")
# Words before the program itself, such as in `if ! CI=1 ./check.sh`.
BEFORE_PROGRAM = re.compile(r"(if|then|else|elif|do|while|until|!|exec|time|command|env|cross-env|sudo|nohup|[A-Za-z_]\w*=.*)$")
# These variables change how make runs every recipe.
ASSIGNMENT = re.compile(r"((?:(?:export|override)\s+)*)([\w.-]+)\s*[:+?!]{0,3}=(.*)")
# The name of a variable or target that only make itself can work out.
COMPUTED = re.compile(r"\$[({]\s*(\$|(eval|value|foreach)\b)")
MAKE_SETTINGS = {"SHELL", ".SHELLFLAGS", "MAKEFLAGS", "GNUMAKEFLAGS", "MAKEFILES", "PATH", "BASH_ENV", "ENV"}
GOFMT = {"id": "gofmt", "kind": "format", "run": ["gofmt", "-w", "."], "check": ["gofmt", "-l", "."],
         "success": "empty-output", "inputs": ["**/*.go"], "writes": ["**/*.go"], "quick": True}


def normalize(step, source):
    step = {**DEFAULTS, **step, "source": step.get("source", source)}
    step["run"] = split_command(step["run"])
    step["check"] = split_command(step["check"]) if step["check"] else None
    step["cwd"] = os.path.normpath(step["cwd"])
    if os.path.isabs(step["cwd"]) or step["cwd"].startswith(".."):
        raise Problem(f"The folder of the step {step['id']} is outside the repository.")
    return step


# --- Detection ---

def _make_recipes(text):
    """The rules by target, and all other lines that could change what any rule does."""
    recipes, rest, target = {}, [], None
    for line in text.splitlines():
        match = re.match(r"([A-Za-z0-9_-][\w.-]*)\s*::?(?!=)([^=]*)$", line)
        if match:
            target = match.group(1)
            # make joins several rules for the same target.
            recipe = recipes.setdefault(target, {"needs": [], "lines": []})
            needs, _, command = match.group(2).split("#")[0].partition(";")
            recipe["needs"] += needs.split()
            if command.strip():
                recipe["lines"].append(command.strip())
        elif line.startswith("\t") and target:
            recipes[target]["lines"].append(line.strip().lstrip("@-+"))
        elif line.strip() and not line.startswith("#"):
            target = None
            if not re.match(r"\.PHONY\s*:", line) and not (ASSIGNMENT.match(line) and not line.endswith("\\")):
                rest.append(line)
    return recipes, rest


def _simple(command):
    """The command as arguments, if it has no shell features that would change its meaning."""
    command = re.sub(r"\s#.*", "", command)
    if re.search(r"[|&;<>$`(){}*?~\\\n]", command):
        return None
    try:
        return split_command(command)
    except Problem:
        return None


def _closure(start, needs):
    """`start` and everything it needs, directly or not."""
    result, waiting = [], [start]
    while waiting:
        name = waiting.pop(0)
        if name not in result:
            result.append(name)
            waiting += needs(name)
    return result


def _programs(lines, folder="."):
    """Every command in these lines as (folder, words), as far as it can be read without a shell."""
    result = []
    for line in lines:
        here = folder
        line = re.sub(r"\$[({]MAKE[)}]", "make", line)
        for part in re.split(r"[;&|\n()`]+", line):
            words = part.replace('"', " ").replace("'", " ").split()
            while words and BEFORE_PROGRAM.match(words[0]):
                words.pop(0)
            if words[:1] == ["cd"]:
                here = os.path.normpath(os.path.join(here, words[1])) if len(words) > 1 else here
            elif words:
                result.append((here, words))
    return result


def _tasks(argv):
    """The tasks that a command such as `make test` or `npm run test` names, or None if it does more than that."""
    names = []
    for word in argv[1:]:
        if word == "--" and RUNNERS[os.path.basename(argv[0])] == "node":
            break
        if re.fullmatch(r"-[jksB]\d*|--(silent|no-print-directory|if-present)", word):
            continue
        if not re.fullmatch(r"[\w:.][\w:.-]*", word):
            return None
        if word != "run":
            names.append(word)
    return names


def _calls(kind, lines, known):
    """The tasks of the same file that these lines call."""
    return [name for folder, argv in _programs(lines) if folder == "." and RUNNERS.get(os.path.basename(argv[0])) == kind
            for name in _tasks(argv) or [] if name in known]


def _make_variables(text, lines):
    """The assignments of all variables that these lines use, directly or not, and of those that every recipe uses."""
    assigned, always = {}, set()
    for line in text.splitlines():
        match = ASSIGNMENT.match(line)
        if match:
            assigned.setdefault(match.group(2), []).append(line)
            if "export" in match.group(1) or match.group(2) in MAKE_SETTINGS:
                always.add(match.group(2))

    def used(content):
        content = "\n".join(content)
        if COMPUTED.search(content):
            return list(assigned)
        return [name for found in re.findall(r"\$(?:[({](?:call\s+)?([\w.-]+)|(\w))", content) for name in found if name in assigned]

    names = {name for start in [*used(lines), *always] for name in _closure(start, lambda name: used(assigned[name]))}
    return {name: assigned[name] for name in sorted(names)}


def _from_make(text, targets=TARGETS):
    (recipes, rest), found = _make_recipes(text), {}

    def needs(name):
        words = [*recipes[name]["needs"], *_calls("make", recipes[name]["lines"], recipes)]
        # A variable can stand for any target.
        return list(recipes) if any("$" in word for word in words) else [word for word in words if word in recipes]

    for kind, names in targets.items():
        for name in names:
            if name in recipes:
                recipe = recipes[name]
                resolved = _simple(recipe["lines"][0]) if len(recipe["lines"]) == 1 and not recipe["needs"] and not rest else None
                # A changed target that this one needs changes what runs, too.
                everything = {other: recipes[other] for other in _closure(name, needs)}
                lines = [line for other in everything.values() for line in [*other["lines"], *other["needs"]]]
                variables = _make_variables(text, lines)
                values = [ASSIGNMENT.match(line).group(3) for group in variables.values() for line in group]
                found[kind] = {"id": f"make-{name}", "kind": kind, "run": ["make", name], "resolved": resolved,
                               "programs": _programs([line for other in everything.values() for line in other["lines"]] + values),
                               "includes": [line for line in rest if re.match(r"\s*-?s?include\b", line)],
                               "definition": json.dumps([everything, variables, rest])}
                break
    return found


def _from_package(root, folder, text, targets=TARGETS):
    try:
        scripts = json.loads(text).get("scripts", {})
    except (ValueError, AttributeError):
        return {}
    manager = "npm"
    for lock, name in (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("bun.lock", "bun"), ("bun.lockb", "bun")):
        if os.path.exists(os.path.join(root, lock)):
            manager = name

    def needs(name):
        called = _calls("node", [scripts[name]], scripts)
        # Package managers run pre<name> and post<name> by themselves.
        return [other for other in ("pre" + name, "post" + name, *called) if isinstance(scripts.get(other), str)]

    found = {}
    for kind, names in targets.items():
        for name in names:
            if isinstance(scripts.get(name), str) and "no test specified" not in scripts[name]:
                everything = {other: scripts[other] for other in _closure(name, needs)}
                resolved = _simple(scripts[name]) if len(everything) == 1 else None
                found[kind] = {"id": f"{manager}-{name}", "kind": kind, "run": [manager, "run", name], "cwd": folder, "resolved": resolved,
                               "programs": _programs(everything.values(), folder), "definition": json.dumps(everything)}
                break
    return found


def _ci_commands(root):
    """Commands mentioned in CI workflows as (source, command, whether the workflow uses other folders).

    Only a hint, because a workflow is not read as YAML here.
    """
    folder, commands = os.path.join(root, ".github/workflows"), []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if not name.endswith((".yml", ".yaml")):
            continue
        with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as file:
            lines = file.read().splitlines()
        source, index = f".github/workflows/{name}", 0
        other_folder = any(re.match(r"\s*(?:-\s+)?working-directory:", line) for line in lines)
        while index < len(lines):
            match = re.match(r"(\s*(?:-\s+)?)run:\s*(.*)", lines[index])
            index += 1
            if not match:
                continue
            if match.group(2) not in ("|", ">", "|-", ">-", "|+", ""):
                commands.append((source, match.group(2).strip("\"'"), other_folder))
                continue
            while index < len(lines) and (not lines[index].strip() or len(lines[index]) - len(lines[index].lstrip()) > len(match.group(1))):
                if lines[index].strip() and not lines[index].strip().startswith("#"):
                    commands.append((source, lines[index].strip(), other_folder))
                index += 1
    return commands


def _ci_kind(command):
    for kind, pattern in (
            ("generate", r"^go generate\b"), ("format", r"^gofmt\b"),
            ("lint", r"^(go vet|golangci-lint run|staticcheck|npx eslint|ruff check)\b"),
            ("typecheck", r"^(npx tsc|tsc|mypy|pyright)\b"), ("build", r"^(go build|cargo build|zig build$)\b"),
            ("test", r"^(go test|cargo test|zig build test|pytest|python3? -m (pytest|unittest))\b")):
        if re.search(pattern, command):
            return kind
    return None


def detect(root):
    """(steps, hints). The first source that names a command for a purpose wins.

    User and repository instructions come first in the plan, but only the agent can read them. It passes
    their steps with --steps.
    """
    tracked = set(git("ls-files", "--cached", "--others", "--exclude-standard", cwd=root).out.splitlines())
    found, hints = {}, []

    def take(candidates, source):
        for kind, step in candidates.items():
            found.setdefault(kind, {**step, "source": source})

    def text_of(name):
        with open(os.path.join(root, name), encoding="utf-8", errors="replace") as file:
            return file.read()

    for name in ("GNUmakefile", "makefile", "Makefile"):
        if name in tracked and os.path.isfile(os.path.join(root, name)):
            take(_from_make(text_of(name)), name)
            break
    if "package.json" in tracked and os.path.isfile(os.path.join(root, "package.json")):
        take(_from_package(root, ".", text_of("package.json")), "package.json")
    for source, command, other_folder in _ci_commands(root):
        kind, argv = _ci_kind(command), _simple(command)
        if kind and argv and not other_folder:
            if kind not in found:
                take({kind: {"id": f"ci-{kind}", "kind": kind, "run": argv, "definition": command}}, source)
                continue
            if any(argv in (step["run"], step.get("resolved")) for step in found.values()):
                continue
        if not re.match(r"(echo|cd|git|sudo|apt|curl|npm (ci|install)|go (install|mod download))\b", command):
            hint = {"source": source, "command": hide_secrets(command)}
            if other_folder:
                hint["note"] = "This workflow sets working-directory, so the command may belong in another folder."
            if hint not in hints:
                hints.append(hint)

    modules = sorted(os.path.dirname(name) or "." for name in tracked
                     if os.path.basename(name) == "go.mod" and not {"testdata", "vendor"} & set(name.split("/")))
    steps = list(found.values())
    if modules and "format" not in found:
        steps.append({**GOFMT, "source": "usual for Go"})
    for step in steps:
        if step["run"][:1] == ["gofmt"] or (step.get("resolved") or [])[:2] == ["gofmt", "-w"]:
            for key in ("check", "success", "inputs", "writes", "quick"):
                step.setdefault(key, GOFMT[key])
            if step["run"][0] == "gofmt":
                step["run"] = GOFMT["run"]
    for kind, command in (("lint", "vet"), ("test", "test")):
        if kind in found:
            continue
        for folder in modules:
            if not any(name.endswith(".go") and (folder == "." or name.startswith(folder + "/")) for name in tracked):
                continue
            suffix = "" if folder == "." else ":" + folder
            steps.append({"id": f"go-{command}{suffix}", "kind": kind, "run": ["go", command, "./..."], "cwd": folder,
                          "source": "usual for Go"})
    return steps, hints


# --- The list of steps ---

def _canonical(step):
    """What the step really does, for finding the same step under another name."""
    argv = list(step.get("resolved") or step["run"])
    argv[0] = os.path.basename(argv[0]) if argv[0].startswith("/") else argv[0]
    return json.dumps([argv, step["cwd"]])


def collect(root, configured, extra=(), target=None):
    """The ordered steps without duplicates, with `trusted: false` for commands that the PR itself defines."""
    merged_away = []
    if isinstance(configured, list):
        configured = {"auto": False, "steps": configured}
    elif not isinstance(configured, dict):
        configured = {"auto": True}
    detected, hints = detect(root) if configured.get("auto", not configured.get("steps")) else ([], [])
    steps = [normalize(step, "detected") for step in detected]
    by_kind = {step["kind"] for step in (normalize(step, "instructions") for step in extra)}
    # Instructions come first: what they name for a purpose replaces what was detected for it.
    steps = [step for step in steps if step["kind"] not in by_kind]
    for source, group in (("instructions", extra), ("settings", configured.get("steps", []))):
        for step in group:
            step = normalize(step, source)
            steps = [other for other in steps if other["id"] != step["id"]] + [step]

    unique = {}
    for step in steps:
        key = _canonical(step)
        if key in unique:
            kept = unique[key]
            # Keep the entry that says more, which is the one from the settings or with a cheap check.
            better = step if step["source"] == "settings" or (step["check"] and not kept["check"]) else kept
            other = kept if better is step else step
            better["quick"] = better["quick"] or other["quick"]
            better["after"] = sorted(set(better["after"]) | set(other["after"]))
            merged_away.append({"id": other["id"], "sameAs": better["id"]})
            unique[key] = better
        else:
            unique[key] = step
    aliases = {item["id"]: item["sameAs"] for item in merged_away}
    steps = list(unique.values())
    for step in steps:
        step["after"] = [aliases.get(name, name) for name in step["after"]]
        mark_trust(root, step, target)
    return _ordered(steps), hints, merged_away


def _wrapped(root, folder, argv):
    """The commands behind `make test` or `npm run test`, read by the same functions as in the detection."""
    kind, words, targets = RUNNERS[os.path.basename(argv[0])], list(argv[1:]), []
    names = ("GNUmakefile", "makefile", "Makefile") if kind == "make" else ("package.json",)
    while words:
        word = words.pop(0)
        option, separator, value = word.partition("=")
        if kind == "make" and re.match(r"-[Cf].", word):
            option, separator, value = word[:2], "=", word[2:]
        if option in ("-C", "--directory", "--prefix", "--cwd", "--dir", "-f", "--file", "--makefile"):
            value = value if separator else words.pop(0) if words else "."
            if option in ("-f", "--file", "--makefile"):
                names = (value,)
            else:
                folder = os.path.normpath(os.path.join(folder, value))
        elif not word.startswith("-") and word != "run":
            targets.append(word)
    # Git paths are case-sensitive even on a case-insensitive file system.
    directory = os.path.join(root, folder)
    entries = set(os.listdir(directory)) if os.path.isdir(directory) else set()
    for name in names:
        path = os.path.join(directory, name)
        if (name in entries or "/" in name) and os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as file:
                text = file.read()
            if kind == "make":
                wanted = targets or list(_make_recipes(text)[0])  # without a target, make chooses the first one
                tasks = _from_make(text, {target: [target] for target in wanted})
            else:
                tasks = _from_package(root, folder, text, {target: [target] for target in targets})
            return [(os.path.normpath(os.path.join(folder, inner)), words) if kind == "make" else (inner, words)
                    for task in tasks.values() for inner, words in task["programs"]]
    return []


def _scripts(text):
    try:
        return json.loads(text or "{}").get("scripts")
    except (ValueError, AttributeError):
        return text


def _changed_task_file(root, kind, merge_base, changed, known=()):
    """A file changed by this branch that can define what a task runner does."""
    for path in changed:
        if path in known:
            continue
        if kind == "make" and MAKE_FILES.search(path) or kind == "node" and NODE_CONFIGURATION.search(path):
            return path
        if kind == "node" and os.path.basename(path) == "package.json":
            full = os.path.join(root, path)
            if _scripts(show_file(root, merge_base, path)) != _scripts(read_text(full) if os.path.isfile(full) else None):
                return path
    return None


def _script_paths(folder, argv):
    """Paths in a command that could be a script of the repository."""
    words = argv if INTERPRETERS.match(os.path.basename(argv[0])) else argv[:2]
    for index, word in enumerate(words):
        if index and words[index - 1] == "-m":  # python -m package.module
            module = word.replace(".", "/")
            yield from (os.path.normpath(os.path.join(folder, module + end)) for end in (".py", "/__init__.py", "/__main__.py"))
        if not word.startswith(("/", "-")):
            yield os.path.normpath(os.path.join(folder, word))


def _why_untrusted(root, step, merge_base, changed):
    """Why the user has to confirm a command first, or None: this branch added or changed it, or something it runs."""
    source, own = step["source"], None
    if source == "instructions" and any(os.path.basename(path) in INSTRUCTIONS for path in changed):
        return "This branch changes repository instructions. Confirm the command first."
    if source.startswith(".github/"):
        if step["definition"] not in (show_file(root, merge_base, source) or ""):
            return f"This branch adds or changes this command in {source}."
    elif step.get("definition"):
        own = "node" if source == "package.json" else "make"
        old = show_file(root, merge_base, source) or ""
        earlier = _from_package(root, ".", old) if own == "node" else _from_make(old)
        if not any(item["definition"] == step["definition"] and item["run"][-1] == step["run"][-1] for item in earlier.values()):
            return f"This branch adds or changes this command in {source}."
        if own == "make" and step["includes"]:
            path = _changed_task_file(root, own, merge_base, changed, (source,)) or next(
                (path for path in changed if any(path in line for line in step["includes"])), None)
            if path:
                return f"This branch adds or changes {path}, which {source} can include."

    waiting = [(step["cwd"], argv) for argv in (step["run"], step["check"]) if argv] + list(step.get("programs", []))
    seen = []
    while waiting:
        folder, argv = waiting.pop(0)
        if (folder, argv) in seen:
            continue
        seen.append((folder, argv))
        kind = RUNNERS.get(os.path.basename(argv[0]))
        # Tasks of the step's own file were compared above, with everything they call.
        if kind and kind == own and folder == step["cwd"] and _tasks(argv) is not None:
            path = next((path for path in changed if kind == "node" and NODE_CONFIGURATION.search(path)), None)
        elif kind:
            path = _changed_task_file(root, kind, merge_base, changed)
            waiting += _wrapped(root, folder, argv)
        else:
            path = None
        if path:
            return f"This branch adds or changes {path}, which can define this command."
        if INTERPRETERS.match(os.path.basename(argv[0])):
            waiting += _programs([word for word in argv[1:] if re.search(r"\s", word)], folder)  # sh -c "…"
        for path in _script_paths(folder, argv):
            real = os.path.relpath(os.path.realpath(os.path.join(root, path)), os.path.realpath(root))
            if os.path.isfile(os.path.join(root, path)) and (
                    path in changed or real in changed or git_out("ls-files", "--error-unmatch", path, cwd=root) is None):
                return f"This branch adds or changes the script {path}."
    return None


def changed_paths(root, merge_base):
    """Everything that differs from the merge base, including uncommitted and new files."""
    names = git("diff", "--name-only", "-z", "--no-renames", merge_base, cwd=root).out.split("\0")
    return sorted({*names, *git("ls-files", "-z", "--others", "--exclude-standard", cwd=root).out.split("\0")} - {""})


def mark_trust(root, step, target):
    """Set `trusted` and `trustReason` of a step. Without a common commit, nothing can be compared."""
    merge_base = git_out("merge-base", target, "HEAD", cwd=root) if target else None
    reason = _why_untrusted(root, step, merge_base, changed_paths(root, merge_base)) if merge_base \
        else "No common commit is available to verify this command."
    step["trusted"], step["trustReason"] = reason is None, reason
    return step


def _ordered(steps):
    steps = sorted(steps, key=lambda step: KINDS.index(step["kind"]))
    ids, result = {step["id"] for step in steps}, []
    for step in steps:
        for name in step["after"]:
            if name not in ids:
                raise Problem(f"The step {step['id']} waits for {name}, which does not exist.")
    waiting = list(steps)
    while waiting:
        done = {step["id"] for step in result}
        ready = next((step for step in waiting if set(step["after"]) <= done), None)
        if not ready:
            raise Problem("These steps wait for each other: " + ", ".join(step["id"] for step in waiting))
        waiting.remove(ready)
        result.append(ready)
    return result


# --- Reuse ---

def _same_command(record, step):
    if os.path.normpath(record.get("cwd", ".")) != step["cwd"]:
        return False
    if record["command"] in (step["run"], step["check"], step.get("resolved")):
        return True
    # One failed package says nothing about the others.
    return record["result"] == "passed" and golang.covers(record["command"], step["run"])


def _difference(record, state):
    """Why a record does not fit the current state, or None if it fits."""
    if state["unknownEnvironment"]:
        return "A relevant environment value cannot be compared safely."
    if record.get("reusable") is False:
        return "Files changed while it ran."
    if record.get("observedBy") != "ci" and record.get("success") != state["success"]:
        return "It is judged in another way now."
    names = {"sources": "source files", "dependencies": "dependency files", "configuration": "tool configuration", "environment": "environment variables"}
    ci = record.get("observedBy") == "ci"
    for key, title in names.items():
        if ci and key == "environment":
            continue
        if record["inputs"].get(key) != state["inputs"][key]:
            return f"The {title} changed since."
    if not ci and record.get("tool") != state["tool"]:
        return "A tool or its version changed since."
    if state["outputs"] is not None and record.get("outputs") != state["outputs"]:
        return "The files it writes changed since."
    if not ci and (state["sessionOnly"] or record.get("external")):
        if not records.session() or record.get("session") != records.session():
            return "It depends on something outside the files, and ran in another session."
    return None


def decide(root, step, snapshot, stored, retest=False):
    """What to do with a step: run, check, narrow, reuse or known-failed, with the reason."""
    if retest:
        return {"action": "run", "reason": "--retest ignores earlier results."}
    state = {**records.measure(root, step, snapshot), "success": step["success"]}
    candidates = [record for record in stored if _same_command(record, step)]
    if not candidates:
        return {"action": "check" if step["check"] else "run", "reason": "No earlier result."}
    reason = None
    for record in reversed(candidates):
        reason = _difference(record, state)
        if reason is None:
            if step["check"] and record.get("observedBy") != "ci":
                # A cheap check is worth more than trust in the record.
                return {"action": "check", "reason": "The cheap check confirms the earlier result."}
            who = {"ci": "CI", "agent": "the agent"}.get(record.get("observedBy"), record.get("observedBy"))
            where = f" on commit {record['commit'][:7]}" if record.get("commit") else ""
            action = "reuse" if record["result"] == "passed" else "known-failed"
            return {"action": action, "record": record, "reason": f"{'Passed' if action == 'reuse' else 'Failed'} by {who}{where} ({record.get('tool')}), and nothing it depends on has changed since."}
    narrow = _narrow(root, step, candidates, state, records.ignored(root, snapshot))
    return narrow or {"action": "check" if step["check"] else "run", "reason": reason}


def _narrow(root, step, candidates, state, ignored):
    """For Go: only the changed packages and those importing them, if everything passed on a known commit."""
    command = golang.parse_command(step["run"])
    # go list below uses the default build context. Flags such as -tags and
    # -race can select other files and therefore a different import graph.
    if not command or command[1] or command[2] != ["./..."] or step["inputs"] != "auto" or state["sessionOnly"]:
        return None
    for record in reversed(candidates):
        if (record["result"] != "passed" or record.get("uncommittedChanges") or not record.get("commit") or record.get("reusable") is False
                or record.get("observedBy") == "ci" or record.get("tool") != state["tool"] or record["command"] != step["run"]
                or record.get("success") != step["success"] or record.get("ignoredFiles") != ignored  # git diff does not list those
                or any(record["inputs"].get(key) != state["inputs"][key] for key in ("dependencies", "configuration", "environment"))):
            continue
        result = git("diff", "--name-only", "-z", "--no-renames", record["commit"], cwd=root, check=False)
        if not result.ok:
            continue
        paths = [name for name in result.out.split("\0") if name]
        paths += [name for name in git("ls-files", "-z", "--others", "--exclude-standard", cwd=root).out.split("\0") if name]
        packages = golang.affected_packages(root, step["cwd"], paths) if paths else None
        if packages:
            return {"action": "narrow", "command": [*step["run"][:-1], *packages], "since": record["commit"],
                    "reason": f"All packages passed on commit {record['commit'][:7]}. Only these depend on the files changed since."}
    return None


# --- Running ---

def _missing_in_make(result, argv):
    """make has its own exit code when a program of a recipe is missing, and names the reason only in its output."""
    return os.path.basename(argv[0]) in ("make", "gmake") and re.search(
        r"^g?make(\[\d+\])?: (\*\*\* .*\bError 12[67]$|[^*\s]+: (No such file or directory|Command not found)$)", result.err, re.M)


def _judge(step, result, argv):
    if result.missing:
        return "tool-failure", f"{argv[0]} cannot start: {result.err.strip()}"
    if result.timed_out:
        return "tool-failure", f"It did not finish within {step['timeoutMinutes']} minutes."
    if result.code in (126, 127) and re.search(r"not found|cannot execute|No such file", result.err):
        return "tool-failure", f"A command is missing (exit code {result.code})."
    if not result.ok and _missing_in_make(result, argv):
        return "tool-failure", f"A command that {' '.join(argv)} uses is missing."
    if not result.ok:
        return "failed", f"exit code {result.code}"
    if step["success"] == "empty-output" and (step["check"] is None or argv is step["check"]) and result.out.strip():
        return "failed", f"exit code 0, but {len(result.out.strip().splitlines())} lines of output, expected none"
    passed = len(re.findall(r"^ok\s+\S", result.out, re.M))
    return "passed", f"exit code 0, {passed} packages ok" if passed else "exit code 0"


def _tail(result, count):
    lines = (result.out + ("\n" if result.out and result.err else "") + result.err).strip().splitlines()
    return "\n".join(lines[-count:])


def run_step(root, step, observed_by, retest=False, check_only=False, confirmed=False, force=False):
    """Run one step if it is needed, and store the result."""
    if not step["trusted"] and not confirmed:
        return {"id": step["id"], "result": "needs-confirmation", "command": hide_secrets(step["run"]),
                "check": hide_secrets(step["check"]), "reason": step["trustReason"]}
    before = records.files(root)
    decision = {"action": "run", "reason": "Requested."} if force else decide(root, step, before, records.read(root), retest)
    base = {"id": step["id"], "kind": step["kind"], "reason": decision["reason"]}
    if decision["action"] in ("reuse", "known-failed"):
        record = decision["record"]
        if record.get("uncommittedChanges") and record.get("observedBy") != "ci" and not git_out("status", "--porcelain", cwd=root):
            # The same files are committed now. With a commit, later changes can be compared with this result.
            records.add(root, {**record, "commit": git_out("rev-parse", "HEAD", cwd=root), "uncommittedChanges": False})
        return {**base, "result": "passed" if decision["action"] == "reuse" else "failed", "ran": False,
                "output": "" if decision["action"] == "reuse" else "Not repeated: known to fail with these files. Use --force to run it again."}
    folder, timeout = os.path.join(root, step["cwd"]), step["timeoutMinutes"] * 60
    if not os.path.isdir(folder):
        return {**base, "result": "tool-failure", "summary": f"The folder {step['cwd']} does not exist."}
    started, ran = records.now(), []

    def execute(argv):
        ran.append(hide_secrets(argv))
        outcome = run(argv, cwd=folder, timeout=timeout)
        return (*_judge(step, outcome, argv), outcome)

    if step["check"]:
        result, summary, outcome = execute(step["check"])
        if result == "failed" and not check_only:
            result, summary, outcome = execute(step["run"])
            if result == "passed":
                result, summary, outcome = execute(step["check"])
                summary += " after running " + step["run"][0]
    elif check_only and (step["writes"] or step["kind"] in ("generate", "format")):
        return {**base, "result": "skipped", "summary": "It writes files, and has no command that only checks."}
    else:
        argv = decision.get("command", step["run"])
        result, summary, outcome = execute(argv)

    after = records.files(root)
    touched = records.changed(before, after)
    writes = [glob_regex(item) for item in step["writes"]]
    outside = [path for path in touched if not matches_any(path, writes)]
    answer = {**base, "result": result, "ran": True, "commands": ran, "summary": summary,
              "changedFiles": touched, "changedOutsideWrites": outside, "output": _tail(outcome, 120 if result != "passed" else 5)}
    if result == "tool-failure":
        return answer  # says nothing about the code, so it is not a result
    state = records.measure(root, step, after)
    record = {
        "step": step["id"], "command": step["run"], "cwd": step["cwd"], "result": result, "exitCode": outcome.code, "summary": summary,
        "inputs": state["inputs"], "outputs": state["outputs"], "tool": state["tool"], "external": step["external"],
        "commit": git_out("rev-parse", "HEAD", cwd=root), "uncommittedChanges": bool(git_out("status", "--porcelain", cwd=root)),
        "startedAt": started, "finishedAt": records.now(), "observedBy": observed_by, "reusable": not outside,
        "success": step["success"], "ignoredFiles": records.ignored(root, after),
        "session": records.session() if state["sessionOnly"] else None,
    }
    if decision["action"] == "narrow":
        # A failure in some packages means that the complete command fails too.
        record["narrowedSince"] = decision["since"]
    if command_has_secret(step["run"]):
        answer["recorded"] = False
        answer["note"] = "Not stored, because the command could contain a secret."
    else:
        answer["recorded"] = records.add(root, record)
    return answer


def note(root, step, result, observed_by, commit=None, platform=None, summary=None):
    """Store a result that somebody else produced: the agent with its own command, or CI."""
    dirty = bool(git_out("status", "--porcelain", cwd=root))
    head = git_out("rev-parse", "HEAD", cwd=root)
    if observed_by == "ci":
        if not commit:
            raise Problem("A CI result needs --commit.")
        full = resolve(root, commit)
        if not full:
            raise Problem(f"The commit {commit} is not known here. Fetch it first.")
        patterns = None if step["inputs"] == "auto" else [glob_regex(item) for item in step["inputs"]]
        names = git("diff", "--name-only", "-z", "--no-renames", full, cwd=root).out.split("\0")
        names += git("ls-files", "-z", "--others", "--exclude-standard", cwd=root).out.split("\0")
        different = [name for name in names if name and (patterns is None or matches_any(name, patterns)
                     or records.DEPENDENCY_FILES.search(name) or records.CONFIGURATION_FILES.search(name))]
        if different:
            raise Problem(f"CI tested other files than the current ones: {', '.join(different[:5])}.", files=different)
        commit = full
    else:
        commit = head
    state = records.measure(root, step)
    tool = f"CI, {platform or 'platform not given'}" if observed_by == "ci" else state["tool"]
    moment = records.now()
    stored = records.add(root, {
        "step": step["id"], "command": step["run"], "cwd": step["cwd"], "result": result, "exitCode": None,
        "summary": summary or "reported", "inputs": state["inputs"], "outputs": state["outputs"], "tool": tool,
        "external": step["external"], "commit": commit, "uncommittedChanges": dirty and observed_by != "ci",
        "startedAt": moment, "finishedAt": moment, "observedBy": observed_by, "reusable": True, "success": step["success"],
        "session": records.session() if state["sessionOnly"] else None})
    return {"id": step["id"], "recorded": stored}


def plan(root, steps, retest=False, quick=False):
    snapshot, stored = records.files(root), records.read(root)
    rows = []
    for step in steps:
        decision = decide(root, step, snapshot, stored, retest)
        decision.pop("record", None)
        rows.append({"id": step["id"], "kind": step["kind"], "run": hide_secrets(step["run"]), "check": hide_secrets(step["check"]),
                     "cwd": step["cwd"], "source": step["source"], "quick": step["quick"], "writes": step["writes"], "after": step["after"],
                     "trusted": step["trusted"], "trustReason": step["trustReason"], **{**decision, "command": hide_secrets(decision.get("command"))}})
    if quick:
        for row in rows:
            row["inQuickMode"] = bool(row["quick"] or row["kind"] == "format")
    return rows

"""The disposable record of check results, and the measurement of what a result depends on."""
import hashlib
import json
import os
import platform
import re
import stat
from datetime import datetime, timedelta, timezone

from .util import command_has_secret, git, git_out, git_path, glob_regex, matches_any, run, write_atomic

RECORD = "ship-request/validation.json"
KEEP_DAYS = 14

DEPENDENCY_FILES = re.compile(
    r"(^|/)(go\.(mod|sum|work|work\.sum)|package\.json|package-lock\.json|npm-shrinkwrap\.json|yarn\.lock|pnpm-lock\.yaml"
    r"|pnpm-workspace\.yaml|bun\.lockb?|deno\.lock|requirements[^/]*\.txt|poetry\.lock|uv\.lock|Pipfile(\.lock)?|pyproject\.toml"
    r"|setup\.(py|cfg)|Cargo\.(toml|lock)|Gemfile(\.lock)?|composer\.(json|lock)|build\.zig(\.zon)?|pom\.xml"
    r"|[^/]*\.gradle(\.kts)?|gradle\.lockfile|\.gitmodules)$")
CONFIGURATION_FILES = re.compile(
    r"(^|/)(\.golangci\.(ya?ml|toml|json)|staticcheck\.conf|\.editorconfig|\.eslintrc[^/]*|eslint\.config\.[^/]+|\.prettierrc[^/]*"
    r"|\.prettierignore|prettier\.config\.[^/]+|biome\.jsonc?|tsconfig[^/]*\.json|jest\.config\.[^/]+|vitest\.config\.[^/]+"
    r"|vite\.config\.[^/]+|babel\.config\.[^/]+|\.babelrc|pytest\.ini|tox\.ini|mypy\.ini|\.mypy\.ini|\.?ruff\.toml|\.flake8"
    r"|\.pylintrc|\.coveragerc|conftest\.py|rustfmt\.toml|\.rustfmt\.toml|clippy\.toml|rust-toolchain(\.toml)?|\.tool-versions"
    r"|\.nvmrc|\.node-version|\.python-version|\.go-version|Makefile|GNUmakefile|makefile|[Jj]ustfile|Taskfile\.ya?ml|buf[^/]*\.yaml|sqlc\.ya?ml)$")

# Folders that tools fill by themselves. They follow from files that are measured anyway.
CACHES = {"node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".gradle", ".turbo", ".next", ".venv",
          "venv", ".tox", "target", ".zig-cache", "zig-out", ".cache", ".DS_Store", ".idea", ".vscode"}
# Values that are harmless and may be stored as a hash. Of every other variable, only whether it is set is stored.
HARMLESS = {"GOOS", "GOARCH", "GOEXPERIMENT", "GOTOOLCHAIN", "CGO_ENABLED", "GOARM", "GOAMD64", "NODE_ENV", "CI", "TZ", "LANG", "LC_ALL"}
TOOL_VARIABLES = {
    "go": ["GOOS", "GOARCH", "GOEXPERIMENT", "GOTOOLCHAIN", "CGO_ENABLED", "GOAMD64", "GOARM", "GOFLAGS"],
    "node": ["NODE_ENV", "NODE_OPTIONS"], "python": ["PYTHONPATH"], "rust": ["RUSTFLAGS"],
}
TOOL_VERSIONS = {"go": ["go", "version"], "node": ["node", "--version"], "python": ["python3", "--version"], "rust": ["rustc", "--version"]}
LANGUAGE_FILES = {"go": r"(^|/)go\.(mod|work)$", "node": r"(^|/)package\.json$", "python": r"\.py$|(^|/)pyproject\.toml$", "rust": r"(^|/)Cargo\.toml$"}


def session():
    """An ID of the current agent session, or None. Without one, session-only results are never reused."""
    for name in ("SHIP_REQUEST_SESSION", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "CODEX_SESSION_ID", "GROK_SESSION_ID", "T3CODE_THREAD_ID"):
        if os.environ.get(name):
            return hashlib.sha256(os.environ[name].encode()).hexdigest()[:16]
    return None


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _digest(items):
    total = hashlib.sha256()
    for key, value in sorted(items):
        total.update(f"{key}\0{value}\n".encode("utf-8", "surrogateescape"))
    return "sha256:" + total.hexdigest()


def _hash_file(path):
    try:
        info = os.lstat(path)
        if stat.S_ISLNK(info.st_mode):
            return "link " + os.readlink(path)
        if stat.S_ISDIR(info.st_mode):  # a submodule, or a nested repository
            head = git_out("-C", path, "rev-parse", "HEAD") or "none"
            return f"repository {head} {git_out('-C', path, 'status', '--porcelain') or ''}"
        total = hashlib.sha256()
        with open(path, "rb") as file:
            for block in iter(lambda: file.read(1 << 20), b""):
                total.update(block)
        return ("x " if info.st_mode & 0o100 else "- ") + total.hexdigest()
    except OSError:
        return "missing"


def files(root):
    """Hash of every file a tool could read: tracked, new, and ignored ones outside of caches."""
    def listed(*args):
        return [name for name in git("ls-files", "-z", *args, cwd=root).out.split("\0") if name]

    result = {}
    for name in listed("--cached", "--others", "--exclude-standard"):
        value = _hash_file(os.path.join(root, name))
        if value != "missing":
            result[name.rstrip("/")] = value
    for name in listed("--others", "--ignored", "--exclude-standard", "--directory"):
        parts = name.rstrip("/").split("/")
        if CACHES & set(parts):
            continue
        path = os.path.join(root, name)
        if not name.endswith("/"):
            result[name] = _hash_file(path)
            continue
        for folder, folders, names in os.walk(path):
            folders[:] = [item for item in folders if item not in CACHES and item != ".git"]
            for item in names:
                if item not in CACHES:
                    full = os.path.join(folder, item)
                    try:
                        info = os.lstat(full)
                    except OSError:
                        continue
                    result[os.path.relpath(full, root)] = f"stat {info.st_size} {info.st_mtime_ns}"
    return result


def ignored(root, snapshot):
    """One hash of all measured files that Git ignores, because `git diff` never lists them as changed."""
    known = set(git("ls-files", "-z", "--cached", "--others", "--exclude-standard", cwd=root).out.split("\0"))
    return _digest((path, value) for path, value in snapshot.items() if path not in known and path + "/" not in known)


def languages(snapshot):
    return [name for name, pattern in LANGUAGE_FILES.items() if any(re.search(pattern, path) for path in snapshot)]


_versions = {}


def tool_version(root, argv, snapshot):
    """Versions of everything that could influence the result: the program itself and the toolchains in use."""
    parts = []
    for language in languages(snapshot):
        key = (root, language)
        if key not in _versions:
            result = run(TOOL_VERSIONS[language], cwd=root, timeout=30)
            _versions[key] = (result.out or result.err).strip().replace("go version ", "") if result.ok else f"no {language}"
        parts.append(_versions[key])
    program = argv[0]
    if "/" not in program:
        for folder in os.environ.get("PATH", "").split(os.pathsep):
            path = os.path.join(folder, program)
            if os.access(path, os.X_OK) and not os.path.isdir(path):
                info = os.stat(path)
                parts.append(f"{program} {info.st_size}-{int(info.st_mtime)}")
                break
        else:
            parts.append(f"{program} not found")
    system = f"{platform.system().lower()}/{platform.machine()}"
    return "; ".join([*parts, system])


def environment(step, snapshot):
    """(hash, unknown). Values that could be secret are never read into the hash."""
    names = set(step["env"])
    for language in languages(snapshot):
        names.update(TOOL_VARIABLES[language])
    items, unknown = [], False
    for name in sorted(names):
        if name not in os.environ:
            items.append((name, "unset"))
        elif name in HARMLESS:
            items.append((name, "sha256:" + hashlib.sha256(os.environ[name].encode()).hexdigest()))
        else:
            items.append((name, "set"))
            unknown = True
    return _digest(items), unknown


def measure(root, step, snapshot=None):
    """What the result of a step depends on, right now."""
    snapshot = files(root) if snapshot is None else snapshot
    patterns = None if step["inputs"] == "auto" else [glob_regex(item) for item in step["inputs"]]
    groups = {"sources": [], "dependencies": [], "configuration": []}
    for path, value in snapshot.items():
        if DEPENDENCY_FILES.search(path):
            groups["dependencies"].append((path, value))
        elif CONFIGURATION_FILES.search(path):
            groups["configuration"].append((path, value))
        elif patterns is None or matches_any(path, patterns):
            groups["sources"].append((path, value))
    environment_hash, unknown = environment(step, snapshot)
    inputs = {name: _digest(items) for name, items in groups.items()}
    inputs["environment"] = environment_hash
    outputs = None
    if step["writes"]:
        writes = [glob_regex(item) for item in step["writes"]]
        outputs = _digest((path, value) for path, value in snapshot.items() if matches_any(path, writes))
    return {"inputs": inputs, "outputs": outputs, "tool": tool_version(root, step["run"], snapshot),
            "unknownEnvironment": unknown, "sessionOnly": unknown or bool(step["external"])}


def changed(before, after):
    return sorted(path for path in before.keys() | after.keys() if before.get(path) != after.get(path))


def _valid(record):
    return (isinstance(record, dict) and isinstance(record.get("command"), list) and isinstance(record.get("inputs"), dict)
            and record.get("result") in ("passed", "failed") and isinstance(record.get("finishedAt"), str))


def read(root, path=None):
    """All usable records. A missing, damaged, unknown or outdated one counts as not there."""
    try:
        with open(path or git_path(root, RECORD), encoding="utf-8") as file:
            content = json.load(file)
    except (OSError, ValueError):
        return []
    if not isinstance(content, dict) or content.get("schema") != 1 or not isinstance(content.get("records"), list):
        return []
    oldest = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return [record for record in content["records"] if _valid(record) and record["finishedAt"] >= oldest]


def add(root, record):
    """Store one result. Returns False if it was not stored, because its command could contain a secret."""
    if command_has_secret(record["command"]):
        return False
    kept = [old for old in read(root) if not (
        old["command"] == record["command"] and old.get("cwd") == record["cwd"] and old["inputs"] == record["inputs"]
        and old.get("observedBy") == record["observedBy"])]
    text = json.dumps({"schema": 1, "records": [*kept, record][-200:]}, indent=2, ensure_ascii=False) + "\n"
    write_atomic(git_path(root, RECORD), text)
    return True

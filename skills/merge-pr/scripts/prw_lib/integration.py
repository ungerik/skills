"""Local merge ordering and detached rebase candidates shared by linked worktrees."""
import json
import os
import re
import tempfile

from . import flags, records
from .util import Problem, git, git_out, git_path, read_text, repo_root, resolve, turn_hooks_off, write_atomic

GRAPH = "refs/ship-request/dependencies"
MARKER = "ship-request-candidate.json"


def _read_ref(root, ref):
    result = git("rev-parse", "--verify", "--quiet", ref, cwd=root, check=False)
    if result.code == 1 and not result.err.strip():
        return None
    if not result.ok or result.err.strip():
        raise Problem(f"Cannot read local merge state at {ref}.")
    return result.out.strip()


def _object(text, source):
    try:
        value = json.loads(text)
    except ValueError as error:
        raise Problem(f"Invalid local merge state at {source}.") from error
    if not isinstance(value, dict):
        raise Problem(f"Expected a JSON object at {source}.")
    return value


def dependencies(root, numbers, after=(), releases=(), *, deferred=(), save=False, clear=False):
    """Add constraints monotonically. A single compare-and-swap prevents concurrent cycles."""
    if not numbers or min([*numbers, *after, *releases, *deferred]) <= 0 or len(set(numbers)) != len(numbers):
        raise Problem("Use distinct positive PR numbers for the queue.")
    old = _read_ref(root, GRAPH)
    graph = _object(git("cat-file", "blob", old, cwd=root).out, GRAPH) if old else {}
    for child, edges in graph.items():
        if (not re.fullmatch(r"[1-9][0-9]*", child) or not isinstance(edges, dict)
                or any(not re.fullmatch(r"[1-9][0-9]*", parent) or kind not in ("merged", "released")
                       for parent, kind in edges.items())):
            raise Problem(f"Invalid dependencies at {GRAPH}.")
    for index, number in enumerate(numbers):
        key = str(number)
        if clear:
            graph.pop(key, None)
            continue
        edges = graph.setdefault(key, {})
        for parent in ([numbers[index - 1]] if index else after):
            edges.setdefault(str(parent), "merged")
        for parent in (releases if not index else ()):
            edges[str(parent)] = "released"

    order, visiting = [], set()

    def visit(key):
        if key in visiting:
            raise Problem(f"Circular dependency involving PR #{key}. Check saved prerequisites and cancel any obsolete order explicitly.")
        if key in order:
            return
        visiting.add(key)
        for parent in graph.get(key, {}):
            visit(parent)
        visiting.remove(key)
        order.append(key)

    for number in numbers:
        visit(str(number))
    for key in order:
        for parent, requirement in graph.get(key, {}).items():
            if requirement == "released" and int(parent) in deferred:
                raise Problem(f"PR #{key} requires publication of #{parent} before the batch can finish. Split the batch.")
    if save or clear:
        blob = git("hash-object", "-w", "--stdin", stdin=json.dumps(graph), cwd=root).out.strip()
        git("update-ref", GRAPH, blob, old or "", cwd=root)
    return {"order": list(map(int, order)), "requires": {key: graph.get(key, {}) for key in order}}


def _commit(root, value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", value or "") or resolve(root, value) != value:
        raise Problem("Give full, locally fetched commit IDs.")
    return value


def stack_parent(root, target, stack_range, head):
    trusted, _, parent = stack_range.partition("...")
    if not target or resolve(root, target) != _commit(root, trusted):
        raise Problem("The stack target changed. Fetch and check the stack again.")
    parent = _commit(root, parent)
    if not git("merge-base", "--is-ancestor", parent, head, cwd=root, check=False).ok:
        raise Problem("The child does not extend the pinned stack parent. Check the stack again.")
    return parent


def _ref(number):
    if not number or number < 1:
        raise Problem("Give a positive --pr.")
    return f"refs/ship-request/prepared/{number}"


def _saved(root, number):
    ref = _ref(number)
    commit = _read_ref(root, ref)
    if not commit:
        return None
    # The parents keep the original and the prepared range reachable through Git GC.
    data = _object(git("show", "-s", "--format=%B", commit, cwd=root).out, ref)
    for name in ("head", "candidate", "onto"):
        _commit(root, data.get(name))
    return {**data, "record": commit}


def _checks_path(root, record):
    common = git("rev-parse", "--git-common-dir", cwd=root).out.strip()
    return os.path.join(root, common, "ship-request", "prepared", record + ".json")


def _discard_checks(root, record):
    try:
        os.unlink(_checks_path(root, record))
    except FileNotFoundError:
        pass


def _reuse_checks(root, saved, destination):
    # Keep check metadata out of Git objects. Reuse is still subject to the normal
    # age, session, command, tool and input comparisons in records and checks.
    existing = records.read(destination)
    for check in records.read(root, _checks_path(root, saved["record"])):
        if check.get("commit") != saved["candidate"] or "cwd" not in check:
            continue
        if not any(old["command"] == check["command"] and old.get("cwd") == check["cwd"]
                   and old["inputs"] == check["inputs"] and old["finishedAt"] >= check["finishedAt"] for old in existing):
            records.add(destination, check)


def prepare(root, number, head, onto, boundary=None, replay=False):
    """Leave conflicts available for inspection, never check out or move a real branch."""
    head, onto = _commit(root, head), _commit(root, onto)
    saved = _saved(root, number)
    start, changes = head, []
    if replay:
        if not saved or saved["head"] != head:
            raise Problem("Missing preparation or PR head changed. Prepare again from the live head.")
        start, boundary = saved["candidate"], saved["onto"]
        changes = git("diff", "--no-renames", "--name-only", "-z", boundary, onto, cwd=root).out.split("\0")[:-1]
    boundary = _commit(root, boundary)
    if boundary == start or not git("merge-base", "--is-ancestor", boundary, start, cwd=root, check=False).ok:
        raise Problem("The PR needs a known, nonempty commit range.")
    if git("rev-list", "--merges", f"{boundary}..{start}", cwd=root).out:
        raise Problem("Cannot safely replay a range with merge commits. Inspect it before rebasing.")
    path = tempfile.mkdtemp(prefix="ship-request-rebase-")
    try:
        git("worktree", "add", "--detach", path, start, cwd=root)
    except Problem as error:
        if os.path.isdir(path) and not os.listdir(path):
            os.rmdir(path)
        raise Problem(f"Cannot prepare worktree at {path}: {error}") from error
    state = {"pr": number, "head": head, "onto": onto, "start": start, "boundary": boundary,
             "previous": saved["record"] if saved else "", "changedBaseFiles": changes}
    write_atomic(git_path(path, MARKER), json.dumps(state))
    result = git("-c", "rebase.updateRefs=false", "-c", "rebase.autoStash=false", "-c", "rerere.enabled=false",
                 "rebase", "--onto", onto, boundary, cwd=path, check=False)
    conflicts = git("diff", "--name-only", "-z", "--diff-filter=U", cwd=path).out.split("\0")[:-1]
    detail = None if result.ok else result.err.strip() or "Rebase did not finish."
    if result.ok:
        if resolve(path, "HEAD") == onto:
            detail = "Rebase left no child commits. Check whether the change is still needed."
        elif replay and not changes and git("diff", "--quiet", start, "HEAD", cwd=path, check=False).code:
            detail = "Replay changed files although the anticipated base matched. Inspect the range."
    answer = {**state, "worktree": path, "conflicts": conflicts, "ready": detail is None, "errorDetail": detail}
    if replay and detail is None:
        try:
            _reuse_checks(root, saved, path)
            _reuse_checks(root, saved, root)
        except OSError as error:
            answer["cacheWarning"] = str(error)
    return answer


def save(root, path):
    if not path or git_out("symbolic-ref", "-q", "HEAD", cwd=path):
        raise Problem("Use --worktree with the detached preparation folder.")

    def common(folder):
        return os.path.join(folder, git("rev-parse", "--git-common-dir", cwd=folder).out.strip())

    if not os.path.samefile(common(path), common(root)):
        raise Problem("The worktree belongs to another clone.")
    state = _object(read_text(git_path(path, MARKER)), MARKER)
    if not isinstance(state.get("pr"), int) or not isinstance(state.get("previous"), str):
        raise Problem("Invalid preparation marker.")
    _ref(state["pr"])
    if state["previous"]:
        _commit(root, state["previous"])
    for name in ("head", "onto", "boundary", "start"):
        _commit(root, state.get(name))
    unfinished = ("rebase-merge", "rebase-apply", "CHERRY_PICK_HEAD", "MERGE_HEAD")
    if git("status", "--porcelain", cwd=path).out or any(os.path.exists(git_path(path, name)) for name in unfinished):
        raise Problem("Finish the rebase and commit only the reviewed changes first.")
    candidate = resolve(path, "HEAD")
    onto = state["onto"]
    if candidate == onto or not git("merge-base", "--is-ancestor", onto, candidate, cwd=root, check=False).ok:
        raise Problem("The prepared range is empty or based on another commit.")
    data = {"head": state["head"], "onto": onto, "candidate": candidate}
    record = git("commit-tree", f"{candidate}^{{tree}}", "-p", state["head"], "-p", candidate,
                 "-m", json.dumps(data), cwd=root).out.strip()
    git("update-ref", _ref(state["pr"]), record, state["previous"], cwd=root)
    answer = {**state, "candidate": candidate, "record": record}
    try:
        checks = [check for check in records.read(path)
                  if check.get("commit") == candidate and not check.get("uncommittedChanges")
                  and check.get("reusable") and check.get("observedBy") != "ci" and "cwd" in check]
        if checks:
            write_atomic(_checks_path(root, record), json.dumps({"schema": 1, "records": checks}))
            _reuse_checks(root, {**data, "record": record}, root)
        if state["previous"] and state["previous"] != record:
            _discard_checks(root, state["previous"])
    except OSError as error:
        answer["cacheWarning"] = str(error)
    return answer


def command(options):
    turn_hooks_off()  # updating a ref can run a hook, too
    root, action = repo_root(), options.action
    if options.arguments and flags.parse(options.skill, options.arguments)["mode"] != "run" and action not in ("plan", "show"):
        raise Problem("Use integration plan or show in read-only modes.")
    if action in ("plan", "register", "clear"):
        return dependencies(root, options.pr, options.after, options.after_release,
                            deferred=options.defer, save=action == "register", clear=action == "clear")
    if action == "save":
        return save(root, options.worktree)
    if options.after or options.after_release or options.defer:
        raise Problem("Use ordering options with integration plan or register.")
    if len(options.pr) != 1:
        raise Problem("Give one --pr.")
    number = options.pr[0]
    if action == "show":
        return {"prepared": _saved(root, number)}
    if action == "forget":
        git("update-ref", "-d", _ref(number), _commit(root, options.record), cwd=root)
        try:
            _discard_checks(root, options.record)
        except OSError as error:
            return {"forgot": number, "cacheWarning": str(error)}
        return {"forgot": number}
    return prepare(root, number, options.head, options.onto, options.boundary, action == "replay")

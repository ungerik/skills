"""Local merge ordering and detached rebase candidates shared by linked worktrees."""
import json
import os
import re
import tempfile

from . import flags, records
from .util import Problem, git, git_out, git_path, read_text, repo_root, resolve, turn_hooks_off, write_atomic

GRAPH = "refs/ship-request/dependencies"
MARKER = "ship-request-candidate.json"


def dependencies(root, numbers, after=(), releases=(), *, deferred=(), save=False, clear=False):
    """Add constraints monotonically. A single compare-and-swap prevents concurrent cycles."""
    if not numbers or min([*numbers, *after, *releases, *deferred]) <= 0 or len(set(numbers)) != len(numbers):
        raise Problem("Use distinct positive PR numbers for the queue.")
    old = git_out("rev-parse", "--verify", GRAPH, cwd=root)
    graph = json.loads(git("cat-file", "blob", old, cwd=root).out) if old else {}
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
            raise Problem(f"Circular dependency involving PR #{key}.")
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
    if not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", value or "") or resolve(root, value) != value:
        raise Problem("Give full, locally fetched commit IDs.")
    return value


def _ref(number):
    if not number or number < 1:
        raise Problem("Give a positive --pr.")
    return f"refs/ship-request/prepared/{number}"


def _saved(root, number):
    ref = _ref(number)
    commit = resolve(root, ref)
    if not commit:
        return None
    # The parents keep the original and the prepared range reachable through Git GC.
    data = json.loads(git("show", "-s", "--format=%B", commit, cwd=root).out)
    return {**data, "record": commit}


def prepare(root, number, head, onto, boundary=None, replay=False):
    """Leave conflicts available for inspection, never check out or move a real branch."""
    turn_hooks_off()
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
    return {**state, "worktree": path, "conflicts": conflicts, "ready": detail is None, "errorDetail": detail}


def save(root, path):
    turn_hooks_off()
    if not path or git_out("symbolic-ref", "-q", "HEAD", cwd=path):
        raise Problem("Use --worktree with the detached preparation folder.")

    def common(folder):
        return os.path.join(folder, git("rev-parse", "--git-common-dir", cwd=folder).out.strip())

    if not os.path.samefile(common(path), common(root)):
        raise Problem("The worktree belongs to another clone.")
    state = json.loads(read_text(git_path(path, MARKER)))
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
    # Carry local observations out of the disposable checkout. Normal check planning
    # still compares the command, all inputs, tool version and session before reuse.
    for check in records.read(path):
        if (check.get("commit") == candidate and not check.get("uncommittedChanges")
                and check.get("reusable") and check.get("observedBy") != "ci" and "cwd" in check):
            records.add(root, check)
    return {**state, "candidate": candidate, "record": record}


def command(options):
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
        return {"forgot": number}
    return prepare(root, number, options.head, options.onto, options.boundary, action == "replay")

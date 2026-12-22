"""The state of the local repository, and whether somebody else is changing it."""
import json
import os
import re

from .notes import find
from .util import Problem, _SECRET_VALUE, default_branch, git, git_out, git_path, resolve
from .records import _hash_file

SECRET_FILES = re.compile(r"(^|/)(\.env(\.[^/]*)?|id_(rsa|dsa|ecdsa|ed25519)|[^/]+\.(pem|key|p12|pfx|keystore)|credentials(\.json)?"
                          r"|service-account[^/]*\.json|\.npmrc|\.pypirc|\.netrc)$")
HARMLESS_FILES = re.compile(r"\.env\.(example|sample|template|dist)$")


def unfinished(root):
    """A rebase, merge or similar that somebody started and did not finish."""
    for name, title in (("rebase-merge", "rebase"), ("rebase-apply", "rebase"), ("MERGE_HEAD", "merge"),
                        ("CHERRY_PICK_HEAD", "cherry-pick"), ("REVERT_HEAD", "revert"), ("BISECT_LOG", "bisect")):
        if os.path.exists(git_path(root, name)):
            return title
    return None


def status(root):
    entries, parts = [], git("status", "--porcelain=v1", "-z", "--untracked-files=all", cwd=root).out.split("\0")
    index = 0
    while index < len(parts):
        if not parts[index]:
            index += 1
            continue
        state, path = parts[index][:2], parts[index][3:]
        index += 2 if state[0] in "RC" else 1  # a rename is followed by its old name
        entries.append({"state": state, "path": path})
    return entries


def worktrees(root, branch):
    """Other worktrees that have this branch checked out."""
    result, here = [], os.path.realpath(root)
    for block in git("worktree", "list", "--porcelain", cwd=root).out.strip().split("\n\n"):
        path = re.search(r"^worktree (.*)$", block, re.M)
        name = re.search(r"^branch refs/heads/(.*)$", block, re.M)
        if path and name and name.group(1) == branch and os.path.realpath(path.group(1)) != here:
            result.append(path.group(1))
    return result


def remote_head(root, branch):
    result = git("ls-remote", "origin", f"refs/heads/{branch}", cwd=root, check=False, timeout=60)
    if not result.ok:
        return {"known": False, "error": result.err.strip()}
    return {"known": True, "commit": result.out.split()[0] if result.out.strip() else None}


def possible_secrets(root, target):
    """Files and added lines that look like secrets. Shows where they are, never what they are."""
    found = []
    names = {entry["path"] for entry in status(root)}
    merge_base = git_out("merge-base", target, "HEAD", cwd=root) if target else None
    if merge_base:
        names.update(name for name in git("diff", "--name-only", "-z", "--diff-filter=d", merge_base, "HEAD", cwd=root).out.split("\0") if name)
    for name in sorted(names):
        if SECRET_FILES.search(name) and not HARMLESS_FILES.search(name) and os.path.exists(os.path.join(root, name)):
            found.append({"file": name, "why": "The file name is typical for secrets."})
    diffs = [git("diff", "-U0", "--no-color", merge_base or "HEAD", cwd=root, check=False).out]
    path, line = None, 0
    for text in "\n".join(diffs).splitlines():
        if text.startswith("+++ "):
            path = text[6:]
        elif text.startswith("@@"):
            line = int(re.search(r"\+(\d+)", text).group(1)) - 1
        elif text.startswith("+"):
            line += 1
            if _SECRET_VALUE.search(text):
                found.append({"file": path, "line": line, "why": "The line looks like it contains a secret."})
    for name in git("ls-files", "-z", "--others", "--exclude-standard", cwd=root).out.split("\0"):
        full = os.path.join(root, name)
        if name and os.path.isfile(full) and os.path.getsize(full) < 1 << 20:
            with open(full, encoding="utf-8", errors="replace") as file:
                for number, text in enumerate(file, 1):
                    if _SECRET_VALUE.search(text):
                        found.append({"file": name, "line": number, "why": "The line looks like it contains a secret."})
    return found


def conflicts(root, target):
    """Files that would conflict in a rebase or merge, found without touching the working tree."""
    result = git("merge-tree", "--write-tree", "--name-only", "--no-messages", target, "HEAD", cwd=root, check=False)
    if result.code not in (0, 1):
        return {"known": False, "error": result.err.strip()}
    return {"known": True, "files": sorted(set(result.out.splitlines()[1:]) - {""})}


def read(root, target, number=None):
    branch = git_out("branch", "--show-current", cwd=root)
    result = {
        "root": root, "branch": branch or None, "defaultBranch": default_branch(root), "target": target,
        "headCommit": resolve(root, "HEAD"), "unfinished": unfinished(root), "indexLocked": os.path.exists(git_path(root, "index.lock")),
        "otherWorktrees": worktrees(root, branch) if branch else [], "uncommitted": status(root),
        "remote": remote_head(root, branch) if branch else None,
        "notes": find(root, number), "possibleSecrets": possible_secrets(root, target)}
    result["onDefaultBranch"] = bool(branch) and branch == result["defaultBranch"]
    if target and result["headCommit"]:
        behind, ahead = git("rev-list", "--left-right", "--count", f"{target}...HEAD", cwd=root).out.split()
        merge_base = git_out("merge-base", target, "HEAD", cwd=root)
        authors = git("log", "--format=%an <%ae>", f"{target}..HEAD", cwd=root).out.splitlines()
        me = git_out("config", "user.email", cwd=root)
        result.update(
            ahead=int(ahead), behind=int(behind), mergeBase=merge_base, targetCommit=resolve(root, target),
            changedFiles=git("diff", "--name-only", merge_base, "HEAD", cwd=root).out.splitlines() if merge_base else [],
            commitsByOthers=sorted({author for author in authors if me and f"<{me}>" not in author}),
            conflicts=conflicts(root, target) if int(behind) else {"known": True, "files": []})
    return result


# --- Other writers ---

def snapshot(root):
    """What the skill has last seen: branch, commits, and every file that is not committed."""
    branch = git_out("branch", "--show-current", cwd=root)
    files = {entry["path"]: _hash_file(os.path.join(root, entry["path"])) for entry in status(root)}
    return {"branch": branch, "head": resolve(root, "HEAD"), "remote": remote_head(root, branch) if branch else None,
            "unfinished": unfinished(root), "files": files}


def compare(root, before, mine=()):
    """Everything that changed since the snapshot, other than the files the skill changed itself."""
    after, changes = snapshot(root), []
    if after["branch"] != before["branch"]:
        changes.append(f"The checked-out branch is now {after['branch'] or 'none'}, was {before['branch'] or 'none'}.")
    if after["head"] != before["head"]:
        changes.append(f"The latest local commit is now {str(after['head'])[:12]}, was {str(before['head'])[:12]}.")
    if (after["remote"] or {}).get("known") and (before["remote"] or {}).get("known") and after["remote"] != before["remote"]:
        changes.append(f"The latest commit on GitHub is now {str(after['remote']['commit'])[:12]}, was {str(before['remote']['commit'])[:12]}.")
    if after["unfinished"] != before["unfinished"]:
        changes.append(f"A {after['unfinished']} is in progress." if after["unfinished"] else f"The {before['unfinished']} was finished.")
    own = {os.path.normpath(path) for path in mine}
    files = sorted(path for path in before["files"].keys() | after["files"].keys()
                   if before["files"].get(path) != after["files"].get(path) and os.path.normpath(path) not in own)
    return {"unchanged": not changes and not files, "changes": changes, "files": files, "now": after}


def load_snapshot(path):
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError) as error:
        raise Problem(f"The snapshot {path} cannot be read: {error}")

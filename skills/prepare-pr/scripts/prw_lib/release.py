"""The release commit: prepare it, find an earlier one, and check the merged result."""
import os
import re

from . import notes, versions
from .util import Problem, git, git_out, read_text, resolve, show_file, write_atomic


def _safe(root, path):
    full = os.path.realpath(os.path.join(root, path))
    if not full.startswith(os.path.realpath(root) + os.sep):
        raise Problem(f"{path} is outside the repository.")
    return os.path.join(root, path)


def prepare(root, number, source, changelog, version=None, date=None, manifests=(), body=None):
    """Write the version and the changelog entry, and delete this PR's notes file. Does not commit."""
    changed, warnings = [], []
    found = notes.find(root, number)
    if found["state"] == "both, different":
        raise Problem(f"{notes.UNNUMBERED} and {notes.file_name(number)} both exist and differ. Decide which one counts.")
    text = body if body is not None else found["notes"]["body"] if found["file"] else None
    versioned = source != "none" and version is not None
    if changelog != "none" and not (text or "").strip():
        raise Problem(f"There are no notes for PR #{number}. Write them first.")
    if versioned and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date or ""):
        raise Problem("Give the date as YYYY-MM-DD.")

    writes = {}
    if versioned:
        path = versions.source_file(source)
        if path == "VERSION":
            full = _safe(root, path)
            old = read_text(full) if os.path.isfile(full) else "\n"
            writes[path] = version + ("\n" if old.endswith("\n") else "")
        elif path:
            writes[path] = versions.replace_version(path, read_text(_safe(root, path)), version)
        for name in manifests:
            writes[name] = versions.replace_version(name, read_text(_safe(root, name)), version)
    if changelog != "none":
        full = _safe(root, changelog)
        old = read_text(full) if os.path.isfile(full) else ""
        writes[changelog] = notes.insert_version(old, version, date, text) if versioned else notes.insert_unreleased(old, text)
        if versioned and re.search(r"^\[v?\d[^\]]*\]:\s", old, re.M):
            warnings.append(f"{changelog} has a list of links for versions at the end. Add one for {version}.")
    # Everything is computed before the first write, so that an error leaves no half-prepared release.
    for name, content in writes.items():
        write_atomic(_safe(root, name), content)
        changed.append(name)
    for name in {found["file"], notes.UNNUMBERED if found["state"].startswith("both") else None} - {None}:
        os.unlink(os.path.join(root, name))
        changed.append(name)
    return {"changed": changed, "version": version if versioned else None, "warnings": warnings}


def find_prepared(root, target, number, head="HEAD"):
    """The commit of an earlier run that deleted this PR's notes file, or None."""
    name = notes.file_name(number)
    found = git_out("log", "--diff-filter=D", "--no-renames", "--format=%H", f"{target}..{head}", "--", name, cwd=root)
    if not found:
        return None
    commit = found.splitlines()[0]
    before = {version.text for version in versions.heading_versions(_changelogs(root, commit + "^"))}
    after = [version.text for version in versions.heading_versions(_changelogs(root, commit)) if version.text not in before]
    subject = re.search(rf"({versions.PATTERN})", git_out("log", "-1", "--format=%s", commit, cwd=root) or "")
    version_file = (show_file(root, commit, "VERSION") or "").strip() or None
    if version_file == (show_file(root, commit + "^", "VERSION") or "").strip():
        version_file = None
    return {
        "commit": commit, "parent": git_out("rev-parse", commit + "^", cwd=root),
        "isLatest": commit == resolve(root, head),
        "version": version_file or (after[0] if after else subject.group(1) if subject else None),
        "onCurrentTarget": git("merge-base", "--is-ancestor", target, head, cwd=root, check=False).ok,
        "files": git("diff-tree", "--no-commit-id", "--name-status", "--no-renames", "-r", commit, cwd=root).out.splitlines(),
    }


def _changelogs(root, commit):
    names = git("ls-tree", "--name-only", commit, cwd=root, check=False).out.splitlines()
    return "\n".join(show_file(root, commit, name) or "" for name in names
                     if re.search(r"(?i)(change|history|release)", name) and name.endswith(".md") and not name.startswith("_PR"))


def check_commit(root, commit, number, allowed):
    """Whether a release commit contains only what belongs in it."""
    expected = {notes.file_name(number), *allowed}
    lines = git("diff-tree", "--no-commit-id", "--name-status", "--no-renames", "-r", commit, cwd=root).out.splitlines()
    names = {line.split("\t", 1)[1]: line.split("\t", 1)[0] for line in lines}
    foreign = sorted(name for name in names if re.fullmatch(r"_PR\d+_CHANGELOG\.md", name) and name != notes.file_name(number))
    return {"files": names, "unexpected": sorted(set(names) - expected), "otherNotesFiles": foreign,
            "notesFileDeleted": names.get(notes.file_name(number)) == "D"}


def verify(root, merged, tested, number, version=None, changelog=None, titles=()):
    """Compare the merged commit with the one CI tested. Anything wrong means: no tag and no release."""
    problems = []
    for name, commit in (("merged", merged), ("tested", tested)):
        if not resolve(root, commit):
            raise Problem(f"The {name} commit {commit} is not known here. Fetch it first.")
    trees = [git_out("rev-parse", f"{commit}^{{tree}}", cwd=root) for commit in (merged, tested)]
    difference = git("diff", "--name-only", "--no-renames", tested, merged, cwd=root).out.splitlines()
    if trees[0] != trees[1]:
        problems.append(f"The merged files differ from the files CI tested, in {len(difference)} files.")
    if show_file(root, merged, notes.file_name(number)) is not None:
        problems.append(f"{notes.file_name(number)} is still there.")
    if version:
        bare = versions.Version(version).bare
        if changelog and changelog != "none":
            count = sum(item.bare == bare for item in versions.heading_versions(show_file(root, merged, changelog)))
            if count != 1:
                problems.append(f"{changelog} contains {version} {count} times, expected once.")
        same = [title for title in titles if re.match(rf"\s*v?{re.escape(bare)}(?![\w.-])", title)]
        if same:
            problems.append(f"Another merged PR uses {version} too: {same[0]}")
        commit = git_out("rev-list", "-n1", f"refs/tags/{version}", cwd=root)
        if commit and commit != resolve(root, merged):
            problems.append(f"The tag {version} already exists and points to {commit[:12]}.")
    return {"ok": not problems, "problems": problems, "mergedTree": trees[0], "testedTree": trees[1], "differentFiles": difference[:50]}

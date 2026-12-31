#!/usr/bin/env python3
"""Make each skill folder complete: copy shared files into it and generate usage.txt.

A skill that combines others also gets their steps, from their SKILL.md.

    tools/build.py            write the generated files
    tools/build.py --check    only report files that are missing, different or left over
"""
import json
import os
import shutil
import stat
import sys

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "shared"))

SKILLS = {
    # Which shared instructions each skill needs. The documentation rules are in all of them,
    # so that prep-pr and merge-pr work without document-pr.
    "prep-pr": ["stacked.md", "checks.md", "ci.md", "copilot.md", "dependencies.md", "documentation.md", "installation.md", "recovery.md",
                "reviews.md", "settings.md", "situation.md", "t3-code.md", "versions.md"],
    "document-pr": ["batch.md", "stacked.md", "dependencies.md", "documentation.md", "installation.md", "settings.md", "situation.md", "t3-code.md", "versions.md"],
    "merge-pr": ["batch.md", "publication.md", "integration.md", "checks.md", "ci.md", "copilot.md", "dependencies.md", "documentation.md", "go-modules.md", "installation.md", "recovery.md",
                 "reviews.md", "settings.md", "situation.md", "stacked.md", "t3-code.md", "versions.md"],
}


def read(path):
    with open(path, "rb") as file:
        return file.read()


# A combined skill needs the shared instructions of its parts, and their steps, so that it works without them.
COMBINED = {skill: text["combines"] for skill, text in json.loads(read(os.path.join(ROOT, "shared/commands.json")))["skills"].items() if "combines" in text}
for skill, parts in COMBINED.items():
    SKILLS[skill] = sorted({name for part in parts for name in SKILLS[part]})

# Full releases prepare a release PR even if only merge-pr is installed.
COMBINED["merge-pr"] = ["prep-pr"]


def steps(skill, content):
    """The rules and steps from the SKILL.md of a skill as a file for the references folder of another one."""
    _, separator, body = content.decode("utf-8").replace("\r\n", "\n").partition("\n## Rules\n")
    if not separator:
        raise SystemExit(f"skills/{skill}/SKILL.md has no section Rules.")
    body = body.replace("[references/", "[").replace("](references/", "](")
    return f"# The rules and steps of {skill}\n\n`SKILL.md` says when to follow them, and what is different.\n\n## Rules\n{body}".encode()


def expected():
    """Every generated file as {path relative to the repository: content}."""
    from prw_lib import flags

    commands = json.loads(read(os.path.join(ROOT, "shared/commands.json")))
    version_bytes = read(os.path.join(ROOT, "VERSION"))
    version = version_bytes.decode("utf-8").strip()
    library = {}
    folder = os.path.join(ROOT, "shared/prw_lib")
    for name in sorted(os.listdir(folder)):
        if name.endswith(".py"):
            library[f"scripts/prw_lib/{name}"] = read(os.path.join(folder, name))
    library["scripts/prw.py"] = read(os.path.join(ROOT, "shared/prw.py"))
    library["scripts/prw_lib/data/VERSION"] = version_bytes
    library["scripts/prw_lib/data/commands.json"] = read(os.path.join(ROOT, "shared/commands.json"))
    library["scripts/prw_lib/data/pr.graphql"] = read(os.path.join(ROOT, "shared/pr.graphql"))
    library["scripts/prw_lib/data/ship-request.schema.json"] = read(os.path.join(ROOT, "schema/ship-request.schema.json"))
    files = {}
    for skill, references in SKILLS.items():
        for name, content in library.items():
            files[f"skills/{skill}/{name}"] = content
        for name in references:
            files[f"skills/{skill}/references/{name}"] = read(os.path.join(ROOT, "shared/references", name))
        for part in COMBINED.get(skill, ()):
            files[f"skills/{skill}/references/{part}.md"] = steps(part, read(os.path.join(ROOT, "skills", part, "SKILL.md")))
        files[f"skills/{skill}/usage.txt"] = flags.usage(skill, commands, version).encode()
    return files


def present():
    """Files in the folders that belong completely to this script."""
    found = set()
    for skill in SKILLS:
        for folder in ("scripts", "references"):
            for path, folders, names in os.walk(os.path.join(ROOT, "skills", skill, folder)):
                folders[:] = [name for name in folders if name != "__pycache__"]
                found.update(os.path.relpath(os.path.join(path, name), ROOT) for name in names if name != ".DS_Store")
    return found


def differences():
    files, problems = expected(), []
    for path, content in files.items():
        full = os.path.join(ROOT, path)
        if not os.path.isfile(full):
            problems.append(f"missing: {path}")
        elif read(full) != content:
            problems.append(f"out of date: {path}")
    problems += [f"left over: {path}" for path in sorted(present() - set(files))]
    return problems


def write():
    files = expected()
    for path in present() - set(files):
        os.unlink(os.path.join(ROOT, path))
    for path, content in files.items():
        full = os.path.join(ROOT, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        if not os.path.isfile(full) or read(full) != content:
            with open(full, "wb") as file:
                file.write(content)
        if path.endswith("scripts/prw.py"):
            os.chmod(full, os.stat(full).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    for skill in SKILLS:
        shutil.rmtree(os.path.join(ROOT, "skills", skill, "scripts/prw_lib/__pycache__"), ignore_errors=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        wrong = differences()
        print("\n".join(wrong) if wrong else "All generated files are up to date.")
        sys.exit(1 if wrong else 0)
    if sys.argv[1:]:
        sys.exit(__doc__)
    write()

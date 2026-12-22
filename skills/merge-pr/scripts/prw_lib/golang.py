"""Go: which packages a change affects, modules of a repository, and their tags."""
import json
import os
import re

from .util import Problem, git_out, git, run

PACKAGE_COMMANDS = ("test", "vet", "build")


def parse_command(argv):
    """(subcommand, flags, packages) of a go command whose packages are the last arguments, else None."""
    if len(argv) < 3 or os.path.basename(argv[0]) != "go" or argv[1] not in PACKAGE_COMMANDS:
        return None
    rest = argv[2:]
    if "-args" in rest or "--args" in rest:
        return None
    split = len(rest)
    while split > 0 and (rest[split - 1].startswith("./") or rest[split - 1] in (".", "...")):
        split -= 1
    return (argv[1], rest[:split], rest[split:]) if split < len(rest) else None


def _in_module(folder, package):
    """Whether `./...` in this folder includes these packages. It leaves out other modules and some folders."""
    path = os.path.normpath(package[:-4] if package.endswith("/...") else package)
    parts = [] if path == "." else path.split(os.sep)
    if any(part.startswith((".", "_")) or part in ("vendor", "testdata") or "..." in part for part in parts):
        return False
    return os.path.isdir(os.path.join(folder, path)) and not any(
        os.path.exists(os.path.join(folder, *parts[:count], "go.mod")) for count in range(1, len(parts) + 1))


def covers(wide, narrow, folder):
    """Whether a go command for all packages also covers another one with the same options in the same folder."""
    first, second = parse_command(wide), parse_command(narrow)
    return bool(first and second and first[:2] == second[:2] and first[2] == ["./..."]
                and all(_in_module(folder, package) for package in second[2]))


def affected_packages(root, cwd, paths):
    """Packages of the module in `cwd` that depend on the changed paths, or None if that is uncertain."""
    for path in paths:
        if not path.endswith(".go") and "/testdata/" not in "/" + path:
            return None
    folder = os.path.join(root, cwd)
    result = run(["go", "list", "-e", "-deps", "-test", "-json=ImportPath,Dir,Deps,ForTest,Standard,DepOnly,Error", "./..."],
                 cwd=folder, timeout=120)
    if not result.ok:
        return None
    packages, decoder, position, text = [], json.JSONDecoder(), 0, result.out
    while position < len(text):
        while position < len(text) and text[position].isspace():
            position += 1
        if position >= len(text):
            break
        item, position = decoder.raw_decode(text, position)
        packages.append(item)
    if any(item.get("Error") for item in packages):
        return None

    real_root = os.path.realpath(root)
    by_folder = {}
    for item in packages:
        if not item.get("Standard") and item.get("Dir"):
            real = os.path.realpath(item["Dir"])
            if real == real_root or real.startswith(real_root + os.sep):
                by_folder.setdefault(os.path.relpath(real, real_root), set()).add(item["ImportPath"].split(" ")[0])
    targets = {item["ImportPath"]: item for item in packages
               if not item.get("DepOnly") and not item.get("ForTest") and not item["ImportPath"].endswith(".test")}

    touched = set()
    for path in paths:
        parent = os.path.dirname(path)
        if "/testdata/" in "/" + path:
            parent = ("/" + path).split("/testdata/")[0].lstrip("/")
        names = by_folder.get(parent or ".")
        if not names:
            return None  # a new or removed package, or a file outside of any package
        touched |= names

    affected = set()
    for name in targets:
        reached = {name}
        for item in packages:
            if item["ImportPath"] in (name, name + ".test") or item.get("ForTest") == name:
                reached.update(dependency.split(" ")[0] for dependency in item.get("Deps") or [])
        if reached & touched:
            affected.add(name)
    prefix = os.path.realpath(folder)
    return sorted("./" + os.path.relpath(os.path.realpath(targets[name]["Dir"]), prefix).replace(os.sep, "/")
                  if os.path.realpath(targets[name]["Dir"]) != prefix else "." for name in affected)


def _module_path(text):
    match = re.search(r'^module\s+"?([^\s"]+)"?', text, re.M)
    return match.group(1) if match else None


def _only_pins_tools(root, folder, text, nested):
    """True, False, or None if it is unclear."""
    names = [name for name in git("ls-files", "-z", "--", folder, cwd=root).out.split("\0") if name.endswith(".go")]
    inside = "" if folder == "." else folder + "/"
    names = [name for name in names if not any(name.startswith(other + "/") for other in nested if other != "." and other.startswith(inside) and other != folder)]
    has_tools = bool(re.search(r"^tool\s", text, re.M))
    if not names:
        return True if has_tools else None
    for name in names:
        with open(os.path.join(root, name), encoding="utf-8", errors="replace") as file:
            head = file.read()
        if not re.search(r"^//go:build\s+(tools|ignore)\s*$", head, re.M):
            return False
    return True


def modules(root):
    """All modules of the repository, and which of them get a tag."""
    listed = [name for name in git("ls-files", "-z", "--", "go.mod", "**/go.mod", cwd=root).out.split("\0") if name]
    folders = sorted({os.path.dirname(name) or "." for name in listed
                      if not {"testdata", "vendor"} & set(name.split("/"))})
    work_file = os.path.join(root, "go.work")
    in_work = None
    if os.path.isfile(work_file):
        with open(work_file, encoding="utf-8") as file:
            content = re.sub(r"//.*", "", file.read())
        in_work = set()
        for block in re.findall(r"^use\s*\((.*?)\)", content, re.M | re.S) + re.findall(r"^use\s+([^(\s]+)\s*$", content, re.M):
            in_work.update(os.path.normpath(item.strip('"')) for item in block.split())
    result = []
    for folder in folders:
        with open(os.path.join(root, folder, "go.mod"), encoding="utf-8") as file:
            text = file.read()
        tools = _only_pins_tools(root, folder, text, folders)
        released, why = True, None
        if tools:
            released, why = False, "It only pins tools."
        elif tools is None:
            released, why = None, "It contains no Go files and no tools. Is it released?"
        elif in_work is not None and folder not in in_work:
            released, why = None, "It is not listed in go.work. Is it released?"
        result.append({"path": _module_path(text), "folder": folder, "released": released, "why": why})
    return result


def tag_prefix(module, folder):
    """Folder part of a tag. A major version suffix such as /v2 is never part of it."""
    if folder == ".":
        return ""
    suffix = re.search(r"/(v[2-9]|v[1-9][0-9]+)$", module or "")
    if suffix:
        if folder == suffix.group(1):
            return ""
        if folder.endswith(suffix.group(0)):
            folder = folder[:-len(suffix.group(0))]
    return folder + "/"


def tags(root, version, only=()):
    """Tags for a release of all modules in lockstep, with everything that speaks against creating them."""
    match = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)(-[0-9A-Za-z.-]+)?", version)
    if not match:
        raise Problem(f"{version} is not a Go version. Go needs vMAJOR.MINOR.PATCH.")
    major = int(match.group(1))
    found = modules(root)
    result, problems, questions = [], [], []
    for module in found:
        released = module["released"]
        if module["folder"] in only:
            released = True
        if released is None:
            questions.append(f"{module['folder']}: {module['why']}")
        if not released:
            continue
        suffix = re.search(r"(?:/|\.)v([1-9][0-9]*)$", module["path"] or "")
        declared = int(suffix.group(1)) if suffix else None
        if declared is not None and declared < 2 and not (module["path"] or "").startswith("gopkg.in/"):
            declared = None
        if (major >= 2 and declared != major) or (major < 2 and declared is not None and declared >= 2):
            expected = f"end in /v{major}" if major >= 2 else "have no version suffix"
            problems.append(f"The module {module['path']} in {module['folder']} does not fit {version}: its path must {expected}.")
        result.append({"tag": tag_prefix(module["path"], module["folder"]) + version, "module": module["path"], "folder": module["folder"]})
    names = [item["tag"] for item in result]
    for name in sorted({name for name in names if names.count(name) > 1}):
        problems.append(f"Two modules need the same tag {name}.")
    for item in result:
        item["localCommit"] = git_out("rev-list", "-n1", "refs/tags/" + item["tag"], cwd=root)
    skipped = [module for module in found if module["released"] is False and module["folder"] not in only]
    return {"version": version, "tags": result, "skipped": skipped, "questions": questions, "problems": problems,
            "rootTag": version if version in names else None, "moreThanThree": len(result) > 3}

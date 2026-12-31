"""The release notes file of a PR, and its way into the changelog."""
import json
import os
import re

from .util import Problem, git, git_out, inside, markdown_headings, read_text, resolve, show_file
from .versions import PATTERN, STEPS, Version

UNNUMBERED = "_PR_CHANGELOG.md"
HEADER = re.compile(r"^<!--\s*ship-request:\s*(\{.*\})\s*-->[ \t]*\r?\n?", re.M)


def file_name(number=None):
    return f"_PR{number}_CHANGELOG.md" if number else UNNUMBERED


def header(bump=None, reason=None, version=None):
    data = {"version": version} if version else {"bump": bump, "reason": reason or ""}
    # `>` is escaped, so that no reason can end the HTML comment early.
    text = json.dumps(data, ensure_ascii=False).replace(">", "\\u003e")
    return f"<!-- ship-request: {text} -->\n"


def parse(text):
    """The invisible line and the visible notes of a file."""
    match = HEADER.search(text)
    data, problem = {}, None
    if match:
        try:
            data = json.loads(match.group(1))
        except ValueError:
            problem = "The invisible line with the version step is damaged."
        if data and "version" in data:
            if not isinstance(data["version"], str) or not re.fullmatch(PATTERN, data["version"]):
                problem, data = f"Unknown version {data['version']!r} in the invisible line.", {}
        elif data and data.get("bump") not in STEPS:
            problem, data = f"Unknown version step {data.get('bump')!r} in the invisible line.", {}
    visible = HEADER.sub("", text)
    title = re.search(r"^##\s+(Unreleased.*)$", visible, re.M | re.I)
    body = re.sub(r"\A\s*^##\s+\[?Unreleased.*$\n?", "", visible, count=1, flags=re.M | re.I).strip("\n")
    return {"bump": data.get("bump"), "reason": data.get("reason"), "version": data.get("version"),
            "title": title.group(1) if title else None, "body": body, "problem": problem}


def find(root, number=None, target=None):
    """Which notes files of this PR exist, and whether the rename still has to be finished."""
    path, plain = os.path.join(root, file_name(number)), os.path.join(root, UNNUMBERED)
    base = git_out("merge-base", target, "HEAD", cwd=root) if target else None
    names = {UNNUMBERED, file_name(number)}
    inherited = sorted(name for name in names if base and show_file(root, base, name) is not None)
    result = {"expected": file_name(number), "file": None, "state": "missing", "others": [], "inherited": inherited}
    result["others"] = sorted(name for name in os.listdir(root)
                              if re.fullmatch(r"_PR\d+_CHANGELOG\.md", name) and name != file_name(number))
    if file_name(number) in inherited:
        result["state"] = "inherited"
        return result
    has_plain = UNNUMBERED not in inherited and os.path.isfile(plain)
    if number and os.path.isfile(path) and has_plain:
        same = parse(read_text(inside(root, file_name(number)))) == parse(read_text(inside(root, UNNUMBERED)))
        result.update(file=file_name(number), state="both, identical" if same else "both, different")
    elif os.path.isfile(path):
        result.update(file=file_name(number), state="ready")
    elif number and has_plain:
        result.update(file=UNNUMBERED, state="rename needed")
    if result["file"]:
        result["notes"] = parse(read_text(inside(root, result["file"])))
    return result


def set_header(path, bump=None, reason=None, version=None):
    text = read_text(path) if os.path.isfile(path) else ""
    if bump and bump not in STEPS:
        raise Problem(f"The step must be one of {', '.join(STEPS)}.")
    if version:
        Version(version)
    return header(bump, reason, version) + HEADER.sub("", text) if (bump or version) else HEADER.sub("", text)


# --- Changelog ---

def _version_in(title):
    match = re.match(rf"\[?({PATTERN})(?![\w.])\]?", title)
    return match.group(1) if match else None


def _next_link(address, old, version):
    """The link of the new heading, made from the one of the latest version. Empty if it does not name that version."""
    before, after = Version(old).bare, Version(version).bare
    compared = re.fullmatch(r"(.*/compare/).+?(\.{2,3})([^/]*)", address)
    if compared and before in compared.group(3):
        start, dots, latest = compared.groups()
        return f"({start}{latest}{dots}{latest.replace(before, after)})"
    return f"({address.replace(before, after)})" if before in address and not compared else ""


def heading(text, version, date):
    """A heading in the style of the latest one."""
    for _, _, level, title in markdown_headings(text or ""):
        old = _version_in(title)
        if not old:
            continue
        number = ("v" if old.startswith("v") else "") + Version(version).bare
        bracket = title.startswith("[")
        rest, link = title[len(old) + (2 if bracket else 0):], ""
        address = re.match(r"\((\w+://[^)\s]+)\)", rest) if bracket else None
        if address:
            rest, link = rest[address.end():], _next_link(address.group(1), old, version)
        if rest and not re.search(r"\d{4}-\d{2}-\d{2}", rest):
            break
        rest = re.sub(r"\d{4}-\d{2}-\d{2}.*", date, rest) + (")" if re.search(r"\(\d{4}-\d{2}-\d{2}\)", rest) else "")
        return level, "#" * level + " " + (f"[{number}]" if bracket else number) + link + rest
    return 2, f"## [{version}] - {date}"


def _shift(body, level):
    """Notes use ### for categories, which fits below a ## heading. Adapt them to another level."""
    change = level - 2
    if not change:
        return body
    lines = []
    for start, end, depth, title in reversed(markdown_headings(body + "\n")):
        body = body[:start] + "#" * max(1, depth + change) + " " + title + "\n" + body[end:]
    lines.append(body)
    return "".join(lines).rstrip("\n")


def _section_end(text, headings, index):
    level = headings[index][2]
    for start, _, depth, _ in headings[index + 1:]:
        if depth <= level:
            return start
    links = re.search(r"^\[[^\]]+\]:\s", text[headings[index][1]:], re.M)  # link list at the end of the file
    return headings[index][1] + links.start() if links else len(text)


def insert_version(text, version, date, body):
    """The changelog with a new version above the latest one and below `Unreleased`."""
    text = text if text else "# Changelog\n"
    headings = markdown_headings(text)
    if any(_version_in(title) and Version(_version_in(title)).bare == Version(version).bare for _, _, _, title in headings):
        raise Problem(f"The changelog already contains {version}.")
    level, line = heading(text, version, date)
    entry = line + "\n\n" + _shift(body.strip("\n"), level) + "\n"
    position = next((start for start, _, _, title in headings if _version_in(title)), None)
    if position is None:
        unreleased = next((index for index, item in enumerate(headings) if re.match(r"\[?unreleased", item[3], re.I)), None)
        position = _section_end(text, headings, unreleased) if unreleased is not None else len(text)
        links = re.search(r"^\[[^\]]+\]:\s", text, re.M)
        if unreleased is None and links:
            position = links.start()
    before, after = text[:position].rstrip("\n"), text[position:].lstrip("\n")
    return before + "\n\n" + entry + ("\n" + after if after else "")


def insert_unreleased(text, body):
    """The changelog with the notes added below `Unreleased`, sorted into its existing categories."""
    text = text if text else "# Changelog\n"
    headings = markdown_headings(text)
    index = next((index for index, item in enumerate(headings) if re.match(r"\[?unreleased", item[3], re.I)), None)
    if index is None:
        position = next((start for start, _, _, title in headings if _version_in(title)), None)
        level = next((depth for _, _, depth, title in headings if _version_in(title)), 2)
        links = re.search(r"^\[[^\]]+\]:\s", text, re.M)
        position = position if position is not None else links.start() if links else len(text)
        before, after = text[:position].rstrip("\n"), text[position:].lstrip("\n")
        return before + "\n\n" + "#" * level + " [Unreleased]\n\n" + _shift(body.strip("\n"), level) + "\n" + ("\n" + after if after else "")

    level, start, end = headings[index][2], headings[index][1], _section_end(text, headings, index)
    section = text[start:end].strip("\n")
    for title, content in _categories(_shift(body.strip("\n"), level)):
        inner = markdown_headings(section + "\n")
        place = next((position for position, item in enumerate(inner) if title and item[3].lower() == title.lower()), None)
        if place is None:
            block = ("#" * (level + 1) + f" {title}\n\n" if title else "") + content
            section = (section + "\n\n" if section else "") + block
        else:
            stop = inner[place + 1][0] if place + 1 < len(inner) else len(section)
            head, tail = section[:stop].rstrip("\n"), section[stop:].lstrip("\n")
            section = head + ("\n" if content.startswith(("-", "*")) else "\n\n") + content + ("\n\n" + tail if tail else "")
    after = text[end:].lstrip("\n")
    return text[:start] + "\n" + section.strip("\n") + "\n" + ("\n" + after if after else "")


def _categories(body):
    headings = markdown_headings(body + "\n")
    if not headings:
        return [(None, body)]
    top = min(item[2] for item in headings)
    tops = [item for item in headings if item[2] == top]
    parts = [(None, body[:tops[0][0]].strip("\n"))] if body[:tops[0][0]].strip() else []
    for position, item in enumerate(tops):
        stop = tops[position + 1][0] if position + 1 < len(tops) else len(body)
        parts.append((item[3], body[item[1]:stop].strip("\n")))
    return parts


def section(text, version):
    """The notes of one version, for the GitHub release."""
    headings = markdown_headings(text or "")
    for index, (_, end, _, title) in enumerate(headings):
        if _version_in(title) and Version(_version_in(title)).bare == Version(version).bare:
            return text[end:_section_end(text, headings, index)].strip("\n") + "\n"
    return None


def effective_changelog(root, ref, setting):
    """`auto` is CHANGELOG.md if it exists. Otherwise the user has to be asked once: None."""
    if setting != "auto":
        return setting
    exists = os.path.isfile(os.path.join(root, "CHANGELOG.md")) or (
        ref and git_out("cat-file", "-e", f"{ref}:CHANGELOG.md", cwd=root) is not None)
    return "CHANGELOG.md" if exists else None


def pending(root, commit, number):
    """Only retain notes that can be consumed later."""
    name = file_name(number)
    mode = git("ls-tree", commit, "--", name, cwd=root).out
    if number < 1 or not mode.startswith("100"):
        raise Problem(f"{name} must be a tracked regular file.")
    text = show_file(root, commit, name)
    item = parse(text)
    if (item["problem"] or not item["body"].strip() or len(HEADER.findall(text)) != 1
            or bool(item["bump"]) == bool(item["version"])):
        raise Problem(f"Check the notes and version request in {name}.")
    return item


def batch(root, target, collect=False, check_draft=False):
    """Turn a snapshot of numbered notes into the ordinary notes of one release PR."""
    commit = resolve(root, target) if target else None
    if not commit:
        raise Problem("Fetch the release target first.")
    files = git("ls-tree", "--name-only", "-z", commit, cwd=root).out.split("\0")
    selected = {}
    for name in files:
        match = re.fullmatch(r"_PR([1-9][0-9]*)_CHANGELOG\.md", name)
        if match:
            number = int(match[1])
            selected[number] = pending(root, commit, number)
    if not selected:
        raise Problem("No numbered notes await release on this target.")
    exact = {item["version"] for item in selected.values() if item["version"]}
    if len({Version(value).bare for value in exact}) > 1:
        raise Problem("The notes request different exact versions. Resolve them before collecting.")
    bump = next((step for step in STEPS if any(item["bump"] == step for item in selected.values())), None)
    numbers = sorted(selected)
    version = min(exact, default=None)
    result = {"commit": commit, "prs": numbers, "bump": bump, "version": version}
    if collect or check_draft:
        branch = git_out("branch", "--show-current", cwd=root)
        if not branch or branch == target.removeprefix("origin/") or resolve(root, "HEAD") != commit or (collect and git("status", "--porcelain", cwd=root).out):
            raise Problem("Collect on a clean release branch at the fetched target.")
        path = os.path.join(root, UNNUMBERED)
        if check_draft:
            expected = {" D " + file_name(n) for n in numbers} | {"?? " + UNNUMBERED}
            changes = git("status", "--porcelain", "-z", "--untracked-files=all", cwd=root).out
            if set(changes.split("\0")[:-1]) != expected or os.path.islink(path) or not os.path.isfile(path):
                raise Problem("Expected only the combined notes and the removal of the planned numbered notes.")
            text = read_text(path)
            draft = parse(text)
            if (draft["problem"] or not draft["body"].strip() or len(HEADER.findall(text)) != 1
                    or draft["version"] != version or draft["bump"] != (None if version else bump)):
                raise Problem("Check the combined notes and their version request against the batch plan.")
            return result
        if os.path.lexists(path):
            raise Problem("An unnumbered notes file already exists.")
        body = "\n\n".join(f"### PR #{n}\n\n{_shift(selected[n]['body'], 3)}" for n in numbers)
        paths = [inside(root, file_name(n)) for n in numbers]
        for filename in paths:
            expected = show_file(root, commit, os.path.basename(filename)).replace("\r\n", "\n")
            if os.path.islink(filename) or not os.path.isfile(filename) or read_text(filename).replace("\r\n", "\n") != expected:
                raise Problem("Check out the exact target contents of all numbered notes first.")
        with open(path, "x", encoding="utf-8") as file:
            file.write(header(bump, "Combined PR notes", version) + "## Unreleased\n\n" + body + "\n")
        for filename in paths:
            os.unlink(filename)
    return result

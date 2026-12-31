"""Command-line flags of the skills, and the text that --help and --skill-version print."""
import json
import os
import re

from . import naming, settings
from .util import DATA, Problem, did_you_mean, load_data, read_text

MODES = ("help", "skill-version", "install", "doctor", "config", "dry-run")
VERSION_FLAGS = ("version", "bump")
SCHEDULING = ("reviews.execution", "reviews.maxParallel")  # a limit for the whole run, also in a part that has no flag for it


def _words(value):
    if isinstance(value, bool):
        return "on" if value else "off"
    return str(value)


def parts_of(skill, commands=None):
    """The skills that a combined skill runs one after the other. Empty for any other skill."""
    return (commands or load_data("commands.json"))["skills"][skill].get("combines", [])


def flags_of(skill, commands=None):
    commands = commands or load_data("commands.json")
    if skill not in commands["skills"]:
        raise Problem(f"Unknown skill {skill}." + did_you_mean(skill, commands["skills"]))
    # A skill that combines others has their flags, except those that make no sense in it.
    names, without = {skill, *parts_of(skill, commands)}, commands["skills"][skill].get("without", [])
    own = [flag for flag in commands["flags"] if names & set(flag.get("skills", [])) and flag["name"] not in without]
    return own, [flag for flag in commands["flags"] if flag.get("common")]


def skill_version():
    """The bundled version of the skills."""
    return read_text(os.path.join(DATA, "VERSION")).strip()


def version_text(skill):
    """The text that --skill-version prints."""
    flags_of(skill)
    return f"{skill} {skill_version()}\n"


def usage(skill, commands=None, version=None):
    """The complete text of --help. Built-in defaults only, no settings are read."""
    commands = commands or load_data("commands.json")
    own, common = flags_of(skill, commands)
    text = commands["skills"][skill]
    ver = version if version is not None else skill_version()
    column = 33

    def entry(label, lines):
        first = f"  {label}".ljust(column) + lines[0]
        return [first] + [" " * column + line for line in lines[1:]]

    def flag_lines(flag):
        label = "--[no-]" + flag["name"] if flag.get("negatable") else "--" + flag["name"]
        if "value" in flag:
            label += " " + flag["value"]
        default = _words(flag.get("default"))
        return entry(label, [line.replace("{default}", default) for line in flag["help"]])

    summary = list(text["summary"])
    if ver and summary and summary[0].startswith(skill + " - "):
        summary[0] = f"{skill} {ver}" + summary[0][len(skill):]
    lines = [*summary, "", "Usage:", "  " + text["usage"], ""]
    if text["pr"]:
        lines += [*entry("<number>|<url>", text["pr"]), ""]
    lines.append("Flags:")
    for flag in own:
        lines += flag_lines(flag)
    lines += ["", "Flags of all four skills:"]
    for flag in common:
        lines += flag_lines(flag)
    lines += ["", "Defaults are the built-in ones. Your settings can change them: see --config.", *text.get("notes", [])]
    lines += ["", "Examples:", *("  " + example for example in text["examples"])]
    lines += ["", "A normal run can:"]
    for effect in text["effects"]:
        lines += ["  - " + effect[0], *("    " + line for line in effect[1:])]
    lines += text["limits"]
    return "\n".join(lines) + "\n"


def parse_pr(text):
    """A PR as {"number", "repository"}, or None. The repository is set only for a URL."""
    match = re.fullmatch(r"#?([1-9][0-9]*)", text)
    if match:
        return {"number": int(match.group(1)), "repository": None}
    match = re.fullmatch(r"https?://github\.com/([\w.-]+/[\w.-]+)/pull/([1-9][0-9]*)(?:[/?#].*)?", text)
    if match:
        return {"number": int(match.group(2)), "repository": match.group(1)}
    return None


def _convert(flag, text):
    if flag["type"] in ("pr", "dependency"):
        pr = parse_pr(text)
        if pr:
            return pr
        if flag["type"] == "dependency":
            match = re.fullmatch(r"(?:t3-thread://v2/([\w-]+)/)?([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}|mcp:launch:[0-9a-fA-F]+)", text)
            if match:
                return {"threadId": match[2], **({"environmentId": match[1]} if match[1] else {})}
        raise Problem(f"--{flag['name']} needs {flag['value']}.")
    if flag["type"] == "integer":
        if not re.fullmatch(r"[0-9]+", text):
            raise Problem(f"--{flag['name']} needs a whole number, not {text!r}.")
        return int(text)
    if flag["type"] == "enum" and text not in flag["values"]:
        raise Problem(f"--{flag['name']} can be {', '.join(flag['values'])}, not {text!r}."
                      + did_you_mean(text, flag["values"]))
    if not text:
        raise Problem(f"--{flag['name']} needs a value.")
    return text


def _settings_for(flag, value):
    for path, rule in flag.get("sets", {}).items():
        if rule == "$value":
            if value is not None:
                yield path, value
        else:
            key = str(value).lower() if isinstance(value, bool) else str(value)
            yield path, rule[key] if key in rule else rule["*"]


def parse(skill, arguments):
    """Read the arguments of a skill call. --help and --skill-version win over everything, valid or not."""
    commands = load_data("commands.json")
    own, common = flags_of(skill, commands)
    takes_pr, parts = bool(commands["skills"][skill]["pr"]), parts_of(skill, commands)
    result = {"skill": skill, "mode": "run", "pr": None, "options": {}, "overrides": [], "given": []}
    if parts:
        result["arguments"] = {part: [] for part in parts}  # what each part of a combined skill gets
    if "--help" in arguments:
        result["mode"] = "help"
        return result
    if "--skill-version" in arguments:
        result["mode"] = "skill-version"
        return result

    known = {}
    for flag in own + common:
        known["--" + flag["name"]] = (flag, True)
        if flag.get("negatable"):
            known["--no-" + flag["name"]] = (flag, False)

    merge_flags = []
    modes, index, limits = [], 0, {part: [] for part in parts}
    while index < len(arguments):
        start, argument = index, arguments[index]
        index += 1
        if not argument.startswith("--"):
            pr = parse_pr(argument)
            if not pr:
                raise Problem(f"Unexpected argument {argument!r}. " + (
                    "Expected a PR number, a PR URL or a flag." if takes_pr else "Expected a flag."))
            if not takes_pr:
                raise Problem(f"{naming.own_name(skill)} works on the current branch and takes no PR number.")
            if skill == "merge-pr":
                result.setdefault("queue", []).append(pr)
                continue
            if result["pr"]:
                raise Problem("Give only one PR.")
            result["pr"] = pr
            continue

        name, separator, value = argument.partition("=")
        if name not in known:
            raise Problem(f"{naming.own_name(skill)} has no flag {name}." + did_you_mean(name, known))
        flag, positive = known[name]
        if flag["type"] == "boolean":
            if separator:
                raise Problem(f"{name} takes no value.")
            value = positive
        elif flag.get("optional") and not separator and (index == len(arguments) or arguments[index].startswith("--")):
            value = None
        else:
            if not separator:
                if index >= len(arguments) or arguments[index].startswith("--"):
                    raise Problem(f"{name} needs a value: {name} {flag['value']}")
                value, index = arguments[index], index + 1
            if flag["type"] != "setting":
                value = _convert(flag, value)

        if flag["name"] in result["given"] and not flag.get("repeat"):
            raise Problem(f"--{flag['name']} is given twice.")
        for other in flag.get("conflicts", []):
            if other in result["given"]:
                raise Problem(f"--{flag['name']} and --{other} cannot be used together.")
        result["given"].append(flag["name"])
        if skill == "merge-pr":
            merge_flags.append((flag["name"], arguments[start:index]))
        for part in parts:
            if part == "prep-pr" and flag["name"] in VERSION_FLAGS and "--full-release" in arguments:
                continue  # The request applies to the final release, not to the feature.
            if flag.get("common") or part in flag["skills"]:
                result["arguments"][part] += arguments[start:index]
            else:
                for path, setting in _settings_for(flag, value):
                    if path in SCHEDULING:
                        limits[part] += ["--set", f"{path}={json.dumps(setting)}"]

        if flag["name"] in MODES:
            modes.append(flag["name"])
        elif flag["type"] == "setting":
            path, separator, raw = value.partition("=")
            if not separator or not path:
                raise Problem("--set needs <setting>=<value>, such as --set reviews.autoFix=false.")
            result["overrides"].append({"path": path, "raw": raw, "flag": "--set"})
        elif flag.get("sets"):
            for path, setting in _settings_for(flag, value):
                result["overrides"].append({"path": path, "value": setting, "flag": name})
        elif flag.get("repeat"):
            result["options"].setdefault(flag["name"], []).append(value)
        else:
            result["options"][flag["name"]] = value
    for part in parts:
        result["arguments"][part] += limits[part]  # last, so that they win over --set there too, like the flags they stand for
    if len(modes) > 1:
        raise Problem("Use only one of " + ", ".join("--" + mode for mode in modes) + ".")
    if modes:
        result["mode"] = modes[0]
    if result["pr"] and result["options"].get("batch"):
        raise Problem("--batch collects merged notes and takes no PR number.")
    if skill in ("merge-pr", "prep-and-merge-pr"):
        _route_merges(result, merge_flags)
    if "prefix" in result["options"]:
        if result["mode"] != "install":
            raise Problem("--prefix only works together with --install.")
        if result["options"]["prefix"]:
            result["options"]["prefix"] = naming.check_prefix(result["options"]["prefix"])
    # Named review flags take precedence over --set, even when given first.
    result["overrides"].sort(key=lambda item: item["flag"] != "--set" and item["path"].startswith("reviews."))
    if result["options"].get("quick"):
        explicit, _ = settings._override_tree(result["overrides"])
        if settings.get(explicit, "reviews.gstackReview.level") in ("deep", "all"):
            raise Problem("--quick cannot be used together with deep or all reviews.")
    return result


def _route_merges(result, flags):
    """Expand ordered merges into ordinary, independently resumable single-PR calls."""
    options = result["options"]
    queue = result.get("queue", [])
    numbers = [pr["number"] for pr in queue]
    if len(set(numbers)) != len(numbers):
        raise Problem("Give each PR only once, in merge order.")
    if len(queue) == 1:
        result["pr"] = result.pop("queue")[0]
    dependencies = ("after", "after-release")
    if any(item.get("number") in numbers for key in dependencies for item in options.get(key, [])):
        raise Problem("A PR cannot depend on itself or a later PR in the list.")

    release = next((name for name in ("quick-release", "full-release") if options.get(name)), None)
    combined = "arguments" in result
    standalone = bool(release) and not numbers and not combined
    if standalone and any(key in options for key in dependencies):
        raise Problem("Give the PR to merge when combining a release with --after or --after-release.")
    if standalone and release == "quick-release" and ("bump" in options or "version" in options):
        raise Problem("A testing deployment has no version. Give a PR to record a version request.")
    if len(numbers) > 1 and "version" in options and release != "full-release":
        raise Problem("An exact --version needs one PR or --full-release.")
    publication = ("mergePr.tag", "mergePr.release")
    if release or options.get("defer-release"):
        explicit, _ = settings._override_tree(result["overrides"])
        if release != "full-release" and any(settings.get(explicit, path) == "always"
                                             for path in publication):
            raise Problem("Deferred changes cannot be tagged or published. Use --full-release.")
        if release == "full-release" and any(settings.get(explicit, path) == "never"
                                             for path in publication):
            raise Problem("--full-release requires both tagging and publication.")
        flag = "--" + (release or "defer-release")
        publishing = standalone and release == "full-release"
        result["overrides"].append({"path": "mergePr.deferRelease", "value": not publishing, "flag": flag})
        if publishing:
            result["overrides"].append({"path": "mergePr.versionPerPr", "value": True, "flag": flag})
        if combined:
            result["arguments"]["prep-pr"] += ["--set", "mergePr.deferRelease=true"]
            return
    if not release and len(numbers) < 2:
        return

    # Only the first PR takes external dependencies. The rest inherit them transitively.
    common = [arg for name, args in flags if name not in (*dependencies, "quick-release", "full-release") for arg in args]
    first = [arg for name, args in flags if name in dependencies for arg in args]
    feature = common
    if release:
        result["releaseOnly"] = not numbers
        if release == "full-release":
            result["releaseArguments"] = common + ["--set", "mergePr.deferRelease=false", "--set", "mergePr.versionPerPr=true"]
        final_only = ("tag", "release", *VERSION_FLAGS) if release == "full-release" else ()
        feature = [arg for name, args in flags if name not in (*dependencies, release, *final_only)
                   for arg in args] + ["--defer-release"]
        # A --set object can contain publication decisions as well as other merge settings.
        if release == "full-release" and any(settings.get(explicit, path) == "always" for path in publication):
            feature += ["--tag", "never", "--release", "never"]
    result["merges"] = [[str(number), *feature, *(["--after", str(numbers[i - 1])] if i else first)]
                        for i, number in enumerate(numbers)]

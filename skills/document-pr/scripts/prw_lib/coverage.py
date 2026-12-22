"""Coverage of the changed lines, from the report of the project's own coverage tool."""
import os
import re

from .util import Problem, git, git_out, patch, read_text


# Languages whose tests can measure coverage.
SOURCE = {".go", ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue", ".svelte", ".rs", ".java", ".kt", ".scala", ".rb", ".php",
          ".cs", ".swift", ".c", ".cc", ".cpp", ".zig", ".ex", ".dart"}
TESTS = re.compile(r"(^|/)(tests?|__tests__|testdata|spec)/|_test\.\w+$|[._-](test|spec)\.\w+$|(^|/)(test_[^/]*|conftest)\.py$|\.d\.ts$")


def _can_be_measured(root, path):
    if os.path.splitext(path)[1] not in SOURCE or TESTS.search(path):
        return False
    # A Go profile has no entry for a file that only declares types or constants.
    return not path.endswith(".go") or bool(re.search(r"^func ", read_text(os.path.join(root, path)), re.M))


def changed_lines(root, target):
    """Added and changed lines per file, compared with the merge base. Includes uncommitted changes."""
    base = git_out("merge-base", target, "HEAD", cwd=root)
    if not base:
        raise Problem(f"There is no common commit with {target}.")
    result, path = {}, None
    for line in patch(root, base, renames=False).splitlines():
        if line.startswith("+++ "):
            path = line[6:].rstrip("\t") if line.startswith("+++ b/") else None
        elif line.startswith("@@") and path:
            start, count = re.search(r"\+(\d+)(?:,(\d+))?", line).groups()
            result.setdefault(path, set()).update(range(int(start), int(start) + int(count if count is not None else 1)))
    for name in git("ls-files", "-z", "--others", "--exclude-standard", cwd=root).out.split("\0"):
        full = os.path.join(root, name)
        if os.path.isfile(full):  # not a nested repository or a link that leads nowhere
            with open(full, encoding="utf-8", errors="replace") as file:
                result[name] = set(range(1, len(file.readlines()) + 1))
    return result


def _go(root, text):
    """Lines of a Go profile. Import paths are mapped to files through the module paths."""
    modules = []
    for name in git("ls-files", "--cached", "--others", "--exclude-standard", "--", "go.mod", "**/go.mod", cwd=root).out.splitlines():
        match = re.search(r'^module\s+"?([^\s"]+)', read_text(os.path.join(root, name)), re.M)
        if match:
            modules.append((match.group(1), os.path.dirname(name)))
    modules.sort(key=lambda item: -len(item[0]))
    lines = {}
    for row in text.splitlines()[1:]:
        match = re.fullmatch(r"(.+):(\d+)\.\d+,(\d+)\.(\d+) (\d+) (\d+)", row.strip())
        if not match:
            continue
        path = match.group(1)
        for module, folder in modules:
            if path.startswith(module + "/"):
                path = os.path.normpath(os.path.join(folder, path[len(module) + 1:]))
                break
        # A block that ends at the first column of a line does not contain that line.
        last = int(match.group(3)) - (1 if int(match.group(4)) <= 1 else 0)
        for number in range(int(match.group(2)), last + 1):
            table = lines.setdefault(path, {})
            table[number] = table.get(number, False) or int(match.group(6)) > 0
    return lines


def _lcov(root, text):
    lines, path = {}, None
    for row in text.splitlines():
        if row.startswith("SF:"):
            path = row[3:].strip()
            if os.path.isabs(path):
                path = os.path.relpath(os.path.realpath(path), os.path.realpath(root))
            path = os.path.normpath(path)
        elif row.startswith("DA:") and path:
            number, hits = row[3:].split(",")[:2]
            table = lines.setdefault(path, {})
            table[int(number)] = table.get(int(number), False) or int(hits) > 0
    return lines


def _ranges(numbers):
    result = []
    for number in sorted(numbers):
        if result and number == result[-1][1] + 1:
            result[-1][1] = number
        else:
            result.append([number, number])
    return [str(first) if first == last else f"{first}-{last}" for first, last in result]


def _is_code(root, path, number, cache):
    """Go blocks span blank lines, comments, closing braces and function headers, which nobody can test."""
    if path not in cache:
        with open(os.path.join(root, path), encoding="utf-8", errors="replace") as file:
            cache[path] = file.read().splitlines()
    text = cache[path][number - 1].strip() if number <= len(cache[path]) else ""
    return bool(text) and not text.startswith("//") and not (text.startswith("func ") and text.endswith("{")) \
        and text not in ("}", "})", "{", ")", "},")


def measure(root, target, profiles, minimum, wanted):
    """Compare the coverage of the changed code with the limits, and say what to do."""
    report = {}
    for profile in profiles:
        text = read_text(profile)
        for path, table in (_go(root, text) if text.startswith("mode:") else _lcov(root, text)).items():
            own = report.setdefault(path, {})
            for number, hit in table.items():
                own[number] = own.get(number, False) or hit
    if not report:
        raise Problem("The coverage report is empty or has an unknown format. Known are Go profiles and LCOV.")
    covered, total, gaps, cache = 0, 0, {}, {}
    unmeasured = []
    for path, numbers in changed_lines(root, target).items():
        table = report.get(path)
        if not numbers or not os.path.isfile(os.path.join(root, path)):
            continue
        if not table:
            if _can_be_measured(root, path):
                unmeasured.append(path)
            continue
        relevant = [number for number in numbers if number in table and (not path.endswith(".go") or _is_code(root, path, number, cache))]
        missing = [number for number in relevant if not table[number]]
        total, covered = total + len(relevant), covered + len(relevant) - len(missing)
        if missing:
            gaps[path] = _ranges(missing)
    wanted = max(wanted, minimum)
    if unmeasured:
        low = minimum and total and 100 * covered / total < minimum  # the other files cannot make up for these
        return {"percent": None, "action": "offer-tests" if low else "report", "why": "The profile omits changed source files."
                + (f" Of the measured lines, only {100 * covered / total:.1f}% are covered." if low else ""),
                "unmeasured": sorted(unmeasured), "notCovered": gaps, "minimum": minimum, "target": wanted}
    if not total:
        return {"percent": None, "action": "report", "why": "No changed line is measured by the report.", "minimum": minimum, "target": wanted}
    percent = round(100 * covered / total, 1)
    exact = 100 * covered / total
    action = "offer-tests" if minimum and exact < minimum else "list-gaps" if exact < wanted else "continue"
    return {"percent": percent, "coveredLines": covered, "changedLines": total, "minimum": minimum, "target": wanted, "action": action, "notCovered": gaps}

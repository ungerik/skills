"""Processes, Git access, and small text helpers used by all modules."""
import difflib
import json
import os
import re
import shlex
import signal
import subprocess
import tempfile

WINDOWS = os.name == "nt"
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


class Problem(Exception):
    """An error the user can act on. `details` is added to the JSON output."""

    def __init__(self, message, **details):
        super().__init__(message)
        self.details = details


def load_data(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as file:
        return json.load(file)


def closest(word, candidates):
    found = difflib.get_close_matches(word, list(candidates), n=1, cutoff=0.5)
    return found[0] if found else None


def did_you_mean(word, candidates):
    match = closest(word, candidates)
    return f" Did you mean {match}?" if match else ""


class Result:
    def __init__(self, code, out, err, timed_out=False, missing=False):
        self.code, self.out, self.err = code, out, err
        self.timed_out, self.missing = timed_out, missing

    @property
    def ok(self):
        return self.code == 0


def run(argv, cwd=None, env=None, timeout=60, stdin=None):
    """Run a command without a shell. A timeout stops only the process group started here."""
    try:
        process = start(
            argv, cwd=cwd, env=env,
            stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except (FileNotFoundError, NotADirectoryError, PermissionError, OSError) as error:
        return Result(127, "", str(error), missing=True)
    data = stdin.encode() if stdin is not None else None
    try:
        out, err = process.communicate(data, timeout=timeout)
        timed_out = False
    except subprocess.TimeoutExpired:
        timed_out = True
        out, err = _stop(process)
    except BaseException:
        _stop(process)
        raise
    if WINDOWS and not timed_out:
        process.job.release()
    return Result(process.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"), timed_out)


def start(argv, **options):
    """Start a program so that `end_group` reaches everything it starts."""
    process = subprocess.Popen(argv, start_new_session=True, **options)
    if WINDOWS:
        from .windows import Job
        process.job = Job(process)
    return process


def end_group(process, force=False):
    """End a program and everything it started. Without `force`, they can still clean up, or ignore it. Windows only knows force."""
    if WINDOWS:
        process.job.end()
        process.kill()  # if it could not be put into the job
        return
    try:
        os.killpg(process.pid, signal.SIGKILL if force else signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass  # macOS refuses this if the program has just ended by itself


def _stop(process):
    """Stop a program and everything it started, also what ignores the first, polite signal."""
    try:
        return _stop_politely(process)
    finally:
        end_group(process, force=True)


def _stop_politely(process):
    for force in (False, True):
        end_group(process, force)
        try:
            return process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            continue
    return b"", b""


def git(*args, cwd=None, check=True, timeout=120, stdin=None, env=None):
    result = run(["git", *args], cwd=cwd, timeout=timeout, stdin=stdin, env=env)
    if result.missing:
        raise Problem("git is not installed.")
    if check and not result.ok:
        raise Problem(f"git {' '.join(args[:3])} failed: {result.err.strip() or result.out.strip()}")
    return result


def git_out(*args, cwd=None, default=None):
    result = git(*args, cwd=cwd, check=False)
    return result.out.strip() if result.ok else default


def patch(root, base, renames=True):
    """Added and changed lines since `base`, including uncommitted ones, whatever diff tool or prefixes the user has set in Git."""
    return git("-c", "core.quotePath=false", "diff", "-U0", "--no-color", "--no-ext-diff", "--no-textconv",
               "--find-renames" if renames else "--no-renames", "--src-prefix=a/", "--dst-prefix=b/", base, cwd=root).out


def repo_root(cwd=None):
    root = git_out("rev-parse", "--show-toplevel", cwd=cwd)
    if not root:
        raise Problem("This folder is not in a Git repository.")
    return root


def git_path(root, name):
    path = git_out("rev-parse", "--git-path", name, cwd=root)
    return os.path.join(root, path)  # an absolute path stays as it is


def show_file(root, ref, path):
    """Content of a file in a commit, or None if the commit or file does not exist."""
    result = git("show", f"{ref}:{path}", cwd=root, check=False)
    return result.out if result.ok else None


def resolve(root, ref):
    return git_out("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", cwd=root)


def default_branch(root):
    head = git_out("symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", cwd=root)
    if head:
        return head.split("/", 1)[1]
    for name in ("main", "master"):
        if resolve(root, f"refs/remotes/origin/{name}") or resolve(root, f"refs/heads/{name}"):
            return name
    return None


def target_ref(root, base=None):
    """The fetched target branch if there is one, else the local branch."""
    name = base if base and base != "auto" else default_branch(root)
    if not name:
        return None
    for ref in (name if name.startswith("origin/") else f"origin/{name}", name):
        found = resolve(root, ref)
        if found and ref.startswith("origin/") and found != resolve(root, f"refs/remotes/{ref}"):
            # Git prefers it. A PR whose branch has this name could otherwise choose the settings.
            raise Problem(f"A local branch or tag is named {ref}, like the fetched target branch. Rename it.")
        if found:
            return ref
    if base and base != "auto":
        raise Problem(f"The target branch {name} does not exist. Fetch it, or name another one.")
    return None


def split_command(command):
    """A command as a list of arguments. Strings are split like a shell would, but never expanded."""
    if isinstance(command, str):
        try:
            command = shlex.split(command)
        except ValueError as error:
            raise Problem(f"The command {command!r} cannot be split: {error}")
    if not command:
        raise Problem("A command is empty.")
    return list(command)


def write_atomic(path, text):
    path = os.path.realpath(path)  # a symbolic link stays one, and the file it points to is written
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    mode = os.stat(path).st_mode & 0o777 if os.path.exists(path) else 0o644
    handle, temporary = tempfile.mkstemp(dir=os.path.dirname(path) or ".", prefix=".prw-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as file:
            file.write(text)
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise


def inside(root, path):
    """The full path of a file of the repository. A PR can contain a link that leads to another file of the user, or into .git."""
    real_root, full = os.path.realpath(root), os.path.realpath(os.path.join(root, path))
    if not full.startswith(real_root + os.sep) or ".git" in os.path.relpath(full, real_root).lower().split(os.sep):
        raise Problem(f"{path} is outside the repository.")
    return os.path.join(root, path)


def read_text(path):
    with open(path, encoding="utf-8", newline="") as file:
        return file.read()


_SECRET_NAME = re.compile(r"(?i)(token|secret|passw(or)?d|api[-_]?key|access[-_]?key|private[-_]?key|credential|authorization|bearer)")
_SECRET_VALUE = re.compile(
    r"(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|sk-[A-Za-z0-9_-]{16,}|xox[abprs]-[\w-]{10,}|AKIA[A-Z0-9]{16}"
    r"|eyJ[\w-]{10,}\.[\w-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|://[^/\s:@]+:[^/\s@]+@)")


def looks_secret(text):
    """Whether an argument or value could contain a secret. Prefers a false alarm to a leak."""
    if _SECRET_VALUE.search(text):
        return True
    name, separator, value = text.partition("=")
    if separator and value and _SECRET_NAME.search(name):
        return True
    return any(len(part) >= 32 and re.search(r"[0-9]", part) and re.search(r"[A-Za-z]", part)
               for part in re.findall(r"[A-Za-z0-9_+-]+", text))


def hide_secrets(value):
    """A copy of a setting in which everything that looks like a secret is replaced."""
    if isinstance(value, dict):
        return {key: hide_secrets(item) for key, item in value.items()}
    if isinstance(value, list):
        hidden = []
        for index, item in enumerate(value):
            after_name = index > 0 and isinstance(value[index - 1], str) and value[index - 1].startswith("-") \
                and "=" not in value[index - 1] and _SECRET_NAME.search(value[index - 1])
            hidden.append("(hidden)" if after_name else hide_secrets(item))
        return hidden
    if isinstance(value, str) and looks_secret(value):
        return "(hidden)"
    return value


def command_has_secret(argv):
    return hide_secrets(list(argv)) != list(argv)


def glob_regex(pattern):
    """`*` and `?` stay within one folder, `**` crosses folders. Without a slash, only the root folder matches."""
    pattern = pattern[2:] if pattern.startswith("./") else pattern
    if pattern.endswith("/"):
        pattern += "**"
    out, index = "", 0
    while index < len(pattern):
        if pattern.startswith("**/", index):
            out, index = out + "(?:.*/)?", index + 3
        elif pattern.startswith("**", index):
            out, index = out + ".*", index + 2
        elif pattern[index] == "*":
            out, index = out + "[^/]*", index + 1
        elif pattern[index] == "?":
            out, index = out + "[^/]", index + 1
        elif pattern[index] == "[" and "]" in pattern[index + 1:]:
            end = pattern.index("]", index + 1)
            body = pattern[index + 1:end].replace("\\", "\\\\")
            out, index = out + "[" + ("^" + body[1:] if body.startswith("!") else body) + "]", end + 1
        else:
            out, index = out + re.escape(pattern[index]), index + 1
    return re.compile(out + r"\Z")


def matches_any(path, patterns):
    return any(pattern.match(path) for pattern in patterns)


def markdown_headings(text):
    """All Markdown headings outside of code blocks as (start, end, level, title)."""
    result, fence, position = [], None, 0
    for line in text.splitlines(keepends=True):
        mark = re.match(r"\s{0,3}(```+|~~~+)", line)
        if mark:
            if fence is None:
                fence = mark.group(1)[0] * 3
            elif mark.group(1).startswith(fence):
                fence = None
        elif fence is None:
            match = re.match(r"(#{1,6})\s+(.*?)\s*$", line)
            if match:
                result.append((position, position + len(line), len(match.group(1)), match.group(2)))
        position += len(line)
    return result

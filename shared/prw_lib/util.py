"""Processes, Git access, and small text helpers used by all modules."""
import contextvars
import difflib
import functools
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager, suppress

WINDOWS = os.name == "nt"
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
REPOSITORY_VARIABLES = {"GIT_DIR", "GIT_WORK_TREE", "GIT_IMPLICIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_PREFIX",
                        "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_SHALLOW_FILE", "GIT_GRAFT_FILE", "GIT_REPLACE_REF_BASE"}


class Problem(Exception):
    """An error the user can act on. `details` is added to the JSON output."""

    def __init__(self, message, **details):
        super().__init__(message)
        self.details = details


class OutOfTime(Problem):
    """A program took longer than it was allowed to."""


_deadline = contextvars.ContextVar("deadline", default=None)


@contextmanager
def time_limit(deadline):
    """All programs that `run` starts in this block end at `deadline`, as `time.monotonic()` counts, and none starts after it."""
    before = _deadline.set(deadline)
    try:
        yield
    finally:
        _deadline.reset(before)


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


def run(argv, cwd=None, env=None, timeout=60, stdin=None, alone=False, kill_on_timeout=False):
    """Run a command without a shell. A timeout stops only the process group started here.

    With `kill_on_timeout`, discard output and skip the shutdown grace period for a disposable read.
    With `alone`, nothing it started goes on after it. Without, that can, such as the maintenance of Git in the background.
    """
    if _deadline.get() is not None:
        timeout = min(timeout, _deadline.get() - time.monotonic())
        if timeout <= 0:
            raise OutOfTime(f"No time was left for {os.path.basename(argv[0])}.")
    data = stdin.encode() if stdin is not None else None
    try:
        process = start(
            argv, cwd=cwd, env=env,
            stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except (FileNotFoundError, NotADirectoryError, PermissionError, OSError) as error:
        return Result(127, "", str(error), missing=True)
    try:
        ready_to_stop(process)
        out, err = process.communicate(data, timeout=timeout)
        timed_out = False
    except subprocess.TimeoutExpired:
        if kill_on_timeout:
            with process:  # Close the pipes and reap the child without waiting for more output.
                end_group(process, force=True)
            return Result(124, "", "", timed_out=True)
        timed_out = True
        out, err = _stop(process)
    except BaseException:
        _stop(process)
        raise
    finally:
        if alone:
            end_group(process, force=True)
    if WINDOWS and not timed_out:
        process.job.release()
    return Result(process.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"), timed_out)


_starting = {"now": False, "signal": None}


def stop(number, _=None):
    """Handler of a signal that ends this program. As an exception, so that a started reviewer or writer is stopped too, instead of continuing alone."""
    if _starting["now"]:
        _starting["signal"] = number
    else:
        _starting["signal"] = None  # cleaning up can start other programs, which it must not end
        sys.exit(128 + number)


def start(argv, **options):
    """Start a program so that `end_group` reaches everything it starts.

    The caller has to continue with a `try` that ends the program, and call `ready_to_stop` first in it. A signal to `stop`
    waits until then, because the program would otherwise go on alone.
    """
    if threading.current_thread() is threading.main_thread():  # only there, Python handles signals
        _starting["now"] = True
    try:
        process = subprocess.Popen(argv, start_new_session=True, **options)
        if WINDOWS:
            from .windows import Job
            process.job = Job(process)
    except BaseException:
        ready_to_stop()
        raise
    return process


def ready_to_stop(process=None):
    """From here on, the caller of `start` ends the program if a signal arrives. One that had to wait ends it now."""
    if threading.current_thread() is not threading.main_thread():
        return
    _starting["now"] = False  # first, so that each signal either has been noted or calls `sys.exit` itself
    waiting = _starting["signal"]
    if waiting:
        if process:
            end_group(process, force=True)
        stop(waiting)


def end_group(process, force=False):
    """End a program and everything it started. Without `force`, they can still clean up, or ignore it. Windows only knows force."""
    if WINDOWS:
        process.job.end()
        process.kill()  # if it could not be put into the job
        return
    for _ in range(10 if force else 1):  # macOS leaves out a process that is just being created, so once is not enough
        try:
            os.killpg(process.pid, signal.SIGKILL if force else signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            return  # nobody is left. macOS refuses it if only ended programs are
        if force:
            time.sleep(0.01)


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


@functools.lru_cache(maxsize=None)
def _git_program(path, folder):
    """Git itself, and not a program with this name that the PR brings along."""
    root = folder
    while not os.path.exists(os.path.join(root, ".git")):
        if os.path.dirname(root) == root:
            return find_program("git", path)
        root = os.path.dirname(root)
    return find_program("git", path, root)


def git(*args, cwd=None, check=True, timeout=120, stdin=None, env=None):
    program = _git_program(os.environ.get("PATH", os.defpath), os.getcwd())
    result = run([program, *args], cwd=cwd, timeout=timeout, stdin=stdin, env=env) if program else None
    if not result or result.missing:
        raise Problem("git is not installed.")
    if result.timed_out and (check or _deadline.get() is not None):
        raise OutOfTime(f"git {args[0]} did not finish in time.")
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


def enclosing_repository(path):
    """The nearest folder around this one with a `.git`, or None. Unlike `repo_root`, it also finds a repository that Git refuses."""
    while not os.path.lexists(os.path.join(path, ".git")):
        if path == os.path.dirname(path):
            return None
        path = os.path.dirname(path)
    return path


def git_path(root, name):
    path = git_out("rev-parse", "--git-path", name, cwd=root)
    return os.path.join(root, path)  # an absolute path stays as it is


def show_file(root, ref, path):
    """Content of a file in a commit, or None if the commit or file does not exist. A file that cannot be read is a problem instead."""
    result = git("show", f"{ref}:{path}", cwd=root, check=False)
    if result.ok:
        return result.out
    # Git ends in the same way for all reasons, and the settings in an unreadable file could forbid what follows.
    names = git("ls-tree", "--full-tree", "--name-only", ref, "--", path, cwd=root, check=False)
    if names.ok and not names.out or git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", cwd=root, check=False).code == 1:
        return None
    raise Problem(f"{path} in {ref} cannot be read: {result.err.strip()}")


@contextmanager
def temporary_folder():
    """A folder that is removed afterwards. If that fails, the user gets a message, and the result of the work in it is not lost."""
    folder = tempfile.TemporaryDirectory(prefix="prw-")
    try:
        yield os.path.realpath(folder.name)
    finally:
        try:
            folder.cleanup()
        except OSError as error:
            print(f"The temporary folder {folder.name} could not be removed: {error.strerror or error}", file=sys.stderr)


@contextmanager
def temporary_worktree(root, commit, checkout=True):
    """A temporary worktree of a commit. Without `checkout`, it starts empty, and Git runs no hook or filter for it.

    If the repository is gone afterwards, the user gets a message, and the result of the work in the worktree is not lost.
    """
    with temporary_folder() as folder:
        path = os.path.join(folder, "copy")
        try:
            git("worktree", "add", "--detach", *([] if checkout else ["--no-checkout"]), path, commit, cwd=root)
            yield path
        finally:
            try:
                with time_limit(None):
                    git("worktree", "remove", "--force", path, cwd=root, check=False)
            except (Problem, OSError):  # the folder of the repository was moved or removed
                print(f"Git could not remove the temporary worktree {path} from its list. `git worktree prune` does that.", file=sys.stderr)


def belongs_to(root, path):
    """Whether a file or folder is in the repository, whose files a PR can change.

    Compares the folders themselves, because one can have several names, for example where capitals make no difference.
    """
    path, below = os.path.realpath(path), None
    while path != below:
        if os.path.exists(path) and os.path.samefile(path, root):
            return True
        path, below = os.path.dirname(path), path
    return False


def without_programs_of(root, env):
    """The environment without folders in PATH that belong to the repository, where a PR could put its own version of a program.

    One with a link to a `git` of the repository is left out too, because most programs start git.
    """
    git_name = "git.exe" if WINDOWS else "git"
    folders = [folder for folder in env.get("PATH", "").split(os.pathsep)
               if os.path.isabs(folder) and not belongs_to(root, folder) and not belongs_to(root, os.path.join(folder, git_name))]
    return {**env, "PATH": os.pathsep.join(folders)}


def find_program(name, path, root=None):
    """The full path of a program in a folder of PATH, or None. The repository can contain neither the program nor a link to it.

    For a plain name, Windows would look in the current folder first.
    """
    name += ".exe" if WINDOWS else ""
    paths = (os.path.join(folder, name) for folder in path.split(os.pathsep) if os.path.isabs(folder) and not (root and belongs_to(root, folder)))
    return next((path for path in paths if os.path.isfile(path) and os.access(path, os.X_OK) and not (root and belongs_to(root, path))), None)


def run_outside(argv, root, cwd, env, timeout):
    """Run a program that does not come from the repository. Nothing it starts goes on after it."""
    path = find_program(argv[0], env.get("PATH", ""), root)
    if not path:
        return Result(127, "", f"{argv[0]} is not in PATH.", missing=True)
    return run([path, *argv[1:]], cwd=cwd, env=env, timeout=timeout, alone=True)


def turn_hooks_off():
    """Even `git status` can run a hook or a file system monitor, which can be a script of the PR.

    Through the environment, this also counts for the programs that are started afterwards.
    """
    off = (("core.hooksPath", os.devnull), ("core.fsmonitor", "false"))
    if os.environ.get("GIT_CONFIG_PARAMETERS"):  # what `git -c` passes on to the programs it starts. It wins over the variables below
        os.environ["GIT_CONFIG_PARAMETERS"] += "".join(f" '{key}={value}'" for key, value in off)
    for number, (key, value) in enumerate(off, int(os.environ.get("GIT_CONFIG_COUNT") or 0)):
        os.environ.update({f"GIT_CONFIG_KEY_{number}": key, f"GIT_CONFIG_VALUE_{number}": value, "GIT_CONFIG_COUNT": str(number + 1)})


def without_repository(env):
    """The environment without the variables that tell Git where its repository is, wherever it is started. A Git hook gets them, for example."""
    return {name: value for name, value in env.items() if name not in REPOSITORY_VARIABLES}


@contextmanager
def temporary_clone(root, commit, branch, env):
    """A separate copy of the repository with this commit as its branch, for a program that needs a branch.

    Nothing that happens in the repository changes it. A worktree of the branch would, and while it exists, Git would not let
    the user check out the branch. Git and the programs in it need an environment of `without_repository`. The files have exactly
    the committed contents: a filter for them could start a program that a PR brings, or decrypt something.
    """
    remotes = (git_out("remote", cwd=root) or "").splitlines()
    wanted = [git_out("config", "--get", f"branch.{branch}.remote", cwd=root), "origin", *(remotes if len(remotes) == 1 else [])]
    remote = next((name for name in wanted if name in remotes), None)
    url = git_out("remote", "get-url", "--", remote, cwd=root) if remote else None
    settings = {"core.ignoreCase": git_out("config", "--type=bool", "--get", "core.ignoreCase", cwd=root)}
    if url:
        settings["remote.origin.url"] = re.sub(r"^(https?://)[^/@]*@", r"\1", url)  # without a user and password
    default = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"), "git", "ignore")
    excludes_file = os.path.join(root, git_out("config", "--type=path", "--get", "core.excludesFile", cwd=root) or default)
    with temporary_folder() as folder:
        path = os.path.join(folder, "copy")
        # Without a template, because it could contain links, and writing the files below would change what they lead to.
        git("clone", "--quiet", "--template=", "--shared", "--no-checkout", "--no-tags", "--origin", "origin", "-c", f"core.hooksPath={os.devnull}", root, path,
            cwd=folder, env=env, timeout=3600)  # large repositories take long, and `time_limit` ends it before
        copied = f"--git-dir={os.path.join(path, '.git')}"
        git(copied, "remote", "remove", "origin", cwd=path, env=env)
        settings["core.excludesFile"] = os.path.join(path, ".git", "excludes")
        # Git copies `shallow` too, but not from a worktree.
        for name, source in (("excludes", excludes_file), ("info/exclude", git_path(root, "info/exclude")), ("shallow", git_path(root, "shallow"))):
            copy = os.path.join(path, ".git", name)
            if os.path.isfile(source):
                os.makedirs(os.path.dirname(copy), exist_ok=True)
                shutil.copyfile(source, copy)
        os.makedirs(os.path.join(path, ".git", "info"), exist_ok=True)
        with open(os.path.join(path, ".git", "info", "attributes"), "w", encoding="utf-8") as file:
            file.write("* -filter -ident -text -working-tree-encoding\n")  # counts more than the committed .gitattributes
        for key, value in settings.items():
            if value is not None:
                git(copied, "config", key, value, cwd=path, env=env)
        git("checkout", "--quiet", "--no-track", "-B", branch, commit, cwd=path, env=env, timeout=3600)
        yield path


def resolve(root, ref):
    return git_out("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", cwd=root)


def _is_damaged(root, ref):
    """Whether this fetched branch, which does not resolve to a commit, exists nevertheless."""
    result = git("rev-parse", "--verify", "--quiet", f"refs/remotes/{ref}", cwd=root, check=False)
    return bool(result.out.strip()) or ref in result.err


def default_branch(root):
    head = git_out("symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", cwd=root)
    if head:
        return head.split("/", 1)[1]
    for name in ("main", "master"):
        if resolve(root, f"refs/remotes/origin/{name}") or resolve(root, f"refs/heads/{name}") or _is_damaged(root, f"origin/{name}"):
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
        if ref.startswith("origin/") and _is_damaged(root, ref):  # its settings could forbid what those of the local branch allow
            raise Problem(f"The fetched target branch {ref} cannot be read. Repair it first, for example with git fetch.")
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
# The third line finds eyJ..., but starts only once per word, because trying it from every eyJ takes very long for some texts.
_SECRET_VALUE = re.compile(
    r"(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|sk-[A-Za-z0-9_-]{16,}|xox[abprs]-[\w-]{10,}|AKIA[A-Z0-9]{16}"
    r"|(?<![\w-])(?=[\w-]+\.[\w-]{10})[\w-]*?eyJ[\w-]{10,}\.|-----BEGIN [A-Z ]*PRIVATE KEY-----|://[^/\s:@]*:[^/\s@]+@)")

# A name like AWS_SECRET_ACCESS_KEY, perhaps a type, the quote after the name, and what else can be between it and its value in some
# notation, also in pairs like `name: API_KEY, value: ...`.
_NAMED_VALUE = re.compile(
    r"""(?i)(?:(?:token|secret|passw(?:or)?d|passphrase|(?:api|access|private|account|auth|encryption|signing|master)[-_]?key|credential|authorization|bearer)"""
    r"""[\w-]{0,40}(?![\w-])|\bbasic)(?:(?:&'static[ ]|\[\d{1,6}\]|[^\W\d]|[:.,*&|?\[\]<> \t]){1,80}?(?==[ \t]{0,9}["'`]))?"""
    r"""(\\?["'`])?((?:[\s"'`\\\]:=>|,(]|-(?=[\s"'`])|\+(?=[\s"'`=\\])|(?<=bearer)\+|(?<=basic)\+|<-(?=[\s"'`])|(?<![\w-])value(?![\w-])|(?<!\w)[a-z@$]{1,2}(?=["'])){0,100})""")


# A place for a value, like ${NAME}, "$NAME", {{name}}, <your-password>, %NAME%, %(name)s, %s or {function("x")}. A real password can start with the same characters.
_WORDS = r"(?:[A-Z]+|[a-z]+)(?:_[A-Za-z0-9]*)*"
_PLACEHOLDER = re.compile(rf"\$[{{(]|\${_WORDS}(?!\w)|\{{\{{|\{{[^{{}}]*\}}|\{{\w+\(|<[^<>]*>|%[({{]|%{_WORDS}%|%[a-z](?!\w)")


def _value_pattern(between, spaces=False):
    """What a value consists of, after this text in front of it. If it starts with a quote, only the same one ends it, unless that is escaped."""
    space = "\\n" if spaces else "\\s"
    quote = re.search("(\\\\?)([\"'`])[^\"'`]*$", between)
    if not quote:
        return re.compile(f"[^{space}\"'`]*")
    if quote[1]:  # the quotes are in a text of their own, and escaped there
        return re.compile(rf"(?:(?!\\?{quote[2]})[^{space}])*")
    return re.compile(rf"(?:\\[^{space}]|[^{space}\\{quote[2]}])*")


def _named_secrets(text):
    """Start and end of each long value with letters and digits after the name of a secret. Prefers a false alarm to a leak.

    Without quotes, it could be code. Everything this looks at has a limit, so that no text takes long.
    """
    name = _NAMED_VALUE.search(text)
    while name:
        position, (closing, between) = name.end(), name.groups()
        quoted = closing and not between or re.search("[\"'`][^+]*$", between)
        pattern = _value_pattern((closing or "") + between if quoted else "", quoted and "passphrase" in name[0].lower())
        value = found = pattern.match(text[position:position + 200])[0]
        if not quoted and not re.fullmatch(r"(?:[ \t]|\\\r?\n)+", between):  # neither quoted nor like `Bearer <value>`
            value = re.match(r"[^()\[\]{},;<>]*", found)[0]
            if "." in value and not re.search(r"\.[0-9]\w{9}|[0-9][A-Za-z]\w*[0-9][A-Za-z]", value):  # no name in code looks like that
                value = max(value.split("."), key=len)  # perhaps an attribute
            called = re.match(r"[^()\[\]{},;<>]*[(\[]", found)
            alone = not between and not closing or between.isspace()  # at the end of a line, or just text
            listed = re.search("[,(]", between) and not (closing and re.match(r"[\]\s]*,", between))  # in a list or a call. A quoted name can be one of CSV
            if called or alone or listed:
                value = ""
        placeholder = _PLACEHOLDER.match(found) or not quoted and re.match(r"\$[^\W\d]", found)  # without quotes, it is a variable
        if len(value) >= 20 and not placeholder and re.search("[0-9]", value) and re.search("[A-Za-z]", value):
            start, end = position, position + len(found)
            while end > position:  # in parts, because a long match needs much memory
                position, end = end, pattern.match(text, end, end + 10000).end()
            yield start, position
        name = _NAMED_VALUE.search(text, position)


def contains_secret(text):
    """Whether a text contains a known form of secret. Unlike `looks_secret`, it is for whole files, so it avoids false alarms."""
    return bool(_SECRET_VALUE.search(text) or next(_named_secrets(text), None))


def without_secrets(text):
    """A text for reports without everything that `contains_secret` finds. `hide_secrets` would hide all of it."""
    if "PRIVATE KEY-----" in text:  # it contains spaces, and the key follows in other words
        return "(hidden, because it contains a private key)"
    # Both searches need the original text: what one finds can be a part of what the other one looks for.
    found = [*_named_secrets(text), *(word.span() for word in re.finditer(r"\S+", text) if _SECRET_VALUE.search(word[0]))]
    parts, position = [], 0
    for start, end in sorted(found):
        if start >= position:
            parts += [text[position:start], "(hidden, because it looks like a secret)"]
        position = max(position, end)
    return "".join(parts) + text[position:]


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

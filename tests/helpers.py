"""Throwaway repositories and simulated gh and reviewer programs."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills/merge-pr/scripts")  # test what is installed, not the source
sys.path[:0] = [SCRIPTS, os.path.join(ROOT, "tools")]
PRW = os.path.join(SCRIPTS, "prw.py")

FAKE_GH = r'''#!/usr/bin/env python3
"""Simulated GitHub. Answers from $FAKE_GH/answers.json and logs every call."""
import json, os, sys
folder = os.environ["FAKE_GH"]
arguments = sys.argv[1:]
with open(os.path.join(folder, "calls.jsonl"), "a") as log:
    log.write(json.dumps(arguments) + "\n")
answers = json.load(open(os.path.join(folder, "answers.json")))
line = " ".join(arguments)
for start, answer in answers:
    if line.startswith(start):
        sys.stdout.write(answer if isinstance(answer, str) else json.dumps(answer.get("out", answer)))
        sys.exit(answer.get("code", 0) if isinstance(answer, dict) else 0)
sys.stderr.write("unexpected call: " + line)
sys.exit(1)
'''


def codex_ran(*commands):
    """Python code that reports commands like `codex exec --json`: each an exit code, None for a rejected one, or an exit code with its output."""
    lines = []
    for command in commands:
        code, output = command if isinstance(command, tuple) else (command, "")
        item = {"type": "command_execution", "command": "git diff", "aggregated_output": output, "exit_code": code, "status": "completed" if code == 0 else "failed"}
        lines.append(f"print({json.dumps({'type': 'item.completed', 'item': item})!r})")
    return "; ".join(lines)


class RepositoryTest(unittest.TestCase):
    """A repository `work` with a bare remote, a target branch `main`, and an empty home folder."""

    def setUp(self):
        self.temporary = os.path.realpath(tempfile.mkdtemp(prefix="prw-test-"))
        self.addCleanup(shutil.rmtree, self.temporary, ignore_errors=True)
        self.home, self.bin, self.root = (os.path.join(self.temporary, name) for name in ("home", "bin", "work"))
        os.makedirs(self.home)
        os.makedirs(self.bin)
        kept = {name: value for name, value in os.environ.items()
                if not name.startswith(("GIT_", "CLAUDE", "CODEX", "ANTHROPIC", "OPENAI", "T3CODE", "ANTIGRAVITY", "GROK", "CURSOR", "XAI"))}
        go = subprocess.run(["go", "env", "GOCACHE", "GOMODCACHE"], capture_output=True, text=True).stdout.split() if shutil.which("go") else []
        self.env = {**kept, "HOME": self.home, "PATH": self.bin + os.pathsep + os.environ["PATH"], "FAKE_GH": self.temporary, "GH_HOST": "github.com",
                    "GIT_CONFIG_GLOBAL": os.path.join(self.home, ".gitconfig"), "GIT_CONFIG_NOSYSTEM": "1", "SHIP_REQUEST_SESSION": "one",
                    **(dict(zip(("GOCACHE", "GOMODCACHE"), go)))}
        self.write_home(".gitconfig", "[user]\n\tname = Tester\n\temail = tester@example.com\n[init]\n\tdefaultBranch = main\n")
        self.program("gh", "#!/bin/sh\nexit 1\n")
        for name in ("claude", "codex", "agy", "grok", "cursor-agent", "coderabbit", "greptile"):  # never the real ones, which can use the network
            self.program(name, "#!/bin/sh\necho 1.0\n")
        self.git("init", "-q", "--bare", os.path.join(self.temporary, "remote.git"), cwd=self.temporary)
        self.git("init", "-q", self.root, cwd=self.temporary)
        self.git("remote", "add", "origin", os.path.join(self.temporary, "remote.git"))

    # --- Files and Git ---

    def git(self, *arguments, cwd=None, check=True):
        result = subprocess.run(["git", *arguments], cwd=cwd or self.root, env=self.env, capture_output=True, text=True)
        if check and result.returncode:
            raise AssertionError(f"git {arguments} failed: {result.stderr}")
        return result.stdout.strip()

    def write(self, name, text, executable=False):
        path = os.path.join(self.root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            file.write(text)
        if executable:
            os.chmod(path, 0o755)

    def write_home(self, name, text):
        path = os.path.join(self.home, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            file.write(text)

    def read(self, name):
        with open(os.path.join(self.root, name), encoding="utf-8") as file:
            return file.read()

    def exists(self, name):
        return os.path.exists(os.path.join(self.root, name))

    def commit(self, message="change"):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD")

    def publish_main(self, files):
        """Commit files on main, push them, and start a feature branch."""
        for name, text in files.items():
            self.write(name, text)
        self.commit("base")
        self.git("push", "-q", "-u", "origin", "main")
        self.git("remote", "set-head", "origin", "main")
        self.git("switch", "-q", "-c", "feature")

    def state(self):
        """Everything a command that changes nothing must leave alone."""
        files = {}
        for folder, folders, names in os.walk(self.temporary):
            for name in names:
                if name in ("index", "calls.jsonl"):  # git status refreshes the index
                    continue
                path = os.path.join(folder, name)
                with open(path, "rb") as file:
                    files[os.path.relpath(path, self.temporary)] = file.read()
        return files

    # --- Programs ---

    def program(self, name, text):
        path = os.path.join(self.bin, name)
        with open(path, "w", encoding="utf-8") as file:
            file.write(textwrap.dedent(text))
        os.chmod(path, 0o755)

    def fake_gh(self, answers):
        with open(os.path.join(self.temporary, "answers.json"), "w", encoding="utf-8") as file:
            json.dump(answers, file)
        self.program("gh", FAKE_GH)

    def gh_calls(self):
        path = os.path.join(self.temporary, "calls.jsonl")
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as file:
            return [json.loads(line) for line in file]

    def run_prw(self, *arguments, env=None, cwd=None, python=None):
        return subprocess.run([python or sys.executable, PRW, *arguments], cwd=cwd or self.root, env={**self.env, **(env or {})},
                              capture_output=True, text=True)

    def prw(self, *arguments, **options):
        """The JSON answer. An error of the program fails the test."""
        result = self.run_prw(*arguments, **options)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def prw_error(self, *arguments, **options):
        result = self.run_prw(*arguments, **options)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        return json.loads(result.stdout)["error"]

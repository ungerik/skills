"""Which model writes the documentation, and what happens when one cannot."""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import unittest.mock

from helpers import PRW, SCRIPTS, RepositoryTest, codex_ran
from prw_lib import documentation, util

# Simulated writers. Each logs its call, then does what the test asks for.
# The questions about version, login and usage must not be asked inside the repository, which could contain hooks.
AGY = '''\
#!/usr/bin/env python3
import json, os, sys
if sys.argv[1] in ("--version", "usage") and os.listdir():
    open(os.environ["FAKE_GH"] + "/writers.jsonl", "a").write(json.dumps({"program": "asked inside the repository"}) + "\\n")
if sys.argv[1:] == ["--version"]:
    sys.exit(print("1.6"))
if sys.argv[1:2] == ["usage"]:
    USAGE
with open(os.environ["FAKE_GH"] + "/writers.jsonl", "a") as log:
    task = sys.argv[sys.argv.index("--add-dir") + 1] + "/task.md"
    log.write(json.dumps({"program": "agy", "arguments": sys.argv[1:], "variables": sorted(os.environ), "prompt": open(task).read(), "change": open(os.path.dirname(task) + "/change.patch").read()}) + "\\n")
print(json.dumps({"event": "init", "init": {"model": "m"}}), flush=True)
ACTION
print(json.dumps({"event": "result", "result": RESULT}))
sys.exit(CODE)
'''
CODEX = '''\
#!/usr/bin/env python3
import json, os, sys
if sys.argv[1] in ("--version", "login") and os.listdir():
    open(os.environ["FAKE_GH"] + "/writers.jsonl", "a").write(json.dumps({"program": "asked inside the repository"}) + "\\n")
if sys.argv[1:] == ["--version"]:
    sys.exit(print("1.0"))
if sys.argv[1] == "login":
    sys.exit(LOGIN)
with open(os.environ["FAKE_GH"] + "/writers.jsonl", "a") as log:
    log.write(json.dumps({"program": "codex", "arguments": sys.argv[1:], "stdin": sys.stdin.read()}) + "\\n")
ACTION
open(sys.argv[sys.argv.index("-o") + 1], "w").write("codex wrote")
'''
EDIT = 'open("README.md", "a").write("more")'


def usage(gemini, others=1):
    buckets = [("gemini-weekly", gemini), ("gemini-5h", 1), ("3p-weekly", others)]
    groups = [{"name": "Models", "buckets": [{"id": name, "window": "weekly", "remaining_fraction": left, "reset_time": "2026-12-25T14:01:10Z"}]}
              for name, left in buckets]
    return f"sys.exit(print({json.dumps({'command': {'data': {'groups': groups}}})!r}))"


class Writers(RepositoryTest):
    def setUp(self):
        super().setUp()
        self.publish_main({"README.md": "old\n"})
        self.write("a.py", "new = 1\n")
        with open(os.path.join(self.root, "picture.png"), "wb") as file:
            file.write(bytes(range(256)))
        self.commit()
        self.write_home("brief.md", "Adds the flag --new.")
        self.agy()
        self.codex()

    def agy(self, left=usage(0.5), action=EDIT, result=None, code=0):
        result = {"status": "SUCCESS", "response": "agy wrote"} if result is None else result
        self.program("agy", AGY.replace("USAGE", left).replace("ACTION", action).replace("RESULT", repr(result)).replace("CODE", str(code)))

    def codex(self, action="pass", login=0):
        self.program("codex", CODEX.replace("ACTION", action).replace("LOGIN", str(login)))

    def document(self, *arguments, **options):
        return self.prw("document", "--brief", os.path.join(self.home, "brief.md"), *arguments, **options)

    def calls(self):
        path = os.path.join(self.temporary, "writers.jsonl")
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as file:
            return [json.loads(line) for line in file]

    def test_the_first_model_writes(self):
        answer = self.document(env={"ANTIGRAVITY_CSRF_TOKEN": "x", "ANTHROPIC_API_KEY": "x"})
        self.assertEqual((answer["written"], answer["writer"]["model"], answer["result"]), (True, "gemini-4-neon", "agy wrote"))
        self.assertEqual((answer["changedFiles"], answer["skipped"], answer["problem"]), (["README.md"], [], None))
        [call] = self.calls()
        arguments = call["arguments"]
        self.assertEqual(arguments[3:9], ["--model", "gemini-4-neon", "--effort", "high", "--mode", "accept-edits"])
        self.assertNotIn("--dangerously-skip-permissions", arguments)
        allowed = json.loads(arguments[arguments.index("--settings") + 1])["permissions"]["allow"]
        # git diff, log and show could write any file with --output.
        self.assertEqual(allowed, ["command(git status)", "command(git ls-files)"])
        self.assertIn("+new = 1", call["change"])
        self.assertNotIn("GIT binary patch", call["change"])  # nobody can read it
        self.assertFalse({"ANTIGRAVITY_CSRF_TOKEN", "ANTHROPIC_API_KEY"} & set(call["variables"]))
        prompt = call["prompt"]
        self.assertNotIn("Adds the flag", " ".join(arguments))  # other users of the computer can read arguments
        self.assertFalse(os.path.exists(arguments[arguments.index("--add-dir") + 1]))
        self.assertIn("Run no commands except `git status`", prompt)
        for words in ("Adds the flag --new.", "Level: full", "change.patch", "## Release notes", "## Description"):
            self.assertIn(words, prompt)
        self.assertNotIn("## Who writes", prompt)  # the writer must not look for another writer
        self.assertNotIn("prw document", prompt)

    def test_without_usage_left_the_next_model_writes(self):
        self.agy(left=usage(0))
        answer = self.document()
        self.assertEqual((answer["writer"]["model"], answer["result"]), ("gpt-6.3-astra", "codex wrote"))
        self.assertIn("No usage left", answer["skipped"][0]["reason"])
        self.assertIn("2026-12-25", answer["skipped"][0]["reason"])
        [call] = self.calls()  # the first model was not even started
        self.assertEqual(call["program"], "codex")
        self.assertEqual(call["arguments"][call["arguments"].index("--sandbox") + 1], "workspace-write")
        self.assertIn('approval_policy="never"', call["arguments"])
        self.assertIn("git diff " + self.git("rev-parse", "origin/main"), call["stdin"])
        self.assertNotIn("Run no commands except", call["stdin"])  # Codex reads files with commands

    def test_codex_that_could_not_run_any_command_did_not_write(self):
        self.agy(left=usage(0))
        self.codex(action=codex_ran(None))
        answer = self.document()
        self.assertEqual((answer["written"], answer["result"]), (False, None))
        self.assertIn("could not read the repository", answer["skipped"][1]["reason"])

    def test_the_limit_of_other_models_does_not_count(self):
        self.agy(left=usage(0.5, others=0))
        self.assertEqual(self.document()["writer"]["harness"], "antigravity")
        # Models of other vendors in Antigravity have a limit of their own.
        claude = ("--", "--set", 'documentation.models=[{"harness": "antigravity", "model": "claude-opus"}]')
        self.assertIn("No usage left", json.dumps(self.document(*claude)["skipped"]))
        self.agy(left=usage(0))
        self.assertEqual(self.document(*claude)["writer"]["model"], "claude-opus")
        self.agy(left=usage(0.0004))  # little is not nothing
        self.assertEqual(self.document()["writer"]["harness"], "antigravity")
        for left in ("sys.exit(print('unreadable'))", usage(0).replace('"gemini-weekly"', "null"), usage(0.5).replace('"buckets": [', '"buckets": ["x remaining_fraction", ')):
            self.agy(left=left)  # then only the real run can tell
            self.assertEqual(self.document()["writer"]["harness"], "antigravity")

    def test_a_model_that_stops_halfway_is_replaced(self):
        for result, code, action, words in (({"status": "ERROR", "error": "You have exhausted your quota on this model."}, 1, EDIT, "exhausted your quota"),
                                            ({"status": "SUCCESS", "response": ""}, 0, EDIT, "no answer"),
                                            (None, 0, EDIT + '; sys.exit("connection lost")', "without a result (exit code 1). connection lost"),
                                            ("temporary error", 0, EDIT + '; print(json.dumps({"event": "step_update", "step_update": "x"}))', "without a result (exit code 0)")):
            with self.subTest(words):
                self.agy(result=result, code=code, action=action)
                answer = self.document()
                self.assertEqual(answer["writer"]["harness"], "codex")
                self.assertIn(words, answer["skipped"][0]["reason"])
                self.assertEqual(answer["changedFiles"], ["README.md"])
                self.assertRegex(self.calls()[-1]["stdin"], r"stopped before it was finished[^\n]*\n- README\.md\n")
                self.git("checkout", "-q", ".")
        # If the last one fails, too, the caller has to know which files are unfinished.
        self.codex(action='sys.exit("You have hit your usage limit.")')
        answer = self.document()
        self.assertEqual((answer["written"], answer["changedFiles"], answer["problem"]), (False, ["README.md"], None))

    def test_a_refused_command_is_named(self):
        step = {"state": "ERROR", "tool_name": "run_command", "tool_info": {"parameters": {"CommandLine": "touch x"}, "error": {"message": "permission check failed"}}}
        self.agy(action=f"print({json.dumps({'event': 'step_update', 'step_update': step})!r}, flush=True)", result={"status": "SUCCESS", "response": ""})
        self.assertIn("not allowed to use: touch x", self.document()["skipped"][0]["reason"])
        self.agy(action=f"print({json.dumps({'event': 'step_update', 'step_update': step})!r}, flush=True)")
        answer = self.document()  # it went on without the command, so the answer can be incomplete
        self.assertEqual((answer["writer"]["harness"], answer["refused"]), ("antigravity", ["touch x"]))

    def test_if_nobody_can_write_the_current_model_does(self):
        self.agy(left='sys.exit("Error: Please sign in to view account usage.")')
        self.codex(login=1)
        answer = self.document()
        self.assertEqual((answer["written"], answer["writer"], answer["result"], self.calls()), (False, None, None, []))
        self.assertEqual([item["model"] for item in answer["skipped"]], ["gemini-4-neon", "gpt-6.3-astra"])
        for item in answer["skipped"]:
            self.assertIn("not logged in", item["reason"])
        self.assertIn("current model", answer["next"])
        self.assertRegex(self.run_prw("doctor", "--harness", "claude").stdout, r"\nNeeds attention: .*gemini-4-neon, gpt-6\.3-astra")
        self.codex(action='sys.exit("You have hit your usage limit.")')
        self.assertNotRegex(self.run_prw("doctor", "--harness", "claude").stdout, r"\nNeeds attention: .*gemini-4-neon")  # one that works is enough
        self.assertIn("usage limit", self.document()["skipped"][1]["reason"])

    def test_a_pr_cannot_make_antigravity_run_its_hooks(self):
        for name, found in ((".agents/hooks.json", ".agents/hooks.json"), ("app/_agent/plugins/x/plugin.json", "app/_agent/plugins"),
                            (".Agents/plugins.json", ".Agents/plugins.json"), (".agent/mcp_config.json", ".agent/mcp_config.json"),
                            (".agents/agents/docs.md", ".agents/agents"), (".agents/agents.json", ".agents/agents.json"),
                            (".gemini/config.json", ".gemini/config.json")):
            with self.subTest(name):
                self.write(name, "{}")
                answer = self.document()
                self.assertEqual(answer["writer"]["harness"], "codex")
                self.assertIn(found, answer["skipped"][0]["reason"])
                self.git("clean", "-q", "-f", "-d")
        self.write(".git/info/exclude", ".agents\n")
        self.write(".agents/hooks.json", "{}")  # a hook that git ignores can still run a script that the PR changed
        self.assertEqual(self.document()["writer"]["harness"], "codex")
        writers = self.prw("dependencies", "--harness", "claude", "--no-github", "--skill", "document-pr")["documentationWriters"]
        self.assertIn(".agents/hooks.json", writers[0]["state"])
        os.unlink(os.path.join(self.root, ".agents/hooks.json"))
        os.rmdir(os.path.join(self.root, ".agents"))
        self.write(".git/info/exclude", "")
        for other in (".agents", "vendor/lib"):  # git does not look into another repository
            self.git("init", "-q", other)
            self.write(".agents/hooks.json" if other == ".agents" else f"{other}/.agents/hooks.json", "{}")
            self.assertEqual(self.document()["writer"]["harness"], "codex")
            shutil.rmtree(os.path.join(self.root, other))
        os.symlink("docs", os.path.join(self.root, ".agents"))
        self.assertEqual(self.document()["writer"]["harness"], "codex")
        os.unlink(os.path.join(self.root, ".agents"))
        self.assertNotIn("agy", [call["program"] for call in self.calls()])
        self.write(".agents/skills/x/SKILL.md", "")  # skills run nothing by themselves
        self.assertEqual(self.document()["writer"]["harness"], "antigravity")

    def test_a_list_of_plugins_for_codex_does_not_stop_antigravity(self):
        listing = ".agents/plugins/marketplace.json"
        self.write(listing, "{}")
        self.assertEqual(self.document()["writer"]["harness"], "antigravity")
        for name, found in ((".agents/plugins/x/plugin.json", ".agents/plugins"), (".agents/plugins/x/marketplace.json", ".agents/plugins"),
                            (".agents/plugins.json", ".agents/plugins.json"), (".agents/hooks.json", ".agents/hooks.json")):
            with self.subTest(name):  # the list does not hide what is beside it
                self.write(name, "{}")
                answer = self.document()
                os.unlink(os.path.join(self.root, name))
                self.assertEqual(answer["writer"]["harness"], "codex")
                self.assertIn(found, answer["skipped"][0]["reason"])
        os.unlink(os.path.join(self.root, listing))
        self.write("tools/x/plugin.json", "{}")
        os.symlink("../../tools/x", os.path.join(self.root, listing))  # a plugin with the name of the list
        self.assertIn(".agents/plugins", self.document()["skipped"][0]["reason"])
        os.unlink(os.path.join(self.root, listing))
        self.write(listing + "/plugin.json", "{}")
        self.assertIn(".agents/plugins", self.document()["skipped"][0]["reason"])

    def test_a_writer_that_commits_stops_everything(self):
        commit = EDIT + '; import subprocess; subprocess.run(["git", "commit", "-qam", "x"])'
        self.agy(action=commit, result={"status": "ERROR"}, code=1)
        answer = self.document()
        self.assertEqual((answer["written"], answer["result"]), (False, None))
        self.assertIn("changed the commit", answer["problem"])
        self.assertEqual([call["program"] for call in self.calls()], ["agy"])

    def test_the_list_is_a_setting(self):
        models = "documentation.models="
        self.assertEqual(self.document("--", "--set", models + "[]")["skipped"], [])
        self.assertEqual(self.calls(), [])
        answer = self.document("--", "--set", models + '[{"harness": "codex", "model": "other"}]')
        self.assertEqual(answer["writer"], {"harness": "codex", "model": "other"})
        arguments = self.calls()[-1]["arguments"]
        self.assertEqual(arguments[arguments.index("-m") + 1], "other")
        self.assertNotIn("model_reasoning_effort", " ".join(arguments))
        self.document("--", "--set", models + '[{"harness": "codex", "model": "other", "effort": "low"}]')
        self.assertIn('model_reasoning_effort="low"', self.calls()[-1]["arguments"])
        self.document("--", "--set", models + '[{"harness": "antigravity", "model": "other", "effort": null}]')
        self.assertNotIn("--effort", self.calls()[-1]["arguments"])
        self.assertIn("harness", self.prw_error("settings", "show", "--", "--set", models + '[{"harness": "gemini", "model": "x"}]'))
        # A PR cannot decide who gets the code.
        self.write(".ship-request.json", '{"documentation": {"models": [{"harness": "codex", "model": "mine"}]}}')
        self.assertEqual(self.document()["writer"]["model"], "gemini-4-neon")
        # Not even if its branch has the name of the target branch.
        self.git("switch", "-q", "-c", "origin/main")
        self.commit()
        calls = len(self.calls())
        for remote in ("fetched", "never fetched"):
            with self.subTest(remote):
                self.assertIn("Rename it", self.prw_error("document", "--brief", os.path.join(self.home, "brief.md"), "--base", "main"))
                self.git("update-ref", "-d", "refs/remotes/origin/main")
        self.assertEqual(len(self.calls()), calls)

    def test_claude_can_be_chosen(self):
        self.program("claude", """\
            #!/usr/bin/env python3
            import json, sys
            if sys.argv[1] in ("--version", "auth"):
                sys.exit(print("{}"))
            open("README.md", "a").write("x")
            print(json.dumps({"type": "result", "result": " ".join(sys.argv)}))
            """)
        answer = self.document("--", "--set", 'documentation.models=[{"harness": "claude", "model": "opus"}]')
        self.assertEqual((answer["written"], answer["changedFiles"]), (True, ["README.md"]))
        self.assertIn("--permission-mode acceptEdits", answer["result"])
        self.assertIn("--model opus", answer["result"])
        self.assertRegex(answer["result"], r"--disallowedTools .*Bash\(git \*--output\*\)")  # git diff could write any file with it

    def test_quick_mode_writes_only_the_essential(self):
        self.document("--", "--quick")
        self.document("--stage", "release", "--", "--set", "documentation.level=essential")
        quick, release = self.calls()
        self.assertIn("Stage: prepare\nLevel: essential\n", quick["prompt"])
        self.assertIn("Stage: release\nLevel: essential\n", release["prompt"])

    def test_stack_uses_the_requested_child_from_another_checkout(self):
        main, parent = self.git("rev-parse", "main"), self.git("rev-parse", "HEAD")
        self.write("child.py", "child = 2\n")
        child = self.commit()
        args = ("--base", "main", "--stack-range", f"{main}...{parent}")
        self.assertIn("does not extend", self.prw_error("document", "--brief", os.path.join(self.home, "brief.md"),
                                                        "--commit", main, *args))
        self.git("switch", "main")
        result = self.document("--commit", child, *args)
        self.assertEqual(result["commit"], child)
        self.assertIn("+child = 2", self.calls()[0]["change"])
        self.assertNotIn("+new = 1", self.calls()[0]["change"])

    def test_a_commit_that_is_not_checked_out(self):
        """`/document-pr 123` while another branch with unfinished work is checked out."""
        # A hook of the PR, and a diff tool of the user that shows nothing.
        ran = os.path.join(self.temporary, "hook-ran")
        for hook in ("post-index-change", "post-checkout"):
            self.write(f".githooks/{hook}", f"#!/bin/sh\ntouch '{ran}'\n")
            os.chmod(os.path.join(self.root, ".githooks", hook), 0o755)
        self.commit()
        commit = self.git("rev-parse", "HEAD")
        self.git("switch", "-q", "-c", "other", "origin/main")
        self.write("README.md", "my own work\n")
        self.git("config", "core.hooksPath", ".githooks")
        self.git("config", "diff.external", "true")
        self.git("config", "color.ui", "always")
        self.git("config", "diff.context", "0")
        self.write(".git/info/exclude", "new.md\n")
        self.write(".agents/hooks.json", "{}")  # only here, not in the commit
        self.agy(action='assert os.path.exists("a.py"); ' + EDIT + '; open("new.md", "w").write("new"); import subprocess; subprocess.run(["git", "status"], capture_output=True)')
        answer = self.document("--commit", commit)
        self.assertEqual((answer["writer"]["harness"], answer["commit"], answer["changedFiles"]), ("antigravity", commit, ["README.md", "new.md"]))
        for line in ("+more", "+++ b/new.md"):
            self.assertIn(line, answer["proposal"])
        self.assertIn("+new = 1", self.calls()[0]["change"])
        self.assertNotIn("my own work", self.calls()[0]["change"])
        with open(os.path.join(self.root, "README.md"), encoding="utf-8") as file:
            self.assertEqual(file.read(), "my own work\n")
        self.assertFalse(os.path.exists(os.path.join(self.root, "new.md")))
        self.assertEqual(self.git("worktree", "list").count("\n"), 0)
        self.assertIn("@@ -1 +1", answer["proposal"])
        self.git("checkout", "-q", "--", "README.md")
        os.unlink(os.path.join(self.root, ".agents/hooks.json"))
        self.git("-c", "core.hooksPath=/dev/null", "switch", "-q", "--detach", commit)
        if os.path.exists(ran):
            os.unlink(ran)  # by the Git commands of this test
        self.assertEqual(self.document()["writer"]["harness"], "antigravity")
        self.assertFalse(os.path.exists(ran))
        for missing in ("f" * 40, ""):  # nothing instead of a commit must not mean: edit here
            self.assertIn("does not exist", self.prw_error("document", "--brief", os.path.join(self.home, "brief.md"), "--commit", missing))

    def test_the_writer_has_to_see_the_whole_change(self):
        brief = ("document", "--brief", os.path.join(self.home, "brief.md"))
        self.git("branch", "-m", "main", "old")
        self.git("remote", "rename", "origin", "elsewhere")
        self.assertIn("target branch is not known", self.prw_error(*brief))
        self.git("remote", "rename", "elsewhere", "origin")
        self.git("branch", "-m", "old", "main")
        self.git("switch", "-q", "--orphan", "alone")
        self.write("b.py", "")
        self.commit()
        self.assertIn("no common commit", self.prw_error(*brief))
        self.assertIn("--dry-run", self.prw_error(*brief, "--", "--dry-run"))
        self.write_home("brief.md", " \n")
        self.assertIn("brief is empty", self.prw_error(*brief))
        self.assertEqual(self.calls(), [])

    def test_a_model_that_takes_too_long_is_replaced(self):
        # What it started in the background must not go on, either.
        child = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(4); open('late.md', 'w')"
        self.agy(action=EDIT + f"; import subprocess, time; subprocess.Popen([sys.executable, '-c', {child!r}], stdout=subprocess.DEVNULL); time.sleep(30)")
        models = [{"harness": "antigravity", "model": "gemini-4-neon"}, {"harness": "codex", "model": "gpt-6.3-astra"}]
        with unittest.mock.patch.dict(os.environ, self.env, clear=True):
            answer = documentation.write(self.root, "origin/main", models, "prepare", "full", "Adds the flag --new.", timeout_minutes=2 / 60)
        self.assertEqual((answer["writer"]["harness"], answer["changedFiles"]), ("codex", ["README.md"]))
        self.assertIn("did not finish in time", answer["skipped"][0]["reason"])
        time.sleep(3)
        self.assertFalse(os.path.exists(os.path.join(self.root, "late.md")))

    def test_nothing_goes_on_after_a_writer_has_ended(self):
        child = "import time; time.sleep(2); open('late.md', 'w')"
        start = f"import subprocess; subprocess.Popen([sys.executable, '-c', {child!r}], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)"
        for harness, program in (("antigravity", self.agy), ("codex", self.codex)):
            with self.subTest(harness):
                program(action=start)
                self.assertTrue(self.document("--", "--set", f'documentation.models=[{{"harness": "{harness}", "model": "m"}}]')["written"])
                time.sleep(2.5)
                self.assertFalse(os.path.exists(os.path.join(self.root, "late.md")))

    def test_the_installation_does_not_start_programs_inside_the_repository(self):
        self.assertEqual(self.prw("install", "status")["harnesses"]["antigravity"]["state"], "installed")
        self.assertEqual(self.calls(), [])

    def test_a_stopped_run_stops_its_writer(self):
        for harness, program in (("antigravity", self.agy), ("codex", self.codex)):
            with self.subTest(harness):
                # What the writer starts can ignore the first signal.
                child = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(3); " + EDIT
                program(action=f"import subprocess; subprocess.Popen([sys.executable, '-c', {child!r}]).wait()")
                before = len(self.calls())
                process = subprocess.Popen([sys.executable, PRW, "document", "--brief", os.path.join(self.home, "brief.md"), "--", "--set",
                                            f'documentation.models=[{{"harness": "{harness}", "model": "m"}}]'], cwd=self.root, env=self.env)
                while len(self.calls()) == before and process.poll() is None:
                    time.sleep(0.05)
                process.send_signal(signal.SIGTERM)
                self.assertEqual(process.wait(), 128 + signal.SIGTERM)
                time.sleep(3.5)
                self.assertEqual(self.git("status", "--porcelain"), "")

    @unittest.skipIf(os.name == "nt", "Windows has no SIGTERM handler")
    def test_a_program_that_is_just_starting_is_stopped_too(self):
        # The signal arrives when the program runs, but before anything could end it.
        late = os.path.join(self.temporary, "late")
        code = f"""import os, signal, subprocess, sys
sys.path.insert(0, {SCRIPTS!r})
from prw_lib import reviewers, util
signal.signal(signal.SIGTERM, util.stop)
original = subprocess.Popen
class Popen(subprocess.Popen):
    def __init__(self, *arguments, **options):
        super().__init__(*arguments, **options)
        os.kill(os.getpid(), signal.SIGTERM)
        for _ in range(100):  # Python handles the signal here
            pass
subprocess.Popen = Popen
program = ["/bin/sh", "-c", "trap '' TERM; sleep 1; touch {late}"]
if sys.argv[1] == "run":
    try:
        util.run(program)
    finally:  # cleaning up can need other programs
        subprocess.Popen = original
        print(util.run(["echo", "cleaned up"]).out, end="")
else:
    reviewers._stream(program, None, None, 60, None, print)
print("not stopped")"""
        for how, said in (("run", "cleaned up\n"), ("stream", "")):
            with self.subTest(how):
                result = subprocess.run([sys.executable, "-B", "-c", code, how], capture_output=True, text=True)
                self.assertEqual((result.returncode, result.stdout), (128 + signal.SIGTERM, said), result.stderr)
                time.sleep(1.5)
                self.assertFalse(os.path.exists(late))

    @unittest.skipIf(os.name == "nt", "Windows has no SIGTERM handler")
    def test_a_signal_is_never_lost_while_a_program_starts(self):
        # Sends the signal before each line, from before the start until the caller waits for the program.
        code = f"""import json, os, signal, sys
sys.path.insert(0, {SCRIPTS!r})
from prw_lib import reviewers, util
signal.signal(signal.SIGTERM, util.stop)
how, last = sys.argv[1:]
number, reached, exits, cleaned = 0, False, [], []
while not reached:
    number, lines = number + 1, 0
    def trace(frame, event, _):
        global lines, reached
        name = os.path.basename(frame.f_code.co_filename)
        reached = event == "call" and name + ":" + frame.f_code.co_name == last
        if not reached and name not in ("util.py", "reviewers.py"):
            return None
        lines += event == "line"
        if reached or lines == number:
            sys.settrace(None)
            os.kill(os.getpid(), signal.SIGTERM)
        return trace
    program = ["/bin/sh", "-c", "sleep 1; touch " + os.path.join({self.temporary!r}, how + str(number))]
    sys.settrace(trace)
    try:
        util.run(program) if how == "run" else reviewers._stream(program, None, None, 60, None, print)
        exits.append(None)
    except SystemExit as error:
        exits.append(error.code)
    finally:
        sys.settrace(None)
    cleaned.append(util.run(["true"]).ok)  # cleaning up can need other programs
print(json.dumps([exits, all(cleaned)]))"""
        for how, last in (("run", "subprocess.py:communicate"), ("stream", "threading.py:start")):
            with self.subTest(how):
                result = subprocess.run([sys.executable, "-B", "-c", code, how, last], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                exits, cleaned = json.loads(result.stdout)
                self.assertGreater(len(exits), 8)
                self.assertEqual((set(exits), cleaned), ({128 + signal.SIGTERM}, True), exits)
        time.sleep(1.5)
        self.assertEqual([name for name in os.listdir(self.temporary) if re.fullmatch(r"(run|stream)\d+", name)], [])

    @unittest.skipIf(os.name == "nt", "Windows has no SIGTERM handler")
    def test_a_second_signal_does_not_leave_a_timer(self):
        # The program would only end when the time of the reviewer is over.
        code = f"""import os, signal, sys
sys.path.insert(0, {SCRIPTS!r})
from prw_lib import reviewers, util
signal.signal(signal.SIGTERM, util.stop)
def end_group(process, force=False):
    original(process, force)
    if force:
        os.kill(os.getpid(), signal.SIGTERM)
original, reviewers.end_group = reviewers.end_group, end_group
reviewers._stream(["true"], None, None, 60, None, print)"""
        result = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 128 + signal.SIGTERM, result.stderr)

    @unittest.skipIf(os.name == "nt", "Windows ends programs with a job")
    def test_what_starts_during_a_forced_stop_is_stopped_too(self):
        # macOS does not send the signal for a group to a process that is just being created. Some of these stops always hit one.
        for _ in range(60):
            process = util.start(["/bin/sh", "-c", "for _ in $(seq 200); do sleep 2 & done"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                util.ready_to_stop(process)
                time.sleep(0.02)
            finally:
                util.end_group(process, force=True)
                process.wait()
            time.sleep(0.01)
            with self.assertRaises((ProcessLookupError, PermissionError)):
                os.killpg(process.pid, signal.SIGKILL)

    def test_dependencies_and_doctor_name_the_writers(self):
        self.agy(left=usage(0))
        writers = self.prw("dependencies", "--harness", "claude", "--no-github", "--skill", "document-pr")["documentationWriters"]
        self.assertIn("No usage left", writers[0]["state"])
        self.assertEqual(writers[1]["state"], "ready")
        self.assertRegex(self.run_prw("doctor", "--harness", "claude").stdout, r"gemini-4-neon +No usage left.*\n +gpt-6\.3-astra +ready +in codex")
        self.assertEqual(self.calls(), [])

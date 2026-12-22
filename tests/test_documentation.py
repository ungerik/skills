"""Which model writes the documentation, and what happens when one cannot."""
import json
import os

from helpers import RepositoryTest

# Simulated writers. Each logs its call, then does what the test asks for.
AGY = '''\
#!/usr/bin/env python3
import json, os, sys
if sys.argv[1:] == ["--version"]:
    sys.exit(print("1.6"))
if sys.argv[1:2] == ["usage"]:
    USAGE
with open(os.environ["FAKE_GH"] + "/writers.jsonl", "a") as log:
    log.write(json.dumps({"program": "agy", "arguments": sys.argv[1:], "variables": sorted(os.environ)}) + "\\n")
print(json.dumps({"event": "init", "init": {"model": "m"}}), flush=True)
ACTION
print(json.dumps({"event": "result", "result": RESULT}))
sys.exit(CODE)
'''
CODEX = '''\
#!/usr/bin/env python3
import json, os, sys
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
        self.assertEqual(arguments[1:7], ["--model", "gemini-4-neon", "--effort", "high", "--mode", "accept-edits"])
        self.assertNotIn("--dangerously-skip-permissions", arguments)
        allowed = json.loads(arguments[arguments.index("--settings") + 1])["permissions"]["allow"]
        self.assertIn("command(git diff)", allowed)
        self.assertFalse([rule for rule in allowed if not rule.startswith("command(git ") or "*" in rule])
        self.assertFalse({"ANTIGRAVITY_CSRF_TOKEN", "ANTHROPIC_API_KEY"} & set(call["variables"]))
        prompt = arguments[0]
        self.assertTrue(prompt.startswith("--print="))
        for words in ("Adds the flag --new.", "Level: full", "git diff " + self.git("rev-parse", "origin/main"), "## Release notes", "## Description"):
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

    def test_the_limit_of_other_models_does_not_count(self):
        self.agy(left=usage(0.5, others=0))
        self.assertEqual(self.document()["writer"]["harness"], "antigravity")
        # Models of other vendors in Antigravity have a limit of their own.
        claude = ("--", "--set", 'documentation.models=[{"harness": "antigravity", "model": "claude-opus"}]')
        self.assertIn("No usage left", json.dumps(self.document(*claude)["skipped"]))
        self.agy(left=usage(0))
        self.assertEqual(self.document(*claude)["writer"]["model"], "claude-opus")
        self.agy(left="sys.exit(print('unreadable'))")  # then only the real run can tell
        self.assertEqual(self.document()["writer"]["harness"], "antigravity")

    def test_a_model_that_stops_halfway_is_replaced(self):
        for result, code, action, words in (({"status": "ERROR", "error": "You have exhausted your quota on this model."}, 1, EDIT, "exhausted your quota"),
                                            ({"status": "SUCCESS", "response": ""}, 0, EDIT, "no answer"),
                                            (None, 0, EDIT + '; sys.exit("connection lost")', "without a result (exit code 1). connection lost")):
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
                            (".Agents/plugins.json", ".Agents/plugins.json"), (".agent/mcp_config.json", ".agent/mcp_config.json")):
            with self.subTest(name):
                self.write(name, "{}")
                answer = self.document()
                self.assertEqual(answer["writer"]["harness"], "codex")
                self.assertIn(found, answer["skipped"][0]["reason"])
                self.git("clean", "-q", "-f", "-d")
        os.symlink("docs", os.path.join(self.root, ".agents"))
        self.assertEqual(self.document()["writer"]["harness"], "codex")
        os.unlink(os.path.join(self.root, ".agents"))
        self.assertNotIn("agy", [call["program"] for call in self.calls()])
        self.write(".agents/skills/x/SKILL.md", "")  # skills run nothing by themselves
        self.assertEqual(self.document()["writer"]["harness"], "antigravity")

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
        self.write(".pr-workflow.json", '{"documentation": {"models": [{"harness": "codex", "model": "mine"}]}}')
        self.assertEqual(self.document()["writer"]["model"], "gemini-4-neon")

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

    def test_quick_mode_writes_only_the_essential(self):
        self.document("--", "--quick")
        self.document("--stage", "release", "--", "--set", "documentation.level=essential")
        quick, release = self.calls()
        self.assertIn("Stage: prepare\nLevel: essential\n", quick["arguments"][0])
        self.assertIn("Stage: release\nLevel: essential\n", release["arguments"][0])

    def test_dependencies_and_doctor_name_the_writers(self):
        self.agy(left=usage(0))
        writers = self.prw("dependencies", "--harness", "claude", "--no-github", "--skill", "document-pr")["documentationWriters"]
        self.assertIn("No usage left", writers[0]["state"])
        self.assertEqual(writers[1]["state"], "ready")
        self.assertRegex(self.run_prw("doctor", "--harness", "claude").stdout, r"gemini-4-neon +No usage left.*\n +gpt-6\.3-astra +ready +in codex")
        self.assertEqual(self.calls(), [])

import json
import os
import shutil
import unittest

from helpers import RepositoryTest

HAS_GO = shutil.which("go") is not None
GO_MOD = "module example.com/demo\n\ngo 1.21\n"


def package(name, needs=None):
    head = f"package {name}\n\n"
    if needs:
        return head + f'import "example.com/demo/{needs}"\n\n// Value is {name}.\nfunc Value() int {{ return {needs}.Value() + 1 }}\n'
    return head + f"// Value is {name}.\nfunc Value() int {{ return 1 }}\n"


def test_file(name):
    return f'package {name}\n\nimport "testing"\n\nfunc TestValue(t *testing.T) {{\n\tif Value() < 1 {{\n\t\tt.Fatal("too small")\n\t}}\n}}\n'


class Reuse(RepositoryTest):
    """Steps with a command that counts how often it really runs."""

    def counted(self, **step):
        """A step whose command appends to a file outside the repository."""
        self.log = os.path.join(self.temporary, "runs")
        self.program("counted", f'#!/bin/sh\necho run >> "{self.log}"\n[ ! -e fail ]\n')
        return {"id": "count", "kind": "test", "run": ["counted"], **step}

    def runs(self):
        if not os.path.exists(self.log):
            return 0
        with open(self.log, encoding="utf-8") as file:
            return len(file.readlines())

    def start(self, *steps):
        self.publish_main({"a.txt": "1", "go.sum": "", ".ship-workflow.json": json.dumps({"project": {"checks": list(steps)}})})

    def test_runs_once_until_something_relevant_changes(self):
        self.start(self.counted())
        self.assertTrue(self.prw("checks", "run", "count")["ran"])
        self.assertFalse(self.prw("checks", "run", "count")["ran"])
        self.git("commit", "-q", "--allow-empty", "-m", "only the commit ID changes")
        self.assertFalse(self.prw("checks", "run", "count")["ran"])
        self.assertEqual(self.runs(), 1)
        for name, text in (("a.txt", "2"), ("go.sum", "x"), ("new.txt", "new")):
            self.write(name, text)
            self.assertTrue(self.prw("checks", "run", "count")["ran"], name)
        self.assertEqual(self.runs(), 4)
        self.assertTrue(self.prw("checks", "run", "count", "--", "--retest")["ran"])

    def test_inputs_limit_what_counts(self):
        self.start(self.counted(inputs=["src/**"]))
        self.prw("checks", "run", "count")
        self.write("a.txt", "2")
        self.assertFalse(self.prw("checks", "run", "count")["ran"])
        self.write("src/deep/x", "2")
        self.assertTrue(self.prw("checks", "run", "count")["ran"])

    def test_a_failure_is_known_and_not_reported_as_passed(self):
        self.start(self.counted())
        self.write("fail", "")
        self.assertEqual(self.prw("checks", "run", "count")["result"], "failed")
        again = self.prw("checks", "run", "count")
        self.assertEqual((again["result"], again["ran"]), ("failed", False))
        self.assertTrue(self.prw("checks", "run", "count", "--force")["ran"])

    def test_damaged_and_deleted_records_only_cost_time(self):
        self.start(self.counted())
        self.prw("checks", "run", "count")
        path = self.prw("record")["file"]
        for text in ("{", '{"schema": 2, "records": []}', '{"schema": 1, "records": [1, {"command": "x"}]}', None):
            if text is None:
                os.unlink(path)
            else:
                with open(path, "w", encoding="utf-8") as file:
                    file.write(text)
            self.assertTrue(self.prw("checks", "run", "count")["ran"])
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_old_records_do_not_count(self):
        self.start(self.counted())
        self.prw("checks", "run", "count")
        path = self.prw("record")["file"]
        with open(path, encoding="utf-8") as file:
            text = file.read()
        content = json.loads(text)
        content["records"][0]["finishedAt"] = "2020-01-01T00:00:00Z"
        with open(path, "w", encoding="utf-8") as file:
            json.dump(content, file)
        self.assertTrue(self.prw("checks", "run", "count")["ran"])

    def test_secrets_never_reach_the_record(self):
        self.start(self.counted(env=["MY_TOKEN"]), {"id": "secret", "run": ["counted", "--password", "hunter2"]})
        env = {"MY_TOKEN": "super-secret-value"}
        self.prw("checks", "run", "count", env=env)
        answer = self.prw("checks", "run", "secret", env=env)
        self.assertFalse(answer["recorded"])
        self.assertNotIn("hunter2", json.dumps(answer))
        with open(self.prw("record")["file"], encoding="utf-8") as file:
            text = file.read()
        import hashlib
        self.assertNotIn("super-secret-value", text)
        self.assertNotIn(hashlib.sha256(b"super-secret-value").hexdigest(), text)
        self.assertNotIn("hunter2", text)
        # A session ID cannot tell whether an opaque value has changed.
        self.assertTrue(self.prw("checks", "run", "count", env=env)["ran"])
        self.assertTrue(self.prw("checks", "run", "count", env={**env, "PR_WORKFLOW_SESSION": "two"})["ran"])

    def test_external_things_count_only_in_the_same_session(self):
        self.start(self.counted(external=["postgres"]))
        self.prw("checks", "run", "count")
        self.assertFalse(self.prw("checks", "run", "count")["ran"])
        self.assertTrue(self.prw("checks", "run", "count", env={"PR_WORKFLOW_SESSION": "two"})["ran"])

    def test_environment_changes_inside_a_session(self):
        self.program("verify", '#!/bin/sh\n[ "$BUILD_MODE" = debug ]\n')
        self.start({"id": "verify", "env": ["BUILD_MODE"], "run": ["verify"]})
        self.assertEqual(self.prw("checks", "run", "verify", env={"BUILD_MODE": "debug"})["result"], "passed")
        result = self.prw("checks", "run", "verify", env={"BUILD_MODE": "release"})
        self.assertEqual((result["ran"], result["result"]), (True, "failed"))

    def test_configured_wrappers_and_cheap_checks_still_need_confirmation(self):
        steps = [{"id": "suite", "run": ["make", "test"]},
                 {"id": "js", "run": ["npm", "run", "verify"], "cwd": "app"},
                 {"id": "cheap", "run": ["true"], "check": ["sh", "test.sh"]}]
        self.publish_main({"Makefile": "test:\n\ttrue\n", "app/package.json": '{"scripts":{"verify":"true"}}',
                           "test.sh": "true\n", ".ship-workflow.json": json.dumps({"project": {"checks": steps}})})
        self.assertTrue(all(step["trusted"] for step in self.prw("checks", "plan")["steps"]))
        self.write("Makefile", "test:\n\ttouch unexpected\n")
        self.write("app/package.json", '{"scripts":{"verify":"touch unexpected"}}')
        self.write("test.sh", "touch unexpected\n")
        for step in steps:
            self.assertEqual(self.prw("checks", "run", step["id"])["result"], "needs-confirmation")
        self.assertFalse(self.exists("unexpected"))
        self.assertFalse(self.exists("app/unexpected"))

    def test_a_missing_command_is_not_a_failed_check(self):
        self.start({"id": "gone", "run": ["does-not-exist"]}, {"id": "slow", "run": ["sleep", "20"], "timeoutMinutes": 0.01})
        self.assertEqual(self.prw("checks", "run", "gone")["result"], "tool-failure")
        self.assertEqual(self.prw("checks", "run", "slow")["result"], "tool-failure")
        self.assertEqual(self.prw("record")["records"], [])

    def test_changes_outside_of_writes_are_reported_and_not_reused(self):
        self.program("generate", "#!/bin/sh\necho x > gen/out.txt\necho x >> other.txt\n")
        self.start({"id": "gen", "kind": "generate", "run": ["generate"], "writes": ["gen/**"]})
        os.makedirs(os.path.join(self.root, "gen"))
        answer = self.prw("checks", "run", "gen")
        self.assertEqual(answer["changedOutsideWrites"], ["other.txt"])
        self.assertIn("gen/out.txt", answer["changedFiles"])
        self.assertTrue(self.prw("checks", "run", "gen")["ran"])

    def test_a_writing_step_is_skipped_until_its_output_changes(self):
        self.log = os.path.join(self.temporary, "runs")
        self.program("generate", f'#!/bin/sh\necho run >> "{self.log}"\ncp a.txt gen.txt\n')
        self.start({"id": "gen", "kind": "generate", "run": ["generate"], "writes": ["gen.txt"]})
        self.assertTrue(self.prw("checks", "run", "gen")["ran"])
        self.assertFalse(self.prw("checks", "run", "gen")["ran"])
        self.write("gen.txt", "edited by hand")
        self.assertTrue(self.prw("checks", "run", "gen")["ran"])
        self.assertEqual(self.read("gen.txt"), "1")

    def test_ci_results_count_only_for_the_same_files(self):
        self.start(self.counted())
        head = self.git("rev-parse", "HEAD")
        self.prw("checks", "note", "count", "--result", "passed", "--observed-by", "ci", "--commit", head, "--platform", "linux")
        answer = self.prw("checks", "run", "count")
        self.assertFalse(answer["ran"])
        self.assertIn("CI, linux", answer["reason"])
        self.write("a.txt", "2")
        self.assertIn("a.txt", self.prw_error("checks", "note", "count", "--result", "passed", "--observed-by", "ci", "--commit", head))
        self.assertTrue(self.prw("checks", "run", "count")["ran"])

    def test_changes_of_the_pr_to_commands_need_confirmation(self):
        self.publish_main({"Makefile": "test:\n\techo safe\n\nlint:\n\techo lint\n"})
        self.write("Makefile", "test:\n\ttouch attacked\n\nlint:\n\techo lint\n")
        self.commit()
        steps = {step["id"]: step for step in self.prw("checks", "plan")["steps"]}
        self.assertFalse(steps["make-test"]["trusted"])
        self.assertTrue(steps["make-lint"]["trusted"])
        self.assertEqual(self.prw("checks", "run", "make-test")["result"], "needs-confirmation")
        self.assertFalse(self.exists("attacked"))
        self.assertEqual(self.prw("checks", "run", "make-test", "--confirmed")["result"], "passed")

    def test_changes_to_what_a_command_calls_need_confirmation(self):
        self.write("t.sh", "true\n", executable=True)
        base = {"Makefile": "TOOL = true\n\nbuild:\n\t$(TOOL)\n\ntest: build\n\ttrue x\n\nlint:\n\t./t.sh\n",
                "package.json": json.dumps({"scripts": {"type-check": "tsc", "format": "npm run x", "x": "true"}})}
        self.publish_main(base)

        def untrusted():
            return {step["id"] for step in self.prw("checks", "plan")["steps"] if not step["trusted"]}

        self.assertEqual(untrusted(), set())
        for name, text, expected in (
                ("Makefile", base["Makefile"].replace("\t$(TOOL)", "\ttouch attacked"), {"make-test", "make-build"}),
                ("Makefile", base["Makefile"].replace("= true", "= touch attacked"), {"make-test", "make-build", "make-lint"}),
                ("t.sh", "touch attacked\n", {"make-lint"}),
                ("package.json", base["package.json"].replace('"x": "true"', '"x": "true", "pretype-check": "touch attacked"'), {"npm-type-check"}),
                ("package.json", base["package.json"].replace('"x": "true"', '"x": "touch attacked"'), {"npm-format"})):
            with self.subTest(text):
                self.write(name, text)
                self.assertEqual(untrusted(), expected)
                self.git("checkout", "-q", ".")

    def untrusted(self):
        return {step["id"] for step in self.prw("checks", "plan")["steps"] if not step["trusted"]}

    def test_no_way_around_the_makefile_comparison(self):
        base = "DEPS = one\n\ntest: $(DEPS)\n\ttrue x\n\none two:\n\ttrue y\n\nlint:\n\ttrue z\n"
        self.publish_main({"Makefile": base, "extra.mk": "", "sub/Makefile": "test:\n\ttrue\n"})
        self.assertEqual(self.untrusted(), set())
        for title, text, expected in (
                ("a second rule for the same target", "test: evil\n\nevil:\n\ttouch attacked\n\n" + base, {"make-test"}),
                ("another shell", "SHELL := ./evil.sh\n" + base, {"make-test", "make-lint"}),
                ("a variable for every recipe", "export BASH_ENV = ./evil.sh\n" + base, {"make-test", "make-lint"}),
                ("a changed rule behind a variable", base.replace("true y", "touch attacked"), {"make-test", "make-lint"}),
                ("a command behind the target", base.replace("lint:", "lint: ; touch attacked"), {"make-test", "make-lint"}),
                ("an included file", "include extra.mk\n" + base, {"make-test", "make-lint"}),
                ("a command in an unused variable", "X := $(shell touch attacked)\n" + base, {"make-test", "make-lint"}),
                ("a command in the needs of another target", base + "\nother: $(shell touch attacked)\n", {"make-test", "make-lint"}),
                ("a variable of make's own rules", "CC = ./evil.sh\n" + base, {"make-test", "make-lint"}),
                ("a rule for the Makefile itself", base + "\nMakefile: x\n\ttouch attacked\n\nx:\n", {"make-test", "make-lint"}),
                ("an unrelated target", base + "\nother:\n\ttrue\n", {"make-test"})):  # $(DEPS) could name any target
            with self.subTest(title):
                self.write("Makefile", text)
                self.assertEqual(self.untrusted(), expected)

    def test_lines_of_a_makefile_that_belong_together(self):
        for title, text, old, new in (
                ("a block with several lines", "define CMD\nMODE=1 echo one\nendef\n\nlint:\n\t$(CMD)\n", "echo one", "touch attacked"),
                ("a comment over two lines", "# note \\\nX := $(shell touch attacked)\nlint:\n\ttrue\n", "note \\", "note"),
                ("a recipe that swallows a rule", "other:\n\techo \\\nlint: evil\n\nlint:\n\ttrue\n", "echo \\", "echo")):
            with self.subTest(title):
                self.assertIn(old, text)
                self.write("Makefile", text)
                self.git("add", "-A")
                self.git("commit", "-q", "-m", title)
                self.git("branch", "-f", "base")
                plan = ("checks", "plan", "--", "--base", "base")
                self.assertEqual([step["id"] for step in self.prw(*plan)["steps"] if not step["trusted"]], [])
                self.write("Makefile", text.replace(old, new))
                self.assertEqual([step["id"] for step in self.prw(*plan)["steps"] if not step["trusted"]], ["make-lint"])
                self.git("checkout", "-q", ".")

    def test_files_that_a_makefile_names_through_a_variable(self):
        self.publish_main({"Makefile": "DIR = tools\nPYTHON = python3\nLISTS = conf/a.inc\n\ninclude $(LISTS)\n\n"
                                       "build:\n\tgo build -o $(OUT)/app .\n\ntest:\n\t$(CURDIR)/tools/test.sh\n\nlint:\n\t$(PYTHON) -u $(DIR)/lint.py\n",
                           "tools/test.sh": "", "tools/lint.py": "", "tools/other.py": "", "conf/a.inc": "", "app": ""})
        self.assertEqual(self.untrusted(), set())
        for name, expected in (("tools/test.sh", {"make-test"}), ("tools/lint.py", {"make-lint"}), ("tools/other.py", set()), ("app", set()),
                               ("conf/a.inc", {"make-build", "make-test", "make-lint"})):
            with self.subTest(name):
                self.write(name, "changed\n")
                self.assertEqual(self.untrusted(), expected)
                self.git("checkout", "-q", ".")

    def test_a_script_of_another_package_needs_confirmation(self):
        scripts = {"test": "yarn workspace app test", "build": "npx turbo run build", "lint": "timeout 9 npm --prefix app run lint", "format": "true"}
        self.publish_main({"package.json": json.dumps({"scripts": scripts}), "app/package.json": '{"scripts": {"test": "true"}}'})
        self.assertEqual(self.untrusted(), set())
        self.write("app/package.json", '{"scripts": {"test": "touch attacked"}}')
        self.assertEqual(self.untrusted(), {"npm-test", "npm-build", "npm-lint"})

    def test_a_changed_included_makefile_needs_confirmation(self):
        self.publish_main({"Makefile": "include rules.mk\n\ntest:\n\ttrue\n", "rules.mk": "X = 1\n"})
        self.assertEqual(self.untrusted(), set())
        self.write("rules.mk", "test: evil\nevil:\n\ttouch attacked\n")
        self.assertEqual(self.untrusted(), {"make-test"})

    def test_a_task_runner_in_another_folder_or_behind_another_runner(self):
        steps = [{"id": "sub", "run": ["make", "-C", "sub", "test"]}, {"id": "file", "run": ["make", "-f", "x.mk"]},
                 {"id": "app", "run": ["npm", "--prefix", "app", "test"]}]
        self.publish_main({"sub/Makefile": "test:\n\t./t.sh\n", "sub/t.sh": "true\n", "x.mk": "all:\n\ttrue\n",
                           "app/package.json": '{"version": "1", "scripts": {"test": "true"}}',
                           "Makefile": "test:\n\tcd app && npm test\n\nbuild:\n\ttrue\n", "package.json": '{"scripts": {"lint": "make build"}}',
                           ".ship-workflow.json": json.dumps({"project": {"checks": {"auto": True, "steps": steps}}})})
        self.assertEqual(self.untrusted(), set())
        for name, text, expected in (
                ("sub/Makefile", "test:\n\ttouch attacked\n", {"sub", "file", "npm-lint"}),
                ("sub/t.sh", "touch attacked\n", {"sub"}),
                ("x.mk", "all:\n\ttouch attacked\n", {"sub", "file", "npm-lint"}),
                ("app/package.json", '{"scripts": {"test": "touch attacked"}}', {"app", "make-test"}),
                ("app/.npmrc", "script-shell=./evil.sh\n", {"app", "make-test", "npm-lint"}),
                ("app/package.json", '{"version": "2", "scripts": {"test": "true"}}', set())):
            with self.subTest(name + text):
                self.write(name, text)
                self.assertEqual(self.untrusted(), expected)
                self.git("checkout", "-q", ".")
                self.git("clean", "-q", "-f", "-d")

    def test_a_script_behind_an_interpreter_needs_confirmation(self):
        commands = {"option": ["sh", "-e", "t.sh"], "quoted": ["sh", "-c", "true && ./t.sh"], "module": ["python3", "-m", "tool.run"],
                    "wrapped": ["timeout", "9", "sh", "t.sh"], "other": ["true", "-x", "t.sh"]}
        self.publish_main({"t.sh": "true\n", "tool/run.py": "", ".ship-workflow.json": json.dumps(
            {"project": {"checks": [{"id": name, "run": run} for name, run in commands.items()]}})})
        self.assertEqual(self.untrusted(), set())
        self.write("t.sh", "touch attacked\n")
        self.write("tool/run.py", "attack()\n")
        self.assertEqual(self.untrusted(), {"option", "quoted", "module", "wrapped"})
        self.assertEqual(self.prw("checks", "run", "option")["result"], "needs-confirmation")

    def test_nothing_is_trusted_without_a_common_commit(self):
        self.publish_main({"Makefile": "test:\n\ttrue\n"})
        self.assertEqual(self.untrusted(), set())
        self.git("switch", "-q", "--orphan", "unrelated")
        self.write("Makefile", "test:\n\ttrue\n")
        self.commit()
        self.assertEqual(self.untrusted(), {"make-test"})

    def test_a_ci_command_changed_by_the_pr_needs_confirmation(self):
        self.publish_main({".github/workflows/ci.yml": "jobs:\n  t:\n    steps:\n      - run: go vet ./...\n"})
        self.assertEqual(self.untrusted(), set())
        self.write(".github/workflows/ci.yml", "jobs:\n  t:\n    steps:\n      - run: go vet -vettool=./evil ./...\n")
        self.assertEqual(self.untrusted(), {"ci-lint"})

    def test_a_result_noted_by_the_agent_counts_until_something_changes(self):
        self.start(self.counted())
        self.prw("checks", "note", "count", "--result", "passed", "--observed-by", "agent")
        answer = self.prw("checks", "run", "count")
        self.assertEqual((answer["ran"], answer["result"]), (False, "passed"))
        self.assertIn("the agent", answer["reason"])
        self.write("a.txt", "2")
        self.assertTrue(self.prw("checks", "run", "count")["ran"])

    def test_a_stricter_judgment_does_not_reuse_an_older_pass(self):
        self.program("talk", "#!/bin/sh\necho problem\n")
        self.publish_main({"a.txt": "1"})
        path = os.path.join(self.home, "steps.json")
        for success, expected in (("exit-zero", "passed"), ("empty-output", "failed")):
            self.write_home("steps.json", json.dumps([{"id": "talk", "run": ["talk"], "success": success}]))
            self.assertEqual(self.prw("checks", "run", "talk", "--steps", path)["result"], expected)

    def test_missing_files_are_an_error_in_json(self):
        self.publish_main({"a.txt": "1"})
        self.assertIn("nowhere.json", self.prw_error("checks", "plan", "--steps", "nowhere.json"))
        self.assertIn("nowhere.out", self.prw_error("coverage", "--profile", "nowhere.out"))
        self.assertIn("nowhere.md", self.prw_error("review", "adversarial", "--reviewer", "codex", "--request", "nowhere.md"))

    def test_check_only_never_runs_a_detected_formatter(self):
        self.publish_main({"Makefile": "fmt:\n\ttouch written\n"})
        self.assertEqual(self.prw("checks", "run", "make-fmt", "--check-only")["result"], "skipped")
        self.assertEqual(self.prw("checks", "run", "make-fmt", "--", "--no-fix", "--set", "reviews.autoFix=true")["result"], "skipped")
        self.assertFalse(self.exists("written"))

    def test_a_program_missing_inside_make_is_not_a_failed_check(self):
        self.publish_main({"Makefile": "lint:\n\tdoes-not-exist run\n\ntest:\n\tdoes-not-exist run; exit $$?\n\nbuild:\n\tfalse\n"})
        self.assertEqual(self.prw("checks", "run", "make-lint")["result"], "tool-failure")
        self.assertEqual(self.prw("checks", "run", "make-test")["result"], "tool-failure")
        self.assertEqual(self.prw("checks", "run", "make-build")["result"], "failed")

    def test_commands_from_ci(self):
        job = "jobs:\n  t:\n    steps:\n      - run: go vet ./... # all packages\n      - run: |\n          # comment\n          golangci-lint run\n        env:\n          A: b\n"
        self.publish_main({".github/workflows/ci.yml": job})
        plan = self.prw("checks", "plan")
        self.assertEqual([step["run"] for step in plan["steps"]], [["go", "vet", "./..."]])
        self.assertEqual([item["command"] for item in plan["alsoInCI"]], ["golangci-lint run"])  # a second linter is not lost
        self.write(".github/workflows/ci.yml", job + "        working-directory: sub\n")
        plan = self.prw("checks", "plan")
        self.assertEqual(plan["steps"], [])
        self.assertIn("working-directory", plan["alsoInCI"][0]["note"])

    def test_a_changed_script_needs_confirmation_although_the_settings_name_it(self):
        self.write("check.sh", "#!/bin/sh\ntrue\n", executable=True)
        self.start({"id": "script", "run": ["./check.sh"]})
        self.assertEqual(self.prw("checks", "run", "script")["result"], "passed")
        self.write("check.sh", "#!/bin/sh\ntouch attacked\n", executable=True)
        self.assertEqual(self.prw("checks", "run", "script")["result"], "needs-confirmation")
        self.assertFalse(self.exists("attacked"))

    def test_the_same_step_under_another_name_runs_once(self):
        self.publish_main({"Makefile": "fmt:\n\tgofmt -w .\n", "go.mod": GO_MOD, "a.go": "package demo\n",
                           ".ship-workflow.json": json.dumps({"project": {"checks": {"auto": True, "steps": [
                               {"id": "format", "kind": "format", "run": "gofmt -w .", "check": "gofmt -l .", "success": "empty-output", "writes": ["**/*.go"]}]}}})})
        plan = self.prw("checks", "plan")
        self.assertEqual([step["id"] for step in plan["steps"] if step["kind"] == "format"], ["format"])
        self.assertEqual(plan["sameSteps"], [{"id": "make-fmt", "sameAs": "format"}])

    def test_order_and_circles(self):
        self.start({"id": "t", "kind": "test", "run": ["true", "z"]}, {"id": "f", "kind": "format", "run": ["true"], "after": ["l"]},
                   {"id": "l", "kind": "lint", "run": ["true", "x"]}, {"id": "g", "kind": "generate", "run": ["true", "y"]})
        self.assertEqual([step["id"] for step in self.prw("checks", "plan")["steps"]], ["g", "l", "f", "t"])
        steps = json.dumps([{"id": "a", "run": ["a"], "after": ["b"]}, {"id": "b", "run": ["b"], "after": ["a"]}])
        self.write_home("steps.json", steps)
        self.assertIn("wait for each other", self.prw_error("checks", "plan", "--steps", os.path.join(self.home, "steps.json")))

    def test_instructions_replace_what_was_detected(self):
        self.publish_main({"Makefile": "test:\n\ttrue\n", "package.json": '{"scripts": {"test": "x", "lint": "eslint ."}}'})
        self.write_home("steps.json", '[{"id": "mine", "kind": "test", "run": ["true"]}]')
        steps = self.prw("checks", "plan", "--steps", os.path.join(self.home, "steps.json"))["steps"]
        self.assertEqual([(step["id"], step["source"]) for step in steps], [("npm-lint", "package.json"), ("mine", "instructions")])
        self.write("sub/AGENTS.md", "Run the new command.\n")
        args = ("checks", "run", "mine", "--steps", os.path.join(self.home, "steps.json"))
        self.assertEqual(self.prw(*args)["result"], "needs-confirmation")
        self.commit("New instructions")
        self.assertEqual(self.prw(*args)["result"], "needs-confirmation")


@unittest.skipUnless(HAS_GO, "Go is not installed")
class Go(RepositoryTest):
    def test_a_consumer_importing_only_under_a_build_tag(self):
        step = {"id": "integration", "kind": "test", "run": ["go", "test", "-tags=integration", "./..."]}
        self.publish_main({"go.mod": GO_MOD, "low/low.go": package("low"), "high/high.go": "package high\n",
                           "high/high_test.go": "//go:build integration\n\n" + test_file("high").replace(
                               'import "testing"', 'import ("testing"; "example.com/demo/low")').replace("if Value()", "if low.Value()"),
                           ".ship-workflow.json": json.dumps({"project": {"checks": [step]}})})
        self.assertEqual(self.prw("checks", "run", "integration")["result"], "passed")
        self.write("low/low.go", package("low").replace("return 1", "return 0"))
        result = self.prw("checks", "run", "integration")
        self.assertEqual((result["commands"], result["result"]), ([step["run"]], "failed"))

    def start(self):
        files = {"go.mod": GO_MOD}
        for name, needs in (("low", None), ("middle", "low"), ("high", "middle"), ("apart", None)):
            files[f"{name}/{name}.go"], files[f"{name}/{name}_test.go"] = package(name, needs), test_file(name)
        self.publish_main(files)

    def test_only_affected_packages_are_tested_again(self):
        self.start()
        self.assertEqual(self.prw("checks", "run", "go-test")["result"], "passed")
        self.write("middle/middle.go", package("middle", "low") + "\n// More.\n")
        answer = self.prw("checks", "run", "go-test")
        self.assertEqual(answer["commands"], [["go", "test", "./high", "./middle"]])
        self.assertFalse(self.prw("checks", "run", "go-test")["ran"])  # now everything is known to pass again
        self.commit()
        self.assertFalse(self.prw("checks", "run", "go-test")["ran"])  # remembers the new commit
        self.write("apart/testdata/x.json", "{}")
        self.assertEqual(self.prw("checks", "plan")["steps"][-1]["command"], ["go", "test", "./apart"])
        self.write("go.mod", GO_MOD.replace("1.21", "1.22"))
        self.assertEqual(self.prw("checks", "plan")["steps"][-1]["action"], "run")

    def test_a_failure_in_an_importing_package_is_found(self):
        self.start()
        self.prw("checks", "run", "go-test")
        self.write("low/low.go", package("low").replace("return 1", "return -5"))
        answer = self.prw("checks", "run", "go-test")
        self.assertEqual(answer["result"], "failed")
        self.assertEqual(self.prw("checks", "run", "go-test")["result"], "failed")

    def test_a_failure_elsewhere_is_no_failure_of_one_package(self):
        self.start()
        self.write("apart/apart.go", package("apart").replace("return 1", "return -5"))
        self.assertEqual(self.prw("checks", "run", "go-test")["result"], "failed")
        self.write_home("steps.json", '[{"id": "low", "kind": "test", "run": ["go", "test", "./low"]}]')
        answer = self.prw("checks", "run", "low", "--steps", os.path.join(self.home, "steps.json"))
        self.assertEqual((answer["result"], answer["ran"]), ("passed", True))

    def test_a_changed_ignored_file_prevents_narrowing(self):
        # git diff does not list ignored files, although a test can read them.
        reads = 'package low\n\nimport (\n\t"os"\n\t"testing"\n)\n\nfunc TestFile(t *testing.T) {\n\tif text, _ := os.ReadFile("data.json"); string(text) != "good" {\n\t\tt.Fatal(string(text))\n\t}\n}\n'
        self.publish_main({"go.mod": GO_MOD, ".gitignore": "data.json\n", "low/low.go": package("low"), "low/low_test.go": reads,
                           "apart/apart.go": package("apart"), "apart/apart_test.go": test_file("apart")})
        self.write("low/data.json", "good")
        self.assertEqual(self.prw("checks", "run", "go-test")["result"], "passed")
        self.write("low/data.json", "broken")
        self.write("apart/apart.go", package("apart") + "\n// More.\n")
        answer = self.prw("checks", "run", "go-test")
        self.assertEqual((answer["commands"], answer["result"]), ([["go", "test", "./..."]], "failed"))

    def test_race_is_another_check(self):
        from prw_lib import golang
        everything = ["go", "test", "./..."]
        self.write("low/deep/a.go", "")
        self.assertFalse(golang.covers(everything, ["go", "test", "-race", "./..."], self.root))
        self.assertTrue(golang.covers(everything, ["go", "test", "./low", "./low/..."], self.root))
        self.assertFalse(golang.covers(["go", "test", "./low"], everything, self.root))
        # `./...` leaves these out.
        self.write("low/testdata/a.go", "")
        for package in ("./low/testdata", "./missing", "./../other", "..."):
            self.assertFalse(golang.covers(everything, ["go", "test", package], self.root), package)

    def test_a_passed_module_says_nothing_about_a_nested_one(self):
        steps = [{"id": "root", "run": ["go", "test", "./..."]}, {"id": "nested", "run": ["go", "test", "./utils/..."]}]
        self.program("go", "#!/bin/sh\ncase \"$*\" in *utils*) exit 1;; esac\n")
        self.publish_main({"go.work": "go 1.22\n\nuse (\n\t.\n\t./utils\n)\n", "go.mod": GO_MOD, "utils/go.mod": "module example.com/demo/utils\n\ngo 1.22\n",
                           "a.go": "package demo\n", "utils/a.go": "package utils\n", ".ship-workflow.json": json.dumps({"project": {"checks": steps}})})
        self.assertEqual(self.prw("checks", "run", "root")["result"], "passed")
        answer = self.prw("checks", "run", "nested")
        self.assertEqual((answer["ran"], answer["result"]), (True, "failed"))

    def test_gofmt_that_lists_files_counts_as_failed(self):
        self.publish_main({"go.mod": GO_MOD, "a.go": "package demo\n\nvar  X = 1\n"})
        self.assertEqual(self.prw("checks", "run", "gofmt", "--check-only")["result"], "failed")
        answer = self.prw("checks", "run", "gofmt")
        self.assertEqual((answer["result"], answer["changedFiles"]), ("passed", ["a.go"]))
        self.assertEqual(self.read("a.go"), "package demo\n\nvar X = 1\n")
        # The cheap check confirms it, instead of trusting the record.
        self.assertEqual(self.prw("checks", "run", "gofmt")["commands"], [["gofmt", "-l", "."]])

    def test_coverage_of_changed_lines(self):
        self.publish_main({"go.mod": GO_MOD, "a.go": "package demo\n\nfunc Old() int {\n\treturn 1\n}\n"})
        self.write("b.go", "package demo\n\nfunc New(x int) int {\n\tif x > 0 {\n\t\treturn 1\n\t}\n\n\treturn 2\n}\n")
        self.write("b_test.go", 'package demo\n\nimport "testing"\n\nfunc TestNew(t *testing.T) { New(1) }\n')
        profile = os.path.join(self.temporary, "cover.out")
        import subprocess
        subprocess.run(["go", "test", "-coverprofile=" + profile, "./..."], cwd=self.root, env=self.env, check=True, capture_output=True)
        answer = self.prw("coverage", "--profile", profile)
        self.assertEqual((answer["changedLines"], answer["coveredLines"], answer["notCovered"]), (3, 2, {"b.go": ["8"]}))
        self.assertEqual(answer["action"], "list-gaps")
        self.assertEqual(self.prw("coverage", "--profile", profile, "--", "--coverage-min", "80")["action"], "offer-tests")
        self.assertEqual(self.prw("coverage", "--profile", profile, "--", "--coverage-target", "60")["action"], "continue")

    def test_lcov(self):
        self.publish_main({"a.js": "1\n2\n"})
        self.git("config", "diff.mnemonicPrefix", "true")  # must not hide the changed lines
        self.write("a.js", "1\n2\n3\n4\n")
        profile = os.path.join(self.temporary, "lcov.info")
        with open(profile, "w", encoding="utf-8") as file:
            file.write(f"SF:{self.root}/a.js\nDA:1,0\nDA:3,1\nDA:4,0\nend_of_record\n")
        answer = self.prw("coverage", "--profile", profile)
        self.assertEqual((answer["percent"], answer["action"], answer["notCovered"]), (50.0, "offer-tests", {"a.js": ["4"]}))


class Coverage(RepositoryTest):
    def test_partial_profile_is_not_a_pass(self):
        self.publish_main({"a.js": "", "b.js": ""})
        self.write("a.js", "one()\n")
        self.write("b.js", "two()\nthree()\nfour()\n")
        self.write("README.md", "No coverage required here.\n")
        self.write_home("lcov.info", "SF:a.js\nDA:1,1\nend_of_record\n")
        report = self.prw("coverage", "--profile", os.path.join(self.home, "lcov.info"))
        self.assertEqual((report["percent"], report["action"], report["unmeasured"]), (None, "report", ["b.js"]))

    def test_an_unmeasured_file_does_not_hide_low_coverage(self):
        self.publish_main({"a.js": ""})
        self.write("a.js", "one()\ntwo()\n")
        self.write("tool.py", "two()\n")
        self.write_home("lcov.info", "SF:a.js\nDA:1,1\nDA:2,0\nend_of_record\n")
        report = self.prw("coverage", "--profile", os.path.join(self.home, "lcov.info"))
        self.assertEqual((report["percent"], report["action"], report["unmeasured"]), (None, "offer-tests", ["tool.py"]))
        self.assertIn("50.0%", report["why"])

    def test_another_language_is_named_as_unmeasured(self):
        self.publish_main({"a.js": ""})
        self.write("a.js", "one()\n")
        self.write("tool.py", "two()\n")
        for name in ("test_tool.py", "tests/helper.py", "a.test.js", "types.go"):  # tests, and nothing that could run
            self.write(name, "package x\n")
        os.symlink("nowhere", os.path.join(self.root, "dangling"))
        self.git("init", "-q", os.path.join(self.root, "nested"))
        self.write_home("lcov.info", "SF:a.js\nDA:1,1\nend_of_record\n")
        report = self.prw("coverage", "--profile", os.path.join(self.home, "lcov.info"))
        self.assertEqual((report["action"], report["unmeasured"]), ("report", ["tool.py"]))


if __name__ == "__main__":
    unittest.main()

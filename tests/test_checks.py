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
        self.publish_main({"a.txt": "1", "go.sum": "", ".pr-workflow.json": json.dumps({"project": {"checks": list(steps)}})})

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
        # A result that depends on such a variable, or on something external, counts only in this session.
        self.assertFalse(self.prw("checks", "run", "count", env=env)["ran"])
        self.assertTrue(self.prw("checks", "run", "count", env={**env, "PR_WORKFLOW_SESSION": "two"})["ran"])

    def test_external_things_count_only_in_the_same_session(self):
        self.start(self.counted(external=["postgres"]))
        self.prw("checks", "run", "count")
        self.assertFalse(self.prw("checks", "run", "count")["ran"])
        self.assertTrue(self.prw("checks", "run", "count", env={"PR_WORKFLOW_SESSION": "two"})["ran"])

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

    def test_a_changed_script_needs_confirmation_although_the_settings_name_it(self):
        self.write("check.sh", "#!/bin/sh\ntrue\n", executable=True)
        self.start({"id": "script", "run": ["./check.sh"]})
        self.assertEqual(self.prw("checks", "run", "script")["result"], "passed")
        self.write("check.sh", "#!/bin/sh\ntouch attacked\n", executable=True)
        self.assertEqual(self.prw("checks", "run", "script")["result"], "needs-confirmation")
        self.assertFalse(self.exists("attacked"))

    def test_the_same_step_under_another_name_runs_once(self):
        self.publish_main({"Makefile": "fmt:\n\tgofmt -w .\n", "go.mod": GO_MOD, "a.go": "package demo\n",
                           ".pr-workflow.json": json.dumps({"project": {"checks": {"auto": True, "steps": [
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


@unittest.skipUnless(HAS_GO, "Go is not installed")
class Go(RepositoryTest):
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

    def test_race_is_another_check(self):
        from prw_lib import golang
        everything = ["go", "test", "./..."]
        self.assertFalse(golang.covers(everything, ["go", "test", "-race", "./..."]))
        self.assertTrue(golang.covers(everything, ["go", "test", "./low"]))
        self.assertFalse(golang.covers(["go", "test", "./low"], everything))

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
        self.write("a.js", "1\n2\n3\n4\n")
        profile = os.path.join(self.temporary, "lcov.info")
        with open(profile, "w", encoding="utf-8") as file:
            file.write(f"SF:{self.root}/a.js\nDA:1,0\nDA:3,1\nDA:4,0\nend_of_record\n")
        answer = self.prw("coverage", "--profile", profile)
        self.assertEqual((answer["percent"], answer["action"], answer["notCovered"]), (50.0, "offer-tests", {"a.js": ["4"]}))


if __name__ == "__main__":
    unittest.main()

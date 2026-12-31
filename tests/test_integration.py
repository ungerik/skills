import os
import shutil
import unittest

from helpers import RepositoryTest
from prw_lib import flags, notes, settings
from prw_lib.util import Problem


class Arguments(unittest.TestCase):
    def test_orders_and_stack_are_independent(self):
        thread = "12345678-1111-2222-3333-0123456789ab"
        link = "t3-thread://v2/environment/" + thread
        result = flags.parse("prep-and-merge-pr", ["--stack-on", "1", "--after", "#2", "--after", link, "--after-release", thread])
        self.assertEqual(result["arguments"]["prep-pr"], ["--stack-on", "1"])
        options = flags.parse("merge-pr", result["arguments"]["merge-pr"])["options"]
        self.assertEqual(options["after"], [{"number": 2, "repository": None}, {"threadId": thread, "environmentId": "environment"}])
        self.assertEqual(options["after-release"], [{"threadId": thread}])
        self.assertNotIn("stack-on", options)

    def test_ordered_merge_routes_each_call(self):
        plan = flags.parse("merge-pr", ["3", "#2", "--after", "1", "--method=rebase", "--after-release", "4", "--quick-release"])
        self.assertIsNone(plan["pr"])
        self.assertEqual([pr["number"] for pr in plan["queue"]], [3, 2])
        self.assertEqual(plan["merges"], [
            ["3", "--method=rebase", "--defer-release", "--after", "1", "--after-release", "4"],
            ["2", "--method=rebase", "--defer-release", "--after", "3"]])
        for args in plan["merges"]:
            layer = flags.parse("merge-pr", args)
            self.assertNotIn("merges", layer)
            self.assertTrue(settings.get(settings._override_tree(layer["overrides"])[0], "mergePr.deferRelease"))
        self.assertEqual(flags.parse("merge-pr", ["1", "2"])["merges"], [["1"], ["2", "--after", "1"]])
        self.assertEqual(flags.parse("merge-pr", ["3"])["pr"]["number"], 3)

    def test_release_routing(self):
        self.assertTrue(flags.parse("document-pr", ["--batch"])["options"]["batch"])
        for mode in ("--quick-release", "--full-release"):
            standalone = flags.parse("merge-pr", [mode])
            self.assertTrue(standalone["releaseOnly"])
            self.assertEqual(standalone["merges"], [])
            combined = flags.parse("prep-and-merge-pr", [mode, "--after", "1"])["arguments"]
            self.assertEqual(combined["prep-pr"], ["--set", "mergePr.deferRelease=true"])
            plan = flags.parse("merge-pr", ["2", *combined["merge-pr"]])
            self.assertFalse(plan["releaseOnly"])
            self.assertEqual(plan["merges"], [["2", "--defer-release", "--after", "1"]])
        combined = flags.parse("prep-and-merge-pr", ["--version", "1.2.3", "--full-release"])["arguments"]
        self.assertNotIn("--version", combined["prep-pr"])
        self.assertIn("--version", combined["merge-pr"])
        full = flags.parse("merge-pr", ["2", "3", "--full-release", "--version", "1.2.3", "--tag", "always"])
        feature = flags.parse("merge-pr", full["merges"][0])
        self.assertNotIn("version", feature["options"])
        self.assertTrue(feature["options"]["defer-release"])
        self.assertEqual(settings.get(settings._override_tree(feature["overrides"])[0], "mergePr.tag"), "never")
        final = flags.parse("prep-and-merge-pr", full["releaseArguments"])
        self.assertEqual(final["options"]["version"], "1.2.3")
        self.assertFalse(settings.get(settings._override_tree(final["overrides"])[0], "mergePr.deferRelease"))

    def test_refusals(self):
        for skill, arguments in [("merge-pr", "2 --after 2"), ("merge-pr", "--after xyz"), ("prep-pr", "--stack-on 0"),
                                 ("prep-pr", "--base main --stack-on 1"), ("merge-pr", "1 #1"),
                                 ("merge-pr", "2 --quick-release --full-release"), ("merge-pr", "2 --full-release --defer-release"),
                                 ("merge-pr", "1 2 --after 2"), ("document-pr", "3 --batch"), ("merge-pr", "--after 2 --full-release"),
                                 ("merge-pr", "1 2 --version 1.0.0"), ("merge-pr", "--defer-release --tag always"),
                                 ("merge-pr", "--full-release --release never"), ("merge-pr", "--quick-release --bump minor")]:
            with self.subTest(arguments=arguments), self.assertRaises(Problem):
                flags.parse(skill, arguments.split())


class Coordination(RepositoryTest):
    def test_wrong_repository(self):
        self.publish_main({})
        self.fake_gh([["repo view", "me/here"]])
        for skill, args in [("merge-pr", ["--after"]), ("prep-pr", ["--stack-on"]), ("merge-pr", ["3"])]:
            self.assertIn("other/repo", self.prw_error("args", "--skill", skill, "--", *args, "https://github.com/other/repo/pull/12"))

    def test_stack_membership(self):
        self.publish_main({})
        path = "api repos/me/project/stacks?pull_request=3"
        self.fake_gh([[path, {"out": [{"number": 12, "base": {"ref": "main"}, "pull_requests": [
            {"number": 1, "merged_at": "yesterday"}, {"number": 2}, {"number": 3}, {"number": 4}]}]}]])
        args = ("github", "stack", "--repo", "me/project", "--pr", "3")
        result = self.prw(*args)
        self.assertEqual((result["parents"], result["above"]), ([2], [4]))
        self.fake_gh([[path, {"out": []}]])
        self.assertIsNone(self.prw(*args)["stack"])
        self.fake_gh([[path, {"code": 1}]])
        self.assertFalse(self.prw(*args)["available"])

    def test_stack_coverage_only_counts_the_child(self):
        self.publish_main({})
        main = self.git("rev-parse", "HEAD")
        self.write("parent.py", "x = 0\n")
        parent = self.commit()
        self.write("child.py", "y = 1\n")
        self.commit()
        self.write_home("lcov.info", "SF:parent.py\nDA:1,0\nend_of_record\nSF:child.py\nDA:1,1\nend_of_record\n")
        result = self.prw("coverage", "--base", "main", "--stack-range", f"{main}...{parent}",
                          "--profile", os.path.join(self.home, "lcov.info"))
        self.assertEqual((result["changedLines"], result["percent"]), (1, 100))

    def test_cache_error_keeps_completed_check(self):
        self.publish_main({".ship-request.json": '{"project":{"checks":[{"id":"test","run":["git","status"]}]}}'})
        self.write(".git/ship-request", "unavailable")
        result = self.prw("checks", "run", "test")
        self.assertEqual(result["result"], "passed")
        self.assertFalse(result["recorded"])
        self.assertIn("cacheWarning", result)

    def test_dependency_changes_skip_checkout_hooks(self):
        self.publish_main({})
        self.write(".githooks/reference-transaction", "#!/bin/sh\ntouch hook-ran\n", executable=True)
        self.git("config", "core.hooksPath", ".githooks")
        self.prw("integration", "register", "--pr", "3", "--after", "1")
        self.prw("integration", "clear", "--pr", "3")
        self.assertFalse(self.exists("hook-ran"))

    def test_invalid_merge_state_is_not_an_empty_plan(self):
        self.publish_main({"bad": '{"5":{"6":"unknown"}}'})
        self.git("update-ref", "refs/ship-request/dependencies", "HEAD:bad")
        self.assertIn("Invalid dependencies", self.prw_error("integration", "plan", "--pr", "5"))
        self.git("update-ref", "refs/ship-request/prepared/5", "HEAD")
        self.assertIn("Invalid local merge state", self.prw_error("integration", "show", "--pr", "5"))

    def test_transitive_durable_order(self):
        self.publish_main({})
        self.assertIn("read-only", self.prw_error("integration", "register", "--pr", "3", "--after", "1", "--", "--dry-run"))
        chain = self.prw("integration", "plan", "--pr", "1", "--pr", "2", "--after-release", "9", "--after", "8")
        self.assertEqual(chain["requires"]["1"], {"8": "merged", "9": "released"})
        self.assertEqual(chain["requires"]["2"], {"1": "merged"})
        self.prw("integration", "register", "--pr", "1", "--pr", "4", "--pr", "3")
        self.prw("integration", "register", "--pr", "4", "--after-release", "1", "--after", "2")
        args = ("integration", "plan", "--pr", "3")
        result = self.prw(*args)
        self.assertEqual(result["order"], [1, 2, 4, 3])
        self.assertEqual(result["requires"]["4"], {"1": "released", "2": "merged"})
        self.assertIn("Split the batch", self.prw_error(*args, "--defer", "1"))
        self.assertIn("Circular", self.prw_error("integration", "register", "--pr", "1", "--after", "3"))
        self.prw(*args, "--after", "6")
        self.assertEqual(self.prw(*args), result)
        self.prw("integration", "clear", "--pr", "4")
        self.assertEqual(self.prw(*args)["order"], [4, 3])

    def detached(self, *args):
        result = self.prw("integration", *args)
        self.addCleanup(shutil.rmtree, result["worktree"], ignore_errors=True)
        return result

    def test_resolution_survives_squash_and_replay_does_not_move_branches(self):
        self.publish_main({"file": "original\n", ".ship-request.json": '{"project":{"checks":[{"id":"test","run":["git","status"]}]}}'})
        base = self.git("rev-parse", "HEAD")
        self.write("file", "child\n")
        head = self.commit()
        self.git("switch", "-c", "parent", "main")
        self.write("file", "parent\n")
        parent = self.commit()
        self.git("switch", "feature")
        self.git("config", "rebase.updateRefs", "true")
        self.write("unrelated", "mine")
        args = ("--pr", "22", "--head", head)
        first = self.detached("prepare", *args, "--onto", parent, "--boundary", base)
        self.assertEqual(first["conflicts"], ["file"])
        path = first["worktree"]
        save = ("integration", "save", "--worktree", path)
        self.assertIn("Finish", self.prw_error(*save))
        self.write(os.path.join(path, "file"), "both\n")
        self.git("add", "file", cwd=path)
        self.git("-c", "core.editor=true", "rebase", "--continue", cwd=path)
        self.assertTrue(self.prw("checks", "run", "test", cwd=path)["ran"])
        prepared = self.prw(*save)
        self.git("worktree", "remove", path)
        self.git("switch", "main")
        self.git("merge", "--squash", "parent")
        self.git("commit", "-m", "squash")
        actual = self.git("rev-parse", "HEAD")
        self.git("switch", "feature")
        replay = self.detached("replay", *args, "--onto", actual)
        self.assertTrue(replay["ready"])
        self.assertFalse(self.prw("checks", "run", "test", cwd=replay["worktree"])["ran"])
        prepared = self.prw("integration", "save", "--worktree", replay["worktree"])
        again = self.detached("replay", *args, "--onto", actual)
        self.assertFalse(self.prw("checks", "run", "test", cwd=again["worktree"])["ran"])
        self.assertEqual(replay["changedBaseFiles"], [])
        self.assertEqual(self.git("show", "HEAD:file", cwd=replay["worktree"]), "both")
        self.assertEqual(self.git("rev-list", "--count", actual + "..HEAD", cwd=replay["worktree"]), "1")
        self.assertEqual(self.git("rev-parse", "feature"), head)
        self.assertEqual(self.read("unrelated"), "mine")
        os.unlink(os.path.join(self.root, "unrelated"))
        result = self.git("rev-parse", "HEAD", cwd=replay["worktree"])
        self.git("-c", "rebase.updateRefs=false", "rebase", "--onto", result, head)
        self.assertEqual(self.git("rev-parse", "HEAD"), result)
        self.assertFalse(self.prw("checks", "run", "test")["ran"])
        self.write("file", "more changes")
        self.assertTrue(self.prw("checks", "run", "test")["ran"])
        self.assertIn("changed", self.prw_error("integration", "replay", "--pr", "22", "--head", parent, "--onto", actual))
        # A failed cleanup of the disposable cache must not mask a successful ref deletion.
        cache = os.path.join(self.root, ".git", "ship-request", "prepared", prepared["record"] + ".json")
        os.unlink(cache)
        os.mkdir(cache)
        forgotten = self.prw("integration", "forget", "--pr", "22", "--record", prepared["record"])
        self.assertIn("cacheWarning", forgotten)
        self.assertEqual(forgotten["forgot"], 22)
        self.assertIsNone(self.prw("integration", "show", "--pr", "22")["prepared"])

    def test_combined_layers_and_drift(self):
        self.publish_main({})
        base = self.git("rev-parse", "HEAD")
        self.write("first", "one")
        onto = self.commit()
        for number in ("2", "3"):
            self.git("switch", "-c", "layer-" + number, "main")
            self.write(number, number)
            head = self.commit()
            layer = self.detached("prepare", "--pr", number, "--head", head, "--onto", onto, "--boundary", base)
            self.assertTrue(layer["ready"])
            onto = self.prw("integration", "save", "--worktree", layer["worktree"])["candidate"]
        self.assertEqual(self.git("ls-tree", "--name-only", onto).splitlines(), ["2", "3", "first"])
        replay = self.detached("replay", "--pr", "3", "--head", head, "--onto", base)
        self.assertEqual(replay["changedBaseFiles"], ["2", "first"])
        self.assertEqual(self.git("ls-tree", "--name-only", "HEAD", cwd=replay["worktree"]), "3")


class Batch(RepositoryTest):
    def test_collect_only_pending_notes(self):
        self.publish_main({"_PR9_CHANGELOG.md": notes.header("patch") + "Fix", "_PR2_CHANGELOG.md": notes.header("minor") + "### Added\n\nFeature",
                           "VERSION": "1.2.3", "CHANGELOG.md": "Existing", "README.md": "keep"})
        planned = self.prw("batch", "plan")
        self.assertEqual(planned["prs"], [2, 9])
        self.assertEqual(planned["bump"], "minor")
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertIn("read-only", self.prw_error("batch", "collect", "--skill", "document-pr", "--", "--batch", "--dry-run"))
        self.assertEqual(self.prw("batch", "collect"), planned)
        self.assertEqual(self.prw("batch", "check-draft", "--skill", "merge-pr", "--", "--full-release"), planned)
        actual = notes.parse(self.read(notes.UNNUMBERED))
        self.assertEqual(actual["bump"], "minor")
        self.assertIn("#### Added\n\nFeature", actual["body"])
        self.assertIn("Fix", actual["body"])
        self.assertEqual(self.read("CHANGELOG.md"), "Existing")
        self.assertFalse(self.exists(notes.file_name(2)))
        self.assertFalse(self.exists(notes.file_name(9)))
        self.assertIn("clean release branch", self.prw_error("batch", "collect"))
        self.write(notes.UNNUMBERED, notes.header("patch") + "Wrong bump")
        self.assertIn("version request", self.prw_error("batch", "check-draft"))
        self.write("README.md", "unrelated")
        self.assertIn("Expected only", self.prw_error("batch", "check-draft"))

    def test_release_pr_consumes_the_combined_notes_once(self):
        self.publish_main({"VERSION": "1.2.3", "CHANGELOG.md": "# Changelog\n",
                           ".ship-request.json": '{"mergePr":{"deferRelease":true}}',
                           notes.file_name(1): notes.header("patch") + "Fix",
                           notes.file_name(2): notes.header("minor") + "Feature"})
        self.prw("batch", "collect")
        self.git("add", "-A")
        self.git("mv", notes.UNNUMBERED, notes.file_name(3))
        self.commit("Gather release notes")
        final = self.prw("args", "--skill", "merge-pr", "--", "--full-release")
        args = ("--pr", "3", "--skill", "merge-pr", "--", *final["releaseArguments"])
        version = self.prw("version", *args)["next"]
        self.assertEqual(version, "1.3.0")
        self.prw("release", "prepare", "--version", version, "--date", "2026-12-28", *args)
        head = self.commit("Release")
        self.assertTrue(self.prw("release", "verify", "--tested", head, "--commit", head, "--version", version, *args)["ok"])
        self.assertEqual(self.read("CHANGELOG.md").count("Feature"), 1)
        self.assertEqual(self.read("CHANGELOG.md").count("Fix"), 1)
        self.assertFalse(any(name.startswith("_PR") for name in os.listdir(self.root)))

    def test_collect_never_deletes_hidden_edits(self):
        name = notes.file_name(1)
        self.publish_main({name: notes.header("patch") + "First"})
        self.git("update-index", "--assume-unchanged", name)
        self.write(name, "Local")
        self.assertIn("exact target", self.prw_error("batch", "collect"))
        self.assertEqual(self.read(name), "Local")
        self.assertFalse(self.exists(notes.UNNUMBERED))

    def test_version_prefix_does_not_split_a_batch(self):
        self.publish_main({notes.file_name(1): notes.header(version="v1.2.3") + "One",
                           notes.file_name(2): notes.header(version="1.2.3") + "Two"})
        self.assertEqual(self.prw("batch", "plan")["version"], "1.2.3")

    def test_reject_inconsistent_requests(self):
        self.publish_main({"_PR1_CHANGELOG.md": notes.header(version="1.0.0") + "One",
                           "_PR2_CHANGELOG.md": notes.header(version="2.0.0") + "Two"})
        self.assertIn("different exact", self.prw_error("batch", "collect"))
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_defer_flag_works_before_the_first_release(self):
        self.publish_main({})
        self.write(notes.file_name(5), notes.header("minor") + "New")
        head = self.commit()
        args = ("--skill", "merge-pr", "--", "--defer-release")
        self.assertIsNone(self.prw("version", "--pr", "5", *args)["next"])
        self.prw("release", "changes", "--pr", "5", "--since", head, *args)
        questions = self.prw("settings", "questions", *args)["questions"]
        self.assertFalse(any(q["setting"] in ("mergePr.release", "mergePr.tag") for q in questions))
        self.assertTrue(self.prw("release", "verify", "--pr", "5", "--tested", head, "--commit", head, *args)["ok"])

    def test_deferred_merge_retains_notes(self):
        self.publish_main({"VERSION": "1.0.0", "CHANGELOG.md": "", ".ship-request.json": '{"mergePr":{"deferRelease":true}}'})
        self.write(notes.file_name(4), notes.header("minor") + "New")
        head = self.commit()
        self.assertIsNone(self.prw("version", "--pr", "4")["next"])
        self.assertIn("Keep numbered", self.prw_error("release", "prepare", "--pr", "4"))
        self.assertTrue(self.prw("release", "verify", "--pr", "4", "--tested", head, "--commit", head)["ok"])
        self.write(notes.file_name(4), "garbage")
        head = self.commit()
        self.assertIn("version request", self.prw_error("batch", "check", "--pr", "4"))
        self.assertFalse(self.prw("release", "verify", "--pr", "4", "--tested", head, "--commit", head)["ok"])

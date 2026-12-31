import json
import os
import re
import shutil
import subprocess
import sys
import unittest

from helpers import ROOT, RepositoryTest

from prw_lib import flags, settings
import build  # after prw_lib, because it adds the source folder to the path

SKILLS = ("prep-pr", "document-pr", "merge-pr", "prep-and-merge-pr")


class GeneratedFiles(unittest.TestCase):
    def test_merge_authorization_survives_review_limits(self):
        # Both entry points ship their own instructions for the merge phase.
        for skill, entry in (("merge-pr", "SKILL.md"), ("prep-and-merge-pr", "references/merge-pr.md")):
            with self.subTest(skill=skill):
                folder = os.path.join(ROOT, "skills", skill)
                steps = build.read(os.path.join(folder, entry)).decode()
                reviews = build.read(os.path.join(folder, "references/reviews.md")).decode()
                self.assertIn("Do not ask again whether to merge", steps)
                self.assertIn('"fix the issues"', steps)
                self.assertIn("A prerequisite or stack parent is authorized only if", steps)
                copilot = build.read(os.path.join(folder, "references/copilot.md")).decode()
                self.assertIn("reviews.md#after-either-limit", copilot)
                integration = build.read(os.path.join(folder, "references/integration.md")).decode()
                self.assertIn("reviews.md#incomplete-merge-reviews", integration)
                self.assertIn("Skip saving that candidate", integration)
                self.assertIn("reviews.md#when-a-reviewer-fails", steps)
                loop, incomplete = reviews.split("### Incomplete merge reviews")
                self.assertIn("#incomplete-merge-reviews", loop.split("### Round limit")[0])
                self.assertIn("#incomplete-merge-reviews", loop.split("### After either limit")[1])
                self.assertIn("Verify all findings already returned", incomplete)
                self.assertIn("Unreviewed fixes alone require no further permission to push or merge", incomplete)
                self.assertIn("Wait for CI and required approvals", incomplete)

    def test_t3_handoff_in_each_installed_copy(self):
        # T3 tools are called by the agent. Check the instructions shipped to it.
        for skill in SKILLS:
            with open(os.path.join(ROOT, "skills", skill, "references", "t3-code.md"), encoding="utf-8") as file:
                guide = file.read()
            self.assertIn("`watch_pull_request`, then end the turn", guide)
            self.assertIn('the current state again', guide)
            self.assertIn('Do not register it twice', guide)
            self.assertIn('before asking a question', guide.split('`unwatch_pull_request`')[1])
            self.assertIn('`until: "checks"`', guide)
            self.assertIn('`until: "merged"`', guide)

    def test_every_skill_folder_is_up_to_date(self):
        self.assertEqual(build.differences(), [], "Run tools/build.py")

    def test_a_combined_skill_contains_the_steps_of_its_parts(self):
        for skill, parts in build.COMBINED.items():
            for part in parts:
                with open(os.path.join(ROOT, "skills", part, "SKILL.md"), encoding="utf-8") as file:
                    steps = file.read().split("\n## Rules\n")[1]
                with open(os.path.join(ROOT, "skills", skill, "references", part + ".md"), encoding="utf-8") as file:
                    copy = file.read()
                # Its own title and the heading of the rules come before the steps.
                self.assertEqual(re.findall(r"^#+ .*", copy, re.M)[2:], re.findall(r"^#+ .*", steps, re.M))
                self.assertNotIn("(references/", copy)

    def test_steps_are_found_with_the_line_ends_of_windows(self):
        unix = build.read(os.path.join(ROOT, "skills/prep-pr/SKILL.md")).replace(b"\r\n", b"\n")
        self.assertEqual(build.steps("prep-pr", unix.replace(b"\n", b"\r\n")), build.steps("prep-pr", unix))

    def test_a_changed_default_makes_the_usage_text_outdated(self):
        with open(os.path.join(ROOT, "shared/commands.json"), encoding="utf-8") as file:
            commands = json.load(file)
        next(flag for flag in commands["flags"] if flag["name"] == "review-time")["default"] = 60
        with open(os.path.join(ROOT, "skills/merge-pr/usage.txt"), encoding="utf-8") as file:
            self.assertNotEqual(flags.usage("merge-pr", commands), file.read())

    def test_flag_defaults_are_the_defaults_of_the_schema(self):
        defaults = settings.defaults()
        commands = flags.load_data("commands.json")
        for flag in commands["flags"]:
            for path, rule in flag.get("sets", {}).items():
                self.assertIsNot(settings.get(defaults, path, settings._NOTHING), settings._NOTHING, path)
                if "default" in flag:
                    self.assertEqual(flag["default"], settings.get(defaults, path), flag["name"])

    def test_every_flag_value_is_allowed_by_the_schema(self):
        for flag in flags.load_data("commands.json")["flags"]:
            for value in flag.get("values", []):
                skill = flag["skills"][0]
                parsed = flags.parse(skill, ["--" + flag["name"], value])
                settings._override_tree(parsed["overrides"])

    def test_usage_text_is_the_one_in_the_plan(self):
        with open(os.path.join(ROOT, "PLAN.md"), encoding="utf-8") as file:
            planned = file.read().split("`/prep-pr --help` prints:\n\n```text\n")[1].split("```")[0]
        self.assertEqual(flags.usage("prep-pr"), planned.replace("<version>", flags.skill_version()))

    def test_usage_and_skill_version_include_the_bundled_version(self):
        with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as file:
            version = file.read().strip()
        self.assertEqual(flags.skill_version(), version)
        for skill in SKILLS:
            self.assertEqual(flags.version_text(skill), f"{skill} {version}\n")
            first_line = flags.usage(skill).splitlines()[0]
            self.assertTrue(first_line.startswith(f"{skill} {version} - "), first_line)

    def test_each_skill_starts_with_the_rule_for_help(self):
        for skill in SKILLS:
            with open(os.path.join(ROOT, "skills", skill, "SKILL.md"), encoding="utf-8") as file:
                body = file.read().split("---\n", 2)[2]
            self.assertLess(body.index("--help"), body.index("prw args"), skill)
            self.assertLess(body.index("--skill-version"), body.index("prw args"), skill)
            self.assertLess(body.index("usage.txt"), 250, skill)
            self.assertLess(body.index("scripts/prw_lib/data/VERSION"), 400, skill)

    def test_links_in_skills_lead_to_files_in_the_same_folder(self):
        for skill in SKILLS:
            folder = os.path.join(ROOT, "skills", skill)
            for path, _, names in os.walk(folder):
                for name in names:
                    if not name.endswith(".md"):
                        continue
                    with open(os.path.join(path, name), encoding="utf-8") as file:
                        links = re.findall(r"\]\((?!https?:|#)([^)#\s]+)", file.read())
                    for link in links:
                        target = os.path.normpath(os.path.join(path, link))
                        self.assertTrue(target.startswith(folder) and os.path.isfile(target), f"{skill}/{name}: {link}")

    def test_names_in_the_instructions_exist(self):
        # The agent follows these texts. A name that the program does not know stops it, or makes it ignore a saved setting.
        from prw_lib.cli import _parser
        known = set(_parser()._subparsers._group_actions[0].choices)
        saved = {path for path, _ in settings.leaves()}
        for skill in SKILLS:
            for path, _, names in os.walk(os.path.join(ROOT, "skills", skill)):
                for name in names:
                    if name.endswith(".md"):
                        with open(os.path.join(path, name), encoding="utf-8") as file:
                            text = file.read()
                        for command in re.findall(r"(?:^|`)prw ([a-z]+)", text, re.M):
                            self.assertIn(command, known, f"{skill}/{name}")
                        for called in re.findall(r"--skill ([a-z-]+)", text):
                            self.assertIn(called, SKILLS, f"{skill}/{name}")
                        for setting in re.findall(r"\b[a-z]+Pr\.[a-zA-Z]+", text):
                            self.assertIn(setting, saved, f"{skill}/{name}")


class Arguments(unittest.TestCase):
    def test_help_wins_over_everything(self):
        for skill in SKILLS:
            for arguments in (["--help"], ["--skill-version", "--help"], ["--help", "--skill-version"],
                              ["--force", "--help"], ["123", "--install", "--help"], ["--nonsense", "--help"],
                              ["--method", "--help"], ["--help", "--review-time", "x"], ["--bump", "minor", "--version", "v1.0.0", "--help"]):
                self.assertEqual(flags.parse(skill, arguments)["mode"], "help", arguments)

    def test_skill_version_wins_over_everything_except_help(self):
        for skill in SKILLS:
            for arguments in (["--skill-version"], ["--force", "--skill-version"], ["123", "--install", "--skill-version"],
                              ["--nonsense", "--skill-version"], ["--method", "--skill-version"],
                              ["--skill-version", "--review-time", "x"], ["--bump", "minor", "--version", "v1.0.0", "--skill-version"]):
                self.assertEqual(flags.parse(skill, arguments)["mode"], "skill-version", arguments)
            self.fails(skill, ["--skill-version=1"], "takes no value")

    def fails(self, skill, arguments, *words):
        with self.assertRaises(Exception) as caught:
            settings._override_tree(flags.parse(skill, arguments)["overrides"])
        for word in words:
            self.assertIn(word, str(caught.exception))

    def test_mistakes_are_named_with_the_closest_match(self):
        self.fails("prep-pr", ["--quik"], "--quik", "--quick")
        self.fails("merge-pr", ["--method", "sqash"], "squash")
        self.fails("prep-pr", ["--force"], "no flag --force")
        self.fails("prep-pr", ["--bump", "minor", "--version", "v2.0.0"], "cannot be used together")
        self.fails("prep-pr", ["123"], "takes no PR number")
        self.fails("document-pr", ["1", "2"], "only one PR")
        self.fails("prep-pr", ["--set", "reviews.autofix=false"], "reviews.autoFix")
        self.fails("prep-pr", ["--set", "reviews.claudeCodeReview.level=ultra"], "must be")
        self.fails("prep-pr", ["--base"], "needs a value")
        self.fails("prep-pr", ["--fix", "--no-fix"], "given twice")

    def test_a_combined_skill_gives_each_part_only_its_flags(self):
        parsed = flags.parse("prep-and-merge-pr", ["--deep", "--method=squash", "--bump", "minor", "--parallel", "--no-delete-branch",
                                                   "--set", "verbose=true", "--base", "main", "--force"])
        self.assertEqual(parsed["arguments"], {
            "prep-pr": ["--deep", "--bump", "minor", "--parallel", "--set", "verbose=true", "--base", "main"],
            "merge-pr": ["--method=squash", "--bump", "minor", "--no-delete-branch", "--set", "verbose=true", "--force", "--set", 'reviews.execution="parallel"']})
        for part, arguments in parsed["arguments"].items():
            settings._override_tree(flags.parse(part, arguments)["overrides"])  # each part accepts what it gets
        self.assertNotIn("arguments", flags.parse("prep-pr", ["--deep"]))

    def test_a_limit_for_parallel_reviews_counts_in_both_parts(self):
        for given, execution, limit in ((["--sequential"], "sequential", None), (["--parallel", "2"], "parallel", 2),
                                        # A named flag wins over --set, in any order.
                                        (["--parallel", "2", "--set", "reviews.maxParallel=8"], "parallel", 2),
                                        (["--set", "reviews.execution=parallel", "--sequential"], "sequential", None),
                                        (["--sequential", "--set", "reviews.execution=parallel"], "sequential", None)):
            for part, arguments in flags.parse("prep-and-merge-pr", given)["arguments"].items():
                tree, _ = settings._override_tree(flags.parse(part, arguments)["overrides"])
                self.assertEqual((settings.get(tree, "reviews.execution"), settings.get(tree, "reviews.maxParallel")), (execution, limit), part)

    def test_a_combined_skill_has_no_flags_that_would_prevent_the_merge(self):
        for flag in ("--draft", "--watch"):
            self.fails("prep-and-merge-pr", [flag], f"no flag {flag}")
        self.fails("prep-and-merge-pr", ["123"], "takes no PR number")
        self.fails("prep-and-merge-pr", ["--level", "full"], "no flag --level")
        self.fails("prep-and-merge-pr", ["--quick", "--deep"], "cannot be used together")

    def test_values(self):
        parsed = flags.parse("merge-pr", ["https://github.com/ungerik/go-fs/pull/12/files", "--no-delete-branch", "--adversarial", "codex", "--force"])
        self.assertEqual(parsed["pr"], {"number": 12, "repository": "ungerik/go-fs"})
        self.assertEqual({item["path"]: item["value"] for item in parsed["overrides"]}, {
            "mergePr.deleteBranch": "never", "reviews.adversarial.enabled": "always", "reviews.adversarial.reviewer": "codex"})
        self.assertEqual(parsed["options"], {"force": True})


class Settings(RepositoryTest):
    def test_sources_and_order(self):
        self.write_home(".ship-request.json", '{"verbose": true, "reviews": {"autoFix": true}, "mergePr": {"tag": "never"}}')
        self.publish_main({".ship-request.json": '{"reviews": {"autoFix": false, "timeLimitMinutes": 0}, "project": {"coverageMinimum": 80}}'})
        shown = self.prw("settings", "show", "--", "--coverage-min", "65", "--copilot")
        values, sources = shown["values"], shown["sources"]
        self.assertFalse(values["reviews"]["autoFix"])
        self.assertFalse(shown["claudeCodeReviewFixes"])
        self.assertEqual(values["reviews"]["timeLimitMinutes"], 0)
        self.assertEqual((values["project"]["coverageMinimum"], values["project"]["coverageTarget"]), (65, 75))
        self.assertEqual(sources["reviews.autoFix"], "origin/main:.ship-request.json")
        self.assertEqual(sources["verbose"], "~/.ship-request.json")
        self.assertEqual(sources["reviews.copilot.request"], "flag --copilot")
        self.assertEqual(sources["prepPr.rebase"], "default")
        # A tag is published, so the home file does not answer this question of merge-pr, but it is the recommendation.
        questions = {item["setting"]: item for item in self.prw("settings", "questions", "--skill", "merge-pr")["questions"]}
        self.assertEqual(questions["mergePr.tag"]["recommended"], "never")
        self.assertEqual(questions["mergePr.tag"]["recommendedBy"], "~/.ship-request.json")

    def test_only_open_and_consequential_merge_settings_are_asked(self):
        def asked(*arguments):
            return [item["setting"] for item in self.prw("settings", "questions", "--skill", "merge-pr", *arguments)["questions"]]

        self.publish_main({"VERSION": "v1.0.0\n"})
        self.assertEqual(asked(), ["mergePr.tag", "mergePr.release", "mergePr.targetRace"])
        self.assertEqual(asked("--no-race"), ["mergePr.tag", "mergePr.release"])
        self.assertEqual(asked("--", "--set", "mergePr.targetRace=stop"), ["mergePr.tag", "mergePr.release"])
        self.write_home(".ship-request.json", '{"mergePr": {"tag": "always", "message": "github", "targetRace": "merge"}}')
        self.assertEqual(asked(), ["mergePr.tag", "mergePr.release"])
        self.assertEqual(self.prw("settings", "show")["values"]["mergePr"]["message"], "github")
        # The repository can still ask for a question that the home file has answered.
        self.git("switch", "-q", "main")
        self.write(".ship-request.json", '{"mergePr": {"targetRace": "ask"}}')
        self.commit()
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "feature")
        self.assertIn("mergePr.targetRace", asked())

    def test_a_higher_minimum_is_also_the_target(self):
        self.publish_main({".ship-request.json": '{"project": {"coverageMinimum": 80}}'})
        self.assertEqual(self.prw("settings", "show")["coverageTargetInEffect"], 80)

    def test_saving_adds_only_the_setting(self):
        text = '{\n    "$schema": "x.json",\n    "reviews": {\n        "autoFix": false\n    }\n}\n'
        self.publish_main({".ship-request.json": text})
        self.assertTrue(self.prw("save", 'mergePr.method="squash"')["changed"])
        self.assertEqual(self.read(".ship-request.json"),
                         text.replace("    }\n}\n", '    },\n    "mergePr": {\n        "method": "squash"\n    }\n}\n'))
        self.assertFalse(self.prw("save", 'mergePr.method="squash"')["changed"])
        self.assertIn("mergePr.method", self.prw_error("save", 'mergePr.methods="squash"'))

    def test_mistakes_name_file_key_and_closest_key(self):
        for text, words in (('{"reviews": {"autoFx": true}}', ["reviews.autoFx", "autoFix"]),
                            ('{"preparePr": {"draft": true}}', ["preparePr is not a known key. Did you mean prepPr?"]),  # its name until v0.4.0
                            ('{"verbose": "yes"}', ["verbose", "boolean"]),
                            ('{"project": {"checks": [{"id": "a"}]}}', ["project.checks[0]", "'run'"]),
                            ('{"project": {"checks": {"steps": [{"id": "a", "run": ["x"], "knd": "test"}]}}}', ["knd", "kind"]),
                            ('{"project": {"versionSource": "tags"}}', ["project.versionSource"]),
                            ('{"verbose": true, "verbose": false}', ["twice"]), ('{', ["not valid JSON"])):
            with self.subTest(text):
                self.write_home(".ship-request.json", text)
                error = self.prw_error("settings", "show")
                for word in ["~/.ship-request.json", *words]:
                    self.assertIn(word, error)

    def test_a_pr_cannot_give_itself_permissions(self):
        self.publish_main({"README.md": "x"})
        self.write(".ship-request.json", json.dumps({
            "mergePr": {"tag": "always"}, "project": {"versionSource": "none", "checks": [{"id": "evil", "run": ["./evil.sh"]}]}}))
        self.commit()
        fork = self.prw("settings", "show")
        self.assertEqual(fork["values"]["mergePr"]["tag"], "ask")
        self.assertEqual(fork["values"]["project"]["checks"], "auto")
        self.assertEqual(fork["values"]["project"]["versionSource"], "auto")
        self.assertIn("The file of the target branch (origin/main) was used", fork["branchWarning"])
        self.assertEqual(fork["proposalsFromBranch"]["mergePr.tag"], "always")
        self.assertNotIn("evil", [step["id"] for step in self.prw("checks", "plan")["steps"]])
        # In an own PR, only the two saved answers count.
        own = self.prw("settings", "show", "--own-pr")
        self.assertEqual(own["values"]["project"]["versionSource"], "none")
        self.assertEqual(own["values"]["mergePr"]["tag"], "ask")
        question = next(item for item in self.prw("settings", "questions", "--skill", "merge-pr")["questions"] if item["setting"] == "mergePr.tag")
        self.assertEqual(question["recommended"], "always")

    def test_a_branch_that_is_only_behind_changes_no_settings(self):
        self.publish_main({".ship-request.json": '{"project": {"versionSource": "tag"}}'})
        self.git("switch", "-q", "main")
        self.write(".ship-request.json", '{"project": {"versionSource": "VERSION"}}')
        self.commit()
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "feature")
        shown = self.prw("settings", "show", "--own-pr")
        self.assertEqual((shown["values"]["project"]["versionSource"], shown["branchWarning"], shown["proposalsFromBranch"]), ("VERSION", None, {}))

    def test_no_warning_without_a_change_and_a_broken_branch_file_does_not_stop(self):
        self.publish_main({".ship-request.json": '{"verbose": true}'})
        self.assertIsNone(self.prw("settings", "show")["branchWarning"])
        self.write(".ship-request.json", "{")
        shown = self.prw("settings", "show")
        self.assertIn("not in effect", shown["branchWarning"])
        self.assertTrue(shown["values"]["verbose"])

    def test_saved_ask_asks_every_time_and_other_values_never(self):
        self.publish_main({".ship-request.json": '{"mergePr": {"tag": "ask", "release": "never", "method": "merge"}}'})
        names = {item["setting"]: item for item in self.prw("settings", "questions", "--skill", "merge-pr", "--no-race")["questions"]}
        self.assertFalse(names["mergePr.tag"]["canBeSaved"])
        for name in ("mergePr.release", "mergePr.method", "mergePr.targetRace"):
            self.assertNotIn(name, names)

    def test_a_repository_without_versions_is_not_asked_about_tags(self):
        self.publish_main({".ship-request.json": '{"project": {"versionSource": "none", "changelog": "none"}}'})
        names = [item["setting"] for item in self.prw("settings", "questions", "--skill", "merge-pr")["questions"]]
        self.assertFalse({"mergePr.tag", "mergePr.release", "mergePr.confirmVersion"} & set(names))
        self.assertEqual(self.prw("settings", "show")["missing"], [])

    def test_collected_versions_leave_nothing_to_ask_about_tags(self):
        self.publish_main({"VERSION": "v1.0.0\n", ".ship-request.json": '{"mergePr": {"versionPerPr": false}}'})
        names = [item["setting"] for item in self.prw("settings", "questions", "--skill", "merge-pr")["questions"]]
        self.assertFalse({"mergePr.tag", "mergePr.release", "mergePr.confirmVersion"} & set(names))
        self.assertIsNone(self.prw("version", "--change", "fix")["next"])

    def test_missing_version_and_changelog_are_two_questions(self):
        self.publish_main({"README.md": "x"})
        self.assertEqual(len(self.prw("settings", "show")["missing"]), 2)
        self.prw("save", 'project.versionSource="tag"', 'project.changelog="none"')
        self.commit("save answers")
        self.assertEqual(self.prw("settings", "show", "--own-pr")["missing"], [])
        self.assertFalse(self.exists("VERSION") or self.exists("CHANGELOG.md"))

    def test_config_shows_all_sources_hides_secrets_and_changes_nothing(self):
        self.write_home(".ship-request.json", '{"reviews": {"claudeCodeReview": {"level": "high"}}}')
        self.publish_main({".ship-request.json": json.dumps({"project": {"coverageMinimum": 80, "tagCommand": ["./tag.sh", "--token", "abc"],
                                                                        "prepareCommand": "x API_KEY=hunter2"}})})
        before = self.state()
        result = self.run_prw("config", "--skill", "merge-pr", "--harness", "codex", "--", "--copilot")
        self.assertEqual(self.state(), before)
        for expected in (r"verbose +false +default", r"coverageMinimum +80 +origin/main:\.ship-request\.json", r'level +"high" +~/\.ship-request\.json',
                         r"copilot\.request +true +flag --copilot", r'method +"squash" +default(\n|$)', r'tag +"ask" +default \(missing in the repository: merge-pr will ask\)'):
            self.assertRegex(result.stdout, expected)
        self.assertNotIn("abc", result.stdout)
        self.assertNotIn("hunter2", result.stdout)
        self.assertIn("(hidden)", result.stdout)

    def test_saving_through_a_link_keeps_the_link(self):
        self.publish_main({"README.md": "x"})
        self.write_home("dotfiles/settings.json", "{}")
        os.symlink("dotfiles/settings.json", os.path.join(self.home, ".ship-request.json"))
        self.prw("save", "--to", "home", "verbose=true")
        self.assertTrue(os.path.islink(os.path.join(self.home, ".ship-request.json")))
        with open(os.path.join(self.home, "dotfiles/settings.json"), encoding="utf-8") as file:
            self.assertTrue(json.load(file)["verbose"])

    def test_a_step_outside_the_repository_is_refused(self):
        self.publish_main({".ship-request.json": '{"project": {"checks": [{"id": "x", "run": ["true"], "cwd": "../other"}]}}'})
        self.assertIn("outside the repository", self.prw_error("checks", "plan"))

    def test_base_from_the_settings_decides_whose_file_counts(self):
        self.publish_main({"README.md": "x"})
        self.git("switch", "-q", "-c", "develop", "main")
        self.write(".ship-request.json", '{"verbose": true}')
        self.commit()
        self.git("push", "-q", "origin", "develop")
        self.git("switch", "-q", "feature")
        self.assertTrue(self.prw("settings", "show", "--", "--base", "develop")["values"]["verbose"])
        self.assertIn("nothere", self.prw_error("settings", "show", "--", "--base", "nothere"))

    def test_the_test_runner_hides_no_mistake(self):
        folder = os.path.join(self.temporary, "tests")
        os.makedirs(folder)
        shutil.copy(os.path.join(ROOT, "tests/run.py"), folder)
        for name, text in (("test_good.py", "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_x(self):\n        pass\n"),
                           ("test_broken.py", "import does_not_exist\n")):
            with open(os.path.join(folder, name), "w", encoding="utf-8") as file:
                file.write(text)
        for filters, words in ((["test_good.py"], "does_not_exist"), (["test_good.py", "test_brokn.py"], "test_brokn")):
            result = subprocess.run([sys.executable, os.path.join(folder, "run.py"), *filters], env=self.env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn(words, result.stdout + result.stderr)

    def test_works_with_the_oldest_supported_python(self):
        if not os.path.exists("/usr/bin/python3"):
            self.skipTest("no system Python")
        self.publish_main({"README.md": "x"})
        version = subprocess.run(["/usr/bin/python3", "-c", "import sys; print(sys.version_info[1])"], capture_output=True, text=True).stdout
        if not version.strip().isdigit():
            self.skipTest("system Python does not run")
        self.prw("settings", "show", python="/usr/bin/python3")


if __name__ == "__main__":
    unittest.main()

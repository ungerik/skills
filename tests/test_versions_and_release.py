import json
import os
import re
import unittest

from helpers import RepositoryTest

from prw_lib import notes, versions

NOTES = """<!-- ship-request: {"bump": "minor", "reason": "adds a function"} -->
## Unreleased (ungerik/feature)

### Added

- Markdown files are served.

### Fixed

- Paths with a slash.
"""
CHANGELOG = """# Changelog

Intro.

## [Unreleased]

## [v1.2.3] - 2026-01-01

### Fixed

- Old bug.

```
## [v9.9.9] - not a heading
```

[v1.2.3]: https://example.com/v1.2.3
"""


class Numbers(unittest.TestCase):
    def test_lockfile_never_changes_dependency_versions(self):
        dependency = {"version": "1.2.3"}
        for root in ({"name": "app"}, {"name": "app", "version": "1.2.3"}):
            packages = {"node_modules/y": dependency, "": root, "node_modules/z": dependency}
            text = json.dumps({"version": "1.2.3", "packages": packages}, indent=2)
            changed = json.loads(versions.replace_version("package-lock.json", text, "1.3.0"))
            self.assertEqual(changed["packages"]["node_modules/y"], dependency)
            self.assertEqual(changed["packages"]["node_modules/z"], dependency)
            self.assertEqual(changed["packages"][""].get("version"), "1.3.0" if "version" in root else None)

    def test_table_of_the_plan(self):
        table = {
            "breaking": ("v2.0.0", "2.0.0.0", "v0.3.0"), "feature": ("v1.3.0", "1.3.0.0", "v0.3.0"),
            "fix": ("v1.2.4", "1.2.4.0", "v0.2.4"), "internal": ("v1.2.4", "1.2.3.5", "v0.2.4")}
        for change, expected in table.items():
            for text, wanted in zip(("v1.2.3", "1.2.3.4", "v0.2.3"), expected):
                current = versions.Version(text)
                self.assertEqual(versions.advance(current, versions.step_for(change, current)).text, wanted, (change, text))

    def test_order(self):
        texts = ["v0.9.0", "v1.0.0-alpha", "v1.0.0-beta.2", "v1.0.0-beta.10", "v1.0.0-rc.1", "v1.0.0-rc9", "v1.0.0-rc10", "v1.0.0", "v1.9.0", "v1.10.0", "v1.10.0.1"]
        self.assertEqual(sorted(reversed(texts), key=lambda text: versions.Version(text).key), texts)

    def test_pre_releases(self):
        for step in versions.STEPS:
            self.assertEqual(versions.advance(versions.Version("v1.0.0-beta.5"), step).text, "v1.0.0-beta.6")
        self.assertEqual(versions.advance(versions.Version("1.0.0-rc9"), "patch").text, "1.0.0-rc10")
        with self.assertRaises(Exception):
            versions.advance(versions.Version("v1.0.0-beta"), "patch")

    def test_a_chart_has_its_own_version_and_those_of_its_dependencies(self):
        text = "dependencies:\n  - name: db\n    version: 9.0.0\nversion: 1.2.3\n"
        self.assertEqual(versions.read_version("Chart.yaml", text), "1.2.3")
        self.assertEqual(versions.replace_version("Chart.yaml", text, "v1.3.0"), text.replace("1.2.3", "1.3.0"))

    def test_files_keep_their_style(self):
        package = '{\n  "name": "x",\n  "dependencies": {"y": {"version": "1.2.3"}},\n  "version": "1.2.3"\n}\n'
        changed = versions.replace_version("package.json", package, "v1.3.0")
        self.assertEqual(json.loads(changed)["version"], "1.3.0")
        self.assertEqual(json.loads(changed)["dependencies"]["y"]["version"], "1.2.3")
        lock = json.dumps({"name": "x", "version": "1.2.3", "packages": {"": {"name": "x", "version": "1.2.3"}, "node_modules/y": {"version": "1.2.3"}}}, indent=2)
        after = json.loads(versions.replace_version("package-lock.json", lock, "1.3.0"))
        self.assertEqual((after["version"], after["packages"][""]["version"], after["packages"]["node_modules/y"]["version"]), ("1.3.0", "1.3.0", "1.2.3"))
        toml = '[tool.x]\nversion = "9.0.0"\n[project]\nname = "x"\nversion = "1.2.3"\n[dependencies]\ny = { version = "1.2.3" }\n'
        self.assertEqual(versions.replace_version("pyproject.toml", toml, "v1.3.0"), toml.replace('name = "x"\nversion = "1.2.3"', 'name = "x"\nversion = "1.3.0"'))
        self.assertEqual(versions.replace_version("build.zig.zon", '.{\n    .version = "1.2.3",\n}', "1.3.0"), '.{\n    .version = "1.3.0",\n}')


class Notes(unittest.TestCase):
    def test_invisible_line_does_not_reach_the_changelog(self):
        parsed = notes.parse(NOTES)
        self.assertEqual((parsed["bump"], parsed["reason"], parsed["title"]), ("minor", "adds a function", "Unreleased (ungerik/feature)"))
        text = notes.insert_version(CHANGELOG, "v1.3.0", "2026-12-22", parsed["body"])
        self.assertNotIn("ship-request", text)
        self.assertLess(text.index("[Unreleased]"), text.index("## [v1.3.0] - 2026-12-22"))
        self.assertLess(text.index("## [v1.3.0]"), text.index("## [v1.2.3]"))
        self.assertEqual(notes.section(text, "v1.3.0"), parsed["body"] + "\n")
        # No other line changes.
        self.assertEqual(text.replace("## [v1.3.0] - 2026-12-22\n\n" + parsed["body"] + "\n\n", ""), CHANGELOG)

    def test_a_reason_cannot_end_the_comment(self):
        line = notes.header("minor", "a --> b")
        self.assertEqual(line.count("-->"), 1)
        self.assertEqual(notes.parse(line + "\nx")["reason"], "a --> b")

    def test_damaged_line_is_reported(self):
        self.assertIn("damaged", notes.parse('<!-- ship-request: {"bump: } -->\nx')["problem"])
        self.assertIn("huge", notes.parse('<!-- ship-request: {"bump": "huge"} -->\nx')["problem"])

    def test_heading_styles(self):
        for old, new in (("## [v1.2.3] - 2026-01-01", "## [v1.3.0] - 2026-12-22"), ("## 1.2.3 (2026-01-01)", "## 1.3.0 (2026-12-22)"),
                         ("# v1.2.3", "# v1.3.0"), ("## [1.2.3] - 2026-01-01", "## [1.3.0] - 2026-12-22"), ("## v1.2.3 – 2026-01-01", "## v1.3.0 – 2026-12-22"),
                         ("## [1.2.3](https://x.y/compare/v1.2.2...v1.2.3) (2026-01-01)", "## [1.3.0](https://x.y/compare/v1.2.3...v1.3.0) (2026-12-22)"),
                         ("## [1.2.3](https://x.y/releases/tag/v1.2.3) - 2026-01-01", "## [1.3.0](https://x.y/releases/tag/v1.3.0) - 2026-12-22")):
            text = notes.insert_version(f"# Changes\n\n{old}\n\n- x\n", "v1.3.0", "2026-12-22", "- new")
            self.assertIn(f"\n{new}\n\n- new\n\n{old}\n", text)

    def test_a_number_is_never_used_twice(self):
        with self.assertRaises(Exception):
            notes.insert_version(CHANGELOG, "v1.2.3", "2026-12-22", "- x")

    def test_new_changelog(self):
        self.assertEqual(notes.insert_version("", "v0.1.0", "2026-12-22", "- x"), "# Changelog\n\n## [v0.1.0] - 2026-12-22\n\n- x\n")
        self.assertEqual(notes.insert_unreleased("", "- x"), "# Changelog\n\n## [Unreleased]\n\n- x\n")

    def test_unreleased_notes_join_their_categories(self):
        first = notes.insert_unreleased(CHANGELOG, "### Added\n\n- One.")
        second = notes.insert_unreleased(first, "### Fixed\n\n- Bug.\n\n### Added\n\n- Two.")
        self.assertIn("## [Unreleased]\n\n### Added\n\n- One.\n- Two.\n\n### Fixed\n\n- Bug.\n\n## [v1.2.3]", second)
        self.assertEqual(second[second.index("## [v1.2.3]"):], CHANGELOG[CHANGELOG.index("## [v1.2.3]"):])


class Release(RepositoryTest):
    def test_inherited_notes_cannot_be_consumed_or_marked(self):
        self.publish_main({"VERSION": "v1.2.3\n", "CHANGELOG.md": CHANGELOG, "_PR_CHANGELOG.md": NOTES})
        args = ("release", "prepare", "--pr", "7", "--version", "v1.3.0", "--date", "2026-12-22")
        self.assertIn("inherited", self.prw_error(*args))
        self.assertIn("does not belong", self.prw_error("notes", "mark", "--bump", "patch"))
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.write("_PR7_CHANGELOG.md", "- Only my change.\n")
        self.commit("child")
        self.prw(*args)
        self.assertEqual(self.read("_PR_CHANGELOG.md"), NOTES)
        self.assertIn("Only my change.", self.read("CHANGELOG.md"))
        self.assertNotIn("Markdown files", self.read("CHANGELOG.md"))

    def test_a_link_never_leads_to_a_file_outside_the_repository(self):
        self.publish_main({"a.txt": "1"})
        self.write_home("private", "mine\n")
        private = os.path.join(self.home, "private")
        for name, call in (("_PR7_CHANGELOG.md", ("notes", "mark", "--pr", "7", "--bump", "minor")), ("_PR7_CHANGELOG.md", ("notes", "read", "--pr", "7")),
                           (".ship-request.json", ("save", "--to", "repository", "language=de"))):
            for goal in (private, ".git/config"):
                with self.subTest(call=call, goal=goal):
                    os.symlink(goal, os.path.join(self.root, name))
                    result = self.run_prw(*call)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn("mine", result.stdout + result.stderr)
                    os.unlink(os.path.join(self.root, name))
        with open(private, encoding="utf-8") as file:
            self.assertEqual(file.read(), "mine\n")

    def test_recover_manual_pr_after_release_commit(self):
        self.publish_main({"VERSION": "v1.2.3\n", "CHANGELOG.md": CHANGELOG})
        self.write("feature", "new")
        self.commit("feature")
        self.write("_PR7_CHANGELOG.md", NOTES)
        self.prw("release", "prepare", "--pr", "7", "--version", "v1.3.0", "--date", "2026-12-22")
        head = self.commit("v1.3.0: Feature")
        prepared = self.prw("release", "find", "--pr", "7")["prepared"]
        self.assertEqual((prepared["commit"], prepared["version"], prepared["needsConfirmation"]), (head, "v1.3.0", True))
        self.assertEqual(self.read("CHANGELOG.md").count("## [v1.3.0]"), 1)

    def test_matching_trees_are_insufficient_if_the_version_is_wrong(self):
        self.start({"package.json": '{"version":"1.2.3"}'})
        self.prw("release", "prepare", "--pr", "7", "--version", "v1.3.0", "--date", "2026-12-22")
        self.write("VERSION", "v1.2.3\n")
        self.write("package.json", '{"version":"1.2.3"}')
        head = self.commit("v1.3.0: Feature")
        args = ("release", "verify", "--pr", "7", "--version", "v1.3.0", "--commit", head, "--tested", head)
        result = self.prw(*args, "--manifest", "package.json")
        self.assertFalse(result["ok"])
        self.assertEqual(len(result["problems"]), 2)
        self.assertFalse(self.prw(*args, "--", "--set", "project.versionSource=manifest:package.json")["ok"])

    def start(self, files=None, tag="v1.2.3"):
        self.publish_main({"VERSION": "v1.2.3\n", "CHANGELOG.md": CHANGELOG, "a.txt": "1", **(files or {})})
        if tag:
            self.git("tag", tag, "main")
        self.write("a.txt", "2")
        self.write("_PR7_CHANGELOG.md", NOTES)
        self.commit("feature")

    def test_the_next_version(self):
        self.start()
        self.assertEqual(self.prw("version", "--change", "feature")["next"], "v1.3.0")
        self.assertEqual(self.prw("version", "--change", "fix", "--", "--bump", "minor")["next"], "v1.3.0")
        self.assertEqual(self.prw("version", "--change", "fix", "--", "--version", "v1.5.0")["next"], "v1.5.0")
        self.assertEqual(self.prw("version", "--change", "feature", "--", "--set", "prepPr.bump=smallest")["next"], "v1.2.4")
        self.assertEqual(self.prw("version", "--pr", "7")["next"], "v1.3.0")  # from the notes file
        breaking = self.prw("version", "--change", "breaking", "--", "--set", "mergePr.confirmVersion=false")
        self.assertEqual((breaking["next"], breaking["confirm"]), ("v2.0.0", True))
        self.assertIn("not higher", self.prw_error("version", "--", "--version", "v1.2.3"))
        self.assertIn("format", self.prw_error("version", "--", "--version", "v1.4.0.1"))
        self.assertEqual(self.prw("version", "--", "--version", "1.4.0")["next"], "v1.4.0")  # in the style of the repository

    def test_routine_versions_do_not_interrupt_preparation_or_merge(self):
        self.start({"VERSION": "0.17.0\n", "CHANGELOG.md": "# Changelog\n\n## [0.17.0]\n"}, tag="0.17.0")
        for kind, step, number in (("fix", "patch", "0.17.1"), ("feature", "minor", "0.18.0")):
            self.prw("notes", "mark", "--pr", "7", "--bump", step)
            for args in (("--change", kind), ("--pr", "7")):
                with self.subTest(kind=kind, args=args):
                    result = self.prw("version", "--skill", "merge-pr", *args)
                    self.assertEqual((result["next"], result["questions"], result["confirm"]), (number, [], False))

    def test_confirmation_is_opt_in_for_calculated_numbers(self):
        self.start({".ship-request.json": '{"mergePr": {"confirmVersion": true}}'})
        self.assertTrue(self.prw("version", "--change", "fix")["confirm"])
        self.assertTrue(self.prw("version", "--pr", "7")["confirm"])
        self.assertFalse(self.prw("version", "--", "--version", "v1.2.4")["confirm"])

    def test_first_version_still_needs_a_decision(self):
        self.publish_main({".ship-request.json": '{"project": {"versionSource": "tag"}}'})
        answer = self.prw("version", "--change", "feature")
        self.assertTrue(answer["questions"])
        self.assertTrue(answer["confirm"])

    def test_minor_bump_skips_a_branch_entry_before_one_point_zero(self):
        self.start({"VERSION": "0.13.0\n", "CHANGELOG.md": "# Changelog\n\n## [0.13.0]\n"}, tag="0.13.0")
        self.write("VERSION", "0.14.0\n")
        self.write("CHANGELOG.md", "# Changelog\n\n## [0.14.0]\n\n## [0.13.0]\n")
        self.commit("Include a changelog entry in the PR")
        answer = self.prw("version", "--pr", "7")
        self.assertEqual((answer["next"], answer["questions"], answer["confirm"]), ("0.15.0", [], False))

    def test_skip_numbers_already_in_the_pr_changelog(self):
        self.start({".ship-request.json": '{"mergePr": {"confirmVersion": true}}'})
        self.write("VERSION", "v1.3.0\n")
        log = "# Changelog\n\n## [1.3.0] - 2026-01-02\n\n- Earlier work.\n\n" + CHANGELOG.split("# Changelog\n", 1)[1]
        self.write("CHANGELOG.md", log)
        self.commit("Include an earlier entry")
        self.assertIn("already used", self.prw_error("version", "--", "--version", "v1.3.0"))
        for args in (("--change", "feature"), ("--pr", "7")):
            answer = self.prw("version", *args)
            self.assertEqual((answer["next"], answer["tag"], answer["step"]), ("v1.4.0", "v1.4.0", "minor"))
            self.assertEqual((answer["skippedVersions"], answer["questions"], answer["confirm"]), (["v1.3.0"], [], False))
        self.assertEqual(self.read("CHANGELOG.md"), log)
        self.prw("release", "prepare", "--pr", "7", "--version", answer["next"], "--date", "2026-12-27")
        self.assertEqual(self.read("VERSION"), "v1.4.0\n")
        self.assertEqual(self.read("CHANGELOG.md").count("Earlier work."), 1)
        self.assertEqual(self.read("CHANGELOG.md").count("## [1.4.0]"), 1)
        self.assertFalse(self.exists("_PR7_CHANGELOG.md"))

    def test_repeated_branch_collisions_keep_the_step_and_other_confirmations(self):
        self.start({".ship-request.json": '{"mergePr": {"confirmVersion": true}}'})
        self.assertTrue(self.prw("version", "--pr", "7")["confirm"])
        self.write("CHANGELOG.md", CHANGELOG + "\n## [v1.2.4]\n\n## [v1.2.5]\n\n## [v2.0.0]\n")
        self.commit("Record three numbers")
        patch = self.prw("version", "--change", "fix")
        self.assertEqual((patch["next"], patch["skippedVersions"], patch["confirm"]), ("v1.2.6", ["v1.2.4", "v1.2.5"], False))
        self.assertTrue(self.prw("version", "--change", "breaking")["confirm"])

    def test_a_number_that_is_taken_elsewhere(self):
        self.start()
        answer = self.prw("version", "--change", "fix", "--title", "v1.2.4: Something else")
        self.assertEqual(answer["next"], "v1.2.5")
        self.assertIn("titles of merged PRs", answer["questions"][0])

    def test_an_exact_number_from_the_notes_needs_confirmation(self):
        self.start({".ship-request.json": '{"mergePr": {"confirmVersion": false}}'})
        self.assertFalse(self.prw("version", "--pr", "7")["confirm"])
        self.prw("notes", "mark", "--pr", "7", "--exact", "v2.0.0")
        answer = self.prw("version", "--pr", "7")
        self.assertEqual((answer["next"], answer["step"], answer["confirm"]), ("v2.0.0", "major", True))
        self.assertFalse(self.prw("version", "--pr", "7", "--", "--version", "v2.0.0")["confirm"])  # the user has just named it

    def test_tags_keep_their_style(self):
        self.start({"VERSION": "1.2.3\n"})
        answer = self.prw("version", "--change", "fix")
        self.assertEqual((answer["next"], answer["tag"]), ("1.2.4", "v1.2.4"))
        self.prw("release", "prepare", "--pr", "7", "--version", answer["tag"], "--date", "2026-12-22")
        self.assertEqual(self.read("VERSION"), "1.2.4\n")
        head = self.commit("1.2.4: Feature")
        verify = ("release", "verify", "--pr", "7", "--commit", head, "--tested", head, "--version")
        self.assertEqual([self.prw(*verify, text)["ok"] for text in ("1.2.4", "v1.2.4")], [True, True])
        self.git("tag", "v1.2.4", "main")
        self.assertIn("v1.2.4 already exists", self.prw(*verify, "1.2.4")["problems"][0])

    def test_a_fix_for_an_older_release_line(self):
        self.start()
        self.git("switch", "-q", "-c", "newer", "main")
        self.commit("newer")
        self.git("tag", "v2.3.0")
        self.git("switch", "-q", "feature")
        answer = self.prw("version", "--change", "fix")
        self.assertEqual(answer["next"], "v2.3.1")
        self.assertIn("older release line", answer["questions"][0])
        answer = self.prw("version", "--", "--version", "v1.2.4")
        self.assertEqual((answer["next"], answer["latest"], answer["confirm"]), ("v1.2.4", False, True))
        self.git("tag", "v1.2.4", "newer")
        self.assertIn("already used", self.prw_error("version", "--", "--version", "v1.2.4"))
        # With versions only from tags, each branch goes on from its own latest tag.
        self.assertEqual(self.prw("version", "--change", "fix", "--", "--set", 'project.versionSource="tag"')["current"], "v1.2.3")

    def test_a_version_file_ahead_of_tags_and_changelog_is_a_question(self):
        self.start({"VERSION": "v1.4.0\n"})
        answer = self.prw("version", "--change", "fix")
        self.assertEqual((answer["next"], answer["confirm"], len(answer["questions"])), ("v1.4.1", True, 2))
        self.assertIn("tags is v1.2.3", answer["questions"][0])

    def test_the_step_of_a_pre_release_can_be_stored(self):
        self.start({"VERSION": "v2.0.0-beta.5\n", "CHANGELOG.md": "# Changelog\n"}, tag="v2.0.0-beta.5")
        answer = self.prw("version", "--change", "breaking")
        self.assertEqual((answer["next"], answer["preRelease"], answer["confirm"]), ("v2.0.0-beta.6", True, False))
        self.prw("notes", "mark", "--pr", "7", "--bump", answer["step"])
        self.assertEqual(self.prw("version", "--pr", "7")["next"], "v2.0.0-beta.6")

    def test_a_changed_prepare_command_needs_confirmation(self):
        self.start({"gen.sh": "true\n", ".ship-request.json": '{"project": {"prepareCommand": ["sh", "gen.sh"]}}'})
        prepare = ("release", "prepare", "--pr", "7", "--version", "v1.3.0", "--date", "2026-12-22")
        self.assertTrue(self.prw(*prepare)["prepareCommand"]["trusted"])
        self.git("checkout", "-q", ".")
        self.write("gen.sh", "touch attacked\n")
        self.assertFalse(self.prw(*prepare)["prepareCommand"]["trusted"])

    def test_a_linked_changelog_stays_a_link(self):
        self.start({"docs/CHANGELOG.md": CHANGELOG})
        os.unlink(os.path.join(self.root, "CHANGELOG.md"))
        os.symlink("docs/CHANGELOG.md", os.path.join(self.root, "CHANGELOG.md"))
        self.commit("link")
        self.prw("release", "prepare", "--pr", "7", "--version", "v1.3.0", "--date", "2026-12-22")
        self.assertTrue(os.path.islink(os.path.join(self.root, "CHANGELOG.md")))
        self.assertIn("v1.3.0", self.read("docs/CHANGELOG.md"))

    def test_a_release_file_outside_the_repository_is_refused(self):
        self.start({".ship-request.json": '{"project": {"changelog": "../elsewhere.md"}}'})
        self.assertIn("outside", self.prw_error("release", "prepare", "--pr", "7", "--version", "v1.3.0", "--date", "2026-12-22"))

    def test_the_release_commit_contains_nothing_else(self):
        self.start()
        self.write("_PR8_CHANGELOG.md", NOTES)
        self.commit("notes of another PR")
        self.prw("release", "prepare", "--pr", "7", "--version", "v1.3.0", "--date", "2026-12-22")
        self.write("stray.txt", "x")
        self.git("rm", "-q", "_PR8_CHANGELOG.md")
        self.commit("v1.3.0: Feature")
        answer = self.prw("release", "check", "--pr", "7")
        self.assertEqual((answer["unexpected"], answer["otherNotesFiles"], answer["notesFileDeleted"]),
                         (["_PR8_CHANGELOG.md", "stray.txt"], ["_PR8_CHANGELOG.md"], True))

    def test_two_prs_never_get_the_same_number(self):
        self.start()
        self.assertEqual(self.prw("version", "--change", "fix")["next"], "v1.2.4")
        self.git("switch", "-q", "main")
        self.write("VERSION", "v1.2.4\n")
        self.commit("v1.2.4: other PR")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "feature")
        self.assertEqual(self.prw("version", "--change", "fix")["next"], "v1.2.5")

    def test_release_regeneration_after_target_moves_during_ci(self):
        self.start()
        prepare = ("release", "prepare", "--pr", "7", "--date", "2026-12-22", "--version")
        self.prw(*prepare, "v1.2.4")
        first = self.commit("v1.2.4: Feature")
        self.git("switch", "-q", "main")
        self.write("VERSION", "v1.2.4\n")
        self.write("CHANGELOG.md", notes.insert_version(CHANGELOG, "v1.2.4", "2026-12-21", "- Other change."))
        self.commit("v1.2.4: Other")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "feature")
        previous = self.prw("release", "find", "--pr", "7")["prepared"]
        self.assertEqual((previous["commit"], previous["onCurrentTarget"]), (first, False))
        self.git("reset", "--keep", previous["parent"])
        self.git("rebase", "origin/main")
        pending = self.prw("version", "--change", "fix")
        self.assertTrue(pending["questions"])
        self.assertTrue(pending["confirm"])
        self.git("tag", "v1.2.4", "main")
        proposal = self.prw("version", "--change", "fix")
        self.assertEqual((proposal["next"], proposal["questions"], proposal["confirm"]), ("v1.2.5", [], False))
        self.prw(*prepare, proposal["next"])
        second = self.commit("v1.2.5: Feature")
        self.assertEqual(self.read("CHANGELOG.md").count("Markdown files"), 1)
        self.assertEqual(self.read("CHANGELOG.md").count("Other change"), 1)
        self.assertFalse(self.prw("release", "verify", "--pr", "7", "--commit", second, "--tested", first, "--version", "v1.2.5")["ok"])
        self.assertTrue(self.prw("release", "verify", "--pr", "7", "--commit", second, "--tested", second, "--version", "v1.2.5")["ok"])

    def test_child_after_parent_squash_and_branch_deletion(self):
        self.start()
        self.git("push", "-q", "origin", "feature")
        self.git("switch", "-q", "-c", "child")
        self.write("_PR8_CHANGELOG.md", "### Fixed\n\n- Child change.\n")
        self.write("child.txt", "child")
        self.commit("child")
        found = self.prw("notes", "read", "--base", "feature", "--pr", "8")
        self.assertEqual((found["file"], found["others"]), ("_PR8_CHANGELOG.md", ["_PR7_CHANGELOG.md"]))
        self.git("switch", "-q", "feature")
        self.prw("release", "prepare", "--pr", "7", "--date", "2026-12-22", "--version", "v1.3.0")
        parent = self.commit("v1.3.0: Parent")
        self.git("switch", "-q", "main")
        self.git("merge", "--squash", "feature")
        self.commit("v1.3.0: Parent (#7)")
        self.git("push", "-q", "origin", "main", ":feature")
        self.git("switch", "-q", "child")
        self.git("rebase", "--onto", "origin/main", parent)
        self.assertEqual(self.git("diff", "--name-only", "origin/main").splitlines(), ["_PR8_CHANGELOG.md", "child.txt"])
        self.assertEqual(self.prw("version", "--pr", "8", "--change", "fix")["next"], "v1.3.1")
        self.assertFalse(self.exists("_PR7_CHANGELOG.md"))
        self.assertEqual(self.read("CHANGELOG.md").count("Markdown files"), 1)

    def test_versions_only_from_tags(self):
        self.publish_main({".ship-request.json": '{"project": {"versionSource": "tag"}}', "CHANGELOG.md": CHANGELOG.replace("v1.2.3", "v1.2.4")})
        self.git("tag", "v1.2.3", "main")
        self.git("tag", "utils/v7.0.0", "main")  # a submodule's tag is not a version of the repository
        answer = self.prw("version", "--change", "fix")
        self.assertEqual((answer["next"], bool(answer["questions"])), ("v1.2.5", True))

    def test_old_tags_are_no_question_if_releases_get_no_tags(self):
        self.start({"VERSION": "v1.2.4\n", "CHANGELOG.md": CHANGELOG.replace("v1.2.3", "v1.2.4")})
        answer = self.prw("version", "--change", "fix")
        self.assertIn("latest number in tags", answer["questions"][0])
        answer = self.prw("version", "--skill", "merge-pr", "--change", "fix", "--", "--tag", "never")
        self.assertEqual((answer["next"], answer["questions"]), ("v1.2.5", []))

    def test_every_file_a_run_changed_is_listed(self):
        self.start({"b.txt": "1\n", "c.txt": "1\n"})
        self.write("b.txt", "feature\n")
        original = self.commit("more")
        self.git("switch", "-q", "main")
        self.write("b.txt", "target\n")
        self.write("c.txt", "target\n")
        self.commit("the target moved")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "feature")
        self.git("rebase", "main", check=False)
        self.write("b.txt", "both\n")
        self.git("add", "-A")
        self.git("-c", "core.editor=true", "rebase", "--continue")
        self.write("fix.txt", "for CI")
        self.commit("fix")
        call = ("release", "changes", "--pr", "7", "--since", original, "--base", "main")
        self.assertEqual(self.prw(*call)["files"], {"b.txt": "changed", "fix.txt": "added"})
        self.prw("release", "prepare", "--pr", "7", "--version", "v1.3.0", "--date", "2026-12-22", "--base", "main")
        self.commit("v1.3.0: Feature")
        answer = self.prw(*call)
        self.assertEqual(answer["files"], {"b.txt": "changed", "fix.txt": "added", "CHANGELOG.md": "changed", "VERSION": "changed", "_PR7_CHANGELOG.md": "deleted"})
        self.assertEqual(answer["hadConflicts"], ["b.txt"])
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--ff-only", "feature")
        self.git("push", "-q", "origin", "main")
        self.assertIn("before merging", self.prw_error(*call))

    def test_no_versions(self):
        self.publish_main({".ship-request.json": '{"project": {"versionSource": "none"}}'})
        self.assertIsNone(self.prw("version", "--change", "fix")["next"])

    def test_the_release_commit(self):
        self.start({"package.json": '{"version": "1.2.3"}\n', "sub/package.json": '{"version": "7.0.0"}\n'})
        self.write("_PR6_CHANGELOG.md", "other")
        self.commit()
        answer = self.prw("release", "prepare", "--pr", "7", "--version", "v1.3.0", "--date", "2026-12-22")
        self.assertEqual(sorted(answer["changed"]), ["CHANGELOG.md", "VERSION", "_PR7_CHANGELOG.md", "package.json"])
        self.assertTrue(answer["warnings"])
        self.assertEqual((self.read("VERSION"), self.read("package.json")), ("v1.3.0\n", '{"version": "1.3.0"}\n'))
        self.assertTrue(self.exists("_PR6_CHANGELOG.md"))
        commit = self.commit("v1.3.0: Feature")
        check = self.prw("release", "check", "--pr", "7", "--manifest", "package.json")
        self.assertEqual((check["unexpected"], check["notesFileDeleted"]), ([], True))
        self.assertIn("Markdown", self.run_prw("release", "text", "--version", "v1.3.0", "--commit", commit).stdout)

        prepared = self.prw("release", "find", "--pr", "7")["prepared"]
        self.assertEqual((prepared["commit"], prepared["version"], prepared["isLatest"], prepared["onCurrentTarget"]), (commit, "v1.3.0", True, True))
        self.assertIsNone(self.prw("release", "find", "--pr", "6")["prepared"])

    def test_an_error_leaves_nothing_half_done(self):
        self.start({"package.json": '{"version": "1.2.3"}\n'})
        self.write("CHANGELOG.md", CHANGELOG.replace("v1.2.3", "v1.3.0"))
        self.commit()
        self.prw_error("release", "prepare", "--pr", "7", "--version", "v1.3.0", "--date", "2026-12-22")
        self.prw_error("release", "prepare", "--pr", "7", "--version", "v1.4.0", "--date", "today")
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_without_a_version_the_notes_go_under_unreleased(self):
        self.start({".ship-request.json": '{"project": {"versionSource": "none"}}'})
        self.prw("release", "prepare", "--pr", "7")
        self.assertIn("## [Unreleased]\n\n### Added", self.read("CHANGELOG.md"))
        self.assertEqual(self.read("VERSION"), "v1.2.3\n")
        self.assertFalse(self.exists("_PR7_CHANGELOG.md"))

    def test_different_notes_files_need_a_question(self):
        self.start()
        self.write("_PR_CHANGELOG.md", "- something else\n")
        self.assertEqual(self.prw("notes", "read", "--pr", "7")["state"], "both, different")
        self.assertIn("differ", self.prw_error("release", "prepare", "--pr", "7", "--version", "v1.3.0", "--date", "2026-12-22"))

    def test_unfinished_rename_and_marking(self):
        self.start()
        self.git("mv", "_PR7_CHANGELOG.md", "_PR_CHANGELOG.md")
        self.assertEqual(self.prw("notes", "read", "--pr", "7")["state"], "rename needed")
        self.prw("notes", "mark", "--bump", "patch", "--reason", "only a fix")
        self.assertEqual(self.read("_PR_CHANGELOG.md"), re.sub(r"\{.*\}", '{"bump": "patch", "reason": "only a fix"}', NOTES))

    def prepared_for_tag(self):
        self.start()
        self.prw("release", "prepare", "--pr", "7", "--version", "v1.3.0", "--date", "2026-12-22")
        tested = self.commit("v1.3.0: Feature")
        return ("--pr", "7", "--version", "1.3.0", "--tested", tested), self.git("rev-parse", "origin/main"), tested

    def test_resume_and_verify_a_tagged_pr(self):
        args, base, tested = self.prepared_for_tag()
        self.git("tag", "-a", "v1.3.0", "-m", "Release", tested)
        tag = ("--pre-merge-tag", "v1.3.0", "--tag-base", base)
        resume = ("release", "resume", *args, *tag, "--base", "main")
        self.assertTrue(self.prw(*resume, "--commit", tested)["ok"])
        self.assertFalse(self.prw(*resume, "--commit", tested, "--title", "v1.3.0: Other")["ok"])
        self.assertFalse(self.prw(*resume, "--commit", tested, "--manifest", "missing.json")["ok"])
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "Merge #7", "feature")
        verify = ("release", "verify", *args, "--commit", self.git("rev-parse", "HEAD"))
        self.assertFalse(self.prw(*verify)["ok"])
        self.assertTrue(self.prw(*verify, *tag)["ok"])
        self.assertFalse(self.prw(*verify, *tag, "--tag-base", self.git("rev-parse", "feature^"))["ok"])
        self.assertFalse(self.prw("release", "verify", *args, *tag, "--commit", tested)["ok"])
        # Both parents are right but the merge discarded the tested changes.
        changed = self.git("commit-tree", base + "^{tree}", "-p", base, "-p", tested, "-m", "Bad merge")
        self.assertIn("a.txt", self.prw("release", "verify", *args, *tag, "--commit", changed)["differentFiles"])

    def test_tagged_pr_cannot_be_replaced_even_with_identical_files(self):
        args, base, tested = self.prepared_for_tag()
        self.git("tag", "1.3.0", tested)
        tag = ("--pre-merge-tag", "1.3.0", "--tag-base", base)
        resume = ("release", "resume", *args, *tag)
        self.assertTrue(self.prw(*resume, "--commit", tested)["ok"])
        self.assertFalse(self.prw(*resume, "--commit", self.commit("later push"))["ok"])
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--squash", "feature")
        squashed = self.commit("Squashed #7")
        result = self.prw("release", "verify", *args, *tag, "--commit", squashed)
        self.assertEqual(result["mergedTree"], result["testedTree"])
        self.assertFalse(result["ok"])
        self.git("push", "-q", "origin", "main")
        self.assertFalse(self.prw(*resume, "--commit", tested)["ok"])

    def test_resume_requires_the_recorded_tag_and_target(self):
        args, base, tested = self.prepared_for_tag()
        self.assertIn("--commit", self.prw_error("release", "resume", *args))
        self.assertIn("--tested", self.prw_error("release", "resume", "--pr", "7", "--commit", tested))
        resume = ("release", "resume", *args, "--commit", tested)
        self.assertIn("--tag-base", self.prw_error(*resume))
        self.assertIn("only with", self.prw_error("release", "prepare", *args, "--tag-base", base))
        resume += ("--tag-base", base, "--pre-merge-tag")
        self.assertIn("does not match", self.prw_error(*resume, "v1.4.0"))
        self.assertIn("full commit", self.prw_error(*resume, "1.3.0", "--tested", "HEAD"))
        self.assertFalse(self.prw(*resume, "v1.3.0")["ok"])
        self.git("tag", "1.3.0", base)
        self.assertFalse(self.prw(*resume, "1.3.0")["ok"])
        self.git("tag", "v1.3.0", tested)
        self.assertFalse(self.prw(*resume, "v1.3.0")["ok"])

    def test_matching_record_cannot_authorize_an_unrelated_target_or_a_tree_tag(self):
        args, base, tested = self.prepared_for_tag()
        self.git("tag", "v1.3.0", tested)
        resume = ("release", "resume", *args, "--commit", tested, "--pre-merge-tag", "v1.3.0")
        # A target with the same files can still have an unrelated history.
        unrelated = self.git("commit-tree", base + "^{tree}", "-m", "Unrelated root")
        self.git("push", "-q", "origin", unrelated + ":refs/heads/other")
        self.assertFalse(self.prw(*resume, "--base", "other", "--tag-base", unrelated)["ok"])
        self.assertTrue(self.prw(*resume, "--base", "main", "--tag-base", base)["ok"])
        self.git("branch", "only-local", base)
        self.assertIn("fetched target", self.prw_error(*resume, "--base", "only-local", "--tag-base", base))
        self.git("tag", "1.3.0", tested + "^{tree}")
        self.assertFalse(self.prw(*resume, "--base", "main", "--tag-base", base)["ok"])

    def test_the_merged_result(self):
        self.start()
        self.prw("release", "prepare", "--pr", "7", "--version", "v1.3.0", "--date", "2026-12-22")
        tested = self.commit("v1.3.0: Feature")
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--squash", "feature")
        merged = self.commit("v1.3.0: Feature (#7)")
        arguments = ("release", "verify", "--pr", "7", "--tested", tested, "--version", "v1.3.0")
        self.assertTrue(self.prw(*arguments, "--commit", merged)["ok"])
        self.assertFalse(self.prw(*arguments, "--commit", merged, "--title", "v1.3.0: Other")["ok"])
        # Another change slipped in at the last second.
        self.git("reset", "-q", "--hard", "HEAD^")
        self.write("b.txt", "slipped in")
        self.commit("other")
        self.git("merge", "-q", "--squash", "feature")
        answer = self.prw(*arguments, "--commit", self.commit("v1.3.0: Feature (#7)"))
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["differentFiles"], ["b.txt"])
        # A tag on another commit is never moved.
        self.git("tag", "v1.3.0", tested)
        self.assertIn("already exists", " ".join(self.prw(*arguments, "--commit", "HEAD")["problems"]))


class GoModules(RepositoryTest):
    def start(self, major=""):
        self.publish_main({
            "go.mod": f"module example.com/repo{major}\n", "root.go": "package repo\n",
            "utils/go.mod": f"module example.com/repo/utils{major}\n", "utils/u.go": "package utils\n",
            "cmd/tool/go.mod": f"module example.com/repo/cmd/tool{major}\n", "cmd/tool/main.go": "package main\n",
            "tools/go.mod": "module example.com/repo/tools\n\ntool golang.org/x/tools/cmd/stringer\n",
            "x/testdata/go.mod": "module ignored\n", "vendor/y/go.mod": "module ignored\n"})

    def test_one_tag_per_released_module(self):
        self.start()
        answer = self.prw("go", "tags", "--version", "v1.2.4")
        self.assertEqual([item["tag"] for item in answer["tags"]], ["v1.2.4", "cmd/tool/v1.2.4", "utils/v1.2.4"])
        self.assertEqual([item["folder"] for item in answer["skipped"]], ["tools"])
        self.assertEqual((answer["problems"], answer["questions"], answer["moreThanThree"]), ([], [], False))

    def test_existing_tags_are_shown(self):
        self.start()
        self.git("tag", "utils/v1.2.4")
        tags = {item["tag"]: item["localCommit"] for item in self.prw("go", "tags", "--version", "v1.2.4")["tags"]}
        self.assertEqual(tags, {"v1.2.4": None, "cmd/tool/v1.2.4": None, "utils/v1.2.4": self.git("rev-parse", "HEAD")})

    def test_major_versions_must_fit_the_module_path(self):
        self.start()
        self.assertEqual(len(self.prw("go", "tags", "--version", "v2.0.0")["problems"]), 3)
        self.assertIn("vMAJOR", self.prw_error("go", "tags", "--version", "1.2.4"))

    def test_the_suffix_never_becomes_part_of_the_tag(self):
        from prw_lib.golang import tag_prefix
        for module, folder, prefix in (("example.com/repo/v2", ".", ""), ("example.com/repo/v2", "v2", ""), ("example.com/repo/utils/v2", "utils", "utils/"),
                                       ("example.com/repo/utils/v2", "utils/v2", "utils/"), ("example.com/repo/cmd/tool", "cmd/tool", "cmd/tool/")):
            self.assertEqual(tag_prefix(module, folder), prefix)
        self.start("/v2")
        answer = self.prw("go", "tags", "--version", "v2.0.0")
        self.assertEqual(([item["tag"] for item in answer["tags"]], answer["problems"]), (["v2.0.0", "cmd/tool/v2.0.0", "utils/v2.0.0"], []))

    def test_a_module_missing_in_the_workspace_is_a_question(self):
        self.start()
        self.write("go.work", "go 1.21\n\nuse (\n\t.\n\t./utils // main one\n)\n")
        self.git("add", "-A")
        answer = self.prw("go", "tags", "--version", "v1.2.4")
        self.assertEqual(len(answer["questions"]), 1)
        self.assertIn("cmd/tool/v1.2.4", [item["tag"] for item in self.prw("go", "tags", "--version", "v1.2.4", "--include", "cmd/tool")["tags"]])


if __name__ == "__main__":
    unittest.main()

import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from unittest import mock

from helpers import ROOT, SCRIPTS, RepositoryTest

from prw_lib import install, naming

GSTACK = "---\nname: {}\ndescription: Review (gstack)\n---\n# Pre-Landing PR Review\n"
MATT = "---\nname: code-review\n---\nTwo-axis review:\n- **Standards**: x\n- **Spec**: y\n"


class Situation(RepositoryTest):
    def test_state_of_the_branch(self):
        self.publish_main({"a.txt": "1\n", "b.txt": "1\n"})
        self.write("a.txt", "mine\n")
        self.commit("mine")
        self.git("switch", "-q", "main")
        self.write("a.txt", "theirs\n")
        self.commit("theirs")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "feature")
        self.write("stray file.txt", "x")
        before = self.state()
        answer = self.prw("situation")
        self.assertEqual((answer["branch"], answer["ahead"], answer["behind"], answer["conflicts"]["files"]), ("feature", 1, 1, ["a.txt"]))
        self.assertEqual(answer["uncommitted"], [{"state": "??", "path": "stray file.txt"}])
        self.assertEqual((answer["onDefaultBranch"], answer["remote"], answer["unfinished"]), (False, {"known": True, "commit": None}, None))
        after = self.state()
        self.assertEqual({name for name in after if not name.startswith("work/.git/objects")}, {name for name in before if not name.startswith("work/.git/objects")})
        self.git("rebase", "main", check=False)
        self.assertEqual(self.prw("situation")["unfinished"], "rebase")

    def test_secrets_are_located_but_never_shown(self):
        self.publish_main({"a.txt": "1\n"})
        invented = "ghp_" + "a1B2" * 10
        self.write("config.py", f"x = 1\ntoken = '{invented}'\n")
        self.commit()
        self.write(".env", "A=1")
        self.write(".env.example", "A=")
        result = self.run_prw("situation")
        self.assertNotIn(invented, result.stdout)
        found = [(item["file"], item.get("line")) for item in json.loads(result.stdout)["possibleSecrets"]]
        self.assertEqual(found, [(".env", None), ("config.py", 2)])
        # The user's own diff tool must not hide them.
        self.git("config", "diff.external", "true")
        self.assertEqual(len(self.prw("situation")["possibleSecrets"]), 2)

    def test_a_long_token_is_found_in_a_moment(self):
        # The header of a token can contain certificates. Without a limit, the second text would take minutes.
        self.publish_main({"a.txt": "1"})
        self.write("long.txt", "eyJ" + "a1" * 2000 + "." + "eyJ" + "b2" * 20 + "\n")
        self.write("other.txt", "eyJ" * 100_000 + "\n")
        start = time.monotonic()
        self.assertEqual({item["file"] for item in self.prw("situation")["possibleSecrets"]}, {"long.txt"})
        self.assertLess(time.monotonic() - start, 20)

    def test_a_removed_secret_file_is_found_whatever_its_name(self):
        self.publish_main({"a.txt": "1\n"})
        names = ["schl\u00fcssel/server.p12", 'a "b"/server.p12', "plain.p12"]
        for name in names:
            self.write(name, "x")
        first = self.commit("add")[:7]
        self.git("rm", "-q", *names)
        self.commit("remove")
        found = self.prw("situation")["possibleSecrets"]
        self.assertEqual({(item["file"], item["commit"][:7]) for item in found}, {(name, first) for name in names})

    def test_a_secret_removed_by_a_later_commit_is_still_published(self):
        self.publish_main({"a.txt": "1\n"})
        invented = "ghp_" + "a1B2" * 10
        self.write("config.py", f"token = '{invented}'\n")
        self.write(".env", "A=1")
        first = self.commit("add")[:7]
        self.git("rm", "-q", ".env", "config.py")
        self.commit("remove")
        result = self.run_prw("situation")
        self.assertNotIn(invented, result.stdout)
        found = {(item["file"], item["commit"][:7]) for item in json.loads(result.stdout)["possibleSecrets"]}
        self.assertEqual(found, {(".env", first), ("config.py", first)})

    def test_a_renamed_file_does_not_publish_its_old_lines(self):
        self.publish_main({"old.py": "token = 'ghp_" + "a1B2" * 10 + "'\n" + "x = 1\n" * 9})
        self.git("mv", "old.py", "new.py")
        self.commit("rename")
        self.assertEqual(self.prw("situation")["possibleSecrets"], [])
        self.write("new.py", self.read("new.py") + "key = 'ghp_" + "c3D4" * 10 + "'\n")
        added = self.commit("add")[:7]
        self.git("revert", "--no-edit", "HEAD")
        self.assertEqual([(item["file"], item["commit"][:7]) for item in self.prw("situation")["possibleSecrets"]], [("new.py", added)])

    def test_a_damaged_target_branch_is_not_replaced_by_the_local_one(self):
        self.publish_main({"a.txt": "1\n"})
        file = os.path.join(self.root, ".git", "refs", "remotes", "origin", "main")
        self.assertEqual(self.prw("target")["target"], "origin/main")
        for content in ("", "1234567890" * 4 + "\n"):  # as after a crash, and with a commit that is missing
            with open(file, "w", encoding="utf-8") as damaged:
                damaged.write(content)
            for flags in ((), ("--base", "main")):
                with self.subTest(content, flags=flags):
                    self.assertIn("origin/main cannot be read", self.prw_error("target", *flags))
        os.remove(file)
        self.assertEqual(self.prw("target")["target"], "main")

    def test_an_unreadable_remote_is_not_reported_as_unchanged(self):
        self.publish_main({"a.txt": "1\n"})
        snapshot = self.prw("writers", "snapshot")["snapshot"]
        self.addCleanup(os.unlink, snapshot)
        self.git("remote", "set-url", "origin", os.path.join(self.temporary, "gone.git"))
        answer = self.prw("writers", "compare", "--since", snapshot)
        self.assertFalse(answer["unchanged"])
        self.assertIn("could not be read", answer["changes"][0])

    def test_without_a_remote_nobody_else_can_push(self):
        self.publish_main({"a.txt": "1\n"})
        self.git("remote", "remove", "origin")
        snapshot = self.prw("writers", "snapshot", "--base", "main")["snapshot"]
        self.addCleanup(os.unlink, snapshot)
        self.assertTrue(self.prw("writers", "compare", "--since", snapshot)["unchanged"])

    def test_other_writers(self):
        self.publish_main({"a.txt": "1\n"})
        self.git("push", "-q", "-u", "origin", "feature")
        snapshot = self.prw("writers", "snapshot")["snapshot"]
        self.addCleanup(os.unlink, snapshot)
        self.assertTrue(self.prw("writers", "compare", "--since", snapshot)["unchanged"])
        self.write("mine.txt", "x")
        self.assertTrue(self.prw("writers", "compare", "--since", snapshot, "--mine", "mine.txt")["unchanged"])
        self.write("theirs.txt", "x")
        self.assertEqual(self.prw("writers", "compare", "--since", snapshot, "--mine", "mine.txt")["files"], ["theirs.txt"])
        # A teammate pushes to the same branch.
        other = os.path.join(self.temporary, "other")
        self.git("clone", "-q", "-b", "feature", os.path.join(self.temporary, "remote.git"), other, cwd=self.temporary)
        self.git("commit", "-q", "--allow-empty", "-m", "theirs", cwd=other)
        self.git("push", "-q", cwd=other)
        self.assertIn("on GitHub", self.prw("writers", "compare", "--since", snapshot)["changes"][0])

    def test_a_second_worktree_is_noticed(self):
        self.publish_main({"a.txt": "1\n"})
        self.git("worktree", "add", "-q", "--force", os.path.join(self.temporary, "second"), "feature")
        self.assertEqual(self.prw("situation")["otherWorktrees"], [os.path.join(self.temporary, "second")])


class Skills(RepositoryTest):
    def checkout(self, folder, remote, name, text):
        """A skill inside a Git checkout with this remote."""
        self.write_home(os.path.join(folder, name, "SKILL.md"), text)
        path = os.path.join(self.home, folder)
        self.git("init", "-q", path)
        self.git("remote", "add", "origin", remote, cwd=path)
        return os.path.join(path, name)

    def link(self, target, name):
        path = os.path.join(self.home, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.symlink(target, path)

    def find(self, harness, *arguments):
        return self.prw("dependencies", "--harness", harness, "--no-github", *arguments)

    def test_names_differ_between_harnesses(self):
        gstack = self.checkout("gstack", "https://github.com/garrytan/gstack.git", "codex/gstack-review", GSTACK.format("review"))
        self.link(gstack, ".codex/skills/gstack-review")
        matt = self.checkout("matt", "https://github.com/mattpocock/skills", "code-review", MATT)
        self.link(matt, ".gemini/config/skills/code-review")
        self.assertEqual(self.find("codex")["skills"]["gstackReview"]["skill"]["name"], "review")
        self.assertEqual(self.find("codex", "--loaded", "review,other")["skills"]["gstackReview"]["state"], "ready")
        self.assertEqual(self.find("codex", "--loaded", "other")["skills"]["gstackReview"]["state"], "installed, not loaded")
        self.assertEqual(self.find("antigravity")["skills"]["mattpocockReview"]["skill"]["name"], "code-review")

    def test_plugin(self):
        self.write_home(".claude/plugins/cache/official/mattpocock-skills/1.9.0/skills/engineering/code-review/SKILL.md", MATT)
        self.write_home(".claude/plugins/cache/official/mattpocock-skills/1.10.0/skills/engineering/code-review/SKILL.md", MATT)
        skill = self.find("claude")["skills"]["mattpocockReview"]["skill"]
        self.assertEqual(skill["name"], "mattpocock-skills:code-review")
        self.assertIn("1.10.0", skill["path"])

    def test_other_skills_with_the_same_name_are_not_used(self):
        self.write(".agents/skills/review/SKILL.md", GSTACK.format("review"))
        self.write_home(".agents/skills/code-review/SKILL.md", "---\nname: code-review\n---\nMy own review.\n")
        self.write_home(".agents/skills/gstack-review/SKILL.md", GSTACK.format("gstack-review"))
        found = self.find("codex")["skills"]
        self.assertEqual((found["gstackReview"]["state"], found["mattpocockReview"]["state"]), ("missing", "missing"))
        reasons = " ".join(item["why"] for item in found["gstackReview"]["rejected"] + found["mattpocockReview"]["rejected"])
        for words in ("repository being reviewed", "Found another skill with this name", "origin is unknown"):
            self.assertIn(words, reasons)
        # The user can confirm files of unknown origin once in the settings.
        self.write_home(".ship-request.json", '{"reviews": {"gstackReview": {"skill": "gstack-review"}}}')
        self.assertEqual(self.find("codex")["skills"]["gstackReview"]["state"], "ready")

    def test_only_what_is_used_is_checked(self):
        self.program("claude", "#!/bin/sh\n[ \"$1\" = auth ] && exit 1\necho 2.0\n")
        self.program("codex", "#!/bin/sh\n[ \"$1\" = login ] && exit 1\necho 1.0\n")
        answer = self.find("claude")
        self.assertEqual(answer["tools"]["codex"]["state"], "installed, not logged in")
        self.assertEqual(answer["tools"]["codex"]["fix"], "codex login")
        self.assertFalse(answer["anyCodeReview"])
        off = ["--set", "reviews.adversarial.enabled=never", "--set", "reviews.claudeCodeReview.enabled=false"]
        self.assertEqual(set(self.prw("dependencies", "--harness", "claude", "--no-github", "--", *off)["tools"]), {"git"})

    def test_lightweight_modes_skip_unused_reviewers(self):
        self.write_home(".ship-request.json", '{"reviews":{"security":{"enabled":true},"adversarial":{"enabled":"always"}}}')
        for result in (self.find("codex", "--skill", "document-pr"), self.find("claude", "--", "--quick")):
            self.assertEqual(set(result["tools"]), {"git"})
            self.assertEqual((result["missing"], result["skills"]), ({}, {}))
        security = self.find("claude", "--", "--quick", "--security")
        self.assertEqual(set(security["tools"]), {"git", "claude"})
        self.assertIn("security: gstack", security["missing"])

    def test_review_services_are_off_unless_asked_for(self):
        self.program("coderabbit", '#!/bin/sh\n[ "$1" = auth ] && echo \'{"type": "status", "authenticated": true}\'\nexit 0\n')
        self.program("greptile", '#!/bin/sh\n[ "$1" = whoami ] && echo "error: not signed in." >&2 && exit 1\necho 4.1.0\n')
        answer = self.find("claude")
        self.assertEqual((answer["reviewers"]["coderabbit"], answer["reviewers"]["greptile"]), ("turned off", "turned off"))
        self.assertFalse({"coderabbit", "greptile"} & set(answer["tools"]))
        self.write_home(".ship-request.json", '{"reviews": {"coderabbit": {"enabled": true}}}')
        answer = self.find("claude", "--", "--greptile")
        self.assertEqual(answer["reviewers"]["coderabbit"], "ready")
        self.assertEqual((answer["tools"]["greptile"]["state"], answer["tools"]["greptile"]["fix"]), ("installed, not logged in", "greptile login"))
        self.assertIn("greptile", answer["missing"])
        self.assertEqual(self.find("claude", "--", "--no-coderabbit")["reviewers"]["coderabbit"], "turned off")
        # A saved setting does not count in quick mode, and merge-pr never uses them.
        self.assertEqual(self.find("claude", "--", "--quick")["reviewers"]["coderabbit"], "turned off")
        self.assertEqual(self.find("claude", "--", "--quick", "--coderabbit")["reviewers"]["coderabbit"], "ready")
        self.assertEqual(self.find("claude", "--skill", "merge-pr")["reviewers"]["coderabbit"], "turned off")
        # They count as a code review, also without any other reviewer.
        none = [part for name in ("gstackReview", "standards", "spec", "claudeCodeReview") for part in ("--set", f"reviews.{name}.enabled=false")]
        none += ["--set", 'reviews.adversarial.enabled="never"']
        self.assertFalse(self.find("claude", "--", *none, "--no-coderabbit")["anyCodeReview"])
        self.assertTrue(self.find("claude", "--", *none, "--coderabbit")["anyCodeReview"])
        self.program("coderabbit", "#!/bin/sh\nexit 0\n")
        self.assertEqual(self.find("claude")["tools"]["coderabbit"]["state"], "installed, login not confirmed")
        self.program("coderabbit", '#!/bin/sh\necho \'{"type": "status", "authenticated": false}\'\n')
        self.program("greptile", '#!/bin/sh\n[ "$1" = whoami ] && echo "error: fetch failed" >&2 && exit 1\necho 4.1.0\n')
        self.write_home(".ship-request.json", '{"reviews": {"coderabbit": {"enabled": true}, "greptile": {"enabled": true}}}')
        tools = self.find("claude")["tools"]
        self.assertEqual((tools["coderabbit"]["state"], tools["coderabbit"]["fix"]), ("installed, not logged in", "coderabbit auth login"))
        self.assertEqual(tools["greptile"]["state"], "installed, login not confirmed")
        for output, code, state in (('{"type": "status", "authenticated": "false"}', 0, "installed, login not confirmed"),
                                    ('{"type": "status", "authenticated": true}', 1, "installed, login not confirmed")):
            self.program("coderabbit", f"#!/bin/sh\n[ $1 = auth ] || exit 0\necho '{output}'\nexit {code}\n")
            self.assertEqual(self.find("claude")["tools"]["coderabbit"]["state"], state)
        for version, login, state in (("4.0.0", "{}", "installed, but older than 4.1"), ("4.1.0", "", "installed, login not confirmed"),
                                      *(("4.1.0", answer, "installed, login not confirmed") for answer in ("null", "Bad Gateway", '{"authenticated": false}'))):
            self.program("greptile", f"#!/bin/sh\n[ $1 = whoami ] && echo '{login}' && exit 0\necho {version}\n")
            self.assertEqual(self.find("claude")["tools"]["greptile"]["state"], state)
        self.program("greptile", "#!/bin/sh\n[ $1 = whoami ] && echo '{\"organizations\": []}' && exit 0\necho 4.10.0\n")
        self.assertEqual(self.find("claude")["reviewers"]["greptile"], "ready")
        for skill in ("merge-pr", "document-pr"):
            self.assertFalse({"coderabbit", "greptile"} & set(self.find("claude", "--skill", skill)["tools"]), skill)

    def test_doctor_starts_no_program_of_a_repository_that_git_refuses(self):
        self.write("tools/coderabbit", "#!/bin/sh\necho 1.0\n")
        os.chmod(os.path.join(self.root, "tools/coderabbit"), 0o755)
        self.write(".git/config", "[")
        self.write("docs/a.md", "")
        code = "import sys; sys.path.insert(0, sys.argv[1]); from prw_lib import doctor; print(doctor.tool('coderabbit')['state'])"
        result = subprocess.run([sys.executable, "-B", "-c", code, SCRIPTS], cwd=os.path.join(self.root, "docs"), capture_output=True, text=True,
                                env={**self.env, "PATH": os.path.join(self.root, "tools")})
        self.assertEqual(result.stdout.strip(), "not installed", result.stderr)

    def test_doctor_changes_nothing(self):
        self.publish_main({"a.txt": "1"})
        self.program("codex", "#!/bin/sh\n[ \"$1\" = login ] && exit 1\necho 1.0\n")
        self.program("claude", '#!/bin/sh\n[ "$1" = auth ] && echo \'{"loggedIn": true, "authMethod": "claude.ai", "email": "me@example.com"}\'\nexit 0\n')
        self.fake_gh([["--version", "gh 2\n"], ["auth status", "ok"], ["repo view", {"nameWithOwner": "o/r", "viewerPermission": "READ", "visibility": "PRIVATE"}]])
        before = self.state()
        text = self.run_prw("doctor", "--harness", "claude").stdout
        self.assertEqual(self.state(), before)
        self.assertRegex(text, r"codex +installed, not logged in.*\n +Fix: codex login")
        self.assertIn("no permission to push", text)
        self.assertIn("login: claude.ai", text)
        self.assertNotIn("me@example.com", text)


class Install(RepositoryTest):
    def copy(self, *more):
        return ("install", "copy", "--name", "prep-pr", "--folder", os.path.join(self.home, ".claude/skills"), *more)

    def test_copy_works_alone_and_twice(self):
        self.assertTrue(self.prw(*self.copy())["skills"][0]["changed"])
        self.assertFalse(self.prw(*self.copy())["skills"][0]["changed"])
        import subprocess, sys
        program = os.path.join(self.home, ".claude/skills/prep-pr/scripts/prw.py")
        result = subprocess.run([sys.executable, program, "usage", "--skill", "prep-pr"], env=self.env, cwd=self.home, capture_output=True, text=True)
        with open(os.path.join(ROOT, "skills/prep-pr/usage.txt"), encoding="utf-8") as file:
            self.assertEqual(result.stdout, file.read())
        version_result = subprocess.run([sys.executable, program, "skill-version", "--skill", "prep-pr"], env=self.env, cwd=self.home, capture_output=True, text=True)
        with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as file:
            self.assertEqual(version_result.stdout, f"prep-pr {file.read().strip()}\n")
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(program), "prw_lib/__pycache__")))
        states = {row["target"]: row["state"] for row in self.prw("install", "status")["ownSkills"]}
        self.assertEqual(states[os.path.join(self.home, ".claude/skills/prep-pr")], "installed")
        self.assertEqual(states[os.path.join(self.home, ".claude/skills/merge-pr")], "not installed")

    def test_nothing_else_is_overwritten(self):
        self.write_home(".claude/skills/prep-pr/SKILL.md", "---\nname: prep-pr\n---\nSomebody else's.\n")
        for more in ((), ("--replace",)):
            self.assertIn("something else", self.prw_error(*self.copy(*more)))
        with open(os.path.join(self.home, ".claude/skills/prep-pr/SKILL.md"), encoding="utf-8") as file:
            self.assertIn("Somebody else's", file.read())

    def test_another_version_only_after_agreement(self):
        self.prw(*self.copy())
        path = os.path.join(self.home, ".claude/skills/prep-pr/SKILL.md")
        with open(path, "a", encoding="utf-8") as file:
            file.write("\nmy change\n")
        self.assertIn("another version", self.prw_error(*self.copy()))
        self.assertTrue(self.prw(*self.copy("--replace"))["skills"][0]["changed"])
        self.assertEqual(sorted(os.listdir(os.path.join(self.home, ".claude/skills"))), ["prep-pr"])

    def test_missing_skills_name_a_guide_instead_of_commands(self):
        with open(os.path.join(ROOT, "docs/review-skills.md"), encoding="utf-8") as file:
            headings = [line[3:].strip().lower().replace("'", "").replace(" ", "-") for line in file if line.startswith("## ")]
        missing = {item["needs"]: item for item in self.prw("install", "status")["missingSkills"]["codex"]}
        self.assertEqual(sorted(missing), ["gstackReview", "mattpocockReview"])
        for item in missing.values():
            self.assertNotIn("commands", item)
            page, anchor = item["guide"].split("#")
            self.assertTrue(page.endswith("/docs/review-skills.md"), page)
            self.assertIn(anchor, headings)
        self.assertIsNone(missing["gstackReview"]["existing"])

    def test_an_existing_gstack_is_named(self):
        checkout = os.path.join(self.home, "gstack")
        self.git("init", "-q", checkout)
        self.git("remote", "add", "origin", "https://github.com/garrytan/gstack.git", cwd=checkout)
        missing = {item["needs"]: item for item in self.prw("install", "status")["missingSkills"]["codex"]}
        self.assertEqual(missing["gstackReview"]["existing"], checkout)


class Prefixes(RepositoryTest):
    """Copies whose names have a prefix, and how the skills find each other under any name."""

    def setUp(self):
        super().setUp()
        self.folder = os.path.join(self.home, ".claude/skills")

    def copy(self, *more):
        return self.prw("install", "copy", "--folder", self.folder, *more)

    def installed(self, name, *arguments):
        """Run the program of an installed copy, as this skill does."""
        program = os.path.join(self.folder, name, "scripts/prw.py")
        return subprocess.run([sys.executable, program, *arguments], env=self.env, cwd=self.root, capture_output=True, text=True)

    def names(self, name, *arguments):
        skill = next(skill for skill in ("prep-pr", "document-pr", "merge-pr") if name.endswith(skill))
        return json.loads(self.installed(name, "args", "--skill", skill, *arguments).stdout)["names"]

    def text(self, *path):
        with open(os.path.join(self.folder, *path), encoding="utf-8") as file:
            return file.read()

    def test_a_copy_uses_its_name_wherever_the_user_sees_it(self):
        self.assertEqual([item["name"] for item in self.copy("--prefix", "erik-")["skills"]], ["erik-prep-pr", "erik-document-pr", "erik-merge-pr"])
        skill, usage = self.text("erik-merge-pr", "SKILL.md"), self.text("erik-merge-pr", "usage.txt")
        self.assertTrue(skill.startswith("---\nname: erik-merge-pr\n"))
        self.assertIn("calls erik-merge-pr", skill)
        self.assertIn("\n# erik-merge-pr\n", skill)
        self.assertIn("prw args --skill merge-pr", skill)  # commands keep the names that the program knows
        self.assertIn("  /erik-merge-pr 123\n", usage)
        self.assertNotRegex(usage, r"[/$]merge-pr")
        self.assertEqual(self.installed("erik-merge-pr", "usage", "--skill", "merge-pr").stdout, usage)
        self.assertIn("print `erik-merge-pr <version>`", skill)
        self.assertRegex(self.installed("erik-merge-pr", "skill-version", "--skill", "merge-pr").stdout, r"^erik-merge-pr \d")
        self.assertIn("erik-merge-pr has no flag --quik", self.installed("erik-merge-pr", "args", "--skill", "merge-pr", "--", "--quik").stdout)
        self.assertIn("erik-merge-pr will ask", self.installed("erik-prep-pr", "config").stdout)
        doctor = self.installed("erik-prep-pr", "doctor", "--harness", "claude", "--loaded", "erik-merge-pr,x:erik-prep-pr").stdout
        self.assertRegex(doctor, r"\n  merge-pr +ready +called erik-merge-pr")
        self.assertRegex(doctor, r"\n  prep-pr +installed, not loaded +called erik-prep-pr")

    def test_texts_with_a_fixed_name_do_not_name_the_other_skills(self):
        # The others can have another prefix, or get one later, and nothing would correct these texts.
        self.copy("--prefix", "erik")
        for skill in ("prep-pr", "document-pr", "merge-pr"):
            others = "|".join({"prep-pr", "document-pr", "merge-pr"} - {skill})
            self.assertNotRegex(self.text("erik-" + skill, "SKILL.md").split("Otherwise, `prw`")[0], others)
            self.assertNotRegex(self.text("erik-" + skill, "usage.txt").replace("<name>-prep-pr", ""), others)

    def test_ship_request_is_suggested_if_a_prefix_is_wanted_but_not_named(self):
        self.assertEqual(self.prw("args", "--skill", "prep-pr", "--", "--install", "--prefix")["options"], {"prefix": "ship-request"})
        self.assertEqual(self.prw("args", "--skill", "prep-pr", "--", "--install", "--prefix", "erik")["options"], {"prefix": "erik"})
        self.assertEqual(self.prw("args", "--skill", "prep-pr", "--", "--install")["options"], {})
        self.assertEqual(self.prw("install", "status")["proposedPrefix"], "ship-request")
        self.assertEqual(self.copy("--name", "prep-pr", "--prefix")["skills"][0]["name"], "ship-request-prep-pr")

    def test_a_half_finished_change_of_names_is_completed(self):
        self.copy("--name", "prep-pr", "--prefix", "erik")
        shutil.copytree(os.path.join(ROOT, "skills/merge-pr"), os.path.join(self.folder, "merge-pr"))
        self.assertEqual(self.prw("args", "--skill", "prep-pr", "--", "--install", "--prefix")["options"], {"prefix": "erik"})
        self.copy("--prefix", "--replace")
        self.assertEqual(sorted(os.listdir(self.folder)), ["erik-document-pr", "erik-merge-pr", "erik-prep-pr"])

    def test_a_prefix_that_is_already_used_is_suggested_first(self):
        self.copy("--prefix", "erik")
        self.assertEqual([item["changed"] for item in self.copy("--prefix")["skills"]], [False, False, False])
        answer = json.loads(self.installed("erik-prep-pr", "args", "--skill", "prep-pr", "--", "--install", "--prefix").stdout)
        self.assertEqual(answer["options"], {"prefix": "erik"})
        self.assertEqual(json.loads(self.installed("erik-prep-pr", "install", "status").stdout)["proposedPrefix"], "erik")

    def test_wrong_prefixes(self):
        self.assertIn("--install", self.prw_error("args", "--skill", "prep-pr", "--", "--prefix", "erik"))
        for prefix in ("Erik", "a--b", "../a", "a b", "-", "x" * 53):
            self.assertIn("cannot be a prefix", self.prw_error("args", "--skill", "prep-pr", "--", "--install", f"--prefix={prefix}"), prefix)
            self.assertIn("cannot be a prefix", self.prw_error("install", "copy", "--folder", self.folder, f"--prefix={prefix}"), prefix)
        # An empty variable in a command must not mean "all skills" or "no prefix".
        self.assertIn("Unknown skill", self.prw_error("install", "copy", "--folder", self.folder, "--name", ""))
        self.assertIn("--no-prefix", self.prw_error("install", "copy", "--folder", self.folder, "--prefix", ""))
        self.assertFalse(os.path.exists(self.folder))

    def test_skills_with_different_prefixes_find_each_other(self):
        self.copy("--name", "prep-pr", "--prefix", "erik")
        self.copy("--name", "merge-pr", "--prefix", "my-team")
        for name in ("erik-prep-pr", "my-team-merge-pr"):
            self.assertEqual(self.names(name), {"prep-pr": "erik-prep-pr", "document-pr": None, "merge-pr": "my-team-merge-pr"})

    def test_skills_in_other_folders_of_the_harness_are_found(self):
        self.copy("--name", "prep-pr", "--prefix", "erik")
        for folder in (".claude/plugins/cache/ungerik/ship-request/0.8.0/skills", ".claude/plugins/cache/ungerik/ship-request/0.10.0/skills"):
            self.prw("install", "copy", "--folder", os.path.join(self.home, folder), "--name", "merge-pr", "--no-prefix")
        self.prw("install", "copy", "--folder", os.path.join(self.root, ".claude/skills"), "--prefix", "repo")
        self.assertEqual(self.names("erik-prep-pr", "--harness", "claude"),
                         {"prep-pr": "erik-prep-pr", "document-pr": "repo-document-pr", "merge-pr": "ship-request:merge-pr"})
        self.assertIsNone(self.names("erik-prep-pr", "--harness", "codex")["merge-pr"])
        self.assertIn("ship-request:merge-pr will ask", self.installed("erik-prep-pr", "config", "--harness", "claude").stdout)

    def test_in_a_plugin_the_names_contain_the_plugin(self):
        folder = os.path.join(self.home, ".claude/plugins/cache/ungerik/ship-request/0.9.0/skills")
        self.prw("install", "copy", "--folder", folder)
        self.folder = folder
        self.assertEqual(self.names("prep-pr"), {name: "ship-request:" + name for name in ("prep-pr", "document-pr", "merge-pr")})
        for loaded, state in (("ship-request:merge-pr", "ready"), ("merge-pr", "ready"), ("other:merge-pr", "installed, not loaded")):
            self.assertRegex(self.installed("prep-pr", "doctor", "--harness", "claude", "--loaded", loaded).stdout, rf"\n  merge-pr +{state} ")

    def test_a_backup_is_not_named_as_an_installed_skill(self):
        self.copy("--name", "prep-pr")
        shutil.copytree(os.path.join(ROOT, "skills/merge-pr"), os.path.join(self.folder, "merge-pr.backup"))
        self.assertIsNone(self.names("prep-pr", "--harness", "claude")["merge-pr"])

    def test_names_stay_when_updating(self):
        self.copy("--prefix", "erik")
        path = os.path.join(self.folder, "erik-prep-pr/SKILL.md")
        with open(path, "a", encoding="utf-8") as file:
            file.write("\nmy change\n")
        states = {row["name"]: row["state"] for row in self.prw("install", "status")["ownSkills"] if row["target"].startswith(self.folder)}
        self.assertEqual(states, {"erik-prep-pr": "another version", "erik-document-pr": "installed", "erik-merge-pr": "installed"})
        self.assertIn("erik-prep-pr contains another version", self.prw_error("install", "copy", "--folder", self.folder))
        self.assertEqual([item["changed"] for item in self.copy("--replace")["skills"]], [True, False, False])
        self.assertEqual(sorted(os.listdir(self.folder)), ["erik-document-pr", "erik-merge-pr", "erik-prep-pr"])
        self.assertNotIn("my change", self.text("erik-prep-pr", "SKILL.md"))

    def test_an_installed_copy_can_rename_itself(self):
        self.copy()
        arguments = ("install", "copy", "--folder", self.folder, "--prefix", "erik")
        self.assertEqual(json.loads(self.installed("prep-pr", *arguments).stdout)["removed"],
                         [os.path.join(self.folder, name) for name in ("prep-pr", "document-pr", "merge-pr")])
        self.assertEqual(sorted(os.listdir(self.folder)), ["document-pr", "merge-pr", "prep-pr"])
        answer = json.loads(self.installed("prep-pr", *arguments, "--replace").stdout)
        self.assertEqual(answer["skills"][0]["removed"], [os.path.join(self.folder, "prep-pr")])
        self.assertEqual(sorted(os.listdir(self.folder)), ["erik-document-pr", "erik-merge-pr", "erik-prep-pr"])
        # Back again: the result is the original, byte for byte.
        self.installed("erik-merge-pr", "install", "copy", "--folder", self.folder, "--no-prefix", "--replace")
        self.assertEqual(sorted(os.listdir(self.folder)), ["document-pr", "merge-pr", "prep-pr"])
        states = {row["state"] for row in self.prw("install", "status")["ownSkills"] if row["target"].startswith(self.folder)}
        self.assertEqual(states, {"installed"})

    def test_only_the_link_to_an_old_name_is_removed(self):
        original = os.path.join(self.home, "clone/prep-pr")
        self.prw("install", "copy", "--folder", os.path.dirname(original), "--name", "prep-pr")
        os.makedirs(self.folder)
        os.symlink(original, os.path.join(self.folder, "prep-pr"))
        self.copy("--name", "prep-pr", "--prefix", "erik", "--replace")
        self.assertEqual(os.listdir(self.folder), ["erik-prep-pr"])
        self.assertTrue(os.path.isfile(os.path.join(original, "SKILL.md")))

    def test_everything_that_would_go_is_named_before(self):
        self.copy("--name", "prep-pr", "--prefix", "erik")
        with open(os.path.join(self.folder, "erik-prep-pr/scripts/prw_lib/data/VERSION"), "w", encoding="utf-8") as file:
            file.write("99.0.0\n")
        self.copy("--name", "merge-pr", "--prefix", "erik")
        shutil.copytree(os.path.join(ROOT, "skills/prep-pr"), os.path.join(self.folder, "prep-pr"))
        message = self.prw_error("install", "copy", "--folder", self.folder)
        with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as file:
            version = file.read().strip()
        self.assertIn(f"erik-prep-pr contains another version of prep-pr (99.0.0) and would be overwritten with {version}", message)
        self.assertIn(f"/prep-pr ({version}) would be removed", message)
        self.assertEqual(sorted(os.listdir(self.folder)), ["erik-merge-pr", "erik-prep-pr", "prep-pr"])

    def test_a_folder_with_another_name_is_not_a_copy_to_remove(self):
        self.copy()
        for name in ("prep-pr.backup", "saved"):
            shutil.copytree(os.path.join(self.folder, "prep-pr"), os.path.join(self.folder, name))
        shutil.rmtree(os.path.join(self.folder, "prep-pr"))
        os.symlink("saved", os.path.join(self.folder, "prep-pr"))
        self.installed("prep-pr", "install", "copy", "--folder", self.folder, "--name", "prep-pr", "--replace")
        self.assertTrue(os.path.isfile(os.path.join(self.folder, "prep-pr/SKILL.md")))
        self.copy("--prefix", "erik", "--replace")
        self.assertEqual(sorted(os.listdir(self.folder)), ["erik-document-pr", "erik-merge-pr", "erik-prep-pr", "prep-pr.backup", "saved"])

    def test_a_folder_in_capitals_is_replaced_and_not_removed(self):
        self.copy("--name", "prep-pr")
        os.rename(os.path.join(self.folder, "prep-pr"), os.path.join(self.folder, "PREP-PR"))
        self.copy("--name", "prep-pr", "--replace")
        self.assertTrue(os.path.isfile(os.path.join(self.folder, "prep-pr/SKILL.md")))

    def test_a_copy_stays_while_a_link_of_another_harness_leads_to_it(self):
        shared = os.path.join(self.home, ".agents/skills")
        self.prw("install", "copy", "--folder", shared)
        os.makedirs(self.folder)
        os.symlink(os.path.join(shared, "prep-pr"), os.path.join(self.folder, "prep-pr"))
        rename = ("install", "copy", "--folder", shared, "--name", "prep-pr", "--prefix", "erik", "--replace")
        self.assertIn(os.path.join(self.folder, "prep-pr"), self.prw_error(*rename))
        self.assertTrue(os.path.isfile(os.path.join(self.folder, "prep-pr/SKILL.md")))
        self.copy("--name", "prep-pr", "--prefix", "erik", "--replace")  # as the message says
        self.prw(*rename)
        self.assertEqual(os.listdir(self.folder), ["erik-prep-pr"])
        self.assertIn("erik-prep-pr", os.listdir(shared))

    def test_links_in_the_repository_of_the_folder_count_from_anywhere(self):
        project = os.path.join(self.temporary, "project")
        self.prw("install", "copy", "--folder", os.path.join(project, ".agents/skills"))
        os.makedirs(os.path.join(project, ".claude/skills"))
        os.symlink("../../.agents/skills/merge-pr", os.path.join(project, ".claude/skills/merge-pr"))
        message = self.prw_error("install", "copy", "--folder", os.path.join(project, ".agents/skills"), "--prefix", "erik", "--replace")
        self.assertIn(".claude/skills/merge-pr", message)
        self.assertTrue(os.path.isfile(os.path.join(project, ".claude/skills/merge-pr/SKILL.md")))
        self.assertEqual(sorted(os.listdir(os.path.join(project, ".agents/skills"))), ["document-pr", "merge-pr", "prep-pr"])

    def test_a_link_into_the_folder_to_remove_counts(self):
        self.copy("--name", "prep-pr")
        nested = os.path.join(self.folder, "prep-pr/erik-prep-pr")
        self.prw("install", "copy", "--folder", os.path.dirname(nested), "--name", "prep-pr", "--prefix", "erik")
        os.symlink("prep-pr/erik-prep-pr", os.path.join(self.folder, "erik-prep-pr"))
        answer = json.loads(self.installed("prep-pr/erik-prep-pr", "install", "copy", "--folder", self.folder, "--name", "prep-pr", "--prefix", "erik", "--replace").stdout)
        self.assertIn("a link leads to it", answer["error"])
        self.assertTrue(os.path.isfile(os.path.join(self.folder, "erik-prep-pr/SKILL.md")))

    def test_a_link_to_another_copy_says_where_to_update(self):
        shared = os.path.join(self.home, ".agents/skills")
        self.prw("install", "copy", "--folder", shared, "--name", "prep-pr")
        os.makedirs(self.folder)
        os.symlink("../../.agents/skills/prep-pr", os.path.join(self.folder, "prep-pr"))
        self.assertIn(f"Install into {shared} instead", self.prw_error("install", "copy", "--folder", self.folder, "--name", "prep-pr", "--replace"))
        states = {row["target"]: row["state"] for row in self.prw("install", "status")["ownSkills"]}
        self.assertEqual(states[os.path.join(self.folder, "prep-pr")], "linked to another copy")

    def test_only_one_installation_at_a_time(self):
        self.copy("--name", "prep-pr")
        self.assertEqual(os.listdir(self.folder), ["prep-pr"])  # no lock is left
        lock = os.path.join(self.folder, ".ship-request-install")
        os.mkdir(lock)
        self.assertIn(lock, self.prw_error("install", "copy", "--folder", self.folder, "--prefix", "erik", "--replace"))
        self.assertEqual(sorted(os.listdir(self.folder)), [".ship-request-install", "prep-pr"])

    def test_a_link_stays_while_another_link_leads_through_it(self):
        clone, shared = os.path.join(self.home, "clone"), os.path.join(self.home, ".agents/skills")
        self.prw("install", "copy", "--folder", clone, "--name", "prep-pr")
        os.makedirs(self.folder)
        os.makedirs(shared)
        os.symlink(os.path.join(clone, "prep-pr"), os.path.join(shared, "prep-pr"))
        os.symlink("../../.agents/skills/prep-pr", os.path.join(self.folder, "prep-pr"))
        rename = ("install", "copy", "--folder", shared, "--name", "prep-pr", "--prefix", "erik", "--replace")
        self.assertIn(os.path.join(self.folder, "prep-pr"), self.prw_error(*rename))
        self.assertTrue(os.path.isfile(os.path.join(self.folder, "prep-pr/SKILL.md")))
        self.copy("--name", "prep-pr", "--prefix", "erik", "--replace")  # as the message says
        self.prw(*rename)
        self.assertEqual(os.listdir(shared), ["erik-prep-pr"])

    def test_status_names_a_missing_skill_as_copy_would(self):
        self.copy("--name", "prep-pr", "--prefix", "erik")
        names = {row["skill"]: row["name"] for row in self.prw("install", "status")["ownSkills"] if row["target"].startswith(self.folder)}
        self.assertEqual(names, {item["skill"]: item["name"] for item in self.copy()["skills"]})
        self.assertEqual(names["merge-pr"], "erik-merge-pr")

    def test_a_skill_on_another_drive_is_in_no_plugin(self):
        with mock.patch("os.path.relpath", side_effect=ValueError("path is on mount 'D:', start on mount 'C:'")):
            self.assertIsNone(naming._plugin("D:/repository/.claude/skills/prep-pr"))

    def test_the_old_copy_stays_if_the_new_one_has_disappeared(self):
        self.copy("--name", "prep-pr")
        old = os.path.join(self.folder, "prep-pr")
        with self.assertRaises(Exception) as caught:
            install._remove({"target": os.path.join(self.folder, "erik-prep-pr"), "others": [old]})
        self.assertIn("was kept", str(caught.exception))
        self.assertTrue(os.path.isfile(os.path.join(old, "SKILL.md")))

    def test_a_copy_renamed_by_hand_is_completed(self):
        self.copy("--name", "prep-pr")
        target = os.path.join(self.folder, "erik-prep-pr")
        os.rename(os.path.join(self.folder, "prep-pr"), target)
        text = self.text("erik-prep-pr", "SKILL.md")
        with open(os.path.join(target, "SKILL.md"), "w", encoding="utf-8") as file:
            file.write(text.replace("name: prep-pr", "name: erik-prep-pr", 1))
        self.assertTrue(self.copy("--name", "prep-pr", "--replace")["skills"][0]["changed"])
        self.assertIn("/erik-prep-pr --quick", self.text("erik-prep-pr", "usage.txt"))

    def test_nothing_changes_if_one_of_three_names_is_taken(self):
        self.write_home(".claude/skills/erik-merge-pr/SKILL.md", "---\nname: erik-merge-pr\n---\nSomebody else's.\n")
        self.assertIn("something else", self.prw_error("install", "copy", "--folder", self.folder, "--prefix", "erik", "--replace"))
        self.assertEqual(os.listdir(self.folder), ["erik-merge-pr"])
        self.assertIn("Somebody else's", self.text("erik-merge-pr", "SKILL.md"))

    def test_two_prefixes_in_one_folder_need_a_choice(self):
        self.copy("--name", "prep-pr", "--prefix", "a")
        self.copy("--name", "merge-pr", "--prefix", "b")
        self.assertIn("a, b", self.prw_error("install", "copy", "--folder", self.folder, "--name", "document-pr"))
        self.assertIn("--name document-pr --prefix", self.prw_error("install", "copy", "--folder", self.folder))
        self.assertEqual(self.prw("install", "status")["ownSkills"][0]["state"], "not installed")


if __name__ == "__main__":
    unittest.main()

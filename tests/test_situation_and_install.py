import json
import os
import subprocess
import sys
import time
import unittest

from helpers import ROOT, SCRIPTS, RepositoryTest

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

    def test_update_notice(self):
        with open(os.path.join(ROOT, "VERSION"), encoding="ascii") as file:
            installed = file.read().strip()
        latest = str(int(installed.split(".")[0]) + 1) + ".0.0"
        notice = f"ship-request {latest} is available. You have {installed}. How to update: https://github.com/ungerik/skills#install"
        query = ["api", "--hostname", "github.com", "repos/ungerik/skills/releases/latest", "--jq", ".tag_name"]
        self.fake_gh([["--version", "gh 2"], ["auth status", "ok"], [" ".join(query), latest]])
        for skill in ("prep-pr", "document-pr", "merge-pr"):
            args = ("--harness", "claude", "--skill", skill)
            self.assertEqual(self.prw("dependencies", *args)["updateNotice"], notice)
            self.assertEqual(self.run_prw("doctor", *args).stdout.splitlines().count(notice), 1)
        self.assertIsNone(self.prw("dependencies", "--harness", "claude", "--no-github")["updateNotice"])
        self.assertEqual(self.gh_calls().count(query), 6)

    def test_no_update_notice(self):
        with open(os.path.join(ROOT, "VERSION"), encoding="ascii") as file:
            installed = file.read().strip()
        for answer in (installed, "0.0.0", "bad response", "9.0.0-rc.1", {"code": 1, "out": "99.0.0"}):
            with self.subTest(answer=answer):
                self.fake_gh([["--version", "gh 2"], ["auth status", "ok"], ["api", answer]])
                result = self.prw("dependencies", "--harness", "claude")
                self.assertIsNone(result["updateNotice"])
                self.assertEqual(result["stop"], [])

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

    def test_standalone_skill_compares_version_numbers(self):
        self.prw(*self.copy())
        self.write_home(".claude/skills/prep-pr/scripts/prw_lib/data/VERSION", "0.9.0\n")
        self.fake_gh([["--version", "gh 2"], ["auth status", "ok"], ["api", "0.10.0"]])
        program = os.path.join(self.home, ".claude/skills/prep-pr/scripts/prw.py")
        result = subprocess.run([sys.executable, program, "dependencies", "--harness", "claude"],
                                env=self.env, cwd=self.root, capture_output=True, text=True, check=True)
        self.assertIn("0.10.0 is available. You have 0.9.0.", json.loads(result.stdout)["updateNotice"])

    def test_copy_works_alone_and_twice(self):
        self.assertTrue(self.prw(*self.copy())["changed"])
        self.assertFalse(self.prw(*self.copy())["changed"])
        import subprocess, sys
        program = os.path.join(self.home, ".claude/skills/prep-pr/scripts/prw.py")
        result = subprocess.run([sys.executable, program, "usage", "--skill", "prep-pr"], env=self.env, cwd=self.home, capture_output=True, text=True)
        with open(os.path.join(ROOT, "skills/prep-pr/usage.txt"), encoding="utf-8") as file:
            self.assertEqual(result.stdout, file.read())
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
        self.assertTrue(self.prw(*self.copy("--replace"))["changed"])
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


if __name__ == "__main__":
    unittest.main()

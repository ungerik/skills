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

    def test_grok_finds_its_own_plugins_and_those_of_other_agents(self):
        """The layout that `grok plugin install mattpocock/skills --trust` of Grok 2.0.25 leaves."""
        self.write_home(".claude/plugins/cache/official/mattpocock-skills/1.10.0/skills/engineering/code-review/SKILL.md", MATT)
        self.assertEqual(self.find("grok")["skills"]["mattpocockReview"]["skill"]["name"], "mattpocock-skills:code-review")
        shutil.rmtree(os.path.join(self.home, ".claude"))
        folder = ".grok/installed-plugins/skills-bce86e95"
        self.write_home(folder + "/skills/engineering/code-review/SKILL.md", MATT)
        self.write_home(folder + "/.claude-plugin/plugin.json", '{"name": "mattpocock-skills"}')
        self.assertEqual(self.find("grok")["skills"]["mattpocockReview"]["state"], "missing")  # its origin is unknown
        self.git("init", "-q", os.path.join(self.home, folder))
        self.git("remote", "add", "origin", "https://github.com/mattpocock/skills", cwd=os.path.join(self.home, folder))
        skill = self.find("grok", "--loaded", "code-review")["skills"]["mattpocockReview"]
        self.assertEqual((skill["state"], skill["skill"]["name"]), ("ready", "mattpocock-skills:code-review"))
        os.makedirs(os.path.join(self.home, ".grok/plugins"))
        os.rename(os.path.join(self.home, folder), os.path.join(self.home, ".grok/plugins/matt"))
        self.assertEqual(self.find("grok")["skills"]["mattpocockReview"]["skill"]["name"], "mattpocock-skills:code-review")
        # Where `setup --host cursor` of gstack puts its skills.
        gstack = self.checkout("gstack", "https://github.com/garrytan/gstack.git", ".cursor/skills/gstack-review", GSTACK.format("gstack-review"))
        self.link(gstack, ".cursor/skills/gstack-review")
        self.assertEqual(self.find("grok")["skills"]["gstackReview"]["skill"]["name"], "gstack-review")
        self.assertEqual(self.find("codex")["skills"]["gstackReview"]["state"], "missing")

    def test_a_grok_plugin_without_a_usable_manifest(self):
        for content in ("[]", "{", '{"name": 1}'):
            with self.subTest(content):
                self.write_home(".grok/installed-plugins/other-0123abcd/plugin.json", content)
                self.write_home(".grok/installed-plugins/other-0123abcd/skills/code-review/SKILL.md", MATT)
                self.assertEqual(self.find("grok")["skills"]["mattpocockReview"]["rejected"][0]["name"], "other:code-review")

    def test_grok_is_recognized(self):
        self.fake_gh([["--version", "gh 2"], ["auth status", "ok"]])

        def finds(env):
            return self.run_prw("doctor", env=env).stdout
        for env in ({"GROK_AGENT": "1"}, {"CURSOR_AGENT": "1"}):
            self.assertIn("Reviewers in grok", finds(env))
        # Somebody can choose an agent for Grok with the same variable.
        self.assertNotIn("Reviewers in grok", finds({"GROK_AGENT": "my-agent"}))
        self.assertIn("Reviewers in claude", finds({"GROK_AGENT": "1", "CLAUDECODE": "1"}))
        # The user can have a key for Codex. Codex itself can also be started by Grok.
        self.assertIn("Reviewers in grok", finds({"GROK_AGENT": "1", "CODEX_API_KEY": "x"}))
        self.assertIn("Reviewers in codex", finds({"GROK_AGENT": "1", "CODEX_THREAD_ID": "x"}))
        self.assertIn("Reviewers in codex", finds({"GROK_AGENT": "1", "CODEX_SANDBOX_NETWORK_DISABLED": "1"}))
        self.assertIn("Reviewers in codex", finds({"CODEX_API_KEY": "x"}))
        self.assertIn("Reviewers in grok", finds({"GROK_AGENT": "1", "CODEX_THREAD_ID": ""}))
        self.assertIn("Reviewers in grok", finds({"GROK_AGENT": "1", "ANTIGRAVITY_API_KEY": "x"}))
        self.assertIn("Reviewers in grok", finds({"GROK_AGENT": "1", "ANTIGRAVITY_CLI_ALIAS": "agy", "ANTIGRAVITY_AGENT": ""}))
        self.assertIn("Reviewers in antigravity", finds({"GROK_AGENT": "1", "ANTIGRAVITY_AGENT": "1"}))

    def test_a_loaded_skill_wins_over_a_plugin_that_is_not_loaded(self):
        self.write_home(".claude/plugins/cache/official/mattpocock-skills/1.10.0/skills/engineering/code-review/SKILL.md", MATT)
        matt = self.checkout("matt", "https://github.com/mattpocock/skills", "code-review", MATT)
        self.link(matt, ".cursor/skills/mattpocock-code-review")
        # Another skill called code-review, such as the one of Claude Code, does not mean that the plugin is loaded.
        for loaded, place in (("mattpocock-code-review", "personal"), ("code-review,mattpocock-code-review", "personal"),
                              ("mattpocock-skills:code-review", "plugin")):
            found = self.find("grok", "--loaded", loaded)["skills"]["mattpocockReview"]
            self.assertEqual((found["state"], found["skill"]["place"]), ("ready", place))
        self.assertEqual(self.find("grok")["skills"]["mattpocockReview"]["skill"]["place"], "plugin")

    def test_grok_gets_the_verified_folder_of_a_skill(self):
        """With `setup --host cursor --prefix`, gstack puts a skill named review into the folder gstack-review.

        The app lists it by its folder, the terminal program by its name, and the repository can have a skill with either name.
        So the agent reads the skill in the verified folder instead of calling it.
        """
        gstack = self.checkout("gstack", "https://github.com/garrytan/gstack.git", ".cursor/skills/gstack-review", GSTACK.format("review"))
        self.link(gstack, ".cursor/skills/gstack-review")
        self.write(".agents/skills/gstack-review/SKILL.md", GSTACK.format("review"))
        for loaded in ("review,gstack-review", "gstack-review", "review"):
            found = self.find("grok", "--loaded", loaded)["skills"]["gstackReview"]
            self.assertEqual((found["state"], os.path.realpath(gstack)), ("ready", found["skill"]["realPath"]))
            self.assertEqual(found["rejected"][0]["place"], "repository")

    def test_a_new_session_does_not_bring_plugins_of_claude_code_into_the_grok_app(self):
        self.write_home(".claude/plugins/cache/official/mattpocock-skills/1.10.0/skills/engineering/code-review/SKILL.md", MATT)
        self.assertIn("docs/review-skills.md", self.find("grok", "--loaded", "other")["skills"]["mattpocockReview"]["fix"])
        self.assertNotIn("docs/review-skills.md", self.find("claude", "--loaded", "other")["skills"]["mattpocockReview"]["fix"])

    def test_the_digits_of_a_hash_are_not_a_version(self):
        self.write_home(".claude/plugins/cache/official/mattpocock-skills/1.10.0/skills/engineering/code-review/SKILL.md", MATT)
        self.write_home(".cursor/plugins/cache/official/mattpocock-skills/99e86d95/skills/engineering/code-review/SKILL.md", MATT)
        self.assertIn("1.10.0", self.find("grok")["skills"]["mattpocockReview"]["skill"]["path"])

    def test_the_folder_name_of_a_grok_plugin_does_not_prove_its_origin(self):
        for folder in (".grok/plugins/gstack", ".grok/installed-plugins/tool-55833acd/plugins/gstack"):
            self.write_home(folder + "/skills/review/SKILL.md", GSTACK.format("review"))
        self.assertEqual(self.find("grok")["skills"]["gstackReview"]["state"], "missing")
        # Also if the folder is a link, as with dotfiles in a repository of their own.
        os.rename(os.path.join(self.home, ".grok"), os.path.join(self.home, "dotfiles"))
        os.symlink(os.path.join(self.home, "dotfiles"), os.path.join(self.home, ".grok"))
        self.assertEqual(self.find("grok")["skills"]["gstackReview"]["state"], "missing")
        os.makedirs(os.path.join(self.home, ".cursor/skills"))
        os.symlink(os.path.join(self.home, ".grok/plugins/gstack/skills/review"), os.path.join(self.home, ".cursor/skills/gstack-review"))
        self.assertEqual(self.find("grok")["skills"]["gstackReview"]["state"], "missing")

    def test_grok_has_a_session_for_results_that_count_only_in_it(self):
        code = "import sys; sys.path.insert(0, sys.argv[1]); from prw_lib import records; print(records.session())"
        env = {name: value for name, value in self.env.items() if name != "SHIP_REQUEST_SESSION"}
        answers = [subprocess.run([sys.executable, "-B", "-c", code, SCRIPTS], env={**env, **more}, capture_output=True, text=True, check=True).stdout.strip()
                   for more in ({}, {"GROK_SESSION_ID": "a"}, {"GROK_SESSION_ID": "b"})]
        self.assertEqual(answers[0], "None")
        self.assertEqual(len(set(answers)), 3)

    def test_an_old_cursor_counts_as_grok(self):
        self.assertEqual(self.prw("install", "status")["harnesses"]["grok"]["program"], "grok")
        os.remove(os.path.join(self.bin, "grok"))
        path = os.pathsep.join([self.bin, "/usr/bin", "/bin"])  # without a real grok of this computer
        found = self.prw("install", "status", env={"PATH": path})
        self.assertEqual((found["harnesses"]["grok"]["program"], found["harnesses"]["grok"]["state"]), ("cursor-agent", "installed"))
        os.remove(os.path.join(self.bin, "cursor-agent"))
        found = self.prw("install", "status", env={"PATH": path})
        self.assertEqual((found["harnesses"]["grok"]["program"], found["harnesses"]["grok"]["state"]), ("grok", "not installed"))
        self.assertNotIn("grok", found["missingSkills"])
        # Inside the app, it is there without a program.
        self.assertIn("grok", self.prw("install", "status", env={"PATH": path, "CURSOR_AGENT": "1"})["missingSkills"])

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
        for skill in naming.NAMES:
            args = ("--harness", "claude", "--skill", skill)
            self.assertEqual(self.prw("dependencies", *args)["updateNotice"], notice)
            self.assertEqual(self.run_prw("doctor", *args).stdout.splitlines().count(notice), 1)
        self.assertIsNone(self.prw("dependencies", "--harness", "claude", "--no-github")["updateNotice"])
        repeated = self.prw("dependencies", "--harness", "claude", "--skill", "merge-pr", "--skip-update-check")
        self.assertIsNone(repeated["updateNotice"])
        self.assertEqual(repeated["tools"]["gh"]["state"], "ready")
        doctor = self.run_prw("doctor", "--harness", "claude", "--skip-update-check")
        self.assertEqual(doctor.returncode, 0)
        self.assertNotIn(notice, doctor.stdout)
        other_host = self.prw("dependencies", "--harness", "claude", env={"GH_HOST": "git.example.org"})
        self.assertIsNone(other_host["updateNotice"])
        self.assertEqual(self.gh_calls().count(query), 2 * len(naming.NAMES))
        self.assertEqual(self.prw("dependencies", "--harness", "claude", env={"GH_HOST": ""})["updateNotice"], notice)

    def test_stalled_release_lookup_does_not_wait_for_graceful_shutdown(self):
        self.program("gh", """#!/bin/sh
            if [ "$1" = api ]; then
                trap '' TERM
                echo 99.0.0
                sleep 15
            fi
            exit 0
        """)
        start = time.monotonic()
        report = self.run_prw("dependencies", "--harness", "claude", env={"PYTHONWARNINGS": "always"})
        self.assertEqual(report.returncode, 0)
        self.assertEqual(report.stderr, "")
        result = json.loads(report.stdout)
        self.assertLess(time.monotonic() - start, 5)  # a polite shutdown would take 5 seconds longer than the timeout
        self.assertIsNone(result["updateNotice"])
        self.assertEqual(result["stop"], [])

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
        skill = max((skill for skill in naming.NAMES if name.endswith(skill)), key=len)
        return json.loads(self.installed(name, "args", "--skill", skill, *arguments).stdout)["names"]

    def text(self, *path):
        with open(os.path.join(self.folder, *path), encoding="utf-8") as file:
            return file.read()

    def test_a_copy_uses_its_name_wherever_the_user_sees_it(self):
        self.assertEqual([item["name"] for item in self.copy("--prefix", "erik-")["skills"]], ["erik-prep-pr", "erik-document-pr", "erik-merge-pr", "erik-prep-and-merge-pr"])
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
        for skill in naming.NAMES:
            others = rf"(?<!prep-and-)({'|'.join(set(naming.NAMES) - {skill})})"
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
        self.assertEqual(sorted(os.listdir(self.folder)), ["erik-document-pr", "erik-merge-pr", "erik-prep-and-merge-pr", "erik-prep-pr"])

    def test_a_prefix_that_is_already_used_is_suggested_first(self):
        self.copy("--prefix", "erik")
        self.assertEqual([item["changed"] for item in self.copy("--prefix")["skills"]], [False] * 4)
        answer = json.loads(self.installed("erik-prep-pr", "args", "--skill", "prep-pr", "--", "--install", "--prefix").stdout)
        self.assertEqual(answer["options"], {"prefix": "erik"})
        self.assertEqual(json.loads(self.installed("erik-prep-pr", "install", "status").stdout)["proposedPrefix"], "erik")

    def test_a_prefix_used_only_in_the_folder_of_cursor_is_suggested(self):
        self.prw("install", "copy", "--folder", os.path.join(self.home, ".cursor/skills"), "--prefix", "erik")
        self.assertEqual(self.prw("install", "status")["proposedPrefix"], "erik")

    def test_wrong_prefixes(self):
        self.assertIn("--install", self.prw_error("args", "--skill", "prep-pr", "--", "--prefix", "erik"))
        for prefix in ("Erik", "a--b", "../a", "a b", "-", "x" * 53):
            self.assertIn("cannot be a prefix", self.prw_error("args", "--skill", "prep-pr", "--", "--install", f"--prefix={prefix}"), prefix)
            self.assertIn("cannot be a prefix", self.prw_error("install", "copy", "--folder", self.folder, f"--prefix={prefix}"), prefix)
        # An empty variable in a command must not mean "all skills" or "no prefix".
        self.assertIn("Unknown skill", self.prw_error("install", "copy", "--folder", self.folder, "--name", ""))
        self.assertIn("--no-prefix", self.prw_error("install", "copy", "--folder", self.folder, "--prefix", ""))
        self.assertFalse(os.path.exists(self.folder))

    def test_a_name_that_contains_another_one_is_not_a_prefix(self):
        """prep-and-merge-pr is not merge-pr with the prefix prep-and."""
        self.copy("--name", "prep-and-merge-pr")
        self.assertEqual(self.names("prep-and-merge-pr"),
                         {"prep-pr": None, "document-pr": None, "merge-pr": None, "prep-and-merge-pr": "prep-and-merge-pr"})
        self.assertEqual([item["name"] for item in self.copy()["skills"]], list(naming.NAMES))
        self.copy("--prefix", "erik", "--replace")
        self.assertIn("\n# erik-prep-and-merge-pr\n", self.text("erik-prep-and-merge-pr", "SKILL.md"))
        self.assertIn("  /erik-prep-and-merge-pr --dry-run\n", self.text("erik-prep-and-merge-pr", "usage.txt"))
        for prefix in ("prep-and", "erik-prep-and"):
            self.assertIn("name of another", self.prw_error("install", "copy", "--folder", self.folder, "--prefix", prefix))
        self.assertIn("erik-prep-and-merge-pr will ask", self.installed("erik-prep-and-merge-pr", "config", "--skill", "prep-and-merge-pr").stdout)

    def test_a_prefix_of_an_older_version_can_be_too_long_for_a_new_skill(self):
        prefix = "x" * 50  # allowed when merge-pr and document-pr were the longest names
        self.copy("--name", "prep-pr")
        path = os.path.join(self.folder, prefix + "-prep-pr")
        os.rename(os.path.join(self.folder, "prep-pr"), path)
        text = self.text(prefix + "-prep-pr", "SKILL.md")
        with open(os.path.join(path, "SKILL.md"), "w", encoding="utf-8") as file:
            file.write(text.replace("name: prep-pr", f"name: {prefix}-prep-pr", 1))
        self.assertIn("more than 64 characters", self.prw_error("install", "copy", "--folder", self.folder, "--replace"))
        self.assertEqual(os.listdir(self.folder), [prefix + "-prep-pr"])
        self.copy("--name", "prep-pr", "--replace")  # its own name still fits

    def test_skills_with_different_prefixes_find_each_other(self):
        self.copy("--name", "prep-pr", "--prefix", "erik")
        self.copy("--name", "merge-pr", "--prefix", "my-team")
        for name in ("erik-prep-pr", "my-team-merge-pr"):
            self.assertEqual(self.names(name), {"prep-pr": "erik-prep-pr", "document-pr": None, "merge-pr": "my-team-merge-pr", "prep-and-merge-pr": None})

    def test_skills_in_other_folders_of_the_harness_are_found(self):
        self.copy("--name", "prep-pr", "--prefix", "erik")
        for folder in (".claude/plugins/cache/ungerik/ship-request/0.8.0/skills", ".claude/plugins/cache/ungerik/ship-request/0.10.0/skills"):
            self.prw("install", "copy", "--folder", os.path.join(self.home, folder), "--name", "merge-pr", "--no-prefix")
        self.prw("install", "copy", "--folder", os.path.join(self.root, ".claude/skills"), "--prefix", "repo")
        self.assertEqual(self.names("erik-prep-pr", "--harness", "claude"),
                         {"prep-pr": "erik-prep-pr", "document-pr": "repo-document-pr", "merge-pr": "ship-request:merge-pr",
                          "prep-and-merge-pr": "repo-prep-and-merge-pr"})
        self.assertIsNone(self.names("erik-prep-pr", "--harness", "codex")["merge-pr"])
        self.assertIn("ship-request:merge-pr will ask", self.installed("erik-prep-pr", "config", "--harness", "claude").stdout)

    def test_in_a_plugin_the_names_contain_the_plugin(self):
        folder = os.path.join(self.home, ".claude/plugins/cache/ungerik/ship-request/0.9.0/skills")
        self.prw("install", "copy", "--folder", folder)
        self.folder = folder
        self.assertEqual(self.names("prep-pr"), {name: "ship-request:" + name for name in naming.NAMES})
        for loaded, state in (("ship-request:merge-pr", "ready"), ("merge-pr", "ready"), ("other:merge-pr", "installed, not loaded")):
            self.assertRegex(self.installed("prep-pr", "doctor", "--harness", "claude", "--loaded", loaded).stdout, rf"\n  merge-pr +{state} ")

    def test_grok_finds_the_skills_under_the_name_in_its_plugin(self):
        """Grok names the folder of a plugin after the repository, and only the manifest says what the plugin is called."""
        plugin = ".grok/installed-plugins/skills-55833acd"
        self.write_home(plugin + "/plugin.json", '{"name": "ship-request"}')
        self.prw("install", "copy", "--folder", os.path.join(self.home, plugin, "skills"), "--no-prefix")
        self.prw("install", "copy", "--folder", os.path.join(self.home, ".cursor/skills"), "--name", "prep-pr", "--prefix", "erik")
        self.folder = os.path.join(self.home, ".cursor/skills")
        self.assertEqual(self.names("erik-prep-pr", "--harness", "grok"),
                         {"prep-pr": "erik-prep-pr", "document-pr": "ship-request:document-pr", "merge-pr": "ship-request:merge-pr",
                          "prep-and-merge-pr": "ship-request:prep-and-merge-pr"})
        self.folder = os.path.join(self.home, plugin, "skills")
        self.assertEqual(self.names("prep-pr"), {name: "ship-request:" + name for name in naming.NAMES})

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
        self.assertEqual(states, {"erik-prep-pr": "another version", "erik-document-pr": "installed", "erik-merge-pr": "installed", "erik-prep-and-merge-pr": "installed"})
        self.assertIn("erik-prep-pr contains another version", self.prw_error("install", "copy", "--folder", self.folder))
        self.assertEqual([item["changed"] for item in self.copy("--replace")["skills"]], [True, False, False, False])
        self.assertEqual(sorted(os.listdir(self.folder)), ["erik-document-pr", "erik-merge-pr", "erik-prep-and-merge-pr", "erik-prep-pr"])
        self.assertNotIn("my change", self.text("erik-prep-pr", "SKILL.md"))

    def test_an_installed_copy_can_rename_itself(self):
        self.copy()
        arguments = ("install", "copy", "--folder", self.folder, "--prefix", "erik")
        self.assertEqual(json.loads(self.installed("prep-pr", *arguments).stdout)["removed"],
                         [os.path.join(self.folder, name) for name in naming.NAMES])
        self.assertEqual(sorted(os.listdir(self.folder)), ["document-pr", "merge-pr", "prep-and-merge-pr", "prep-pr"])
        answer = json.loads(self.installed("prep-pr", *arguments, "--replace").stdout)
        self.assertEqual(answer["skills"][0]["removed"], [os.path.join(self.folder, "prep-pr")])
        self.assertEqual(sorted(os.listdir(self.folder)), ["erik-document-pr", "erik-merge-pr", "erik-prep-and-merge-pr", "erik-prep-pr"])
        # Back again: the result is the original, byte for byte.
        self.installed("erik-merge-pr", "install", "copy", "--folder", self.folder, "--no-prefix", "--replace")
        self.assertEqual(sorted(os.listdir(self.folder)), ["document-pr", "merge-pr", "prep-and-merge-pr", "prep-pr"])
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
        self.assertEqual(sorted(os.listdir(self.folder)), ["erik-document-pr", "erik-merge-pr", "erik-prep-and-merge-pr", "erik-prep-pr", "prep-pr.backup", "saved"])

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
        self.assertEqual(sorted(os.listdir(os.path.join(project, ".agents/skills"))), ["document-pr", "merge-pr", "prep-and-merge-pr", "prep-pr"])
        # Grok also reads the skills in folders of Cursor.
        os.makedirs(os.path.join(project, ".cursor"))
        os.rename(os.path.join(project, ".claude/skills"), os.path.join(project, ".cursor/skills"))
        message = self.prw_error("install", "copy", "--folder", os.path.join(project, ".agents/skills"), "--prefix", "erik", "--replace")
        self.assertIn(".cursor/skills/merge-pr", message)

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

    def test_nothing_changes_if_one_name_is_taken(self):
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


class AntigravitySkillsJson(RepositoryTest):
    def read_home(self, name):
        with open(os.path.join(self.home, name), encoding="utf-8") as file:
            return file.read()

    def install_plugin(self, folder=".gemini/config/plugins/ship-request/skills"):
        target = os.path.join(self.home, folder)
        self.prw("install", "copy", "--folder", target)
        return target

    def ready_doctor_env(self):
        self.publish_main({"a.txt": "1\n"})
        self.fake_gh([["--version", "gh 2\n"], ["auth status", "ok"],
                      ["repo view", {"nameWithOwner": "o/r", "viewerPermission": "WRITE", "visibility": "PRIVATE"}]])
        self.write_home(".ship-request.json", json.dumps({
            "reviews": {"gstackReview": {"enabled": False}, "standards": {"enabled": False}, "spec": {"enabled": False},
                        "claudeCodeReview": {"enabled": False}, "adversarial": {"enabled": "never"}},
            "documentation": {"models": []},
        }))

    def test_skills_json_discovers_reviewers_and_respects_filters_and_inherits(self):
        matt_root = os.path.join(self.home, "matt")
        self.write_home("matt/engineering/code-review/SKILL.md", MATT)
        self.write_home("matt/engineering/other/SKILL.md", "---\nname: other\n---\nOther\n")
        self.git("init", "-q", matt_root)
        self.git("remote", "add", "origin", "https://github.com/mattpocock/skills", cwd=matt_root)
        # Inherited config with a cycle back to skills.json.
        self.write_home(".gemini/config/shared.json", json.dumps({
            "inherits": [{"path": "~/.gemini/config/skills.json"}],
            "entries": [{"path": "~/matt/engineering"}],
        }))
        self.write_home(".gemini/config/skills.json", json.dumps({
            "inherits": [{"path": "shared.json", "include_only": ["code-review"]}],
        }))
        found = self.prw("dependencies", "--harness", "antigravity", "--no-github")["skills"]["mattpocockReview"]
        self.assertEqual((found["state"], found["skill"]["name"], found["alternatives"]), ("ready", "code-review", []))
        # Two files that inherit each other: what the first way to b.json leaves out because of the cycle, the second way finds.
        self.write_home(".gemini/config/a.json", json.dumps({"inherits": [{"path": "b.json"}], "entries": [{"path": "~/matt/engineering"}]}))
        self.write_home(".gemini/config/b.json", json.dumps({"inherits": [{"path": "a.json"}]}))
        self.write_home(".gemini/config/skills.json", json.dumps({
            "inherits": [{"path": "a.json", "include_only": ["other"]}, {"path": "b.json"}],
        }))
        self.assertEqual(self.prw("dependencies", "--harness", "antigravity", "--no-github")["skills"]["mattpocockReview"]["state"], "ready")
        # Excluding it hides it again.
        self.write_home(".gemini/config/skills.json", json.dumps({
            "entries": [{"path": "~/matt/engineering", "exclude": ["code-review"]}],
        }))
        self.assertEqual(self.prw("dependencies", "--harness", "antigravity", "--no-github")["skills"]["mattpocockReview"]["state"], "missing")
        # include_only with relative subpath works.
        self.write_home(".gemini/config/skills.json", json.dumps({
            "entries": [{"path": "~/matt", "include_only": ["engineering/code-review"]}],
        }))
        self.assertEqual(self.prw("dependencies", "--harness", "antigravity", "--no-github")["skills"]["mattpocockReview"]["state"], "ready")
        # A repository .agents/skills.json ignores entries outside the repository and rejects repo-local reviewer skills.
        os.remove(os.path.join(self.home, ".gemini/config/skills.json"))
        self.write(".agents/skills.json", json.dumps({"entries": [{"path": "~/matt/engineering"}]}))
        outside_found = self.prw("dependencies", "--harness", "antigravity", "--no-github")["skills"]["mattpocockReview"]
        self.assertEqual((outside_found["state"], outside_found["rejected"]), ("missing", []))
        self.write("vendor/code-review/SKILL.md", MATT)
        self.write(".agents/skills.json", json.dumps({"entries": [{"path": "vendor"}]}))
        repo_found = self.prw("dependencies", "--harness", "antigravity", "--no-github")["skills"]["mattpocockReview"]
        self.assertEqual(repo_found["state"], "missing")
        self.assertIn("repository being reviewed", repo_found["rejected"][0]["why"])

    def test_untrusted_project_skills_json_cannot_crash_or_hang(self):
        # Embedded NUL byte in path or include_only does not crash prw.
        self.write(".agents/skills.json", json.dumps({
            "inherits": [{"path": "a\x00b"}],
            "entries": [{"path": "c\x00d"}, {"path": ".", "include_only": ["e\x00f", "\\abs", "C:\\other"]}],
        }))
        self.assertEqual(self.prw("install", "status")["proposedPrefix"], "ship-request")
        self.assertEqual(self.prw("dependencies", "--harness", "antigravity", "--no-github")["stop"], [])
        # Neither does a lone surrogate, which no file name can contain.
        for config in ({"inherits": [{"path": "\ud800"}]}, {"entries": [{"path": "\ud800"}]},
                       {"entries": [{"path": ".", "include_only": ["\ud800"]}]}):
            with self.subTest(config=ascii(config)):
                self.write(".agents/skills.json", json.dumps(config))
                self.assertEqual(self.prw("install", "status")["proposedPrefix"], "ship-request")
                self.assertEqual(self.prw("dependencies", "--harness", "antigravity", "--no-github")["stop"], [])
        # Deeply nested JSON (RecursionError) does not crash prw.
        self.write(".agents/skills.json", "[" * 2000 + "]" * 2000)
        self.assertEqual(self.prw("install", "status")["proposedPrefix"], "ship-request")
        # Diamond DAG inherits (2^depth without memoization) finishes immediately.
        # The last file declares a skill, because the list of found folders must not double at each level either.
        for i in range(22):
            self.write(f".agents/n{i}.json", json.dumps({"inherits": [{"path": f"n{i + 1}.json"}, {"path": f"n{i + 1}.json"}]}))
        self.write("vendor/some-skill/SKILL.md", "---\nname: some-skill\n---\n")
        self.write(".agents/n22.json", json.dumps({"entries": [{"path": "../vendor"}]}))
        self.write(".agents/skills.json", json.dumps({"inherits": [{"path": "n0.json"}]}))
        start = time.monotonic()
        self.assertEqual(self.prw("install", "status")["proposedPrefix"], "ship-request")
        self.assertLess(time.monotonic() - start, 5)
        # Non-regular file (e.g. /dev/zero) is refused safely.
        if os.path.exists("/dev/zero"):
            self.write_home(".gemini/config/skills.json", json.dumps({"inherits": [{"path": "/dev/zero"}]}))
            self.assertEqual(self.prw("install", "status")["proposedPrefix"], "ship-request")

    def test_plugin_skill_also_in_skills_json_keeps_plugin_name_and_has_no_duplicate(self):
        plugin = ".gemini/config/plugins/gstack/skills/gstack-review"
        self.write_home(plugin + "/SKILL.md", GSTACK.format("gstack-review"))
        # Unregistered plugin skill that is not loaded mentions skills.json in its fix.
        not_loaded = self.prw("dependencies", "--harness", "antigravity", "--no-github", "--loaded", "other")["skills"]["gstackReview"]
        self.assertEqual(not_loaded["state"], "installed, not loaded")
        self.assertIn("~/.gemini/config/skills.json", not_loaded["fix"])
        # Registering it in skills.json avoids duplicate alternatives and still matches both qualified and plain names.
        self.write_home(".gemini/config/skills.json", json.dumps({"entries": [{"path": "~/.gemini/config/plugins/gstack/skills"}]}))
        found = self.prw("dependencies", "--harness", "antigravity", "--no-github")["skills"]["gstackReview"]
        self.assertEqual((found["state"], found["alternatives"]), ("ready", []))
        for loaded in ("gstack:gstack-review", "gstack-review"):
            with self.subTest(loaded=loaded):
                matched = self.prw("dependencies", "--harness", "antigravity", "--no-github", "--loaded", loaded)["skills"]["gstackReview"]
                self.assertEqual((matched["state"], matched["alternatives"]), ("ready", []))
        qualified = self.prw("dependencies", "--harness", "antigravity", "--no-github", "--", "--set", "reviews.gstackReview.skill=gstack:gstack-review")["skills"]["gstackReview"]
        self.assertEqual((qualified["state"], qualified["skill"]["name"]), ("ready", "gstack:gstack-review"))
        # When already registered in skills.json, not-loaded fix does not repeat the skills.json registration hint.
        still_unloaded = self.prw("dependencies", "--harness", "antigravity", "--no-github", "--loaded", "other")["skills"]["gstackReview"]
        self.assertNotIn("~/.gemini/config/skills.json", still_unloaded["fix"])
        # An unrelated plugin skill also listed in skills.json is rejected only once.
        self.write_home(".gemini/config/plugins/other/skills/code-review/SKILL.md", "---\nname: code-review\n---\nUnrelated.\n")
        self.write_home(".gemini/config/skills.json", json.dumps({"entries": [{"path": "~/.gemini/config/plugins/other/skills"}]}))
        self.assertEqual(len(self.prw("dependencies", "--harness", "antigravity", "--no-github")["skills"]["mattpocockReview"]["rejected"]), 1)
        # Disabling the plugin in config.json hides it when not in skills.json.
        os.remove(os.path.join(self.home, ".gemini/config/skills.json"))
        self.write_home(".gemini/config/config.json", json.dumps({"plugins": {"gstack": {"enabled": False}}}))
        self.assertEqual(self.prw("dependencies", "--harness", "antigravity", "--no-github")["skills"]["gstackReview"]["state"], "missing")

    def test_naming_and_proposed_prefix_read_skills_json(self):
        custom = os.path.join(self.home, "custom-skills")
        self.prw("install", "copy", "--folder", custom, "--prefix", "erik")
        self.write_home(".gemini/config/skills.json", json.dumps({"entries": [{"path": "~/custom-skills"}]}))
        self.assertEqual(self.prw("install", "status")["proposedPrefix"], "erik")
        # A single skill in ~/.gemini/config/skills finds the others through skills.json.
        personal = os.path.join(self.home, ".gemini/config/skills")
        self.prw("install", "copy", "--folder", personal, "--name", "prep-pr", "--no-prefix")
        program = os.path.join(personal, "prep-pr", "scripts/prw.py")
        result = subprocess.run([sys.executable, program, "args", "--skill", "prep-pr", "--harness", "antigravity"],
                                env=self.env, cwd=self.root, capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)["names"], {
            "prep-pr": "prep-pr", "document-pr": "erik-document-pr", "merge-pr": "erik-merge-pr", "prep-and-merge-pr": "erik-prep-and-merge-pr",
        })

    def test_install_antigravity_merges_deduplicates_and_removes_safely(self):
        # Without the plugin, registration fails cleanly and does not create ~/.gemini/config/.
        self.assertIn("agy plugin install", self.prw_error("install", "antigravity"))
        self.assertFalse(os.path.exists(os.path.join(self.home, ".gemini")))
        self.assertEqual(self.prw("install", "status")["antigravityPlugin"]["state"], "not installed")

        plugin_dir = self.install_plugin()
        status = self.prw("install", "status")["antigravityPlugin"]
        self.assertEqual(status["state"], "plugin only")
        self.assertEqual(status["entryPath"], "~/.gemini/config/plugins/ship-request/skills")
        self.assertEqual(status["unexposed"], list(naming.NAMES))

        # Existing entries, inherits and extra keys are preserved when registering.
        self.write_home(".gemini/config/skills.json", json.dumps({
            "inherits": [{"path": "~/shared-skills.json"}],
            "entries": [{"path": "~/my-skills", "exclude": ["draft"]}],
            "custom": True,
        }))
        first = self.prw("install", "antigravity")
        self.assertEqual((first["changed"], first["state"], first["path"]), (True, "registered", "~/.gemini/config/plugins/ship-request/skills"))
        saved = json.loads(self.read_home(".gemini/config/skills.json"))
        self.assertEqual(saved["inherits"], [{"path": "~/shared-skills.json"}])
        self.assertEqual(saved["custom"], True)
        self.assertEqual(saved["entries"], [
            {"path": "~/my-skills", "exclude": ["draft"]},
            {"path": "~/.gemini/config/plugins/ship-request/skills"},
        ])

        # Second run is a no-op; status reports registered and ownSkills includes skills.json rows.
        second = self.prw("install", "antigravity")
        self.assertEqual((second["changed"], second["state"]), (False, "already registered"))
        after = self.prw("install", "status")
        self.assertEqual(after["antigravityPlugin"]["state"], "registered")
        self.assertEqual(after["antigravityPlugin"]["unexposed"], [])
        self.assertEqual({row["skill"] for row in after["ownSkills"] if row["place"] == "skills.json"}, set(naming.NAMES))

        # Equivalent absolute path with trailing slash is recognized as already registered.
        self.write_home(".gemini/config/skills.json", json.dumps({"entries": [{"path": plugin_dir + "/"}]}))
        self.assertEqual(self.prw("install", "antigravity")["changed"], False)

        # Inherited config that already exposes the plugin is recognized as already registered.
        self.write_home(".gemini/config/team.json", json.dumps({"entries": [{"path": "~/.gemini/config/plugins/ship-request/skills"}]}))
        self.write_home(".gemini/config/skills.json", json.dumps({"inherits": [{"path": "team.json"}]}))
        self.assertEqual(self.prw("install", "antigravity")["changed"], False)

        # Removing works even after the plugin directory has been uninstalled, preserving other entries.
        self.write_home(".gemini/config/skills.json", json.dumps({
            "inherits": [{"path": "~/shared-skills.json"}],
            "entries": [{"path": "~/my-skills"}, {"path": "~/.gemini/config/plugins/ship-request/skills"}],
        }))
        shutil.rmtree(os.path.join(self.home, ".gemini/config/plugins/ship-request"))
        removed = self.prw("install", "antigravity", "--remove")
        self.assertEqual((removed["changed"], removed["state"], removed["removed"]), (True, "removed", ["~/.gemini/config/plugins/ship-request/skills"]))
        cleaned = json.loads(self.read_home(".gemini/config/skills.json"))
        self.assertEqual(cleaned, {"inherits": [{"path": "~/shared-skills.json"}], "entries": [{"path": "~/my-skills"}]})
        self.assertEqual(self.prw("install", "antigravity", "--remove")["changed"], False)

    def test_install_antigravity_refuses_duplicates_disabled_filtered_or_invalid_skills_json(self):
        self.install_plugin()
        # Disabled plugin is reported as disabled rather than not installed.
        self.write_home(".gemini/config/config.json", json.dumps({"plugins": {"ship-request": {"enabled": False}}}))
        self.assertEqual(self.prw("install", "status")["antigravityPlugin"]["state"], "disabled")
        self.assertIn("agy plugin enable ship-request", self.prw_error("install", "antigravity"))
        os.remove(os.path.join(self.home, ".gemini/config/config.json"))

        # Other copies in skills.json are not mistaken for the plugin being registered, and registering refuses duplicates.
        custom = os.path.join(self.home, "custom-skills")
        self.prw("install", "copy", "--folder", custom, "--prefix", "erik")
        other_json = json.dumps({"entries": [{"path": "~/custom-skills"}]})
        self.write_home(".gemini/config/skills.json", other_json)
        other_status = self.prw("install", "status")["antigravityPlugin"]
        self.assertEqual(other_status["state"], "other copies")
        self.assertIn("duplicate copies", self.prw_error("install", "antigravity"))
        self.assertEqual(self.read_home(".gemini/config/skills.json"), other_json)
        shutil.rmtree(custom)
        os.remove(os.path.join(self.home, ".gemini/config/skills.json"))

        # Personal copies in ~/.gemini/config/skills also prevent duplicate registration.
        self.prw("install", "copy", "--folder", os.path.join(self.home, ".gemini/config/skills"))
        self.assertEqual(self.prw("install", "status")["antigravityPlugin"]["state"], "in personal folder")
        self.assertIn("duplicate copies", self.prw_error("install", "antigravity"))
        self.assertFalse(os.path.exists(os.path.join(self.home, ".gemini/config/skills.json")))
        shutil.rmtree(os.path.join(self.home, ".gemini/config/skills"))

        # Filtered entry on the plugin path is never clobbered.
        filtered = json.dumps({"entries": [{"path": "~/.gemini/config/plugins/ship-request/skills", "exclude": ["merge-pr"]}]})
        self.write_home(".gemini/config/skills.json", filtered)
        status = self.prw("install", "status")["antigravityPlugin"]
        self.assertEqual((status["state"], status["unexposed"], status["filteredEntry"]), ("plugin only", ["merge-pr"], True))
        self.assertIn("merge-pr", self.prw_error("install", "antigravity"))
        self.assertEqual(self.read_home(".gemini/config/skills.json"), filtered)

        for broken in ("{not json", "[]", '{"entries": {}}'):
            with self.subTest(broken=broken):
                self.write_home(".gemini/config/skills.json", broken)
                self.assertEqual(self.prw("install", "status")["antigravityPlugin"]["state"], "invalid skills.json")
                self.assertIn("Nothing was changed", self.prw_error("install", "antigravity"))
                self.assertIn("Nothing was changed", self.prw_error("install", "antigravity", "--remove"))
                self.assertEqual(self.read_home(".gemini/config/skills.json"), broken)

    def test_doctor_detects_unexposed_antigravity_plugin_and_verifies_fix(self):
        self.ready_doctor_env()
        # No plugin installed: clean report, no ACP row.
        clean = self.run_prw("doctor", "--harness", "antigravity", "--skip-update-check").stdout
        self.assertIn("Everything that is needed works.", clean)
        self.assertNotIn("Antigravity ACP", clean)

        # Plugin installed without skills.json: doctor reports problem and runnable fix for Antigravity only.
        self.install_plugin()
        report = self.run_prw("doctor", "--harness", "antigravity", "--skip-update-check").stdout
        self.assertIn("Antigravity ACP", report)
        self.assertIn("not exposed to ACP", report)
        self.assertIn("python3 ~/.gemini/config/plugins/ship-request/skills/prep-pr/scripts/prw.py install antigravity", report)
        self.assertNotIn("`prw install antigravity`", report)
        self.assertIn("~/.gemini/config/skills.json", report)
        self.assertIn("Needs attention: Antigravity ACP", report)
        self.assertNotIn("Antigravity ACP", self.run_prw("doctor", "--harness", "claude", "--skip-update-check").stdout)

        # Filtered entry gives a tailored fix message (handles both exclude and include_only).
        self.write_home(".gemini/config/skills.json", json.dumps({
            "entries": [{"path": "~/.gemini/config/plugins/ship-request/skills", "exclude": ["merge-pr"]}],
        }))
        filtered_report = self.run_prw("doctor", "--harness", "antigravity", "--skip-update-check").stdout
        self.assertIn("merge-pr", filtered_report)
        self.assertIn("so it includes merge-pr", filtered_report)

        # Broken skills.json reports skills.json unreadable.
        self.write_home(".gemini/config/skills.json", "{broken")
        broken_report = self.run_prw("doctor", "--harness", "antigravity", "--skip-update-check").stdout
        self.assertIn("skills.json unreadable", broken_report)
        self.assertIn("Needs attention: Antigravity ACP", broken_report)

        # After registering properly, doctor is green.
        os.remove(os.path.join(self.home, ".gemini/config/skills.json"))
        self.prw("install", "antigravity")
        fixed = self.run_prw("doctor", "--harness", "antigravity", "--skip-update-check").stdout
        self.assertRegex(fixed, r"Antigravity ACP +ready +via ~/.gemini/config/skills\.json")
        self.assertIn("Everything that is needed works.", fixed)

        # Personal copies in ~/.gemini/config/skills also satisfy ACP exposure without skills.json.
        os.remove(os.path.join(self.home, ".gemini/config/skills.json"))
        self.prw("install", "copy", "--folder", os.path.join(self.home, ".gemini/config/skills"))
        self.assertEqual(self.prw("install", "status")["antigravityPlugin"]["state"], "in personal folder")
        personal = self.run_prw("doctor", "--harness", "antigravity", "--skip-update-check").stdout
        self.assertIn("Everything that is needed works.", personal)
        self.assertNotIn("not exposed to ACP", personal)


if __name__ == "__main__":
    unittest.main()

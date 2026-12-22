import json
import os
import subprocess
import time
import unittest

from helpers import RepositoryTest

from prw_lib.util import end_group

HEAD, OLD = "a" * 40, "b" * 40


def comment(author, body="text", copilot=False, kind="User"):
    return {"id": "c", "body": body, "url": "https://example.com", "createdAt": "x", "author": {"login": author, "__typename": kind},
            "pullRequestReview": {"id": "r", "isCopilotCodeReview": copilot}}


def thread(name, *comments, resolved=False):
    return {"id": name, "isResolved": resolved, "isOutdated": False, "path": "a.go", "line": 1, "viewerCanResolve": True, "viewerCanReply": True,
            "comments": {"totalCount": len(comments), "nodes": list(comments)}}


def review(copilot, commit=HEAD, author="copilot-pull-request-reviewer", state="COMMENTED"):
    return {"id": "r", "state": state, "body": "summary", "submittedAt": "2026-01-01", "url": "u", "author": {"login": author, "__typename": "Bot"},
            "commit": {"oid": commit}, "isCopilotCodeReview": copilot}


def check(name, status="COMPLETED", conclusion="SUCCESS", required=False):
    return {"__typename": "CheckRun", "name": name, "status": status, "conclusion": conclusion, "detailsUrl": "u", "isRequired": required, "checkSuite": None}


def pull_request(**changes):
    nodes = {key: {"totalCount": len(changes.get(key, [])), "nodes": changes.pop(key, [])} for key in ("reviews", "reviewThreads", "files", "reviewRequests")}
    contexts = changes.pop("contexts", [])
    pr = {"id": "PR_1", "number": 7, "url": "u", "title": "Feature", "body": "", "state": "OPEN", "isDraft": False, "merged": False, "mergedAt": None,
          "mergeCommit": None, "baseRefName": "main", "baseRefOid": OLD, "headRefName": "feature", "headRefOid": HEAD, "isCrossRepository": False,
          "maintainerCanModify": False, "author": {"login": "me"}, "headRepository": {"nameWithOwner": "o/r"}, "mergeable": "MERGEABLE",
          "mergeStateStatus": "CLEAN", "reviewDecision": None, "isInMergeQueue": False, "mergeQueueEntry": None, "autoMergeRequest": None,
          "closingIssuesReferences": {"nodes": []}, **nodes, "commits": {"nodes": [{"commit": {"oid": HEAD, "statusCheckRollup": {
              "state": "SUCCESS", "contexts": {"totalCount": len(contexts), "nodes": contexts}}}}]}, **changes}
    return {"data": {"viewer": {"login": "me"}, "repository": {
        "isPrivate": True, "isFork": False, "deleteBranchOnMerge": True, "squashMergeAllowed": True, "mergeCommitAllowed": False, "rebaseMergeAllowed": False,
        "squashMergeCommitTitle": "COMMIT_OR_PR_TITLE", "squashMergeCommitMessage": "COMMIT_MESSAGES", "mergeCommitTitle": "MERGE_MESSAGE",
        "mergeCommitMessage": "PR_TITLE", "viewerPermission": "ADMIN", "defaultBranchRef": {"name": "main"}, "pullRequest": pr}}}


class PullRequest(RepositoryTest):
    def test_resume_after_creation_timeout_and_numbered_push(self):
        self.publish_main({"VERSION": "v1.0.0\n"})
        self.write("_PR_CHANGELOG.md", "- First change.\n")
        self.commit("feature")
        self.git("push", "-q", "origin", "feature")
        existing = {"number": 7, "state": "OPEN", "isCrossRepository": False}
        self.fake_gh([["pr list", json.dumps([existing])]])
        for expected in ("rename needed", "ready"):
            result = self.prw("github", "find")
            self.assertEqual(result["open"], [existing])
            state = self.prw("notes", "read", "--pr", str(existing["number"]))
            self.assertEqual(state["state"], expected)
            if state["state"] == "rename needed":
                self.git("mv", state["file"], state["expected"])
                self.commit("Number the notes")
                self.git("push", "-q", "origin", "feature")
        self.assertEqual(self.git("rev-list", "--count", "origin/main..origin/feature"), "2")
        self.assertEqual([call[:2] for call in self.gh_calls()], [["pr", "list"]] * 2)

    def test_resume_pending_answered_and_resolved_copilot_review(self):
        bot = comment("copilot", copilot=True, kind="Bot")
        waiting = [{"requestedReviewer": {"__typename": "Bot", "login": "copilot-pull-request-reviewer"}}]
        self.assertEqual(self.read_pr(reviewRequests=waiting)["copilot"]["currentCommit"], "pending")
        replies = [bot]
        for state in ("new", "answered", "resolved", "resolved"):
            if state == "answered":
                replies.append(comment("me", "Fixed in abc"))
            current = self.read_pr(reviews=[review(True)], reviewThreads=[
                thread("issue", *replies, resolved=state == "resolved")])["copilot"]
            self.assertEqual(current["currentCommit"], "finished")
            if state == "resolved":
                self.assertEqual(current["openThreads"], [])
            else:
                self.assertEqual(current["openThreads"][0]["answeredByYou"], state == "answered")
        self.assertEqual([call[:2] for call in self.gh_calls()], [["repo", "view"], ["api", "graphql"]] * 5)

    def read_pr(self, **changes):
        self.fake_gh([["repo view", "o/r\n"], ["api graphql", pull_request(**changes)]])
        return self.prw("github", "pr", "--pr", "7")

    def test_copilot_is_recognized_by_githubs_mark_and_by_commit(self):
        self.assertEqual(self.read_pr()["copilot"]["currentCommit"], "none")
        self.assertEqual(self.read_pr(reviews=[review(True, author="renamed-bot")])["copilot"]["currentCommit"], "finished")
        self.assertEqual(self.read_pr(reviews=[review(True, OLD)])["copilot"]["currentCommit"], "none")
        self.assertEqual(self.read_pr(reviews=[review(False)])["copilot"]["currentCommit"], "none")
        waiting = [{"requestedReviewer": {"__typename": "Bot", "login": "copilot-pull-request-reviewer"}}]
        self.assertEqual(self.read_pr(reviews=[review(True, OLD)], reviewRequests=waiting)["copilot"]["currentCommit"], "pending")

    def test_threads(self):
        bot = comment("copilot", copilot=True, kind="Bot")
        answer = self.read_pr(reviewThreads=[
            thread("new", bot), thread("answered", bot, comment("me", "Fixed in 123")), thread("repeated", bot, comment("me"), bot),
            thread("people", bot, comment("colleague")), thread("done", bot, resolved=True), thread("human", comment("colleague"))])
        threads = {item["id"]: item for item in answer["copilot"]["openThreads"]}
        self.assertEqual({name: (item["answeredByYou"], item["peopleTookPart"]) for name, item in threads.items()}, {
            "new": (False, []), "answered": (True, []), "repeated": (False, []), "people": (False, ["colleague"])})
        self.assertEqual([item["id"] for item in answer["reviews"]["openDiscussions"]], ["human"])
        self.assertEqual(answer["copilot"]["resolvedThreads"], 1)

    def test_checks_and_incomplete_answers(self):
        answer = self.read_pr(contexts=[check("a"), check("b", "IN_PROGRESS", None, True), check("c", conclusion="TIMED_OUT"), check("d", conclusion="SKIPPED"),
                                        {"__typename": "StatusContext", "context": "e", "state": "PENDING", "targetUrl": "u", "isRequired": False}])
        self.assertEqual({key: [item["name"] for item in answer["checks"][key]] for key in ("passed", "pending", "failed", "skipped")},
                         {"passed": ["a"], "pending": ["b", "e"], "failed": ["c"], "skipped": ["d"]})
        self.assertTrue(answer["checks"]["pending"][0]["required"])
        self.assertEqual(answer["incomplete"], [])
        many = pull_request(contexts=[check("a")])
        many["data"]["repository"]["pullRequest"]["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["contexts"]["totalCount"] = 101
        self.fake_gh([["repo view", "o/r\n"], ["api graphql", many]])
        self.assertEqual(self.prw("github", "pr", "--pr", "7")["incomplete"], ["checks"])

    def test_merging_by_itself_and_reviews(self):
        answer = self.read_pr(autoMergeRequest={"enabledAt": "x", "mergeMethod": "SQUASH", "enabledBy": {"login": "bot"}}, author={"login": "other"})
        self.assertEqual((answer["mergesByItself"]["autoMerge"], answer["mergesByItself"]["turnedOnBy"], answer["yours"]), (True, "bot", False))
        self.assertFalse(answer["reviews"]["anySign"])
        self.assertTrue(self.read_pr(body="## Pre-landing review\nx")["reviews"]["anySign"])
        # prepare-pr writes this part always, also for a PR without a review.
        self.assertFalse(self.read_pr(body="## Checks and reviews\nNo review has run.")["reviews"]["anySign"])
        self.assertTrue(self.read_pr(body="## Checks and reviews\n<!-- pr-workflow:reviewed 1a2b3c4 -->\nx")["reviews"]["anySign"])
        self.assertFalse(answer["repositorySettings"]["defaultMessage"]["squash"]["clean"])
        self.assertEqual(answer["repositorySettings"]["methods"], ["squash"])

    def test_replies_and_own_comments_are_not_reviews(self):
        def reply(name, author, **more):
            return {**review(False, author=author), "id": name, "body": "", "submittedAt": "2026-01-02", **more}

        reviews = self.read_pr(reviews=[review(True, OLD), reply("x", "me"), reply("y", "colleague")])["reviews"]
        self.assertEqual((reviews["lastReviewedCommit"], reviews["byPeople"]), (OLD, []))
        self.assertFalse(self.read_pr(reviews=[reply("x", "me", body="done")])["reviews"]["anySign"])
        # An approval without text, and a review that only started a thread, count.
        self.assertTrue(self.read_pr(reviews=[reply("x", "colleague", state="APPROVED")])["reviews"]["anySign"])
        self.assertTrue(self.read_pr(reviews=[reply("r", "colleague")], reviewThreads=[thread("t", comment("colleague"))])["reviews"]["anySign"])

    def test_deleted_accounts_and_missing_pr(self):
        self.assertEqual(self.read_pr(author=None)["author"], "deleted account")
        self.fake_gh([["repo view", "o/r\n"], ["api graphql", {"code": 1, "out": {"data": {"repository": {"pullRequest": None}}, "errors": [{"message": "Not found"}]}}]])
        self.assertIn("Not found", self.prw_error("github", "pr", "--pr", "7"))

    def protection(self, rules, classic):
        self.fake_gh([["repo view", "o/r\n"], ["api repos/o/r/rules/branches/release%2F1", rules], ["api repos/o/r/branches/release%2F1/protection", classic]])
        return self.prw("github", "protection", "--branch", "release/1")

    def test_protection(self):
        none = {"code": 1, "out": {"message": "Branch not protected"}}
        self.assertEqual(self.protection("[]", none)["race"], "gap")
        self.assertEqual(self.protection("[]", none)["unreadable"], [])
        private = {"code": 1, "out": {"message": "Upgrade to GitHub Pro"}}
        self.assertEqual(self.protection(private, private)["unreadable"], ["Upgrade to GitHub Pro"] * 2)
        rules = json.dumps([{"type": "required_status_checks", "parameters": {"strict_required_status_checks_policy": True, "required_status_checks": [{"context": "test"}]}},
                            {"type": "pull_request", "parameters": {"required_approving_review_count": 1, "dismiss_stale_reviews_on_push": True}}])
        answer = self.protection(rules, none)
        self.assertEqual((answer["race"], answer["requiredChecks"], answer["requiredApprovals"], answer["pushDismissesApprovals"]), ("protected", ["test"], 1, True))
        self.assertEqual(self.protection(json.dumps([{"type": "merge_queue"}]), none)["race"], "queue")
        # Classic protection does not bind administrators, who are the only ones that can read it, unless it says so.
        classic = {"required_status_checks": {"strict": True, "contexts": ["test"]}, "enforce_admins": {"enabled": False}}
        self.assertEqual(self.protection("[]", {"out": classic})["race"], "gap")
        self.assertEqual(self.protection("[]", {"out": {**classic, "enforce_admins": {"enabled": True}}})["race"], "protected")
        # Without a required check, GitHub ignores "up to date".
        self.assertEqual(self.protection("[]", {"out": {"required_status_checks": {"strict": True, "contexts": []}}})["race"], "gap")

    def test_a_pr_of_another_repository_is_refused(self):
        self.publish_main({"a.txt": "1"})
        self.fake_gh([["repo view", "o/r\n"]])
        self.assertEqual(self.prw("args", "--skill", "merge-pr", "--", "https://github.com/O/r/pull/5")["pr"]["number"], 5)
        self.assertIn("other/repo", self.prw_error("args", "--skill", "merge-pr", "--", "https://github.com/other/repo/pull/5"))

    def test_the_program_only_reads(self):
        self.publish_main({"VERSION": "v1.0.0\n"})
        self.fake_gh([["repo view", "o/r\n"], ["api graphql", pull_request()], ["api repos", "[]"], ["pr list", "[]"]])
        self.prw("github", "pr", "--pr", "7")
        self.prw("github", "protection", "--branch", "main")
        self.prw("github", "find")
        self.prw("version", "--change", "fix", "--github")
        for call in self.gh_calls():
            self.assertIn(call[0:2], (["repo", "view"], ["pr", "list"], ["api", "graphql"], ["api", "repos/o/r/rules/branches/main"], ["api", "repos/o/r/branches/main/protection"]))
            self.assertFalse({"-X", "--method", "--input"} & set(call))
        with open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "shared/pr.graphql"), encoding="utf-8") as file:
            self.assertNotIn("mutation", file.read())


CLAUDE = '''\
#!/usr/bin/env python3
import json, os, sys
text = sys.stdin.read()
json.dump({"arguments": sys.argv[1:], "stdin": text, "variables": sorted(os.environ)}, open(os.environ["FAKE_GH"] + "/claude.json", "w"))
print(json.dumps({"type": "system", "subtype": "init", "skills": SKILLS, "slash_commands": ["security-review"], "model": "m"}), flush=True)
ACTION
print(json.dumps({"type": "result", "subtype": "success", "is_error": ERROR, "result": RESULT}))
sys.exit(CODE)
'''


class Reviewers(RepositoryTest):
    def setUp(self):
        super().setUp()
        self.publish_main({"a.txt": "1"})
        self.write("a.txt", "2")
        self.commit()

    def fake_claude(self, skills=("code-review",), action="", error=False, result="No findings.", code=0):
        text = CLAUDE.replace("SKILLS", repr(list(skills))).replace("ACTION", action).replace("ERROR", repr(error)).replace("RESULT", repr(result)).replace("CODE", str(code))
        self.program("claude", text)

    def call(self):
        with open(os.path.join(self.temporary, "claude.json"), encoding="utf-8") as file:
            return json.load(file)

    def test_the_official_review_with_its_own_login(self):
        self.fake_claude()
        answer = self.prw("review", "code-review", env={
            "ANTHROPIC_BASE_URL": "http://harness", "ANTHROPIC_API_KEY": "secret", "HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://proxy.company:80"})
        self.assertTrue(answer["usable"])
        call = self.call()
        self.assertEqual(call["stdin"], "/code-review medium --fix origin/main...HEAD")
        self.assertFalse({"ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY", "HTTPS_PROXY"} & set(call["variables"]))
        self.assertIn("HTTP_PROXY", call["variables"])
        self.assertNotIn("secret", json.dumps(answer))
        self.assertNotIn("--bare", call["arguments"])

    def test_preview_never_calls_a_provider(self):
        self.fake_claude()
        candidate = self.prw("schedule", "--harness", "codex", "--", "--dry-run")["candidate"]
        for mode in ("--dry-run", "--doctor", "--config", "--help"):
            self.assertIn(mode, self.prw_error("review", "code-review", "--candidate", candidate, "--", mode))
        self.assertFalse(os.path.exists(os.path.join(self.temporary, "claude.json")))

    def test_queued_review_pins_both_commits_and_cannot_fix(self):
        self.fake_claude()
        candidate = self.prw("schedule", "--harness", "codex")["candidate"]
        for kind in ("code-review", "security-review", "adversarial"):
            result = self.prw("review", kind, "--candidate", candidate, "--harness", "codex", "--remaining", "60")
            self.assertTrue(result["usable"])
            call = self.call()
            self.assertIn(candidate, call["stdin"])
            self.assertNotIn("--fix", call["stdin"])
            self.assertIn("plan", call["arguments"])

    def test_without_fixes(self):
        self.fake_claude()
        self.prw("review", "code-review", "--", "--no-fix", "--set", "reviews.claudeCodeReview.fix=true")
        call = self.call()
        self.assertEqual(call["stdin"], "/code-review medium origin/main...HEAD")
        self.assertEqual(call["arguments"][call["arguments"].index("--permission-mode") + 1], "plan")

    def test_neither_reviewer_inherits_the_other_login(self):
        self.fake_claude()
        env = {"OPENAI_API_KEY": "fake", "CODEX_ACCESS_TOKEN": "fake", "ANTHROPIC_AUTH_TOKEN": "fake", "CLAUDE_CODE_OAUTH_TOKEN": "fake"}
        self.prw("review", "code-review", env=env)
        self.assertFalse(set(env) & set(self.call()["variables"]))
        self.program("codex", """\
            #!/usr/bin/env python3
            import os, sys
            open(sys.argv[sys.argv.index("-o") + 1], "w").write(" ".join(os.environ))
            """)
        answer = self.prw("review", "adversarial", "--harness", "claude", env=env)
        self.assertTrue(answer["usable"])
        self.assertFalse(set(env) & set(answer["result"].split()))

    def test_merge_reviews_only_the_supplied_resolution(self):
        self.fake_claude()
        args = ("review", "adversarial", "--skill", "merge-pr", "--harness", "codex", "--base", "main")
        self.assertIn("--patch", self.prw_error(*args))
        self.write("a.txt", "resolution\n")
        self.write_home("changes.patch", self.git("diff", "HEAD"))
        self.assertTrue(self.prw(*args, "--patch", os.path.join(self.home, "changes.patch"))["usable"])
        self.assertIn("+resolution", self.call()["stdin"])
        self.assertNotIn("origin/main...HEAD", self.call()["stdin"])

    def test_failures_are_not_reported_as_no_findings(self):
        for options, words in (({"skills": ["mattpocock-skills:code-review"]}, "does not list"), ({"error": True, "result": "Please run /login"}, "/login"),
                               ({"code": 1}, "error"), ({"result": ""}, "no answer"), ({"result": "Shell command failed for pattern"}, "could not start"),
                               ({"action": "import os; os._exit(3)"}, "without a result")):
            with self.subTest(options):
                self.fake_claude(**options)
                answer = self.prw("review", "code-review")
                self.assertEqual((answer["ran"], answer["usable"], answer["result"]), (False, False, None))
                self.assertIn(words, answer["reason"])
        self.fake_claude(action='sys.stderr.write("no network"); sys.stderr.flush(); os._exit(3)')
        self.assertIn("no network", self.prw("review", "code-review")["reason"])

    def test_a_pr_cannot_make_the_reviewer_run_its_hooks(self):
        self.fake_claude()
        self.program("codex", """\
            #!/usr/bin/env python3
            import sys
            open(sys.argv[sys.argv.index("-o") + 1], "w").write(" ".join(sys.argv))
            """)
        codex = ("review", "adversarial", "--reviewer", "codex")
        self.assertNotIn("ignoredConfiguration", self.prw("review", "code-review"))
        self.assertNotIn("--setting-sources", self.call()["arguments"])
        self.assertNotIn("untrusted", self.prw(*codex)["result"])
        self.write(".claude/settings.json", '{"hooks": {}}')
        for commit in (False, True):
            if commit:
                self.commit("hooks")
            self.assertEqual(self.prw("review", "code-review")["ignoredConfiguration"], [".claude"])
            arguments = self.call()["arguments"]
            self.assertEqual(arguments[arguments.index("--setting-sources") + 1], "user")
            self.assertIn("--strict-mcp-config", arguments)
            self.assertIn(f'projects={{"{self.root}"={{trust_level="untrusted"}}}}', self.prw(*codex)["result"])

    def test_every_place_for_configuration_of_a_reviewer_is_found(self):
        from prw_lib.reviewers import repository_configuration
        for name in ("a.claude/x", "docs/claude", "b.mcp.json"):
            self.write(name, "")
        self.commit()
        self.assertEqual(repository_configuration(self.root), [])
        # On macOS, `.Claude` is the same folder as `.claude`. An unchanged hook can also run a changed script.
        for name, expected in ((".Claude/settings.json", ".Claude"), ("app/.codex/config.toml", "app/.codex"), (".MCP.json", ".MCP.json")):
            with self.subTest(name):
                self.write(name, "{}")
                self.assertEqual(repository_configuration(self.root), [expected])
                self.git("clean", "-q", "-f", "-d")
        os.symlink("docs", os.path.join(self.root, ".claude"))
        self.assertEqual(repository_configuration(self.root), [".claude"])

    def test_codex_failures_are_not_reported_as_no_findings(self):
        write = 'open(sys.argv[sys.argv.index("-o") + 1], "w").write("fine")'
        for action, words in (('sys.exit("no login")', "no login"), ("pass", "no answer"), (write + '; open("a.txt", "w").write("x")', "Files changed")):
            with self.subTest(action):
                self.program("codex", "#!/usr/bin/env python3\nimport sys\n" + action + "\n")
                answer = self.prw("review", "adversarial", "--reviewer", "codex")
                self.assertFalse(answer["usable"])
                self.assertIn(words, answer["reason"] or answer["problem"])

    def test_a_program_that_has_just_ended_can_be_stopped(self):
        process = subprocess.Popen(["true"], start_new_session=True)
        while not subprocess.run(["ps", "-o", "stat=", "-p", str(process.pid)], capture_output=True, text=True).stdout.startswith("Z"):
            pass
        end_group(process)  # on macOS, os.killpg raises PermissionError here
        self.assertEqual(process.wait(), 0)

    def test_a_reviewer_that_changes_something_is_not_used(self):
        self.fake_claude(action='open("a.txt", "w").write("changed")')
        self.assertIsNone(self.prw("review", "code-review")["problem"])  # with --fix it may edit
        self.git("checkout", "-q", ".")
        answer = self.prw("review", "code-review", "--read-only")
        self.assertEqual((answer["usable"], answer["changedFiles"]), (False, ["a.txt"]))
        self.git("checkout", "-q", ".")
        self.fake_claude(action='import subprocess; subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "x"])')
        self.assertIn("commit", self.prw("review", "code-review")["problem"])

    def test_timeout(self):
        # This one ignores the first, polite signal.
        self.fake_claude(action="import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)")
        self.program("codex", "#!/bin/sh\nsleep 60\n")
        from unittest import mock
        from prw_lib import reviewers
        started = time.monotonic()
        with mock.patch.dict(os.environ, self.env), mock.patch.object(reviewers, "GRACE_SECONDS", 1):
            for answer in (reviewers.claude(self.root, "code-review", "origin/main", timeout_minutes=0.02), reviewers.codex(self.root, "origin/main", "x", timeout_minutes=0.02)):
                self.assertEqual((answer["ran"], answer["reason"]), (False, "It did not finish in time."))
        self.assertLess(time.monotonic() - started, 50)  # the programs would need 60 seconds each

    def test_a_personal_skill_replaces_the_official_one(self):
        self.write_home(".claude/skills/code-review/SKILL.md", "---\nname: code-review\n---\n")
        self.fake_claude()
        self.assertIn("replaces", self.prw("review", "code-review")["reason"])

    def test_security_review_needs_the_default_branch(self):
        self.fake_claude()
        self.assertTrue(self.prw("review", "security-review")["ran"])
        self.git("switch", "-q", "-c", "parent", "main")
        self.git("push", "-q", "origin", "parent")
        self.git("switch", "-q", "feature")
        self.prw("review", "security-review", "--base", "parent")
        self.assertIn("origin/parent...HEAD", self.call()["stdin"])
        self.git("remote", "set-head", "origin", "--delete")
        self.assertIn("origin/HEAD", self.prw("review", "security-review", "--base", "main")["reason"])

    def test_adversarial_by_the_other_vendor(self):
        self.program("codex", '''\
            #!/usr/bin/env python3
            import json, os, sys
            json.dump({"arguments": sys.argv[1:], "stdin": sys.stdin.read()}, open(os.environ["FAKE_GH"] + "/codex.json", "w"))
            open(sys.argv[sys.argv.index("-o") + 1], "w").write("One problem.")
            ''')
        self.write_home("request.md", "Serve Markdown.")
        answer = self.prw("review", "adversarial", "--harness", "claude", "--request", os.path.join(self.home, "request.md"), "--risk", "file format: a.txt")
        self.assertEqual((answer["reviewer"], answer["result"]), ("Codex adversarial review", "One problem."))
        with open(os.path.join(self.temporary, "codex.json"), encoding="utf-8") as file:
            call = json.load(file)
        for words in ("Serve Markdown.", "file format: a.txt", "origin/main...HEAD"):
            self.assertIn(words, call["stdin"])
        self.assertEqual(call["arguments"][:4], ["exec", "--sandbox", "read-only", "--ephemeral"])
        self.fake_claude()
        for harness in ("codex", "antigravity"):
            self.assertEqual(self.prw("review", "adversarial", "--harness", harness)["reviewer"], "Claude Code adversarial")


if __name__ == "__main__":
    unittest.main()

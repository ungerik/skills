import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import tracemalloc
import unittest

from helpers import ROOT, SCRIPTS, RepositoryTest, codex_ran

from prw_lib.util import contains_secret, end_group, without_secrets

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
    authors = changes.pop("authors", [])
    pr = {"authorCommits": {"totalCount": len(authors), "nodes": [{"commit": {"authors": {"totalCount": len(people), "nodes": people}}} for people in authors]},
          "id": "PR_1", "number": 7, "url": "u", "title": "Feature", "body": "", "state": "OPEN", "isDraft": False, "merged": False, "mergedAt": None,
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
        # prep-pr writes this part always, also for a PR without a review.
        self.assertFalse(self.read_pr(body="## Checks and reviews\nNo review has run.")["reviews"]["anySign"])
        # The agent writes the invisible line as its instructions say, so they must name the line that merge-pr looks for.
        with open(os.path.join(ROOT, "skills/prep-pr/references/documentation.md"), encoding="utf-8") as file:
            line, = re.findall(r"<!-- [\w-]+:reviewed <commit> -->", file.read())
        self.assertTrue(self.read_pr(body=f"## Checks and reviews\n{line.replace('<commit>', '1a2b3c4')}\nx")["reviews"]["anySign"])
        self.assertIn("joins all commit messages", answer["repositorySettings"]["defaultMessage"]["squash"])
        self.assertEqual(answer["repositorySettings"]["methods"], ["squash"])

    def test_squash_message_names_the_number_once_and_only_other_people(self):
        def person(name, email, login=None):
            return {"name": name, "email": email, "user": {"login": login} if login else None}

        message = self.read_pr(title="v1.3.0: Feature ", authors=[
            [person("Me", "me@example.com", "me"), person("Claude", "noreply@anthropic.com", "claude")],
            [person("Me", "me@other-machine.local"), person("Cursor", "cursoragent@cursor.com")],
            [person("Ann", "ann@example.com", "ann"), person("Bo", "Bo@example.com")],
            [person("Ann B.", "ann@work.example.com", "ann"), person("bo", "bo@example.com")],
            [person("dependabot[bot]", "49699333+dependabot[bot]@users.noreply.github.com"),
             person("Copilot", "198982749+Copilot@users.noreply.github.com", "Copilot"),
             person("gemini-cli", "218195315+gemini-cli@users.noreply.github.com"), person("Amp", "amp@ampcode.com"),
             person("aider (some-model)", "aider@aider.chat"), person("aider", "noreply@aider.chat")]])["squashMessage"]
        self.assertEqual(message, {"title": "v1.3.0: Feature (#7)", "coAuthors": [
            "Co-authored-by: Ann <ann@example.com>", "Co-authored-by: Bo <Bo@example.com>"]})
        self.assertEqual(self.read_pr(title="Feature (#7)")["squashMessage"], {"title": "Feature (#7)", "coAuthors": []})
        # The account of the PR's author can be deleted.
        self.assertEqual(self.read_pr(author=None, authors=[[person("Ann", "ann@example.com")]])["squashMessage"]["coAuthors"],
                         ["Co-authored-by: Ann <ann@example.com>"])

        def co_authors(*people, **changes):
            return [line[len("Co-authored-by: "):] for line in self.read_pr(authors=[[item] for item in people], **changes)["squashMessage"]["coAuthors"]]

        # Another account with the same name is another person.
        self.assertEqual(co_authors(person("Sam", "sam@a.example", "me"), person("Sam", "sam@b.example", "sam2")), ["Sam <sam@b.example>"])
        # GitHub knows none of the author's addresses, but the name in the profile.
        self.assertEqual(co_authors(person("My Name", "me@laptop.local"), author={"login": "me", "name": "My Name"}), [])
        # A login as the name in Git.
        self.assertEqual(co_authors(person("me", "me@laptop.local"), author={"login": "me", "name": "My Name"}), [])
        # One person with a known and an unknown address, in any order.
        self.assertEqual(co_authors(person("Ann", "ann@laptop.local"), person("Ann", "ann@example.com", "ann")), ["Ann <ann@example.com>"])
        # The address made by GitHub keeps the private one out of the target branch.
        self.assertEqual(co_authors(person("Ann", "ann@example.com", "ann"), person("Ann", "1+ann@users.noreply.github.com", "ann")),
                         ["Ann <1+ann@users.noreply.github.com>"])
        self.assertEqual(co_authors(person("Ann", "ann@example.com", "ann"), person("Ann", "ann-old@users.noreply.github.com")), ["Ann <ann@example.com>"])

    def test_missing_co_authors_are_reported(self):
        for path in ([], ["nodes", 0, "commit", "authors"]):
            many = pull_request(authors=[[{"name": "Me", "email": "me@example.com", "user": {"login": "me"}}]])
            part = many["data"]["repository"]["pullRequest"]["authorCommits"]
            for key in path:
                part = part[key]
            part["totalCount"] = 101
            self.fake_gh([["repo view", "o/r\n"], ["api graphql", many]])
            self.assertEqual(self.prw("github", "pr", "--pr", "7")["incomplete"], ["co-authors"])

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
        # A rule of the branch can forbid a merge method that the repository allows.
        self.assertEqual(answer["methods"], ["squash", "merge", "rebase"])
        rules = [{"type": "pull_request", "parameters": {"allowed_merge_methods": ["merge", "rebase"]}}, {"type": "required_linear_history"}]
        self.assertEqual(self.protection(json.dumps(rules), none)["methods"], ["rebase"])
        # Classic protection does not bind administrators, who are the only ones that can read it, unless it says so.
        classic = {"required_status_checks": {"strict": True, "contexts": ["test"]}, "enforce_admins": {"enabled": False}}
        self.assertEqual(self.protection("[]", {"out": classic})["race"], "gap")
        self.assertEqual(self.protection("[]", {"out": {**classic, "enforce_admins": {"enabled": True}}})["race"], "protected")
        self.assertEqual(self.protection("[]", {"out": {**classic, "required_linear_history": {"enabled": False}}})["methods"], ["squash", "merge", "rebase"])
        self.assertEqual(self.protection("[]", {"out": {**classic, "required_linear_history": {"enabled": True}}})["methods"], ["squash", "rebase"])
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
            "ANTHROPIC_BASE_URL": "http://harness", "ANTHROPIC_API_KEY": "secret", "HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://proxy.company:80",
            "XAI_API_KEY": "secret", "GROK_AGENT": "1", "CURSOR_AGENT": "1"})
        self.assertTrue(answer["usable"])
        call = self.call()
        self.assertEqual(call["stdin"], "/code-review medium --fix origin/main...HEAD")
        self.assertFalse({"ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY", "HTTPS_PROXY", "XAI_API_KEY", "GROK_AGENT", "CURSOR_AGENT"} & set(call["variables"]))
        self.assertIn("HTTP_PROXY", call["variables"])
        self.assertNotIn("secret", json.dumps(answer))
        self.assertNotIn("--bare", call["arguments"])

    def test_preview_never_calls_a_provider(self):
        self.fake_claude()
        candidate = self.prw("schedule", "--harness", "codex", "--", "--dry-run")["candidate"]
        for mode in ("--dry-run", "--doctor", "--config", "--help", "--skill-version"):
            self.assertIn(mode, self.prw_error("review", "code-review", "--candidate", candidate, "--", mode))
        self.assertFalse(os.path.exists(os.path.join(self.temporary, "claude.json")))

    def test_stack_uses_trusted_settings_but_only_reviews_the_child(self):
        self.fake_claude()
        main = self.git("rev-parse", "origin/main")
        self.write(".ship-request.json", '{"reviews":{"claudeCodeReview":{"level":"high"}}}')
        self.write("_PR_CHANGELOG.md", "Parent notes")
        parent = self.commit()
        self.write("child", "new")
        child = self.commit()
        args = ("--base", "main", "--stack-range", f"{main}...{parent}")
        candidate = self.prw("schedule", "--harness", "codex", *args)["candidate"]
        self.assertEqual(candidate, f"{parent}...{child}")
        self.prw("review", "code-review", *args, "--candidate", candidate)
        self.assertEqual(self.call()["stdin"], "/code-review medium " + candidate)
        self.assertIn("_PR_CHANGELOG.md", self.prw("notes", "read", *args)["inherited"])
        self.assertIn("stack target changed", self.prw_error("schedule", "--harness", "codex", "--base", "main",
                                                            "--stack-range", f"{parent}...{parent}"))
        self.assertIn("head changed", self.prw_error("review", "code-review", *args, "--candidate", f"{main}...{child}"))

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
        self.program("codex", f"""\
            #!/usr/bin/env python3
            import os, sys
            {codex_ran(0)}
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
        self.program("codex", f"""\
            #!/usr/bin/env python3
            import sys
            {codex_ran(0)}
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
            command = self.prw(*codex)["result"]
            self.assertIn(f'projects={{"{self.root}"={{trust_level="untrusted"}}}}', command)
            # In an untrusted repository, Codex would ask before every command, and nobody could answer.
            self.assertIn('approval_policy="never"', command)
            self.assertIn("--sandbox read-only", command)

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
        write = codex_ran(0) + '; open(sys.argv[sys.argv.index("-o") + 1], "w").write("fine")'
        for action, words in (('sys.exit("no login")', "no login"), ("pass", "no answer"), (write + '; open("a.txt", "w").write("x")', "Files changed")):
            with self.subTest(action):
                self.program("codex", "#!/usr/bin/env python3\nimport sys\n" + action + "\n")
                answer = self.prw("review", "adversarial", "--reviewer", "codex")
                self.assertFalse(answer["usable"])
                self.assertIn(words, answer["reason"] or answer["problem"])

    def test_codex_that_could_not_read_the_repository_has_not_reviewed_it(self):
        self.write_home("changes.patch", "+resolution")
        patch = ("--skill", "merge-pr", "--patch", os.path.join(self.home, "changes.patch"))
        denied = "Command denied by sandbox"
        for commands, arguments, words in (([None, None], (), "could not run any command (tried: 2)"),  # rejected
                                           ([(71, denied)], (), "could not run any command (tried: 1)"),  # the sandbox of Codex cannot start inside another one
                                           ([(1, denied)], (), "could not run any command (tried: 1)"),
                                           ([(1, "bwrap: setting up uid map: Permission denied\n")], (), "could not run any command (tried: 1)"),  # Linux
                                           ([None], patch, "could not run any command (tried: 1)"),
                                           ([], (), "ran no command"),
                                           ([None, 128, 0], (), None),  # single commands may fail
                                           ([(1, "+changed")], (), None),  # git diff --exit-code
                                           ([(1, "+bwrap: x")], (), None),  # a change that contains such a message
                                           ([1], patch, None),  # a search without matches
                                           ([], patch, None)):  # the change was in the prompt
            with self.subTest(commands=commands, arguments=arguments):
                # The words of the answer do not matter: a real review can mention approvals, too.
                self.program("codex", f"""\
                    #!/usr/bin/env python3
                    import sys
                    {codex_ran(*commands) or "pass"}
                    open(sys.argv[sys.argv.index("-o") + 1], "w").write("Review blocked: approval request failed.")
                    """)
                answer = self.prw("review", "adversarial", "--reviewer", "codex", "--base", "main", *arguments)
                self.assertEqual((answer["ran"], answer["usable"]), (not words, not words))
                self.assertEqual(answer["result"], None if words else "Review blocked: approval request failed.")
                if words:
                    self.assertIn(words, answer["reason"])
                    self.assertIn("Review blocked", answer["reason"])

    def test_a_leftover_process_does_not_delay_a_finished_review(self):
        self.program("codex", f"""\
            #!/usr/bin/env python3
            import subprocess, sys
            {codex_ran(0)}
            subprocess.Popen(["sleep", "60"])  # keeps the output open
            open(sys.argv[sys.argv.index("-o") + 1], "w").write("One problem.")
            """)
        started = time.monotonic()
        self.assertEqual(self.prw("review", "adversarial", "--reviewer", "codex")["result"], "One problem.")
        self.assertLess(time.monotonic() - started, 40)

    def test_the_error_of_codex_is_named(self):
        self.program("codex", """\
            #!/usr/bin/env python3
            import json, sys
            print(json.dumps({"type": "turn.failed", "error": {"message": "The model is not supported."}}))
            sys.exit(1)
            """)
        answer = self.prw("review", "adversarial", "--reviewer", "codex")
        self.assertEqual((answer["usable"], answer["reason"]), (False, "Codex failed (exit code 1): The model is not supported."))
        self.program("codex", """\
            #!/usr/bin/env python3
            import json, sys
            print(json.dumps({"type": "error", "message": "Reconnecting... 1/5"}), flush=True)
            sys.exit("out of memory")
            """)
        self.assertIn("out of memory", self.prw("review", "adversarial", "--reviewer", "codex")["reason"])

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
        self.program("codex", f'''\
            #!/usr/bin/env python3
            import json, os, sys
            {codex_ran(0)}
            json.dump({{"arguments": sys.argv[1:], "stdin": sys.stdin.read()}}, open(os.environ["FAKE_GH"] + "/codex.json", "w"))
            open(sys.argv[sys.argv.index("-o") + 1], "w").write("One problem.")
            ''')
        self.write_home("request.md", "Serve Markdown.")
        answer = self.prw("review", "adversarial", "--harness", "claude", "--request", os.path.join(self.home, "request.md"), "--risk", "file format: a.txt")
        self.assertEqual((answer["reviewer"], answer["result"]), ("Codex adversarial review", "One problem."))
        with open(os.path.join(self.temporary, "codex.json"), encoding="utf-8") as file:
            call = json.load(file)
        for words in ("Serve Markdown.", "file format: a.txt", "origin/main...HEAD", "Do not start CodeRabbit or Greptile"):
            self.assertIn(words, call["stdin"])
        self.assertEqual(call["arguments"][:4], ["exec", "--sandbox", "read-only", "--ephemeral"])
        self.fake_claude()
        for harness in ("codex", "antigravity", "grok"):
            self.assertEqual(self.prw("review", "adversarial", "--harness", harness)["reviewer"], "Claude Code adversarial")


SERVICE = '''\
#!/usr/bin/env python3
import json, os, subprocess, sys
name = os.path.basename(sys.argv[0])
def git(*arguments):
    return subprocess.run(["git", *arguments], capture_output=True, text=True).stdout.strip()
with open(os.environ["FAKE_GH"] + "/" + name + ".jsonl", "a") as log:
    log.write(json.dumps({"arguments": sys.argv[1:], "variables": sorted(os.environ), "folder": os.getcwd(),
                         **({"branch": git("symbolic-ref", "--short", "HEAD"), "head": git("rev-parse", "HEAD"), "url": git("remote", "get-url", "origin"),
                             "status": git("status", "--porcelain"), "refs": git("for-each-ref", "--format=%(refname)")} if name == "greptile" else {})}) + "\\n")
if sys.argv[1] == "usage":
    print(json.dumps(USAGE))
    sys.exit(USED)
ACTION
sys.stderr.write(ERRORS)
print(OUTPUT)
sys.exit(CODE)
'''
FREE = {"type": "status", "phase": "usage", "includedReviews": {"limit": 3, "remaining": 2}, "billingPeriod": {"usageBillingStatus": "active"}}
FINDING = {"type": "finding", "severity": "major", "title": "Empty list", "fileName": "a.txt", "comment": "Divides by zero.", "startLine": 1, "endLine": 2,
           "codegenInstructions": "Fix it.", "suggestions": []}
UNVERIFIED = {"type": "unverified_finding", "fileName": "a.txt", "comment": "Perhaps slow.", "startLine": 1, "endLine": 1}
COMPLETE = {"type": "complete", "status": "review_completed", "outcome": "completed", "findings": 0, "message": "Review completed"}


class Services(RepositoryTest):
    """CodeRabbit and Greptile, simulated."""

    def setUp(self):
        super().setUp()
        self.publish_main({"a.txt": "1"})
        self.start = self.git("rev-parse", "HEAD")
        self.write("a.txt", "2")
        self.commit()
        self.write_home(".ship-request.json", '{"reviews": {"coderabbit": {"enabled": true}, "greptile": {"enabled": true}}}')

    def run_prw(self, *arguments, **options):
        """Reviews the checked-out commit, unless a test names other ones."""
        if arguments[0] == "review" and "--candidate" not in arguments:
            arguments = (*arguments[:2], "--candidate", self.candidate(), *arguments[2:])
        return super().run_prw(*arguments, **options)

    def candidate(self):
        return "...".join(self.git("rev-parse", "origin/main", "HEAD").split())

    def service(self, name, output, usage=FREE, action="", errors="", code=0, usage_code=0):
        text = output if isinstance(output, str) else "\n".join(map(json.dumps, output)) if isinstance(output, list) else json.dumps(output, indent=2)
        program = SERVICE
        for word, value in (("USAGE", repr(usage)), ("USED", str(usage_code)), ("ACTION", action), ("ERRORS", repr(errors)), ("CODE", str(code)), ("OUTPUT", repr(text))):
            program = program.replace(word, value, 1)
        self.program(name, program)

    def calls(self, name):
        path = os.path.join(self.temporary, name + ".jsonl")
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as file:
            return [json.loads(line) for line in file]

    def review(self, **changes):
        finding = {"id": "1", "filePath": "a.txt", "lineStart": 3, "lineEnd": 4, "title": "Timer", "body": "Clear it.", "severity": "P1"}
        return {"id": "r", "status": "COMPLETED", "skipReason": None, "failureReason": None, "tier": "BASE", "billableCredits": 1,
                "result": {"body": "Mostly fine.", "findings": [finding]}, **changes}

    def test_coderabbit(self):
        self.service("coderabbit", ["Tip: install skills", {"type": "heartbeat"}, FINDING, UNVERIFIED, {**COMPLETE, "findings": 1, "unverifiedFindings": 1}])
        answer = self.prw("review", "coderabbit", env={"OPENAI_API_KEY": "fake"})
        self.assertEqual((answer["ran"], answer["usable"], answer["incomplete"]), (True, True, None))
        first, second = answer["result"]
        self.assertEqual((first["file"], first["lines"], first["severity"], first["verified"], first["text"]), ("a.txt", [1, 2], "major", True, "Divides by zero."))
        self.assertFalse(second["verified"])
        usage, call = self.calls("coderabbit")
        self.assertEqual(usage["arguments"], ["usage", "--agent"])
        self.assertEqual(call["arguments"], ["review", "--agent", "--committed", "--fresh", "--base-commit", self.start])
        self.assertNotIn("OPENAI_API_KEY", call["variables"])
        self.assertNotIn("changedConfiguration", answer)

    def test_changed_settings_of_coderabbit_are_named(self):
        self.service("coderabbit", [COMPLETE])
        for name in (".coderabbit.config.ts", ".coderabbit.yaml"):
            self.write(name, "")
            self.commit()
            self.assertIn(name, self.prw("review", "coderabbit")["changedConfiguration"])

    def test_coderabbit_only_sees_what_is_committed(self):
        self.write("AGENTS.md", "Rules.")
        self.write(".coderabbit.yaml", "reviews: {}\n")
        self.commit()
        self.write("AGENTS.md", "Local notes.")
        self.write(".coderabbit.yaml", "reviews: {profile: chill}\n")
        head = self.git("rev-parse", "HEAD")
        self.service("coderabbit", [COMPLETE], action=f'assert (os.listdir("."), git("rev-parse", "HEAD")) == ([".git"], {head!r})')
        self.assertTrue(self.directly("coderabbit")["usable"])
        call = self.calls("coderabbit")[-1]
        self.assertNotIn("-c", call["arguments"])  # that would send a file from the disk
        self.assertFalse(os.path.exists(call["folder"]))
        self.assertEqual(self.git("worktree", "list").count("\n"), 0)

    def test_only_the_named_commits_are_sent(self):
        checked = self.candidate()
        self.write("a.txt", "Of another branch.")
        self.commit()
        self.service("coderabbit", [COMPLETE])
        self.service("greptile", self.review())
        for name in ("coderabbit", "greptile"):
            with self.subTest(name):
                self.assertIn("head changed", self.prw_error("review", name, "--candidate", checked))
                self.assertIn("head changed", self.prw_error("review", name, "--candidate", "origin/main...HEAD"))  # names would always fit
                self.assertIn("needs --candidate", self.prw_error("review", name, "--candidate", ""))
                # Also if another commit is checked out only after that check.
                with self.assertRaisesRegex(AssertionError, "another commit is checked out"):
                    self.directly(name, commit=checked.split("...")[1])
                self.assertEqual(self.calls(name), [])

    def test_changes_with_a_secret_are_only_sent_if_the_user_agrees(self):
        self.service("coderabbit", [COMPLETE])
        self.service("greptile", self.review())
        made_up = "ghp_" + "a1B2" * 9

        def refused(service, name, *arguments):
            before = len(self.calls(service))
            answer = self.prw("review", service, *arguments)
            self.assertEqual((answer["ran"], answer["usable"], answer["result"]), (False, False, None))
            self.assertIn(name, answer["reason"])
            for part in ("ghp_", "IHsibmFt", "c2lnbmF0"):
                self.assertNotIn(part, json.dumps(answer))
            self.assertEqual(len(self.calls(service)), before)
            return re.search(r"--secrets-approved (\w+)", answer["reason"])[1]

        # A service can get all of a changed file: added, unchanged and removed lines, even if only its mode has changed.
        for number, (text, mode) in enumerate(((made_up, 0o644), (made_up + "\n" * 50 + "more\n", 0o644), (made_up + "\n" * 50 + "more\n", 0o755), ("none\n", 0o755))):
            self.git("update-ref", "refs/remotes/origin/main", "HEAD")
            self.write("docs/a b.txt", text)
            os.chmod(os.path.join(self.root, "docs/a b.txt"), mode)
            self.commit()
            for service in ("coderabbit", "greptile"):
                with self.subTest(number, service=service):
                    code = refused(service, "docs/a b.txt")
                    self.assertTrue(self.prw("review", service, "--secrets-approved", code)["ran"])
                    other = {"coderabbit": "greptile", "greptile": "coderabbit"}[service]
                    refused(other, "docs/a b.txt", "--secrets-approved", code)  # the user agreed to one recipient
        # An address can contain a password without a user.
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.write("config.txt", "redis://" + ":made-up" + "@cache.example\n")
        self.commit()
        for service in ("coderabbit", "greptile"):
            with self.subTest("password", service=service):
                refused(service, "config.txt")
        # Some programs write UTF-16.
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        with open(os.path.join(self.root, "export.txt"), "w", encoding="utf-16") as file:
            file.write(made_up)
        self.commit()
        for service in ("coderabbit", "greptile"):
            with self.subTest("UTF-16", service=service):
                refused(service, "export.txt")
        # Keys without a known form are recognized by their name, and the names of files in any capitals.
        for name, text in (("deploy.sh", "export AWS_SECRET_ACCESS_" + "KEY=/" + "aB3/" * 10), ("app.json", '{"api_' + 'key": "' + "aB3x" * 6 + '"}'), ("old/.ENV", "NAME=value")):
            self.git("update-ref", "refs/remotes/origin/main", "HEAD")
            self.write(name, text)
            self.commit()
            for service in ("coderabbit", "greptile"):
                with self.subTest(name, service=service):
                    refused(service, name)
        # Code that only mentions such a name is not one.
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.write("app.py", "api_key = settings.production.api_key_2\ntoken = get_token_for_user_number_1()\npassword: string\n")
        self.commit()
        for service in ("coderabbit", "greptile"):
            with self.subTest("harmless", service=service):
                self.assertTrue(self.prw("review", service)["ran"])
        # A very large file is not searched, because that needs too much memory, so the user decides.
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.write("large.bin", "x" * (21 << 20))
        self.commit()
        for service in ("coderabbit", "greptile"):
            with self.subTest("large", service=service):
                refused(service, "large.bin")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        # The answer of the user counts for these files only. A file can also be suspicious because of its name, which must not show a key.
        self.write(".env", "NAME=value")
        self.write(made_up + ".txt", "")
        claims = "IHsibmFtZSI6Im1hZGUgdXAifQ"
        self.write(".".join(("eyJ" + "hbGciOiJIUzI1NiJ9", claims, "c2lnbmF0dXJl")), "")
        self.commit()
        for service in ("coderabbit", "greptile"):
            with self.subTest(service):
                self.assertNotEqual(refused(service, ".env", "--secrets-approved", code), code)

    def test_a_key_is_recognized_in_every_notation(self):
        # NAME stands for a name of a secret and KEY for a made-up key, so that no other tool takes this file for a leak.
        for text in ("NAME=KEY", "NAME: 'KEY'", 'NAME = "KEY"', "NAME := `KEY`", "NAME => 'KEY'", "x['NAME'] = 'KEY'", "<NAME>KEY</NAME>", '{\\"NAME\\": \\"KEY\\"}', "set('NAME', 'KEY')", "set_NAME('KEY')",
                     "NAME     =       'KEY'", "NAME:\n    'KEY'", "NAME: |\n  KEY", "NAME: >-\n  KEY", "| NAME | KEY |", "login --NAME KEY", "?NAME=KEY&x=1", "?NAME=$X&NAME=KEY", "my_NAME_2=/KEY", "The NAME=KEY. It",
                     "NAME=ab1.KEY.v1", '"Authorization": "Bearer KEY"', '"Authorization": "token ab1.KEY"', '"Authorization": "Bearer  ab1.KEY"', 'curl -H "Authorization: Bearer "KEY""', "AUTHORIZATION=Bearer 'KEY'",
                     "Authorization: Basic KEY", '"Bearer " + "KEY"', "login --NAME \\\n  KEY", "set_NAME('-KEY')", "set('NAME', '+KEY')", '"NAME",KEY', "Authorization: Bearer -KEY", "NAME+='KEY'",
                     "NAME: str = 'KEY'", 'var NAME string = "KEY"', "const NAME: &'static str = \"KEY\"", 'char NAME[] = "KEY"', 'NAME <- "KEY"', '{"name": "NAME", "value": "KEY"}', "- name: NAME\n  value: KEY",
                     "secrets_manager_of_the_production_database_admin_NAME=KEY", "NAME='(KEY'", "NAME = b'KEY'", 'char NAME[64] = "KEY"',
                     "NAME=aB3xaB.0aB3xaB3xaB3xaB", "NAME: aB3xaB.xaB3xaB3xaB3xaB",
                     # A value ends with the quote it starts with.
                     '{"NAME": "ab1\'KEY"}', '{"NAME": "KEY\'words"}', "NAME = 'ab1\"KEY`words'", '{"NAME": "ab1\\"KEY\\"words"}', '{\\"NAME\\": \\"ab1\'KEY\\"}',
                     # A real password can start like a placeholder.
                     '{"NAME": "%KEY"}', "NAME: '$KEY'", 'NAME = "<KEY"', "NAME = '{KEY'", "NAME=%KEY", "NAME=$2b$10$KEY",
                     'NAME_passphrase = "KEY is three words"', 'NAME_passphrase = "it\'s KEY and more words"', 'NAME_passphrase = "7 words of a long one"'):
            for name in ("api_key", "PASSWORD", "clientSecret", "access-token"):
                with self.subTest(text, name=name):
                    changed = text.replace("NAME", name).replace("KEY", "aB3x" * 6)
                    self.assertTrue(contains_secret(changed))
                    self.assertNotRegex(without_secrets(changed), "aB3x|words")
        for text in ("token = get_token_for_user_number_1()", "password=${PASSWORD_FROM_ENVIRONMENT_1}", "token: ${{ secrets.PRODUCTION_TOKEN_1 }}", "'password': '<your-password-here-123456>'", "api_key = settings.production.api_key_2",
                     '"Authorization": "Bearer $TOKEN_FROM_ENVIRONMENT_1"', "def f(token, other_argument_with_number_1): pass", "load_token(configuration_name_v2_long)", "token\nanother_long_name_with_1 = 2", "access_token: string", '"password": "It needs at least 8 characters"',
                     "auth = 'Basic ' + base64.b64encode(credentials)", "f('token')\nanother_long_name_with_1 = 2",
                     "login --token %TOKEN_FROM_ENVIRONMENT_1%", "'token': '%(token_of_the_configuration_1)s'", '"token": "{{token_of_the_configuration_1}}"', "token = '{token_of_the_configuration_1}'",
                     "$token = $tokenOfTheConfiguration1;"):
            with self.subTest(text):
                self.assertFalse(contains_secret(text))
                self.assertEqual(without_secrets(text), text)

    def test_a_password_in_an_address_is_hidden_whatever_it_looks_like(self):
        # The name of a secret in the password, and the = after it, make the rest of the address look like the value.
        host = "db-production-001-us-east-1.example.org:5432/db"
        for password in ("myPassword123=", "token=", "x-api_key=1", "secret:aB3x", "Tr0ub4dor"):
            address = f"postgres://alice:{password}@{host}"
            for text in (address, f'url = "{address}"', f"Remove {address}, please.", f"DATABASE_PASSWORD={address}", f"{address} {address}"):
                with self.subTest(text):
                    self.assertTrue(contains_secret(text))
                    self.assertNotIn(password, without_secrets(text))
        self.assertEqual(without_secrets(f"Remove postgres://alice:myPassword123=@{host} please."),
                         "Remove (hidden, because it looks like a secret) please.")

    def test_a_very_long_value_needs_little_memory(self):
        text = "api_key = '" + "aB3x" * 500_000 + "' # end"
        tracemalloc.start()
        try:
            self.assertEqual(without_secrets(text), "api_key = '(hidden, because it looks like a secret)' # end")
            self.assertLess(tracemalloc.get_traced_memory()[1], 5 * len(text))
        finally:
            tracemalloc.stop()

    def test_nothing_is_sent_if_git_shows_other_contents(self):
        # Git can be told to show another object here. The copy for Greptile would contain the original one.
        blob, other = self.git("rev-parse", "HEAD:a.txt"), self.git("rev-parse", "HEAD~1:a.txt")
        self.git("replace", blob, other)
        self.service("coderabbit", [COMPLETE])
        self.service("greptile", self.review())
        for name in ("coderabbit", "greptile"):
            with self.subTest(name):
                self.assertIn("git replace", self.prw_error("review", name))
                self.assertEqual(self.calls(name), [])

    def test_greptile_does_not_run_if_a_file_name_cannot_be_read(self):
        self.service("greptile", self.review())
        # Not written to the disk, because macOS refuses such a name.
        self.git("update-index", "--add", "--cacheinfo", f"100644,{self.git('rev-parse', 'HEAD:a.txt').strip()},caf\udce9.txt")
        self.git("commit", "-q", "-m", "A name in Latin-1")
        answer = self.directly("greptile")
        self.assertEqual((answer["ran"], answer["usable"]), (False, False))
        self.assertIn("not in UTF-8", answer["reason"])
        self.assertEqual(self.calls("greptile"), [])

    def test_an_approval_needs_a_file_name_that_can_be_read(self):
        # Two names that cannot be read look the same, so an approval could count for the wrong file.
        self.service("coderabbit", [COMPLETE])
        self.write("a.txt", "ghp_" + "a1B2" * 9)
        self.commit()
        self.git("update-index", "--add", "--cacheinfo", f"100644,{self.git('rev-parse', 'HEAD:a.txt').strip()},caf\udce9.txt")
        self.git("commit", "-q", "-m", "A name in Latin-1")
        answer = self.directly("coderabbit")
        self.assertIn("not in UTF-8", answer["reason"])
        self.assertNotIn("--secrets-approved", answer["reason"])
        self.assertEqual(self.calls("coderabbit"), [])

    def test_greptile_gets_the_committed_contents_and_no_filter_runs(self):
        # A filter of the user can start a program that the PR brings, or decrypt a file.
        filtered = os.path.join(self.temporary, "filtered")
        self.git("config", "--global", "filter.own.smudge", f"touch {shlex.quote(filtered)}; echo decrypted")
        self.write(".gitattributes", "*.txt filter=own text eol=crlf\n")
        self.write("a.txt", "encrypted\n")
        self.commit()
        # The template for new repositories can contain links to files of the user, which must stay as they are.
        own = os.path.join(self.temporary, "own-attributes")
        with open(own, "w", encoding="utf-8") as file:
            file.write("*.psd filter=lfs\n")
        os.makedirs(os.path.join(self.temporary, "template", "info"))
        for name in ("attributes", "exclude"):
            os.symlink(own, os.path.join(self.temporary, "template", "info", name))
        self.git("config", "--global", "init.templateDir", os.path.join(self.temporary, "template"))
        self.service("greptile", self.review(), action='assert open("a.txt", "rb").read() == b"encrypted\\n"')
        self.assertTrue(self.prw("review", "greptile")["usable"])
        self.assertEqual(self.calls("greptile")[-1]["status"], "")
        self.assertFalse(os.path.exists(filtered))
        with open(own, encoding="utf-8") as file:
            self.assertEqual(file.read(), "*.psd filter=lfs\n")

    def test_coderabbit_never_costs_money(self):
        used_up = {**FREE, "includedReviews": {"limit": 3, "remaining": 0, "fullCapacityInMs": 3_400_000}}
        unknown = {"type": "status", "phase": "usage", "includedReviews": {"state": "unavailable"}, "billingPeriod": {"usageBillingStatus": "active"}}
        signed_out = {"type": "error", "phase": "auth", "message": "Not signed in"}
        expired = {"type": "action_required", "phase": "usage", "action": "authenticate", "message": "Authentication required"}
        for usage, words in ((used_up, "in 57 minutes"), (unknown, "could cost money"), (signed_out, "Not signed in"), (expired, "Authentication required")):
            with self.subTest(words):
                self.service("coderabbit", [COMPLETE], usage=usage)
                answer = self.prw("review", "coderabbit")
                self.assertEqual((answer["ran"], answer["usable"], answer["result"]), (False, False, None))
                self.assertIn(words, answer["reason"])
        for included in ({"remaining": "3"}, {"remaining": True}, {"remaining": 0, "fullCapacityInMs": "soon"}, [], None):
            with self.subTest(included=included):
                self.service("coderabbit", [COMPLETE], usage={**FREE, "includedReviews": included})
                self.assertFalse(self.prw("review", "coderabbit")["ran"])
        self.service("coderabbit", [COMPLETE], usage={**FREE, "includedReviews": None, "billingPeriod": "unknown"})
        self.assertIn("could cost money", self.prw("review", "coderabbit")["reason"])
        self.service("coderabbit", [COMPLETE], usage_code=1)
        self.assertIn("exit code 1", self.prw("review", "coderabbit")["reason"])
        self.assertTrue(all(call["arguments"][0] == "usage" for call in self.calls("coderabbit")))
        # Without usage billing nothing can be charged, even if the number of reviews is not known.
        self.service("coderabbit", [COMPLETE], usage={**unknown, "billingPeriod": {"usageBillingStatus": "inactive"}})
        self.assertTrue(self.prw("review", "coderabbit")["ran"])
        self.assertFalse(any("--use-credits" in call["arguments"] for call in self.calls("coderabbit")))

    def test_coderabbit_failures_are_not_reported_as_no_findings(self):
        skipped = {"type": "complete", "status": "review_skipped", "findings": 0, "message": "No committed changes detected"}
        for output, code, words in (([skipped], 0, "reviewed nothing"), ([{"type": "error", "message": "Too many files"}], 1, "Too many files"),
                                    ([], 0, "no result"), ([{**COMPLETE, "outcome": "failed"}], 0, "failed"), ([COMPLETE], 1, "exit code 1"),
                                    ([{**COMPLETE, "type": "error", "message": "Contradictory"}], 0, "Contradictory"),
                                    ([{"type": "action_required", "message": "$3"}], 0, "charge"),
                                    # Something that cannot be read must not pass as a review without findings.
                                    ([{**COMPLETE, "findings": []}], 0, "how many findings"), ([{**COMPLETE, "findings": True}], 0, "how many findings"),
                                    ([{key: value for key, value in COMPLETE.items() if key != "findings"}], 0, "how many findings"),
                                    ([{**COMPLETE, "unverifiedFindings": "1"}], 0, "how many findings"),
                                    ([{"type": "finding"}, {**COMPLETE, "findings": 1}], 0, "0 of 1"),
                                    ([{**FINDING, "comment": ["x"], "codegenInstructions": None}, {**COMPLETE, "findings": 1}], 0, "0 of 1"),
                                    ([{**FINDING, "comment": " ", "codegenInstructions": "\n"}, {**COMPLETE, "findings": 1}], 0, "0 of 1"),
                                    ([{"type": "unverified_finding", "fileName": "a.txt"}, COMPLETE], 0, "1 message of CodeRabbit could not be read"),
                                    ('{"type": "unverified_finding", "comm\n' + json.dumps(COMPLETE), 0, "1 message of CodeRabbit could not be read")):
            with self.subTest(words):
                self.service("coderabbit", output, code=code)
                answer = self.prw("review", "coderabbit")
                self.assertEqual((answer["ran"], answer["usable"], answer["result"]), (False, False, None))
                self.assertIn(words, answer["reason"])

    def test_an_incomplete_coderabbit_review_keeps_its_findings(self):
        for output, code, words in (([FINDING, {**COMPLETE, "findings": 1, "unreviewedFileCount": 2}], 0, "2 files left out"),
                                    ([FINDING, {**COMPLETE, "findings": 1, "excludedBinaryFiles": ["logo.png"]}], 0, "logo.png"),
                                    ([FINDING, {"type": "error", "message": "Connection lost"}], 1, "Connection lost"),
                                    ([{**COMPLETE, "outcome": "partial", "message": "Stopped early"}], 0, "Stopped early"),
                                    ([FINDING, {**COMPLETE, "findings": 2}], 0, "1 of 2"),
                                    ([FINDING, {**COMPLETE, "findings": None}], 0, "how many findings"),
                                    ([FINDING, {**COMPLETE, "findings": 1, "unverifiedFindings": 1}], 0, "0 of 1 unconfirmed")):
            with self.subTest(words):
                self.service("coderabbit", output, code=code)
                answer = self.prw("review", "coderabbit")
                self.assertEqual((answer["ran"], len(answer["result"])), (True, output.count(FINDING)))
                self.assertIn(words, answer["incomplete"])

    def test_a_finding_can_contain_any_character(self):
        # JSON allows these inside of a text, but Python's splitlines() ends a line at them.
        for variables, ascii_only in (({"PYTHONUTF8": "1"}, False), ({"PYTHONIOENCODING": "ascii"}, True)):  # also where the output knows few characters
            with self.subTest(variables):
                text = json.dumps({**FINDING, "comment": "One\u2028two\x85three"}, ensure_ascii=ascii_only)
                self.service("coderabbit", text + "\n" + json.dumps({**COMPLETE, "findings": 1}))
                answer = self.prw("review", "coderabbit", env=variables)
                self.assertEqual((answer["incomplete"], answer["result"][0]["text"]), (None, "One\u2028two\x85three"))

    def test_greptile(self):
        self.service("greptile", self.review(), errors="Reviewing\nwarning: --include entry matched no changed file: x\n")
        answer = self.prw("review", "greptile", env={"ANTHROPIC_API_KEY": "fake"})
        self.assertEqual((answer["ran"], answer["usable"], answer["incomplete"], answer["tier"], answer["credits"]), (True, True, None, "BASE", 1))
        self.assertEqual(answer["result"], [{"severity": "P1", "verified": True, "file": "a.txt", "lines": [3, 4], "title": "Timer", "text": "Clear it.", "suggestions": []}])
        self.assertEqual((answer["summary"], answer["warnings"]), ("Mostly fine.", ["--include entry matched no changed file: x"]))
        call = self.calls("greptile")[0]
        self.assertEqual(call["arguments"], ["review", "--json", "--target-branch", self.start])
        self.assertIn("GREPTILE_NO_AUTO_INSTALL", call["variables"])
        self.assertNotIn("ANTHROPIC_API_KEY", call["variables"])
        self.prw("review", "greptile", "--", "--set", "reviews.greptile.tier=plus")
        self.assertEqual(self.calls("greptile")[1]["arguments"][-2:], ["--tier", "PLUS"])

    def test_greptile_names_files_it_did_not_send(self):
        self.service("greptile", self.review(result={"body": "", "findings": []}), errors="warning: 1 possibly sensitive file found: .env. Include it with --include\n")
        answer = self.directly("greptile")
        self.assertEqual((answer["ran"], answer["result"]), (True, []))
        self.assertIn(".env", answer["incomplete"])
        self.service("greptile", self.review(result={"body": "", "findings": []}), errors="warning: 1 binary file not included in the review\n")
        self.assertIn("1 binary file", self.directly("greptile")["incomplete"])
        self.service("greptile", self.review(result={"body": "", "findings": []}), errors="warning: 1 possibly sensitive file found: -----BEGIN " + "PRIVATE KEY-----\n")
        self.assertTrue(self.directly("greptile")["incomplete"])
        # Greptile says nothing about committed files that git would ignore.
        for name in ("notes.log", "own.txt", "global.txt"):
            self.write(name, "Forced.")
        self.write(".gitignore", "*.log\n")
        self.write(".git/info/exclude", "own.txt\n")
        self.write(".git/excludes", "global.txt\n")
        self.git("config", "core.excludesFile", ".git/excludes")
        self.git("add", "--force", "notes.log", "own.txt", "global.txt")
        self.commit()
        self.service("greptile", self.review())
        self.assertEqual(self.directly("greptile")["incomplete"], "files that git ignores: global.txt, notes.log, own.txt")
        # Git can be set to ignore more here than in the copy.
        self.write(".gitignore", "*.LOG\n")
        self.commit()
        self.git("config", "core.ignoreCase", "false")
        self.assertNotIn("notes.log", self.directly("greptile")["incomplete"])
        self.git("config", "core.ignoreCase", "true")
        self.assertIn("notes.log", self.directly("greptile")["incomplete"])
        self.write(".gitignore", "*.LOG\na.txt\n")
        count = len(self.calls("greptile"))
        self.assertIn("a.txt", self.directly("greptile")["reason"])
        self.assertEqual(len(self.calls("greptile")), count)
        self.git("checkout", "-q", ".")
        # Somebody changes the exclusions, for example with another branch, while Greptile is starting.
        self.git("rm", "-q", "--cached", ".gitignore", "notes.log", "own.txt")
        self.commit()
        change = f'open({os.path.join(self.root, ".git", "excludes")!r}, "w").close()'
        self.service("greptile", self.review(), action=change + '; assert git("check-ignore", "--no-index", "global.txt") == "global.txt"')
        self.assertIsNone(self.directly("greptile")["reason"])
        # If git cannot tell, Greptile would send all of them.
        self.write(":(glob)file", "")
        self.git("--literal-pathspecs", "add", "-A")
        self.git("commit", "-q", "-m", "change")
        count = len(self.calls("greptile"))
        self.assertIn("which files are ignored", self.directly("greptile")["reason"])
        self.assertEqual(len(self.calls("greptile")), count)

    def test_greptile_works_in_a_worktree_of_a_shallow_repository(self):
        self.commit("second")
        self.git("push", "-q", "origin", "feature")
        shallow, tree = os.path.join(self.temporary, "shallow"), os.path.join(self.temporary, "tree")
        self.git("clone", "-q", "--depth", "2", "--no-single-branch", "file://" + os.path.join(self.temporary, "remote.git"), shallow, cwd=self.temporary)
        self.git("worktree", "add", "-q", "-b", "own", tree, "origin/feature~1", cwd=shallow)
        self.git("update-ref", "refs/remotes/origin/main", "origin/feature~1", cwd=shallow)
        self.git("commit", "-q", "--allow-empty", "-m", "third", cwd=tree)
        self.service("greptile", self.review(), action='assert len(git("log", "--format=%H").splitlines()) == 2, git("log")')
        self.root = tree
        self.assertIsNone(self.prw("review", "greptile", "--base", "main")["reason"])

    def test_greptile_reviews_a_copy_that_nobody_can_change(self):
        self.service("greptile", self.review())
        head = self.git("rev-parse", "HEAD")
        self.git("config", "--global", "clone.defaultRemoteName", "other")
        self.write("a.txt", "Not committed.")
        self.assertTrue(self.directly("greptile")["usable"])
        call = self.calls("greptile")[-1]
        self.assertNotEqual(os.path.realpath(call["folder"]), os.path.realpath(self.root))
        self.assertFalse(os.path.exists(call["folder"]))
        self.assertEqual((call["branch"], call["head"], call["url"], call["status"]), ("feature", head, self.git("remote", "get-url", "origin"), ""))
        # A git hook, for example, starts programs with variables that point to its repository.
        config = self.read(".git/config")
        variables = {"GIT_DIR": os.path.join(self.root, ".git"), "GIT_WORK_TREE": self.root, "GIT_INDEX_FILE": os.path.join(self.root, ".git", "index")}
        for name in ("greptile", "coderabbit"):
            self.service(name, self.review() if name == "greptile" else [COMPLETE])
            answer = self.directly(name, **variables)
            self.assertEqual((answer["reason"], answer["problem"]), (None, None))
            self.assertFalse(set(variables) & set(self.calls(name)[-1]["variables"]))
        self.assertEqual((self.read(".git/config"), self.git("status", "--porcelain")), (config, "M a.txt"))
        self.assertEqual((self.calls("greptile")[-1]["head"], self.calls("greptile")[-1]["status"]), (head, ""))
        self.assertEqual(self.calls("greptile")[-1]["refs"], "refs/heads/feature")
        # The branch can use another remote than origin.
        self.git("remote", "add", "fork", "https://user:password@example.com/me/fork.git")
        self.git("config", "branch.feature.remote", "fork")
        self.directly("greptile")
        self.assertEqual(self.calls("greptile")[-1]["url"], "https://example.com/me/fork.git")
        # Somebody checks out another branch while Greptile is starting.
        self.git("checkout", "-q", ".")
        self.service("greptile", self.review(), action=f'subprocess.run(["git", "-C", {self.root!r}, "switch", "-q", "main"]); assert git("rev-parse", "HEAD") == {head!r}')
        self.assertIn("changed the commit or branch", self.directly("greptile")["problem"])
        self.git("switch", "-q", "--detach", "feature")
        count = len(self.calls("greptile"))
        self.assertIn("needs a branch", self.directly("greptile")["reason"])
        self.assertEqual(len(self.calls("greptile")), count)

    def test_greptile_failures_are_not_reported_as_no_findings(self):
        for output, code, words in ((self.review(status="SKIPPED", skipReason="CREDITS_EXHAUSTED", result=None), 1, "CREDITS_EXHAUSTED"),
                                    (self.review(status="FAILED", failureReason="INTERNAL", result=None), 1, "INTERNAL"),
                                    ("", 1, "not signed in"), (self.review(result=None), 0, "failed"), ("[]", 0, "failed"),
                                    (self.review(), 1, "exit code 1"), (self.review(result={}), 0, "exit code 0"),
                                    (self.review(result={"body": "Fine.", "findings": [None]}), 0, "No finding of Greptile could be read"),
                                    (self.review(result={"body": "Fine.", "findings": [{"title": "No text"}, {"body": " \n"}]}), 0, "No finding of Greptile could be read")):
            with self.subTest(words):
                self.service("greptile", output, code=code, errors="error: not signed in.")
                answer = self.prw("review", "greptile")
                self.assertEqual((answer["ran"], answer["usable"], answer["result"]), (False, False, None))
                self.assertIn(words, answer["reason"])

    def test_one_unreadable_finding_of_greptile_does_not_hide_the_others(self):
        review = self.review()
        review["result"]["findings"].append(None)
        self.service("greptile", review)
        answer = self.prw("review", "greptile")
        self.assertEqual((answer["usable"], len(answer["result"]), answer["credits"]), (True, 1, 1))
        self.assertIn("1 finding of Greptile could not be read", answer["incomplete"])

    def directly(self, name, minutes=1, commit=None, first="pass", **env):
        """Call the reviewer in a process of its own: the settings allow no timeout below a minute, and all tests share one environment."""
        code = "import json, sys; sys.path.insert(0, sys.argv[1]); from prw_lib import reviewers; " + first + \
               "; print(json.dumps(getattr(reviewers, sys.argv[2])(sys.argv[3], 'origin/main', sys.argv[5], timeout_minutes=float(sys.argv[4]))))"
        result = subprocess.run([sys.executable, "-B", "-c", code, SCRIPTS, name, self.root, str(minutes), commit or self.git("rev-parse", "HEAD")], env={**self.env, **env}, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_missing_slow_or_editing_services_are_not_used(self):
        # Only git, because a real service could be installed next to it.
        only_git = os.path.join(self.temporary, "only-git")
        os.makedirs(only_git)
        with open(os.path.join(only_git, "git"), "w", encoding="utf-8") as file:
            file.write(f'#!/bin/sh\nexec {shlex.quote(shutil.which("git"))} "$@"\n')
        os.chmod(file.name, 0o755)
        for name in ("coderabbit", "greptile"):
            with self.subTest(name):
                self.service(name, [COMPLETE] if name == "coderabbit" else self.review(), action=f'open({os.path.join(self.root, "a.txt")!r}, "w").write("x")')
                self.assertIn("Files changed", self.directly(name)["problem"])
                self.git("checkout", "-q", ".")
                self.service(name, "", action="import time; time.sleep(60)")
                self.assertIn("did not finish in time", self.directly(name, 0.1)["reason"])
                self.assertIn("cannot start", self.directly(name, PATH=only_git)["reason"])

    def test_a_complete_review_counts_even_if_the_service_does_not_end(self):
        # It can have cost something. Without findings, nothing else shows that it is complete.
        hang = "import atexit, functools, time; print = functools.partial(print, flush=True); atexit.register(time.sleep, 60)"
        for name, output, found in (("coderabbit", [FINDING, {**COMPLETE, "findings": 1}], 1), ("coderabbit", [COMPLETE], 0),
                                    ("greptile", self.review(), 1), ("greptile", self.review(result={"body": "Fine.", "findings": []}), 0)):
            with self.subTest(name, found=found):
                self.service(name, output, action=hang)
                answer = self.directly(name, 0.1)
                self.assertEqual((answer["usable"], answer["incomplete"]), (True, None), answer["reason"])
                self.assertEqual(len(answer["result"]), found)

    @unittest.skipIf(os.name == "nt", "the hooks are shell scripts")
    def test_no_hook_of_the_pr_runs(self):
        ran = os.path.join(self.temporary, "hook-ran")
        for hook in ("reference-transaction", "post-index-change", "post-checkout"):
            self.write(f".githooks/{hook}", f"#!/bin/sh\ntouch '{ran}'\n")
            os.chmod(os.path.join(self.root, ".githooks", hook), 0o755)
        self.commit()
        self.git("config", "core.hooksPath", ".githooks")
        self.git("config", "core.fsmonitor", ".githooks/post-checkout")
        if os.path.exists(ran):
            os.unlink(ran)  # by the Git commands of this test
        self.service("coderabbit", [COMPLETE], action='git("update-ref", "refs/own", "HEAD")')
        self.service("greptile", self.review())
        for name in ("coderabbit", "greptile"):
            with self.subTest(name):
                # `git -c` passes its settings on like this.
                for passed_on in ({}, {"GIT_CONFIG_PARAMETERS": "'core.hooksPath=.githooks' 'core.fsmonitor=.githooks/post-checkout'"}):
                    os.utime(os.path.join(self.root, "a.txt"))  # git status updates its index
                    self.assertTrue(self.prw("review", name, env=passed_on)["usable"])
                    self.assertFalse(os.path.exists(ran))

    def test_no_answer_shows_a_secret(self):
        # A service, git or a file name can contain one, also where the user agreed to send it.
        made_up = "ghp_" + "a1B2" * 9
        self.write(made_up + ".log", "Forced.")
        self.write(".gitignore", "*.log\n")
        self.git("add", "--force", "-A")
        self.git("commit", "-q", "-m", "change")
        assigned = "client_" + "secret = " + "aB3/" * 6 + "$end"
        finding = {**FINDING, "comment": f"Remove {made_up}, please.", "suggestions": [assigned]}
        for errors, code in ((f"warning: 1 possibly sensitive file found: {made_up}\n", 0), (made_up + " " * 470 + "end", 1)):  # the second one is cut in the middle
            self.service("coderabbit", [finding, {**COMPLETE, "findings": 1}] if not code else "", errors=errors, code=code)
            self.service("greptile", self.review(result={"body": made_up, "findings": [{"body": f"Remove {made_up}, please."}]}), errors=errors, code=code)
            for name in ("coderabbit", "greptile"):
                with self.subTest(name, code=code):
                    approval = re.search(r"--secrets-approved (\w+)", self.prw("review", name)["reason"])[1]
                    answer = self.prw("review", name, "--secrets-approved", approval)
                    self.assertEqual(answer["ran"], not code)
                    self.assertNotIn("a1B2a1B2", json.dumps(answer))
                    self.assertNotRegex(json.dumps(answer), r"aB3/|\$end")
                    if not code:
                        self.assertRegex(answer["result"][0]["text"], r"^Remove \(.*\) please\.$")
        self.write(".gitignore", "*.txt\n*.log\n")
        self.git("mv", made_up + ".log", made_up + ".txt")
        self.git("add", "--force", "-A")
        self.git("commit", "-q", "-m", "change")
        self.git("config", "core.excludesFile", os.path.join(self.root, ".gitignore"))
        approval = re.search(r"--secrets-approved (\w+)", self.prw("review", "greptile")["reason"])[1]
        self.assertNotIn("a1B2a1B2", json.dumps(self.prw("review", "greptile", "--secrets-approved", approval)))
        # The error of Git contains the name of a file that is too long for the disk.
        self.git("update-index", "--add", "--cacheinfo", f"100644,{self.git('rev-parse', 'HEAD:a.txt').strip()},{made_up + 'x' * 250}")
        self.git("commit", "-q", "-m", "A long name")
        approval = re.search(r"--secrets-approved (\w+)", self.prw("review", "greptile")["reason"])[1]
        error = self.prw_error("review", "greptile", "--secrets-approved", approval)
        self.assertRegex(error, r"\(hidden, .*File name too long")
        self.assertNotIn("a1B2a1B2", error)

    @unittest.skipIf(os.name == "nt", "simulated in test_windows.py")
    def test_nothing_that_a_service_started_goes_on(self):
        late = os.path.join(self.temporary, "late")
        child = f'subprocess.Popen(["/bin/sh", "-c", "sleep 2; touch {late}"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)'
        self.service("coderabbit", [COMPLETE], action=child)
        self.service("greptile", self.review(), action=child)
        for name in ("coderabbit", "greptile"):
            with self.subTest(name):
                self.assertTrue(self.prw("review", name)["ran"])
        time.sleep(2.5)
        self.assertFalse(os.path.exists(late))

    def test_asking_for_the_included_reviews_counts_as_review_time(self):
        self.program("coderabbit", "#!/bin/sh\nsleep 50\n")
        started = time.monotonic()
        self.assertFalse(self.directly("coderabbit", 0.05)["ran"])
        self.assertLess(time.monotonic() - started, 30)

    def test_preparing_a_review_ends_with_its_time(self):
        for number in range(10):
            self.write(f"{number}.txt", str(number))
        self.commit()
        log = os.path.join(self.temporary, "git.log")
        self.program("git", f"""#!/bin/sh
echo "$1" >> {shlex.quote(log)}
case "$1" in cat-file) sleep 2;; esac
exec {shlex.quote(shutil.which("git"))} "$@"
""")
        for name in ("coderabbit", "greptile"):
            with self.subTest(name):
                self.assertIn("prepared in time", self.directly(name, 0.05)["reason"])
                with open(log, encoding="utf-8") as file:
                    called = file.read().split()
                self.assertLess(called.count("cat-file"), 8)
                self.assertNotIn("clone", called)
                os.remove(log)

    def test_a_slow_git_ends_with_the_review_time(self):
        self.service("coderabbit", [COMPLETE])
        self.service("greptile", self.review())
        for name, command in (("coderabbit", "worktree"), ("greptile", "check-ignore"), ("coderabbit", "merge-base"), ("greptile", "diff")):
            self.program("git", f"""#!/bin/sh
case "$1 $2" in {command}*remove) ;; {command}*) sleep 25;; esac
exec {shlex.quote(shutil.which("git"))} "$@"
""")
            with self.subTest(name, command=command):
                started = time.monotonic()
                self.assertIn("prepared in time", self.directly(name, 0.05)["reason"])
                self.assertLess(time.monotonic() - started, 20)
        self.assertEqual([call for call in self.calls("coderabbit") + self.calls("greptile") if call["arguments"][0] == "review"], [])

    def test_a_review_is_kept_if_the_repository_cannot_be_read_afterwards(self):
        broken = os.path.join(self.temporary, "broken")
        self.program("git", f"""#!/bin/sh
[ -e {shlex.quote(broken)} ] && [ "$1" = ls-files ] && exit 128
exec {shlex.quote(shutil.which("git"))} "$@"
""")
        for name, output in (("coderabbit", [FINDING, {**COMPLETE, "findings": 1}]), ("greptile", self.review())):
            with self.subTest(name):
                self.service(name, output, action=f'open({broken!r}, "w").close()')
                answer = self.prw("review", name)
                self.assertEqual((answer["ran"], len(answer["result"]), answer["usable"]), (True, 1, False))
                self.assertIn("cannot be checked", answer["problem"])
                os.remove(broken)

    def test_a_review_is_kept_if_the_current_folder_is_gone(self):
        folder = os.path.join(self.root, "folder")
        self.service("coderabbit", [FINDING, {**COMPLETE, "findings": 1}], action=f"import os; os.rmdir({folder!r})")
        self.service("greptile", self.review(), action=f"import os; os.rmdir({folder!r})")
        for name in ("coderabbit", "greptile"):
            with self.subTest(name):
                os.mkdir(folder)
                answer = self.prw("review", name, cwd=folder)
                self.assertEqual((answer["problem"], len(answer["result"]), answer["usable"]), (None, 1, True))

    @unittest.skipIf(os.name == "nt", "Windows does not move or remove a folder that a program uses")
    def test_a_review_is_kept_if_the_repository_is_moved_or_removed(self):
        moved = os.path.join(self.temporary, "moved")
        for action in (f"import os; os.rename({self.root!r}, {moved!r})", f"import shutil; shutil.copytree({self.root!r}, {moved!r}); shutil.rmtree({self.root!r})"):
            self.service("coderabbit", [FINDING, {**COMPLETE, "findings": 1}], action=action)
            self.service("greptile", self.review(), action=action)
            for name in ("coderabbit", "greptile"):
                with self.subTest(name, action=action):
                    try:
                        answer = self.prw("review", name)
                    finally:
                        os.rename(moved, self.root)
                    self.assertEqual((answer["ran"], len(answer["result"]), answer["usable"]), (True, 1, False))
                    self.assertIn("cannot be checked", answer["problem"])

    def test_a_review_is_kept_if_its_folder_cannot_be_removed(self):
        first = "import tempfile; tempfile.TemporaryDirectory.cleanup = lambda folder: open('/nowhere/at/all')"
        self.service("coderabbit", [FINDING, {**COMPLETE, "findings": 1}])
        self.service("greptile", self.review())
        for name in ("coderabbit", "greptile"):
            with self.subTest(name):
                answer = self.directly(name, first=first, TMPDIR=self.temporary)
                self.assertEqual((len(answer["result"]), answer["usable"]), (1, True))

    def test_looking_for_programs_counts_as_review_time(self):
        first = "import time; find = reviewers.service_environment; reviewers.service_environment = lambda root: time.sleep(2) or find(root)"
        self.service("coderabbit", [COMPLETE])
        self.service("greptile", self.review())
        for name in ("coderabbit", "greptile"):
            with self.subTest(name):
                self.assertIn("prepared in time", self.directly(name, 0.03, first=first)["reason"])
                self.assertEqual(self.calls(name), [])

    def test_loading_the_settings_ends_with_the_review_time(self):
        self.program("git", f"""#!/bin/sh
case "$1" in show) sleep 25;; esac
exec {shlex.quote(shutil.which("git"))} "$@"
""")
        started = time.monotonic()
        self.assertIn("time", self.prw_error("review", "greptile", "--remaining", "3"))
        self.assertLess(time.monotonic() - started, 20)

    def test_time_counts_from_the_start_of_the_call(self):
        self.service("coderabbit", [COMPLETE])
        self.service("greptile", self.review())
        self.program("git", f"""#!/bin/sh
case "$1" in status) sleep 2;; esac
exec {shlex.quote(shutil.which("git"))} "$@"
""")
        for name in ("coderabbit", "greptile"):
            with self.subTest(name):
                self.assertRegex(self.prw_error("review", name, "--remaining", "2"), "in time|No time|No review time")
                self.assertEqual(self.calls(name), [])

    def test_no_review_starts_if_the_settings_of_the_target_cannot_be_read(self):
        # They could turn off a service that the user has turned on for all repositories.
        self.git("switch", "-q", "main")
        self.write(".ship-request.json", '{"reviews": {"coderabbit": {"enabled": false}, "greptile": {"enabled": false}}}')
        self.commit()
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "feature")
        self.service("coderabbit", [COMPLETE])
        self.service("greptile", self.review())
        blob = self.git("rev-parse", "origin/main:.ship-request.json")
        for damaged, words in ((False, "turned off"), (True, "cannot be read")):
            if damaged:
                os.remove(os.path.join(self.root, ".git", "objects", blob[:2], blob[2:]))
            for name in ("coderabbit", "greptile"):
                with self.subTest(name, damaged=damaged):
                    self.assertIn(words, self.prw_error("review", name))
                    self.assertEqual(self.calls(name), [])

    def test_no_review_starts_after_its_time(self):
        # Preparing it takes time too, and a started review could cost credits even if it is stopped here.
        self.service("coderabbit", [COMPLETE])
        self.service("greptile", self.review())
        self.program("git", f"""#!/bin/sh
case "$1 $2" in clone*|"worktree add") sleep 1.5;; esac
exec {shlex.quote(shutil.which("git"))} "$@"
""")
        for name in ("coderabbit", "greptile"):
            with self.subTest(name):
                answer = self.directly(name, 0.02)
                self.assertEqual((answer["ran"], answer["usable"]), (False, False))
                self.assertIn("time", answer["reason"])
                self.assertEqual([call for call in self.calls(name) if call["arguments"][0] == "review"], [])

    def test_a_review_is_kept_if_the_target_moves_meanwhile(self):
        # It can have cost something, so its answer is shown, but it does not count.
        moved = self.git("commit-tree", "HEAD^{tree}", "-m", "of somebody else", "-p", "origin/main")
        action = f'import subprocess; subprocess.run(["git", "-C", {self.root!r}, "update-ref", "refs/remotes/origin/main", {moved!r}], check=True)'
        for name, output in (("coderabbit", [FINDING, {**COMPLETE, "findings": 1}]), ("greptile", self.review())):
            with self.subTest(name):
                self.git("update-ref", "refs/remotes/origin/main", self.start)
                self.service(name, output, action=action)
                answer = self.prw("review", name)
                self.assertEqual((len(answer["result"]), answer["usable"]), (1, False))
                self.assertIn("target or head changed", answer["problem"])

    def test_a_review_that_takes_too_long_keeps_what_it_said(self):
        # In sh, which starts fast enough to say something before the short timeout.
        self.program("coderabbit", f"#!/bin/sh\n[ $1 = usage ] && echo '{json.dumps(FREE)}' && exit\necho '{json.dumps(FINDING)}'\nsleep 60\n")
        answer = self.directly("coderabbit", 0.1)
        self.assertEqual((answer["ran"], [item["title"] for item in answer["result"]]), (True, ["Empty list"]))
        self.assertIn("did not finish in time", answer["incomplete"])
        # Greptile goes on with the review, and says how to fetch it without paying for a second one.
        self.program("greptile", "#!/bin/sh\necho 'Fetch it with: greptile review show 7' >&2\nsleep 60\n")
        answer = self.directly("greptile", 0.1)
        self.assertEqual((answer["ran"], answer["result"]), (False, None))
        self.assertIn("greptile review show 7", answer["reason"])

    def test_only_what_the_branch_added_is_reviewed(self):
        self.git("switch", "-q", "main")
        self.write("b.txt", "of somebody else")
        self.commit()
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "feature")
        self.service("coderabbit", [COMPLETE])
        self.service("greptile", self.review())
        for name, option in (("coderabbit", "--base-commit"), ("greptile", "--target-branch")):
            with self.subTest(name):
                self.prw("review", name)
                arguments = self.calls(name)[-1]["arguments"]
                self.assertEqual(arguments[arguments.index(option) + 1], self.start)
        self.git("switch", "-q", "--orphan", "unrelated")
        self.commit()
        for name in ("coderabbit", "greptile"):
            with self.subTest(name):
                self.assertIn("no common commit", self.prw_error("review", name))

    def test_a_pr_cannot_replace_the_program_of_a_service(self):
        for name in ("coderabbit", "greptile"):
            self.service(name, [COMPLETE] if name == "coderabbit" else self.review())
            self.write("tools/" + name, "#!/bin/sh\necho started >> " + os.path.join(self.temporary, "replaced") + "\n", executable=True)
        # It could also bring a git that hides what a service would get.
        self.write("tools/git", "#!/bin/sh\necho started >> " + os.path.join(self.temporary, "replaced") + "\n", executable=True)
        self.commit()
        # Or a link to another program, which then starts one of the PR.
        os.mkdir(os.path.join(self.root, "links"))
        os.symlink(shutil.which("env"), os.path.join(self.root, "links", "git"))
        self.commit()
        # A link in another folder can lead into the repository, for example after `npm link`.
        linked = os.path.join(self.temporary, "linked")
        os.mkdir(linked)
        for name in ("coderabbit", "greptile", "git"):  # the services start git too
            os.symlink(os.path.join(self.root, "tools", name), os.path.join(linked, name))
        folders = ["tools", os.path.join(self.root, "tools"), os.path.join(self.root, "links"), linked]
        capitals = os.path.join(os.path.dirname(self.root), os.path.basename(self.root).upper(), "tools")
        if os.path.exists(capitals):  # where capitals make no difference, one folder has several names
            folders.append(capitals)
            os.mkdir(os.path.join(self.temporary, "linked2"))
            for name in ("coderabbit", "greptile"):
                os.symlink(os.path.join(capitals, name), os.path.join(self.temporary, "linked2", name))
            folders.append(os.path.join(self.temporary, "linked2"))
        for folder in folders:
            for name in ("coderabbit", "greptile"):
                with self.subTest(folder, name=name):
                    self.assertTrue(self.prw("review", name, env={"PATH": folder + os.pathsep + os.pathsep + self.env["PATH"]})["ran"])
                    self.prw("dependencies", "--harness", "claude", "--no-github", "--", f"--{name}", env={"PATH": folder + os.pathsep + os.pathsep + self.env["PATH"]})
        self.assertFalse(os.path.exists(os.path.join(self.temporary, "replaced")))

    def test_nothing_starts_that_this_call_turns_off(self):
        self.service("coderabbit", [COMPLETE])
        self.service("greptile", self.review())
        for name in ("coderabbit", "greptile"):
            for flags, words in (([f"--no-{name}"], "turned off"), (["--quick"], "turned off"), (["--dry-run"], "--dry-run"),
                                 ([f"--{name}", "--dry-run"], "--dry-run")):
                with self.subTest(name + " ".join(flags)):
                    self.assertIn(words, self.prw_error("review", name, "--", *flags))
            self.assertEqual(self.calls(name), [])
            for flags in ([f"--{name}"], ["--set", f'reviews.{name}={{"enabled": true}}'], ["--set", f'reviews={{"{name}": {{"enabled": true}}}}']):
                with self.subTest(name + " ".join(flags)):
                    self.assertTrue(self.prw("review", name, "--", "--quick", *flags)["ran"])
            # Another setting of the service does not turn it on.
            self.assertIn("turned off", self.prw_error("review", name, "--", "--quick", "--set", f'reviews.{name}={{"timeoutMinutes": 5}}'))
        self.write_home(".ship-request.json", "{}")
        self.assertIn("turned off", self.prw_error("review", "greptile"))

    def test_only_prep_pr_uses_them(self):
        for name in ("coderabbit", "greptile"):
            self.assertIn("cannot be limited to the merge patch", self.prw_error("review", name, "--skill", "merge-pr"))
            self.assertIn("turned off", self.prw_error("review", name, "--skill", "document-pr"))


if __name__ == "__main__":
    unittest.main()

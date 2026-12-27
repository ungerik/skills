"""Simulate harness worker events and verify the installed review scheduler."""
import json
import os
import unittest

from helpers import RepositoryTest
from prw_lib import flags, scheduling, settings
from prw_lib.util import Problem


def selection(*arguments, skill="prep-pr", harness="codex", **options):
    invocation = flags.parse(skill, list(arguments))
    overrides, _ = settings._override_tree(invocation["overrides"])
    reviews = scheduling.effective_reviews(settings.merge(settings.defaults(), overrides), invocation)
    return reviews, *scheduling.select(reviews, invocation, harness, **options)


class Selection(unittest.TestCase):
    def test_schedule_does_not_change_coverage(self):
        for args in ([], ["--parallel"], ["--parallel", "1"], ["--sequential"]):
            reviews, jobs, writer, skipped = selection(*args)
            self.assertEqual(list(jobs), ["gstackReview", "standards", "spec", "audit"])
            self.assertTrue(writer["codeReview"])
            self.assertEqual(skipped, {})
            self.assertEqual(len(scheduling.refill(reviews, jobs)["start"]), 1 if args and args != ["--parallel"] else 4)
        for args in (["--no-fix"], ["--set", "reviews.claudeCodeReview.fix=false"]):
            _, jobs, writer, skipped = selection(*args, spec=False)
            self.assertIsNone(writer)
            self.assertIn("code-review", jobs)
            self.assertIn("spec", skipped)

    def test_review_services_only_look_once_at_the_complete_branch(self):
        self.assertFalse({"coderabbit", "greptile"} & selection()[1].keys())
        for args in (["--coderabbit", "--greptile"], ["--quick", "--coderabbit", "--greptile"]):
            reviews, jobs, _, _ = selection(*args, "--set", "reviews.greptile.timeoutMinutes=5")
            self.assertEqual([(jobs[name]["provider"], jobs[name]["codeReview"], jobs[name]["timeoutSeconds"]) for name in ("coderabbit", "greptile")],
                             [("coderabbit", True, 1800), ("greptile", True, 300)])
            queue = scheduling.refill(reviews, jobs, done=["coderabbit"], failed=["greptile"], providers=["greptile=0"])
            self.assertTrue(queue["codeReviewed"])
        self.assertFalse({"coderabbit", "greptile"} & selection("--coderabbit", "--greptile", recheck=True)[1].keys())
        for skill in ("merge-pr", "document-pr"):
            values = settings.merge(settings.defaults(), {"reviews": {"coderabbit": {"enabled": True}, "greptile": {"enabled": True}}})
            reviews = scheduling.effective_reviews(values, flags.parse(skill, []))
            self.assertFalse(reviews["coderabbit"]["enabled"] or reviews["greptile"]["enabled"])

    def test_invalid_combinations(self):
        for args in (["--parallel", "--sequential"], ["--sequential", "--parallel"], ["--parallel", "2", "--parallel", "3"],
                     ["--quick", "--deep"], ["--quick", "--set", 'reviews={"gstackReview":{"level":"all"}}'],
                     ["--deep", "--quick"], ["--set", 'reviews.gstackReview.specialists=["unknown"]'],
                     ["--set", 'reviews.gstackReview.excludeSpecialists=["invalid"]'], ["--set", "reviews.execution=fast"],
                     ["--set", "reviews.maxParallel=false"], ["--set", "reviews.maxParallel=2.5"]):
            with self.subTest(args=args), self.assertRaises(Problem):
                selection(*args)
        for count in ("0", "-1", "3.5", "none", ""):
            with self.assertRaises(Problem):
                selection("--parallel=" + count)
        with self.assertRaises(Problem):
            selection("--parallel", skill="merge-pr")

    def test_precedence_and_quick_opt_ins(self):
        for args in (["--parallel", "2", "--set", "reviews.maxParallel=6"], ["--set", "reviews.maxParallel=6", "--parallel=2"]):
            reviews, *_ = selection(*args, "--set", "reviews.execution=sequential")
            self.assertEqual((reviews["maxParallel"], reviews["execution"]), (2, "parallel"))
        _, jobs, writer, _ = selection("--quick", "--parallel", "--security", "--set", 'reviews.standards={"enabled":true}')
        self.assertEqual(set(jobs), {"focused", "standards", "security", "security-review"})
        self.assertIsNone(writer)

    def test_quick_keeps_only_explicit_specialists(self):
        request = ["--quick", "--set", 'reviews.gstackReview.specialists=["performance"]']
        self.assertEqual(set(selection(*request)[1]), {"focused", "performance"})
        self.assertEqual(set(selection(*request, "--set", "reviews.gstackReview.enabled=true")[1]),
                         {"focused", "gstackReview", "performance"})
        self.assertEqual(set(selection(*request, "--set", "reviews.gstackReview.enabled=false")[1]), {"focused"})

    def test_recheck_does_not_repeat_an_initial_request(self):
        for skill in ("prep-pr", "merge-pr"):
            args = ["--adversarial", "codex", "--security"]
            self.assertIn("adversarial", selection(*args, skill=skill)[1])
            self.assertEqual(list(selection(*args, skill=skill, recheck=True)[1]), ["recheck"])
            self.assertEqual(list(selection(*args, skill=skill, recheck=True, risk=True)[1]),
                             ["recheck", "adversarial"])

    def test_specialists_and_security_overlap(self):
        args = ["--set", 'reviews.gstackReview.specialists=["api-contract","security"]',
                "--set", 'reviews.gstackReview.excludeSpecialists=["design","security"]']
        _, jobs, *_ = selection(*args, "--deep", domains=["security", "design"])
        self.assertEqual(set(jobs), {"gstackReview", "standards", "spec", "audit", "api-contract", "cross-cutting"})
        _, jobs, *_ = selection(*args, "--security", "--deep", "--set", "reviews.security.timeoutMinutes=2", domains=["security"])
        self.assertEqual(jobs["security"]["timeoutSeconds"], 120)
        self.assertIn("security-review", jobs)
        _, jobs, *_ = selection("--deep", domains=["security"], risk=True)
        self.assertIn("security", jobs)
        self.assertNotIn("security-review", jobs)
        self.assertIn("cross-cutting", selection(consequential=True)[1])
        self.assertEqual(len(selection("--set", "reviews.gstackReview.level=all")[1]), 14)
        _, jobs, *_ = selection("--deep", "--set", "reviews.gstackReview.enabled=false", "--security")
        self.assertIn("security", jobs)
        self.assertNotIn("cross-cutting", jobs)

    def test_merge_and_recheck_stay_targeted(self):
        for harness in ("claude", "codex", "antigravity", "grok"):
            _, jobs, writer, _ = selection("--set", "reviews.gstackReview.level=all", "--security",
                                            skill="merge-pr", harness=harness, risk=True)
            self.assertEqual(set(jobs), {"recheck", "adversarial", "security", "security-review"})
            self.assertEqual(jobs["adversarial"]["provider"], "codex" if harness == "claude" else "claude")
            self.assertIsNone(writer)
        self.assertEqual(list(selection("--deep", recheck=True)[1]), ["recheck"])
        self.assertEqual(list(selection("--deep", recheck=True, risk=True)[1]), ["recheck", "adversarial"])


class Queue(unittest.TestCase):
    def test_legacy_review_outcomes_across_harnesses(self):
        normal = {"gstackReview", "standards", "spec", "audit"}
        cases = [
            ([], False, normal, True),
            ([], True, normal | {"adversarial"}, True),
            (["--quick"], False, {"focused"}, False),
            (["--no-fix"], False, normal | {"code-review"}, False),
        ]
        replies = {"spec": "defect", "focused": "defect", "standards": "advice",
                   "adversarial": "false positive"}
        for harness in ("claude", "codex", "antigravity", "grok"):
            for args, risk, expected, fix in cases:
                for capacity in (1, 4):
                    with self.subTest(harness=harness, args=args, risk=risk, capacity=capacity):
                        reviews, jobs, writer, _ = selection(*args, harness=harness, risk=risk)
                        running, finished, writes = [], {}, []
                        while True:
                            queue = scheduling.refill(reviews, jobs, capacity=capacity,
                                                      running=running, done=finished)
                            if queue["readersStopped"]:
                                self.assertFalse(running)
                                break
                            running.extend(queue["start"])
                            self.assertLessEqual(len(running), capacity)
                            self.assertEqual(len(set(running)), len(running))
                            if capacity == 1 and queue["waiting"]:
                                self.assertTrue(all(queue["waiting"].values()))
                            name = running.pop()
                            self.assertNotIn(name, finished)
                            finished[name] = replies.get(name)
                        self.assertEqual(finished, {name: replies.get(name) for name in expected})
                        if writer:
                            writes.append("code-review --fix")
                        self.assertEqual(writes, ["code-review --fix"] if fix else [])

    def test_parallel_readers_share_one_wall_clock(self):
        reviews, jobs, *_ = selection()
        start = scheduling.refill(reviews, jobs)
        self.assertEqual(len(start["start"]), 4)
        hour = 3600
        after = scheduling.refill(reviews, jobs, done=start["start"], elapsed=hour)
        self.assertTrue(after["readersStopped"])
        self.assertEqual(after["remainingSeconds"], 3 * hour)
        # Only the hour of concurrent reads and three hours of fixes count.
        # The host subtracts time spent waiting for CI and the user before refilling.
        waits = 2 * hour
        wall_time = hour + waits + 3 * hour
        _, rechecks, *_ = selection(recheck=True, risk=True)
        expired = scheduling.refill(reviews, rechecks, elapsed=wall_time - waits)
        self.assertEqual(expired["start"], [])
        self.assertEqual(set(expired["waiting"]), {"recheck", "adversarial"})

    def test_elapsed_time_and_results_with_the_same_four_jobs(self):
        def simulate(capacity):
            reviews, jobs, *_ = selection()
            durations = dict(zip(jobs, [6, 2, 2, 2]))
            active, results, clock = {}, [], 0
            while len(results) < len(jobs):
                event = scheduling.refill(reviews, jobs, running=active, done=results, capacity=capacity, elapsed=clock)
                for name in event["start"]:
                    self.assertNotIn(name, active)
                    active[name] = clock + durations[name]
                self.assertLessEqual(len(active), capacity)
                clock = min(active.values())
                for name in list(active):
                    if active[name] == clock:
                        results.append(name)
                        del active[name]
            return clock, sorted(results)

        serial, parallel = simulate(1), simulate(2)
        self.assertEqual((serial[0], parallel[0]), (12, 6))
        self.assertEqual(serial[1], parallel[1])

    def test_provider_and_nested_limits(self):
        reviews, jobs, *_ = selection(risk=True)
        _, own, *_ = selection(harness="grok")
        self.assertIn("grok", scheduling.refill(reviews, own, providers=["grok=1"])["waiting"]["standards"])
        queue = scheduling.refill(reviews, jobs, providers=["codex=1"])
        self.assertEqual(queue["start"], ["gstackReview", "adversarial"])
        self.assertIn("codex", queue["waiting"]["standards"])
        queue = scheduling.refill(reviews, jobs, running=["standards"], workers=["standards=3"])
        self.assertEqual(queue["start"], ["gstackReview"])
        self.assertEqual(scheduling.refill(reviews, jobs, capacity=0)["start"], [])
        self.assertEqual(scheduling.refill(reviews, jobs, running=["spec"], opaque=["spec"])["start"], [])
        for kw in (dict(capacity=-1), dict(running=["unknown"]), dict(workers=["audit=0"]), dict(providers=["invalid=2"]),
                   dict(elapsed=-1), dict(done=["audit"], running=["audit"])):
            with self.assertRaises(Problem):
                scheduling.refill(reviews, jobs, **kw)

    def test_timeout_does_not_release_a_slot_or_start_synthesis(self):
        reviews, jobs, *_ = selection("--deep", "--no-fix")
        done = ["gstackReview", "standards", "spec", "audit"]
        queue = scheduling.refill(reviews, jobs, running=["code-review"], done=done)
        self.assertFalse(queue["readersStopped"])
        self.assertEqual(queue["start"], [])
        queue = scheduling.refill(reviews, jobs, failed=["code-review"], done=done)
        self.assertEqual(queue["start"], ["cross-cutting"])
        self.assertTrue(queue["codeReviewed"])
        self.assertEqual(queue["incomplete"], ["code-review"])
        expired = scheduling.refill(reviews, jobs, elapsed=14400)
        self.assertEqual(expired["start"], [])
        self.assertEqual(expired["remainingSeconds"], 0)
        reviews["timeLimitMinutes"] = 0
        self.assertIsNone(scheduling.refill(reviews, jobs, elapsed=14401)["remainingSeconds"])

    def test_round_limit(self):
        reviews, jobs, *_ = selection(recheck=True, risk=True)
        last = scheduling.refill(reviews, jobs, round_number=10)
        self.assertEqual((last["start"], last["round"], last["remainingRounds"]), (["recheck", "adversarial"], 10, 0))
        over = scheduling.refill(reviews, jobs, round_number=11)
        self.assertEqual((over["start"], over["remainingRounds"]), ([], 0))
        self.assertEqual(set(over["waiting"].values()), {"Review round limit reached."})
        self.assertFalse(over["readersStopped"])  # nothing was reviewed, so this must not look finished
        for args, first, remaining in (([], 1, 9), (["--review-rounds", "1"], 1, 0), (["--review-rounds", "0"], 99, None)):
            for skill in ("prep-pr", "merge-pr"):
                reviews, jobs, *_ = selection(*args, skill=skill)
                queue = scheduling.refill(reviews, jobs, round_number=first)
                self.assertTrue(queue["start"])
                self.assertEqual(queue["remainingRounds"], remaining)
        with self.assertRaises(Problem):
            scheduling.refill(reviews, jobs, round_number=0)
        for value in ("-1", "2.5", "true", "null"):
            with self.subTest(value=value), self.assertRaises(Problem):
                selection("--set", "reviews.maxRounds=" + value)

    def test_audit_and_specialists_cannot_replace_code_reviews(self):
        reviews, jobs, *_ = selection("--deep")
        queue = scheduling.refill(reviews, jobs, done=["audit", "cross-cutting"], failed=["spec", "standards", "gstackReview"])
        self.assertTrue(queue["readersStopped"])
        self.assertFalse(queue["codeReviewed"])

    def test_patch_reviews_cannot_qualify_the_whole_pr(self):
        for skill in ("prep-pr", "merge-pr"):
            reviews, jobs, *_ = selection(skill=skill, recheck=True, risk=True)
            self.assertEqual(set(jobs), {"recheck", "adversarial"})
            finished = scheduling.refill(reviews, jobs, done=jobs)
            self.assertTrue(finished["readersStopped"])
            self.assertFalse(finished["codeReviewed"])
        reviews, jobs, *_ = selection(risk=True)
        self.assertTrue(scheduling.refill(reviews, jobs, done=["adversarial"])["codeReviewed"])


class InstalledScheduler(RepositoryTest):
    def test_rechecks_need_their_round_and_stop_at_the_saved_limit(self):
        self.publish_main({".ship-request.json": '{"reviews": {"maxRounds": 2}}'})
        self.write("file", "changed")
        self.commit()
        args = ["schedule", "--harness", "codex", "--recheck"]
        self.assertIn("--round", self.prw_error(*args))
        self.assertEqual(self.prw(*args, "--round", "2")["start"], ["recheck"])
        self.assertEqual(self.prw(*args, "--round", "3")["start"], [])
        self.assertEqual(self.prw(*args, "--round", "3", "--", "--review-rounds", "3")["start"], ["recheck"])
        # The parts of a combined skill review different things, so the call has to name the part.
        for command in (["schedule", "--harness", "codex"], ["review", "adversarial"]):
            self.assertIn("--skill prep-pr or --skill merge-pr", self.prw_error(*command, "--skill", "prep-and-merge-pr"))
        merging = ["schedule", "--skill", "merge-pr", "--harness", "codex"]
        self.assertIn("--round", self.prw_error(*merging))
        self.assertEqual(self.prw(*merging, "--round", "2")["start"], ["recheck"])
        self.assertEqual(self.prw(*merging, "--round", "3")["start"], [])

    def test_unavailable_dependencies_match_the_jobs_in_this_round(self):
        self.publish_main({"file": "initial"})
        self.program("claude", "#!/bin/sh\nexit 1\n")
        flags = ["--security"]
        deps = self.prw("dependencies", "--harness", "codex", "--no-github", "--", *flags)
        failures = [arg for label in deps["missing"] for arg in ("--failed", label)]
        self.assertIn("claudeCodeReview", failures)
        self.assertIn("adversarial", failures)
        for extra in ([], ["--no-fix"]):
            queue = self.prw("schedule", "--harness", "codex", "--no-spec", *failures, "--", *flags, *extra)
            self.assertEqual(queue["start"], ["audit"])
            self.assertIsNone(queue["claudeFix"])
            self.assertEqual(set(queue["incomplete"]), {"gstackReview", "standards", "code-review", "security-review", "security"})
        self.assertIn("Unknown review jobs", self.prw_error("schedule", "--harness", "codex", "--failed", "typo"))

    def test_merge_security_reports_an_adapter_that_cannot_limit_its_scope(self):
        self.publish_main({"file": "initial"})
        result = self.prw("schedule", "--skill", "merge-pr", "--harness", "codex", "--round", "1", "--", "--security")
        self.assertIn("security-review", result["missing"])
        self.assertNotIn("security-review", result["start"])
        self.assertIn("patch", self.prw_error("review", "security-review", "--skill", "merge-pr"))

    def test_doctor_counts_missing_selected_checklists_only(self):
        self.publish_main({"file": "initial"})
        self.fake_gh([["--version", "gh 2"], ["auth status", "ok"],
                      ["repo view", {"viewerPermission": "WRITE", "visibility": "PRIVATE", "nameWithOwner": "o/r"}]])
        self.write_home(".codex/skills/gstack-review/SKILL.md", "---\nname: review\n---\n# Pre-Landing PR Review (gstack)")
        args = ("doctor", "--harness", "codex", "--", "--set", "reviews.gstackReview.skill=review",
                "--set", "reviews.standards.enabled=false", "--set", "reviews.spec.enabled=false")
        self.assertIn("Everything that is needed works.", self.run_prw(*args).stdout)
        for setting in ("level=all", 'specialists=["performance"]'):
            report = self.run_prw(*args, "--set", "reviews.gstackReview." + setting)
            self.assertEqual(report.returncode, 0, report.stderr)
            self.assertRegex(report.stdout, r"Needs attention: .*performance")

    def test_override_saved_sequential_mode(self):
        self.publish_main({".ship-request.json": json.dumps({"reviews": {
            "execution": "sequential", "maxParallel": 2}})})
        args = ("schedule", "--harness", "codex", "--")
        self.assertEqual(self.prw(*args, "--parallel")["limit"], 2)
        self.assertEqual(self.prw(*args, "--parallel", "1")["limit"], 1)
        deep = self.prw(*args, "--sequential", "--deep")
        self.assertEqual(deep["limit"], 1)
        self.assertIn("cross-cutting", deep["jobs"])

    def test_old_settings_and_quick_mode(self):
        self.publish_main({".ship-request.json": json.dumps({"reviews": {
            "gstackReview": {"level": "deep", "specialists": ["performance"]}}})})
        args = ("schedule", "--harness", "codex")
        initial = self.prw(*args)
        self.assertEqual((initial["execution"], initial["limit"]), ("auto", 4))
        self.assertEqual(set(initial["missing"]), {"performance", "cross-cutting"})
        self.assertEqual(self.prw(*args, "--", "--quick", "--parallel")["start"], ["focused"])
        secure = self.prw(*args, "--", "--quick", "--parallel", "--security")
        self.assertEqual(set(secure["jobs"]), {"focused", "security", "security-review"})
        blocked = self.prw(*args, "--failed", "performance", "--failed", "cross-cutting", "--", "--set", "reviews.onMissing=stop")
        self.assertEqual(blocked["start"], [])
        self.assertEqual(blocked["action"], "stop")
        ask = ("--", "--set", "reviews.onMissing=ask")
        partial = self.prw(*args, "--failed", "performance", *ask)
        self.assertEqual(partial["action"], "ask")
        self.assertEqual(partial["start"], [])
        resumed = self.prw(*args, "--failed", "performance", "--failed", "cross-cutting", *ask)
        self.assertNotIn("action", resumed)
        self.assertEqual(resumed["start"], initial["start"])
        self.assertEqual(set(resumed["incomplete"]), set(initial["missing"]))

    def test_legacy_deep_review_trace(self):
        # Before scheduling was configurable, both specialists found the same defect.
        # The host verifies the cause and writes once, regardless of completion order.
        legacy = {"gstackReview": {"skill": "review", "level": "deep",
                                   "specialists": ["data-migration", "api-contract"]},
                  "spec": {"enabled": False}, "standards": {"enabled": False},
                  "claudeCodeReview": {"enabled": False}}
        self.publish_main({".ship-request.json": json.dumps({"reviews": legacy})})
        self.write("api.txt", "use new column")
        head = self.commit()
        candidate = self.git("rev-parse", "origin/main") + "..." + head
        folder = ".codex/skills/gstack-review/"
        self.write_home(folder + "SKILL.md", "---\nname: review\n---\n# Pre-Landing PR Review (gstack)")
        sources = ["api-contract", "data-migration"]
        for name in sources + ["cross-cutting"]:
            self.write_home(folder + "specialists/" + name + ".md", f"# {name} checklist\nCheck deployment order.")

        def simulate(mode):
            running, finished, trace = set(), {}, []
            flags = ["--sequential"] if mode == "sequential" else []
            # Simulated seconds. Two short jobs can finish before the migration reader.
            duration = {"gstackReview": 1, "audit": 1, "data-migration": 6, "api-contract": 2, "cross-cutting": 1}
            exits, now, attempts = {}, 0, 0

            def refill(capacity):
                state = [arg for job in running for arg in ("--running", job)]
                state.extend(arg for job in finished for arg in ("--done", job))
                return self.prw("schedule", "--harness", "codex", "--capacity", str(capacity),
                                "--candidate", candidate, "--elapsed", str(now), *state, "--", *flags)

            while True:
                queue = refill(2)
                self.assertEqual(queue["candidate"], candidate)
                self.assertEqual(queue["remainingSeconds"], 14400 - now)
                if queue["readersStopped"]:
                    self.assertFalse(running)
                    self.assertTrue(queue["codeReviewed"])
                    break
                for name in queue["start"]:
                    self.assertNotIn(name, running)
                    self.assertNotIn(name, finished)
                    running.add(name)
                    exits[name] = now + duration[name]
                    trace.append(("start", name, queue["candidate"], len(running)))
                    self.assertLessEqual(len(running), 1 if flags else 2)
                    if name == "cross-cutting":
                        self.assertEqual(running, {name})
                        self.assertEqual(sorted(n for n in queue["shareResultsFrom"] if finished[n]), sources)
                    else:
                        self.assertEqual(queue["shareResultsFrom"], [])
                self.assertTrue(exits)
                now = min(exits.values())
                for name in list(running):
                    if exits[name] != now:
                        continue
                    if name == "audit" and not attempts:
                        # Keep its slot through timeout and cancellation. Retry only after exit.
                        attempts += 1
                        held = refill(len(running))
                        self.assertFalse(held["readersStopped"])
                        self.assertEqual(held["start"], [])
                    else:
                        finished[name] = "rollout" if name in sources else None
                    running.remove(name)
                    del exits[name]
                    trace.append(("exit", name, now))
            self.assertEqual(attempts, 1)
            self.assertEqual(set(finished), set(duration))
            self.assertEqual(sum(event[:2] == ("start", "audit") for event in trace), 2)
            # Fake the host's fixes and publication, keeping both sources of the verified cause.
            for cause in sorted(set(finished.values()) - {None}):
                trace.append(("fix", cause, sorted(n for n in finished if finished[n] == cause)))
            trace.append(("publish", head))
            return trace

        for mode in ("sequential", "auto"):
            trace = simulate(mode)
            self.assertEqual(trace[-3][:2], ("exit", "cross-cutting"))
            self.assertEqual(trace[-2:], [("fix", "rollout", sources), ("publish", head)])
            if mode == "auto":
                exits = [event[1] for event in trace if event[0] == "exit"]
                self.assertLess(exits.index("api-contract"), exits.index("data-migration"))

    def test_refill_requires_the_same_committed_candidate(self):
        self.publish_main({"file": "initial"})
        args = ("schedule", "--harness", "codex", "--capacity", "2")
        initial = self.prw(*args)
        self.assertEqual(initial["start"], ["gstackReview", "standards"])
        self.assertIn("--candidate", self.prw_error(*args, "--done", "standards"))
        refill = (*args, "--candidate", initial["candidate"], "--running", "gstackReview", "--done", "standards")
        self.assertEqual(self.prw(*refill)["start"], ["spec"])
        self.write("file", "other")
        self.assertIn("uncommitted", self.prw_error(*refill))
        self.commit()
        self.assertIn("changed", self.prw_error(*refill))
        self.assertIn("changed", self.prw_error("review", "code-review", "--candidate", initial["candidate"]))
        self.assertIn("No review time", self.prw_error("review", "code-review", "--remaining", "0"))

    def test_checklists_are_from_the_verified_checkout(self):
        self.publish_main({"untrusted.md": "# Testing Specialist Review Checklist\nunchecked"})
        folder = os.path.join(self.home, "gstack")
        self.write_home("gstack/.agents/skills/gstack-review/SKILL.md", "---\nname: review\n---\n# Pre-Landing PR Review (gstack)")
        self.git("init", "-q", folder)
        self.git("remote", "add", "origin", "https://github.com/garrytan/gstack.git", cwd=folder)
        self.write_home("gstack/review/specialists/security.md", "# Security Specialist Review Checklist\nReview access.")
        self.write_home("gstack/review/specialists/cross-cutting.md", "<!-- generated placeholder -->")
        self.write_home("gstack/review/design-checklist.md", "<!-- generated -->\n# Design Review Checklist\nReview UI.")
        os.symlink(os.path.join(self.root, "untrusted.md"), os.path.join(folder, "review/specialists/testing.md"))
        os.makedirs(os.path.join(self.home, ".codex/skills"))
        os.symlink(os.path.join(folder, ".agents/skills/gstack-review"), os.path.join(self.home, ".codex/skills/gstack-review"))
        before = self.state()
        report = self.prw("schedule", "--harness", "codex", "--", "--dry-run", "--set", "reviews.gstackReview.level=all")
        self.assertEqual(self.state(), before)
        self.assertEqual(set(report["missing"]), set(scheduling.specialists()) - {"security", "design"})
        self.assertTrue(report["jobs"]["security"]["checklist"].startswith(folder))

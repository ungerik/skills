"""Simulate harness worker events and verify the installed review scheduler."""
import json
import os
import unittest

from helpers import RepositoryTest
from prw_lib import flags, scheduling, settings
from prw_lib.util import Problem


def selection(*arguments, skill="prepare-pr", harness="codex", **options):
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
        for harness in ("claude", "codex", "antigravity"):
            _, jobs, writer, _ = selection("--set", "reviews.gstackReview.level=all", "--security",
                                            skill="merge-pr", harness=harness, risk=True)
            self.assertEqual(set(jobs), {"recheck", "adversarial", "security", "security-review"})
            self.assertEqual(jobs["adversarial"]["provider"], "codex" if harness == "claude" else "claude")
            self.assertIsNone(writer)
        self.assertEqual(list(selection("--deep", recheck=True)[1]), ["recheck"])
        self.assertEqual(list(selection("--deep", recheck=True, risk=True)[1]), ["recheck", "adversarial"])


class Queue(unittest.TestCase):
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

    def test_audit_and_specialists_cannot_replace_code_reviews(self):
        reviews, jobs, *_ = selection("--deep")
        queue = scheduling.refill(reviews, jobs, done=["audit", "cross-cutting"], failed=["spec", "standards", "gstackReview"])
        self.assertTrue(queue["readersStopped"])
        self.assertFalse(queue["codeReviewed"])


class InstalledScheduler(RepositoryTest):
    def test_old_settings_and_quick_mode(self):
        self.publish_main({".pr-workflow.json": json.dumps({"reviews": {
            "gstackReview": {"level": "deep", "specialists": ["performance"]}}})})
        args = ("schedule", "--harness", "codex")
        initial = self.prw(*args)
        self.assertEqual((initial["execution"], initial["limit"]), ("auto", 4))
        self.assertEqual(set(initial["missing"]), {"performance", "cross-cutting"})
        self.assertEqual(self.prw(*args, "--", "--quick", "--parallel")["start"], ["focused"])
        self.assertEqual(self.prw(*args, "--", "--set", "reviews.onMissing=stop")["start"], [])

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

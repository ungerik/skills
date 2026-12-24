from datetime import datetime, timezone
from unittest.mock import patch

from helpers import RepositoryTest
from prw_lib import ci

HEAD, OLD = "a" * 40, "b" * 40
BASE = "api repos/o/r/actions/"
START = "2026-01-02T10:00:00Z"


def workflow(number=1, **fields):
    run = {"id": number, "name": "Build", "workflow_id": 42, "run_attempt": 1, "head_sha": HEAD,
           "head_branch": "feature", "event": "pull_request", "status": "in_progress", "conclusion": None,
           "html_url": f"https://github.com/o/r/actions/runs/{number}", "created_at": START}
    return {**run, **fields}


def previous(minutes, **fields):
    return {**workflow(minutes, head_sha=OLD, status="completed", conclusion="success",
                       updated_at=f"2026-01-02T10:{minutes:02}:00Z"), **fields}


class Actions(RepositoryTest):
    def snapshot(self):
        return self.prw("github", "ci", "--repo", "o/r", "--commit", HEAD)

    def test_preview_uses_successful_first_attempts_for_the_same_event(self):
        self.fake_gh([[BASE + "workflows/build.yml/runs?event=pull_request&status=success&per_page=10",
                       {"workflow_runs": [previous(5), previous(8), previous(45), previous(1, run_attempt=2),
                                          previous(2, event="push"), previous(3, conclusion="failure"), previous(0),
                                          previous(4, updated_at="unknown"), previous(6, updated_at="2026-01-02T10:06:00"),
                                          previous(7, updated_at="2026-01-02T09:59:00Z")]}]])
        result = self.prw("github", "ci", "--repo", "o/r", "--workflow", "build.yml", "--event", "pull_request")
        self.assertEqual((result["samples"], result["medianSeconds"]), (3, 480))
        self.assertEqual(len(self.gh_calls()), 1)

    def test_preview_by_id_in_current_repository_warns_about_unusable_history(self):
        self.fake_gh([["repo view", "o/r\n"], [BASE + "workflows/42/runs?event=push", {"workflow_runs": None}]])
        result = self.prw("github", "ci", "--workflow", "42", "--event", "push")
        self.assertEqual(result["repository"], "o/r")
        self.assertEqual((result["samples"], result["medianSeconds"]), (0, None))
        self.assertEqual(result["warnings"], ["History of 42 (push) unavailable."])

    def test_pr_and_trial_are_separate_and_only_current_attempt_has_jobs(self):
        runs = [workflow(1, status="completed", conclusion="success"), workflow(2, event="workflow_dispatch"),
                workflow(3, run_attempt=2, status="completed", conclusion="failure"), workflow(4, head_sha=OLD)]
        steps = [{"name": "Build", "status": "completed"}, {"name": "Package", "status": "in_progress", "started_at": START}]
        jobs = [{"name": "Linux", "status": "in_progress", "steps": steps}, {"name": "Windows", "status": "queued"}]
        failed = {"name": "Test", "status": "completed", "steps": [{"name": "Lint", "status": "completed", "conclusion": "failure"}]}
        self.fake_gh([[BASE + f"runs?head_sha={HEAD}&per_page=100", {"workflow_runs": runs}],
                      [BASE + "runs/2/attempts/1/jobs", {"jobs": jobs}],
                      [BASE + "runs/3/attempts/2/jobs", {"jobs": [failed]}],
                      [BASE + "workflows/42/runs?event=workflow_dispatch", {"workflow_runs": []}]])
        result = self.snapshot()
        trial, passed, retry = result["runs"]
        self.assertEqual((trial["event"], passed["conclusion"], retry["attempt"]), ("workflow_dispatch", "success", 2))
        linux, windows = trial["jobs"]
        self.assertEqual((linux["currentStep"], linux["finishedSteps"], linux["steps"]), ("Package", 1, 2))
        self.assertEqual(windows["status"], "queued")
        self.assertIsNone(trial["remainingSeconds"])
        self.assertEqual(retry["jobs"][0]["failedStep"], "Lint")
        self.assertEqual(result["warnings"], ["Ignored a run for a different commit."])
        self.assertEqual(len(self.gh_calls()), 4)

    def test_elapsed_uses_wall_time_and_does_not_predict_immediate_completion(self):
        history = [previous(10), previous(15), previous(20), previous(1, head_sha=HEAD)]
        runs = [workflow(), workflow(2, created_at="2026-01-02T09:30:00Z"), workflow(3, status="waiting"),
                workflow(4, run_attempt=2, run_started_at="2026-01-02T10:04:00Z")]
        step = {"name": "Build", "status": "in_progress", "started_at": "2026-01-02T10:03:00Z"}
        job = {"name": "Linux", "status": "in_progress", "steps": [step]}
        with patch.object(ci, "datetime", wraps=datetime) as clock, patch.object(ci.github, "_api") as api:
            clock.now.return_value = datetime(2026, 1, 2, 10, 5, tzinfo=timezone.utc)
            api.side_effect = [({"workflow_runs": runs}, None), ({"jobs": [job]}, None),
                               ({"workflow_runs": history}, None), ({"jobs": []}, None),
                               ({"jobs": []}, None), ({"jobs": []}, None)]
            first, slow, waiting, retry = ci.snapshot(self.root, "o/r", HEAD, None, None)["runs"]
            self.assertEqual((first["elapsedSeconds"], first["remainingSeconds"]), (300, 600))
            self.assertEqual(first["jobs"][0]["stepSeconds"], 120)
            self.assertIsNone(slow["remainingSeconds"])
            self.assertNotIn("remainingSeconds", waiting)
            self.assertEqual(retry["elapsedSeconds"], 60)
            self.assertNotIn("remainingSeconds", retry)
            self.assertEqual(api.call_count, 6)

    def test_partial_results_never_look_like_a_pass(self):
        self.fake_gh([[BASE + "runs?", {"workflow_runs": [workflow(), workflow(2, status="queued")]}],
                      [BASE + "runs/1/", {"jobs": [], "total_count": 101}],
                      [BASE + "runs/2/", {"code": 1}],
                      [BASE + "workflows/", {"workflow_runs": [previous(2), previous(4)]}]])
        result = self.snapshot()
        self.assertEqual(result["warnings"], ["Jobs of run 1 incomplete.", "Jobs of run 2 unavailable."])
        self.assertIsNone(result["runs"][0]["remainingSeconds"])
        self.fake_gh([[BASE + "runs?", {"code": 1}]])
        self.assertEqual(self.snapshot()["warnings"], ["Actions runs unavailable."])

    def test_incomplete_rows_do_not_hide_other_runs_jobs_or_steps(self):
        steps = [None, {"name": "Missing state"}, {"name": "Compile", "status": "in_progress"}]
        jobs = [{}, {"name": "Build", "status": "in_progress", "steps": steps}]
        runs = [None, {"head_sha": HEAD}, workflow(), workflow(2, status="completed", conclusion="success")]
        self.fake_gh([[BASE + "runs?", {"workflow_runs": runs}],
                      [BASE + "runs/1/", {"jobs": jobs}],
                      [BASE + "workflows/", {"workflow_runs": [None, previous(5)]}]])
        result = self.snapshot()
        active, passed = result["runs"]
        self.assertEqual(passed["conclusion"], "success")
        self.assertEqual(active["jobs"][0]["currentStep"], "Compile")
        self.assertEqual(active["samples"], 1)
        self.assertTrue(result["warnings"])

    def test_timeout_keeps_the_run_link(self):
        with patch.object(ci.github, "_api", side_effect=[({"workflow_runs": [workflow()]}, None),
                                                        ci.OutOfTime("jobs"), ci.OutOfTime("history")]):
            result = ci.snapshot(self.root, "o/r", HEAD, None, None)
        self.assertEqual(result["runs"][0]["url"], workflow()["html_url"])
        self.assertIsNone(result["runs"][0]["remainingSeconds"])
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("timed out", result["warnings"][0])

    def test_busy_commit_limits_detail_reads_and_prioritizes_active_work(self):
        runs = [workflow(i, status="completed", conclusion="failure") for i in range(1, 100)] + [workflow(100, status="queued")]
        self.fake_gh([[BASE + "runs?", {"workflow_runs": runs}], [BASE + "runs/", {"jobs": []}]])
        result = self.snapshot()
        self.assertEqual(len(result["runs"]), 100)
        self.assertEqual(len(self.gh_calls()), 7)
        self.assertIn("runs/100/attempts/1/jobs", self.gh_calls()[1][1])
        self.assertIn("Only the first 100 runs are shown.", result["warnings"])
        self.assertIn("Job details limited to six runs.", result["warnings"])

    def test_requires_an_exact_commit_or_a_workflow_and_event(self):
        self.fake_gh([])
        for args in ([], ["--commit", "main"], ["--workflow", "ci.yml"], ["--commit", HEAD, "--event", "push"],
                     ["--workflow", ".github/workflows/ci.yml", "--event", "push"]):
            self.assertIn("--commit", self.prw_error("github", "ci", *args))
        self.assertEqual(self.gh_calls(), [])

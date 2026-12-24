"""One read-only Actions snapshot. PR checks and branch rules decide merge readiness."""
import re
from datetime import datetime, timezone
from statistics import median
from urllib.parse import quote

from . import github
from .util import OutOfTime, Problem


def _seconds(start, end):
    try:
        times = [datetime.fromisoformat(value.replace("Z", "+00:00")) for value in (start, end)]
    except (AttributeError, ValueError):
        return None
    if all(t.tzinfo for t in times) and times[1] >= times[0]:
        return int((times[1] - times[0]).total_seconds())


def _list(root, path, key, warnings, label):
    try:
        data, error = github._api(root, path)
    except OutOfTime:
        message = "Actions snapshot timed out. Details may be incomplete."
        if message not in warnings:
            warnings.append(message)
        return []
    if error or not isinstance(data, dict) or not isinstance(data.get(key), list):
        warnings.append(f"{label} unavailable.")
        return []
    items = data[key]
    if key == "jobs" and data.get("total_count", len(items)) > len(items):
        warnings.append(f"{label} incomplete.")
    return items


def _history(root, repo, workflow, event, warnings, commit=None):
    path = (f"repos/{repo}/actions/workflows/{quote(str(workflow), safe='')}/runs"
            f"?event={quote(event, safe='')}&status=success&per_page=10")
    runs = _list(root, path, "workflow_runs", warnings, f"History of {workflow} ({event})")
    durations = []
    for run in runs:
        if (run.get("event") != event or run.get("conclusion") != "success" or run.get("run_attempt") != 1
                or (commit and run.get("head_sha") == commit)):
            continue
        # Wall time includes the queue and overlapping jobs. updated_at approximates completion.
        duration = _seconds(run.get("created_at"), run.get("updated_at"))
        if duration:
            durations.append(duration)
    return {"samples": len(durations), "medianSeconds": int(median(durations)) if len(durations) >= 3 else None}


def _job(job, now):
    steps = job.get("steps") or []
    active = next((s for s in steps if s["status"] == "in_progress"), None)
    failed = next((s for s in steps if s.get("conclusion") == "failure"), None)
    return {"name": job["name"], "status": job["status"], "conclusion": job.get("conclusion"),
            "url": job.get("html_url"), "steps": len(steps),
            "finishedSteps": sum(s["status"] == "completed" for s in steps),
            "currentStep": active and active["name"], "failedStep": failed and failed["name"],
            "stepSeconds": active and _seconds(active.get("started_at"), now)}


def snapshot(root, repo, commit, workflow, event):
    """Preview a workflow's duration before a push, or inspect runs for one immutable head."""
    if commit:
        if workflow or event or not re.fullmatch("[0-9a-f]{40}", commit):
            raise Problem("Use --commit with a full lowercase commit SHA alone.")
    elif not workflow or not event or not re.fullmatch(r"[^/]+\.ya?ml|[0-9]+", workflow):
        raise Problem("Give --commit <full SHA> or both --workflow <filename or ID> and --event <event>.")
    repo = repo or github.repository(root)
    warnings = []
    result = {"repository": repo, "warnings": warnings}
    if not commit:
        return {**result, "workflow": workflow, "event": event, **_history(root, repo, workflow, event, warnings)}

    path = f"repos/{repo}/actions/runs"
    runs = _list(root, f"{path}?head_sha={commit}&per_page=100", "workflow_runs", warnings, "Actions runs")
    now = datetime.now(timezone.utc).isoformat()
    result.update(commit=commit, observedAt=now, runs=[])
    if len(runs) == 100:
        warnings.append("Only the first 100 runs are shown.")
    history = {}
    # Bound the extra reads on busy commits. Keep summaries even when details are unavailable.
    details = 0
    for run in sorted(runs, key=lambda r: r["status"] == "completed"):
        if run.get("head_sha") != commit:
            warnings.append("Ignored a run for a different commit.")
            continue
        finished = run["status"] == "completed"
        attempt = run["run_attempt"]
        row = {"id": run["id"], "attempt": attempt, "workflow": run["name"], "path": run.get("path"),
               "headRepository": (run.get("head_repository") or {}).get("full_name"),
               "event": run["event"], "ref": run.get("head_branch"), "url": run["html_url"],
               "status": run["status"], "conclusion": run.get("conclusion"),
               "elapsedSeconds": _seconds(run.get("created_at") if attempt == 1 else run.get("run_started_at"),
                                          run.get("updated_at") if finished else now)}
        result["runs"].append(row)
        if finished and row["conclusion"] == "success":
            continue
        details += 1
        if details == 7:
            warnings.append("Job details limited to six runs.")
        if details > 6:
            continue
        jobs = _list(root, f"{path}/{run['id']}/attempts/{attempt}/jobs?per_page=100", "jobs", warnings,
                     f"Jobs of run {run['id']}")
        row["jobs"] = [_job(job, now) for job in jobs]
        if finished or attempt != 1 or run["status"] != "in_progress":
            continue
        key = run["workflow_id"], run["event"]
        if key not in history:
            history[key] = _history(root, repo, *key, warnings, commit)
        row.update(history[key])
        typical, elapsed = row["medianSeconds"], row["elapsedSeconds"]
        row["remainingSeconds"] = typical - elapsed if typical and elapsed is not None and typical > elapsed else None
    return result

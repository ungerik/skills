"""Select reviewers and refill the parent's queue from confirmed worker events. No state on disk."""
from collections import Counter

from . import settings
from .util import Problem, resolve


# Keys in the dependency report predate the job IDs. Keep its public names stable.
DEPENDENCY_JOBS = {
    "gstackReview": "gstackReview", "standards": "standards", "spec": "spec",
    "adversarial": "adversarial", "claudeCodeReview": "code-review",
    "security: gstack": "security", "security: Claude Code": "security-review",
    "coderabbit": "coderabbit", "greptile": "greptile",
}
# Review services that always look at the complete branch, and only have a few free reviews or cost money.
SERVICES = ("coderabbit", "greptile")


def specialists():
    return settings.schema()["$defs"]["specialist"]["enum"]


def failed_jobs(labels, jobs, writer):
    """Ignore unavailable dependencies outside this round. Keep unknown IDs for validation."""
    failed = set()
    for label in labels:
        name = DEPENDENCY_JOBS.get(label, label)
        if name in jobs or (name == "code-review" and writer) or label not in DEPENDENCY_JOBS:
            failed.add(name)
    return failed


def adversarial_provider(rules, harness):
    if rules["reviewer"] != "auto":
        return rules["reviewer"]
    return "codex" if harness == "claude" else "claude"


def effective_reviews(values, invocation):
    """Quick runs opt into individual reviewers. Saved depth must not expand them."""
    reviews = values["reviews"]
    if not invocation:
        return reviews
    if invocation["skill"] == "merge-pr":
        reviews = settings.merge({}, reviews)
        for name in ("gstackReview", "standards", "spec", "claudeCodeReview", *SERVICES):
            reviews[name]["enabled"] = False
        if "security" not in invocation["given"]:
            reviews["security"]["enabled"] = False
        return reviews
    if invocation["skill"] != "document-pr" and not invocation["options"].get("quick"):
        return reviews
    explicit, _ = settings._override_tree(invocation["overrides"])
    reviews = settings.merge({}, reviews)
    for name in ("gstackReview", "standards", "spec", "claudeCodeReview", "security", "adversarial", *SERVICES):
        if invocation["skill"] == "document-pr" or settings.get(explicit, f"reviews.{name}.enabled") is None:
            reviews[name]["enabled"] = "never" if name == "adversarial" else False
    requested = settings.get(explicit, "reviews.gstackReview.specialists", [])
    if invocation["skill"] == "document-pr" or not values["reviews"]["gstackReview"]["enabled"]:
        requested = []
    reviews["gstackReview"].update(level="standard", specialists=requested)
    return reviews


def candidate(root, target, expected=None):
    base, head = resolve(root, target) if target else None, resolve(root, "HEAD")
    if not base or not head:
        raise Problem("Reviews need a committed candidate and a known target. Check --base.")
    current = f"{base}...{head}"
    if expected is not None and current != expected:
        raise Problem("The target or head changed. Stop readers and discard stale results before continuing.")
    return current


def select(reviews, invocation, harness, *, risk=False, domains=(), consequential=False, spec=True, recheck=False):
    """The parent identifies risks and domains from the diff. Scheduling never changes depth."""
    quick = invocation["options"].get("quick")
    merging = invocation["skill"] == "merge-pr"
    targeted = merging or recheck
    gstack, security = reviews["gstackReview"], reviews["security"]
    adversarial, claude = reviews["adversarial"], reviews["claudeCodeReview"]
    jobs, writer, skipped = {}, None, {}

    def add(name, rules=None, provider=harness, code=False, opaque=False):
        # A patch-only review cannot clear prep-pr's publication check.
        jobs[name] = {"provider": provider, "codeReview": code and not targeted, "opaque": opaque,
                      "timeoutSeconds": rules["timeoutMinutes"] * 60 if rules else None}

    selected = set()
    if targeted:
        add("recheck", code=True)
    else:
        if quick:
            add("focused", code=True)
        for name in ("gstackReview", "standards", "spec"):
            if reviews[name]["enabled"]:
                if name == "spec" and not spec:
                    skipped[name] = "No spec available."
                else:
                    add(name, reviews[name], code=True)
        for name in SERVICES:
            if reviews[name]["enabled"]:
                add(name, reviews[name], name, code=True)
        if not quick:
            add("audit")
        if claude["enabled"]:
            add("code-review", claude, "claude", code=True, opaque=True)
            if reviews["autoFix"] and claude["fix"]:
                writer = jobs.pop("code-review")
        if gstack["enabled"] or quick:
            selected.update(gstack["specialists"])
        if gstack["enabled"] and not quick:
            if gstack["level"] == "all":
                selected.update(specialists())
            elif gstack["level"] == "deep":
                selected.update(domains)
            if consequential or gstack["level"] == "deep":
                selected.add("cross-cutting")

    explicit_security = "security" in invocation["given"]
    security_on = security["enabled"] and not recheck
    security_job = security_on and security["gstackSpecialist"]
    if security_on and security["claudeSecurityReview"]:
        add("security-review", security, "claude", opaque=True)
    if security_job:
        selected.add("security")
    selected.difference_update(gstack["excludeSpecialists"])
    if security_job and explicit_security:
        selected.add("security")

    trigger = adversarial["enabled"]
    forced = "adversarial" in invocation["given"] if merging else trigger == "always"
    if (forced and not recheck) or (risk and trigger != "never"):
        add("adversarial", adversarial, adversarial_provider(adversarial, harness), code=True)
    for name in specialists():
        if name in selected:
            add(name, security if name == "security" and security_job else gstack)
    return jobs, writer, skipped


def limits(assignments, names, minimum):
    result = {}
    for pair in assignments:
        name, _, count = pair.partition("=")
        if name not in names or not count.isdecimal() or int(count) < minimum:
            raise Problem(f"Expected a known name and a count of at least {minimum}, got {pair!r}.")
        result[name] = int(count)
    return result


def refill(reviews, jobs, *, running=(), done=(), failed=(), capacity=None, providers=(), workers=(), opaque=(), elapsed=0, round_number=1):
    """Only a confirmed exit removes a running worker. Opaque commands need the whole queue."""
    running, done, failed = set(running), set(done), set(failed)
    unknown = (running | done | failed | set(opaque)) - jobs.keys()
    if unknown:
        raise Problem("Unknown review jobs: " + ", ".join(sorted(unknown)))
    if running & (done | failed) or done & failed:
        raise Problem("A reviewer cannot have two states. Confirm exit before marking it finished.")
    if elapsed < 0 or (capacity is not None and capacity < 0):
        raise Problem("Capacity and elapsed seconds must be nonnegative.")
    if round_number < 1:
        raise Problem("The first review round has the number 1.")
    provider_caps = limits(providers, ("claude", "codex", "antigravity", *SERVICES), 0)
    counts = limits(workers, jobs, 1)
    exclusive = set(opaque) | {name for name, job in jobs.items() if job["opaque"] and name not in counts}
    mode, maximum = reviews["execution"], reviews["maxParallel"]
    cap = 1 if mode == "sequential" else maximum
    if capacity is not None:
        cap = min(cap, capacity)
    budget = reviews["timeLimitMinutes"] * 60
    remaining = max(0, budget - elapsed) if budget else None
    max_rounds = reviews["maxRounds"]
    remaining_rounds = max(0, max_rounds - round_number) if max_rounds else None
    pending = jobs.keys() - running - done - failed
    used = Counter()
    for name in running:
        used[jobs[name]["provider"]] += counts.get(name, 1)
    start, waiting = [], {}
    active = running.copy()
    for name, job in jobs.items():
        if name not in pending:
            continue
        provider, size = job["provider"], counts.get(name, 1)
        if remaining == 0:
            waiting[name] = "Review budget exhausted."
        elif max_rounds and round_number > max_rounds:
            waiting[name] = "Review round limit reached."
        elif name == "cross-cutting" and (running or pending - {name}):
            waiting[name] = "Waiting for independent readers."
        elif exclusive & active or (name in exclusive and active):
            waiting[name] = "Opaque worker runs alone."
        elif size + sum(used.values()) > cap:
            waiting[name] = "Concurrency limit. Split nested jobs if they cannot fit."
        elif size + used[provider] > provider_caps.get(provider, cap):
            waiting[name] = f"Waiting for {provider} capacity."
        else:
            active.add(name)
            start.append(name)
            used[provider] += size
    return {"shareResultsFrom": sorted(done) if "cross-cutting" in start else [],
            "execution": mode, "maxParallel": maximum, "capacity": capacity, "limit": cap,
            "remainingSeconds": remaining, "round": round_number, "remainingRounds": remaining_rounds,
            "start": start, "waiting": waiting,
            "exclusive": sorted(exclusive), "readersStopped": not running and not pending,
            "codeReviewed": any(jobs[name]["codeReview"] for name in done), "incomplete": sorted(failed)}

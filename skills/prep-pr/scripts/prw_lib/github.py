"""Read a PR and its rules from GitHub. This program never writes to GitHub."""
import json
import re
from urllib.parse import quote

from . import notes
from .util import DATA, Problem, git_out, run

COPILOT = re.compile(r"(?i)copilot")
# Bots and the addresses that coding agents put into their commits. They are never named as co-authors.
TOOL_AUTHOR = re.compile(r"(?i)\[bot\]|<(noreply@anthropic\.com|cursoragent@cursor\.com|(noreply|codex)@openai\.com|(noreply|aider)@aider\.chat|amp@ampcode\.com|(\d+\+)?(copilot|gemini-cli)@users\.noreply\.github\.com)>")
NO_REPLY = "@users.noreply.github.com>"


def gh(*args, cwd=None, timeout=60):
    result = run(["gh", *args], cwd=cwd, timeout=timeout)
    if result.missing:
        raise Problem("gh is not installed.")
    return result


def repository(root):
    result = gh("repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner", cwd=root)
    if not result.ok:
        raise Problem("The GitHub repository cannot be read: " + (result.err.strip() or "unknown error"))
    return result.out.strip()


def find_number(root, branch=None):
    """The only open PR of a branch. Merged and closed ones are listed for information."""
    branch = branch or git_out("branch", "--show-current", cwd=root)
    if not branch:
        raise Problem("No branch is checked out. Give the number of the PR.")
    result = gh("pr", "list", "--head", branch, "--state", "all", "--limit", "20", "--json",
                "number,state,title,url,baseRefName,isCrossRepository", cwd=root)
    if not result.ok:
        raise Problem("The PRs cannot be listed: " + result.err.strip())
    # `--head` also finds branches with this name in forks, which are not this branch.
    found = [item for item in json.loads(result.out) if not item["isCrossRepository"]]
    return {"branch": branch, "open": [item for item in found if item["state"] == "OPEN"],
            "done": [item for item in found if item["state"] != "OPEN"]}


def _login(author):
    return (author or {}).get("login") or "deleted account"


def _copilot(pr, viewer):
    reviews = [item for item in pr["reviews"]["nodes"] if item["isCopilotCodeReview"]]
    waiting = [item["requestedReviewer"] for item in pr["reviewRequests"]["nodes"] if item.get("requestedReviewer")]
    # A pending request carries no Copilot mark, so here the name of the bot is all there is.
    pending = any(item["__typename"] == "Bot" and COPILOT.search(item.get("login", "")) for item in waiting)
    current = [item for item in reviews if (item["commit"] or {}).get("oid") == pr["headRefOid"] and item["state"] != "PENDING"]
    threads = []
    for thread in pr["reviewThreads"]["nodes"]:
        comments = thread["comments"]["nodes"]
        if not comments or not (comments[0].get("pullRequestReview") or {}).get("isCopilotCodeReview"):
            continue
        mine = [item for item in comments if _login(item["author"]) == viewer]
        people = sorted({_login(item["author"]) for item in comments[1:]
                         if (item["author"] or {}).get("__typename") == "User" and _login(item["author"]) != viewer})
        last_copilot = max(index for index, item in enumerate(comments)
                           if (item.get("pullRequestReview") or {}).get("isCopilotCodeReview"))
        answered = any(_login(item["author"]) == viewer for item in comments[last_copilot + 1:])
        threads.append({
            "id": thread["id"], "path": thread["path"], "line": thread["line"], "resolved": thread["isResolved"],
            "outdated": thread["isOutdated"], "url": comments[0]["url"], "comment": comments[0]["body"],
            "answeredByYou": answered, "yourReplies": [item["body"] for item in mine], "peopleTookPart": people,
            "canReply": thread["viewerCanReply"], "canResolve": thread["viewerCanResolve"],
            "commentsComplete": thread["comments"]["totalCount"] <= len(comments)})
    return {
        "currentCommit": "finished" if current else "pending" if pending else "none", "requestPending": pending,
        "reviews": [{"url": item["url"], "commit": (item["commit"] or {}).get("oid"), "summary": item["body"], "submittedAt": item["submittedAt"]}
                    for item in reviews],
        "openThreads": [item for item in threads if not item["resolved"]],
        "resolvedThreads": sum(item["resolved"] for item in threads)}


def _checks(rollup):
    groups = {"failed": [], "pending": [], "passed": [], "skipped": []}
    for item in rollup:
        if item["__typename"] == "CheckRun":
            workflow = ((item.get("checkSuite") or {}).get("workflowRun") or {}).get("workflow") or {}
            row = {"name": item["name"], "workflow": workflow.get("name"), "url": item["detailsUrl"], "required": item["isRequired"]}
            if item["status"] != "COMPLETED":
                state = "pending"
            else:
                state = {"SUCCESS": "passed", "NEUTRAL": "skipped", "SKIPPED": "skipped"}.get(item["conclusion"], "failed")
                row["conclusion"] = item["conclusion"]
        else:
            row = {"name": item["context"], "workflow": None, "url": item["targetUrl"], "required": item["isRequired"]}
            state = {"SUCCESS": "passed", "PENDING": "pending", "EXPECTED": "pending"}.get(item["state"], "failed")
        groups[state].append(row)
    return groups


def _real_reviews(pr):
    """Reviews that looked at the code. GitHub also stores each reply in a thread as a review, and comments of the PR's own author."""
    author = _login(pr["author"]) if pr["author"] else None
    starts = {(thread["comments"]["nodes"][0].get("pullRequestReview") or {}).get("id")
              for thread in pr["reviewThreads"]["nodes"] if thread["comments"]["nodes"]}
    return [item for item in pr["reviews"]["nodes"] if item["state"] != "PENDING" and (item["isCopilotCodeReview"] or not (
        _login(item["author"]) == author or (item["state"] == "COMMENTED" and not (item["body"] or "").strip() and item["id"] not in starts)))]


def _reviews(pr):
    real = _real_reviews(pr)
    people = [item for item in real if not item["isCopilotCodeReview"]]
    last = max(real, key=lambda item: item["submittedAt"] or "", default=None)
    body = pr["body"] or ""
    # prep-pr always writes the part "Checks and reviews", and adds the invisible line only if a review ran.
    listed = re.search(r"(?m)^<!-- ship-request:reviewed [0-9a-f]{7,40} -->", body) or \
        re.search(r"(?im)^(?!#+[ \t]*checks and reviews[ \t]*\r?$)#+.*\breviews?\b.*$", body)
    open_threads = [{"id": item["id"], "path": item["path"], "line": item["line"], "outdated": item["isOutdated"],
                     "url": item["comments"]["nodes"][0]["url"], "author": _login(item["comments"]["nodes"][0]["author"]),
                     "comment": item["comments"]["nodes"][0]["body"]}
                    for item in pr["reviewThreads"]["nodes"] if not item["isResolved"] and item["comments"]["nodes"]
                    and not (item["comments"]["nodes"][0].get("pullRequestReview") or {}).get("isCopilotCodeReview")]
    return {
        "decision": pr["reviewDecision"],
        "byPeople": [{"author": _login(item["author"]), "state": item["state"], "commit": (item["commit"] or {}).get("oid"),
                      "summary": item["body"], "url": item["url"]} for item in people],
        "lastReviewedCommit": (last["commit"] or {}).get("oid") if last else None,
        "reviewSectionInDescription": listed.group(0).strip() if listed else None,
        "anySign": bool(real or listed), "openDiscussions": open_threads}


def default_message(repo, method):
    """Which message GitHub writes for this merge method if we give none."""
    if method == "rebase":
        return "A rebase keeps the commits and has no message of its own."
    if method == "merge":
        return f"GitHub uses {repo['mergeCommitTitle']} and {repo['mergeCommitMessage']}."
    title, text = repo["squashMergeCommitTitle"], repo["squashMergeCommitMessage"]
    if text == "COMMIT_MESSAGES":
        single = " With a single commit, its message replaces the title of the PR." if title != "PR_TITLE" else ""
        return f"GitHub uses {title} and {text}. It joins all commit messages.{single}"
    if text == "PR_BODY":
        return f"GitHub uses {title} and {text}. It copies the whole description, including hidden comments."
    return f"GitHub uses {title} and {text}."


def _co_authors(pr):
    """Trailers for the other people who wrote commits. GitHub adds them only to its own message, so ours has to name them."""
    people = [person for node in pr["authorCommits"]["nodes"] for person in node["commit"]["authors"]["nodes"] if person["name"] and person["email"]]
    author = pr["author"] or {}

    def login(person):
        return (person.get("user") or {}).get("login")

    # Somebody can also commit with an address that GitHub does not know. Then only the name says who it is.
    accounts = {name: login(person) for person in people if login(person) for name in (person["name"], login(person))}
    accounts.update({person["name"]: author["login"] for person in people if author and login(person) == author["login"]})
    accounts.update({name: author["login"] for name in (author.get("name"), author.get("login")) if name})
    found = {}
    for person in people:
        line = f"{person['name']} <{person['email']}>"
        key = login(person) or accounts.get(person["name"]) or person["email"].lower()
        if TOOL_AUTHOR.search(line) or (author and key == author["login"]):
            continue
        # The address that GitHub made for this person keeps their own one out of the target branch. An unknown one gives no credit.
        rank = (1 + line.endswith(NO_REPLY)) if login(person) else 0
        if key not in found or rank > found[key][0]:
            found[key] = (rank, line)
    return [f"Co-authored-by: {line}" for _, line in found.values()]


def _squash_message(pr):
    """The parts of our own squash message that come from GitHub. The skill adds the release notes."""
    suffix = f"(#{pr['number']})"
    title = pr["title"].strip()
    return {"title": title if title.endswith(suffix) else f"{title} {suffix}", "coAuthors": _co_authors(pr)}


def read_pr(root, number, repo=None):
    repo = repo or repository(root)
    owner, name = repo.split("/")
    result = gh("api", "graphql", "-F", f"query=@{DATA}/pr.graphql", "-f", f"owner={owner}", "-f", f"repo={name}",
                "-F", f"number={number}", cwd=root)
    try:
        answer = json.loads(result.out)
    except ValueError:
        answer = {}
    data = (answer.get("data") or {}).get("repository") or {}
    pr = data.get("pullRequest")
    if not pr:
        messages = [item.get("message", "") for item in answer.get("errors", [])] or [result.err.strip()]
        raise Problem(f"PR #{number} in {repo} cannot be read: {'; '.join(messages)}")
    viewer = answer["data"]["viewer"]["login"]
    commit = pr["commits"]["nodes"][0]["commit"] if pr["commits"]["nodes"] else {}
    contexts = (commit.get("statusCheckRollup") or {}).get("contexts") or {"totalCount": 0, "nodes": []}
    incomplete = [title for title, part in (("reviews", pr["reviews"]), ("review threads", pr["reviewThreads"]),
                                            ("checks", contexts), ("files", pr["files"])) if part["totalCount"] > len(part["nodes"])]
    if any(part["totalCount"] > len(part["nodes"]) for part in [pr["authorCommits"], *(node["commit"]["authors"] for node in pr["authorCommits"]["nodes"])]):
        incomplete.append("co-authors")
    if answer.get("errors"):
        incomplete.append("GitHub errors: " + "; ".join(item.get("message", "") for item in answer["errors"]))
    auto = pr["autoMergeRequest"]
    files = [item["path"] for item in pr["files"]["nodes"]]
    return {
        "repository": repo, "number": pr["number"], "id": pr["id"], "url": pr["url"], "title": pr["title"], "body": pr["body"],
        "state": pr["state"], "draft": pr["isDraft"], "author": _login(pr["author"]), "yours": _login(pr["author"]) == viewer, "you": viewer,
        "base": pr["baseRefName"], "baseCommit": pr["baseRefOid"], "head": pr["headRefName"], "headCommit": pr["headRefOid"],
        "fork": pr["isCrossRepository"], "headRepository": (pr["headRepository"] or {}).get("nameWithOwner"),
        "canPushToFork": pr["maintainerCanModify"], "basedOnDefaultBranch": pr["baseRefName"] == (data["defaultBranchRef"] or {}).get("name"),
        "mergedAt": pr["mergedAt"], "mergeCommit": (pr["mergeCommit"] or {}).get("oid"),
        "mergeable": pr["mergeable"], "mergeState": pr["mergeStateStatus"],
        "mergesByItself": {"autoMerge": bool(auto), "turnedOnBy": _login(auto["enabledBy"]) if auto else None,
                           "inQueue": pr["isInMergeQueue"], "queue": pr["mergeQueueEntry"]},
        "checks": {**_checks(contexts["nodes"]), "commit": commit.get("oid"), "none": contexts["totalCount"] == 0},
        "reviews": _reviews(pr), "copilot": _copilot(pr, viewer),
        "issues": pr["closingIssuesReferences"]["nodes"], "files": files, "squashMessage": _squash_message(pr),
        "notesFiles": [path for path in files if re.fullmatch(r"_PR\d*_CHANGELOG\.md", path)],
        "ownNotesFile": notes.file_name(number) in files,
        "repositorySettings": {
            "private": data["isPrivate"], "deleteBranchOnMerge": data["deleteBranchOnMerge"], "permission": data["viewerPermission"],
            "methods": [method for method, key in (("squash", "squashMergeAllowed"), ("merge", "mergeCommitAllowed"), ("rebase", "rebaseMergeAllowed")) if data[key]],
            "defaultMessage": {method: default_message(data, method) for method in ("squash", "merge", "rebase")}},
        "incomplete": incomplete}


def _api(root, path):
    result = gh("api", path, cwd=root)
    try:
        content = json.loads(result.out)
    except ValueError:
        content = None
    if result.ok:
        return content, None
    message = content.get("message") if isinstance(content, dict) else None
    return None, message or result.err.strip() or "unknown error"


def protection(root, branch, repo=None):
    """What protects the target branch, and whether another merge can slip in between check and merge."""
    repo, name = repo or repository(root), quote(branch, safe="")
    rules, rules_error = _api(root, f"repos/{repo}/rules/branches/{name}")
    classic, classic_error = _api(root, f"repos/{repo}/branches/{name}/protection")
    unreadable = [text for text in (rules_error, None if classic_error == "Branch not protected" else classic_error) if text]
    queue, current, required, approvals, dismiss = False, False, set(), 0, False
    methods = ["squash", "merge", "rebase"]
    for rule in rules or []:
        parameters = rule.get("parameters") or {}
        if rule["type"] == "merge_queue":
            queue = True
        elif rule["type"] == "required_status_checks":
            current = current or bool(parameters.get("strict_required_status_checks_policy"))
            required.update(item["context"] for item in parameters.get("required_status_checks", []))
        elif rule["type"] == "pull_request":
            approvals = max(approvals, parameters.get("required_approving_review_count") or 0)
            dismiss = dismiss or bool(parameters.get("dismiss_stale_reviews_on_push"))
            methods = [method for method in methods if method in (parameters.get("allowed_merge_methods") or methods)]
        elif rule["type"] == "required_linear_history":
            methods = [method for method in methods if method != "merge"]
    by_rules = current
    if classic:
        checks = classic.get("required_status_checks") or {}
        current = current or bool(checks.get("strict"))
        required.update(checks.get("contexts") or [])
        reviews = classic.get("required_pull_request_reviews") or {}
        approvals = max(approvals, reviews.get("required_approving_review_count") or 0)
        dismiss = dismiss or bool(reviews.get("dismiss_stale_reviews"))
        if (classic.get("required_linear_history") or {}).get("enabled"):
            methods = [method for method in methods if method != "merge"]
        if not by_rules and not (classic.get("enforce_admins") or {}).get("enabled"):
            current = False  # only administrators can read this, and the protection does not bind them
    # "Up to date" protects only if at least one check is required: GitHub ignores it otherwise.
    kind = "queue" if queue else "protected" if current and required else "gap"
    return {"branch": branch, "race": kind, "mergeQueue": queue, "mustBeUpToDate": current, "requiredChecks": sorted(required),
            "requiredApprovals": approvals, "pushDismissesApprovals": dismiss, "methods": methods, "unreadable": unreadable}


def merged_titles(root, repo=None, limit=100, without=None):
    """Titles of the latest merged PRs, to find numbers that are taken although their tag is missing."""
    arguments = ["pr", "list", "--state", "merged", "--limit", str(limit), "--json", "number,title"]
    result = gh(*arguments, *(["--repo", repo] if repo else []), cwd=root)
    if not result.ok:
        raise Problem("The merged PRs cannot be listed: " + result.err.strip())
    return [item["title"] for item in json.loads(result.out) if item["number"] != without]


def stack(root, number, repo=None):
    """Native membership is distinct from merely targeting another open branch."""
    if number < 1:
        raise Problem("Give a positive PR number.")
    repo = repo or repository(root)
    stacks, error = _api(root, f"repos/{repo}/stacks?pull_request={number}")
    if error:
        return {"available": False, "reason": error}
    if not isinstance(stacks, list) or len(stacks) > 1:
        raise Problem("Cannot establish a unique stack.")
    if not stacks:
        return {"available": True, "stack": None}
    item = stacks[0]
    if not isinstance(item, dict) or not item.get("number") or not (item.get("base") or {}).get("ref"):
        raise Problem("GitHub did not return a stack number and target.")
    layers = item.get("pull_requests") or []
    if not all(isinstance(layer, dict) and layer.get("number") for layer in layers):
        raise Problem("GitHub returned an incomplete stack.")
    numbers = [pr["number"] for pr in layers]
    if number not in numbers:
        raise Problem("The stack does not contain the requested PR.")
    pos = numbers.index(number)
    return {"available": True, "stack": item["number"], "base": item["base"]["ref"], "layers": numbers,
            "parents": [pr["number"] for pr in layers[:pos] if not pr.get("merged_at")],
            "above": numbers[pos+1:]}

"""Command line of the helper program. Prints JSON, except where a text for the user is asked for.

Everything after `--` are the arguments of the skill call, so that its flags count as settings.
"""
import argparse
import json
import os
import sys
import tempfile
import time

from . import checks, ci, coverage, doctor, documentation, flags, github, golang, install, integration, naming, notes, records, release, reviewers, scheduling, settings, situation, skills, versions
from .util import Problem, hide_secrets, inside, read_text, repo_root, resolve, show_file, target_ref, time_limit, turn_hooks_off, without_secrets, write_atomic

SKILLS = naming.NAMES


def _context(options):
    """Settings of this run, with the flags of the skill call applied."""
    parsed = flags.parse(options.skill, options.arguments)
    loaded = settings.for_repository(options.base, parsed["overrides"], options.own_pr)
    return parsed, loaded


def _harness(options):
    name = options.harness or doctor.detect_harness()
    if not name:
        raise Problem("Say which harness runs this skill: --harness " + ", ".join(skills.HARNESSES) + ".")
    return name


def _loaded(options):
    return options.loaded.split(",") if options.loaded is not None else None


def _source(options, root, target, loaded):
    source = versions.effective_source(root, target, loaded["values"]["project"]["versionSource"])
    changelog = notes.effective_changelog(root, target, loaded["values"]["project"]["changelog"])
    return source, changelog


def _need(value, question):
    if value is None:
        raise Problem(question, ask=True)
    return value


def cmd_help(options):
    return naming.rename(flags.usage(options.skill), naming.own_prefix())


def cmd_skill_version(options):
    return naming.rename(flags.version_text(options.skill), naming.own_prefix())


def cmd_args(options):
    parsed = flags.parse(options.skill, options.arguments)
    if parsed["mode"] not in ("help", "skill-version"):
        settings._override_tree(parsed["overrides"])  # report a wrong value now, not in the middle of the run
    if parsed["mode"] in ("run", "dry-run"):
        refs = [parsed["pr"], parsed["options"].get("stack-on"), *parsed.get("queue", [])]
        for key in ("after", "after-release"):
            refs.extend(parsed["options"].get(key, []))
        repositories = {ref["repository"] for ref in refs if ref and ref.get("repository")}
        here = github.repository(repo_root()) if repositories else None
        for repo in sorted(repositories):
            if here.lower() != repo.lower():
                raise Problem(f"This PR belongs to {repo}, but this folder is {here}. Run the skill in a clone of that repository.")
    if parsed["mode"] not in ("help", "skill-version"):
        if "prefix" in parsed["options"] and not parsed["options"]["prefix"]:
            parsed["options"]["prefix"] = install.proposed_prefix(skills.current_root())
        parsed["names"] = naming.names(options.harness or doctor.detect_harness(), skills.current_root())
    return parsed


def cmd_settings(options):
    parsed, loaded = _context(options)
    root, target = loaded["root"], loaded["target"]
    if options.action == "questions":
        versioned = not loaded["values"]["mergePr"]["deferRelease"] and loaded["values"]["mergePr"]["versionPerPr"] and (
            not root or versions.effective_source(root, target, loaded["values"]["project"]["versionSource"]) != "none")
        return {"questions": settings.merge_questions(loaded, parsed["overrides"], not options.no_race, versioned)}
    source, changelog = _source(options, root, target, loaded) if root else (None, None)
    questions = []
    if root and source is None:
        questions.append("There is no VERSION file. Where should versions come from?")
    if root and changelog is None:
        questions.append("There is no CHANGELOG.md. Where should release notes go?")
    return {key: value for key, value in loaded.items() if key != "repository"} | {
        "options": parsed["options"], "pr": parsed["pr"], "versionSource": source, "changelog": changelog, "missing": questions}


def cmd_config(options):
    parsed, loaded = _context(options)
    extra, root = [], loaded["root"]
    if root:
        steps, _, _ = checks.collect(root, loaded["values"]["project"]["checks"], (), loaded["target"])
        extra += ["", "Checks"]
        extra += [f"  {step['id'].ljust(24)}{step['kind'].ljust(11)}{json.dumps(hide_secrets(step['run']))}  {step['source']}" for step in steps] or ["  none found"]
    harness = options.harness or doctor.detect_harness()
    if harness:
        extra += ["", f"Reviewer skills in {harness}"]
        for item in skills.find(harness, root, doctor.chosen_skills(loaded["values"])).values():
            extra.append(f"  {item['title'].ljust(35)}{item['skill']['name'] if item['skill'] else item['state']}")
    asking = options.skill if "merge-pr" in flags.parts_of(options.skill) else "merge-pr"
    return settings.config_text(loaded, extra, naming.names(harness, root)[asking] or asking)


def cmd_save(options):
    if options.to == "home":
        path, name = settings.home_path(), "~/" + settings.FILE
    else:
        path, name = inside(repo_root(), settings.FILE), settings.FILE
    return settings.save(path, settings.parse_assignments(options.assignments), name)


def cmd_dependencies(options):
    parsed, loaded = _context(options)
    return doctor.dependencies(_harness(options), loaded["values"], loaded["root"], _loaded(options), not options.no_github, parsed,
                               check_updates=not options.skip_update_check)


def cmd_doctor(options):
    parsed = flags.parse(options.skill, options.arguments)
    return doctor.text(_harness(options), parsed["overrides"], options.base, _loaded(options), parsed, check_updates=not options.skip_update_check)[0]


def _comparison_base(options, loaded, head="HEAD"):
    """Policy always comes from --base. Only the comparison can use the pinned stack parent."""
    if options.stack_range is None:
        return loaded["target"]
    return integration.stack_parent(loaded["root"] or repo_root(), loaded["target"], options.stack_range, head)


def cmd_situation(options):
    _, loaded = _context(options)
    root = loaded["root"] or repo_root()
    return situation.read(root, _comparison_base(options, loaded), options.pr)


def cmd_writers(options):
    root = repo_root()
    if options.action == "snapshot":
        handle, path = tempfile.mkstemp(prefix="prw-writers-", suffix=".json")
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(situation.snapshot(root), file)
        return {"snapshot": path}
    if not options.since:
        raise Problem("compare needs --since <snapshot file>.")
    return situation.compare(root, situation.load_snapshot(options.since), options.mine)


def _steps(options):
    parsed, loaded = _context(options)
    root = loaded["root"] or repo_root()
    extra = []
    if options.steps:
        try:
            extra = json.loads(sys.stdin.read() if options.steps == "-" else read_text(options.steps))
        except ValueError as error:
            raise Problem(f"--steps is not valid JSON: {error}")
        rules = settings.schema()
        errors = settings.validate(extra, {"type": "array", "items": {"$ref": "#/$defs/step"}}, rules, "steps")
        if errors:
            raise Problem("; ".join(f"{path} {message}" for path, message in errors))
    steps, hints, merged = checks.collect(root, loaded["values"]["project"]["checks"], extra, loaded["target"])
    retest = bool(parsed["options"].get("retest")) or not loaded["values"]["project"]["reuseResults"]
    return root, steps, hints, merged, retest, parsed, loaded["fixesAllowed"]


def cmd_checks(options):
    root, steps, hints, merged, retest, parsed, fixes = _steps(options)
    if options.action == "plan":
        return {"steps": checks.plan(root, steps, retest, bool(parsed["options"].get("quick"))), "sameSteps": merged, "alsoInCI": hints}
    aliases = {item["id"]: item["sameAs"] for item in merged}
    wanted = aliases.get(options.step, options.step)
    step = next((step for step in steps if step["id"] == wanted), None)
    if not step:
        raise Problem(f"There is no step {options.step!r}. Known: {', '.join(step['id'] for step in steps) or 'none'}.")
    if options.action == "note":
        if not options.result:
            raise Problem("note needs --result passed or failed.")
        return checks.note(root, step, options.result, options.observed_by, options.commit, options.platform)
    return checks.run_step(root, step, options.skill, retest, options.check_only or not fixes, options.confirmed, options.force)


def cmd_coverage(options):
    _, loaded = _context(options)
    project = loaded["values"]["project"]
    return coverage.measure(loaded["root"], _comparison_base(options, loaded), options.profile, project["coverageMinimum"], project["coverageTarget"])


def cmd_version(options):
    parsed, loaded = _context(options)
    root, target = loaded["root"] or repo_root(), loaded["target"]
    source, changelog = _source(options, root, target, loaded)
    if loaded["values"]["mergePr"]["deferRelease"]:
        return {"source": source, "next": None, "why": "Keep the numbered notes for a batch release."}
    source = _need(source, "There is no VERSION file. Ask where versions should come from, and save the answer.")
    if source == "none":
        return {"source": "none", "next": None, "why": "This repository has no versions."}
    if not loaded["values"]["mergePr"]["versionPerPr"]:
        return {"source": source, "next": None, "why": "mergePr.versionPerPr is off: notes are collected under Unreleased."}
    titles = list(options.title)
    if options.github:
        titles += github.merged_titles(root, without=options.pr)
    configured = loaded["values"]["prepPr"]["bump"]
    found = notes.find(root, options.pr, target)
    stored = found.get("notes") or {}
    # Flags win, then the notes file, then the setting, then the type of change.
    bump, exact = parsed["options"].get("bump"), parsed["options"].get("version")
    from_notes = not bump and not exact and not options.change
    if from_notes:
        bump, exact = stored.get("bump"), stored.get("version")
    if not bump and not exact and configured not in ("auto", "smallest"):
        bump = configured
    result = versions.suggest(root, target, source, changelog, titles, options.change, bump, exact, configured == "smallest",
                              tagged=loaded["values"]["mergePr"]["tag"] != "never")
    result["source"] = source
    result["manifests"] = versions.manifests(root, target, result["current"], loaded["values"]["project"]["manifests"], source) if result["current"] else []
    if exact:
        # A number supplied by the user is already a decision. A PR cannot authorize its own exact version.
        result["confirm"] = result["confirm"] or from_notes
    elif loaded["values"]["mergePr"]["confirmVersion"] and not result.get("skippedVersions"):
        result["confirm"] = True
    if versions.is_shallow(root):
        result["questions"].append("This is a shallow clone, so tags can be missing. Run git fetch --unshallow --tags.")
    return result


def cmd_notes(options):
    _, loaded = _context(options)
    root = loaded["root"] or repo_root()
    found = notes.find(root, options.pr, _comparison_base(options, loaded))
    if options.action == "read":
        return found
    name = options.file or found["file"] or found["expected"]
    if name in found["inherited"] or name not in (found["expected"], found["file"]):
        raise Problem(f"{name} does not belong to this PR.")
    path = inside(root, name)
    text = notes.set_header(path, options.bump, options.reason, options.exact)
    if not os.path.isfile(path):
        raise Problem(f"{os.path.basename(path)} does not exist. Write the notes first.")
    write_atomic(path, text)
    return {"file": os.path.basename(path), **notes.parse(text)}


def cmd_release(options):
    if options.action not in ("verify", "resume") and (options.pre_merge_tag is not None or options.tag_base is not None):
        raise Problem("Use --pre-merge-tag and --tag-base only with release resume or verify.")
    _, loaded = _context(options)
    root, target = loaded["root"] or repo_root(), loaded["target"]
    if options.action == "changes":
        return release.changes(root, target, _need(options.since, "changes needs --since <commit of the PR before this run>."), options.commit or "HEAD")
    source, changelog = _source(options, root, target, loaded)
    if options.action == "find":
        return {"prepared": release.find_prepared(root, target, options.pr, options.commit or "HEAD", source, changelog)}
    if options.action == "text":
        _need(options.version, "text needs --version.")
        text = notes.section(show_file(root, options.commit or target, changelog), options.version) if changelog not in (None, "none") else None
        if not text:
            raise Problem(f"The changelog contains no section for {options.version}.")
        return text
    deferred = loaded["values"]["mergePr"]["deferRelease"]
    if not deferred or options.action not in ("verify", "prepare") or options.pre_merge_tag:
        source = _need(source, "There is no VERSION file. Ask where versions should come from, and save the answer.")
        changelog = _need(changelog, "There is no CHANGELOG.md. Ask where release notes should go, and save the answer.")
    if options.action == "prepare":
        if deferred:
            raise Problem("Keep numbered notes for a batch release. Skip release preparation.")
        version = options.version
        if version and not options.manifest:
            current = versions.survey(root, target, source, changelog)["current"]
            manifests = versions.manifests(root, target, current.text, loaded["values"]["project"]["manifests"], source) if current else []
        else:
            manifests = options.manifest
        command = loaded["values"]["project"]["prepareCommand"]
        trust = checks.mark_trust(root, checks.normalize({"id": "prepareCommand", "run": command}, "settings"), target) if command else None
        answer = release.prepare(root, options.pr, source, changelog, version, options.date, manifests if version else (), target=target)
        if trust:
            answer["prepareCommand"] = {key: hide_secrets(trust[key]) for key in ("run", "trusted", "trustReason")}
        return answer
    if options.action == "check":
        allowed = [name for name in (versions.source_file(source), changelog if changelog != "none" else None, *options.manifest) if name]
        return release.check_commit(root, options.commit or "HEAD", options.pr, allowed)
    resume = options.action == "resume"
    if resume:
        if not target or not target.startswith("origin/"):
            raise Problem("Resuming a tagged PR needs a fetched target branch. Fetch it from origin and give --base.")
        target = f"refs/remotes/{target}"
    if not options.commit or not options.tested:
        raise Problem(f"{options.action} needs --commit <{'current PR head' if resume else 'merged'}> and --tested <commit>.")
    titles = github.merged_titles(root, without=options.pr) if options.github else []
    mirrors = options.manifest or loaded["values"]["project"]["manifests"]
    return release.verify(root, options.commit, options.tested, options.pr, options.version, changelog, [*titles, *options.title],
                          source, () if mirrors == "auto" else mirrors, pre_merge_tag=options.pre_merge_tag,
                          tag_base=options.tag_base, open_target=target if resume else None, deferred=deferred)


def cmd_go(options):
    root = repo_root()
    if options.action == "modules":
        return {"modules": golang.modules(root)}
    return golang.tags(root, _need(options.version, "tags needs --version."), options.include)


def cmd_batch(options):
    parsed, loaded = _context(options)
    if options.action == "collect" and parsed["mode"] != "run":
        raise Problem("Use batch plan in read-only modes.")
    root = loaded["root"] or repo_root()
    if options.action == "check":
        return notes.pending(root, options.commit or "HEAD", _need(options.pr, "check needs --pr."))
    return notes.batch(root, loaded["target"], collect=options.action == "collect", check_draft=options.action == "check-draft")


def cmd_github(options):
    root = repo_root()
    if options.action == "ci":
        with time_limit(options.started + 15):
            return ci.snapshot(root, options.repo, options.commit, options.workflow, options.event)
    if options.action == "find":
        return github.find_number(root, options.branch)
    if options.action == "stack":
        return github.stack(root, _need(options.pr, "stack needs --pr."), options.repo)
    if options.action == "protection":
        return github.protection(root, _need(options.branch, "protection needs --branch."), options.repo)
    return github.read_pr(root, _need(options.pr, "pr needs --pr."), options.repo)


def _refuse_combined_skill(options):
    """Stop if the call does not name the part that is running, because the parts review different changes."""
    parts = flags.parts_of(options.skill)
    if parts:
        raise Problem(f"Say which part of {naming.own_name(options.skill)} is running: --skill {' or --skill '.join(parts)}, and pass only its arguments.")


def cmd_schedule(options):
    _refuse_combined_skill(options)
    parsed, loaded = _context(options)
    if options.skill == "document-pr":
        raise Problem(f"{naming.own_name('document-pr')} does not start reviews.")
    root, target = loaded["root"] or repo_root(), _comparison_base(options, loaded)
    harness = _harness(options)
    candidate = scheduling.candidate(root, target, options.candidate)
    if parsed["mode"] != "dry-run" and situation.status(root):
        raise Problem("The candidate has uncommitted changes. Stop readers and check the working tree.")
    if (options.running or options.done) and not options.candidate:
        raise Problem("Pass --candidate with the original commit range when updating the queue.")
    if options.round is None and (options.recheck or options.skill == "merge-pr"):
        # Without it, a later round would count as the first one, and the limit would never apply.
        raise Problem("Pass --round with --recheck and in merge-pr. The first review is round 1, each later one is one more.")
    reviews = scheduling.effective_reviews(loaded["values"], parsed)
    jobs, writer, skipped = scheduling.select(
        reviews, parsed, harness, risk=options.risk, domains=options.domain, consequential=options.consequential,
        spec=not options.no_spec, recheck=options.recheck)
    missing = {}
    if options.skill == "merge-pr" and "security-review" in jobs:
        missing["security-review"] = "Claude's security review cannot be limited to the merge patch."
    selected = jobs.keys() & set(scheduling.specialists())
    if selected:
        found = skills.find(harness, root, doctor.chosen_skills(loaded["values"]), _loaded(options))
        skill = found["gstackReview"]["skill"]
        for name, path in skills.checklists(skill, sorted(selected), root).items():
            if path:
                jobs[name]["checklist"] = path
            else:
                missing[name] = "Missing or unusable checklist. Check the gstack installation."
    failed = scheduling.failed_jobs(options.failed, jobs, writer)
    unavailable_writer = writer is not None and "code-review" in failed
    if unavailable_writer:
        writer = None
        failed.remove("code-review")
    queue = scheduling.refill(reviews, jobs, running=options.running, done=options.done,
                              failed=failed | missing.keys(), capacity=options.capacity,
                              providers=options.provider_limit, workers=options.workers, opaque=options.opaque,
                              elapsed=options.elapsed, round_number=1 if options.round is None else options.round)
    if unavailable_writer:
        queue["incomplete"].append("code-review")
    policy = reviews["onMissing"]
    if missing and (policy == "stop" or (policy == "ask" and missing.keys() - failed)):
        queue.update(start=[], shareResultsFrom=[], action=policy)
    return {**queue, "candidate": candidate, "jobs": jobs, "claudeFix": writer, "skipped": skipped, "missing": missing}


def cmd_review(options):
    if options.remaining is not None and options.remaining <= 0:
        raise Problem("No review time remains.")
    if options.kind in scheduling.SERVICES:
        turn_hooks_off()
    with time_limit(None if options.remaining is None else options.started + options.remaining):
        loaded = _review_context(options)
    root = loaded["root"]
    if options.kind in scheduling.SERVICES:
        os.chdir(root)  # the current folder can disappear during the review, and Git would no longer start
    answer = _run_review(options, loaded)
    if options.candidate:
        try:
            with time_limit(time.monotonic() + reviewers.VERIFY_SECONDS):
                scheduling.candidate(root, _comparison_base(options, loaded), options.candidate)
        except (Problem, OSError) as error:
            if options.kind not in scheduling.SERVICES:
                raise
            # The review can have cost something, so its answer is not lost.
            answer.update(problem=" ".join(filter(None, (answer["problem"], str(error)))), usable=False)
    return answer


def _review_context(options):
    """The settings, if this review may start."""
    _refuse_combined_skill(options)
    parsed, loaded = _context(options)
    if parsed["mode"] != "run":
        raise Problem(f"With --{parsed['mode']}, no reviewer runs.")
    if options.skill == "merge-pr" and options.kind != "adversarial":
        raise Problem(f"{options.kind} cannot be limited to the merge patch. Report it as unavailable.")
    root = loaded["root"] = loaded["root"] or repo_root()
    if options.kind in scheduling.SERVICES:
        # They send the code to other companies, and can cost money, so a wrong call must not start them.
        if not scheduling.effective_reviews(loaded["values"], parsed)[options.kind]["enabled"]:
            raise Problem(f"{options.kind} is turned off for this call. --{options.kind} turns it on.")
        if not options.candidate:
            raise Problem(f"{options.kind} needs --candidate, so that nothing else is sent than what was looked at.")
    if options.candidate:
        scheduling.candidate(root, _comparison_base(options, loaded), options.candidate)
        if situation.status(root):
            raise Problem("The candidate changed before review. Stop readers and check the working tree.")
    if not loaded["target"] or not resolve(root, loaded["target"]):
        raise Problem("The target branch is not known. Use --base.")
    return loaded


def _run_review(options, loaded):
    root, target, reviews = loaded["root"], _comparison_base(options, loaded), loaded["values"]["reviews"]

    def timeout(rules):
        """The minutes that are left. What this call did before the review counts too."""
        seconds = rules["timeoutMinutes"] * 60
        left = min(seconds, seconds if options.remaining is None else options.remaining) - (time.monotonic() - options.started)
        if left <= 0:
            raise Problem("No review time remains.")
        return left / 60

    head = "HEAD"
    if options.candidate:
        target, head = options.candidate.split("...")
    if options.patch and options.kind != "adversarial":
        raise Problem("--patch is only supported for the adversarial review.")
    if options.kind in scheduling.SERVICES:
        rules = reviews[options.kind]
        common = {"secrets_approved": options.secrets_approved, "timeout_minutes": timeout(rules)}
        if options.kind == "coderabbit":
            return reviewers.coderabbit(root, target, head, **common)
        return reviewers.greptile(root, target, head, tier=rules["tier"], **common)
    if options.kind == "adversarial":
        patch = read_text(options.patch) if options.patch else None
        if (options.skill == "merge-pr" or options.patch) and not (patch or "").strip():
            raise Problem("Give --patch with only the changes made during the merge.")
        rules = reviews["adversarial"]
        reviewer = options.reviewer or doctor.needed(loaded["values"], _harness(options))["adversarialReviewer"]
        if reviewer not in ("codex", "claude"):
            raise Problem("Say who reviews: --reviewer codex or claude.")
        request = read_text(options.request) if options.request else None
        prompt = reviewers.adversarial_prompt(target, request, options.risk, patch, head=head)
        common = {"model": rules["model"], "effort": rules["effort"], "timeout_minutes": timeout(rules)}
        if reviewer == "codex":
            return reviewers.codex(root, prompt, change_in_prompt=bool(patch), **common)
        return reviewers.claude(root, "adversarial", target, prompt=prompt, **common)
    rules = reviews["claudeCodeReview" if options.kind == "code-review" else "security"]
    fix = options.kind == "code-review" and loaded["claudeCodeReviewFixes"] and not (options.read_only or options.candidate)
    return reviewers.claude(root, options.kind, target, head=head, level=rules.get("level", "medium"), fix=fix, model=rules["model"],
                            effort=rules["effort"], timeout_minutes=timeout(rules))


def cmd_document(options):
    parsed, loaded = _context(options)
    if parsed["mode"] != "run":
        raise Problem(f"With --{parsed['mode']}, nobody writes documentation.")
    rules = loaded["values"]["documentation"]
    level = "essential" if parsed["options"].get("quick") else rules["level"]
    root = loaded["root"] or repo_root()
    commit = None
    if options.commit is not None:
        commit = resolve(root, options.commit)
        if not commit:
            raise Problem(f"The commit {options.commit} does not exist here.")
    target = _comparison_base(options, loaded, commit or "HEAD")
    how = (target, rules["models"], options.stage, level, read_text(options.brief), rules["timeoutMinutes"])
    return documentation.propose(root, commit, *how) if commit else documentation.write(root, *how)


def cmd_install(options):
    if options.action == "copy":
        if options.prefix == "":
            raise Problem("--prefix is empty. Use --no-prefix for the names without a prefix.")
        prefix = "" if options.no_prefix else options.prefix
        return install.copy(options.folder, options.name, options.replace, prefix, skills.current_root())
    if options.action == "antigravity":
        return install.unregister_antigravity_skills() if options.remove else install.register_antigravity_skills()
    _, loaded = _context(options)
    found = doctor.harnesses()
    # The app of the current harness can be there without its terminal program.
    present = [name for name, item in found.items() if item["state"] != "not installed" or name == doctor.detect_harness()]
    return {"harnesses": found, "missingSkills": {name: install.missing(name, loaded["values"], loaded["root"]) for name in present},
            "ownSkills": install.status(loaded["root"]), "proposedPrefix": install.proposed_prefix(loaded["root"]),
            "antigravityPlugin": naming.antigravity_plugin_status()}


def cmd_target(options):
    root = repo_root()
    ref = target_ref(root, options.base)
    return {"target": ref, "commit": resolve(root, ref) if ref else None}


def cmd_record(options):
    root = repo_root()
    return {"file": records.git_path(root, records.RECORD), "records": records.read(root)}


def _parser():
    parser = argparse.ArgumentParser(prog="prw.py", description="Exact, repeatable parts of Ship Request. Never writes to GitHub.",
                                     epilog="Everything after -- are the arguments of the skill call.")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    def add(name, function, help_text, actions=None):
        command = commands.add_parser(name, help=help_text, description=help_text)
        if actions:
            command.add_argument("action", choices=actions)
        command.add_argument("--skill", choices=SKILLS, default="prep-pr", help="the skill that runs")
        command.add_argument("--base", help="target branch, such as the target of the existing PR")
        command.add_argument("--own-pr", action="store_true", help="the PR is in this repository and by the user")
        if name in ("schedule", "review", "notes", "document", "situation", "coverage"):
            command.add_argument("--stack-range", help="pinned ultimate-target SHA...parent SHA for a stacked child")
        command.set_defaults(function=function)
        return command

    def harness(command):
        command.add_argument("--harness", choices=skills.HARNESSES)
        command.add_argument("--loaded", help="comma-separated names of the skills loaded in this session")

    add("usage", cmd_help, "print what --help prints")
    add("skill-version", cmd_skill_version, "print what --skill-version prints")
    command = add("args", cmd_args, "read and check the arguments of a skill call, and tell what these skills are called here")
    command.add_argument("--harness", choices=skills.HARNESSES)
    command = add("settings", cmd_settings, "effective settings, or the merge settings to ask about", ("show", "questions"))
    command.add_argument("--no-race", action="store_true", help="GitHub protects the target, so targetRace does not matter")
    harness(add("config", cmd_config, "the text of --config"))
    command = add("save", cmd_save, "save settings, and nothing else")
    command.add_argument("--to", choices=("repository", "home"), default="repository")
    command.add_argument("assignments", nargs="+", metavar="setting=value")
    command = add("dependencies", cmd_dependencies, "check only what this run uses")
    command.add_argument("--no-github", action="store_true")
    for check in (command, add("doctor", cmd_doctor, "the text of --doctor")):
        check.add_argument("--skip-update-check", action="store_true", help="skip the optional release lookup")
        harness(check)
    add("target", cmd_target, "the fetched target branch")
    command = add("situation", cmd_situation, "branch, target, conflicts, changes, notes and possible secrets")
    command.add_argument("--pr", type=int)
    command = add("writers", cmd_writers, "notice changes by others", ("snapshot", "compare"))
    command.add_argument("--since", help="file printed by snapshot")
    command.add_argument("--mine", action="append", default=[], help="a file the skill changed itself")
    command = add("checks", cmd_checks, "plan or run checks, or note a result seen elsewhere", ("plan", "run", "note"))
    command.add_argument("step", nargs="?")
    command.add_argument("--steps", help="JSON file (or - for standard input) with steps named by instructions")
    command.add_argument("--check-only", action="store_true", help="never let a step write files")
    command.add_argument("--confirmed", action="store_true", help="the user has confirmed a command that the PR adds or changes")
    command.add_argument("--force", action="store_true", help="run it even if the result is known")
    command.add_argument("--result", choices=("passed", "failed"))
    command.add_argument("--observed-by", choices=("agent", "ci"), default="agent")
    command.add_argument("--commit")
    command.add_argument("--platform", help="operating system of the CI run")
    command = add("coverage", cmd_coverage, "coverage of the changed lines from a Go profile or LCOV file")
    command.add_argument("--profile", action="append", required=True)
    command = add("version", cmd_version, "the next version and everything that needs a question")
    command.add_argument("--change", choices=versions.CHANGES)
    command.add_argument("--pr", type=int)
    command.add_argument("--title", action="append", default=[], help="title of a merged PR")
    command.add_argument("--github", action="store_true", help="also read the titles of merged PRs")
    command = add("notes", cmd_notes, "read the notes file, or set its invisible line", ("read", "mark"))
    command.add_argument("--pr", type=int)
    command.add_argument("--file")
    command.add_argument("--bump", choices=versions.STEPS)
    command.add_argument("--reason")
    command.add_argument("--exact", help="exact version instead of a step")
    command = add("release", cmd_release, "prepare, find or check a release, resume a tagged PR, verify a merge, list changes or print notes", ("prepare", "find", "check", "changes", "resume", "verify", "text"))
    command.add_argument("--pr", type=int)
    command.add_argument("--version")
    command.add_argument("--date")
    command.add_argument("--manifest", action="append", default=[])
    command.add_argument("--commit")
    command.add_argument("--tested")
    command.add_argument("--pre-merge-tag", help="exact tag already pushed on the tested PR commit (resume or verify)")
    command.add_argument("--tag-base", help="target commit recorded before pushing that tag (resume or verify)")
    command.add_argument("--since", help="commit of the PR before this run, for changes")
    command.add_argument("--title", action="append", default=[])
    command.add_argument("--github", action="store_true")
    command = add("go", cmd_go, "Go modules and their tags", ("modules", "tags"))
    command.add_argument("--version")
    command.add_argument("--include", action="append", default=[], help="folder of a module confirmed as released")
    command = add("github", cmd_github, "read a PR, Actions progress or branch protection", ("find", "pr", "ci", "protection", "stack"))
    command.add_argument("--commit", help="ci: full commit SHA for a single Actions snapshot")
    command.add_argument("--workflow", help="ci: workflow filename or ID for a duration preview")
    command.add_argument("--event", help="ci: trigger for the preview, such as pull_request")
    command.add_argument("--pr", type=int)
    command.add_argument("--branch")
    command.add_argument("--repo", help="owner/name, if it is not this repository")
    command = add("schedule", cmd_schedule, "select review jobs and refill the read-only queue without starting reviewers")
    harness(command)
    command.add_argument("--candidate", help="original base...head commit IDs, required when refilling")
    command.add_argument("--risk", action="store_true", help="the change has an adversarial risk")
    command.add_argument("--domain", action="append", default=[], choices=scheduling.specialists(), help="relevant domain for deep review")
    command.add_argument("--consequential", action="store_true", help="consequential change across domains")
    command.add_argument("--no-spec", action="store_true")
    command.add_argument("--recheck", action="store_true", help="only changes made by fixes")
    command.add_argument("--capacity", type=int, help="total safe reader slots, including running jobs")
    command.add_argument("--elapsed", type=int, default=0, help="seconds spent reviewing, fixing and checking")
    command.add_argument("--round", type=int, metavar="N", help="number of this review round, required with --recheck and for merge-pr. Default: 1, the first review")
    for option in ("running", "done", "failed", "opaque", "workers", "provider-limit"):
        command.add_argument("--" + option, action="append", default=[], metavar="NAME=N" if option in ("workers", "provider-limit") else "JOB")
    command = add("review", cmd_review, "run Claude Code, Codex, CodeRabbit or Greptile as reviewer",
                  ("code-review", "security-review", "adversarial", *scheduling.SERVICES))
    command.add_argument("--candidate", help="read-only review of the pinned base...head from schedule")
    command.add_argument("--remaining", type=int, help="seconds remaining in the overall review budget")
    command.add_argument("--read-only", action="store_true", help="without --fix, even if fixes are on")
    command.add_argument("--reviewer", choices=("codex", "claude"))
    command.add_argument("--request", help="file with the original request")
    command.add_argument("--patch", help="file containing just the fixes or conflict resolutions to review")
    command.add_argument("--risk", action="append", default=[])
    command.add_argument("--secrets-approved", metavar="CODE", help="the user agreed to send the files of the answer with this code, although they look like they contain a secret")
    harness(command)
    command = add("document", cmd_document, "let the first working model of documentation.models write the documentation")
    command.add_argument("--stage", choices=("prepare", "release"), default="prepare")
    command.add_argument("--brief", required=True, help="file that describes the change for the writer")
    command.add_argument("--commit", help="document this commit in a temporary copy, and return the changes instead of editing files here")
    command = add("install", cmd_install, "facts for the wizard, copy these skills, or register the Antigravity plugin in skills.json", ("status", "copy", "antigravity"))
    command.add_argument("--name", help="copy only this skill, named without a prefix")
    command.add_argument("--folder")
    command.add_argument("--replace", action="store_true", help="the user agreed to replace another version, or a copy under another name")
    command.add_argument("--remove", action="store_true", help="for install antigravity: remove the plugin entry from ~/.gemini/config/skills.json")
    choice = command.add_mutually_exclusive_group()
    choice.add_argument("--prefix", nargs="?", const=True, help=f"put this in front of the names. Without a value, the one already used, else {naming.PROPOSED_PREFIX}")
    choice.add_argument("--no-prefix", action="store_true", help="use the names without a prefix")
    command = add("batch", cmd_batch, "validate or collect pending notes for one release PR", ("plan", "collect", "check", "check-draft"))
    command.add_argument("--pr", type=int)
    command.add_argument("--commit")
    command = add("integration", integration.command, "order PRs and prepare local rebases",
                  ("plan", "register", "clear", "prepare", "save", "show", "replay", "forget"))
    for flag in ("pr", "after", "after-release", "defer"):
        command.add_argument("--" + flag, type=int, action="append", default=[])
    for flag in ("head", "onto", "boundary", "worktree", "record"):
        command.add_argument("--" + flag)
    add("record", cmd_record, "show the stored check results")
    return parser


def _print_json(answer):
    text = json.dumps(answer, indent=2, ensure_ascii=False)
    try:
        text.encode(sys.stdout.encoding or "utf-8")
    except UnicodeEncodeError:  # the output does not know all characters, and the answer must not be lost
        text = json.dumps(answer, indent=2)
    print(text)


def main(argv):
    started = time.monotonic()
    own, arguments = argv, []
    if "--" in argv:
        position = argv.index("--")
        own, arguments = argv[:position], argv[position + 1:]
    options = _parser().parse_args(own)
    if options.command == "review":
        options.kind = options.action
    options.arguments, options.started = arguments, started
    try:
        if options.command in ("release",) and options.pr is None and options.action != "text":
            raise Problem(f"release {options.action} needs --pr.")
        if options.command == "install" and options.action == "copy" and not options.folder:
            raise Problem("install copy needs --folder.")
        try:
            answer = options.function(options)
        except OSError as error:
            raise Problem(f"{error.strerror or error}: {error.filename}" if error.filename else str(error))
        except UnicodeError as error:
            raise Problem(f"A file is not valid UTF-8: {error}")
    except Problem as problem:
        _print_json({"error": without_secrets(str(problem)), **problem.details})
        return 1
    if isinstance(answer, str):
        sys.stdout.write(answer)
    else:
        _print_json(answer)
    return 0

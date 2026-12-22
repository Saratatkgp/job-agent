"""The Boss's daily run, step by step.

  1. Helper 1 - Job Finder:  collect jobs (career-ops scan + inbox from Apify/Gmail),
                             dedupe, block never-apply companies, basket A/B, score.
  2. Helper 2 - Job Applier: record application results, list what to prepare/apply.
  3. Helper 3 - People Finder: record companies and people, plan next warm-up step.
  4. Tracker, daily message, monthly summary.

At the end it writes work lists (data/<person>/work/*.json) that tell the
Claude agents what to do next: which jobs to score, which to apply to, which
people need drafts today.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date

from .baskets import basket_for
from .digest import daily_message
from .models import Company, Job, Person
from .nurture import advance, due_today, next_step
from .paths import Paths
from .profile import Profile, load_profile
from .scoring import is_blocked, quick_score
from .sources import careerops
from .sources.inbox import read_inbox
from .tracker import Tracker

QUICK_FLOOR = 2.5   # below this quick score a job is not worth an AI score


@dataclass
class RunResult:
    found: int = 0
    new: int = 0
    blocked: int = 0
    shortlisted: int = 0
    basket_a: int = 0
    basket_b: int = 0
    people_added: int = 0
    companies_added: int = 0
    messages: list[str] = field(default_factory=list)
    digest_path: str = ""
    tracker_path: str = ""


# ---------------- Helper 1: Job Finder ----------------
def helper1_find(paths: Paths, profile: Profile, tracker: Tracker, res: RunResult, scan: bool) -> None:
    jobs: list[Job] = []
    if scan:
        ran, msg = careerops.run_scan(paths)
        res.messages.append(msg)
    jobs += careerops.new_jobs_from_history(paths)
    jobs += [Job.from_dict(d) for d in read_inbox(paths, "jobs") if d.get("url") and d.get("title")]
    res.found = len(jobs)

    for job in jobs:
        if is_blocked(job, profile):
            res.blocked += 1
            continue
        job.basket, job.ats = basket_for(job.url)
        if job.score is None:
            job.score, job.score_reason = quick_score(job, profile)
            if job.score < QUICK_FLOOR:
                job.status = "skipped"
        if tracker.upsert_job(job):
            res.new += 1

    # real scores from the Job Finder agent
    for s in read_inbox(paths, "scores"):
        key = s.get("key") or tracker.find_key_by_url(s.get("url", ""))
        if key and s.get("score") is not None:
            tracker.set_score(key, s["score"], s.get("reason", "ai score"))
            if float(s["score"]) < profile.min_score:
                tracker.set_status(key, "skipped", force=True)

    # shortlist today's best, up to the daily cap
    open_short = sum(1 for r in tracker.rows["Jobs"] if r.get("status") == "shortlisted")
    room = max(profile.max_per_day - open_short, 0)
    candidates = [r for r in tracker.rows["Jobs"]
                  if r.get("status") == "new" and r.get("score") not in ("", None)
                  and float(r["score"]) >= profile.min_score]
    candidates.sort(key=lambda r: (not str(r.get("score_reason", "")).startswith("quick"),
                                   float(r["score"])), reverse=True)
    for r in candidates[:room]:
        tracker.set_status(r["key"], "shortlisted")
    short = [r for r in tracker.rows["Jobs"] if r.get("status") == "shortlisted"]
    res.shortlisted = len(short)
    res.basket_a = sum(1 for r in short if r.get("basket") == "A")
    res.basket_b = res.shortlisted - res.basket_a


# ---------------- Helper 2: Job Applier ----------------
def helper2_apply(paths: Paths, profile: Profile, tracker: Tracker, res: RunResult) -> None:
    for a in read_inbox(paths, "applications"):
        key = a.get("key") or tracker.find_key_by_url(a.get("url", ""))
        if not key or not a.get("status"):
            continue
        notes = "; ".join(x for x in (a.get("notes", ""), a.get("cv", ""), a.get("cover_letter", "")) if x)
        tracker.set_status(key, a["status"], notes)


# ---------------- Helper 3: People Finder ----------------
def helper3_people(paths: Paths, profile: Profile, tracker: Tracker, res: RunResult) -> None:
    for c in read_inbox(paths, "companies"):
        if c.get("name"):
            allowed = {f for f in Company.__dataclass_fields__}
            if tracker.upsert_company(Company(**{k: v for k, v in c.items() if k in allowed})):
                res.companies_added += 1

    existing = {r["key"]: r for r in tracker.rows["People"]}
    for p in read_inbox(paths, "people"):
        if not (p.get("name") and p.get("company")):
            continue
        allowed = {f for f in Person.__dataclass_fields__}
        person = Person(**{k: v for k, v in p.items() if k in allowed})
        if p.get("done"):                       # the person did the last action
            old = existing.get(person.key, {})
            person.stage = advance(old.get("stage", person.stage))
        if not p.get("next_action"):
            person.next_action, person.next_action_date = next_step(person.stage)
        if tracker.upsert_person(person):
            res.people_added += 1


# ---------------- work lists for the Claude agents ----------------
def write_work_lists(paths: Paths, profile: Profile, tracker: Tracker) -> None:
    work = paths.data / "work"
    work.mkdir(parents=True, exist_ok=True)
    jobs = tracker.rows["Jobs"]
    to_score = [r for r in jobs if r.get("status") == "new"
                and str(r.get("score_reason", "")).startswith("quick")]
    to_apply = [r for r in jobs if r.get("status") == "shortlisted"]
    people = due_today(tracker.rows["People"])
    lists = {
        "to_score.json": to_score,
        "to_apply.json": {"auto_submit": profile.auto_submit,
                          "basket_a": [r for r in to_apply if r.get("basket") == "A"],
                          "basket_b": [r for r in to_apply if r.get("basket") != "A"]},
        "people_today.json": people,
        "companies.json": tracker.rows["Companies"],
    }
    for name, data in lists.items():
        (work / name).write_text(json.dumps(data, indent=2, default=str, ensure_ascii=False),
                                 encoding="utf-8")


# ---------------- the Boss ----------------
def run(profile_name: str, scan: bool = True, paths: Paths | None = None,
        today: date | None = None) -> RunResult:
    paths = (paths or Paths(profile_name)).ensure()
    profile = load_profile(profile_name, paths.profile_file)
    tracker = Tracker(paths.tracker)
    res = RunResult()

    helper1_find(paths, profile, tracker, res, scan)
    helper2_apply(paths, profile, tracker, res)
    helper3_people(paths, profile, tracker, res)

    today = today or date.today()
    applied_total = sum(1 for r in tracker.rows["Jobs"]
                        if r.get("status") in ("applied", "interview", "rejected", "offer", "hired"))
    tracker.add_log({"date": today.isoformat(), "jobs_found": res.found, "new_jobs": res.new,
                     "basket_a": res.basket_a, "basket_b": res.basket_b,
                     "shortlisted": res.shortlisted, "applied_total": applied_total,
                     "people_added": res.people_added, "notes": " | ".join(res.messages)})
    tracker.rebuild_monthly()
    tracker.save()
    write_work_lists(paths, profile, tracker)

    msg = daily_message(tracker, profile_name, profile.full_name, profile.auto_submit, today)
    digest = paths.reports_daily / f"{today.isoformat()}.md"
    digest.write_text(msg, encoding="utf-8")
    res.digest_path, res.tracker_path = str(digest), str(paths.tracker)
    return res

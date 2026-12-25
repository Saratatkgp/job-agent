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
from .sources import apify, careerops, freehire, jobspy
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
# Score flags from the Job Finder that mean "don't apply" whatever the score (Vaibhav video, 25 Dec):
STOP_FLAGS = {"closed", "title-trap"}

def helper1_find(paths: Paths, profile: Profile, tracker: Tracker, res: RunResult, scan: bool) -> None:
    jobs: list[Job] = []
    if scan:
        ran, msg = careerops.run_scan(paths)
        res.messages.append(msg)
    jobs += careerops.new_jobs_from_history(paths)
    if scan:
        for src in (apify, freehire, jobspy):
            try:
                found, msg = src.search(paths, profile)
            except Exception as e:            # one broken source must not stop the run
                found, msg = [], f"{src.__name__.rsplit('.', 1)[-1]}: failed ({e.__class__.__name__})"
            jobs += found
            res.messages.append(msg)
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
            row = tracker.job_index().get(key, {})
            # skipped because of a low score (not by the person) -> a new, higher score may revive it
            old_score = row.get("score")
            auto_skipped = (row.get("status") == "skipped"
                            and (str(row.get("score_reason", "")).startswith("quick")
                                 or (old_score not in ("", None) and float(old_score) < profile.min_score)))
            flags = [str(f).strip().lower() for f in s.get("flags") or []]
            if s.get("open") is False and "closed" not in flags:
                flags.append("closed")
            tracker.set_score(key, s["score"], s.get("reason", "ai score"), s.get("gap", ""), flags)
            if set(flags) & STOP_FLAGS:          # closed, or the title fits but the work doesn't
                tracker.set_status(key, "skipped", force=True)
            elif float(s["score"]) < profile.min_score:
                tracker.set_status(key, "skipped", force=True)
            elif auto_skipped:              # the quick check was wrong; the AI likes it
                tracker.set_status(key, "new", force=True)

    # shortlist = the best open jobs, up to the daily cap (AI-scored first, then by score)
    def rank(r):
        return (not str(r.get("score_reason", "")).startswith("quick"), float(r["score"]))
    pool = [r for r in tracker.rows["Jobs"]
            if r.get("status") in ("new", "shortlisted") and r.get("score") not in ("", None)
            and float(r["score"]) >= profile.min_score]
    pool.sort(key=rank, reverse=True)
    best = {r["key"] for r in pool[:profile.max_per_day]}
    for r in pool:
        want = "shortlisted" if r["key"] in best else "new"
        if r["status"] != want:
            tracker.set_status(r["key"], want, force=True)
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


# ---------------- auto-submit safety gate ----------------
CHECK_FIRST_DAYS = 14


def auto_submit_allowed(paths: Paths, profile: Profile, today: date | None = None) -> bool:
    """Auto-submit only when the person turned it on AND the agent has run in
    check-first mode for at least 14 days (so they have reviewed its work)."""
    if not profile.auto_submit:
        return False
    state_file = paths.data / "state.json"
    state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}
    first = state.get("first_run")
    if not first:
        return False
    return ((today or date.today()) - date.fromisoformat(first)).days >= CHECK_FIRST_DAYS


def remember_first_run(paths: Paths, today: date) -> None:
    state_file = paths.data / "state.json"
    state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}
    if not state.get("first_run"):
        state["first_run"] = today.isoformat()
        state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")


# ---------------- work lists for the Claude agents ----------------
def write_work_lists(paths: Paths, profile: Profile, tracker: Tracker, fetch: bool = True) -> None:
    work = paths.data / "work"
    work.mkdir(parents=True, exist_ok=True)
    jobs = tracker.rows["Jobs"]
    to_score = [dict(r) for r in jobs if r.get("status") == "new"
                and str(r.get("score_reason", "")).startswith("quick")]
    # Save AI tokens: only the best keyword matches (newest first on ties) go to the AI.
    # The rest stay "new" and get their turn on a later run.
    to_score.sort(key=lambda r: (float(r.get("score") or 0), str(r.get("found_on", ""))), reverse=True)
    to_score = to_score[:profile.max_ai_scores]
    to_apply = [dict(r) for r in jobs if r.get("status") == "shortlisted"]
    people = due_today(tracker.rows["People"])
    from .render import app_dir
    for r in to_apply:
        r["app_folder"] = str(app_dir(paths, r["company"], r["title"])) if fetch else ""
    if fetch:
        from .postings import save_postings
        files = save_postings(to_score + to_apply, work / "postings")
        for r in to_score + to_apply:
            r["posting_file"] = files.get(r["key"]) or ""
    lists = {
        "to_score.json": to_score,
        "to_apply.json": {"auto_submit": auto_submit_allowed(paths, profile),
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
        today: date | None = None, fetch: bool = True) -> RunResult:
    paths = (paths or Paths(profile_name)).ensure()
    profile = load_profile(profile_name, paths.profile_file)
    if paths.tracker.exists():                 # Excel locks the file while it is open
        try:
            with open(paths.tracker, "r+b"):
                pass
        except PermissionError:
            raise SystemExit(f"The tracker is open in Excel. Close {paths.tracker.name} and run again "
                             "(nothing was changed).")
    tracker = Tracker(paths.tracker)
    res = RunResult()

    helper1_find(paths, profile, tracker, res, scan)
    helper2_apply(paths, profile, tracker, res)
    helper3_people(paths, profile, tracker, res)

    today = today or date.today()
    # statuses typed into Excel by the person get today's date the first time we see them
    for r in tracker.rows["Jobs"]:
        if r.get("status") in ("applied", "interview", "rejected", "offer", "hired") and not r.get("status_date"):
            r["status_date"] = today.isoformat()
    applied_total = sum(1 for r in tracker.rows["Jobs"]
                        if r.get("status") in ("applied", "interview", "rejected", "offer", "hired"))
    tracker.add_log({"date": today.isoformat(), "jobs_found": res.found, "new_jobs": res.new,
                     "basket_a": res.basket_a, "basket_b": res.basket_b,
                     "shortlisted": res.shortlisted, "applied_total": applied_total,
                     "people_added": res.people_added, "notes": " | ".join(res.messages)})
    tracker.rebuild_monthly()
    tracker.save()
    remember_first_run(paths, today)
    write_work_lists(paths, profile, tracker, fetch)

    from .outreach import comment_drafts
    msg = daily_message(tracker, profile_name, profile.full_name, profile.auto_submit, today,
                        comments=comment_drafts(paths, today))
    digest = paths.reports_daily / f"{today.isoformat()}.md"
    digest.write_text(msg, encoding="utf-8")
    res.digest_path, res.tracker_path = str(digest), str(paths.tracker)
    return res

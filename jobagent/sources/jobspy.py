"""Helper 1 source: JobSpy (https://github.com/speedyapply/JobSpy), free and open source (MIT).

One Python library that reads PUBLIC job listings from Indeed, LinkedIn, Naukri, Glassdoor,
Bayt (Gulf), SEEK / JobStreet (Singapore, Malaysia ...) and ZipRecruiter, without logging in.
It is free, but job sites block too many requests (LinkedIn answers 429): keep searches small.
Indeed is the most stable. Nothing is done on any account.

Install once:  pip install python-jobspy
Settings come from profile.yaml -> agent.jobspy (see profiles/_template).
"""

from __future__ import annotations

import json
import math

from ..models import Job
from ..paths import Paths
from ..profile import Profile
from .apify import save_descriptions


def _s(v) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    return str(v).strip()


def _salary(row: dict) -> str:
    lo, hi = _s(row.get("min_amount")), _s(row.get("max_amount"))
    if not (lo or hi):
        return ""
    lo, hi = (x.split(".")[0] for x in (lo, hi))
    per = _s(row.get("interval"))
    return f"{_s(row.get('currency'))} {lo}-{hi}{(' /' + per) if per else ''}".strip()


def to_job(row: dict) -> Job | None:
    import html
    title = html.unescape(_s(row.get("title")))
    company = html.unescape(_s(row.get("company"))) or "Unknown company"
    url = _s(row.get("job_url_direct")) or _s(row.get("job_url"))
    if not (title and url):
        return None
    site = _s(row.get("site")) or "web"
    notes = []
    if _s(row.get("is_remote")) == "True":
        notes.append("remote")
    return Job(title=title, company=company, url=url, source=f"jobspy-{site}",
               location=_s(row.get("location")), posted=_s(row.get("date_posted"))[:10],
               salary=_salary(row), description=_s(row.get("description"))[:20000],
               notes="; ".join(notes))


def plan_searches(profile: Profile) -> list[dict]:
    cfg = profile.get("agent", "jobspy", {}) or {}
    if not cfg.get("enabled"):
        return []
    titles = (cfg.get("titles") or profile.job_titles)[: int(cfg.get("max_titles", 2))]
    out = []
    for t in titles:
        for spot in cfg.get("searches") or []:
            p = {"site_name": spot.get("sites") or ["indeed"], "search_term": t,
                 "location": spot.get("location") or None,
                 "results_wanted": int(spot.get("per_search", cfg.get("per_search", 15))),
                 "hours_old": int(cfg.get("hours_old", 72)),
                 "description_format": "markdown", "verbose": 0}
            if spot.get("country"):
                p["country_indeed"] = spot["country"]
            if spot.get("remote"):
                p["is_remote"] = True
            if spot.get("fetch_description"):
                p["fetch_description"] = True
            out.append(p)
    return out


def search(paths: Paths, profile: Profile) -> tuple[list[Job], str]:
    searches = plan_searches(profile)
    if not searches:
        return [], "jobspy: off (agent.jobspy.enabled is false)"
    try:
        from jobspy import scrape_jobs
    except ImportError:
        return [], "jobspy: not installed - run: pip install python-jobspy"
    jobs: list[Job] = []
    seen: set[str] = set()
    counts: dict[str, int] = {}
    blocked: set[str] = set()
    for p in searches:
        try:
            df = scrape_jobs(**p)
        except Exception:
            blocked.update(p["site_name"])
            continue
        for site, err in (getattr(df, "attrs", {}) or {}).get("errors", {}).items():
            if err:
                blocked.add(site)
        for row in df.to_dict("records"):
            j = to_job(row)
            if j and j.key not in seen:
                seen.add(j.key)
                jobs.append(j)
                site = j.source.split("-", 1)[1]
                counts[site] = counts.get(site, 0) + 1
    raw = paths.data / "work" / "jobspy-last.json"
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text(json.dumps([j.to_dict() for j in jobs], indent=1, ensure_ascii=False), encoding="utf-8")
    save_descriptions(jobs, paths.data / "work" / "postings")
    msg = "jobspy: " + (", ".join(f"{k} {v}" for k, v in counts.items()) or "0 jobs") + f" ({len(searches)} searches"
    return jobs, msg + (f", blocked: {', '.join(sorted(blocked))})" if blocked else ")")

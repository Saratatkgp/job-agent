"""Helper 1 source: Freehire (https://freehire.me), free and open source (MIT).

Freehire reads jobs straight from company career systems (Workday, Greenhouse, Lever, Ashby, ...)
and job boards, removes repeats, and labels each posting:
  reality  fresh / stale / likely-evergreen, age in days, repost count, fake freshness
  enrichment  seniority, salary (if stated), visa sponsorship, company type (product / agency / outstaff ...)

The public API needs no key for PERSONAL, non-commercial use (300 requests a minute). Using the
postings inside a product you offer to others needs a Freehire API plan. Nothing is done on any account.
Settings come from profile.yaml -> agent.freehire (see profiles/_template).
"""

from __future__ import annotations

import html
import json
import re
import time
import urllib.parse
import urllib.request

from ..models import Job
from ..paths import Paths
from ..profile import Profile
from .apify import save_descriptions

API = "https://freehire.me/api/v1/agent/jobs/search"
UA = "job-agent/0.2 (+https://github.com/Saratatkgp/job-agent)"
AGENCY_TYPES = {"outstaff", "agency"}


def _get(params: dict, timeout: int = 60, tries: int = 3) -> dict:
    for i in range(tries):
        try:
            return _get_once(params, timeout)
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(4 * (i + 1))
    return {}


def _get_once(params: dict, timeout: int) -> dict:
    url = API + "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, "", [])})
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _salary(e: dict) -> str:
    lo, hi = e.get("salary_min"), e.get("salary_max")
    if not (lo or hi):
        return ""
    cur, per = e.get("salary_currency", ""), e.get("salary_period", "")
    return f"{cur} {lo or ''}-{hi or ''} {('/' + per) if per else ''}".strip()


def flags(item: dict) -> list[str]:
    """Warnings a person should see next to the job (stale, ghost, agency, recruiter, reposted)."""
    r = item.get("reality") or {}
    e = item.get("enrichment") or {}
    out = []
    if r.get("class") == "stale":
        out.append(f"stale {r.get('age_days', '?')} days")
    if r.get("fake_freshness"):
        out.append("ghost? date keeps changing")
    if (r.get("repost_count") or 1) >= 3:
        out.append(f"reposted {r['repost_count']}x")
    if (e.get("company_type") or item.get("company_type")) in AGENCY_TYPES:
        out.append("staffing agency")
    if item.get("via_recruiter") or e.get("via_recruiter"):
        out.append("via recruiter")
    if e.get("visa_sponsorship") is True:
        out.append("visa sponsor")
    return out


def to_job(item: dict) -> Job | None:
    title = html.unescape(item.get("title") or "").strip()
    company = html.unescape(item.get("company") or "").strip()
    url = item.get("url") or item.get("apply_url") or (
        f"https://freehire.me/jobs/{item['public_slug']}" if item.get("public_slug") else "")
    if not (title and company and url):
        return None
    e = item.get("enrichment") or {}
    desc = str(item.get("description") or "")
    reqs = [x.get("text", "") for x in e.get("requirements") or [] if isinstance(x, dict)]
    if reqs:
        desc += "\n\nRequirements (Freehire):\n" + "\n".join(f"- {x}" for x in reqs if x)
    return Job(
        title=title, company=company, url=url, source="freehire",
        location=item.get("location") or ", ".join(c.upper() for c in item.get("countries") or []),
        posted=str(item.get("posted_at") or "")[:10],
        salary=_salary(e),
        description=re.sub(r"\n{3,}", "\n\n", desc)[:20000],
        notes="; ".join(flags(item)),
    )


def keep(item: dict, cfg: dict) -> bool:
    """Drop what wastes an application: stale or ghost postings, staffing agencies (if asked)."""
    r = item.get("reality") or {}
    e = item.get("enrichment") or {}
    if cfg.get("skip_stale", True) and (r.get("class") == "stale" or r.get("fake_freshness")):
        return False
    if cfg.get("skip_agencies", True) and (e.get("company_type") or item.get("company_type")) in AGENCY_TYPES:
        return False
    return True


def plan_searches(profile: Profile) -> list[dict]:
    cfg = profile.get("agent", "freehire", {}) or {}
    if not cfg.get("enabled"):
        return []
    titles = (cfg.get("titles") or profile.job_titles)[: int(cfg.get("max_titles", 3))]
    base = {
        "limit": int(cfg.get("per_search", 20)),
        "open_within_days": int(cfg.get("days", 7)),
        "description_format": "text",
    }
    if cfg.get("categories"):
        base["category"] = ",".join(cfg["categories"])
    if cfg.get("seniority"):
        base["seniority"] = ",".join(cfg["seniority"])
        base["seniority_include_unspecified"] = "true"
    if cfg.get("skip_agencies", True):
        base["company_type_exclude"] = "outstaff,agency"
    out = []
    for t in titles:
        for spot in cfg.get("where") or [{}]:
            p = dict(base, q=f'"{t}"')
            for k in ("countries", "regions", "work_mode"):
                if spot.get(k):
                    p[k] = spot[k] if isinstance(spot[k], str) else ",".join(spot[k])
            if spot.get("visa_sponsorship"):
                p["visa_sponsorship"] = "true"
            out.append(p)
    return out


def search(paths: Paths, profile: Profile) -> tuple[list[Job], str]:
    searches = plan_searches(profile)
    if not searches:
        return [], "freehire: off (agent.freehire.enabled is false)"
    cfg = profile.get("agent", "freehire", {}) or {}
    jobs: list[Job] = []
    seen: set[str] = set()
    dropped = errors = 0
    for n, p in enumerate(searches):
        if n:
            time.sleep(1)                      # be gentle: one search a second
        try:
            items = _get(p).get("data") or []
        except Exception:
            errors += 1
            continue
        for it in items:
            if not keep(it, cfg):
                dropped += 1
                continue
            j = to_job(it)
            if j and j.key not in seen:
                seen.add(j.key)
                jobs.append(j)
    raw = paths.data / "work" / "freehire-last.json"
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text(json.dumps([j.to_dict() for j in jobs], indent=1, ensure_ascii=False), encoding="utf-8")
    save_descriptions(jobs, paths.data / "work" / "postings")
    msg = f"freehire: {len(jobs)} jobs, {dropped} stale/ghost/agency dropped ({len(searches)} searches"
    return jobs, msg + (f", {errors} failed)" if errors else ")")

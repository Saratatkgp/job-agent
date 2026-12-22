"""Helper 1 source: Naukri, LinkedIn and Indeed job search through Apify.

Uses Apify's REST API with your own token (APIFY_TOKEN in the environment or
in a `.env` file in the job-agent folder - never committed). Only *public job
listings* are read; nothing is done on any account. The person still applies
on Naukri / LinkedIn / Indeed themself.

Actors used (cheap, pay per result, no login):
  valig/naukri-jobs-scraper, valig/linkedin-jobs-scraper, valig/indeed-jobs-scraper
Settings come from profile.yaml -> agent.apify (see profiles/_template).
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request

from ..models import Job
from ..paths import Paths
from ..profile import Profile

ACTORS = {
    "naukri": "valig~naukri-jobs-scraper",
    "linkedin": "valig~linkedin-jobs-scraper",
    "indeed": "valig~indeed-jobs-scraper",
}


def get_token(paths: Paths) -> str | None:
    tok = os.environ.get("APIFY_TOKEN")
    if tok:
        return tok.strip()
    env = paths.root / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("APIFY_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"').strip("'") or None
    return None


def _run(actor: str, payload: dict, token: str, timeout: int = 300) -> list[dict]:
    url = (f"https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items?"
           + urllib.parse.urlencode({"token": token, "timeout": timeout - 20}))
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    return data if isinstance(data, list) else []


def _pick(d: dict, *names, default=""):
    for n in names:
        v = d
        for part in n.split("."):
            v = v.get(part) if isinstance(v, dict) else None
        if v not in (None, "", []):
            return v if not isinstance(v, (list, dict)) else json.dumps(v, ensure_ascii=False)[:200]
    return default


def to_job(item: dict, site: str) -> Job | None:
    title = _pick(item, "title", "jobTitle", "position", "name")
    company = _pick(item, "companyName", "company", "company.name", "employer", "hiringOrganization.name")
    url = _pick(item, "url", "jobUrl", "link", "applyUrl", "jdURL", "jobLink")
    if url and url.startswith("/"):
        url = "https://www.naukri.com" + url
    if not (title and company and url):
        return None
    desc = _pick(item, "description", "descriptionText", "jobDescription", "snippet")
    return Job(
        title=str(title), company=str(company), url=str(url), source=f"apify-{site}",
        location=str(_pick(item, "location", "jobLocation", "placeholders.location", "formattedLocation", "city")),
        posted=str(_pick(item, "postedAt", "datePosted", "publishedAt", "createdDate", "footerPlaceholderLabel")),
        salary=str(_pick(item, "salary", "salaryText", "salaryInfo", "compensation")),
        description=str(desc)[:800],
    )


def plan_searches(profile: Profile) -> list[tuple[str, dict]]:
    cfg = profile.get("agent", "apify", {}) or {}
    if cfg.get("enabled") is False:
        return []
    n = int(cfg.get("per_search", 10))
    titles = (cfg.get("titles") or profile.job_titles)[: int(cfg.get("max_titles", 3))]
    years = profile.get("person", "years_experience", None)
    out: list[tuple[str, dict]] = []
    for t in titles:
        for loc in cfg.get("naukri_locations", []):
            p = {"keywords": t, "location": loc, "sort": "f", "jobAge": "7", "limit": n}
            if years:
                p["experience"] = int(years)
            out.append(("naukri", p))
        for loc in cfg.get("linkedin_locations", []):
            out.append(("linkedin", {"keywords": t, "location": loc, "datePosted": "r604800", "limit": n}))
        for spot in cfg.get("indeed", []):
            out.append(("indeed", {"country": spot.get("country", "in"), "title": t,
                                   "location": spot.get("location", ""), "datePosted": "7", "limit": n}))
    return out


def search(paths: Paths, profile: Profile) -> tuple[list[Job], str]:
    token = get_token(paths)
    searches = plan_searches(profile)
    if not searches:
        return [], "apify: off (no agent.apify searches in profile)"
    if not token:
        return [], "apify: no APIFY_TOKEN - add it to the .env file to search Naukri / LinkedIn / Indeed"
    jobs: list[Job] = []
    counts: dict[str, int] = {}
    errors = 0
    for site, payload in searches:
        try:
            items = _run(ACTORS[site], payload, token)
        except Exception:
            errors += 1
            continue
        for it in items:
            j = to_job(it, site)
            if j:
                jobs.append(j)
                counts[site] = counts.get(site, 0) + 1
    raw = paths.data / "work" / "apify-last.json"
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text(json.dumps([j.to_dict() for j in jobs], indent=1, ensure_ascii=False), encoding="utf-8")
    msg = "apify: " + ", ".join(f"{k} {v}" for k, v in counts.items()) + f" ({len(searches)} searches"
    return jobs, msg + (f", {errors} failed)" if errors else ")")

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


def _flat(v, prefer=("name", "label", "displayName", "text", "full", "value")) -> str:
    """Turn a nested API value (dict / list) into plain text a person can read."""
    if v in (None, "", [], {}):
        return ""
    if isinstance(v, dict):
        for k in prefer:
            if v.get(k) not in (None, "", [], {}):
                return _flat(v[k], prefer)
        return ", ".join(x for x in (_flat(x, prefer) for x in v.values()
                                     if isinstance(x, str)) if x)[:200]
    if isinstance(v, list):
        return ", ".join(dict.fromkeys(x for x in (_flat(i, prefer) for i in v) if x))
    return str(v).strip()


def _get(d: dict, *names):
    for n in names:
        v = d
        for part in n.split("."):
            v = v.get(part) if isinstance(v, dict) else None
        if v not in (None, "", [], {}):
            return v
    return None


def _location(v) -> str:
    if isinstance(v, dict):
        city = _flat(v.get("city") or v.get("cityName") or v.get("label") or v.get("name") or "")
        country = _flat(v.get("countryName") or v.get("country") or "")
        return ", ".join(x for x in (city, country) if x) or _flat(v)
    if isinstance(v, list):
        return ", ".join(dict.fromkeys(x for x in (_location(i) for i in v) if x))
    return _flat(v)


def _salary(v) -> str:
    if isinstance(v, dict):
        if v.get("label"):
            return str(v["label"])
        lo, hi, cur = v.get("minimum") or v.get("min"), v.get("maximum") or v.get("max"), v.get("currency", "")
        if lo or hi:
            return f"{cur} {lo or ''}-{hi or ''}".strip()
    return _flat(v)


def _posted(v) -> str:
    s = _flat(v)
    if s.isdigit() and len(s) >= 12:                       # epoch milliseconds
        from datetime import datetime, timezone
        return datetime.fromtimestamp(int(s) / 1000, tz=timezone.utc).date().isoformat()
    return s


def _description(v) -> str:
    import html
    import re
    s = _flat(v, prefer=("full", "text", "plain", "html", "value"))
    s = re.sub(r"<br\s*/?>|</p>|</li>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", s)).strip()


def to_job(item: dict, site: str) -> Job | None:
    title = _flat(_get(item, "title", "jobTitle", "position", "name"))
    company = _flat(_get(item, "companyName", "company", "employer", "hiringOrganization"))
    url = _flat(_get(item, "url", "jobUrl", "link", "applyUrl", "jdURL", "jobLink"))
    if url and url.startswith("/"):
        url = "https://www.naukri.com" + url
    if title and url and not company:
        company = "Unknown company"
    if not (title and company and url):
        return None
    return Job(
        title=title, company=company, url=url, source=f"apify-{site}",
        location=_location(_get(item, "location", "locations", "jobLocation", "placeholders.location",
                                "formattedLocation", "city")),
        posted=_posted(_get(item, "postedAt", "datePosted", "publishedAt", "createdDate", "createdAt",
                            "footerPlaceholderLabel")),
        salary=_salary(_get(item, "salary", "salaryText", "salaryInfo", "compensation")),
        description=_description(_get(item, "description", "descriptionText", "jobDescription",
                                      "descriptionHtml", "snippet"))[:20000],
    )


def save_descriptions(jobs: list[Job], out_dir) -> int:
    """Keep each job's full text so the scorer can read it (work/postings/<key>.txt)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    n = 0
    for j in jobs:
        f = out_dir / f"{j.key}.txt"
        if len(j.description) > 200 and not f.exists():
            f.write_text(f"{j.title} at {j.company} ({j.location})\n{j.url}\n\n{j.description}",
                         encoding="utf-8")
            n += 1
    return n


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
    save_descriptions(jobs, paths.data / "work" / "postings")
    msg = "apify: " + ", ".join(f"{k} {v}" for k, v in counts.items()) + f" ({len(searches)} searches"
    return jobs, msg + (f", {errors} failed)" if errors else ")")

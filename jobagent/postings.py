"""Fetch the full text of job postings from the job boards' public APIs.

Ashby pages are built with JavaScript, so a plain web fetch sees only the title.
Ashby, Greenhouse and Lever all publish the same postings as public JSON, which
we read instead. Text is saved to data/<name>/work/postings/<key>.txt so the
scoring and writing agents can read it locally.
"""

from __future__ import annotations

import html
import json
import re
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

UA = {"User-Agent": "job-agent/0.1 (+https://github.com/Saratatkgp/job-agent)"}
_board_cache: dict[str, list] = {}


def _get_json(url: str, timeout: int = 30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _strip_html(s: str) -> str:
    s = re.sub(r"<(br|/p|/li|/h\d)[^>]*>", "\n", s or "", flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", s)).strip()


def _ashby(url: str) -> str | None:
    parts = [p for p in urlparse(url).path.split("/") if p]
    if len(parts) < 2:
        return None
    org, job_id = parts[0], parts[1]
    if org not in _board_cache:
        _board_cache[org] = _get_json(
            f"https://api.ashbyhq.com/posting-api/job-board/{org}?includeCompensation=true").get("jobs", [])
    for j in _board_cache[org]:
        if j.get("id") == job_id:
            comp = (j.get("compensation") or {}).get("compensationTierSummary") or ""
            locs = [j.get("location", "")] + [x.get("location", "") for x in j.get("secondaryLocations") or []]
            head = (f"{j.get('title')}\nLocation: {'; '.join(l for l in locs if l)}"
                    f"\nWorkplace: {j.get('workplaceType', '')} remote={j.get('isRemote')}\nPay: {comp}\n\n")
            return head + (j.get("descriptionPlain") or _strip_html(j.get("descriptionHtml", "")))
    return None


def _greenhouse(url: str) -> str | None:
    m = re.search(r"greenhouse\.io/(?:embed/job_app\?for=)?([^/?]+)/jobs/(\d+)", url)
    if not m:
        return None
    j = _get_json(f"https://boards-api.greenhouse.io/v1/boards/{m.group(1)}/jobs/{m.group(2)}")
    loc = (j.get("location") or {}).get("name", "")
    return f"{j.get('title')}\nLocation: {loc}\n\n" + _strip_html(html.unescape(j.get("content", "")))


def _lever(url: str) -> str | None:
    parts = [p for p in urlparse(url).path.split("/") if p]
    if len(parts) < 2:
        return None
    j = _get_json(f"https://api.lever.co/v0/postings/{parts[0]}/{parts[1]}")
    cats = j.get("categories") or {}
    lists = "\n".join(f"{x.get('text')}\n{_strip_html(x.get('content', ''))}" for x in j.get("lists") or [])
    return (f"{j.get('text')}\nLocation: {cats.get('location', '')} ({j.get('workplaceType', '')})\n\n"
            f"{j.get('descriptionPlain', '')}\n{lists}\n{j.get('additionalPlain', '')}")


def _smartrecruiters(url: str) -> str | None:
    parts = [p for p in urlparse(url).path.split("/") if p]
    if len(parts) < 2:
        return None
    job_id = parts[1].split("-")[0]
    j = _get_json(f"https://api.smartrecruiters.com/v1/companies/{parts[0]}/postings/{job_id}")
    loc = j.get("location") or {}
    secs = (j.get("jobAd") or {}).get("sections") or {}
    body = "\n\n".join(_strip_html((secs.get(k) or {}).get("text", ""))
                        for k in ("companyDescription", "jobDescription", "qualifications", "additionalInformation"))
    return (f"{j.get('name')}\nLocation: {loc.get('city', '')}, {loc.get('country', '')} "
            f"remote={loc.get('remote')}\n\n{body}")


def fetch_text(url: str) -> str | None:
    host = urlparse(url).netloc.lower()
    try:
        if "ashbyhq.com" in host:
            return _ashby(url)
        if "greenhouse.io" in host:
            return _greenhouse(url)
        if "lever.co" in host:
            return _lever(url)
        if "smartrecruiters.com" in host:
            return _smartrecruiters(url)
    except Exception:
        return None
    return None


def save_postings(jobs: list[dict], out_dir: Path) -> dict:
    """Fetch and save postings for jobs [{key, url}]. Returns {key: path or None}."""
    out_dir.mkdir(parents=True, exist_ok=True)
    result = {}
    for job in jobs:
        f = out_dir / f"{job['key']}.txt"
        if f.exists():
            result[job["key"]] = str(f)
            continue
        text = fetch_text(job["url"])
        if text:
            f.write_text(text[:20000], encoding="utf-8")
            result[job["key"]] = str(f)
        else:
            result[job["key"]] = None
    return result

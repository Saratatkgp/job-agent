"""Hand HR people over to a separate LinkedIn warm-up tool (optional).

Some people already run a LinkedIn engine that warms contacts for weeks (likes, comment
drafts they approve). This module picks which found people to hand over each day, in a
simple row format, and remembers who was handed over so nobody is sent twice.

The rows are written to the other tool's sheet by the assistant (e.g. a Google Sheets
connector); this module never talks to LinkedIn or to any sheet itself.

Settings: profile.yaml -> agent.linkedin_handoff
  enabled: false
  sheet_id: ""        # the other tool's Google Sheet
  tab: "Job HRs"
  per_day: 5
"""

from __future__ import annotations

import re
from datetime import date

from .profile import Profile
from .tracker import Tracker

ROLES = ("hr", "recruiter", "hiring-manager")
HANDED = "handed-over"
LINK = re.compile(r"^https?://([a-z]{2,3}\.)?(www\.)?linkedin\.com/in/([^/?#]+)", re.I)


def settings(profile: Profile) -> dict:
    cfg = profile.get("agent", "linkedin_handoff", {}) or {}
    return {"enabled": bool(cfg.get("enabled")), "sheet_id": cfg.get("sheet_id", ""),
            "tab": cfg.get("tab", "Job HRs"), "per_day": int(cfg.get("per_day", 5)),
            "priority_column": bool(cfg.get("priority_column", False)),
            "top_score": float(cfg.get("top_score", 4.3)),
            "invites_per_day": int(cfg.get("invites_per_day", 5)),
            "send_until": str(cfg.get("send_until", "") or "")}   # last day new people are handed over


def clean_link(url: str) -> str:
    m = LINK.match(str(url or "").strip())
    return f"https://www.linkedin.com/in/{m.group(3).rstrip('/')}" if m else ""


def _best_job(tracker: Tracker, company: str) -> tuple[str, float]:
    c = company.lower().split("(")[0].strip()
    jobs = [j for j in tracker.rows["Jobs"]
            if c and c in str(j.get("company", "")).lower() and j.get("status") not in ("skipped", "rejected")]
    jobs.sort(key=lambda j: float(j.get("score") or 0), reverse=True)
    return (str(jobs[0]["url"]), float(jobs[0].get("score") or 0)) if jobs else ("", 0.0)


def priority(role: str, job_score: float, top_score: float = 4.3) -> str:
    """'top' people are warmed first: hiring managers, and recruiters for the best jobs."""
    return "top" if role == "hiring-manager" or job_score >= top_score else "standard"


def pick(tracker: Tracker, profile: Profile, today: date | None = None) -> list[dict]:
    """Today's people to hand over: right role, real LinkedIn link, not handed over yet."""
    today_s = (today or date.today()).isoformat()
    cfg = settings(profile)
    if cfg["send_until"] and today_s > cfg["send_until"]:
        return []                       # hand-over closed; take_back (hand-back) still works
    people = tracker.rows["People"]
    done_today = sum(1 for p in people if p.get("stage") == HANDED
                     and str(p.get("next_action_date", "")) == today_s)
    room = max(0, cfg["per_day"] - done_today)
    rows = []
    for p in people:
        if len(rows) >= room:
            break
        if p.get("stage") != "found" or str(p.get("role", "")).lower() not in ROLES:
            continue
        link = clean_link(p.get("linkedin", ""))
        if not link:
            continue
        job_link, job_score = _best_job(tracker, str(p["company"]))
        role = str(p["role"]).lower()
        rows.append({"key": p["key"], "added_on": today_s, "name": p["name"], "company": p["company"],
                     "role": role, "linkedin": link, "country": p.get("country", ""),
                     "why": str(p.get("why", ""))[:200], "job_link": job_link,
                     "status": "new", "priority": priority(role, job_score, cfg["top_score"])})
    return rows


def mark(tracker: Tracker, keys: list[str], today: date | None = None) -> int:
    """Call after the rows were written: the job agent stops its own warm-up steps for them."""
    today_s = (today or date.today()).isoformat()
    n = 0
    for p in tracker.rows["People"]:
        if p["key"] in keys:
            p["stage"] = HANDED
            p["next_action"] = ""
            p["next_action_date"] = today_s
            n += 1
    return n


def sheet_row(r: dict, with_priority: bool = False) -> list:
    """Columns A-I of the hand-over tab (J-L are filled by the other tool; M = priority if agreed)."""
    row = [r["added_on"], r["name"], r["company"], r["role"], r["linkedin"],
           r["country"], r["why"], r["job_link"], r["status"]]
    return row + ["", "", "", r["priority"]] if with_priority else row


def take_back(tracker: Tracker, items: list[dict], today: date | None = None, per_day: int = 5) -> list[dict]:
    """People handed back by the warm-up tool, as [{"linkedin", "status": "warm"|"cold", "note"}].

    Each becomes an invite for the person to send: stage "invite", the drafted note in `draft`,
    spread over the coming days at `per_day` invites a day, so the morning report lists a few each day.
    Returns the people updated."""
    from datetime import timedelta
    today = today or date.today()
    people = tracker.rows["People"]
    booked: dict[str, int] = {}
    for p in people:
        if p.get("stage") == "invite" and p.get("next_action_date"):
            d = str(p["next_action_date"])
            booked[d] = booked.get(d, 0) + 1
    by_link = {clean_link(p.get("linkedin", "")): p for p in people if clean_link(p.get("linkedin", ""))}
    out = []
    for it in items:
        p = by_link.get(clean_link(it.get("linkedin", "")))
        if not p or p.get("stage") == "invite":
            continue
        day = today
        while booked.get(day.isoformat(), 0) >= per_day:
            day += timedelta(days=1)
        booked[day.isoformat()] = booked.get(day.isoformat(), 0) + 1
        warm = str(it.get("status", "")).lower() == "warm"
        p["stage"] = "invite"
        p["next_action"] = "send connection request with this note" + ("" if warm else " (cold: they rarely post)")
        p["next_action_date"] = day.isoformat()
        p["draft"] = str(it.get("note", ""))[:300]
        out.append(p)
    return out

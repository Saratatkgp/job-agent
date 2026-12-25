"""The daily message and the monthly report, as simple Markdown."""

from __future__ import annotations

from datetime import date

from .nurture import due_today
from .tracker import Tracker, status_rank


def _job_line(i: int, r: dict) -> str:
    score = f"{float(r['score']):.1f}" if r.get("score") not in ("", None) else "-"
    loc = f" ({r['location']})" if r.get("location") else ""
    return f"{i}. **{r['title']}** - {r['company']}{loc} | score {score} | {r.get('ats', '')} | {r['url']}"


def daily_message(tracker: Tracker, profile_name: str, full_name: str,
                  auto_submit: bool, today: date | None = None) -> str:
    today = today or date.today()
    t = today.isoformat()
    jobs = tracker.rows["Jobs"]
    todays = [r for r in jobs if str(r.get("found_on")) == t]
    short = [r for r in jobs if r.get("status") == "shortlisted"]
    short.sort(key=lambda r: -(float(r["score"]) if r.get("score") not in ("", None) else 0))
    a = [r for r in short if r.get("basket") == "A"]
    b = [r for r in short if r.get("basket") != "A"]
    month = t[:7]
    month_rows = [r for r in jobs if str(r.get("found_on", "")).startswith(month)]
    applied = sum(1 for r in month_rows if status_rank(r.get("status")) >= status_rank("applied"))
    interviews = sum(1 for r in month_rows if r.get("status") in ("interview", "offer", "hired"))
    people = due_today(tracker.rows["People"], today)

    out = [f"# Good morning {full_name.split(' ')[0] or profile_name} - {today:%d %b %Y}", ""]
    out.append(f"Found today: {len(todays)} new jobs. Ready for you: {len(short)}.")
    out.append("")
    head = "Bot will apply (auto-submit on)" if auto_submit else "Bot prepares, you press Submit (check-first mode)"
    out.append(f"## Basket A - safe company pages ({len(a)}) - {head}")
    out += [_job_line(i, r) for i, r in enumerate(a, 1)] or ["- none today"]
    out.append("")
    out.append(f"## Basket B - you apply, one click each ({len(b)})")
    out += [_job_line(i, r) for i, r in enumerate(b, 1)] or ["- none today"]
    out.append("")
    invites = [p for p in people if p.get("stage") == "invite"]
    people = [p for p in people if p.get("stage") != "invite"]
    if invites:
        out.append(f"## Invites to send today ({len(invites)}) - connection request with the note, then set stage to \"invited\" in Excel")
        for p in invites:
            out.append(f"- **{p['name']}**, {p.get('role', '')} at {p['company']} -> {p.get('linkedin', '')}")
            out.append(f"  - Note: \"{p.get('draft', '')}\"")
        out.append("")
    out.append(f"## People to warm up today ({len(people)}) - you click on LinkedIn")
    if people:
        for p in people:
            out.append(f"- **{p['name']}**, {p.get('role', '')} at {p['company']} - {p.get('why', '')}")
            out.append(f"  - Do: {p['next_action']} -> {p.get('linkedin', '')}")
            if p.get("draft"):
                out.append(f"  - Draft: \"{p['draft']}\"")
    else:
        out.append("- none today")
    out.append("")
    follow = []
    for r in jobs:
        if r.get("status") == "applied" and r.get("status_date"):
            try:
                days = (today - date.fromisoformat(str(r["status_date"])[:10])).days
            except ValueError:
                continue
            if days >= 7 and "followed up" not in str(r.get("notes", "")).lower():
                follow.append((days, r))
    if follow:
        out.append(f"## Follow up ({len(follow)}) - applied 7+ days ago, no reply yet")
        for days, r in sorted(follow, key=lambda x: -x[0]):
            out.append(f"- **{r['title']}** - {r['company']} ({days} days) | {r['url']}")
        out.append("  Tell the agent \"followed up <company>\" after you send a short note.")
        out.append("")
    out.append(f"## This month so far: {len(month_rows)} found, {applied} applied, {interviews} interviews")
    return "\n".join(out) + "\n"


def monthly_report(tracker: Tracker, full_name: str, month: str) -> str:
    rows = {r["month"]: r for r in tracker.rebuild_monthly()}
    m = rows.get(month, {"jobs_found": 0, "applied": 0, "interviews": 0, "offers": 0,
                         "rejected": 0, "people_contacted": 0})
    top = {}
    for r in tracker.rows["Jobs"]:
        if str(r.get("found_on", "")).startswith(month) and status_rank(r.get("status")) >= status_rank("applied"):
            top[r["company"]] = top.get(r["company"], 0) + 1
    lines = [
        f"# Monthly report - {full_name} - {month}", "",
        "| Jobs found | Applied | Interviews | Offers | Rejected | HR people contacted |",
        "|---|---|---|---|---|---|",
        f"| {m['jobs_found']} | {m['applied']} | {m['interviews']} | {m['offers']} | {m['rejected']} | {m['people_contacted']} |",
        "",
    ]
    if m["applied"]:
        rate = m["interviews"] / m["applied"] * 100
        lines.append(f"Interview rate: {rate:.0f}% of applications.")
    if top:
        lines.append("")
        lines.append("Applied to: " + ", ".join(f"{c} ({n})" for c, n in sorted(top.items(), key=lambda x: -x[1])))
    return "\n".join(lines) + "\n"

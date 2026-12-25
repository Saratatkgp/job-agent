"""The daily message and the monthly report, as simple Markdown."""

from __future__ import annotations

from datetime import date

from .nurture import due_today
from .tracker import Tracker, status_rank


def _job_line(i: int, r: dict) -> str:
    score = f"{float(r['score']):.1f}" if r.get("score") not in ("", None) else "-"
    loc = f" ({r['location']})" if r.get("location") else ""
    line = f"{i}. **{r['title']}** - {r['company']}{loc} | score {score} | {r.get('ats', '')} | {r['url']}"
    if r.get("gap"):
        line += f"\n   - Gap: {r['gap']}"
    if r.get("notes"):
        line += f"\n   - Note: {str(r['notes'])[:120]}"
    return line


def _num(r: dict) -> float:
    return float(r["score"]) if r.get("score") not in ("", None) else 0.0


def top_picks(short: list[dict], n: int = 3) -> list[dict]:
    """Apply today: the best AI-scored shortlisted jobs without warning flags."""
    bad = ("title-trap", "closed", "agency", "stale", "low-pay", "staffing agency", "ghost")
    ok = [r for r in short if not str(r.get("score_reason", "")).startswith("quick")
          and not any(b in str(r.get("notes", "")).lower() for b in bad)]
    return sorted(ok, key=_num, reverse=True)[:n]


def follow_ups(jobs: list[dict], today: date) -> list[tuple[int, int, dict]]:
    """(days since applied, nudge number, row): nudge 1 from day 3, nudge 2 from day 7, then stop."""
    out = []
    for r in jobs:
        if r.get("status") != "applied" or not r.get("status_date"):
            continue
        try:
            days = (today - date.fromisoformat(str(r["status_date"])[:10])).days
        except ValueError:
            continue
        done = str(r.get("notes", "")).lower().count("followed up")
        if done == 0 and days >= 3:
            out.append((days, 1, r))
        elif done == 1 and days >= 7:
            out.append((days, 2, r))
    return sorted(out, key=lambda x: -x[0])


def follow_up_note(r: dict, nudge: int, first_name: str) -> str:
    if nudge == 1:
        return (f"Hi [name], I applied for the {r['title']} role last week and wanted to say I'm genuinely "
                f"interested. Happy to share more about my work if useful. Thanks, {first_name}")
    return (f"Hi [name], a short follow-up on my application for {r['title']}. If the role is still open, "
            f"I'd welcome a quick chat. Thanks for your time, {first_name}")


def daily_message(tracker: Tracker, profile_name: str, full_name: str,
                  auto_submit: bool, today: date | None = None, comments: list[dict] | None = None) -> str:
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
    picks = top_picks(short)
    if picks:
        out.append(f"## Apply today: top {len(picks)} - fewer, better applications win")
        out += [_job_line(i, r) for i, r in enumerate(picks, 1)]
        out.append("")
    head = "Bot will apply (auto-submit on)" if auto_submit else "Bot prepares, you press Submit (check-first mode)"
    out.append(f"## Basket A - safe company pages ({len(a)}) - {head}")
    out += [_job_line(i, r) for i, r in enumerate(a, 1)] or ["- none today"]
    out.append("")
    out.append(f"## Basket B - you apply, one click each ({len(b)})")
    out += [_job_line(i, r) for i, r in enumerate(b, 1)] or ["- none today"]
    out.append("")
    invites = [p for p in people if p.get("stage") == "invite"]
    asks = [p for p in people if p.get("stage") == "ask"]
    people = [p for p in people if p.get("stage") not in ("invite", "ask", "connect")]
    if comments:
        out.append(f"## Comments to post yourself today ({len(comments)}) - open the post, paste, edit if you like")
        for c in comments:
            who = next((r for r in tracker.rows["People"] if str(r.get("linkedin", "")).lower().rstrip("/")
                        == str(c.get("person", "")).lower().rstrip("/")), {})
            out.append(f"- **{who.get('name', c.get('person', ''))}** ({who.get('company', '')}) -> {c.get('post_url', '')}")
            out.append(f"  - Comment: \"{c.get('text', '')}\"")
        out.append("")
    if asks:
        out.append(f"## Referral messages to send ({len(asks)}) - LinkedIn message, then set stage to \"asked\" in Excel")
        for p in asks:
            out.append(f"- **{p['name']}**, {p.get('role', '')} at {p['company']} -> {p.get('linkedin', '')}")
            out.append(f"  - Message: \"{str(p.get('draft', ''))[5:] if str(p.get('draft', '')).startswith('Ask: ') else p.get('draft', '')}\"")
        out.append("")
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
    first = full_name.split(" ")[0] or profile_name
    follow = follow_ups(jobs, today)
    if follow:
        out.append(f"## Follow up ({len(follow)}) - day 3 and day 7 after applying (drafts in your email; you send)")
        for days, nudge, r in follow:
            out.append(f"- **{r['title']}** - {r['company']} ({days} days, nudge {nudge}) | {r['url']}")
            out.append(f"  - Draft: \"{follow_up_note(r, nudge, first)}\"")
        out.append("  Tell the agent \"followed up <company>\" after you send it.")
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

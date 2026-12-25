"""The 2-week warm-up plan for each HR / hiring manager.

The agent only plans and drafts. The person does every LinkedIn click,
because LinkedIn bans bots that like, comment, connect or message.

Stages and the next step after each:
  found      -> day 0  : like 1-2 recent posts
  warming    -> day 3  : leave a thoughtful comment (drafted)
  connect    -> day 7  : send connection request with a short note (drafted)
  connected  -> +2 days: send referral ask or idea pitch (drafted)
  asked      -> +5 days: polite follow-up if no reply
  replied / closed : nothing more
"""

from __future__ import annotations

from datetime import date, timedelta

NEXT = {
    "found": ("Like 1-2 of their recent posts", 0, "warming"),
    "warming": ("Post the drafted comment on one of their posts", 3, "connect"),
    "connect": ("Send connection request with the drafted note", 4, "connected"),
    "connected": ("Send the drafted referral ask / idea pitch", 2, "asked"),
    "asked": ("Send one polite follow-up if no reply", 5, "closed"),
}


def next_step(stage: str, today: date | None = None) -> tuple[str, str]:
    """Return (action, due date) for a person at this stage."""
    today = today or date.today()
    if stage not in NEXT:
        return "", ""
    action, days, _ = NEXT[stage]
    return action, (today + timedelta(days=days)).isoformat()


def advance(stage: str) -> str:
    """The stage after the person has done the current action."""
    return NEXT.get(stage, ("", 0, stage))[2]


def due_today(people_rows: list[dict], today: date | None = None) -> list[dict]:
    today_s = (today or date.today()).isoformat()
    return [p for p in people_rows
            if p.get("next_action") and str(p.get("next_action_date", "")) <= today_s
            and p.get("stage") not in ("replied", "closed", "invited", "connected")]

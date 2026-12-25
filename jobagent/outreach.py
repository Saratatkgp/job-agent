"""Job LinkedIn agent: referral and HR outreach, kept apart from any content LinkedIn tool.

Why: when everyone mass-applies, a referral from someone inside the company is worth far more than a cold
application. So for the best companies we warm up two kinds of people:
  referral track  people who work in the team (engineers, architects, managers), ex-colleagues, alumni
  hr track        recruiters, talent people, hiring managers

Stages (People sheet, the same as nurture.py):
  found -> warming -> connect (needs a note) -> invite (note ready, you send it) -> invited
        -> connected (you mark it) -> ask (message ready, you send it) -> asked -> replied / closed
  ex-colleagues and alumni skip the warm-up: they go straight to "connect".

Who does what:
  - this module: reads people's recent PUBLIC posts (Apify, small runs), plans likes and comments,
    moves people to the next stage when they are warm, and (only if switched on) likes posts through
    Publora's official API, within a daily cap.
  - Claude (the morning task): writes the comment drafts, connection notes and referral asks.
  - the person: posts the comments, sends invites, messages and emails. Nothing is sent automatically.

Settings: profile.yaml -> agent.outreach (see profiles/_template). Keys in .env only:
  APIFY_TOKEN (read posts), PUBLORA_API_KEY (likes, optional).
"""

from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

from .paths import Paths
from .profile import Profile
from .tracker import Tracker

HR_ROLES = {"hr", "recruiter", "hiring-manager"}
FAST_ROLES = {"ex-colleague", "alumni"}           # already know you: no warm-up needed
POSTS_ACTOR = "harvestapi~linkedin-profile-posts"
PUBLORA = "https://api.publora.com/api/v1"
URN = re.compile(r"urn:li:(activity|ugcPost|share):\d+")


# ---------------- settings, log, keys ----------------
def settings(profile: Profile) -> dict:
    cfg = profile.get("agent", "outreach", {}) or {}
    return {
        "enabled": bool(cfg.get("enabled")),
        "warm_days": int(cfg.get("warm_days", 14)),
        "touches_to_warm": int(cfg.get("touches_to_warm", 2)),
        "likes_per_day": int(cfg.get("likes_per_day", 0)),        # 0 = no automatic likes
        "max_likes_per_person": int(cfg.get("max_likes_per_person", 2)),
        "comments_per_day": int(cfg.get("comments_per_day", 3)),  # drafts you post yourself
        "watch_per_run": int(cfg.get("watch_per_run", 10)),        # people whose posts are read per run
        "post_days": int(cfg.get("post_days", 14)),
        "invites_per_day": int(cfg.get("invites_per_day", 5)),
        "asks_per_day": int(cfg.get("asks_per_day", 3)),
        "sheet_id": str(cfg.get("sheet_id", "")),
        "past_employers": list(cfg.get("past_employers") or []),
        "alumni_of": list(cfg.get("alumni_of") or []),
    }


def env_key(paths: Paths, name: str) -> str | None:
    if os.environ.get(name):
        return os.environ[name].strip()
    env = paths.root / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'") or None
    return None


def _log_file(paths: Paths):
    return paths.data / "work" / "outreach-log.jsonl"


def log(paths: Paths, kind: str, **kw) -> None:
    f = _log_file(paths)
    f.parent.mkdir(parents=True, exist_ok=True)
    rec = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kind": kind, **kw}
    with f.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def history(paths: Paths) -> list[dict]:
    f = _log_file(paths)
    if not f.exists():
        return []
    out = []
    for line in f.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def norm(url: str) -> str:
    m = re.search(r"linkedin\.com/in/([^/?#]+)", url or "")
    return f"https://www.linkedin.com/in/{urllib.parse.unquote(m.group(1)).lower()}" if m else ""


def touches(paths: Paths) -> dict[str, dict]:
    """Per person: likes done, comments you posted, last touch date."""
    t: dict[str, dict] = {}
    for r in history(paths):
        p = norm(r.get("person", ""))
        if not p or not r.get("ok", True):
            continue
        d = t.setdefault(p, {"likes": 0, "comments": 0, "last": ""})
        if r["kind"] == "like":
            d["likes"] += 1
        elif r["kind"] == "comment-done":
            d["comments"] += 1
        else:
            continue
        d["last"] = max(d["last"], r["ts"][:10])
    return t


def track(row: dict) -> str:
    return "hr" if str(row.get("role", "")).lower() in HR_ROLES else "referral"


# ---------------- who is in the outreach ----------------
def active(tracker: Tracker) -> list[dict]:
    return [r for r in tracker.rows["People"]
            if norm(r.get("linkedin", "")) and r.get("stage") in ("found", "warming")]


def watch_list(paths: Paths, tracker: Tracker, cfg: dict) -> list[dict]:
    """People whose posts we read this run: least recently read first."""
    state = _state(paths)
    rows = [r for r in active(tracker) if str(r.get("role", "")).lower() not in FAST_ROLES]
    rows.sort(key=lambda r: state.get("read", {}).get(norm(r["linkedin"]), ""))
    return rows[: cfg["watch_per_run"]]


def _state(paths: Paths) -> dict:
    f = paths.data / "work" / "outreach-state.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(paths: Paths, s: dict) -> None:
    f = paths.data / "work" / "outreach-state.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(s, indent=1), encoding="utf-8")


# ---------------- read posts (Apify, public posts, no login) ----------------
def _post_urn(it: dict) -> str:
    for v in (it.get("entityId"), it.get("urn"), it.get("id"), it.get("linkedinUrl"), it.get("url"), it.get("shareUrn")):
        if isinstance(v, str):
            m = URN.search(v)
            if m:
                return m.group(0)
            if v.isdigit() and len(v) > 15:
                return f"urn:li:activity:{v}"
    return ""


def fetch_posts(paths: Paths, people: list[dict], days: int) -> tuple[list[dict], str]:
    token = env_key(paths, "APIFY_TOKEN")
    if not people:
        return [], "posts: nobody to read"
    if not token:
        return [], "posts: no APIFY_TOKEN in .env"
    since = (date.today() - timedelta(days=days)).isoformat()
    payload = {"targetUrls": [r["linkedin"] for r in people], "postedLimitDate": since, "maxPosts": 2}
    url = (f"https://api.apify.com/v2/acts/{POSTS_ACTOR}/run-sync-get-dataset-items?"
           + urllib.parse.urlencode({"token": token, "timeout": 280}))
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            items = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        return [], f"posts: Apify failed ({e.__class__.__name__})"
    by_url = {norm(r["linkedin"]): r for r in people}
    posts = []
    for it in items if isinstance(items, list) else []:
        author = norm(str((it.get("query") or {}).get("targetUrl") or it.get("inputUrl")
                          or (it.get("author") or {}).get("linkedinUrl") or ""))
        urn = _post_urn(it)
        if not (urn and author in by_url):
            continue
        if it.get("repostedBy") or it.get("isRepost"):
            continue
        p = by_url[author]
        posts.append({"urn": urn, "person": author, "name": p.get("name", ""), "company": p.get("company", ""),
                      "track": track(p), "post_url": it.get("linkedinUrl") or it.get("url")
                      or f"https://www.linkedin.com/feed/update/{urn}/",
                      "date": str(it.get("postedAt", {}).get("date") if isinstance(it.get("postedAt"), dict)
                                  else it.get("postedAt") or "")[:10],
                      "text": re.sub(r"\s+", " ", str(it.get("content") or it.get("text") or ""))[:1500]})
    s = _state(paths)
    now = date.today().isoformat()
    for r in people:
        s.setdefault("read", {})[norm(r["linkedin"])] = now
    _save_state(paths, s)
    f = paths.data / "work" / "outreach-posts.json"
    old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
    keep = {p["urn"]: p for p in old if p.get("date", "9999") >= (date.today() - timedelta(days=30)).isoformat()}
    keep.update({p["urn"]: p for p in posts})
    f.write_text(json.dumps(list(keep.values()), indent=1, ensure_ascii=False), encoding="utf-8")
    return posts, f"posts: {len(posts)} recent posts from {len(people)} people"


def known_posts(paths: Paths) -> list[dict]:
    f = paths.data / "work" / "outreach-posts.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


# ---------------- plan today's likes and comment drafts ----------------
def plan(paths: Paths, tracker: Tracker, cfg: dict, today: date | None = None) -> dict:
    today = today or date.today()
    t_s = today.isoformat()
    hist = history(paths)
    tch = touches(paths)
    liked = {r.get("urn") for r in hist if r["kind"] == "like" and r.get("ok", True)}
    drafted = {r.get("urn") for r in hist if r["kind"] in ("comment-draft", "comment-done")}
    likes_today = sum(1 for r in hist if r["kind"] == "like" and r.get("ok", True) and r["ts"][:10] == t_s)
    drafts_today = sum(1 for r in hist if r["kind"] == "comment-draft" and r["ts"][:10] == t_s)
    people = {norm(r["linkedin"]): r for r in active(tracker)}
    posts = [p for p in known_posts(paths) if p["person"] in people]
    # people with the fewest touches first; the newest post of each person
    posts.sort(key=lambda p: (tch.get(p["person"], {}).get("likes", 0) + tch.get(p["person"], {}).get("comments", 0),
                              p.get("date", "")), reverse=False)
    likes, comments, used_l, used_c = [], [], set(), set()
    for p in posts:
        who = p["person"]
        if (len(likes) < max(cfg["likes_per_day"] - likes_today, 0) and p["urn"] not in liked
                and who not in used_l and tch.get(who, {}).get("likes", 0) < cfg["max_likes_per_person"]):
            likes.append(p)
            used_l.add(who)
        elif (len(comments) < max(cfg["comments_per_day"] - drafts_today, 0) and p["urn"] not in drafted
              and who not in used_c):
            comments.append(p)
            used_c.add(who)
    return {"likes": likes, "comments": comments}


# ---------------- likes through Publora (official API) ----------------
def _publora(path: str, key: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(PUBLORA + path, method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"x-publora-key": key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8") or "{}")


def like(paths: Paths, cfg: dict, posts: list[dict], go: bool = False) -> list[dict]:
    """Like the planned posts. Dry run unless go=True. Stops at Publora's daily limit."""
    out = []
    if cfg["likes_per_day"] <= 0 or not posts:
        return out
    key = env_key(paths, "PUBLORA_API_KEY")
    if not key:
        return [{"ok": False, "error": "no PUBLORA_API_KEY in .env"}]
    if not go:
        return [{"ok": True, "dry": True, "urn": p["urn"], "name": p["name"]} for p in posts]
    try:
        rows = _publora("/platform-connections", key)
        rows = rows.get("connections") or rows.get("data") or rows
        ids = [c.get("platformId") for c in rows if str(c.get("platformId", "")).startswith("linkedin-")]
    except Exception as e:
        return [{"ok": False, "error": f"Publora: {e}"}]
    if len(ids) != 1:
        return [{"ok": False, "error": f"Publora: expected 1 LinkedIn connection, found {len(ids)}"}]
    for p in posts:
        try:
            _publora("/linkedin-reactions", key, {"postedId": p["urn"], "platformId": ids[0], "reactionType": "LIKE"})
            log(paths, "like", ok=True, urn=p["urn"], person=p["person"], via="publora")
            out.append({"ok": True, "urn": p["urn"], "name": p["name"]})
        except Exception as e:
            err = str(getattr(e, "read", lambda: b"")() or e)[:200]
            log(paths, "like", ok=False, urn=p["urn"], person=p["person"], error=err)
            out.append({"ok": False, "urn": p["urn"], "name": p["name"], "error": err})
            if "allowance" in err or "429" in err:
                break
    return out


# ---------------- warm -> connect -> ask ----------------
def advance_people(paths: Paths, tracker: Tracker, cfg: dict, today: date | None = None) -> list[str]:
    """Move warm people to 'connect' (they then need a connection note). Returns names moved."""
    today = today or date.today()
    tch = touches(paths)
    moved = []
    for r in tracker.rows["People"]:
        if r.get("stage") not in ("found", "warming") or not norm(r.get("linkedin", "")):
            continue
        t = tch.get(norm(r["linkedin"]), {"likes": 0, "comments": 0})
        n = t["likes"] + t["comments"]
        try:
            age = (today - date.fromisoformat(str(r.get("found_on", ""))[:10])).days
        except ValueError:
            age = 0
        fast = str(r.get("role", "")).lower() in FAST_ROLES
        if fast or (n >= cfg["touches_to_warm"] and age >= 7) or age >= cfg["warm_days"]:
            r["stage"] = "connect"
            r["next_action"] = "needs a connection note"
            r["next_action_date"] = today.isoformat()
            r["draft"] = ""
            moved.append(r.get("name", ""))
        elif r.get("stage") == "found" and n:
            r["stage"] = "warming"
    return moved


def needs_text(tracker: Tracker) -> dict[str, list[dict]]:
    """People waiting for Claude to write: a connection note, or a referral ask once connected."""
    rows = tracker.rows["People"]
    return {
        "notes": [r for r in rows if r.get("stage") == "connect" and not r.get("draft")],
        "asks": [r for r in rows if r.get("stage") == "connected"
                 and "ask:" not in str(r.get("draft", "")).lower()],
    }


def apply_texts(paths: Paths, tracker: Tracker, cfg: dict, items: list[dict], today: date | None = None) -> dict:
    """Store Claude's drafts. items: [{kind: comment|note|ask|comment-done, linkedin, text, urn?, post_url?}]."""
    today = today or date.today()
    by = {norm(r.get("linkedin", "")): r for r in tracker.rows["People"] if norm(r.get("linkedin", ""))}
    n = {"comment": 0, "note": 0, "ask": 0, "comment-done": 0, "sent": 0}
    after = {"invite-sent": ("invite", "invited", "mark \"connected\" in Excel when they accept"),
             "ask-sent": ("ask", "asked", "follow up once if no reply in 5 days"),
             "replied": (None, "replied", "")}
    invites = sum(1 for r in tracker.rows["People"] if r.get("stage") == "invite")
    for it in items:
        who, kind, text = norm(it.get("linkedin", "")), it.get("kind"), str(it.get("text", "")).strip()
        row = by.get(who)
        if kind == "comment" and text and it.get("urn"):
            log(paths, "comment-draft", urn=it["urn"], person=who, text=text, post_url=it.get("post_url", ""))
            n["comment"] += 1
        elif kind == "comment-done" and it.get("urn"):
            log(paths, "comment-done", urn=it["urn"], person=who)
            n["comment-done"] += 1
        elif kind in after and row:
            need, stage, nxt = after[kind]
            if need is None or row.get("stage") == need:
                row.update(stage=stage, next_action=nxt,
                           next_action_date=(today + timedelta(days=5)).isoformat() if nxt else "")
                n["sent"] += 1
        elif kind == "note" and row and text and row.get("stage") == "connect":
            day = today + timedelta(days=invites // max(cfg["invites_per_day"], 1))
            invites += 1
            row.update(stage="invite", draft=text[:300], next_action="send connection request with this note",
                       next_action_date=day.isoformat())
            n["note"] += 1
        elif kind == "ask" and row and text and row.get("stage") == "connected":
            row.update(stage="ask", draft="Ask: " + text,
                       next_action="send this message on LinkedIn, then set stage to \"asked\"")
            row["next_action_date"] = today.isoformat()
            n["ask"] += 1
    return n


def comment_drafts(paths: Paths, today: date | None = None) -> list[dict]:
    """Comment drafts written today (for the morning report and the Job Outreach sheet)."""
    t = (today or date.today()).isoformat()
    done = {r.get("urn") for r in history(paths) if r["kind"] == "comment-done"}
    return [r for r in history(paths) if r["kind"] == "comment-draft" and r["ts"][:10] == t
            and r.get("urn") not in done]

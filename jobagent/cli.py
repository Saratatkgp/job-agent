"""Commands:

  python -m jobagent new-profile NAME        make profiles/NAME from the template
  python -m jobagent check NAME              check a profile is filled in
  python -m jobagent connect NAME [--force]  connect the profile to career-ops
  python -m jobagent run NAME [--no-scan]    the daily run (Boss + 3 helpers)
  python -m jobagent report NAME [--month YYYY-MM]   monthly report
  python -m jobagent learn NAME "text"       teach the agent something
  python -m jobagent pdf NAME FOLDER         make PDFs from cv.md / cover-letter.md in an application folder
  python -m jobagent handoff NAME [--done KEYS]   today's HR people for a LinkedIn warm-up tool (JSON);
                                             --done key1,key2 marks them handed over
  python -m jobagent handback NAME FILE       people handed back warm/cold ([{linkedin,status,note}]) become invites
  python -m jobagent outreach NAME [--read] [--go]   Job LinkedIn agent: move warm people on, read recent posts
                                             (--read, Apify), plan likes + comment drafts, like via Publora (--go);
                                             prints what Claude must write (comments, notes, referral asks)
  python -m jobagent outreach-apply NAME FILE store Claude's texts: [{kind: comment|comment-done|note|ask, linkedin, text, urn}]
"""

from __future__ import annotations

import argparse
import shutil
import sys
from datetime import date

from .digest import monthly_report
from .paths import Paths
from .pipeline import run
from .profile import ProfileError, load_profile
from .tracker import Tracker


def cmd_new_profile(name: str) -> int:
    p = Paths(name)
    if p.profile_dir.exists():
        print(f"profiles/{name} already exists")
        return 1
    shutil.copytree(p.root / "profiles" / "_template", p.profile_dir)
    p.ensure()
    print(f"Created profiles/{name}. Fill in profile.yaml and put the CV in that folder.")
    return 0


def cmd_check(name: str) -> int:
    p = Paths(name)
    try:
        prof = load_profile(name, p.profile_file)
    except ProfileError as e:
        print(f"Not ready: {e}")
        return 1
    print(f"OK: {prof.full_name} | wants {', '.join(prof.job_titles)} | in {', '.join(prof.locations)}")
    return 0


def cmd_run(name: str, scan: bool) -> int:
    try:
        r = run(name, scan=scan)
    except ProfileError as e:
        print(f"Not ready: {e}")
        return 1
    print(f"Found {r.found} jobs ({r.new} new, {r.blocked} blocked). "
          f"Shortlisted {r.shortlisted}: basket A {r.basket_a}, basket B {r.basket_b}. "
          f"People added {r.people_added}, companies added {r.companies_added}.")
    for m in r.messages:
        print(f"  - {m}")
    print(f"Excel tracker: {r.tracker_path}")
    print(f"Daily message: {r.digest_path}")
    return 0


def cmd_report(name: str, month: str | None) -> int:
    p = Paths(name).ensure()
    prof = load_profile(name, p.profile_file)
    month = month or date.today().strftime("%Y-%m")
    t = Tracker(p.tracker)
    text = monthly_report(t, prof.full_name, month)
    t.save()
    out = p.reports_monthly / f"{month}.md"
    out.write_text(text, encoding="utf-8")
    print(text)
    print(f"Saved: {out}")
    return 0


def cmd_connect(name: str, force: bool) -> int:
    from .careerops_setup import setup
    print(setup(name, force))
    return 0


def cmd_pdf(name: str, folder: str) -> int:
    from pathlib import Path as _P
    from .render import render
    for m in render(Paths(name).ensure(), _P(folder).resolve()):
        print(m)
    return 0


def cmd_learn(name: str, text: str) -> int:
    p = Paths(name).ensure()
    with p.learnings.open("a", encoding="utf-8") as f:
        f.write(f"- {date.today().isoformat()}: {text}\n")
    print(f"Learned: {text}")
    return 0


def cmd_handback(name: str, file: str) -> int:
    import json
    from . import handoff
    p = Paths(name)
    profile = load_profile(name, p.profile_file)
    try:
        with open(p.tracker, "r+b"):
            pass
    except PermissionError:
        print(f"The tracker is open in Excel. Close {p.tracker.name} and run again.")
        return 1
    tracker = Tracker(p.tracker)
    items = json.loads(open(file, encoding="utf-8").read())
    done = handoff.take_back(tracker, items, per_day=handoff.settings(profile)["invites_per_day"])
    tracker.save()
    for x in done:
        print(f"{x['name']} ({x['company']}): invite on {x['next_action_date']}")
    print(f"Taken back {len(done)} people as invites.")
    return 0


def cmd_handoff(name: str, done: str | None) -> int:
    import json
    from . import handoff
    p = Paths(name)
    profile = load_profile(name, p.profile_file)
    cfg = handoff.settings(profile)
    if not cfg["enabled"]:
        print(json.dumps({"enabled": False, "rows": []}))
        return 0
    tracker = Tracker(p.tracker)
    if done:
        try:
            with open(p.tracker, "r+b"):
                pass
        except PermissionError:
            print(f"The tracker is open in Excel. Close {p.tracker.name} and run again.")
            return 1
        n = handoff.mark(tracker, [k.strip() for k in done.split(",") if k.strip()])
        tracker.save()
        print(f"Marked {n} people as handed over.")
        return 0
    rows = handoff.pick(tracker, profile)
    print(json.dumps({"enabled": True, "sheet_id": cfg["sheet_id"], "tab": cfg["tab"],
                      "keys": [r["key"] for r in rows],
                      "values": [handoff.sheet_row(r, cfg["priority_column"]) for r in rows]},
                     ensure_ascii=False, indent=1))
    return 0


def _tracker_free(p: Paths) -> bool:
    try:
        with open(p.tracker, "r+b"):
            pass
    except PermissionError:
        print(f"The tracker is open in Excel. Close {p.tracker.name} and run again.")
        return False
    except FileNotFoundError:
        pass
    return True


def cmd_outreach(name: str, read: bool, go: bool) -> int:
    import json
    from . import outreach as o
    p = Paths(name)
    cfg = o.settings(load_profile(name, p.profile_file))
    if not cfg["enabled"]:
        print(json.dumps({"enabled": False}))
        return 0
    if not _tracker_free(p):
        return 1
    tracker = Tracker(p.tracker)
    moved = o.advance_people(p, tracker, cfg)
    msgs = []
    if read:
        _, m = o.fetch_posts(p, o.watch_list(p, tracker, cfg), cfg["post_days"])
        msgs.append(m)
        tracker.save()               # posts read: people may move found -> warming next time
    plan = o.plan(p, tracker, cfg)
    liked = o.like(p, cfg, plan["likes"], go=go)
    if any(x.get("ok") and not x.get("dry") for x in liked):
        moved += o.advance_people(p, tracker, cfg)
    tracker.save()
    need = o.needs_text(tracker)
    slim = lambda r: {k: r.get(k, "") for k in ("name", "role", "company", "linkedin", "why", "country")}
    print(json.dumps({
        "enabled": True, "sheet_id": cfg["sheet_id"], "messages": msgs, "moved_to_connect": moved,
        "likes": liked,
        "write_comments": [{k: c.get(k, "") for k in ("urn", "person", "name", "company", "track", "post_url", "text")}
                           for c in plan["comments"]],
        "write_notes": [dict(slim(r), track=o.track(r)) for r in need["notes"][: cfg["invites_per_day"] * 2]],
        "write_asks": [dict(slim(r), track=o.track(r)) for r in need["asks"][: cfg["asks_per_day"]]],
    }, ensure_ascii=False, indent=1))
    return 0


def cmd_outreach_apply(name: str, file: str) -> int:
    import json
    from . import outreach as o
    p = Paths(name)
    cfg = o.settings(load_profile(name, p.profile_file))
    if not _tracker_free(p):
        return 1
    tracker = Tracker(p.tracker)
    n = o.apply_texts(p, tracker, cfg, json.loads(open(file, encoding="utf-8").read()))
    tracker.save()
    print("Stored: " + ", ".join(f"{v} {k}" for k, v in n.items()))
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="jobagent", description="Generic job search agent")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("new-profile"); s.add_argument("name")
    s = sub.add_parser("check"); s.add_argument("name")
    s = sub.add_parser("connect"); s.add_argument("name"); s.add_argument("--force", action="store_true")
    s = sub.add_parser("run"); s.add_argument("name"); s.add_argument("--no-scan", action="store_true")
    s = sub.add_parser("report"); s.add_argument("name"); s.add_argument("--month")
    s = sub.add_parser("pdf"); s.add_argument("name"); s.add_argument("folder")
    s = sub.add_parser("learn"); s.add_argument("name"); s.add_argument("text")
    s = sub.add_parser("handoff"); s.add_argument("name"); s.add_argument("--done")
    s = sub.add_parser("handback"); s.add_argument("name"); s.add_argument("file")
    s = sub.add_parser("outreach"); s.add_argument("name"); s.add_argument("--read", action="store_true")
    s.add_argument("--go", action="store_true")
    s = sub.add_parser("outreach-apply"); s.add_argument("name"); s.add_argument("file")
    a = ap.parse_args(argv)
    if a.cmd == "outreach":
        return cmd_outreach(a.name, a.read, a.go)
    if a.cmd == "outreach-apply":
        return cmd_outreach_apply(a.name, a.file)
    if a.cmd == "handoff":
        return cmd_handoff(a.name, a.done)
    if a.cmd == "handback":
        return cmd_handback(a.name, a.file)
    if a.cmd == "new-profile":
        return cmd_new_profile(a.name)
    if a.cmd == "check":
        return cmd_check(a.name)
    if a.cmd == "connect":
        return cmd_connect(a.name, a.force)
    if a.cmd == "run":
        return cmd_run(a.name, scan=not a.no_scan)
    if a.cmd == "report":
        return cmd_report(a.name, a.month)
    if a.cmd == "pdf":
        return cmd_pdf(a.name, a.folder)
    return cmd_learn(a.name, a.text)

"""Commands:

  python -m jobagent new-profile NAME        make profiles/NAME from the template
  python -m jobagent check NAME              check a profile is filled in
  python -m jobagent connect NAME [--force]  connect the profile to career-ops
  python -m jobagent run NAME [--no-scan]    the daily run (Boss + 3 helpers)
  python -m jobagent report NAME [--month YYYY-MM]   monthly report
  python -m jobagent learn NAME "text"       teach the agent something
  python -m jobagent pdf NAME FOLDER         make PDFs from cv.md / cover-letter.md in an application folder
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
    a = ap.parse_args(argv)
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

"""v2: Freehire + JobSpy sources, score flags, top picks, day 3/7 follow-ups, Job LinkedIn agent."""

import json
import shutil
from datetime import date, timedelta
from pathlib import Path

import pytest

from jobagent import outreach as o
from jobagent.digest import daily_message, follow_ups, top_picks
from jobagent.paths import Paths
from jobagent.pipeline import run
from jobagent.sources import freehire, jobspy
from jobagent.sources.inbox import write_inbox
from jobagent.tracker import Tracker

REPO = Path(__file__).resolve().parent.parent
TODAY = date(2026, 12, 28)


@pytest.fixture
def paths(tmp_path):
    shutil.copytree(REPO / "profiles" / "sample", tmp_path / "profiles" / "sample")
    return Paths("sample", root=tmp_path).ensure()


def test_freehire_mapping_flags_and_filter():
    item = {"title": "AI &amp; LLM Architect", "company": "Acme", "apply_url": "https://freehire.me/api/v1/go/x",
            "location": "London, UK", "posted_at": "2026-12-20T10:00:00Z", "description": "Build agents",
            "reality": {"class": "fresh", "repost_count": 4},
            "enrichment": {"salary_min": 120000, "salary_max": 150000, "salary_currency": "GBP",
                           "visa_sponsorship": True, "requirements": [{"text": "RAG at scale"}]}}
    j = freehire.to_job(item)
    assert j.title == "AI & LLM Architect" and j.source == "freehire" and j.posted == "2026-12-20"
    assert "GBP 120000-150000" in j.salary and "RAG at scale" in j.description
    assert "reposted 4x" in j.notes and "visa sponsor" in j.notes
    cfg = {"skip_stale": True, "skip_agencies": True}
    assert freehire.keep(item, cfg)
    assert not freehire.keep(dict(item, reality={"class": "stale"}), cfg)
    assert not freehire.keep(dict(item, enrichment={"company_type": "outstaff"}), cfg)


def test_freehire_plan_uses_titles_and_places():
    class P:
        job_titles = ["AI Architect", "X", "Y"]
        def get(self, *a):
            return ({"enabled": True, "max_titles": 1, "where": [{"countries": "IN"},
                     {"countries": "GB", "visa_sponsorship": True}]} if a[:2] == ("agent", "freehire") else a[-1])
    plans = freehire.plan_searches(P())
    assert len(plans) == 2 and plans[0]["q"] == '"AI Architect"' and plans[1]["visa_sponsorship"] == "true"
    assert plans[0]["company_type_exclude"] == "outstaff,agency"


def test_jobspy_row_mapping():
    row = {"site": "indeed", "title": "AI Architect", "company": "Beta", "job_url": "https://in.indeed.com/viewjob?jk=1",
           "job_url_direct": float("nan"), "location": "Hyderabad, TS, IN", "date_posted": "2026-12-24",
           "min_amount": 4000000.0, "max_amount": 6000000.0, "currency": "INR", "interval": "yearly",
           "description": "LLM work"}
    j = jobspy.to_job(row)
    assert j.url.endswith("jk=1") and j.source == "jobspy-indeed" and j.salary == "INR 4000000-6000000 /yearly"


def test_score_flags_skip_traps_and_show_gap(paths):
    write_inbox(paths, "jobs", [
        {"title": "AI Architect", "company": "Acme AI", "url": "https://boards.greenhouse.io/acme/jobs/1",
         "location": "Bengaluru", "description": "LLM RAG Python AWS MLOps", "source": "test"},
        {"title": "AI Architect", "company": "Trap Co", "url": "https://jobs.lever.co/trap/2",
         "location": "Bengaluru", "description": "LLM RAG Python AWS", "source": "test"}], "b1")
    run("sample", scan=False, paths=paths, today=TODAY, fetch=False)
    t = Tracker(paths.tracker)
    keys = {r["company"]: r["key"] for r in t.rows["Jobs"]}
    write_inbox(paths, "scores", [
        {"key": keys["Acme AI"], "score": 4.5, "reason": "fits", "gap": "no Kubernetes", "flags": []},
        {"key": keys["Trap Co"], "score": 4.4, "reason": "title fits", "gap": "", "flags": ["title-trap"]}], "s1")
    run("sample", scan=False, paths=paths, today=TODAY, fetch=False)
    t = Tracker(paths.tracker)
    rows = {r["company"]: r for r in t.rows["Jobs"]}
    assert rows["Trap Co"]["status"] == "skipped" and "title-trap" in rows["Trap Co"]["notes"]
    assert rows["Acme AI"]["gap"] == "no Kubernetes" and rows["Acme AI"]["status"] == "shortlisted"
    msg = (paths.reports_daily / f"{TODAY.isoformat()}.md").read_text(encoding="utf-8")
    assert "Apply today: top 1" in msg and "Gap: no Kubernetes" in msg


def test_top_picks_skip_flagged_and_quick_scores():
    rows = [{"score": 4.8, "score_reason": "quick: title", "notes": ""},
            {"score": 4.2, "score_reason": "ai", "notes": "staffing agency"},
            {"score": 4.1, "score_reason": "ai", "notes": ""}]
    assert top_picks(rows) == [rows[2]]


def test_follow_ups_day3_then_day7_then_stop():
    applied = (TODAY - timedelta(days=4)).isoformat()
    r = {"status": "applied", "status_date": applied, "notes": ""}
    assert [n for _, n, _ in follow_ups([r], TODAY)] == [1]
    r["notes"] = "followed up 2026-12-27"
    assert follow_ups([r], TODAY) == []                                   # nudge 2 waits for day 7
    assert [n for _, n, _ in follow_ups([r], TODAY + timedelta(days=3))] == [2]
    r["notes"] += " | followed up 2026-12-31"
    assert follow_ups([r], TODAY + timedelta(days=10)) == []


def _people(t: Tracker):
    base = {"company": "Acme", "country": "India", "why": "", "next_action": "", "next_action_date": "",
            "draft": "", "email": "", "stage": "found"}
    t.rows["People"] = [
        dict(base, key="a", name="Ana", role="team-member", linkedin="https://www.linkedin.com/in/ana",
             found_on=(TODAY - timedelta(days=8)).isoformat()),
        dict(base, key="b", name="Bo", role="ex-colleague", linkedin="https://www.linkedin.com/in/bo",
             found_on=TODAY.isoformat()),
        dict(base, key="c", name="Cy", role="recruiter", linkedin="https://www.linkedin.com/in/cy",
             found_on=(TODAY - timedelta(days=15)).isoformat()),
        dict(base, key="d", name="Di", role="team-member", linkedin="https://www.linkedin.com/in/di",
             found_on=TODAY.isoformat()),
    ]


def test_outreach_warmup_rules(paths):
    cfg = dict(o.settings(type("P", (), {"get": lambda self, *a: {} if a[:2] == ("agent", "outreach") else a[-1]})()))
    t = Tracker(paths.tracker)
    _people(t)
    o.log(paths, "like", urn="urn:li:activity:1", person="https://www.linkedin.com/in/ana")
    o.log(paths, "comment-done", urn="urn:li:activity:2", person="https://www.linkedin.com/in/ana")
    o.log(paths, "like", urn="urn:li:activity:3", person="https://www.linkedin.com/in/di")
    moved = o.advance_people(paths, t, cfg, TODAY)
    st = {r["name"]: r["stage"] for r in t.rows["People"]}
    # Ana: 2 touches + 8 days -> connect; Bo: ex-colleague -> connect at once; Cy: 15 days -> connect (cold);
    # Di: 1 touch on day 0 -> warming
    assert st == {"Ana": "connect", "Bo": "connect", "Cy": "connect", "Di": "warming"}
    assert sorted(moved) == ["Ana", "Bo", "Cy"]
    need = o.needs_text(t)
    assert len(need["notes"]) == 3


def test_outreach_texts_become_invites_and_asks(paths):
    cfg = dict(invites_per_day=2, asks_per_day=3)
    t = Tracker(paths.tracker)
    _people(t)
    for r in t.rows["People"][:3]:
        r["stage"] = "connect"
    t.rows["People"][3]["stage"] = "connected"
    items = [{"kind": "note", "linkedin": f"https://www.linkedin.com/in/{n}", "text": "Hi " + n} for n in ("ana", "bo", "cy")]
    items += [{"kind": "ask", "linkedin": "https://www.linkedin.com/in/di", "text": "Would you refer me?"},
              {"kind": "comment", "linkedin": "https://www.linkedin.com/in/di", "urn": "urn:li:activity:9",
               "post_url": "https://www.linkedin.com/feed/update/urn:li:activity:9/", "text": "Nice point on evals"}]
    n = o.apply_texts(paths, t, cfg, items, TODAY)
    assert n["note"] == 3 and n["ask"] == 1 and n["comment"] == 1
    rows = {r["name"]: r for r in t.rows["People"]}
    assert rows["Cy"]["stage"] == "invite" and rows["Cy"]["next_action_date"] == (TODAY + timedelta(days=1)).isoformat()
    assert rows["Di"]["stage"] == "ask"
    msg = daily_message(t, "sample", "Asha Rao", False, TODAY, comments=o.comment_drafts(paths, date.today()))
    assert "Referral messages to send (1)" in msg and "Would you refer me?" in msg
    assert "Comments to post yourself today (1)" in msg


def test_outreach_plan_respects_caps(paths):
    t = Tracker(paths.tracker)
    _people(t)
    posts = [{"urn": f"urn:li:activity:{i}", "person": f"https://www.linkedin.com/in/{n}", "name": n,
              "date": "2026-12-27", "post_url": "", "text": "post"} for i, n in enumerate(["ana", "ana", "bo", "cy", "di"])]
    (paths.data / "work").mkdir(parents=True, exist_ok=True)
    (paths.data / "work" / "outreach-posts.json").write_text(json.dumps(posts), encoding="utf-8")
    cfg = {"likes_per_day": 2, "max_likes_per_person": 2, "comments_per_day": 2}
    p = o.plan(paths, t, cfg, TODAY)
    assert len(p["likes"]) == 2 and len({x["person"] for x in p["likes"]}) == 2
    assert len(p["comments"]) == 2
    assert not o.like(paths, dict(cfg, likes_per_day=0), p["likes"])           # likes off -> nothing


def test_handoff_stops_after_send_until(tmp_path):
    from jobagent import handoff

    class P:
        def get(self, *a):
            return ({"enabled": True, "per_day": 5, "send_until": "2026-12-27"}
                    if a[:2] == ("agent", "linkedin_handoff") else a[-1])
    t = Tracker(tmp_path / "t.xlsx")
    t.rows["People"] = [{"key": "a", "name": "A", "role": "hr", "company": "Acme", "stage": "found",
                         "linkedin": "https://www.linkedin.com/in/aaa", "found_on": ""}]
    assert len(handoff.pick(t, P(), date(2026, 12, 27))) == 1
    assert handoff.pick(t, P(), date(2026, 12, 28)) == []

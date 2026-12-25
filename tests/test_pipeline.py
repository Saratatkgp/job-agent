import shutil
from datetime import date
from pathlib import Path

import pytest

from jobagent.baskets import basket_for
from jobagent.models import Job
from jobagent.nurture import advance, due_today, next_step
from jobagent.paths import Paths
from jobagent.pipeline import run
from jobagent.profile import ProfileError, load_profile
from jobagent.sources.inbox import write_inbox
from jobagent.tracker import Tracker

REPO = Path(__file__).resolve().parent.parent
TODAY = date(2026, 12, 22)


@pytest.fixture
def paths(tmp_path):
    shutil.copytree(REPO / "profiles" / "sample", tmp_path / "profiles" / "sample")
    return Paths("sample", root=tmp_path).ensure()


def sample_jobs():
    return [
        {"title": "AI Architect", "company": "Acme AI", "url": "https://boards.greenhouse.io/acme/jobs/1",
         "location": "Bengaluru", "description": "LLM RAG Python AWS MLOps", "source": "test"},
        {"title": "Head of AI", "company": "Beta Labs", "url": "https://www.naukri.com/job-listings-head-ai-1",
         "location": "Bengaluru", "description": "LLM Python strategy", "source": "apify-naukri"},
        {"title": "AI Architect", "company": "Acme AI", "url": "https://www.linkedin.com/jobs/view/999",
         "location": "Bengaluru, Karnataka", "source": "apify-linkedin"},          # duplicate of job 1
        {"title": "Accountant", "company": "Gamma", "url": "https://jobs.lever.co/gamma/2",
         "location": "Chennai", "source": "test"},                                 # poor fit
        {"title": "AI Architect", "company": "ExampleSoft", "url": "https://jobs.ashbyhq.com/x/3",
         "location": "Bengaluru", "source": "test"},                               # never-apply list
    ]


def test_baskets():
    assert basket_for("https://boards.greenhouse.io/a/jobs/1") == ("A", "greenhouse")
    assert basket_for("https://jobs.lever.co/a/1") == ("A", "lever")
    assert basket_for("https://jobs.ashbyhq.com/a/1") == ("A", "ashby")
    assert basket_for("https://www.naukri.com/x")[0] == "B"
    assert basket_for("https://www.linkedin.com/jobs/view/1")[0] == "B"
    assert basket_for("https://acme.wd1.myworkdayjobs.com/x") == ("B", "workday")


def test_profile_missing_fields(tmp_path):
    f = tmp_path / "profile.yaml"
    f.write_text("person:\n  full_name: ''\n", encoding="utf-8")
    with pytest.raises(ProfileError):
        load_profile("x", f)


def test_full_run(paths):
    write_inbox(paths, "jobs", sample_jobs(), "batch1")
    res = run("sample", scan=False, paths=paths, today=TODAY, fetch=False)
    assert res.found == 5
    assert res.blocked == 1          # ExampleSoft
    assert res.new == 3              # duplicate merged, blocked dropped
    t = Tracker(paths.tracker)
    titles = {(r["company"], r["status"]) for r in t.rows["Jobs"]}
    assert ("Gamma", "skipped") in titles
    assert Path(res.digest_path).exists()
    assert "Basket A" in Path(res.digest_path).read_text(encoding="utf-8")
    assert not list(paths.inbox_dir("jobs").glob("*.json"))    # inbox emptied
    assert (paths.data / "work" / "to_score.json").exists()


def test_ai_scores_and_status_never_moves_back(paths):
    write_inbox(paths, "jobs", sample_jobs(), "batch1")
    run("sample", scan=False, paths=paths, today=TODAY, fetch=False)
    t = Tracker(paths.tracker)
    acme = next(r for r in t.rows["Jobs"] if r["company"] == "Acme AI")
    beta = next(r for r in t.rows["Jobs"] if r["company"] == "Beta Labs")
    write_inbox(paths, "scores", [{"key": acme["key"], "score": 4.6, "reason": "strong fit"},
                                  {"url": beta["url"], "score": 3.1, "reason": "too junior"}], "s1")
    write_inbox(paths, "applications", [{"key": acme["key"], "status": "applied", "notes": "submitted"}], "a1")
    run("sample", scan=False, paths=paths, today=TODAY, fetch=False)
    t = Tracker(paths.tracker)
    rows = {r["company"]: r for r in t.rows["Jobs"]}
    assert rows["Acme AI"]["status"] == "applied"
    assert rows["Acme AI"]["score"] == 4.6
    assert rows["Beta Labs"]["status"] == "skipped"
    assert t.set_status(acme["key"], "shortlisted") and t.job_index()[acme["key"]]["status"] == "applied"
    month = t.rows["Monthly summary"][0]
    assert month["month"] == "2026-12" and month["applied"] == 1


def test_people_warmup(paths):
    write_inbox(paths, "companies", [{"name": "Acme AI", "funding": "Raised $40M, Nov 2026"}], "c1")
    write_inbox(paths, "people", [{"name": "Priya S", "company": "Acme AI", "role": "hr",
                                   "linkedin": "https://linkedin.com/in/priya-s", "why": "Talent lead"}], "p1")
    res = run("sample", scan=False, paths=paths, today=TODAY, fetch=False)
    assert res.people_added == 1 and res.companies_added == 1
    t = Tracker(paths.tracker)
    p = t.rows["People"][0]
    assert p["stage"] == "found" and "Like" in p["next_action"]
    assert due_today(t.rows["People"], date(2030, 1, 1))


def test_nurture_steps():
    action, due = next_step("connect", TODAY)
    assert "connection" in action and due == "2026-12-26"
    assert advance("found") == "warming"
    assert advance("replied") == "replied"


def test_monthly_report(paths):
    from jobagent.digest import monthly_report
    write_inbox(paths, "jobs", sample_jobs(), "batch1")
    run("sample", scan=False, paths=paths, today=TODAY, fetch=False)
    t = Tracker(paths.tracker)
    text = monthly_report(t, "Asha Rao", TODAY.strftime("%Y-%m"))
    assert "Monthly report" in text


def test_careerops_history_only_added(paths):
    from jobagent.sources.careerops import new_jobs_from_history
    hist = paths.careerops_data / "data"
    hist.mkdir(parents=True, exist_ok=True)
    head = "url\tfirst_seen\tportal\ttitle\tcompany\tstatus\tlocation\tfingerprint\tposted_at"
    rows = ["https://jobs.lever.co/a/1\t2026-12-22\tlever\tAI Architect\tA\tadded\tRemote\tx\t2026-12-20",
            "https://jobs.lever.co/a/2\t2026-12-22\tlever\tCook\tA\tskipped_title\tRemote\tx\t"]
    (hist / "scan-history.tsv").write_text("\n".join([head] + rows), encoding="utf-8")
    jobs = new_jobs_from_history(paths)
    assert [j.title for j in jobs] == ["AI Architect"] and jobs[0].posted == "2026-12-20"
    assert new_jobs_from_history(paths) == []        # nothing new on the next run


def test_ai_score_revives_quick_skip(paths):
    write_inbox(paths, "jobs", sample_jobs(), "batch1")
    run("sample", scan=False, paths=paths, today=TODAY, fetch=False)
    t = Tracker(paths.tracker)
    gamma = next(r for r in t.rows["Jobs"] if r["company"] == "Gamma")
    assert gamma["status"] == "skipped"
    write_inbox(paths, "scores", [{"key": gamma["key"], "score": 4.5, "reason": "great"}], "s1")
    run("sample", scan=False, paths=paths, today=TODAY, fetch=False)
    t = Tracker(paths.tracker)
    assert t.job_index()[gamma["key"]]["status"] == "shortlisted"


def test_apify_mapping_and_plan(paths):
    from jobagent.sources.apify import plan_searches, to_job
    j = to_job({"title": "AI Architect", "companyName": "Acme", "jdURL": "/job-listings-ai-1",
                "location": "Hyderabad"}, "naukri")
    assert j.url == "https://www.naukri.com/job-listings-ai-1" and j.source == "apify-naukri"
    assert to_job({"title": "x"}, "linkedin") is None
    prof = load_profile("sample", paths.profile_file)
    prof.data.setdefault("agent", {})["apify"] = {"naukri_locations": ["Pune"], "linkedin_locations": ["India"],
                                                 "indeed": [{"country": "in", "location": "Pune"}], "max_titles": 2}
    plan = plan_searches(prof)
    assert len(plan) == 6 and {s for s, _ in plan} == {"naukri", "linkedin", "indeed"}


def test_auto_submit_gate_and_follow_up(paths):
    import json as _json
    from datetime import timedelta
    from jobagent.pipeline import auto_submit_allowed
    from jobagent.digest import daily_message
    write_inbox(paths, "jobs", sample_jobs(), "batch1")
    run("sample", scan=False, paths=paths, today=TODAY, fetch=False)
    prof = load_profile("sample", paths.profile_file)
    prof.data["agent"]["auto_submit"] = True
    assert not auto_submit_allowed(paths, prof, TODAY)                      # day 1: check-first
    assert auto_submit_allowed(paths, prof, TODAY + timedelta(days=14))      # after 2 weeks
    prof.data["agent"]["auto_submit"] = False
    assert not auto_submit_allowed(paths, prof, TODAY + timedelta(days=30))  # off stays off
    t = Tracker(paths.tracker)
    acme = next(r for r in t.rows["Jobs"] if r["company"] == "Acme AI")
    acme["status"], acme["status_date"] = "applied", (TODAY - timedelta(days=9)).isoformat()
    msg = daily_message(t, "sample", "Asha Rao", False, TODAY)
    assert "Follow up (1)" in msg and "Acme AI" in msg


def test_ai_scoring_is_capped(paths):
    import json as _json
    prof_file = paths.profile_file
    txt = prof_file.read_text(encoding="utf-8")
    if "max_ai_scores_per_run" not in txt:
        txt = txt.replace("agent:\n", "agent:\n  max_ai_scores_per_run: 1\n", 1)
    else:
        import re
        txt = re.sub(r"max_ai_scores_per_run: \d+", "max_ai_scores_per_run: 1", txt)
    prof_file.write_text(txt, encoding="utf-8")
    write_inbox(paths, "jobs", sample_jobs(), "batch1")
    run("sample", scan=False, paths=paths, today=TODAY, fetch=False)
    to_score = _json.loads((paths.data / "work" / "to_score.json").read_text(encoding="utf-8"))
    assert len(to_score) <= 1


def test_apify_nested_fields_become_plain_text():
    from jobagent.sources.apify import to_job
    item = {"title": "AI Architect", "company": {"id": 1, "name": "Synechron", "logoUrl": "x"},
            "jdURL": "/job-listings-ai-architect-1", "location": {"city": "London", "countryName": "United Kingdom"},
            "salary": {"currency": "INR", "minimum": 1, "maximum": 2, "label": "1-2 Lacs"},
            "createdDate": 1797940547049, "description": {"full": "<p>Build <b>agents</b></p>"}}
    j = to_job(item, "naukri")
    assert (j.company, j.location, j.salary) == ("Synechron", "London, United Kingdom", "1-2 Lacs")
    assert j.url.startswith("https://www.naukri.com/") and j.posted.startswith("2026-")
    assert j.description == "Build agents"


def test_handoff_picks_hr_with_links_and_caps_per_day(tmp_path):
    from datetime import date
    from jobagent import handoff
    from jobagent.tracker import Tracker

    class P:
        def get(self, *a):
            return {"enabled": True, "per_day": 2} if a[:2] == ("agent", "linkedin_handoff") else a[-1]
    t = Tracker(tmp_path / "t.xlsx")
    base = {"company": "Acme", "country": "India", "why": "TA lead", "stage": "found",
            "next_action": "like posts", "next_action_date": "", "draft": "", "email": "", "found_on": ""}
    t.rows["People"] = [
        dict(base, key="a", name="A", role="hr", linkedin="https://in.linkedin.com/in/aaa/"),
        dict(base, key="b", name="B", role="team-member", linkedin="https://www.linkedin.com/in/bbb"),
        dict(base, key="c", name="C", role="recruiter", linkedin=""),
        dict(base, key="d", name="D", role="recruiter", linkedin="https://www.linkedin.com/in/ddd?x=1"),
        dict(base, key="e", name="E", role="hiring-manager", linkedin="https://www.linkedin.com/in/eee"),
    ]
    rows = handoff.pick(t, P(), date(2026, 12, 23))
    assert [r["key"] for r in rows] == ["a", "d"]
    assert rows[0]["linkedin"] == "https://www.linkedin.com/in/aaa" and rows[1]["linkedin"].endswith("/ddd")
    handoff.mark(t, ["a", "d"], date(2026, 12, 23))
    assert handoff.pick(t, P(), date(2026, 12, 23)) == []          # today's 2 are used up
    assert [r["key"] for r in handoff.pick(t, P(), date(2026, 12, 24))] == ["e"]


def test_take_back_turns_warm_and_cold_people_into_spread_out_invites(tmp_path):
    from datetime import date
    from jobagent import handoff
    from jobagent.digest import daily_message
    from jobagent.nurture import due_today
    from jobagent.tracker import Tracker
    t = Tracker(tmp_path / "t.xlsx")
    base = {"company": "Acme", "country": "India", "why": "TA lead", "stage": "handed-over", "role": "recruiter",
            "next_action": "", "next_action_date": "2026-12-01", "draft": "", "email": "", "found_on": ""}
    t.rows["People"] = [dict(base, key=k, name=k.upper(), linkedin=f"https://www.linkedin.com/in/{k}")
                        for k in "abc"]
    items = [{"linkedin": f"https://in.linkedin.com/in/{k}/", "status": s, "note": f"Hi {k}"}
             for k, s in zip("abc", ["warm", "cold", "warm"])]
    got = handoff.take_back(t, items, date(2027, 1, 10), per_day=2)
    assert [p["next_action_date"] for p in got] == ["2027-01-10", "2027-01-10", "2027-01-11"]
    assert "cold" in got[1]["next_action"] and got[0]["draft"] == "Hi a"
    assert handoff.take_back(t, items, date(2027, 1, 10)) == []          # never twice
    due = due_today(t.rows["People"], date(2027, 1, 10))
    assert len(due) == 2
    got[0]["stage"] = "invited"
    assert len(due_today(t.rows["People"], date(2027, 1, 11))) == 2      # sent one drops off
    assert handoff.priority("hiring-manager", 0) == "top" and handoff.priority("recruiter", 4.0) == "standard"

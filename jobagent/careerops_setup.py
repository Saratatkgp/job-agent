"""Connect one person's profile to the career-ops engine.

Builds the answers file career-ops' own `onboard-write.mjs` expects from
profiles/<name>/profile.yaml, then writes into data/<name>/career-ops-data/:
config/profile.yml, portals.yml, cv.md and modes/_profile.md (a starter the AI
assistant should finish from the CV).
"""

from __future__ import annotations

import json
import shutil
import subprocess

from .paths import Paths
from .profile import load_profile

COUNTRY_WORDS = {
    "india", "united kingdom", "uk", "united states", "usa", "us", "ireland", "germany", "netherlands",
    "france", "spain", "portugal", "poland", "sweden", "denmark", "switzerland", "belgium", "austria",
    "italy", "norway", "finland", "united arab emirates", "uae", "singapore", "canada", "australia",
}
REGIONS = {"europe": "Europe", "emea": "EMEA", "apac": "APAC", "worldwide": "Worldwide", "anywhere": "Worldwide"}
ALIASES = {"uk": "United Kingdom", "usa": "United States", "us": "United States", "uae": "United Arab Emirates",
           "dubai": "United Arab Emirates"}


def build_answers(paths: Paths) -> dict:
    prof = load_profile(paths.profile, paths.profile_file)
    d = prof.data
    person, targets = d.get("person", {}), d.get("targets", {})
    countries, cities, regions = [], [], []
    for loc in targets.get("locations", []):
        low = str(loc).strip().lower()
        if low in ("remote", "hybrid"):
            continue
        if low in REGIONS:
            regions.append(REGIONS[low])
        elif low in COUNTRY_WORDS or low in ALIASES:
            name = ALIASES.get(low, str(loc))
            countries.append(name)
            if low == "dubai":
                cities.append("Dubai")
        else:
            cities.append(str(loc))
    if person.get("country") and person["country"] not in countries:
        countries.insert(0, person["country"])
    return {
        "candidate": {k: v for k, v in {
            "full_name": person.get("full_name"), "email": person.get("email"),
            "location": ", ".join(x for x in (person.get("city"), person.get("country")) if x),
            "phone": person.get("phone"), "linkedin": person.get("linkedin"),
            "portfolio_url": person.get("portfolio"),
            "years_of_experience": person.get("years_experience") or None}.items() if v},
        "target_roles": prof.job_titles,
        "compensation": {"target_range": str(targets.get("min_salary") or "open"),
                         "minimum": str(targets.get("min_salary") or "")},
        "location": {"country": person.get("country") or "", "timezone": "",
                     "city": person.get("city") or "",
                     "needs_sponsorship": bool(targets.get("needs_visa_for"))},
        "spend_tier": "economy",
        "portals": {
            "positive": prof.job_titles,
            "negative": ["Intern", "Internship"],
            "countries": countries,
            "cities": cities,
            "remote_regions": regions or ["Worldwide"],
            "max_posting_age_days": 30,
        },
    }


def setup(name: str, force: bool = False) -> str:
    paths = Paths(name).ensure()
    target = paths.careerops_data
    answers = build_answers(paths)
    ans_file = paths.data / "onboard-answers.json"
    ans_file.write_text(json.dumps(answers, indent=2, ensure_ascii=False), encoding="utf-8")

    cv = paths.profile_dir / "cv.md"
    if cv.exists():
        shutil.copy(cv, target / "cv.md")
    engine = paths.engine_careerops
    if not (engine / "onboard-write.mjs").exists():
        return "career-ops is not installed - run scripts/setup first"
    node = shutil.which("node") or "node"
    cmd = [node, "onboard-write.mjs", "--answers", str(ans_file), "--target", str(target)]
    if force:
        cmd.append("--force")
    out = subprocess.run(cmd, cwd=engine, capture_output=True, text=True, encoding="utf-8")
    starter = target / "modes" / "_profile.md"
    if not starter.exists():
        starter.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(engine / "modes" / "_profile.template.md", starter)
    notes = [] if cv.exists() else ["no profiles/<name>/cv.md yet - write the CV as Markdown there"]
    return (out.stdout or out.stderr).strip() + ("\n" + "\n".join(notes) if notes else "")

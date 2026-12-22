"""Quick first-pass score, used until the Claude scorer gives a real one.

The real score (out of 5, with reasons) comes from the Job Finder agent, which
uses career-ops and ai-job-search evaluation. This keyword score only decides
which jobs are worth sending to that agent, so it is cheap and simple.
"""

from __future__ import annotations

import re

from .models import Job
from .profile import Profile


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9+#]+", (text or "").lower()))


def quick_score(job: Job, profile: Profile) -> tuple[float, str]:
    title = _words(job.title)
    best_title = 0.0
    for wanted in profile.job_titles:
        w = _words(wanted)
        if w:
            best_title = max(best_title, len(w & title) / len(w))

    text = _words(f"{job.title} {job.description}")
    skills = [s for s in profile.key_skills if _words(s) and _words(s) <= text]
    skill_part = min(len(skills) / max(len(profile.key_skills), 1) * 2, 1.0)

    loc_ok = 1.0
    if profile.locations and job.location:
        loc = job.location.lower()
        loc_ok = 1.0 if any(l.lower() in loc for l in profile.locations) or "remote" in loc else 0.4

    score = round(1 + 4 * (0.55 * best_title + 0.25 * skill_part + 0.20 * loc_ok), 1)
    reason = f"quick: title {best_title:.0%}, skills {', '.join(skills[:4]) or 'none'}, location {'ok' if loc_ok == 1 else 'weak'}"
    return min(score, 5.0), reason


def is_blocked(job: Job, profile: Profile) -> bool:
    return job.company.lower() in profile.never_apply

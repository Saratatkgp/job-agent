"""The shapes of the things the agent tracks."""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from datetime import date


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")


def job_key(company: str, title: str, location: str = "") -> str:
    """Same company + title + city = same job, whichever site it came from."""
    city = slug(location.split(",")[0]) if location else ""
    raw = f"{slug(company)}|{slug(title)}|{city}"
    return hashlib.sha1(raw.encode()).hexdigest()[:12]


@dataclass
class Job:
    title: str
    company: str
    url: str
    source: str = ""            # careerops / apify-naukri / apify-linkedin / gmail-alert / manual
    location: str = ""
    posted: str = ""
    salary: str = ""
    description: str = ""
    score: float | None = None  # out of 5
    score_reason: str = ""
    basket: str = ""            # A = bot can apply, B = you apply
    ats: str = ""               # greenhouse / lever / ashby / workday / naukri / linkedin / ...
    status: str = "new"         # new / shortlisted / skipped / prepared / applied / interview / rejected / offer
    found_on: str = field(default_factory=lambda: date.today().isoformat())
    notes: str = ""

    @property
    def key(self) -> str:
        return job_key(self.company, self.title, self.location)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["key"] = self.key
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Job":
        allowed = {f for f in cls.__dataclass_fields__}
        clean = {k: v for k, v in d.items() if k in allowed}
        if clean.get("score") in ("", None):
            clean["score"] = None
        elif "score" in clean:
            clean["score"] = float(clean["score"])
        return cls(**clean)


@dataclass
class Person:
    name: str
    company: str
    role: str = ""              # hr / recruiter / hiring-manager / team-member
    linkedin: str = ""
    email: str = ""
    country: str = ""
    why: str = ""               # one-line reason this person matters
    stage: str = "found"        # found / warming / connect / connected / asked / replied / closed
    next_action: str = ""
    next_action_date: str = ""
    draft: str = ""             # drafted comment / note / message for the next action
    found_on: str = field(default_factory=lambda: date.today().isoformat())

    @property
    def key(self) -> str:
        return slug(self.linkedin) or f"{slug(self.name)}|{slug(self.company)}"


@dataclass
class Company:
    name: str
    website: str = ""
    country: str = ""
    kind: str = ""              # product / ai-first / recently-funded / high-revenue ...
    funding: str = ""           # e.g. "Raised $40M Series B, Nov 2026"
    revenue: str = ""
    size: str = ""
    why_fit: str = ""
    hiring_page: str = ""
    found_on: str = field(default_factory=lambda: date.today().isoformat())

    @property
    def key(self) -> str:
        return slug(self.name)

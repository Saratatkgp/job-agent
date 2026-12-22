"""Sort each job into Basket A (bot can apply) or Basket B (you apply).

Basket A = simple one-page company forms with no login: Greenhouse, Lever, Ashby.
Basket B = everything else. LinkedIn, Naukri and Indeed ban bots, Workday needs
an account per company, so a person clicks Submit there.
"""

from __future__ import annotations

from urllib.parse import urlparse

ATS_BY_HOST = [
    ("greenhouse.io", "greenhouse"),
    ("lever.co", "lever"),
    ("ashbyhq.com", "ashby"),
    ("myworkdayjobs.com", "workday"),
    ("workday.com", "workday"),
    ("smartrecruiters.com", "smartrecruiters"),
    ("workable.com", "workable"),
    ("icims.com", "icims"),
    ("taleo.net", "taleo"),
    ("linkedin.com", "linkedin"),
    ("naukri.com", "naukri"),
    ("indeed.", "indeed"),
    ("foundit.in", "foundit"),
    ("instahyre.com", "instahyre"),
    ("wellfound.com", "wellfound"),
    ("glassdoor.", "glassdoor"),
]

BASKET_A = {"greenhouse", "lever", "ashby"}


def detect_ats(url: str) -> str:
    host = (urlparse(url or "").netloc or "").lower()
    for needle, name in ATS_BY_HOST:
        if needle in host:
            return name
    return "company-site" if host else "unknown"


def basket_for(url: str) -> tuple[str, str]:
    ats = detect_ats(url)
    return ("A" if ats in BASKET_A else "B"), ats

"""Where everything lives. All paths are inside the job-agent folder."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(os.environ.get("JOBAGENT_ROOT", Path(__file__).resolve().parent.parent))

INBOX_KINDS = ("jobs", "scores", "applications", "companies", "people")


class Paths:
    """All folders for one person (profile)."""

    def __init__(self, profile: str, root: Path = ROOT):
        self.root = Path(root)
        self.profile = profile
        self.profile_dir = self.root / "profiles" / profile
        self.profile_file = self.profile_dir / "profile.yaml"
        self.data = self.root / "data" / profile
        self.inbox = self.data / "inbox"
        self.inbox_done = self.inbox / "_done"
        self.tracker = self.data / "job-tracker.xlsx"
        self.careerops_data = self.data / "career-ops-data"
        self.reports_daily = self.root / "reports" / profile / "daily"
        self.reports_monthly = self.root / "reports" / profile / "monthly"
        self.learnings = self.root / "memory" / profile / "learnings.md"
        self.engine_careerops = self.root / "engine" / "career-ops"

    def inbox_dir(self, kind: str) -> Path:
        if kind not in INBOX_KINDS:
            raise ValueError(f"unknown inbox kind: {kind}")
        return self.inbox / kind

    def ensure(self) -> "Paths":
        for p in (self.data, self.inbox_done, self.careerops_data,
                  self.reports_daily, self.reports_monthly, self.learnings.parent):
            p.mkdir(parents=True, exist_ok=True)
        for kind in INBOX_KINDS:
            self.inbox_dir(kind).mkdir(parents=True, exist_ok=True)
        if not self.learnings.exists():
            self.learnings.write_text(
                f"# What the agent has learned about {self.profile}\n\n", encoding="utf-8")
        return self

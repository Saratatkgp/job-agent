"""Load and check a person's profile.yaml."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

REQUIRED = [
    ("person", "full_name"),
    ("targets", "job_titles"),
    ("targets", "locations"),
]


class ProfileError(Exception):
    pass


@dataclass
class Profile:
    name: str
    data: dict[str, Any]

    def get(self, section: str, key: str, default: Any = None) -> Any:
        return (self.data.get(section) or {}).get(key, default)

    @property
    def full_name(self) -> str:
        return self.get("person", "full_name", "")

    @property
    def job_titles(self) -> list[str]:
        return list(self.get("targets", "job_titles", []) or [])

    @property
    def locations(self) -> list[str]:
        return list(self.get("targets", "locations", []) or [])

    @property
    def key_skills(self) -> list[str]:
        return list(self.get("skills", "key_skills", []) or [])

    @property
    def never_apply(self) -> list[str]:
        return [c.lower() for c in (self.get("companies", "never_apply", []) or [])]

    @property
    def min_score(self) -> float:
        return float(self.get("agent", "min_score", 4.0))

    @property
    def max_per_day(self) -> int:
        return int(self.get("agent", "max_applications_per_day", 10))

    @property
    def max_ai_scores(self) -> int:
        """How many jobs the AI reads and scores per run (keeps token cost down)."""
        return int(self.get("agent", "max_ai_scores_per_run", 15))

    @property
    def people_per_day(self) -> int:
        return int(self.get("agent", "people_per_day", 5))

    @property
    def auto_submit(self) -> bool:
        return bool(self.get("agent", "auto_submit", False))

    def missing(self) -> list[str]:
        out = []
        for section, key in REQUIRED:
            if not self.get(section, key):
                out.append(f"{section}.{key}")
        return out


def load_profile(name: str, path: Path) -> Profile:
    if not path.exists():
        raise ProfileError(
            f"No profile at {path}. Copy profiles/_template to profiles/{name} and fill it in.")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    profile = Profile(name=name, data=data)
    missing = profile.missing()
    if missing:
        raise ProfileError(f"Profile '{name}' is missing: {', '.join(missing)}")
    return profile

"""Read the JSON files the Claude agents drop into data/<person>/inbox/<kind>/.

Each file holds a list of objects (or {"items": [...]}). After reading, the file
moves to inbox/_done/ so it is never read twice.

Inbox kinds:
  jobs/          Job Finder: jobs from Apify (Naukri, LinkedIn, Indeed), Gmail alerts, web
  scores/        Job Finder: {"key" or "url", "score", "reason"} - real AI scores
  applications/  Job Applier: {"key" or "url", "status", "notes", "cv", "cover_letter"}
  companies/     People Finder: companies with funding / revenue notes
  people/        People Finder: HR / hiring managers with LinkedIn links
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

from ..paths import Paths


def read_inbox(paths: Paths, kind: str, move: bool = True) -> list[dict]:
    folder = paths.inbox_dir(kind)
    items: list[dict] = []
    for f in sorted(folder.glob("*.json"), key=lambda x: x.stat().st_mtime):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            print(f"  ! skipped broken file {f.name}: {e}")
            continue
        if isinstance(data, dict):
            data = data.get("items", [data])
        items.extend(d for d in data if isinstance(d, dict))
        if move:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            dest = paths.inbox_done / f"{kind}-{stamp}-{f.name}"
            shutil.move(str(f), dest)
    return items


def write_inbox(paths: Paths, kind: str, items: list[dict], name: str) -> Path:
    """Helper for agents and tests: drop a list of objects into the inbox."""
    folder = paths.inbox_dir(kind)
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / f"{name}.json"
    f.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    return f

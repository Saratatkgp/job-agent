"""Run the career-ops scanner for one person and collect the jobs it found.

career-ops stays unchanged in engine/career-ops. Each person gets their own
career-ops data folder (data/<person>/career-ops-data) through the
CAREER_OPS_DATA_DIR setting, so two people never mix.

The scanner reads <data folder>/portals.yml (which companies to watch).
New postings land in <data folder>/data/scan-history.tsv; we read only rows we
have not seen before.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from ..models import Job
from ..paths import Paths

COLUMNS = ["url", "first_seen", "portal", "title", "company", "status", "location", "fingerprint", "posted_at"]


def _state_file(paths: Paths) -> Path:
    return paths.data / "state.json"


def _load_state(paths: Paths) -> dict:
    f = _state_file(paths)
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def _save_state(paths: Paths, state: dict) -> None:
    _state_file(paths).write_text(json.dumps(state, indent=2), encoding="utf-8")


def run_scan(paths: Paths, timeout: int = 900) -> tuple[bool, str]:
    """Run `node scan.mjs`. Returns (ran, message). Never raises."""
    portals = paths.careerops_data / "portals.yml"
    if not portals.exists():
        return False, f"career-ops: no portals.yml yet at {portals} (run: python -m jobagent connect <name>)"
    node = shutil.which("node")
    if not node or not (paths.engine_careerops / "scan.mjs").exists():
        return False, "career-ops: node or engine/career-ops not found"
    env = dict(os.environ, CAREER_OPS_DATA_DIR=str(paths.careerops_data))
    try:
        # "--index-consent no" only saves the privacy answer and exits, so it runs once on its own.
        subprocess.run([node, "scan.mjs", "--index-consent", "no"], cwd=paths.engine_careerops,
                       env=env, capture_output=True, text=True, timeout=60,
                       encoding="utf-8", errors="replace")
        proc = subprocess.run(
            [node, "scan.mjs", "--json", "--quiet"],
            cwd=paths.engine_careerops, env=env, capture_output=True,
            text=True, timeout=timeout, encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return False, "career-ops: scan timed out"
    # exit 0 = ran, 2 = ran but some company pages failed, 1 = setup error
    if proc.returncode == 1:
        return False, f"career-ops: scan failed: {(proc.stderr or proc.stdout).strip()[-300:]}"
    return True, "career-ops: scan finished"


def new_jobs_from_history(paths: Paths) -> list[Job]:
    """Jobs career-ops accepted (status "added") since the last run.

    Rows marked skipped_title / skipped_location / skipped_age failed the
    profile's filters and are ignored.
    """
    history = paths.careerops_data / "data" / "scan-history.tsv"
    if not history.exists():
        return []
    lines = history.read_text(encoding="utf-8").splitlines()
    state = _load_state(paths)
    start = int(state.get("careerops_rows", 0))
    jobs: list[Job] = []
    for line in lines[start:]:
        cells = line.split("\t")
        if not cells or cells[0] in ("url", "") or not cells[0].startswith("http"):
            continue
        row = dict(zip(COLUMNS, [c.lstrip("'") for c in cells] + [""] * len(COLUMNS)))
        if row["status"] != "added":
            continue
        jobs.append(Job(title=row["title"], company=row["company"], url=row["url"],
                        source=f"careerops-{row['portal']}".rstrip("-"),
                        location=row["location"], posted=row["posted_at"] or row["first_seen"]))
    state["careerops_rows"] = len(lines)
    _save_state(paths, state)
    return jobs

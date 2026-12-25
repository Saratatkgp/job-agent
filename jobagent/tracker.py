"""The Excel tracker: data/<person>/job-tracker.xlsx

Sheets:
  Dashboard        weekly numbers + chart (rebuilt every run, read-only)
  Jobs             every job found, its score, basket and status
  Companies        good companies with funding / revenue notes
  People           HR and hiring managers, warm-up stage and next action
  Daily log        one row per run (hidden; right-click a tab > Unhide to see it)
  Monthly summary  applied / interviews / offers per month

You can edit the Status and Notes columns by hand in Excel; the agent keeps
your edits (it only moves a status forward, never back).
"""

from __future__ import annotations

from datetime import date

from dataclasses import asdict
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .models import Company, Job, Person

# Simple first: the columns you read are on the left; technical ones are hidden on the right.
JOB_COLS = ["company", "title", "location", "score", "status", "status_date", "url", "score_reason",
            "gap", "basket", "salary", "notes", "found_on", "posted", "source", "ats", "key"]
COMPANY_COLS = ["name", "key", "found_on", "kind", "country", "funding", "revenue", "size",
                "why_fit", "website", "hiring_page"]
PEOPLE_COLS = ["name", "role", "company", "next_action", "next_action_date", "linkedin", "draft",
               "why", "stage", "country", "email", "found_on", "key"]
LOG_COLS = ["date", "jobs_found", "new_jobs", "basket_a", "basket_b", "shortlisted",
            "applied_total", "people_added", "notes"]
MONTH_COLS = ["month", "jobs_found", "applied", "interviews", "offers", "rejected", "people_contacted"]

SHEETS = {
    "Jobs": JOB_COLS,
    "Companies": COMPANY_COLS,
    "People": PEOPLE_COLS,
    "Daily log": LOG_COLS,
    "Monthly summary": MONTH_COLS,
}

# A status can only move to the right in this list (never back).
STATUS_ORDER = ["new", "skipped", "shortlisted", "prepared", "applied",
                "interview", "rejected", "offer", "hired"]
DONE_STATUSES = {"rejected", "offer", "hired"}

HIDDEN_COLS = {"key", "source", "ats", "posted"}
HIDDEN_SHEETS = {"Daily log"}
HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
HEADER_FONT = Font(bold=True, color="FFFFFF")
WIDTHS = {"title": 34, "company": 22, "url": 40, "score_reason": 40, "gap": 34, "why": 40, "why_fit": 40,
          "draft": 50, "notes": 30, "funding": 30, "linkedin": 36, "next_action": 30}


def status_rank(status: str) -> int:
    s = (status or "new").lower()
    return STATUS_ORDER.index(s) if s in STATUS_ORDER else 0


class Tracker:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.rows: dict[str, list[dict]] = {name: [] for name in SHEETS}
        if self.path.exists():
            self._load()

    # ---------- load / save ----------
    def _load(self) -> None:
        wb = load_workbook(self.path)
        for name, cols in SHEETS.items():
            if name not in wb.sheetnames:
                continue
            ws = wb[name]
            header = [c.value for c in ws[1]]
            for row in ws.iter_rows(min_row=2, values_only=True):
                if not any(v not in (None, "") for v in row):
                    continue
                rec = {h: ("" if v is None else v) for h, v in zip(header, row) if h}
                self.rows[name].append({c: rec.get(c, "") for c in cols})

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        wb = Workbook()
        wb.remove(wb.active)
        for name, cols in SHEETS.items():
            ws = wb.create_sheet(name)
            ws.append(cols)
            for c in ws[1]:
                c.fill, c.font = HEADER_FILL, HEADER_FONT
            for rec in self.rows[name]:
                ws.append([rec.get(c, "") for c in cols])
            for i, col in enumerate(cols, start=1):
                ws.column_dimensions[get_column_letter(i)].width = WIDTHS.get(col, 14)
                if col in ("url", "linkedin", "website", "hiring_page"):
                    for cell in ws.iter_cols(min_col=i, max_col=i, min_row=2):
                        for c in cell:
                            if isinstance(c.value, str) and c.value.startswith("http"):
                                c.hyperlink = c.value
                                c.font = Font(color="0563C1", underline="single")
                if col in ("draft", "why", "why_fit", "score_reason", "gap"):
                    for cell in ws.iter_cols(min_col=i, max_col=i, min_row=2):
                        for c in cell:
                            c.alignment = Alignment(wrap_text=True, vertical="top")
            for i, col in enumerate(cols, start=1):
                if col in HIDDEN_COLS:
                    ws.column_dimensions[get_column_letter(i)].hidden = True
            ws.freeze_panes = "A2"
            if ws.max_row > 1:
                ws.auto_filter.ref = ws.dimensions
            if name in HIDDEN_SHEETS:
                ws.sheet_state = "hidden"
        self._dashboard(wb)
        wb.save(self.path)

    # ---------- weekly dashboard ----------
    def weekly(self, weeks: int = 12) -> list[dict]:
        """One row per ISO week: found, shortlisted, applied, interviews, offers, rejected."""
        def wk(d) -> str:
            try:
                y, w, _ = date.fromisoformat(str(d)[:10]).isocalendar()
                return f"{y}-W{w:02d}"
            except ValueError:
                return ""
        rows: dict[str, dict] = {}

        def b(k):
            return rows.setdefault(k, {"week": k, "found": 0, "good_matches": 0, "applied": 0,
                                       "interviews": 0, "offers": 0, "rejected": 0})
        for r in self.rows["Jobs"]:
            k = wk(r.get("found_on"))
            if k:
                b(k)["found"] += 1
                if r.get("score") not in ("", None) and float(r["score"]) >= 4.0:
                    b(k)["good_matches"] += 1
            s = str(r.get("status", "")).lower()
            k2 = wk(r.get("status_date")) or k
            if k2 and status_rank(s) >= status_rank("applied"):
                b(k2)["applied"] += 1
                if s in ("interview", "offer", "hired"):
                    b(k2)["interviews"] += 1
                if s in ("offer", "hired"):
                    b(k2)["offers"] += 1
                if s == "rejected":
                    b(k2)["rejected"] += 1
        return [rows[k] for k in sorted(rows)][-weeks:]

    def _dashboard(self, wb) -> None:
        from openpyxl.chart import BarChart, Reference
        ws = wb.create_sheet("Dashboard", 0)
        wb.active = 0
        big = Font(bold=True, size=16, color="1F3864")
        ws["A1"], ws["A1"].font = "Job search dashboard", big
        jobs = self.rows["Jobs"]
        applied = sum(1 for r in jobs if status_rank(r.get("status")) >= status_rank("applied"))
        inter = sum(1 for r in jobs if r.get("status") in ("interview", "offer", "hired"))
        totals = [("Jobs found", len(jobs)),
                  ("Good matches (4.0+)", sum(1 for r in jobs if r.get("score") not in ("", None)
                                              and float(r["score"]) >= 4.0)),
                  ("Ready to apply", sum(1 for r in jobs if r.get("status") in ("shortlisted", "prepared"))),
                  ("Applied", applied), ("Interviews", inter),
                  ("Offers", sum(1 for r in jobs if r.get("status") in ("offer", "hired"))),
                  ("HR people in warm-up", len(self.rows["People"]))]
        ws["A3"], ws["A3"].font = "All time", Font(bold=True)
        for i, (label, val) in enumerate(totals, start=4):
            ws.cell(i, 1, label)
            ws.cell(i, 2, val).font = Font(bold=True, size=12)
        if applied:
            ws.cell(4 + len(totals), 1, "Interview rate")
            ws.cell(4 + len(totals), 2, f"{inter / applied:.0%}").font = Font(bold=True, size=12)
        start = 14
        ws.cell(start, 1, "Week by week").font = Font(bold=True)
        cols = ["week", "found", "good_matches", "applied", "interviews", "offers", "rejected"]
        for j, c in enumerate(cols, start=1):
            cell = ws.cell(start + 1, j, c.replace("_", " "))
            cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        wk = self.weekly()
        for i, r in enumerate(wk, start=start + 2):
            for j, c in enumerate(cols, start=1):
                ws.cell(i, j, r[c])
        top: dict[str, int] = {}
        for r in jobs:
            if r.get("score") not in ("", None) and float(r["score"]) >= 4.0:
                top[r["company"]] = top.get(r["company"], 0) + 1
        ws["D3"], ws["D3"].font = "Top companies (good matches)", Font(bold=True)
        for i, (c, n) in enumerate(sorted(top.items(), key=lambda x: -x[1])[:8], start=4):
            ws.cell(i, 4, c)
            ws.cell(i, 5, n)
        ws.column_dimensions["A"].width = 24
        ws.column_dimensions["D"].width = 30
        if wk:
            ch = BarChart()
            ch.title, ch.y_axis.title = "Each week", "jobs"
            ch.add_data(Reference(ws, min_col=2, max_col=4, min_row=start + 1, max_row=start + 1 + len(wk)),
                        titles_from_data=True)
            ch.set_categories(Reference(ws, min_col=1, min_row=start + 2, max_row=start + 1 + len(wk)))
            ch.height, ch.width = 7.5, 16
            ws.add_chart(ch, "G3")

    # ---------- jobs ----------
    def job_index(self) -> dict[str, dict]:
        return {r["key"]: r for r in self.rows["Jobs"]}

    def upsert_job(self, job: Job) -> bool:
        """Add a job, or fill in missing details of a known one. True if new."""
        index = self.job_index()
        incoming = job.to_dict()
        if job.key not in index:
            self.rows["Jobs"].append({c: incoming.get(c, "") if incoming.get(c) is not None else ""
                                      for c in JOB_COLS})
            return True
        row = index[job.key]
        for c in JOB_COLS:
            if c in ("status", "key", "found_on"):
                continue
            if row.get(c) in ("", None) and incoming.get(c) not in ("", None):
                row[c] = incoming[c]
        return False

    def set_score(self, key: str, score: float, reason: str, gap: str = "", flags: list | None = None) -> bool:
        row = self.job_index().get(key)
        if not row:
            return False
        row["score"], row["score_reason"] = round(float(score), 1), reason
        if gap:
            row["gap"] = gap
        new = [f for f in (flags or []) if f and f not in str(row.get("notes", ""))]
        if new:
            row["notes"] = "; ".join(x for x in [str(row.get("notes") or "")] + new if x)
        return True

    def set_status(self, key: str, status: str, notes: str = "", force: bool = False) -> bool:
        """Move a job's status forward. Never moves back (keeps your Excel edits).

        force=True is only for the AI score saying "skip": it may undo a
        quick-score shortlist, but never touches a job that is already applied.
        """
        row = self.job_index().get(key)
        if not row:
            return False
        current = status_rank(row.get("status"))
        before = row.get("status")
        if force and current < status_rank("prepared"):
            row["status"] = status
        elif status_rank(status) > current:
            row["status"] = status
        if row.get("status") != before:
            row["status_date"] = date.today().isoformat()
        if notes:
            row["notes"] = f"{row['notes']} | {notes}".strip(" |") if row.get("notes") else notes
        return True

    def find_key_by_url(self, url: str) -> str | None:
        for r in self.rows["Jobs"]:
            if r.get("url") == url:
                return r["key"]
        return None

    # ---------- companies / people ----------
    def upsert_company(self, company: Company) -> bool:
        keys = {r["key"] for r in self.rows["Companies"]}
        if company.key in keys:
            return False
        d = asdict(company)
        d["key"] = company.key
        self.rows["Companies"].append({c: d.get(c, "") for c in COMPANY_COLS})
        return True

    def upsert_person(self, person: Person) -> bool:
        index = {r["key"]: r for r in self.rows["People"]}
        d = asdict(person)
        d["key"] = person.key
        if person.key in index:
            row = index[person.key]
            for c in ("stage", "next_action", "next_action_date", "draft"):
                if d.get(c):
                    row[c] = d[c]
            return False
        self.rows["People"].append({c: d.get(c, "") for c in PEOPLE_COLS})
        return True

    # ---------- logs ----------
    def add_log(self, entry: dict) -> None:
        self.rows["Daily log"].append({c: entry.get(c, "") for c in LOG_COLS})

    def rebuild_monthly(self) -> list[dict]:
        months: dict[str, dict] = {}

        def bucket(m: str) -> dict:
            return months.setdefault(m, {c: 0 for c in MONTH_COLS} | {"month": m})

        for r in self.rows["Jobs"]:
            m = str(r.get("found_on", ""))[:7]
            if not m:
                continue
            b = bucket(m)
            b["jobs_found"] += 1
            rank = status_rank(r.get("status"))
            if rank >= status_rank("applied"):
                b["applied"] += 1
            s = str(r.get("status", "")).lower()
            if s in ("interview", "offer", "hired"):
                b["interviews"] += 1
            if s in ("offer", "hired"):
                b["offers"] += 1
            if s == "rejected":
                b["rejected"] += 1
        for r in self.rows["People"]:
            m = str(r.get("found_on", ""))[:7]
            if m and r.get("stage") in ("connected", "asked", "replied"):
                bucket(m)["people_contacted"] += 1
        self.rows["Monthly summary"] = [months[m] for m in sorted(months)]
        return self.rows["Monthly summary"]

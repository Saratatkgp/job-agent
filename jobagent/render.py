"""Turn an application's cv.md and cover-letter.md into PDFs.

The Markdown goes into a clean one-column HTML page, then career-ops'
generate-pdf.mjs prints it with Chromium. career-ops also checks the CV
against the person's real cv.md (its fact check), so nothing invented
gets through. Application folders live in
data/<name>/career-ops-data/output/<company>-<title>/ because career-ops
only writes inside its own data folder.
"""

from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
from pathlib import Path

from .models import slug
from .paths import Paths

CSS = """
@page { size: A4; margin: 14mm 15mm; }
body { font-family: Calibri, 'Segoe UI', Arial, sans-serif; font-size: 10.5pt; color: #1a1a1a; line-height: 1.35; }
h1 { font-size: 20pt; margin: 0 0 2px; color: #1F3864; }
h2 { font-size: 12pt; color: #1F3864; border-bottom: 1px solid #c8d0e0; margin: 12px 0 5px; padding-bottom: 2px; }
h3 { font-size: 10.5pt; margin: 8px 0 2px; }
p { margin: 3px 0; }
ul { margin: 2px 0 4px 16px; padding: 0; }
li { margin: 1px 0; }
.contact { color: #444; margin-bottom: 6px; }
"""


def _inline(t: str) -> str:
    t = html.escape(t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"\*(.+?)\*", r"<em>\1</em>", t)
    return t


def md_to_html(md: str, title: str) -> str:
    out, in_list = [], False
    lines = md.splitlines()
    for i, raw in enumerate(lines):
        line = raw.rstrip()
        if line.startswith(("- ", "* ")):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_inline(line[2:])}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if not line.strip():
            continue
        m = re.match(r"(#{1,3}) (.*)", line)
        if m:
            n = len(m.group(1))
            out.append(f"<h{n}>{_inline(m.group(2))}</h{n}>")
        elif i <= 3 and out and out[-1].startswith("<h1>"):
            out.append(f'<p class="contact">{_inline(line)}</p>')
        else:
            out.append(f"<p>{_inline(line)}</p>")
    if in_list:
        out.append("</ul>")
    return (f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{html.escape(title)}</title>"
            f"<style>{CSS}</style></head><body>{''.join(out)}</body></html>")


def app_dir(paths: Paths, company: str, title: str) -> Path:
    d = paths.careerops_data / "output" / f"{slug(company)}-{slug(title)}"[:80]
    d.mkdir(parents=True, exist_ok=True)
    return d


def render(paths: Paths, folder: Path) -> list[str]:
    """Render cv.md / cover-letter.md in folder to PDFs. Returns messages."""
    node = shutil.which("node")
    engine = paths.engine_careerops
    msgs = []
    for name, kind in (("cv", "cv"), ("cover-letter", "cover")):
        md = folder / f"{name}.md"
        if not md.exists():
            continue
        page = folder / f"{name}.html"
        page.write_text(md_to_html(md.read_text(encoding="utf-8"), name), encoding="utf-8")
        pdf = folder / f"{name}.pdf"
        if not node or not (engine / "generate-pdf.mjs").exists():
            msgs.append(f"{name}: HTML only (career-ops not installed)")
            continue
        env = dict(os.environ, CAREER_OPS_DATA_DIR=str(paths.careerops_data))
        args = [node, "generate-pdf.mjs", str(page), str(pdf), "--format=a4", f"--kind={kind}"]
        if kind == "cover":
            args.append("--skip-fact-check")
        p = subprocess.run(args, cwd=engine, env=env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=180)
        tail = (p.stdout + p.stderr).strip().splitlines()[-4:]
        msgs.append(f"{name}: {'PDF ok' if pdf.exists() and p.returncode == 0 else 'FAILED'} | " + " | ".join(tail))
    return msgs

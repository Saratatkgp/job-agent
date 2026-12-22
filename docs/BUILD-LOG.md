# Build log

| Phase | What | Status |
|---|---|---|
| 1 | Foundation: pipeline, Excel tracker, Boss + 3 helper agents, tests, setup scripts | Done |
| 2 | Profiles: questionnaire -> `profiles/<name>/`, `jobagent connect` -> career-ops files | Done |
| 3 | Helper 1: career-ops scan + AI scoring from full job text (done); Apify Naukri / LinkedIn / Indeed + Gmail alerts built, switch on with token / mail connector | Done |
| 4 | Helper 2: tailored CV + cover letter + reviewer + fact-checked PDFs (`jobagent pdf`), check-first | Done |
| 5 | Helper 3: company research (funding with sources), people + warm-up plan | Done |
| 6 | Status dates, follow-up list, `sync-email`, weekly Dashboard sheet, monthly report, `scripts/daily.ps1` | Done |
| 7 | Phone: daily message emailed to yourself, read by Claude Duet / ChatGPT / Gemini | Built (opt-in) |
| 8 | Auto-submit on Basket A: opt-in AND only after 14 days of check-first (enforced in code) | Done |

## Notes
- 22 Dec 2026: Phase 1 + 2 built and tested. career-ops needs Node 22.19+.
- 22 Dec 2026: first live career-ops scan: ~21,800 postings checked, 88 passed the profile filters (only "added" rows are imported).

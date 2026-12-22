# Build log

| Phase | What | Status |
|---|---|---|
| 1 | Foundation: pipeline, Excel tracker, Boss + 3 helper agents, tests, setup scripts | Done |
| 2 | Profiles: questionnaire -> `profiles/<name>/`, `jobagent connect` -> career-ops files | Done |
| 3 | Helper 1 live: career-ops portal scan + AI scoring (done); Apify (Naukri / LinkedIn / Indeed), Gmail alerts (next) | In progress |
| 4 | Helper 2 live: tailored CV + cover letter + reviewer, Basket A form filling (check-first) | Next |
| 5 | Helper 3 live: company research, HR finding, warm-up drafts | Next |
| 6 | Status updates from Gmail replies, follow-ups, monthly report, daily schedule | Next |
| 7 | Phone control (Claude Duet / any assistant with mobile + scheduled tasks) | Next |
| 8 | Auto-submit on Basket A (opt-in, after 2 weeks of check-first) | Next |

## Notes
- 22 Dec 2026: Phase 1 + 2 built and tested. career-ops needs Node 22.19+.
- 22 Dec 2026: first live career-ops scan: ~21,800 postings checked, 88 passed the profile filters (only "added" rows are imported).

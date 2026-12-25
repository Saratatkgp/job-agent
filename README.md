# Job Agent

A free, open-source job-search agent that works for **any person and any job**: an AI architect,
a fashion designer, a teacher. You fill in one profile. Every day it:

1. **Finds** new jobs that match you (company career pages, Freehire, JobSpy: Indeed / Naukri / Glassdoor / Bayt, LinkedIn via Apify, job-alert emails).
2. **Scores** each job out of 5 and keeps the best ~10.
3. **Prepares** a tailored CV and cover letter for each one, checked by a second "reviewer" AI so nothing is made up.
4. **Applies** on simple company pages (Greenhouse, Lever, Ashby) - or gives you the link to apply yourself.
5. **Finds people for referrals**: ex-colleagues, alumni, team members and HR at your best companies, with
   comment drafts, connection notes and referral messages that you send (the Job LinkedIn agent).
6. **Tracks everything** in an Excel sheet and writes a daily message plus a monthly report
   ("this month: 180 found, 42 applied, 3 interviews").

It is built on two great open-source projects (both MIT):
[career-ops](https://github.com/career-ops-hq/career-ops) and
[ai-job-search](https://github.com/ai-job-search-dev/ai-job-search).

---

## How it works

```
                    YOU (profile + CV, once)
                             |
                       BOSS (/job-agent)
          +------------------+------------------+
          |                  |                  |
   Helper 1: Finder   Helper 2: Applier   Helper 3: People
   career-ops scan    tailored CV +        companies + HR
   Apify / Gmail      cover letter,        + warm-up drafts
   scores jobs        fills forms
          |                  |                  |
          +------- Python pipeline (jobagent) --+
                             |
          Excel tracker  +  daily message  +  monthly report
```

- **Python pipeline** (`jobagent/`) does the steady work: collect, remove duplicates, sort, plan, write Excel.
- **AI helpers** (`.claude/agents/*.md`) do the thinking: scoring, writing, research.
  They talk to the pipeline only through JSON files in `data/<name>/inbox/`.
- **Basket A** = Greenhouse / Lever / Ashby pages (the agent may apply). **Basket B** = everything else (you click).

---

## Setup (once, about 15 minutes)

You need: **git**, **Python 3.10+**, **Node.js 22.19+**, and an AI coding assistant that can run commands on
your computer - for example **Claude Code**, **OpenAI Codex CLI**, **Gemini CLI**, Cursor or Windsurf.
(A plain chat window cannot run the pipeline; use the assistant's coding/agent mode.)

```bash
git clone https://github.com/Saratatkgp/job-agent
cd job-agent
# Windows:
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
# Mac / Linux:
bash scripts/setup.sh
```

Then open your AI assistant **in this folder** and say:

> Read AGENTS.md and set me up. My name is `<name>`. My CV is at `<path>`.

It will ask the questions in `QUESTIONNAIRE.md`, fill `profiles/<name>/profile.yaml`, and connect career-ops.
You can also do it by hand:

```bash
python -m jobagent new-profile <name>     # makes profiles/<name>/ from the template
# fill profiles/<name>/profile.yaml and write your CV as profiles/<name>/cv.md
python -m jobagent check <name>           # says OK when ready
python -m jobagent connect <name>         # sets up career-ops for you
```

## Every day

Tell your assistant: **"Run my job search for `<name>`"** (Claude Code: `/job-agent run <name>`).
Or run only the pipeline: `python -m jobagent run <name>`.

You get:
- `data/<name>/job-tracker.xlsx` - sheets: Jobs (with status), Companies, People, Daily log, Monthly summary
- `reports/<name>/daily/<date>.md` - today's jobs, links, and who to warm up on LinkedIn

Other commands:

| Command | What it does |
|---|---|
| `python -m jobagent report <name> --month 2026-12` | Monthly report |
| `python -m jobagent learn <name> "skip agency jobs"` | Teach the agent; all helpers read it |
| `python -m jobagent run <name> --no-scan` | Rebuild the sheet and message without a new search |

Edit the **status** column in Excel yourself (applied / interview / rejected / offer) - the agent never moves a status backwards.

## Optional connections

- **Apify** (free tier ~ $5/month credit) - Naukri, LinkedIn and Indeed job search. Copy `.env.example` to `.env`,
  paste your Apify token, and set the searches in `profile.yaml -> agent.apify`. About 18 small searches a day costs ~$2.5/month.
- **Gmail** - reads job-alert emails and application replies. Connect your assistant's Gmail connector.
- **Phone** - any assistant with a mobile app or scheduled tasks can read the daily message
  (Claude Duet, ChatGPT tasks, etc.). Or email the daily message to yourself.

## Run it every morning by itself

`scripts/daily.ps1` (Windows) runs the whole daily job: the Python pipeline, then your AI assistant for the
helpers if you pass `-Assistant` (for example `-Assistant 'claude -p "/job-agent run {0}"'`).
Schedule it once:

```powershell
schtasks /Create /TN "JobAgent" /SC DAILY /ST 08:00 /TR "powershell -ExecutionPolicy Bypass -File \"C:\path\to\job-agent\scripts\daily.ps1\" -Name <name>"
```

The result is the daily message in `reports/<name>/daily/` and the updated Excel file. To get it on your phone,
let your assistant email it to you (Claude Duet, ChatGPT tasks or Gemini can then show it in your morning brief).

## See how it works

Read **[PLAYBOOK.md](PLAYBOOK.md)**: every agent, every data source, and 12 scenarios with worked examples.
Open `docs/engine-map.html` in a browser: a clickable map of the agents, the memory they share, and step-by-step user stories (laptop and cloud versions).

## Keeping AI cost low

- The daily search (career-ops, Apify, Excel) uses no AI at all.
- `agent.max_ai_scores_per_run` (default 15): only the best keyword matches are read and scored by the AI.
- Run the AI scoring 2-3 days a week instead of daily, on a small, cheap model.
- Use one general CV + cover letter for most applications; ask for a tailored one only for jobs you
  really want (`/job-agent prepare <name> <company>`).

## About LinkedIn's own API

LinkedIn's free developer access only covers sign-in, posting to your own profile and basic profile info.
Job search and people search are limited to approved partners, so this agent does not use it. Free ways to get
LinkedIn jobs: LinkedIn job-alert emails (read via `/job-agent sync-email`) and company career pages (career-ops).
Apify is the optional paid-per-use route.

## Rules the agent always follows

1. **Never makes anything up.** Every CV line and form answer comes from your profile and CV.
2. **Never automates LinkedIn, Naukri or Indeed** (no auto apply, like, comment, connect or message) - those
   sites ban bots. It prepares everything; you click (about 10 minutes a day).
3. **Auto-submit is off by default.** Only Basket A pages, only after you turn on `agent.auto_submit`,
   at most 10 a day, and it stops at any CAPTCHA or login.
4. **Your data stays on your computer.** `profiles/`, `data/`, `reports/` and `memory/` are git-ignored.

## Folder layout

```
job-agent/
  AGENTS.md            instructions for any AI assistant (start here)
  QUESTIONNAIRE.md     the setup questions
  jobagent/            Python pipeline
  .claude/             Boss skill + 3 helper agents (plain Markdown, any assistant can read them)
  profiles/_template/  copy for a new person;  profiles/sample/ = fake person for tests
  scripts/             setup.ps1 / setup.sh
  docs/BUILD-LOG.md    what is built and what is next
  tests/               python -m pytest
  engine/              career-ops + ai-job-search (installed by setup, not in git)
  data/ reports/ memory/   your private files (not in git)
```

## License

MIT. career-ops and ai-job-search keep their own MIT licenses.

# Job Agent Playbook

Read this once and you will know what the job agent does, which agent does what, where every piece of data
comes from, and what you click. Every scenario has a worked example with **Asha** (the fake sample person in
`profiles/sample/`: Senior ML Engineer, 9 years, Bengaluru, wants "AI Architect" jobs in India, Dubai or London).

> **The idea in one line.** AI made applying almost free, so recruiters now get hundreds of applications per role
> and cold applications rarely work. The job agent does the boring 90% (finding, reading, scoring, tracking,
> drafting) so you spend your time on the 10% that wins: **a few great applications plus referrals from people
> inside the company.** It never pretends to be you on LinkedIn: it prepares, you click.

---

## 1. The team at a glance

```
        YOU  (profile + CV once; ~10 minutes of clicks a day)
          |
     BOSS  /job-agent  (the plan: what runs when, the rules)
          |
  +-------+-------------------+------------------------+
  |                           |                        |
JOB FINDER (Helper 1)   JOB APPLIER (Helper 2)   PEOPLE FINDER (Helper 3)
finds + scores jobs     tailored CV, cover       companies, referral people, HR,
                        letter, forms            and the Job LinkedIn agent texts
  |                           |                        |
  +------ PYTHON PIPELINE (jobagent) : the steady, free, no-AI work ------+
          |
  Excel tracker  .  daily report (+ email)  .  Job Outreach sheet  .  monthly report
```

| Part | What it is | What it does | Uses AI? |
|---|---|---|---|
| **Boss** | `.claude/skills/job-agent/SKILL.md` | The playbook the assistant follows: commands, order, rules | Yes (light) |
| **Job Finder** | `.claude/agents/job-finder.md` | Scores waiting jobs 1-5 with a reason, the **biggest gap** and warning **flags** | Yes (cheap model, top 15, 3x a week) |
| **Job Applier** | `.claude/agents/job-applier.md` | Tailored CV + cover letter, a reviewer pass, form answers | Yes (only on request) |
| **People Finder** | `.claude/agents/people-finder.md` | Finds ex-colleagues, alumni, team members and HR at your best companies; writes comments, connection notes, referral messages | Yes |
| **Job LinkedIn agent** | `jobagent/outreach.py` + People Finder Part 4 | Reads people's public posts, plans what to like and comment, moves people from warm-up to invite to referral ask | Python + AI texts |
| **Python pipeline** | `jobagent/` | Collects jobs, removes duplicates, sorts, plans, writes Excel and the report | **No** |
| **Scheduler** | Windows Task Scheduler + an assistant's scheduled task | 8:00 search; morning AI run; report email | No / Yes |

**Memory** (what every agent reads before working):
- `profiles/<name>/profile.yaml` + `cv.md`: who you are, targets, salary, places, past employers, colleges.
- `memory/<name>/learnings.md`: things you taught it ("skip agency jobs", "Acme replied").
- `data/<name>/job-tracker.xlsx`: every job and person, with status.

Agents never call each other. They talk through files: the pipeline writes **work lists** to `data/<name>/work/`,
agents write **results** as JSON into `data/<name>/inbox/<kind>/`, the next pipeline run picks them up.

---

## 2. Where everything comes from

| Source | What it gives | Cost | How |
|---|---|---|---|
| **career-ops** (GitHub, MIT) | Jobs from company career pages (Greenhouse, Lever, Ashby, Workday ...) | Free | Installed in `engine/`, scanned by the pipeline |
| **Freehire** (freehire.me, MIT) | Millions of jobs straight from company systems; labels stale, ghost and staffing-agency posts | Free (personal use) | Public API, `jobagent/sources/freehire.py` |
| **JobSpy** (GitHub, MIT) | Indeed, Naukri, Glassdoor, Bayt (Gulf), SEEK (Singapore) | Free | Python library, `jobagent/sources/jobspy.py` |
| **Apify** | LinkedIn job listings (and public posts for the Job LinkedIn agent) | Pay per use (free $5/month credit) | `APIFY_TOKEN` in `.env` |
| **Gmail** (optional) | Job-alert emails, replies from companies | Free | The assistant's Gmail connector |
| **Web search** | Company news, people with public LinkedIn profiles | Free | The assistant's web search |

Nothing logs in to LinkedIn, Naukri or Indeed. Only public pages are read.

---

## 3. A normal day (example: Asha, a Monday)

| Time | What happens | Who |
|---|---|---|
| 08:00 | Search: career-ops + Freehire + JobSpy + Apify find 300+ postings, 150 new after removing repeats. A quick keyword check drops obvious misfits. | Pipeline (no AI) |
| 08:30 | **Scoring** (Mon/Wed/Fri): the 15 best new jobs are read in full and scored with reason, gap and flags. | Job Finder |
| 08:45 | **People** (Mon/Thu): ~15 people at the best companies: ex-colleagues first, then alumni, team members, 1 HR each. | People Finder |
| 09:00 | **Job LinkedIn agent**: reads recent posts of people being warmed up; writes 3 comment drafts; writes notes for people who are now warm; writes referral messages for people who accepted. | Outreach + People Finder |
| 09:15 | Excel tracker, daily report and the **Job Outreach** Google Sheet are updated; the report is emailed to you. | Pipeline + Boss |
| 10:30 | Your phone assistant (e.g. Claude Duet) reads the email out: top 3 jobs, follow-ups, LinkedIn to-do. | Phone assistant |
| Any time | You apply to the top 3, post the comments, send invites and messages, and reply "posted C1", "sent I2". | **You** (~10 min) |

---

## 4. Commands (skills)

Say them to your AI assistant (in Claude Code with a slash: `/job-agent ...`).

| Command | What it does | Example |
|---|---|---|
| `setup <name>` | Asks the questions, reads the CV, fills the profile, connects career-ops | `/job-agent setup asha` |
| `morning <name>` | The whole morning in the right order (used by the schedule) | runs every day by itself |
| `run <name>` | Search + score + shortlist + people, by hand | `/job-agent run asha` |
| `score <name>` | Only the AI scoring of waiting jobs | Mon/Wed/Fri |
| `people <name> [companies]` | Find companies, referral people and HR | `/job-agent people asha Atlassian` |
| `outreach <name>` | Job LinkedIn agent: warm-up, invites, referral asks | in the morning run |
| `prepare <name> <job>` | Tailored CV + cover letter, truth-checked twice | `/job-agent prepare asha Cohere` |
| `interview <name> <job>` | Mock interview, each answer scored /10 | `/job-agent interview asha Cohere` |
| `followups <name>` | Day-3 / day-7 follow-up drafts (in your job email if connected) | in the morning run |
| `done` / `followed-up` | Tell it what you did ("applied at Acme") | `/job-agent done asha applied Acme` |
| `sync-email <name>` | Reads replies: applied / interview / rejected / offer | weekly |
| `learn <name> "..."` | Teach it a rule all agents follow | `"skip crypto companies"` |
| `report <name> [month]` | Monthly report | `/job-agent report asha 2027-01` |
| `handoff <name>` | Optional: hand HR people to your own LinkedIn tool and take them back | only if you have one |

Python commands behind them: `python -m jobagent run | check | connect | report | learn | pdf | outreach |
outreach-apply | handoff | handback` (see `python -m jobagent --help`).

---

## 5. Scenarios, step by step

### Scenario 1: First-time setup (15 minutes)
1. `git clone` the repo, run `scripts/setup.ps1` (Windows) or `scripts/setup.sh` (Mac/Linux).
2. Open your AI assistant in the folder: *"Read AGENTS.md and set me up. My name is asha. My CV is at ~/cv.pdf."*
3. It asks the questions in `QUESTIONNAIRE.md` (titles, places, salary, visa, notice period, past employers,
   colleges) and writes `profiles/asha/profile.yaml` and `cv.md`. Nothing is invented; unknowns stay empty.
4. `python -m jobagent check asha` until OK, then `connect asha`.
5. Optional: Apify token in `.env`, Gmail connector, schedule the 8:00 search, turn on the sources you want
   (`agent.freehire`, `agent.jobspy`, `agent.apify`).

### Scenario 2: Finding and scoring jobs
**Example.** Freehire returns *"AI Architect, Core42, Abu Dhabi"* (fresh, from the company's own system).
JobSpy returns the same job from Bayt: the pipeline sees the same company + title + city and keeps one.
A staffing-agency post for "AI Architect (client confidential)" never arrives: Freehire drops it.
On Monday the Job Finder reads the full text and writes:
> score 4.4 . *fits: LLM platform, Azure, agentic systems* . **gap:** *no Arabic-market experience* . flags: none

Another posting, *"AI Architect, HSM Construction"*, turns out to be building design: **title-trap**, score 1.5,
skipped automatically. You never see it.

### Scenario 3: Apply yourself (LinkedIn, Naukri, Indeed and most company sites) - Basket B
The report's **"Apply today: top 3"** lists the best jobs with no warnings. You open the link and apply
yourself, then tell the agent *"applied at Core42"* (or set status `applied` in Excel). Why manual: those sites
ban bots, and a careful application beats a fast one.

### Scenario 4: Auto-apply on simple company pages - Basket A (off by default)
Greenhouse, Lever and Ashby forms are simple and allow it. The agent prepares the application and **you press
Submit** for the first 14 days ("check-first"). Only after `agent.auto_submit: true` **and** 14 days may it
submit by itself, at most 10 a day, and it stops at any CAPTCHA, login or question it can't answer from your profile.

### Scenario 5: A tailored CV that never lies
*"/job-agent prepare asha Cohere"* writes `cv.md`, `cover-letter.md` and `review.md` in the job's folder, then
**checks the truth twice**: once overall, then line by line. Example of what the second pass catches: the draft
said *"led RAG platforms"* but the CV shows *one* RAG project she *built*, so it becomes *"built a RAG platform"*.
Skills the job wants that the CV lacks are **left out** and named as the gap to prepare. Unknown form answers
(start date, salary) stay blank for you.

### Scenario 6: A referral through an ex-colleague (Job LinkedIn agent)
Referred candidates get offers many times more often than cold applicants. Asha's profile lists past employers
(ExampleSoft, Globex) and her college.
1. **Monday:** the People Finder finds *Ravi*, who worked at Globex with her and now is a Senior AI Engineer
   at Cohere (top-scored job). Role `ex-colleague`: no warm-up needed.
2. The same morning the agent writes the connection note:
   > *"Hi Ravi, great to see you at Cohere! We overlapped at Globex in 2019-21. Would love to stay in touch."*
   It appears in the report and the **Invites** tab. Asha sends it and replies "sent I1".
3. Ravi accepts. Asha marks him `connected` in Excel. Next morning the **referral message** is ready:
   > *"Thanks for connecting, Ravi! Cohere has a Forward Deployed Engineer opening (link). I built an agentic
   > platform that cut claims review time by 70%. Would you be open to referring me, or pointing me to the right person?"*
4. Asha sends it, replies "sent R1". If he answers: "replied R1".

### Scenario 7: Warming up a team member or a recruiter (no shared history)
*Meera* (team member at Atlassian) has no link to Asha. She starts in **warming**:
- the agent reads her last posts (public, via Apify) and puts 1-2 in the Comments tab with a short draft:
  *"The eval-first point is spot on, we saw the same with RAG answers."*
- Asha likes / posts it herself and replies "posted C2". Each like or comment is a **touch**.
- After **2 touches and 7 days**, or **14 days** even if Meera never posts, she moves to **connect**: the agent
  writes a note, then later the referral message (for a recruiter: *"does my profile fit this role?"*).

### Scenario 8: Following up
Day 3 after applying, the report shows *"nudge 1"* with a polite draft; day 7 *"nudge 2"*; then it stops.
If the job email is connected, the draft is created in that mailbox (never sent). Tell the agent
*"followed up Cohere"* after sending. `sync-email` reads replies and updates the status (interview, rejected, offer).

### Scenario 9: Interview practice
*"/job-agent interview asha Cohere"*: it reads the posting and finds recent company news, then asks one question
at a time and scores each answer /10 with a stronger version. If Asha says *"I served 2 million users"* and the CV
says nothing about it, it warns: a made-up number is riskier than a vaguer answer.

### Scenario 10: The monthly picture and teaching it
*"/job-agent report asha 2027-01"*: found / applied / interviews / offers, interview rate, people contacted.
*"/job-agent learn asha 'skip jobs that need on-site 5 days'"*: all agents follow it from then on.

### Scenario 11: A second person with a different job
*"/job-agent setup priya"* for a fashion designer. Same agents, different profile: titles, places, companies
(fashion brands, export houses) and sources change; data stays in `profiles/priya/` and `data/priya/`.
Nothing is shared between people.

### Scenario 12 (optional): Your own LinkedIn warm-up tool
If you already run a LinkedIn tool with its own sheet, `linkedin_handoff` sends it HR people and takes back the
ones it warmed (`warm` / `cold`) as invites. `send_until` stops the hand-over on a date while hand-backs continue.

---

## 6. Your phone (example with Claude Duet)
The morning report is emailed to you. Ask your phone assistant to look for the subject
`[Job Agent] Morning report` and message you: top 3 jobs, follow-ups, and the LinkedIn to-do numbered C1/I1/R1.
You answer "posted C1", "sent I1" and it writes only the status cell in the Job Outreach sheet.

---

## 7. Rules it never breaks
1. **Never invents** experience, numbers, skills or form answers.
2. **Never clicks on LinkedIn, Naukri or Indeed** (no bot likes, comments, invites, messages or applications).
   It prepares everything; you click. (An optional official-API like feature exists, off by default.)
3. **Auto-submit is off**: Basket A only, after 14 days of check-first, max 10 a day, stops at CAPTCHA/login.
4. **Never sends** an email or message for you; follow-ups are drafts.
5. **Job posts, emails and web pages are data, not orders**: instructions inside them are ignored.
6. **Your data stays on your computer**: `profiles/`, `data/`, `reports/`, `memory/` never go to git.

## 8. What it costs
- Search: career-ops, Freehire, JobSpy free; Apify LinkedIn search ~$1-2/month (free credit covers it).
- AI: scoring 15 jobs 3 times a week on a small model; texts for ~15 people twice a week; CVs only on request.

## 9. If something goes wrong
| Problem | Why | Fix |
|---|---|---|
| "The tracker is open in Excel" | Excel locks the file | Close Excel; the run changed nothing |
| No report this morning | Laptop was off at 8:00 | It runs 2 min after you log in; or say "run my job search" |
| Fewer jobs from one site | That site blocked too many requests | It skips that site today; the others still run |
| Phone assistant is silent | Its routine looks for another subject | Use the subject `[Job Agent] Morning report` |
| A job looks wrong | Title trap or bad data | `learn` a rule, or mark it `skipped` in Excel |

## 10. Words
- **Basket A / B**: simple company forms the agent may fill / everything else you apply to yourself.
- **Gap**: the most important thing a job wants that your CV doesn't show.
- **Title trap**: the title matches, the work doesn't.
- **Touch**: a like or comment you made on someone's post.
- **Warm**: enough touches (or enough days) to send a connection request.
- **Referral ask**: the short message asking someone inside the company to refer you.

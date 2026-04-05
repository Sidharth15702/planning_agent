# PAAI — Personal AI Planning Agent

A Telegram-based personal AI planning agent that manages tasks, calendar, and priorities across all domains of life — full-time work, a side project, a course, and home responsibilities. It generates intelligent, time-blocked daily and weekly plans by combining real-time data from Notion (tasks) and Outlook (calendar) with a deep understanding of the user's schedule patterns, energy levels, and priorities — all powered by GPT-5.1.

The agent is not a simple to-do list or calendar app. It *reasons* about trade-offs: when a new meeting conflicts with a workout, it flags the conflict and offers options. When a side project hasn't received its protected time for a few days, it escalates. When Sunday is getting overloaded, it pushes back.

---

## Demo

> 📹 **Video demo:** https://youtu.be/S4GQPylNmeQ

---

## Problem Statement

Managing 50-55 hours of weekly work across a full-time job, an ambitious side project, a course, and personal responsibilities requires constant re-planning. The typical workflow looks like:

- **Morning**: Check calendar, check Notion tasks, mentally build a plan, forget half of it by noon
- **Mid-day**: A new meeting appears. The plan is now broken. No time to re-plan.
- **Evening**: Realise the side project got zero time today. Again.
- **Sunday**: No idea how the week went. No data. No reflection.

Existing tools (Notion, Google Calendar, Todoist) are *storage* — they hold tasks and events but don't *think* about them. There is no tool that:

1. Knows that post-office hours (20:30–22:30) are low-energy and shouldn't get deep work
2. Understands that Saturday has a fixed class at 11:00 and the workout needs to move earlier
3. Tracks whether the 50–55 hour weekly target is on pace by Wednesday
4. Automatically generates a time-blocked plan that accounts for all of the above
5. Adjusts the plan in real-time when a new meeting drops in

---

## Architecture

```
┌─────────────────────────────────────────────────┐
│  bot.py (main thread — async event loop)        │
│  ├── 12 command handlers (/plan, /week, ...)    │
│  ├── ConversationHandler (evening tracker)       │
│  └── Free-text → intent detection → routing     │
├─────────────────────────────────────────────────┤
│  scheduler.py (daemon thread — sync)            │
│  └── 5 automated routines via httpx             │
├─────────────────────────────────────────────────┤
│  agent.py — LLM orchestration (gpt-5.1)        │
│  ├── prompts.py — 14 task-specific prompts      │
│  ├── memory.py — memory.yaml R/W + tracker      │
│  ├── notion_tasks.py — Notion CRUD              │
│  └── calendar_reader.py — ICS parser            │
└─────────────────────────────────────────────────┘
```

## Tech Stack

| Component | Choice |
|-----------|--------|
| Language | Python 3.11 |
| LLM | gpt-5.1-chat-latest (single model for all calls) |
| Interface | Telegram Bot (python-telegram-bot v21) |
| Task DB | Notion API |
| Calendar | Outlook ICS (read-only subscription URL) |
| Memory | memory.yaml |
| Scheduler | Python `schedule` library (daemon thread) |
| Hosting | Railway |

---

## Key Design Decisions

**Soft preferences, not hard rules.** The user's workout, meals, and rest windows are described in `memory.yaml` as typical patterns. The code never blocks these times — only ICS calendar events and fixed commitments (like a Saturday class) are hard-blocked. Everything else is reasoning fuel for the LLM.

**Single memory file.** All personal context — schedule patterns, energy mapping, task categories, weekly targets, and accumulated learnings — lives in one YAML file that the agent reads at the start of every interaction. Transparent and fully editable.

**Context assembly pattern.** Every LLM call receives: `[CURRENT TIME] + [USER MEMORY] + [CALENDAR] + [TASKS]`. The agent always knows what day it is, what the user's preferences are, what meetings are scheduled, and what tasks are pending.

**Midnight-crossing schedule.** The productive day runs from 09:30 to 01:30 the next calendar day. All date/time logic handles this correctly.

---

## Bot Commands

| Command | Description |
|---------|-------------|
| `/plan` | Today's time-blocked schedule |
| `/tomorrow` | Tomorrow's plan |
| `/week` | Mon–Sun weekly plan |
| `/status` | What's done, what's left, what to do next |
| `/done [task]` | Mark a task as done in Notion |
| `/add [details]` | Add a new task to Notion |
| `/defer [task]` | Defer a task |
| `/reschedule [desc]` | Reshuffle today's plan around a new constraint |
| `/recap` | Log today's hours and workout (weekly tracker) |
| `/memory` | View current memory.yaml |
| `/backup` | Export memory.yaml as base64 (for Railway persistence) |
| `/help` | List all commands |

Free-text messages are automatically classified by intent and routed to the right handler.

---

## Automated Schedule (IST)

| Time | Routine |
|------|---------|
| Daily 10:00 | Morning briefing |
| Daily 22:30 | Evening recap + tracker prompt |
| Sunday 10:00 | Weekly review (reads last week's tracker) |
| Sunday 19:00 | Weekly plan for the coming week |
| Monday 09:30 | Weekly tracker reset |

---

## Enhancements Roadmap

### Phase 1 — Clean Up the Foundation

- Audit all Notion tasks: fill in missing durations, energy levels, and notes
- Remove stale tasks cluttering the planning context
- Break large tasks into concrete sub-tasks
- Update `memory.yaml` after real usage to reflect actual patterns rather than assumptions

### Phase 2 — Prompt Iteration

- Review generated plans and identify recurring weaknesses (wrong energy slot, TravelAI squeezed, etc.)
- Add few-shot examples to planning prompts: "here's what a good Monday looks like"
- Tune the reschedule prompt for cascading changes
- Trim context per task type — don't dump the full task backlog into every call

### Phase 3 — Deep Personalisation *(the main goal)*

**Project context awareness.** Add structured project briefs to `memory.yaml`:
- Current sprint, key tasks, blockers, next milestone, recent progress
- Agent can then say: "The auth integration is blocking everything else in TravelAI — suggest focusing there tonight."
- Weekly plans become milestone-aware: "Demo in 10 days. At current pace you need 2 hrs/day. You're averaging 1.5."

**Pattern learning from usage.**
- Track which tasks get deferred repeatedly → surface: "You've deferred this 4 times. Drop it or schedule it specifically?"
- Learn energy mapping from actual behaviour, not just stated preferences
- Track plan adherence and adapt slot recommendations accordingly

**Proactive intelligence.**
- Deadline awareness: "TSAI assignment due Saturday. Zero hours logged this week. Suggesting a 2-hour block Thursday."
- Workload alerts: "You're at 42 hours by Thursday — on pace for 58+. Consider cutting Saturday."
- Context-aware rescheduling: understands that moving the TravelAI block costs more than moving a P3 admin task

**Memory evolution.**
- Agent proposes memory updates based on *observed* patterns, not just explicit user requests
- Accumulates a "planning playbook" in learnings: rules it has discovered that improve plan quality

### Phase 4 — Future Features

- Voice input via Telegram voice messages → transcribe → process as free-text
- Multi-week planning for projects with milestones
- Auto-fill tracker from a time-tracking integration (Toggl, RescueTime)
- Smart ping notifications: "You have a meeting in 15 minutes — current task should wrap up"

---

## Setup

### Prerequisites

- Python 3.11+
- OpenAI API key
- Telegram Bot token (via @BotFather)
- Notion integration token + task database ID
- Outlook ICS calendar subscription URL

### Environment Variables

Copy `.env.example` to `.env` and fill in all values:

```
OPENAI_API_KEY=
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
NOTION_TOKEN=
NOTION_TASK_DB_ID=
OUTLOOK_ICS_URL=
MEMORY_YAML_B64=       # for Railway deployment
TZ=Asia/Kolkata
```

### Notion Database Schema

Create a Notion database with these properties:

| Property | Type | Values |
|----------|------|--------|
| Name | Title | |
| Category | Select | AB InBev, TravelAI, Home, TSAI, Admin |
| Priority | Select | P1 — Must do soon, P2 — This week, P3 — Backlog |
| Status | Select | Todo, In Progress, Done, Deferred |
| Duration | Number | Minutes (15, 30, 60, 90, 120, 180) |
| Due Date | Date | |
| Energy | Select | High, Medium, Low |
| Notes | Rich Text | |
| Week | Date | Monday of planned week |

### Run Locally

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python bot.py
```

### Deploy to Railway

1. Push to GitHub (ensure `.env` and `memory.yaml` are gitignored)
2. New project on Railway → deploy from GitHub repo
3. Add all env variables in Railway Variables tab, including `TZ=Asia/Kolkata`
4. Encode `memory.yaml` for persistence:
   ```bash
   python -c "import base64; print(base64.b64encode(open('memory.yaml','rb').read()).decode())"
   ```
5. Add output as `MEMORY_YAML_B64` in Railway Variables → deploy

After any significant memory update, run `/backup` in Telegram and update `MEMORY_YAML_B64` in Railway.

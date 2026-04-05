# PAAI — Personal AI Planning Agent

## 1. Summary

PAAI is a Telegram-based personal AI planning agent that manages tasks, calendar, and priorities across all domains of life — full-time work (AB InBev), a side project (TravelAI / Lipi), an AI/ML course (TSAI), and home responsibilities. It generates intelligent, time-blocked daily and weekly plans by combining real-time data from Notion (tasks) and Outlook (calendar) with a deep understanding of the user's schedule patterns, energy levels, and priorities — all powered by GPT-5.1.

The agent is not a simple to-do list or calendar app. It *reasons* about trade-offs: when a new meeting conflicts with a workout, it flags the conflict and offers options. When TravelAI hasn't received its protected 90 minutes for three days, it escalates. When Sunday is getting overloaded, it pushes back. The goal is a planning assistant that thinks like a chief of staff — not a notification system.

---

## 2. Problem Statement

### The core problem

Managing 50-55 hours of weekly work across a full-time job, an ambitious side project, a course, and personal responsibilities requires constant re-planning. The typical workflow looks like:

- **Morning**: Check calendar, check Notion tasks, mentally build a plan, forget half of it by noon
- **Mid-day**: A new meeting appears. The plan is now broken. No time to re-plan.
- **Evening**: Realize TravelAI got zero time today. Again.
- **Sunday**: No idea how the week went. No data. No reflection.

Existing tools (Notion, Google Calendar, Todoist) are *storage* — they hold tasks and events but don't *think* about them. There is no tool that:

1. Knows that post-office hours (20:30-22:30) are low-energy and shouldn't get deep work
2. Understands that Saturday has a fixed TSAI class at 11:00 and the workout needs to move earlier
3. Tracks whether the 50-55 hour weekly target is on pace by Wednesday
4. Automatically generates a time-blocked plan that accounts for all of the above
5. Adjusts the plan in real-time when a new meeting drops in

### What success looks like

The agent should eventually feel like a well-briefed executive assistant who:
- Knows the user's rhythms, preferences, and priorities without being told each time
- Proactively surfaces conflicts and suggests resolutions
- Keeps the user honest about weekly targets and commitments
- Gets better over time as it learns patterns and preferences

---

## 3. Implementation

### 3.1 Architecture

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

### 3.2 Tech Stack

| Component | Choice | Rationale |
|-----------|--------|-----------|
| Language | Python 3.11 | Best ecosystem for LLM + Telegram + Notion |
| LLM | gpt-5.1-chat-latest | Single model for all calls — planning, intent detection, status |
| Interface | Telegram Bot (python-telegram-bot v21) | Best mobile experience, free, no app to build |
| Task DB | Notion API | Best mobile app, great API, structured task management |
| Calendar | Outlook ICS (read-only) | No IT approval needed, self-published subscription URL |
| Memory | memory.yaml | Structured, human-readable, agent can suggest updates |
| Scheduler | Python `schedule` library | Runs inside bot process, simple, no extra service |
| Hosting | Railway | Easiest deploy, no cold starts, free tier |

### 3.3 Key Design Decisions

**Soft preferences, not hard rules.** The user's workout, meals, and rest windows are described in `memory.yaml` as typical patterns. The code never blocks these times — only ICS calendar events and the Saturday TSAI class are hard-blocked. Everything else is reasoning fuel for the LLM, which can say "you usually work out at 11, but you have a meeting — want to move it to 09:30?"

**Single memory file.** All personal context — schedule patterns, energy mapping, task categories, weekly targets, and accumulated learnings — lives in one YAML file that the agent reads at the start of every interaction. This makes the agent's knowledge transparent and editable.

**Context assembly pattern.** Every LLM call receives: `[CURRENT TIME] + [USER MEMORY] + [CALENDAR] + [TASKS]`. The agent always knows what day it is, what the user's preferences are, what meetings are scheduled, and what tasks are pending. This is the "briefing" that makes the plans contextual.

**Midnight-crossing schedule.** The user's productive day runs from 09:30 to 01:30 the next calendar day. All date/time logic handles this — "today" before 06:00 IST means the previous calendar day's schedule.

### 3.4 Module Breakdown

**Module 1 — Data Layer** (`notion_tasks.py`, `calendar_reader.py`, `utils.py`)
- Notion: 8 functions covering query, create, update, search with pagination and compound filters
- Calendar: ICS parsing with recurrence expansion, 5-minute smart caching for the ~2MB feed, free-slot calculation that only hard-blocks real meetings + TSAI
- Utils: IST timezone constant used everywhere, MarkdownV2 escaping, task formatting for prompts

**Module 2 — Agent Core** (`agent.py`, `prompts.py`, `memory.py`)
- Single `_call_llm()` function with retry (2s backoff) and model fallback (gpt-5.2 if 5.1 unavailable)
- 14 task-specific system prompts built on a shared BASE_PROMPT
- Memory module: atomic writes, dot-notation updates, weekly tracker with auto-reset, learning accumulation

**Module 3 — Telegram Bot** (`bot.py`)
- 12 slash commands: `/plan`, `/week`, `/status`, `/done`, `/add`, `/defer`, `/reschedule`, `/tomorrow`, `/memory`, `/backup`, `/recap`, `/help`
- Free-text intent detection — any message gets classified and routed to the right handler
- Auth-gated to a single chat ID
- `safe_reply()` wrapper: tries Markdown, falls back to plain text when LLM output breaks formatting

**Module 4 — Automations** (`scheduler.py`)
- Morning briefing daily at 10:00
- Evening recap daily at 22:30 (triggers tracker conversation)
- Weekly review Sunday 10:00, weekly plan Sunday 19:00, tracker reset Monday 09:30
- Scheduler runs in daemon thread, sends via sync httpx (never touches bot's async loop)

**Module 5 — Tracker & Deploy** (`memory.py` tracker, `Dockerfile`, `railway.toml`)
- Evening tracker conversation: asks hours worked + workout → updates memory → shows weekly progress
- Memory persistence on Railway via base64 env variable with `/backup` command
- Restart-on-failure policy with 5 retries

### 3.5 Testing

| Test Suite | Tests | Status |
|------------|-------|--------|
| `test_memory.py` | 8 tests (load, save, roundtrip, dot-notation update, tracker CRUD, reset, progress, learning) | All pass |
| `test_notion.py` | 4 tests (query 45 real tasks, planning groups across 5 categories, fuzzy search, add + mark_done) | All pass |
| `test_calendar.py` | 6 tests (daily events, formatting, free slots, TSAI Saturday block, workout not hard-blocked, weekly events) | All pass |

---

## 4. Current Limitations

- **Planning quality is "okay-ish"** — the LLM generates structurally correct time-blocked plans, but they lack the nuance of someone who deeply understands ongoing project context
- **No project-level awareness** — the agent knows task names and categories but doesn't understand what TravelAI's current sprint looks like, what's blocked, or what the next milestone is
- **Notion database is raw** — tasks were bulk-added without consistent durations, energy levels, or notes. The signal-to-noise ratio in the task data fed to the LLM is low
- **Prompts are v1** — they describe the user's patterns but don't yet leverage patterns the agent has observed
- **No feedback loop** — the agent doesn't learn from which plans the user actually followed vs. ignored

---

## 5. Enhancements Roadmap

### Phase 1: Clean Up the Foundation

**Notion Database Hygiene**
- Audit all 45 tasks: fill in missing durations, energy levels, and notes
- Remove stale/completed tasks that are cluttering the planning context
- Add sub-task breakdowns for large items (e.g. "Build Lipi onboarding flow" → 4-5 concrete sub-tasks)
- Establish a consistent naming convention: `[Verb] [Object]` (e.g. "Review Q2 dashboard", "Fix auth token expiry")
- Add the Week property to tasks to enable week-level planning accuracy

**Memory File Polish**
- Update `memory.yaml` after 1-2 weeks of real usage based on actual patterns (not assumptions)
- Add project-specific context to the projects section (current sprint, blockers, next milestones)

### Phase 2: Prompt Iteration

**Iterative Prompt Improvement**
- Review 10-15 generated plans and identify recurring weaknesses:
  - Are tasks being placed in wrong energy slots?
  - Is TravelAI consistently getting its protected time?
  - Are meal/workout mentions natural or robotic?
- Refine BASE_PROMPT with specific examples of good vs. bad plans
- Add few-shot examples to planning prompts: "Here's what a good Monday plan looks like for Sidharth"
- Tune the reschedule prompt to better handle cascading changes (moving one thing affects three others)
- Improve intent detection accuracy by adding edge-case examples to the classification prompt

**Context Window Optimization**
- Currently dumps the entire memory.yaml (~7K chars) into every prompt — trim to only relevant sections per task type
- For daily plans: include only today's category-relevant tasks, not the entire backlog
- Add a context budget: if total context exceeds 6000 tokens, summarise rather than truncate

### Phase 3: Deep Personalisation — The Real Goal

This is where the agent transforms from "a planner that knows my schedule" to "a planner that knows *me*."

**Project Context Awareness**
- Add structured project briefs to `memory.yaml` for each active project:
  ```yaml
  travelai:
    current_sprint: "Onboarding flow v1"
    key_tasks: ["Auth integration", "Welcome screens", "First trip wizard"]
    blockers: ["Waiting on API key from partner"]
    next_milestone: "Demo to advisors — April 20"
    recent_progress: "Completed location search, started auth"
  ```
- The agent can then say: "You have 90 mins for TravelAI tonight. The auth integration is blocking the welcome screens — suggest focusing there."
- Weekly plans become project-aware: "TravelAI demo is in 10 days. At current pace, you need 2 hrs/day to finish. You're averaging 1.5. Want to add a Saturday evening block?"

**Pattern Learning from Usage**
- Track which tasks the user actually completes vs. defers repeatedly → surface these: "You've deferred 'Fix kitchen shelf' 4 times. Want to drop it to P3 or schedule it for Sunday morning specifically?"
- Track plan adherence: if the user consistently ignores the 11am workout slot on Tuesdays (maybe that's a heavy meeting day), learn and adapt
- Track energy patterns vs. plan: if high-energy tasks placed in post-office slots consistently get deferred, learn the mapping is wrong

**Proactive Intelligence**
- Deadline awareness: "The TSAI assignment is due Saturday. You have 0 hours logged against it this week. Suggesting a 2-hour block Thursday night."
- Workload balancing: "You're at 42 hours by Thursday. You'll likely hit 55+ if you keep this pace — consider cutting Saturday to half-day."
- Context-aware rescheduling: when a new meeting appears, the agent doesn't just shuffle slots — it understands that moving the TravelAI block costs more than moving a P3 admin task
- Weekly planning that references last week's review: "Last week TravelAI only got 5 hours (target: 10.5). Prioritising it in this week's plan."

**Memory Evolution**
- Move from static `memory.yaml` to a system where the agent proposes memory updates based on observed patterns, not just explicit user requests
- "I've noticed you usually skip workouts on Thursdays — your calendar shows back-to-back meetings that day. Should I stop scheduling workouts on Thursdays?"
- Accumulate a "planning playbook" in the learnings section — rules the agent has discovered that improve plan quality

**Conversation Memory**
- Currently every interaction is stateless (beyond memory.yaml). Add short-term conversation context so the agent remembers what was discussed earlier today
- "This morning you said the AB InBev report was almost done. Should I mark it as Done or keep it for tomorrow?"

### Phase 4: Advanced Features (Future)

- **Voice input** via Telegram voice messages → transcribe → process as free-text
- **Multi-week planning** for projects with milestones
- **Integration with actual time tracking** (e.g. Toggl, RescueTime) to auto-fill tracker instead of manual input
- **Smart notifications** — don't just brief at 10:00, ping when a meeting is in 15 minutes and the current task should wrap up
- **Collaborative awareness** — if the AB InBev calendar shows team members OOO, factor that into planning

---

## 6. The North Star

The end state is an agent that doesn't need to be asked `/plan` — it *knows* when to plan, what to plan, and how to adapt. It has deep context on every project, understands which tasks are blocked and why, tracks progress against milestones, and surfaces the right information at the right time.

The difference between a good planner and a great one isn't the schedule format — it's knowing that "Review Q2 dashboard" actually means "prepare for the Thursday leadership meeting where the VP will ask about revenue trends", and that it should be prioritised over "Fix auth token expiry" which has no external deadline.

Getting there requires iterative loops: use the agent daily → notice where plans are weak → improve prompts and context → use again → repeat. The technical infrastructure is built. The personalisation is the journey.

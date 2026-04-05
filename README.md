# Personal AI Planning Agent

A Telegram bot that serves as a holistic personal planner — managing tasks across work, side projects, courses, and home life. Uses GPT to generate intelligent time-blocked plans based on your priorities, energy patterns, and calendar.

## Stack

- **Python 3.11** + **OpenAI API** (gpt-5.1-chat-latest)
- **Telegram Bot** (python-telegram-bot v21)
- **Notion** for task management
- **Outlook ICS** for calendar (read-only)
- **Railway** for hosting

## First-Time Setup

### Step 1 — Get API Keys (~30 min)

1. **OpenAI**: [platform.openai.com](https://platform.openai.com) → API Keys → Create Key
2. **Notion**: [notion.com/my-integrations](https://notion.com/my-integrations) → New integration → "Planning Agent" → copy token
3. **Telegram Bot**: Open Telegram → message `@BotFather` → `/newbot` → follow steps → copy bot token

### Step 2 — Set Up Notion Database (~20 min)

1. Create a new page in Notion called "Task Database"
2. Add a **Database — Full Page**
3. Create these properties (case-sensitive):

| Property | Type | Values |
|----------|------|--------|
| Name | Title | (task description) |
| Category | Select | AB InBev, TravelAI, Home, TSAI, Admin |
| Priority | Select | P1 — Must do soon, P2 — This week, P3 — Backlog |
| Status | Select | Todo, In Progress, Done, Deferred |
| Duration | Number | Estimated minutes (15, 30, 60, 90, 120, 180) |
| Due Date | Date | Hard deadline (blank if none) |
| Energy | Select | High, Medium, Low |
| Notes | Rich Text | Context, links, sub-tasks |
| Week | Date | Monday date of the planned week |

4. Share the database with your integration: ⋯ → Connections → Add → "Planning Agent"
5. Copy the database URL — the 32-char ID after the last `/` (before `?`) is your `NOTION_TASK_DB_ID`

### Step 3 — Get Outlook ICS URL (~5 min)

1. Open [Outlook Web](https://outlook.office.com) → Settings → View all Outlook settings
2. Calendar → Shared Calendars
3. Publish a calendar: select "Calendar", permission = "Can view all details"
4. Copy the **ICS link**

### Step 4 — Configure Environment

```bash
cp .env.example .env
# Fill in all values in .env
```

### Step 5 — Get Your Telegram Chat ID (~5 min)

```bash
pip install -r requirements.txt
python bot.py
```

Open Telegram → find your bot → send `/start` → bot replies with your chat ID.
Add it to `.env` as `TELEGRAM_CHAT_ID`. Restart the bot.

### Step 6 — Test Locally (~30 min)

```bash
python bot.py
```

Test these commands in Telegram:
- `/start` — verify chat ID
- `/plan` — time-blocked schedule for today
- `/week` — Mon-Sun plan
- `/status` — remaining tasks
- `/add Review TravelAI backlog TravelAI P1 60` — create task in Notion
- `/done [task name]` — mark task done
- Send free text: "my manager added a call at 11am" — verify conflict handling

### Step 7 — Deploy to Railway (~20 min)

1. Push code to GitHub (ensure `.env` and `memory.yaml` are in `.gitignore`)
2. Go to [railway.app](https://railway.app) → New Project → Deploy from GitHub
3. Add all `.env` variables in Railway Variables tab
4. Set `TZ=Asia/Kolkata` in Railway variables
5. Encode memory.yaml for Railway:
   ```bash
   python -c "import base64; print(base64.b64encode(open('memory.yaml','rb').read()).decode())"
   ```
6. Add the output as `MEMORY_YAML_B64` in Railway Variables
7. Deploy and test via Telegram

## Bot Commands

| Command | Description |
|---------|-------------|
| `/plan` | Today's time-blocked schedule |
| `/tomorrow` | Tomorrow's plan |
| `/week` | Mon-Sun weekly plan |
| `/status` | What's done, what's left |
| `/done [task]` | Mark a task as done |
| `/add [details]` | Add a new task |
| `/defer [task]` | Defer a task |
| `/reschedule [desc]` | Reshuffle today's plan |
| `/recap` | Start evening tracker (hours + workout) |
| `/memory` | View current memory |
| `/backup` | Export memory.yaml as base64 |
| `/help` | List all commands |

Free-text messages are automatically classified and routed to the right handler.

## Automated Schedules (IST)

| Time | Routine |
|------|---------|
| Daily 10:00 | Morning briefing |
| Daily 22:30 | Evening recap + tracker prompt |
| Sunday 10:00 | Weekly review |
| Sunday 19:00 | Weekly plan for next week |
| Monday 09:30 | Tracker reset |

## Keeping Memory in Sync on Railway

Railway doesn't persist files across redeploys. After significant memory updates:
1. Send `/backup` in Telegram
2. Copy the base64 string
3. Update `MEMORY_YAML_B64` in Railway Variables
4. Redeploy

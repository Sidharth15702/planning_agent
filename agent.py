"""Agent core — assembles context, calls OpenAI, returns responses."""

import os
import asyncio
import logging
import time

import yaml
import openai
from dotenv import load_dotenv

from prompts import get_system_prompt
from memory import load_memory
from utils import now_ist, today_ist, format_tasks_for_prompt, IST

load_dotenv()

logger = logging.getLogger("planning-agent.agent")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
ICS_URL = os.getenv("OUTLOOK_ICS_URL", "")

MODEL = "gpt-5.1-chat-latest"
FALLBACK_MODEL = "gpt-5.2-chat-latest"


# ── Low-level LLM call ──────────────────────────────────────

async def _call_llm(system: str, user_content: str,
                    max_tokens: int = 2048) -> str:
    """Call OpenAI with retry and model fallback.
    Note: gpt-5.1 only supports temperature=1 (default), so we don't set it."""
    if not OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY not set in environment")

    client = openai.AsyncOpenAI(api_key=OPENAI_API_KEY)
    model = MODEL

    for attempt in range(2):
        try:
            t0 = time.time()
            response = await client.chat.completions.create(
                model=model,
                max_completion_tokens=max_tokens,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user_content},
                ],
            )
            elapsed = time.time() - t0
            result = response.choices[0].message.content
            usage = response.usage
            logger.info(
                "LLM call: model=%s, tokens=%d/%d, time=%.1fs",
                model,
                usage.prompt_tokens if usage else 0,
                usage.completion_tokens if usage else 0,
                elapsed,
            )
            return result

        except openai.NotFoundError:
            if model == MODEL:
                logger.warning("Model %s not found, falling back to %s", MODEL, FALLBACK_MODEL)
                model = FALLBACK_MODEL
                continue
            raise

        except (openai.APITimeoutError, openai.APIConnectionError,
                openai.RateLimitError, openai.InternalServerError) as e:
            if attempt == 0:
                logger.warning("LLM call failed (attempt 1), retrying in 2s: %s", e)
                await asyncio.sleep(2)
                continue
            raise

    return "Sorry, I couldn't generate a response right now. Please try again."


# ── Context assembly ─────────────────────────────────────────

def _build_context(task_type: str, extra: dict = None) -> str:
    """Assemble the full context string for the LLM."""
    extra = extra or {}
    now = now_ist()
    memory = load_memory()

    ctx = f"[CURRENT TIME] {now.strftime('%A %d %B %Y, %H:%M IST')}\n\n"
    ctx += f"[USER MEMORY]\n{yaml.dump(memory, allow_unicode=True, default_flow_style=False)}\n\n"

    # Calendar context for planning/briefing tasks
    planning_tasks = {
        "daily_plan", "weekly_plan", "reschedule",
        "morning_briefing", "evening_recap",
    }
    if task_type in planning_tasks:
        try:
            from calendar_reader import get_events_for_date, format_events_for_prompt
            target_date = extra.get("date", today_ist())
            events = get_events_for_date(ICS_URL, target_date)
            ctx += f"[CALENDAR]\n{format_events_for_prompt(events)}\n\n"
        except Exception as e:
            logger.warning("Failed to fetch calendar: %s", e)
            ctx += "[CALENDAR]\nUnable to fetch calendar events.\n\n"

    # Task context for planning/status tasks
    task_tasks = {
        "daily_plan", "weekly_plan", "reschedule",
        "morning_briefing", "priority_advice", "status_check",
        "evening_recap",
    }
    if task_type in task_tasks:
        try:
            from notion_tasks import get_tasks_for_planning
            tasks = get_tasks_for_planning()
            ctx += f"[TASKS]\n{format_tasks_for_prompt(tasks)}\n\n"
        except Exception as e:
            logger.warning("Failed to fetch tasks: %s", e)
            ctx += "[TASKS]\nUnable to fetch tasks from Notion.\n\n"

    # Tracker context for review/recap
    if task_type in {"weekly_review", "evening_recap"}:
        from memory import get_weekly_progress
        ctx += f"[WEEKLY PROGRESS]\n{get_weekly_progress()}\n\n"

    # Extra context
    for key, val in extra.items():
        if key != "date":
            ctx += f"[{key.upper()}]\n{val}\n\n"

    return ctx


# ── Public API: high-level agent functions ───────────────────

async def run_agent(task_type: str, user_message: str = "",
                    extra: dict = None) -> str:
    """Main entry point for all agent tasks."""
    system = get_system_prompt(task_type)
    context = _build_context(task_type, extra)
    user_content = f"{context}\n\n{user_message}".strip()
    return await _call_llm(system, user_content)


async def detect_intent(user_message: str) -> str:
    """Classify user intent using the LLM. Returns a single intent label."""
    system = get_system_prompt("intent_detection")
    result = await _call_llm(system, user_message, max_tokens=20)
    intent = result.strip().lower().replace(" ", "_")

    valid_intents = {
        "reschedule", "mark_done", "add_task", "defer",
        "status_check", "memory_update", "priority_advice", "quick_query",
    }
    if intent not in valid_intents:
        logger.warning("Unknown intent '%s' from LLM, defaulting to quick_query", intent)
        return "quick_query"

    logger.info("Detected intent: %s", intent)
    return intent


async def generate_daily_plan(target_date=None) -> str:
    """Generate today's (or a specific date's) time-blocked plan."""
    extra = {}
    if target_date:
        extra["date"] = target_date
    return await run_agent("daily_plan", extra=extra)


async def generate_weekly_plan() -> str:
    """Generate a Mon-Sun weekly plan."""
    from utils import get_monday
    from calendar_reader import get_events_for_week, format_events_for_prompt
    try:
        monday = get_monday()
        week_events = get_events_for_week(ICS_URL, monday)
        week_cal = ""
        for day_name, events in week_events.items():
            week_cal += f"\n{day_name}:\n{format_events_for_prompt(events)}\n"
        return await run_agent("weekly_plan", extra={"weekly_calendar": week_cal})
    except Exception as e:
        logger.warning("Failed to get weekly calendar: %s", e)
        return await run_agent("weekly_plan")


async def generate_morning_briefing() -> str:
    """Generate the daily morning briefing."""
    return await run_agent("morning_briefing")


async def generate_evening_recap() -> str:
    """Generate the evening recap (Part 1)."""
    return await run_agent("evening_recap")


async def generate_weekly_review() -> str:
    """Generate the Sunday weekly review."""
    return await run_agent("weekly_review")


async def handle_reschedule(user_message: str) -> str:
    """Handle an ad-hoc rescheduling request."""
    return await run_agent("reschedule", user_message)


async def handle_status_check() -> str:
    """Generate a quick status of today."""
    return await run_agent("status_check")


async def handle_add_task(user_message: str) -> str:
    """Confirm task addition details via LLM."""
    return await run_agent("add_task", user_message)


async def handle_memory_update(user_message: str) -> str:
    """Handle a memory update suggestion from the user."""
    return await run_agent("memory_update", user_message)


async def handle_priority_advice() -> str:
    """What should I focus on right now?"""
    return await run_agent("priority_advice")


async def handle_quick_query(user_message: str) -> str:
    """Handle a general question using full context."""
    return await run_agent("quick_query", user_message)

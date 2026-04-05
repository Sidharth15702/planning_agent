"""Scheduled routines — runs in a daemon thread alongside the bot."""

import os
import time
import logging
import asyncio

import schedule
import httpx
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("planning-agent.scheduler")

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")


def send_sync(chat_id: str, text: str):
    """Send a Telegram message synchronously via httpx.
    Used by the scheduler thread — never touches the bot's async Application."""
    if not chat_id or not TOKEN:
        logger.warning("Cannot send: CHAT_ID or TOKEN not set")
        return

    # Split long messages
    chunks = [text[i : i + 4000] for i in range(0, len(text), 4000)]
    for chunk in chunks:
        try:
            resp = httpx.post(
                f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                json={"chat_id": chat_id, "text": chunk, "parse_mode": "Markdown"},
                timeout=30,
            )
            if resp.status_code != 200:
                # Retry without parse_mode (in case Markdown breaks)
                httpx.post(
                    f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                    json={"chat_id": chat_id, "text": chunk},
                    timeout=30,
                )
        except Exception as e:
            logger.error("Failed to send scheduled message: %s", e)


def run_scheduled_task(task_type: str):
    """Sync wrapper: run async agent then send via httpx."""
    try:
        logger.info("Running scheduled task: %s", task_type)
        from agent import run_agent
        response = asyncio.run(run_agent(task_type))
        send_sync(CHAT_ID, response)
        logger.info("Scheduled task %s completed", task_type)
    except Exception as e:
        logger.error("Scheduled task %s failed: %s", task_type, e)
        send_sync(CHAT_ID, f"⚠️ Scheduled task '{task_type}' failed: {str(e)[:200]}")


def run_weekly_reset():
    """Monday 09:30 — reset the weekly tracker."""
    try:
        logger.info("Running weekly reset")
        from memory import reset_weekly_tracker
        reset_weekly_tracker()

        from agent import run_agent
        response = asyncio.run(run_agent("weekly_reset"))
        send_sync(CHAT_ID, response)
        logger.info("Weekly reset completed")
    except Exception as e:
        logger.error("Weekly reset failed: %s", e)
        send_sync(CHAT_ID, f"⚠️ Weekly reset failed: {str(e)[:200]}")


def run_evening_recap():
    """Daily 22:30 — send evening recap + prompt for tracker input."""
    try:
        logger.info("Running evening recap")
        from agent import generate_evening_recap
        response = asyncio.run(generate_evening_recap())
        send_sync(CHAT_ID, response)
        # Prompt user to start the tracker conversation
        send_sync(
            CHAT_ID,
            "📊 *Tracker time!*\nReply with /recap to log your hours and workout for today.",
        )
        logger.info("Evening recap sent")
    except Exception as e:
        logger.error("Evening recap failed: %s", e)
        send_sync(CHAT_ID, f"⚠️ Evening recap failed: {str(e)[:200]}")


def setup_scheduler():
    """Register all scheduled routines. Times are in IST
    (set TZ=Asia/Kolkata on Railway)."""

    # Daily routines
    schedule.every().day.at("10:00").do(run_scheduled_task, "morning_briefing")
    schedule.every().day.at("22:30").do(run_evening_recap)

    # Sunday routines (order matters: review before plan)
    schedule.every().sunday.at("10:00").do(run_scheduled_task, "weekly_review")
    schedule.every().sunday.at("19:00").do(run_scheduled_task, "weekly_plan")

    # Monday reset (AFTER Sunday review/plan have used last week's data)
    schedule.every().monday.at("09:30").do(run_weekly_reset)

    logger.info(
        "Scheduler configured: morning_briefing@10:00, "
        "evening_recap@22:30, weekly_review@Sun10:00, "
        "weekly_plan@Sun19:00, weekly_reset@Mon09:30"
    )


def run_scheduler_thread():
    """Entry point for the scheduler daemon thread."""
    setup_scheduler()
    logger.info("Scheduler thread running (polling every 30s)")
    while True:
        try:
            schedule.run_pending()
        except Exception as e:
            logger.error("Scheduler error: %s", e)
        time.sleep(30)

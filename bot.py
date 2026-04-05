"""Telegram bot — entry point. Handles commands, free-text, and starts the scheduler."""

import os
import base64
import logging
import threading
import asyncio
from functools import wraps

from dotenv import load_dotenv
from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)
from telegram.error import BadRequest

load_dotenv()

logger = logging.getLogger("planning-agent.bot")

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# ── Conversation states ──────────────────────────────────────
ASKING_HOURS, ASKING_WORKOUT = range(2)
WAITING_MEMORY_CONFIRM = 10

# ── Pending state ────────────────────────────────────────────
_pending_tracker = {}  # chat_id -> {"hours": float}
_pending_memory = {}   # chat_id -> {"field_path": str, "new_value": any}


# ── Auth decorator ───────────────────────────────────────────

def authorized(func):
    """Restrict handler to the authorized chat ID."""
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if CHAT_ID and str(update.effective_chat.id) != CHAT_ID:
            await update.message.reply_text("Unauthorised.")
            return
        return await func(update, context)
    return wrapper


# ── Safe reply helper ────────────────────────────────────────

async def safe_reply(update: Update, text: str):
    """Send reply with MarkdownV2, falling back to plain text on parse errors."""
    from utils import truncate_message
    chunks = truncate_message(text)
    for chunk in chunks:
        try:
            await update.message.reply_text(chunk, parse_mode="Markdown")
        except BadRequest:
            try:
                await update.message.reply_text(chunk)
            except Exception as e:
                logger.error("Failed to send message: %s", e)


async def safe_send(app, chat_id: str, text: str):
    """Send a message via the bot application (for use in async context)."""
    from utils import truncate_message
    chunks = truncate_message(text)
    for chunk in chunks:
        try:
            await app.bot.send_message(chat_id=chat_id, text=chunk, parse_mode="Markdown")
        except BadRequest:
            await app.bot.send_message(chat_id=chat_id, text=chunk)


# ══════════════════════════════════════════════════════════════
# COMMAND HANDLERS
# ══════════════════════════════════════════════════════════════

@authorized
async def start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Welcome message + display chat_id."""
    chat_id = update.effective_chat.id
    await update.message.reply_text(
        f"👋 Hello! I'm your personal planning assistant.\n\n"
        f"Your chat ID is: `{chat_id}`\n\n"
        f"Add this to your .env as TELEGRAM_CHAT_ID.\n"
        f"Type /help for available commands.",
        parse_mode="Markdown",
    )


@authorized
async def help_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """List all commands."""
    await update.message.reply_text(
        "📋 *Available Commands*\n\n"
        "/plan — Today's time-blocked schedule\n"
        "/tomorrow — Tomorrow's plan\n"
        "/week — Mon-Sun weekly plan\n"
        "/status — What's done, what's left\n"
        "/done [task] — Mark a task as done\n"
        "/add [name] [category] [priority] — Add a task\n"
        "/defer [task] — Defer a task\n"
        "/reschedule [desc] — Reshuffle today's plan\n"
        "/memory — View current memory\n"
        "/backup — Export memory.yaml as base64\n"
        "/help — This message\n\n"
        "_You can also send free-text messages and I'll figure out what you need._",
        parse_mode="Markdown",
    )


@authorized
async def plan_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Generate today's time-blocked schedule."""
    await update.message.reply_text("🗓 Generating today's plan...")
    from agent import generate_daily_plan
    response = await generate_daily_plan()
    await safe_reply(update, response)


@authorized
async def tomorrow_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Generate tomorrow's plan."""
    from datetime import timedelta
    from utils import today_ist
    await update.message.reply_text("🗓 Generating tomorrow's plan...")
    from agent import generate_daily_plan
    tomorrow = today_ist() + timedelta(days=1)
    response = await generate_daily_plan(target_date=tomorrow)
    await safe_reply(update, response)


@authorized
async def week_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Generate Mon-Sun weekly plan."""
    await update.message.reply_text("📅 Generating weekly plan...")
    from agent import generate_weekly_plan
    response = await generate_weekly_plan()
    await safe_reply(update, response)


@authorized
async def status_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Quick status check."""
    from agent import handle_status_check
    response = await handle_status_check()
    await safe_reply(update, response)


@authorized
async def done_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Mark a task as done. Usage: /done task name"""
    args = " ".join(context.args) if context.args else ""
    if not args:
        await update.message.reply_text("Usage: /done [task name or part of it]")
        return

    from notion_tasks import find_task_by_name, mark_done

    matches = find_task_by_name(args)
    if not matches:
        await update.message.reply_text(f"❌ No tasks found matching '{args}'")
        return

    if len(matches) == 1:
        task = matches[0]
        success = mark_done(task["id"])
        if success:
            await update.message.reply_text(
                f"✅ Done: *{task['name']}* [{task['category']}]",
                parse_mode="Markdown",
            )
        else:
            await update.message.reply_text(f"❌ Failed to mark task as done.")
        return

    # Ambiguous — show options
    lines = ["Multiple matches found. Which one?\n"]
    for i, t in enumerate(matches[:5], 1):
        lines.append(f"{i}. {t['name']} [{t['category']}] ({t['status']})")
    lines.append(f"\nReply with /done followed by the exact task name.")
    await update.message.reply_text("\n".join(lines))


@authorized
async def add_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Add a new task. Usage: /add task description"""
    args = " ".join(context.args) if context.args else ""
    if not args:
        await update.message.reply_text(
            "Usage: /add [task name]\n"
            "Example: /add Review TravelAI backlog TravelAI P1 60"
        )
        return

    # Let the LLM parse the user's intent and extract task details
    from agent import handle_add_task
    response = await handle_add_task(args)
    await safe_reply(update, response)

    # Try to parse structured task from the input
    # Format: /add [name] [category] [priority] [duration]
    parts = args.rsplit(" ", 3)
    name = args
    category = None
    priority = None
    duration = 30  # default

    valid_categories = {"AB InBev", "TravelAI", "Home", "TSAI", "Admin"}
    valid_priorities = {"P1", "P2", "P3"}

    # Simple heuristic: check last few words for category/priority/duration
    words = args.split()
    remaining = list(words)

    for word in reversed(words):
        if word.isdigit() and 10 <= int(word) <= 480:
            duration = int(word)
            remaining.remove(word)
        elif word.upper() in {"P1", "P2", "P3"}:
            priority_map = {"P1": "P1 — Must do soon", "P2": "P2 — This week", "P3": "P3 — Backlog"}
            priority = priority_map[word.upper()]
            remaining.remove(word)
        elif word in valid_categories:
            category = word
            remaining.remove(word)

    name = " ".join(remaining) if remaining else args

    if category and priority:
        from notion_tasks import add_task
        task = add_task(name=name, category=category, priority=priority,
                        duration=duration)
        if task:
            await update.message.reply_text(
                f"✅ Added to Notion: *{task['name']}* [{task['category']}, {task['priority']}]",
                parse_mode="Markdown",
            )


@authorized
async def defer_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Defer a task. Usage: /defer task name"""
    args = " ".join(context.args) if context.args else ""
    if not args:
        await update.message.reply_text("Usage: /defer [task name]")
        return

    from notion_tasks import find_task_by_name, defer_task

    matches = find_task_by_name(args)
    if not matches:
        await update.message.reply_text(f"❌ No tasks found matching '{args}'")
        return

    if len(matches) == 1:
        task = matches[0]
        success = defer_task(task["id"], reason="Deferred by user via Telegram")
        if success:
            await update.message.reply_text(f"⏭ Deferred: *{task['name']}*", parse_mode="Markdown")
        else:
            await update.message.reply_text("❌ Failed to defer task.")
    else:
        lines = ["Multiple matches. Which one?\n"]
        for i, t in enumerate(matches[:5], 1):
            lines.append(f"{i}. {t['name']} [{t['category']}]")
        lines.append(f"\nReply with /defer followed by the exact task name.")
        await update.message.reply_text("\n".join(lines))


@authorized
async def reschedule_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Reschedule/reshuffle today's plan."""
    args = " ".join(context.args) if context.args else ""
    if not args:
        await update.message.reply_text(
            "Tell me what changed. Example:\n"
            "/reschedule my manager added a call at 11am"
        )
        return

    await update.message.reply_text("🔄 Adjusting today's plan...")
    from agent import handle_reschedule
    response = await handle_reschedule(args)
    await safe_reply(update, response)


@authorized
async def memory_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Display current memory.yaml contents."""
    from memory import get_memory_summary
    summary = get_memory_summary()
    await safe_reply(update, summary)


@authorized
async def backup_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Encode memory.yaml as base64 and send to Telegram."""
    from memory import MEMORY_FILE
    try:
        with open(MEMORY_FILE, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()

        # Split if too long
        if len(b64) <= 3000:
            await update.message.reply_text(
                f"💾 *memory.yaml backup:*\n\n`{b64}`\n\n"
                f"Copy and update MEMORY_YAML_B64 in Railway Variables.",
                parse_mode="Markdown",
            )
        else:
            await update.message.reply_text("💾 memory.yaml backup (split into parts):")
            for i in range(0, len(b64), 3000):
                chunk = b64[i : i + 3000]
                await update.message.reply_text(f"```\n{chunk}\n```", parse_mode="Markdown")
    except FileNotFoundError:
        await update.message.reply_text("❌ memory.yaml not found on disk.")


# ══════════════════════════════════════════════════════════════
# EVENING RECAP CONVERSATION
# ══════════════════════════════════════════════════════════════

@authorized
async def recap_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start the evening recap conversation (can be triggered by /recap or scheduler)."""
    from agent import generate_evening_recap
    response = await generate_evening_recap()
    await safe_reply(update, response)

    await update.message.reply_text(
        "📊 *Tracker time!*\nHow many hours did you work today? (all categories combined)",
        parse_mode="Markdown",
    )
    return ASKING_HOURS


@authorized
async def recap_hours(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive hours worked."""
    text = update.message.text.strip()
    try:
        hours = float(text)
        if hours < 0 or hours > 24:
            raise ValueError
    except ValueError:
        await update.message.reply_text("Please enter a number (e.g. 8.5):")
        return ASKING_HOURS

    chat_id = update.effective_chat.id
    _pending_tracker[chat_id] = {"hours": hours}
    await update.message.reply_text("Did you work out today? (yes/no)")
    return ASKING_WORKOUT


@authorized
async def recap_workout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive workout status and update tracker."""
    text = update.message.text.strip().lower()
    if text not in ("yes", "no", "y", "n"):
        await update.message.reply_text("Please reply yes or no:")
        return ASKING_WORKOUT

    worked_out = text in ("yes", "y")
    chat_id = update.effective_chat.id
    pending = _pending_tracker.pop(chat_id, {})
    hours = pending.get("hours", 0)

    from memory import update_daily_tracker, get_weekly_progress, DAY_MAP
    from utils import today_ist

    day_key = DAY_MAP[today_ist().weekday()]
    totals = update_daily_tracker(day_key, hours, worked_out)
    progress = get_weekly_progress()

    await update.message.reply_text(
        f"✅ Logged: {hours} hrs, workout={'yes' if worked_out else 'no'}\n\n"
        f"📊 {progress}",
    )
    return ConversationHandler.END


async def recap_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancel the recap conversation."""
    chat_id = update.effective_chat.id
    _pending_tracker.pop(chat_id, None)
    await update.message.reply_text("Recap cancelled.")
    return ConversationHandler.END


# ══════════════════════════════════════════════════════════════
# FREE-TEXT HANDLER
# ══════════════════════════════════════════════════════════════

@authorized
async def free_text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle any non-command message via intent detection."""
    message = update.message.text
    if not message:
        return

    from agent import (
        detect_intent, handle_reschedule, handle_status_check,
        handle_add_task, handle_memory_update, handle_priority_advice,
        handle_quick_query,
    )
    from notion_tasks import find_task_by_name, mark_done, defer_task

    intent = await detect_intent(message)
    logger.info("Free-text intent: %s for message: %s", intent, message[:50])

    if intent == "reschedule":
        await update.message.reply_text("🔄 Adjusting plan...")
        response = await handle_reschedule(message)
        await safe_reply(update, response)

    elif intent == "mark_done":
        # Try to extract task name from the message
        response = await handle_quick_query(
            f"Extract the task name from this message for marking done: {message}"
        )
        # Also try to find and mark in Notion
        words = message.lower().replace("done", "").replace("finished", "").replace("completed", "").strip()
        if words:
            matches = find_task_by_name(words)
            if len(matches) == 1:
                mark_done(matches[0]["id"])
                await update.message.reply_text(
                    f"✅ Done: *{matches[0]['name']}*", parse_mode="Markdown"
                )
                return
            elif matches:
                lines = ["Which task did you complete?\n"]
                for i, t in enumerate(matches[:5], 1):
                    lines.append(f"{i}. {t['name']} [{t['category']}]")
                await update.message.reply_text("\n".join(lines))
                return
        await safe_reply(update, response)

    elif intent == "add_task":
        response = await handle_add_task(message)
        await safe_reply(update, response)

    elif intent == "defer":
        words = message.lower().replace("defer", "").replace("postpone", "").replace("push", "").strip()
        if words:
            matches = find_task_by_name(words)
            if len(matches) == 1:
                defer_task(matches[0]["id"], reason="Deferred via free-text")
                await update.message.reply_text(
                    f"⏭ Deferred: *{matches[0]['name']}*", parse_mode="Markdown"
                )
                return
        response = await handle_quick_query(message)
        await safe_reply(update, response)

    elif intent == "status_check":
        response = await handle_status_check()
        await safe_reply(update, response)

    elif intent == "memory_update":
        response = await handle_memory_update(message)
        await safe_reply(update, response)
        # TODO: Store pending memory update for /yes /no confirmation

    elif intent == "priority_advice":
        response = await handle_priority_advice()
        await safe_reply(update, response)

    else:  # quick_query
        response = await handle_quick_query(message)
        await safe_reply(update, response)


# ══════════════════════════════════════════════════════════════
# ERROR HANDLER
# ══════════════════════════════════════════════════════════════

async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send all unhandled errors to the user via Telegram."""
    logger.error("Unhandled error: %s", context.error, exc_info=context.error)
    if update and update.effective_chat:
        try:
            await context.bot.send_message(
                chat_id=update.effective_chat.id,
                text=f"⚠️ Something went wrong: {str(context.error)[:200]}",
            )
        except Exception:
            pass


# ══════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════

def main():
    """Start the bot with scheduler in daemon thread."""
    if not TOKEN:
        print("ERROR: TELEGRAM_BOT_TOKEN not set in .env")
        return

    # Start scheduler in daemon thread
    from scheduler import run_scheduler_thread
    scheduler_thread = threading.Thread(target=run_scheduler_thread, daemon=True)
    scheduler_thread.start()
    logger.info("Scheduler thread started")

    # Build the bot application
    app = ApplicationBuilder().token(TOKEN).build()

    # Evening recap conversation handler (must be before free-text)
    recap_conv = ConversationHandler(
        entry_points=[CommandHandler("recap", recap_start)],
        states={
            ASKING_HOURS: [MessageHandler(filters.TEXT & ~filters.COMMAND, recap_hours)],
            ASKING_WORKOUT: [MessageHandler(filters.TEXT & ~filters.COMMAND, recap_workout)],
        },
        fallbacks=[CommandHandler("cancel", recap_cancel)],
        conversation_timeout=300,
    )
    app.add_handler(recap_conv)

    # Command handlers
    app.add_handler(CommandHandler("start", start_handler))
    app.add_handler(CommandHandler("help", help_handler))
    app.add_handler(CommandHandler("plan", plan_handler))
    app.add_handler(CommandHandler("tomorrow", tomorrow_handler))
    app.add_handler(CommandHandler("week", week_handler))
    app.add_handler(CommandHandler("status", status_handler))
    app.add_handler(CommandHandler("done", done_handler))
    app.add_handler(CommandHandler("add", add_handler))
    app.add_handler(CommandHandler("defer", defer_handler))
    app.add_handler(CommandHandler("reschedule", reschedule_handler))
    app.add_handler(CommandHandler("memory", memory_handler))
    app.add_handler(CommandHandler("backup", backup_handler))

    # Free-text handler (must be last)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, free_text_handler))

    # Error handler
    app.add_error_handler(error_handler)

    logger.info("Bot starting... (CHAT_ID=%s)", CHAT_ID or "not set — /start to get it")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()

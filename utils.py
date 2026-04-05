"""Shared utilities: timezone handling, formatting helpers, date utilities."""

import os
import re
import logging
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()

# ── Timezone constant ────────────────────────────────────────
IST = ZoneInfo("Asia/Kolkata")

# ── Logging ──────────────────────────────────────────────────
logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=getattr(logging, os.getenv("LOG_LEVEL", "INFO")),
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("planning-agent")


# ── Time helpers ─────────────────────────────────────────────

def now_ist() -> datetime:
    """Current datetime in IST. Never use bare datetime.now()."""
    return datetime.now(IST)


def today_ist() -> date:
    """Current date in IST. If before 06:00, returns yesterday
    (since Sidharth's day extends past midnight to ~02:00)."""
    now = now_ist()
    if now.hour < 6:
        return (now - timedelta(days=1)).date()
    return now.date()


def get_monday(d: date = None) -> date:
    """Return the Monday of the week containing date d."""
    d = d or today_ist()
    return d - timedelta(days=d.weekday())


def get_monday_iso(d: date = None) -> str:
    """Return ISO string of the Monday of the week containing d."""
    return get_monday(d).isoformat()


def parse_time(time_str: str) -> tuple[int, int]:
    """Parse 'HH:MM' string to (hour, minute) tuple."""
    parts = time_str.strip().split(":")
    return int(parts[0]), int(parts[1])


# ── Telegram MarkdownV2 escaping ─────────────────────────────

_MDVE_SPECIAL = re.compile(r"([_*\[\]()~`>#+\-=|{}.!\\])")


def escape_markdown_v2(text: str) -> str:
    """Escape special characters for Telegram MarkdownV2."""
    return _MDVE_SPECIAL.sub(r"\\\1", text)


def truncate_message(text: str, max_chars: int = 4000) -> list[str]:
    """Split text into chunks that fit Telegram's 4096-char limit.
    Splits on newlines to avoid breaking mid-sentence."""
    if len(text) <= max_chars:
        return [text]

    chunks = []
    current = ""
    for line in text.split("\n"):
        if len(current) + len(line) + 1 > max_chars:
            if current:
                chunks.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        chunks.append(current)
    return chunks


# ── Task formatting for LLM prompts ─────────────────────────

def format_tasks_for_prompt(tasks_by_category: dict) -> str:
    """Format grouped tasks into a clean string for LLM context.

    Input: {category: [task_dicts]} from get_tasks_for_planning()
    Output: readable text block with category headers and task details.
    """
    if not tasks_by_category:
        return "No pending tasks found."

    lines = []
    for category, tasks in tasks_by_category.items():
        lines.append(f"\n## {category}")
        for t in tasks:
            priority = t.get("priority", "—")
            duration = t.get("duration", "?")
            energy = t.get("energy", "—")
            due = t.get("due_date", "")
            due_str = f" | Due: {due}" if due else ""
            notes = t.get("notes", "")
            notes_str = f"\n    Notes: {notes}" if notes else ""
            lines.append(
                f"  - [{priority}] {t['name']} ({duration}min, {energy} energy{due_str}){notes_str}"
            )
    return "\n".join(lines)

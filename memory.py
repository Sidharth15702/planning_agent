"""Memory module — read/write memory.yaml, weekly tracker, and update flows."""

import os
import base64
import logging
from datetime import date, timedelta

import yaml
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("planning-agent.memory")

MEMORY_FILE = os.path.join(os.path.dirname(__file__), "memory.yaml")

DAY_MAP = {0: "monday", 1: "tuesday", 2: "wednesday", 3: "thursday",
           4: "friday", 5: "saturday", 6: "sunday"}


# ── Core read/write ──────────────────────────────────────────

def load_memory() -> dict:
    """Load memory from local file, falling back to MEMORY_YAML_B64 env var."""
    if os.path.exists(MEMORY_FILE):
        with open(MEMORY_FILE, "r") as f:
            data = yaml.safe_load(f)
            logger.debug("Loaded memory from %s", MEMORY_FILE)
            return data or {}

    env_mem = os.getenv("MEMORY_YAML_B64")
    if env_mem:
        content = base64.b64decode(env_mem).decode("utf-8")
        data = yaml.safe_load(content)
        # Write to disk so subsequent loads are fast
        _write_file(data)
        logger.info("Loaded memory from MEMORY_YAML_B64 env var")
        return data or {}

    raise FileNotFoundError("memory.yaml not found and MEMORY_YAML_B64 not set")


def save_memory(memory: dict) -> None:
    """Atomically write memory dict to memory.yaml."""
    _write_file(memory)
    logger.info("Saved memory.yaml")


def _write_file(memory: dict) -> None:
    """Atomic write: write to tmp file then replace."""
    tmp_path = MEMORY_FILE + ".tmp"
    with open(tmp_path, "w") as f:
        yaml.dump(memory, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
    os.replace(tmp_path, MEMORY_FILE)


# ── Memory update flow ───────────────────────────────────────

def suggest_memory_update(field_path: str, new_value, reason: str) -> str:
    """Format a suggestion for the user.
    field_path uses dot notation (e.g., 'sleep.target_sleep_time').
    Returns a message to send to the user."""
    return (
        f"💡 *Memory update suggestion*\n\n"
        f"Field: `{field_path}`\n"
        f"New value: `{new_value}`\n"
        f"Reason: {reason}\n\n"
        f"Reply /yes to confirm or /no to skip."
    )


def apply_memory_update(field_path: str, new_value) -> bool:
    """Apply a confirmed update to memory.yaml.
    field_path uses dot notation: 'sleep.target_sleep_time'"""
    try:
        mem = load_memory()
        keys = field_path.split(".")
        target = mem
        for key in keys[:-1]:
            if isinstance(target, dict):
                target = target.setdefault(key, {})
            else:
                logger.error("Cannot traverse path %s: hit non-dict at %s", field_path, key)
                return False

        target[keys[-1]] = new_value
        save_memory(mem)
        logger.info("Applied memory update: %s = %s", field_path, new_value)
        return True
    except Exception as e:
        logger.error("Failed to apply memory update %s: %s", field_path, e)
        return False


def append_learning(learning: str) -> None:
    """Append a string to memory.learnings list."""
    mem = load_memory()
    learnings = mem.setdefault("learnings", [])
    learnings.append(learning)
    save_memory(mem)
    logger.info("Appended learning: %s", learning[:80])


def append_decision(decision: str) -> None:
    """Append to memory.recent_decisions. Keep only the last 10."""
    mem = load_memory()
    decisions = mem.setdefault("recent_decisions", [])
    decisions.append(decision)
    mem["recent_decisions"] = decisions[-10:]  # Keep last 10
    save_memory(mem)
    logger.info("Appended decision: %s", decision[:80])


# ── Weekly Tracker ───────────────────────────────────────────

def _get_monday_iso(d: date = None) -> str:
    """Return ISO string of Monday for the week containing d."""
    from utils import get_monday_iso
    return get_monday_iso(d)


def update_daily_tracker(day_key: str, hours: float, worked_out: bool) -> dict:
    """Update tracker for a day. Returns updated totals.

    day_key: one of 'monday', 'tuesday', ..., 'sunday'
    hours: hours worked that day (all categories combined)
    worked_out: whether the user exercised that day
    """
    mem = load_memory()
    tracker = mem.setdefault("weekly_tracker", {})

    # Auto-reset if tracker is from a different week
    current_monday = _get_monday_iso()
    if tracker.get("week_of") != current_monday:
        tracker = _fresh_tracker(current_monday)

    tracker["days"][day_key] = {
        "hours_worked": round(hours, 1),
        "worked_out": worked_out,
    }

    # Recalculate totals
    days = tracker["days"].values()
    tracker["totals"] = {
        "hours_worked": round(sum(d["hours_worked"] for d in days), 1),
        "days_worked_out": sum(1 for d in days if d["worked_out"]),
    }

    mem["weekly_tracker"] = tracker
    save_memory(mem)
    logger.info("Updated tracker for %s: %.1f hrs, workout=%s", day_key, hours, worked_out)
    return tracker["totals"]


def reset_weekly_tracker(mem: dict = None) -> dict:
    """Reset the weekly tracker for a new week."""
    if mem is None:
        mem = load_memory()
    current_monday = _get_monday_iso()
    tracker = _fresh_tracker(current_monday)
    mem["weekly_tracker"] = tracker
    save_memory(mem)
    logger.info("Reset weekly tracker for week of %s", current_monday)
    return tracker


def _fresh_tracker(monday_iso: str) -> dict:
    return {
        "week_of": monday_iso,
        "days": {
            d: {"hours_worked": 0.0, "worked_out": False}
            for d in DAY_MAP.values()
        },
        "totals": {"hours_worked": 0.0, "days_worked_out": 0},
    }


def get_weekly_progress() -> str:
    """Return a formatted progress string for the current week."""
    mem = load_memory()
    totals = mem.get("weekly_tracker", {}).get("totals", {})
    hrs = totals.get("hours_worked", 0.0)
    days = totals.get("days_worked_out", 0)

    target_min = mem.get("weekly_targets", {}).get("work_hours", {}).get("min", 50)
    target_max = mem.get("weekly_targets", {}).get("work_hours", {}).get("max", 55)
    workout_target = mem.get("weekly_targets", {}).get("workout_days", {}).get("target", 5)

    return (
        f"Week so far: {hrs} hrs (target {target_min}-{target_max}) "
        f"| worked out {days}/{workout_target} days"
    )


def get_memory_summary() -> str:
    """Return a readable summary of memory.yaml for the /memory command."""
    mem = load_memory()
    sections = []

    user = mem.get("user", {})
    sections.append(f"👤 User: {user.get('name', 'Unknown')} ({user.get('timezone', '')})")

    tracker = mem.get("weekly_tracker", {})
    if tracker.get("week_of"):
        totals = tracker.get("totals", {})
        sections.append(
            f"📊 This week ({tracker['week_of']}): "
            f"{totals.get('hours_worked', 0)} hrs, "
            f"{totals.get('days_worked_out', 0)} workout days"
        )

    learnings = mem.get("learnings", [])
    if learnings:
        sections.append(f"🧠 Learnings: {len(learnings)} saved")
        for l in learnings[-3:]:
            sections.append(f"  - {l}")

    decisions = mem.get("recent_decisions", [])
    if decisions:
        sections.append(f"📝 Recent decisions: {len(decisions)}")
        for d in decisions[-3:]:
            sections.append(f"  - {d}")

    return "\n".join(sections)

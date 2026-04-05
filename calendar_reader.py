"""Calendar reader — fetches and parses Outlook ICS subscription feed."""

import os
import logging
import time as _time
from datetime import datetime, date, timedelta, time
from zoneinfo import ZoneInfo

import requests
from icalendar import Calendar
import recurring_ical_events
from dotenv import load_dotenv

from utils import IST, now_ist, today_ist, parse_time

load_dotenv()

logger = logging.getLogger("planning-agent.calendar")

OUTLOOK_ICS_URL = os.getenv("OUTLOOK_ICS_URL", "")

# ── ICS Cache ────────────────────────────────────────────────
_ics_cache = {"data": None, "fetched_at": 0.0}
_CACHE_MAX_AGE = 6 * 3600    # 6 hours — fallback on failure
_CACHE_FRESH_AGE = 5 * 60    # 5 minutes — reuse without re-fetching


def _fetch_ics(ics_url: str = None) -> Calendar:
    """Fetch and parse the ICS feed. Uses cache on failure."""
    url = ics_url or OUTLOOK_ICS_URL
    if not url:
        raise RuntimeError("OUTLOOK_ICS_URL not set in environment")

    # Return cached data if still fresh (avoids re-fetching a ~2MB feed)
    if _ics_cache["data"] and (_time.time() - _ics_cache["fetched_at"] < _CACHE_FRESH_AGE):
        logger.debug("Using fresh cached ICS data")
        return _ics_cache["data"]

    try:
        resp = requests.get(url, timeout=30)
        resp.raise_for_status()
        cal = Calendar.from_ical(resp.text)
        _ics_cache["data"] = cal
        _ics_cache["fetched_at"] = _time.time()
        logger.info("ICS feed fetched successfully (%d bytes)", len(resp.text))
        return cal
    except Exception as e:
        logger.warning("ICS fetch failed: %s", e)
        if _ics_cache["data"] and (_time.time() - _ics_cache["fetched_at"] < _CACHE_MAX_AGE):
            logger.info("Using cached ICS data (age: %.0f min)",
                        (_time.time() - _ics_cache["fetched_at"]) / 60)
            return _ics_cache["data"]
        raise RuntimeError(f"ICS fetch failed and no valid cache: {e}")


def _event_to_dict(event, target_tz: ZoneInfo = IST) -> dict:
    """Convert an icalendar event to a simple dict."""
    dtstart = event.get("DTSTART").dt
    dtend = event.get("DTEND")
    dtend = dtend.dt if dtend else None
    summary = str(event.get("SUMMARY", "Untitled"))

    # Handle all-day events (date, not datetime)
    if isinstance(dtstart, date) and not isinstance(dtstart, datetime):
        return {
            "title": summary,
            "start": dtstart.isoformat(),
            "end": (dtend or dtstart).isoformat(),
            "duration_min": 0,
            "is_all_day": True,
        }

    # Ensure timezone-aware datetimes in IST
    if dtstart.tzinfo is None:
        dtstart = dtstart.replace(tzinfo=target_tz)
    else:
        dtstart = dtstart.astimezone(target_tz)

    if dtend:
        if dtend.tzinfo is None:
            dtend = dtend.replace(tzinfo=target_tz)
        else:
            dtend = dtend.astimezone(target_tz)
    else:
        dtend = dtstart + timedelta(hours=1)

    duration_min = int((dtend - dtstart).total_seconds() / 60)

    return {
        "title": summary,
        "start": dtstart.strftime("%H:%M"),
        "end": dtend.strftime("%H:%M"),
        "start_dt": dtstart,
        "end_dt": dtend,
        "duration_min": duration_min,
        "is_all_day": False,
    }


# ── Public API ───────────────────────────────────────────────

def get_events_for_date(ics_url: str = None, target_date: date = None) -> list[dict]:
    """Fetch ICS feed and return events for target_date.
    Times in IST. Sorted by start time.
    Extends window to next day 06:00 to handle midnight-crossing events."""
    target_date = target_date or today_ist()
    cal = _fetch_ics(ics_url)

    # Window: target_date 00:00 to target_date+1 06:00 (captures late-night events)
    window_start = datetime(target_date.year, target_date.month, target_date.day,
                            0, 0, tzinfo=IST)
    window_end = datetime(target_date.year, target_date.month, target_date.day,
                          6, 0, tzinfo=IST) + timedelta(days=1)

    events_in_range = recurring_ical_events.of(cal).between(window_start, window_end)

    results = []
    for event in events_in_range:
        ev = _event_to_dict(event)
        results.append(ev)

    # Sort: all-day events first, then by start time
    results.sort(key=lambda e: (not e["is_all_day"], e["start"]))
    logger.info("Found %d events for %s", len(results), target_date)
    return results


def get_events_for_week(ics_url: str = None, week_start: date = None) -> dict:
    """Return events grouped by day (Mon–Sun) for the given week.
    week_start must be a Monday."""
    from utils import get_monday
    week_start = week_start or get_monday()

    weekly = {}
    for i in range(7):
        day = week_start + timedelta(days=i)
        day_name = day.strftime("%A")
        weekly[day_name] = get_events_for_date(ics_url, day)

    return weekly


def get_free_slots(ics_url: str = None, target_date: date = None,
                   work_start: str = "09:30", work_end: str = "01:30") -> list[dict]:
    """Return free time blocks on target_date.

    Blocks ONLY:
      - ICS calendar events (real external meetings)
      - TSAI class on Saturdays (11:00-14:00)

    Does NOT block workout, meals, or personal habits.
    Those are soft preferences the LLM reasons about.

    Note: work_end crosses midnight (01:30 next day) — handled correctly.
    Returns: [{start, end, duration_min}] sorted by start.
    """
    target_date = target_date or today_ist()
    events = get_events_for_date(ics_url, target_date)

    # Build list of blocked intervals as (start_minutes, end_minutes)
    # Minutes counted from work_start (e.g., 09:30 = 0, 10:00 = 30)
    ws_h, ws_m = parse_time(work_start)
    we_h, we_m = parse_time(work_end)

    # Total day length in minutes (crossing midnight)
    # From 09:30 to 01:30 next day = 16 hours = 960 minutes
    if we_h < ws_h:
        total_minutes = (24 - ws_h) * 60 - ws_m + we_h * 60 + we_m
    else:
        total_minutes = (we_h - ws_h) * 60 + (we_m - ws_m)

    def time_to_offset(h: int, m: int) -> int:
        """Convert hour:minute to offset from work_start."""
        if h < ws_h or (h == ws_h and m < ws_m):
            # After midnight — add 24 hours worth of offset
            return (24 - ws_h) * 60 - ws_m + h * 60 + m
        return (h - ws_h) * 60 + (m - ws_m)

    blocked = []

    # Add ICS events (non-all-day only)
    for ev in events:
        if ev["is_all_day"]:
            continue
        sh, sm = parse_time(ev["start"])
        eh, em = parse_time(ev["end"])
        start_off = time_to_offset(sh, sm)
        end_off = time_to_offset(eh, em)
        # Only include if it falls within our window
        if end_off > 0 and start_off < total_minutes:
            blocked.append((max(0, start_off), min(total_minutes, end_off)))

    # Add TSAI Saturday block
    if target_date.weekday() == 5:  # Saturday
        tsai_start = time_to_offset(11, 0)
        tsai_end = time_to_offset(14, 0)
        blocked.append((tsai_start, tsai_end))

    # Sort and merge overlapping blocks
    blocked.sort()
    merged = []
    for start, end in blocked:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))

    # Calculate free slots
    free = []
    cursor = 0
    for block_start, block_end in merged:
        if cursor < block_start:
            free.append(_offset_to_slot(cursor, block_start, ws_h, ws_m))
        cursor = block_end
    if cursor < total_minutes:
        free.append(_offset_to_slot(cursor, total_minutes, ws_h, ws_m))

    logger.info("Free slots for %s: %d slots, %d blocked intervals",
                target_date, len(free), len(merged))
    return free


def _offset_to_slot(start_off: int, end_off: int, ws_h: int, ws_m: int) -> dict:
    """Convert minute offsets back to time strings."""
    def offset_to_time(off: int) -> str:
        total_min = ws_h * 60 + ws_m + off
        h = (total_min // 60) % 24
        m = total_min % 60
        return f"{h:02d}:{m:02d}"

    return {
        "start": offset_to_time(start_off),
        "end": offset_to_time(end_off),
        "duration_min": end_off - start_off,
    }


def format_events_for_prompt(events: list[dict]) -> str:
    """Convert event list to a clean string for LLM prompt."""
    if not events:
        return "No calendar events today."

    lines = []
    for ev in events:
        if ev["is_all_day"]:
            lines.append(f"[All day] {ev['title']}")
        else:
            lines.append(f"{ev['start']}-{ev['end']}: {ev['title']} ({ev['duration_min']} min)")
    return "\n".join(lines)

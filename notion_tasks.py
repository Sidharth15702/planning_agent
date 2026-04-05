"""Notion API wrapper — all read/write operations for the task database."""

import os
import logging
import time

from notion_client import Client
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("planning-agent.notion")

NOTION_TOKEN = os.getenv("NOTION_TOKEN", "")
NOTION_TASK_DB_ID = os.getenv("NOTION_TASK_DB_ID", "")

_client = None


def _get_client() -> Client:
    global _client
    if _client is None:
        if not NOTION_TOKEN:
            raise RuntimeError("NOTION_TOKEN not set in environment")
        _client = Client(auth=NOTION_TOKEN)
    return _client


# ── Property extraction helpers ──────────────────────────────

def _extract_task(page: dict) -> dict:
    """Flatten a Notion page object into a simple task dict."""
    props = page["properties"]
    return {
        "id": page["id"],
        "name": _get_title(props.get("Name", {})),
        "category": _get_select(props.get("Category", {})),
        "priority": _get_select(props.get("Priority", {})),
        "status": _get_select(props.get("Status", {})),
        "duration": _get_number(props.get("Duration", {})),
        "due_date": _get_date(props.get("Due Date", {})),
        "energy": _get_select(props.get("Energy", {})),
        "notes": _get_rich_text(props.get("Notes", {})),
        "week": _get_date(props.get("Week", {})),
    }


def _get_title(prop: dict) -> str:
    items = prop.get("title", [])
    return items[0]["plain_text"] if items else ""


def _get_select(prop: dict) -> str:
    sel = prop.get("select")
    return sel["name"] if sel else ""


def _get_number(prop: dict) -> int:
    val = prop.get("number")
    return int(val) if val is not None else 0


def _get_date(prop: dict) -> str:
    d = prop.get("date")
    return d["start"] if d else ""


def _get_rich_text(prop: dict) -> str:
    items = prop.get("rich_text", [])
    return " ".join(item["plain_text"] for item in items) if items else ""


# ── Query helpers ────────────────────────────────────────────

def _query_db(filter_obj: dict = None, sorts: list = None) -> list[dict]:
    """Query the Notion database with pagination. Returns all matching pages."""
    client = _get_client()
    results = []
    start_cursor = None

    while True:
        kwargs = {"database_id": NOTION_TASK_DB_ID}
        if filter_obj:
            kwargs["filter"] = filter_obj
        if sorts:
            kwargs["sorts"] = sorts
        if start_cursor:
            kwargs["start_cursor"] = start_cursor

        response = client.databases.query(**kwargs)
        results.extend(response["results"])
        logger.info("Notion query returned %d pages (has_more=%s)",
                     len(response["results"]), response["has_more"])

        if not response["has_more"]:
            break
        start_cursor = response["next_cursor"]

    return results


# ── Public API ───────────────────────────────────────────────

def get_tasks(status: str = None, category: str = None,
              priority: str = None, due_before: str = None) -> list[dict]:
    """Query tasks with optional filters. Returns list of task dicts."""
    conditions = []

    if status:
        conditions.append({
            "property": "Status",
            "select": {"equals": status}
        })
    if category:
        conditions.append({
            "property": "Category",
            "select": {"equals": category}
        })
    if priority:
        conditions.append({
            "property": "Priority",
            "select": {"equals": priority}
        })
    if due_before:
        conditions.append({
            "property": "Due Date",
            "date": {"on_or_before": due_before}
        })

    filter_obj = None
    if len(conditions) == 1:
        filter_obj = conditions[0]
    elif len(conditions) > 1:
        filter_obj = {"and": conditions}

    sorts = [{"property": "Priority", "direction": "ascending"}]
    pages = _query_db(filter_obj, sorts)
    return [_extract_task(p) for p in pages]


def get_tasks_for_planning(days_ahead: int = 7) -> dict:
    """Return tasks grouped by category for planning.
    Excludes Done tasks. Includes Todo + In Progress + Deferred."""
    from datetime import date, timedelta
    from utils import today_ist

    target_date = (today_ist() + timedelta(days=days_ahead)).isoformat()

    # Get all tasks, then filter out Done in Python.
    # This avoids Notion API errors when select options don't exist yet.
    filter_obj = {
        "or": [
            {"property": "Due Date", "date": {"on_or_before": target_date}},
            {"property": "Due Date", "date": {"is_empty": True}},
        ]
    }

    sorts = [
        {"property": "Priority", "direction": "ascending"},
        {"property": "Category", "direction": "ascending"},
    ]

    pages = _query_db(filter_obj, sorts)
    tasks = [_extract_task(p) for p in pages]

    # Filter out Done tasks in Python (avoids Notion select option errors)
    tasks = [t for t in tasks if t["status"] != "Done"]

    # Group by category
    grouped = {}
    for t in tasks:
        cat = t["category"] or "Uncategorized"
        grouped.setdefault(cat, []).append(t)

    logger.info("Tasks for planning: %s", {k: len(v) for k, v in grouped.items()})
    return grouped


def mark_done(task_id: str) -> bool:
    """Set task Status to Done."""
    try:
        _get_client().pages.update(
            page_id=task_id,
            properties={"Status": {"select": {"name": "Done"}}}
        )
        logger.info("Marked task %s as Done", task_id)
        return True
    except Exception as e:
        logger.error("Failed to mark task %s done: %s", task_id, e)
        return False


def mark_in_progress(task_id: str) -> bool:
    """Set task Status to In Progress."""
    try:
        _get_client().pages.update(
            page_id=task_id,
            properties={"Status": {"select": {"name": "In Progress"}}}
        )
        logger.info("Marked task %s as In Progress", task_id)
        return True
    except Exception as e:
        logger.error("Failed to mark task %s in progress: %s", task_id, e)
        return False


def defer_task(task_id: str, reason: str = "") -> bool:
    """Set task Status to Deferred. Append reason to Notes."""
    try:
        client = _get_client()
        props = {"Status": {"select": {"name": "Deferred"}}}

        if reason:
            # Fetch current notes and append reason
            page = client.pages.retrieve(page_id=task_id)
            current_notes = _get_rich_text(page["properties"].get("Notes", {}))
            new_notes = f"{current_notes}\n[Deferred] {reason}".strip()
            props["Notes"] = {
                "rich_text": [{"type": "text", "text": {"content": new_notes}}]
            }

        client.pages.update(page_id=task_id, properties=props)
        logger.info("Deferred task %s: %s", task_id, reason)
        return True
    except Exception as e:
        logger.error("Failed to defer task %s: %s", task_id, e)
        return False


def add_task(name: str, category: str, priority: str,
             duration: int, notes: str = "", due_date: str = None) -> dict:
    """Create a new task in Notion. Returns the created task dict."""
    properties = {
        "Name": {"title": [{"type": "text", "text": {"content": name}}]},
        "Category": {"select": {"name": category}},
        "Priority": {"select": {"name": priority}},
        "Status": {"select": {"name": "Todo"}},
        "Duration": {"number": duration},
    }

    if notes:
        properties["Notes"] = {
            "rich_text": [{"type": "text", "text": {"content": notes}}]
        }
    if due_date:
        properties["Due Date"] = {"date": {"start": due_date}}

    try:
        page = _get_client().pages.create(
            parent={"database_id": NOTION_TASK_DB_ID},
            properties=properties,
        )
        task = _extract_task(page)
        logger.info("Created task: %s [%s, %s]", name, category, priority)
        return task
    except Exception as e:
        logger.error("Failed to create task '%s': %s", name, e)
        return {}


def update_task_week(task_id: str, week_date: str) -> bool:
    """Assign a task to a specific week (ISO date of Monday)."""
    try:
        _get_client().pages.update(
            page_id=task_id,
            properties={"Week": {"date": {"start": week_date}}}
        )
        logger.info("Assigned task %s to week %s", task_id, week_date)
        return True
    except Exception as e:
        logger.error("Failed to update week for task %s: %s", task_id, e)
        return False


def find_task_by_name(name_fragment: str) -> list[dict]:
    """Search tasks by name fragment (case-insensitive).
    Used when user says 'mark done the report task'."""
    filter_obj = {
        "property": "Name",
        "rich_text": {"contains": name_fragment}
    }
    # Name is a title property, use title filter
    filter_obj = {
        "property": "Name",
        "title": {"contains": name_fragment}
    }
    pages = _query_db(filter_obj)
    return [_extract_task(p) for p in pages]

"""Test script for notion_tasks.py — run against real Notion API.

Usage: python test_notion.py
Requires: NOTION_TOKEN and NOTION_TASK_DB_ID in .env
"""

import sys
import json


def main():
    print("=" * 60)
    print("NOTION TASKS — MODULE TEST")
    print("=" * 60)

    # Test 1: Get all tasks
    print("\n--- Test 1: get_tasks() ---")
    try:
        from notion_tasks import get_tasks
        tasks = get_tasks()
        print(f"✅ Found {len(tasks)} total tasks")
        for t in tasks[:5]:
            print(f"   [{t['priority']}] {t['name']} — {t['category']} ({t['status']})")
        if len(tasks) > 5:
            print(f"   ... and {len(tasks) - 5} more")
    except Exception as e:
        print(f"❌ get_tasks() failed: {e}")
        return 1

    # Test 2: Get tasks for planning
    print("\n--- Test 2: get_tasks_for_planning() ---")
    try:
        from notion_tasks import get_tasks_for_planning
        grouped = get_tasks_for_planning()
        total = sum(len(v) for v in grouped.values())
        print(f"✅ Planning tasks: {total} across {len(grouped)} categories")
        for cat, cat_tasks in grouped.items():
            print(f"   {cat}: {len(cat_tasks)} tasks")
    except Exception as e:
        print(f"❌ get_tasks_for_planning() failed: {e}")
        return 1

    # Test 3: Find task by name
    print("\n--- Test 3: find_task_by_name() ---")
    try:
        from notion_tasks import find_task_by_name
        if tasks:
            # Search for part of the first task's name
            search_term = tasks[0]["name"].split()[0] if tasks[0]["name"] else "test"
            results = find_task_by_name(search_term)
            print(f"✅ Search for '{search_term}': found {len(results)} matches")
        else:
            print("⚠️  No tasks to search — skipping")
    except Exception as e:
        print(f"❌ find_task_by_name() failed: {e}")

    # Test 4: Add a task (then clean up)
    print("\n--- Test 4: add_task() + mark_done() ---")
    try:
        from notion_tasks import add_task, mark_done
        new_task = add_task(
            name="[TEST] Planning Agent test task — delete me",
            category="Admin",
            priority="P3 — Backlog",
            duration=15,
            notes="Auto-created by test_notion.py. Safe to delete.",
        )
        if new_task and new_task.get("id"):
            print(f"✅ Created test task: {new_task['id']}")

            # Mark it done
            success = mark_done(new_task["id"])
            if success:
                print(f"✅ Marked test task as Done")
            else:
                print(f"❌ mark_done() returned False")
        else:
            print(f"❌ add_task() returned empty: {new_task}")
    except Exception as e:
        print(f"❌ add_task/mark_done failed: {e}")

    print("\n" + "=" * 60)
    print("NOTION TESTS COMPLETE")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())

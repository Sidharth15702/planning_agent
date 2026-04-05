"""Test script for calendar_reader.py — run against real ICS feed.

Usage: python test_calendar.py
Requires: OUTLOOK_ICS_URL in .env
"""

import sys
from datetime import date, timedelta


def main():
    print("=" * 60)
    print("CALENDAR READER — MODULE TEST")
    print("=" * 60)

    from utils import today_ist, now_ist

    # Test 1: Get today's events
    print(f"\n--- Test 1: get_events_for_date(today={today_ist()}) ---")
    try:
        from calendar_reader import get_events_for_date
        events = get_events_for_date()
        print(f"✅ Found {len(events)} events for today")
        for ev in events:
            if ev["is_all_day"]:
                print(f"   [All day] {ev['title']}")
            else:
                print(f"   {ev['start']}-{ev['end']}: {ev['title']} ({ev['duration_min']} min)")
    except Exception as e:
        print(f"❌ get_events_for_date() failed: {e}")
        return 1

    # Test 2: Format for prompt
    print("\n--- Test 2: format_events_for_prompt() ---")
    try:
        from calendar_reader import format_events_for_prompt
        formatted = format_events_for_prompt(events)
        print(f"✅ Formatted output:\n{formatted}")
    except Exception as e:
        print(f"❌ format_events_for_prompt() failed: {e}")

    # Test 3: Free slots
    print(f"\n--- Test 3: get_free_slots(today={today_ist()}) ---")
    try:
        from calendar_reader import get_free_slots
        slots = get_free_slots()
        print(f"✅ Found {len(slots)} free slots")
        for s in slots:
            print(f"   {s['start']}-{s['end']} ({s['duration_min']} min)")
    except Exception as e:
        print(f"❌ get_free_slots() failed: {e}")
        return 1

    # Test 4: Saturday TSAI block
    print("\n--- Test 4: TSAI block on Saturday ---")
    try:
        from calendar_reader import get_free_slots
        # Find next Saturday
        today = today_ist()
        days_until_sat = (5 - today.weekday()) % 7
        if days_until_sat == 0:
            next_sat = today
        else:
            next_sat = today + timedelta(days=days_until_sat)

        sat_slots = get_free_slots(target_date=next_sat)
        print(f"✅ Free slots for Saturday {next_sat}:")
        for s in sat_slots:
            print(f"   {s['start']}-{s['end']} ({s['duration_min']} min)")

        # Verify 11:00-14:00 is blocked
        for s in sat_slots:
            start_h = int(s["start"].split(":")[0])
            end_h = int(s["end"].split(":")[0])
            if start_h < 14 and end_h > 11:
                # This slot overlaps with TSAI — should not happen
                if start_h >= 11 and end_h <= 14:
                    print(f"❌ TSAI block not applied! Slot {s['start']}-{s['end']} overlaps 11-14")
                    break
        else:
            print("✅ TSAI 11:00-14:00 correctly blocked on Saturday")
    except Exception as e:
        print(f"❌ Saturday TSAI test failed: {e}")

    # Test 5: Verify workout is NOT blocked
    print("\n--- Test 5: Workout NOT hard-blocked ---")
    try:
        slots = get_free_slots()
        # Check if 11:00 area is available (workout is soft, not blocked)
        has_11_slot = any(
            int(s["start"].split(":")[0]) <= 11 and int(s["end"].split(":")[0]) >= 11
            for s in slots
        )
        if today_ist().weekday() != 5:  # Not Saturday
            if has_11_slot:
                print("✅ Workout time (11:00) is NOT hard-blocked (correct — it's a soft preference)")
            else:
                print("⚠️  11:00 slot not free — may be blocked by a calendar event (check manually)")
        else:
            print("⚠️  Today is Saturday — TSAI blocks 11-14 (expected)")
    except Exception as e:
        print(f"❌ Workout block test failed: {e}")

    # Test 6: Week events
    print("\n--- Test 6: get_events_for_week() ---")
    try:
        from calendar_reader import get_events_for_week
        from utils import get_monday
        monday = get_monday()
        weekly = get_events_for_week(week_start=monday)
        print(f"✅ Week of {monday}:")
        for day_name, day_events in weekly.items():
            print(f"   {day_name}: {len(day_events)} events")
    except Exception as e:
        print(f"❌ get_events_for_week() failed: {e}")

    print("\n" + "=" * 60)
    print("CALENDAR TESTS COMPLETE")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())

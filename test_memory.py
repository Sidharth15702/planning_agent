"""Test script for memory.py — tests load/save, tracker, and update flows.

Usage: python test_memory.py
No external APIs needed — tests against local memory.yaml.
"""

import sys
import os
import shutil


def main():
    print("=" * 60)
    print("MEMORY MODULE — MODULE TEST")
    print("=" * 60)

    # Work on a copy to avoid corrupting the real memory.yaml
    orig_file = os.path.join(os.path.dirname(__file__), "memory.yaml")
    backup_file = orig_file + ".backup"

    if os.path.exists(orig_file):
        shutil.copy2(orig_file, backup_file)
        print("📋 Backed up memory.yaml → memory.yaml.backup")

    try:
        _run_tests()
    finally:
        # Restore original
        if os.path.exists(backup_file):
            shutil.copy2(backup_file, orig_file)
            os.remove(backup_file)
            print("\n📋 Restored original memory.yaml")

    print("\n" + "=" * 60)
    print("MEMORY TESTS COMPLETE")
    print("=" * 60)
    return 0


def _run_tests():
    # Test 1: Load memory
    print("\n--- Test 1: load_memory() ---")
    try:
        from memory import load_memory
        mem = load_memory()
        user = mem.get("user", {})
        print(f"✅ Loaded memory: user={user.get('name')}, tz={user.get('timezone')}")
        print(f"   Categories: {len(mem.get('categories', []))}")
        print(f"   Learnings: {len(mem.get('learnings', []))}")
    except Exception as e:
        print(f"❌ load_memory() failed: {e}")
        return

    # Test 2: Save and reload (roundtrip)
    print("\n--- Test 2: save/load roundtrip ---")
    try:
        from memory import save_memory, load_memory
        mem["_test_field"] = "roundtrip_test"
        save_memory(mem)
        reloaded = load_memory()
        assert reloaded.get("_test_field") == "roundtrip_test", "Roundtrip failed!"
        # Clean up test field
        del reloaded["_test_field"]
        save_memory(reloaded)
        print("✅ Save/load roundtrip works correctly")
    except Exception as e:
        print(f"❌ Roundtrip test failed: {e}")

    # Test 3: apply_memory_update with dot notation
    print("\n--- Test 3: apply_memory_update() ---")
    try:
        from memory import apply_memory_update, load_memory
        original_time = load_memory().get("sleep", {}).get("target_sleep_time")
        success = apply_memory_update("sleep.target_sleep_time", "01:30")
        assert success, "apply_memory_update returned False"
        updated = load_memory()
        assert updated["sleep"]["target_sleep_time"] == "01:30"
        print("✅ apply_memory_update('sleep.target_sleep_time', '01:30') works")
        # Restore
        apply_memory_update("sleep.target_sleep_time", original_time)
    except Exception as e:
        print(f"❌ apply_memory_update test failed: {e}")

    # Test 4: Weekly tracker — update
    print("\n--- Test 4: update_daily_tracker() ---")
    try:
        from memory import update_daily_tracker, load_memory
        totals = update_daily_tracker("monday", 8.5, True)
        print(f"✅ Updated Monday: totals = {totals}")
        assert totals["hours_worked"] >= 8.5
        assert totals["days_worked_out"] >= 1

        totals2 = update_daily_tracker("tuesday", 9.0, False)
        print(f"✅ Updated Tuesday: totals = {totals2}")
        assert totals2["hours_worked"] >= 17.5
    except Exception as e:
        print(f"❌ update_daily_tracker test failed: {e}")

    # Test 5: Weekly tracker — reset
    print("\n--- Test 5: reset_weekly_tracker() ---")
    try:
        from memory import reset_weekly_tracker, load_memory
        tracker = reset_weekly_tracker()
        assert tracker["totals"]["hours_worked"] == 0.0
        assert tracker["totals"]["days_worked_out"] == 0
        assert tracker["week_of"] != ""
        print(f"✅ Reset tracker: week_of={tracker['week_of']}, totals zeroed")
    except Exception as e:
        print(f"❌ reset_weekly_tracker test failed: {e}")

    # Test 6: get_weekly_progress
    print("\n--- Test 6: get_weekly_progress() ---")
    try:
        from memory import get_weekly_progress
        progress = get_weekly_progress()
        print(f"✅ Progress: {progress}")
    except Exception as e:
        print(f"❌ get_weekly_progress test failed: {e}")

    # Test 7: append_learning
    print("\n--- Test 7: append_learning() ---")
    try:
        from memory import append_learning, load_memory
        append_learning("Test learning — agent prefers 2hr deep work blocks")
        mem = load_memory()
        assert "Test learning" in mem["learnings"][-1]
        print(f"✅ Appended learning, total: {len(mem['learnings'])}")
    except Exception as e:
        print(f"❌ append_learning test failed: {e}")

    # Test 8: suggest_memory_update format
    print("\n--- Test 8: suggest_memory_update() ---")
    try:
        from memory import suggest_memory_update
        msg = suggest_memory_update("sleep.target_sleep_time", "01:00",
                                    "User mentioned wanting to sleep earlier")
        print(f"✅ Suggestion message:\n{msg}")
    except Exception as e:
        print(f"❌ suggest_memory_update test failed: {e}")


if __name__ == "__main__":
    sys.exit(main())

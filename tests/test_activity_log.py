"""Unit tests for the standalone UHPPOTE ActivityLog ring buffer."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
import tempfile
import unittest

from _loader import load_activity_log, load_modules

_, proto, cards_mod = load_modules()
activity_mod = load_activity_log()


class TestActivityLog(unittest.TestCase):
    def test_hardware_event_classification_and_dedup(self) -> None:
        log = activity_mod.ActivityLog(max_entries=10)

        ev_grant = proto.EventRecord(
            index=10,
            event_type=1,
            granted=True,
            door=1,
            direction=1,
            card_id=1000001,
            timestamp=datetime(2026, 12, 27, 9, 0, 0),
            raw_timestamp="2026-12-27 09:00:00",
            reason_code=1,
        )
        first = log.record_hardware_event(400000001, "Main", "Front Door", ev_grant)
        self.assertIsNotNone(first)
        assert first is not None
        self.assertEqual(first["kind"], "swipe_granted")
        self.assertEqual(first["detail"], "Swipe granted")

        # Duplicate (serial, event_index) is ignored.
        dup = log.record_hardware_event(400000001, "Main", "Front Door", ev_grant)
        self.assertIsNone(dup)
        self.assertEqual(len(log), 1)

        ev_deny = proto.EventRecord(
            index=11,
            event_type=1,
            granted=False,
            door=2,
            direction=1,
            card_id=1000002,
            timestamp=datetime(2026, 12, 27, 9, 1, 0),
            raw_timestamp="2026-12-27 09:01:00",
            reason_code=6,
        )
        log.record_hardware_event(400000001, "Main", "Side Door", ev_deny)

        ev_open = proto.EventRecord(
            index=12,
            event_type=2,
            granted=True,
            door=1,
            direction=0,
            card_id=0,
            timestamp=datetime(2026, 12, 27, 9, 2, 0),
            raw_timestamp="2026-12-27 09:02:00",
            reason_code=44,
        )
        log.record_hardware_event(400000001, "Main", "Front Door", ev_open)

        ev_close = proto.EventRecord(
            index=13,
            event_type=2,
            granted=True,
            door=1,
            direction=0,
            card_id=0,
            timestamp=datetime(2026, 12, 27, 9, 3, 0),
            raw_timestamp="2026-12-27 09:03:00",
            reason_code=24,
        )
        log.record_hardware_event(400000001, "Main", "Front Door", ev_close)

        self.assertEqual([e["kind"] for e in log.query()], [
            "locked",
            "unlocked",
            "swipe_denied",
            "swipe_granted",
        ])
        self.assertEqual(len(log.query(kind="swipes")), 2)
        self.assertEqual(len(log.query(kind="locks")), 2)
        self.assertEqual(len(log.query(kind="denied")), 1)
        self.assertEqual(len(log.query(door=2)), 1)

    def test_door_actions_actor_and_dynamic_enrichment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = cards_mod.CardsStore(Path(tmp) / "uhppote_cards.yaml")
            store.export_cards(
                [proto.CardRecord(1000001, date(2026, 1, 1), date(2029, 12, 31))]
            )
            log = activity_mod.ActivityLog(max_entries=10)
            ev = proto.EventRecord(
                index=1,
                event_type=1,
                granted=True,
                door=1,
                direction=1,
                card_id=1000001,
                timestamp=datetime(2026, 12, 27, 8, 0, 0),
                raw_timestamp="2026-12-27 08:00:00",
                reason_code=1,
            )
            log.record_hardware_event(400000001, "Old Ctrl", "Old Door", ev)
            log.record_door_action(
                controller_serial=400000001,
                controller_name="Old Ctrl",
                door=1,
                door_name="Old Door",
                kind="unlocked",
                reason="remote_open",
                detail="Unlocked (3s pulse)",
                actor="Admin User",
                timestamp="2026-12-27T08:05:00",
            )

            # Rename card after event was recorded; query must reflect new name.
            store.update_card_name(1000001, "Alice Smith")
            items = log.query(
                cards_store=store,
                door_name_resolver=lambda s, d: "Lobby Door" if (s, d) == (400000001, 1) else None,
                controller_name_resolver=lambda s: "Main Board" if s == 400000001 else None,
            )
            self.assertEqual(items[0]["actor"], "Admin User")
            self.assertEqual(items[0]["controller_name"], "Main Board")
            self.assertEqual(items[0]["door_name"], "Lobby Door")
            self.assertEqual(items[1]["cardholder"], "Alice Smith")
            self.assertNotIn("_seq", items[0])
            self.assertNotIn("_sort_ts", items[0])

    def test_ring_buffer_cap_and_serialization_roundtrip(self) -> None:
        log = activity_mod.ActivityLog(max_entries=3)
        for i in range(1, 6):
            ev = proto.EventRecord(
                index=i,
                event_type=1,
                granted=True,
                door=1,
                direction=1,
                card_id=1000000 + i,
                timestamp=datetime(2026, 12, 27, 9, i, 0),
                raw_timestamp=f"2026-12-27 09:0{i}:00",
                reason_code=1,
            )
            log.record_hardware_event(400000001, "Main", "Door 1", ev)

        self.assertEqual(len(log), 3)
        self.assertEqual([e["event_index"] for e in log.query()], [5, 4, 3])

        payload = log.serialize()
        restored = activity_mod.ActivityLog(max_entries=3)
        restored.load(payload)
        self.assertEqual([e["event_index"] for e in restored.query()], [5, 4, 3])

        # Duplicate check still works after reload.
        dup_ev = proto.EventRecord(
            index=5,
            event_type=1,
            granted=True,
            door=1,
            direction=1,
            card_id=1000005,
            timestamp=datetime(2026, 12, 27, 9, 5, 0),
            raw_timestamp="2026-12-27 09:05:00",
            reason_code=1,
        )
        self.assertIsNone(
            restored.record_hardware_event(400000001, "Main", "Door 1", dup_ev)
        )


if __name__ == "__main__":
    unittest.main()

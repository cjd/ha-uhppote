"""Unit tests for the mtime-cached read-only YAML cardholder store."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import tempfile
import time
import unittest

from _loader import load_modules

_, proto, cards_mod = load_modules()


class TestCardsStore(unittest.TestCase):
    def test_export_preserves_existing_names_and_auto_reloads(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "uhppote_cards.yaml"
            store = cards_mod.CardsStore(path)

            c1 = proto.CardRecord(1000001, date(2024, 7, 23), date(2029, 12, 31))
            c2 = proto.CardRecord(1000002, date(2023, 3, 21), date(2029, 12, 31))
            store.export_cards([c1, c2])

            self.assertIsNone(store.get_name(1000001))
            self.assertEqual(store.get_display_name(1000001), "1000001")

            # Simulate user editing file externally (ensure distinct mtime).
            time.sleep(0.02)
            text = path.read_text(encoding="utf-8").replace(
                '1000001: ""', '1000001: "Alice Smith"'
            )
            path.write_text(text, encoding="utf-8")

            self.assertEqual(store.get_name(1000001), "Alice Smith")
            self.assertEqual(store.get_display_name(1000001), "Alice Smith")

            # Re-export with a new card; existing name must survive.
            c3 = proto.CardRecord(9999999, date(2026, 12, 27), date(2029, 12, 31))
            store.export_cards([c2, c3])
            self.assertEqual(store.get_name(1000001), "Alice Smith")
            self.assertEqual(store.get_display_name(9999999), "9999999")
            raw = path.read_text(encoding="utf-8")
            self.assertIn("not currently on controller", raw)

    def test_update_card_name_preserves_other_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "uhppote_cards.yaml"
            store = cards_mod.CardsStore(path)
            store.export_cards(
                [proto.CardRecord(100, date(2025, 1, 1), date(2029, 12, 31))]
            )
            store.update_card_name(100, "Alice")
            store.update_card_name(200, "Bob")
            self.assertEqual(store.get_name(100), "Alice")
            self.assertEqual(store.get_name(200), "Bob")
            self.assertIn("valid 2025-01-01..2029-12-31", path.read_text(encoding="utf-8"))

    def test_flat_mapping_and_dict_value_formats(self) -> None:
        parsed = cards_mod.parse_cards_yaml(
            '111: "Carol"\n222: \'Dan\'\n'
        )
        self.assertEqual(parsed, {111: "Carol", 222: "Dan"})


if __name__ == "__main__":
    unittest.main()

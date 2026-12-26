"""Persistent bounded activity log for UHPPOTE swipes and door actions.

The core ``ActivityLog`` class has zero Home Assistant imports so it can be
unit-tested standalone; ``ActivityLogStore`` wraps it with Home Assistant's
``Store`` and event bus.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

from .cards_store import CardsStore
from .const import BUS_EVENT_ACTIVITY, DOMAIN, MAX_ACTIVITY_ENTRIES
from .protocol import EventRecord

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

STORAGE_VERSION = 1
STORAGE_KEY = f"{DOMAIN}_activity_log"

_UNLOCK_REASON_CODES = frozenset({20, 23, 25, 44, 45})
_LOCK_REASON_CODES = frozenset({24, 31})


def _timestamp_sort_key(ts: str | None) -> float:
    """Parse an ISO-8601 timestamp string into a sortable epoch float."""
    if not ts:
        return 0.0
    try:
        parsed = datetime.fromisoformat(ts)
        return parsed.timestamp()
    except (ValueError, OSError, OverflowError):
        return 0.0


def _classify_hardware_event(event: EventRecord) -> tuple[str, str]:
    """Map an EventRecord into (activity_kind, human_detail)."""
    if event.event_type == 1:
        if event.granted:
            return "swipe_granted", "Swipe granted"
        reason_label = event.reason.removeprefix("denied_").replace("_", " ")
        return "swipe_denied", f"Swipe denied ({reason_label})"

    reason_label = event.reason.replace("_", " ").capitalize()
    if event.reason_code in _UNLOCK_REASON_CODES:
        return "unlocked", reason_label
    if event.reason_code in _LOCK_REASON_CODES:
        return "locked", reason_label
    return "door_event", reason_label


def _strip_internal_fields(entry: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of entry without private sorting keys."""
    return {k: v for k, v in entry.items() if not k.startswith("_")}


class ActivityLog:
    """In-memory bounded ring buffer of UHPPOTE swipe and lock/unlock events."""

    def __init__(self, max_entries: int = MAX_ACTIVITY_ENTRIES) -> None:
        self.max_entries = max(1, int(max_entries))
        self._entries: list[dict[str, Any]] = []
        self._seen_hw: set[tuple[int, int]] = set()
        self._seq: int = 0

    def __len__(self) -> int:
        return len(self._entries)

    def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def _sort_and_trim(self) -> None:
        self._entries.sort(
            key=lambda item: (
                float(item.get("_sort_ts", _timestamp_sort_key(item.get("timestamp")))),
                int(item.get("_seq", 0)),
            ),
            reverse=True,
        )
        if len(self._entries) > self.max_entries:
            self._entries = self._entries[: self.max_entries]
            self._rebuild_seen()

    def _rebuild_seen(self) -> None:
        self._seen_hw = {
            (int(e["controller_serial"]), int(e["event_index"]))
            for e in self._entries
            if e.get("source") == "hardware" and e.get("event_index") is not None
        }

    def record_hardware_event(
        self,
        controller_serial: int,
        controller_name: str,
        door_name: str,
        event: EventRecord,
        fallback_timestamp: str | None = None,
    ) -> dict[str, Any] | None:
        """Record a hardware event, deduplicating on (controller_serial, event.index)."""
        if event.index <= 0:
            return None
        key = (int(controller_serial), int(event.index))
        if key in self._seen_hw:
            return None

        kind, detail = _classify_hardware_event(event)
        ts_str = (
            event.timestamp.isoformat()
            if event.timestamp is not None
            else (fallback_timestamp or datetime.now().isoformat(timespec="seconds"))
        )
        seq = self._next_seq()
        entry: dict[str, Any] = {
            "id": f"hw_{controller_serial}_{event.index}",
            "source": "hardware",
            "kind": kind,
            "timestamp": ts_str,
            "controller_serial": int(controller_serial),
            "controller_name": str(controller_name),
            "door": int(event.door),
            "door_name": str(door_name),
            "card_id": int(event.card_id),
            "granted": bool(event.granted) if event.event_type == 1 else None,
            "direction": event.direction_name if event.direction_name != "unknown" else "",
            "reason_code": int(event.reason_code),
            "reason": str(event.reason),
            "detail": detail,
            "actor": None,
            "event_index": int(event.index),
            "_sort_ts": _timestamp_sort_key(ts_str),
            "_seq": seq,
        }
        self._entries.append(entry)
        self._seen_hw.add(key)
        self._sort_and_trim()
        return _strip_internal_fields(entry)

    def record_door_action(
        self,
        controller_serial: int,
        controller_name: str,
        door: int,
        door_name: str,
        kind: str,
        reason: str,
        detail: str,
        actor: str | None = None,
        timestamp: str | None = None,
    ) -> dict[str, Any]:
        """Record a Home Assistant unlock/lock/mode change action."""
        ts_str = timestamp or datetime.now().isoformat(timespec="seconds")
        sort_ts = _timestamp_sort_key(ts_str)
        seq = self._next_seq()
        entry: dict[str, Any] = {
            "id": f"ha_{controller_serial}_{door}_{int(sort_ts * 1000)}_{seq}",
            "source": "home_assistant",
            "kind": str(kind),
            "timestamp": ts_str,
            "controller_serial": int(controller_serial),
            "controller_name": str(controller_name),
            "door": int(door),
            "door_name": str(door_name),
            "card_id": 0,
            "granted": None,
            "direction": "",
            "reason_code": None,
            "reason": str(reason),
            "detail": str(detail),
            "actor": actor.strip() if isinstance(actor, str) and actor.strip() else None,
            "event_index": None,
            "_sort_ts": sort_ts,
            "_seq": seq,
        }
        self._entries.append(entry)
        self._sort_and_trim()
        return _strip_internal_fields(entry)

    def query(
        self,
        limit: int = 100,
        controller_serial: int | None = None,
        door: int | None = None,
        kind: str | None = None,
        cards_store: CardsStore | None = None,
        door_name_resolver: Callable[[int, int], str | None] | None = None,
        controller_name_resolver: Callable[[int], str | None] | None = None,
    ) -> list[dict[str, Any]]:
        """Query newest-first activity entries with optional filtering and enrichment."""
        limit = max(1, min(self.max_entries, int(limit)))
        kind_norm = (kind or "all").strip().lower()
        results: list[dict[str, Any]] = []

        for raw in self._entries:
            if controller_serial is not None and raw.get("controller_serial") != int(
                controller_serial
            ):
                continue
            if door is not None and raw.get("door") != int(door):
                continue
            entry_kind = raw.get("kind", "")
            if kind_norm == "all":
                pass
            elif kind_norm == "swipes":
                if entry_kind not in ("swipe_granted", "swipe_denied"):
                    continue
            elif kind_norm == "locks":
                if entry_kind not in ("unlocked", "locked", "door_event"):
                    continue
            elif kind_norm == "denied":
                if entry_kind != "swipe_denied":
                    continue
            elif entry_kind != kind_norm:
                continue

            item = _strip_internal_fields(raw)
            serial = int(item.get("controller_serial", 0))
            door_num = int(item.get("door", 0))
            card_id = int(item.get("card_id", 0))

            if controller_name_resolver is not None:
                resolved_ctrl = controller_name_resolver(serial)
                if resolved_ctrl:
                    item["controller_name"] = resolved_ctrl
            if door_name_resolver is not None and 1 <= door_num <= 4:
                resolved_door = door_name_resolver(serial, door_num)
                if resolved_door:
                    item["door_name"] = resolved_door

            item["cardholder"] = (
                cards_store.get_name(card_id)
                if cards_store is not None and card_id > 0
                else None
            )
            results.append(item)
            if len(results) >= limit:
                break

        return results

    def serialize(self) -> dict[str, Any]:
        """Serialize log entries to a JSON-compatible dictionary."""
        return {"entries": [dict(e) for e in self._entries]}

    def load(self, data: dict[str, Any] | None) -> None:
        """Restore log entries from a previously serialized dictionary."""
        self._entries = []
        self._seen_hw = set()
        self._seq = 0
        if not isinstance(data, dict):
            return
        raw_entries = data.get("entries")
        if not isinstance(raw_entries, list):
            return

        max_seq = 0
        for raw in raw_entries:
            if not isinstance(raw, dict) or "controller_serial" not in raw:
                continue
            item = dict(raw)
            item["_sort_ts"] = float(
                item.get("_sort_ts", _timestamp_sort_key(item.get("timestamp")))
            )
            seq = int(item.get("_seq", 0))
            if seq > max_seq:
                max_seq = seq
            item["_seq"] = seq
            self._entries.append(item)

        self._seq = max_seq
        self._sort_and_trim()
        self._rebuild_seen()


class ActivityLogStore:
    """Home Assistant persistent Store + event bus wrapper around ActivityLog."""

    def __init__(self, hass: HomeAssistant, cards_store: CardsStore) -> None:
        from homeassistant.helpers.storage import Store

        self.hass = hass
        self.cards_store = cards_store
        self._log = ActivityLog(max_entries=MAX_ACTIVITY_ENTRIES)
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._loaded = False

    async def async_load(self) -> None:
        """Load persisted activity entries once."""
        if self._loaded:
            return
        data = await self._store.async_load()
        self._log.load(data if isinstance(data, dict) else None)
        self._loaded = True

    def _schedule_save(self) -> None:
        self._store.async_delay_save(self._log.serialize, 5.0)

    def _enrich(self, entry: dict[str, Any]) -> dict[str, Any]:
        out = dict(entry)
        card_id = int(out.get("card_id", 0))
        out["cardholder"] = self.cards_store.get_name(card_id) if card_id > 0 else None
        return out

    def record_hardware_event(
        self,
        controller_serial: int,
        controller_name: str,
        door_name: str,
        event: EventRecord,
        *,
        fire_bus: bool = True,
    ) -> dict[str, Any] | None:
        """Record a hardware event, schedule save, and optionally fire bus event."""
        from homeassistant.util import dt as dt_util

        fallback = dt_util.now().isoformat(timespec="seconds")
        entry = self._log.record_hardware_event(
            controller_serial=controller_serial,
            controller_name=controller_name,
            door_name=door_name,
            event=event,
            fallback_timestamp=fallback,
        )
        if entry is None:
            return None
        self._schedule_save()
        enriched = self._enrich(entry)
        if fire_bus:
            self.hass.bus.async_fire(BUS_EVENT_ACTIVITY, enriched)
        return enriched

    def record_door_action(
        self,
        controller_serial: int,
        controller_name: str,
        door: int,
        door_name: str,
        kind: str,
        reason: str,
        detail: str,
        *,
        actor: str | None = None,
        fire_bus: bool = True,
    ) -> dict[str, Any]:
        """Record a Home Assistant door action, schedule save, and fire bus event."""
        from homeassistant.util import dt as dt_util

        ts_str = dt_util.now().isoformat(timespec="seconds")
        entry = self._log.record_door_action(
            controller_serial=controller_serial,
            controller_name=controller_name,
            door=door,
            door_name=door_name,
            kind=kind,
            reason=reason,
            detail=detail,
            actor=actor,
            timestamp=ts_str,
        )
        self._schedule_save()
        enriched = self._enrich(entry)
        if fire_bus:
            self.hass.bus.async_fire(BUS_EVENT_ACTIVITY, enriched)
        return enriched

    def query(
        self,
        limit: int = 100,
        controller_serial: int | None = None,
        door: int | None = None,
        kind: str | None = None,
        door_name_resolver: Callable[[int, int], str | None] | None = None,
        controller_name_resolver: Callable[[int], str | None] | None = None,
    ) -> list[dict[str, Any]]:
        """Query entries enriched with live cardholder and door names."""
        return self._log.query(
            limit=limit,
            controller_serial=controller_serial,
            door=door,
            kind=kind,
            cards_store=self.cards_store,
            door_name_resolver=door_name_resolver,
            controller_name_resolver=controller_name_resolver,
        )

    async def async_save_now(self) -> None:
        """Immediately flush the activity log to disk."""
        await self._store.async_save(self._log.serialize())

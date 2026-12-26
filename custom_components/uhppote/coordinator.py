"""DataUpdateCoordinator for a single UHPPOTE access controller."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
import logging
import time
from typing import Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .activity_log import ActivityLogStore
from .cards_store import CardsStore
from .const import (
    ALL_DOORS,
    BUS_EVENT_SWIPE,
    CLOCK_SYNC_COOLDOWN_SECONDS,
    CONF_AUTO_CLOCK_SYNC,
    CONF_CLOCK_DRIFT_THRESHOLD,
    CONF_DOOR_NAMES,
    CONF_ENABLED_DOORS,
    CONF_HOST,
    CONF_NAME,
    CONF_POLL_INTERVAL,
    CONF_PORT,
    CONF_SERIAL,
    DEFAULT_CLOCK_DRIFT_THRESHOLD,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_PORT,
    DOMAIN,
    DOOR_CONFIG_REFRESH_SECONDS,
    DOOR_MODE_CONTROLLED,
    DOOR_MODE_NORMALLY_CLOSED,
    DOOR_MODE_NORMALLY_OPEN,
    MAX_EVENT_GAP_JUMP,
    MAX_EVENTS_PER_POLL,
)
from .protocol import (
    ControllerInfo,
    ControllerStatus,
    DoorControlState,
    EventRecord,
    UhppoteClient,
    UhppoteError,
)

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1

SwipeCallback = Callable[[EventRecord, str | None], None]


@dataclass(slots=True)
class ControllerData:
    """Snapshot exposed by UhppoteCoordinator to all entities."""

    info: ControllerInfo
    status: ControllerStatus
    doors: dict[int, DoorControlState]
    card_count: int
    last_events_by_door: dict[int, EventRecord]
    clock_drift_seconds: float | None
    rtc_fault: bool


class UhppoteCoordinator(DataUpdateCoordinator[ControllerData]):
    """Poll one UHPPOTE controller over unicast UDP and emit new swipe events."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        cards_store: CardsStore,
        activity_log: ActivityLogStore | None = None,
    ) -> None:
        self.entry = entry
        self.cards_store = cards_store
        self.activity_log = activity_log
        self.host: str = entry.data[CONF_HOST]
        self.port: int = entry.data.get(CONF_PORT, DEFAULT_PORT)
        self.serial: int = int(entry.data[CONF_SERIAL])
        self.controller_name: str = entry.options.get(
            CONF_NAME, entry.data.get(CONF_NAME, entry.title)
        )

        poll_interval = float(
            entry.options.get(
                CONF_POLL_INTERVAL,
                entry.data.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL),
            )
        )
        self.auto_clock_sync: bool = bool(
            entry.options.get(
                CONF_AUTO_CLOCK_SYNC,
                entry.data.get(CONF_AUTO_CLOCK_SYNC, True),
            )
        )
        self.clock_drift_threshold: int = int(
            entry.options.get(
                CONF_CLOCK_DRIFT_THRESHOLD,
                entry.data.get(
                    CONF_CLOCK_DRIFT_THRESHOLD, DEFAULT_CLOCK_DRIFT_THRESHOLD
                ),
            )
        )

        raw_enabled = entry.options.get(
            CONF_ENABLED_DOORS, entry.data.get(CONF_ENABLED_DOORS, list(ALL_DOORS))
        )
        self.enabled_doors: list[int] = sorted(
            {int(d) for d in raw_enabled if 1 <= int(d) <= 4}
        )
        raw_names = entry.options.get(
            CONF_DOOR_NAMES, entry.data.get(CONF_DOOR_NAMES, {})
        )
        self.door_names: dict[int, str] = {
            int(k): str(v).strip() for k, v in raw_names.items() if str(v).strip()
        }

        self.client = UhppoteClient(
            host=self.host,
            port=self.port,
            serial=self.serial,
            timeout=1.5,
            retries=1,
        )
        self.info: ControllerInfo | None = None
        self._store: Store[dict[str, int]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}_{self.serial}"
        )
        self._store_loaded = False
        self._last_seen_event_index: int | None = None
        self._last_events_by_door: dict[int, EventRecord] = {}
        self._doors: dict[int, DoorControlState] = {}
        self._card_count: int = 0
        self._last_config_refresh: float = 0.0
        self._force_config_refresh = True
        self._last_clock_sync_attempt: float | None = None
        self._prev_relay_state: dict[int, bool] = {}
        self._ha_unlock_pending_relock: set[int] = set()
        self._swipe_listeners: dict[int, list[SwipeCallback]] = {}
        self._unsub_followups: list[CALLBACK_TYPE] = []

        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{self.serial}",
            update_interval=timedelta(seconds=poll_interval),
        )

    def door_name(self, door: int) -> str:
        """Return friendly name for door 1..4."""
        return self.door_names.get(door) or f"Door {door}"

    def register_swipe_listener(
        self, door: int, callback: SwipeCallback
    ) -> Callable[[], None]:
        """Subscribe a door EventEntity callback to new events on that door."""
        listeners = self._swipe_listeners.setdefault(door, [])
        listeners.append(callback)

        def _remove() -> None:
            if callback in listeners:
                listeners.remove(callback)

        return _remove

    async def _ensure_store_loaded(self) -> None:
        if self._store_loaded:
            return
        stored = await self._store.async_load()
        if isinstance(stored, dict) and "last_seen_event_index" in stored:
            self._last_seen_event_index = int(stored["last_seen_event_index"])
        self._store_loaded = True

    async def _persist_last_seen_index(self, index: int) -> None:
        self._last_seen_event_index = index
        await self._store.async_save({"last_seen_event_index": index})

    async def _seed_last_events_by_door(self, latest_index: int) -> None:
        """Read up to the last 100 events once to populate Last Swipe sensors and log."""
        if latest_index <= 0:
            return
        start = max(1, latest_index - 99)
        recent_for_log: list[EventRecord] = []
        for idx in range(latest_index, start - 1, -1):
            try:
                ev = await self.client.get_event(idx)
            except UhppoteError:
                continue
            if 1 <= ev.door <= 4 and ev.door not in self._last_events_by_door:
                self._last_events_by_door[ev.door] = ev
            if len(recent_for_log) < 30:
                recent_for_log.append(ev)
            if len(self._last_events_by_door) >= 4 and len(recent_for_log) >= 30:
                break
        if self.activity_log is not None:
            for ev in reversed(recent_for_log):
                self.activity_log.record_hardware_event(
                    controller_serial=self.serial,
                    controller_name=self.controller_name,
                    door_name=self.door_name(ev.door) if 1 <= ev.door <= 4 else f"Door {ev.door}",
                    event=ev,
                    fire_bus=False,
                )

    async def async_fetch_recent_events(self, count: int = 30) -> int:
        """Backfill up to the latest ``count`` hardware events into the activity log."""
        if self.activity_log is None:
            return 0
        count = max(1, min(100, int(count)))
        status = await self.client.get_status()
        latest_idx = status.last_event.index
        if latest_idx <= 0:
            return 0
        start = max(1, latest_idx - count + 1)
        events: list[EventRecord] = []
        for idx in range(start, latest_idx + 1):
            if idx == latest_idx and status.last_event.index == latest_idx:
                events.append(status.last_event)
                continue
            try:
                events.append(await self.client.get_event(idx))
            except UhppoteError:
                continue
        added = 0
        for ev in events:
            inserted = self.activity_log.record_hardware_event(
                controller_serial=self.serial,
                controller_name=self.controller_name,
                door_name=self.door_name(ev.door) if 1 <= ev.door <= 4 else f"Door {ev.door}",
                event=ev,
                fire_bus=False,
            )
            if inserted is not None:
                added += 1
        return added

    async def _refresh_controller_config(self) -> None:
        doors: dict[int, DoorControlState] = {}
        for door in ALL_DOORS:
            doors[door] = await self.client.get_door_control(door)
        card_count = await self.client.get_cards_count()
        self._doors = doors
        self._card_count = card_count
        self._last_config_refresh = time.monotonic()
        self._force_config_refresh = False

    def _compute_drift(self, status: ControllerStatus) -> float | None:
        if status.controller_time is None:
            return None
        local_now = dt_util.now().replace(tzinfo=None)
        return round((status.controller_time - local_now).total_seconds(), 2)

    async def _maybe_auto_sync_clock(
        self, status: ControllerStatus, drift: float | None
    ) -> tuple[ControllerStatus, float | None]:
        if not self.auto_clock_sync:
            return status, drift
        needs_sync = status.rtc_fault or (
            drift is not None and abs(drift) > self.clock_drift_threshold
        )
        if not needs_sync:
            return status, drift

        now_mono = time.monotonic()
        if (
            self._last_clock_sync_attempt is not None
            and (now_mono - self._last_clock_sync_attempt) < CLOCK_SYNC_COOLDOWN_SECONDS
        ):
            return status, drift

        self._last_clock_sync_attempt = now_mono
        target_dt = dt_util.now().replace(tzinfo=None)
        _LOGGER.info(
            "Auto-syncing clock on %s (%s): rtc_fault=%s drift=%ss -> %s",
            self.controller_name,
            self.host,
            status.rtc_fault,
            drift,
            target_dt.strftime("%Y-%m-%d %H:%M:%S"),
        )
        try:
            await self.client.set_time(target_dt)
            refreshed = await self.client.get_status()
            new_drift = self._compute_drift(refreshed)
            if refreshed.rtc_fault:
                _LOGGER.warning(
                    "Controller %s (%s) still reports RTC fault (system_error=0x%02x, raw_time=%s) after clock sync",
                    self.controller_name,
                    self.host,
                    refreshed.system_error,
                    refreshed.raw_time,
                )
            return refreshed, new_drift
        except UhppoteError as err:
            _LOGGER.warning(
                "Auto clock sync failed for %s (%s): %s",
                self.controller_name,
                self.host,
                err,
            )
            return status, drift

    def _dispatch_new_event(self, event: EventRecord) -> None:
        if 1 <= event.door <= 4:
            self._last_events_by_door[event.door] = event
        cardholder = self.cards_store.get_name(event.card_id) if event.card_id else None

        if self.activity_log is not None:
            self.activity_log.record_hardware_event(
                controller_serial=self.serial,
                controller_name=self.controller_name,
                door_name=self.door_name(event.door) if 1 <= event.door <= 4 else f"Door {event.door}",
                event=event,
                fire_bus=True,
            )

        for cb in list(self._swipe_listeners.get(event.door, ())):
            cb(event, cardholder)

        payload = {
            "controller_serial": self.serial,
            "controller_name": self.controller_name,
            "ip": self.host,
            "door": event.door,
            "door_name": self.door_name(event.door),
            "event_index": event.index,
            "event_type": event.event_type_name,
            "granted": event.granted,
            "direction": event.direction_name,
            "card_id": event.card_id,
            "cardholder": cardholder,
            "reason_code": event.reason_code,
            "reason": event.reason,
            "timestamp": event.timestamp.isoformat()
            if event.timestamp is not None
            else None,
            "raw_timestamp": event.raw_timestamp,
        }
        self.hass.bus.async_fire(BUS_EVENT_SWIPE, payload)

    async def _process_events(self, status: ControllerStatus) -> None:
        latest = status.last_event
        latest_idx = latest.index

        if self._last_seen_event_index is None:
            await self._persist_last_seen_index(latest_idx)
            if 1 <= latest.door <= 4 and latest_idx > 0:
                self._last_events_by_door[latest.door] = latest
            await self._seed_last_events_by_door(latest_idx)
            return

        if latest_idx == self._last_seen_event_index:
            return

        if latest_idx < self._last_seen_event_index:
            _LOGGER.warning(
                "Event index decreased on %s (%s): %d -> %d; resetting cursor",
                self.controller_name,
                self.host,
                self._last_seen_event_index,
                latest_idx,
            )
            await self._persist_last_seen_index(latest_idx)
            if latest_idx > 0 and 1 <= latest.door <= 4:
                self._dispatch_new_event(latest)
            return

        gap = latest_idx - self._last_seen_event_index
        if gap > MAX_EVENT_GAP_JUMP:
            _LOGGER.warning(
                "Large event gap (%d) on %s (%s); skipping to last %d events",
                gap,
                self.controller_name,
                self.host,
                MAX_EVENTS_PER_POLL,
            )
            start_idx = max(1, latest_idx - MAX_EVENTS_PER_POLL + 1)
        else:
            start_idx = self._last_seen_event_index + 1

        end_idx = min(latest_idx, start_idx + MAX_EVENTS_PER_POLL - 1)
        fetched: list[EventRecord] = []
        for idx in range(start_idx, end_idx + 1):
            if idx == latest_idx and latest.index == latest_idx:
                fetched.append(latest)
                continue
            try:
                fetched.append(await self.client.get_event(idx))
            except UhppoteError as err:
                _LOGGER.debug(
                    "Failed fetching event #%d on %s: %s", idx, self.host, err
                )
                break

        if not fetched:
            return

        last_done = fetched[-1].index
        await self._persist_last_seen_index(last_done)
        for ev in fetched:
            self._dispatch_new_event(ev)

    async def _async_update_data(self) -> ControllerData:
        try:
            await self._ensure_store_loaded()
            if self.info is None:
                self.info = await self.client.get_controller()
            status = await self.client.get_status()

            drift = self._compute_drift(status)
            status, drift = await self._maybe_auto_sync_clock(status, drift)

            now_mono = time.monotonic()
            if (
                self._force_config_refresh
                or not self._doors
                or (now_mono - self._last_config_refresh) >= DOOR_CONFIG_REFRESH_SECONDS
            ):
                await self._refresh_controller_config()

            await self._process_events(status)
            for door in ALL_DOORS:
                active = status.relay_active(door)
                if (
                    door in self._ha_unlock_pending_relock
                    and self._prev_relay_state.get(door, False)
                    and not active
                ):
                    self._ha_unlock_pending_relock.discard(door)
                    if self.activity_log is not None:
                        self.activity_log.record_door_action(
                            controller_serial=self.serial,
                            controller_name=self.controller_name,
                            door=door,
                            door_name=self.door_name(door),
                            kind="locked",
                            reason="auto_relocked",
                            detail="Auto-relocked",
                        )
                self._prev_relay_state[door] = active
        except UhppoteError as err:
            raise UpdateFailed(f"Error communicating with {self.host}: {err}") from err

        return ControllerData(
            info=self.info,
            status=status,
            doors=dict(self._doors),
            card_count=self._card_count,
            last_events_by_door=dict(self._last_events_by_door),
            clock_drift_seconds=drift,
            rtc_fault=status.rtc_fault,
        )

    async def async_open_door(self, door: int, *, actor: str | None = None) -> bool:
        """Momentarily unlock door via 0x40 and schedule lock-state refresh."""
        ok = await self.client.open_door(door)
        delay = self._doors[door].delay_seconds if door in self._doors else 3
        if ok:
            self._ha_unlock_pending_relock.add(door)
            self._prev_relay_state[door] = True
            if self.activity_log is not None:
                self.activity_log.record_door_action(
                    controller_serial=self.serial,
                    controller_name=self.controller_name,
                    door=door,
                    door_name=self.door_name(door),
                    kind="unlocked",
                    reason="remote_open",
                    detail=f"Unlocked ({delay}s pulse)",
                    actor=actor,
                )
        await self.async_request_refresh()

        def _followup(_now: object) -> None:
            self.hass.async_create_task(self.async_request_refresh())

        unsub = async_call_later(self.hass, float(delay) + 0.7, _followup)
        self._unsub_followups.append(unsub)
        if len(self._unsub_followups) > 16:
            self._unsub_followups = self._unsub_followups[-16:]
        return ok

    async def async_set_door_mode(
        self, door: int, mode: int, *, actor: str | None = None
    ) -> DoorControlState:
        """Change persistent door control mode (0x80), preserving delay."""
        current = self._doors.get(door)
        if current is None:
            current = await self.client.get_door_control(door)
        updated = await self.client.set_door_control(
            door, mode, current.delay_seconds
        )
        self._doors[door] = updated
        if self.activity_log is not None:
            if mode == DOOR_MODE_NORMALLY_OPEN:
                kind, reason, detail = (
                    "unlocked",
                    "mode_normally_open",
                    "Held open (normally open)",
                )
            elif mode == DOOR_MODE_NORMALLY_CLOSED:
                kind, reason, detail = (
                    "locked",
                    "mode_normally_closed",
                    "Locked (normally closed)",
                )
            else:
                kind, reason, detail = (
                    "locked",
                    "mode_controlled",
                    "Locked (controlled)",
                )
            self.activity_log.record_door_action(
                controller_serial=self.serial,
                controller_name=self.controller_name,
                door=door,
                door_name=self.door_name(door),
                kind=kind,
                reason=reason,
                detail=detail,
                actor=actor,
            )
        self._force_config_refresh = True
        await self.async_request_refresh()
        return updated

    async def async_set_door_delay(
        self, door: int, delay_seconds: int
    ) -> DoorControlState:
        """Change door unlock pulse delay (0x80), preserving current mode."""
        current = self._doors.get(door)
        if current is None:
            current = await self.client.get_door_control(door)
        updated = await self.client.set_door_control(
            door, current.mode, int(delay_seconds)
        )
        self._doors[door] = updated
        self._force_config_refresh = True
        await self.async_request_refresh()
        return updated

    async def async_sync_clock(self) -> tuple[str, bool]:
        """Manually sync controller RTC to Home Assistant local time."""
        target_dt = dt_util.now().replace(tzinfo=None)
        self._last_clock_sync_attempt = time.monotonic()
        _, raw = await self.client.set_time(target_dt)
        await self.async_request_refresh()
        rtc_fault = self.data.rtc_fault if self.data is not None else False
        return raw, rtc_fault

    async def async_refresh_cards(self) -> None:
        """Force reload of card YAML map and refresh controller card count."""
        await self.hass.async_add_executor_job(self.cards_store.reload, True)
        self._force_config_refresh = True
        await self.async_request_refresh()

    async def async_shutdown(self) -> None:
        """Cancel pending delayed refreshes."""
        for unsub in self._unsub_followups:
            unsub()
        self._unsub_followups.clear()

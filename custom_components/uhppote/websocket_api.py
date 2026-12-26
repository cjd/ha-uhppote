"""WebSocket API for the bundled UHPPOTE Lovelace custom card."""

from __future__ import annotations

import asyncio
from datetime import date
import logging
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

from .activity_log import ActivityLogStore
from .cards_store import CardsStore
from .const import (
    ALL_DOORS,
    CONF_DOOR_NAMES,
    CONF_ENABLED_DOORS,
    CONF_HOST,
    CONF_NAME,
    CONF_PORT,
    CONF_SERIAL,
    DEFAULT_CARD_END_DATE,
    DEFAULT_PIN,
    DEFAULT_PORT,
    DOMAIN,
    DOOR_MODE_NORMALLY_OPEN,
    DOOR_MODE_OPTIONS,
    INTEGRATION_VERSION,
    NAME_TO_DOOR_MODE,
)
from .coordinator import UhppoteCoordinator
from .protocol import (
    CardRecord,
    UhppoteClient,
    UhppoteError,
    async_discover_controllers,
)

_LOGGER = logging.getLogger(__name__)


def _get_coordinators(hass: HomeAssistant) -> dict[str, UhppoteCoordinator]:
    return hass.data.get(DOMAIN, {}).get("coordinators", {})


def _get_coord_by_serial(hass: HomeAssistant, serial: int) -> UhppoteCoordinator | None:
    for coord in _get_coordinators(hass).values():
        if coord.serial == int(serial):
            return coord
    return None


def _get_cards_store(hass: HomeAssistant) -> CardsStore:
    return hass.data[DOMAIN]["cards_store"]


def _get_activity_log(hass: HomeAssistant) -> ActivityLogStore:
    return hass.data[DOMAIN]["activity_log"]


def _parse_iso_date(value: str | None, default: date) -> date:
    if not value or not str(value).strip():
        return default
    return date.fromisoformat(str(value).strip())


def _validate_doors_tuple(raw: Any) -> tuple[int, int, int, int]:
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        raise ValueError("doors must contain exactly 4 integer values (Doors 1-4)")
    vals = [int(v) for v in raw]
    for idx, v in enumerate(vals, start=1):
        if not 0 <= v <= 254:
            raise ValueError(f"Invalid door {idx} permission: {v} (expected 0..254)")
    return (vals[0], vals[1], vals[2], vals[3])


def _resolve_resolvers(hass: HomeAssistant):
    def door_name_resolver(serial: int, door: int) -> str | None:
        coord = _get_coord_by_serial(hass, serial)
        return coord.door_name(door) if coord is not None else None

    def controller_name_resolver(serial: int) -> str | None:
        coord = _get_coord_by_serial(hass, serial)
        return coord.controller_name if coord is not None else None

    return door_name_resolver, controller_name_resolver


def _build_overview_payload(
    hass: HomeAssistant, is_admin: bool
) -> dict[str, Any]:
    ent_reg = er.async_get(hass)
    cards_store = _get_cards_store(hass)
    controllers_out: list[dict[str, Any]] = []

    coords = sorted(
        _get_coordinators(hass).values(),
        key=lambda c: (c.controller_name.lower(), c.serial),
    )
    for coord in coords:
        data = coord.data
        info = data.info if data else coord.info
        status = data.status if data else None
        doors_out: list[dict[str, Any]] = []

        for door in ALL_DOORS:
            enabled = door in coord.enabled_doors
            door_state = data.doors.get(door) if data else None
            relay_active = bool(status.relay_active(door)) if status else False
            normally_open = (
                door_state is not None and door_state.mode == DOOR_MODE_NORMALLY_OPEN
            )
            last_ev = data.last_events_by_door.get(door) if data else None
            last_swipe: dict[str, Any] | None = None
            if last_ev is not None:
                cardholder = (
                    cards_store.get_name(last_ev.card_id) if last_ev.card_id else None
                )
                last_swipe = {
                    "event_index": last_ev.index,
                    "card_id": last_ev.card_id,
                    "cardholder": cardholder,
                    "granted": last_ev.granted,
                    "reason": last_ev.reason,
                    "timestamp": last_ev.timestamp.isoformat()
                    if last_ev.timestamp is not None
                    else None,
                    "raw_timestamp": last_ev.raw_timestamp,
                }

            doors_out.append(
                {
                    "door": door,
                    "enabled": enabled,
                    "name": coord.door_name(door),
                    "mode": door_state.mode_name if door_state else "controlled",
                    "delay_seconds": door_state.delay_seconds if door_state else 3,
                    "is_locked": not (relay_active or normally_open),
                    "relay_active": relay_active,
                    "door_sensor": bool(status.door_sensors[door - 1])
                    if status
                    else None,
                    "push_button": bool(status.door_buttons[door - 1])
                    if status
                    else None,
                    "lock_entity_id": ent_reg.async_get_entity_id(
                        "lock", DOMAIN, f"{coord.serial}_door_{door}_lock"
                    ),
                    "mode_entity_id": ent_reg.async_get_entity_id(
                        "select", DOMAIN, f"{coord.serial}_door_{door}_mode"
                    ),
                    "delay_entity_id": ent_reg.async_get_entity_id(
                        "number", DOMAIN, f"{coord.serial}_door_{door}_delay"
                    ),
                    "last_swipe": last_swipe,
                }
            )

        controllers_out.append(
            {
                "entry_id": coord.entry.entry_id,
                "serial": coord.serial,
                "name": coord.controller_name,
                "host": coord.host,
                "port": coord.port,
                "online": bool(coord.last_update_success and data is not None),
                "firmware": f"v{info.firmware_version} ({info.firmware_date})"
                if info
                else None,
                "mac": info.mac if info else None,
                "card_count": data.card_count if data else 0,
                "rtc_fault": bool(data.rtc_fault) if data else False,
                "clock_drift_seconds": data.clock_drift_seconds if data else None,
                "controller_time": (
                    data.status.controller_time.strftime("%Y-%m-%d %H:%M:%S")
                    if data and data.status.controller_time is not None
                    else ("invalid" if data else None)
                ),
                "enabled_doors": list(coord.enabled_doors),
                "doors": doors_out,
            }
        )

    return {
        "version": INTEGRATION_VERSION,
        "is_admin": is_admin,
        "controllers": controllers_out,
    }


@websocket_api.websocket_command({"type": "uhppote/get_overview"})
@websocket_api.async_response
async def ws_get_overview(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return controller and door overview for the Lovelace card."""
    is_admin = bool(connection.user and connection.user.is_admin)
    connection.send_result(msg["id"], _build_overview_payload(hass, is_admin))


@websocket_api.websocket_command(
    {
        "type": "uhppote/get_activity",
        vol.Optional("limit", default=100): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=500)
        ),
        vol.Optional("controller_serial"): vol.Any(None, vol.Coerce(int)),
        vol.Optional("door"): vol.Any(None, vol.All(vol.Coerce(int), vol.Range(min=1, max=4))),
        vol.Optional("kind", default="all"): vol.Any(None, str),
    }
)
@websocket_api.async_response
async def ws_get_activity(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return filtered swipe and lock/unlock activity entries."""
    activity_log = _get_activity_log(hass)
    door_res, ctrl_res = _resolve_resolvers(hass)
    events = activity_log.query(
        limit=msg.get("limit", 100),
        controller_serial=msg.get("controller_serial"),
        door=msg.get("door"),
        kind=msg.get("kind") or "all",
        door_name_resolver=door_res,
        controller_name_resolver=ctrl_res,
    )
    connection.send_result(msg["id"], {"events": events})


@websocket_api.websocket_command(
    {
        "type": "uhppote/open_door",
        vol.Required("controller_serial"): vol.Coerce(int),
        vol.Required("door"): vol.All(vol.Coerce(int), vol.Range(min=1, max=4)),
    }
)
@websocket_api.async_response
async def ws_open_door(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Momentarily unlock a door channel."""
    coord = _get_coord_by_serial(hass, msg["controller_serial"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Controller not found")
        return
    actor = connection.user.name if connection.user else None
    try:
        ok = await coord.async_open_door(msg["door"], actor=actor)
    except (UhppoteError, ValueError) as err:
        connection.send_error(msg["id"], "command_failed", str(err))
        return
    if not ok:
        connection.send_error(
            msg["id"], "command_failed", "Controller rejected unlock command"
        )
        return
    connection.send_result(msg["id"], {"ok": True})


@websocket_api.websocket_command(
    {
        "type": "uhppote/set_door_mode",
        vol.Required("controller_serial"): vol.Coerce(int),
        vol.Required("door"): vol.All(vol.Coerce(int), vol.Range(min=1, max=4)),
        vol.Required("mode"): vol.In(DOOR_MODE_OPTIONS),
    }
)
@websocket_api.async_response
async def ws_set_door_mode(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Change persistent door control mode (controlled / normally_open / normally_closed)."""
    coord = _get_coord_by_serial(hass, msg["controller_serial"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Controller not found")
        return
    actor = connection.user.name if connection.user else None
    try:
        updated = await coord.async_set_door_mode(
            msg["door"], NAME_TO_DOOR_MODE[msg["mode"]], actor=actor
        )
    except (UhppoteError, ValueError) as err:
        connection.send_error(msg["id"], "command_failed", str(err))
        return
    connection.send_result(
        msg["id"],
        {"door": updated.door, "mode": updated.mode_name, "delay_seconds": updated.delay_seconds},
    )


@websocket_api.websocket_command(
    {
        "type": "uhppote/refresh_history",
        vol.Optional("controller_serial"): vol.Any(None, vol.Coerce(int)),
        vol.Optional("count", default=30): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=100)
        ),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_refresh_history(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Backfill recent events from controller ring buffers into the activity log."""
    serial = msg.get("controller_serial")
    if serial is not None:
        coord = _get_coord_by_serial(hass, serial)
        targets = [coord] if coord is not None else []
    else:
        targets = list(_get_coordinators(hass).values())

    count = int(msg.get("count", 30))
    results = await asyncio.gather(
        *(c.async_fetch_recent_events(count) for c in targets),
        return_exceptions=True,
    )
    total_added = 0
    for res in results:
        if isinstance(res, int):
            total_added += res
        elif isinstance(res, Exception):
            _LOGGER.warning("Failed refreshing controller history: %s", res)

    activity_log = _get_activity_log(hass)
    if total_added > 0:
        await activity_log.async_save_now()
    door_res, ctrl_res = _resolve_resolvers(hass)
    events = activity_log.query(
        limit=100,
        controller_serial=serial,
        door_name_resolver=door_res,
        controller_name_resolver=ctrl_res,
    )
    connection.send_result(msg["id"], {"added": total_added, "events": events})


@websocket_api.websocket_command(
    {
        "type": "uhppote/set_door_delay",
        vol.Required("controller_serial"): vol.Coerce(int),
        vol.Required("door"): vol.All(vol.Coerce(int), vol.Range(min=1, max=4)),
        vol.Required("delay_seconds"): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=60)
        ),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_set_door_delay(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Update unlock relay pulse delay for a door channel."""
    coord = _get_coord_by_serial(hass, msg["controller_serial"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Controller not found")
        return
    try:
        updated = await coord.async_set_door_delay(msg["door"], msg["delay_seconds"])
    except (UhppoteError, ValueError) as err:
        connection.send_error(msg["id"], "command_failed", str(err))
        return
    connection.send_result(
        msg["id"],
        {"door": updated.door, "mode": updated.mode_name, "delay_seconds": updated.delay_seconds},
    )


@websocket_api.websocket_command(
    {
        "type": "uhppote/sync_clock",
        vol.Optional("controller_serial"): vol.Any(None, vol.Coerce(int)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_sync_clock(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Synchronize RTC clock on one or all controllers."""
    serial = msg.get("controller_serial")
    if serial is not None:
        coord = _get_coord_by_serial(hass, serial)
        if coord is None:
            connection.send_error(msg["id"], "not_found", "Controller not found")
            return
        targets = [coord]
    else:
        targets = list(_get_coordinators(hass).values())

    synced: list[dict[str, Any]] = []
    for coord in targets:
        try:
            raw_time, rtc_fault = await coord.async_sync_clock()
            synced.append(
                {"serial": coord.serial, "time": raw_time, "rtc_fault": rtc_fault}
            )
        except UhppoteError as err:
            connection.send_error(
                msg["id"],
                "command_failed",
                f"Clock sync failed on {coord.controller_name}: {err}",
            )
            return
    connection.send_result(msg["id"], {"synced": synced})


@websocket_api.websocket_command({"type": "uhppote/get_cards"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_get_cards(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Read all cards across all controllers merged with uhppote_cards.yaml and persons."""
    store = _get_cards_store(hass)
    await hass.async_add_executor_job(store.reload, True)
    names_map = await hass.async_add_executor_job(store.get_all_names)

    coords = sorted(
        _get_coordinators(hass).values(),
        key=lambda c: (c.controller_name.lower(), c.serial),
    )

    results = await asyncio.gather(
        *(c.client.list_cards() for c in coords),
        return_exceptions=True,
    )

    controllers_meta: list[dict[str, Any]] = []
    online_serials: list[str] = []
    cards_by_id: dict[int, dict[str, Any]] = {}

    for coord, res in zip(coords, results):
        s_key = str(coord.serial)
        if isinstance(res, BaseException):
            controllers_meta.append(
                {
                    "serial": coord.serial,
                    "name": coord.controller_name,
                    "online": False,
                    "error": str(res),
                    "card_count": 0,
                    "enabled_doors": list(coord.enabled_doors),
                    "door_names": {str(d): coord.door_name(d) for d in ALL_DOORS},
                }
            )
            continue

        online_serials.append(s_key)
        controllers_meta.append(
            {
                "serial": coord.serial,
                "name": coord.controller_name,
                "online": True,
                "error": None,
                "card_count": len(res),
                "enabled_doors": list(coord.enabled_doors),
                "door_names": {str(d): coord.door_name(d) for d in ALL_DOORS},
            }
        )
        for card in res:
            entry = cards_by_id.setdefault(
                card.card_id,
                {
                    "card_id": card.card_id,
                    "name": names_map.get(card.card_id, ""),
                    "on_controllers": {},
                },
            )
            entry["on_controllers"][s_key] = {
                "start_date": card.raw_start_date,
                "end_date": card.raw_end_date,
                "doors": list(card.doors),
                "pin": card.pin,
            }

    for card_id, name in names_map.items():
        if name and card_id not in cards_by_id:
            cards_by_id[card_id] = {
                "card_id": card_id,
                "name": name,
                "on_controllers": {},
            }

    cards_out: list[dict[str, Any]] = []
    for card_id in sorted(cards_by_id):
        entry = cards_by_id[card_id]
        on_ctrls: dict[str, dict[str, Any]] = entry["on_controllers"]
        if not on_ctrls:
            cards_out.append(
                {
                    "card_id": card_id,
                    "name": entry["name"],
                    "on_controllers": {},
                    "in_sync": False,
                    "named_only": True,
                    "start_date": None,
                    "end_date": None,
                    "pin": DEFAULT_PIN,
                }
            )
            continue

        first = next(iter(on_ctrls.values()))
        signatures = {
            (
                v["start_date"],
                v["end_date"],
                tuple(v["doors"]),
                v["pin"],
            )
            for v in on_ctrls.values()
        }
        all_online_present = all(s in on_ctrls for s in online_serials)
        in_sync = all_online_present and len(signatures) == 1
        cards_out.append(
            {
                "card_id": card_id,
                "name": entry["name"],
                "on_controllers": on_ctrls,
                "in_sync": in_sync,
                "named_only": False,
                "start_date": first["start_date"],
                "end_date": first["end_date"],
                "pin": first["pin"],
            }
        )

    persons = sorted(
        {
            str(state.attributes.get("friendly_name") or state.name).strip()
            for state in hass.states.async_all("person")
            if str(state.attributes.get("friendly_name") or state.name).strip()
        }
    )

    connection.send_result(
        msg["id"],
        {
            "persons": persons,
            "controllers": controllers_meta,
            "cards": cards_out,
        },
    )


@websocket_api.websocket_command(
    {
        "type": "uhppote/set_card_name",
        vol.Required("card_id"): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=0xFFFFFFFE)
        ),
        vol.Required("name"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_set_card_name(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Link or clear a person name for a card ID in uhppote_cards.yaml."""
    card_id = int(msg["card_id"])
    name = msg["name"].strip()
    store = _get_cards_store(hass)
    if name:
        await hass.async_add_executor_job(store.update_card_name, card_id, name)
    else:
        await hass.async_add_executor_job(store.remove_card_name, card_id)
    connection.send_result(msg["id"], {"card_id": card_id, "name": name})


@websocket_api.websocket_command(
    {
        "type": "uhppote/put_card",
        vol.Required("card_id"): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=0xFFFFFFFE)
        ),
        vol.Optional("name"): vol.Any(None, str),
        vol.Optional("start_date"): vol.Any(None, str),
        vol.Optional("end_date"): vol.Any(None, str),
        vol.Optional("pin", default=DEFAULT_PIN): vol.All(
            vol.Coerce(int), vol.Range(min=0, max=999999)
        ),
        vol.Optional("doors"): vol.Any(None, list),
        vol.Optional("controller_doors"): vol.Any(None, dict),
        vol.Optional("controllers"): vol.Any(None, list),
        vol.Optional("remove_from_controllers"): vol.Any(None, list),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_put_card(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Add or update a card across selected controllers and update its name map."""
    card_id = int(msg["card_id"])
    try:
        start_d = _parse_iso_date(msg.get("start_date"), dt_util.now().date())
        end_d = _parse_iso_date(
            msg.get("end_date"), date.fromisoformat(DEFAULT_CARD_END_DATE)
        )
        pin = int(msg.get("pin", DEFAULT_PIN))
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_input", str(err))
        return

    controller_doors = msg.get("controller_doors")
    remove_serials = {int(s) for s in (msg.get("remove_from_controllers") or [])}
    written: list[int] = []
    removed: list[int] = []

    try:
        if isinstance(controller_doors, dict):
            for raw_serial, raw_doors in controller_doors.items():
                serial = int(raw_serial)
                if serial in remove_serials:
                    continue
                coord = _get_coord_by_serial(hass, serial)
                if coord is None:
                    continue
                doors = _validate_doors_tuple(raw_doors)
                card = CardRecord(card_id, start_d, end_d, doors, pin)
                ok = await coord.client.put_card(card)
                if not ok:
                    raise UhppoteError(
                        f"Controller {coord.controller_name} rejected card {card_id}"
                    )
                await coord.async_refresh_cards()
                written.append(serial)
        else:
            raw_doors = msg.get("doors")
            doors = _validate_doors_tuple(raw_doors) if raw_doors is not None else (1, 1, 1, 1)
            card = CardRecord(card_id, start_d, end_d, doors, pin)
            raw_ctrls = msg.get("controllers")
            if raw_ctrls:
                targets = [
                    c
                    for s in raw_ctrls
                    if (c := _get_coord_by_serial(hass, int(s))) is not None
                ]
            else:
                targets = list(_get_coordinators(hass).values())
            for coord in targets:
                if coord.serial in remove_serials:
                    continue
                ok = await coord.client.put_card(card)
                if not ok:
                    raise UhppoteError(
                        f"Controller {coord.controller_name} rejected card {card_id}"
                    )
                await coord.async_refresh_cards()
                written.append(coord.serial)

        for serial in remove_serials:
            coord = _get_coord_by_serial(hass, serial)
            if coord is None:
                continue
            ok = await coord.client.delete_card(card_id)
            if not ok:
                raise UhppoteError(
                    f"Controller {coord.controller_name} rejected delete for card {card_id}"
                )
            await coord.async_refresh_cards()
            removed.append(serial)
    except (UhppoteError, ValueError) as err:
        connection.send_error(msg["id"], "command_failed", str(err))
        return

    if "name" in msg and msg["name"] is not None:
        store = _get_cards_store(hass)
        name_clean = str(msg["name"]).strip()
        if name_clean:
            await hass.async_add_executor_job(store.update_card_name, card_id, name_clean)
        else:
            await hass.async_add_executor_job(store.remove_card_name, card_id)

    connection.send_result(
        msg["id"], {"card_id": card_id, "written": written, "removed": removed}
    )


@websocket_api.websocket_command(
    {
        "type": "uhppote/delete_card",
        vol.Required("card_id"): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=0xFFFFFFFE)
        ),
        vol.Optional("controllers"): vol.Any(None, list),
        vol.Optional("remove_name", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_delete_card(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Delete a card from one or all controllers and optionally clear its name."""
    card_id = int(msg["card_id"])
    raw_ctrls = msg.get("controllers")
    if raw_ctrls is not None and len(raw_ctrls) > 0:
        targets = [
            c
            for s in raw_ctrls
            if (c := _get_coord_by_serial(hass, int(s))) is not None
        ]
    else:
        targets = list(_get_coordinators(hass).values())

    removed: list[int] = []
    try:
        for coord in targets:
            ok = await coord.client.delete_card(card_id)
            if not ok:
                raise UhppoteError(
                    f"Controller {coord.controller_name} rejected delete for card {card_id}"
                )
            await coord.async_refresh_cards()
            removed.append(coord.serial)
    except UhppoteError as err:
        connection.send_error(msg["id"], "command_failed", str(err))
        return

    if msg.get("remove_name", False):
        store = _get_cards_store(hass)
        await hass.async_add_executor_job(store.remove_card_name, card_id)

    connection.send_result(msg["id"], {"card_id": card_id, "removed": removed})


@websocket_api.websocket_command(
    {
        "type": "uhppote/sync_cards",
        vol.Required("source_serial"): vol.Coerce(int),
        vol.Optional("delete_missing", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_sync_cards(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Copy all cards from one source controller to all other controllers."""
    source = _get_coord_by_serial(hass, msg["source_serial"])
    if source is None:
        connection.send_error(msg["id"], "not_found", "Source controller not found")
        return
    targets = [
        c for c in _get_coordinators(hass).values() if c.serial != source.serial
    ]
    if not targets:
        connection.send_error(
            msg["id"], "command_failed", "No other controllers to sync to"
        )
        return

    delete_missing = bool(msg.get("delete_missing", False))
    try:
        source_cards = await source.client.list_cards()
        source_ids = {c.card_id for c in source_cards}
        synced_targets: list[int] = []
        for target in targets:
            for card in source_cards:
                ok = await target.client.put_card(card)
                if not ok:
                    raise UhppoteError(
                        f"Target {target.controller_name} rejected card {card.card_id}"
                    )
            if delete_missing:
                existing = await target.client.list_cards()
                for old_card in existing:
                    if old_card.card_id not in source_ids:
                        await target.client.delete_card(old_card.card_id)
            await target.async_refresh_cards()
            synced_targets.append(target.serial)
    except UhppoteError as err:
        connection.send_error(msg["id"], "command_failed", str(err))
        return

    connection.send_result(
        msg["id"],
        {
            "source_serial": source.serial,
            "card_count": len(source_cards),
            "targets": synced_targets,
        },
    )


@websocket_api.websocket_command(
    {
        "type": "uhppote/update_controller_doors",
        vol.Required("controller_serial"): vol.Coerce(int),
        vol.Optional("name"): vol.Any(None, str),
        vol.Optional("enabled_doors"): vol.Any(None, list),
        vol.Optional("door_names"): vol.Any(None, dict),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_update_controller_doors(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Update controller name, enabled door channels, and door names."""
    coord = _get_coord_by_serial(hass, msg["controller_serial"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Controller not found")
        return

    entry = coord.entry
    new_options = dict(entry.options)

    new_title = entry.title
    if msg.get("name") is not None and str(msg["name"]).strip():
        new_title = str(msg["name"]).strip()
        new_options[CONF_NAME] = new_title

    if msg.get("enabled_doors") is not None:
        enabled = sorted(
            {int(d) for d in msg["enabled_doors"] if 1 <= int(d) <= 4}
        )
        new_options[CONF_ENABLED_DOORS] = enabled
    else:
        enabled = list(coord.enabled_doors)

    if msg.get("door_names") is not None:
        existing_names = {
            str(d): coord.door_name(d) for d in ALL_DOORS
        }
        for raw_d, raw_name in msg["door_names"].items():
            d_num = int(raw_d)
            if 1 <= d_num <= 4:
                cleaned = str(raw_name).strip()
                existing_names[str(d_num)] = cleaned or f"Door {d_num}"
        new_options[CONF_DOOR_NAMES] = existing_names

    dev_reg = dr.async_get(hass)
    for door in ALL_DOORS:
        if door not in enabled:
            door_dev = dev_reg.async_get_device(
                identifiers={(DOMAIN, f"{coord.serial}_door_{door}")}
            )
            if door_dev is not None:
                dev_reg.async_remove_device(door_dev.id)

    hass.config_entries.async_update_entry(
        entry, title=new_title, options=new_options
    )
    await hass.config_entries.async_reload(entry.entry_id)
    connection.send_result(
        msg["id"],
        {"serial": coord.serial, "name": new_title, "enabled_doors": enabled},
    )


@websocket_api.websocket_command(
    {
        "type": "uhppote/discover_controllers",
        vol.Optional("timeout", default=1.5): vol.All(
            vol.Coerce(float), vol.Range(min=0.5, max=5.0)
        ),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_discover_controllers(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Broadcast UDP 0x94 to find UHPPOTE controllers on the LAN."""
    try:
        found = await async_discover_controllers(
            port=DEFAULT_PORT,
            timeout=float(msg.get("timeout", 1.5)),
            verify_unicast=True,
        )
    except OSError as err:
        connection.send_error(msg["id"], "discovery_failed", str(err))
        return

    configured_serials = {c.serial for c in _get_coordinators(hass).values()}
    controllers: list[dict[str, Any]] = []
    for info in found:
        already = info.serial in configured_serials
        detected_doors: list[int] = list(ALL_DOORS)
        if not already:
            client = UhppoteClient(
                host=info.ip,
                port=DEFAULT_PORT,
                serial=info.serial,
                timeout=1.2,
                retries=1,
            )
            detected = await client.detect_active_doors(sample_last=200)
            if detected:
                detected_doors = detected
        controllers.append(
            {
                "serial": info.serial,
                "ip": info.ip,
                "mac": info.mac,
                "firmware": f"v{info.firmware_version} ({info.firmware_date})",
                "already_configured": already,
                "detected_doors": detected_doors,
            }
        )
    connection.send_result(msg["id"], {"controllers": controllers})


@websocket_api.websocket_command(
    {
        "type": "uhppote/add_controller",
        vol.Required("host"): str,
        vol.Optional("port", default=DEFAULT_PORT): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=65535)
        ),
        vol.Optional("name", default=""): str,
        vol.Optional("enabled_doors"): vol.Any(None, list),
        vol.Optional("door_names"): vol.Any(None, dict),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_add_controller(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Verify reachability and add a new UHPPOTE controller config entry."""
    host = msg["host"].strip()
    port = int(msg.get("port", DEFAULT_PORT))
    client = UhppoteClient(host=host, port=port, timeout=1.5, retries=1)
    try:
        info = await client.get_controller()
    except UhppoteError as err:
        connection.send_error(
            msg["id"], "cannot_connect", f"Cannot reach {host}:{port}: {err}"
        )
        return

    if _get_coord_by_serial(hass, info.serial) is not None:
        connection.send_error(
            msg["id"],
            "already_configured",
            f"Controller {info.serial} is already configured",
        )
        return

    raw_enabled = msg.get("enabled_doors")
    if raw_enabled is not None:
        enabled = sorted({int(d) for d in raw_enabled if 1 <= int(d) <= 4})
    else:
        detected = await client.detect_active_doors(sample_last=200)
        enabled = detected or list(ALL_DOORS)

    name = msg.get("name", "").strip() or f"UHPPOTE {info.serial}"
    door_names = msg.get("door_names") or {}

    flow_result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "card_add"},
        data={
            CONF_HOST: host,
            CONF_PORT: port,
            CONF_SERIAL: info.serial,
            CONF_NAME: name,
            CONF_ENABLED_DOORS: enabled,
            CONF_DOOR_NAMES: door_names,
        },
    )
    if flow_result.get("type") != "create_entry":
        connection.send_error(
            msg["id"],
            "add_failed",
            f"Could not add controller: {flow_result.get('reason', flow_result.get('type'))}",
        )
        return

    connection.send_result(
        msg["id"],
        {
            "serial": info.serial,
            "name": name,
            "host": host,
            "enabled_doors": enabled,
        },
    )


@websocket_api.websocket_command(
    {
        "type": "uhppote/remove_controller",
        vol.Required("controller_serial"): vol.Coerce(int),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_remove_controller(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Remove a configured UHPPOTE controller from Home Assistant."""
    coord = _get_coord_by_serial(hass, msg["controller_serial"])
    if coord is None:
        connection.send_error(msg["id"], "not_found", "Controller not found")
        return
    await hass.config_entries.async_remove(coord.entry.entry_id)
    connection.send_result(msg["id"], {"removed": msg["controller_serial"]})


def async_register_websocket_api(hass: HomeAssistant) -> None:
    """Register all UHPPOTE WebSocket commands once per Home Assistant instance."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    if domain_data.get("ws_registered"):
        return

    for handler in (
        ws_get_overview,
        ws_get_activity,
        ws_open_door,
        ws_set_door_mode,
        ws_refresh_history,
        ws_set_door_delay,
        ws_sync_clock,
        ws_get_cards,
        ws_set_card_name,
        ws_put_card,
        ws_delete_card,
        ws_sync_cards,
        ws_update_controller_doors,
        ws_discover_controllers,
        ws_add_controller,
        ws_remove_controller,
    ):
        websocket_api.async_register_command(hass, handler)

    domain_data["ws_registered"] = True

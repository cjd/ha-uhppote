"""Domain-level Home Assistant services for UHPPOTE Access Control."""

from __future__ import annotations

from datetime import date
import logging
from typing import Any

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .cards_store import CardsStore
from .const import DEFAULT_CARD_END_DATE, DEFAULT_PIN, DOMAIN
from .coordinator import UhppoteCoordinator
from .protocol import CardRecord, UhppoteError

_LOGGER = logging.getLogger(__name__)

SERVICE_OPEN_DOOR = "open_door"
SERVICE_SYNC_CLOCK = "sync_clock"
SERVICE_PUT_CARD = "put_card"
SERVICE_DELETE_CARD = "delete_card"
SERVICE_GET_CARDS = "get_cards"
SERVICE_SYNC_CARDS = "sync_cards"
SERVICE_EXPORT_CARDS = "export_cards"
SERVICE_SET_CARD_NAME = "set_card_name"

ALL_SERVICES = (
    SERVICE_OPEN_DOOR,
    SERVICE_SYNC_CLOCK,
    SERVICE_PUT_CARD,
    SERVICE_DELETE_CARD,
    SERVICE_GET_CARDS,
    SERVICE_SYNC_CARDS,
    SERVICE_EXPORT_CARDS,
    SERVICE_SET_CARD_NAME,
)


def _get_coordinators(hass: HomeAssistant) -> dict[str, UhppoteCoordinator]:
    return hass.data.get(DOMAIN, {}).get("coordinators", {})


def _get_cards_store(hass: HomeAssistant) -> CardsStore:
    return hass.data[DOMAIN]["cards_store"]


def _resolve_one(hass: HomeAssistant, ref: str) -> UhppoteCoordinator:
    ref_norm = str(ref).strip().lower()
    coordinators = _get_coordinators(hass)
    for coord in coordinators.values():
        if ref_norm in (
            str(coord.serial),
            coord.controller_name.lower(),
            coord.entry.title.lower(),
            coord.host.lower(),
        ):
            return coord
    raise HomeAssistantError(f"Unknown UHPPOTE controller: {ref}")


def _resolve_targets(
    hass: HomeAssistant, ref: str | None
) -> list[UhppoteCoordinator]:
    coordinators = _get_coordinators(hass)
    if not coordinators:
        raise HomeAssistantError("No UHPPOTE controllers are configured")
    if not ref or not str(ref).strip():
        return list(coordinators.values())
    return [_resolve_one(hass, ref)]


def _parse_iso_date(value: str | date | None, default: date) -> date:
    if value is None or value == "":
        return default
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError as err:
        raise HomeAssistantError(f"Invalid ISO date (expected YYYY-MM-DD): {value}") from err


def _parse_doors(raw: Any) -> tuple[int, int, int, int]:
    if raw is None:
        return (1, 1, 1, 1)
    if isinstance(raw, str):
        parts = [int(p.strip()) for p in raw.split(",") if p.strip()]
    else:
        parts = [int(p) for p in raw]
    if len(parts) != 4:
        raise HomeAssistantError("doors must contain exactly 4 values (for Doors 1-4)")
    for idx, val in enumerate(parts, start=1):
        if not 0 <= val <= 254:
            raise HomeAssistantError(f"Invalid permission {val} for door {idx} (expected 0..254)")
    return (parts[0], parts[1], parts[2], parts[3])


def async_register_services(hass: HomeAssistant) -> None:
    """Register UHPPOTE services once per Home Assistant instance."""
    if hass.services.has_service(DOMAIN, SERVICE_OPEN_DOOR):
        return

    async def handle_open_door(call: ServiceCall) -> None:
        coord = _resolve_one(hass, call.data["controller"])
        door = int(call.data["door"])
        try:
            ok = await coord.async_open_door(door)
        except (UhppoteError, ValueError) as err:
            raise HomeAssistantError(str(err)) from err
        if not ok:
            raise HomeAssistantError(
                f"Controller {coord.controller_name} rejected open_door on door {door}"
            )

    async def handle_sync_clock(call: ServiceCall) -> None:
        targets = _resolve_targets(hass, call.data.get("controller"))
        for coord in targets:
            try:
                await coord.async_sync_clock()
            except UhppoteError as err:
                raise HomeAssistantError(
                    f"Clock sync failed on {coord.controller_name}: {err}"
                ) from err

    async def handle_put_card(call: ServiceCall) -> None:
        card_id = int(call.data["card_id"])
        start_d = _parse_iso_date(call.data.get("start_date"), dt_util.now().date())
        end_d = _parse_iso_date(
            call.data.get("end_date"), date.fromisoformat(DEFAULT_CARD_END_DATE)
        )
        doors = _parse_doors(call.data.get("doors"))
        pin = int(call.data.get("pin", DEFAULT_PIN))
        card = CardRecord(
            card_id=card_id,
            start_date=start_d,
            end_date=end_d,
            doors=doors,
            pin=pin,
        )
        targets = _resolve_targets(hass, call.data.get("controller"))
        for coord in targets:
            try:
                ok = await coord.client.put_card(card)
            except (UhppoteError, ValueError) as err:
                raise HomeAssistantError(
                    f"put_card failed on {coord.controller_name}: {err}"
                ) from err
            if not ok:
                raise HomeAssistantError(
                    f"Controller {coord.controller_name} rejected card {card_id}"
                )
            await coord.async_refresh_cards()

        name = call.data.get("name")
        if name is not None and str(name).strip():
            store = _get_cards_store(hass)
            await hass.async_add_executor_job(
                store.update_card_name, card_id, str(name).strip()
            )

    async def handle_delete_card(call: ServiceCall) -> None:
        card_id = int(call.data["card_id"])
        targets = _resolve_targets(hass, call.data.get("controller"))
        for coord in targets:
            try:
                ok = await coord.client.delete_card(card_id)
            except UhppoteError as err:
                raise HomeAssistantError(
                    f"delete_card failed on {coord.controller_name}: {err}"
                ) from err
            if not ok:
                raise HomeAssistantError(
                    f"Controller {coord.controller_name} rejected delete_card {card_id}"
                )
            await coord.async_refresh_cards()

    async def handle_get_cards(call: ServiceCall) -> ServiceResponse:
        targets = _resolve_targets(hass, call.data.get("controller"))
        store = _get_cards_store(hass)
        await hass.async_add_executor_job(store.reload, True)
        response: dict[str, Any] = {}
        for coord in targets:
            try:
                cards = await coord.client.list_cards()
            except UhppoteError as err:
                raise HomeAssistantError(
                    f"get_cards failed on {coord.controller_name}: {err}"
                ) from err
            response[str(coord.serial)] = {
                "name": coord.controller_name,
                "ip": coord.host,
                "count": len(cards),
                "cards": [
                    {
                        "card_id": c.card_id,
                        "name": store.get_name(c.card_id) or "",
                        "start_date": c.raw_start_date,
                        "end_date": c.raw_end_date,
                        "doors": list(c.doors),
                        "pin": c.pin,
                    }
                    for c in sorted(cards, key=lambda x: x.card_id)
                ],
            }
        return response

    async def handle_sync_cards(call: ServiceCall) -> None:
        source = _resolve_one(hass, call.data["source_controller"])
        raw_targets = call.data.get("target_controllers")
        delete_missing = bool(call.data.get("delete_missing", False))

        if raw_targets:
            if isinstance(raw_targets, str):
                refs = [r.strip() for r in raw_targets.split(",") if r.strip()]
            else:
                refs = [str(r).strip() for r in raw_targets if str(r).strip()]
            targets = [_resolve_one(hass, r) for r in refs]
        else:
            targets = [
                c
                for c in _get_coordinators(hass).values()
                if c.serial != source.serial
            ]

        if not targets:
            raise HomeAssistantError("No target controllers to sync cards to")

        try:
            source_cards = await source.client.list_cards()
        except UhppoteError as err:
            raise HomeAssistantError(
                f"Failed reading cards from source {source.controller_name}: {err}"
            ) from err
        source_ids = {c.card_id for c in source_cards}

        for target in targets:
            if target.serial == source.serial:
                continue
            try:
                for card in source_cards:
                    ok = await target.client.put_card(card)
                    if not ok:
                        raise HomeAssistantError(
                            f"Target {target.controller_name} rejected card {card.card_id}"
                        )
                if delete_missing:
                    existing = await target.client.list_cards()
                    for old_card in existing:
                        if old_card.card_id not in source_ids:
                            await target.client.delete_card(old_card.card_id)
            except UhppoteError as err:
                raise HomeAssistantError(
                    f"Card sync failed on {target.controller_name}: {err}"
                ) from err
            await target.async_refresh_cards()

    async def handle_export_cards(call: ServiceCall) -> ServiceResponse:
        ref = call.data.get("source_controller")
        targets = _resolve_targets(hass, ref)
        source = targets[0]
        try:
            cards = await source.client.list_cards()
        except UhppoteError as err:
            raise HomeAssistantError(
                f"export_cards failed on {source.controller_name}: {err}"
            ) from err
        store = _get_cards_store(hass)
        out_path = await hass.async_add_executor_job(store.export_cards, cards)
        return {
            "source": source.controller_name,
            "path": str(out_path),
            "count": len(cards),
        }

    async def handle_set_card_name(call: ServiceCall) -> None:
        card_id = int(call.data["card_id"])
        name = str(call.data.get("name", "")).strip()
        store = _get_cards_store(hass)
        if name:
            await hass.async_add_executor_job(store.update_card_name, card_id, name)
        else:
            await hass.async_add_executor_job(store.remove_card_name, card_id)

    hass.services.async_register(
        DOMAIN,
        SERVICE_OPEN_DOOR,
        handle_open_door,
        schema=vol.Schema(
            {
                vol.Required("controller"): str,
                vol.Required("door"): vol.All(vol.Coerce(int), vol.Range(min=1, max=4)),
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SYNC_CLOCK,
        handle_sync_clock,
        schema=vol.Schema({vol.Optional("controller"): str}),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_PUT_CARD,
        handle_put_card,
        schema=vol.Schema(
            {
                vol.Required("card_id"): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=0xFFFFFFFE)
                ),
                vol.Optional("name"): str,
                vol.Optional("start_date"): str,
                vol.Optional("end_date"): str,
                vol.Optional("doors"): vol.Any(list, str),
                vol.Optional("pin", default=DEFAULT_PIN): vol.All(
                    vol.Coerce(int), vol.Range(min=0, max=999999)
                ),
                vol.Optional("controller"): str,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_DELETE_CARD,
        handle_delete_card,
        schema=vol.Schema(
            {
                vol.Required("card_id"): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=0xFFFFFFFE)
                ),
                vol.Optional("controller"): str,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_CARDS,
        handle_get_cards,
        schema=vol.Schema({vol.Optional("controller"): str}),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SYNC_CARDS,
        handle_sync_cards,
        schema=vol.Schema(
            {
                vol.Required("source_controller"): str,
                vol.Optional("target_controllers"): vol.Any(list, str),
                vol.Optional("delete_missing", default=False): bool,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_EXPORT_CARDS,
        handle_export_cards,
        schema=vol.Schema({vol.Optional("source_controller"): str}),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_CARD_NAME,
        handle_set_card_name,
        schema=vol.Schema(
            {
                vol.Required("card_id"): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=0xFFFFFFFE)
                ),
                vol.Optional("name", default=""): str,
            }
        ),
    )


def async_unregister_services(hass: HomeAssistant) -> None:
    """Remove UHPPOTE services when the last config entry is unloaded."""
    for service in ALL_SERVICES:
        if hass.services.has_service(DOMAIN, service):
            hass.services.async_remove(DOMAIN, service)

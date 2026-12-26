"""The UHPPOTE Access Control integration."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url, remove_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .activity_log import ActivityLogStore
from .cards_store import CardsStore
from .const import (
    ALL_DOORS,
    CARD_JS_FILENAME,
    CARDS_YAML_FILENAME,
    DOMAIN,
    FRONTEND_URL_BASE,
    INTEGRATION_VERSION,
)
from .coordinator import UhppoteCoordinator
from .services import async_register_services, async_unregister_services
from .websocket_api import async_register_websocket_api

PLATFORMS: list[Platform] = [
    Platform.LOCK,
    Platform.SELECT,
    Platform.NUMBER,
    Platform.EVENT,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
]

type UhppoteConfigEntry = ConfigEntry[UhppoteCoordinator]

_CARD_JS_URL = f"{FRONTEND_URL_BASE}/{CARD_JS_FILENAME}?v={INTEGRATION_VERSION}"


async def _async_ensure_frontend_registered(hass: HomeAssistant) -> None:
    """Serve frontend static assets and register the Lovelace card module once."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    if not domain_data.get("static_registered"):
        frontend_dir = Path(__file__).parent / "frontend"
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(
                    FRONTEND_URL_BASE,
                    str(frontend_dir),
                    cache_headers=False,
                )
            ]
        )
        domain_data["static_registered"] = True

    if not domain_data.get("js_registered"):
        add_extra_js_url(hass, _CARD_JS_URL, es5=False)
        domain_data["js_registered"] = True


def _reconcile_devices(hass: HomeAssistant, coordinator: UhppoteCoordinator) -> None:
    """Keep controller/door device names aligned and remove disabled door devices."""
    dev_reg = dr.async_get(hass)
    parent = dev_reg.async_get_device(identifiers={(DOMAIN, str(coordinator.serial))})
    if parent is not None and parent.name != coordinator.controller_name:
        dev_reg.async_update_device(parent.id, name=coordinator.controller_name)

    for door in ALL_DOORS:
        door_dev = dev_reg.async_get_device(
            identifiers={(DOMAIN, f"{coordinator.serial}_door_{door}")}
        )
        if door_dev is None:
            continue
        if door not in coordinator.enabled_doors:
            dev_reg.async_remove_device(door_dev.id)
        else:
            desired_name = (
                f"{coordinator.controller_name} {coordinator.door_name(door)}"
            )
            if door_dev.name != desired_name:
                dev_reg.async_update_device(door_dev.id, name=desired_name)


async def async_setup_entry(hass: HomeAssistant, entry: UhppoteConfigEntry) -> bool:
    """Set up a UHPPOTE controller from a config entry."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    cards_store: CardsStore | None = domain_data.get("cards_store")
    if cards_store is None:
        cards_path = Path(hass.config.path(CARDS_YAML_FILENAME))
        cards_store = CardsStore(cards_path)
        await hass.async_add_executor_job(cards_store.reload, True)
        domain_data["cards_store"] = cards_store

    activity_log: ActivityLogStore | None = domain_data.get("activity_log")
    if activity_log is None:
        activity_log = ActivityLogStore(hass, cards_store)
        await activity_log.async_load()
        domain_data["activity_log"] = activity_log

    await _async_ensure_frontend_registered(hass)
    async_register_websocket_api(hass)

    coordinators: dict[str, UhppoteCoordinator] = domain_data.setdefault(
        "coordinators", {}
    )

    coordinator = UhppoteCoordinator(hass, entry, cards_store, activity_log)
    await coordinator.async_config_entry_first_refresh()

    _reconcile_devices(hass, coordinator)

    entry.runtime_data = coordinator
    coordinators[entry.entry_id] = coordinator

    async_register_services(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: UhppoteConfigEntry) -> bool:
    """Unload a UHPPOTE config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator: UhppoteCoordinator = entry.runtime_data
        await coordinator.async_shutdown()
        domain_data = hass.data.get(DOMAIN, {})
        coordinators: dict[str, UhppoteCoordinator] = domain_data.get(
            "coordinators", {}
        )
        coordinators.pop(entry.entry_id, None)
        if not coordinators:
            activity_log: ActivityLogStore | None = domain_data.get("activity_log")
            if activity_log is not None:
                await activity_log.async_save_now()
            async_unregister_services(hass)
            if domain_data.get("js_registered"):
                remove_extra_js_url(hass, _CARD_JS_URL, es5=False)
                domain_data["js_registered"] = False
    return unload_ok

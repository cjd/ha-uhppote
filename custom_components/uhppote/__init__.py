"""The UHPPOTE Access Control integration."""

from __future__ import annotations

from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .cards_store import CardsStore
from .const import CARDS_YAML_FILENAME, DOMAIN
from .coordinator import UhppoteCoordinator
from .services import async_register_services, async_unregister_services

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


async def async_setup_entry(hass: HomeAssistant, entry: UhppoteConfigEntry) -> bool:
    """Set up a UHPPOTE controller from a config entry."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    cards_store: CardsStore | None = domain_data.get("cards_store")
    if cards_store is None:
        cards_path = Path(hass.config.path(CARDS_YAML_FILENAME))
        cards_store = CardsStore(cards_path)
        await hass.async_add_executor_job(cards_store.reload, True)
        domain_data["cards_store"] = cards_store

    coordinators: dict[str, UhppoteCoordinator] = domain_data.setdefault(
        "coordinators", {}
    )

    coordinator = UhppoteCoordinator(hass, entry, cards_store)
    await coordinator.async_config_entry_first_refresh()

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
            async_unregister_services(hass)
    return unload_ok

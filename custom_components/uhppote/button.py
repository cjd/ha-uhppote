"""Button platform for UHPPOTE maintenance actions."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import UhppoteCoordinator
from .entity import UhppoteControllerEntity
from .protocol import UhppoteError


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up UHPPOTE controller buttons."""
    coordinator: UhppoteCoordinator = entry.runtime_data
    async_add_entities(
        [
            UhppoteSyncClockButton(coordinator),
            UhppoteRefreshCardsButton(coordinator),
        ]
    )


class UhppoteSyncClockButton(UhppoteControllerEntity, ButtonEntity):
    """Manually synchronize controller RTC clock to Home Assistant local time."""

    _attr_name = "Sync clock"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:clock-sync"

    def __init__(self, coordinator: UhppoteCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.serial}_sync_clock"

    async def async_press(self) -> None:
        """Send 0x30 SetTime to the controller."""
        try:
            await self.coordinator.async_sync_clock()
        except UhppoteError as err:
            raise HomeAssistantError(str(err)) from err


class UhppoteRefreshCardsButton(UhppoteControllerEntity, ButtonEntity):
    """Reload uhppote_cards.yaml and refresh stored card count."""

    _attr_name = "Refresh cards"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:card-search"

    def __init__(self, coordinator: UhppoteCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.serial}_refresh_cards"

    async def async_press(self) -> None:
        """Reload card map and request coordinator refresh."""
        await self.coordinator.async_refresh_cards()

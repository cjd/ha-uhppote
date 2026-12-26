"""Select platform for UHPPOTE door control mode (0x80/0x82)."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOOR_MODE_OPTIONS, NAME_TO_DOOR_MODE
from .coordinator import UhppoteCoordinator
from .entity import UhppoteDoorEntity, async_resolve_actor
from .protocol import UhppoteError


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up UHPPOTE door mode select entities."""
    coordinator: UhppoteCoordinator = entry.runtime_data
    async_add_entities(
        UhppoteDoorModeSelect(coordinator, door) for door in coordinator.enabled_doors
    )


class UhppoteDoorModeSelect(UhppoteDoorEntity, SelectEntity):
    """Select between controlled, normally_open, and normally_closed."""

    _attr_translation_key = "door_mode"
    _attr_options = DOOR_MODE_OPTIONS
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:door-sliding-lock"

    def __init__(self, coordinator: UhppoteCoordinator, door: int) -> None:
        super().__init__(coordinator, door)
        self._attr_unique_id = f"{coordinator.serial}_door_{door}_mode"

    @property
    def current_option(self) -> str | None:
        """Return active control mode name."""
        data = self.coordinator.data
        if data is None:
            return None
        door_state = data.doors.get(self.door)
        if door_state is None:
            return None
        option = door_state.mode_name
        return option if option in DOOR_MODE_OPTIONS else None

    async def async_select_option(self, option: str) -> None:
        """Write selected door control mode via 0x80, preserving delay."""
        if option not in NAME_TO_DOOR_MODE:
            raise HomeAssistantError(f"Unsupported door mode: {option}")
        actor = await async_resolve_actor(self.hass, self._context)
        try:
            await self.coordinator.async_set_door_mode(
                self.door, NAME_TO_DOOR_MODE[option], actor=actor
            )
        except UhppoteError as err:
            raise HomeAssistantError(str(err)) from err

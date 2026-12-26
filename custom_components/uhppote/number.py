"""Number platform for UHPPOTE door unlock pulse duration (0x80/0x82)."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import UhppoteCoordinator
from .entity import UhppoteDoorEntity
from .protocol import UhppoteError


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up UHPPOTE unlock delay number entities."""
    coordinator: UhppoteCoordinator = entry.runtime_data
    async_add_entities(
        UhppoteDoorDelayNumber(coordinator, door) for door in coordinator.enabled_doors
    )


class UhppoteDoorDelayNumber(UhppoteDoorEntity, NumberEntity):
    """Configure door unlock relay duration in seconds (1..60s)."""

    _attr_name = "Unlock delay"
    _attr_native_min_value = 1
    _attr_native_max_value = 60
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_mode = NumberMode.BOX
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:timer-outline"

    def __init__(self, coordinator: UhppoteCoordinator, door: int) -> None:
        super().__init__(coordinator, door)
        self._attr_unique_id = f"{coordinator.serial}_door_{door}_delay"

    @property
    def native_value(self) -> float | None:
        """Return configured unlock pulse delay in seconds."""
        data = self.coordinator.data
        if data is None:
            return None
        door_state = data.doors.get(self.door)
        return float(door_state.delay_seconds) if door_state else None

    async def async_set_native_value(self, value: float) -> None:
        """Write unlock pulse delay via 0x80, preserving mode."""
        try:
            await self.coordinator.async_set_door_delay(self.door, int(round(value)))
        except (UhppoteError, ValueError) as err:
            raise HomeAssistantError(str(err)) from err

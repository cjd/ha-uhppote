"""Binary sensor platform for UHPPOTE RTC health and optional door inputs."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import UhppoteCoordinator
from .entity import UhppoteControllerEntity, UhppoteDoorEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up UHPPOTE RTC fault and disabled-by-default door input sensors."""
    coordinator: UhppoteCoordinator = entry.runtime_data
    entities: list[BinarySensorEntity] = [UhppoteRtcFaultBinarySensor(coordinator)]
    for door in coordinator.enabled_doors:
        entities.append(UhppoteDoorSensorBinarySensor(coordinator, door))
        entities.append(UhppotePushButtonBinarySensor(coordinator, door))
    async_add_entities(entities)


class UhppoteRtcFaultBinarySensor(UhppoteControllerEntity, BinarySensorEntity):
    """True when system_error bit 0x04 is set or controller clock is invalid."""

    _attr_name = "RTC fault"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: UhppoteCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.serial}_rtc_fault"

    @property
    def is_on(self) -> bool | None:
        """Return True if controller has an RTC/clock fault."""
        data = self.coordinator.data
        return data.rtc_fault if data else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose raw error bitmask and RTC timestamp string."""
        data = self.coordinator.data
        if data is None:
            return {}
        return {
            "system_error": f"0x{data.status.system_error:02x}",
            "raw_time": data.status.raw_time,
        }


class UhppoteDoorSensorBinarySensor(UhppoteDoorEntity, BinarySensorEntity):
    """Door contact sensor input (disabled by default; enable if wired)."""

    _attr_name = "Door sensor"
    _attr_device_class = BinarySensorDeviceClass.DOOR
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: UhppoteCoordinator, door: int) -> None:
        super().__init__(coordinator, door)
        self._attr_unique_id = f"{coordinator.serial}_door_{door}_sensor"

    @property
    def is_on(self) -> bool | None:
        """Return raw sensor state (True = open)."""
        data = self.coordinator.data
        if data is None:
            return None
        return data.status.door_sensors[self.door - 1]


class UhppotePushButtonBinarySensor(UhppoteDoorEntity, BinarySensorEntity):
    """Exit push-button input (disabled by default; enable if wired)."""

    _attr_name = "Push button"
    _attr_entity_registry_enabled_default = False
    _attr_icon = "mdi:gesture-tap-button"

    def __init__(self, coordinator: UhppoteCoordinator, door: int) -> None:
        super().__init__(coordinator, door)
        self._attr_unique_id = f"{coordinator.serial}_door_{door}_button"

    @property
    def is_on(self) -> bool | None:
        """Return raw push button state (True = pressed)."""
        data = self.coordinator.data
        if data is None:
            return None
        return data.status.door_buttons[self.door - 1]

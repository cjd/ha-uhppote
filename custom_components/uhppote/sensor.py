"""Sensor platform for UHPPOTE controllers and door channels."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import UhppoteCoordinator
from .entity import UhppoteControllerEntity, UhppoteDoorEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up UHPPOTE controller diagnostic sensors and per-door swipe sensors."""
    coordinator: UhppoteCoordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        UhppoteClockDriftSensor(coordinator),
        UhppoteControllerTimeSensor(coordinator),
        UhppoteCardCountSensor(coordinator),
        UhppoteLastEventIndexSensor(coordinator),
        UhppoteFirmwareSensor(coordinator),
    ]
    for door in coordinator.enabled_doors:
        entities.append(UhppoteLastSwipeSensor(coordinator, door))
    async_add_entities(entities)


class UhppoteClockDriftSensor(UhppoteControllerEntity, SensorEntity):
    """Difference (controller RTC minus Home Assistant local time) in seconds."""

    _attr_name = "Clock drift"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:clock-alert-outline"

    def __init__(self, coordinator: UhppoteCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.serial}_clock_drift"

    @property
    def native_value(self) -> float | None:
        """Return clock drift in seconds, or None if controller time is invalid."""
        data = self.coordinator.data
        return data.clock_drift_seconds if data else None


class UhppoteControllerTimeSensor(UhppoteControllerEntity, SensorEntity):
    """Controller RTC time formatted as YYYY-MM-DD HH:MM:SS."""

    _attr_name = "Controller time"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:clock-outline"

    def __init__(self, coordinator: UhppoteCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.serial}_controller_time"

    @property
    def native_value(self) -> str | None:
        """Return formatted valid time, or 'invalid' if RTC is corrupt/zeroed."""
        data = self.coordinator.data
        if data is None:
            return None
        if data.status.controller_time is None:
            return "invalid"
        return data.status.controller_time.strftime("%Y-%m-%d %H:%M:%S")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Include raw BCD time and system error code."""
        data = self.coordinator.data
        if data is None:
            return {}
        return {
            "raw_time": data.status.raw_time,
            "system_error": f"0x{data.status.system_error:02x}",
        }


class UhppoteCardCountSensor(UhppoteControllerEntity, SensorEntity):
    """Number of active cards stored on the controller."""

    _attr_name = "Card count"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:card-multiple-outline"

    def __init__(self, coordinator: UhppoteCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.serial}_card_count"

    @property
    def native_value(self) -> int | None:
        """Return stored card count."""
        data = self.coordinator.data
        return data.card_count if data else None


class UhppoteLastEventIndexSensor(UhppoteControllerEntity, SensorEntity):
    """Highest event index reported by the controller."""

    _attr_name = "Last event index"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:counter"

    def __init__(self, coordinator: UhppoteCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.serial}_last_event_index"

    @property
    def native_value(self) -> int | None:
        """Return latest event index."""
        data = self.coordinator.data
        return data.status.last_event.index if data else None


class UhppoteFirmwareSensor(UhppoteControllerEntity, SensorEntity):
    """Controller firmware version and build date."""

    _attr_name = "Firmware version"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:chip"

    def __init__(self, coordinator: UhppoteCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.serial}_firmware"

    @property
    def native_value(self) -> str | None:
        """Return formatted firmware version."""
        data = self.coordinator.data
        if data is None:
            return None
        return f"v{data.info.firmware_version} ({data.info.firmware_date})"


class UhppoteLastSwipeSensor(UhppoteDoorEntity, SensorEntity):
    """Most recent cardholder/card ID swiped on a door channel."""

    _attr_name = "Last swipe"
    _attr_icon = "mdi:card-account-details"

    def __init__(self, coordinator: UhppoteCoordinator, door: int) -> None:
        super().__init__(coordinator, door)
        self._attr_unique_id = f"{coordinator.serial}_door_{door}_last_swipe"

    @property
    def native_value(self) -> str | None:
        """Return mapped cardholder name or raw card ID."""
        data = self.coordinator.data
        if data is None:
            return None
        event = data.last_events_by_door.get(self.door)
        if event is None:
            return None
        if event.card_id == 0:
            return event.reason
        return self.coordinator.cards_store.get_display_name(event.card_id)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose full details of the most recent event on this door."""
        data = self.coordinator.data
        if data is None:
            return {}
        event = data.last_events_by_door.get(self.door)
        if event is None:
            return {}
        cardholder = (
            self.coordinator.cards_store.get_name(event.card_id)
            if event.card_id
            else None
        )
        return {
            "event_index": event.index,
            "event_type": event.event_type_name,
            "card_id": event.card_id,
            "cardholder": cardholder,
            "granted": event.granted,
            "direction": event.direction_name,
            "reason_code": event.reason_code,
            "reason": event.reason,
            "timestamp": event.timestamp.isoformat()
            if event.timestamp is not None
            else None,
            "raw_timestamp": event.raw_timestamp,
        }

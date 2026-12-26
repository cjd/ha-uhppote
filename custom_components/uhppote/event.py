"""Event platform for UHPPOTE door swipe events."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import UhppoteCoordinator
from .entity import UhppoteDoorEntity
from .protocol import EventRecord


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up UHPPOTE per-door swipe event entities."""
    coordinator: UhppoteCoordinator = entry.runtime_data
    async_add_entities(
        UhppoteDoorSwipeEvent(coordinator, door) for door in coordinator.enabled_doors
    )


class UhppoteDoorSwipeEvent(UhppoteDoorEntity, EventEntity):
    """Fires granted / denied events for each new swipe on a door channel."""

    _attr_name = "Swipe"
    _attr_event_types = ["granted", "denied"]
    _attr_icon = "mdi:badge-account-horizontal-outline"

    def __init__(self, coordinator: UhppoteCoordinator, door: int) -> None:
        super().__init__(coordinator, door)
        self._attr_unique_id = f"{coordinator.serial}_door_{door}_swipe"

    async def async_added_to_hass(self) -> None:
        """Subscribe to new events from the coordinator."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.coordinator.register_swipe_listener(self.door, self._handle_swipe)
        )

    @callback
    def _handle_swipe(self, event: EventRecord, cardholder: str | None) -> None:
        event_type = "granted" if event.granted else "denied"
        self._trigger_event(
            event_type,
            {
                "event_index": event.index,
                "event_type": event.event_type_name,
                "card_id": event.card_id,
                "cardholder": cardholder,
                "direction": event.direction_name,
                "reason_code": event.reason_code,
                "reason": event.reason,
                "timestamp": event.timestamp.isoformat()
                if event.timestamp is not None
                else None,
                "raw_timestamp": event.raw_timestamp,
            },
        )
        self.async_write_ha_state()

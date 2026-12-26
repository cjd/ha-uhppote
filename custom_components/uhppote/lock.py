"""Lock platform for UHPPOTE door channels (momentary unlock + mode return)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.lock import LockEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOOR_MODE_CONTROLLED, DOOR_MODE_NORMALLY_OPEN
from .coordinator import UhppoteCoordinator
from .entity import UhppoteDoorEntity, async_resolve_actor
from .protocol import UhppoteError


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up UHPPOTE lock entities for enabled door channels."""
    coordinator: UhppoteCoordinator = entry.runtime_data
    async_add_entities(
        UhppoteDoorLock(coordinator, door) for door in coordinator.enabled_doors
    )


class UhppoteDoorLock(UhppoteDoorEntity, LockEntity):
    """Represents a UHPPOTE door relay/lock channel."""

    _attr_name = None

    def __init__(self, coordinator: UhppoteCoordinator, door: int) -> None:
        super().__init__(coordinator, door)
        self._attr_unique_id = f"{coordinator.serial}_door_{door}_lock"

    @property
    def is_locked(self) -> bool | None:
        """Return False while relay is energized or door mode is normally_open."""
        data = self.coordinator.data
        if data is None:
            return None
        door_state = data.doors.get(self.door)
        normally_open = (
            door_state is not None and door_state.mode == DOOR_MODE_NORMALLY_OPEN
        )
        relay_on = data.status.relay_active(self.door)
        return not (relay_on or normally_open)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose current control mode and pulse delay."""
        data = self.coordinator.data
        if data is None:
            return {}
        door_state = data.doors.get(self.door)
        return {
            "door_channel": self.door,
            "mode": door_state.mode_name if door_state else None,
            "delay_seconds": door_state.delay_seconds if door_state else None,
            "relay_active": data.status.relay_active(self.door),
        }

    async def async_unlock(self, **kwargs: Any) -> None:
        """Send momentary remote unlock pulse (0x40)."""
        actor = await async_resolve_actor(self.hass, self._context)
        try:
            ok = await self.coordinator.async_open_door(self.door, actor=actor)
        except UhppoteError as err:
            raise HomeAssistantError(str(err)) from err
        if not ok:
            raise HomeAssistantError(
                f"Controller {self.coordinator.controller_name} rejected unlock for door {self.door}"
            )

    async def async_lock(self, **kwargs: Any) -> None:
        """Return a normally_open door to controlled mode (0x80); otherwise no-op."""
        data = self.coordinator.data
        door_state = data.doors.get(self.door) if data else None
        if door_state is not None and door_state.mode == DOOR_MODE_NORMALLY_OPEN:
            actor = await async_resolve_actor(self.hass, self._context)
            try:
                await self.coordinator.async_set_door_mode(
                    self.door, DOOR_MODE_CONTROLLED, actor=actor
                )
            except UhppoteError as err:
                raise HomeAssistantError(str(err)) from err

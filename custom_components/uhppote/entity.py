"""Base entity classes for parent controllers and child door devices."""

from __future__ import annotations

from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, MODEL_CONTROLLER, MODEL_DOOR
from .coordinator import UhppoteCoordinator


async def async_resolve_actor(
    hass: HomeAssistant, context: Context | None
) -> str | None:
    """Resolve Home Assistant user display name for a service/entity action context."""
    if context is None or not context.user_id:
        return None
    user = await hass.auth.async_get_user(context.user_id)
    if user is None:
        return None
    return user.name or None


class UhppoteControllerEntity(CoordinatorEntity[UhppoteCoordinator]):
    """Base entity attached to a parent UHPPOTE controller device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: UhppoteCoordinator) -> None:
        super().__init__(coordinator)

    @property
    def device_info(self) -> DeviceInfo:
        """Return parent controller DeviceInfo."""
        info = self.coordinator.data.info if self.coordinator.data else self.coordinator.info
        connections = (
            {(CONNECTION_NETWORK_MAC, info.mac)} if info and info.mac else set()
        )
        sw_version = (
            f"v{info.firmware_version} ({info.firmware_date})" if info else None
        )
        return DeviceInfo(
            identifiers={(DOMAIN, str(self.coordinator.serial))},
            name=self.coordinator.controller_name,
            manufacturer=MANUFACTURER,
            model=MODEL_CONTROLLER,
            sw_version=sw_version,
            serial_number=str(self.coordinator.serial),
            connections=connections,
        )


class UhppoteDoorEntity(CoordinatorEntity[UhppoteCoordinator]):
    """Base entity attached to a child door device (linked via_device)."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: UhppoteCoordinator, door: int) -> None:
        super().__init__(coordinator)
        self.door = door

    @property
    def device_info(self) -> DeviceInfo:
        """Return child door DeviceInfo."""
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self.coordinator.serial}_door_{self.door}")},
            name=f"{self.coordinator.controller_name} {self.coordinator.door_name(self.door)}",
            manufacturer=MANUFACTURER,
            model=MODEL_DOOR,
            via_device=(DOMAIN, str(self.coordinator.serial)),
        )

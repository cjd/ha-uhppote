"""Config flow and options flow for UHPPOTE Access Control."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    ALL_DOORS,
    CONF_AUTO_CLOCK_SYNC,
    CONF_CLOCK_DRIFT_THRESHOLD,
    CONF_DOOR_NAMES,
    CONF_ENABLED_DOORS,
    CONF_HOST,
    CONF_NAME,
    CONF_POLL_INTERVAL,
    CONF_PORT,
    CONF_SERIAL,
    DEFAULT_CLOCK_DRIFT_THRESHOLD,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_PORT,
    DOMAIN,
)
from .protocol import (
    ControllerInfo,
    UhppoteClient,
    UhppoteError,
    async_discover_controllers,
)

_LOGGER = logging.getLogger(__name__)


def _door_selector() -> selector.SelectSelector:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[
                selector.SelectOptionDict(value=str(d), label=f"Door {d}")
                for d in ALL_DOORS
            ],
            multiple=True,
            mode=selector.SelectSelectorMode.LIST,
        )
    )


def _doors_schema(
    default_name: str,
    default_enabled: list[int],
    default_door_names: dict[int, str],
    default_poll_interval: float,
    default_auto_sync: bool,
    default_drift_threshold: int,
    include_name: bool,
) -> vol.Schema:
    fields: dict[Any, Any] = {}
    if include_name:
        fields[vol.Required(CONF_NAME, default=default_name)] = str
    fields[
        vol.Required(
            CONF_ENABLED_DOORS, default=[str(d) for d in default_enabled]
        )
    ] = _door_selector()
    for door in ALL_DOORS:
        fields[
            vol.Optional(
                f"door_{door}_name",
                default=default_door_names.get(door, f"Door {door}"),
            )
        ] = str
    fields[vol.Required(CONF_POLL_INTERVAL, default=default_poll_interval)] = vol.All(
        vol.Coerce(float), vol.Range(min=1.0, max=60.0)
    )
    fields[vol.Required(CONF_AUTO_CLOCK_SYNC, default=default_auto_sync)] = bool
    fields[
        vol.Required(CONF_CLOCK_DRIFT_THRESHOLD, default=default_drift_threshold)
    ] = vol.All(vol.Coerce(int), vol.Range(min=5, max=3600))
    return vol.Schema(fields)


def _extract_door_options(
    user_input: dict[str, Any], *, allow_empty: bool = False
) -> dict[str, Any]:
    enabled = sorted(
        {int(d) for d in user_input.get(CONF_ENABLED_DOORS, []) if 1 <= int(d) <= 4}
    )
    if not enabled and not allow_empty:
        enabled = list(ALL_DOORS)
    door_names = {
        str(door): str(user_input.get(f"door_{door}_name", f"Door {door}")).strip()
        or f"Door {door}"
        for door in ALL_DOORS
    }
    return {
        CONF_ENABLED_DOORS: enabled,
        CONF_DOOR_NAMES: door_names,
        CONF_POLL_INTERVAL: float(
            user_input.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)
        ),
        CONF_AUTO_CLOCK_SYNC: bool(user_input.get(CONF_AUTO_CLOCK_SYNC, True)),
        CONF_CLOCK_DRIFT_THRESHOLD: int(
            user_input.get(
                CONF_CLOCK_DRIFT_THRESHOLD, DEFAULT_CLOCK_DRIFT_THRESHOLD
            )
        ),
    }


class UhppoteConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle config flow for UHPPOTE Access Control."""

    VERSION = 1

    def __init__(self) -> None:
        self._discovered: dict[str, ControllerInfo] = {}
        self._selected_info: ControllerInfo | None = None
        self._selected_port: int = DEFAULT_PORT
        self._selected_name: str = ""
        self._detected_doors: list[int] = list(ALL_DOORS)

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,  # noqa: ARG004
    ) -> UhppoteOptionsFlow:
        """Return options flow handler."""
        return UhppoteOptionsFlow()

    async def async_step_card_add(
        self, user_input: dict[str, Any]
    ) -> ConfigFlowResult:
        """Create a config entry programmatically from the admin card WebSocket API."""
        serial = int(user_input[CONF_SERIAL])
        await self.async_set_unique_id(str(serial))
        self._abort_if_unique_id_configured()
        host = str(user_input[CONF_HOST]).strip()
        port = int(user_input.get(CONF_PORT, DEFAULT_PORT))
        name = str(user_input.get(CONF_NAME, "")).strip() or f"UHPPOTE {serial}"
        enabled = sorted(
            {
                int(d)
                for d in user_input.get(CONF_ENABLED_DOORS, list(ALL_DOORS))
                if 1 <= int(d) <= 4
            }
        )
        raw_names = user_input.get(CONF_DOOR_NAMES, {})
        door_names = {
            str(door): str(raw_names.get(str(door), raw_names.get(door, f"Door {door}"))).strip()
            or f"Door {door}"
            for door in ALL_DOORS
        }
        return self.async_create_entry(
            title=name,
            data={
                CONF_HOST: host,
                CONF_PORT: port,
                CONF_SERIAL: serial,
                CONF_NAME: name,
            },
            options={
                CONF_ENABLED_DOORS: enabled,
                CONF_DOOR_NAMES: door_names,
                CONF_POLL_INTERVAL: float(
                    user_input.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)
                ),
                CONF_AUTO_CLOCK_SYNC: bool(
                    user_input.get(CONF_AUTO_CLOCK_SYNC, True)
                ),
                CONF_CLOCK_DRIFT_THRESHOLD: int(
                    user_input.get(
                        CONF_CLOCK_DRIFT_THRESHOLD, DEFAULT_CLOCK_DRIFT_THRESHOLD
                    )
                ),
            },
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Offer LAN discovery or manual IP entry."""
        return self.async_show_menu(
            step_id="user",
            menu_options=["discover", "manual"],
        )

    async def async_step_discover(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Discover UHPPOTE controllers on the LAN via UDP 0x94 broadcast."""
        errors: dict[str, str] = {}
        if user_input is not None:
            serial_key = user_input[CONF_SERIAL]
            info = self._discovered[serial_key]
            await self.async_set_unique_id(str(info.serial))
            self._abort_if_unique_id_configured(updates={CONF_HOST: info.ip})
            self._selected_info = info
            self._selected_port = DEFAULT_PORT
            self._selected_name = f"UHPPOTE {info.serial}"
            self._detected_doors = await self._detect_doors(info.ip, DEFAULT_PORT, info.serial)
            return await self.async_step_doors()

        try:
            found = await async_discover_controllers(
                port=DEFAULT_PORT, timeout=1.5, verify_unicast=True
            )
        except OSError as err:
            _LOGGER.warning("UHPPOTE LAN discovery failed: %s", err)
            errors["base"] = "discovery_failed"
            found = []

        existing_ids = {
            entry.unique_id for entry in self._async_current_entries() if entry.unique_id
        }
        self._discovered = {
            str(info.serial): info
            for info in found
            if str(info.serial) not in existing_ids
        }
        if not self._discovered:
            return self.async_abort(reason="no_devices_found")

        options = [
            selector.SelectOptionDict(
                value=str(info.serial),
                label=f"{info.ip} (SN {info.serial}, v{info.firmware_version})",
            )
            for info in self._discovered.values()
        ]
        return self.async_show_form(
            step_id="discover",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SERIAL): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=options,
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a controller directly by IP address and port."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = str(user_input[CONF_HOST]).strip()
            port = int(user_input.get(CONF_PORT, DEFAULT_PORT))
            friendly_name = str(user_input.get(CONF_NAME, "")).strip()
            client = UhppoteClient(host=host, port=port, timeout=1.5, retries=1)
            try:
                info = await client.get_controller()
            except UhppoteError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(str(info.serial))
                self._abort_if_unique_id_configured(
                    updates={CONF_HOST: host, CONF_PORT: port}
                )
                self._selected_info = info
                self._selected_port = port
                self._selected_name = friendly_name or f"UHPPOTE {info.serial}"
                self._detected_doors = await self._detect_doors(host, port, info.serial)
                return await self.async_step_doors()

        return self.async_show_form(
            step_id="manual",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST): str,
                    vol.Optional(CONF_PORT, default=DEFAULT_PORT): vol.All(
                        vol.Coerce(int), vol.Range(min=1, max=65535)
                    ),
                    vol.Optional(CONF_NAME, default=""): str,
                }
            ),
            errors=errors,
        )

    async def async_step_doors(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure controller name, enabled doors, labels, and polling."""
        assert self._selected_info is not None
        if user_input is not None:
            name = str(user_input[CONF_NAME]).strip() or self._selected_name
            options = _extract_door_options(user_input)
            return self.async_create_entry(
                title=name,
                data={
                    CONF_HOST: self._selected_info.ip,
                    CONF_PORT: self._selected_port,
                    CONF_SERIAL: self._selected_info.serial,
                    CONF_NAME: name,
                },
                options=options,
            )

        schema = _doors_schema(
            default_name=self._selected_name,
            default_enabled=self._detected_doors,
            default_door_names={},
            default_poll_interval=DEFAULT_POLL_INTERVAL,
            default_auto_sync=True,
            default_drift_threshold=DEFAULT_CLOCK_DRIFT_THRESHOLD,
            include_name=True,
        )
        return self.async_show_form(
            step_id="doors",
            data_schema=schema,
            description_placeholders={
                "host": self._selected_info.ip,
                "serial": str(self._selected_info.serial),
                "firmware": self._selected_info.firmware_version,
            },
        )

    async def _detect_doors(self, host: str, port: int, serial: int) -> list[int]:
        client = UhppoteClient(
            host=host, port=port, serial=serial, timeout=1.5, retries=1
        )
        detected = await client.detect_active_doors(sample_last=200)
        return detected or list(ALL_DOORS)


class UhppoteOptionsFlow(config_entries.OptionsFlowWithReload):
    """Edit enabled doors, door names, polling interval, and clock sync."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Present options form."""
        if user_input is not None:
            return self.async_create_entry(
                title="",
                data=_extract_door_options(user_input, allow_empty=True),
            )

        opts = self.config_entry.options
        data = self.config_entry.data
        enabled = [
            int(d)
            for d in opts.get(CONF_ENABLED_DOORS, data.get(CONF_ENABLED_DOORS, ALL_DOORS))
        ]
        raw_names = opts.get(CONF_DOOR_NAMES, data.get(CONF_DOOR_NAMES, {}))
        door_names = {int(k): str(v) for k, v in raw_names.items()}
        schema = _doors_schema(
            default_name=self.config_entry.title,
            default_enabled=enabled,
            default_door_names=door_names,
            default_poll_interval=float(
                opts.get(
                    CONF_POLL_INTERVAL,
                    data.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL),
                )
            ),
            default_auto_sync=bool(
                opts.get(CONF_AUTO_CLOCK_SYNC, data.get(CONF_AUTO_CLOCK_SYNC, True))
            ),
            default_drift_threshold=int(
                opts.get(
                    CONF_CLOCK_DRIFT_THRESHOLD,
                    data.get(
                        CONF_CLOCK_DRIFT_THRESHOLD, DEFAULT_CLOCK_DRIFT_THRESHOLD
                    ),
                )
            ),
            include_name=False,
        )
        return self.async_show_form(step_id="init", data_schema=schema)

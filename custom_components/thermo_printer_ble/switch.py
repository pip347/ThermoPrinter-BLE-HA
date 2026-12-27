"""Switch platform for the Thermo Printer BLE integration."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    CONF_AUTOCONNECT,
    DEFAULT_AUTOCONNECT,
    DOMAIN,
)
from .coordinator import ThermoPrinterRuntime


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Thermo Printer switches."""
    runtime: ThermoPrinterRuntime = entry.runtime_data
    async_add_entities(
        [ThermoPrinterAutoConnectSwitch(hass, entry, runtime)]
    )


class ThermoPrinterAutoConnectSwitch(SwitchEntity):
    """Persist the automatic BLE connection setting."""

    _attr_has_entity_name = True
    _attr_translation_key = "autoconnect"
    _attr_name = "Auto-connect"
    _attr_icon = "mdi:bluetooth-connect"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        runtime: ThermoPrinterRuntime,
    ) -> None:
        """Initialize the auto-connect switch."""
        self._hass = hass
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_autoconnect"
        self._attr_is_on = entry.options.get(
            CONF_AUTOCONNECT,
            DEFAULT_AUTOCONNECT,
        )
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, runtime.address)},
            name=runtime.name,
            manufacturer="Thermo Printer",
        )

    def _update_option(self, enabled: bool) -> None:
        """Persist and reload the auto-connect option."""
        options = dict(self._entry.options)
        options[CONF_AUTOCONNECT] = enabled
        self._attr_is_on = enabled
        self._hass.config_entries.async_update_entry(
            self._entry,
            options=options,
        )
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: object) -> None:
        """Enable automatic connection."""
        self._update_option(True)

    async def async_turn_off(self, **kwargs: object) -> None:
        """Disable automatic connection."""
        self._update_option(False)

"""Switch platform for the Thermo Printer BLE integration."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    CONF_AUTOCONNECT,
    CONF_KEEPALIVE,
    DEFAULT_AUTOCONNECT,
    DEFAULT_KEEPALIVE,
    DOMAIN,
)
from .coordinator import ThermoPrinterRuntime


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Thermo Printer switches."""
    runtime: ThermoPrinterRuntime = entry.runtime_data
    async_add_entities(
        [
            ThermoPrinterAutoConnectSwitch(hass, entry, runtime),
            ThermoPrinterKeepaliveSwitch(hass, entry, runtime),
        ]
    )


class ThermoPrinterSwitch(SwitchEntity):
    """Base persistent Thermo Printer switch."""

    _attr_has_entity_name = True

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        runtime: ThermoPrinterRuntime,
    ) -> None:
        """Initialize a Thermo Printer switch."""
        self._hass = hass
        self._entry = entry
        self._runtime = runtime
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, runtime.address)},
            name=runtime.name,
            manufacturer="Thermo Printer",
        )

    def _update_option(self, option: str, enabled: bool) -> None:
        """Persist and reload one switch option."""
        options = dict(self._entry.options)
        options[option] = enabled
        self._attr_is_on = enabled
        self._hass.config_entries.async_update_entry(
            self._entry,
            options=options,
        )
        self.async_write_ha_state()


class ThermoPrinterAutoConnectSwitch(ThermoPrinterSwitch):
    """Persist the automatic BLE connection setting."""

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
        super().__init__(hass, entry, runtime)
        self._attr_unique_id = f"{entry.entry_id}_autoconnect"
        self._attr_is_on = entry.options.get(
            CONF_AUTOCONNECT,
            DEFAULT_AUTOCONNECT,
        )

    async def async_turn_on(self, **kwargs: object) -> None:
        """Enable automatic connection."""
        self._update_option(CONF_AUTOCONNECT, True)

    async def async_turn_off(self, **kwargs: object) -> None:
        """Disable automatic connection."""
        self._update_option(CONF_AUTOCONNECT, False)


class ThermoPrinterKeepaliveSwitch(ThermoPrinterSwitch):
    """Persist the experimental keepalive setting."""

    _attr_translation_key = "keepalive"
    _attr_name = "Keep printer awake"
    _attr_icon = "mdi:timer-refresh-outline"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        runtime: ThermoPrinterRuntime,
    ) -> None:
        """Initialize the keepalive switch."""
        super().__init__(hass, entry, runtime)
        self._attr_unique_id = f"{entry.entry_id}_keepalive"
        self._attr_is_on = entry.options.get(
            CONF_KEEPALIVE,
            DEFAULT_KEEPALIVE,
        )

    async def async_turn_on(self, **kwargs: object) -> None:
        """Enable experimental keepalive writes."""
        self._update_option(CONF_KEEPALIVE, True)

    async def async_turn_off(self, **kwargs: object) -> None:
        """Disable experimental keepalive writes."""
        self._update_option(CONF_KEEPALIVE, False)

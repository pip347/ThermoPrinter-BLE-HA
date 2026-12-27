"""Switch platform for the Thermo Printer BLE integration."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DOMAIN
from .coordinator import ThermoPrinterRuntime


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Thermo Printer auto-connect switch."""
    runtime: ThermoPrinterRuntime = entry.runtime_data
    async_add_entities([ThermoPrinterAutoConnectSwitch(entry, runtime)])


class ThermoPrinterAutoConnectSwitch(SwitchEntity, RestoreEntity):
    """Control automatic printer connection attempts."""

    _attr_has_entity_name = True
    _attr_name = "Auto-connect"
    _attr_icon = "mdi:bluetooth-connect"

    def __init__(
        self,
        entry: ConfigEntry,
        runtime: ThermoPrinterRuntime,
    ) -> None:
        """Initialize the switch."""
        self._runtime = runtime
        self._attr_is_on = False
        self._attr_unique_id = f"{entry.entry_id}_auto_connect"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, runtime.address)},
            name=runtime.name,
            manufacturer="Thermo Printer",
        )

    async def async_added_to_hass(self) -> None:
        """Restore and apply the previous switch state."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        self._attr_is_on = last_state is not None and last_state.state == STATE_ON
        await self._runtime.async_set_auto_connect(self._attr_is_on)
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs) -> None:
        """Enable automatic connection attempts."""
        await self._runtime.async_set_auto_connect(True)
        self._attr_is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs) -> None:
        """Disable automatic connection attempts."""
        await self._runtime.async_set_auto_connect(False)
        self._attr_is_on = False
        self.async_write_ha_state()

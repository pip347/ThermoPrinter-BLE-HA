"""Text entity platform for the Thermo Printer BLE integration."""

from __future__ import annotations

from homeassistant.components.text import TextEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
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
    """Set up the Thermo Printer text input entity."""
    runtime: ThermoPrinterRuntime = entry.runtime_data
    async_add_entities([ThermoPrinterTextEntity(entry, runtime)])


class ThermoPrinterTextEntity(TextEntity, RestoreEntity):
    """Text to render and print."""

    _attr_has_entity_name = True
    _attr_name = "Text to print"
    _attr_icon = "mdi:form-textbox"
    _attr_native_max = 4096

    def __init__(
        self,
        entry: ConfigEntry,
        runtime: ThermoPrinterRuntime,
    ) -> None:
        """Initialize the text entity."""
        self._runtime = runtime
        self._attr_native_value = runtime.text_to_print
        self._attr_unique_id = f"{entry.entry_id}_text_to_print"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, runtime.address)},
            name=runtime.name,
            manufacturer="Thermo Printer",
        )

    async def async_added_to_hass(self) -> None:
        """Restore the previously entered text."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state not in (
            STATE_UNKNOWN,
            STATE_UNAVAILABLE,
        ):
            await self._runtime.async_set_text_to_print(last_state.state)
            self._attr_native_value = last_state.state
            self.async_write_ha_state()

    async def async_set_value(self, value: str) -> None:
        """Store text entered in Home Assistant."""
        await self._runtime.async_set_text_to_print(value)
        self._attr_native_value = value
        self.async_write_ha_state()

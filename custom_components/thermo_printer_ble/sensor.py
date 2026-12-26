"""Sensor platform for the Thermo Printer BLE integration."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import ThermoPrinterRuntime


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Thermo Printer sensors."""
    async_add_entities([ThermoPrinterStatusSensor(entry, entry.runtime_data)])


class ThermoPrinterStatusSensor(SensorEntity):
    """Status of the Thermo Printer."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_icon = "mdi:printer-thermal"
    _attr_name = "Status"

    def __init__(
        self,
        entry: ConfigEntry,
        runtime: ThermoPrinterRuntime,
    ) -> None:
        """Initialize the status sensor."""
        self._runtime = runtime
        self._attr_unique_id = f"{entry.entry_id}_status"
        self._attr_native_value = runtime.status
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, runtime.address)},
            name=runtime.name,
            manufacturer="Thermo Printer",
        )

    async def async_added_to_hass(self) -> None:
        """Subscribe to printer status updates."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self._runtime.add_status_listener(self._handle_status_update)
        )

    def _handle_status_update(self, status: str) -> None:
        """Update the Home Assistant sensor state."""
        self._attr_native_value = status
        self.async_write_ha_state()

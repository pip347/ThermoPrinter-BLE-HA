"""Button platform for the Thermo Printer BLE integration."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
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
    """Set up Thermo Printer buttons."""
    runtime: ThermoPrinterRuntime = entry.runtime_data
    async_add_entities(
        [
            ThermoPrinterTestPageButton(entry, runtime),
            ThermoPrinterReplayButton(entry, runtime),
        ]
    )


class ThermoPrinterBaseButton(ButtonEntity):
    """Base button entity for Thermo Printer."""

    _attr_has_entity_name = True

    def __init__(
        self,
        entry: ConfigEntry,
        runtime: ThermoPrinterRuntime,
    ) -> None:
        """Initialize the button."""
        self._runtime = runtime
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, runtime.address)},
            name=runtime.name,
            manufacturer="Thermo Printer",
        )


class ThermoPrinterTestPageButton(ThermoPrinterBaseButton):
    """Print a synthetic 424x140 test page."""

    _attr_name = "Print test page"
    _attr_icon = "mdi:file-document-outline"

    def __init__(
        self,
        entry: ConfigEntry,
        runtime: ThermoPrinterRuntime,
    ) -> None:
        """Initialize the test-page button."""
        super().__init__(entry, runtime)
        self._attr_unique_id = f"{entry.entry_id}_print_test_page"

    async def async_press(self) -> None:
        """Print the test page."""
        await self._runtime.async_print_test_page()


class ThermoPrinterReplayButton(ThermoPrinterBaseButton):
    """Replay the bundled captured print job."""

    _attr_name = "Replay captured job"
    _attr_icon = "mdi:replay"

    def __init__(
        self,
        entry: ConfigEntry,
        runtime: ThermoPrinterRuntime,
    ) -> None:
        """Initialize the replay button."""
        super().__init__(entry, runtime)
        self._attr_unique_id = f"{entry.entry_id}_replay_capture"

    async def async_press(self) -> None:
        """Replay the captured job."""
        await self._runtime.async_print_capture_replay()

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
            ThermoPrinterConnectButton(entry, runtime),
            ThermoPrinterDisconnectButton(entry, runtime),
            ThermoPrinterPrintTextButton(entry, runtime),
            ThermoPrinterTestPageButton(entry, runtime),
            ThermoPrinterDiagnosticButton(entry, runtime),
            ThermoPrinterBlankButton(entry, runtime),
            ThermoPrinterBlankDensityButton(entry, runtime),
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


class ThermoPrinterPrintTextButton(ThermoPrinterBaseButton):
    """Print the text currently entered in Home Assistant."""

    _attr_name = "Print text"
    _attr_icon = "mdi:printer-pos"

    def __init__(
        self,
        entry: ConfigEntry,
        runtime: ThermoPrinterRuntime,
    ) -> None:
        """Initialize the print-text button."""
        super().__init__(entry, runtime)
        self._attr_unique_id = f"{entry.entry_id}_print_text"

    async def async_press(self) -> None:
        """Render and print the text entity value."""
        await self._runtime.async_print_stored_text()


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


class ThermoPrinterDiagnosticButton(ThermoPrinterBaseButton):
    """Print a right-edge raster diagnostic page."""

    _attr_name = "Print diagnostic page"
    _attr_icon = "mdi:ruler-square"

    def __init__(
        self,
        entry: ConfigEntry,
        runtime: ThermoPrinterRuntime,
    ) -> None:
        """Initialize the diagnostic-page button."""
        super().__init__(entry, runtime)
        self._attr_unique_id = f"{entry.entry_id}_print_diagnostic_page"

    async def async_press(self) -> None:
        """Print the edge-marked diagnostic raster."""
        await self._runtime.async_print_diagnostic_page()


class ThermoPrinterBlankButton(ThermoPrinterBaseButton):
    """Print a 424x140 blank raster page."""

    _attr_name = "Print blank page"
    _attr_icon = "mdi:crop-free"

    def __init__(
        self,
        entry: ConfigEntry,
        runtime: ThermoPrinterRuntime,
    ) -> None:
        """Initialize the blank-page button."""
        super().__init__(entry, runtime)
        self._attr_unique_id = f"{entry.entry_id}_print_blank_page"

    async def async_press(self) -> None:
        """Print a raster containing no set dots."""
        await self._runtime.async_print_blank_page()


class ThermoPrinterBlankDensityButton(ThermoPrinterBaseButton):
    """Print a blank page with the optional 0x5A0C07 density command."""

    _attr_name = "Print blank density test"
    _attr_icon = "mdi:contrast-box"

    def __init__(
        self,
        entry: ConfigEntry,
        runtime: ThermoPrinterRuntime,
    ) -> None:
        """Initialize the blank-density test button."""
        super().__init__(entry, runtime)
        self._attr_unique_id = f"{entry.entry_id}_print_blank_density_test"

    async def async_press(self) -> None:
        """Print a blank raster after sending 0x5A0C07."""
        await self._runtime.async_print_blank_density_test()


class ThermoPrinterConnectButton(ThermoPrinterBaseButton):
    """Connect to the printer."""

    _attr_name = "Connect"
    _attr_icon = "mdi:bluetooth-connect"

    def __init__(
        self,
        entry: ConfigEntry,
        runtime: ThermoPrinterRuntime,
    ) -> None:
        """Initialize the connect button."""
        super().__init__(entry, runtime)
        self._attr_unique_id = f"{entry.entry_id}_connect"

    async def async_press(self) -> None:
        """Connect and subscribe to printer notifications."""
        await self._runtime.async_connect()


class ThermoPrinterDisconnectButton(ThermoPrinterBaseButton):
    """Disconnect from the printer."""

    _attr_name = "Disconnect"
    _attr_icon = "mdi:bluetooth-off"

    def __init__(
        self,
        entry: ConfigEntry,
        runtime: ThermoPrinterRuntime,
    ) -> None:
        """Initialize the disconnect button."""
        super().__init__(entry, runtime)
        self._attr_unique_id = f"{entry.entry_id}_disconnect"

    async def async_press(self) -> None:
        """Disconnect from the printer."""
        await self._runtime.async_disconnect()

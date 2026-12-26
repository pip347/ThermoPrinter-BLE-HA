"""The Thermo Printer BLE Home Assistant integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv

from .const import (
    CONF_AUTOCONNECT,
    CONF_KEEPALIVE,
    CONF_NAME,
    DEFAULT_AUTOCONNECT,
    DEFAULT_KEEPALIVE,
    DEFAULT_NAME,
    DOMAIN,
)
from .coordinator import ThermoPrinterRuntime
from .services import async_setup_services

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS = (
    Platform.SENSOR,
    Platform.BUTTON,
    Platform.TEXT,
    Platform.SWITCH,
)


ThermoPrinterConfigEntry = ConfigEntry[ThermoPrinterRuntime]


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the Thermo Printer integration."""
    async_setup_services(hass)
    return True


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ThermoPrinterConfigEntry,
) -> bool:
    """Set up Thermo Printer from a config entry."""
    address = entry.data[CONF_ADDRESS]
    name = entry.data.get(CONF_NAME, DEFAULT_NAME)
    runtime = ThermoPrinterRuntime(
        hass,
        address,
        name,
        autoconnect=entry.options.get(CONF_AUTOCONNECT, DEFAULT_AUTOCONNECT),
        keepalive=entry.options.get(CONF_KEEPALIVE, DEFAULT_KEEPALIVE),
    )
    entry.runtime_data = runtime

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    runtime.async_start_background_tasks()
    return True


async def _async_update_listener(
    hass: HomeAssistant,
    entry: ThermoPrinterConfigEntry,
) -> None:
    """Reload the entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(
    hass: HomeAssistant,
    entry: ThermoPrinterConfigEntry,
) -> bool:
    """Unload a Thermo Printer config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_disconnect()
    return unloaded

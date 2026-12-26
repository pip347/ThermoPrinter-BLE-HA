"""Actions for the Thermo Printer BLE integration."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN
from .coordinator import ThermoPrinterRuntime

ATTR_ENTRY_ID = "entry_id"
ATTR_TEXT = "text"

ENTRY_TEXT_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTRY_ID): cv.string,
        vol.Required(ATTR_TEXT): cv.string,
    }
)

ENTRY_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTRY_ID): cv.string,
    }
)


def _get_runtime(hass: HomeAssistant, call: ServiceCall) -> ThermoPrinterRuntime:
    """Resolve the runtime for a config-entry action."""
    entry_id = call.data[ATTR_ENTRY_ID]
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN:
        raise ServiceValidationError(
            "The Thermo Printer config entry does not exist",
            translation_domain=DOMAIN,
            translation_key="entry_not_found",
        )
    return entry.runtime_data


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register Thermo Printer actions."""

    async def async_print_text(call: ServiceCall) -> None:
        """Render and print text."""
        runtime = _get_runtime(hass, call)
        await runtime.async_print_text(call.data[ATTR_TEXT])

    async def async_print_test_page(call: ServiceCall) -> None:
        """Print a layout test page."""
        runtime = _get_runtime(hass, call)
        await runtime.async_print_test_page()

    async def async_print_diagnostic_page(call: ServiceCall) -> None:
        """Print a right-edge raster diagnostic page."""
        runtime = _get_runtime(hass, call)
        await runtime.async_print_diagnostic_page()

    async def async_print_blank_page(call: ServiceCall) -> None:
        """Print a zero-payload 424x140 blank page."""
        runtime = _get_runtime(hass, call)
        await runtime.async_print_blank_page()

    async def async_print_blank_density_test(call: ServiceCall) -> None:
        """Print a blank page with the optional 0x5A0C07 density command."""
        runtime = _get_runtime(hass, call)
        await runtime.async_print_blank_density_test()

    async def async_print_capture_replay(call: ServiceCall) -> None:
        """Replay the bundled captured print job."""
        runtime = _get_runtime(hass, call)
        await runtime.async_print_capture_replay()

    hass.services.async_register(
        DOMAIN,
        "print_text",
        async_print_text,
        schema=ENTRY_TEXT_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        "print_test_page",
        async_print_test_page,
        schema=ENTRY_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        "print_diagnostic_page",
        async_print_diagnostic_page,
        schema=ENTRY_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        "print_blank_page",
        async_print_blank_page,
        schema=ENTRY_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        "print_blank_density_test",
        async_print_blank_density_test,
        schema=ENTRY_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        "replay_capture",
        async_print_capture_replay,
        schema=ENTRY_SCHEMA,
    )

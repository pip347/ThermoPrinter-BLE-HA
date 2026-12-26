"""BLE client and print coordinator for the Thermo Printer."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from pathlib import Path

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from bleak_retry_connector import (
    BleakClientWithServiceCache,
    establish_connection,
)

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant

from .const import (
    CHAR_NOTIFY_UUID,
    CHAR_WRITE_UUID,
    DENSITY_TEST_FRAME,
    LINE_INTERVAL_SECONDS,
    LINE_PAUSE_SECONDS,
    LINE_ACK_SECONDS,
    CHUNK_COOLDOWN_SECONDS,
)
from .protocol import (
    HANDSHAKE_A_FRAME,
    HANDSHAKE_B_FRAME,
    INIT_FRAME,
    build_layout_test_rows,
    build_diagnostic_rows,
    build_blank_rows,
    build_job,
    build_layout_rows,
    build_text_rows,
    extract_capture_job,
    split_raster_rows,
)

_LOGGER = logging.getLogger(__name__)


class ThermoPrinterRuntime:
    """Manage the printer BLE connection and print jobs."""

    def __init__(
        self,
        hass: HomeAssistant,
        address: str,
        name: str,
    ) -> None:
        """Initialize runtime state."""
        self.hass = hass
        self.address = address
        self.name = name
        self.status = "UNKNOWN"
        self.connected = False
        self._client: BleakClient | None = None
        self._lock = asyncio.Lock()
        self._notification_text = ""
        self._notification_event = asyncio.Event()
        self._notify_started = False
        self._pause_requested = False
        self._status_listeners: list[Callable[[str], None]] = []
        self._text_to_print = ""

    @property
    def text_to_print(self) -> str:
        """Text currently selected for printing."""
        return self._text_to_print

    async def async_set_text_to_print(self, text: str) -> None:
        """Store text selected by the Home Assistant text entity."""
        self._text_to_print = text

    def add_status_listener(self, listener: Callable[[str], None]) -> Callable[[], None]:
        """Subscribe to status changes."""
        self._status_listeners.append(listener)

        def remove_listener() -> None:
            if listener in self._status_listeners:
                self._status_listeners.remove(listener)

        return remove_listener

    def _publish_status(self, status: str) -> None:
        """Publish status to sensors and loggers."""
        self.status = status
        for listener in list(self._status_listeners):
            listener(status)

    def _notification_handler(self, _characteristic: object, data: bytearray) -> None:
        """Handle FFE2 status notifications."""
        status = bytes(data).hex().upper()
        if status.startswith("5A07"):
            self._pause_requested = True
            _LOGGER.warning(
                "Thermo Printer requested backpressure pause: %s",
                status,
            )
        elif status.startswith("5A06"):
            _LOGGER.warning(
                "Thermo Printer reported raster completion: %s",
                status,
            )
        self._notification_text = status
        self._notification_event.set()
        self.hass.loop.call_soon_threadsafe(self._publish_status, status)
        _LOGGER.debug("FFE2 notification: %s", status)

    def _take_pause_request(self) -> bool:
        """Consume a latched printer backpressure pause notification."""
        if not self._pause_requested:
            return False
        self._pause_requested = False
        if self._notification_text.startswith("5A07"):
            self._notification_text = ""
        return True

    async def _ensure_connection(self) -> BleakClient:
        """Get or establish a robust BLE connection."""
        if self._client is not None and self._client.is_connected:
            return self._client

        ble_device: BLEDevice | None = bluetooth.async_ble_device_from_address(
            self.hass,
            self.address,
            connectable=True,
        )
        if ble_device is None:
            raise ConnectionError(
                f"Printer {self.address} is not currently reachable by a connectable adapter"
            )

        self._publish_status("CONNECTING")
        client = await establish_connection(
            BleakClientWithServiceCache,
            ble_device,
            name=self.name,
            disconnected_callback=self._disconnected_callback,
            max_attempts=5,
            timeout=30.0,
            use_services_cache=True,
        )
        self._client = client
        self.connected = True
        self._publish_status("CONNECTED")
        return client

    def _disconnected_callback(self, _client: BleakClient) -> None:
        """Handle unexpected BLE disconnection."""
        self.connected = False
        self.hass.loop.call_soon_threadsafe(self._publish_status, "DISCONNECTED")

    async def async_connect(self) -> None:
        """Connect and subscribe to printer notifications."""
        async with self._lock:
            client = await self._ensure_connection()
            if not self._notify_started:
                await client.start_notify(
                    CHAR_NOTIFY_UUID,
                    self._notification_handler,
                )
                self._notify_started = True
            self._publish_status("CONNECTED")

    async def async_disconnect(self) -> None:
        """Disconnect from the printer."""
        async with self._lock:
            if self._client is not None:
                if self._client.is_connected:
                    if self._notify_started:
                        await self._client.stop_notify(CHAR_NOTIFY_UUID)
                        self._notify_started = False
                    await self._client.disconnect()
            self._client = None
            self.connected = False
            self._publish_status("DISCONNECTED")

    async def _wait_for_notification(
        self,
        prefix: str,
        timeout: float,
    ) -> bool:
        """Wait until a notification prefix is observed."""
        if self._notification_text.startswith(prefix):
            return True

        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            self._notification_event.clear()
            if self._notification_text.startswith(prefix):
                return True
            try:
                await asyncio.wait_for(self._notification_event.wait(), timeout=0.2)
            except TimeoutError:
                pass
        return self._notification_text.startswith(prefix)

    async def async_print_rows(
        self,
        rows: list[bytes],
        density_frame: bytes | None = None,
    ) -> None:
        """Frame 48-byte raster rows and print them."""
        chunks = split_raster_rows(rows)
        for chunk_index, chunk in enumerate(chunks):
            start_frame, line_frames, end_frame = build_job(chunk)
            await self._async_send_job(
                start_frame,
                line_frames,
                end_frame,
                density_frame=density_frame if chunk_index == 0 else None,
            )
            if chunk_index + 1 < len(chunks):
                await asyncio.sleep(CHUNK_COOLDOWN_SECONDS)

    async def _async_send_job(
        self,
        start_frame: bytes,
        line_frames: list[bytes],
        end_frame: bytes,
        line_delays: list[float] | None = None,
        density_frame: bytes | None = None,
    ) -> None:
        """Run the established print handshake and send a framed job."""
        async with self._lock:
            client = await self._ensure_connection()
            if not self._notify_started:
                await client.start_notify(
                    CHAR_NOTIFY_UUID,
                    self._notification_handler,
                )
                self._notify_started = True
            self._notification_text = ""
            self._pause_requested = False
            self._publish_status("BUSY")

            try:
                await client.write_gatt_char(
                    CHAR_WRITE_UUID,
                    INIT_FRAME,
                    response=False,
                )
                init_received = await self._wait_for_notification("5A01", 3.0)
                if not init_received:
                    _LOGGER.warning("No 5A01 response; continuing once")

                await client.write_gatt_char(
                    CHAR_WRITE_UUID,
                    HANDSHAKE_A_FRAME,
                    response=False,
                )
                a_received = await self._wait_for_notification("5A0A", 3.0)
                if not a_received:
                    _LOGGER.warning("No 5A0A response; continuing once")

                await client.write_gatt_char(
                    CHAR_WRITE_UUID,
                    HANDSHAKE_B_FRAME,
                    response=False,
                )
                b_received = await self._wait_for_notification("5A0B", 3.0)
                if not b_received:
                    _LOGGER.warning(
                        "No 5A0B response; waiting captured B-to-START interval"
                    )
                    await asyncio.sleep(42.225)

                if density_frame is not None:
                    await client.write_gatt_char(
                        CHAR_WRITE_UUID,
                        density_frame,
                        response=False,
                    )

                await client.write_gatt_char(
                    CHAR_WRITE_UUID,
                    start_frame,
                    response=False,
                )

                loop = asyncio.get_running_loop()
                next_write = loop.time()
                for index, line_frame in enumerate(line_frames):
                    if self._take_pause_request():
                        _LOGGER.debug(
                            "Printer requested a backpressure pause at line %d",
                            index,
                        )
                        await asyncio.sleep(LINE_PAUSE_SECONDS)
                        next_write = loop.time()

                    self._notification_text = ""
                    self._notification_event.clear()
                    await client.write_gatt_char(
                        CHAR_WRITE_UUID,
                        line_frame,
                        response=False,
                    )
                    await self._wait_for_notification("5A02", LINE_ACK_SECONDS)
                    if self._take_pause_request():
                        _LOGGER.debug(
                            "Printer requested a post-write pause at line %d",
                            index,
                        )
                        await asyncio.sleep(LINE_PAUSE_SECONDS)
                        next_write = loop.time()

                    if line_delays is not None:
                        if index + 1 < len(line_delays):
                            await asyncio.sleep(line_delays[index + 1])
                    else:
                        # Deadline pacing keeps slow BLE writes from adding up.
                        next_write += LINE_INTERVAL_SECONDS
                        await asyncio.sleep(max(0.0, next_write - loop.time()))

                completion_received = await self._wait_for_notification("5A06", 30.0)
                if not completion_received:
                    _LOGGER.warning(
                        "Thermo Printer did not report 5A06 completion; "
                        "printed line frames=%d",
                        len(line_frames),
                    )
                await client.write_gatt_char(
                    CHAR_WRITE_UUID,
                    end_frame,
                    response=False,
                )
                await asyncio.sleep(0.5)

                self._publish_status(
                    "DONE" if completion_received else "PRINT_TIMEOUT"
                )
            except Exception:
                _LOGGER.exception("Thermo Printer BLE print failed")
                self._publish_status("ERROR")
                raise
            finally:
                if self._notify_started:
                    await client.stop_notify(CHAR_NOTIFY_UUID)
                    self._notify_started = False

    async def async_print_text(
        self,
        text: str | None = None,
        sections: list[dict[str, str]] | None = None,
    ) -> None:
        """Render plain text or a structured layout and print it."""
        if sections is not None:
            await self.async_print_rows(build_layout_rows(sections))
        else:
            await self.async_print_rows(build_text_rows(text or ""))

    async def async_print_stored_text(self) -> None:
        """Render and print the text currently set in Home Assistant."""
        await self.async_print_text(self._text_to_print)

    async def async_print_test_page(self) -> None:
        """Print a synthetic 384x140 layout test page."""
        await self.async_print_rows(build_layout_test_rows())

    async def async_print_diagnostic_page(self) -> None:
        """Print a synthetic edge-marked raster diagnostic page."""
        await self.async_print_rows(build_diagnostic_rows())

    async def async_print_blank_page(self) -> None:
        """Print a zero-payload 384x140 raster blank page."""
        await self.async_print_rows(build_blank_rows())

    async def async_print_blank_density_test(self) -> None:
        """Print a blank page with the optional 0x5A0C07 density command."""
        await self.async_print_rows(
            build_blank_rows(),
            density_frame=DENSITY_TEST_FRAME,
        )

    async def async_print_capture_replay(self) -> None:
        """Replay the bundled BTSnoop HCI print job."""
        capture_path = Path(__file__).resolve().parent / "captures" / "btsnoop_hci.log"
        if not capture_path.is_file():
            raise FileNotFoundError(
                "Bundled BTSnoop capture is missing. Reinstall the integration."
            )

        (
            _init,
            _handshake_a,
            _handshake_b,
            start,
            line_packets,
            end,
            line_delays,
        ) = extract_capture_job(capture_path)
        await self._async_send_job(
            start,
            line_packets,
            end,
            line_delays=line_delays,
        )

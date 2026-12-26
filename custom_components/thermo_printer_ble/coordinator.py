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
    TEXT_PRINT_DENSITY_FRAMES,
    TEXT_PRINT_END_FRAME,
    TEXT_PRINT_START_FRAME,
)
from .protocol import (
    HANDSHAKE_A_FRAME,
    HANDSHAKE_B_FRAME,
    INIT_FRAME,
    build_line_frame,
    build_layout_test_rows,
    build_diagnostic_rows,
    build_blank_rows,
    build_end_frame,
    build_start_frame,
    build_text_rows,
    clip_raster_row,
    extract_capture_job,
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
        self._notification_text = status
        self._notification_event.set()
        self.hass.loop.call_soon_threadsafe(self._publish_status, status)
        _LOGGER.debug("FFE2 notification: %s", status)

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
        line_delays: list[float] | None = None,
        density_frame: bytes | None = None,
        density_frames: tuple[bytes, ...] | None = None,
        start_frame: bytes | None = None,
        end_frame: bytes | None = None,
    ) -> None:
        """Run the established print handshake and send a raster job."""
        if not 0 < len(rows) <= 0xFFFF:
            raise ValueError("A print job must contain 1 to 65535 raster rows")
        if any(len(row) != 53 for row in rows):
            raise ValueError("Each raster row must contain 53 bytes")
        rows = [clip_raster_row(row) for row in rows]
        if density_frame is not None:
            if density_frame != DENSITY_TEST_FRAME:
                raise ValueError("Unsupported density test frame")
            density_frames = (density_frame,)
        if density_frames is not None:
            for frame in density_frames:
                if len(frame) != 3 or not frame.startswith(b"\x5A\x0C"):
                    raise ValueError("Invalid printer density frame")
        if start_frame is None:
            start_frame = build_start_frame(len(rows))
        if end_frame is None:
            end_frame = build_end_frame(len(rows))
        if len(start_frame) != 12 or not start_frame.startswith(b"\x5A\x04"):
            raise ValueError("Invalid printer start frame")
        if len(end_frame) != 12 or not end_frame.startswith(b"\x5A\x04"):
            raise ValueError("Invalid printer end frame")
        if int.from_bytes(start_frame[2:4], "big") != len(rows):
            raise ValueError("Start-frame raster height does not match the raster")
        if int.from_bytes(end_frame[2:4], "big") != len(rows):
            raise ValueError("End-frame raster height does not match the raster")

        async with self._lock:
            client = await self._ensure_connection()
            if not self._notify_started:
                await client.start_notify(
                    CHAR_NOTIFY_UUID,
                    self._notification_handler,
                )
                self._notify_started = True
            self._notification_text = ""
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

                if density_frames is not None:
                    for density_index, frame in enumerate(density_frames):
                        await client.write_gatt_char(
                            CHAR_WRITE_UUID,
                            frame,
                            response=False,
                        )
                        if density_index + 1 < len(density_frames):
                            await asyncio.sleep(0.190)

                await client.write_gatt_char(
                    CHAR_WRITE_UUID,
                    start_frame,
                    response=False,
                )

                for index, payload in enumerate(rows):
                    if self._notification_text.startswith("5A07"):
                        await asyncio.sleep(0.590)
                        self._notification_text = ""

                    await client.write_gatt_char(
                        CHAR_WRITE_UUID,
                        build_line_frame(index, payload),
                        response=False,
                    )

                    if line_delays is not None:
                        if index + 1 < len(line_delays):
                            await asyncio.sleep(line_delays[index + 1])
                    else:
                        await asyncio.sleep(0.050)

                completion_received = await self._wait_for_notification("5A06", 30.0)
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

    async def async_print_text(self, text: str) -> None:
        """Render text and print it."""
        await self.async_print_rows(
            build_text_rows(text),
            density_frames=TEXT_PRINT_DENSITY_FRAMES,
            start_frame=TEXT_PRINT_START_FRAME,
            end_frame=TEXT_PRINT_END_FRAME,
        )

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
        rows = [packet[3:56] for packet in line_packets]
        await self.async_print_rows(
            rows,
            line_delays=line_delays,
            start_frame=start,
            end_frame=end,
        )

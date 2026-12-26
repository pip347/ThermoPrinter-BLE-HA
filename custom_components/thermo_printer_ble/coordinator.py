"""BLE client and print coordinator for the Thermo Printer."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine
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
    MAX_STALLED_RESENDS,
    PRINT_IDLE_TIMEOUT_SECONDS,
    PRINTER_FULL_TIMEOUT_SECONDS,
    KEEPALIVE_INTERVAL_SECONDS,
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
    build_keepalive_frame,
)

_LOGGER = logging.getLogger(__name__)


class ThermoPrinterRuntime:
    """Manage the printer BLE connection and print jobs."""

    def __init__(
        self,
        hass: HomeAssistant,
        address: str,
        name: str,
        autoconnect: bool = False,
        keepalive: bool = False,
        keepalive_interval: float = KEEPALIVE_INTERVAL_SECONDS,
    ) -> None:
        """Initialize runtime state."""
        self.hass = hass
        self.address = address
        self.name = name
        self._autoconnect = autoconnect
        self._keepalive = keepalive
        self._keepalive_interval = keepalive_interval
        self.status = "UNKNOWN"
        self.connected = False
        self._client: BleakClient | None = None
        self._lock = asyncio.Lock()
        self._auto_connect_task: asyncio.Task[None] | None = None
        self._keepalive_task: asyncio.Task[None] | None = None
        self._keepalive_event = asyncio.Event()
        self._auto_reconnect_suppressed = False
        self._notification_text = ""
        self._notification_event = asyncio.Event()
        self._notify_started = False
        self._pause_requested = False
        self._printer_full = False
        self._resend_from: int | None = None
        self._print_completed = False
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

    def _create_task(
        self,
        coroutine: Coroutine[object, object, None],
    ) -> asyncio.Task[None]:
        """Create a task tracked by Home Assistant."""
        return self.hass.async_create_task(coroutine)

    def _start_auto_connect_loop(self) -> None:
        """Start one auto-reconnect loop if it is not already running."""
        if (
            not self._autoconnect
            or self._auto_reconnect_suppressed
            or (
                self._auto_connect_task is not None
                and not self._auto_connect_task.done()
            )
        ):
            return
        self._auto_connect_task = self._create_task(self._auto_connect_loop())

    def _start_keepalive_loop(self) -> None:
        """Start one keepalive loop if it is not already running."""
        if (
            not self._keepalive
            or (
                self._keepalive_task is not None
                and not self._keepalive_task.done()
            )
        ):
            return
        self._keepalive_task = self._create_task(self._keepalive_loop())

    def async_start_background_tasks(self) -> None:
        """Start persisted connection and keepalive behavior after setup."""
        self._auto_reconnect_suppressed = False
        self._start_auto_connect_loop()
        self._start_keepalive_loop()

    async def _auto_connect_loop(self) -> None:
        """Retry connection until it succeeds or auto-connect is suppressed."""
        retry_delay = 5.0
        try:
            while self._autoconnect and not self._auto_reconnect_suppressed:
                if self.connected:
                    await asyncio.sleep(5.0)
                    continue

                try:
                    await self.async_connect()
                    retry_delay = 5.0
                except asyncio.CancelledError:
                    raise
                except Exception:
                    _LOGGER.warning(
                        "Unable to auto-connect to Thermo Printer %s",
                        self.address,
                        exc_info=True,
                    )
                    self._publish_status("DISCONNECTED")
                    await asyncio.sleep(retry_delay)
                    retry_delay = min(retry_delay * 2, 60.0)
        finally:
            if self._auto_connect_task is asyncio.current_task():
                self._auto_connect_task = None

    async def _keepalive_loop(self) -> None:
        """Periodically write an opt-in zero-payload line frame."""
        try:
            while self._keepalive:
                self._keepalive_event.clear()
                try:
                    await self.async_send_keepalive()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    _LOGGER.warning(
                        "Thermo Printer keepalive failed",
                        exc_info=True,
                    )
                try:
                    await asyncio.wait_for(
                        self._keepalive_event.wait(),
                        timeout=self._keepalive_interval,
                    )
                except TimeoutError:
                    pass
        finally:
            if self._keepalive_task is asyncio.current_task():
                self._keepalive_task = None

    async def async_send_keepalive(self) -> None:
        """Send one zero-payload line frame while keeping the GATT session."""
        if not self._keepalive:
            return

        async with self._lock:
            if (
                not self.connected
                or self._client is None
                or not self._client.is_connected
            ):
                return
            client = self._client
            if not self._notify_started:
                await client.start_notify(
                    CHAR_NOTIFY_UUID,
                    self._notification_handler,
                )
                self._notify_started = True
            await client.write_gatt_char(
                CHAR_WRITE_UUID,
                build_keepalive_frame(),
                response=False,
            )

    async def async_stop_background_tasks(self) -> None:
        """Cancel connection retry and keepalive tasks."""
        tasks = [
            task
            for task in (self._auto_connect_task, self._keepalive_task)
            if task is not None and not task.done()
        ]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._auto_connect_task = None
        self._keepalive_task = None

    def _publish_status(self, status: str) -> None:
        """Publish status to sensors and loggers."""
        self.status = status
        for listener in list(self._status_listeners):
            listener(status)

    def _notification_handler(self, _characteristic: object, data: bytearray) -> None:
        """Handle FFE2 status notifications."""
        status = bytes(data).hex().upper()
        # Flow control is latched: a later 5A02 status must not overwrite it.
        if status.startswith("5A05") and len(data) >= 4:
            self._resend_from = int.from_bytes(data[2:4], "big")
            self._printer_full = False
        elif status.startswith("5A06"):
            self._print_completed = True
        elif status.startswith("5A07"):
            self._pause_requested = True
        elif status.startswith("5A08"):
            self._printer_full = True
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
        self._auto_reconnect_suppressed = False
        if self._keepalive:
            self._keepalive_event.set()
        self._publish_status("CONNECTED")
        return client

    def _disconnected_callback(self, _client: BleakClient) -> None:
        """Handle unexpected BLE disconnection."""
        self.connected = False
        self.hass.loop.call_soon_threadsafe(self._publish_status, "DISCONNECTED")
        if self._autoconnect and not self._auto_reconnect_suppressed:
            self.hass.loop.call_soon_threadsafe(self._start_auto_connect_loop)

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
            self._start_auto_connect_loop()
            self._start_keepalive_loop()

    async def async_disconnect(self) -> None:
        """Disconnect from the printer."""
        self._auto_reconnect_suppressed = True
        await self.async_stop_background_tasks()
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

    async def _async_stream_lines(
        self,
        client: BleakClient,
        line_frames: list[bytes],
        line_delays: list[float] | None,
    ) -> bool:
        """Send line frames, resending on request, until the printer completes."""
        loop = asyncio.get_running_loop()
        next_write = loop.time()
        idle_deadline = next_write + PRINT_IDLE_TIMEOUT_SECONDS
        full_deadline: float | None = None
        last_resend = -1
        stalled_resends = 0
        index = 0

        while not self._print_completed:
            if self._resend_from is not None:
                index, self._resend_from = self._resend_from, None
                stalled_resends = stalled_resends + 1 if index <= last_resend else 0
                if stalled_resends >= MAX_STALLED_RESENDS:
                    break
                last_resend = index
                _LOGGER.debug("Printer requested a resend from line %d", index)
                next_write = loop.time()
                idle_deadline = next_write + PRINT_IDLE_TIMEOUT_SECONDS

            if self._take_pause_request():
                _LOGGER.debug(
                    "Printer requested a backpressure pause at line %d",
                    index,
                )
                await asyncio.sleep(LINE_PAUSE_SECONDS)
                next_write = loop.time()
                continue

            if not self._printer_full:
                full_deadline = None
            elif full_deadline is None:
                full_deadline = loop.time() + PRINTER_FULL_TIMEOUT_SECONDS

            if full_deadline is not None or index >= len(line_frames):
                wait_until = full_deadline or idle_deadline
                self._notification_event.clear()
                try:
                    await asyncio.wait_for(
                        self._notification_event.wait(),
                        timeout=max(0.0, wait_until - loop.time()),
                    )
                except TimeoutError:
                    if full_deadline is None:
                        break
                    # Resume; the printer asks again for anything it drops.
                    self._printer_full = False
                next_write = loop.time()
                continue

            await client.write_gatt_char(
                CHAR_WRITE_UUID,
                line_frames[index],
                response=False,
            )
            index += 1
            idle_deadline = loop.time() + PRINT_IDLE_TIMEOUT_SECONDS

            if line_delays is not None:
                if index < len(line_delays):
                    await asyncio.sleep(line_delays[index])
            else:
                # Deadline pacing keeps slow BLE writes from adding up.
                next_write += LINE_INTERVAL_SECONDS
                await asyncio.sleep(max(0.0, next_write - loop.time()))

        if not self._print_completed:
            _LOGGER.warning(
                "Printer did not confirm completion; stopped at line %d of %d",
                index,
                len(line_frames),
            )
        return self._print_completed

    async def async_print_rows(
        self,
        rows: list[bytes],
        density_frame: bytes | None = None,
    ) -> None:
        """Frame 48-byte raster rows and print them."""
        start_frame, line_frames, end_frame = build_job(rows)
        await self._async_send_job(
            start_frame,
            line_frames,
            end_frame,
            density_frame=density_frame,
        )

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

                self._printer_full = False
                self._resend_from = None
                self._print_completed = False
                await client.write_gatt_char(
                    CHAR_WRITE_UUID,
                    start_frame,
                    response=False,
                )

                completion_received = await self._async_stream_lines(
                    client,
                    line_frames,
                    line_delays,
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

"""Constants for the Thermo Printer BLE integration."""

DOMAIN = "thermo_printer_ble"

CONF_ADDRESS = "address"
CONF_NAME = "name"
CONF_AUTOCONNECT = "autoconnect"
CONF_KEEPALIVE = "keepalive"

DEFAULT_ADDRESS = ""
DEFAULT_NAME = "Thermo Printer"
DEFAULT_AUTOCONNECT = False
DEFAULT_KEEPALIVE = False

SERVICE_UUID = "0000ffe0-0000-1000-8000-00805f9b34fb"
CHAR_WRITE_UUID = "0000ffe1-0000-1000-8000-00805f9b34fb"
CHAR_NOTIFY_UUID = "0000ffe2-0000-1000-8000-00805f9b34fb"

PRINT_WIDTH_DOTS = 384
PRINT_HEIGHT_ROWS = 140
RASTER_ROW_BYTES = PRINT_WIDTH_DOTS // 8
# A line frame is 0x55, a 2-byte line number, two dot rows, and 0x00.
LINE_DATA_BYTES = 2 * RASTER_ROW_BYTES
LINE_FRAME_BYTES = LINE_DATA_BYTES + 4
# The official app averages about 11 ms per line.
LINE_INTERVAL_SECONDS = 0.010
LINE_PAUSE_SECONDS = 0.590
# After 5A08 (buffer full) the printer asks for a resend within about a second.
PRINTER_FULL_TIMEOUT_SECONDS = 5.0
PRINT_IDLE_TIMEOUT_SECONDS = 30.0
MAX_STALLED_RESENDS = 5
DENSITY_TEST_FRAME = bytes.fromhex("5A0C07")
KEEPALIVE_INTERVAL_SECONDS = 60.0

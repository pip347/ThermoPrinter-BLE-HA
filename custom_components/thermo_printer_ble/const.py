"""Constants for the Thermo Printer BLE integration."""

DOMAIN = "thermo_printer_ble"

CONF_ADDRESS = "address"
CONF_NAME = "name"

DEFAULT_ADDRESS = ""
DEFAULT_NAME = "Thermo Printer"

SERVICE_UUID = "0000ffe0-0000-1000-8000-00805f9b34fb"
CHAR_WRITE_UUID = "0000ffe1-0000-1000-8000-00805f9b34fb"
CHAR_NOTIFY_UUID = "0000ffe2-0000-1000-8000-00805f9b34fb"

PRINT_WIDTH_DOTS = 384
PRINT_HEIGHT_ROWS = 140
RASTER_ROW_BYTES = PRINT_WIDTH_DOTS // 8
# A line frame is 0x55, a 2-byte line number, two dot rows, and 0x00.
LINE_DATA_BYTES = 2 * RASTER_ROW_BYTES
LINE_FRAME_BYTES = LINE_DATA_BYTES + 4
# Keep a conservative BLE write margin under slower adapters and BT stacks.
LINE_INTERVAL_SECONDS = 0.050
LINE_PAUSE_SECONDS = 0.590
LINE_ACK_SECONDS = 0.250
DENSITY_TEST_FRAME = bytes.fromhex("5A0C07")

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
# Each line frame also carries the first bytes of the following row.
LINE_OVERLAP_BYTES = 6
# The official app averages about 11 ms per line.
LINE_INTERVAL_SECONDS = 0.010
DENSITY_TEST_FRAME = bytes.fromhex("5A0C07")

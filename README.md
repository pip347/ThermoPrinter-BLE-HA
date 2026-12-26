# Thermo Printer BLE

A Home Assistant custom integration for direct Bluetooth communication with a Thermo Printer.

This protocol is reverse engineered and was tested specifically on the Tronic Mini Pocket Printer IAN 558978_2601.

## Features

- Bluetooth discovery and manual setup
- Thermo Printer status sensor
- Text-to-print text entity
- Print text button
- Print test-page button
- Print diagnostic-page button
- Print blank-page button
- Print blank density-test button
- Replay captured-job button
- Connect and disconnect buttons
- `thermo_printer_ble.print_text`
- `thermo_printer_ble.print_test_page`
- `thermo_printer_ble.print_diagnostic_page`
- `thermo_printer_ble.print_blank_page`
- `thermo_printer_ble.print_blank_density_test`
- `thermo_printer_ble.replay_capture`
- 384-dot printable raster width in 53-byte protocol payload rows
- Home Assistant native actions

Enter text in the **Text to print** entity, then press **Print text**. The text entity restores
its previously entered value across integration reloads.

Text printing uses a 292-row, 384-dot printable raster with 2x-scaled 5x7 glyphs. It sends the captured
text-job density sequence (`5A0C05`, `5A0C06`, `5A0C06`) and the corresponding 292-row start/end
frames. These values match the captured Enter Text app print and are separate from the 140-row
diagnostic, blank, and replay pages.

## Installation

### HACS

1. Open HACS in Home Assistant.
2. Open **Integrations**.
3. Open the three-dot menu and select **Custom repositories**.
4. Add this repository and select **Integration**.
5. Download **Thermo Printer BLE**.
6. Restart Home Assistant.

### Manual installation

Copy `custom_components/thermo_printer_ble` into:

```text
/config/custom_components/thermo_printer_ble
```

Restart Home Assistant, then add **Thermo Printer BLE** from:

```text
Settings > Devices & services > Add integration
```

## Configuration

Discovery uses the advertised local name `Thermo Printer`. If discovery is unavailable, enter
the printer Bluetooth address manually.

The integration uses:

- Service: `0xFFE0`
- Write characteristic: `0xFFE1`
- Notify characteristic: `0xFFE2`

## Actions

Print text:

```yaml
action: thermo_printer_ble.print_text
data:
  entry_id: "YOUR_CONFIG_ENTRY_ID"
  text: "Hello Thermo Printer"
```

Print the test page:

```yaml
action: thermo_printer_ble.print_test_page
data:
  entry_id: "YOUR_CONFIG_ENTRY_ID"
```

Print the right-edge diagnostic page:

```yaml
action: thermo_printer_ble.print_diagnostic_page
data:
  entry_id: "YOUR_CONFIG_ENTRY_ID"
```

Print a zero-payload blank page:

```yaml
action: thermo_printer_ble.print_blank_page
data:
  entry_id: "YOUR_CONFIG_ENTRY_ID"
```

Print a blank density-test page with the optional `5A0C07` command:

```yaml
action: thermo_printer_ble.print_blank_density_test
data:
  entry_id: "YOUR_CONFIG_ENTRY_ID"
```

Replay the bundled capture:

```yaml
action: thermo_printer_ble.replay_capture
data:
  entry_id: "YOUR_CONFIG_ENTRY_ID"
```

## Compatibility

The printer protocol is based on reverse-engineered proprietary BLE frames. It is not an
official Thermo Printer API and may not work consistently across printer variants or adapters.

The text renderer supports uppercase ASCII text with a 384-dot-wide, 292-row text raster.
The printer protocol still carries 53-byte rows; the final five bytes represent 40 dots beyond
the measured 384-dot printable width and are cleared before transmission.

## Protocol documentation

See [PROTOCOL.md](PROTOCOL.md) for the reverse-engineered GATT, handshake, notification,
frame, raster, timing, replay, and debugging details.


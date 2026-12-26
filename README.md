# Thermo Printer BLE

A Home Assistant custom integration for direct Bluetooth communication with a Thermo Printer.

This protocol is reverse engineered and was tested specifically on the Tronic Mini Pocket Printer IAN 558978_2601.

## Features

- Bluetooth discovery and manual setup
- Thermo Printer status sensor
- Text-to-print text entity
- Print text button
- Two native bitmap text sizes: title and body
- Czech characters and printable punctuation/special characters
- Print test-page button
- Print diagnostic-page button
- Print blank-page button
- Print blank density-test button
- Replay captured-job button
- Connect and disconnect buttons
- Persistent Auto-connect and Keep printer awake switches
- `thermo_printer_ble.print_text`
- `thermo_printer_ble.print_test_page`
- `thermo_printer_ble.print_diagnostic_page`
- `thermo_printer_ble.print_blank_page`
- `thermo_printer_ble.print_blank_density_test`
- `thermo_printer_ble.replay_capture`
- 384-dot wide raster (48 bytes per row)
- Home Assistant native actions

Enter text in the **Text to print** entity, then press **Print text**. The text entity restores
its previously entered value across integration reloads.

Plain text uses the title-size native bitmap font. The text entity accepts up to 4096 characters.
The paper length follows the text and longer text wraps.
Printing uses the density currently set on the printer.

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

## Connection and power options

The integration provides two persistent switches:

- **Auto-connect**: after Home Assistant starts or the printer disconnects, retry
  connection automatically until the printer is reachable.
- **Keep printer awake**: immediately after connection and every minute thereafter, attempt to keep the BLE GATT session
  active with one zero-payload 100-byte line frame.

Both switch states are stored in the config entry and survive Home Assistant
restarts and config-entry reloads. Both switches are disabled by default.

The keepalive frame is not a print job: it has no START or END frame and contains
96 zero dot-row bytes. It is still experimental. The repository has no established
protocol command that disables inactivity power-off or re-enables BLE while
charging; connecting charging may still disconnect the printer immediately.

## Actions

In the Home Assistant automation editor, choose the **Thermo Printer: Print text**
action. Select the Thermo Printer config entry in the **Config entry** field. Do not
use `text.set_value` for printing; that action only stores text in the Text to print
entity.

Print text:

```yaml
action: thermo_printer_ble.print_text
data:
  entry_id: "YOUR_CONFIG_ENTRY_ID"
  text: "Hello Thermo Printer"
```

Print a mixed-size daily page:

```yaml
action: thermo_printer_ble.print_text
data:
  entry_id: "YOUR_CONFIG_ENTRY_ID"
  sections:
    - text: "26. prosince 2026"
      size: "title"
    - text: "Zataženo, ve vyšších polohách může pršet."
      size: "body"
    - text: "Praha je hlavní město České republiky."
      size: "body"
```

Available section sizes:

- `title`: ThermoSlab Bold 12x24-dot bitmap
- `body`: ThermoSlab Regular 10x20-dot bitmap

The renderer supports uppercase and lowercase Czech characters, printable ASCII, and common
typographic/special characters. Unsupported Unicode characters are printed as `?`.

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

The text renderer uses native 1-bit bitmap fonts on a 384-dot-wide raster. The plain-text
compatibility path uses the title font.

## Protocol documentation

See [PROTOCOL.md](PROTOCOL.md) for the reverse-engineered GATT, handshake, notification,
frame, raster, timing, replay, and debugging details.


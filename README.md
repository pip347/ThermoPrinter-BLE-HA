# Thermo Printer BLE Work in Progress

## Summary

This workspace contains a practical BLE investigation and replay tool for a device advertised as **Thermo Printer**.

- Advertised name: `Thermo Printer`
- Known MAC/address: `26:08:13:00:7C:16`
- GATT service: `0xFFE0` / `0000ffe0-0000-1000-8000-00805f9b34fb`
- Write characteristic: `0xFFE1` / `0000ffe1-0000-1000-8000-00805f9b34fb`
- Notify/status characteristic: `0xFFE2` / `0000ffe2-0000-1000-8000-00805f9b34fb`
- Result: a proprietary binary print protocol was established from an Android BTSnoop HCI capture and replayed successfully enough to print a page, but the replay is not visually correct on Windows.

The protocol reference is in [PROTOCOL.md](PROTOCOL.md). The executable investigation and replay script is [BTTest.py](BTTest.py). The original capture is [captures/btsnoop_hci.log](captures/btsnoop_hci.log).

## Current status

| Area | Status |
|---|---|
| Device discovery | Passed |
| Direct GATT connection | Passed |
| GATT service and characteristic discovery | Passed |
| ESC/POS test | Failed: no printed text |
| Official BTSnoop capture | Captured and parsed |
| Capture replay | Printer completed the print job, but output was visually distorted |
| `5A0C07` density command | Tested; did not improve the result |
| Write-with-response | Unsupported by `0xFFE1` |
| 5-minute inactivity | In the default configuration, the printer turns off after 5 minutes of inactivity |
| Charging cable | Connecting the charging cable currently causes an immediate BLE disconnect and power-off |
| ESP32/ESPHome testing | Recommended next step; not yet implemented |
| Synthetic bitmap test | Printed; photo confirmed blank/solid polarity and distinguishable halves |
| Isolated bit-order test | Printed; adjacent-byte lane photo established within-byte dot direction |
| Horizontal byte-ruler test | Printed; photo confirmed left-to-right payload-byte sweeping |
| Full-width bit-grid test | Printed; adjacent-byte photo provided the clearer within-byte result |
| Adjacent-byte bit-lane test | Printed; confirmed `0x01` on the right and `0x80` on the left within a byte |
| 140-row binary ruler | Printed; photo confirmed top-to-bottom row columns and stable reference markers |
| 424×140 reconstruction layout | Printed; photo confirmed border, cross, bands, corner blocks, and right-edge payload reach |
| ESPHome MCP setup | Verified through Home Assistant OAuth; 3 devices were listed |
| ESP32 text printing | Text entity and print button live; direct FFE1 init/handshake/start/140 lines/end all reached the ESP32 write path |
| ESP32 Thermo Printer Master | OTA firmware installed; BLE state is established and FFE2 notifications are enabled |
| ESP32 text print | Text entity and direct raw-GATT script live; transport fixed to use handle `0x0025` with MTU 512 |
| ESP32 transport live test | Verified `ESP_OK` for INIT, 0x5A0A handshake, 0x5A0B handshake, and START writes |
| ESP32 explicit BLE connection | Startup auto-connect is enabled; Connect establishes GATT; Disconnect remains disconnected |
| ESPHome external component | Implemented in `components/thermo_printer`; GitHub import example added |
| External-component handshake | Updated to response-driven 5A01/5A0A/5A0B transitions with 500 ms bounded retries |
| Corrected firmware OTA | Installed `137f1a19fbf88d548c4307b978a8b8a9591c6b98`; reboot reached ESTABLISHED BLE and Home Assistant API |
| First live handshake retest | FFE1 INIT writes at 0x0025 returned status 0 repeatedly, but FFE2 returned no 5A01; status stayed BUSY with no paper |
| FFE2 fallback registration finding | The full sequence reached START, all 140 lines, and END with status 0 writes, but no FFE2 notification was logged; service discovery fell back to notify handle 0x0026 and notification registration had only been attempted when UUID lookup succeeded |
| FFE2 CCCD root finding | ESP-IDF `register_for_notify(0x0026)` started but the registration callback returned status 135; descriptor lookup returned status 10. The component now writes CCCD 0x2902 enable value `0x0001` directly to fallback descriptor handle 0x0027 |
| Unconditional CCCD retest | FFE2 UUID lookup can return an object even though descriptor lookup fails. The service-search path is now corrected to write CCCD 0x0027 unconditionally instead of only in the fallback-characteristic branch |
| Latest physical print retest | The corrected firmware wrote CCCD 0x0027 with ESP_OK, but FFE2 registration callback still returned status 135; INIT/A/B/START/all 140 raster lines/END all returned FFE1 status 0 and status reached DONE, while no FFE2 notify frame or paper was observed |
| One-line HCI replay | Windows/Bleak replayed exact captured line 20, one 57-byte frame, and received 5A05 plus 5A06008C0100000000000000 completion |
| Minimal ESPHome probe | Added BLE auto-connect and a “Thermo Printer Print Captured Line” button/API action that sends only exact captured line 20 |
| Live one-line ESP32 result | BLE auto-connect reconnected to ESTABLISHED; exact captured line 20 was sent with status 0 after INIT/A/B/START and END reached DONE, but no FFE2 notify frame or paper was emitted |
| Exact 140-line replay implementation | Added ESP32 replay of all 140 captured raster payloads and captured per-line timing; no live physical result yet |
| Home Assistant custom integration | Added local Bluetooth config flow, status sensor, print buttons, text/test/capture actions, and bundled BTSnoop replay; physical RPi replay remains to be performed |
| External-component header packaging | ESPHome did not copy the generated `.inc` file; the exact raster data was converted to `captured_raster.h` so it is included in the external-component bundle |
| CCCD callback fix | Added explicit `ESP_GATTC_WRITE_DESCR_EVT` handling and a 100 ms delayed fallback CCCD write for FFE2 handle 0x0026/descriptor 0x0027 |
| Handshake repeat fix | Live exact replay repeatedly logged INIT/A/B three times because notifications were unavailable; fallback now sends one INIT, then advances once to A, B, and START |
| Completion timing fix | The latest exact replay sent END 1 second after line 139; the component now waits up to 30 seconds for 5A06 and sends END only on completion or timeout |
| Live completion-wait retest | The exact replay used one INIT/A/B sequence and waited for 5A06 instead of sending END 1 second after line 139; all 140 frames still reached status 0, status reached DONE, and paper remained stationary |
| B-to-START timing fix | BTSnoop measured 42225 ms between the 5A0B host write and the START frame; ESP fallback now waits this captured interval instead of starting 500 ms after 5A0B |
| Windows/ESP isolation | With the ESP32 disconnected, Windows/Bleak replayed the captured job and visibly moved/emitted paper. The identical ESP exact replay reached DONE but did not move paper |
| FFE2 subscribe isolation | Pressing the explicit subscribe action returned FFE2 register ESP_OK but ESP_GATTC_REG_FOR_NOTIFY status 135; descriptor discovery returned status 10 with count 0, so no 0x2902 CCCD handle was available |
| Explicit FFE2 subscribe action | Added “Thermo Printer Subscribe FFE2” button/native API action to retry notification registration and CCCD 0x0027 independently of printing |
| Real CCCD discovery | Replaced the assumed 0x0027 descriptor handle with cache discovery of the 0x2902 descriptor under FFE2; 0x0027 returned ESP_GATT_INVALID_HANDLE |

## ESPHome MCP verification

Calling `esphome_list_devices` returned three configured devices:

| ESPHome device | Platform | State | Deployed/current |
|---|---|---|---|
| `co2-display` | ESP32 | Unknown | No deployed version / 2026.12.2 current |
| `dog-feeder` | ESP8266 | Unknown | No deployed version / 2026.12.2 current |
| `rgb-lamp` | ESP32 | Online | 2026.12.1 deployed / 2026.12.2 current; update available |

The first horizontal byte-ruler launch was not sent because Windows returned
`BleakDeviceNotFoundError` for `26:08:13:00:7C:16`. A 20-second `BleakScanner` rediscovery found
the printer again, and the retry reached `5A06` print completion.

## Verified findings

### 1. Device and GATT

The printer advertised the name `Thermo Printer` and was found at MAC/address `26:08:13:00:7C:16`.

The live GATT discovery returned:

| UUID | Handle/role | Notes |
|---|---:|---|
| `0xFFE0` | Service | Custom printer service |
| `0xFFE1` | Handle `0x0009` | Write command characteristic; write-without-response |
| `0xFFE2` | Handle `0x000B` | Notify/status characteristic |
| `0x2902` | Handle `0x000C` | Notify CCCD descriptor |

The write characteristic has no write-with-response support. The Windows implementation using Bleak returned `GATT Protocol Error: Write Not Permitted` when write-with-response was attempted.

### Power and charging behavior

In the default configuration, the printer turns off after 5 minutes without activity.

Connecting the charging cable currently causes the printer to disconnect from BLE and turn off immediately.

Future work shall investigate both issues:

- Determine whether the inactivity timeout can be disabled or reset by a supported printer setting, protocol command, firmware, or status mechanism.
- Determine whether the printer can remain on and stay connected to BLE while charging; the charger and printer behavior will need to be tested separately.

No GATT command or status frame for either behavior has been established yet.

### 2. ESC/POS is not the correct protocol

A standard ESC/POS payload was sent to `0xFFE1`:

```text
ESC @ Test 123 LF LF LF
```

It produced a status notification but did not print the text. The printer therefore does not use only the tested ESC/POS sequence.

### 3. The official app uses proprietary binary frames

BTSnoop analysis identified a complete print job in which the app wrote to ATT handle `0x0009` and received notifications from handle `0x000B`.

The established sequence is:

1. Send `5A0100000000000000000000`.
2. Wait for an `0x5A01` response.
3. Send the captured `0x5A0A` command.
4. Wait for the captured `0x5A0A` response.
5. Send the captured `0x5A0B` command.
6. Wait for `0x5A0B0100...`-style ready notification.
7. Send the start frame `5A04008C0000FF0000000000`.
8. Send 140 line frames, one at a time.
9. Wait for `5A06008C0100000000000000`.
10. Send the end frame `5A04008C0100000000000000`.

The 140 line frames are 57 bytes each. The capture was replayed with the same packet order and approximately the recorded timing.

### 4. Replay produced a page, but not the correct image

The replay reached the printer's print completion notification `5A06008C0100000000000000`, and paper was emitted.

However, the printed image remained visibly distorted in every Windows replay:

- The reconstructed captured bitmap is visually correct before transmission.
- Equal timing did not improve the output.
- Exact captured packet timing did not improve the output.
- Reproducing the start/line/end order did not improve the output.
- Adding `5A0C07` did not improve the output.

The strongest remaining environmental difference is the BLE MTU/transport:

- Android BTSnoop showed an MTU exchange ending at 128 bytes.
- Windows/Bleak reported MTU/PDU 512.
- The write characteristic supports 509-byte write-without-response payloads.
- Individual captured line frames are only 57 bytes, so MTU size alone may not explain the result, but transport behavior has not been ruled out.

### 5. Synthetic bitmap photo results

A synthetic 140-row, 53-byte-payload test print was sent on Windows/Bleak and completed with
`5A06008C0100000000000000`.

Direct observations from the printed photo:

- All-ones payload bands appear dark and all-zero payload bands remain blank, consistent with bit `1`
  representing a heated/printed dot.
- The test pattern is accepted and visibly arranged in horizontal bands.
- The left-half and right-half payload bands produce distinguishable left and right printed regions.
- Sparse/alternating payload bands are present, but the photo does not establish a unique 53-byte
  width or a unique MSB/LSB interpretation.
- The final byte marker, middle marker, and MSB/LSB checker bands need a larger or isolated
  diagnostic print before their byte positions can be called confirmed.

The byte marker bands may be subject to the printer's existing horizontal scaling or row mapping.
These observations resolve polarity and basic frame acceptance, but do not yet resolve the exact
424-dot raster layout.

## Running the Windows replay

From the workspace:

```powershell
python .\BTTest.py
```

The script:

- starts Bleak,
- reads the captured job from `captures/btsnoop_hci.log`,
- extracts the init, handshake, start, 140 line, and end frames,
- subscribes to notifications,
- replays the sequence,
- reports notify and completion frames.

The script requires `bleak` and a nearby printer.

## Bitmap representation test

Run a 140-row test page that uses 53-byte raster payloads:

```powershell
python .\BTTest.py bitmap-test
```

The test print contains repeated bands for:

- blank versus all-ones payloads
- `0xAA` and `0x55` checkerboards
- MSB-encoded and LSB-encoded checkerboards
- solid left and right halves
- `0x01` and `0x80` markers in the first and last payload bytes
- a solid middle payload byte

Each payload is 53 bytes (424 dots), and every row is sent as a 57-byte `55` line frame. The test uses the same init, handshake, start, completion, and end sequence as the captured replay.

Local validation: `python -m unittest -v test_BTTest.py` passes 10 frame-generation tests covering
the 140-row shape, the 424-dot MSB/LSB marker pair, the half-page boundary bytes, exact 57-byte
frames, isolated bit lanes, binary row numbering, and the combined 424×140 layout.

## Isolated endianness tests

The next test isolates within-byte bit order. It uses the left/first payload byte at the top and
the right/last payload byte at the bottom:

```powershell
python .\BTTest.py bitmap-bit-order
```

Each section has an `0xFF` reference band followed by separate bands for `0x01`, `0x02`, `0x04`,
`0x08`, `0x10`, `0x20`, `0x40`, and `0x80`. The top section uses payload byte 0 and the bottom
section uses payload byte 52. Send a photo of this print before the byte-ruler test.

After the bit-order photo is classified, run the horizontal payload-byte ruler:

```powershell
python .\BTTest.py bitmap-byte-ruler
```

That print marks only payload byte 0 on two rows, then byte 1 on the next two rows, and continues
through byte 52. It distinguishes left-to-right versus right-to-left payload byte order and verifies
whether the 53-byte payload spans the usable print width.

The byte-ruler photo showed a left-to-right diagonal sweep. Before drawing a final raster layout,
run the full-width bit grid:

```powershell
python .\BTTest.py bitmap-bit-grid
```

This print repeats every bit pattern across all 53 payload bytes. The top section uses
`0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80`; the bottom section repeats the values in
reverse. It makes the within-byte MSB/LSB pattern visible at full print width.

If the full-width grid remains too dense to classify, use the isolated adjacent-byte lane test:

```powershell
python .\BTTest.py bitmap-bit-lanes
```

This places the eight values in adjacent payload bytes in forward and reverse order, with
middle-byte and last-byte alignment markers. It makes within-byte dot positions visible without
53 repeated full-width bands.

The adjacent-byte photo established the final positive/negative pattern convention: bit `1`
prints and the values `0x01` through `0x80` occupy right-to-left dot positions within each byte,
consistent with MSB-first raster data. The row-index ruler is the next check:

```powershell
python .\BTTest.py bitmap-row-ruler
```

Payload byte 0 is binary-coded from row 0 through row 139. Byte 26 and byte 52 remain vertical
alignment markers, every tenth row has a second marker, and rows 0 and 139 are full-width references.

The 140-row ruler photo showed a continuous vertical binary column on the left and continuous
vertical marker columns at the middle/right reference positions. That is consistent with
top-to-bottom line mapping and does not contradict MSB-first byte interpretation.

Finally, the combined reconstruction layout is available:

```powershell
python .\BTTest.py bitmap-layout
```

It prints a 424-dot outer border, a center cross, three horizontal grid bands, four corner blocks,
and vertical row markers every tenth row. It validates row order, byte order, polarity, and print
width in one recognizable image.

### Combined 424×140 photo findings

Verified from the photo:

- The top and bottom outer boundaries are present.
- The left and right outer boundaries are present.
- A vertical center cross is present near the middle payload width.
- Four corner/side blocks and three horizontal bands are recognizable.
- Payload content reaches the right edge in the expected bands, rather than being clipped to a
  single left or right half.
- The lower half contains more horizontal residual noise than the sent layout, so exact edge
  correspondence is not complete despite the major landmarks matching.

The 424×140 combined-layout result therefore confirms basic frame and raster acceptance, polarity,
MSB-first position, left-to-right byte order, and top-to-bottom row delivery. It does not prove
that every remaining captured payload byte is reconstructed correctly.

## Home Assistant and ESP32/ESPHome

### Home Assistant custom integration

A direct-RPi custom integration is implemented in
[custom_components/thermo_printer_ble](custom_components/thermo_printer_ble).

It provides:

- Bluetooth discovery and manual setup for `26:08:13:00:7C:16`
- A Thermo Printer status sensor
- `Print test page` and `Replay captured job` buttons
- `thermo_printer_ble.print_text`
- `thermo_printer_ble.print_test_page`
- `thermo_printer_ble.replay_capture`
- A robust Bleak connection with automatic retry and GATT service caching
- FFE2 notification subscription and status reporting
- The established init, `0x5A0A`, `0x5A0B`, start, 140-row, completion, and end sequence

To install it on Home Assistant OS:

1. Copy [custom_components/thermo_printer_ble](custom_components/thermo_printer_ble) into
   `/config/custom_components/`.
2. Restart Home Assistant.
3. Open **Settings > Devices & services > Add integration**.
4. Search for **Thermo Printer BLE** or use Bluetooth discovery.
5. Confirm the printer address.

Example text action:

```yaml
action: thermo_printer_ble.print_text
data:
  entry_id: "YOUR_CONFIG_ENTRY_ID"
  text: "Hello Thermo Printer"
```

The text renderer supports up to nine 424-dot raster lines using an uppercase 5x7 bitmap font.
The captured replay uses the bundled BTSnoop file under
[captures/btsnoop_hci.log](custom_components/thermo_printer_ble/captures/btsnoop_hci.log).

Local validation: `python -m unittest -v test_BTTest.py test_home_assistant_integration.py`
passes 22 frame, raster, capture, and integration metadata tests.

Live Home Assistant verification on 2026-12-26:

- The custom integration files are installed at
  `/config/custom_components/thermo_printer_ble`.
- The package was discovered after a Home Assistant Core restart.
- Config entry `thermo_printer_ble:RZWZ` was created for
  `26:08:13:00:7C:16` and is loaded.
- `sensor.thermo_printer_status` is available.
- `button.thermo_printer_print_test_page` is available.
- `button.thermo_printer_replay_captured_job` is available.
- `thermo_printer_ble.print_text`,
  `thermo_printer_ble.print_test_page`, and
  `thermo_printer_ble.replay_capture` are registered actions.
- Initial status is `UNKNOWN`; a BLE connection is established only when a print action runs.

Physical printing from the target Raspberry Pi remains unverified. Windows Bleak replay is the
only configuration currently confirmed to print/move paper; RPi Bluetooth reachability, MTU,
notifications, and final visual output remain validation steps.

A dedicated ESP32 is a suitable next debug platform.

The ESP32 should use ESPHome direct `ble_client` support, not only `bluetooth_proxy`:

- `esp32_ble_tracker` for discovery,
- `ble_client` for a direct GATT connection to the printer,
- `ble_client.ble_write` or a custom BLE node for writing 57-byte frames,
- the FFE2 notification characteristic for state/debug messages,
- the ESPHome native API for receiving print data/actions from Home Assistant.

A Bluetooth proxy alone makes GATT connections available to Home Assistant integrations. It does not by itself implement the proprietary print protocol or render/convert print data.

For this printer, ESP-IDF is preferable over Arduino for BLE stability. The ESP32 should use one active BLE connection and should ideally be Ethernet connected or located near the printer.

### ESPHome MCP connection

The configured Home Assistant ESPHome MCP endpoint is:

```text
http://homeassistant.local:8123/api/mcp
```

It is declared in the workspace [.mcp.json](.mcp.json). An unauthenticated initialize probe
returned `401 Unauthorized`. On 2026-12-26, a direct MCP `initialize` POST to
`http://homeassistant.local:8123/api/mcp` returned the same `401: Unauthorized` result.
The endpoint advertises
authorization-code, refresh-token, and PKCE OAuth support, so VS Code MCP should use its
`Authenticate` flow rather than embedding a Home Assistant token in the repository.

This Windows machine currently has Python 3.11 but no Docker or ESPHome CLI. Docker Desktop
is the simplest route because the ESPHome MCP HTTP images run independently of the Python
version selected for this workspace.

First, choose the endpoint:

1. ESPHome 2026.10+ dashboards may already expose a built-in MCP endpoint at
   `http://<dashboard-host>:6052/api/mcp`.
2. For older or protected dashboards, run an external MCP server. This project can use
   `ghcr.io/jeeftor/esphome-mcp:latest`; it supports ESPHome Dashboard YAML operations,
   compilation, OTA install, live logs, and the ESPHome native API.

For a Home Assistant ESPHome add-on with external authentication bypass enabled, start the
external server on loopback only:

```powershell
docker run --rm -d --name esphome-mcp `
  -p 127.0.0.1:3333:3333 `
  -e ESPHOME_URL=http://host.docker.internal:6052 `
  -e ESPHOME_HA_ADDON=true `
  ghcr.io/jeeftor/esphome-mcp:latest

docker logs -f esphome-mcp
```

For a standalone dashboard with password authentication, replace the last environment value:

```powershell
-e ESPHOME_URL=http://<dashboard-host>:6052 `
-e ESPHOME_PASSWORD=<dashboard-password>
```

Do not place the real password in a workspace-shared `.mcp.json`. The HTTP server should keep
the credential in its Docker environment.

Create [`.mcp.json`](.mcp.json) at the workspace root with:

```json
{
  "mcpServers": {
    "esphome": {
      "type": "http",
      "url": "http://127.0.0.1:3333/mcp",
      "tools": ["*"]
    }
  }
}
```

VS Code MCP setup is also available through the Command Palette:

1. Run `MCP: Add Server`.
2. Choose `HTTP`.
3. Enter `http://127.0.0.1:3333/mcp`.
4. Store the definition in the workspace.
5. Start the server and approve the ESPHome tools.
6. Verify by calling `esphome_list_devices` or `esphome_list_entities`.

For a dashboard that provides `/api/mcp` directly, use this workspace entry instead:

```json
{
  "mcpServers": {
    "esphome": {
      "type": "http",
      "url": "http://<dashboard-host>:6052/api/mcp",
      "tools": ["*"]
    }
  }
}
```

The built-in endpoint can require HTTP Basic authentication. When auth is enabled, configure
the VS Code HTTP header as an environment-variable reference in the native Copilot MCP config;
do not commit a literal base64 credential to `.mcp.json`.

The MCP connection itself will manage ESPHome dashboard configuration and firmware
compile/install operations. It will not replace the ESP32 BLE implementation:

- Add an ESP-IDF custom component or C++ BLE client to the ESPHome device YAML/project.
- Keep the custom component in a dashboard-accessible ESPHome config folder.
- Use one active BLE connection to the Thermo Printer.
- Implement `0xFFE1` writes, `0xFFE2` notifications, init/handshake/start/line/end frames,
  MTU logging, `0x5A07` pause handling, and `0x5A06` completion handling.
- Use MCP tools only to validate, compile, stream logs, and approve OTA installation.

### ESP32 Thermo Printer Master implementation

The ESPHome Device Builder configuration `esphome-thermo-printer-master.yaml` was updated and
OTA-flashed successfully. The live boot log verified:

- Master MAC: `3C:71:BF:FE:5C:5C`
- Master IP: `192.168.0.143`
- Printer MAC: `26:08:13:00:7C:16`
- ESP32 BLE client state: `ESTABLISHED`
- Printer service: `0xFFE0`
- Printer write characteristic: `0xFFE1`
- Printer notify characteristic: `0xFFE2`
- FFE2 notification registration: `YES`
- Frame: ESP-IDF
- Deployed ESPHome version: `2026.12.2`
- OTA result: success

The master now exposes:

- Thermo Printer Status text sensor
- Thermo Printer RSSI sensor
- Thermo Printer Text input entity
- Connect/disconnect, init, handshake A/B, start, end, and density buttons
- Thermo Printer Print Text button
- Matching native API actions for the same protocol frames
- A native API `thermo_printer_print_text` action that accepts `print_text: string`

FFE2 notifications are registered and status frames are converted to hexadecimal text and
logged. FFE1 writes are available but should be sequenced by the init/handshake buttons or API
actions before a raster payload is sent.

### Text-print live test result

A native-API print test set `Thermo Printer Text` to `Hello Thermo Printer` and pressed
`Thermo Printer Print Text` while the BLE client was established.

Observed ESP32 behavior:

- FFE1 write handle: `0x0025`
- FFE2 notify handle: `0x0026`
- Direct init frame: issued
- Direct 0x5A0A handshake: issued
- Direct 0x5A0B handshake: issued
- Direct 0x5A04008C0000FF... start frame: issued
- All 140 raster frames: no `LINE ... not written` warnings
- Direct 0x5A04008C0100... end frame: issued

Observed result:

- No printer status notification was observed for `5A06` or `5A07`.
- No thermal paper was emitted.
- This remains unresolved; it may indicate a wrong write command transport, a printer power/paper
  state, or a missing `5A01` handshake response before raster output.

### ESP32 transport fix and retest

The 2026-12-25 transport retest found the root cause of the ESP32 zero-frame result: the
characteristic lookup could leave the write handle at `0x0000` after a reconnect. The master now
uses the verified fallback handle `0x0025` and requests an MTU of 128 bytes before printing.

Verified live boot behavior:

- Service discovery completed.
- FFE1 write handle: `0x0025`.
- FFE2 notify handle: `0x0026`.
- MTU request: `ESP_OK`.
- ESP-IDF negotiated MTU: 512.

Verified live native-API print behavior:

- INIT write returned `ESP_OK`.
- 0x5A0A handshake write returned `ESP_OK`.
- 0x5A0B handshake write returned `ESP_OK`.
- START write returned `ESP_OK`.
- 140 raster writes used the same `0x0025` path; no `LINE ... not written` warnings were emitted.

Direct FFE2 notification registration and CCCD `0x0027` writes returned `ESP_OK`, and the BLE
status sensor now uses the full 128-bit FFE0/FFE2 UUIDs. The latest live test still did not log
`Notify: 5A01`, `Notify: 5A0A`, `Notify: 5A0B`, or `Notify: 5A06`.

The transport now reaches the printer with a verified 128-byte MTU and `ESP_OK` writes, but paper
emission remains physically unconfirmed. FFE2 notification delivery and successful `5A06`
completion therefore remain unresolved until a print photo or paper-feed observation is made.

The 2026-12-25 isolation replay confirms the printer protocol itself works independently of ESP:
Windows/Bleak received `5A01`, `5A0A`, `5A0B`, `5A02`, and `5A06008C0100000000000000`, and no
exact 5A06 completion frame was received from the ESP rerun before the 30-second timeout.

### Latest solid-raster and descriptor isolation

The solid 140-row test was repeated with `5A0C07` density. It used FFE1 handle `0x0025`, MTU 128,
and logged `ESP_OK` for INIT, 0x5A0A, 0x5A0B, density, START, and line 0. The latest physical
check confirmed no thermal paper or print data was emitted.

FFE2 live descriptor enumeration returned `status=10 count=0` for notify handle `0x0026`. The ESP
stack did not expose a cached CCCD/2902 descriptor for FFE2 in this connection model. This finding
separates the still-unresolved ESP notification and print-acceptance path from the confirmed
Windows/Bleak protocol replay.
### Explicit BLE connect/disconnect behavior

The printer BLE client uses `auto_connect: false` plus an explicit desired-state global:

- Startup or reboot calls Connect after a 5-second BLE-ready delay.
- Unexpected disconnections reconnect after 2 seconds while the desired state remains connected.
- Pressing Disconnect sets the desired state to disconnected before disconnecting.
- A disconnected state does not auto-reconnect.
- Pressing Connect or Print Text sets the desired state back to connected.

Live verification:
- Startup reached `ESTABLISHED` after the 5-second boot delay.
- Disconnect remained disconnected for 12 seconds and did not reconnect.
- Connect restored the desired state and re-established GATT.

### ESP raw line transport result

The slowed raw-write firmware sent 50 ms apart. Live ESP logs confirmed `ESP_OK` for INIT,
0x5A0A, 0x5A0B, START, line 0, and line 139. It did not log FFE2 status notifications and physical
thermal paper emission was not observed. The native ESPHome `ble_write` action is not usable in the
current setup: it reported “Cannot write to BLE characteristic - not connected” despite an
ESTABLISHED BLE client.

### Text-print implementation and live test

The live text print implementation uses a 424-dot by 140-row 5×7 uppercase bitmap renderer.
It wraps text to the 424-dot width, centers the rendered lines vertically, and sends 140
57-byte frames with two-byte big-endian line numbers.

A live native-API test set the text entity to `Hello Thermo Printer` and pressed
`Thermo Printer Print Text`. Live ESP32 logs verified:

- Printer BLE state: `ESTABLISHED`
- FFE1 fallback handle: `0x0025`
- `DIRECT INIT` write: handle `0x0025`, connected
- `DIRECT HANDSHAKE_A` write: handle `0x0025`, connected
- `DIRECT HANDSHAKE_B` write: handle `0x0025`, connected
- `DIRECT START` write: handle `0x0025`, connected
- All 140 raster-line iterations: no `LINE ... not written` warnings
- `DIRECT END` write: handle `0x0025`, connected

No `5A06` notification frame was observed in the live subscription. Physical text readability
and exact printer output remain to be confirmed from a paper photo.

## ESPHome external component

The repository now includes a custom ESP-IDF BLE component under
[components/thermo_printer](components/thermo_printer).

The component owns:

- FFE1 write-characteristic discovery and fallback handle `0x0025`.
- FFE2 notification-characteristic discovery and fallback handle `0x0026`.
- 5A01/0x5A0A/0x5A0B/START/140 raster lines/END state sequencing.
- 424-dot by 140-row MSB-first text raster generation.
- 50 ms line pacing.
- a status text sensor and `print_text()` C++ entry point.
- 5A07 thermal-head pause handling.

ESPHome imports it directly from GitHub in
[esphome-thermo-printer-master.yaml](esphome-thermo-printer-master.yaml):

```yaml
external_components:
  - source:
      type: git
      url: https://github.com/pip347/ThermoPrinter-BLE
      ref: main
      refresh: 1h
    components:
      - thermo_printer
```

The component is exposed as:

```yaml
thermo_printer:
  id: thermo_printer_component
  ble_client_id: thermo_printer_ble
  status:
    name: "Thermo Printer Status"
    id: thermo_printer_status
```

Printing is available from the existing native API action or template button:

```cpp
id(thermo_printer_component).print_text("Hello Thermo Printer");
```

### Live external-component result

The component was pushed to GitHub and imported by ESPHome from
`https://github.com/pip347/ThermoPrinter-BLE`.

Verified by ESPHome compilation:

- The GitHub repository clone and component discovery succeeded.
- ESP-IDF compiled the external component and linked `thermo_printer.cpp`.
- OTA firmware compiled and uploaded successfully.

Verified on the live ESP32:

- Printer BLE state reached `ESTABLISHED`.
- The component lazily discovered FFE1 write handle `0x0025`.
- INIT, 0x5A0A, 0x5A0B, START, line 0, and line 139 returned write status `0`.
- END was sent after the 140-line transmission.
- The full print sequence reached FFE1 in the component state machine.

No FFE2 status notification was logged during that component test. The subsequent component
revision changed the print state machine to follow `5A01`, `5A0A`, `5A0B`, and `5A06` notify
responses instead of advancing all handshake stages on fixed 100 ms timers. The response-driven
states use 500 ms bounded retries for live configurations where FFE2 notifications are not
delivered. Physical thermal-paper output still requires a live retest and paper photo or direct
observation.

## Recommended next tests

1. Replay the captured 140 frames from ESP-IDF/ESP32.
2. Record ESP32 MTU and every notification value.
3. Test both 57-byte and minimum-size 20-byte write chunks.
4. Test captured timing versus fixed 4 ms/13 ms delays.
5. Add explicit error handling and pause handling for `5A07`.
6. Confirm whether 53-byte line payload encoding is upper/lower raster data or a different 424-dot arrangement.
7. If ESP32 prints correctly, move image/data rendering into the ESP32 or a Home Assistant sidecar.
8. Investigate whether the default 5-minute inactivity power-off can be disabled or avoided with future firmware/configuration support.
9. Investigate whether the printer can remain powered and BLE-connected while the charging cable is attached.

## Workspace contents

- `BTTest.py`: Bleak discovery, GATT replay, and BTSnoop parser.
- `PROTOCOL.md`: protocol fields and command details established so far.
- `captures/btsnoop_hci.log`: Android Bluetooth HCI capture used for replay.

## Documentation

- [ESPHome BLE Client](https://esphome.io/components/ble_client/)
- [ESPHome Bluetooth Proxy](https://esphome.io/components/bluetooth_proxy/)
- [ESPHome Native API](https://esphome.io/components/api/)
- [VS Code MCP configuration](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)
- [ESPHome MCP by jeeftor](https://github.com/jeeftor/esphome-mcp)
- [ESPHome MCP by loryanstrant](https://github.com/loryanstrant/ESPHome-MCP)
- [Bleak API documentation](https://bleak.readthedocs.io/en/latest/api.html)


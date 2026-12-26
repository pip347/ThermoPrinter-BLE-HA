# Thermo Printer BLE Protocol Notes

## Scope

This document describes the protocol behavior established from live GATT discovery and an Android BTSnoop HCI capture. It does not claim that every field is fully decoded.

Evidence sources:

- Live Windows discovery and GATT enumeration with Bleak.
- Live ESC/POS transmission test.
- Windows replay with Bleak.
- Android `btsnoop_hci.log` capture from an official app print.
- A Home Assistant custom integration implementation for direct RPi Bleak/Bluetooth use.

The capture is stored locally at `captures/btsnoop_hci.log`.

## Device identification

| Field | Established value |
|---|---|
| Device name | `Thermo Printer` |
| MAC/address used | `26:08:13:00:7C:16` |
| GATT service | `0000ffe0-0000-1000-8000-00805f9b34fb` |
| Write characteristic | `0000ffe1-0000-1000-8000-00805f9b34fb` |
| Notify characteristic | `0000ffe2-0000-1000-8000-00805f9b34fb` |
| Write ATT handle | `0x0009` |
| Notify ATT handle | `0x000B` |
| CCCD/descriptor handle | `0x000C` |

The short 16-bit names correspond to service `0xFFE0`, write characteristic `0xFFE1`, and notify characteristic `0xFFE2`.

## GATT properties

Live discovery reported:

- `0xFFE1`: `write-without-response`, `read`
- `0xFFE2`: `notify`

The notify characteristic was subscribed successfully.

The write characteristic does not accept write-with-response. A Bleak write test with `response=True` returned:

```text
BleakGATTProtocolError: GATT Protocol Error: Write Not Permitted
```

## Power and charging behavior

Direct observations:

- In the default configuration, the printer turns off after 5 minutes of inactivity.
- Connecting the charging cable currently causes an immediate BLE disconnect and power-off.

These are device power-management behaviors. No GATT command, notification field, or configuration mechanism for keeping the printer active or for changing the inactivity timeout has been established yet.

Future work shall investigate whether it is possible to solve or mitigate both behaviors:

- Determine whether a supported setting, protocol command, or firmware behavior can disable or reset the 5-minute inactivity timeout.
- Determine whether the printer can remain powered and stay connected to BLE while charging.
- Record every notification and device state change during charging and timeout tests.

## MTU observations

The Android BTSnoop capture includes an ATT MTU exchange ending at MTU 128.

The Windows/Bleak replay observed:

- negotiated MTU/PDU: 512
- write characteristic maximum write-without-response payload: 509 bytes

The captured line payload is only 57 bytes. This means MTU 128/512 did not prevent each individual 57-byte write from fitting, although OS/adapter transport differences remain an unresolved test variable.

ESP32 live MTU evidence on 2026-12-25:

- The ESP32 requested MTU 128 with `esp_ble_gattc_send_mtu_req`.
- The printer and ESP-IDF reported negotiated MTU 512.
- FFE1 write handle: `0x0025`.
- FFE2 notify handle: `0x0026`.

## Captured official print sequence

The captured app transaction used ATT opcode `0x52` write commands on handle `0x0009` and ATT opcode `0x1B` notifications on handle `0x000B`.

The print sequence was:

```text
Write init
Wait for 5A01 response
Write 0x5A0A handshake
Wait for 0x5A0A response
Write 0x5A0B handshake
Wait for 0x5A0B/ready response
Write 0x5A04 start
Write 140 raster/line frames
Wait for 0x5A06 completion
Write 0x5A04 end
```

### Init command

Exact captured host write:

```text
5A0100000000000000000000
```

Captured response:

```text
5A010003260813007C160100
```

The response contains printer identity/status bytes. The exact meaning of all fields is not yet decoded.

### `0x5A0A` handshake

Exact captured host write:

```text
5A0AFCE4AB390E50BD8E0308
```

Captured response:

```text
5A0A8F595C3DF4EB020DFED1
```

This command was followed by `0x5A0B` before raster data.

### `0x5A0B` handshake

Exact captured host write:

```text
5A0B78DC8B7737EF1D9CDD96
```

Captured ready response:

```text
5A0B01000000000000000000
```

### Optional `0x5A0C` command

Public protocol investigation has identified `0x5A0C` as a black-level/density command. A test used:

```text
5A0C07
```

This command was not present in the captured official print job. It did not improve the replay on Windows and is therefore not required for the currently established capture sequence.

## Print session start/end frames

### Start

Exact captured frame:

```text
5A04008C0000FF0000000000
```

The printer echoed this frame as a notification.

### Captured line frame format

The captured app sent exactly 140 line frames.

Frame size:

```text
55 | 2-byte line number | 53-byte payload | 00
```

Total size:

```text
1 + 2 + 53 + 1 = 57 bytes
```

Example with line number 0:

```text
550000<53 payload bytes>00
```

Observed line number range:

```text
0x0000 through 0x008B
```

The payload bytes are retained as captured. The exact raster semantics of the 53-byte payload have not been independently decoded; the payload may represent two raster lines or a 424-dot printer row arrangement. The current replay does not alter or regenerate these payload bytes.

### End

Exact captured frame:

```text
5A04008C0100000000000000
```

The printer echoed this frame after printing/completion notifications.

## Notify/status frames

| Prefix | Observed meaning / status |
|---|---|
| `5A01` | Handshake/init response |
| `5A02` | Battery/paper/charging/status notification |
| `5A04` | Print-session start/end acknowledgement |
| `5A06` | Print completion notification |
| `5A0A` | Handshake response |
| `5A0B` | Print/preparation ready response |
| `5A07` | Pause/thermal-head cooling notification; handler included for expected behavior |

Confirmed completion frame:

```text
5A06008C0100000000000000
```

The exact meaning of every byte in `5A02` and `5A01` is not fully decoded.

## Replay procedure

The replay script in [BTTest.py](BTTest.py):

1. Connect to `26:08:13:00:7C:16`.
2. Subscribe to `0xFFE2`.
3. Parse the BTSnoop file.
4. Extract:
   - init command,
   - `0x5A0A` command,
   - `0x5A0B` command,
   - print start frame,
   - 140 line frames,
   - print end frame.
5. Extract the captured line interval timing.
6. Send init/handshake commands with write-without-response.
7. Wait for matching responses.
8. Send the start frame.
9. Send the 140 line frames.
10. Wait for `5A06`.
11. Send the end frame.

The script restores the captured frame bytes byte-for-byte and does not regenerate bitmap data.

## Home Assistant custom integration implementation

The custom integration is in
[custom_components/thermo_printer_ble](custom_components/thermo_printer_ble). It reuses the
established protocol constants and frame format:

- FFE0 service UUID discovery
- FFE1 write characteristic UUID `0000ffe1-0000-1000-8000-00805f9b34fb`
- FFE2 notify characteristic UUID `0000ffe2-0000-1000-8000-00805f9b34fb`
- 12-byte init, `0x5A0A`, `0x5A0B`, start, and end frames
- 57-byte raster frame format
- 53-byte payload, 424-dot MSB-first raster assumption
- 140-row delivery
- `0x5A07` pause handling
- `0x5A06` completion handling
- 30-second completion timeout
- 42.225-second captured B-to-START fallback when notifications are unavailable

The integration has a local status sensor and three actions: text, synthetic test page, and
bundled captured replay. It has been syntax-compiled and frame/raster/capture-tested locally.
It has not been installed or used to print from the target Raspberry Pi.

## Validation results

| Test | Result |
|---|---|
| ESC/POS `ESC @ Test 123 LF LF LF` | No printed text |
| Captured init/handshake sequence | Accepted |
| Captured 140 line frames | Sent successfully |
| Captured start/end frames | Accepted and echoed |
| Completion notification `5A06` | Received |
| Windows replay with exact frame bytes | Printed a page |
| Visual output of Windows replay | Incorrect/distorted |
| Uniform replay timing | No clear improvement |
| Captured replay timing | No clear improvement |
| `5A0C07` density command | No clear improvement |
| Write-with-response on `0xFFE1` | Unsupported |
| Synthetic 140-row bitmap test | Printed and reached `5A06`; blank/solid polarity and left/right halves were distinguishable |
| Isolated bit-order test | Printed and reached `5A06`; adjacent-byte photo established within-byte dot direction |
| Horizontal byte-ruler test | Printed and reached `5A06`; photo confirmed left-to-right payload-byte sweep |
| Full-width bit-grid test | Printed and reached `5A06`; adjacent-byte lane photo gave the clearer bit-order result |
| Adjacent-byte bit-lane test | Printed and reached `5A06`; `0x01` is right, `0x80` is left within a byte |
| 140-row binary ruler | Printed and reached `5A06`; photo confirmed top-to-bottom row columns |
| 424×140 reconstruction layout | Printed and reached `5A06`; border, cross, bands, blocks, and right-edge payload were recognizable |
| ESP32 text-print live test | Direct FFE1 INIT/A/B/START/140 raster/END writes were issued on handle `0x0025`; no `5A06` notification was observed |
| ESP32 Thermo Printer Master | OTA firmware installed; BLE client state established and FFE2 notifications enabled |
| ESP32 text-print live test | INIT/A/B/START/140 raster/END writes were issued on handle `0x0025`; no paper was emitted |
| ESP32 transport fix retest | Service discovery found FFE1 `0x0025` and FFE2 `0x0026`; MTU 512 negotiated; INIT/A/B/START writes returned `ESP_OK` |
| ESP32 solid-raster/density retest | 140 solid rows plus `5A0C07` were sent at MTU 128 with `ESP_OK` command and line writes; no paper emitted |
| ESP32 FFE2 descriptor enumeration | FFE2 handle `0x0026` descriptor query returned status 10/count 0; no cached CCCD was exposed |
| ESP32 explicit disconnect behavior | 5-second startup auto-connect verified; pressed Disconnect remained off for 12 seconds; Connect restored GATT; unexpected disconnect reconnection is implemented with a 2-second delay |
| ESPHome external component | Added `components/thermo_printer` with FFE1/FFE2 discovery, notification callbacks, text raster generation, print state sequencing, and GitHub external-source configuration |
| ESPHome external-component live test | GitHub import compiled and OTA uploaded; live sequence sent INIT/A/B/START/line 0/line 139/END on FFE1 handle `0x0025`, all write callbacks reported status 0 |
| External-component handshake correction | INIT/A/B/START sequencing changed from fixed 100 ms advancement to `5A01`/`5A0A`/`5A0B` response-driven transitions with 500 ms bounded retries; live paper retest pending |
| OTA deployment retest | Firmware commit `137f1a19fbf88d548c4307b978a8b8a9591c6b98` compiled and uploaded successfully; reboot returned BLE state ESTABLISHED |
| Live response-driven retest | Repeated INIT writes at FFE1 handle `0x0025` returned status 0; no FFE2 `5A01` notification arrived, status remained BUSY, and no paper emitted |
| Full bounded-retry retest | Service discovery used FFE1 `0x0025` and FFE2 `0x0026`; MTU 128 was accepted, INIT/A/B/START/140 raster/END all wrote with status 0, and no FFE2 frame was logged; notification registration had been skipped during fallback UUID lookup |
| FFE2 CCCD root finding | Fallback notification registration invoked `esp_ble_gattc_register_for_notify` and returned ESP_OK initially, but the callback returned status 135 and descriptor lookup returned status 10; the component now writes CCCD descriptor `0x0027` with `01 00` explicitly |
| Unconditional CCCD correction | The latest live run showed FFE2 lookup was non-null, so the old fallback-only CCCD branch was not executed; service discovery now writes CCCD `0x0027` unconditionally after notification registration |
| Latest physical print retest | FFE2 callback remained status 135 after direct CCCD `0x0027` write; no FFE2 notify frames were observed. FFE1 handle `0x0025` accepted INIT/A/B/START/140 raster lines/END with status 0 and status sensor reached DONE, but thermal paper emission remained unconfirmed |
| One-line HCI replay | Windows/Bleak sent exact captured 57-byte line 20 frame `550014...F1FF` after init/0x5A0A/0x5A0B/start and received `5A05`, end echo `5A04`, and completion `5A06008C0100000000000000` |
| Live ESP32 one-line retest | BLE auto-connect restored ESTABLISHED after disconnect; exact captured line 20 write returned status 0, END returned status 0, and status reached DONE, but FFE2 remained status 135 and no thermal paper was emitted |
| Exact 140-line replay implementation | The component embeds all 140 HCI-captured 53-byte raster payloads and each captured line interval; it sends them as exact 57-byte 55-line frames after the established INIT/A/B/START sequence |
| CCCD callback fix | ESP-IDF descriptor writes report completion through `ESP_GATTC_WRITE_DESCR_EVT` using `param->write`; the component now schedules CCCD 0x0027 write 100 ms after registration and logs the descriptor write status |
| Handshake repeat finding | The exact replay fallback previously sent each of INIT/A/B three times when notifications were missing; the captured app sends each handshake once, so the state machine now advances once per 500 ms timeout |
| Completion timing fix | END is no longer sent 1 second after the raster stream; the component waits up to 30 seconds for 5A06 completion and uses END as the timeout fallback |
| Live completion-wait retest | The one-shot exact replay sent 140 captured line frames and waited for completion instead of sending END after 1 second; no 5A06 frame or physical paper movement was observed |
| B-to-START timing | Captured host timestamps measured 42225 ms from 5A0B write to START write. ESP fallback now uses this interval until FFE2 5A0B notification becomes available |
| Windows/ESP isolation | Windows/Bleak printed/moved paper while ESP32 was disconnected and received the completed print sequence. ESP exact replay with all 140 frames reached DONE but did not move paper |
| FFE2 subscribe isolation | ESP-GATT registration for FFE2 0x0026 returned ESP_OK but callback status 135; 0x2902 descriptor discovery returned status 10/count 0; no usable CCCD handle was found |
| ESP32 slowed raw raster | 50 ms line pacing; INIT/0x5A0A/0x5A0B/START/line 0/line 139 returned `ESP_OK`; no FFE2 status or physical paper emission was confirmed |
| ESP32 MTU/CCCD retest | Local/requested MTU reached 128; direct FFE2 registration and CCCD `0x0027` write returned `ESP_OK`; no FFE2 status notification or confirmed paper output was observed |
| Windows protocol isolation replay | Received `5A01`, `5A0A`, `5A0B`, `5A02`, and `5A06008C0100000000000000` from the same printer; ESP rerun timed out waiting for `5A06` |
| Home Assistant custom integration build | 22 Python frame, raster, capture, and integration metadata tests passed; RPi physical print test is pending |
| Live Home Assistant installation | 2026-12-26: `/config/custom_components/thermo_printer_ble` was installed through the File editor, config entry `thermo_printer_ble:RZWZ` reached `loaded`, status and two button entities plus three print actions were available; status remained `UNKNOWN` before a print-triggered BLE connection |

The first `python .\BTTest.py bitmap-byte-ruler` launch missed the printer with
`BleakDeviceNotFoundError`. A 20-second rediscovery found `26:08:13:00:7C:16`; the retried print
completed at `5A06008C0100000000000000`.

## Synthetic bitmap test page

The replay script can send a 140-row synthetic page with 53-byte raster payloads:

```powershell
python .\BTTest.py bitmap-test
```

The top of the page contains repeated bands for blank and solid payloads, `0xAA`/`0x55` checkboards, MSB/LSB checkboards, left/right halves, first/last-byte bit markers, and a middle-byte marker. This is intended to distinguish 424-dot row interpretation, byte orientation, and bit orientation. All rows use the established `55` frame prefix, 2-byte line number, 53-byte payload, and trailing `00`.

### Isolated endianness tests

The first isolated test identifies within-byte bit order:

```powershell
python .\BTTest.py bitmap-bit-order
```

The top of the page uses payload byte 0 and the bottom uses payload byte 52. Each edge has an
`0xFF` reference band followed by one band for each of `0x01`, `0x02`, `0x04`, `0x08`, `0x10`,
`0x20`, `0x40`, and `0x80`.

The next isolated test identifies horizontal payload-byte order and usable raster width:

```powershell
python .\BTTest.py bitmap-byte-ruler
```

It marks one 53-byte payload slot at a time in two-row steps, from byte 0 through byte 52.

The byte-ruler photo produced a left-to-right diagonal sweep. The next test repeats every bit
value across all 53 payload bytes:

```powershell
python .\BTTest.py bitmap-bit-grid
```

The top section uses `0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80`; the bottom section uses
the values in reverse. This makes the printer's within-byte dot order observable across the full
424-dot row width.

If the full-width grid is too dense, the isolated adjacent-byte lane test is available:

```powershell
python .\BTTest.py bitmap-bit-lanes
```

Payload bytes 0–7 contain the ascending and descending bit ladders in separate bands, while byte
26 and byte 52 remain fixed as alignment markers.

The adjacent-byte lane photo establishes the within-byte convention directly: `0x01` appears at
the right side of a byte and `0x80` at the left side, consistent with MSB-first raster data.
The payload byte stream is interpreted left-to-right in the print plane.

For the row-direction check:

```powershell
python .\BTTest.py bitmap-row-ruler
```

Row 0 through row 139 are binary-coded in payload byte 0 with `0x01` as the lowest bit. Payload
byte 26 and byte 52 are alignment markers, every tenth row has a second marker, and rows 0 and 139
are full-width references.

The 140-row ruler photo showed a continuous vertical binary column and continuous reference
columns. It is consistent with top-to-bottom row numbering, but the recognizable combined layout
print is the final check for exact position.

### Combined 424×140 layout test

```powershell
python .\BTTest.py bitmap-layout
```

The layout combines an outer border, center cross, horizontal bands, four corner blocks, and
periodic vertical row markers. It is intended to validate byte order, MSB-first bit order, dot
polarity, top-to-bottom line order, and 424-dot row width in a single photo.

### Combined-layout photo observations

Verified:

- Top/bottom and left/right borders are present.
- The center vertical feature is present.
- Horizontal bands and side/corner blocks are recognizable.
- Right-edge payload reaches the expected right-side region.
- Basic 424-dot row, 53-byte payload, polarity, byte order, and line-order assumptions are
  internally consistent with the photo.

Unresolved:

- Exact lower-page residual noise and why the captured replay remains visually distorted.
- Whether the 53-byte payload width is exactly 424 dots across the full print, or includes an
  internal alignment shift.
- Whether replay corruption is due to Windows/WinRT BLE transport, packet timing, MTU, or a
  proprietary raster arrangement not fully captured.

### Synthetic bitmap photo observations

The synthetic page was sent with a Windows/Bleak MTU of 512 and completed at
`5A06008C0100000000000000`.

Verified from the printed photo:

- A 53-byte payload band of `0xff` prints as a dark region.
- A 53-byte payload band of `0x00` remains blank.
- The left-half and right-half payload bands print on distinguishable left and right regions.
- Horizontal bands and alternating-payload bands are clearly separated, confirming that payload
  data reaches the raster rows rather than only being accepted for transport.

Not established by this photo:

- Whether the 53-byte payload represents exactly 424 MSB-first dots or a closely related raster
  arrangement.
- Whether the visible sparse bands correspond to a byte-orientation reversal, a bit-orientation
  reversal, horizontal scaling, row mapping, or a combination.
- Exact positions of the middle and final payload-byte markers.

### ESP32 master implementation evidence

The ESPHome device `esphome-thermo-printer-master` was OTA-flashed with ESP-IDF, the
`esp32_ble_tracker`/`ble_client` configuration, FFE2 notification text sensor, and FFE1 write
buttons/API actions.

Live boot facts:

- Master MAC: `3C:71:BF:FE:5C:5C`
- Master IP: `192.168.0.143`
- Printer MAC: `26:08:13:00:7C:16`
- BLE client state: `ESTABLISHED`
- FFE0 service: configured
- FFE1 write characteristic: configured
- FFE2 notify characteristic: registered with notifications `YES`
- OTA deployed ESPHome version: `2026.12.2`
- OTA upload exit code: `0`

This establishes the ESP32 master GATT connection and notification registration. FFE1 write
execution remains to be confirmed by pressing a frame action and observing both device logs and
printer status notifications.

### ESP32 text-print live result

Live native-API text test:

- Text: `Hello Thermo Printer`
- Printer BLE state: `ESTABLISHED`
- FFE1 write handle: `0x0025`
- FFE2 notify handle: `0x0026`
- Direct INIT, 0x5A0A, 0x5A0B, start, 140 raster lines, and end were issued
- No `LINE ... not written` warning was emitted
- No `5A06` or `5A07` notification was observed
- No paper was emitted

The FFE1 handle and raw write path are verified only as ESP-IDF handle values and write calls;
successful physical printing is not yet verified.

### ESP32 text-print frame evidence

A live native-API test set `Thermo Printer Text` to `Hello Thermo Printer` and pressed
`Thermo Printer Print Text`.

Verified in ESP32 logs:

- BLE client state: `ESTABLISHED`
- FFE1 fallback handle used for direct writes: `0x0025`
- INIT, 0x5A0A, 0x5A0B, and 5A04 start frames were issued while connected
- All 140 raster line indices were issued from `0x0000` through `0x008B`
- No line-write warning was emitted for lines 0 through 139
- The 5A04 end frame was issued after raster transmission

Not verified:

- Whether FFE1 handle `0x0025` is the correct printer-relative handle on every connection
- Whether FFE2 handle `0x0026` delivers notifications
- Whether `5A06` or `5A07` is emitted during ESP32 text prints
- Whether the rendered 5×7 text is visually readable on thermal paper

## Known unresolved points

1. Why the replay is visually distorted.
2. Whether Android MTU 128 is necessary for the printer to interpret the stream.
3. Whether Windows WinRT is fragmenting or padding writes differently.
4. Whether every captured 53-byte raster payload byte is reconstructed correctly by a future image renderer.
5. Whether `0x5A0C` is required for each print job or only for tuning density.
6. Whether ESP32/ESP-IDF reproduces Android MTU/raster fidelity or the same Windows replay distortion.
7. Whether the 5-minute inactivity power-off can be disabled or reset by a supported setting or protocol mechanism.
8. Whether the printer can remain powered and BLE-connected while charging; whether this is a firmware, power-path, or BLE behavior is unresolved.
9. Whether the Raspberry Pi OS Bluetooth adapter reproduces Windows/Bleak output, notification reception, MTU behavior, and exact captured timing.

## Recommended next platform

Test the same captured job on the Raspberry Pi through the custom integration first:

- Install the custom integration under `/config/custom_components/`.
- Ensure the printer is reachable from the RPi Bluetooth adapter.
- Use `thermo_printer_ble.replay_capture`.
- Record RPi MTU negotiation, every FFE2 notification, write failures, and paper movement.
- Compare RPi line timing and output with the verified Windows/Bleak replay.

ESP32 remains a fallback isolation platform:

- Direct `ble_client` connection.
- `0xFFE1` write characteristic.
- `0xFFE2` notify characteristic.
- write-without-response only.
- no automatic payload modification.
- debug logging for MTU and every notify frame.
- 57-byte line writes or tested 20-byte chunk variants.
- monitoring for inactivity timeout and charging-cable power transitions.

This will isolate printer protocol issues from Windows/WinRT behavior.


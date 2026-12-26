# Thermo Printer BLE Protocol Notes

This document describes the currently established behavior of the Thermo Printer BLE protocol.
It is reverse-engineered evidence, not an official protocol specification. A field is decoded
only where enough live observations or captured data support that interpretation.

The integration should be treated as protocol research code. Preserve raw frame values and
log notifications while debugging. Do not assume that an unknown `0x5A` prefix has the same
meaning on every printer model or firmware revision.

## Evidence levels

Use these levels when interpreting findings:

| Level | Meaning |
|---|---|
| Verified | Reproduced by live GATT discovery or a physical print test |
| Captured | Present in the bundled BTSnoop HCI capture |
| Implemented | Used by the integration, but not independently decoded |
| Hypothesis | Plausible explanation that has not been confirmed |
| Unresolved | No reliable conclusion exists yet |

## Device discovery

The device may advertise the local name:

```text
Thermo Printer
```

The Home Assistant config flow:

1. Filters Bluetooth discoveries by the local name `Thermo Printer`.
2. Uses the discovered address as the config-entry unique ID.
3. Offers manual address entry if no discovery is available.

Do not assume the MAC address remains stable. Before using the integration, verify that the
address reported by Bluetooth discovery belongs to the intended printer.

## GATT service and characteristics

The established custom GATT layout is:

| Role | UUID | Verified behavior |
|---|---|---|
| Service | `0000ffe0-0000-1000-8000-00805f9b34fb` | Service container |
| Write | `0000ffe1-0000-1000-8000-00805f9b34fb` | Write commands and raster lines |
| Notify/status | `0000ffe2-0000-1000-8000-00805f9b34fb` | Handshake, status, pause, and completion notifications |

The short 16-bit UUIDs are:

```text
0xFFE0  service
0xFFE1  write characteristic
0xFFE2  notify/status characteristic
```

### FFE1 write characteristic

Verified behavior:

- Write-without-response is required.
- Write-with-response is unsupported by the tested printer.
- Individual frames are 3, 12, or 100 bytes.
- One line frame is 100 bytes.

Sending a write-with-response request can fail with a GATT write-not-permitted error. The
integration always uses:

```python
await client.write_gatt_char(
    WRITE_CHARACTERISTIC_UUID,
    frame,
    response=False,
)
```

### FFE2 notify characteristic

FFE2 is used for:

- Init response
- Handshake A and B responses
- Printer start/end acknowledgement
- Pause/cooling notification
- Print completion
- Other status information

Subscribe to FFE2 before sending INIT. Notification subscription can fail or be unavailable
through some BLE transports. The integration uses bounded waits and fallback timing rather than
blocking indefinitely.

### CCCD and notifications

Some BLE stacks expose FFE2 but do not expose or enable its notification descriptor correctly.
After discovering FFE2, use the platform's normal notification registration API and verify that
notifications are received. The exact descriptor handle is platform-specific and should not be
hard-coded.

If no FFE2 notifications arrive:

- Confirm FFE2 was subscribed successfully.
- Record every GATT write result.
- Verify that FFE1 writes are reaching the expected characteristic.
- Record the negotiated MTU and BLE backend.
- Try a direct-RPi Bleak connection before changing protocol timing.
- Do not infer success from BLE write status alone; a write status only proves transport delivery.

## MTU and write transport

Captured and live observations have shown differing negotiated MTU behavior:

- Android capture: ATT MTU exchange ending at MTU 128.
- Windows/Bleak: negotiated MTU/PDU 512.
- Individual line frames are 100 bytes, so the negotiated MTU must be at least 103.

MTU remains relevant to adapter and OS transport behavior. Debugging should record:

```text
negotiated MTU
BLE backend
OS/adapter
number of active BLE connections
write characteristic properties
notification characteristic properties
```

Do not silently change a 100-byte line frame to chunks unless physical-device experiments and
packet capture prove that chunking is required.

## Print state machine

The integration follows this logical state sequence:

```text
DISCONNECTED
    |
CONNECT
    |
subscribe FFE2
    |
send INIT
    |
wait for 5A01
    |
send 5A0A handshake
    |
wait for 5A0A
    |
send 5A0B handshake
    |
wait for 5A0B
    |
send START
    |
send 140 raster lines
    |
wait for 5A06
    |
send END
```

The normal implementation waits for notifications, but bounded fallbacks are used so a missing
notification does not leave the integration in a permanent state.

## Init frame

Exact established INIT:

```text
5A0100000000000000000000
```

Properties:

- Length: 12 bytes
- Prefix: `5A01`
- Wait notification: `5A01`
- Timeout: 3 seconds

In the current integration, missing INIT confirmation is logged and the sequence continues once.

A captured INIT response was observed with printer identity/status bytes, for example:

```text
5A010003000000000000000100
```

The exact meaning of all response fields is not established. Treat it as status data only.

## Handshake A

Exact host frame:

```text
5A0AFCE4AB390E50BD8E0308
```

Properties:

- Length: 12 bytes
- Prefix: `5A0A`
- Wait notification: `5A0A`
- Timeout: 3 seconds

Captured response prefix and frame:

```text
5A0A8F595C3DF4EB020DFED1
```

The response confirms that this command reached the printer in the captured session, but the
response fields are not fully decoded.

## Handshake B

Exact host frame:

```text
5A0B78DC8B7737EF1D9CDD96
```

Properties:

- Length: 12 bytes
- Prefix: `5A0B`
- Wait notification: `5A0B`
- Timeout: 3 seconds

A captured ready response:

```text
5A0B01000000000000000000
```

The `01` in the first response position is associated with the printer being ready, but no more
specific decoded meaning has been established.

## B-to-START timing

Captured host timestamps measured approximately 42.225 seconds between the 0x5A0B write and the
START frame.

The integration therefore:

1. Sends 0x5A0B.
2. Waits up to 3 seconds for `5A0B`.
3. If no notification arrives, waits 42.225 seconds.
4. Sends the START frame.

This fallback is captured behavior, not a proven protocol requirement. It is retained to avoid
starting too early when notifications are unavailable.

Debug recommendation: timestamp each host write and every notification in milliseconds and
microseconds. Compare measured intervals with the captured 42.225-second value.

## Start frame

Exact 140-row start frame:

```text
5A04008C0000FF0000000000
```

Properties:

- Length: 12 bytes
- Prefix: `5A04`
- Mode byte: `00`
- Bytes `008C` are the number of line frames (140 frames, 280 dot rows).
- Byte 6 (`FF` here) is the largest number of black dots in any 48-byte dot row, capped at 255.
  It matches all four captured jobs (`FF`, `6D`, `8E`, `A0`).
- Wait for raster stream delivery after the start frame.

The implementation builds the line-frame count into the start and end frames. Captured
292/184/212-frame jobs use counts `0124`, `00B8`, and `00D4`. Replay sends the captured frames
unchanged.

The printer has also echoed start/end frames through FFE2:

```text
5A04...
```

Do not treat every FFE2 `5A04` frame as completion. Completion uses `5A06`.

## Density commands

The capture contains `5A0C05`, `5A0C06`, `5A0C06` and later `5A0C03`, `5A0C02`, `5A0C01`,
sent about 0.2 s apart and several seconds before START. This looks like a density slider being
moved in the app, not part of a print job. The `5A02` status byte at offset 7 changed from `06`
to `01` after the second group, so the setting appears to persist on the printer. Text printing
does not send these commands.

## Raster line frame

A line frame is exactly 100 bytes and holds two dot rows:

```text
55 | 2-byte line number | 48-byte dot row | 48-byte dot row | 00
```

The line-number field is 2 bytes, most significant byte first, and counts frames:

```text
frame 0:   0000
frame 20:  0014
frame 139: 008B
```

Requirements:

```text
line number: 0 through (frame count - 1)
dot row: exactly 48 bytes (384 dots)
total line frame: exactly 100 bytes
frames: exactly the start-frame count
```

A raster with an odd number of dot rows is padded with one blank row.

### Earlier 57-byte error

Earlier versions used 57-byte frames. That was a parsing error: the Android HCI log splits each
100-byte write into two ACL fragments, and only the first was read. The printer then received
just 6 bytes of every second dot row and printed leftover buffer contents from dot 48 onward.
This is the noise seen on blank, text, and diagnostic pages. Any BTSnoop parser must reassemble
ACL continuation packets (packet boundary flag `01`).

Verified on 2026-12-26 with physical prints: with 100-byte frames, the blank page, text printing
(including longer text), and capture replay all pass.

## Raster semantics

The synthetic tests established:

- A dot row is 48 bytes, or 384 dots.
- Byte `0xFF` is a printed/solid region.
- Byte `0x00` is blank.
- Payload bytes are interpreted left-to-right.
- Within a byte, `0x01` is right, and `0x80` is left.
- This is consistent with MSB-first dot interpretation.
- Dot rows progress top-to-bottom.

For a dot index `x`, row encoding uses:

```text
byte_index = x // 8
bit_index = 7 - (x % 8)
row[byte_index] |= 1 << bit_index
```

This convention is encoded by `build_text_rows()` and synthetic raster helpers.

## Line timing

The integration supports two timing modes:

1. Synthetic/text jobs: one line frame every 10 ms. The app averaged 11-14 ms, in bursts.
2. Captured replay: extracted capture intervals.

The captured BTSnoop parser:

- Reassembles fragmented HCI ACL packets.
- Reads host ATT opcode `0x52` writes.
- Filters writes by the captured write ATT handle.
- Starts after the captured INIT command.
- Extracts the 100-byte `0x55` frames.
- Computes relative host-write intervals.
- Replays the first frame interval list as `line_delays`.

The bundled capture is in:

```text
custom_components/thermo_printer_ble/captures/btsnoop_hci.log
```

The capture is only a replay/debug reference. It is not a universal image for every printer.

## 5A07 pause notification

Notification prefix:

```text
5A07
```

Interpretation:

- Thermal-head cooling/pause notification
- Handler should pause raster delivery

Established pause behavior:

```text
pause approximately 590 ms
clear notification state
continue raster delivery
```

The exact meaning of all 0x5A07 fields is not established.

## Completion notification

Confirmed completion frame:

```text
5A06008C0100000000000000
```

Properties:

- Prefix: `5A06`
- Observed meaning: print completion
- Wait timeout: 30 seconds

The integration waits for `5A06` after the raster stream, then sends END whether completion
arrived or timed out.

## Flow control and resend

Observed on 2026-12-26 during a 196-frame job sent at 10 ms per line:

```text
5A0400C40000390000000000   START echo
5A0800000000000000000000   about 1.7 s later
5A0500AC0100000000000000   about 0.9 s after 5A08
5A0600C40100000000000000   about 6 s later, request unanswered
```

The paper stopped at dot row 344, which is line frame `0x00AC`.

- `5A05 LLLL`: resend line frames starting at number `LLLL` (big-endian).
- `5A08`: printer cannot take more lines (inferred from the sequence above). The integration
  stops sending until `5A05` arrives, or resumes after 5 seconds.

A `5A05` can arrive after the last line frame was sent, so the integration keeps serving
resend requests until `5A06`.

Do not mark a print successful merely because every 100-byte line write was accepted. Physical
paper movement or a matching `5A06` notification is stronger evidence.

## End frame

Exact end frame:

```text
5A04008C0100000000000000
```

Properties:

- Length: 12 bytes
- Prefix: `5A04`
- Mode byte: `01`
- Sent after completion or 30-second completion timeout

The status sensor is updated as:

```text
DONE           5A06 received and END sent
PRINT_TIMEOUT  no 5A06 before timeout
DISCONNECTED   BLE disconnected
ERROR          exception or print failure
```

## Notification prefix summary

| Prefix | Established meaning |
|---|---|
| `5A01` | INIT/handshake response |
| `5A02` | Battery/paper/charging/status information; fields not fully decoded |
| `5A04` | Print-session start/end acknowledgement |
| `5A05` | Resend line frames from the given number |
| `5A06` | Print completion |
| `5A07` | Pause/cooling notification |
| `5A08` | Printer buffer full (inferred) |
| `5A0A` | Handshake A response |
| `5A0B` | Handshake B/ready response |

An unknown `5Axx` prefix should be logged and not assumed to be success or failure.

## Optional 5A0C density command

A public test used:

```text
5A0C07
```

This command is commonly associated with density/black-level behavior. It was not present in
the captured official print job. Live tests did not establish that it improves the result.

The integration exposes the test only through the Print blank density-test button and
`thermo_printer_ble.print_blank_density_test` action. It sends `5A0C07` after the 0x5A0B
handshake and before START, using an all-zero 384×140 raster. It does not add the density frame
to baseline print, text, test-page, diagnostic, blank-page, or capture-replay sequences.

Blank density-test physical result: the all-zero raster still printed dense speckling across
the central paper area. The tested `5A0C07` frame did not remove or obviously reduce the noise.
It remains excluded from normal print sequences and is retained only as a controlled test action.

### New multi-job Android capture

A local capture is stored at `captures/btsnoop_hci.log` and is excluded from source by
`.gitignore`. It is not the bundled replay capture in
`custom_components/thermo_printer_ble/captures/btsnoop_hci.log`.

Evidence for the new capture:

- File size: 265590 bytes.
- SHA-256: `ab17030eb69b2b7ee9af3a951f31be3e6a6a3fda550645edb090472f90715ec8`.
- It contains four complete 5A04 start/raster/5A06/5A04 end sessions.
- Raster heights and start frames:
  - 140 rows: `5A04008C0000FF0000000000`
  - 292 rows: `5A04012400006D0000000000`
  - 184 rows: `5A0400B800008E0000000000`
  - 212 rows: `5A0400D40000A0000000000`
- The 292-row job was preceded by host writes `5A0C05`, `5A0C06`, and `5A0C06`.
- The 184-row job was preceded by host writes `5A0C03`, `5A0C02`, and `5A0C01`.
- The 212-row job was sent without a new 5A0C command after the preceding setting sequence.
- Every complete start/raster/end session received a matching 5A06 completion notification.

Reconstructed payloads confirm that the capture includes the existing 140-row "To Do List"
page and three later app print jobs: "Enter Text", a heart-with-"test" design, and a heart
speech-bubble design. The capture does not establish a direct mapping from 5A0C values to
human labels such as light, medium, or dark; those values remain unresolved protocol fields.

For future debugging:

- Do not send `5A0C07` as part of the baseline sequence.
- Capture the printer state before and after the command.
- Test one density value at a time.
- Record whether output darkness, row spacing, or thermal behavior changes.
- Do not infer that a setting is supported if only an FFE1 write status is received.

## Text rendering

Text is rendered in 384 dots with two bundled ThermoSlab 1-bit bitmap fonts:

- `title`: ThermoSlab Bold 12×24-dot matrix, 12-dot advance
- `body`: ThermoSlab Regular 10×20-dot matrix, 10-dot advance

Behavior:

- Plain text uses the title font for backward compatibility.
- Structured layouts can combine title and body sections.
- The raster height follows the rendered lines, with a 16-row margin above and below.
- Lines wrap at each font's native advance width.
- Uppercase and lowercase ASCII/Czech characters are preserved.
- Printable ASCII and common Czech/typographic special characters are supported.
- Unsupported characters become `?`.
- Newlines create new raster lines.
- Glyph columns are packed MSB-first.

The integration does not implement:

- ESC/POS rendering
- Arbitrary font selection
- Downloaded image conversion
- Barcode/QR generation
- Paper-size adjustment
- Proportional text

Standard ESC/POS payloads have been tested and did not print text with the established protocol.

## Synthetic raster tests

The reverse-engineered layout can be tested with:

- Full blank/solid bands
- `0xAA`/`0x55` bands
- First-byte and last-byte markers
- Horizontal byte rulers
- Full-width bit grids
- Isolated adjacent-byte lanes
- 140-row binary numbering
- Combined border/cross/band/corner layout
- Right-edge byte markers and 376-to-383-dot zone markers

The `build_text_rows()` helper does not prove that all thermal printer models interpret raster
data identically. Use a new GATT capture if visual output differs.

The diagnostic raster is available from the Print diagnostic page button and
`thermo_printer_ble.print_diagnostic_page` action. It marks the left and right edges, selected
32-dot ruler positions, the 376-to-383-dot zone, and individual right-edge markers. It is intended
to distinguish payload defects from printer-head or thermal-artifact defects. The bundled
captured raster remains unchanged so replay behavior can still be compared against the original
capture.

The latest physical diagnostic image showed broad speckling outside the isolated edge markers.
The sparse pattern therefore did not isolate the problem to the original captured payload. A
384×140 zero-payload blank page is available from the Print blank page button and
`thermo_printer_ble.print_blank_page` action. It should be used before changing raster width or
adding denoising; speckles on the blank page would point to thermal, BLE transport, or printer
behavior rather than the source bitmap bytes.

Blank-page physical result: speckles remain with every payload byte set to `0x00`. The cause
was later found to be truncated 57-byte line frames; see "Earlier 57-byte error".

## Capturing a new printer job

To capture a future print job:

1. Install/enable the HCI BTSnoop capture on the Android or Linux host.
2. Use the official app or a controlled test client.
3. Record the complete init/handshake/start/lines/end transaction.
4. Export a fresh BTSnoop file.
5. Use one printer model, firmware, app version, and BLE backend per capture.
6. Record MTU, notification values, host writes, timestamps, and physical paper output.
7. Compare the write ATT handle and notify ATT handle.
8. Extract each frame verbatim before changing it.

Do not mix a new printer capture with the bundled capture without noting firmware/model
differences.

## Debugging a failed print

Record these items in order:

```text
printer reachable/advertising
BLE backend and adapter
GATT connected
FFE1 write handle
FFE2 notify handle
negotiated MTU
notification subscription success
INIT write result
FFE2 5A01 response
5A0A write result and 5A0A response
5A0B write result and 5A0B response
START write result
line 0 and line 139 write results
5A07 pause frames
5A06 completion frame
END write result
paper movement
```

### Success criteria

Use all available criteria:

1. GATT connection remains established.
2. FFE1 write calls return success.
3. FFE2 handshake responses arrive.
4. 140 line frames reach FFE1.
5. `5A06` completion arrives.
6. END is sent.
7. Thermal paper moves or prints.

### Failure classes

| Symptom | Likely issue class | First debugging step |
|---|---|---|
| Printer not found | Adapter reachability/discovery | Verify address and proximity |
| GATT connect fails | Connection slot, pairing, transport | Retry and inspect BLE backend |
| INIT write fails | Wrong handle/write properties | Re-discover FFE1 |
| No notifications | Subscription/CCCD/descriptor issue | Re-register FFE2 and record result |
| No 5A06 | Handshake or raster stream issue | Log notifications and exact frames |
| Write accepted, no paper | Printer state or BLE transport issue | Use captured replay and compare |
| Distorted image | Raster polarity/layout/timing/transport | Isolate one row or synthetic test |
| Printer sleeps | Device inactivity | Record elapsed idle time |

## Power behavior

Direct observations for the tested device:

- The printer turned off after approximately five minutes of inactivity.
- Connecting charging caused an immediate BLE disconnect in at least one test.

No established protocol command is known to:

- Disable inactivity power-off.
- Re-enable BLE while charging.
- Reset the inactivity timer.

Do not claim that a BLE frame can control charging or inactivity until the command and
notification have been captured and reproduced.

The integration therefore provides two opt-in availability controls:

- **Auto-connect** retries BLE connection after setup or unexpected disconnect.
- **Keep printer awake** writes one zero-payload 100-byte line frame immediately
  after connection and every minute thereafter while the GATT session is connected.

The keepalive frame is `55 0000` followed by 96 zero bytes and `00`. It is not a
complete print job and sends no START or END frame. It is an experimental BLE
activity mechanism, not a confirmed way to disable the printer's hardware timeout.
It does not alter charging behavior and may not prevent an immediate charging
disconnect.

Both switches are disabled by default and persist in the config-entry options.

## Implementation cautions

- Keep a single active GATT connection for the print job.
- Serialize print actions with an async lock.
- Do not reuse a stale Bleak client after disconnect.
- Subscribe to notifications again after reconnection.
- Reset notification state before a new print.
- Do not use write-with-response.
- Keep exact frame bytes unchanged in captured replay.
- Preserve timing unless a test establishes a needed change.
- Set `BUSY`, `DONE`, `PRINT_TIMEOUT`, and `ERROR` visibly.
- Log exception type and BLE write/notification result.
- Avoid modifying the capture parser to fit one byte incorrectly; preserve evidence.

## Future implementation targets

The next useful improvements are:

1. Add a printer-model/firmware field to config entries.
2. Expose a diagnostics/download action without secrets.
3. Add configurable notification timeout and line interval.
4. Record complete BLE trace bundles.
5. Decode 0x5A02 status bytes.
6. Decode 0x5A05, 0x5A07, and 0x5A0C fields.
7. Add a minimal one-line replay action.
8. Compare Android, Windows, Raspberry Pi, and ESP32 transport behavior.
9. Confirm whether the 384-dot printable width is the same for every printer firmware variant.
10. Confirm the inferred meaning of start-frame byte 6.

## Non-goals

This integration should not:

- Embed Home Assistant credentials.
- Embed Wi-Fi credentials.
- Embed MQTT credentials.
- Embed the printer owner/device MAC as a fixed default.
- Claim that partial BLE writes prove successful physical printing.
- Present an unverified density or status field as official behavior.

## Security and privacy for public captures

Before publishing captures:

- Remove or anonymize BLE device addresses.
- Remove host/MAC identity values.
- Remove user-specific names or tokens.
- Remove Wi-Fi/network data.
- Review BTSnoop payloads for device identity/status strings.
- Keep the raw capture only if its payload has been reviewed.

The BTSnoop format can contain bytes beyond the printer frames, including device discovery and
transport metadata. Review the complete file, not only the extracted `0x55`/`0x5A` values.

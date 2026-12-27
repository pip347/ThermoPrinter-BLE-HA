# Changelog

## Unreleased

- Added a persistent Auto-connect switch.
  Auto-connect retries the printer connection after entry setup and unexpected
  disconnection.
- Removed the Keep printer awake feature because live testing showed that it did
  not prevent the printer from disconnecting.
- Long print streams now stop instead of continuing after `5A08` remains unresolved
  for the buffer-full timeout. This prevents a stuck middle-of-page state and
  reports `PRINT_TIMEOUT` without sending more raster lines.
- Documented that charging can disconnect BLE immediately and that no established
  protocol command is known to disable inactivity power-off or control charging.
- Fixed long prints stopping partway (around text line 14): the integration now resends
  line frames when the printer asks with `5A05`, and stops sending while it reports `5A08`.
- Latched printer `5A07` backpressure notifications so later status updates cannot lose
  a required pause before the next raster line. This prevents long print jobs from
  truncating the final part of the line and improves dynamic text reliability.
- Added config-entry selectors to Thermo Printer action fields for easier automation setup.
- Replaced generated/alternate glyph sets with the supplied ThermoSlab BDF fonts.
- Added native Title and Body fonts: ThermoSlab Bold 12x24 and ThermoSlab Regular 10x20.
- Added uppercase/lowercase Czech and printable special-character support.
- Extended `thermo_printer_ble.print_text` with optional structured `sections`.
- Increased the native Text-to-print entity limit to 4096 characters.
- Fixed print noise: line frames are 100 bytes (two 48-byte dot rows plus `00`), not 57. The
  capture parser now reassembles fragmented Bluetooth packets, which also fixes capture replay.
  Verified on the printer with the blank page, longer text, and capture replay.
- Changed line pacing from 50 ms to 10 ms, close to the app's average.
- Fixed long text printouts: the raster is now sized to the text instead of always 292 frames.
- Text printing no longer sends `5A0C` density commands, so it keeps the printer's setting.
- The start-frame byte 6 is now the largest dot count of any dot row (capped at 255) instead of
  `FF`.
- Updated capture extraction to isolate complete jobs.
- Added a native Text-to-print entity and Print text button; restored text is preserved across reloads.
- Added native Connect and Disconnect buttons.
- Added a Print diagnostic page button and `thermo_printer_ble.print_diagnostic_page` action.
- Added a 384-dot edge-marked raster diagnostic pattern for investigating right-edge noise.
- Added a 384x140 zero-payload blank-page test.
- Added an isolated blank-page density test that sends `5A0C07` after the handshake and
  before START, while leaving the baseline and capture replay sequences unchanged.
- Recorded that the latest diagnostic print showed broad speckling beyond the isolated edge
  markers. Captured raster modification is still deferred until a blank-page test establishes
  whether blank payloads or printer/transport behavior produce the noise.
- Recorded the blank-page result: speckles remain when every raster payload byte is zero.
  This isolates the symptom from source bitmap bytes and rules out a raster-denoise-only fix.
- Recorded the 5A0C07 blank-density result: the all-zero raster still prints dense speckling,
  so the tested density frame did not remove the noise.
- Added capture analysis for the local `captures/btsnoop_hci.log`:
  - 265590 bytes, SHA-256 `ab17030eb69b2b7ee9af3a951f31be3e6a6a3fda550645edb090472f90715ec8`.
  - Four complete start/raster/end sessions: 140, 292, 184, and 212 rows.
  - The 292-row job was preceded by `5A0C05`, `5A0C06`, and `5A0C06`.
  - The 184-row job was preceded by `5A0C03`, `5A0C02`, and `5A0C01`.
  - The 212-row job contained no additional density command after the preceding setting sequence.
  - Reconstructed rasters showed "Enter Text", a heart-with-test design, and a heart speech-bubble design.
  - Human-readable labels for the observed 5A0C values remain unresolved.
- Kept the bundled BTSnoop capture and captured raster replay unchanged.
- Documented the diagnostic and connection controls in the README.

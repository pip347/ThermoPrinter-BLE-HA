# Changelog

## Unreleased

- Fixed line frames to match the app: a 48-byte row (384 dots) followed by the first 6 bytes of
  the next row, with no trailing `00`. Replay now sends the captured frames unmodified.
- Changed line pacing from 50 ms to 10 ms, close to the app's average. The slow pacing is the
  suspected cause of the print noise; this still needs physical confirmation.
- Fixed long text printouts: the raster is now sized to the text instead of always 292 rows.
  Glyphs are scaled 4x horizontally and 2x vertically because a row prints two dots tall.
- Text printing no longer sends `5A0C` density commands, so it keeps the printer's setting.
- The start-frame byte 6 is now the largest dot count of any row (capped at 255) instead of `FF`.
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

# Changelog

## Unreleased

- Added native Connect and Disconnect buttons.
- Added a Print diagnostic page button and `thermo_printer_ble.print_diagnostic_page` action.
- Added a 424-dot edge-marked raster diagnostic pattern for investigating right-edge noise.
- Added a 424x140 zero-payload blank-page test.
- Added an isolated blank-page density test that sends `5A0C07` after the handshake and
  before START, while leaving the baseline and capture replay sequences unchanged.
- Recorded that the latest diagnostic print showed broad speckling beyond the isolated edge
  markers. Captured raster modification is still deferred until a blank-page test establishes
  whether blank payloads or printer/transport behavior produce the noise.
- Recorded the blank-page result: speckles remain when every raster payload byte is zero.
  This isolates the symptom from source bitmap bytes and rules out a raster-denoise-only fix.
- Kept the bundled BTSnoop capture and captured raster replay unchanged.
- Documented the diagnostic and connection controls in the README.

"""Focused tests for Thermo Printer raster protocol helpers."""

from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
COMPONENT_ROOT = REPOSITORY_ROOT / "custom_components" / "thermo_printer_ble"


def _load_protocol_module():
    package = types.ModuleType("custom_components")
    package.__path__ = [str(REPOSITORY_ROOT / "custom_components")]
    sys.modules["custom_components"] = package

    thermo_package = types.ModuleType("custom_components.thermo_printer_ble")
    thermo_package.__path__ = [str(COMPONENT_ROOT)]
    sys.modules["custom_components.thermo_printer_ble"] = thermo_package

    const_spec = importlib.util.spec_from_file_location(
        "custom_components.thermo_printer_ble.const",
        COMPONENT_ROOT / "const.py",
    )
    const_module = importlib.util.module_from_spec(const_spec)
    sys.modules[const_spec.name] = const_module
    const_spec.loader.exec_module(const_module)

    protocol_spec = importlib.util.spec_from_file_location(
        "custom_components.thermo_printer_ble.protocol",
        COMPONENT_ROOT / "protocol.py",
    )
    protocol_module = importlib.util.module_from_spec(protocol_spec)
    sys.modules[protocol_spec.name] = protocol_module
    protocol_spec.loader.exec_module(protocol_module)
    return protocol_module


protocol = _load_protocol_module()


class ProtocolFrameTests(unittest.TestCase):
    """Verify dynamic print-frame and captured-replay behavior."""

    def test_140_row_frames_preserve_captured_values(self) -> None:
        self.assertEqual(
            protocol.build_start_frame(140).hex(),
            "5a04008c0000ff0000000000",
        )
        self.assertEqual(
            protocol.build_end_frame(140).hex(),
            "5a04008c0100000000000000",
        )

    def test_dynamic_start_and_end_frames_encode_height(self) -> None:
        start = protocol.build_start_frame(292)
        end = protocol.build_end_frame(292)
        self.assertEqual(int.from_bytes(start[2:4], "big"), 292)
        self.assertEqual(int.from_bytes(end[2:4], "big"), 292)
        self.assertEqual(len(start), 12)
        self.assertEqual(len(end), 12)

    def test_dynamic_line_number_is_supported(self) -> None:
        frame = protocol.build_line_frame(291, b"\x00" * 53)
        self.assertEqual(len(frame), 57)
        self.assertEqual(int.from_bytes(frame[1:3], "big"), 291)

    def test_trailing_40_dots_are_clipped_from_payload(self) -> None:
        payload = b"\xff" * 53
        clipped = protocol.clip_raster_row(payload)
        self.assertEqual(len(clipped), 53)
        self.assertEqual(clipped[:48], b"\xff" * 48)
        self.assertEqual(clipped[48:], b"\x00" * 5)

    def test_text_raster_uses_292_rows_and_visible_glyphs(self) -> None:
        rows = protocol.build_text_rows("HELLO")
        self.assertEqual(len(rows), 292)
        set_bits = sum(
            byte.bit_count()
            for row in rows
            for byte in row
        )
        self.assertGreater(set_bits, 200)
        self.assertTrue(any(rows[index] != b"\x00" * 53 for index in range(130, 155)))

    def test_text_frames_match_captured_292_row_format(self) -> None:
        const = sys.modules["custom_components.thermo_printer_ble.const"]
        self.assertEqual(
            const.TEXT_PRINT_START_FRAME.hex(),
            "5a04012400006d0000000000",
        )
        self.assertEqual(
            const.TEXT_PRINT_END_FRAME.hex(),
            "5a0401240100000000000000",
        )
        self.assertEqual(
            tuple(frame.hex() for frame in const.TEXT_PRINT_DENSITY_FRAMES),
            ("5a0c05", "5a0c06", "5a0c06"),
        )

    def test_bundled_capture_replays_140_rows(self) -> None:
        capture = (
            COMPONENT_ROOT
            / "captures"
            / "btsnoop_hci.log"
        )
        extracted = protocol.extract_capture_job(capture)
        start = extracted[3]
        end = extracted[5]
        rows = extracted[4]
        delays = extracted[6]
        self.assertEqual(int.from_bytes(start[2:4], "big"), 140)
        self.assertEqual(int.from_bytes(end[2:4], "big"), 140)
        self.assertEqual(len(rows), 140)
        self.assertEqual(len(delays), 140)

    def test_local_multi_job_capture_isolated_when_present(self) -> None:
        capture = REPOSITORY_ROOT / "captures" / "btsnoop_hci.log"
        if not capture.is_file():
            self.skipTest("The local multi-job BTSnoop capture is not present")

        expected_heights = (140, 292, 184, 212)
        for job_index, expected_height in enumerate(expected_heights):
            with self.subTest(job_index=job_index):
                extracted = protocol.extract_capture_job(capture, job_index)
                start = extracted[3]
                end = extracted[5]
                rows = extracted[4]
                delays = extracted[6]
                self.assertEqual(int.from_bytes(start[2:4], "big"), expected_height)
                self.assertEqual(int.from_bytes(end[2:4], "big"), expected_height)
                self.assertEqual(len(rows), expected_height)
                self.assertEqual(len(delays), expected_height)


if __name__ == "__main__":
    unittest.main()

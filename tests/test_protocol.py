"""Focused tests for Thermo Printer raster protocol helpers."""

from __future__ import annotations

import asyncio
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


def _load_coordinator_module():
    bleak_module = types.ModuleType("bleak")
    bleak_module.BleakClient = type("BleakClient", (), {})
    bleak_backend_module = types.ModuleType("bleak.backends")
    bleak_device_module = types.ModuleType("bleak.backends.device")
    bleak_device_module.BLEDevice = type("BLEDevice", (), {})
    bleak_retry_module = types.ModuleType("bleak_retry_connector")
    bleak_retry_module.BleakClientWithServiceCache = type(
        "BleakClientWithServiceCache",
        (),
        {},
    )
    bleak_retry_module.establish_connection = lambda *args, **kwargs: None

    homeassistant_module = types.ModuleType("homeassistant")
    homeassistant_components_module = types.ModuleType("homeassistant.components")
    homeassistant_bluetooth_module = types.ModuleType(
        "homeassistant.components.bluetooth"
    )
    homeassistant_bluetooth_module.async_ble_device_from_address = (
        lambda *args, **kwargs: None
    )
    homeassistant_core_module = types.ModuleType("homeassistant.core")
    homeassistant_core_module.HomeAssistant = type("HomeAssistant", (), {})

    sys.modules["bleak"] = bleak_module
    sys.modules["bleak.backends"] = bleak_backend_module
    sys.modules["bleak.backends.device"] = bleak_device_module
    sys.modules["bleak_retry_connector"] = bleak_retry_module
    sys.modules["homeassistant"] = homeassistant_module
    sys.modules["homeassistant.components"] = homeassistant_components_module
    sys.modules["homeassistant.components.bluetooth"] = homeassistant_bluetooth_module
    sys.modules["homeassistant.core"] = homeassistant_core_module

    coordinator_spec = importlib.util.spec_from_file_location(
        "custom_components.thermo_printer_ble.coordinator",
        COMPONENT_ROOT / "coordinator.py",
    )
    coordinator_module = importlib.util.module_from_spec(coordinator_spec)
    sys.modules[coordinator_spec.name] = coordinator_module
    coordinator_spec.loader.exec_module(coordinator_module)
    return coordinator_module


coordinator = _load_coordinator_module()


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

    def test_ble_line_pacing_has_ack_and_safety_margin(self) -> None:
        const = sys.modules["custom_components.thermo_printer_ble.const"]
        self.assertGreaterEqual(const.LINE_INTERVAL_SECONDS, 0.100)
        self.assertGreaterEqual(const.LINE_ACK_SECONDS, 0.250)
        self.assertEqual(const.MAX_PRINT_CHUNK_ROWS, 70)
        self.assertGreaterEqual(const.CHUNK_COOLDOWN_SECONDS, 2.0)

    def test_line_frame_holds_two_dot_rows(self) -> None:
        start, lines, end = protocol.build_job(
            [b"\x01" * 48, b"\x03" * 48, b"\x01" * 48]
        )
        self.assertEqual(len(lines), 2)
        self.assertEqual(start[2:4] + end[2:4], b"\x00\x02\x00\x02")
        self.assertEqual(start[6], 96)
        self.assertEqual(
            lines[0], b"\x55\x00\x00" + b"\x01" * 48 + b"\x03" * 48 + b"\x00"
        )
        self.assertEqual(
            lines[1], b"\x55\x00\x01" + b"\x01" * 48 + b"\x00" * 49
        )

    def test_rebuilt_job_matches_app_capture(self) -> None:
        captures = [(COMPONENT_ROOT / "captures" / "btsnoop_hci.log", 0)]
        local = REPOSITORY_ROOT / "captures" / "btsnoop_hci.log"
        if local.is_file():
            captures += [(local, job_index) for job_index in range(4)]

        for capture, job_index in captures:
            with self.subTest(capture=capture, job_index=job_index):
                extracted = protocol.extract_capture_job(capture, job_index)
                start, frames, end = extracted[3], extracted[4], extracted[5]
                rows = [
                    frame[offset : offset + 48]
                    for frame in frames
                    for offset in (3, 51)
                ]
                self.assertEqual(protocol.build_job(rows), (start, frames, end))

    def test_text_raster_is_sized_to_its_content(self) -> None:
        one_line = protocol.build_text_rows("HELLO")
        two_lines = protocol.build_text_rows("HELLO\nWORLD")
        self.assertEqual(len(one_line), 58)
        self.assertEqual(len(two_lines), 84)
        self.assertTrue(all(len(row) == 48 for row in two_lines))
        self.assertTrue(any(any(row) for row in one_line))

    def test_native_font_sizes_are_distinct(self) -> None:
        title_width, title_height, title_advance, title_line, title_glyphs = (
            protocol.FONT_SPECS["title"]
        )
        body_width, body_height, body_advance, body_line, body_glyphs = (
            protocol.FONT_SPECS["body"]
        )

        self.assertEqual(
            (title_width, title_height, title_advance, title_line),
            (12, 24, 12, 26),
        )
        self.assertEqual(
            (body_width, body_height, body_advance, body_line),
            (10, 20, 10, 22),
        )
        self.assertEqual(set(title_glyphs), set(body_glyphs))
        self.assertEqual(
            {
                "title": protocol.FONT_WEIGHTS["title"],
                "body": protocol.FONT_WEIGHTS["body"],
            },
            {
                "title": "bold",
                "body": "regular",
            },
        )

    def test_layout_sections_use_independent_native_fonts(self) -> None:
        rows = protocol.build_layout_rows(
            [
                {"text": "DATE", "size": "title"},
                {"text": "Příliš žluťoučký kůň.", "size": "body"},
            ]
        )
        self.assertGreater(len(rows), 80)
        self.assertTrue(all(len(row) == 48 for row in rows))
        self.assertTrue(any(any(row) for row in rows))

    def test_layout_rejects_unknown_font_size(self) -> None:
        with self.assertRaises(ValueError):
            protocol.build_layout_rows(
                [{"text": "Invalid", "size": "huge"}]
            )

    def test_czech_precomposed_and_decomposed_text_match(self) -> None:
        precomposed = protocol.build_layout_rows(
            [{"text": "Příliš žluťoučký kůň.", "size": "body"}]
        )
        decomposed = protocol.build_layout_rows(
            [{"text": "Pr\u030ci\u0301lis\u030c z\u030clut\u030couc\u030cky\u0301 ku\u030aň.", "size": "body"}]
        )
        self.assertEqual(precomposed, decomposed)

        for size in ("title", "body"):
            precomposed = protocol.build_layout_rows(
                [{"text": "Příliš žluťoučký kůň.", "size": size}]
            )
            decomposed = protocol.build_layout_rows(
                [{"text": "Pr\u030ci\u0301lis\u030c z\u030clut\u030couc\u030cky\u0301 ku\u030aň.", "size": size}]
            )
            self.assertEqual(precomposed, decomposed)

    def test_upper_and_lowercase_native_glyphs_differ(self) -> None:
        upper = protocol.build_layout_rows([{"text": "A", "size": "body"}])
        lower = protocol.build_layout_rows([{"text": "a", "size": "body"}])
        self.assertNotEqual(upper, lower)

    def test_problematic_reference_fragment_glyphs_are_distinct(self) -> None:
        characters = "1sinhla"
        for size_name, _glyph_spec in protocol.FONT_SPECS.items():
            glyphs = _glyph_spec[4]
            rendered = {char: glyphs[char] for char in characters}
            with self.subTest(size=size_name):
                self.assertTrue(all(any(glyph) for glyph in rendered.values()))
                self.assertEqual(len(set(rendered.values())), len(characters))

    def test_lowercase_descenders_reach_bottom_rows(self) -> None:
        characters = "pgqjy"
        for size_name, (width, height, _advance, _line_height, glyphs) in (
            protocol.FONT_SPECS.items()
        ):
            row_stride = (width + 7) // 8
            with self.subTest(size=size_name):
                for char in characters:
                    glyph = glyphs[char]
                    bottom_band = glyph[
                        (height - 5) * row_stride : height * row_stride
                    ]
                    self.assertTrue(any(bottom_band), char)

    def test_supported_czech_and_special_characters_exist_at_all_sizes(self) -> None:
        czech = "ÁČĎÉĚÍŇÓŘŠŤÚŮÝŽáčďéěíňóřšťúůýž"
        special = " .,!?:;@#$/\\€°–—…“”‘’"
        for size_name, _glyph_spec in protocol.FONT_SPECS.items():
            glyphs = _glyph_spec[4]
            for char in czech + special:
                with self.subTest(size=size_name, char=char):
                    self.assertIn(char, glyphs)
                    if char != " ":
                        self.assertTrue(any(glyphs[char]))

    def test_unsupported_character_uses_question_mark_glyph(self) -> None:
        unsupported = protocol.build_layout_rows(
            [{"text": "\u4e2d", "size": "body"}]
        )
        question = protocol.build_layout_rows(
            [{"text": "?", "size": "body"}]
        )
        self.assertEqual(unsupported, question)

    def test_layout_wraps_before_paper_width(self) -> None:
        title = protocol.build_layout_rows(
            [{"text": "A" * 33, "size": "title"}]
        )
        body = protocol.build_layout_rows(
            [{"text": "A" * 39, "size": "body"}]
        )
        self.assertGreater(len(title), 56)
        self.assertGreater(len(body), 50)

    def test_long_layout_builds_every_line_into_dynamic_frames(self) -> None:
        text = "\n".join(f"Řádek {index}" for index in range(1, 21))
        rows = protocol.build_layout_rows([{"text": text, "size": "body"}])
        start, line_frames, end = protocol.build_job(rows)

        self.assertGreater(len(rows), 440)
        self.assertEqual(int.from_bytes(start[2:4], "big"), len(line_frames))
        self.assertEqual(int.from_bytes(end[2:4], "big"), len(line_frames))
        self.assertEqual(len(line_frames), (len(rows) + 1) // 2)

    def test_long_layout_is_split_into_safe_raster_jobs(self) -> None:
        text = "\n".join(f"Řádek {index}" for index in range(1, 21))
        rows = protocol.build_layout_rows([{"text": text, "size": "body"}])
        chunks = protocol.split_raster_rows(rows)

        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 70 for chunk in chunks))
        self.assertEqual([row for chunk in chunks for row in chunk], rows)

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


class CoordinatorBackpressureTests(unittest.TestCase):
    """Verify that printer pause notifications survive status updates."""

    def test_pause_notification_is_latched_until_consumed(self) -> None:
        class FakeLoop:
            def call_soon_threadsafe(self, callback, *args) -> None:
                callback(*args)

        class FakeHass:
            loop = FakeLoop()

        runtime = coordinator.ThermoPrinterRuntime(
            FakeHass(),
            "AA:BB:CC:DD:EE:FF",
            "Thermo Printer",
        )

        runtime._notification_handler(None, bytearray.fromhex("5A07"))
        runtime._notification_handler(None, bytearray.fromhex("5A02"))

        self.assertTrue(runtime._take_pause_request())
        self.assertFalse(runtime._take_pause_request())

    def test_wait_for_line_ack_accepts_status_notification(self) -> None:
        class FakeLoop:
            def call_soon_threadsafe(self, callback, *args) -> None:
                callback(*args)

        class FakeHass:
            loop = FakeLoop()

        runtime = coordinator.ThermoPrinterRuntime(
            FakeHass(),
            "AA:BB:CC:DD:EE:FF",
            "Thermo Printer",
        )
        runtime._notification_text = ""
        runtime._notification_event.clear()

        async def run_check() -> bool:
            runtime._notification_handler(None, bytearray.fromhex("5A02"))
            return await runtime._wait_for_notification("5A02", 0.250)

        self.assertTrue(asyncio.run(run_check()))


if __name__ == "__main__":
    unittest.main()

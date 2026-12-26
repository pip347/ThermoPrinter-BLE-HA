import json
import importlib.util
import sys
import types
import unittest
from pathlib import Path


def load_integration_protocol():
    package_name = "custom_components.thermo_printer_ble"
    package = types.ModuleType(package_name)
    package.__path__ = [
        str(
            Path(__file__).resolve().parent
            / "custom_components"
            / "thermo_printer_ble"
        )
    ]
    sys.modules.setdefault(package_name, package)

    const_spec = importlib.util.spec_from_file_location(
        f"{package_name}.const",
        package.__path__[0] + "/const.py",
    )
    const_module = importlib.util.module_from_spec(const_spec)
    sys.modules[const_spec.name] = const_module
    const_spec.loader.exec_module(const_module)

    protocol_spec = importlib.util.spec_from_file_location(
        f"{package_name}.protocol",
        package.__path__[0] + "/protocol.py",
    )
    protocol_module = importlib.util.module_from_spec(protocol_spec)
    sys.modules[protocol_spec.name] = protocol_module
    protocol_spec.loader.exec_module(protocol_module)
    return protocol_module


protocol = load_integration_protocol()
END_FRAME = protocol.END_FRAME
HANDSHAKE_A_FRAME = protocol.HANDSHAKE_A_FRAME
HANDSHAKE_B_FRAME = protocol.HANDSHAKE_B_FRAME
INIT_FRAME = protocol.INIT_FRAME
START_FRAME = protocol.START_FRAME
build_layout_test_rows = protocol.build_layout_test_rows
build_line_frame = protocol.build_line_frame
build_text_rows = protocol.build_text_rows
extract_capture_job = protocol.extract_capture_job


class HomeAssistantIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.workspace = Path(__file__).resolve().parent
        self.integration_dir = (
            self.workspace
            / "custom_components"
            / "thermo_printer_ble"
        )

    def test_integration_metadata_is_complete(self):
        manifest = json.loads(
            (self.integration_dir / "manifest.json").read_text(
                encoding="utf-8"
            )
        )

        self.assertEqual(manifest["domain"], "thermo_printer_ble")
        self.assertTrue(manifest["config_flow"])
        self.assertIn(
            {"local_name": "Thermo Printer"},
            manifest["bluetooth"],
        )
        self.assertIn("bluetooth_adapters", manifest["dependencies"])

    def test_text_raster_is_424_by_140(self):
        rows = build_text_rows("Hello Thermo Printer")

        self.assertEqual(len(rows), 140)
        self.assertTrue(all(len(row) == 53 for row in rows))
        self.assertTrue(any(any(byte for byte in row) for row in rows))

    def test_layout_test_page_is_424_by_140(self):
        rows = build_layout_test_rows()

        self.assertEqual(len(rows), 140)
        self.assertTrue(all(len(row) == 53 for row in rows))
        self.assertEqual(rows[0], b"\xff" * 53)
        self.assertEqual(rows[139], b"\xff" * 53)

    def test_line_frame_format(self):
        frame = build_line_frame(139, b"\xaa" * 53)

        self.assertEqual(len(frame), 57)
        self.assertEqual(frame[:3], b"\x55\x00\x8b")
        self.assertEqual(frame[3:-1], b"\xaa" * 53)
        self.assertEqual(frame[-1:], b"\x00")

    def test_protocol_constants(self):
        self.assertEqual(len(INIT_FRAME), 12)
        self.assertEqual(len(HANDSHAKE_A_FRAME), 12)
        self.assertEqual(len(HANDSHAKE_B_FRAME), 12)
        self.assertEqual(len(START_FRAME), 12)
        self.assertEqual(len(END_FRAME), 12)

    def test_bundled_capture_extraction(self):
        capture_path = (
            self.integration_dir
            / "captures"
            / "btsnoop_hci.log"
        )
        if not capture_path.is_file():
            self.skipTest("Bundled capture has not been copied yet")

        (
            init,
            handshake_a,
            handshake_b,
            start,
            line_packets,
            end,
            line_delays,
        ) = extract_capture_job(capture_path)

        self.assertEqual(init, INIT_FRAME)
        self.assertEqual(handshake_a, HANDSHAKE_A_FRAME)
        self.assertEqual(handshake_b, HANDSHAKE_B_FRAME)
        self.assertEqual(start, START_FRAME)
        self.assertEqual(end, END_FRAME)
        self.assertEqual(len(line_packets), 140)
        self.assertEqual(len(line_delays), 140)
        self.assertTrue(all(len(packet) == 57 for packet in line_packets))

    def test_services_yaml_and_entities_exist(self):
        self.assertTrue((self.integration_dir / "services.yaml").is_file())
        self.assertTrue((self.integration_dir / "sensor.py").is_file())
        self.assertTrue((self.integration_dir / "button.py").is_file())


if __name__ == "__main__":
    unittest.main()

import unittest
from pathlib import Path

import BTTest


class BitmapTestFrameTests(unittest.TestCase):
    def test_external_component_layout_and_github_import_exist(self):
        workspace = Path(BTTest.__file__).resolve().parent
        component_dir = workspace / "components" / "thermo_printer"

        self.assertTrue((component_dir / "__init__.py").is_file())
        self.assertTrue((component_dir / "thermo_printer.h").is_file())
        self.assertTrue((component_dir / "thermo_printer.cpp").is_file())
        self.assertIn(
            "github.com/pip347/ThermoPrinter-BLE",
            (workspace / "esphome-thermo-printer-master.yaml").read_text(
                encoding="utf-8"
            ),
        )

    def test_external_component_uses_response_driven_handshake(self):
        workspace = Path(BTTest.__file__).resolve().parent
        cpp = (workspace / "components" / "thermo_printer" / "thermo_printer.cpp").read_text(
            encoding="utf-8"
        )

        self.assertIn('status.rfind("5A01", 0)', cpp)
        self.assertIn('status.rfind("5A0A", 0)', cpp)
        self.assertIn('status.rfind("5A0B", 0)', cpp)
        self.assertIn('status.rfind("5A06", 0)', cpp)
        self.assertIn('case PrintState::WAIT_HANDSHAKE_A:', cpp)
        self.assertIn('this->send_handshake_a_();', cpp)
        self.assertIn('case PrintState::WAIT_HANDSHAKE_B:', cpp)
        self.assertIn('this->send_handshake_b_();', cpp)
        self.assertIn('case PrintState::WAIT_START:', cpp)
        self.assertIn('this->send_start_();', cpp)
        self.assertIn('millis() + 42225', cpp)
        self.assertIn('register_for_notify(this->notify_handle_)', cpp)
        self.assertIn('esp_ble_gattc_write_char_descr', cpp)
        self.assertIn('ESP_GATTC_WRITE_DESCR_EVT', cpp)
        self.assertIn('cccd_write_due_millis_', cpp)
        self.assertIn('esp_ble_gattc_get_all_descr', cpp)
        self.assertIn('ESP_GATT_UUID_CHAR_CLIENT_CONFIG', cpp)
        self.assertIn('subscribe_notifications', cpp)
        self.assertIn('millis() + 30000', cpp)

    def test_one_line_capture_probe_is_configured(self):
        workspace = Path(BTTest.__file__).resolve().parent
        cpp = (workspace / "components" / "thermo_printer" / "thermo_printer.cpp").read_text(
            encoding="utf-8"
        )
        yaml = (workspace / "esphome-thermo-printer-master.yaml").read_text(
            encoding="utf-8"
        )
        bt_test = (workspace / "BTTest.py").read_text(encoding="utf-8")

        self.assertIn("print_capture_line", cpp)
        self.assertIn("Sending exact captured HCI line 20", cpp)
        self.assertIn("auto_connect: true", yaml)
        self.assertIn("Thermo Printer Print Captured Line", yaml)
        self.assertIn("replay-one-line", bt_test)

    def test_exact_capture_replay_is_embedded(self):
        workspace = Path(BTTest.__file__).resolve().parent
        cpp = (workspace / "components" / "thermo_printer" / "thermo_printer.cpp").read_text(
            encoding="utf-8"
        )
        header = (workspace / "components" / "thermo_printer" / "captured_raster.h").read_text(
            encoding="utf-8"
        )
        yaml = (workspace / "esphome-thermo-printer-master.yaml").read_text(
            encoding="utf-8"
        )

        self.assertIn("print_capture_replay", cpp)
        self.assertIn("CAPTURED_RASTER", cpp)
        self.assertIn("CAPTURED_LINE_INTERVAL_MS", cpp)
        self.assertEqual(header.count("{0x"), 140)
        self.assertIn("Thermo Printer Replay Captured HCI", yaml)

    def test_captured_line_20_is_a_nonblank_exact_frame(self):
        _, _, _, _, line_packets, _, _ = BTTest.extract_capture_job(
            BTTest.btsnoop_path
        )

        self.assertEqual(len(line_packets), BTTest.TEST_LINE_COUNT)
        frame = line_packets[20]
        self.assertEqual(frame[0:3], bytes.fromhex("550014"))
        self.assertEqual(len(frame), 57)
        self.assertTrue(any(frame[3:]))

    def test_rows_are_140_complete_payloads(self):
        rows = BTTest.build_bitmap_test_rows()

        self.assertEqual(len(rows), BTTest.TEST_LINE_COUNT)
        self.assertTrue(all(len(row) == BTTest.TEST_PAYLOAD_BYTES for row in rows))

    def test_msb_and_lsb_encode_the_first_pixel_differently(self):
        first_pixel = [False] * BTTest.TEST_WIDTH_DOTS
        first_pixel[0] = True

        msb_payload = BTTest.encode_msb_row(first_pixel)
        lsb_payload = BTTest.encode_lsb_row(first_pixel)

        self.assertEqual(msb_payload[0], 0x80)
        self.assertEqual(lsb_payload[0], 0x01)

    def test_first_and_right_half_regions_have_correct_byte_boundaries(self):
        left = BTTest.msb_solid_region(0, BTTest.TEST_WIDTH_DOTS // 2)
        right = BTTest.msb_solid_region(
            BTTest.TEST_WIDTH_DOTS // 2,
            BTTest.TEST_WIDTH_DOTS,
        )

        self.assertEqual(left[:26], b"\xff" * 26)
        self.assertEqual(left[26], 0xf0)
        self.assertEqual(left[27:], b"\x00" * 26)
        self.assertEqual(right[:26], b"\x00" * 26)
        self.assertEqual(right[26], 0x0f)
        self.assertEqual(right[27:], b"\xff" * 26)

    def test_line_frame_has_exact_prefix_number_payload_and_suffix(self):
        payload = b"\xaa" * BTTest.TEST_PAYLOAD_BYTES
        frame = BTTest.build_line_frame(139, payload)

        self.assertEqual(len(frame), 57)
        self.assertEqual(frame[0:1], b"\x55")
        self.assertEqual(frame[1:3], b"\x00\x8b")
        self.assertEqual(frame[3:-1], payload)
        self.assertEqual(frame[-1:], b"\x00")

    def test_bit_order_rows_mark_only_the_requested_edge_byte(self):
        rows = BTTest.build_bit_order_test_rows()

        self.assertEqual(len(rows), BTTest.TEST_LINE_COUNT)
        marker_rows = [row for row in rows if any(row)]

        self.assertTrue(marker_rows)
        self.assertTrue(
            all(sum(byte != 0 for byte in row) == 1 for row in marker_rows)
        )
        self.assertEqual(rows[0][0], 0xff)
        self.assertEqual(rows[12][0], 0x01)
        self.assertEqual(rows[18][0], 0x02)
        self.assertEqual(rows[68][-1], 0xff)
        self.assertEqual(rows[80][-1], 0x01)

    def test_byte_ruler_marks_one_distinct_byte_per_row_pair(self):
        rows = BTTest.build_byte_ruler_test_rows()

        self.assertEqual(len(rows), BTTest.TEST_LINE_COUNT)
        for byte_index in range(BTTest.TEST_PAYLOAD_BYTES):
            marker_row = rows[byte_index * 2]
            self.assertEqual(marker_row[byte_index], 0xff)
            self.assertEqual(
                sum(byte != 0 for byte in marker_row),
                1,
            )

    def test_bit_grid_repeats_each_value_across_all_payload_bytes(self):
        rows = BTTest.build_bit_grid_test_rows()

        self.assertEqual(len(rows), BTTest.TEST_LINE_COUNT)
        self.assertTrue(all(len(row) == BTTest.TEST_PAYLOAD_BYTES for row in rows))
        self.assertEqual(rows[0], b"\xff" * BTTest.TEST_PAYLOAD_BYTES)
        self.assertEqual(rows[12], b"\x01" * BTTest.TEST_PAYLOAD_BYTES)
        self.assertEqual(rows[18], b"\x02" * BTTest.TEST_PAYLOAD_BYTES)

    def test_bit_lane_forward_and_reverse_are_isolated(self):
        rows = BTTest.build_bit_lane_test_rows()

        self.assertEqual(len(rows), BTTest.TEST_LINE_COUNT)
        forward_row = rows[20]
        reverse_row = rows[40]

        self.assertEqual(
            forward_row[0:8],
            bytes((0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80)),
        )
        self.assertEqual(
            reverse_row[0:8],
            bytes((0x80, 0x40, 0x20, 0x10, 0x08, 0x04, 0x02, 0x01)),
        )
        self.assertEqual(
            forward_row[BTTest.TEST_PAYLOAD_BYTES // 2],
            0xff,
        )
        self.assertEqual(forward_row[-1], 0xff)

    def test_row_ruler_binary_codes_line_numbers_msb_first(self):
        rows = BTTest.build_row_ruler_test_rows()

        self.assertEqual(len(rows), BTTest.TEST_LINE_COUNT)
        self.assertEqual(rows[0][-1], 0xff)
        self.assertEqual(rows[139][-1], 0xff)
        self.assertEqual(rows[1][0], 0x01)
        self.assertEqual(rows[2][0], 0x02)
        self.assertEqual(rows[128][0], 0x80)

    def test_layout_has_borders_center_cross_and_corner_blocks(self):
        rows = BTTest.build_layout_test_rows()

        self.assertEqual(len(rows), BTTest.TEST_LINE_COUNT)
        self.assertEqual(len(rows[0]), BTTest.TEST_PAYLOAD_BYTES)
        self.assertTrue(all(byte == 0xff for byte in rows[0]))
        self.assertTrue(all(byte == 0xff for byte in rows[139]))
        self.assertEqual(rows[20][0], 0xff)
        self.assertEqual(rows[20][-1], 0xff)
        self.assertTrue(any(rows[70][byte_index] != 0x00 for byte_index in range(53)))


if __name__ == "__main__":
    unittest.main()

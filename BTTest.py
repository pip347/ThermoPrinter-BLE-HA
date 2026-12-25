import asyncio
import argparse
import struct
from pathlib import Path

from bleak import BleakClient, BleakScanner

device_address = "26:08:13:00:7C:16"
char_write = "0000ffe1-0000-1000-8000-00805f9b34fb"
char_notify = "0000ffe2-0000-1000-8000-00805f9b34fb"
btsnoop_path = Path(__file__).resolve().parent / "captures" / "btsnoop_hci.log"
TEST_PAYLOAD_BYTES = 53
TEST_LINE_COUNT = 140
TEST_WIDTH_DOTS = TEST_PAYLOAD_BYTES * 8


def scan_thermo_printer(timeout=10.0):
    devices = asyncio.run(BleakScanner.discover(timeout=timeout))
    addresses = []

    for device in devices:
        if (device.name or "") == "Thermo Printer":
            if device.address not in addresses:
                addresses.append(device.address)
                print(device.address)

    return addresses


async def scan_gatt_services(address):
    print("Connecting to:", address)

    async with BleakClient(address) as client:
        print("GATT services:")
        for service in client.services:
            print("SVC", service.uuid)
            for characteristic in service.characteristics:
                print("  CHR", characteristic.uuid, characteristic.properties)


async def test_escpos(address):
    print("Connecting to:", address)

    async with BleakClient(address) as client:
        def notification_handler(characteristic, data):
            print("NOTIFY:", characteristic.uuid, data.hex())

        await client.start_notify(char_notify, notification_handler)
        payload = b"\x1b@Test 123\n\n\n"
        await client.write_gatt_char(char_write, payload, response=False)
        await asyncio.sleep(2)
        await client.stop_notify(char_notify)


def extract_capture_job(path):
    with open(path, "rb") as capture_file:
        data = capture_file.read()
    if data[:8] != b"btsnoop\x00":
        raise ValueError("Not a BTSnoop HCI capture")

    host_writes = []
    host_line_events = []
    offset = 16
    while offset + 24 <= len(data):
        included_length = struct.unpack(">I", data[offset + 4 : offset + 8])[0]
        flags = struct.unpack(">I", data[offset + 8 : offset + 12])[0]
        timestamp_us = struct.unpack(">Q", data[offset + 16 : offset + 24])[0]
        offset += 24
        packet = data[offset : offset + included_length]
        offset += included_length

        if len(packet) < 11 or packet[0] != 2:
            continue

        acl_payload = packet[5:]
        cid = struct.unpack("<H", acl_payload[2:4])[0]
        att = acl_payload[4:]

        if cid != 4 or len(att) < 3 or att[0] != 0x52:
            continue

        handle = struct.unpack("<H", att[1:3])[0]
        if handle == 0x0009 and not (flags & 1):
            value = att[3:]
            host_writes.append(value)
            if len(value) == 57 and value.startswith(b"\x55"):
                host_line_events.append((timestamp_us, value))

    init_index = next(
        (
            index
            for index, value in enumerate(host_writes)
            if value.startswith(b"\x5A\x01")
        ),
        None,
    )
    if init_index is None:
        raise ValueError("Captured init command was not found")

    host_writes = host_writes[init_index:]
    init = host_writes[0]
    handshake_0a = next(
        (value for value in host_writes if value.startswith(b"\x5A\x0A")),
        None,
    )
    handshake_0b = next(
        (value for value in host_writes if value.startswith(b"\x5A\x0B")),
        None,
    )
    start = next(
        (
            value
            for value in host_writes
            if value.startswith(b"\x5A\x04")
            and len(value) == 12
            and value[4:6] == b"\x00\x00"
        ),
        None,
    )
    end = next(
        (
            value
            for value in host_writes
            if value.startswith(b"\x5A\x04")
            and len(value) == 12
            and value[4:6] == b"\x01\x00"
        ),
        None,
    )
    line_packets = [
        value
        for value in host_writes
        if len(value) == 57 and value.startswith(b"\x55")
    ]
    line_times = [timestamp_us for timestamp_us, _ in host_line_events]
    line_delays = [0.0]
    for previous, current in zip(line_times, line_times[1:]):
        line_delays.append((current - previous) / 1_000_000)

    if handshake_0a is None or handshake_0b is None:
        raise ValueError("Captured 0x5A0A/0x5A0B handshake was not found")
    if start is None or end is None:
        raise ValueError("Captured 5A04 start/end packets were not found")
    if len(line_packets) != 140:
        raise ValueError(
            f"Captured {len(line_packets)} line packets; expected 140"
        )

    if len(line_delays) != len(line_packets):
        raise ValueError("Captured line timing count does not match line packets")

    return (
        init,
        handshake_0a,
        handshake_0b,
        start,
        line_packets,
        end,
        line_delays,
    )


def encode_msb_row(active_pixels):
    if len(active_pixels) != TEST_WIDTH_DOTS:
        raise ValueError(
            f"Bitmap row must contain {TEST_WIDTH_DOTS} pixels"
        )

    payload = bytearray(TEST_PAYLOAD_BYTES)
    for dot_index, active in enumerate(active_pixels):
        if active:
            payload[dot_index // 8] |= 1 << (7 - dot_index % 8)
    return bytes(payload)


def encode_lsb_row(active_pixels):
    if len(active_pixels) != TEST_WIDTH_DOTS:
        raise ValueError(
            f"Bitmap row must contain {TEST_WIDTH_DOTS} pixels"
        )

    payload = bytearray(TEST_PAYLOAD_BYTES)
    for dot_index, active in enumerate(active_pixels):
        if active:
            payload[dot_index // 8] |= 1 << (dot_index % 8)
    return bytes(payload)


def msb_solid_region(start_dot, end_dot):
    if not 0 <= start_dot <= end_dot <= TEST_WIDTH_DOTS:
        raise ValueError("Solid-region dot range is out of bounds")

    payload = bytearray(TEST_PAYLOAD_BYTES)
    for dot_index in range(start_dot, end_dot):
        payload[dot_index // 8] |= 1 << (7 - dot_index % 8)
    return bytes(payload)


def build_bit_order_test_rows():
    blank = b"\x00" * TEST_PAYLOAD_BYTES
    rows = []

    def add_band(payload, row_count=4, blank_rows=2):
        rows.extend([payload] * row_count)
        rows.extend([blank] * blank_rows)

    def add_edge_section(byte_index):
        reference = bytearray(blank)
        reference[byte_index] = 0xff
        add_band(bytes(reference), row_count=8, blank_rows=4)

        for value in (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80):
            marker = bytearray(blank)
            marker[byte_index] = value
            add_band(bytes(marker), row_count=4, blank_rows=2)

    add_edge_section(0)
    rows.extend([blank] * 8)
    add_edge_section(TEST_PAYLOAD_BYTES - 1)

    rows.extend([blank] * (TEST_LINE_COUNT - len(rows)))
    if len(rows) != TEST_LINE_COUNT:
        raise RuntimeError("Bit-order test row count does not match protocol line count")
    return rows


def build_byte_ruler_test_rows():
    blank = b"\x00" * TEST_PAYLOAD_BYTES
    rows = []

    for byte_index in range(TEST_PAYLOAD_BYTES):
        marker = bytearray(blank)
        marker[byte_index] = 0xff
        rows.extend([bytes(marker)] * 2)

    rows.extend([blank] * (TEST_LINE_COUNT - len(rows)))
    if len(rows) != TEST_LINE_COUNT:
        raise RuntimeError("Byte-ruler test row count does not match protocol line count")
    return rows


def build_bit_grid_test_rows():
    blank = b"\x00" * TEST_PAYLOAD_BYTES
    rows = []

    def add_band(value, row_count=4, blank_rows=2):
        repeated = bytes([value]) * TEST_PAYLOAD_BYTES
        rows.extend([repeated] * row_count)
        rows.extend([blank] * blank_rows)

    add_band(0xff, row_count=8, blank_rows=4)
    for value in (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80):
        add_band(value)

    rows.extend([blank] * 8)
    for value in (0x80, 0x40, 0x20, 0x10, 0x08, 0x04, 0x02, 0x01):
        add_band(value)

    rows.extend([blank] * (TEST_LINE_COUNT - len(rows)))
    if len(rows) != TEST_LINE_COUNT:
        raise RuntimeError("Bit-grid test row count does not match protocol line count")
    return rows


def build_bit_lane_test_rows():
    blank = b"\x00" * TEST_PAYLOAD_BYTES
    rows = []

    def add_band(payload, row_count=8, blank_rows=4):
        rows.extend([payload] * row_count)
        rows.extend([blank] * blank_rows)

    reference = bytearray(blank)
    reference[0:8] = b"\xff" * 8
    reference[TEST_PAYLOAD_BYTES // 2] = 0xff
    reference[-1] = 0xff
    add_band(bytes(reference), row_count=8, blank_rows=4)

    forward = bytearray(blank)
    forward[0:8] = bytes(
        (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80)
    )
    forward[TEST_PAYLOAD_BYTES // 2] = 0xff
    forward[-1] = 0xff
    add_band(bytes(forward), row_count=12, blank_rows=8)

    rows.extend([blank] * 8)

    reverse = bytearray(blank)
    reverse[0:8] = bytes(
        (0x80, 0x40, 0x20, 0x10, 0x08, 0x04, 0x02, 0x01)
    )
    reverse[TEST_PAYLOAD_BYTES // 2] = 0xff
    reverse[-1] = 0xff
    add_band(bytes(reverse), row_count=12, blank_rows=8)

    rows.extend([blank] * (TEST_LINE_COUNT - len(rows)))
    if len(rows) != TEST_LINE_COUNT:
        raise RuntimeError("Bit-lane test row count does not match protocol line count")
    return rows


def build_row_ruler_test_rows():
    blank = b"\x00" * TEST_PAYLOAD_BYTES
    rows = []

    for line_number in range(TEST_LINE_COUNT):
        payload = bytearray(blank)

        for bit_index in range(8):
            bit_value = 1 << (7 - bit_index)
            if line_number & bit_value:
                payload[0] |= 1 << (7 - bit_index)

        payload[26] = 0xff
        payload[-1] = 0xff

        if line_number % 10 == 0:
            for dot_index in range(8, 16):
                payload[dot_index // 8] |= 1 << (7 - dot_index % 8)

        if line_number in (0, TEST_LINE_COUNT - 1):
            payload[:] = b"\xff" * TEST_PAYLOAD_BYTES

        rows.append(bytes(payload))

    if len(rows) != TEST_LINE_COUNT:
        raise RuntimeError("Row-ruler test row count does not match protocol line count")
    return rows


def build_layout_test_rows():
    blank = b"\x00" * TEST_PAYLOAD_BYTES
    active_rows = [[False] * TEST_WIDTH_DOTS for _ in range(TEST_LINE_COUNT)]

    for y in range(TEST_LINE_COUNT):
        for x in range(TEST_WIDTH_DOTS):
            if y < 4 or y >= TEST_LINE_COUNT - 4:
                active_rows[y][x] = True
            elif x < 8 or x >= TEST_WIDTH_DOTS - 8:
                active_rows[y][x] = True

    for y in range(32, 108):
        if y in range(32, 40) or y in range(68, 76) or y in range(100, 108):
            for x in range(32, TEST_WIDTH_DOTS - 32):
                active_rows[y][x] = True

    for x in range(208, 216):
        for y in range(12, TEST_LINE_COUNT - 12):
            active_rows[y][x] = True

    for y in range(8, 40):
        for x in range(32, 96):
            active_rows[y][x] = True

    for y in range(8, 40):
        for x in range(328, 392):
            active_rows[y][x] = True

    for y in range(100, 132):
        for x in range(32, 96):
            active_rows[y][x] = True

    for y in range(100, 132):
        for x in range(328, 392):
            active_rows[y][x] = True

    for y in range(12, TEST_LINE_COUNT - 12, 10):
        for x in range(112, 120):
            active_rows[y][x] = True

    rows = [
        encode_msb_row(active_pixels)
        for active_pixels in active_rows
    ]

    if len(rows) != TEST_LINE_COUNT:
        raise RuntimeError("Layout test row count does not match protocol line count")
    if any(len(row) != TEST_PAYLOAD_BYTES for row in rows):
        raise RuntimeError("Layout test payload width is not 53 bytes")
    return rows


def build_bitmap_test_rows():
    blank = b"\x00" * TEST_PAYLOAD_BYTES
    solid = b"\xff" * TEST_PAYLOAD_BYTES

    first_byte_one = bytearray(blank)
    first_byte_one[0] = 0x01
    first_byte_high = bytearray(blank)
    first_byte_high[0] = 0x80

    last_byte_one = bytearray(blank)
    last_byte_one[-1] = 0x01
    last_byte_high = bytearray(blank)
    last_byte_high[-1] = 0x80

    middle_byte_solid = bytearray(blank)
    middle_byte_solid[TEST_PAYLOAD_BYTES // 2] = 0xff

    msb_checker = encode_msb_row(
        [dot_index % 8 in (1, 3, 5, 7) for dot_index in range(TEST_WIDTH_DOTS)]
    )
    lsb_checker = encode_lsb_row(
        [dot_index % 8 in (1, 3, 5, 7) for dot_index in range(TEST_WIDTH_DOTS)]
    )

    rows = []

    def add_band(payload, row_count=4, blank_rows=2):
        rows.extend([payload] * row_count)
        rows.extend([blank] * blank_rows)

    add_band(blank, 4, 2)
    add_band(solid, 4, 2)
    add_band(b"\xaa" * TEST_PAYLOAD_BYTES, 4, 2)
    add_band(b"\x55" * TEST_PAYLOAD_BYTES, 4, 2)
    add_band(msb_solid_region(0, TEST_WIDTH_DOTS // 2), 4, 2)
    add_band(msb_solid_region(TEST_WIDTH_DOTS // 2, TEST_WIDTH_DOTS), 4, 2)
    add_band(msb_checker, 4, 2)
    add_band(lsb_checker, 4, 2)
    add_band(bytes(first_byte_one), 4, 2)
    add_band(bytes(first_byte_high), 4, 2)
    add_band(bytes(last_byte_one), 4, 2)
    add_band(bytes(last_byte_high), 4, 2)
    add_band(bytes(middle_byte_solid), 4, 2)

    rows.extend([blank] * (TEST_LINE_COUNT - len(rows)))
    if len(rows) != TEST_LINE_COUNT:
        raise RuntimeError("Bitmap test row count does not match protocol line count")
    return rows


def build_line_frame(line_number, payload):
    if not 0 <= line_number < TEST_LINE_COUNT:
        raise ValueError("Line number is outside the test print range")
    if len(payload) != TEST_PAYLOAD_BYTES:
        raise ValueError(
            f"Line payload must contain {TEST_PAYLOAD_BYTES} bytes"
        )
    return b"\x55" + line_number.to_bytes(2, "big") + payload + b"\x00"


async def replay_capture(address):
    print("Connecting to:", address)
    latest_notification = ""

    async with BleakClient(address) as client:
        def notification_handler(characteristic, data):
            nonlocal latest_notification
            latest_notification = data.hex().lower()
            print("NOTIFY:", characteristic.uuid, latest_notification)

        await client.start_notify(char_notify, notification_handler)
        print("Negotiated MTU:", client.mtu_size)

        async def send_command(command, expected_prefix, timeout=3.0):
            nonlocal latest_notification
            latest_notification = ""
            print("Sending:", command)
            await client.write_gatt_char(
                char_write,
                bytes.fromhex(command),
                response=False,
            )

            loop = asyncio.get_running_loop()
            deadline = loop.time() + timeout
            while loop.time() < deadline:
                if latest_notification.startswith(expected_prefix):
                    print("Response:", latest_notification)
                    return True
                await asyncio.sleep(0.1)

            print("Response timeout for:", expected_prefix)
            return False

        (
            init,
            handshake_0a,
            handshake_0b,
            start,
            line_packets,
            end,
            line_delays,
        ) = extract_capture_job(btsnoop_path)

        await send_command(init.hex(), "5a01")
        await send_command(handshake_0a.hex(), "5a0a")
        await send_command(handshake_0b.hex(), "5a0b")

        await client.write_gatt_char(
            char_write,
            start,
            response=False,
        )
        latest_notification = ""
        await asyncio.sleep(0.005)

        for index, packet in enumerate(line_packets):
            if latest_notification.startswith("5a07"):
                print("Pause notification:", latest_notification)
                await asyncio.sleep(0.59)
                latest_notification = ""

            await client.write_gatt_char(
                char_write,
                packet,
                response=False,
            )
            if index + 1 < len(line_delays):
                await asyncio.sleep(line_delays[index + 1])

        loop = asyncio.get_running_loop()
        deadline = loop.time() + 30
        while loop.time() < deadline:
            if latest_notification.startswith("5a06"):
                print("Print completion notification:", latest_notification)
                break
            await asyncio.sleep(0.1)
        else:
            print("No print completion notification received.")

        await client.write_gatt_char(
            char_write,
            end,
            response=False,
        )

        loop = asyncio.get_running_loop()
        deadline = loop.time() + 10
        while loop.time() < deadline:
            if latest_notification.startswith("5a060"):
                print("Print completion notification:", latest_notification)
                break
            await asyncio.sleep(0.1)
        else:
            print("No print completion notification received.")

        await client.stop_notify(char_notify)


async def replay_one_capture_line(address, line_index=20):
    print("Connecting to:", address)
    latest_notification = ""

    async with BleakClient(address) as client:
        def notification_handler(characteristic, data):
            nonlocal latest_notification
            latest_notification = data.hex().lower()
            print("NOTIFY:", characteristic.uuid, latest_notification)

        await client.start_notify(char_notify, notification_handler)
        print("Negotiated MTU:", client.mtu_size)

        async def send_command(command, expected_prefix, timeout=3.0):
            nonlocal latest_notification
            latest_notification = ""
            print("Sending:", command)
            await client.write_gatt_char(
                char_write,
                bytes.fromhex(command),
                response=False,
            )

            loop = asyncio.get_running_loop()
            deadline = loop.time() + timeout
            while loop.time() < deadline:
                if latest_notification.startswith(expected_prefix):
                    print("Response:", latest_notification)
                    return True
                await asyncio.sleep(0.1)

            print("Response timeout for:", expected_prefix)
            return False

        (
            init,
            handshake_0a,
            handshake_0b,
            start,
            line_packets,
            end,
            _line_delays,
        ) = extract_capture_job(btsnoop_path)

        await send_command(init.hex(), "5a01")
        await send_command(handshake_0a.hex(), "5a0a")
        await send_command(handshake_0b.hex(), "5a0b")

        await client.write_gatt_char(
            char_write,
            start,
            response=False,
        )
        await asyncio.sleep(0.05)

        if not 0 <= line_index < len(line_packets):
            raise ValueError("Captured line index is out of range")

        line_packet = line_packets[line_index]
        print("Sending exact captured line:", line_packet.hex())
        await client.write_gatt_char(
            char_write,
            line_packet,
            response=False,
        )
        await asyncio.sleep(1.0)

        print("Sending END after one captured line")
        await client.write_gatt_char(
            char_write,
            end,
            response=False,
        )
        await asyncio.sleep(0.5)
        await client.stop_notify(char_notify)


async def test_bitmap_representations(address, rows=None, description_lines=None):
    print("Connecting to:", address)
    latest_notification = ""

    async with BleakClient(address) as client:
        def notification_handler(characteristic, data):
            nonlocal latest_notification
            latest_notification = data.hex().lower()
            print("NOTIFY:", characteristic.uuid, latest_notification)

        await client.start_notify(char_notify, notification_handler)
        print("Negotiated MTU:", client.mtu_size)

        async def send_command(command, expected_prefix, timeout=3.0):
            nonlocal latest_notification
            latest_notification = ""
            print("Sending:", command)
            await client.write_gatt_char(
                char_write,
                bytes.fromhex(command),
                response=False,
            )

            loop = asyncio.get_running_loop()
            deadline = loop.time() + timeout
            while loop.time() < deadline:
                if latest_notification.startswith(expected_prefix):
                    print("Response:", latest_notification)
                    return True
                await asyncio.sleep(0.1)

            print("Response timeout for:", expected_prefix)
            return False

        (
            init,
            handshake_0a,
            handshake_0b,
            start,
            _line_packets,
            end,
            _line_delays,
        ) = extract_capture_job(btsnoop_path)

        await send_command(init.hex(), "5a01")
        await send_command(handshake_0a.hex(), "5a0a")
        await send_command(handshake_0b.hex(), "5a0b")

        await client.write_gatt_char(
            char_write,
            start,
            response=False,
        )
        latest_notification = ""
        await asyncio.sleep(0.005)

        if rows is None:
            rows = build_bitmap_test_rows()
        if description_lines is None:
            description_lines = [
                "blank, solid 0xFF, 0xAA, 0x55",
                "left/right halves, MSB/LSB checkerboards",
                "first-byte 0x01/0x80 and last-byte 0x01/0x80",
                "middle-byte 0xFF marker",
            ]

        print("Sending 140-row bitmap test:")
        for line in description_lines:
            print(" ", line)

        for index, payload in enumerate(rows):
            if latest_notification.startswith("5a07"):
                print("Pause notification:", latest_notification)
                await asyncio.sleep(0.59)
                latest_notification = ""

            await client.write_gatt_char(
                char_write,
                build_line_frame(index, payload),
                response=False,
            )
            await asyncio.sleep(0.005)

        loop = asyncio.get_running_loop()
        deadline = loop.time() + 30
        while loop.time() < deadline:
            if latest_notification.startswith("5a06"):
                print("Print completion notification:", latest_notification)
                break
            await asyncio.sleep(0.1)
        else:
            print("No print completion notification received.")

        await client.write_gatt_char(
            char_write,
            end,
            response=False,
        )
        await asyncio.sleep(0.5)
        await client.stop_notify(char_notify)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "mode",
        nargs="?",
        choices=("replay", "replay-one-line", "bitmap-test", "bitmap-bit-order", "bitmap-byte-ruler", "bitmap-bit-grid", "bitmap-bit-lanes", "bitmap-row-ruler", "bitmap-layout"),
        default="replay",
    )
    args = parser.parse_args()

    if device_address:
        if args.mode == "replay-one-line":
            asyncio.run(replay_one_capture_line(device_address, line_index=20))
        elif args.mode == "bitmap-test":
            asyncio.run(test_bitmap_representations(device_address))
        elif args.mode == "bitmap-bit-order":
            asyncio.run(
                test_bitmap_representations(
                    device_address,
                    rows=build_bit_order_test_rows(),
                    description_lines=[
                        "top: first/left payload byte reference 0xFF",
                        "top: byte 0 values 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80",
                        "bottom: last/right payload byte reference 0xFF",
                        "bottom: byte 52 values 0x01 through 0x80",
                        "purpose: identify within-byte MSB/LSB ordering",
                    ],
                )
            )
        elif args.mode == "bitmap-byte-ruler":
            asyncio.run(
                test_bitmap_representations(
                    device_address,
                    rows=build_byte_ruler_test_rows(),
                    description_lines=[
                        "53 payload-byte ruler",
                        "byte 0 through byte 52 is marked by two rows",
                        "marker sweeps left-to-right or right-to-left",
                        "purpose: identify payload byte horizontal order and print width",
                    ],
                )
            )
        elif args.mode == "bitmap-bit-grid":
            asyncio.run(
                test_bitmap_representations(
                    device_address,
                    rows=build_bit_grid_test_rows(),
                    description_lines=[
                        "full-width 0xFF reference",
                        "top repeat: 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80",
                        "bottom repeat: same values in reverse",
                        "purpose: identify within-byte dot order across every payload byte",
                    ],
                )
            )
        elif args.mode == "bitmap-bit-lanes":
            asyncio.run(
                test_bitmap_representations(
                    device_address,
                    rows=build_bit_lane_test_rows(),
                    description_lines=[
                        "left: first eight payload bytes use 0xFF",
                        "top: 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80",
                        "bottom: the same eight values in reverse",
                        "middle-byte and last-byte alignment markers included",
                        "purpose: isolate within-byte dot positions across adjacent byte boundaries",
                    ],
                )
            )
        elif args.mode == "bitmap-row-ruler":
            asyncio.run(
                test_bitmap_representations(
                    device_address,
                    rows=build_row_ruler_test_rows(),
                    description_lines=[
                        "row 0 through row 139 are binary-coded in payload byte 0",
                        "payload byte 26 and payload byte 52 are vertical alignment markers",
                        "every tenth row has a second 8-dot marker",
                        "top and bottom rows are solid 424-dot references",
                        "purpose: verify top-to-bottom 140-row mapping",
                    ],
                )
            )
        elif args.mode == "bitmap-layout":
            asyncio.run(
                test_bitmap_representations(
                    device_address,
                    rows=build_layout_test_rows(),
                    description_lines=[
                        "424-dot border and center cross",
                        "three horizontal grid bands",
                        "four filled corner blocks",
                        "vertical row-index markers every tenth row",
                        "purpose: validate reconstructed bitmap row and byte mapping",
                    ],
                )
            )
        else:
            asyncio.run(replay_capture(device_address))
    else:
        print("Scanning for Thermo Printer...")
        addresses = scan_thermo_printer()
        print("Scan complete.")
        print("Found addresses:", addresses)


if __name__ == "__main__":
    main()
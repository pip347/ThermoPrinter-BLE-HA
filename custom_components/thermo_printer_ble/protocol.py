"""Protocol frame and raster helpers for the Thermo Printer."""

from __future__ import annotations

import struct
from pathlib import Path

from .const import (
    PRINT_HEIGHT_ROWS,
    PRINT_WIDTH_DOTS,
    RASTER_PAYLOAD_BYTES,
    PRINTABLE_WIDTH_BYTES,
    TEXT_PRINT_HEIGHT_ROWS,
)


INIT_FRAME = bytes.fromhex("5A0100000000000000000000")
HANDSHAKE_A_FRAME = bytes.fromhex("5A0AFCE4AB390E50BD8E0308")
HANDSHAKE_B_FRAME = bytes.fromhex("5A0B78DC8B7737EF1D9CDD96")


def build_start_frame(
    line_count: int,
    marker: int = 0xFF,
) -> bytes:
    """Build a 12-byte printer start frame for an exact raster height."""
    if not 0 < line_count <= 0xFFFF:
        raise ValueError("Line count must be between 1 and 65535")
    if not 0 <= marker <= 0xFF:
        raise ValueError("Start marker must be a byte")
    return (
        b"\x5A\x04"
        + line_count.to_bytes(2, "big")
        + b"\x00\x00"
        + bytes([marker])
        + b"\x00" * 5
    )


def build_end_frame(line_count: int) -> bytes:
    """Build a 12-byte printer end frame for an exact raster height."""
    if not 0 < line_count <= 0xFFFF:
        raise ValueError("Line count must be between 1 and 65535")
    return (
        b"\x5A\x04"
        + line_count.to_bytes(2, "big")
        + b"\x01\x00"
        + b"\x00" * 6
    )


START_FRAME = build_start_frame(PRINT_HEIGHT_ROWS)
END_FRAME = build_end_frame(PRINT_HEIGHT_ROWS)


def build_line_frame(line_number: int, payload: bytes) -> bytes:
    """Build one 57-byte printer raster line."""
    if not 0 <= line_number <= 0xFFFF:
        raise ValueError("Line number is outside the raster range")
    if len(payload) != RASTER_PAYLOAD_BYTES:
        raise ValueError("Line payload must contain 53 bytes")
    return b"\x55" + line_number.to_bytes(2, "big") + payload + b"\x00"


def clip_raster_row(payload: bytes) -> bytes:
    """Keep a 53-byte protocol row while clearing dots beyond 384."""
    if len(payload) != RASTER_PAYLOAD_BYTES:
        raise ValueError("Line payload must contain 53 bytes")
    clipped = bytearray(payload)
    clipped[PRINTABLE_WIDTH_BYTES:] = b"\x00" * (
        RASTER_PAYLOAD_BYTES - PRINTABLE_WIDTH_BYTES
    )
    return bytes(clipped)


def extract_capture_job(
    path: Path,
    job_index: int = 0,
) -> tuple[
    bytes,
    bytes,
    bytes,
    bytes,
    list[bytes],
    bytes,
    list[float],
]:
    """Extract one init, handshake, raster, end, and timing job from BTSnoop."""
    if job_index < 0:
        raise ValueError("Capture job index cannot be negative")

    with path.open("rb") as capture_file:
        data = capture_file.read()

    if data[:8] != b"btsnoop\x00":
        raise ValueError("Not a BTSnoop HCI capture")

    host_writes: list[bytes] = []
    host_events: list[tuple[int, bytes]] = []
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
        if len(acl_payload) < 8:
            continue
        cid = struct.unpack("<H", acl_payload[2:4])[0]
        att = acl_payload[4:]

        if cid != 4 or len(att) < 3 or att[0] != 0x52:
            continue

        handle = struct.unpack("<H", att[1:3])[0]
        if handle == 0x0009 and not (flags & 1):
            value = att[3:]
            host_writes.append(value)
            host_events.append((timestamp_us, value))

    start_indices = [
        index
        for index, value in enumerate(host_writes)
        if value.startswith(b"\x5A\x04")
        and len(value) == 12
        and value[4:6] == b"\x00\x00"
    ]
    jobs: list[tuple[int, int]] = []
    for start_index in start_indices:
        end_index = next(
            (
                index
                for index in range(start_index + 1, len(host_writes))
                if host_writes[index].startswith(b"\x5A\x04")
                and len(host_writes[index]) == 12
                and host_writes[index][4:6] == b"\x01\x00"
            ),
            None,
        )
        if end_index is not None:
            jobs.append((start_index, end_index))

    if not jobs:
        raise ValueError("Captured 5A04 start/end packets were not found")
    if job_index >= len(jobs):
        raise ValueError(
            f"Capture job index {job_index} is outside the "
            f"{len(jobs)} captured jobs"
        )

    start_index, end_index = jobs[job_index]
    init_index = next(
        (
            index
            for index in range(start_index - 1, -1, -1)
            if host_writes[index].startswith(b"\x5A\x01")
        ),
        None,
    )
    if init_index is None:
        raise ValueError("Captured init command was not found")

    handshake_0a = next(
        (
            host_writes[index]
            for index in range(start_index - 1, init_index, -1)
            if host_writes[index].startswith(b"\x5A\x0A")
        ),
        None,
    )
    handshake_0b = next(
        (
            host_writes[index]
            for index in range(start_index - 1, init_index, -1)
            if host_writes[index].startswith(b"\x5A\x0B")
        ),
        None,
    )
    init = host_writes[init_index]
    start = host_writes[start_index]
    end = host_writes[end_index]

    job_events = host_events[start_index + 1 : end_index]
    line_packets = [
        value
        for _timestamp, value in job_events
        if len(value) == 57 and value.startswith(b"\x55")
    ]
    line_times = [
        timestamp
        for timestamp, value in job_events
        if len(value) == 57 and value.startswith(b"\x55")
    ]

    line_delays = [0.0]
    for previous, current in zip(line_times, line_times[1:]):
        line_delays.append((current - previous) / 1_000_000)

    if handshake_0a is None or handshake_0b is None:
        raise ValueError("Captured 0x5A0A/0x5A0B handshake was not found")
    captured_line_count = int.from_bytes(start[2:4], "big")
    if len(line_packets) != captured_line_count:
        raise ValueError(
            f"Captured {len(line_packets)} line packets; "
            f"expected {captured_line_count}"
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


GLYPHS: dict[str, tuple[int, int, int, int, int]] = {
    "A": (0x7E, 0x11, 0x11, 0x11, 0x7E),
    "B": (0x7F, 0x49, 0x49, 0x49, 0x36),
    "C": (0x3E, 0x41, 0x41, 0x41, 0x22),
    "D": (0x7F, 0x41, 0x41, 0x22, 0x1C),
    "E": (0x7F, 0x49, 0x49, 0x49, 0x41),
    "F": (0x7F, 0x09, 0x09, 0x09, 0x01),
    "G": (0x3E, 0x41, 0x51, 0x51, 0x32),
    "H": (0x7F, 0x08, 0x08, 0x08, 0x7F),
    "I": (0x00, 0x41, 0x7F, 0x41, 0x00),
    "J": (0x20, 0x40, 0x41, 0x3F, 0x01),
    "K": (0x7F, 0x08, 0x14, 0x22, 0x41),
    "L": (0x7F, 0x40, 0x40, 0x40, 0x40),
    "M": (0x7F, 0x02, 0x0C, 0x02, 0x7F),
    "N": (0x7F, 0x04, 0x08, 0x10, 0x7F),
    "O": (0x3E, 0x41, 0x41, 0x41, 0x3E),
    "P": (0x7F, 0x09, 0x09, 0x09, 0x06),
    "Q": (0x3E, 0x41, 0x51, 0x21, 0x5E),
    "R": (0x7F, 0x09, 0x19, 0x29, 0x46),
    "S": (0x46, 0x49, 0x49, 0x49, 0x31),
    "T": (0x01, 0x01, 0x7F, 0x01, 0x01),
    "U": (0x3F, 0x40, 0x40, 0x40, 0x3F),
    "V": (0x1F, 0x20, 0x40, 0x20, 0x1F),
    "W": (0x7F, 0x20, 0x10, 0x20, 0x7F),
    "X": (0x63, 0x14, 0x08, 0x14, 0x63),
    "Y": (0x03, 0x04, 0x78, 0x04, 0x03),
    "Z": (0x61, 0x51, 0x49, 0x45, 0x43),
    "0": (0x3E, 0x51, 0x49, 0x45, 0x3E),
    "1": (0x00, 0x42, 0x7F, 0x40, 0x00),
    "2": (0x42, 0x61, 0x51, 0x49, 0x46),
    "3": (0x21, 0x41, 0x45, 0x4B, 0x31),
    "4": (0x18, 0x14, 0x12, 0x7F, 0x10),
    "5": (0x27, 0x45, 0x45, 0x45, 0x39),
    "6": (0x3C, 0x4A, 0x49, 0x49, 0x30),
    "7": (0x01, 0x71, 0x09, 0x05, 0x03),
    "8": (0x36, 0x49, 0x49, 0x49, 0x36),
    "9": (0x06, 0x49, 0x49, 0x29, 0x1E),
    ".": (0x00, 0x00, 0x60, 0x60, 0x00),
    ",": (0x00, 0x50, 0x30, 0x00, 0x00),
    "-": (0x08, 0x08, 0x08, 0x08, 0x08),
    ":": (0x00, 0x36, 0x36, 0x00, 0x00),
    "?": (0x02, 0x01, 0x51, 0x09, 0x06),
    "!": (0x00, 0x00, 0x5F, 0x00, 0x00),
    " ": (0x00, 0x00, 0x00, 0x00, 0x00),
}


def build_text_rows(
    text: str,
    height: int = TEXT_PRINT_HEIGHT_ROWS,
    scale: int = 2,
) -> list[bytes]:
    """Render uppercase ASCII text into a 384-dot MSB-first raster."""
    if not 0 < height <= 0xFFFF:
        raise ValueError("Text raster height must be between 1 and 65535")
    if scale not in (1, 2, 3):
        raise ValueError("Text scale must be 1, 2, or 3")

    rows = [bytearray(RASTER_PAYLOAD_BYTES) for _ in range(height)]
    lines: list[str] = []
    current = ""
    char_width = scale * 5 + scale

    def push_current() -> None:
        nonlocal current
        lines.append(current)
        current = ""

    for source_line in text.replace("\r", "").split("\n"):
        if not source_line:
            push_current()
            continue
        for char in source_line:
            char = char.upper()
            if char not in GLYPHS:
                char = "?"
            if len(current) * char_width + char_width > PRINT_WIDTH_DOTS:
                push_current()
            current += char
        push_current()

    if not lines:
        lines = [""]
    line_height = scale * 7 + scale
    max_lines = max(1, height // line_height)
    lines = lines[:max_lines]

    total_height = len(lines) * line_height - scale
    base_y = (height - total_height) // 2

    for line_index, line in enumerate(lines):
        line_width = len(line) * char_width - scale
        x = (PRINT_WIDTH_DOTS - line_width) // 2
        y_base = base_y + line_index * line_height
        for char in line:
            glyph = GLYPHS.get(char, GLYPHS["?"])
            for gy in range(7):
                for gx in range(5):
                    if glyph[gx] & (1 << gy):
                        for dy in range(scale):
                            dot_y = y_base + gy * scale + dy
                            if not 0 <= dot_y < height:
                                continue
                            for dx in range(scale):
                                dot_x = x + gx * scale + dx
                                if 0 <= dot_x < PRINT_WIDTH_DOTS:
                                    rows[dot_y][dot_x // 8] |= 1 << (7 - dot_x % 8)
            x += char_width

    return [bytes(row) for row in rows]


def build_layout_test_rows() -> list[bytes]:
    """Build a recognizable 384x140 raster layout test page."""
    rows = [bytearray(RASTER_PAYLOAD_BYTES) for _ in range(PRINT_HEIGHT_ROWS)]
    blank = b"\x00" * RASTER_PAYLOAD_BYTES

    def set_solid(row_index: int) -> None:
        rows[row_index] = bytearray(b"\xff" * RASTER_PAYLOAD_BYTES)

    set_solid(0)
    set_solid(PRINT_HEIGHT_ROWS - 1)
    for row_index in range(PRINT_HEIGHT_ROWS):
        rows[row_index][0] = 0xFF
        dot_x = PRINT_WIDTH_DOTS - 1
        rows[row_index][dot_x // 8] |= 1 << (7 - dot_x % 8)

    center = PRINT_WIDTH_DOTS // 2
    for row_index in range(20, 120):
        dot_start = center - 2
        dot_end = center + 2
        for dot_index in range(dot_start, dot_end):
            rows[row_index][dot_index // 8] |= 1 << (7 - dot_index % 8)

    for dot_index in range(0, PRINT_WIDTH_DOTS):
        for row_index in (30, 70, 110):
            rows[row_index][dot_index // 8] |= 1 << (7 - dot_index % 8)

    for start_x, end_x, start_y, end_y in (
        (40, 90, 45, 65),
        (294, 344, 45, 65),
        (40, 90, 75, 95),
        (294, 344, 75, 95),
    ):
        for row_index in range(start_y, end_y):
            for dot_index in range(start_x, end_x):
                rows[row_index][dot_index // 8] |= 1 << (7 - dot_index % 8)

    return [bytes(row) if bytes(row) != blank else blank for row in rows]


def build_diagnostic_rows() -> list[bytes]:
    """Build an edge-marked raster page for isolating print-artifact locations."""
    rows = [bytearray(RASTER_PAYLOAD_BYTES) for _ in range(PRINT_HEIGHT_ROWS)]

    def set_dot(row_index: int, dot_index: int) -> None:
        if 0 <= row_index < PRINT_HEIGHT_ROWS and 0 <= dot_index < PRINT_WIDTH_DOTS:
            rows[row_index][dot_index // 8] |= 1 << (7 - dot_index % 8)

    for row_index in range(PRINT_HEIGHT_ROWS):
        set_dot(row_index, 0)
        set_dot(row_index, PRINT_WIDTH_DOTS - 1)

    for dot_index in range(PRINT_WIDTH_DOTS):
        set_dot(0, dot_index)
        set_dot(PRINT_HEIGHT_ROWS - 1, dot_index)

    for dot_index in range(32, PRINT_WIDTH_DOTS, 32):
        for row_index in range(0, 140, 10):
            set_dot(row_index, dot_index)

    for dot_index in range(376, PRINT_WIDTH_DOTS, 8):
        for row_index in range(20, 120):
            set_dot(row_index, dot_index)

    for dot_index in range(376, PRINT_WIDTH_DOTS):
        set_dot(125, dot_index)

    for dot_index in (377, 379, 381, 383):
        for row_index in range(128, 136):
            set_dot(row_index, dot_index)

    return [bytes(row) for row in rows]


def build_blank_rows() -> list[bytes]:
    """Build a 384x140 raster containing no printed dots."""
    blank = b"\x00" * RASTER_PAYLOAD_BYTES
    return [blank] * PRINT_HEIGHT_ROWS

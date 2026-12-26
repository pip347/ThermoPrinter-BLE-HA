"""Protocol frame and raster helpers for the Thermo Printer."""

from __future__ import annotations

import struct
import unicodedata
from pathlib import Path

from .const import (
    LINE_DATA_BYTES,
    LINE_FRAME_BYTES,
    PRINT_HEIGHT_ROWS,
    PRINT_WIDTH_DOTS,
    RASTER_ROW_BYTES,
    MAX_PRINT_CHUNK_ROWS,
)
from .font_bitmaps import FONT_SPECS, FONT_WEIGHTS


INIT_FRAME = bytes.fromhex("5A0100000000000000000000")
HANDSHAKE_A_FRAME = bytes.fromhex("5A0AFCE4AB390E50BD8E0308")
HANDSHAKE_B_FRAME = bytes.fromhex("5A0B78DC8B7737EF1D9CDD96")


def build_start_frame(
    line_count: int,
    marker: int = 0xFF,
) -> bytes:
    """Build a 12-byte printer start frame for a number of line frames."""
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


def build_line_frame(line_number: int, data: bytes) -> bytes:
    """Build one 100-byte line frame holding two 48-byte dot rows."""
    if not 0 <= line_number <= 0xFFFF:
        raise ValueError("Line number is outside the raster range")
    if len(data) != LINE_DATA_BYTES:
        raise ValueError("Line data must contain 96 bytes")
    return b"\x55" + line_number.to_bytes(2, "big") + data + b"\x00"


def build_job(rows: list[bytes]) -> tuple[bytes, list[bytes], bytes]:
    """Build the start, line, and end frames for a list of 48-byte dot rows."""
    if any(len(row) != RASTER_ROW_BYTES for row in rows):
        raise ValueError("Raster rows must contain 48 bytes")
    if len(rows) % 2:
        rows = rows + [bytes(RASTER_ROW_BYTES)]
    max_row_dots = max(
        (int.from_bytes(row, "big").bit_count() for row in rows),
        default=0,
    )
    lines = [
        build_line_frame(index, rows[2 * index] + rows[2 * index + 1])
        for index in range(len(rows) // 2)
    ]
    start = build_start_frame(len(lines), min(max_row_dots, 0xFF))
    return start, lines, build_end_frame(len(lines))


def split_raster_rows(
    rows: list[bytes],
    max_rows: int = MAX_PRINT_CHUNK_ROWS,
) -> list[list[bytes]]:
    """Split a variable-height raster into bounded printer jobs."""
    if max_rows <= 0:
        raise ValueError("Maximum raster height must be positive")
    if any(len(row) != RASTER_ROW_BYTES for row in rows):
        raise ValueError("Raster rows must contain 48 bytes")
    if not rows:
        return [rows]
    return [
        rows[offset : offset + max_rows]
        for offset in range(0, len(rows), max_rows)
    ]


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
    # Line writes span several HCI ACL fragments, keyed by connection handle.
    pending: dict[int, tuple[int, bytearray]] = {}
    offset = 16
    while offset + 24 <= len(data):
        included_length = struct.unpack(">I", data[offset + 4 : offset + 8])[0]
        flags = struct.unpack(">I", data[offset + 8 : offset + 12])[0]
        timestamp_us = struct.unpack(">Q", data[offset + 16 : offset + 24])[0]
        offset += 24
        packet = data[offset : offset + included_length]
        offset += included_length

        if flags & 1 or len(packet) < 5 or packet[0] != 2:
            continue

        handle_flags = struct.unpack("<H", packet[1:3])[0]
        connection = handle_flags & 0x0FFF
        if (handle_flags >> 12) & 0x3 == 1:
            if connection not in pending:
                continue
            pending[connection][1].extend(packet[5:])
        else:
            pending[connection] = (timestamp_us, bytearray(packet[5:]))

        started_us, pdu = pending[connection]
        if len(pdu) < 4 or len(pdu) < 4 + int.from_bytes(pdu[:2], "little"):
            continue
        del pending[connection]

        cid = int.from_bytes(pdu[2:4], "little")
        att = bytes(pdu[4:])
        if cid != 4 or len(att) < 3 or att[0] != 0x52:
            continue

        if int.from_bytes(att[1:3], "little") == 0x0009:
            value = att[3:]
            host_writes.append(value)
            host_events.append((started_us, value))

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
    line_events = [
        (timestamp, value)
        for timestamp, value in job_events
        if len(value) == LINE_FRAME_BYTES and value.startswith(b"\x55")
    ]
    line_packets = [value for _timestamp, value in line_events]
    line_times = [timestamp for timestamp, _value in line_events]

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


TEXT_MARGIN_DOTS = 16
TEXT_SECTION_GAP_DOTS = 4
TEXT_LAYOUT_SIZES = ("title", "body")


def _normalize_layout_text(text: str) -> str:
    """Normalize text and map unsupported characters to the fallback glyph."""
    normalized = unicodedata.normalize("NFC", text.replace("\r", ""))
    mapped: list[str] = []
    for char in normalized:
        if char == "\u00A0":
            mapped.append(" ")
        else:
            mapped.append(char)
    return "".join(mapped)


def _wrapped_lines(text: str, font_spec: tuple[int, int, int, int, dict[str, bytes]]) -> list[str]:
    """Wrap text using one font's native advance width."""
    _glyph_width, _glyph_height, advance, _line_height, glyphs = font_spec
    text = _normalize_layout_text(text)
    lines: list[str] = []
    current: list[str] = []

    def push_current() -> None:
        lines.append("".join(current))
        current.clear()

    for source_line in text.split("\n"):
        if not source_line:
            push_current()
            continue
        for char in source_line:
            if char == "\u00A0":
                char = " "
            if char not in glyphs:
                char = "?"
            if current and (len(current) + 1) * advance > PRINT_WIDTH_DOTS:
                push_current()
            current.append(char)
        push_current()

    return lines or [""]


def build_layout_rows(sections: list[dict[str, str]]) -> list[bytes]:
    """Render title and body sections into a variable-height raster."""
    if not sections:
        sections = [{"text": "", "size": "body"}]

    rendered: list[
        tuple[
            tuple[int, int, int, int, dict[str, bytes]],
            list[str],
        ]
    ] = []
    for section in sections:
        size = section.get("size", "body")
        if size not in TEXT_LAYOUT_SIZES:
            raise ValueError(
                f"Unknown text size {size!r}; expected title or body"
            )
        text = section.get("text", "")
        if not isinstance(text, str):
            raise TypeError("Text section values must be strings")
        font_spec = FONT_SPECS[size]
        rendered.append((font_spec, _wrapped_lines(text, font_spec)))

    height = TEXT_MARGIN_DOTS * 2
    for index, (font_spec, lines) in enumerate(rendered):
        _glyph_width, _glyph_height, _advance, line_height, _glyphs = font_spec
        height += len(lines) * line_height
        if index + 1 < len(rendered):
            height += TEXT_SECTION_GAP_DOTS

    rows = [bytearray(RASTER_ROW_BYTES) for _ in range(height)]
    y = TEXT_MARGIN_DOTS

    for font_spec, lines in rendered:
        glyph_width, glyph_height, advance, line_height, glyphs = font_spec
        row_stride = (glyph_width + 7) // 8
        for line_index, line in enumerate(lines):
            if line:
                line_width = len(line) * advance - (advance - glyph_width)
                x = (PRINT_WIDTH_DOTS - line_width) // 2
            else:
                x = 0

            line_y = y + line_index * line_height
            glyph_y = line_y + (line_height - glyph_height) // 2

            for char_index, char in enumerate(line):
                glyph = glyphs.get(char, glyphs["?"])
                glyph_x = x + char_index * advance
                for glyph_row in range(glyph_height):
                    dot_y = glyph_y + glyph_row
                    if not 0 <= dot_y < height:
                        continue
                    glyph_offset = glyph_row * row_stride
                    for dot_x_offset in range(glyph_width):
                        if glyph_offset + dot_x_offset // 8 >= len(glyph):
                            break
                        if glyph[
                            glyph_offset + dot_x_offset // 8
                        ] & (1 << (7 - dot_x_offset % 8)):
                            dot_x = glyph_x + dot_x_offset
                            if 0 <= dot_x < PRINT_WIDTH_DOTS:
                                rows[dot_y][dot_x // 8] |= 1 << (
                                    7 - dot_x % 8
                                )
        y += len(lines) * line_height + TEXT_SECTION_GAP_DOTS

    return [bytes(row) for row in rows]


def build_text_rows(text: str) -> list[bytes]:
    """Render plain text with the native title bitmap font."""
    return build_layout_rows([{"text": text, "size": "title"}])


def build_layout_test_rows() -> list[bytes]:
    """Build a recognizable 384x140 raster layout test page."""
    rows = [bytearray(RASTER_ROW_BYTES) for _ in range(PRINT_HEIGHT_ROWS)]
    blank = b"\x00" * RASTER_ROW_BYTES

    def set_solid(row_index: int) -> None:
        rows[row_index] = bytearray(b"\xff" * RASTER_ROW_BYTES)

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
    rows = [bytearray(RASTER_ROW_BYTES) for _ in range(PRINT_HEIGHT_ROWS)]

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
    blank = b"\x00" * RASTER_ROW_BYTES
    return [blank] * PRINT_HEIGHT_ROWS

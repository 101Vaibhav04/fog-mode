"""Draws the app icons (no image libraries needed): web/icon-192.png, web/icon-512.png.

A night-blue tile, three fog bands and the amber headlight of a train coming through.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
BG = (16, 24, 40)
FOG = (148, 163, 184)
LAMP = (251, 191, 36)


def pixel(x: float, y: float) -> tuple[int, int, int]:
    """Colour at (x, y) in a unit square."""
    r, g, b = BG
    # Rounded-corner mask is left to the platform ("maskable"); just paint the full square.
    lamp = ((x - 0.5) ** 2 + (y - 0.42) ** 2) ** 0.5
    if lamp < 0.12:
        return LAMP
    if lamp < 0.2:  # soft glow
        t = (lamp - 0.12) / 0.08
        r, g, b = (round(LAMP[i] * (1 - t) + BG[i] * t) for i in range(3))
    for cy, x0, x1 in ((0.62, 0.18, 0.82), (0.72, 0.26, 0.74), (0.82, 0.34, 0.66)):
        if abs(y - cy) < 0.028 and x0 <= x <= x1:
            return FOG
    return r, g, b


def png(size: int) -> bytes:
    rows = []
    for j in range(size):
        row = bytearray([0])
        for i in range(size):
            row.extend(pixel((i + 0.5) / size, (j + 0.5) / size))
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


if __name__ == "__main__":
    for n in (192, 512):
        (WEB / f"icon-{n}.png").write_bytes(png(n))
        print(f"wrote web/icon-{n}.png")
